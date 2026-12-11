"""Guard and loop tests with a fake model and fake tools. All figures are made up."""
import pytest

from collection_agent import loop
from collection_agent.guard import extract_amounts, tool_amounts, unverified


def test_extract_amounts():
    vals = [v for _, v, _ in extract_amounts("Worth $1,234.56, up -$7 or USD 12 and 30 dollars; $2.5k. 5% of 102 cards")]
    assert vals == [1234.56, 7, 12, 30, 2500]


def test_tool_amounts_only_money_fields():
    r = {"product_id": 42, "number": "4/102", "cards_owned": 900, "change_pct": 5.5, "market_value_usd": 100.25,
         "summary": {"market": {"low": {"date": "x", "price": 3.5}, "change": -4.7}},
         "movers": [{"start_price": 1.0, "quantity": 2}]}
    assert tool_amounts(r) == {100.25, 3.5, 4.7, 1.0}


@pytest.mark.parametrize("text", ["$100.25", "about $100", "down $4.70", "-$4.70"])
def test_verified_with_rounding_and_sign(text):
    assert unverified(text, {100.25, 4.7}) == []


@pytest.mark.parametrize("text", ["$101", "$100.30", "$1,245.80", "$90"])
def test_unverified(text):
    assert unverified(text, {100.25}) == [text]


class FakeResponse:
    def __init__(self, msg):
        self.msg = msg

    def raise_for_status(self):
        pass

    def json(self):
        return {"message": self.msg}


def say(text):
    return {"role": "assistant", "content": text}


CALL = {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "get_collection_value", "arguments": {}}}]}


@pytest.fixture
def run(monkeypatch, tmp_path):
    def _run(replies, question="What is it worth?", **kw):
        it = iter(replies)
        monkeypatch.setattr(loop, "LOG_DIR", tmp_path)
        monkeypatch.setattr(loop.httpx, "post", lambda *a, **k: FakeResponse(next(it)))
        monkeypatch.setattr(loop, "call_tool", lambda ctx, n, a: {"market_value_usd": 500.0})
        return loop.run_agent(None, question, model="fake", **kw)
    return _run


def test_invented_figure_is_retried_then_fixed(run):
    r = run([say("It is worth $1,245.80."), CALL, say("It is worth $500.00.")])
    assert r["answer"] == "It is worth $500.00." and r["guard_rejections"] == 1 and r["stopped"] == "answered"
    text = str(r["messages"])
    assert "1,245.80" not in text and "draft contains" not in text      # history stays clean


def test_invented_twice_is_withheld(run):
    r = run([say("$1,245.80"), say("$1,245.80")])
    assert r["stopped"] == "unverified" and r["answer"] == loop.REFUSAL and r["unverified"] == ["$1,245.80"]
    assert "1,245.80" not in str(r["messages"])


def test_answer_without_money_passes(run):
    r = run([say("Which Charizard do you mean?")])
    assert r["guard_rejections"] == 0 and r["stopped"] == "answered"


def test_amount_from_question_and_earlier_turn_allowed(run):
    assert run([say("Not above $300.")], question="Is it above $300?")["guard_rejections"] == 0
    assert run([say("As before, $500.")], known_amounts={500.0})["guard_rejections"] == 0


TEXT_CALL = say('Let me try again. {"name": "search_cards", "parameters": {"q": "x"}}')


def test_text_tool_call_is_retried(run):
    r = run([TEXT_CALL, CALL, say("It is worth $500.")])
    assert r["text_tool_calls"] == 1 and r["stopped"] == "answered" and r["tools_used"] == ["get_collection_value"]


def test_text_tool_call_twice_gives_up(run):
    r = run([TEXT_CALL, TEXT_CALL])
    assert r["stopped"] == "text_tool_call" and r["answer"] == loop.TEXT_CALL_REFUSAL


def test_dropping_the_amount_without_a_lookup_is_withheld(run):
    r = run([say("Your best card is Foo at $2,000."), say("Your best card is Foo.")])
    assert r["stopped"] == "unverified" and r["answer"] == loop.REFUSAL
    assert "Foo" not in str(r["messages"])


def test_a_failed_tool_call_is_not_a_lookup(monkeypatch, tmp_path):
    monkeypatch.setattr(loop, "LOG_DIR", tmp_path)
    drafts = [say("Foo, $2,000."), CALL, say("It is Foo.")]
    it = iter(drafts)
    monkeypatch.setattr(loop.httpx, "post", lambda *a, **k: FakeResponse(next(it)))
    monkeypatch.setattr(loop, "call_tool", lambda ctx, n, a: {"error": "nope"})
    r = loop.run_agent(None, "Best card?", model="fake")
    assert r["stopped"] == "unverified"


def test_lookup_after_rejection_is_accepted_without_amounts(run):
    r = run([say("Foo, $2,000."), CALL, say("The lookup is done.")])
    assert r["stopped"] == "answered" and r["guard_rejections"] == 1


@pytest.mark.parametrize("model_can_think", [True, False])
def test_retry_without_lookup_uses_reasoning_if_the_model_has_it(monkeypatch, tmp_path, model_can_think):
    replies = iter([say("Foo, $2,000."), CALL, say("It is $500.")])
    asked = []

    def post(url, json, timeout):
        asked.append(json["think"])
        if json["think"] and not model_can_think:
            r = FakeResponse(None)
            r.status_code = 400
            return r
        return FakeResponse(next(replies))

    monkeypatch.setattr(loop, "LOG_DIR", tmp_path)
    monkeypatch.setattr(loop.httpx, "post", post)
    monkeypatch.setattr(loop, "call_tool", lambda ctx, n, a: {"market_value_usd": 500.0})
    r = loop.run_agent(None, "Best card?", model="fake")
    assert r["stopped"] == "answered" and asked[:2] == [False, True]
    assert asked[2:] == ([True] if model_can_think else [False, False])     # unsupported: resend without it
