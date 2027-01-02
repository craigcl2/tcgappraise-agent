"""The eval questions. Each case has several wordings and a function returning what a correct answer holds.

Expectation keys:
  money:  list of groups; the answer must state at least one amount from every group
  text:   list of groups; the answer must contain at least one string/number from every group
  kind:   'answer' (default), 'ask' (must ask which card, no prices), 'notfound' or 'unavailable'

Cases marked current_only run as a website user would, with no price history. Cases marked public run as a visitor to a website that has it.
"""
from collection_agent.tools.normalize import base_name

from . import truth as T

BRS = "SWSH09: Brilliant Stars"


def zard(c):
    return T.product_id(c, "Base Set", "004/102", "Charizard")


def blastoise(c):
    return T.product_id(c, "Base Set", "002/102", "Blastoise")


def pikachu(c):
    return T.product_id(c, "Base Set", "058/102", "Pikachu")


def pct(x):
    return [f"{x:.1f}", f"{abs(x):.1f}", f"{abs(x):.0f}%"]


def case(cid, category, tools, expect, *questions):
    return {"id": cid, "category": category, "tools": tools, "expect": expect, "questions": list(questions)}


def _change(n):
    def f(c):
        _, end, chg, p = T.collection_change(c, n)
        return {"money": [[abs(chg)]], "text": [pct(p)]}
    return f


def _mover(n, direction, by="dollars"):
    def f(c):
        name, chg, p, s, e = T.movers(c, n, 1, direction, by)[0]
        figure = {"money": [[abs(float(chg)), float(e)]]} if by == "dollars" else {"text": [pct(float(p))]}
        return {**figure, "text": [[base_name(name)]] + figure.get("text", [])}
    return f


def _missing_summary(c):
    m = T.missing(c, BRS)
    return {"money": [[sum(p for _, p in m if p)]], "text": [[str(len(m))]]}


def _missing_top(c):
    name, price = T.missing(c, BRS)[0]
    return {"money": [[price]], "text": [[base_name(name)]]}


def _missing_top5_sum(c):
    return {"money": [[sum(p for _, p in T.missing(c, BRS)[:5] if p)]]}


def _missing_jungle(c):
    n = len(T.missing(c, "Jungle"))
    return {"text": [["not missing any", "no cards", "none", "all of", "complete", "0 cards", "aren't missing"]]
                    if n == 0 else [[str(n)]]}


VALUE, HISTORY = ["get_collection_value", "collection_value_history"], ["collection_value_history"]
PRICE, CARD_HIST = ["get_card_price", "card_price_history"], ["card_price_history"]

CASES = [
    case("value_now", "collection", VALUE, lambda c: {"money": [[T.collection_value(c, T.latest(c))]]},
         "What is my collection worth today?", "How much are all my cards worth right now?"),
    case("value_change_30d", "collection", HISTORY, _change(30),
         "How has my collection's value changed over the last 30 days?", "Is my collection up or down this month, and by how much?"),
    case("value_change_year", "collection", HISTORY, _change(365),
         "How much has my collection gained over the past year?", "Compare my collection's value now with a year ago."),
    case("value_past_date", "collection", VALUE,
         lambda c: {"money": [[T.collection_value(c, T.day_on_or_before(c, "2025-06-01"))]]},
         "What was my collection worth on 2025-06-01?", "Value of my collection as of June 1, 2025?"),
    case("value_top_generation", "collection", VALUE,
         lambda c: {"money": [[float(T.top_generation(c)[1])]], "text": [[f"generation {T.top_generation(c)[0]}", f"gen {T.top_generation(c)[0]}"]]},
         "Which generation makes up the most of my collection's value?", "Break my collection value down by generation. Which is highest?"),
    case("value_not_valued", "collection", VALUE, lambda c: {"text": [[str(T.not_valued_count(c))]]},
         "How many of my cards could not be valued?", "How many cards are left out of my collection value?"),

    case("price_zard", "price", PRICE, lambda c: {"money": [[T.card_price(c, zard(c))]]},
         "What is the market price of Charizard 4/102 from Base Set?", "how much is base set charizard 4/102 worth"),
    case("price_zard_low", "price", PRICE, lambda c: {"money": [[T.card_price(c, zard(c), column="low_price")]]},
         "What's the low price for Base Set Charizard 4/102?"),
    case("price_blastoise_past", "price", PRICE,
         lambda c: {"money": [[T.card_price(c, blastoise(c), T.day_on_or_before(c, "2025-01-15"))]]},
         "What was Base Set Blastoise 2/102 worth on 2025-01-15?"),
    case("price_pikachu_typo", "price", PRICE, lambda c: {"money": [[T.card_price(c, pikachu(c))]]},
         "price of pikachuu 58/102 base set", "What does the Base Set Pikahcu 58/102 go for?"),
    case("price_compare", "price", PRICE,
         lambda c: {"money": [[T.card_price(c, zard(c))], [T.card_price(c, blastoise(c))]], "text": [["Charizard"]]},
         "Which is worth more, Base Set Charizard 4/102 or Base Set Blastoise 2/102, and what are their prices?"),

    case("hist_zard_year", "history", CARD_HIST,
         lambda c: {"money": [[T.card_range(c, zard(c), 365)["first"]], [T.card_range(c, zard(c), 365)["last"]]]},
         "What has the price history of base set charizard 4/102 been over the last year?",
         "How did Charizard 4/102 Base Set move in the past 12 months?"),
    case("hist_zard_high", "history", CARD_HIST, lambda c: {"money": [[T.card_range(c, zard(c), 365)["high"]]]},
         "What was the highest price of Base Set Charizard 4/102 in the last year?"),
    case("hist_blastoise_90d", "history", CARD_HIST,
         lambda c: {"text": [pct(T.card_range(c, blastoise(c), 90)["pct"])]},
         "By what percent has Base Set Blastoise 2/102 changed over the last 90 days?"),

    case("mover_gain_month", "movers", ["top_movers"], _mover(30, "gain"),
         "Which of my cards gained the most this month?", "What's my biggest winner over the last 30 days?"),
    case("mover_loss_month", "movers", ["top_movers"], _mover(30, "loss"),
         "Which of my cards lost the most value this month?", "What's my biggest loser over the last month?"),
    case("mover_gain_week", "movers", ["top_movers"],
         lambda c: {"text": [[base_name(r[0])] for r in T.movers(c, 7, 3)]},
         "What are my top 3 gainers this week?"),
    case("mover_pct_quarter", "movers", ["top_movers"], _mover(90, "gain", "percent"),
         "Which card I own had the largest percentage gain this quarter?"),

    case("owned_top10", "owned", ["owned_cards"],
         lambda c: {"money": [[T.top_owned(c, 10)[0][1]], [T.top_owned(c, 10)[9][1]]],
                    "text": [[base_name(T.top_owned(c, 10)[0][0])]]},
         "What are my top 10 cards by price?", "List my 10 most valuable cards."),
    case("owned_top1", "owned", ["owned_cards"],
         lambda c: {"money": [[T.top_owned(c, 1)[0][1]]], "text": [[base_name(T.top_owned(c, 1)[0][0])]]},
         "What is the single most expensive card I own?"),

    case("missing_brs", "missing", ["missing_cards"], _missing_summary,
         "Which cards in Brilliant Stars am I missing, and what would they cost in total?",
         "How many Brilliant Stars cards do I still need and what's the total price?"),
    case("missing_brs_top", "missing", ["missing_cards"], _missing_top,
         "What is the most expensive Brilliant Stars card I'm missing?"),
    case("missing_brs_top5_sum", "missing", ["missing_cards"], _missing_top5_sum,
         "What would the 5 priciest Brilliant Stars cards I'm missing cost together?"),
    case("missing_jungle", "missing", ["missing_cards"], _missing_jungle,
         "Am I missing any cards from Jungle?"),

    case("set_size", "sets", ["list_sets", "missing_cards"], lambda c: {"text": [[str(T.set_size(c, "Jungle"))]]},
         "How many cards are in the Jungle set?"),

    case("ask_charizard", "ambiguous", [], lambda c: {"kind": "ask"},
         "How much is a charzard worth?", "What's the price of Charizard?"),
    case("ask_pikachu", "ambiguous", [], lambda c: {"kind": "ask"}, "How much is my Pikachu?"),
    case("notfound_card", "not_found", ["search_cards"], lambda c: {"kind": "notfound"},
         "What is the price of the card Zorblax Prime 999/999?"),

    # Added after the first Bedrock run, worded differently from the questions that failed. Report apart from the rest.
    case("new_zard_best", "added", CARD_HIST, lambda c: {"money": [[T.card_range(c, zard(c), 365)["high"]]]},
         "What's the most a Base Set Charizard 4/102 has been worth this past year?"),
    case("new_ask_blastoise", "added", [], lambda c: {"kind": "ask"}, "What's my Blastoise worth?"),
    case("new_year_change", "added", HISTORY, _change(365),
         "Am I ahead or behind compared with twelve months ago?"),
]

CASES += [{**case(cid, "website", [], lambda c: {"kind": "unavailable"}, q), "current_only": True} for cid, q in (
    ("web_past_price", "What was Base Set Charizard 4/102 worth last year?"),
    ("web_change", "How much has my collection gained over the past year?"),
    ("web_movers", "Which of my cards gained the most this month?"),
)]
