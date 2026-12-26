"""Catalog-wide tools against made-up cards, sets and dates, on the throwaway server from test_isolation."""
import psycopg
import pytest

from collection_agent import loop
from collection_agent.tools import glossary
from collection_agent.tools.catalog import Catalog
from collection_agent.tools.context import ToolContext
from collection_agent.tools.registry import call_tool
from collection_agent.tools.scope import Scope
from tests.test_isolation import NOBODY, server  # noqa: F401


@pytest.fixture
def ctx(server):  # noqa: F811
    with psycopg.connect(server) as conn:                         # rolled back at the end
        conn.execute("insert into tcgplayer.sets values (3, 'Future Set', 'FUT', 3, current_date + 30)")
        for i in range(4, 8):                                     # four sets on one day: a placeholder date
            conn.execute("insert into tcgplayer.sets values (%s, %s, null, 3, current_date - 1)", (i, f"Old Set {i}"))
        conn.execute("insert into tcgplayer.cards values (5, 2, 'Code Card - Pack', null, 'Code Card'), "
                     "(6, 2, 'Alphamon Star', '9/9', 'Secret Rare'), (7, 2, 'Alphamon Gold', '10/9', 'Secret Rare')")
        conn.execute("insert into tcgplayer.printings values (11, '1st Edition')")
        conn.execute("insert into tcgplayer.prices (product_id, printing_id, price_date, market_price, low_price) values "
                     "(5, 10, '2026-02-01', 9999, 1), (1, 11, '2026-02-01', 70, 60), "
                     "(6, 10, '2026-02-01', null, 5000), (7, 10, '2026-02-01', null, 2)")
        yield ToolContext(conn, Catalog.from_connection(conn), Scope.for_user(NOBODY))
        conn.rollback()


def test_ranking(ctx):
    r = call_tool(ctx, "rank_all_cards", {"limit": 2})
    assert [(c["name"], c["price_usd"]) for c in r["cards"]] == [("Deltamon", 1000.0), ("Alphamon", 70.0)]   # one row per card, no codes
    assert [(c["name"], c["cheapest_listing_usd"]) for c in r["too_rarely_sold_to_rank"]] == [("Alphamon Star", 5000.0)]
    assert r["cards_ranked"] == 4 and r["cards_without_a_market_price"] == 2
    low = call_tool(ctx, "rank_all_cards", {"direction": "lowest", "limit": 1})
    assert (low["cards"][0]["name"], low["cards"][0]["price_usd"]) == ("Alphamon", 10.0)       # its cheaper printing
    assert "too_rarely_sold_to_rank" not in low


def test_ranking_filters(ctx):
    def found(**args):
        return [c["name"] for c in call_tool(ctx, "rank_all_cards", args)["cards"]]
    assert found(set="Test Set A") == ["Alphamon", "Gammamon", "Betamon"]
    assert found(generation=2) == ["Deltamon"] and found(name="ALPHA") == ["Alphamon"]
    assert found(rarity="secret rare") == []                      # matches, but none has a market price
    assert "rarities" in call_tool(ctx, "rank_all_cards", {"rarity": "shiny gold"})
    assert "error" in call_tool(ctx, "rank_all_cards", {"name": "%"})        # a wildcard is just text
    assert "did_you_mean" in call_tool(ctx, "rank_all_cards", {"set": "Tst Set A"})


def test_counts(ctx):
    r = call_tool(ctx, "count_cards", {})
    assert (r["cards"], r["sets"], r["upcoming_sets_not_counted"]) == (6, 6, 1)
    assert call_tool(ctx, "count_cards", {"name": "alphamon"})["cards"] == 3
    assert call_tool(ctx, "count_cards", {"generation": 3})["sets"] == 4
    per = call_tool(ctx, "count_cards", {"by_generation": True})["by_generation"]
    assert per == [{"generation": g, "label": f"Generation {g}", "cards": call_tool(ctx, "count_cards", {"generation": g})["cards"]} for g in (1, 2)]
    assert sum(p["cards"] for p in per) == 6


def test_sets_by_date(ctx):
    r = call_tool(ctx, "list_sets", {})
    assert r["sets"][0]["name"] == "Future Set" and "upcoming" in r["sets"][0]["status"]
    assert r["newest_released_set"]["name"] == "Test Set B"       # not the four with the placeholder date
    assert r["released_sets_in_total"] == 6
    old = call_tool(ctx, "list_sets", {"text": "Old Set 4"})["sets"][0]
    assert (old["release_date"], old["status"]) == ("unknown", "released")
    assert call_tool(ctx, "list_sets", {"generation": 1})["sets_matched"] == 1


@pytest.mark.parametrize("asked,term", [("Shadowless", "shadowless"), ("shadowles", "shadowless"), ("first edition", "1st edition"),
                                        ("rev holo", "reverse holofoil"), ("PSA 10", "grading"), ("NM", "condition")])
def test_glossary(ctx, asked, term):
    assert call_tool(ctx, "explain_term", {"term": asked})["term"] == term


def test_glossary_admits_what_it_lacks(ctx):
    assert "not in the glossary" in call_tool(ctx, "explain_term", {"term": "flux capacitor"})["error"]


def test_every_picture_belongs_to_a_term():
    terms = {t for t, _, _ in glossary.TERMS}
    assert set(glossary.PICTURES) <= terms and glossary.pictures("grading") == []
    for p in (p for t in terms for p in glossary.pictures(t)):
        assert p["name"] and p["note"] and p["image"].startswith("https://tcgplayer-cdn.tcgplayer.com/product/")


def test_terms_looked_up_are_reported(ctx, monkeypatch, tmp_path):
    """For the page's pictures. The model itself is sent the meaning only."""
    calls = [{"function": {"name": "explain_term", "arguments": {"term": t}}} for t in ("shadowles", "shadowless", "nonsense")]
    replies = iter([{"content": "ON"}, {"role": "assistant", "content": "", "tool_calls": calls},   # the topic check is first
                    {"role": "assistant", "content": "No shadow."}])
    sent = []
    monkeypatch.setattr(loop, "LOG_DIR", tmp_path)
    monkeypatch.setattr(loop, "_ask_model", lambda model, messages, *a: sent.append(str(messages)) or next(replies))
    assert loop.run_agent(ctx, "What does shadowless mean?")["terms"] == ["shadowless"]
    assert "No shadow beside" not in sent[-1] and "tcgplayer-cdn" not in sent[-1]
