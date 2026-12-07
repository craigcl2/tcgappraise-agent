"""Database access. Read-only by construction: role grants + read-only session + timeout."""
import datetime as dt
import os
from decimal import Decimal
from pathlib import Path

import psycopg
from dotenv import load_dotenv

PRICE_COLS = {"market": "market_price", "low": "low_price", "mid": "mid_price",
              "high": "high_price", "direct_low": "direct_low_price"}
CONFIDENT = ("manual", "high", "medium")   # same rule as the downloader's headline value


def connect(url: str | None = None) -> psycopg.Connection:
    if url is None:
        load_dotenv(Path(__file__).resolve().parent.parent / ".env")   # works from any folder
        url = os.environ["AGENT_DATABASE_URL"]
    return psycopg.connect(url, autocommit=True,
                           options="-c default_transaction_read_only=on -c statement_timeout=60000")


def money(x) -> float | None:
    return None if x is None else round(float(x), 2) if isinstance(x, (Decimal, float, int)) else x


def parse_date(value) -> dt.date | None:
    if value in (None, ""):
        return None
    if isinstance(value, dt.date):
        return value
    return dt.date.fromisoformat(str(value).strip()[:10])


def latest_date(conn) -> dt.date:
    """Newest day with a successful price import."""
    return conn.execute("select max(price_date) from tcgplayer.import_runs where status='succeeded'").fetchone()[0]


def resolve_date(conn, requested) -> tuple[dt.date | None, str | None]:
    """Latest loaded price day on or before `requested` (None = newest). Returns (date, error)."""
    try:
        d = parse_date(requested)
    except ValueError:
        return None, f"Bad date '{requested}'. Use YYYY-MM-DD."
    newest = latest_date(conn)
    oldest = conn.execute("select min(price_date) from tcgplayer.import_runs where status='succeeded'").fetchone()[0]
    if d is None or d >= newest:
        return newest, None
    if d < oldest:
        return None, f"No price data before {oldest}."
    row = conn.execute("select max(price_date) from tcgplayer.import_runs "
                       "where status='succeeded' and price_date <= %s", (d,)).fetchone()
    return row[0], None


def owned_positions(conn) -> list[tuple[int, int, int]]:
    """Confidently matched holdings as (product_id, printing_id, quantity)."""
    return conn.execute(
        "select m.product_id, m.printing_id, sum(h.quantity)::int from collection.holdings h "
        "join collection.card_matches m using (card_key, variant) "
        "where m.confidence = any(%s) and m.printing_id is not null and m.product_id is not null "
        "group by 1, 2", (list(CONFIDENT),)).fetchall()


def unpack(positions):
    return ([p[0] for p in positions], [p[1] for p in positions], [p[2] for p in positions])
