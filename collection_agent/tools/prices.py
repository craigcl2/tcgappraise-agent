"""Single-card price tools."""
import datetime as dt
import math

from rapidfuzz import fuzz

from .db import PRICE_COLS, money, resolve_date
from .normalize import compact

MAX_POINTS = 31
_ALIASES = {"revholo": "reverseholofoil", "reverseholo": "reverseholofoil", "reverse": "reverseholofoil",
            "holo": "holofoil", "1st": "1stedition", "firstedition": "1stedition",
            "1stholo": "1steditionholofoil", "1steditionholo": "1steditionholofoil"}


def _card(conn, product_id):
    return conn.execute("select c.product_id, c.name, c.number, c.rarity, s.name from tcgplayer.cards c "
                        "join tcgplayer.sets s using (set_id) where c.product_id = %s", (product_id,)).fetchone()


def _printings(conn, product_id):
    """Printings that have prices for this card, most recently priced first."""
    return conn.execute("select pr.printing_id, pr.name, max(p.price_date) from tcgplayer.prices p "
                        "join tcgplayer.printings pr using (printing_id) where p.product_id = %s "
                        "group by 1, 2 order by 3 desc, 1", (product_id,)).fetchall()


def resolve_printing(available, text):
    """available: [(id, name, last_date)]. Returns (row or None)."""
    key = _ALIASES.get(compact(text), compact(text))
    # Some cards only exist as holos: "1st Edition" then means "1st Edition Holofoil".
    for k in (key, key + "holofoil"):
        for r in available:
            if compact(r[1]) == k:
                return r
    best = max(available, key=lambda r: fuzz.ratio(compact(r[1]), key), default=None)
    return best if best and fuzz.ratio(compact(best[1]), key) >= 80 else None


def _types(price_types):
    if price_types in (None, "", []):
        return ["market"]
    if isinstance(price_types, str):
        price_types = list(PRICE_COLS) if price_types == "all" else [t.strip() for t in price_types.split(",")]
    bad = [t for t in price_types if t not in PRICE_COLS]
    if bad:
        raise ValueError(f"Unknown price type {bad}. Use: {', '.join(PRICE_COLS)} or 'all'.")
    return list(price_types)


def get_card_price(ctx, product_id: int, printing: str | None = None, price_type: str | None = None,
                   date: str | None = None) -> dict:
    conn = ctx.conn
    card = _card(conn, product_id)
    if not card:
        return {"error": f"No card with product_id {product_id}. Use search_cards to find the id."}
    d, err = resolve_date(conn, date)
    if err:
        return {"error": err}
    try:
        types = _types(price_type if price_type != "all" else "all") if price_type else list(PRICE_COLS)
    except ValueError as e:
        return {"error": str(e)}
    avail = _printings(conn, product_id)
    if printing:
        pick = resolve_printing(avail, printing)
        if not pick:
            return {"error": f"No printing '{printing}' with prices for this card.", "available": [a[1] for a in avail]}
        avail = [pick]
    cols = ", ".join(f"p.{PRICE_COLS[t]}" for t in types)
    rows = conn.execute(
        f"select distinct on (p.printing_id) pr.name, p.price_date, {cols} from tcgplayer.prices p "
        "join tcgplayer.printings pr using (printing_id) where p.product_id = %s and p.printing_id = any(%s) "
        "and p.price_date between %s and %s order by p.printing_id, p.price_date desc",
        (product_id, [a[0] for a in avail], d - dt.timedelta(days=7), d)).fetchall()
    out = [{"printing": r[0], "price_date": str(r[1]), **{t: money(v) for t, v in zip(types, r[2:])}} for r in rows]
    res = {"product_id": card[0], "name": card[1], "number": card[2], "rarity": card[3], "set": card[4],
           "as_of": str(d), "prices_usd": out}
    if not out:
        res["note"] = "No price on or within 7 days before that date."
    return res


def _sample(dates: list, k: int) -> list:
    """At most k dates, evenly spread, always keeping the first and last."""
    if len(dates) <= k:
        return dates
    idx = sorted({round(i * (len(dates) - 1) / (k - 1)) for i in range(k)})
    return [dates[i] for i in idx]


def card_price_history(ctx, product_id: int, printing: str | None = None, days: int = 90,
                       price_types: str | list | None = None) -> dict:
    conn = ctx.conn
    card = _card(conn, product_id)
    if not card:
        return {"error": f"No card with product_id {product_id}. Use search_cards to find the id."}
    try:
        types = _types(price_types)
        if "market" not in types:                   # models ask for "high" when the question says "highest"
            types = ["market", *types]
        days = min(max(int(days), 1), 1100)
    except (ValueError, TypeError) as e:
        return {"error": str(e)}
    avail = _printings(conn, product_id)
    if not avail:
        return {"error": "This card has no price history."}
    pick = resolve_printing(avail, printing) if printing else avail[0]
    if not pick:
        return {"error": f"No printing '{printing}' with prices for this card.", "available": [a[1] for a in avail]}
    end, _ = resolve_date(conn, None)
    start = end - dt.timedelta(days=days)
    # No price exactly `days` ago: start from the last one up to a week earlier.
    start = conn.execute("select max(price_date) from tcgplayer.prices where product_id=%s and printing_id=%s "
                         "and price_date between %s and %s",
                         (product_id, pick[0], start - dt.timedelta(days=7), start)).fetchone()[0] or start
    cols = ", ".join(PRICE_COLS[t] for t in types)
    rows = conn.execute(f"select price_date, {cols} from tcgplayer.prices where product_id=%s and printing_id=%s "
                        "and price_date between %s and %s order by price_date", (product_id, pick[0], start, end)).fetchall()
    if not rows:
        return {"error": "No prices in that period.", "printing": pick[1]}
    pts = _sample(rows, MAX_POINTS)
    summary = {}
    for j, t in enumerate(types, start=1):
        vals = [(r[0], float(r[j])) for r in rows if r[j] is not None]
        if not vals:
            summary[t] = None
            continue
        first, last = vals[0], vals[-1]
        lo = min(vals, key=lambda v: v[1]); hi = max(vals, key=lambda v: v[1])
        summary[t] = {"first": {"date": str(first[0]), "price": round(first[1], 2)},
                      "last": {"date": str(last[0]), "price": round(last[1], 2)},
                      "change": round(last[1] - first[1], 2),
                      "change_pct": round(100 * (last[1] - first[1]) / first[1], 1) if first[1] else None,
                      "low": {"date": str(lo[0]), "price": round(lo[1], 2)},
                      "high": {"date": str(hi[0]), "price": round(hi[1], 2)}}
    out = {"product_id": card[0], "name": card[1], "number": card[2], "set": card[4], "printing": pick[1],
           "other_printings": [a[1] for a in avail if a[0] != pick[0]], "period": f"{rows[0][0]} to {rows[-1][0]}",
           "summary": summary,
           "points": [{"date": str(r[0]), **{t: money(v) for t, v in zip(types, r[1:])}} for r in pts]}
    if len(types) > 1:
        out["price_types_note"] = ("market is what the card was worth: for the highest or lowest it was worth use market's high and "
                                   "low. The other types are what sellers were asking.")
    if len(pts) < len(rows):
        out["note"] = f"{len(rows)} daily prices sampled down to {len(pts)} points."
    return out
