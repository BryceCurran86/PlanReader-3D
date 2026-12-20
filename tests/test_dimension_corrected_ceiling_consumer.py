from dataclasses import replace
import math
import pytest
from pb_dimension_corrected_geometry_authority import CorrectedGeometryReceipt, _SEAL
from pb_dimension_corrected_ceiling_consumer import review_corrected_ceiling
from pb_source_feature_raked_ceiling_authority_shadow import (
    CorroboratedCeilingFootprint, CeilingProfileKind as Kind,
    DocumentedCeilingPitchSpec, BulkheadZoneSpec, CofferRecessSpec,
    CeilingAccessHatchSpec,
)
from pb_migration_contracts import EvidenceResolutionStatus as Status


def rect(x,y,w,h):
    return ((x,y),(x+w,y),(x+w,y+h),(x,y+h))


def fixture():
    old=rect(0,0,4000,3000)
    new=rect(0,0,4020,3000)
    sha="a"*64
    correction=CorrectedGeometryReceipt(
        record_id="correction",scope=("doc","rev",sha,"snap","1","scope"),
        face_receipt_ids=("face",),dimension_ids=("dim",),
        original_room_ids=("room",),original_opening_frame_ids=(),
        wall_positions_mm=(),room_polygons_mm=(("room",new,()),),
        opening_origins_pt=(),mm_per_pt=1.,room_edge_owners=(),
        wall_translations_mm=(),original_room_polygons_mm=(("room",old),),
        opening_plan_frames=(),_seal=_SEAL)
    fp=CorroboratedCeilingFootprint("ceiling","doc","rev",sha,"1","view",old,("rcp-dim",))
    return correction,fp


def review(c,fp,kind=Kind.FLAT,**kwargs):
    return review_corrected_ceiling(correction=c,room_face_record_id="room",
                                    footprint=fp,profile_kind=kind,**kwargs)


def test_flat():
    c,fp=fixture()
    r=review(c,fp)
    assert r is not None and r.status is Status.CANDIDATE
    assert r.net_lining_area_m2==pytest.approx(12.06)
    assert "correction" in r.evidence_ids
    assert not r.commercial_projection_allowed
    assert fp.metric_vertices_mm==rect(0,0,4000,3000)


def test_raked():
    c,fp=fixture()
    pitch=DocumentedCeilingPitchSpec("ceiling","doc","rev","a"*64,"1",("pitch",),slope_degrees=30)
    r=review(c,fp,Kind.RAKED,pitch=pitch)
    assert r is not None
    assert r.net_lining_area_m2==pytest.approx(12.06/math.cos(math.pi/6),abs=1e-6)
    assert "pitch" in r.evidence_ids
    assert review(c,fp,Kind.RAKED) is None


def test_bulkhead():
    c,fp=fixture()
    b=BulkheadZoneSpec("b",rect(500,500,1000,500),2700,2400,1000,("bulkhead",))
    r=review(c,fp,Kind.BULKHEAD_STEPPED,bulkheads=(b,))
    assert r is not None
    assert r.vertical_fascia_area_m2==pytest.approx(.3)
    assert r.net_lining_area_m2==pytest.approx(12.36)


def test_coffer_and_hatch():
    c,fp=fixture()
    cf=CofferRecessSpec("c",rect(500,500,1000,500),200,("coffer",))
    h=CeilingAccessHatchSpec("h",rect(2500,1000,500,500),("hatch",))
    r=review(c,fp,Kind.COFFERED,coffers=(cf,),access_hatches=(h,))
    assert r is not None
    assert r.vertical_fascia_area_m2==pytest.approx(.6)
    assert r.hatch_deduction_area_m2==pytest.approx(.25)
    assert r.net_lining_area_m2==pytest.approx(12.41)


def test_reject_nonmatching_independent_footprint():
    c,fp=fixture()
    assert review(c,replace(fp,metric_vertices_mm=rect(0,0,3900,3000))) is None


def test_reject_wrong_revision():
    c,fp=fixture()
    assert review(c,replace(fp,revision_id="foreign")) is None


def test_reject_boundary_feature():
    c,fp=fixture()
    h=CeilingAccessHatchSpec("h",rect(3500,1000,500,500),("hatch",))
    assert review(c,fp,access_hatches=(h,)) is None


def test_reject_unsupported_hole():
    c,fp=fixture()
    c=replace(c,room_polygons_mm=(("room",rect(0,0,4020,3000),(rect(500,500,500,500),)),))
    assert review(c,fp) is None
