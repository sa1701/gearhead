"""Unit tests for the feature check: does this car have the part the owner asks about?"""
import pytest

from src.brain import feature, gate
from src.brain.feature import (asks_about_missing_feature, parse_feature, parse_era,
                               words_in_manual)

CAR = "nissan-patrol-y61"
MANUAL = ["Release the Parking\nbrake lever.", "Heated seat relay", "Install a tachometer",
          "Air \ufb02ow sensor cir-\ncuit open"]


class _Brain:
    """Replies in order, and keeps every call."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture(autouse=True)
def manual(monkeypatch):
    feature._manual_text.cache_clear()
    monkeypatch.setattr(feature, "all_texts", lambda car: MANUAL)
    yield
    feature._manual_text.cache_clear()


@pytest.mark.parametrize("reply, expected", [
    ('{"feature": "electric parking brake"}', "electric parking brake"),
    ('Sure: {"feature":" horn "}', "horn"),
    ('{"feature": ""}', ""),
    ("the horn", ""),
    ('{"feature": "' + "x" * 61 + '"}', ""),
])
def test_parse_feature(reply, expected):
    assert parse_feature(reply) == expected


@pytest.mark.parametrize("reply, expected", [
    ('{"in_2000": "no"}', "no"),
    ('Sure. {"in_2000": "YES"}', "yes"),
    ('{"in_2000": "yes"} or {"in_2000": "no"}', ""),   # two answers is no answer
    ("no", ""),
])
def test_parse_era_reads_only_a_clear_answer(reply, expected):
    assert parse_era(reply) == expected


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


def test_a_question_that_names_no_part_goes_ahead_after_one_call():
    brain = _Brain('{"feature": ""}')
    assert not asks_about_missing_feature("turn key, nothing", CAR, brain)
    assert len(brain.calls) == 1


def test_a_part_the_manual_names_goes_ahead_without_the_second_question():
    brain = _Brain('{"feature": "heated seats"}')
    assert not asks_about_missing_feature("heated seats are cold", CAR, brain)
    assert len(brain.calls) == 1


def test_another_name_for_an_ordinary_part_goes_ahead():
    brain = _Brain('{"feature": "rev counter"}', '{"in_2000": "yes"}')
    assert not asks_about_missing_feature("rev counter is stuck", CAR, brain)


def test_a_different_kind_of_part_is_missing():
    brain = _Brain('{"feature": "electric parking brake"}',
                   '{"in_2000": "no"}')
    assert asks_about_missing_feature("electric parking brake stuck", CAR, brain)
    assert all(call["thinking"] is False for call in brain.calls)


@pytest.mark.parametrize("replies", [
    [RuntimeError("model is down")],
    ["no idea"],
    ['{"feature": "rev counter"}', RuntimeError("model is down")],
    ['{"feature": "rev counter"}', "not sure"],
])
def test_an_unclear_reply_or_a_failed_call_lets_the_question_ahead(replies):
    assert not asks_about_missing_feature("rev counter is stuck", CAR, _Brain(*replies))


def test_the_gate_declines_a_missing_feature_however_well_a_page_matches():
    brain = _Brain('{"feature": "electric parking brake"}',
                   '{"in_2000": "no"}')
    hits = [{"text": "Parking brake", "section": "Brakes", "page": 30, "rerank_score": 0.95}]
    assert not gate.covers("electric parking brake stuck", CAR, hits, brain)
