"""Outer wall of an apartment floor drawn with solid grey walls and tinted flats."""
import math

import fitz
import pytest

from pb_residential_shaded_floor_outline import (
    BASIS,
    envelope_of_tinted_floors,
    straight_across_steps,
)

MM = 35.277778          # 1:100
GREY, TINT, OTHER = (0.58, 0.60, 0.63), (0.85, 0.83, 0.77), (0.70, 0.76, 0.78)


def _sheet(*, balcony_tinted=False, flat_outside=False, tinted=True, turn=0.0, core="LOBBY"):
    """Two 10 x 8 m flats either side of a 2 m lobby, 250 mm walls, the lobby's two ends glazed; a balcony on the south side."""
    doc = fitz.open()
    page = doc.new_page(width=1400, height=1000)
    m = 1000.0 / MM
    cx, cy, c, s = 700.0, 500.0, math.cos(math.radians(turn)), math.sin(math.radians(turn))

    def at(x, y):
        x, y = (x - 11) * m, (y - 4) * m
        return fitz.Point(cx + x * c - y * s, cy + x * s + y * c)

    def fill(x0, y0, x1, y1, colour):
        page.draw_polyline([at(x0, y0), at(x1, y0), at(x1, y1), at(x0, y1)], color=None, fill=colour, closePath=True)

    def name(x, y, text):
        page.insert_text(at(x, y), text, fontsize=8)

    if tinted:
        fill(0.25, 0.25, 9.75, 7.75, TINT)
        fill(12.25, 0.25, 21.75, 7.75, OTHER)
    if balcony_tinted:
        fill(2, 8.1, 8, 10, (0.80, 0.88, 0.80))
    for x0, x1 in ((0, 10), (12, 22)):
        fill(x0, 0, x1, 0.25, GREY)
        fill(x0, 0, x0 + 0.25, 8, GREY)
        fill(x1 - 0.25, 0, x1, 8, GREY)
        if tinted:                                  # the south wall has a 3 m window: only the tint, up to its glass, closes it
            fill(x0, 7.75, x0 + 3, 8, GREY)
            fill(x0 + 6, 7.75, x1, 8, GREY)
        else:
            fill(x0, 7.75, x1, 8, GREY)
        fill(x0 + 5, 0.25, x0 + 5.15, 6, GREY)
    for y in (0.10, 7.9):
        page.draw_line(at(10, y), at(12, y), color=(0, 0, 0), width=0.25)
    name(2, 4, "L1.01")
    name(14, 4, "L1.02")
    name(10.3, 4, core)
    name(3, 9, "BALCONY")
    if flat_outside:
        name(3, 12, "L1.03")
    return doc


def _read(doc):
    return envelope_of_tinted_floors({"status": "ABSTAINED"}, doc[0].get_drawings(), doc[0].get_text("words"), mm_per_pt=MM)


@pytest.mark.parametrize("turn", (0.0, 24.8))
def test_the_outer_wall_runs_round_both_flats_and_the_lobby_whatever_the_angle(turn):
    out = _read(_sheet(turn=turn, balcony_tinted=True))
    assert out["status"] == "CANDIDATE" and out["basis"] == BASIS
    assert out["perimeter_m"] == pytest.approx(60.0, abs=0.7)              # 22 x 8 m, straight across the windows
    assert out["footprint_area_m2"] == pytest.approx(176.0, abs=1.5)       # the balcony is not in it


def test_a_flat_named_outside_the_line_holds_the_outline():
    out = _read(_sheet(flat_outside=True))
    assert out["status"] == "ABSTAINED" and "outer_ring_pdf_pts" not in out


def test_an_open_gap_with_no_shared_space_named_behind_it_is_not_closed():
    out = _read(_sheet(core="NOTE"))
    assert out["status"] != "CANDIDATE" or out["footprint_area_m2"] < 165.0


def test_an_outline_already_proved_is_left_alone():
    done = {"status": "CANDIDATE", "perimeter_m": 1.0}
    assert envelope_of_tinted_floors(done, (), (), mm_per_pt=MM) == done


def test_a_window_step_is_run_straight_across_and_a_real_recess_is_kept():
    m = 1000.0 / MM
    ring = [(0, 0), (10, 0), (10, 8), (7, 8), (7, 7.8), (4, 7.8), (4, 8), (0, 8)]
    assert len(straight_across_steps([(x * m, y * m) for x, y in ring], MM)) in (4, 6)
    deep = [(x * m, (y if y != 7.8 else 6.0) * m) for x, y in ring]
    assert len(straight_across_steps(deep, MM)) == 8


def test_a_neighbours_number_and_a_drain_level_are_not_flats():
    from pb_residential_shaded_floor_outline import FLAT_TAG_RE

    assert [bool(FLAT_TAG_RE.fullmatch(t)) for t in ("L1.04", "G.01", "B1.22", "NO.23", "IL94.14", "RL95.20")] == [True] * 3 + [False] * 3


def _basement(door, *, bay_outside=False, balcony=False):
    """A 20 x 12 m basement in solid grey with a 5 m way in on its south side; ``door`` draws what stands in it."""
    doc = fitz.open()
    page = doc.new_page(width=1400, height=1000)
    m = 1000.0 / MM
    at = lambda x, y: fitz.Point(300 + x * m, 200 + y * m)
    for x0, y0, x1, y1 in ((0, 0, 20, .3), (0, 0, .3, 12), (19.7, 0, 20, 12), (0, 11.7, 8, 12), (13, 11.7, 20, 12)):
        page.draw_rect(fitz.Rect(at(x0, y0), at(x1, y1)), color=None, fill=GREY)
    for k in range(4):                                # blade walls between the bays
        page.draw_rect(fitz.Rect(at(3 + 4 * k, 2), at(3.2 + 4 * k, 5)), color=None, fill=GREY)
    line = lambda *p: page.draw_line(at(*p[:2]), at(*p[2:]), color=(0, 0, 0), width=0.25)
    if door == "roller":
        line(8, 11.75, 13, 11.75)
        line(8, 11.85, 13, 11.85)
    elif door == "one line":
        line(8, 11.8, 13, 11.8)
    page.insert_text(at(2, 8), "B1.01", fontsize=8)
    page.insert_text(at(14, 8), "B1.02", fontsize=8)
    if balcony:
        page.insert_text(at(8, 8), "TERRACE", fontsize=8)
    if bay_outside:
        page.insert_text(at(10, 15), "B1.03", fontsize=8)
    return doc


def test_a_basement_closes_at_the_roller_door_drawn_across_its_ramp():
    out = _read(_basement("roller"))
    assert out["status"] == "CANDIDATE" and out["perimeter_m"] == pytest.approx(64.0, abs=0.6)
    assert out["footprint_area_m2"] == pytest.approx(240.0, abs=2.0)


@pytest.mark.parametrize("sheet", ({"door": None}, {"door": "one line"}, {"door": "roller", "bay_outside": True}, {"door": "roller", "balcony": True}))
def test_an_open_way_in_one_loose_line_or_a_name_on_the_wrong_side_holds_it(sheet):
    assert _read(_basement(**sheet))["status"] == "ABSTAINED"


def test_a_swing_door_in_a_single_line_closes_the_wall_only_with_its_leaf():
    from shapely.geometry import LineString, box
    from shapely.ops import unary_union

    from pb_residential_shaded_floor_outline import doors_and_glass_between_walls

    m = 1000.0 / MM
    walls = unary_union([box(0, 0, 3 * m, .25 * m), box(4 * m, 0, 7 * m, .25 * m)])
    sill, leaf = LineString([(3 * m, .2 * m), (4 * m, .2 * m)]), LineString([(4 * m, .2 * m), (4 * m, 1.15 * m)])
    assert doors_and_glass_between_walls([sill], walls, MM) == []
    assert len(doors_and_glass_between_walls([sill, leaf], walls, MM)) == 1
