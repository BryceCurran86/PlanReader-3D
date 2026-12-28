"""An opening named with its size on a dimension line stands in the wall behind that line, between its ticks."""
from types import SimpleNamespace

from pb_residential_dimension_line_openings import openings_named_on_dimension_lines, tagged_sizes

MM = 35.0
WALL = {"outer_ring_pdf_pts": [[100, 100], [400, 100], [400, 300], [100, 300]]}


def _l(x0, y0, x1, y1):
    return ("l", SimpleNamespace(x=x0, y=y0), SimpleNamespace(x=x1, y=y1))


def _chain(y, *ticks):
    return [{"items": [_l(ticks[0], y, ticks[-1], y), *(_l(x, y - 5, x, y + 5) for x in ticks)]}]


def _size(mid, y, text, wide=30):
    return (text, (mid - wide / 2, y - 9, mid + wide / 2, y - 1))


def test_a_tag_and_its_size_place_the_opening_in_the_wall_they_face():
    lines = _chain(60, 100, 150, 210, 400)                                                   # 60 pt at 35 mm: 2,100 wide
    (o,) = openings_named_on_dimension_lines([_size(180, 60, "W4 2100")], lines, WALL, [], mm_per_pt=MM)
    assert (o["label"], o["opening_category"], o["gap_width_mm"]) == ("W4", "window", 2100.0)
    x0, y0, x1, y1 = o["bounds_pdf_pts"]
    assert (x0, y0, x1) == (150, 100, 210) and 100 < y1 < 105                                # inside the outline, from its outside face
    below = _chain(340, 100, 150, 210, 400)
    (o,) = openings_named_on_dimension_lines([_size(180, 340, "D3 2100")], below, WALL, [], mm_per_pt=MM)
    assert o["opening_category"] == "sliding_door" and o["bounds_pdf_pts"][3] == 300 and o["bounds_pdf_pts"][1] > 295


def test_a_size_the_ticks_do_not_bear_out_or_an_opening_already_read_adds_nothing():
    lines = _chain(60, 100, 150, 210, 400)
    assert not openings_named_on_dimension_lines([_size(180, 60, "W4 1500")], lines, WALL, [], mm_per_pt=MM)
    read = {"bounds_pdf_pts": [152, 100, 208, 107]}
    assert not openings_named_on_dimension_lines([_size(180, 60, "W4 2100")], lines, WALL, [read], mm_per_pt=MM)
    assert not openings_named_on_dimension_lines([_size(180, 60, "2100")], lines, WALL, [], mm_per_pt=MM)
    assert not openings_named_on_dimension_lines([_size(180, 60, "W4 2100")], lines, {}, [], mm_per_pt=MM)


def test_a_tag_over_or_beside_its_size_is_read_and_one_between_two_sizes_is_not():
    size = ("1080", (100, 50, 120, 60))
    assert [t[:2] for t in tagged_sizes([size, ("D1", (104, 38, 116, 48))])] == [("D1", "1080")]
    assert [t[:2] for t in tagged_sizes([size, ("D1", (84, 50, 96, 60))])] == [("D1", "1080")]
    assert not tagged_sizes([size, ("900", (60, 50, 80, 60)), ("W2", (84, 50, 96, 60))])
