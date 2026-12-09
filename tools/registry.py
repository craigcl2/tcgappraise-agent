"""Tool registry: one place that names each tool, describes it for the model, and runs it safely.

Used by the Ollama agent loop and (later) the MCP server, so both expose identical tools.
Descriptions are short and say when to use the tool: small models pick tools from these.
"""
import inspect
import json
import logging

from . import collection as C, lookup as L, prices as P

log = logging.getLogger("tools")


def _t(name, fn, description, properties, required=()):
    return {"name": name, "fn": fn, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": list(required)}}


TOOLS = [
    _t("search_cards", L.search_cards,
       "Find a Pokemon card by name, set and/or number (typos are fine). Returns product_id for each candidate. "
       "ALWAYS use this first to get a product_id before asking about one card's price.",
       {"text": {"type": "string", "description": "e.g. 'charizard 4/102 base set' or 'pikachu v brilliant stars'"},
        "set": {"type": "string", "description": "Optional set name to restrict to."},
        "limit": {"type": "integer", "description": "Max results, default 5."}}, ["text"]),
    _t("list_sets", L.list_sets,
       "Find sets by name or abbreviation. Use to check a set name or see its size and release date.",
       {"text": {"type": "string", "description": "Part of a set name, e.g. 'brilliant'."},
        "limit": {"type": "integer"}}),
    _t("get_card_price", P.get_card_price,
       "Current (or past-date) TCGplayer prices for one card, per printing. Needs product_id from search_cards.",
       {"product_id": {"type": "integer"},
        "printing": {"type": "string", "description": "Optional: Normal, Holofoil, Reverse Holofoil, 1st Edition, ..."},
        "price_type": {"type": "string", "enum": ["market", "low", "mid", "high", "direct_low", "all"],
                       "description": "Default all."},
        "date": {"type": "string", "description": "YYYY-MM-DD. Default latest."}}, ["product_id"]),
    _t("card_price_history", P.card_price_history,
       "Price history of one card over the last N days with first/last/low/high/change. Needs product_id.",
       {"product_id": {"type": "integer"},
        "printing": {"type": "string"},
        "days": {"type": "integer", "description": "Default 90, max 1100."},
        "price_types": {"type": "string", "description": "'market' (default), 'all', or comma list of market,low,mid,high,direct_low."}},
       ["product_id"]),
    _t("get_collection_value", C.get_collection_value,
       "Total value of MY collection on a date (default latest), plus how many cards could not be valued. "
       "Use for 'what is my collection worth'.",
       {"date": {"type": "string", "description": "YYYY-MM-DD. Default latest."},
        "breakdown": {"type": "string", "enum": ["generation", "set"], "description": "Optional split of the value."}}),
    _t("collection_value_history", C.collection_value_history,
       "How MY collection's value changed over the last N days (start, end, change, low, high, sampled points).",
       {"days": {"type": "integer", "description": "Default 90, max 1100."},
        "points": {"type": "integer", "description": "Max points returned, default 30."}}),
    _t("top_movers", C.top_movers,
       "Which cards in MY collection gained or lost the most over a period.",
       {"period": {"type": "string", "enum": list(C.PERIODS), "description": "Default month."},
        "n": {"type": "integer", "description": "How many, default 10, max 25."},
        "direction": {"type": "string", "enum": ["gain", "loss"]},
        "rank_by": {"type": "string", "enum": ["dollars", "percent"], "description": "Default dollars."}}),
    _t("owned_cards", C.owned_cards,
       "List MY cards ranked by current market price or by total value (price x quantity). Use for any question "
       "about my most or least expensive card(s): 'the single most expensive card I own' (limit 1), 'top 10 cards', "
       "'my cheapest cards', 'most valuable cards in a set'. You cannot know which cards I own without it.",
       {"sort_by": {"type": "string", "enum": ["price", "total_value"], "description": "Default price."},
        "direction": {"type": "string", "enum": ["highest", "lowest"], "description": "Default highest."},
        "limit": {"type": "integer", "description": "How many, default 10, max 50."},
        "set": {"type": "string", "description": "Optional set name to restrict to."}}),
    _t("missing_cards", C.missing_cards,
       "Cards in a set that I do NOT own, with what they cost now and the total cost.",
       {"set": {"type": "string", "description": "Set name, e.g. 'Jungle' or 'Brilliant Stars'."},
        "limit": {"type": "integer", "description": "Default 20, max 50."},
        "sort_by": {"type": "string", "enum": ["price", "number"]}}, ["set"]),
]
BY_NAME = {t["name"]: t for t in TOOLS}


def ollama_specs() -> list[dict]:
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": t["parameters"]}} for t in TOOLS]


def _coerce(schema_prop: dict, value):
    typ = schema_prop.get("type")
    if value is None:
        return None
    try:
        if typ == "integer":
            return int(float(value))
        if typ == "number":
            return float(value)
        if typ == "string":
            return str(value)
    except (TypeError, ValueError):
        raise ValueError(f"expected {typ}, got {value!r}")
    return value


def call_tool(ctx, name: str, args) -> dict:
    """Run a tool by name. Never raises: bad names, bad arguments and crashes become {'error': ...}."""
    tool = BY_NAME.get(name)
    if not tool:
        return {"error": f"Unknown tool '{name}'. Available: {', '.join(BY_NAME)}."}
    if isinstance(args, str):
        try:
            args = json.loads(args or "{}")
        except json.JSONDecodeError:
            return {"error": "Arguments were not valid JSON."}
    args = dict(args or {})
    props = tool["parameters"]["properties"]
    unknown = [k for k in args if k not in props]
    clean = {}
    try:
        for k, v in args.items():
            if k in props and v not in (None, ""):
                clean[k] = _coerce(props[k], v)
    except ValueError as e:
        return {"error": f"Bad argument: {e}"}
    missing = [r for r in tool["parameters"]["required"] if r not in clean]
    if missing:
        return {"error": f"Missing required argument(s): {', '.join(missing)}."}
    try:
        with ctx.session():
            out = tool["fn"](ctx, **clean)
    except Exception:
        log.exception("tool %s crashed", name)
        return {"error": "The tool failed internally. Try different arguments or another tool."}
    if unknown and isinstance(out, dict):
        out["ignored_arguments"] = unknown
    return out
