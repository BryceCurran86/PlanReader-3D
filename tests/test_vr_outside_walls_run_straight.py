"""A jog too small to build in the 3D house must not tilt the wall it stands in, nor leave that wall drawn twice."""
import math

from shapely.geometry import Polygon

from pb_vr_ordered_geometry_exporter import _clean_simple_ring_m, _walls_inside_rooms, _without_slopes_over_jogs


def ring_of(points):
    poly = Polygon(points)
    ring = _clean_simple_ring_m(poly, ox=0.0, oy=0.0, simplify_tol_m=0.14, min_edge_m=0.22)
    return ring, _without_slopes_over_jogs(ring, poly, ox=0.0, oy=0.0)


def off_square(ring):
    return [e for e in zip(ring, ring[1:] + ring[:1]) if min(abs(e[0][0] - e[1][0]), abs(e[0][1] - e[1][1])) > 0.001]


def test_a_wall_with_a_small_jog_runs_straight_where_most_of_it_is_drawn():
    before, after = ring_of([(0, 0), (21, 0), (21, 11.7), (17, 11.7), (17, 11.806), (0, 11.806)])
    assert off_square(before) and not off_square(after)
    assert {y for _x, y in after} == {0.0, 11.806} and len(after) == len(before)


def test_a_ledge_drawn_outside_half_the_wall_does_not_move_it():
    for flip in (1, -1):
        pts = [(0, 0), (9.8, 0), (9.8, 8.8 * flip), (4.7, 8.8 * flip), (4.7, 8.64 * flip), (0, 8.64 * flip)]
        _before, after = ring_of(pts)
        assert {y for _x, y in after} == {0.0, 8.64 * flip}


def test_a_wall_drawn_on_an_angle_stays_on_it():
    before, after = ring_of([(0, 0), (10, 0), (10, 8), (0, 8.15)])
    assert after == before and off_square(after)


def test_a_slot_along_an_outside_wall_is_not_a_second_wall():
    ring = [(0.0, 0.0), (20.0, 0.0), (20.0, 10.0), (0.0, 10.15)]
    rooms = [{"poly_m": Polygon([(0, 0), (20, 0), (20, 10.1), (0, 10.1)]), "name": "LIVING"}]
    slot = Polygon([(0, 10.0), (20, 10.0), (20, 10.1), (0, 10.1)])
    found = _walls_inside_rooms(rooms, [], ring, [slot], ox=0.0, oy=0.0)
    assert not [w for w in found if math.dist(*w) > 10.0]
