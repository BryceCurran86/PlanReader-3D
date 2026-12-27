"""An open door's leaf, a shower's edge and a vanity stand on the bathroom's floor: none of them is a wall."""
from types import SimpleNamespace

from pb_residential_room_cells import _is_a_bench, _open_door_leaves, floor_given_to_its_rooms
from shapely.geometry import LineString, Polygon

MM = 20.0                                                      # the space is 150 x 75 pt = 3.0 x 1.5 m
OUTER = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [150, 0], [150, 75], [0, 75]]}


def _room(x0, x1, name="ENS"):
    return {"region_id": name, "role": "named_region", "display_name": name, "labels": [name], "area_m2": (x1 - x0) * 75 * 4e-4,
            "polygon_pdf_pts": [[x0, 0], [x1, 0], [x1, 75], [x0, 75]]}


def _line(*p):
    return {"type": "s", "width": 1.0, "color": (0, 0, 0), "items": [("l", SimpleNamespace(x=p[0], y=p[1]), SimpleNamespace(x=p[2], y=p[3]))]}


def _across(x, wide):
    return [_line(x, 0, x, 75), _line(x + wide, 0, x + wide, 75), _line(x, 0, x + wide, 0), _line(x, 75, x + wide, 75)]


def _given(regions, drawings, openings=()):
    return floor_given_to_its_rooms(OUTER, regions, (), drawings, openings, mm_per_pt=MM, wall_stroke_pt=1.0)


def test_the_shower_past_its_thin_edge_is_part_of_the_ensuite():
    out = _given([_room(0, 100)], _across(100, 0.6))           # 12 mm
    assert [r["display_name"] for r in out] == ["ENS"] and out[0]["area_m2"] > 4.3


def test_a_cupboard_past_a_wall_is_no_part_of_the_ensuite_and_a_thin_front_still_parts_a_bedroom():
    assert [r["display_name"] for r in _given([_room(0, 100)], _across(100, 4.0))] == ["ENS", "CUPBOARD (no name on plan)"]
    assert len(_given([_room(0, 100, "BED 1")], _across(100, 0.6))) == 2


def test_an_open_leaf_is_found_square_to_its_wall_and_as_long_as_the_doorway():
    door = {"opening_category": "door", "bounds_pdf_pts": [40.0, 75.0, 81.0, 80.0]}
    sides = [LineString([(x, 34), (x, 75)]) for x in (40.0, 42.0)]
    (leaf,) = _open_door_leaves(sides, [door], mm_per_pt=MM)
    assert leaf.bounds == (40.0, 34.0, 42.0, 75.0)
    wall = [LineString([(x, 34), (x, 75)]) for x in (40.0, 45.0)]
    assert not _open_door_leaves(wall, [door], mm_per_pt=MM)                                      # 100 mm: a wall
    assert not _open_door_leaves(sides, [{**door, "opening_category": "window"}], mm_per_pt=MM)


def test_a_vanity_with_basins_is_a_bench_and_a_wall_round_a_duct_is_not():
    basin = lambda x: [(x, 5), (x + 20, 5), (x + 20, 25), (x, 25)]
    assert _is_a_bench(Polygon([(0, 0), (75, 0), (75, 30), (0, 30)], [basin(8), basin(47)]), MM)
    assert not _is_a_bench(Polygon([(0, 0), (60, 0), (60, 40), (0, 40)], [[(5, 5), (55, 5), (55, 35), (5, 35)]]), MM)
