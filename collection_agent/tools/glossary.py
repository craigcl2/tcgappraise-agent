"""Card-collecting terms, written down so the model doesn't define them from memory.

Each entry: the term, other ways people write it, and what it means.
"""
from rapidfuzz import fuzz, process

from .normalize import compact

TERMS = [
    ("shadowless", ["no shadow"],
     "An early English Base Set printing with no drop shadow along the right and bottom edges of the picture frame. "
     "It came after the 1st Edition run and before the common Unlimited printing, so it is scarcer and worth more than Unlimited. "
     "1st Edition Base Set cards have no shadow either. TCGplayer lists both under the set 'Base Set (Shadowless)'."),
    ("1st edition", ["first edition", "1st ed"],
     "A card from a set's first print run, marked with an 'Edition 1' stamp near the picture. Most English sets from Base Set "
     "(1999) to Neo Destiny (2002) had them, but Base Set 2 did not. They usually sell for more than the Unlimited version."),
    ("unlimited", ["unlimited edition"],
     "A card printed after the 1st Edition run, without the stamp. For Base Set it usually means the common version with the drop shadow."),
    ("holofoil", ["holo", "holographic", "foil"], "A card whose picture has a shiny foil finish."),
    ("reverse holofoil", ["reverse holo", "rev holo"],
     "A card with the foil on everything except the picture. Most sets since Legendary Collection (2002) have a reverse holo of most cards."),
    ("secret rare", [], "A card numbered above the set's printed total, for example 201/198."),
    ("full art", [], "A card whose artwork covers the whole card instead of a framed box."),
    ("alternate art", ["alt art", "alternative art"],
     "A version of a card with different, usually scenic, artwork. Often the most valuable version of that card in its set."),
    ("illustration rare", [], "A full-art card from 2023 onwards showing the Pokemon in a scene. The rarity has one gold star."),
    ("special illustration rare", ["sir"],
     "A rarer step above illustration rare, from 2023 onwards, used for ex cards and Supporters. The rarity has two gold stars."),
    ("hyper rare", ["gold card", "gold rare"], "A gold-coloured card numbered above the set's printed total, in sets from 2023 onwards."),
    ("rainbow rare", [], "A secret rare with rainbow-coloured texture, mostly from Sun & Moon and Sword & Shield sets (2017 to 2022)."),
    ("gold star", ["star card", "pokemon star"],
     "A very rare card with a star after the Pokemon's name, usually showing its shiny colouring, from sets released 2004 to 2007."),
    ("ex, EX, GX, V, VMAX and VSTAR", ["ex", "gx", "v", "vmax", "vstar", "v card", "pokemon ex"],
     "Extra-powerful cards that give up more than one prize card when knocked out. Lowercase ex: 2003 to 2007 and again since 2023. "
     "Capital EX: 2012 to 2016. GX: 2017 to 2019. V, VMAX and VSTAR: 2020 to 2023."),
    ("promo", ["promotional card", "black star promo"],
     "A card given out outside normal booster packs, such as in boxes, at events or with films."),
    ("error card", ["misprint"], "A card with a printing mistake. Some known mistakes are collected and listed as their own version."),
    ("grading", ["graded", "psa", "bgs", "cgc", "psa 10", "slab", "graded card"],
     "Having a company such as PSA, BGS or CGC check a card and seal it in a case (a 'slab') with a score, usually out of 10. "
     "PSA calls its top score, 10, Gem Mint. "
     "High grades can sell for far more. The prices here are for ungraded cards."),
    ("raw", ["raw card", "ungraded"], "A card that has not been graded. The prices here are for raw cards."),
    ("condition", ["near mint", "nm", "lightly played", "lp", "moderately played", "mp", "heavily played", "hp", "damaged"],
     "How worn a card is. TCGplayer uses Near Mint, Lightly Played, Moderately Played, Heavily Played and Damaged. "
     "The prices here are not broken down by condition."),
    ("market price", ["market value"], "TCGplayer's estimate of what a card sells for, based on recent sales on TCGplayer."),
    ("low price", ["low"], "The cheapest current listing on TCGplayer. It is an asking price, not a sale, and can be for a worn card."),
    ("code card", ["online code"], "A slip from a booster pack or box with a code for the online game. Not a playable card."),
    ("rarity symbols", ["rarity symbol", "circle diamond star"],
     "The mark near the card number: a circle is common, a diamond is uncommon and a star is rare. Newer sets add more symbols for higher rarities."),
    ("WOTC", ["wizards of the coast", "vintage"],
     "Wizards of the Coast, which published the English cards from 1999 to 2003. Collectors often call cards from this time vintage."),
    ("booster pack", ["booster box", "sealed", "sealed product", "etb", "elite trainer box"],
     "A sealed pack of random cards from one set. Packs, boxes and other sealed products are not priced here, only single cards."),
]
_INDEX = {compact(w): i for i, (term, also, _) in enumerate(TERMS) for w in (term, *also)}


def explain_term(ctx, term: str) -> dict:
    key = compact(term)
    i = _INDEX.get(key)
    if i is None and len(key) >= 5:
        best = process.extractOne(key, [k for k in _INDEX if len(k) >= 5], scorer=fuzz.ratio, score_cutoff=80)
        i = _INDEX[best[0]] if best else None
    if i is None:
        return {"error": f"'{term}' is not in the glossary. Say you don't have a definition for it.",
                "terms": [t for t, _, _ in TERMS]}
    return {"term": TERMS[i][0], "meaning": TERMS[i][2]}
