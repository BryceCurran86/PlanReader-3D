"""Openings in walls drawn solid: found only where the gap is as wide as the size printed with the tag beside it."""
from shapely.geometry import Polygon, box

from pb_residential_wall_envelope import envelope_of_solid_walls
from pb_residential_wall_gap_openings import tagged_gaps_in_solid_walls

MM = 35.0
# a 90 mm wall along y = 100 with a 910 mm gap; the left part carries an extra point in its end, as drawn by some programs
LEFT = Polygon([(40, 100), (74, 100), (74, 101.7), (74, 102.6), (40, 102.6)])
RIGHT = box(100, 100, 140, 102.6)
SIZE = [(82, 118, 94, 125, "W05"), (82, 128, 94, 135, "910"), (82, 136, 94, 143, "900")]


def read(words, walls=(LEFT, RIGHT), **kw):
    return tagged_gaps_in_solid_walls(list(walls), mm_per_pt=MM, words=words, **kw)


def test_gap_as_wide_as_its_printed_size_is_the_tagged_window():
    (got,) = read(SIZE)
    assert got["opening_category"] == "window" and got["label"] == "W05" and got["printed_width_mm"] == 910.0
    assert got["bounds_pdf_pts"] == [74.0, 100.0, 100.0, 102.6]


def test_nothing_is_read_without_agreement():
    wider = [(*w[:4], "1,810") if w[4] == "910" else w for w in SIZE]
    assert read(wider) == [] and read(SIZE[1:]) == []                           # another width, or no tag
    assert read(SIZE, taken=[[75, 100, 99, 102.6]]) == []                       # already read
    assert read(SIZE, walls=(LEFT, RIGHT, box(80, 100, 90, 102.6))) == []       # wall stands in the gap


def test_outer_wall_is_found_behind_furniture_that_holds_the_room_off_it():
    walls = [box(0, 0, 200, 3), box(0, 97, 200, 100), box(0, 0, 3, 100), box(197, 0, 200, 100)]
    room = {"role": "named_region", "display_name": "LOUNGE", "polygon_pdf_pts": [(30, 4), (196, 4), (196, 96), (30, 96)]}   # sofa 900 mm deep on the left
    got = envelope_of_solid_walls({"status": "ABSTAINED"}, walls, (), [room], mm_per_pt=MM)
    assert got["status"] == "CANDIDATE" and got["bbox_m"] == [7.0, 3.5]
    assert envelope_of_solid_walls({"status": "ABSTAINED"}, walls[:3], (), [room], mm_per_pt=MM)["status"] == "ABSTAINED"
