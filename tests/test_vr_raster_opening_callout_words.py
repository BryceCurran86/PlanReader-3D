"""Raster opening callouts match whole words, never substrings of other words."""
import pytest

from pb_vr_source_plan_scene_builder import _callout_hit, _callout_words

WINDOW = dict(codes=("SGW", "AW", "FG", "DH", "OBS", "WIN"), stems=("WINDOW",))
SLIDING = dict(codes=("SGD",), stems=("STACK", "BIFOLD", "SLID"))


@pytest.mark.parametrize("text", ["AW", "AW1", "aw 02", "SGW2A", "WIN", "WINDOW", "WINDOWS", "W03 / DH", "OBS-1"])
def test_window_callouts_are_recognised(text):
    assert _callout_hit(_callout_words([text]), **WINDOW)


@pytest.mark.parametrize("text", [
    "DRAWERS",            # contains AW
    "WINTER COURT",       # contains WIN
    "THRESHOLD",          # contains DH? no, but HOLD/SH families must not leak
    "LAWN", "AWNING",     # AW + letters is a word, not a schedule code
    "CONFIGURE",          # contains FG? no -- FIG
    "ROBES", "SHOWER", "FIXED GLASS NOTE",
])
def test_words_containing_codes_are_not_window_callouts(text):
    assert not _callout_hit(_callout_words([text]), **WINDOW)


def test_sliding_stems_and_codes():
    assert _callout_hit(_callout_words(["SLIDING DOOR"]), **SLIDING)
    assert _callout_hit(_callout_words(["STACKER"]), **SLIDING)
    assert _callout_hit(_callout_words(["SGD3"]), **SLIDING)
    assert not _callout_hit(_callout_words(["COLLIDE"]), **SLIDING)   # SLID only as a word start


def test_words_are_split_on_punctuation_and_uppercased():
    assert _callout_words(["aw-01/b", "  "]) == ("AW", "01", "B")
