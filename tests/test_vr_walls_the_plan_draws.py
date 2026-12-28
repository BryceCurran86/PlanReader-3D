"""The 3D house stands on the walls, courts and floors its plan draws."""
import math

from shapely.geometry import Polygon, box

import pb_vr_ordered_geometry_exporter as X
from pb_residential_room_cells import outdoors_kept_outside


def _room(name, x0, y0, x1, y1, role="named_region"):
    return {"display_name": name, "role": role, "region_id": name, "poly_m": box(x0, y0, x1, y1)}


def _wall(a, b, *openings, thick=100):
    return {"start": list(a), "end": list(b), "assembly": {"thicknessMm": thick, "sourceRole": "internal"}, "openings": list(openings)}


def test_a_court_or_a_portico_is_outside_and_a_garage_is_not():
    assert all(X._outdoors(_room(n, 0, 0, 1, 1)) for n in ("LIVING COURT", "ENTRY PORTICO", "PORCH", "CARPORT", "DRIVEWAY"))
    assert not any(X._outdoors(_room(n, 0, 0, 1, 1)) for n in ("GARAGE", "SUNROOM", "LIVING"))


def test_a_room_edge_with_no_drawn_wall_still_gets_one():
    edges = [((0.0, 0.0), (4.0, 0.0)), ((4.0, 0.0), (4.0, 3.0))]
    left = X._not_yet_walled(edges, [((0.0, 0.05), (4.0, 0.05))])
    assert len(left) == 1 and math.dist(*left[0]) > 2.5 and left[0][0][0] == left[0][1][0] == 4.0
    assert X._not_yet_walled(edges, edges) == []


def test_a_bench_front_is_no_wall_and_a_wall_between_two_rooms_is():
    rooms = [_room("KITCHEN", 0, 0, 5, 4), _room("BED 1", 5.1, 0, 9, 4)]
    bench = {"source": "drawn", "kind": "bench", "bounds_pt": [0, 0, 3, 0.6], "turn": 0}
    front, between = ((0.0, 0.62), (3.0, 0.62)), ((5.05, 0.0), (5.05, 4.0))
    assert X._without_fittings_and_leaves([front, between], rooms, [bench], [], scale_m=1.0, ox=0.0, oy=0.0) == [between]


def test_ceilings_reach_the_walls_round_a_room_traced_short():
    ring = [(0.0, 0.0), (6.0, 0.0), (6.0, 4.0), (0.0, 4.0)]
    walls = [_wall(a, b) for a, b in zip(ring, ring[1:] + ring[:1])]
    short = Polygon([(0.05, 0.05), (5.95, 0.05), (5.95, 3.95), (2.0, 3.95), (2.0, 3.3), (0.05, 3.3)])
    lined, cupboards = X._ceilings_up_to_the_walls([short], walls, ring)
    assert sum(p.area for p in [*lined, *cupboards]) > 0.99 * 5.9 * 3.9


def test_a_sliding_door_is_checked_against_the_wall_it_ends_up_in():
    door = {"openingId": "d", "openingKind": "door", "offsetM": 0.1, "widthM": 1.8, "heightM": 2.1, "sillHeightM": 0.0, "doorMechanism": "sliding"}
    wall = _wall((0, 0), (5, 0), door)
    X._mark_doors_without_a_track([wall])
    assert "doorMotionUnverified" not in door
    wall["end"] = [3.0, 0]
    X._mark_doors_without_a_track([wall])
    assert door["doorMotionUnverified"] is True


def _region(name, *pts):
    return {"display_name": name, "role": "named_region", "polygon_pdf_pts": [list(p) for p in pts], "area_m2": Polygon(pts).area / 100.0}


OUTER = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [100, 0], [100, 60], [0, 60]]}


def test_a_deck_read_on_through_its_door_gives_the_floor_back_to_the_garage():
    garage = _region("GARAGE", (2, 2), (98, 2), (98, 58), (2, 58), (2, 40), (20, 40), (20, 30), (2, 30))
    deck = _region("DECK", (-30, 0), (0, 0), (0, 30), (20, 30), (20, 40), (0, 40), (0, 60), (-30, 60))
    new = outdoors_kept_outside([garage, deck], OUTER, mm_per_pt=100.0)
    assert abs(new[0]["area_m2"] - (96 * 56) / 100.0) < 0.2 and abs(new[1]["area_m2"] - 18.0) < 0.01


def test_a_verandah_wholly_outside_or_a_court_inside_is_left_alone():
    rooms = [_region("LIVING", (2, 2), (98, 2), (98, 40), (2, 40)), _region("COURT", (2, 42), (98, 42), (98, 58), (2, 58)), _region("DECK", (-30, 0), (-2, 0), (-2, 60), (-30, 60))]
    assert outdoors_kept_outside(rooms, OUTER, mm_per_pt=100.0) == rooms
