"""Pure-logic tests for the price/collection helpers (no database)."""
import pytest

from collection_agent.tools.prices import _sample, _types, resolve_printing

PRINTINGS = [(11, "Holofoil", None), (77, "Reverse Holofoil", None), (79, "1st Edition Holofoil", None), (10, "Normal", None)]


def test_sample_keeps_ends_and_caps():
    xs = list(range(500))
    s = _sample(xs, 30)
    assert len(s) <= 30 and s[0] == 0 and s[-1] == 499 and s == sorted(set(s))
    assert _sample([1, 2, 3], 30) == [1, 2, 3]


@pytest.mark.parametrize("text,name", [("holo", "Holofoil"), ("Reverse Holo", "Reverse Holofoil"),
                                       ("rev holo", "Reverse Holofoil"), ("1st edition holo", "1st Edition Holofoil"),
                                       ("normal", "Normal"), ("holofoil", "Holofoil")])
def test_resolve_printing(text, name):
    assert resolve_printing(PRINTINGS, text)[1] == name


@pytest.mark.parametrize("text", ["1st Edition", "1st", "first edition"])
def test_resolve_printing_holo_only_card(text):
    avail = [(1, "Unlimited Holofoil", None), (2, "1st Edition Holofoil", None)]
    assert resolve_printing(avail, text)[1] == "1st Edition Holofoil"
    assert resolve_printing(avail, "Unlimited")[1] == "Unlimited Holofoil"


def test_resolve_printing_prefers_exact_name_over_holo():
    avail = [(1, "1st Edition Holofoil", None), (2, "1st Edition", None)]
    assert resolve_printing(avail, "1st Edition")[1] == "1st Edition"


def test_resolve_printing_unknown():
    assert resolve_printing(PRINTINGS, "shiny gold") is None


def test_types():
    assert _types(None) == ["market"]
    assert _types("all") == ["market", "low", "mid", "high", "direct_low"]
    assert _types("market, low") == ["market", "low"]
    with pytest.raises(ValueError):
        _types("average")
