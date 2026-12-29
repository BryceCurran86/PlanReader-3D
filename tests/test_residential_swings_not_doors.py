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


def test_a_dashed_leaf_that_is_half_gaps_and_a_curve_that_starts_short_still_belong_to_their_cupboard():
    dashes = [line(0, y, 0, y + 6) for y in range(0, 45, 15)]
    tilted = [swing(0, 0, 45, (0.999, 0.05), (0.05, 0.999))]
    robe = [line(0, 0, 45, 0), line(0, -45, 45, -45), line(0, 0, 0, -45), line(45, 0, 45, -45)]
    assert told_apart(tilted, robe + dashes, MM) == {0: "cupboard_door"}
    assert "cupboard_door" not in told_apart([swing(0, 0, 90)], [line(0, 0, 90, 0), line(0, -45, 90, -45), line(0, 0, 0, -45), *(line(0, y, 0, y + 12) for y in range(0, 90, 30))], MM).values()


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


def test_a_garage_door_note_read_as_one_line_names_the_wide_doorway_under_it():
    from pb_residential_garage_doors import garage_door_names, garage_doors_between_jambs

    names = garage_door_names([(150, 40, 250, 46, "SECTIONAL O/H DOOR"), (10, 10, 60, 16, "SECTIONAL VIEW")])
    assert [n[0] for n in names] == ["SECTIONAL O/H DOOR"]
    mm = 35.28
    # (axis, level, from, to): two wall ends 4,570 mm apart, the sill between them and wall on both sides
    segs = [(1, 100, 100, 107), (1, 229.5, 100, 107), (0, 107, 100, 229.5), (0, 100, 60, 100), (0, 100, 229.5, 270), (0, 107, 60, 100), (0, 107, 229.5, 270)]
    door, = garage_doors_between_jambs(segs, names, mm_per_pt=mm)
    assert door["opening_category"] == "garage_door" and abs(door["gap_width_mm"] - 4569) < 2
    assert garage_doors_between_jambs(segs, [("GD1", 200.0, 43.0)], mm_per_pt=mm) == []          # a tag stands at its door


def test_a_door_in_the_corner_where_both_walls_turn_away():
    from pb_residential_wall_gap_openings import doorways_under_swings

    pt = lambda x, y: SimpleNamespace(x=x, y=y)

    class P(tuple):
        x = property(lambda s: s[0])
        y = property(lambda s: s[1])

    ln = lambda *p: {"type": "s", "color": (0, 0, 0), "fill": None, "width": 0.72, "dashes": "[] 0", "items": [("l", P(p[:2]), P(p[2:]))]}
    left = [ln(82.5, 0, 82.5, 96), ln(87.8, 0, 87.8, 96), ln(87.8, 96.3, 87.8, 101.5)]
    right = [ln(118, 101.5, 118, 200), ln(123.2, 96.3, 123.2, 200), ln(116.1, 96.3, 123.2, 96.3), ln(116.1, 101.5, 118, 101.5), ln(116.1, 96.3, 116.1, 101.5)]
    arc = SimpleNamespace(centre=(115.0, 100.3), radius_pt=26.1, start=(88.9, 100.3), end=(115.0, 126.4), paths=(99,))
    door, = doorways_under_swings([*left, *right], [arc], mm_per_pt=35.28)
    assert abs(door["gap_width_mm"] - 998) < 3 and door["axis"] == "horizontal"
    assert doorways_under_swings([*left, *right[2:]], [arc], mm_per_pt=35.28) == []             # one side is a bench end, not a wall
