"""show_chart: values must come from tool results. Fake model and fake tools; all figures are made up."""
import json

import pytest

from collection_agent import chart, loop
from collection_agent.choice import market_only
from tests.test_guard import FakeResponse, say


def tool(result):
    return {"role": "tool", "content": json.dumps(result)}


def test_numbers_in_tool_results_only():
    msgs = [{"role": "user", "content": "chart 999"}, say("about 888"), tool({"cards": 1200, "price": 3.25}),
            tool({"filters": "generation 2", "cards": -40})]
    assert chart.numbers_in(msgs) == {1200, 3.25, 2, 40}


def test_good_chart():
    drawing, err = chart.check({"title": "Cards per generation", "labels": ["Gen 1", "Gen 2"], "values": [1200, "1,500"]},
                               {1200, 1500}, set())
    assert err is None and drawing == {"kind": "bar", "title": "Cards per generation", "unit": "count",
                                       "labels": ["Gen 1", "Gen 2"], "values": [1200, 1500]}


@pytest.mark.parametrize("kind", chart.KINDS)
def test_each_kind_charts_the_same_numbers(kind):
    drawing, err = chart.check({"kind": kind, "title": "x", "labels": ["a", "b"], "values": [1200, 1500]}, {1200, 1500}, set())
    assert err is None and drawing["kind"] == kind and drawing["values"] == [1200, 1500]


def test_json_string_arguments_and_rounded_dollars():
    args = json.dumps({"title": "Value", "labels": ["Jungle"], "values": [7737], "unit": "usd"})
    assert chart.check(args, set(), {7737.12})[0]["values"] == [7737]


@pytest.mark.parametrize("args, says", [
    ({"title": "x", "labels": ["a", "b"], "values": [1200, 9999]}, "for: b"),                # made up
    ({"title": "x", "labels": ["a"], "values": [2700]}, "for: a"),                           # added up
    ({"title": "x", "labels": ["a"], "values": [5], "unit": "usd"}, "for: a"),               # a count isn't money
    ({"title": "x", "labels": ["a", "b"], "values": [5]}, "same length"),
    ({"title": "", "labels": ["a"], "values": [5]}, "title"),
    ({"title": "x", "labels": ["a"], "values": [True]}, "number"),
    ({"title": "x", "labels": ["a"] * 26, "values": [5] * 26}, "At most"),
    ({"title": "x", "labels": ["a"], "values": [5], "unit": "pie"}, "unit"),
    ({"title": "Cards owned", "labels": ["a"], "values": [3.25]}, "whole numbers"),          # dollars charted as a count
    ({"title": "Number of cards per set", "labels": ["a"], "values": [3.25], "unit": "usd"}, "how many"),
    ({"title": "x", "labels": ["a"], "values": [5], "kind": "radar"}, "kind"),
    ({"title": "x", "labels": ["a", "b"], "values": [1200, 9999], "kind": "pie"}, "for: b"),  # same check for every kind
    ({"title": "x", "labels": ["a"] * 13, "values": [5] * 13, "kind": "pie"}, "slices"),
    ({"title": "x", "labels": ["a", "b"], "values": [5, -5], "kind": "pie"}, "negative"),
])
def test_bad_chart(args, says):
    drawing, err = chart.check(args, {1200, 1500, 5}, {3.25})
    assert drawing is None and says in err["error"]


def show(values, labels=("Gen 1", "Gen 2")):
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "show_chart", "arguments": {
        "title": "Cards per generation", "labels": list(labels), "values": values}}}]}


COUNT = {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "count_cards", "arguments": {}}}]}


@pytest.fixture
def run(monkeypatch, tmp_path):
    def _run(replies, **kw):
        it, sent = iter(replies), []
        monkeypatch.setattr(loop, "LOG_DIR", tmp_path)
        monkeypatch.setattr(loop.httpx, "post", lambda url, json, **k: sent.append(json) or FakeResponse(next(it)))
        monkeypatch.setattr(loop, "call_tool", lambda ctx, n, a: {"generation 1": {"cards": 1200}, "generation 2": {"cards": 1500}})
        return loop.run_agent(None, "Bar chart of cards per generation", model="fake", **kw), sent
    return _run


def test_chart_is_drawn(run):
    r, sent = run([COUNT, show([1200, 1500]), say("Gen 2 has the most.")], charts=True)
    assert r["charts"] == [{"kind": "bar", "title": "Cards per generation", "unit": "count", "labels": ["Gen 1", "Gen 2"],
                            "values": [1200, 1500]}]
    assert r["tool_calls"] == 1 and r["answer"] == "Gen 2 has the most."
    assert "show_chart" in sent[0]["messages"][0]["content"] and "can only reply in text" not in sent[0]["messages"][0]["content"]
    assert any(s["function"]["name"] == "show_chart" for s in sent[0]["tools"])


def test_invented_values_are_sent_back(run):
    r, sent = run([show([1200, 1600]), COUNT, show([1200, 1500]), say("Here it is.")], charts=True)
    replies = [json.loads(m["content"]) for m in r["messages"] if m["role"] == "tool" and m["tool_name"] == "show_chart"]
    assert "Gen 2" in replies[0]["error"] and replies[1] == {"kind": "bar", **chart.SHOWN} and len(r["charts"]) == 1


def test_same_numbers_again_as_another_kind(run):
    first, _ = run([COUNT, show([1200, 1500]), say("Gen 2 has the most.")], charts=True)
    pie = show([1200, 1500])
    pie["tool_calls"][0]["function"]["arguments"]["kind"] = "pie"
    r, _ = run([pie, say("Here it is as a pie.")], history=first["messages"], charts=True)      # no new lookup
    assert r["tool_calls"] == 0 and r["charts"][0]["kind"] == "pie" and r["charts"][0]["values"] == [1200, 1500]


def test_no_chart_unless_the_caller_draws_them(run):
    r, sent = run([COUNT, show([1200, 1500]), say("Gen 1 1200, Gen 2 1500.")])
    assert r["charts"] == [] and "can only reply in text" in sent[0]["messages"][0]["content"]
    assert not any(s["function"]["name"] == "show_chart" for s in sent[0]["tools"])


def test_no_chart_when_the_answer_is_withheld(run):
    r, _ = run([COUNT, show([1200, 1500]), say("Worth $5."), say("Worth $6.")], charts=True)
    assert r["stopped"] == "unverified" and r["charts"] == []


def test_chart_from_an_earlier_turn(run):
    first, _ = run([COUNT, say("Gen 1 1200, Gen 2 1500.")], charts=True)
    r, _ = run([show([1200, 1500]), say("Charted.")], history=first["messages"], charts=True)
    assert len(r["charts"]) == 1


@pytest.mark.parametrize("answer, tidied", [
    ("Gen 9 has the most.\n\nThe chart is displayed above.", "Gen 9 has the most."),
    ("Here it is:\n\n![Cards](https://example.com/chart.png)\n\nGen 9 has the most.", "Here it is:\n\nGen 9 has the most."),
    ("The bar chart below shows cards per generation. Gen 9 has 1500.", "The bar chart shows cards per generation. Gen 9 has 1500."),
    ("- Gen 1: 1200\n- Gen 2: 1500\n\nThe bar chart above visually represents these counts.",
     "- Gen 1: 1200\n- Gen 2: 1500\n\nThe bar chart visually represents these counts."),
    ("Gen 2 has the most (see the chart above, 1500 cards).", "Gen 2 has the most (see the chart, 1500 cards)."),
    ("A bar chart showing these values is displayed below.", "Here is the chart."),
    ("Prices are listed below. The chart covers 2 sets.", "Prices are listed below. The chart covers 2 sets."),
])
def test_tidy(answer, tidied):
    assert chart.tidy(answer) == tidied


def test_where_the_chart_is_comes_out_of_the_answer(run):
    r, _ = run([COUNT, show([1200, 1500]), say("Gen 2 has the most. The chart is displayed above.")], charts=True)
    assert r["answer"] == "Gen 2 has the most." and r["messages"][-1]["content"] == "Gen 2 has the most."
    r, _ = run([COUNT, say("Gen 2 has the most. The chart is displayed above.")], charts=True)
    assert r["answer"].endswith("above.")                         # left alone when there's no chart


CARD = {"name": "Fakemon", "number": "1/2", "printing": "Holofoil",
        "points": [{"date": f"2026-01-{d:02}", "market": d + 0.5} for d in range(1, 32)]}
MINE = {"points": [{"date": "2026-01-01", "value_usd": 10.0, "cards_priced": 2}, {"date": "2026-02-01", "value_usd": 12.0, "cards_priced": 2}]}


def call(name, **args):
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]}


@pytest.fixture
def run_history(monkeypatch, tmp_path):
    def _run(replies, **kw):
        it, sent = iter(replies), []
        monkeypatch.setattr(loop, "LOG_DIR", tmp_path)
        monkeypatch.setattr(loop.httpx, "post", lambda url, json, **k: sent.append(json) or FakeResponse(next(it)))
        monkeypatch.setattr(loop, "call_tool", lambda ctx, n, a: CARD if n == "card_price_history" else MINE)
        monkeypatch.setattr(loop, "needs_choice", lambda *a: None)
        return loop.run_agent(None, "Chart it", model="fake", **{"charts": True, **kw}), sent
    return _run


def test_a_history_is_drawn_whole_from_the_lookup(run_history):
    """31 points, more than the model may type, with the title and values from the tool."""
    r, _ = run_history([call("card_price_history", product_id=1), call("show_chart", title="Wrong card", history="h1"), say("Up.")])
    [c] = r["charts"]
    assert (c["kind"], c["unit"], c["title"]) == ("line", "usd", "Fakemon 1/2, Holofoil: market price")
    assert len(c["values"]) == 31 and c["labels"][0] == "2026-01-01" and c["values"][-1] == 31.5


def test_each_history_has_its_own_id_even_in_later_turns(run_history):
    first, _ = run_history([call("card_price_history", product_id=1), call("collection_value_history"), say("Looked up.")])
    r, _ = run_history([call("collection_value_history"), call("show_chart", title="x", history="h2", kind="bar"),
                        call("show_chart", title="x", history="h1"), say("Here.")], history=first["messages"])
    assert set(chart.histories(r["messages"])) == {"h1", "h2", "h3"}
    assert [(c["title"], c["kind"]) for c in r["charts"]] == [("Value of your cards", "bar"), ("Fakemon 1/2, Holofoil: market price", "line")]


def test_an_unknown_history_is_sent_back(run_history):
    r, _ = run_history([call("show_chart", title="x", history="h1"), call("card_price_history", product_id=1),
                        call("show_chart", title="x", history="h9"), say("Sorry.")])
    errors = [json.loads(m["content"])["error"] for m in r["messages"] if m["role"] == "tool" and m["tool_name"] == "show_chart"]
    assert "Look up the history first" in errors[0] and "Use one of: h1" in errors[1] and r["charts"] == []


def test_days_without_a_price_are_left_out():
    past = {"h1": {**CARD, "points": [{"date": "2026-01-01", "market": None}, {"date": "2026-01-02", "market": 2.0}, {"date": "2026-01-03", "market": 3.0}]}}
    assert chart.check({"history": "h1"}, set(), set(), past)[0]["values"] == [2.0, 3.0]
    past["h1"]["points"] = past["h1"]["points"][:2]
    assert "fewer than two" in chart.check({"history": "h1"}, set(), set(), past)[1]["error"]


def test_history_charts_are_offered_only_with_history_and_a_page(run_history):
    assert "history" not in chart.spec(False)["function"]["parameters"]["properties"]
    assert "history" not in chart.SPEC["function"]["parameters"]["properties"]      # the original isn't changed
    r, _ = run_history([call("card_price_history", product_id=1), say("Up.")], charts=False)
    assert "chart_id" not in str(r["messages"])


def test_bars_if_the_user_asked_for_bars():
    def kind(question, **args):
        return chart.check({"history": "h1", **args}, set(), set(), {"h1": CARD}, question)[0]["kind"]
    assert kind("Bar graph of Fakemon's price", kind="line") == "bar" and kind("show it as bars") == "bar"
    assert kind("graph Fakemon") == "line" and kind("Barboach price chart", kind="line") == "line"


@pytest.mark.parametrize("question, args, kept", [
    ("highest price of Fakemon last year?", {"product_id": 1, "price_types": "market,high"}, {"product_id": 1}),
    ("highest price of Fakemon last year?", '{"product_id": 1, "price_types": "high"}', {"product_id": 1}),       # as Bedrock sends it
    ("highest listing price of Fakemon?", {"product_id": 1, "price_types": "high"}, {"product_id": 1, "price_types": "high"}),
    ("what were sellers asking last year", {"product_id": 1, "price_types": "low"}, {"product_id": 1, "price_types": "low"}),
    ("highest price?", "not json", "not json"),
])
def test_history_is_market_prices_unless_asked_about_listings(question, args, kept):
    assert market_only(question, "card_price_history", args) == kept
    assert market_only(question, "get_card_price", args) == args
