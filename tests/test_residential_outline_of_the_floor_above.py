"""A lower floor that draws the floor above over it as a dashed outline shows where the two stand."""
from shapely.affinity import translate
from shapely.geometry import Polygon

from pb_residential_shared_sheet_lines import dashed_runs, offset_by_the_outline_drawn_below

MM = 35.28
UPPER = Polygon([(0, 0), (536, 0), (536, 200), (460, 200), (460, 290), (0, 290)])
LOWER = Polygon([(200, 100), (420, 100), (420, 240), (200, 240)])


def dashes(poly, dash=8.5, gap=5.6):
    out = set()
    ring = list(poly.exterior.coords)
    for (ax, ay), (bx, by) in zip(ring, ring[1:]):
        long = max(abs(bx - ax), abs(by - ay))
        ux, uy, t = (bx - ax) / long, (by - ay) / long, 0.0
        while t < long:
            e = min(long, t + dash)
            p, q = sorted([(ax + ux * t, ay + uy * t), (ax + ux * e, ay + uy * e)])
            out.add(tuple(round(v, 1) for v in (*p, *q)))
            t += dash + gap
    return out


def test_the_upper_floor_goes_where_its_dashed_outline_is_drawn():
    step = offset_by_the_outline_drawn_below(LOWER, UPPER, MM, dashes(translate(UPPER, 113.0, 65.0)))
    assert step is not None and abs(step[0] - 113.0) < 3 and abs(step[1] - 65.0) < 3


def test_a_dashed_box_of_another_shape_places_nothing():
    other = Polygon([(100, 60), (400, 60), (400, 420), (100, 420)])
    assert offset_by_the_outline_drawn_below(LOWER, UPPER, MM, dashes(other)) is None
    assert offset_by_the_outline_drawn_below(LOWER, UPPER, MM, set()) is None


def test_solid_lines_are_no_dashes():
    assert dashed_runs({(0.0, 0.0, 300.0, 0.0)}, MM) == []
