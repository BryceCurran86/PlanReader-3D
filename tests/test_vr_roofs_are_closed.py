"""No open gable ends, no roof lifted off its walls, and no second roof inside the upstairs rooms."""
import math

from shapely.geometry import Polygon, box

from pb_vr_ordered_geometry_exporter import _gable_walls, _hipped_roofs, _rectangles_over


def area(gables):
    total = 0.0
    for g in gables:
        for a, b, c in zip(*[iter(g["vertices"])] * 3):
            u, v = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
            total += math.hypot(u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]) / 2
    return total


def walls(ring, level, height=2.4):
    return [{"levelId": level, "proposalId": f"{level}-{n}", "start": a, "end": b, "heightM": height, "assembly": {"sourceRole": "exterior"}}
            for n, (a, b) in enumerate(zip(ring, [*ring[1:], ring[0]]))]


def test_both_gable_ends_are_closed_up_to_the_ridge():
    gables = _gable_walls([[0, 0], [10, 0], [10, 6], [0, 6]], 2.4, 25.0)
    rise = 3 * math.tan(math.radians(25))
    assert len(gables) == 2 and abs(area(gables) - 2 * 6 * rise / 2) < 0.01
    assert abs(max(v[1] for g in gables for v in g["vertices"]) - (2.4 + rise)) < 0.001
    assert all(v[0] in (0, 10) for g in gables for v in g["vertices"])


def test_a_wall_set_back_under_the_eave_side_is_closed_too():
    ring = [[0, 0], [10, 0], [10, 6], [6, 6], [6, 5], [0, 5]]
    back = [g for g in _gable_walls(ring, 2.4, 20.0) if all(v[2] == 5 for v in g["vertices"])]
    assert len(back) == 1 and abs(area(back) - 6 * math.tan(math.radians(20))) < 0.01


def test_an_l_shape_is_covered_by_two_rectangles_and_the_floor_below_only_where_it_is_open():
    upper = [[0, 3], [6, 3], [6, 0], [14, 0], [14, 9], [0, 9]]
    assert len(_rectangles_over(Polygon(upper))) == 2
    lower = [[0, 0], [14, 0], [14, 9], [0, 9]]
    sections = _hipped_roofs(walls(lower, "level-1") + walls(upper, "up"), ["level-1", "up"], 22.5, 0.45)["sections"]
    at = {level: [box(s["x"], s["z"], s["x"] + s["width"], s["z"] + s["depth"]) for s in sections if s["levelId"] == level] for level in ("level-1", "up")}
    assert len(at["up"]) == 2 and len(at["level-1"]) == 1 and {s["kind"] for s in sections} == {"hip"}
    assert at["level-1"][0].area < 7 * 4                                                        # only the corner with nothing above it
    top = at["up"][0].union(at["up"][1])
    assert top.buffer(0.001).contains(Polygon(upper).buffer(0.44, join_style=2))                # with its eaves all round


def test_no_outside_walls_means_no_roof_is_made_up():
    assert _hipped_roofs([], ["level-1", "up"], 22.5, 0.45) is None
