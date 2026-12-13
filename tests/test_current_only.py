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


def test_website_users_are_current_only():
    assert Scope.for_user("00000000-0000-0000-0000-00000000000a").current_only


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
