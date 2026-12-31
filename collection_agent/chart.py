"""show_chart: a bar, line or pie chart that the caller's page draws under the answer.

The model passes the kind, a title, labels and values; nothing is drawn here. Every value must be a number a
tool returned in this conversation, so the model can't chart figures it made up or added up itself.
Dollar charts are held to the money fields, as the amount check does for dollar amounts in answers.
Only offered when the caller can draw charts (run_agent's `charts=True`).
"""
import json
import re

KINDS = ("bar", "line", "pie")
MAX_VALUES = 25
MAX_SLICES = 12                      # a pie needs a color per slice that can be told from the others
MAX_CHARTS = 2                       # per answer
MAX_TITLE = 80
MAX_LABEL = 40
UNITS = ("count", "usd")
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_CHART_WORD = re.compile(r"\b(?:chart|graph)s?\b", re.I)
_WHERE = re.compile(r"\b(?:above|below)\b", re.I)
_BESIDE = re.compile(r"\b((?:chart|graph)s?)[ \t]+(?:above|below)\b", re.I)    # "the chart below shows"
_HOW_MANY = re.compile(r"\b(?:number of|how many|count)\b", re.I)
_IMAGE = re.compile(r"!\[[^\]\n]*\]\([^)\n]*\)")
_SENTENCES = re.compile(r"(?<=[.!?])[ \t]+")

SPEC = {"type": "function", "function": {
    "name": "show_chart",
    "description": "Show a bar, line or pie chart under your answer. Use it when asked for a chart, graph or plot. First get the numbers "
                   "with other tools, then pass them here exactly as the tools returned them. Do not add, average or estimate.",
    "parameters": {"type": "object", "properties": {
        "kind": {"type": "string", "enum": list(KINDS), "description":
                 "The kind the user asked for; bar if they only said chart, graph or plot. line is one point per label, joined "
                 "in order. pie is for parts of one total, such as cards or value per generation, not for separate prices."},
        "title": {"type": "string", "description": "e.g. 'Pokemon cards per generation'"},
        "labels": {"type": "array", "items": {"type": "string"}, "description": f"One per value, at most {MAX_VALUES} ({MAX_SLICES} for a pie)."},
        "values": {"type": "array", "items": {"type": "number"}, "description": "One per label, from tool results."},
        "unit": {"type": "string", "enum": list(UNITS), "description": "count (default) or usd for dollar amounts."}},
        "required": ["title", "labels", "values"]}}}

SHOWN = {"shown": True, "note": "The page shows this chart with your answer. Answer briefly in text too. Don't say "
                                "where the chart is, and don't write it as text, an image or a link."}


INSTEAD = ("No chart was shown. Call show_chart again now with kind 'bar' and the same values, then tell the user why "
           "it isn't a pie.")


def numbers_in(messages: list) -> set[float]:
    """Every number in the tool results the model has seen (their JSON text, as sent to the model)."""
    out: set[float] = set()
    for m in messages:
        if m.get("role") == "tool":
            out |= {abs(float(n)) for n in _NUMBER.findall(m.get("content") or "")}
    return out


def _number(v):
    if isinstance(v, bool):
        raise ValueError
    if isinstance(v, str):
        v = v.replace(",", "").replace("$", "").strip()
    return float(v)


def _matches(value: float, known: set[float]) -> bool:
    tol = 0.5 if value == int(value) else 0.005          # whole numbers may be rounded from cents
    return any(abs(abs(value) - k) <= tol for k in known)


def check(args, numbers: set[float], money: set[float]) -> tuple[dict | None, dict | None]:
    """(chart, None) if the arguments are good, else (None, an error for the model)."""
    if isinstance(args, str):
        try:
            args = json.loads(args or "{}")
        except json.JSONDecodeError:
            return None, {"error": "Arguments were not valid JSON."}
    args = dict(args or {})
    title, labels, values = str(args.get("title") or "").strip(), args.get("labels"), args.get("values")
    unit, kind = args.get("unit") or "count", args.get("kind") or "bar"
    if not title:
        return None, {"error": "Give the chart a title."}
    if kind not in KINDS:
        return None, {"error": f"kind must be one of: {', '.join(KINDS)}."}
    if unit not in UNITS:
        return None, {"error": f"unit must be one of: {', '.join(UNITS)}."}
    if not isinstance(labels, list) or not isinstance(values, list) or not labels or len(labels) != len(values):
        return None, {"error": "labels and values must be lists of the same length, one value per label."}
    if len(labels) > MAX_VALUES:
        return None, {"error": f"At most {MAX_VALUES} values. Chart the largest ones, or fewer groups."}
    if kind == "pie" and len(labels) > MAX_SLICES:
        return None, {"error": f"A pie can have at most {MAX_SLICES} slices. {INSTEAD}"}
    try:
        values = [_number(v) for v in values]
    except (TypeError, ValueError):
        return None, {"error": "Every value must be a number."}
    if kind == "pie" and (min(values) < 0 or sum(values) <= 0):
        return None, {"error": f"A pie can't show negative values or a total of zero. {INSTEAD}"}
    if unit == "count" and any(v != int(v) for v in values):
        return None, {"error": "Counts are whole numbers, and some of these aren't. If the chart should show how many, use the counts "
                               "a tool returned. If it should show dollars, set unit to usd and say so in the title."}
    if unit == "usd" and _HOW_MANY.search(title):
        return None, {"error": "The title says how many, but unit is usd. Chart the counts a tool returned, or give a dollar chart a title about value."}
    known = money if unit == "usd" else numbers
    bad = [lab for lab, v in zip(labels, values) if not _matches(v, known)]
    if bad:
        return None, {"error": f"No tool returned the values for: {', '.join(map(str, bad))}. Call the tool that gives "
                               "those numbers first, then pass its exact figures. Do not calculate or estimate values. If the user gave the "
                               "numbers, tell them you can only chart figures from the card database."}
    return {"kind": kind, "title": title[:MAX_TITLE], "unit": unit, "labels": [str(lab)[:MAX_LABEL] for lab in labels],
            "values": [int(v) if v == int(v) and unit == "count" else v for v in values]}, None


def tidy(answer: str) -> str:
    """Take out what the answer says about where its chart is. The page decides that, and models get it wrong.

    "The chart below shows ..." loses the word. Otherwise a sentence about the chart's place goes if it has no
    figures ("The chart is displayed above."), and loses the word if it has some.
    """
    lines = []
    for line in _IMAGE.sub("", answer).split("\n"):              # a made-up picture of the chart
        kept = []
        for sentence in _SENTENCES.split(line):
            sentence = _BESIDE.sub(r"\1", sentence)
            if _CHART_WORD.search(sentence) and _WHERE.search(sentence):
                if not re.search(r"\d", sentence):
                    continue
                sentence = re.sub(r"[ \t]*" + _WHERE.pattern, "", sentence, flags=re.I)
            kept.append(sentence)
        if kept or not line.strip():
            lines.append(" ".join(kept))
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return out or "Here is the chart."
