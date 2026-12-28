"""Two dimension lines a hair apart in level but far apart along the sheet stay two lines."""
from pb_residential_scale_chains import _joined


def test_lines_far_apart_along_the_sheet_are_not_joined():
    assert _joined([(289.8, 500.0, 600.0), (289.9, 48.0, 56.0)]) == [(289.8, 500.0, 600.0), (289.9, 48.0, 56.0)]


def test_touching_pieces_are_one_line_whichever_way_they_are_drawn():
    assert _joined([(100.0, 50.0, 80.0), (100.1, 20.0, 50.1)]) == [(100.0, 20.0, 80.0)]
