"""search_cards: messy text (name, set, number, typos) -> ranked candidate cards.

Pipeline: pull out a number and a set hint, score every distinct card name against the rest
(rapidfuzz), add number / set / variant-tag evidence, return the top few. Pure functions over an
in-memory Catalog, so tests need no database.
"""
import re

from rapidfuzz import fuzz

from .catalog import Catalog
from .normalize import STOP_WORDS, compact, norm_number, words

_SLASH_NUM = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{0,5}\d{1,4}[A-Za-z]?)\s*/\s*[A-Za-z]*\d{1,4}(?![A-Za-z0-9])")
_BARE_NUM = re.compile(r"[a-z]{0,5}\d{1,4}[a-z]?")


def parse_query(text: str, cat: Catalog) -> dict:
    """Split a query into name words, a card number and a set hint."""
    s = text or ""
    number = None
    m = _SLASH_NUM.search(s)
    if m:
        number = norm_number(m.group(1))
        s = s[:m.start()] + " " + s[m.end():]
    toks = words(s)

    # Longest run of words that names a set (full name, name without series code, abbreviation).
    set_ids: set[int] = set()
    used: set[int] = set()
    for n in range(min(6, len(toks)), 0, -1):
        for i in range(len(toks) - n + 1):
            key = compact(" ".join(toks[i:i + n]))
            if key in cat.set_index:
                set_ids, used = set(cat.set_index[key]), set(range(i, i + n))
                break
        if set_ids:
            break

    rest = [t for i, t in enumerate(toks) if i not in used]
    if number is None:
        for i in range(len(rest) - 1, -1, -1):
            if any(ch.isdigit() for ch in rest[i]) and _BARE_NUM.fullmatch(rest[i]):
                number = norm_number(rest[i])
                rest.pop(i)
                break
    return {"all_words": [t for t in toks if not (number and norm_number(t) == number and any(c.isdigit() for c in t))],
            "name_words": rest, "number": number, "set_ids": set_ids}


def _name_sim(q: str, b: str) -> float:
    if not q or not b:
        return 0.0
    if q == b:
        return 1.0
    sim = fuzz.ratio(q, b) / 100
    if len(b) >= 4 and b in q:
        sim = max(sim, 0.9)      # the card's whole name appears in the query; extras are variant words
    elif len(q) >= 4 and q in b:
        sim = max(sim, 0.85)     # query is a shorter form of the card name
    return sim


def search_cards(cat: Catalog, text: str, set_name: str | None = None, limit: int = 5) -> dict:
    """Return ranked candidates. Never raises on bad input; returns an empty list and a note."""
    p = parse_query(text, cat)
    forced: set[int] | None = None
    if set_name:
        key = compact(set_name)
        forced = cat.set_index.get(key)
        if forced is None:
            guesses = [n for n in cat.set_names.values() if key and key in compact(n)][:5]
            return {"results": [], "ambiguous": False,
                    "note": f"Unknown set '{set_name}'." + (f" Did you mean: {guesses}?" if guesses else "")}
    hint = forced if forced is not None else p["set_ids"]

    q_full = compact(" ".join(p["all_words"]))
    q_noset = compact(" ".join(p["name_words"]))
    q_stop = set(STOP_WORDS)
    name_given = bool(q_noset)

    # Name similarity once per distinct card name, not per card.
    sims: dict[str, float] = {}
    for b in cat.by_base:
        sims[b] = max(_name_sim(q_full, b), _name_sim(q_noset, b)) if name_given else 0.0

    scored = []
    for b, idxs in cat.by_base.items():
        sim = sims[b]
        if name_given and sim < 0.7:
            continue
        for i in idxs:
            c = cat.cards[i]
            if forced is not None and c.set_id not in forced:
                continue
            score = 50 * sim
            reasons = []
            if p["number"] and c.num:
                pn, cn = p["number"], c.num
                if pn == cn:
                    score += 40; reasons.append("number")
                elif pn[1] == cn[1] and pn[2] == cn[2]:
                    score += 20; reasons.append("number~")
                elif pn[1] == cn[1]:
                    score += 20; reasons.append("number~")
                else:
                    score -= 40
            if hint:
                if c.set_id in hint:
                    score += 30; reasons.append("set")
                elif forced is None:
                    score -= 5
            extra = {w for w in p["name_words"] if w not in c.base_words and w not in q_stop and not any(ch.isdigit() for ch in w)}
            if hint and c.set_id in hint:
                extra -= set(words(c.set_name))
            if extra:
                f = len(extra & c.context) / len(extra)
                score += 20 * f - 12 * (1 - f)
                if f:
                    reasons.append("variant")
            elif c.tags:
                score -= 3          # plain query: prefer the plain card over a tagged variant
            if not name_given and not (p["number"] and hint):
                continue            # no name: only a number plus a set can identify a card
            scored.append((score, sim, c, reasons))

    scored.sort(key=lambda t: (-t[0], t[2].product_id))
    top = scored[:max(1, limit)]
    results = [{"product_id": c.product_id, "name": c.name, "set": c.set_name, "number": c.number,
                "rarity": c.rarity, "score": round(sc, 1), "name_similarity": round(sim, 2),
                "matched_on": r} for sc, sim, c, r in top]
    rivals = scored[1:]
    if scored and "number" in scored[0][3] and not scored[0][2].tags:
        # The plain card at the exact number asked for beats unrequested variants of it (errors, stamps).
        rivals = [r for r in rivals if not (r[2].tags and r[0] < scored[0][0])]
    ambiguous = bool(rivals) and (scored[0][0] - rivals[0][0] < 8)
    out = {"results": results, "ambiguous": ambiguous,
           "parsed": {"number": p["number"] and f"{p['number'][0]}{p['number'][1]}{p['number'][2]}",
                      "set": sorted({cat.set_names[i] for i in hint})[:3] if hint else None}}
    choose = [] if p["number"] else _same_name_in_set(scored, words(text or ""))
    if not results:
        out["note"] = "No card matched. Try the card name alone, or add the set or number."
    elif choose:
        out.update(ambiguous=True, choose_one=choose, note=choice_note(choose))
    elif ambiguous:
        out["note"] = "Several cards match about equally. Ask for the set or card number."
    return out


def _same_name_in_set(scored: list, query_words: list) -> list[dict]:
    """Cards the query can't tell apart: same name, same set as the best match, different numbers."""
    if not scored:
        return []
    best_score, _, best, _ = scored[0]
    peers = [c for sc, _, c, _ in scored
             if c.set_id == best.set_id and c.base_compact == best.base_compact and best_score - sc < 8]
    if "holo" in query_words and "reverse" not in query_words:
        peers = [c for c in peers if "holo" in words(c.rarity or "")] or peers
    if len({c.num for c in peers}) < 2:
        return []
    return [{"product_id": c.product_id, "name": c.name, "set": c.set_name, "number": c.number, "rarity": c.rarity}
            for c in sorted(peers, key=lambda c: (c.num or ("", 0, ""), c.product_id))]


def choice_note(choose: list[dict]) -> str:
    cards = "; ".join(f"{c['name']} number {c['number']} ({c['rarity']})" for c in choose)
    return (f"More than one card in {choose[0]['set']} has this name: {cards}. "
            "Ask which one they mean. Do not pick one.")


if __name__ == "__main__":
    import os
    import sys

    import psycopg
    from dotenv import load_dotenv

    load_dotenv(".env")
    with psycopg.connect(os.environ["AGENT_DATABASE_URL"]) as conn:
        catalog = Catalog.from_connection(conn)
    for q in sys.argv[1:]:
        print(q)
        for r in search_cards(catalog, q)["results"]:
            print("  ", r["product_id"], r["name"], "|", r["set"], "|", r["number"], "|", r["score"])
