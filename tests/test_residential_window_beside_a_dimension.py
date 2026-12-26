"""A window with a plain figure printed near it is still a window."""
import pytest

from pb_residential_opening_rules import bind_nearest_opening_labels


def read(text, wide_pt=20.0, mm=30.0):
    window = {"opening_id": "w", "opening_category": "window", "bounds_pdf_pts": [100.0, 100.0, 100.0 + wide_pt, 102.0]}
    words = [(102.0, 106.0, 118.0, 112.0, t, 0, 0, k) for k, t in enumerate(text.split())]
    return bind_nearest_opening_labels([window], words, mm_per_pt=mm)[0]["opening_category"]


@pytest.mark.parametrize("text,wide_pt", [("600", 20.3), ("580", 20.3), ("1,390", 49.9)])
def test_a_step_bench_or_setting_out_size_does_not_make_it_a_door(text, wide_pt):
    assert read(text, wide_pt) == "window"


def test_a_door_leafs_width_still_does():
    assert read("870", 30.0) == "hinged_door"


@pytest.mark.parametrize("text,kind", [("1,500 VSD", "robe_slider"), ("1,500 RSD", "robe_slider"), ("1,500 SLD", "sliding_door")])
def test_a_width_said_to_be_a_sliding_door_is_one_and_not_a_swinging_door(text, kind):
    assert read(text, 49.9) == kind


def _named(tag, height, other=("W10", 60.0)):
    from pb_residential_opening_heights import OpeningHeightReader
    glass = {"opening_id": "g", "opening_category": "window", "bounds_pdf_pts": [100.0, 100.0, 142.0, 103.0]}
    words = [(115.0, 125.0, 127.0, 131.0, tag), (115.0, 103.0 + other[1], 127.0, 110.0 + other[1], other[0])]
    return OpeningHeightReader._named([glass], words, {"g": {"height_mm": height}})["g"].get("opening_category")


def test_glass_as_high_as_a_door_with_a_doors_tag_is_a_sliding_door():
    assert _named("D03", 2100.0) == "sliding_door"
    assert _named("W03", 2100.0) is None                       # a full-height window
    assert _named("D03", 1200.0) is None                       # no door is that low
    assert _named("D03", 2100.0, ("W10", 24.0)) is None        # two tags as near as each other
