"""Tests for AG11 (H29), AG13/AG14 (H02/H03), and AG15 (H26)."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

import pb_live_ceiling_area_source_closed_export as ceil_area_export
import pb_live_ceiling_lining_source_closed_export as ceil_lining_export
import pb_live_floor_area_source_closed_export as floor_area_export
from pb_migration_contracts import EvidenceResolutionStatus, QuantityEvidence
from pb_quantity_takeoff_adapter import quantities_to_takeoff_output_rows
from pb_source_closed_run_export import (
    SourceClosedRunConflictError,
    seal_source_closed_run,
)
from pb_universal_cross_view_finish_correspondence import (
    CrossViewRegistrationTransform,
    SourceFinishAnnotation,
    SourceRoomFootprint,
    UniversalCrossViewCorrespondenceReceipt,
    correspond_room_to_cross_view_finishes,
)
from tests.test_customer_output_verification import SHA, authority, quantity, sealed_and_rows, trace
from tools import audit_no_job_specific_shared_rules as shared_audit
from tools import audit_owner_retention_receipts as retention_audit


# ---------------------------------------------------------------------------
# AG11 (H29): Historical floor & ceiling export safeguards
# ---------------------------------------------------------------------------


def test_plain_floor_trace_evidence_supports_derived_metric_viewport_id():
    mat_def = "source_material_definition_evidence_" + "a" * 32
    mat_occ = "source_material_occurrence_evidence_" + "b" * 32
    finish_qty = QuantityEvidence(
        quantity_id="q_fin_1",
        family="floor_finish_area",
        semantic_key="floor_finish_area:cf1:T1:TILE",
        value=10.0,
        unit="m2",
        input_entity_ids=("cf1",),
        evidence_ids=("ev_area", mat_def, mat_occ),
        authority="documented_dimension",
        status="firm",
        confidence=1.0,
        metadata={
            "canonical_floor_id": "cf1",
            "physical_floor_surface_id": "pf1",
            "source_room_face_record_id": "face1",
            "source_sha256": SHA,
            "revision_id": "rev1",
            "viewport_id": "vp_full_page",
            "page_no": "1",
        },
    )
    claim = SimpleNamespace(floor_finish_quantity_evidence=(finish_qty,))
    floor = SimpleNamespace(
        canonical_floor_id="cf1",
        physical_floor_surface_id="pf1",
        source_room_face_record_id="face1",
        source_sha256=SHA,
        revision_id="rev1",
        viewport_id=None,
        metric_viewport_id="vp_full_page",
        page_id="1",
        evidence_ids=("face1", "ev_area", mat_def, mat_occ),
    )
    plain_qty = QuantityEvidence(
        quantity_id="q_area_1",
        family="floor_area",
        semantic_key="floor_area:pf1",
        value=10.0,
        unit="m2",
        input_entity_ids=("pf1",),
        evidence_ids=("ev_area",),
        authority="documented_dimension",
        status="firm",
        confidence=1.0,
        metadata={},
    )
    filtered = floor_area_export._plain_floor_trace_evidence(claim, floor, plain_qty)
    assert filtered == ("face1", "ev_area")


def _make_claim(**overrides):
    from pb_live_physical_net_wall_integration import LivePhysicalNetWallClaim

    defaults = dict(
        status="firm",
        reason_codes=(),
        quantity_m2=None,
        source_pages=(),
        canonical_walls=(),
        canonical_wall_status="abstained",
        canonical_wall_reason_codes=(),
        canonical_wall_source_pages=(),
        unresolved_wall_candidate_ids=(),
        canonical_openings=(),
        canonical_rooms=(),
        canonical_floors=(),
        canonical_floor_status="abstained",
        canonical_floor_reason_codes=(),
        canonical_floor_source_pages=(),
        canonical_room_status="abstained",
        canonical_room_reason_codes=(),
        canonical_room_source_pages=(),
        external_wall_ids=(),
        evidence_ids=(),
        quantity_id="claim_q",
        confidence=0.0,
        publication=None,
    )
    defaults.update(overrides)
    return LivePhysicalNetWallClaim(**defaults)


def test_seal_live_ceiling_lining_run_applies_recovery_scope_view(monkeypatch):
    import pb_registered_floor_finish_scope as scope_mod

    seen = {}
    base_claim = _make_claim(floor_finish_scope_recoveries=("rec_1",))
    scoped_claim = _make_claim(floor_finish_scope_recoveries=())

    def fake_scope_view(c):
        seen["scoped_called"] = seen.get("scoped_called", 0) + 1
        assert c is base_claim
        return scoped_claim

    monkeypatch.setattr(scope_mod, "ceiling_recovery_scope_view", fake_scope_view)
    run = ceil_lining_export.seal_live_ceiling_lining_run(
        base_claim, workspace_id=1, project_id="proj_scope"
    )
    assert seen["scoped_called"] == 1
    assert run.project_id == "proj_scope"
    assert run.quantities == ()


@pytest.mark.parametrize(
    "bad_meta",
    [
        {"commercial_projection_allowed": False},
        {"shadow_only": True},
        {"quantity_handoff_only": True},
        {"inclusion_status": "EXCLUSION"},
    ],
)
def test_floor_area_export_rejects_non_commercial_or_excluded_metadata(monkeypatch, bad_meta):
    floor = SimpleNamespace(
        canonical_floor_id="cf1",
        physical_floor_surface_id="pf1",
        physical_floor_surface_identity_resolved=True,
        metric_area_m2=12.0,
        source_sha256=SHA,
        revision_id="rev1",
        viewport_id="vp1",
        page_id="1",
        document_id="doc1",
        source_room_face_record_id="face1",
        evidence_ids=("face1", "ev1"),
        geometry_complete=True,
        polygon_pdf_pts=((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)),
    )
    qty = QuantityEvidence(
        quantity_id="q_bad_meta",
        family="floor_area",
        semantic_key="floor_area:pf1",
        value=12.0,
        unit="m2",
        input_entity_ids=("pf1",),
        evidence_ids=("ev1",),
        authority="documented_dimension",
        status="firm",
        confidence=1.0,
        metadata={
            "physical_floor_surface_id": "pf1",
            "canonical_floor_id": "cf1",
            "source_sha256": SHA,
            "revision_id": "rev1",
            "viewport_id": "vp1",
            **bad_meta,
        },
    )
    claim = _make_claim(canonical_floors=(floor,))
    monkeypatch.setattr(floor_area_export, "publish_live_floor_area_quantities", lambda _c: (qty,))
    with pytest.raises(SourceClosedRunConflictError, match="non-commercial or excluded"):
        floor_area_export.build_live_floor_area_source_traces(
            claim, workspace_id=1, project_id="proj1"
        )


def test_ceiling_area_export_rejects_bool_value_and_bad_sha(monkeypatch):
    from pb_live_ceiling_lining_integration import LiveCeilingLiningResult

    ceiling = SimpleNamespace(
        canonical_ceiling_id="cc1",
        area_m2=10.0,
        source_sha256="not-a-sha",
        revision_id="rev1",
        viewport_id="vp1",
        source_page=1,
        document_id="doc1",
        evidence_ids=("ev1",),
        polygon_pdf_pts=((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)),
        room_entity_id="room1",
        room_area_quantity_id="qa1",
        ceiling_quantity_id="q_c1",
    )
    qty = QuantityEvidence(
        quantity_id="q_c1",
        family="ceiling_lining",
        semantic_key="ceiling_lining:cc1",
        value=10.0,
        unit="m2",
        input_entity_ids=("cc1",),
        evidence_ids=("ev1",),
        authority="documented_dimension",
        status="firm",
        confidence=1.0,
        metadata={
            "canonical_ceiling_id": "cc1",
            "source_sha256": "not-a-sha",
            "revision_id": "rev1",
            "viewport_id": "vp1",
            "page_no": "1",
        },
    )
    res = LiveCeilingLiningResult(
        status="firm",
        reason_codes=(),
        claims=(),
        canonical_ceilings=(ceiling,),
        quantity_evidence=(qty,),
    )
    monkeypatch.setattr(ceil_area_export, "publish_live_ceiling_area_quantities", lambda _r: (qty,))
    with pytest.raises(SourceClosedRunConflictError, match="source SHA mismatch"):
        ceil_area_export.build_live_ceiling_area_source_traces(
            res, workspace_id=1, project_id="proj1"
        )

    # Also verify bool value is rejected
    object.__setattr__(qty, "value", True)
    with pytest.raises(SourceClosedRunConflictError, match="not typed metric"):
        ceil_area_export.build_live_ceiling_area_source_traces(
            res, workspace_id=1, project_id="proj1"
        )


# ---------------------------------------------------------------------------
# AG13 + AG14 (H02 / H03): Protected quantity retention & competing-entity detection
# ---------------------------------------------------------------------------


def test_retention_audit_detects_competing_additive_entity_and_reports_by_family():
    baseline_run, baseline_rows = sealed_and_rows()

    # Pure additive non-competing row passes retention
    q1 = quantity("qty-1", "floor-1", value=12.5)
    q2 = quantity("qty-2", "floor-2", value=13.0)
    q3_ok = quantity("qty-3", "floor-3", value=8.0)
    traces_ok = {q.quantity_id: trace(q) for q in (q1, q2, q3_ok)}
    cand_ok = seal_source_closed_run((q1, q2, q3_ok), project_id="project-7", traces_by_quantity_id=traces_ok)
    rows_ok = quantities_to_takeoff_output_rows(
        (q1, q2, q3_ok),
        traces_by_quantity_id=traces_ok,
        authorities_by_quantity_id={q.quantity_id: authority() for q in (q1, q2, q3_ok)},
    )
    rep_ok = retention_audit.compare_verified_customer_retention(
        baseline_run, baseline_rows, cand_ok, rows_ok
    )
    assert rep_ok["exact_protected_rows_retained"] is True
    assert rep_ok["competing_entity_ids"] == []
    assert rep_ok["new_ids"] == ["qty-3"]
    assert rep_ok["protected_by_family"] == {
        "floor_area": {"expected": 2, "retained": 2, "missing": 0, "changed": 0}
    }

    # Competing additive row claiming a protected ceiling_lining entity under a
    # different semantic_key can slip past run sealing, and MUST be caught by
    # compare_verified_customer_retention via competing_entity_ids.
    qc_base = replace(
        quantity("qty-c1", "ceil-1", value=14.0),
        family="ceiling_lining",
        semantic_key="ceiling_lining:ceil-1",
    )
    qc_shadow = replace(
        quantity("qty-c-shadow", "ceil-1", value=14.0),
        family="ceiling_lining",
        semantic_key="ceiling_lining:ceil-1:alt",
    )
    base_tr = {qc_base.quantity_id: trace(qc_base)}
    base_c_run = seal_source_closed_run((qc_base,), project_id="project-7", traces_by_quantity_id=base_tr)
    base_c_rows = quantities_to_takeoff_output_rows(
        (qc_base,),
        traces_by_quantity_id=base_tr,
        authorities_by_quantity_id={qc_base.quantity_id: authority()},
    )
    cand_tr = {q.quantity_id: trace(q) for q in (qc_base, qc_shadow)}
    cand_bad = seal_source_closed_run(
        (qc_base, qc_shadow), project_id="project-7", traces_by_quantity_id=cand_tr
    )
    rows_bad = quantities_to_takeoff_output_rows(
        (qc_base, qc_shadow),
        traces_by_quantity_id=cand_tr,
        authorities_by_quantity_id={q.quantity_id: authority() for q in (qc_base, qc_shadow)},
    )
    rep_bad = retention_audit.compare_verified_customer_retention(
        base_c_run, base_c_rows, cand_bad, rows_bad
    )
    assert rep_bad["competing_entity_ids"] == ["qty-c-shadow"]
    assert rep_bad["exact_protected_rows_retained"] is False
    assert rep_bad["protected_by_family"] == {
        "ceiling_lining": {"expected": 1, "retained": 1, "missing": 0, "changed": 0}
    }


# ---------------------------------------------------------------------------
# AG15 (H26): Universal cross-view finish correspondence (zero job-specific rules)
# ---------------------------------------------------------------------------


def test_universal_cross_view_correspondence_l_shape_rotated_and_partitioned():
    # L-shaped room in target plan coordinates
    l_room = SourceRoomFootprint(
        room_id="room_L1",
        sheet_id="PLAN_A",
        page_no=1,
        source_sha256=SHA,
        revision_id="rev-1",
        polygon_pdf_pts=((0, 0), (100, 0), (100, 50), (50, 50), (50, 100), (0, 100)),
    )
    # 90-degree rotation + 2x scale + offset (1000, 500): (x, y) -> (-2y + 1000, 2x + 500)
    xform = CrossViewRegistrationTransform(
        target_sheet_id="PLAN_A",
        support_sheet_id="RCP_B",
        source_sha256=SHA,
        revision_id="rev-1",
        scale_k=2.0,
        dx=1000.0,
        dy=500.0,
        rotation_deg=90.0,
        residual_pt=0.5,
    )
    # Two adjacent ceiling regions covering the mapped L-shape:
    # Leg 1: x in [0,100], y in [0,50] -> support x in [900,1000], y in [500,700] (area = 20000)
    # Leg 2: x in [0,50], y in [50,100] -> support x in [800,900], y in [500,600] (area = 10000)
    ann1 = SourceFinishAnnotation(
        annotation_id="ann_leg1",
        sheet_id="RCP_B",
        page_no=2,
        surface_family="ceiling_lining",
        source_sha256=SHA,
        revision_id="rev-1",
        finish_code="C1",
        material_description="Flush Set Plasterboard",
        ceiling_height_mm=2700.0,
        polygon_pdf_pts=((900, 500), (1000, 500), (1000, 700), (900, 700)),
    )
    ann2 = SourceFinishAnnotation(
        annotation_id="ann_leg2",
        sheet_id="RCP_B",
        page_no=2,
        surface_family="ceiling_lining",
        source_sha256=SHA,
        revision_id="rev-1",
        finish_code="C2",
        material_description="Acoustic Grid Tile",
        ceiling_height_mm=2400.0,
        polygon_pdf_pts=((800, 500), (900, 500), (900, 600), (800, 600)),
    )
    rec = correspond_room_to_cross_view_finishes(
        room=l_room, transform=xform, annotations=(ann1, ann2), surface_family="ceiling_lining"
    )
    assert rec.status == EvidenceResolutionStatus.CANDIDATE
    assert rec.reason_code == "universal_cross_view_partitioned_finishes_corroborated"
    assert rec.commercial_projection_allowed is False
    assert rec.takeoff_eligible is False
    assert len(rec.partitions) == 2
    assert sum(p.coverage_share for p in rec.partitions) == pytest.approx(1.0, abs=1e-4)
    by_code = {p.finish_code: p for p in rec.partitions}
    assert by_code["C1"].coverage_share == pytest.approx(2.0 / 3.0, abs=1e-4)
    assert by_code["C2"].coverage_share == pytest.approx(1.0 / 3.0, abs=1e-4)


def test_universal_cross_view_abstains_on_void_conflict_lineage_and_seal_forgery():
    room = SourceRoomFootprint(
        room_id="room_1",
        sheet_id="PLAN_1",
        page_no=1,
        source_sha256=SHA,
        revision_id="rev-1",
        polygon_pdf_pts=((0, 0), (100, 0), (100, 100), (0, 100)),
    )
    xform = CrossViewRegistrationTransform(
        target_sheet_id="PLAN_1",
        support_sheet_id="FINISH_2",
        source_sha256=SHA,
        revision_id="rev-1",
        scale_k=1.0,
        dx=0.0,
        dy=0.0,
    )
    # 1. Void inside region abstains
    with_void = SourceFinishAnnotation(
        annotation_id="a_void",
        sheet_id="FINISH_2",
        page_no=2,
        surface_family="floor_finish",
        source_sha256=SHA,
        revision_id="rev-1",
        finish_code="FT1",
        material_description="Ceramic Tile",
        polygon_pdf_pts=((0, 0), (100, 0), (100, 100), (0, 100)),
        hole_rings_pdf_pts=(((40, 40), (60, 40), (60, 60), (40, 60)),),
    )
    r_void = correspond_room_to_cross_view_finishes(
        room=room, transform=xform, annotations=(with_void,), surface_family="floor_finish"
    )
    assert r_void.status == EvidenceResolutionStatus.ABSTAINED
    assert r_void.reason_code == "documented_void_within_room_footprint"

    # 2. Competing point marks without division abstain
    pt1 = SourceFinishAnnotation(
        annotation_id="p1",
        sheet_id="FINISH_2",
        page_no=2,
        surface_family="floor_finish",
        source_sha256=SHA,
        revision_id="rev-1",
        finish_code="FT1",
        material_description="Ceramic Tile",
        centroid_pdf_pt=(25.0, 25.0),
    )
    pt2 = SourceFinishAnnotation(
        annotation_id="p2",
        sheet_id="FINISH_2",
        page_no=2,
        surface_family="floor_finish",
        source_sha256=SHA,
        revision_id="rev-1",
        finish_code="FT2",
        material_description="Sheet Vinyl",
        centroid_pdf_pt=(75.0, 75.0),
    )
    r_conf = correspond_room_to_cross_view_finishes(
        room=room, transform=xform, annotations=(pt1, pt2), surface_family="floor_finish"
    )
    assert r_conf.status == EvidenceResolutionStatus.ABSTAINED
    assert r_conf.reason_code == "multiple_competing_finish_marks_without_division"

    # 3. Cross-revision annotation fails closed
    stale_pt = replace(pt1, revision_id="rev-OLD")
    r_stale = correspond_room_to_cross_view_finishes(
        room=room, transform=xform, annotations=(stale_pt,), surface_family="floor_finish"
    )
    assert r_stale.status == EvidenceResolutionStatus.ABSTAINED
    assert r_stale.reason_code == "annotation_lineage_mismatch"

    # 4. Producer seal protection
    with pytest.raises(TypeError, match="producer-owned"):
        UniversalCrossViewCorrespondenceReceipt(
            receipt_id="forged",
            room_id="r",
            surface_family="floor_finish",
            source_sha256=SHA,
            revision_id="rev-1",
            target_sheet_id="A",
            support_sheet_id="B",
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_code="forged",
        )


def test_universal_cross_view_module_has_zero_job_specific_rules():
    path = Path("pb_universal_cross_view_finish_correspondence.py")
    findings = shared_audit.audit_shared_source(path.read_text(encoding="utf-8"), filename=str(path))
    assert findings == ()
