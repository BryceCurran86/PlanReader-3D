"""A stair in an angled wing is read too, and the hole a stair comes up through is no floor, though the ceiling runs over it."""
import math

import fitz
import pytest
from shapely.geometry import Polygon

from pb_residential_materials_measurements import compute_independent_residential_measurements as measure
from pb_residential_stair_wells import find_stair_wells, floor_without_the_stairs, stair_shape

MM, TILT = 35.28, math.radians(6.0)
ROOM = {"region_id": "r1", "role": "named_region", "labels": ["LIVING"], "display_name": "LIVING", "polygon_pdf_pts": [[0, 0], [300, 0], [300, 300], [0, 300]]}


def at(x, y):
    return fitz.Point(x * math.cos(TILT) - y * math.sin(TILT), x * math.sin(TILT) + y * math.cos(TILT))


def line(x0, y0, x1, y1, width=0.96):
    return {"color": (0, 0, 0), "width": width, "items": [("l", at(x0, y0), at(x1, y1))]}


WALLS = [line(20, y, 260, y) for y in (60, 63)] + [line(x, 60, x, 260) for x in (20, 23)]
TREADS = [line(130 + i * 7.1, 80, 130 + i * 7.1, 110, 0.3) for i in range(7)] + [line(100, 112 + i * 7.1, 128, 112 + i * 7.1, 0.3) for i in range(8)]


def mark(text):
    p = at(110, 95)
    return [(p.x - 3, p.y - 3, p.x + 3, p.y + 3, text, 0, 0, 0)]


def test_two_flights_and_the_landing_between_them():
    (well,) = find_stair_wells([*WALLS, *TREADS], mark("DN."), [], MM)
    assert well["tread_lines"] == [8, 7] or well["tread_lines"] == [7, 8]
    assert well["floor_is_open"] and stair_shape(well).contains(fitz_point(at(114, 95)))          # the landing is part of the opening
    assert not stair_shape(well).contains(fitz_point(at(160, 150)))                               # the floor inside the turn is not
    assert well["area_m2"] == pytest.approx(stair_shape(well).area * (MM / 1000) ** 2, abs=0.01)


def fitz_point(p):
    from shapely.geometry import Point
    return Point(p.x, p.y)


def test_no_angled_stair_without_its_mark():
    assert find_stair_wells([*WALLS, *TREADS], [], [], MM) == []


@pytest.mark.parametrize("text, open_floor", [("DN", True), ("UP", False)])
def test_the_opening_comes_off_the_floor_but_not_off_the_ceiling(text, open_floor):
    wells = find_stair_wells([*WALLS, *TREADS], mark(text), [], MM)
    area = Polygon(ROOM["polygon_pdf_pts"]).area * (MM / 1000) ** 2
    (room,) = floor_without_the_stairs([{**ROOM, "area_m2": round(area, 3)}], wells, MM)
    assert room["area_m2"] == round(area, 3)
    with_stair, without = (measure([r], [], mm_per_pt=MM, wall_height_mm=2400) for r in (room, {**ROOM, "area_m2": round(area, 3)}))
    lost = without["floor_measurements"][0]["finished_installation_area_m2"] - with_stair["floor_measurements"][0]["finished_installation_area_m2"]
    assert lost == pytest.approx(wells[0]["area_m2"] if open_floor else 0.0, abs=0.01)
    assert with_stair["ceiling_measurements"] == without["ceiling_measurements"]
