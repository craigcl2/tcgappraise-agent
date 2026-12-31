"""One website user must never see another's cards.

Runs on a throwaway PostgreSQL server (initdb in a temp folder) with made-up data; the real database
is never touched. Every check runs twice: as a superuser, where only the code's user filter protects
the rows, and as app_reader, where row-level security applies too.
"""
import glob
import shutil
import socket
import subprocess
from dataclasses import replace
from pathlib import Path

import psycopg
import pytest

from collection_agent.tools.catalog import Catalog
from collection_agent.tools.context import ToolContext
from collection_agent.tools.registry import NO_COLLECTION, NO_HISTORY, call_tool
from collection_agent.tools.scope import Scope

ROOT = Path(__file__).resolve().parent.parent
A = "00000000-0000-0000-0000-00000000000a"
B = "00000000-0000-0000-0000-00000000000b"
NOBODY = "00000000-0000-0000-0000-00000000000c"


def _binary(name):
    found = shutil.which(name)
    if found:
        return found
    hits = sorted(glob.glob(rf"C:\Program Files\PostgreSQL\*\bin\{name}.exe"))
    return hits[-1] if hits else None


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    initdb, pg_ctl = _binary("initdb"), _binary("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.skip("PostgreSQL server binaries not found")
    base = tmp_path_factory.mktemp("pg")
    data = base / "data"
    quiet = dict(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=120)
    subprocess.run([initdb, "-D", str(data), "-U", "postgres", "-A", "trust", "-E", "UTF8", "--no-sync"], **quiet)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    subprocess.run([pg_ctl, "-D", str(data), "-o", f"-p {port} -h 127.0.0.1", "-l", str(base / "log"), "-w", "start"], **quiet)
    url = f"postgresql://postgres@127.0.0.1:{port}/postgres"
    try:
        with psycopg.connect(url, autocommit=True) as c:
            c.execute((ROOT / "tests" / "fake_catalog.sql").read_text(encoding="utf-8"))
            c.execute((ROOT / "collection_agent" / "sql" / "app_schema.sql").read_text(encoding="utf-8"))
            for user, key, pid, qty in [(A, "k1", 1, 1), (A, "k2", 2, 2), (B, "k1", 4, 1), (B, "k2", 3, 1)]:
                # A and B deliberately reuse the same card keys: a join that ignored user_id would mix them.
                c.execute("insert into app.holdings values (%s, %s, 'Have', %s)", (user, key, qty))
                c.execute("insert into app.card_matches values (%s, %s, 'Have', %s, 10, 'high')", (user, key, pid))
        yield url
    finally:
        subprocess.run([pg_ctl, "-D", str(data), "-m", "immediate", "stop"], **quiet)


@pytest.fixture(params=["code filter only", "with row-level security"])
def open_ctx(server, request):
    conns = []

    def _open(user_id):
        conn = psycopg.connect(server, autocommit=True)
        conns.append(conn)
        catalog = Catalog.from_connection(conn)
        if request.param == "with row-level security":
            conn.execute("set role app_reader")
        return ToolContext(conn, catalog, Scope.for_user(user_id))

    yield _open
    for c in conns:
        c.close()


def with_history(ctx):
    """History is off for website users; the history tools must still be per-user wherever it is on."""
    return replace(ctx, scope=replace(ctx.scope, current_only=False))


def names(result):
    return sorted(c["name"] for c in result["cards"])


@pytest.mark.parametrize("user,value,cards", [(A, 50.0, ["Alphamon", "Betamon"]),
                                              (B, 1030.0, ["Deltamon", "Gammamon"])])
def test_each_user_sees_only_their_own(open_ctx, user, value, cards):
    ctx = open_ctx(user)
    v = call_tool(ctx, "get_collection_value", {"breakdown": "set"})
    assert v["market_value_usd"] == value and sum(b["value_usd"] for b in v["sets_worth_most"]) == value
    listed = call_tool(ctx, "owned_cards", {"limit": 50})
    assert names(listed) == cards
    assert listed["listed_cards_total_value_usd"] == value          # the tool adds them up, not the model
    assert names(call_tool(ctx, "owned_cards", {"direction": "lowest", "sort_by": "total_value"})) == cards


def test_without_a_collection(open_ctx):
    """Their own cards: told to upload, not shown $0. Everything else works."""
    ctx = open_ctx(NOBODY)
    for name in ("get_collection_value", "owned_cards"):
        assert call_tool(ctx, name, {}) == {"error": NO_COLLECTION}
    assert names(call_tool(ctx, "rank_all_cards", {})) == ["Alphamon", "Betamon", "Deltamon", "Gammamon"]
    assert call_tool(ctx, "missing_cards", {"set": "Test Set A"})["missing"] == 3


def test_missing_cards_is_per_user(open_ctx):
    a = call_tool(open_ctx(A), "missing_cards", {"set": "Test Set A"})
    b = call_tool(open_ctx(B), "missing_cards", {"set": "Test Set A"})
    assert names(a) == ["Gammamon"] and a["missing_total_cost_usd"] == 30
    assert names(b) == ["Alphamon", "Betamon"] and b["missing_total_cost_usd"] == 30


def test_history_tools_are_scoped_too(open_ctx):
    ctx = with_history(open_ctx(A))
    h = call_tool(ctx, "collection_value_history", {"days": 31})
    assert (h["start_value_usd"], h["end_value_usd"]) == (25.0, 50.0)
    assert {m["name"] for m in call_tool(ctx, "top_movers", {})["movers"]} == {"Alphamon", "Betamon"}


def test_tool_arguments_cannot_change_the_user(open_ctx):
    r = call_tool(open_ctx(A), "owned_cards", {"user_id": B})
    assert r["ignored_arguments"] == ["user_id"] and names(r) == ["Alphamon", "Betamon"]


def test_user_setting_does_not_outlive_the_call(open_ctx):
    ctx = open_ctx(A)
    call_tool(ctx, "owned_cards", {})
    assert ctx.conn.execute("select coalesce(current_setting('app.user_id', true), '')").fetchone()[0] == ""


@pytest.mark.parametrize("bad", ["", "1 or 1=1", "x'; drop table app.holdings; --", None])
def test_user_id_must_be_a_uuid(bad):
    with pytest.raises(ValueError):
        Scope.for_user(bad)


def test_row_level_security_alone_holds(server):
    """If code ever forgot its user filter, the database would still show only the current user's rows."""
    with psycopg.connect(server, autocommit=True) as c:
        c.execute("set role app_reader")
        count = "select count(*), count(distinct user_id) from app.holdings"
        assert c.execute(count).fetchone() == (0, 0)                      # no user set: nothing
        with c.transaction():
            c.execute("select set_config('app.user_id', %s, true)", (A,))
            assert c.execute(count).fetchone() == (2, 1)
            assert c.execute("select count(*) from app.card_matches where user_id = %s", (B,)).fetchone()[0] == 0
        assert c.execute(count).fetchone() == (0, 0)


@pytest.mark.parametrize("sql", ["insert into app.holdings values ('00000000-0000-0000-0000-00000000000a','z','Have',1)",
                                 "delete from app.holdings", "select * from collection.holdings"])
def test_reader_role_cannot_write_or_read_local_tables(server, sql):
    with psycopg.connect(server, autocommit=True) as c:
        c.execute("set role app_reader")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql)


def test_history_starts_before_a_missing_day(open_ctx):
    """The fake data has prices on Jan 1 and Feb 1 only. 28 days before Feb 1 has none, so start at Jan 1."""
    ctx = with_history(open_ctx(A))
    h = call_tool(ctx, "collection_value_history", {"days": 28})
    assert (h["period"], h["change_usd"]) == ("2026-01-01 to 2026-02-01", 25.0)
    c = call_tool(ctx, "card_price_history", {"product_id": 1, "days": 28})
    assert c["period"] == "2026-01-01 to 2026-02-01" and c["summary"]["market"]["change"] == 5


def test_website_users_get_no_history(open_ctx):
    ctx = open_ctx(A)
    assert ctx.scope.current_only and not Scope.local().current_only
    for name, args in [("collection_value_history", {}), ("card_price_history", {"product_id": 1}), ("top_movers", {})]:
        assert call_tool(ctx, name, args) == {"error": NO_HISTORY}
    for name, args in [("get_card_price", {"product_id": 1}), ("get_collection_value", {})]:
        assert "error" not in call_tool(ctx, name, args)
        assert NO_HISTORY in call_tool(ctx, name, {**args, "date": "2020-01-01"})["error"]
    assert "history" not in call_tool(ctx, "nope", {})["error"]
