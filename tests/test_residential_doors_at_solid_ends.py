"""A swing between two ends of a filled wall is a door at any angle, panels between them are an opening, and some swings left over are no missed door."""
import math

import fitz
import pytest

from pb_residential_doors_at_solid_ends import doors_at_solid_ends, panels_at_solid_ends, swings_accounted_for
from pb_residential_swing_door_arcs import SwingArc

MM = 35.277778


def turned(x, y, deg):
    a = math.radians(deg)
    return ((3000 + x * math.cos(a) - y * math.sin(a)) / MM, (3000 + x * math.sin(a) + y * math.cos(a)) / MM)


def sheet(walls, deg=0.0):
    doc = fitz.open()
    p = doc.new_page(width=300, height=300)
    for x0, y0, x1, y1 in walls:
        p.draw_polyline([turned(*q, deg) for q in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))], fill=(.4, .4, .4), color=None, closePath=True)
    return p.get_drawings()


def leaf(deg=0.0, r=820):
    return SwingArc(turned(0, 0, deg), r / MM, turned(r, 0, deg), turned(0, -r, deg), 90.0, 7)


WALL = [(-1500, 0, -40, 100), (860, 0, 2500, 100)]


@pytest.mark.parametrize("deg", [0.0, 90.0, 24.5, 155.0])
def test_a_leaf_that_shuts_a_gap_in_a_filled_wall_is_a_door_whatever_way_the_wall_runs(deg):
    (door,) = doors_at_solid_ends(sheet(WALL, deg), [leaf(deg)], mm_per_pt=MM)
    assert door["opening_category"] == "door" and abs(door["gap_width_mm"] - 900) < 8 and abs(door["wall_thickness_mm"] - 100) <= 20
    assert (door["axis"] == "angled") == (deg % 90 != 0) and ("corners_pdf_pts" in door) == (deg % 90 != 0)


def test_a_short_stub_beside_the_door_is_enough_and_no_wall_or_a_wall_right_through_is_not():
    assert doors_at_solid_ends(sheet([(-140, 0, -40, 100), (860, 0, 2500, 100)]), [leaf()], mm_per_pt=MM)
    assert not doors_at_solid_ends(sheet([WALL[0]]), [leaf()], mm_per_pt=MM)
    assert not doors_at_solid_ends(sheet([(-1500, 0, 2500, 100)]), [leaf()], mm_per_pt=MM)
    box = doors_at_solid_ends(sheet(WALL), [leaf()], mm_per_pt=MM)[0]["bounds_pdf_pts"]
    assert not doors_at_solid_ends(sheet(WALL), [leaf()], mm_per_pt=MM, taken=[box])


def panel(x0, x1, deep):
    a, b = turned(x0, 50 - deep / 2, 0), turned(x1, 50 + deep / 2, 0)
    return {"bounds_pdf_pts": [*a, *b], "gap_width_mm": x1 - x0, "wall_thickness_mm": deep, "panel_count": 2, "axis": "horizontal"}


def test_panels_between_solid_ends_are_a_window_or_by_their_wall_and_what_is_outside_a_door():
    thick = sheet([(-1500, -100, 0, 200), (3000, -100, 5000, 200)])
    said = [(*turned(1400, 900, 0), *turned(1600, 1000, 0), "BALCONY", 0, 0, 0)]
    kind = lambda d, p, w=(): [o["opening_category"] for o in panels_at_solid_ends([p], d, w, mm_per_pt=MM)]
    assert kind(thick, panel(0, 3000, 300)) == ["window"] and kind(thick, panel(0, 3000, 300), said) == ["sliding_door"]
    assert kind(thick, panel(0, 3000, 90)) == ["sliding_door"]
    assert kind(thick, panel(0, 1000, 300)) == []                       # nothing at its far end


def swing(**k):
    a = leaf()
    return {"centre_pdf_pts": list(a.centre), "reason": "no_unique_wall_gap_for_closed_leaf", "swing_ends_pdf_pts": [list(a.start), list(a.end)], **k}


def test_swings_that_are_no_missed_door_are_named():
    why = lambda openings=(), drawings=(), words=(): swings_accounted_for([swing()], openings, drawings, words, MM)[0]["reason"]
    at = lambda x, y, t: [(*turned(x - 50, y - 30, 0), *turned(x + 50, y + 30, 0), t, 0, 0, 0)]
    assert why() == why(words=at(400, -300, "GARAGE")) == "no_unique_wall_gap_for_closed_leaf"
    assert why(words=at(400, -300, "Gate")) == "gate" and why(words=at(300, -300, "95\u00b0")) == "mark_of_an_angle"
    assert why([{"bounds_pdf_pts": [*turned(-40, 0, 0), *turned(860, 100, 0)]}]) == "opening_already_read"
    assert why([{"bounds_pdf_pts": [*turned(-900, 0, 0), *turned(0, 100, 0)]}]) == "no_unique_wall_gap_for_closed_leaf"      # the next one along
    doc = fitz.open()
    p = doc.new_page(width=300, height=300)
    ring = [turned(r * math.cos(t), -r * math.sin(t), 0) for r, way in ((820, 1), (930, -1)) for t in [math.radians(x) for x in range(0, 91, 5)][::way]]
    p.draw_polyline([*ring, ring[0]], fill=(.4, .4, .4), color=None, closePath=True)
    assert why(drawings=p.get_drawings()) == "curve_of_a_wall"


def test_what_stands_between_solid_ends_does_not_say_which_reading_saw_the_walls():
    from pb_residential_doors_at_solid_ends import read_from_the_gaps
    found = {"openings": [{"detector": "wall_band_gap"}, {"detector": "swing_between_solid_wall_ends"}, {"evidence_basis": "panels_from_one_solid_wall_end_to_another"}]}
    assert read_from_the_gaps(found) == 1 and read_from_the_gaps({}) == 0


def _gap_with(post=True, glass=True):
    """A 1360 mm gap in a 360 wall: an 870 door hung at its far end, a post, and a side window."""
    page = fitz.open().new_page(width=300, height=300)
    at = lambda x, y: ((3000 + x) / MM, (3000 + y) / MM)
    if post:
        page.draw_line(at(490, 0), at(490, 360)), page.draw_line(at(465, 0), at(465, 360))
    if glass:
        page.draw_line(at(60, 320), at(430, 320))
    arc = SwingArc(at(1340, 360), 850 / MM, at(490, 360), at(1340, 1210), 90.0, 7)
    gap = {"opening_category": "open_passage", "axis": "horizontal", "bounds_pdf_pts": [*at(0, 0), *at(1360, 360)], "wall_thickness_mm": 360.0, "gap_width_mm": 1360.0}
    return [gap], [arc], page.get_drawings()


def test_a_door_and_its_side_window_in_one_gap_are_both_read():
    from pb_residential_doors_at_solid_ends import doors_beside_their_side_window
    gap, arcs, drawn = _gap_with()
    door, light = doors_beside_their_side_window(gap, arcs, drawn, mm_per_pt=MM)
    assert door["opening_category"] == "door" and abs(door["gap_width_mm"] - 870) < 5 and light["opening_category"] == "window" and abs(light["gap_width_mm"] - 465) < 5
    for k in ({"post": False}, {"glass": False}):
        gap, arcs, drawn = _gap_with(**k)
        assert [o["opening_category"] for o in doors_beside_their_side_window(gap, arcs, drawn, mm_per_pt=MM)] == ["open_passage"]


def test_a_swing_at_a_gap_nothing_was_read_in_is_still_a_missed_door():
    gap, (arc,), _ = _gap_with()
    left = [{"centre_pdf_pts": list(arc.centre), "swing_ends_pdf_pts": [list(arc.start), list(arc.end)], "reason": "wall_gap_wider_than_leaf_without_drawn_sidelight"}]
    assert swings_accounted_for(left, gap, [], [], MM)[0]["reason"] == left[0]["reason"]
    assert swings_accounted_for(left, [{**gap[0], "opening_category": "door"}], [], [], MM)[0]["reason"] == "opening_already_read"


def test_a_swing_drawn_in_two_strokes_is_one_swing():
    from pb_residential_swing_door_arcs import find_swing_arcs

    def found(second_radius=23.0):
        page = fitz.open().new_page(width=200, height=200)
        at = lambda deg, r: (100 + r * math.cos(math.radians(deg)), 100 + r * math.sin(math.radians(deg)))
        page.draw_polyline([at(d, 23.0) for d in (0, 11, 22, 33, 45)])
        page.draw_polyline([at(d, second_radius) for d in (45, 56, 67, 78, 90)])
        return find_swing_arcs(page.get_drawings(), MM)

    (arc,) = found()
    assert abs(arc.radius_pt - 23.0) < 0.2 and abs(arc.sweep_deg - 90) < 2 and len(arc.paths) == 2
    assert not found(second_radius=27.0)


def test_a_curve_that_goes_right_round_is_a_plant_not_a_door():
    at = lambda d, r=23.0: [150 + r * math.cos(math.radians(d)), 150 + r * math.sin(math.radians(d))]
    left = [{"centre_pdf_pts": [150, 150], "swing_ends_pdf_pts": [at(0), at(90)], "reason": "no_unique_wall_gap_for_closed_leaf"}]
    for upto, reason in ((360, "a_whole_circle"), (100, left[0]["reason"])):
        page = fitz.open().new_page(width=300, height=300)
        page.draw_polyline([at(d) for d in range(0, upto + 1, 10)])
        assert swings_accounted_for(left, [], page.get_drawings(), [], MM)[0]["reason"] == reason


def test_a_curve_three_degrees_out_of_true_still_finds_its_thin_wall():
    a = math.radians(3.0)
    thin = [(-1500, 0, 0, 68), (820, 0, 2500, 68)]
    arc = SwingArc(turned(0, 34, 0), 820 / MM, turned(820 * math.cos(a), 34 + 820 * math.sin(a), 0), turned(820 * math.sin(a), 34 - 820 * math.cos(a), 0), 90.0, 7)
    (door,) = doors_at_solid_ends(sheet(thin), [arc], mm_per_pt=MM)
    assert abs(door["gap_width_mm"] - 820) < 8 and door["axis"] == "horizontal"


def test_a_door_drawn_shut_in_its_frame_with_its_open_place_in_dashes():
    import fitz
    from pb_residential_doors_at_solid_ends import doors_drawn_shut

    def pen(*p):
        q = [fitz.Point(x / MM, y / MM) for x, y in p]
        return {"type": "s", "color": (0, 0, 0), "fill": None, "width": 0.2, "items": [("l", a, b) for a, b in zip(q, q[1:])],
                "rect": (min(a.x for a in q), min(a.y for a in q), max(a.x for a in q), max(a.y for a in q))}
    leaf = pen((0, 0), (900, 0), (900, 40), (0, 40), (0, 0))
    frame = [pen((-40, -100), (940, -100)), pen((-40, 140), (940, 140))]
    dashes = [pen((x, y), (x, y + 40)) for x in (0, 40) for y in range(40, 860, 80)]
    arc = SwingArc((0.0, 20 / MM), 900 / MM, (900 / MM, 20 / MM), (0.0, 920 / MM), 90.0, 7)
    (door,) = doors_drawn_shut([leaf, *frame, *dashes], [arc], mm_per_pt=MM)
    assert (round(door["gap_width_mm"]), round(door["measured_leaf_width_mm"]), round(door["wall_thickness_mm"]), door["axis"]) == (980, 900, 240, "horizontal")
    solid_leaf = pen((0, 40), (0, 920), (40, 920), (40, 40), (0, 40))
    assert not doors_drawn_shut([leaf, *frame, solid_leaf], [arc], mm_per_pt=MM), "a leaf drawn open in full is the common way, and its threshold is no second leaf"
