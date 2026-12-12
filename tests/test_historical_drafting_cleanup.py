import fitz
from pb_source_structural_cleanup import anonymous_drafting_path_groups, blank_anonymous_drafting_paths

def stroke(a,b,**kw):
    return dict(type="s",color=(0.,0.,0.),width=.48,items=[("l",fitz.Point(*a),fitz.Point(*b))],**kw)

def test_dimension_mask_retains_native_positions_and_source():
    ds=[stroke((-5,0),(20,0)),stroke((20,0),(105,0))]
    for x in (0,100):
        ds.extend(stroke((x,0),p) for p in ((x-3,3),(x+3,-3),(x,10),(x,-10)))
    ds.append(stroke((0,30),(100,30),layer="WALL"))
    groups=anonymous_drafting_path_groups(ds,[])
    assert {0,1} <= groups["dimension_ink"]
    out,counts=blank_anonymous_drafting_paths(ds,ds,groups)
    assert len(out)==len(ds) and not out[0]["items"]
    assert out[-1] is ds[-1] and ds[0]["items"]
    assert counts["dimension_ink"]>=2
    ds[0]=dict(ds[0],layer="WALL")
    assert 0 not in anonymous_drafting_path_groups(ds,[])["dimension_ink"]

def test_leader_mask_requires_prose_and_preserves_explicit_structure():
    ds=[stroke((50,0),(45,5)),stroke((50,0),(45,-5)),stroke((50,0),(0,0)),stroke((0,0),(0,20)),stroke((0,20),(0,40)),stroke((20,20),(20,40),layer="WALL")]
    words=[(-5,41,5,48,"INSTALL"),(-5,49,5,56,"FANS")]
    assert anonymous_drafting_path_groups(ds,words)["annotation_leader"]==frozenset(range(5))
    assert not anonymous_drafting_path_groups(ds,[])["annotation_leader"]
    ds[2]=dict(ds[2],layer="WALL")
    assert not anonymous_drafting_path_groups(ds,words)["annotation_leader"]

def test_unaligned_candidates_abstain():
    ds=[stroke((0,0),(20,0))]
    assert blank_anonymous_drafting_paths(ds,[],{"dimension_ink":{0}})==((),{})
