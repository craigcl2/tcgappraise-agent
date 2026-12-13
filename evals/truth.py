"""Ground truth, computed with its own SQL (deliberately not through the tools being tested).

Nothing here stores results: expected values are computed at run time from the database.
"""
import datetime as dt

OWNED = """(select m.product_id, m.printing_id, sum(h.quantity) q from collection.holdings h
            join collection.card_matches m using (card_key, variant)
            where m.confidence in ('manual','high','medium') and m.printing_id is not null group by 1, 2) o"""


def one(conn, sql, *args):
    row = conn.execute(sql, args).fetchone()
    return row[0] if row and len(row) == 1 else row


def latest(conn):
    return one(conn, "select max(price_date) from tcgplayer.import_runs where status='succeeded'")


def day_on_or_before(conn, d):
    return one(conn, "select max(price_date) from tcgplayer.import_runs where status='succeeded' and price_date <= %s", d)


def days_ago(conn, n):
    return day_on_or_before(conn, latest(conn) - dt.timedelta(days=n))


def collection_value(conn, d):
    return float(one(conn, f"""select sum(p.market_price * o.q) from {OWNED} join tcgplayer.prices p
        on p.product_id=o.product_id and p.printing_id=o.printing_id and p.price_date=%s""", d))


def collection_change(conn, n):
    start, end = collection_value(conn, days_ago(conn, n)), collection_value(conn, latest(conn))
    return start, end, end - start, 100 * (end - start) / start


def top_generation(conn):
    return one(conn, f"""select s.generation, sum(p.market_price * o.q) from {OWNED}
        join tcgplayer.prices p on p.product_id=o.product_id and p.printing_id=o.printing_id and p.price_date=%s
        join tcgplayer.cards c on c.product_id=o.product_id join tcgplayer.sets s using (set_id)
        group by 1 order by 2 desc nulls last limit 1""", latest(conn))


def not_valued_count(conn):
    total = one(conn, "select sum(quantity) from collection.holdings")
    valued = one(conn, f"""select coalesce(sum(o.q), 0) from {OWNED} join tcgplayer.prices p
        on p.product_id=o.product_id and p.printing_id=o.printing_id and p.price_date=%s
        where p.market_price is not null""", latest(conn))
    return int(total - valued)


def product_id(conn, set_name, number, name):
    pid = one(conn, """select c.product_id from tcgplayer.cards c join tcgplayer.sets s using (set_id)
        where s.name=%s and c.number=%s and c.name=%s""", set_name, number, name)
    if pid is None:
        raise LookupError(f"eval card not found: {name} {number} {set_name}")
    return pid


def card_price(conn, pid, d=None, column="market_price"):
    """Price of the card's only/first printing on a day. `column` is a fixed name from this module."""
    return float(one(conn, f"select {column} from tcgplayer.prices where product_id=%s and price_date=%s "
                           "order by printing_id limit 1", pid, d or latest(conn)))


def printing_price(conn, pid, printing, d, column="market_price"):
    """Price of one named printing on a day, or the last one up to a week before it."""
    return float(one(conn, f"select p.{column} from tcgplayer.prices p join tcgplayer.printings pr using (printing_id) "
                           "where p.product_id=%s and pr.name=%s and p.price_date between %s and %s "
                           "order by p.price_date desc limit 1", pid, printing, d - dt.timedelta(days=7), d))


def generation_value(conn, n):
    return float(one(conn, f"""select sum(p.market_price * o.q) from {OWNED}
        join tcgplayer.prices p on p.product_id=o.product_id and p.printing_id=o.printing_id and p.price_date=%s
        join tcgplayer.cards c on c.product_id=o.product_id join tcgplayer.sets s using (set_id)
        where s.generation=%s""", latest(conn), n))


def top_owned_total(conn):
    """(name, price x quantity) of the owned card printing adding the most value."""
    name, total = one(conn, f"""select c.name, p.market_price * o.q from {OWNED}
        join tcgplayer.prices p on p.product_id=o.product_id and p.printing_id=o.printing_id and p.price_date=%s
        join tcgplayer.cards c on c.product_id=o.product_id
        where p.market_price is not null order by 2 desc, c.product_id limit 1""", latest(conn))
    return name, float(total)


def top_owned_sum(conn, k):
    """Combined value (price x quantity) of the k owned card printings that add the most value."""
    rows = conn.execute(f"""select p.market_price * o.q from {OWNED}
        join tcgplayer.prices p on p.product_id=o.product_id and p.printing_id=o.printing_id and p.price_date=%s
        where p.market_price is not null order by 1 desc, o.product_id limit %s""", (latest(conn), k)).fetchall()
    return sum(float(r[0]) for r in rows)


def card_range(conn, pid, n, printing=None):
    rows = conn.execute("select p.price_date, p.market_price from tcgplayer.prices p join tcgplayer.printings pr "
                        "using (printing_id) where p.product_id=%s and (%s::text is null or pr.name=%s) "
                        "and p.price_date between %s and %s and p.market_price is not null order by p.price_date",
                        (pid, printing, printing, latest(conn) - dt.timedelta(days=n), latest(conn))).fetchall()
    vals = [float(r[1]) for r in rows]
    return {"first": vals[0], "last": vals[-1], "low": min(vals), "high": max(vals),
            "pct": 100 * (vals[-1] - vals[0]) / vals[0]}


def movers(conn, n_days, k=1, direction="gain", by="dollars"):
    order = "chg" if by == "dollars" else "pct"
    sort = "desc" if direction == "gain" else "asc"
    return conn.execute(f"""select c.name, (e.market_price - s.market_price) * o.q as chg,
        (e.market_price - s.market_price) / s.market_price * 100 as pct, s.market_price, e.market_price
        from {OWNED}
        join tcgplayer.prices s on s.product_id=o.product_id and s.printing_id=o.printing_id and s.price_date=%s
        join tcgplayer.prices e on e.product_id=o.product_id and e.printing_id=o.printing_id and e.price_date=%s
        join tcgplayer.cards c on c.product_id=o.product_id
        where s.market_price >= 1 and e.market_price is not null
        order by {order} {sort}, c.product_id limit %s""", (days_ago(conn, n_days), latest(conn), k)).fetchall()


def missing(conn, set_name):
    """(name, cheapest current price or None) for unowned cards, priciest first."""
    rows = conn.execute("""select c.name,
        (select p.market_price from tcgplayer.prices p join tcgplayer.printings pr using (printing_id)
          where p.product_id=c.product_id and p.price_date=%s and p.market_price is not null
          order by (pr.name like '1st Edition%%'), p.market_price limit 1)
        from tcgplayer.cards c join tcgplayer.sets s using (set_id)
        where s.name=%s and c.name not ilike '%%pattern%%' and c.product_id not in (
          select m.product_id from collection.card_matches m join collection.holdings h using (card_key, variant)
          where m.product_id is not null and m.confidence in ('manual','high','medium','low'))""",
                        (latest(conn), set_name)).fetchall()
    return sorted(((n, None if p is None else float(p)) for n, p in rows), key=lambda r: -(r[1] or -1))


def top_owned(conn, k, set_name=None):
    """(name, price) of the k most expensive owned card printings, optionally within one set."""
    rows = conn.execute(f"""select c.name, p.market_price from
        (select product_id, printing_id from {OWNED} group by 1, 2) h
        join tcgplayer.prices p on p.product_id=h.product_id and p.printing_id=h.printing_id and p.price_date=%s
        join tcgplayer.cards c on c.product_id=h.product_id join tcgplayer.sets s using (set_id)
        where p.market_price is not null and (%s::text is null or s.name=%s)
        order by p.market_price desc, c.product_id limit %s""", (latest(conn), set_name, set_name, k)).fetchall()
    return [(n, float(v)) for n, v in rows]


def set_size(conn, set_name):
    return one(conn, "select count(*) from tcgplayer.cards c join tcgplayer.sets s using (set_id) where s.name=%s", set_name)


def all_top(conn, k, set_name=None, name=None):
    """(name, price) of the k dearest cards in the whole catalog, one row per card, code cards left out."""
    rows = conn.execute("""select c.name, max(p.market_price) from tcgplayer.cards c join tcgplayer.sets s using (set_id)
        join tcgplayer.prices p using (product_id) where p.price_date=%s and p.market_price is not null
        and coalesce(c.rarity, '') <> 'Code Card' and (%s::text is null or s.name=%s) and (%s::text is null or c.name ilike %s)
        group by c.product_id, c.name order by 2 desc, c.product_id limit %s""",
                        (latest(conn), set_name, set_name, name, f"%{name}%", k)).fetchall()
    return [(n, float(v)) for n, v in rows]


def all_count(conn, name=None):
    return one(conn, "select count(*) from tcgplayer.cards where coalesce(rarity, '') <> 'Code Card' "
                     "and (%s::text is null or name ilike %s)", name, f"%{name}%")


def released_sets(conn, generation=None):
    """Sets out by today. Dates shared by four or more sets are TCGplayer placeholders on old sets, so those count as out."""
    rows = conn.execute("select release_date, generation from tcgplayer.sets").fetchall()
    dates = [d for d, _ in rows]
    today = dt.date.today()
    return sum(1 for d, g in rows if generation in (None, g) and (d is None or d <= today or dates.count(d) > 3))


def newest_set(conn):
    rows = conn.execute("select name, release_date from tcgplayer.sets where release_date <= current_date").fetchall()
    dates = [d for _, d in rows]
    real = [(d, n) for n, d in rows if dates.count(d) <= 3]
    return [n.split(": ")[-1] for d, n in real if d == max(real)[0]]
