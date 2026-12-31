"""Collection tools: value, value history, top movers, missing cards. Read-only."""
import datetime as dt

from .db import CONFIDENT, money, owned_positions, resolve_date, unpack
from .lookup import resolve_set
from .prices import _sample

BASIS = ("Value = cards I own now x that day's TCGplayer market price (confident matches only). "
         "Excludes duplicate copies and sealed. Past values use today's holdings, not what I owned then.")
PERIODS = {"week": 7, "month": 30, "quarter": 90, "half_year": 182, "year": 365}

# Why owned cards are left out of the value. Plain names: "low" once read as "low-priced" when it means low confidence.
REASONS = {"unmatched": "unmatched", "low": "low_confidence_match", "approximate": "approximate_match",
           "no_printing": "no_matching_printing", "no_price_that_day": "no_price_that_day"}
REASONS_NOTE = ("Cards not valued, by reason: unmatched = no card found; low_confidence_match and approximate_match = "
                "a match too uncertain to price; no_matching_printing = the card is known but not that printing; "
                "no_price_that_day = no TCGplayer price on that date. None means a low price.")
GENERATION_NOTES = {0: "miscellaneous cards", 10: "Mega Evolution"}


def generation_label(n) -> str:
    return f"Generation {n}" + (f" ({GENERATION_NOTES[n]})" if n in GENERATION_NOTES else "")


MAX_SETS = 15                        # per list in a breakdown by set
_UNNEST = "unnest(%s::bigint[], %s::smallint[], %s::int[]) h(product_id, printing_id, q)"


def get_collection_value(ctx, date: str | None = None, breakdown: str | None = None) -> dict:
    conn = ctx.conn
    d, err = resolve_date(conn, date)
    if err:
        return {"error": err}
    if breakdown == "none":
        breakdown = None
    if breakdown not in (None, "", "generation", "set"):
        return {"error": "breakdown must be 'generation' or 'set'."}
    pos = owned_positions(ctx)
    args = unpack(pos)
    market, low, priced_q, priced_n = conn.execute(
        f"select sum(p.market_price*h.q), sum(p.low_price*h.q), sum(h.q) filter (where p.market_price is not null), "
        f"count(*) filter (where p.market_price is not null) from {_UNNEST} "
        "join tcgplayer.prices p on p.product_id=h.product_id and p.printing_id=h.printing_id and p.price_date=%s",
        (*args, d)).fetchone()
    status = dict(conn.execute(
        "select case when confidence = any(%s) and printing_id is not null and product_id is not null then 'valued' "
        "when confidence = any(%s) then 'no_printing' else coalesce(confidence, 'unmatched') end, sum(quantity)::int "
        f"from {ctx.scope.owned_sql()} own group by 1",
        (list(CONFIDENT), list(CONFIDENT))).fetchall())
    total = sum(status.values())
    out = {"as_of": str(d), "market_value_usd": money(market or 0), "low_value_usd": money(low or 0),
           "cards_owned": total, "cards_valued": int(priced_q or 0),
           "cards_not_valued": total - int(priced_q or 0),
           "not_valued_reasons": {REASONS.get(k, k): v for k, v in (
                                     {k: v for k, v in status.items() if k != "valued"} |
                                     ({"no_price_that_day": status.get("valued", 0) - int(priced_q or 0)}
                                      if status.get("valued", 0) - int(priced_q or 0) else {})).items()},
           "not_valued_note": REASONS_NOTE, "basis": BASIS}
    if breakdown:
        key = "s.generation" if breakdown == "generation" else "s.name"
        rows = conn.execute(
            f"select {key}, sum(p.market_price*h.q), sum(h.q) from {_UNNEST} "
            "join tcgplayer.prices p on p.product_id=h.product_id and p.printing_id=h.printing_id and p.price_date=%s "
            "join tcgplayer.cards c on c.product_id=h.product_id join tcgplayer.sets s on s.set_id=c.set_id "
            f"where p.market_price is not null group by 1 order by 2 desc", (*args, d)).fetchall()
        out["breakdown_by"] = breakdown
        if breakdown == "generation":
            out["breakdown"] = [{breakdown: r[0], "value_usd": money(r[1]), "cards": int(r[2]),
                                 "label": generation_label(r[0])} for r in rows]
        else:       # the sets worth the most are rarely the ones with the most cards, so each list has only its own figure
            most = sorted(rows, key=lambda r: (-r[2], r[0]))
            out["sets_worth_most"] = [{"set": r[0], "value_usd": money(r[1])} for r in rows[:MAX_SETS]]
            out["sets_with_most_cards"] = [{"set": r[0], "cards": int(r[2])} for r in most[:MAX_SETS]]
            if len(rows) > MAX_SETS:
                out["breakdown_note"] = (f"I own cards from {len(rows)} sets. sets_worth_most lists the {MAX_SETS} worth the most, "
                                         f"sets_with_most_cards the {MAX_SETS} with the most cards. Say so.")
    return out


def collection_value_history(ctx, days: int = 90, points: int = 30) -> dict:
    conn = ctx.conn
    try:
        days = min(max(int(days), 1), 1100)
        points = min(max(int(points), 2), 60)
    except (TypeError, ValueError):
        return {"error": "days and points must be numbers."}
    end, _ = resolve_date(conn, None)
    # If there is no price run exactly `days` ago, start from the one before it, as the other tools do.
    target = end - dt.timedelta(days=days)
    dates = [r[0] for r in conn.execute(
        "select distinct price_date from tcgplayer.import_runs where status='succeeded' and price_date <= %s "
        "and price_date >= coalesce((select max(price_date) from tcgplayer.import_runs "
        "where status='succeeded' and price_date <= %s), %s) order by 1", (end, target, target)).fetchall()]
    if len(dates) < 2:
        return {"error": "Not enough price days in that period."}
    sample = _sample(dates, points)
    rows = conn.execute(
        f"select p.price_date, sum(p.market_price*h.q), count(*) filter (where p.market_price is not null) "
        f"from {_UNNEST} join tcgplayer.prices p on p.product_id=h.product_id and p.printing_id=h.printing_id "
        "and p.price_date = any(%s::date[]) group by 1 order by 1", (*unpack(owned_positions(ctx)), sample)).fetchall()
    pts = [{"date": str(r[0]), "value_usd": money(r[1]), "cards_priced": r[2]} for r in rows]
    a, b = rows[0], rows[-1]
    lo = min(rows, key=lambda r: r[1]); hi = max(rows, key=lambda r: r[1])
    out = {"period": f"{a[0]} to {b[0]}", "start_value_usd": money(a[1]), "end_value_usd": money(b[1]),
           "change_usd": money(b[1] - a[1]), "change_pct": round(float(100 * (b[1] - a[1]) / a[1]), 1) if a[1] else None,
           "low": {"date": str(lo[0]), "value_usd": money(lo[1])}, "high": {"date": str(hi[0]), "value_usd": money(hi[1])},
           "points": pts, "basis": BASIS}
    if abs(a[2] - b[2]) > 0.01 * b[2]:
        out["coverage_note"] = (f"Cards with a price grew from {a[2]} to {b[2]} over the period (newer cards had no "
                                "price earlier), so part of the change is coverage, not price movement.")
    return out


def top_movers(ctx, period: str = "month", n: int = 10, direction: str = "gain",
               rank_by: str = "dollars", min_start_price: float = 1.0) -> dict:
    conn = ctx.conn
    if period not in PERIODS:
        return {"error": f"period must be one of {', '.join(PERIODS)}."}
    if direction not in ("gain", "loss"):
        return {"error": "direction must be 'gain' or 'loss'."}
    if rank_by not in ("dollars", "percent"):
        return {"error": "rank_by must be 'dollars' or 'percent'."}
    n = min(max(int(n), 1), 25)
    end, _ = resolve_date(conn, None)
    start, err = resolve_date(conn, end - dt.timedelta(days=PERIODS[period]))
    if err:
        return {"error": err}
    sign = "desc" if direction == "gain" else "asc"
    order = "total_change" if rank_by == "dollars" else "pct"
    rows = conn.execute(
        f"select c.product_id, c.name, c.number, s.name, pr.name, h.q, ps.market_price, pe.market_price, "
        f"(pe.market_price-ps.market_price)*h.q as total_change, (pe.market_price-ps.market_price)/ps.market_price as pct "
        f"from {_UNNEST} join tcgplayer.prices ps on ps.product_id=h.product_id and ps.printing_id=h.printing_id and ps.price_date=%s "
        "join tcgplayer.prices pe on pe.product_id=h.product_id and pe.printing_id=h.printing_id and pe.price_date=%s "
        "join tcgplayer.cards c on c.product_id=h.product_id join tcgplayer.sets s on s.set_id=c.set_id "
        "join tcgplayer.printings pr on pr.printing_id=h.printing_id "
        "where ps.market_price >= %s and pe.market_price is not null "
        f"order by {order} {sign}, c.product_id limit %s",
        (*unpack(owned_positions(ctx)), start, end, float(min_start_price), n)).fetchall()
    return {"period": f"{start} to {end}", "direction": direction, "ranked_by": rank_by,
            "min_start_price_usd": float(min_start_price),
            "movers": [{"product_id": r[0], "name": r[1], "number": r[2], "set": r[3], "printing": r[4],
                        "quantity": r[5], "start_price": money(r[6]), "end_price": money(r[7]),
                        "total_change_usd": money(r[8]), "change_pct": round(float(r[9]) * 100, 1)} for r in rows],
            "note": "Only owned cards priced on both dates; price type is market." + 
                    (" Percent ranking ignores cards under the minimum start price." if rank_by == "percent" else "")}


def missing_cards(ctx, set: str, limit: int = 20, sort_by: str = "price") -> dict:
    conn = ctx.conn
    if sort_by not in ("price", "number"):
        return {"error": "sort_by must be 'price' or 'number'."}
    ids, cands = resolve_set(ctx.catalog, set)
    if not ids:
        return {"error": f"Unknown set '{set}'.", "did_you_mean": cands}
    limit = min(max(int(limit), 1), 50)
    d, _ = resolve_date(conn, None)
    rows = conn.execute(
        "select c.product_id, c.name, c.number, c.rarity, x.pname, x.price, "
        f"exists (select 1 from {ctx.scope.owned_sql()} own "
        "        where own.product_id = c.product_id and own.confidence in ('manual','high','medium','low')) as owned "
        "from tcgplayer.cards c left join lateral (select pr.name as pname, p.market_price as price "
        "  from tcgplayer.prices p join tcgplayer.printings pr using (printing_id) "
        "  where p.product_id = c.product_id and p.price_date = %s and p.market_price is not null "
        "  order by (pr.name ilike '1st edition%%'), p.market_price limit 1) x on true "
        "where c.set_id = any(%s) and c.name not ilike '%%pattern%%'", (d, ids)).fetchall()
    if not rows:
        return {"error": "That set has no cards in the catalog."}
    miss = [r for r in rows if not r[6]]
    miss.sort(key=(lambda r: (-(float(r[5]) if r[5] is not None else -1), r[0])) if sort_by == "price"
              else (lambda r: (r[2] or "~", r[0])))
    priced = [r for r in miss if r[5] is not None]
    return {"set": [ctx.catalog.set_names[i] for i in ids], "as_of": str(d), "cards_in_set": len(rows),
            "owned": len(rows) - len(miss), "missing": len(miss),
            "missing_total_cost_usd": money(sum(r[5] for r in priced)), "missing_without_price": len(miss) - len(priced),
            "cards_listed": len(miss[:limit]),
            "listed_cards_cost_usd": money(sum(r[5] for r in miss[:limit] if r[5] is not None)),
            "cards": [{"product_id": r[0], "name": r[1], "number": r[2], "rarity": r[3], "cheapest_printing": r[4],
                       "price_usd": money(r[5])} for r in miss[:limit]],
            "note": "Cost = cheapest current market price per missing card (not 1st Edition unless that is all there is). "
                    "Pattern cards (Poke Ball / Master Ball) are not counted. Owned = any variant matched to the product."}


def owned_cards(ctx, sort_by: str = "price", direction: str = "highest", limit: int = 10, set: str | None = None) -> dict:
    """The user's cards ranked by current market price or total value, optionally within one set."""
    conn = ctx.conn
    if sort_by not in ("price", "total_value"):
        return {"error": "sort_by must be 'price' or 'total_value'."}
    if direction not in ("highest", "lowest"):
        return {"error": "direction must be 'highest' or 'lowest'."}
    limit = min(max(int(limit), 1), 50)
    ids = None
    if set:
        ids, cands = resolve_set(ctx.catalog, set)
        if not ids:
            return {"error": f"Unknown set '{set}'.", "did_you_mean": cands}
    d, _ = resolve_date(conn, None)
    column = "p.market_price" if sort_by == "price" else "p.market_price * o.q"
    order = "desc" if direction == "highest" else "asc"
    rows = conn.execute(
        "select c.product_id, c.name, c.number, s.name, pr.name, o.q, p.market_price, p.market_price * o.q, "
        "count(*) over () "
        f"from (select product_id, printing_id, sum(quantity)::int q from {ctx.scope.owned_sql()} own "
        "      where confidence = any(%s) and printing_id is not null and product_id is not null group by 1, 2) o "
        "join tcgplayer.prices p on p.product_id=o.product_id and p.printing_id=o.printing_id and p.price_date=%s "
        "join tcgplayer.cards c on c.product_id=o.product_id join tcgplayer.sets s on s.set_id=c.set_id "
        "join tcgplayer.printings pr on pr.printing_id=o.printing_id "
        "where p.market_price is not null and (%s::int[] is null or c.set_id = any(%s::int[])) "
        f"order by {column} {order}, c.product_id limit %s",
        (list(CONFIDENT), d, ids, ids, limit)).fetchall()
    return {"as_of": str(d), "ranked_by": sort_by, "direction": direction,
            "cards_ranked": rows[0][8] if rows else 0,
            "cards": [{"product_id": r[0], "name": r[1], "number": r[2], "set": r[3], "printing": r[4],
                       "quantity": r[5], "price_usd": money(r[6]), "total_value_usd": money(r[7])} for r in rows],
            # Models add up a list badly, and the dollar check rejects a sum no tool returned.
            "listed_cards_total_value_usd": money(sum(r[7] for r in rows)),
            "note": "Market prices; only cards with a confident match and a current price are ranked. "
                    "listed_cards_total_value_usd is the combined value (price x quantity) of the cards listed."}
