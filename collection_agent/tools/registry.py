"""Tool registry: one place that names each tool, describes it for the model, and runs it safely.

Used by the Ollama agent loop and (later) the MCP server, so both expose identical tools.
Descriptions are short and say when to use the tool: small models pick tools from these.
"""
import inspect
import json
import logging

from . import all_cards as A, collection as C, glossary as G, lookup as L, prices as P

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
       "Find sets by name or abbreviation, newest first. Use to check a set name or see its size and release date. "
       "For the newest set, leave out text and use newest_released_set.",
       {"text": {"type": "string", "description": "Part of a set name, e.g. 'brilliant'. Not a generation."},
        "generation": {"type": "integer", "description": "Optional generation, 1 to 10, for 'which sets are in gen 3'."},
        "limit": {"type": "integer", "description": "Default 10, max 35."}}),
    _t("get_card_price", P.get_card_price,
       "Current (or past-date) TCGplayer prices for one card, per printing. Needs product_id from search_cards.",
       {"product_id": {"type": "integer"},
        "printing": {"type": "string", "description": "Optional: Normal, Holofoil, Reverse Holofoil, 1st Edition, ..."},
        "price_type": {"type": "string", "enum": ["market", "low", "mid", "high", "direct_low", "all"],
                       "description": "Default all. 'market' is what the card is worth; low, mid, high and direct_low are listing prices."},
        "date": {"type": "string", "description": "YYYY-MM-DD. Default latest."}}, ["product_id"]),
    _t("card_price_history", P.card_price_history,
       "Price history of one card over the last N days with first/last/low/high/change. Needs product_id.",
       {"product_id": {"type": "integer"},
        "printing": {"type": "string"},
        "days": {"type": "integer", "description": "Default 90, max 1100."},
        "price_types": {"type": "string", "description": "'market' (default) is what the card is worth: use it for the highest or lowest value over a "
                                                          "period. low, mid, high and direct_low are listing prices: ask for them only if the question is "
                                                          "about listings. Comma list or 'all' allowed."}},
       ["product_id"]),
    _t("get_collection_value", C.get_collection_value,
       "Total value of MY collection on a date (default latest), plus how many cards could not be valued. "
       "Use for 'what is my collection worth'.",
       {"date": {"type": "string", "description": "YYYY-MM-DD. Default latest."},
        "breakdown": {"type": "string", "enum": ["generation", "set", "none"], "description": "Optional split of the value, and of how many cards I own."}}),
    _t("collection_value_history", C.collection_value_history,
       "How MY collection's value changed over the last N days (start, end, change, low, high, sampled points). "
       "Use for how much my whole collection gained or lost over any period. For a year, use days=365.",
       {"days": {"type": "integer", "description": "Default 90, max 1100."},
        "points": {"type": "integer", "description": "Max points returned, default 30."}}),
    _t("top_movers", C.top_movers,
       "Which cards in MY collection gained or lost the most over a period. Individual cards only; "
       "for the whole collection's gain or loss use collection_value_history.",
       {"period": {"type": "string", "enum": list(C.PERIODS), "description":
                    "Default month. In days: " + ", ".join(f"{p} {d}" for p, d in C.PERIODS.items()) + "."},
        "n": {"type": "integer", "description": "How many, default 10, max 25."},
        "direction": {"type": "string", "enum": ["gain", "loss"]},
        "rank_by": {"type": "string", "enum": ["dollars", "percent"], "description": "Default dollars."}}),
    _t("owned_cards", C.owned_cards,
       "List MY cards ranked by current market price or by total value (price x quantity). Use for any question "
       "about my most or least expensive card(s): 'the single most expensive card I own' (limit 1), 'top 10 cards', "
       "'my cheapest cards', 'most valuable cards in a set'. You cannot know which cards I own without it. "
       "It also returns the combined value of the cards it lists: use that for 'what are my top 10 worth altogether'. "
       "Not for the price of a card I name, such as 'my Pikachu': use search_cards, and if several cards match, ask which one.",
       {"sort_by": {"type": "string", "enum": ["price", "total_value"], "description": "Default price."},
        "direction": {"type": "string", "enum": ["highest", "lowest"], "description": "Default highest."},
        "limit": {"type": "integer", "description": "How many, default 10, max 50."},
        "set": {"type": "string", "description": "Optional set name to restrict to."}}),
    _t("missing_cards", C.missing_cards,
       "Cards in a set that I do NOT own, with what they cost now and the total cost. Also use it for what a whole set "
       "would cost: without a saved collection, every card counts as missing.",
       {"set": {"type": "string", "description": "Set name, e.g. 'Jungle' or 'Brilliant Stars'."},
        "limit": {"type": "integer", "description": "Default 20, max 50."},
        "sort_by": {"type": "string", "enum": ["price", "number"]}}, ["set"]),
    _t("rank_all_cards", A.rank_all_cards,
       "The most or least expensive of ALL Pokemon cards in existence, whoever owns them. Use for 'the 10 most expensive "
       "Pokemon cards', 'most valuable card in Jungle', 'most expensive Charizard'. Not for MY cards: use owned_cards for those.",
       {"direction": {"type": "string", "enum": ["highest", "lowest"], "description": "Default highest."},
        "limit": {"type": "integer", "description": "How many, default 10, max 25."},
        "set": {"type": "string", "description": "Optional set name to restrict to."},
        "generation": {"type": "integer", "description": "Optional generation, 1 to 10."},
        "rarity": {"type": "string", "description": "Optional, e.g. 'Secret Rare'."},
        "name": {"type": "string", "description": "Optional Pokemon or card name, e.g. 'Charizard'."}}),
    _t("count_cards", A.count_cards,
       "How many Pokemon cards and how many sets exist, in total or in one generation, or how many cards have a given name or rarity. "
       "People may call sets 'collections', 'series' or 'expansions': 'how many collections are there' means sets. "
       "For the size of one set use list_sets. Not for MY cards: use get_collection_value for those.",
       {"generation": {"type": "integer", "description": "Optional generation, 1 to 10."},
        "rarity": {"type": "string", "description": "Optional, e.g. 'Secret Rare'."},
        "name": {"type": "string", "description": "Optional Pokemon or card name, e.g. 'Pikachu'."},
        "by_generation": {"type": "boolean", "description": "true for the count in each generation, in one call: "
                                                            "'how many cards per generation'."}}),
    _t("explain_term", G.explain_term,
       "What a card-collecting term means, such as 'shadowless', '1st edition', 'reverse holo' or 'PSA'. "
       "ALWAYS use this for 'what does ... mean'; do not define terms from memory.",
       {"term": {"type": "string"}}, ["term"]),
]
BY_NAME = {t["name"]: t for t in TOOLS}


# Current-prices-only mode (a website without past prices): these tools and options are not offered, and not run if asked for.
HISTORY_TOOLS = {"collection_value_history", "card_price_history", "top_movers"}
COLLECTION_TOOLS = {"get_collection_value", "collection_value_history", "top_movers", "owned_cards"}
NO_COLLECTION = ("This visitor has not uploaded a collection, so there is nothing to look up. Tell them to upload their checklist "
                 "on this page first. If they asked about Pokemon cards in general, use rank_all_cards or count_cards instead.")
HISTORY_ARGS = {"get_card_price": "date", "get_collection_value": "date"}
NO_HISTORY = "Past prices and changes over time are not available here. Only current prices are."
_CURRENT_DESCRIPTIONS = {
    "get_card_price": "Current TCGplayer prices for one card, per printing. Needs product_id from search_cards.",
    "get_collection_value": "Current total value of MY collection, plus how many cards could not be valued. "
                            "With breakdown, also how many cards I own per generation or set. "
                            "Use for 'what is my collection worth'.",
}


def ollama_specs(current_only: bool = False) -> list[dict]:
    specs = []
    for t in TOOLS:
        name, description, parameters = t["name"], t["description"], t["parameters"]
        if current_only:
            if name in HISTORY_TOOLS:
                continue
            description = _CURRENT_DESCRIPTIONS.get(name, description)
            props = {k: v for k, v in parameters["properties"].items() if k != HISTORY_ARGS.get(name)}
            parameters = {**parameters, "properties": props}
        specs.append({"type": "function", "function": {"name": name, "description": description,
                                                       "parameters": parameters}})
    return specs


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
        if typ == "boolean" and not isinstance(value, bool):
            return str(value).strip().lower() in ("true", "1", "yes")
    except (TypeError, ValueError):
        raise ValueError(f"expected {typ}, got {value!r}")
    return value


def has_collection(ctx) -> bool:
    """Whether there are any saved cards for this user. Call inside ctx.session()."""
    return ctx.conn.execute(f"select exists (select 1 from {ctx.scope.owned_sql()} own)").fetchone()[0]


def call_tool(ctx, name: str, args) -> dict:
    """Run a tool by name. Never raises: bad names, bad arguments and crashes become {'error': ...}."""
    current_only = bool(getattr(getattr(ctx, "scope", None), "current_only", False))
    tool = BY_NAME.get(name)
    if not tool:
        offered = [n for n in BY_NAME if not (current_only and n in HISTORY_TOOLS)]
        return {"error": f"Unknown tool '{name}'. Available: {', '.join(offered)}."}
    if current_only and name in HISTORY_TOOLS:
        return {"error": NO_HISTORY}
    if isinstance(args, str):
        try:
            args = json.loads(args or "{}")
        except json.JSONDecodeError:
            return {"error": "Arguments were not valid JSON."}
    args = dict(args or {})
    # Refuse rather than ignore a date, so today's price can't be passed off as a past one.
    if current_only and args.get(HISTORY_ARGS.get(name)) not in (None, ""):
        return {"error": f"{NO_HISTORY} Leave out '{HISTORY_ARGS[name]}' to get the current figure."}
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
            if name in COLLECTION_TOOLS and not has_collection(ctx):
                return {"error": NO_COLLECTION}
            out = tool["fn"](ctx, **clean)
    except Exception:
        log.exception("tool %s crashed", name)
        return {"error": "The tool failed internally. Try different arguments or another tool."}
    if unknown and isinstance(out, dict):
        out["ignored_arguments"] = unknown
    return out
