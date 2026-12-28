"""Ridges, barges, flashings and gable walls from the slopes a roof plan draws."""
import math

import pytest
from shapely.geometry import box
from shapely.ops import unary_union

from pb_residential_roof_parts import add_roof_part_rows, eaves_by_side, printed_centres, slope_edges


def face(x0, y0, x1, y1, fall, pitch=20.0):
    return {"shape": box(x0, y0, x1, y1), "fall": fall, "pitch_deg": pitch}


def test_a_gable_roof_has_one_ridge_four_barges_and_two_gable_walls():
    faces = [face(0, 0, 10, 4, "top"), face(0, 4, 10, 8, "bottom")]
    roof = unary_union([f["shape"] for f in faces])
    got = slope_edges(faces, roof, box(0.6, 0.6, 9.4, 7.4))
    assert got["ridge_lm"] == pytest.approx(10.0, abs=0.1) and "hip_lm" not in got and "high_edge_lm" not in got
    assert got["barge_lm"] == pytest.approx(16.0 / math.cos(math.radians(20)), abs=0.1)
    assert got["gable_wall_m2"] == pytest.approx(2 * 0.5 * 6.8 * 3.4 * math.tan(math.radians(20)), rel=0.06)


def test_a_single_slope_has_a_wall_under_its_high_side():
    faces = [face(0, 0, 10, 6, "bottom", 10.0)]
    got = slope_edges(faces, faces[0]["shape"], faces[0]["shape"])
    assert got["high_edge_lm"] == pytest.approx(10.0) and "ridge_lm" not in got
    assert got["high_wall_m2"] == pytest.approx(10.0 * 6.0 * math.tan(math.radians(10)), rel=0.05)


def test_two_slopes_falling_to_each_other_meet_at_a_box_gutter():
    faces = [face(0, 0, 10, 4, "bottom"), face(0, 4, 10, 8, "top")]
    got = slope_edges(faces, unary_union([f["shape"] for f in faces]))
    assert got["box_gutter_lm"] == pytest.approx(10.0, abs=0.1) and "valley_lm" not in got


def test_slopes_that_climb_towards_each_other_and_never_meet_give_nothing():
    faces = [face(0, 0, 10, 3, "top"), face(0, 6, 10, 9, "bottom")]
    assert slope_edges(faces, unary_union([f["shape"] for f in faces])) == {}


def test_each_side_of_the_roof_keeps_its_own_eave():
    broken = [(1, 0.6, 0.0, 8.0), (1, 9.1, 0.0, 8.0)]
    assert {(e["side"], e["eave_mm"]) for e in eaves_by_side(box(0, 0, 10, 8), None, broken)} == {("left", 600), ("right", 900)}


def test_printed_batten_centres_beat_the_usual_ones_and_two_figures_are_not_chosen_between():
    assert printed_centres(["TIMBER BATTENS @ 600 CRS"]) == {"batten_mm": 600}
    assert printed_centres(["BATTENS @ 600", "BATTENS @ 900"]) == {}
    rows = {}
    add_roof_part_rows(lambda key, section, item, q, unit, trades, **more: rows.update({key: (q, more.get("note"))}),
                       {"roof_material": "colorbond_sheet_roofing", "sloped_main_roof_sheeting_area_m2": 90.0}, estimate="E", measured="M")
    assert rows["roof_battens"][0] == pytest.approx(100.0) and "do not print" in rows["roof_battens"][1]
