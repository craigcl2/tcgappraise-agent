"""In-memory card catalog. Loaded once from Postgres (read-only) or from fake rows in tests."""
from dataclasses import dataclass, field

from .normalize import base_name, compact, norm_number, set_keys, tag_words, words


@dataclass(frozen=True)
class Card:
    product_id: int
    name: str
    number: str | None
    rarity: str | None
    set_id: int
    set_name: str
    base: str            # base_name(name)
    base_compact: str
    base_words: frozenset
    tags: frozenset
    num: tuple | None
    context: frozenset   # tags + rarity + set words: evidence for the query's extra words


class Catalog:
    def __init__(self, rows):
        """rows: dicts with product_id, name, number, rarity, set_id, set_name, abbreviation."""
        self.cards: list[Card] = []
        self.set_index: dict[str, set[int]] = {}
        self.set_names: dict[int, str] = {}
        self.by_base: dict[str, list[int]] = {}
        for r in rows:
            b = base_name(r["name"])
            ctx = set(tag_words(r["name"])) | set(words(r.get("rarity") or "")) | set(words(r["set_name"]))
            c = Card(
                product_id=r["product_id"], name=r["name"], number=r.get("number"),
                rarity=r.get("rarity"), set_id=r["set_id"], set_name=r["set_name"],
                base=b, base_compact=compact(b), base_words=frozenset(words(b)),
                tags=frozenset(tag_words(r["name"])), num=norm_number(r.get("number")),
                context=frozenset(ctx),
            )
            self.by_base.setdefault(c.base_compact, []).append(len(self.cards))
            self.cards.append(c)
            if r["set_id"] not in self.set_names:
                self.set_names[r["set_id"]] = r["set_name"]
                for k in set_keys(r["set_name"], r.get("abbreviation")):
                    self.set_index.setdefault(k, set()).add(r["set_id"])

    @classmethod
    def from_connection(cls, conn):
        cur = conn.execute(
            "select c.product_id, c.name, c.number, c.rarity, s.set_id, s.name as set_name, s.abbreviation "
            "from tcgplayer.cards c join tcgplayer.sets s using (set_id)"
        )
        cols = [d.name for d in cur.description]
        return cls([dict(zip(cols, row)) for row in cur.fetchall()])
