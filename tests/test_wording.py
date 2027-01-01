"""Unit tests for swapping everyday part names for the ones a manual uses."""
import pytest

from src.library import wording
from src.library.wording import NAMES, in_manual_words, words_in_manual

CAR = "nissan-patrol-y61"
MANUAL = ["Release the Parking\nbrake lever.", "Heated seat relay", "Install a tachometer",
          "Air \ufb02ow sensor cir-\ncuit open", "Hood lock", "Hood", "Glow plug", "Transmission",
          "Spiral cable", "Journal bearing"]


@pytest.fixture(autouse=True)
def manual(monkeypatch):
    texts = {CAR: MANUAL, "british-car": ["Adjust the handbrake cable.", "Open the bonnet."]}
    _clear()
    monkeypatch.setattr(wording, "all_texts", lambda car: texts.get(car, []))
    yield
    _clear()


def _clear():
    wording._manual_text.cache_clear()
    wording._swaps.cache_clear()


@pytest.mark.parametrize("words, found", [
    ("parking brake", True),            # across a line break, any case
    ("heated seats", True),             # a simple plural
    ("electric parking brake", False),
    ("brake parking", False),           # the order matters
    ("lever heated", False),            # never across two chunks
    ("meter", False),                   # whole words only
    ("air flow sensor", True),          # the PDF stores "fl" as one character
    ("sensor circuit", True),           # split over a line end
    ("", False),
])
def test_words_in_manual(words, found):
    assert words_in_manual(words, CAR) is found


@pytest.mark.parametrize("question, expected", [
    ("My handbrake is loose", "My parking brake is loose"),
    ("Rev Counter stuck", "tachometer stuck"),               # any case
    ("check the heater plugs", "check the glow plugs"),      # plurals stay plural
    ("bonnet catch rattles", "hood lock rattles"),           # the longer name wins over "bonnet"
    ("bonnets and a bonneted truck", "hoods and a bonneted truck"),   # whole words only
    ("the clockspring and both UJs", "the spiral cable and both journal bearings"),
    ("the parking brake is loose", "the parking brake is loose"),
    ("my clock\u017fpring clicks", "my clock\u017fpring clicks"),   # odd letters are left alone
    ("electric seat warmer is cold", "heated seat is cold"),
    ("my dynamo is cooked", "my dynamo is cooked"),          # this manual has no name for it
    ("", ""),
])
def test_owner_words_become_manual_words(question, expected):
    assert in_manual_words(question, CAR) == expected


def test_the_same_list_works_the_other_way_for_a_british_manual():
    assert in_manual_words("parking brake and hood", "british-car") == "handbrake and bonnet"


def test_a_car_with_no_manual_changes_nothing():
    assert in_manual_words("handbrake", "unknown-car") == "handbrake"


def test_names_are_lower_case_so_the_lookup_finds_them():
    assert all(name == name.lower() for group in NAMES for name in group)
