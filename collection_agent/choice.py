"""Don't price a card the question didn't pin down.

search_cards flags two cards with the same name in one set, but a model can ignore the flag and
pick one. So the price tools are refused for those cards until the user's own words say which.
The check uses the user's question, not the model's search text, which may add a number.
"""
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
