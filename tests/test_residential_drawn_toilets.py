"""Toilets are counted from the pans drawn in the wet rooms."""
import math

import fitz

from pb_residential_complete_trades import plumbing_labels_at_the_house
from pb_residential_drawn_toilets import _whole_pan, drawn_toilets

MM = 35.0


def line(points):
    items = [("l", fitz.Point(*a), fitz.Point(*b)) for a, b in zip(points, points[1:])]
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return {"type": "s", "color": (0, 0, 0), "width": 0.2, "items": items, "rect": (min(xs), min(ys), max(xs), max(ys))}


def arc(cx, cy, r, start, end, n):
    return [(cx + r * math.cos(math.radians(start + (end - start) * i / n)), cy + r * math.sin(math.radians(start + (end - start) * i / n))) for i in range(n + 1)]


def pan(cx, cy, r=5.0):
    return line([(cx - r, cy + 8.0), *arc(cx, cy, r, 180, 360, 12), (cx + r, cy + 8.0)])


def room(name, x0, y0, x1, y1):
    return {"display_name": name, "polygon_pdf_pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


ROOMS = [room("WC", 0, 0, 40, 60), room("ENS", 60, 0, 140, 80), room("LIVING", 0, 100, 200, 200)]


def test_one_pan_in_the_wc_and_one_in_the_ensuite():
    got = drawn_toilets([pan(20, 30), pan(100, 40), pan(100, 150)], ROOMS, mm_per_pt=MM)
    assert (got["count"], sorted(got["rooms"]), got["settled"]) == (2, ["ENS", "WC"], True), "a chair in the living room is no toilet"


def test_a_toilet_room_with_no_pan_read_leaves_the_count_unsettled():
    got = drawn_toilets([pan(100, 40)], ROOMS, mm_per_pt=MM)
    assert got["count"] == 2 and got["drawn"] == 1 and not got["settled"], "the WC still has its toilet, as an estimate"


def test_a_bathroom_with_neither_pan_nor_label_is_doubtful_until_the_plan_marks_its_toilets():
    assert drawn_toilets([], ROOMS, mm_per_pt=MM)["doubtful_rooms"] == ["ENS"]
    rooms = [*ROOMS, room("BATH", 150, 0, 190, 60)]
    got = drawn_toilets([], rooms, mm_per_pt=MM, words=[(100, 30, 108, 36, "WC")])
    assert (got["count"], got["doubtful_rooms"], got["settled"]) == (2, [], False)


def test_round_basins_door_swings_and_tag_bubbles_are_not_pans():
    basin, swing = line(arc(100, 20, 5.0, 0, 360, 24)), line(arc(60, 0, 22.0, 0, 90, 12))
    assert drawn_toilets([basin, swing], ROOMS, mm_per_pt=MM)["drawn"] == 0
    assert drawn_toilets([pan(100, 40)], ROOMS, mm_per_pt=MM, words=[(97, 37, 104, 43, "D14")])["drawn"] == 0
    assert drawn_toilets([pan(100, 40)], ROOMS, mm_per_pt=MM, words=[(97, 37, 104, 43, "WC")])["drawn"] == 1


def test_with_no_toilet_room_each_bathroom_needs_its_own_pan():
    rooms = [room("BATH", 0, 0, 40, 60), room("ENS", 60, 0, 140, 80)]
    assert drawn_toilets([pan(20, 30), pan(100, 40)], rooms, mm_per_pt=MM)["settled"]
    assert not drawn_toilets([pan(20, 30)], rooms, mm_per_pt=MM)["settled"]


def test_labels_count_once_each_and_only_at_the_house():
    words = [(100, 40, 108, 46, "FW"), (101, 48, 109, 54, "FW"), (20, 30, 28, 36, "FW"), (500, 40, 508, 46, "FW"), (230, 150, 240, 156, "HWS"), (900, 150, 910, 156, "HWS")]
    assert plumbing_labels_at_the_house(words, ROOMS, mm_per_pt=MM) == {"floor_waste": 2, "hot_water_system": 1}
    assert plumbing_labels_at_the_house([], ROOMS, mm_per_pt=MM) is None


def test_a_rounded_basin_beside_the_pan_is_no_second_toilet():
    r, w, h = 1.6, 4.5, 3.0                                    # a basin with rounded corners, 315 by 210 mm
    corners = [(100 + w - r, 60 + h - r, 0), (100 - w + r, 60 + h - r, 90), (100 - w + r, 60 - h + r, 180), (100 + w - r, 60 - h + r, 270)]
    ring = [p for x, y, a in corners for p in arc(x, y, r, a, a + 90, 4)]
    got = drawn_toilets([pan(80, 40), line([*ring, ring[0]])], ROOMS[1:], mm_per_pt=MM)
    assert (got["count"], got["settled"]) == (1, True)


def test_two_pans_close_together_in_one_room_wait_for_a_person():
    got = drawn_toilets([pan(80, 40), pan(110, 40)], ROOMS[1:], mm_per_pt=MM)
    assert (got["count"], got["settled"], got["crowded_rooms"]) == (1, False, ["ENS"])
    both = drawn_toilets([pan(80, 40), pan(110, 40)], [room("WC / ACCESS WC", 60, 0, 140, 80)], mm_per_pt=MM)
    assert (both["count"], both["settled"]) == (2, False), "two toilets may have been read as one room"


def test_an_egg_shaped_pan_drawn_as_one_closed_line_is_a_pan():
    closed = lambda front, back: (ring := [*arc(80, 45, front, 0, 180, 12), *arc(80, 41, back, 180, 360, 12)]) + ring[:1]
    got = drawn_toilets([line(closed(5.4, 3.7))], ROOMS[1:], mm_per_pt=MM)
    assert (got["count"], got["drawn"], got["settled"]) == (1, 1, True)
    assert drawn_toilets([line(closed(5.4, 5.4))], ROOMS[1:], mm_per_pt=MM)["drawn"] == 0, "alike at both ends, it is a basin"


def test_a_toilet_in_the_open_corner_of_a_laundry_counts_but_the_grain_of_a_bench_and_a_car_do_not():
    here = [*ROOMS, room("L'DRY", 200, 0, 260, 80)]
    assert "L'DRY" in drawn_toilets([pan(230, 40)], here, mm_per_pt=MM)["rooms"]
    assert "L'DRY" not in drawn_toilets([pan(215, 20), pan(215, 45), pan(245, 60)], here, mm_per_pt=MM)["rooms"]
    assert "GARAGE / LAUNDRY" not in drawn_toilets([pan(230, 40)], [*ROOMS, room("GARAGE / LAUNDRY", 200, 0, 260, 80)], mm_per_pt=MM)["rooms"]


def test_a_laundry_tub_in_its_cabinet_is_not_a_toilet():
    here = [*ROOMS, room("LDRY", 200, 0, 260, 80)]
    cabinet = line([(223, 33), (237, 33), (237, 51), (223, 51), (223, 33)])
    assert "LDRY" not in drawn_toilets([pan(230, 40), cabinet], here, mm_per_pt=MM)["rooms"]
    wall = line([(200, 49), (260, 49)])
    assert "LDRY" in drawn_toilets([pan(230, 40), wall], here, mm_per_pt=MM)["rooms"], "a wall behind it is no cabinet"
    assert "LDRY" not in drawn_toilets([line([(227, 33), *arc(227, 37, 4, 270, 450, 12), (227, 41)])], here, mm_per_pt=MM)["rooms"], "the D of L'DRY"


def test_a_long_pan_that_draws_in_towards_its_cistern_is_a_toilet_and_a_straight_backed_shape_is_not():
    def long_pan(cx, cy, back):
        front = [(cx + 5.2 * math.cos(math.radians(a)), cy + 5.2 * math.sin(math.radians(a))) for a in range(170, 371, 10)]
        return line([(cx - back, cy + 9.5), (cx - 4.6, cy + 5.0), *front, (cx + 4.6, cy + 5.0), (cx + back, cy + 9.5)])

    assert drawn_toilets([long_pan(100, 40, 3.6)], ROOMS[1:], mm_per_pt=MM)["drawn"] == 1
    points = lambda d: [tuple(i[1]) for i in d["items"]] + [tuple(d["items"][-1][2])]
    assert _whole_pan(points(long_pan(100, 40, 3.6)), MM) and not _whole_pan(points(long_pan(100, 40, 5.2)), MM)


def test_a_pan_drawn_in_hundreds_of_tiny_strokes_is_followed_round():
    fine = line([(95.0, 48.0), *arc(100, 40, 5.0, 180, 360, 180), (105.0, 48.0)])

    assert drawn_toilets([fine], ROOMS[1:], mm_per_pt=MM)["drawn"] == 1
