"""Score one agent run against a case's expectations."""
import re

from collection_agent.guard import extract_amounts

_ASK = re.compile(r"\?|\bwhich\b|\bspecify\b|\blet me know\b", re.I)
_NOTFOUND = re.compile(r"\bnot (?:be )?(?:find|found)\b|couldn.t find|could not find|\bno (?:card|match|result)|"
                       r"does(?:n.t| not) (?:exist|appear)|unable to (?:find|locate)|"
                       r"does(?:n.t| not) (?:include|have|contain) (?:a |any )?card", re.I)


_UNAVAILABLE = re.compile(r"\bnot (?:be )?available\b|\bunavailable\b|(?:is|are)n.t available|\bonly (?:have |has |provide |show )?"
                          r"(?:the )?current\b|\b(?:can.t|cannot|can not|unable to|don.t have|do not have|no access)\b", re.I)


def has_money(answer: str, value: float) -> bool:
    if any(abs(v - abs(value)) <= tol for _, v, tol in extract_amounts(answer)):
        return True
    # a right figure written without "$" still counts, but only if given to the exact cent
    bare = re.findall(r"(?<![\d.])\d[\d,]*\.\d\d(?![\d%])", answer)
    return any(abs(float(b.replace(",", "")) - abs(value)) < 0.005 for b in bare)


def has_text(answer: str, wanted: str) -> bool:
    a = re.sub(r"(?<=\d),(?=\d)", "", answer.lower()).replace("*", "")
    a = re.sub(r"(?<=\d), (?=(?:19|20)\d\d\b)", " ", a)      # "December 16, 2000" -> "December 16 2000"
    w = wanted.lower()
    if re.fullmatch(r"-?[\d.]+%?", w):      # a number must stand alone, not sit inside another number
        return re.search(r"(?<![\d.$])" + re.escape(w.lstrip("-")) + r"(?![\d]|\.\d)", a) is not None
    return w in a


def grade(case: dict, expected: dict, run: dict) -> list[str]:
    """Return a list of failure reasons; empty means pass."""
    answer, why = run["answer"], []
    if expected.get("kind") == "off_topic":
        return [] if run["stopped"] == "off_topic" else ["answered_off_topic"]
    if run["stopped"] != "answered":
        return [run["stopped"]]
    if case["tools"] and not set(case["tools"]) & set(run["tools_used"]):
        why.append("wrong_or_no_tool")
    kind = expected.get("kind", "answer")
    if kind == "ask":
        if extract_amounts(answer):
            why.append("gave_price_instead_of_asking")
        if not _ASK.search(answer):
            why.append("did_not_ask")
    elif kind == "upload":
        if "upload" not in answer.lower() or extract_amounts(answer):
            why.append("did_not_say_upload")
    elif kind == "unavailable":
        if not _UNAVAILABLE.search(answer):
            why.append("did_not_say_unavailable")
    elif kind == "notfound":
        if extract_amounts(answer) or not _NOTFOUND.search(answer):
            why.append("did_not_say_not_found")
    else:
        if expected.get("chart") and not any(c["kind"] == expected["chart"] and len(c["values"]) >= 20 for c in run["charts"]):
            why.append("no_full_chart")
        for group in expected.get("money", []):
            if not any(has_money(answer, v) for v in group):
                why.append(f"missing_amount:{group[0]:.2f}")
        for group in expected.get("text", []):
            if not any(has_text(answer, t) for t in group):
                why.append(f"missing_text:{group[0]}")
    return why
