"""Which drawn swings are no doorway."""
import math
from types import SimpleNamespace

from pb_residential_swings_not_doors import told_apart

MM = 10.0


def line(*p, dashes="[] 0"):
    return {"color": (0, 0, 0), "fill": None, "dashes": dashes, "items": [("l", (p[0], p[1]), (p[2], p[3]))]}


def swing(x, y, r, shut=(1, 0), open_=(0, 1)):
    return SimpleNamespace(centre=(x, y), radius_pt=r, start=(x + r * shut[0], y + r * shut[1]), end=(x + r * open_[0], y + r * open_[1]), mid=(x + r * (shut[0] + open_[0]) * 0.707, y + r * (shut[1] + open_[1]) * 0.707))


def test_robe_doors_along_their_own_front_are_cupboard_doors():
    robe = [line(0, 0, 180, 0), line(0, -60, 180, -60), line(0, 0, 0, -60), line(90, 0, 90, -60), line(180, 0, 180, -60)]
    doors = [swing(0, 0, 45), swing(90, 0, 45, (-1, 0)), swing(90, 0, 45), swing(180, 0, 45, (-1, 0))]
    leaves = [line(x, 0, x, 45, dashes="[3 3] 0") for x in (0, 90, 180)]
    assert set(told_apart(doors, robe + leaves, MM).values()) == {"cupboard_door"} and len(told_apart(doors, robe + leaves, MM)) == 4


def test_a_door_in_a_wall_and_one_with_its_sill_drawn_are_left_alone():
    wall = [line(-100, 0, 0, 0), line(-100, -9, 0, -9), line(0, 0, 0, -9), line(82, 0, 200, 0), line(82, -9, 200, -9), line(82, 0, 82, -9)]
    leaf = [line(0, 0, 0, 82)]
    door = [swing(0, 0, 82)]
    assert told_apart(door, wall + leaf, MM) == {}
    sill = [line(0, 0, 82, 0), line(0, -9, 82, -9), line(0, -60, 82, -60), line(0, 0, 0, -60)]
    assert told_apart(door, wall + leaf + sill, MM) == {}


def test_a_curve_with_no_leaf_is_no_door():
    curve = [line(80 * math.cos(a / 10), 80 * math.sin(a / 10), 80 * math.cos((a + 1) / 10), 80 * math.sin((a + 1) / 10)) for a in range(15)]
    assert told_apart([swing(0, 0, 80)], curve, MM) == {0: "no_leaf_drawn"}


def test_a_swing_at_a_gap_read_as_an_open_passage_makes_it_that_door():
    from pb_residential_wall_gap_openings import hang_the_swings_left_over

    arc = lambda x, y, r, shut, open_: SimpleNamespace(centre=(x, y), radius_pt=r, start=(x + r * shut[0], y + r * shut[1]), end=(x + r * open_[0], y + r * open_[1]), paths=(7,))
    gap = lambda x0, x1: {"opening_category": "open_passage", "kind": "wall_gap_open", "detector": "wall_band_gap", "bounds_pdf_pts": [x0, 0, x1, 9]}
    loose = lambda *arcs: [{"centre_pdf_pts": list(a.centre), "reason": "no_unique_wall_gap_for_closed_leaf"} for a in arcs]
    one, a = gap(100, 190), arc(103, 9, 82, (1, 0), (0, 1))
    assert hang_the_swings_left_over([one], loose(a), [a], MM) == []
    assert one["opening_category"] == "door" and one["measured_leaf_width_mm"] == 820 and one["closed_line_pdf_pts"] == [[103, 9], [185, 9]] and one["open_leaf_end_pdf_pts"] == [[103, 91]]
    two, b, c = gap(300, 466), arc(301, 9, 82, (1, 0), (0, 1)), arc(465, 9, 82, (-1, 0), (0, 1))
    assert hang_the_swings_left_over([two], loose(b, c), [b, c], MM) == [] and two["kind"] == "double_swing" and two["measured_leaf_width_mm"] == 820
    wide = gap(100, 400)
    assert len(hang_the_swings_left_over([wide], loose(a), [a], MM)) == 1 and wide["opening_category"] == "open_passage"


def test_a_leaf_swinging_both_ways_off_one_pivot_is_a_screen():
    a, b = swing(0, 0, 60), swing(0, 0, 60, (1, 0), (0, -1))
    for s in (a, b):
        s.mid = (42.4, 42.4 if s.end[1] > 0 else -42.4)
    assert set(told_apart([a, b], [line(0, 0, 60, 0)], MM).values()) == {"pivot_screen"}
