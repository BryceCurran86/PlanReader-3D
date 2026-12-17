from shapely.geometry import Polygon
from pb_vr_ordered_geometry_exporter import _recover_uncovered_partition_tails

def _wall(a,b,openings=()):
    return {"start":a,"end":b,"assembly":{"sourceRole":"internal"},"openings":list(openings)}

def test_partial_overlap_does_not_erase_long_source_partition():
    rooms=[{"poly_m":Polygon([(0,0),(3,0),(3,-1),(0,-1)])}]
    walls=[_wall((0,0),(1,0))]
    tails=_recover_uncovered_partition_tails(rooms,[],walls,ox=0,oy=0)
    assert ((1.0,0.0),(3.0,0.0)) in tails or ((3.0,0.0),(1.0,0.0)) in tails

def test_exterior_and_opening_guard():
    rooms=[{"poly_m":Polygon([(0,0),(3,0),(3,1),(0,1)])}]
    ring=[(0,0),(3,0),(3,1),(0,1)]
    assert _recover_uncovered_partition_tails(rooms,ring,[],ox=0,oy=0)==[]
    walls=[_wall((0,0),(1,0),[{"offsetM":.2,"widthM":.8}])]
    assert not any(a[1]==b[1]==0 for a,b in _recover_uncovered_partition_tails(rooms,[],walls,ox=0,oy=0))
