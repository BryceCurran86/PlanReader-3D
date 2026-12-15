"""Tests for AG27, AG28, AG29, AG34, and AG35 (Acacia admission gate & multi-project acceptance harness)."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from pb_acacia_cross_sheet_scale_and_finish_gate import (
    AcaciaCrossSheetScaleWitness,
    AcaciaProductionAdmissionReceipt,
    MM_PER_PT_FULL_SCALE,
    evaluate_acacia_production_admission,
)
from pb_migration_contracts import QuantityEvidence
from pb_quantity_takeoff_adapter import (
    CommercialMeasurementAuthority,
    CommercialTakeoffSourceTrace,
    quantity_evidence_to_takeoff_output_row,
)
from pb_source_closed_run_export import seal_source_closed_run
from tools.audit_ag34_ag35_floor_ceiling_acceptance import (
    audit_project_sealed_acceptance,
    build_ag35_acceptance_report,
)
from tools.pb_gpt1_acacia_source_packet import (
    ACACIA_ORIGINAL_SHA256,
    AcaciaOriginalPackage,
    inspect_acacia_original_file,
)

SHA = "d" * 64


# --- AG28: Acacia cross-sheet scale calibration & regional finish gate ---


def _acacia_pkg(region: str = "Brisbane") -> AcaciaOriginalPackage:
    return AcaciaOriginalPackage(
        status="ORIGINAL_ROLES_AUTHENTICATED_REVIEW_ONLY",
        reason="verified",
        source_sha256=ACACIA_ORIGINAL_SHA256[region],
        region=region,
        source_pages=10,
        original_byte_roles_verified=True,
    )


def test_acacia_title_block_only_remains_review_only_until_both_gates_pass():
    pkg = _acacia_pkg("Brisbane")
    spec_bytes = b"Acacia House Brisbane Design Options\nLiving Floor: Hybrid Timber\nCeiling: Plasterboard"

    # Title-block-only (no figured scale witnesses) stays REVIEW_ONLY_BLOCKED
    tb_only = evaluate_acacia_production_admission(pkg, scale_witnesses=(), companion_spec_bytes=spec_bytes)
    assert tb_only.status == "REVIEW_ONLY_BLOCKED"
    assert tb_only.commercial_quantities_authorized is False
    assert tb_only.frozen120_score_authorized is False
    assert "title_block_only_scale_uncalibrated" in tb_only.reason_codes

    # Both calibrated X/Y figured scale witnesses AND matching regional spec -> ADMITTED
    rate = MM_PER_PT_FULL_SCALE * 100.0
    wx = AcaciaCrossSheetScaleWitness("wx1", "Floor Plan", "x", drawn_span_pt=200.0, figured_span_mm=200.0 * rate)
    wy = AcaciaCrossSheetScaleWitness("wy1", "Setout Plan", "y", drawn_span_pt=150.0, figured_span_mm=150.0 * rate)
    ok = evaluate_acacia_production_admission(pkg, scale_witnesses=(wx, wy), companion_spec_bytes=spec_bytes)
    assert ok.status == "PRODUCTION_FLOOR_CEILING_ADMITTED"
    assert ok.scale_calibrated is True
    assert ok.regional_finish_spec_bound is True
    assert ok.commercial_quantities_authorized is True
    assert ok.frozen120_score_authorized is False

    # Cross-region spec (Sydney spec with Brisbane drawings) stays REVIEW_ONLY_BLOCKED
    syd_spec = b"Acacia House Sydney Design Options\nLiving Floor: Porcelain Tile"
    cross = evaluate_acacia_production_admission(pkg, scale_witnesses=(wx, wy), companion_spec_bytes=syd_spec)
    assert cross.status == "REVIEW_ONLY_BLOCKED"
    assert cross.commercial_quantities_authorized is False

    with pytest.raises(TypeError, match="producer-owned"):
        AcaciaProductionAdmissionReceipt(
            receipt_id="forged",
            status="PRODUCTION_FLOOR_CEILING_ADMITTED",
            reason_codes=(),
            region="Brisbane",
            drawing_source_sha256=ACACIA_ORIGINAL_SHA256["Brisbane"],
        )


def test_acacia_private_originals_remain_review_only_without_scale_witnesses():
    base = os.environ.get("PLANREADER_ACACIA_ORIGINAL_DIR")
    if not base or not Path(base).is_dir():
        pytest.skip("PLANREADER_ACACIA_ORIGINAL_DIR not set")
    for region, fname in (
        ("Sydney", "01_acacia_sydney.pdf"),
        ("Melbourne", "02_acacia_melbourne.pdf"),
        ("Brisbane", "03_acacia_brisbane.pdf"),
    ):
        pdf = Path(base) / fname
        if not pdf.is_file():
            continue
        pkg = inspect_acacia_original_file(pdf, expected_region=region)
        res = evaluate_acacia_production_admission(pkg)
        assert res.status == "REVIEW_ONLY_BLOCKED"
        assert res.commercial_quantities_authorized is False


# --- AG27 / AG29 / AG34 / AG35: Multi-project protected-65 & separate Acacia acceptance harness ---


def _make_project_run(project_id: str, count: int, *, add_competing: bool = False, value_offset: float = 0):
    quantities = []
    traces = {}
    rows = []
    for i in range(count):
        qid = f"{project_id}_q_{i}"
        ent = f"{project_id}_ent_{i}"
        dims = (f"dw_{i}", f"dd_{i}")
        qty = QuantityEvidence(
            quantity_id=qid,
            family="ceiling_lining",
            semantic_key=f"ceiling_lining:{ent}",
            value=10.0 + i + value_offset,
            unit="m2",
            input_entity_ids=(ent,),
            evidence_ids=(f"ev_{i}",),
            authority="documented_dimension",
            status="firm",
            confidence=1.0,
            metadata={
                "source_sha256": SHA,
                "revision_id": "rev-1",
                "snapshot_id": "snap-1",
                "page_id": "1",
                "viewport_id": "vp-1",
                "figured_dimension_ids": dims,
            },
        )
        tr = CommercialTakeoffSourceTrace(
            workspace_id=1,
            project_id=project_id,
            document_id=f"doc_{project_id}",
            revision_id="rev-1",
            current_revision_id="rev-1",
            source_sha256=SHA,
            source_page="1",
            viewport_id="vp-1",
            canonical_entity_ids=(ent,),
            evidence_ids=(f"ev_{i}",),
            metadata={"snapshot_id": "snap-1"},
        )
        auth = CommercialMeasurementAuthority(method="figured_dimension", figured_dimension_ids=dims)
        row = quantity_evidence_to_takeoff_output_row(qty, trace=tr, authority=auth)
        assert row is not None
        quantities.append(qty)
        traces[qid] = tr
        rows.append(row)

    prot_ids = [q.quantity_id for q in quantities]
    if add_competing and quantities:
        dup_ent = f"{project_id}_ent_0"
        qid = f"{project_id}_q_competing"
        dims = ("dw_c", "dd_c")
        qty = QuantityEvidence(
            quantity_id=qid,
            family="ceiling_lining",
            semantic_key=f"ceiling_lining:{dup_ent}:shadow",
            value=10.0,
            unit="m2",
            input_entity_ids=(dup_ent,),
            evidence_ids=("ev_c",),
            authority="documented_dimension",
            status="firm",
            confidence=1.0,
            metadata={
                "source_sha256": SHA,
                "revision_id": "rev-1",
                "snapshot_id": "snap-1",
                "page_id": "1",
                "viewport_id": "vp-1",
                "figured_dimension_ids": dims,
            },
        )
        tr = CommercialTakeoffSourceTrace(
            workspace_id=1,
            project_id=project_id,
            document_id=f"doc_{project_id}",
            revision_id="rev-1",
            current_revision_id="rev-1",
            source_sha256=SHA,
            source_page="1",
            viewport_id="vp-1",
            canonical_entity_ids=(dup_ent,),
            evidence_ids=("ev_c",),
            metadata={"snapshot_id": "snap-1"},
        )
        auth = CommercialMeasurementAuthority(method="figured_dimension", figured_dimension_ids=dims)
        row = quantity_evidence_to_takeoff_output_row(qty, trace=tr, authority=auth)
        assert row is not None
        quantities.append(qty)
        traces[qid] = tr
        rows.append(row)

    sealed = seal_source_closed_run(quantities, project_id=project_id, traces_by_quantity_id=traces)
    return sealed, rows, prot_ids


def test_ag34_ag35_acceptance_harness_tracks_four_projects_and_acacia_separately():
    s_lot, r_lot, p_lot = _make_project_run("au_qld_lot16", 9)
    s_3l, r_3l, p_3l = _make_project_run("au_qld_3laurel", 52)
    s_mb, r_mb, p_mb = _make_project_run("au_qld_maryborough", 3)
    s_q, r_q, p_q = _make_project_run("au_qld_q5446_armstrong32_harlequin", 1)

    snaps = (
        audit_project_sealed_acceptance(
            project_id="au_qld_lot16", expected_protected_rows=9, sealed_run=s_lot, customer_rows=r_lot, protected_quantity_ids=p_lot,
            baseline_run=s_lot, baseline_customer_rows=r_lot
        ),
        audit_project_sealed_acceptance(
            project_id="au_qld_3laurel", expected_protected_rows=52, sealed_run=s_3l, customer_rows=r_3l, protected_quantity_ids=p_3l,
            baseline_run=s_3l, baseline_customer_rows=r_3l
        ),
        audit_project_sealed_acceptance(
            project_id="au_qld_maryborough",
            expected_protected_rows=3,
            sealed_run=s_mb,
            customer_rows=r_mb,
            protected_quantity_ids=p_mb,
            baseline_run=s_mb, baseline_customer_rows=r_mb,
        ),
        audit_project_sealed_acceptance(
            project_id="au_qld_q5446_armstrong32_harlequin",
            expected_protected_rows=1,
            sealed_run=s_q,
            customer_rows=r_q,
            protected_quantity_ids=p_q,
            baseline_run=s_q, baseline_customer_rows=r_q,
        ),
    )
    acacia_rec = evaluate_acacia_production_admission(_acacia_pkg("Brisbane")).to_dict()
    report = build_ag35_acceptance_report(four_project_snapshots=snaps, acacia_receipts=(acacia_rec,))
    assert report["four_project_summary"]["expected_protected_rows"] == 65
    assert report["four_project_summary"]["verified_protected_rows"] == 65
    assert report["four_project_summary"]["all_protected_rows_retained"] is True
    assert report["acacia_separate_summary"]["regions_evaluated"] == 1
    assert report["live_app_verified"] is False
    assert report["frozen120_score_granted"] is False

    # Competing additive entity is flagged as CONFLICT
    s_bad, r_bad, p_bad = _make_project_run("au_qld_q5446_armstrong32_harlequin", 1, add_competing=True)
    snap_bad = audit_project_sealed_acceptance(
        project_id="au_qld_q5446_armstrong32_harlequin",
        expected_protected_rows=1,
        sealed_run=s_bad,
        customer_rows=r_bad,
        protected_quantity_ids=p_bad,
        baseline_run=s_q, baseline_customer_rows=r_q,
    )
    assert snap_bad.status == "CONFLICT"
    assert snap_bad.competing_additive_ids == ("au_qld_q5446_armstrong32_harlequin_q_competing",)


def test_candidate_bijection_without_historical_bodies_never_claims_retention():
    project = "au_qld_lot16"
    run, rows, ids = _make_project_run(project, 9)
    snap = audit_project_sealed_acceptance(
        project_id=project, expected_protected_rows=9,
        sealed_run=run, customer_rows=rows, protected_quantity_ids=ids,
    )
    assert snap.bijection_verified
    assert snap.candidate_verified_rows == 9
    assert not snap.exact_historical_bodies_compared
    assert snap.verified_protected_rows == 0
    assert snap.status == "PARTIAL_OR_BLOCKED"


def test_valid_new_seals_with_same_ids_and_new_values_do_not_count_as_retained():
    project = "au_qld_lot16"
    old, old_rows, ids = _make_project_run(project, 2)
    new, new_rows, new_ids = _make_project_run(project, 2, value_offset=0.5)
    assert new_ids == ids
    snap = audit_project_sealed_acceptance(
        project_id=project, expected_protected_rows=2,
        sealed_run=new, customer_rows=new_rows, protected_quantity_ids=ids,
        baseline_run=old, baseline_customer_rows=old_rows,
    )
    assert snap.bijection_verified and snap.exact_historical_bodies_compared
    assert snap.verified_protected_rows == 0
    assert snap.changed_protected_ids == tuple(sorted(ids))
    assert snap.status == "CONFLICT"


def test_missing_rows_are_not_replaced_by_new_quantity_ids():
    project = "au_qld_lot16"
    old, old_rows, ids = _make_project_run(project, 2)
    new, new_rows, _ = _make_project_run(project, 1)
    snap = audit_project_sealed_acceptance(
        project_id=project, expected_protected_rows=2,
        sealed_run=new, customer_rows=new_rows, protected_quantity_ids=ids,
        baseline_run=old, baseline_customer_rows=old_rows,
    )
    assert snap.verified_protected_rows == 1
    assert snap.missing_protected_ids == (ids[1],)
    assert snap.status == "PARTIAL_OR_BLOCKED"


@pytest.mark.parametrize("wrong_scope", ["foreign_candidate", "foreign_baseline", "duplicate_ids"])
def test_historical_comparison_rejects_foreign_scope_or_invalid_roster(wrong_scope):
    project = "au_qld_lot16"
    baseline, old_rows, ids = _make_project_run(project, 2)
    candidate, rows, _ = _make_project_run(project, 2)
    if wrong_scope == "foreign_candidate":
        candidate, rows, _ = _make_project_run("au_qld_maryborough", 2)
    elif wrong_scope == "foreign_baseline":
        baseline, old_rows, _ = _make_project_run("au_qld_maryborough", 2)
    else:
        ids = [ids[0], ids[0]]
    snap = audit_project_sealed_acceptance(
        project_id=project, expected_protected_rows=2,
        sealed_run=candidate, customer_rows=rows, protected_quantity_ids=ids,
        baseline_run=baseline, baseline_customer_rows=old_rows,
    )
    assert snap.status == "CONFLICT"
    assert snap.verified_protected_rows == 0


def test_aggregate_does_not_grant_four_project_retention_for_partial_or_duplicate_scope():
    project = "au_qld_lot16"
    run, rows, ids = _make_project_run(project, 65)
    snap = audit_project_sealed_acceptance(
        project_id=project, expected_protected_rows=65,
        sealed_run=run, customer_rows=rows, protected_quantity_ids=ids,
        baseline_run=run, baseline_customer_rows=rows,
    )
    assert snap.status == "PROTECTED_RETAINED"
    for incomplete in ((snap,), (snap, snap)):
        summary = build_ag35_acceptance_report(
            four_project_snapshots=incomplete)["four_project_summary"]
        assert not summary["four_project_scope_complete"]
        assert not summary["all_protected_rows_retained"]
        assert not summary["original_source_bytes_verified"]
        assert not summary["fresh_replay_verified"]
