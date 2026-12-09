"""Tests for AG19 (universal nonrectangular subdivision & open-plan grouping) and AG20 (Maryborough protected-7 audit)."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from pb_maryborough_protected_seven_audit import (
    PROTECTED_SEVEN_SLOTS,
    MaryboroughProtectedSevenAuditReceipt,
    audit_maryborough_protected_seven_results,
)
from pb_migration_contracts import EvidenceResolutionStatus, QuantityEvidence
from pb_quantity_takeoff_adapter import (
    CommercialMeasurementAuthority,
    CommercialTakeoffSourceTrace,
    quantity_evidence_to_takeoff_output_row,
)
from pb_source_closed_run_export import seal_source_closed_run
from pb_universal_finish_section_subdivision import (
    FinishSectionSubdivisionReceipt,
    GroupedRoomFinishResolution,
    RoomSectionFinishLabel,
    SectionDividerStroke,
    group_labelled_sections_by_finish,
    subdivide_authenticated_room_polygon,
)
from tools import audit_no_job_specific_shared_rules as shared_audit

SHA = "a" * 64


# ---------------------------------------------------------------------------
# AG19 + AG16/17/18: Universal nonrectangular subdivision & label grouping
# ---------------------------------------------------------------------------


def test_l_shaped_room_with_hole_subdivided_along_authenticated_divider():
    # L-shape: 100x50 bottom + 50x50 top-left = 7500 pt² gross
    l_ring = ((0, 0), (100, 0), (100, 50), (50, 50), (50, 100), (0, 100))
    # Interior exclusion hole (10x10 = 100 pt²) inside bottom-right arm -> net = 7400 pt²
    hole = ((70, 20), (80, 20), (80, 30), (70, 30))
    # Authenticated finish transition divider at x=50 from y=0 to y=50
    divider = SectionDividerStroke(receipt_id="div_strip_01", points_pdf_pts=((50, 0), (50, 50)))

    rec = subdivide_authenticated_room_polygon(
        parent_room_id="room_L",
        source_sha256=SHA,
        revision_id="rev-1",
        parent_ring_pdf_pts=l_ring,
        interior_holes_pdf_pts=(hole,),
        divider_strokes=(divider,),
        parent_net_area_m2=74.0,
    )
    assert rec.status == EvidenceResolutionStatus.CANDIDATE
    assert rec.reason_code == "authenticated_nonrectangular_subdivision_resolved"
    assert rec.commercial_projection_allowed is False
    assert rec.takeoff_eligible is False
    assert rec.excluded_hole_count == 1
    assert rec.excluded_hole_area_pdf_pt2 == pytest.approx(100.0)
    assert len(rec.sections) == 2
    # Left leg (50x100 = 5000 pt² -> 50.0 m²), Right arm (50x50 - 100 = 2400 pt² -> 24.0 m²)
    areas = sorted(s.area_m2 for s in rec.sections)
    assert areas == pytest.approx([24.0, 50.0], abs=1e-4)
    assert sum(s.area_share for s in rec.sections) == pytest.approx(1.0, abs=1e-4)
    assert all(s.shared_divider_receipt_ids == ("div_strip_01",) for s in rec.sections)
    # Right arm preserves the interior hole
    hole_counts = sorted(len(s.hole_rings_pdf_pts) for s in rec.sections)
    assert hole_counts == [0, 1]


def test_open_plan_three_labelled_sections_in_one_room_aggregate_once_without_invented_walls():
    # Three labelled zones inside ONE undivided physical room sharing one finish
    u_ring = ((0, 0), (120, 0), (120, 80), (90, 80), (90, 30), (30, 30), (30, 80), (0, 80))
    rec = subdivide_authenticated_room_polygon(
        parent_room_id="room_main_u",
        source_sha256=SHA,
        revision_id="rev-1",
        parent_ring_pdf_pts=u_ring,
        divider_strokes=(),
        parent_net_area_m2=42.5,
    )
    assert rec.status == EvidenceResolutionStatus.CANDIDATE
    assert rec.reason_code == "whole_parent_room_without_dividers"
    assert len(rec.sections) == 1

    labels = (
        RoomSectionFinishLabel("l1", "ZONE A", (15, 60), "FT3", "Epoxy Floor"),
        RoomSectionFinishLabel("l2", "ZONE B", (60, 15), "FT3", "Epoxy Floor"),
        RoomSectionFinishLabel("l3", "ZONE C", (105, 60), "FT3", "Epoxy Floor"),
    )
    grouped = group_labelled_sections_by_finish(rec, labels=labels)
    assert grouped.status == EvidenceResolutionStatus.CANDIDATE
    assert grouped.reason_code == "grouped_room_finish_complete"
    assert len(grouped.groups) == 1
    assert grouped.groups[0].area_m2 == pytest.approx(42.5)
    assert grouped.groups[0].section_labels == ("ZONE A", "ZONE B", "ZONE C")
    assert grouped.groups[0].label_ids == ("l1", "l2", "l3")


def test_dangling_divider_and_competing_finishes_in_undivided_room_fail_closed():
    square = ((0, 0), (100, 0), (100, 100), (0, 100))
    dangling = SectionDividerStroke(receipt_id="div_open", points_pdf_pts=((50, 0), (50, 60)))
    bad_div = subdivide_authenticated_room_polygon(
        parent_room_id="room_sq",
        source_sha256=SHA,
        revision_id="rev-1",
        parent_ring_pdf_pts=square,
        divider_strokes=(dangling,),
        parent_net_area_m2=20.0,
    )
    assert bad_div.status == EvidenceResolutionStatus.ABSTAINED
    assert bad_div.reason_code == "dangling_or_unclosed_divider_stroke"

    whole = subdivide_authenticated_room_polygon(
        parent_room_id="room_sq",
        source_sha256=SHA,
        revision_id="rev-1",
        parent_ring_pdf_pts=square,
        parent_net_area_m2=20.0,
    )
    conflict = group_labelled_sections_by_finish(
        whole,
        labels=(
            RoomSectionFinishLabel("l1", "WEST", (25, 50), "FT1", "Tile"),
            RoomSectionFinishLabel("l2", "EAST", (75, 50), "FT2", "Vinyl"),
        ),
    )
    assert conflict.status == EvidenceResolutionStatus.ABSTAINED
    assert conflict.reason_code == "competing_finish_codes_in_undivided_section"

    with pytest.raises(TypeError, match="producer-owned"):
        FinishSectionSubdivisionReceipt(
            receipt_id="forged",
            parent_room_id="r",
            source_sha256=SHA,
            revision_id="rev-1",
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_code="forged",
            parent_net_area_pdf_pt2=1.0,
            parent_net_area_m2=1.0,
            excluded_hole_count=0,
            excluded_hole_area_pdf_pt2=0.0,
        )
    with pytest.raises(TypeError, match="producer-owned"):
        GroupedRoomFinishResolution(
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_code="forged",
            parent_room_id="r",
        )


def test_subdivision_module_has_zero_job_specific_rules():
    path = Path("pb_universal_finish_section_subdivision.py")
    assert shared_audit.audit_shared_source(path.read_text(encoding="utf-8"), filename=str(path)) == ()


# ---------------------------------------------------------------------------
# AG20: Maryborough protected-seven reconciliation auditor
# ---------------------------------------------------------------------------


def _sealed_slot(qid: str, entity_id: str, family: str, value: float):
    dims = (f"dim_w_{qid}", f"dim_d_{qid}")
    meta = {
        "source_sha256": SHA,
        "revision_id": "rev-mb",
        "snapshot_id": "snap-mb",
        "page_id": "1",
        "viewport_id": "vp-mb",
        "figured_dimension_ids": dims,
    }
    if family == "floor_finish_area":
        sem_key = f"floor_finish_area:{entity_id}:TILES:TILED"
        meta.update(
            canonical_floor_id=entity_id,
            finish_code="TILES",
            semantic_finish="TILED",
            finish_system="Tiles",
            element="Floor finish area",
        )
    else:
        sem_key = f"{family}:{entity_id}"
    qty = QuantityEvidence(
        quantity_id=qid,
        family=family,
        semantic_key=sem_key,
        value=value,
        unit="m2",
        input_entity_ids=(entity_id,),
        evidence_ids=(f"ev_{qid}",),
        authority="documented_dimension",
        status="firm",
        confidence=1.0,
        metadata=meta,
    )
    tr = CommercialTakeoffSourceTrace(
        workspace_id=1,
        project_id="au_qld_maryborough",
        document_id="doc_mb",
        revision_id="rev-mb",
        current_revision_id="rev-mb",
        source_sha256=SHA,
        source_page="1",
        viewport_id="vp-mb",
        canonical_entity_ids=(entity_id,),
        evidence_ids=(f"ev_{qid}",),
        metadata={"snapshot_id": "snap-mb"},
    )
    auth = CommercialMeasurementAuthority(method="figured_dimension", figured_dimension_ids=dims)
    sealed = seal_source_closed_run([qty], project_id="au_qld_maryborough", traces_by_quantity_id={qid: tr})
    row = quantity_evidence_to_takeoff_output_row(qty, trace=tr, authority=auth)
    assert row is not None
    return SimpleNamespace(
        status="FIRM_SOURCE_CUSTOMER_TO_REVIEW",
        reason_codes=("ok",),
        sealed_run=sealed,
        customer_rows=(row,),
    )


def test_maryborough_protected_seven_audit_full_partial_and_conflict():
    families = {
        "office_floor_area": "floor_area",
        "office_floor_finish_ft3": "floor_finish_area",
        "office_ceiling_grid": "ceiling_lining",
        "pwd_floor_area": "floor_area",
        "pwd_floor_finish_ft2": "floor_finish_area",
        "food_prep_floor_finish_ft3": "floor_finish_area",
        "food_prep_ceiling_fpb": "ceiling_lining",
    }
    full_map = {
        slot: _sealed_slot(f"q_{slot}", f"ent_{slot}", families[slot], 10.0 + idx)
        for idx, slot in enumerate(PROTECTED_SEVEN_SLOTS)
    }
    ok = audit_maryborough_protected_seven_results(full_map)
    assert ok.status == "ALL_SEVEN_VERIFIED"
    assert ok.verified_slot_count == 7
    assert ok.total_verified_rows == 7
    assert ok.duplicate_quantity_ids == ()
    assert ok.competing_family_entities == ()

    # One abstained slot -> PARTIAL_OR_BLOCKED with exact abstain reason
    partial_map = dict(full_map)
    partial_map["food_prep_floor_finish_ft3"] = SimpleNamespace(
        status="ABSTAIN",
        reason_codes=("source_owned_physical_quantity_authority_unavailable",),
        sealed_run=None,
        customer_rows=(),
    )
    part = audit_maryborough_protected_seven_results(partial_map)
    assert part.status == "PARTIAL_OR_BLOCKED"
    assert part.verified_slot_count == 6

    # Duplicate quantity_id across slots -> CONFLICT
    dup_map = dict(full_map)
    dup_map["pwd_floor_finish_ft2"] = full_map["office_floor_finish_ft3"]
    conf = audit_maryborough_protected_seven_results(dup_map)
    assert conf.status == "CONFLICT"
    assert "q_office_floor_finish_ft3" in conf.duplicate_quantity_ids

    with pytest.raises(TypeError, match="producer-owned"):
        MaryboroughProtectedSevenAuditReceipt(
            receipt_id="forged",
            status="ALL_SEVEN_VERIFIED",
            verified_slot_count=7,
            expected_slot_count=7,
            total_verified_rows=7,
            slots=(),
        )
