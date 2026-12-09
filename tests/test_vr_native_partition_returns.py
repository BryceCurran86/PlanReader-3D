from types import SimpleNamespace
from pb_vr_native_partition_returns import recover_native_partition_returns
from pb_vr_source_plan_scene_builder import SourceWallSegment, SourceOpeningCandidate

def host(id,x,z0,z1,pid):
    return SourceWallSegment(id,"internal",(x,z0),(x,z1),.07,(pid,),"Enclosure_WallInternal")

def band(layer="Enclosure_WallInternal", fill=(0.,0.,0.)):
    pts=[(0.,.965),(.25,.965),(.25,1.035),(0.,1.035),(0.,.965)]
    return dict(layer=layer,fill=fill,rect=(0.,.965,.25,1.035),items=[("l",a,b) for a,b in zip(pts,pts[1:])])

def run(walls,drawings,openings=()):
    return recover_native_partition_returns(walls,drawings,lambda x,y:(x,y),1.,openings,bounds_pt=(-1,-1,3,3))

def test_native_short_return_recovers_only_with_two_independent_wall_ends():
    walls=[host("a",.035,0,1,8),host("b",.215,1,2,9)]
    got=run(walls,[band()])
    assert len(got)==3
    assert got[-1].native_path_ids==(0,)
    assert got[-1].thickness_authority==""
    assert got[-1].start_m==(.035,1.)
    assert got[-1].end_m==(.215,1.)
    assert len(run(walls[:1],[band()]))==1
    assert len(run(walls,[band("Furniture")]))==2
    assert len(run(walls,[band(fill=(.8,.8,.8))]))==2

def test_return_never_bridges_registered_opening_or_duplicate():
    walls=[host("a",.035,0,1,8),host("b",.215,1,2,9)]
    o=SourceOpeningCandidate("d","door","internal_swing",(.125,1.),.8,True)
    assert len(run(walls,[band()],[o]))==2
    got=run(walls,[band(),band()])
    assert len(got)==3


def test_mitred_native_quadrilateral_is_recovered_and_ambiguous_host_is_refused():
    walls=[host("a",.035,0,1.035,8),host("b",.215,.965,2,9)]
    d=band()
    pts=[(0.,1.035),(.07,.965),(.25,.965),(.18,1.035),(0.,1.035)]
    d["items"]=[("l",a,b) for a,b in zip(pts,pts[1:])]
    got=run(walls,[d])
    assert len(got)==3
    assert len(run(walls+[host("ambiguous",.04,0,1.035,10)],[d]))==3
