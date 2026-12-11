from types import SimpleNamespace
from pb_vr_native_partition_returns import recover_native_partition_returns
from pb_vr_source_plan_scene_builder import SourceWallSegment, SourceOpeningCandidate

def host(id,x,z0,z1,pid):
    return SourceWallSegment(id,"internal",(x,z0),(x,z1),.07,(pid,),"Enclosure_WallInternal")

def band(layer="Enclosure_WallInternal", fill=(0.,0.,0.)):
    pts=[(0.,.965),(.25,.965),(.25,1.035),(0.,1.035),(0.,.965)]
    return dict(layer=layer,fill=fill,rect=(0.,.965,.25,1.035),items=[("l",a,b) for a,b in zip(pts,pts[1:])])

def run(walls,drawings,openings=()):
    return recover_native_partition_returns(walls,drawings,lambda x,y:(x,y),1.,openings,bounds_pt=(-1,-1,3,3),canonical_path_ids=set(range(len(drawings))))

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

def test_short_return_excluded_by_canonical_route_is_not_readmitted():
    walls=[host("a",.035,0,1,8),host("b",.215,1,2,9)]
    assert recover_native_partition_returns(walls,[band()],lambda x,y:(x,y),1.,[],bounds_pt=(-1,-1,3,3),canonical_path_ids=set())==tuple(walls)


def test_end_contact_requires_native_ink_unique_host_and_no_opening():
    import fitz
    from pb_vr_native_partition_returns import recover_native_wall_end_contacts
    def rect(x0,y0,x1,y1,layer="Enclosure_WallInternal"):
        return {"layer":layer,"fill":(0.,0.,0.),"items":[("re",fitz.Rect(x0,y0,x1,y1),1)]}
    a=SourceWallSegment("a","internal",(0,1),(.9,1),.08,(0,),"Enclosure_WallInternal")
    b=SourceWallSegment("b","internal",(1.,.5),(1.,1.5),.08,(1,),"Enclosure_WallInternal")
    drawings=[rect(0,.96,1.,1.04),rect(.96,.5,1.04,1.5)]
    trace=[{"native_path_indices":[0]},{"native_path_indices":[1]}]
    run=lambda ws,ds,ops=(),rows=trace: recover_native_wall_end_contacts(ws,ds,rows,lambda x,y:(x,y),ops)
    result=run([a,b],drawings)
    assert result[0].end_m==(.962,1.) and result[1]==b
    assert run([a,b],[rect(0,.96,.9,1.04),drawings[1]])== (a,b)
    assert run([a,b],drawings,rows=trace[1:])==(a,b)
    o=SourceOpeningCandidate("d","door","internal_swing",(.93,1.),.8,True)
    assert run([a,b],drawings,[o])==(a,b)
    c=SourceWallSegment("c","internal",(1.01,.4),(1.01,1.6),.08,(2,),"Enclosure_WallInternal")
    assert run([a,b,c],drawings)==(a,b,c)
