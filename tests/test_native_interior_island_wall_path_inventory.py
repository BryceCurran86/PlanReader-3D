"""Interior island evidence must be local to the full hole boundary."""
from types import SimpleNamespace
import numpy as np
from shapely.geometry import Polygon, box

from pb_layered_wall_doorway_room_ring_shadow import _interior_wall_path_inventory

OUTER = ((0, 0), (20, 0), (20, 20), (0, 20))
ISLAND = ((4, 4), (6, 4), (6, 6), (4, 6))


def inventory(polygons):
    strips = [SimpleNamespace(polygon=p, native_path_indices=lambda i=i: (i,))
              for i, p in enumerate(polygons)]
    return _interior_wall_path_inventory(Polygon(OUTER, holes=(ISLAND,)),
                                        strips, np.array(polygons, dtype=object))


def test_complete_native_island_support_is_local():
    assert inventory([box(4, 4, 6, 6), box(0, 0, 1, 20)]) == ((0,),)


def test_one_edge_or_exterior_wall_does_not_prove_an_island():
    assert inventory([box(4, 4, 6, 4.5), box(0, 0, 1, 20)]) == ((),)
    assert inventory([box(0, 0, 1, 20)]) == ((),)


def test_union_of_native_strip_boundaries_can_support_one_island():
    assert inventory([box(4, 4, 5, 6), box(5, 4, 6, 6)]) == ((0, 1),)
