"""Source-neutral door ownership regressions; deferred to release validation."""
from types import SimpleNamespace as NS
from shapely.geometry import box
from shapely.ops import unary_union
import pytest

from pb_live_floor_installation_costing import (
    authenticate_original_doorway_transitions, _source_doorways,
)
from pb_migration_contracts import stable_contract_id


def ring(a,b,c,d):
    return tuple(box(a,b,c,d).exterior.coords)


def doorway():
    return {"opening_id":"door", "finish_ids":("left","right"),
            "aperture_ring_pdf_pts":ring(0,0,10,10),
            "closed_leaf_line_pdf_pts":((5,0),(5,10))}


def test_two_exact_adjacent_finishes_still_own_full_aperture():
    owned={"left":(1,box(-5,0,5,10),""),"right":(2,box(5,0,15,10),"")}
    assert authenticate_original_doorway_transitions((doorway(),),owned,
        unary_union([v[1] for v in owned.values()])) is None


@pytest.mark.parametrize("case", ["third_fill", "third_overlap", "pair_overlap", "same_owner"])
def test_complete_global_paint_is_not_proof_of_exact_adjacent_finish_ownership(case):
    d=doorway()
    left=box(-5,0,5,10)
    right=box(5,0,15,10)
    owned={"left":(1,left,""),"right":(2,right,"")}
    if case=="third_fill":
        # Keep the full closed leaf seam but replace a remote aperture strip
        # with another finish. Aggregate paint coverage is still complete.
        owned["right"]=(2,right.difference(box(8,0,10,10)),"")
        owned["third"]=(3,box(8,0,10,10),"")
    elif case=="third_overlap":
        owned["third"]=(3,box(7,2,8,3),"")
    elif case=="pair_overlap":
        owned["right"]=(2,right.union(box(4,2,5,3)),"")
    else:
        d["finish_ids"]=("left","left")
    installed=unary_union([v[1] for v in owned.values()])
    assert authenticate_original_doorway_transitions((d,),owned,installed) is not None


@pytest.mark.parametrize("foreign", [False,True])
@pytest.mark.parametrize("host_mode", ["canonical", "native_member", "ambiguous_member"])
def test_rehashed_leaf_receipt_cannot_bind_another_aperture(foreign, host_mode):
    sha="a"*64
    aperture=(30.,40.,50.,60.)
    leaf=((40.,40.),(40.,60.))
    proof={"source_sha256":sha,"page_index":0,"opening_label":"D1",
           "source_swing":{"axis":"vertical",
                           "aperture_bbox_pdf_pts":(29.,40.,51.,60.) if foreign else aperture,
                           "closed_leaf_line_pdf_pts":leaf}}
    eid=stable_contract_id("source_drawn_closed_leaf",proof,digest_chars=32)
    review={"source_sha256":sha,"page_index":0,"recoverable_openings":({
        "status":"CANDIDATE","opening_box_pdf_pts":aperture,
        "closed_leaf_line_pdf_pts":leaf,"closed_leaf_source_evidence":proof,
        "closed_leaf_source_evidence_id":eid},),"unresolved_openings":()}
    left=NS(canonical_floor_id="left",polygon_pdf_pts=ring(10,30,30,70),
            bounding_wall_ids=("wall",),canonical_bounding_wall_ids=("wall",))
    right=NS(canonical_floor_id="right",polygon_pdf_pts=ring(50,30,70,70),
             bounding_wall_ids=("wall",),canonical_bounding_wall_ids=("wall",))
    opening=NS(source_sha256=sha,page_id="1",viewport_id="v",host_wall_id="wall",
               canonical_opening_id="door",physical_opening_id="phys",opening_kind="door",
               geometry_complete=True,host_binding_record_id="bind",host_frame_record_id="frame",
               source_geometries=(aperture,))
    wall=NS(canonical_wall_id="wall",plan_members=(),opening_identity_ids=("door",))
    trace=NS(source_sha256=sha,page_index=0,model={"rooms":[{"trace_room_id":"room"}],
             "openings":[{"bounds_pdf_pts":aperture}]})
    claim=NS(canonical_walls=(wall,),canonical_openings=(opening,),canonical_source_traces=(trace,))
    if host_mode != "canonical":
        left.bounding_wall_ids=("member-left",)
        right.bounding_wall_ids=("member-right",)
        opening.host_wall_id="member-left"
        wall.plan_members=(NS(wall_candidate_id="member-left"),
                           NS(wall_candidate_id="member-right"))
        if host_mode == "ambiguous_member":
            rival=NS(canonical_wall_id="rival",
                     plan_members=(NS(wall_candidate_id="member-left"),),
                     opening_identity_ids=())
            claim.canonical_walls=(wall,rival)
    doors,reason=_source_doorways(claim,(left,right),(review,),sha,"1","v")
    if host_mode == "ambiguous_member":
        assert doors is None and reason=="source_door_wall_ownership_conflict"
    elif foreign:
        assert doors is None and reason=="source_closed_leaf_receipt_conflict"
    else:
        assert doors is not None and len(doors)==1,reason
