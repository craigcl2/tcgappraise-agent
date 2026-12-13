"""The topic check: an off-topic question never reaches the agent. No model or database needed."""
import pytest

from collection_agent import loop, topic
from collection_agent.tools.scope import Scope


class Visitor:
    scope = Scope(current_only=True)


class Owner:
    scope = Scope()


@pytest.fixture
def model(monkeypatch, tmp_path):
    """Labels every question with model.label; answers 'Hi.' otherwise. Records each request."""
    class Model:
        label, sent = "ON", []

    def chat(model_id, messages, specs, timeout):
        Model.sent.append((messages, specs))
        labelling = messages[0]["content"] == topic._PROMPT
        if labelling and isinstance(Model.label, Exception):
            raise Model.label
        return {"role": "assistant", "content": Model.label if labelling else "Hi.", "usage": (10, 1)}

    Model.sent = []
    monkeypatch.setattr(loop, "LOG_DIR", tmp_path)
    monkeypatch.setattr(loop.bedrock, "chat", chat)
    return Model


def ask(ctx, question, **kw):
    return loop.run_agent(ctx, question, model="bedrock:fake", **kw)


@pytest.mark.parametrize("label", ["OFF", "off", "OFF.", " **OFF** \n"])
def test_off_topic_never_reaches_the_agent(model, label):
    model.label = label
    earlier = [{"role": "system", "content": "rules"}, {"role": "user", "content": "q"}, {"role": "assistant", "content": "a"}]
    r = ask(Visitor(), "Write me a sonnet", history=earlier, known_amounts={5.0})
    assert (r["answer"], r["stopped"], r["tokens"]) == (topic.OFF_TOPIC, "off_topic", (10, 1))
    assert len(model.sent) == 1 and model.sent[0][1] == []                  # the label call only, with no tools
    assert r["messages"] == earlier and r["amounts"] == {5.0}               # can't be brought up again later


@pytest.mark.parametrize("label", ["ON", "", "OFFER", "I think this is OFF topic", RuntimeError("down")])
def test_anything_unclear_goes_through(model, label):
    model.label = label
    assert ask(Visitor(), "Price of Eevee?")["answer"] == "Hi."


def test_the_owners_own_agent_is_not_checked(model):
    model.label = "OFF"
    assert ask(Owner(), "Write me a sonnet")["answer"] == "Hi." and len(model.sent) == 1


def test_a_follow_up_is_labelled_with_the_last_answer(model):
    first = ask(Visitor(), "Price of Eevee?")
    ask(Visitor(), "the second one", history=first["messages"])
    request = model.sent[2][0][1]["content"]
    assert "Hi." in request and "the second one" in request


def test_visitors_get_the_topic_rule_too(model):
    ask(Visitor(), "hi")
    assert loop.PUBLIC_RULES in model.sent[1][0][0]["content"]
    ask(Owner(), "hi")
    assert loop.PUBLIC_RULES not in model.sent[2][0][0]["content"]
