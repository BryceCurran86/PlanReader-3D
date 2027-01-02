"""The size lettered beside a window gives its height only where its width is the window's own (made-up openings)."""
import pytest

from pb_overseas_window_sizes import with_printed_sizes

WINDOW = {"opening_id": "a", "detector": "outer_wall_gap_by_its_own_pen", "opening_category": "window", "axis": "vertical",
          "measured_opening_width_mm": 609.6, "bounds_pdf_pts": [0, 0, 10, 36]}


def _height(text, **other):
    return with_printed_sizes([dict(WINDOW, **other)], None, 0, read=lambda page, bounds, turned: text)[0].get("height_mm")


@pytest.mark.parametrize("text, height", [
    (["24x48", "WINDOW"], 1219.2), (["24 X 48 WINDOW"], 1219.2), (["36x48"], None), (["24x48", "24x60"], None), ([], None), (["24x480"], None)])
def test_the_printed_size_of_this_width(text, height):
    assert _height(text) == height


def test_other_openings_are_left_alone():
    assert _height(["24x48"], detector="wall_band_gap") is None
    assert _height(["24x48"], opening_category="door") is None
    assert _height(["24x48"], height_mm=900.0) == 900.0
