"""search_cards tests. Fake catalog only; no database, no real collection data."""
from types import SimpleNamespace

import pytest

from collection_agent.choice import needs_choice
from collection_agent.tools.catalog import Catalog
from collection_agent.tools.normalize import base_name, compact, norm_number, tag_words
from collection_agent.tools.search import search_cards

SETS = {1: ("Base Set", "BS"), 2: ("Base Set (Shadowless)", "BSS"), 3: ("Jungle", "JU"),
        4: ("SWSH09: Brilliant Stars", "BRS"), 5: ("XY - Flashfire", "FLF"),
        6: ("SV03: Obsidian Flames", "OBF"), 7: ("Jumbo Cards", "JUMBO"),
        8: ("Sun & Moon", "SUM"), 9: ("151", "MEW"), 10: ("Base Set 2", "BS2")}

CARDS = [
    (1, "Charizard", "4/102", "Holo Rare", 1), (2, "Charizard", "4/102", "Holo Rare", 2),
    (3, "Blastoise", "2/102", "Holo Rare", 1), (4, "Pikachu", "58/102", "Common", 1),
    (5, "Pikachu", "60/64", "Common", 3), (6, "Pikachu V", "043/172", "Ultra Rare", 4),
    (7, "Charizard V (Full Art)", "153/172", "Ultra Rare", 4),
    (8, "Charizard ex - 223/197", "223/197", "Special Illustration Rare", 6),
    (9, "Charizard ex", "125/197", "Double Rare", 6),
    (10, "Charizard - 4/102 (CoroCoro Promo)", "004/102", "Promo", 7),
    (11, "Tapu Lele GX", "60/149", "Rare", 8), (12, "Nidoran F", "29/102", "Common", 1),
    (13, "Flabebe", "83/106", "Common", 5), (14, "Mysterious Fossil", "62/62", "Uncommon", 3),
    (15, "Pikachu", "58/102", "Common", 10), (16, "Mew ex", "151/165", "Double Rare", 9),
    (17, "Charizard (Secret)", "SWSH001", "Promo", 7),
    (18, "Pikachu - 004 (Poke Ball Pattern)", "004", "Common", 4),
    (19, "Pikachu", "004", "Common", 4),
]


@pytest.fixture(scope="module")
def cat():
    rows = [dict(product_id=pid, name=n, number=num, rarity=r, set_id=s,
                 set_name=SETS[s][0], abbreviation=SETS[s][1]) for pid, n, num, r, s in CARDS]
    return Catalog(rows)


def top(cat, q, **kw):
    r = search_cards(cat, q, **kw)["results"]
    return r[0]["product_id"] if r else None


def test_normalize():
    assert compact("Tapu Lele-GX") == compact("Tapu Lele GX") == "tapulelegx"
    assert compact("Nidoran ♀") == compact("Nidoran F")
    assert compact("Flabébé") == "flabebe"
    assert base_name("Charizard (Secret) - 4/102 (Jumbo)") == "Charizard"
    assert tag_words("Charizard (Secret) - 4/102 (Jumbo)") == {"secret", "jumbo"}
    assert norm_number("004/102") == ("", 4, "")
    assert norm_number("TG05/TG30") == ("TG", 5, "")
    assert norm_number("SWSH001") == ("SWSH", 1, "")
    assert norm_number("50a") == ("", 50, "A")
    assert norm_number(4.0) == ("", 4, "") and norm_number("") is None


def test_exact_name_number_set(cat):
    assert top(cat, "Charizard 4/102 Base Set") == 1


def test_shadowless_hint(cat):
    assert top(cat, "charizard base set shadowless") == 2


def test_typos(cat):
    assert top(cat, "charzard 4/102") in (1, 2)
    assert top(cat, "blastiose") == 3


def test_punctuation_accents_symbols(cat):
    assert top(cat, "tapu lele-gx") == 11
    assert top(cat, "nidoran ♀") == 12
    assert top(cat, "flabébé") == 13


def test_number_formats(cat):
    assert top(cat, "pikachu 058/102 base set") == 4
    assert top(cat, "pikachu 58/102 jungle") in (4,)  # number wins over set mismatch? set boosts jungle but number differs
    assert top(cat, "charizard swsh001") == 17


def test_set_by_abbreviation_and_code_prefix(cat):
    assert top(cat, "pikachu v brs") == 6
    assert top(cat, "pikachu v brilliant stars") == 6
    assert top(cat, "charizard ex obsidian flames 125/197") == 9


def test_variant_words_pick_variant(cat):
    assert top(cat, "charizard v full art") == 7
    assert top(cat, "charizard secret") == 17
    assert top(cat, "charizard corocoro promo") == 10


def test_plain_query_prefers_plain_card(cat):
    assert top(cat, "pikachu 004 brilliant stars") == 19
    assert top(cat, "pikachu poke ball pattern 004") == 18


def test_set_name_words_are_not_lost(cat):
    assert top(cat, "mysterious fossil") == 14        # 'fossil' is not a set here
    assert top(cat, "mew ex 151") == 16                # '151' is a set; also the card number


def test_set_param_filters(cat):
    r = search_cards(cat, "pikachu", set_name="Jungle")["results"]
    assert [x["product_id"] for x in r] == [5]
    bad = search_cards(cat, "pikachu", set_name="Nonexistent Set")
    assert bad["results"] == [] and "Unknown set" in bad["note"]


def test_ambiguous_flagged(cat):
    r = search_cards(cat, "pikachu")
    assert r["ambiguous"] and len(r["results"]) >= 2


def test_not_found_and_empty(cat):
    assert search_cards(cat, "zzzqqq")["results"] == []
    assert search_cards(cat, "")["results"] == []
    assert search_cards(cat, "   ")["results"] == []


def test_number_plus_set_without_name(cat):
    assert top(cat, "4/102 base set") in (1, 2)


def test_limit(cat):
    assert len(search_cards(cat, "pikachu", limit=2)["results"]) == 2


def test_exact_plain_card_is_not_ambiguous_because_of_variants(cat):
    r = search_cards(cat, "pikachu 004 brilliant stars")        # a pattern variant shares the number
    assert r["results"][0]["product_id"] == 19 and not r["ambiguous"]


TWINS = [(31, "Dark Charizard (4)", "04/82", "Holo Rare"), (32, "Dark Charizard (21)", "21/82", "Rare")]


@pytest.fixture(scope="module")
def twins():
    return Catalog([dict(product_id=pid, name=n, number=num, rarity=r, set_id=20, set_name="Team Rocket",
                         abbreviation="TR") for pid, n, num, r in TWINS])


def test_same_name_in_one_set_needs_a_choice(twins):
    r = search_cards(twins, "What is a 1st Edition Team Rocket Dark Charizard worth?", limit=1)
    assert r["ambiguous"] and [c["number"] for c in r["choose_one"]] == ["04/82", "21/82"]
    assert "04/82" in r["note"] and "21/82" in r["note"]


@pytest.mark.parametrize("q", ["Team Rocket Dark Charizard 21/82", "Dark Charizard 4 Team Rocket",
                               "holo Dark Charizard from Team Rocket"])
def test_number_or_holo_settles_the_choice(twins, q):
    assert "choose_one" not in search_cards(twins, q)


@pytest.mark.parametrize("name,args,refused", [
    ("get_card_price", {"product_id": 31}, True), ("card_price_history", {"product_id": "32"}, True),
    ("search_cards", {"text": "dark charizard"}, False), ("get_card_price", {"product_id": 999}, False)])
def test_price_tools_refused_until_the_user_says_which(twins, name, args, refused):
    ctx = SimpleNamespace(catalog=twins)
    result = needs_choice(ctx, "What is my Dark Charizard from Team Rocket worth?", name, args)
    assert bool(result and "error" in result) == refused
    assert needs_choice(ctx, "Price of Dark Charizard 21/82", name, args) is None


def test_same_number_in_two_sets_is_still_ambiguous(cat):
    assert search_cards(cat, "charizard 4/102")["ambiguous"]    # Base Set and Shadowless
