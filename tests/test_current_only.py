"""Website mode offers and mentions current prices only. No database needed."""
from collection_agent import loop
from collection_agent.tools.registry import HISTORY_TOOLS, TOOLS, ollama_specs
from collection_agent.tools.scope import Scope


def test_tool_list():
    full, current = ollama_specs(), ollama_specs(current_only=True)
    assert len(full) == len(TOOLS) and len(current) == len(TOOLS) - len(HISTORY_TOOLS)
    for spec in (s["function"] for s in current):
        assert spec["name"] not in HISTORY_TOOLS
        assert "date" not in spec["parameters"]["properties"]
    assert ollama_specs() == full                                   # building one list doesn't change the other


def test_website_users_are_current_only_unless_the_site_has_history():
    user = "00000000-0000-0000-0000-00000000000a"
    plain, history = Scope.for_user(user), Scope.for_user(user, history=True)
    assert plain.current_only and plain.public
    assert not history.current_only and history.public            # still a visitor: topic check and public rules
    assert not Scope.local().public


def test_model_is_told(monkeypatch, tmp_path):
    sent = []

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"role": "assistant", "content": "That isn't available."}}

    def post(url, json=None, **kw):
        sent.append(json)
        return Reply()

    class Ctx:
        scope = Scope(current_only=True)

    monkeypatch.setattr(loop, "LOG_DIR", tmp_path)
    monkeypatch.setattr(loop.httpx, "post", post)
    loop.run_agent(Ctx(), "Last year's value?", model="fake")
    # sent[0] is the topic check
    assert loop.CURRENT_ONLY_RULE in sent[1]["messages"][0]["content"]
    assert len(sent[1]["tools"]) == len(TOOLS) - len(HISTORY_TOOLS)


def test_a_visitor_with_history_keeps_the_public_rules_and_topic_check(monkeypatch, tmp_path):
    sent = []

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"role": "assistant", "content": "ON" if len(sent) == 1 else "Hello."}}

    class Ctx:
        scope = Scope(public=True)

    monkeypatch.setattr(loop, "LOG_DIR", tmp_path)
    monkeypatch.setattr(loop.httpx, "post", lambda url, json=None, **kw: sent.append(json) or Reply())
    loop.run_agent(Ctx(), "hi", model="fake", charts=True)
    assert len(sent) == 2 and not sent[0]["tools"]                 # the topic check came first
    system = sent[1]["messages"][0]["content"]
    assert loop.PUBLIC_RULES in system and loop.CURRENT_ONLY_RULE not in system
    tools = {t["function"]["name"]: t["function"]["parameters"] for t in sent[1]["tools"]}
    assert HISTORY_TOOLS <= set(tools) and "history" in tools["show_chart"]["properties"]
