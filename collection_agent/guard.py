"""Reject dollar figures that no tool returned.

Small models sometimes answer without calling a tool, or add up numbers themselves. This checks every
amount written as money in an answer against the money fields of the tool results (and the user's
own question). It does not check percentages, counts or unmarked numbers.
"""
import re

_MONEY_KEYS = {"price", "change", "market", "low", "mid", "high", "direct_low", "start_price", "end_price"}

_NUM = r"(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?"
_SUFFIX = r"(?:\s?(k|m|thousand|million)\b)?"
_PATTERNS = [
    re.compile(r"\$\s?[-+]?" + _NUM + _SUFFIX, re.I),
    re.compile(r"\bUSD\s?" + _NUM + _SUFFIX, re.I),
    re.compile(r"(?<![\w$.,])" + _NUM + _SUFFIX + r"\s?(?:USD|dollars)\b", re.I),
]
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6}


def extract_amounts(text: str) -> list[tuple[str, float, float]]:
    """Money mentions as (as written, value, tolerance). Tolerance follows the written precision."""
    found = {}
    for pat in _PATTERNS:
        for m in pat.finditer(text or ""):
            whole, frac, suffix = m.group(1), m.group(2) or "", (m.group(3) or "").lower()
            scale = _SCALE.get(suffix, 1)
            value = float(whole.replace(",", "") + frac) * scale
            step = 10 ** -(len(frac) - 1) if frac else 1
            found[m.start(1)] = (m.group(0).strip(), value, 0.5 * step * scale + 1e-9)
    return [found[k] for k in sorted(found)]


def tool_amounts(result, key: str = "") -> set[float]:
    """Money values in a tool result (absolute values, so '-$4.70' and 'down $4.70' both match)."""
    out: set[float] = set()
    if isinstance(result, dict):
        for k, v in result.items():
            out |= tool_amounts(v, str(k))
    elif isinstance(result, list):
        for v in result:
            out |= tool_amounts(v, key)
    elif isinstance(result, (int, float)) and not isinstance(result, bool):
        if key.endswith("_usd") or key in _MONEY_KEYS:
            out.add(abs(float(result)))
    return out


def unverified(answer: str, known: set[float]) -> list[str]:
    """Money mentions in `answer` that match nothing in `known`."""
    return [raw for raw, value, tol in extract_amounts(answer)
            if not any(abs(value - k) <= tol for k in known)]
