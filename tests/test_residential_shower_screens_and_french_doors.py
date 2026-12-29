"""A shower screen's own door is no doorway, and two leaves that shut against each other are one."""
from types import SimpleNamespace

from pb_residential_door_frames import doorways_of_leaves_that_meet
from pb_residential_swings_not_doors import shower_screens

MM = 10.0


def line(*p, ink=(0, 0, 0)):
    return {"color": ink, "fill": None, "dashes": "[] 0", "items": [("l", (p[0], p[1]), (p[2], p[3]))]}


def bath(x0, y0, x1, y1, name="BATH"):
    return {"display_name": name, "area_m2": (x1 - x0) * (y1 - y0) * MM * MM / 1e6, "polygon_pdf_pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


# hinge at (80, 100), shutting to (140, 100), standing open to (80, 40)
LOOSE = [{"centre_pdf_pts": [80, 100], "reason": "no_unique_wall_gap_for_closed_leaf", "swing_ends_pdf_pts": [[140, 100], [80, 40]]}]
LEAF = line(80, 100, 80, 40)


def why(regions, lines):
    return shower_screens(LOOSE, regions, [LEAF, *lines], MM)[0]["reason"]


def test_a_door_in_line_with_a_thin_screen_across_one_bathroom_is_the_showers():
    screen = [line(0, 100, 80, 100), line(0, 110, 80, 110, ink=(0.8, 0.8, 0.8))]        # and a pale tile joint beside it
    assert why([bath(0, 0, 200, 200)], screen) == "shower_screen"
    assert why([bath(0, 0, 200, 200, "BED 2")], screen) == LOOSE[0]["reason"]


def test_a_missed_door_in_a_wall_still_counts_as_missed():
    wall = [line(0, 100, 80, 100), line(0, 109, 80, 109)]
    assert why([bath(0, 0, 200, 200)], wall) == LOOSE[0]["reason"]                      # two rooms run together through it
    assert why([bath(0, 0, 200, 99)], [line(0, 100, 80, 100)]) == LOOSE[0]["reason"]    # it shuts on the edge of the room
    assert why([bath(0, 0, 200, 200)], []) == LOOSE[0]["reason"]                        # nothing to hang in line with


def arc(x, r, way, side=1):
    return SimpleNamespace(centre=(x, 0), radius_pt=r, start=(x + r * way, 0), end=(x, r * side))


def test_two_leaves_that_shut_against_each_other_are_one_doorway():
    found = doorways_of_leaves_that_meet([arc(0, 80, 1), arc(160, 80, -1)], mm_per_pt=MM, wall_mm=90.0)
    assert [(g["bounds_pdf_pts"], g["gap_width_mm"]) for g in found] == [([0.0, -9.0, 160.0, 0.0], 1600.0)]


def test_cupboards_uneven_leaves_and_leaves_apart_are_not():
    read = lambda *arcs: doorways_of_leaves_that_meet(arcs, mm_per_pt=MM, wall_mm=90.0)
    assert not read(arc(0, 45, 1), arc(90, 45, -1))
    assert not read(arc(0, 80, 1), arc(150, 70, -1))
    assert not read(arc(0, 80, 1), arc(180, 80, -1))
    assert not read(arc(0, 80, 1), arc(160, 80, -1, side=-1))
