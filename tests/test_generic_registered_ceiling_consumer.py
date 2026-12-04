from dataclasses import replace
import hashlib
from types import SimpleNamespace as NS

import pytest

import pb_cross_view_room_area_authority as areas
import pb_source_cross_view_floor_correspondence_shadow as corr
from pb_cross_view_ceiling_quantity_authority import _ceiling_id
from pb_migration_contracts import EvidenceResolutionStatus as Status


@pytest.fixture(params=[("house", "2", "5", "Bedroom", "C01"),
                        ("commercial", "8", "12", "Store", "A17")])
def case(request, monkeypatch):
    doc, page, rcp, label, code = request.param
    payload = doc.encode()
    sha = hashlib.sha256(payload).hexdigest()
    room = NS(document_id=doc, revision_id="rev", source_sha256=sha,
              snapshot_id="snap", physical_room_id="physical",
              canonical_room_id="canonical", source_room_face_record_id="face",
              geometry_complete=True, viewport_id="plan", page_id=page,
              room_label=label, polygon_pdf_pts=((0,0),(10,0),(10,20),(0,20)))
    area = NS(physical_room_id="physical", source_room_face_record_id="face",
              area_evidence=NS(evidence_id="area"))
    source = NS(_store=NS(source_bytes_by_revision={"rev":payload}))
    receipt = corr.SourceCrossViewCeilingCorrespondenceRecord(
        record_id="receipt", canonical_ceiling_id=_ceiling_id(room),
        physical_room_id="physical", canonical_room_id="canonical",
        source_room_face_record_id="face", support_page_id=rcp,
        support_viewport_id="RCP-view", target_page_id=page,
        target_viewport_id="plan", support_dimension_box_pdf_pts=(30,40,40,60),
        target_box_pdf_pts=(0,0,10,20), registration_translation_pdf_pts=(-30,-40),
        finish_code=code, semantic_finish="plasterboard", ceiling_height_mm=2700,
        area_m2=12, figured_dimension_ids=("h","v"),
        status=Status.CORROBORATED, reason_codes=(), authority_blockers=(),
        commercial_projection_allowed=True, takeoff_eligible=True,
        definition_record_id="definition", occurrence_record_id="mark",
        occurrence_evidence_id="ink", document_id=doc, revision_id="rev",
        source_sha256=sha, snapshot_id="snap")
    registry = {("snap","receipt"):receipt}
    monkeypatch.setattr(corr, "_REGISTERED_CEILING_CORRESPONDENCES_BY_SNAPSHOT", registry)
    monkeypatch.setattr(areas, "get_authenticated_room_area_record",
                        lambda snap, eid: area if (snap,eid)==("snap","area") else None)
    return room, area, source, receipt, registry


def test_generic_selection_accepts_unique_receipt(case):
    room, area, source, receipt, registry = case
    assert corr.resolve_registered_ceiling_for_room(room=room, area_record=area, source=source) is receipt


@pytest.mark.parametrize("change", [
    {"commercial_projection_allowed":False}, {"takeoff_eligible":False},
    {"authority_blockers":("unproved",)}, {"revision_id":"other"},
    {"source_room_face_record_id":"other"}, {"target_box_pdf_pts":(0,0,10,21)},
    {"canonical_ceiling_id":"other"}, {"target_viewport_id":"other"},
    {"status":Status.CANDIDATE},
])
def test_rejects_ineligible_or_conflicting_receipt(case, change):
    room, area, source, receipt, registry = case
    registry[("snap","receipt")] = replace(receipt, **change)
    assert corr.resolve_registered_ceiling_for_room(room=room, area_record=area, source=source) is None


def test_competing_receipts_and_forged_area_abstain(case):
    room, area, source, receipt, registry = case
    registry[("snap","second")] = replace(receipt, record_id="second")
    assert corr.resolve_registered_ceiling_for_room(room=room, area_record=area, source=source) is None
    del registry[("snap","second")]
    assert corr.resolve_registered_ceiling_for_room(room=room, area_record=NS(**vars(area)), source=source) is None


def test_wrong_source_bytes_abstain(case):
    room, area, source, receipt, registry = case
    source._store.source_bytes_by_revision["rev"] = b"changed"
    assert corr.resolve_registered_ceiling_for_room(room=room, area_record=area, source=source) is None


def test_shared_footprint_receipt_retains_exact_owner_and_viewport(case):
    room, area, source, receipt, registry = case
    shared = replace(receipt, figured_dimension_ids=(),
                     reason_codes=("ceiling_follows_authenticated_floor_footprint",))
    registry[("snap", "receipt")] = shared
    assert corr.resolve_registered_ceiling_for_room(room=room, area_record=area, source=source) is shared
    registry[("snap", "receipt")] = replace(shared, target_viewport_id="foreign")
    assert corr.resolve_registered_ceiling_for_room(room=room, area_record=area, source=source) is None
