"""Grader tests with made-up answers."""
from evals.cases import CASES
from evals.grade import grade, has_money, has_text


def run(answer, tools=("get_card_price",), stopped="answered"):
    return {"answer": answer, "stopped": stopped, "tools_used": list(tools)}


CASE = {"tools": ["get_card_price"]}


def test_money_and_text_matching():
    assert has_money("It is **$1,234.50** now", 1234.5) and has_money("down $4.70", -4.7)
    assert not has_money("$1,234", 1300)
    assert has_money("the price is 7.52 today", 7.52) and not has_money("up 7.52%", 7.52)
    assert has_text("You are missing **39** cards", "39") and has_text("12,345 cards", "12345")
    assert not has_text("worth $39.00", "39") and not has_text("139 cards", "39") and not has_text("39.5%", "39")
    assert has_text("up 5.5%.", "5.5")


def test_grade():
    exp = {"money": [[10.0]], "text": [["Foo"]]}
    assert grade(CASE, exp, run("Foo is $10.00")) == []
    assert grade(CASE, exp, run("Foo is $11.00")) == ["missing_amount:10.00"]
    assert grade(CASE, exp, run("Foo is $10", tools=())) == ["wrong_or_no_tool"]
    assert grade(CASE, exp, run("x", stopped="unverified")) == ["unverified"]


def test_grade_ask_and_notfound():
    ask, nf = {"kind": "ask"}, {"kind": "notfound"}
    assert grade({"tools": []}, ask, run("Which set is it from?")) == []
    assert "gave_price_instead_of_asking" in grade({"tools": []}, ask, run("It is $5. Which one?"))
    assert grade({"tools": []}, nf, run("I could not find that card.")) == []
    assert grade({"tools": []}, nf, run("It is $5.")) == ["did_not_say_not_found"]


def test_cases_well_formed():
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids)) and 20 <= len(ids) <= 40
    assert all(c["questions"] for c in CASES)


def test_written_dates_and_not_included_count():
    assert has_text("It was released on December 16, 2000.", "December 16 2000")
    nf = {"kind": "notfound"}
    assert grade({"tools": []}, nf, run("The Base Set does not include a card named Testmon.")) == []
