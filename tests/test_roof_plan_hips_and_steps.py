"""Hipped roof plans: ridge, hip and valley lengths, stepped gutter levels, garage doors by room, patio posts."""
from __future__ import annotations

import math

import pytest
from shapely.geometry import Polygon, box

from pb_residential_roof_plan_faces import _quarter_turn, _ridges_and_valleys
from pb_vr_ordered_geometry_exporter import _HipsOver, _hipped_roofs, _outdoor_floors_and_posts, _slopes_meeting_exactly, _slopes_without_slivers

PITCH = 22.5


def _hip(width=12.0, depth=8.0):
    h = depth / 2
    return [
        {"shape": Polygon([(0, 0), (width, 0), (width - h, h), (h, h)]), "fall": "top", "pitch_deg": PITCH},
        {"shape": Polygon([(0, depth), (h, h), (width - h, h), (width, depth)]), "fall": "bottom", "pitch_deg": PITCH},
        {"shape": Polygon([(0, 0), (h, h), (0, depth)]), "fall": "left", "pitch_deg": PITCH},
        {"shape": Polygon([(width, 0), (width, depth), (width - h, h)]), "fall": "right", "pitch_deg": PITCH},
    ]


def test_ridge_and_hips_are_measured_along_the_slope():
    capping, valley = _ridges_and_valleys(_hip())
    hip = math.sqrt(2 * 4**2 + (4 * math.tan(math.radians(PITCH))) ** 2)
    assert capping == pytest.approx(4.0 + 4 * hip, rel=0.03)
    assert valley == 0.0


def test_two_slopes_falling_to_each_other_make_a_valley():
    faces = [{"shape": box(0, 0, 4, 10), "fall": "right", "pitch_deg": 10.0}, {"shape": box(4, 0, 8, 10), "fall": "left", "pitch_deg": 10.0}]
    capping, valley = _ridges_and_valleys(faces)
    assert capping == 0.0 and valley == pytest.approx(10.0, abs=0.01)


def test_a_slope_running_into_a_step_is_neither():
    faces = [{"shape": box(0, 0, 4, 10), "fall": "left", "pitch_deg": 10.0}, {"shape": box(4, 0, 8, 10), "fall": "left", "pitch_deg": 10.0}]
    assert _ridges_and_valleys(faces) == (0.0, 0.0)


def test_four_quarter_turns_come_back_to_the_start():
    faces, roof, broken = _hip(), box(0, 0, 12, 8), [(0, 1.0, 2.0, 3.0), (1, 4.0, 5.0, 6.0)]
    f, r, b = faces, roof, broken
    for _ in range(4):
        f, r, b = _quarter_turn(f, r, b)
    assert [x["fall"] for x in f] == [x["fall"] for x in faces]
    assert r.symmetric_difference(roof).area < 1e-6
    assert b == broken


def test_a_fascia_line_strip_goes_to_the_slope_it_lies_along():
    body, strip_owner = box(0, 0.06, 4, 4), Polygon([(4, 0), (8, 0), (8, 4), (4, 4), (4, 0.06), (0, 0.06), (0, 0)])
    a, b = _slopes_without_slivers([body, strip_owner])
    assert a.bounds[1] == pytest.approx(0.0, abs=0.01)
    assert b.bounds[0] == pytest.approx(4.0, abs=0.01)


def test_near_corners_become_one_corner():
    a, b = _slopes_meeting_exactly([box(0, 0, 4, 4), box(4.03, 0, 8, 4)])
    assert a.bounds[2] == b.bounds[0]


def test_a_patio_on_the_ground_floor_gets_a_roof_and_posts_but_none_where_the_house_holds_it_up():
    wall = lambda level, a, b: {"levelId": level, "start": a, "end": b, "heightM": 2.7, "assembly": {"sourceRole": "exterior"}}
    ring = [(0, 0), (10, 0), (10, 8), (0, 8)]
    walls = [wall(level, a, b) for level in ("level-1", "top") for a, b in zip(ring, ring[1:] + ring[:1])]
    patio = box(10.1, 2, 13, 6)
    roofs = _hipped_roofs(walls, ["level-1", "top"], PITCH, 0.45, [patio])
    low = [s for s in roofs["sections"] if s["levelId"] == "level-1"]
    assert len(low) == 1 and low[0]["x"] + low[0]["width"] == pytest.approx(13.45, abs=0.02)
    assert not [s for s in _hipped_roofs(walls, ["level-1", "top"], PITCH, 0.45)["sections"] if s["levelId"] == "level-1"]
    posts, _floors, _beams = _outdoor_floors_and_posts([{"outline_m": list(patio.exterior.coords)[:-1]}], _HipsOver(low), walls[:4], ox=0, oy=0, slab_mm=100)
    assert sorted(round(p["z"]) for p in posts) == [2, 6] and all(p["x"] > 12.5 for p in posts)


@pytest.mark.parametrize("room,width,kind", [("GARAGE", 4810.0, "garage_door"), ("GARAGE", 900.0, "open_passage"), ("CARPORT", 4810.0, "open_passage")])
def test_a_car_wide_way_into_a_garage_is_its_door(room, width, kind):
    from pb_residential_opening_rules import bind_opening_wall_hosts

    regions = [{"region_id": "r1", "display_name": room, "role": "named_region", "polygon_pdf_pts": [(0, 0), (200, 0), (200, 200), (0, 200)]}]
    half = width / 35.28 / 2
    row = {"opening_id": "o", "opening_category": "open_passage", "measured_opening_width_mm": width, "bounds_pdf_pts": [-6, 100 - half, 0, 100 + half]}
    out = bind_opening_wall_hosts([row], regions, mm_per_pt=35.28)
    assert out[0]["wall_location"] == "external" and out[0]["opening_category"] == kind


def test_only_lines_with_an_end_beside_the_short_one_are_looked_at():
    import numpy as np

    from pb_residential_roof_plan_faces import _touching

    lines = np.array([[0.0, 0.0, 10.0, 10.0], [50.0, 50.0, 90.0, 90.0], [30.0, 30.0, 12.3, 12.4]])
    near = list(_touching(np.array([10.2, 10.3, 12.0, 12.0]), lines, np.array([1.0, 2.0, 3.0])))
    assert [w for _t, w in near] == [1.0, 3.0]
    assert list(_touching(np.array([200.0, 0.0, 210.0, 9.0]), lines, np.array([1.0, 2.0, 3.0]))) == []
