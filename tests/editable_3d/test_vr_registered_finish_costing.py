"""Live scoped company rate-book integration; no commercial authorization."""
from dataclasses import replace

import pytest

from pb_vr_live_costing import FinishRegionRateBinding, price_registered_finish_review
from pb_vr_live_ratebook_store import activate_rate_book, load_authorized_cost_book
from test_vr_live_ratebook_store import _db
from test_vr_editor_command_preview import _fixture
from test_vr_live_costing import _book, _rate


def _inputs():
    user,ws,_,_=_fixture()
    cid=next(iter(ws.canonical_object_ids.values()))
    s=ws.scope
    root=dict(document_id=s.document_id,revision_id=s.revision_id,
              source_sha256=s.source_sha256,snapshot_id=s.snapshot_id)
    review=dict(**root,status="CANDIDATE",reason="registered_wall_finish_sections_net_reconciled",
        physical_face_id="face",physical_wall_id="wall",wall_local_frame_id="frame",
        wall_face_mapping_record_id="map",gross_record_id="gross",net_record_id="net",
        scale_record_id="scale",coordinate_status="horizontal_orientation_unresolved",
        sections=tuple({"region_id":rid,"finish_code":code,"semantic_finish":code,
            "gross_area_m2":3.0,"opening_deduction_m2":1.0,"net_area_m2":2.0,
            "source_region":{"face_id":"face","source_sha256":s.source_sha256,
              "definition_id":"def-"+code,"occurrence_ids":("occ-"+code,)}}
            for rid,code in (("paint","IPF2"),("tile","WT1"))))
    binding=FinishRegionRateBinding(cid,"face","paint","IPF2","def-IPF2",
                                   _rate(),("region-rate-proof",))
    return user,ws,cid,review,replace(_book(ws),finish_region_bindings=(binding,))


def test_persist_region_rates_and_price_with_existing_company_formula():
    user,ws,cid,review,book=_inputs()
    with _db() as db:
        activate_rate_book(db,principal=user,workspace=ws,book=book,
                           authorize_rate_manager=lambda p,w:True)
        loaded=load_authorized_cost_book(db,user,ws)
        assert loaded==book
        rows=price_registered_finish_review(review=review,canonical_object_id=cid,
                principal=user,workspace=ws,book=loaded)
    assert rows[0]["status"]=="REVIEW" and rows[0]["priceIncTax"]
    assert rows[1]["status"]=="UNPRICED"
    assert all(r["commercialPublicationAllowed"] is False for r in rows)


def test_wrong_material_or_source_rejected():
    user,ws,cid,review,book=_inputs()
    b=replace(book.finish_region_bindings[0],finish_code="wrong")
    with pytest.raises(ValueError,match="material_conflict"):
        price_registered_finish_review(review=review,canonical_object_id=cid,
               principal=user,workspace=ws,book=replace(book,finish_region_bindings=(b,)))
    with pytest.raises(ValueError,match="scope_mismatch"):
        price_registered_finish_review(review={**review,"snapshot_id":"stale"},
               canonical_object_id=cid,principal=user,workspace=ws,book=book)
