"""A gap read as glass, with a door's number printed against it, is a door."""
import pytest

from pb_residential_wall_gap_openings import doors_by_the_mark_beside

MM = 35.0


def _gap(x0, y0, x1, y1, **more):
    return {"opening_category": "window", "bounds_pdf_pts": [x0, y0, x1, y1], "gap_width_mm": max(x1 - x0, y1 - y0) * MM, **more}


def _word(text, x, y):
    return (x, y, x + 20.0, y + 10.0, text)


@pytest.mark.parametrize("mark", ["DR-03", "D3", "DT03"])
def test_a_door_number_against_a_gap_makes_it_a_sliding_door(mark):
    o = _gap(100, 100, 123, 103)
    doors_by_the_mark_beside([o], [_word(mark, 101, 105)], mm_per_pt=MM)
    assert (o["opening_category"], o["label"]) == ("sliding_door", mark)


def test_the_same_number_led_off_to_one_side_names_the_gap_of_the_same_size():
    near, led, other = _gap(100, 100, 123, 103), _gap(300, 100, 323, 103), _gap(500, 100, 551, 103)
    doors_by_the_mark_beside([near, led, other], [_word("DR-03", 101, 105), _word("DR-03", 325, 83), _word("DR-03", 553, 83)], mm_per_pt=MM)
    assert [o["opening_category"] for o in (near, led, other)] == ["sliding_door", "sliding_door", "window"]


def test_a_window_keeps_its_own_number_and_a_shared_or_distant_one_names_nothing():
    tagged, both, far = _gap(100, 100, 123, 103, label="W1"), _gap(300, 100, 323, 103), _gap(500, 100, 523, 103)
    doors_by_the_mark_beside([tagged, both, far], [_word("D1", 101, 105), _word("D2", 301, 105), _word("W2", 301, 88), _word("D3", 501, 140)], mm_per_pt=MM)
    assert {o["opening_category"] for o in (tagged, both, far)} == {"window"}


def test_a_number_level_with_a_swinging_door_near_it_names_that_door_not_the_gap():
    gap = _gap(100, 100, 123, 103)
    swing = {"opening_category": "door", "bounds_pdf_pts": [132, 98, 136, 124], "label": None}
    doors_by_the_mark_beside([gap, swing], [_word("DT04", 101, 105)], mm_per_pt=MM)
    assert gap["opening_category"] == "window" and not gap.get("label")
