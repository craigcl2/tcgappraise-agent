"""Text normalisation shared by card and set matching.

Mirrors the rules in the downloader's matching-logic.md (names, numbers, set names)
so a typed query and a TCGplayer product meet in the same normalised form.
"""
import re
import unicodedata

STOP_WORDS = set(
    "a an and the of in on for to with from by at or is it its this that set sets card cards "
    "promo promos pokemon tcg holo holofoil non edition unlimited collection box pack packs "
    "deck decks series black star exclusive exclusives".split()
)

_SYMBOLS = {"♀": " F", "♂": " M", "☆": " Star", "★": " Star", "δ": " Delta Species",
            "’": "'", "‘": "'"}


def ascii_text(s: str) -> str:
    for k, v in _SYMBOLS.items():
        s = s.replace(k, v)
    s = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def words(s: str) -> list[str]:
    s = ascii_text(s or "").lower().replace("&", " and ")
    return re.findall(r"[a-z0-9]+", s)


def compact(s: str) -> str:
    """'Tapu Lele-GX' and 'Tapu Lele GX' both -> 'tapulelegx'. 'and' is dropped."""
    return "".join(w for w in words(s) if w != "and")


_TAG = re.compile(r"\([^)]*\)|\[[^\]]*\]")
_TRAILING_NUM = re.compile(r"\s+-\s+[A-Za-z]*\d+[A-Za-z]?(?:\s*/\s*[A-Za-z]*\d+)?\s*$")


def base_name(name: str) -> str:
    """Strip (...) / [...] tags and a trailing ' - 4/102' from a TCGplayer name."""
    s = _TAG.sub(" ", name or "")
    s = _TRAILING_NUM.sub("", s.strip())
    return re.sub(r"\s+", " ", s).strip()


def tag_words(name: str) -> set[str]:
    """Words inside brackets, digits dropped: 'Charizard (Secret) - 4/102 (Jumbo)' -> {secret, jumbo}."""
    out: set[str] = set()
    for m in _TAG.findall(name or ""):
        out.update(w for w in words(m) if not w.isdigit())
    return out - {"holo", "holofoil"}


Number = tuple[str, int, str]


def norm_number(value) -> Number | None:
    """'004/102' -> ('',4,''); 'TG05/TG30' -> ('TG',5,''); '50a' -> ('',50,''A'); blank -> None."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    if re.fullmatch(r"\d+\.0", s):
        s = s[:-2]
    s = s.split("/")[0]
    s = re.sub(r"[\s\-]", "", s)
    if not s:
        return None
    m = re.fullmatch(r"([A-Za-z]*?)0*(\d+)([A-Za-z]?)", s)
    if m:
        return (m.group(1).upper(), int(m.group(2)), m.group(3).upper())
    return ("?", 0, s.upper())


_SET_CODE = re.compile(r"^(?:ex|bw|xy|sm|swsh|sv|me)\s*\d*\s*[:\-]\s*", re.I)


def set_keys(name: str, abbreviation: str | None = None) -> set[str]:
    """Compact lookup keys for a set: full name, name without series code, abbreviation."""
    keys = {compact(name)}
    stripped = _SET_CODE.sub("", name or "")
    keys.add(compact(stripped))
    if re.match(r"(?i)ex\s+\S", stripped):
        keys.add(compact(re.sub(r"(?i)^ex\s+", "", stripped)))
    if abbreviation and len(abbreviation) >= 3:
        keys.add(compact(abbreviation))
    keys.discard("")
    return keys
