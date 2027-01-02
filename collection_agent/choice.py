"""Checks on a tool call against the user's own question, before it runs.

Don't price a card the question didn't pin down.

search_cards flags two cards with the same name in one set, but a model can ignore the flag and
pick one. So the price tools are refused for those cards until the user's own words say which.
The check uses the user's question, not the model's search text, which may add a number.

And don't pass off an asking price as what a card was worth: see market_only.
"""
import json
import re

from collection_agent.tools.search import choice_note, search_cards

PRICE_TOOLS = ("get_card_price", "card_price_history")


def needs_choice(ctx, question: str, name: str, args) -> dict | None:
    """An error to hand the model instead of running the tool, or None to run it."""
    if name not in PRICE_TOOLS or not isinstance(args, dict):
        return None
    choose = search_cards(ctx.catalog, question).get("choose_one", [])
    if not any(str(c["product_id"]) == str(args.get("product_id")) for c in choose):
        return None
    return {"error": choice_note(choose)}


_LISTINGS = re.compile(r"\b(?:list(?:ed|ings?)|ask(?:ing|ed)|sellers?|direct|mid|price types?|(?:low|high) prices?)\b", re.I)


def market_only(question: str, name: str, args):
    """The arguments to use. A price history is market prices only, unless the question is about listings.

    Asked for the highest price over a year, models also fetch the "high" listing price and report that:
    one seller's asking price, several times what the card was worth.
    """
    if name != "card_price_history" or _LISTINGS.search(question):
        return args
    try:
        given = json.loads(args) if isinstance(args, str) else args        # Bedrock sends a JSON string
        return {k: v for k, v in given.items() if k != "price_types"}
    except (ValueError, AttributeError):
        return args                                                         # call_tool reports what's wrong with it
