"""CL06: bold outlined room names are not wall ink; walls and nibs beside them still are."""
import pytest

from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE, _is_lettering, _lettering_boxes


def token(text, *bbox, roi="plan_core"):
    return {"text": text, "bbox": list(bbox), "roi": roi}


TOKENS = [token("BED", 100, 50, 126, 62), token("4", 130, 50, 138, 61), token("M.P.R", 200, 50, 236, 62),
          token("820", 300, 50, 316, 60), token("7", 300, 90, 306, 98), token("NOTES", 400, 50, 440, 60, roi="title_right")]


@pytest.mark.parametrize("ink,lettering", [
    ((101, 51, 105, 61), True),      # a letter stem
    ((131, 51, 137, 60), True),      # the room number after the name
    ((201, 51, 235, 61), True),      # an initialled name
    ((98, 40, 104, 70), False),      # a wall that only passes the name
    ((101, 64, 112, 68), False),     # a nib just below it
    ((301, 51, 315, 59), False),     # beside a door size, ink stays wall
    ((301, 91, 305, 97), False),     # a lone digit is not a room number
    ((401, 51, 439, 59), False),     # title-block text is not on the plan
])
def test_only_ink_inside_a_read_word_is_lettering(ink, lettering):
    assert _is_lettering(*ink, _lettering_boxes(TOKENS)) is lettering


@pytest.mark.parametrize("name", ["MASTER", "MASTER BED", "MASTER BEDROOM", "M.P.R", "M.P.R.", "MPR", "MULTI-PURPOSE", "BED 2", "BEDROOM 1", "LDRY", "L'DRY"])
def test_room_names(name):
    assert _OUTLINED_ROOM_RE.search(name).group(0).rstrip(".") == name.rstrip(".")


@pytest.mark.parametrize("text", ["EMPRESS", "DUMPROOM", "PASTERN"])
def test_names_are_whole_words(text):
    assert not _OUTLINED_ROOM_RE.search(text)
