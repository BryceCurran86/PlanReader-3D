"""Plans print some rooms short. The name is spelled out once, when it is read, so every trade sorts the room the same way."""
import pytest

from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE
from pb_residential_room_cells import spelled_out


@pytest.mark.parametrize("printed, name", [
    ("P'DR", "POWDER"), ("PDR", "POWDER"), ("PWDR", "POWDER"), ("PWD", "POWDER"), ("P'TRY", "PANTRY"), ("P\u00b4TRY", "PANTRY"),
    ("WET RM.", "WET ROOM"), ("W.C.", "WC"), ("W.C", "WC"), ("WC", "WC"), ("L'DRY", "L'DRY"), ("POWDER", "POWDER"), ("PANTRY", "PANTRY"),
])
def test_a_short_name_is_a_room_and_is_spelled_out(printed, name):
    assert _OUTLINED_ROOM_RE.search(printed)
    assert spelled_out(printed) == name


@pytest.mark.parametrize("word", ["ENTRY", "DR", "TRY", "WET", "PDRX", "DRAWN"])
def test_other_words_are_left_alone(word):
    assert spelled_out(word) == word
