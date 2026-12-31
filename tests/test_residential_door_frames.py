"""Doors known by the frame block at the hinge and its twin at the latch."""
import fitz
import pytest

from pb_residential_door_frames import doorways_in_their_frames, in_front_of_a_doorway, less_the_doorways, rest_of_the_gap
from pb_residential_swing_door_arcs import SwingArc
from pb_residential_swings_not_doors import told_apart

MM = 10.0                       # millimetres to a point


def block(x0, y0, x1, y1):
    return {"type": "s", "color": (0, 0, 0), "fill": None, "width": 0.7, "dashes": "[] 0", "rect": fitz.Rect(x0, y0, x1, y1), "items": [("re", fitz.Rect(x0, y0, x1, y1), 1)]}


def swing(x, y, r, way=1, up=-1):
    return SwingArc(centre=(x, y), radius_pt=r, start=(x + way * r, y), end=(x, y + up * r), sweep_deg=90.0, path_index=0)


HINGE, LATCH = block(96, 100, 100, 110), block(182, 100, 186, 110)


def test_a_swing_from_one_block_to_its_twin_is_a_doorway_of_that_width():
    (gap,) = doorways_in_their_frames([HINGE, LATCH], [swing(100, 100, 82)], mm_per_pt=MM)
    assert gap["bounds_pdf_pts"] == [100, 100, 182, 110] and gap["gap_width_mm"] == 820.0 and gap["wall_thickness_mm"] == 100.0


@pytest.mark.parametrize("latch", [block(182, 104, 186, 114), block(182, 100, 186, 120), block(178, 100, 182, 110), block(190, 100, 194, 110), None])
def test_no_door_without_a_matching_block_at_the_latch(latch):
    assert doorways_in_their_frames([HINGE, *([latch] if latch else [])], [swing(100, 100, 82)], mm_per_pt=MM) == []


def test_two_leaves_that_meet_between_twin_blocks_are_one_doorway():
    far = block(264, 100, 268, 110)
    (gap,) = doorways_in_their_frames([HINGE, far], [swing(100, 100, 82), swing(264, 100, 82, way=-1)], mm_per_pt=MM)
    assert gap["gap_width_mm"] == 1640.0


def test_a_door_painted_out_with_solid_wall_is_no_doorway():
    wall = {"type": "f", "color": None, "fill": (0.25, 0.25, 0.25), "width": None, "rect": fitz.Rect(0, 100, 300, 110), "items": [("re", fitz.Rect(0, 100, 300, 110), 1)]}
    assert doorways_in_their_frames([HINGE, LATCH, wall], [swing(100, 100, 82)], mm_per_pt=MM) == []


def test_a_wall_drawn_through_and_whited_out_at_the_door_is_a_doorway():
    fill = lambda c, *b: {"type": "f", "color": None, "fill": (c,) * 3, "width": None, "rect": fitz.Rect(*b), "items": [("re", fitz.Rect(*b), 1)]}
    wall, white = fill(0.5, 0, 100, 300, 110), fill(1.0, 100, 100, 182, 110)
    read = lambda *d: doorways_in_their_frames([HINGE, LATCH, *d], [swing(100, 100, 82)], mm_per_pt=MM)
    assert len(read(wall, white)) == 1 and read(white, wall) == []


def test_an_opening_already_placed_there_is_kept():
    assert doorways_in_their_frames([HINGE, LATCH], [swing(100, 100, 82)], mm_per_pt=MM, taken=[(95, 100, 190, 110)]) == []


def test_the_glass_beside_an_entry_door_stays_an_opening_of_its_own():
    wide = {"axis": "horizontal", "bounds_pdf_pts": [100, 100, 260, 110], "gap_width_mm": 1600.0, "gap_kind": "open", "inner_line_intervals_pdf_pts": [(180, 260)]}
    frame = {"axis": "horizontal", "bounds_pdf_pts": [100, 100, 182, 110]}
    (rest,) = rest_of_the_gap(wide, frame, MM)
    assert rest["gap_width_mm"] == pytest.approx(762, abs=1) and rest["gap_kind"] == "glazed" and rest["bounds_pdf_pts"][2] == 260
    assert rest_of_the_gap(dict(wide, bounds_pdf_pts=[100, 100, 190, 110]), frame, MM) == []


def test_a_glass_screen_swinging_both_ways_from_each_side_of_its_glass_is_no_doorway():
    leaf = {"color": (0, 0, 0), "fill": None, "dashes": "[] 0", "items": [("l", (100, 100), (160, 100))]}
    both = [swing(100, 100, 60), swing(100, 101, 60, up=1)]
    assert set(told_apart(both, [leaf], MM).values()) == {"pivot_screen"} and len(told_apart(both, [leaf], MM)) == 2


def test_a_swing_drawn_three_times_in_one_place_is_one_door():
    from pb_residential_swing_door_arcs import each_drawn_once

    again = [swing(100, 100, 82), swing(100.2, 100, 82), swing(100, 100.2, 82)]
    other = swing(300, 100, 82)
    assert [a.centre for a in each_drawn_once([*again, other], MM)] == [(100, 100), (300, 100)]
    assert len(each_drawn_once([swing(100, 100, 82), swing(100, 100, 82, way=-1)], MM)) == 2      # one hinge, two ways


def test_a_swing_with_its_own_width_printed_in_the_doorway_is_that_door():
    from shapely.geometry import box

    from pb_residential_door_frames import doorways_with_their_width_printed as read

    walls = [box(0, 100, 99, 110), box(184, 100, 300, 110)]
    word = lambda t, x, y: (x - 5, y - 3, x + 5, y + 3, t)
    (gap,) = read([], [swing(100, 100, 82)], [word("820", 141, 106)], mm_per_pt=MM, wall_mm=100.0, solid_walls=walls)
    assert gap["bounds_pdf_pts"] == [100, 100, 182, 110] and gap["gap_width_mm"] == 820.0
    for words, w in (([word("870", 141, 106)], walls), ([word("820", 141, 140)], walls), ([word("820", 97, 60)], walls), ([word("820", 141, 106)], [box(90, 0, 100, 300)])):
        assert read([], [swing(100, 100, 82)], words, mm_per_pt=MM, wall_mm=100.0, solid_walls=w) == []


def test_a_width_printed_over_a_wall_whose_two_lines_run_through_the_doorway_places_its_door():
    from types import SimpleNamespace

    from pb_residential_door_frames import doorways_with_their_width_printed

    heavy = lambda *p: {"color": (0, 0, 0), "fill": None, "width": 0.7, "dashes": "[] 0", "items": [("l", SimpleNamespace(x=p[0], y=p[1]), SimpleNamespace(x=p[2], y=p[3]))]}
    swing = SimpleNamespace(centre=(100.0, 50.0), radius_pt=87.0, start=(187.0, 50.0), end=(100.0, 137.0))
    figure = [(135.0, 40.0, 150.0, 50.0, "870")]
    read = lambda lines, words: doorways_with_their_width_printed([heavy(*p) for p in lines], [swing], words, mm_per_pt=10.0, wall_mm=90.0, wall_stroke_pt=0.7)
    through, corner = (0, 41, 400, 41), (95, 50, 195, 50)                    # the inside face stops at the room's own corners
    assert [g["bounds_pdf_pts"] for g in read([through, corner], figure)] == [[100.0, 41.0, 187.0, 50.0]]
    assert not read([through], figure) and not read([(95, 41, 195, 41), corner], figure)
    assert not read([through, corner], [(135.0, 40.0, 150.0, 50.0, "720")]) and not read([through, corner], [])


def lines(*points, together=False):
    ls = [("l", fitz.Point(*a), fitz.Point(*b)) for a, b in zip(points, points[1:])]
    row = lambda items: {"type": "s", "color": (0, 0, 0), "fill": None, "width": 0.3, "dashes": "[] 0", "items": items,
                         "rect": fitz.Rect(min(q[0] for i in items for q in i[1:]), min(q[1] for i in items for q in i[1:]),
                                           max(q[0] for i in items for q in i[1:]), max(q[1] for i in items for q in i[1:]))}
    return [row(ls)] if together else [row([i]) for i in ls]


def test_frame_blocks_drawn_as_four_separate_lines_are_blocks():
    four = lambda x0, x1: lines((x0, 100), (x1, 100), (x1, 110), (x0, 110), (x0, 100))
    (gap,) = doorways_in_their_frames([*four(96, 100), *four(182, 186)], [swing(100, 100, 82)], mm_per_pt=MM)
    assert gap["gap_width_mm"] == 820.0
    assert doorways_in_their_frames([*four(96, 100), *four(182, 186)[:3]], [swing(100, 100, 82)], mm_per_pt=MM) == []


def test_a_leaf_shuts_into_the_rebate_of_its_frame():
    step = lambda x, way: lines((x, 100), (x - way * 4, 100), (x - way * 4, 110), (x - way * 2, 110), (x - way * 2, 104), (x, 104), (x, 100), together=True)
    (gap,) = doorways_in_their_frames([*step(102, 1), *step(180, -1)], [swing(100, 100, 82)], mm_per_pt=MM)
    assert gap["gap_width_mm"] == 780.0
    assert doorways_in_their_frames([block(98, 100, 102, 110), block(180, 100, 184, 110)], [swing(100, 100, 82)], mm_per_pt=MM) == []


def test_a_frame_drawn_over_a_wall_run_through_is_a_doorway_until_the_wall_is_painted_over_it():
    wall = {"type": "f", "color": None, "fill": (0.5,) * 3, "width": None, "rect": fitz.Rect(0, 100, 300, 110), "items": [("re", fitz.Rect(0, 100, 300, 110), 1)]}
    read = lambda *d: doorways_in_their_frames(list(d), [swing(100, 100, 82)], mm_per_pt=MM)
    assert len(read(wall, HINGE, LATCH)) == 1 and read(HINGE, LATCH, wall) == []


def test_tile_lines_along_the_face_of_a_wall_are_no_opening_in_front_of_its_door():
    door = [100, 100, 182, 110]
    assert in_front_of_a_doorway([60, 90, 200, 100], [door], MM)
    assert not in_front_of_a_doorway([190, 90, 300, 100], [door], MM)      # beside it
    assert not in_front_of_a_doorway([60, 60, 200, 70], [door], MM)        # another wall
    assert not in_front_of_a_doorway([90, 40, 100, 200], [door], MM)       # runs the other way


def test_a_window_read_already_is_not_read_again_as_the_glass_beside_a_door():
    gap = lambda x0, x1, kind: {"axis": "horizontal", "bounds_pdf_pts": [x0, 100, x1, 110], "gap_width_mm": (x1 - x0) * MM, "gap_kind": kind, "inner_line_intervals_pdf_pts": []}
    window, wide, door = gap(190, 260, "glazed"), gap(100, 260, "open"), gap(100, 182, "between_drawn_jambs")
    assert less_the_doorways([window, wide], [door], MM) == [window]
    assert len(less_the_doorways([wide], [door], MM)) == 1


def test_glass_drawn_beside_a_door_at_a_cross_wall_stays_a_window():
    from pb_residential_door_frames import less_the_doorways

    row = lambda x0, x1, kind: {"axis": "horizontal", "bounds_pdf_pts": [x0, 100.0, x1, 105.0], "gap_width_mm": (x1 - x0) * 35.0, "gap_kind": kind, "inner_line_intervals_pdf_pts": []}
    line = lambda x0, x1: {"items": [("l", (x0, 102.5), (x1, 102.5))]}
    helper, door = row(100.0, 145.0, "beside_cross_wall"), row(120.0, 144.0, "framed")
    beside = less_the_doorways([helper], [door], 35.0, [line(101.0, 118.0)])
    assert [round(v) for v in beside[0]["bounds_pdf_pts"]] == [100, 100, 119, 105]
    assert less_the_doorways([helper], [door], 35.0) == [], "nothing drawn in it: only where the swing could hang"
    assert less_the_doorways([helper], [door], 35.0, [line(60.0, 200.0)]) == [], "a line of the tiles runs on past it"
