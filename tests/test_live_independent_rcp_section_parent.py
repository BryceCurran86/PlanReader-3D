from types import SimpleNamespace as NS
from shapely.geometry import Polygon
from pb_live_independent_rcp_section_parent import (
    _same_native_region, _exact_native_wall_support, grouped_rcp_parent_candidates,
)

RING=((0,0),(10,0),(10,10),(0,10))


def test_independent_rcp_region_requires_complete_original_shape():
    r=NS(ring_pdf_pts=RING,hole_rings_pdf_pts=())
    assert _same_native_region(Polygon(RING),r)
    assert not _same_native_region(Polygon(((0,0),(10,0),(10,5),(0,10))),r)
    r.hole_rings_pdf_pts=(((4,4),(6,4),(6,6),(4,6)),)
    assert not _same_native_region(Polygon(RING),r)


def test_rcp_boundary_must_be_covered_not_merely_nearby():
    def paint(rect,**kw):
        return dict(rect=rect,items=(("re",rect,1),),fill=(0.,0.,0.),
                    fill_opacity=1,**kw)
    draws=[paint((-1,-1,0,11)),paint((10,-1,11,11)),
           paint((0,-1,10,0)),paint((0,10,10,11))]
    r=NS(ring_pdf_pts=RING,edge_source_ids=tuple("drawing:"+str(i) for i in range(4)))
    assert _exact_native_wall_support(r,draws)==r.edge_source_ids
    draws[3]=paint((0,10.1,10,11))
    assert not _exact_native_wall_support(r,draws)
    draws[3]=paint((0,10,10,11),layer="A-EQUIPMENT")
    assert not _exact_native_wall_support(r,draws)


def test_existing_ceiling_owners_and_unresolved_grouped_rooms_are_preserved():
    room=NS(canonical_room_id="r",physical_room_id="p",document_id="d",
            section_labels=("A","B"),section_label_evidence_ids=("native",),
            geometry_complete=True,wall_relationships_complete=True,
            viewport_id="v",source_room_face_record_id="face")
    claim=NS(canonical_rooms=(room,),canonical_ceilings=(),ceiling_lining_quantity_evidence=())
    assert tuple(grouped_rcp_parent_candidates(claim))==(room,)
    claim.canonical_ceilings=(NS(room_entity_id="r",canonical_ceiling_id="c"),)
    assert not tuple(grouped_rcp_parent_candidates(claim))
    claim.canonical_ceilings=()
    room.wall_relationships_complete=False
    assert not tuple(grouped_rcp_parent_candidates(claim))


def test_grouped_room_aliases_cannot_create_competing_ceiling_parents():
    room=NS(canonical_room_id="r",physical_room_id="p",document_id="d",
            section_labels=("A","B"),section_label_evidence_ids=("native",),
            geometry_complete=True,wall_relationships_complete=True,
            viewport_id="v",source_room_face_record_id="face")
    claim=NS(canonical_rooms=(room,),canonical_ceilings=(),ceiling_lining_quantity_evidence=())
    assert tuple(grouped_rcp_parent_candidates(claim))==(room,)
    claim.canonical_rooms=(room,NS(**{**vars(room),"canonical_room_id":"alias",
                                    "source_room_face_record_id":"other-face"}))
    assert not tuple(grouped_rcp_parent_candidates(claim))
    claim.canonical_rooms=(room,NS(**{**vars(room),"canonical_room_id":"alias",
                                    "physical_room_id":"other-physical"}))
    assert not tuple(grouped_rcp_parent_candidates(claim))


def test_grouped_rcp_feature_review_preserves_actual_room_boundary():
    from pb_live_independent_rcp_section_parent import _grouped_rcp_feature_review
    shape=Polygon(((0,0),(100,0),(100,40),(40,40),(40,100),(0,100)))
    def mark(x,y):
        return [(x,y,x+12,y+4,"SKYLIGHT",0,0,0)]
    assert _grouped_rcp_feature_review(mark(60,60),shape) is None
    review=_grouped_rcp_feature_review(mark(10,60),shape)
    assert review["reason"]=="grouped_rcp_native_feature_composition_unresolved"
    assert not review["commercial_publishable"]
    assert not review["measurement_authorized"]
    assert review["feature_mentions"][0]["label"]=="SKYLIGHT"
    assert _grouped_rcp_feature_review(mark(35,60),shape) is not None
