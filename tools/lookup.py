"""Card and set lookup tools."""
import re

from rapidfuzz import fuzz, process

from .catalog import Catalog
from .normalize import compact
from .search import search_cards as _search


def search_cards(ctx, text: str, set: str | None = None, limit: int = 5) -> dict:
    return _search(ctx.catalog, text, set_name=set, limit=min(max(int(limit), 1), 10))


def resolve_set(cat: Catalog, text: str) -> tuple[list[int], list[str]]:
    """Set text -> matching set ids (exact key first, else fuzzy). Second value: candidate names."""
    key = compact(text)
    if key in cat.set_index:
        ids = sorted(cat.set_index[key])
        return ids, [cat.set_names[i] for i in ids]
    names = {i: n for i, n in cat.set_names.items()}
    best = process.extract(key, {i: compact(n) for i, n in names.items()}, scorer=fuzz.WRatio, limit=5, score_cutoff=70)
    return [], [names[i] for _, _, i in best]


def list_sets(ctx, text: str | None = None, limit: int = 10) -> dict:
    limit = min(max(int(limit), 1), 25)
    rows = ctx.conn.execute(
        "select s.set_id, s.name, s.abbreviation, s.generation, s.release_date, count(c.product_id) "
        "from tcgplayer.sets s left join tcgplayer.cards c using (set_id) group by s.set_id "
        "order by s.release_date desc nulls last").fetchall()
    if text and text.strip():
        key = compact(text)
        exact = [r for r in rows if key and key in compact(r[1]) or (r[2] and key == compact(r[2]))]
        if exact:
            rows = exact
        else:
            scored = process.extract(key, {r[0]: compact(r[1]) for r in rows}, scorer=fuzz.WRatio, limit=limit, score_cutoff=70)
            keep = [i for _, _, i in scored]
            rows = [r for i in keep for r in rows if r[0] == i]
    out = [{"set_id": r[0], "name": r[1], "abbreviation": r[2], "generation": r[3],
            "release_date": str(r[4]) if r[4] else None, "cards": r[5]} for r in rows[:limit]]
    return {"sets": out, "note": None if out else "No set matched."}
