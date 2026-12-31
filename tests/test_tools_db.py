"""Integration tests against the real read-only database.

Expected values come from independent SQL in the test, never hard-coded, so no collection data
lives in the repo. Skipped when AGENT_DATABASE_URL is not set.
"""
import datetime as dt
import os

import pytest
from dotenv import load_dotenv

load_dotenv(".env")
pytestmark = pytest.mark.skipif(not os.environ.get("AGENT_DATABASE_URL"), reason="no database configured")

from collection_agent.tools import collection as C, lookup as L, prices as P  # noqa: E402
from collection_agent.tools.context import ToolContext  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    c = ToolContext.open()
    yield c
    c.conn.close()


def q1(ctx, sql, *a):
    return ctx.conn.execute(sql, a).fetchone()


def test_connection_is_read_only(ctx):
    with pytest.raises(Exception):
        ctx.conn.execute("create temp table t(a int)")


def test_value_matches_independent_sql(ctx):
    latest = q1(ctx, "select max(price_date) from tcgplayer.import_runs where status='succeeded'")[0]
    expected = q1(ctx, """select sum(p.market_price * h.quantity) from collection.holdings h
        join collection.card_matches m using (card_key, variant)
        join tcgplayer.prices p on p.product_id = m.product_id and p.printing_id = m.printing_id and p.price_date = %s
        where m.confidence in ('manual','high','medium')""", latest)[0]
    r = C.get_collection_value(ctx)
    assert r["as_of"] == str(latest)
    assert r["market_value_usd"] == pytest.approx(float(expected), abs=0.01)


def test_value_matches_downloaders_stored_valuation(ctx):
    d, v = q1(ctx, "select valuation_date, market_value from collection.valuations order by 1 desc limit 1")
    r = C.get_collection_value(ctx, date=str(d))
    assert r["market_value_usd"] == pytest.approx(float(v), abs=0.01)


def test_value_accounts_for_every_card(ctx):
    r = C.get_collection_value(ctx)
    total = q1(ctx, "select sum(quantity) from collection.holdings")[0]
    assert r["cards_owned"] == total
    assert r["cards_valued"] + sum(r["not_valued_reasons"].values()) == total


def test_sets_with_the_most_cards_are_their_own_list(ctx):
    r = C.get_collection_value(ctx, breakdown="set")
    counts = [b["cards"] for b in r["sets_with_most_cards"]]
    assert counts == sorted(counts, reverse=True) and len(counts) == C.MAX_SETS
    assert not any("cards" in b for b in r["sets_worth_most"])    # so a value list can't be charted as card counts


def test_value_breakdown_sums_to_total(ctx):
    r = C.get_collection_value(ctx, breakdown="generation")
    assert sum(b["value_usd"] for b in r["breakdown"]) == pytest.approx(r["market_value_usd"], abs=0.05)


def test_value_date_before_data_is_error(ctx):
    assert "error" in C.get_collection_value(ctx, date="2000-01-01")
    assert "error" in C.get_collection_value(ctx, date="not-a-date")


def test_value_history_endpoints_match_point_queries(ctx):
    h = C.collection_value_history(ctx, days=400, points=10)
    assert len(h["points"]) <= 10
    first = C.get_collection_value(ctx, date=h["points"][0]["date"])
    last = C.get_collection_value(ctx)
    assert h["start_value_usd"] == pytest.approx(first["market_value_usd"], abs=0.01)
    assert h["end_value_usd"] == pytest.approx(last["market_value_usd"], abs=0.01)
    assert h["change_usd"] == pytest.approx(h["end_value_usd"] - h["start_value_usd"], abs=0.01)


def test_top_movers_sorted_and_correct(ctx):
    r = C.top_movers(ctx, period="month", n=5, direction="gain")
    ch = [m["total_change_usd"] for m in r["movers"]]
    assert ch == sorted(ch, reverse=True) and len(ch) == 5 and all(c > 0 for c in ch)
    m = r["movers"][0]
    start, end = r["period"].split(" to ")
    px = lambda day: float(q1(ctx, "select market_price from tcgplayer.prices p join tcgplayer.printings pr using (printing_id) "
                              "where product_id=%s and pr.name=%s and price_date=%s", m["product_id"], m["printing"], day)[0])
    assert px(start) == pytest.approx(m["start_price"]) and px(end) == pytest.approx(m["end_price"])
    losses = C.top_movers(ctx, n=5, direction="loss")["movers"]
    assert all(x["total_change_usd"] < 0 for x in losses)


def test_top_movers_bad_args(ctx):
    assert "error" in C.top_movers(ctx, period="decade")
    assert "error" in C.top_movers(ctx, direction="sideways")


def test_missing_cards_consistent(ctx):
    sets = L.list_sets(ctx, "Fossil")["sets"]
    r = C.missing_cards(ctx, set=sets[0]["name"], limit=50)
    assert r["owned"] + r["missing"] == r["cards_in_set"]
    assert len(r["cards"]) <= min(50, r["missing"])
    assert "error" in C.missing_cards(ctx, set="Nonexistent Set Name")


def test_missing_cards_not_owned(ctx):
    # pick any set with something missing, then confirm none of the listed cards is held
    for s in L.list_sets(ctx, "Base Set", limit=3)["sets"] + L.list_sets(ctx, "Neo", limit=3)["sets"]:
        r = C.missing_cards(ctx, set=s["name"], limit=50)
        if r.get("cards"):
            for c in r["cards"]:
                owned = q1(ctx, "select count(*) from collection.card_matches m join collection.holdings h using (card_key, variant) "
                                "where m.product_id=%s and m.confidence in ('manual','high','medium','low')", c["product_id"])[0]
                assert owned == 0
            return
    pytest.skip("no set with missing cards found")


def test_card_price_and_history(ctx):
    pid = L.search_cards(ctx, "charizard 4/102 base set")["results"][0]["product_id"]
    p = P.get_card_price(ctx, pid)
    assert p["prices_usd"] and p["prices_usd"][0]["market"] > 0
    only = P.get_card_price(ctx, pid, price_type="low")
    assert set(only["prices_usd"][0]) == {"printing", "price_date", "low"}
    old = P.get_card_price(ctx, pid, date="2025-01-15")
    assert old["as_of"] <= "2025-01-15"
    h = P.card_price_history(ctx, pid, days=365)
    assert len(h["points"]) <= P.MAX_POINTS and h["points"][-1]["date"] == p["as_of"]
    assert h["points"][-1]["market"] == p["prices_usd"][0]["market"]
    assert "error" in P.get_card_price(ctx, 1)
    assert "error" in P.get_card_price(ctx, pid, printing="shiny gold")
    assert "error" in P.card_price_history(ctx, pid, price_types="average")


def test_list_sets(ctx):
    names = [s["name"] for s in L.list_sets(ctx, "brilliant stars")["sets"]]
    assert any("Brilliant Stars" in n for n in names)
    assert L.list_sets(ctx, "zzzzqqqq")["sets"] == []


def test_not_valued_reasons_have_plain_names_and_an_explanation(ctx):
    r = C.get_collection_value(ctx)
    assert set(r["not_valued_reasons"]) <= set(C.REASONS.values())
    assert "low" not in r["not_valued_reasons"] and "None means a low price" in r["not_valued_note"]


def test_generation_labels_name_the_odd_ones():
    assert C.generation_label(3) == "Generation 3"
    assert C.generation_label(10) == "Generation 10 (Mega Evolution)"
    assert C.generation_label(0) == "Generation 0 (miscellaneous cards)"
