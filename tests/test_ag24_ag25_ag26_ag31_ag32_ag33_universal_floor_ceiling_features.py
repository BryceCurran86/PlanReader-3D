"""Tests for AG24-AG26 (source-neutral floor/ceiling issuer), AG31 (raked ceiling), AG32 (ceiling features), and AG33 (multi-sheet material binding)."""
from __future__ import annotations

from pathlib import Path

import pytest

from pb_customer_output_verification import verify_sealed_customer_output
from pb_migration_contracts import EvidenceResolutionStatus
from pb_universal_ceiling_feature_measurement import (
    CeilingFeatureCompositionReceipt,
    CeilingFeatureKind,
    CeilingFeatureSpec,
    measure_and_deduplicate_ceiling_features,
)
from pb_universal_multisheet_material_binding import (
    MultiSheetMaterialBindingReceipt,
    MultiSheetMaterialWitness,
    bind_multisheet_material_specifications,
)
from pb_universal_raked_pitched_ceiling_issuer import (
    PitchSourceWitness,
    RakedCeilingMeasurementReceipt,
    measure_documented_raked_ceiling,
)
from pb_universal_source_neutral_floor_ceiling_issuer import (
    SourceNeutralIssuedBatch,
    SourceNeutralSurfaceSpec,
    issue_source_neutral_floor_and_ceiling_batch,
)
from tools import audit_no_job_specific_shared_rules as shared_audit

SHA = "c" * 64


# --- AG24 / AG25 / AG26: Source-neutral floor & ceiling issuer ---


def test_source_neutral_floor_and_ceiling_issuer_seals_and_verifies_bijection():
    fl = SourceNeutralSurfaceSpec(
        surface_id="surf_fl_1",
        family="floor_finish_area",
        location="Main Hall",
        area_m2=24.5,
        finish_code="TILES",
        semantic_finish="TILED",
        finish_system="Tiles",
        source_page="1",
        viewport_id="vp_plan_1",
        evidence_ids=("ev_face_1", "ev_mat_1"),
        figured_dimension_ids=("dim_w_1", "dim_d_1"),
    )
    cl = SourceNeutralSurfaceSpec(
        surface_id="surf_cl_1",
        family="ceiling_lining",
        location="Main Hall",
        area_m2=22.0,  # Independent ceiling area (distinct from floor!)
        finish_code="C1",
        semantic_finish="PLASTERBOARD",
        finish_system="Plasterboard",
        source_page="2",
        viewport_id="vp_rcp_1",
        evidence_ids=("ev_rcp_1", "ev_mat_c1"),
        figured_dimension_ids=("dim_cw_1", "dim_cd_1"),
        ceiling_height_mm=2700.0,
    )
    batch = issue_source_neutral_floor_and_ceiling_batch(
        workspace_id=1,
        project_id="generic_proj_1",
        document_id="doc_1",
        revision_id="rev-1",
        source_sha256=SHA,
        snapshot_id="snap-1",
        surfaces=(fl, cl),
    )
    assert batch.status == "ISSUED_SEALED"
    assert batch.sealed_run is not None
    assert len(batch.customer_rows) == 2
    verified = verify_sealed_customer_output(batch.sealed_run, batch.customer_rows)
    assert verified.customer_row_count == 2

    # Ceiling without height abstains
    cl_no_h = SourceNeutralSurfaceSpec(
        surface_id="surf_cl_2",
        family="ceiling_lining",
        location="Room 2",
        area_m2=10.0,
        finish_code="C1",
        semantic_finish="PLASTERBOARD",
        finish_system="Plasterboard",
        source_page="2",
        viewport_id="vp_rcp_1",
        evidence_ids=("ev_rcp_2",),
        figured_dimension_ids=("d1", "d2"),
        ceiling_height_mm=None,
    )
    bad = issue_source_neutral_floor_and_ceiling_batch(
        workspace_id=1,
        project_id="generic_proj_1",
        document_id="doc_1",
        revision_id="rev-1",
        source_sha256=SHA,
        snapshot_id="snap-1",
        surfaces=(cl_no_h,),
    )
    assert bad.status == "ABSTAINED"
    assert bad.reason_codes == ("ceiling_requires_authenticated_height_mm",)

    with pytest.raises(TypeError, match="producer-owned"):
        SourceNeutralIssuedBatch(status="ISSUED_SEALED", reason_codes=())


# --- AG31: Documented raked & pitched ceiling measurement ---


def test_raked_ceiling_sloped_area_vs_plan_projection_and_conflict_abstention():
    # 30 deg pitch: cos(30) = sqrt(3)/2 -> sloped = 20 / 0.8660254 = 23.094011
    w1 = PitchSourceWitness("w_sec", "A301", SHA, "rev-1", pitch_deg=30.0)
    w2 = PitchSourceWitness("w_elev", "A401", SHA, "rev-1", rise_mm=1000.0, run_mm=1732.0508)
    rec = measure_documented_raked_ceiling(
        ceiling_id="cl_raked_1",
        source_sha256=SHA,
        revision_id="rev-1",
        horizontal_plan_area_m2=20.0,
        pitch_witnesses=(w1, w2),
    )
    assert rec.status == EvidenceResolutionStatus.CANDIDATE
    assert rec.horizontal_plan_area_m2 == pytest.approx(20.0)
    assert rec.resolved_pitch_deg == pytest.approx(30.0, abs=0.05)
    assert rec.sloped_surface_area_m2 == pytest.approx(23.094011, abs=1e-3)
    assert rec.sloped_surface_area_m2 > rec.horizontal_plan_area_m2

    # Conflicting pitch witnesses fail closed
    w_bad = PitchSourceWitness("w_rcp", "A201", SHA, "rev-1", pitch_deg=22.5)
    conf = measure_documented_raked_ceiling(
        ceiling_id="cl_raked_1",
        source_sha256=SHA,
        revision_id="rev-1",
        horizontal_plan_area_m2=20.0,
        pitch_witnesses=(w1, w_bad),
    )
    assert conf.status == EvidenceResolutionStatus.ABSTAINED
    assert conf.reason_code == "conflicting_documented_pitch_witnesses"

    with pytest.raises(TypeError, match="producer-owned"):
        RakedCeilingMeasurementReceipt(
            receipt_id="forged",
            ceiling_id="c",
            source_sha256=SHA,
            revision_id="rev-1",
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_code="forged",
        )


# --- AG32: Bulkhead, coffer, soffit, skylight, and access-hatch deduplication ---


def test_ceiling_features_measure_fascia_and_deduplicate_host_without_double_counting():
    feats = (
        CeilingFeatureSpec("bh_1", CeilingFeatureKind.BULKHEAD, horizontal_area_m2=4.0, exposed_perimeter_m=8.0, vertical_drop_or_depth_m=0.4),
        CeilingFeatureSpec("cof_1", CeilingFeatureKind.COFFER, horizontal_area_m2=6.0, exposed_perimeter_m=10.0, vertical_drop_or_depth_m=0.25),
        CeilingFeatureSpec("sky_1", CeilingFeatureKind.SKYLIGHT, horizontal_area_m2=2.0, exposed_perimeter_m=6.0, vertical_drop_or_depth_m=0.6),
        CeilingFeatureSpec("ah_1", CeilingFeatureKind.ACCESS_HATCH, horizontal_area_m2=0.36, deduct_from_host_ceiling=True),
        CeilingFeatureSpec("sof_1", CeilingFeatureKind.SOFFIT, horizontal_area_m2=5.0, deduct_from_host_ceiling=False),
    )
    rec = measure_and_deduplicate_ceiling_features(
        host_ceiling_id="cl_host_1",
        source_sha256=SHA,
        revision_id="rev-1",
        host_gross_area_m2=40.0,
        features=feats,
    )
    assert rec.status == EvidenceResolutionStatus.CANDIDATE
    # Deducted from host: 4.0 + 6.0 + 2.0 + 0.36 = 12.36 -> host net = 27.64
    assert rec.host_deducted_area_m2 == pytest.approx(12.36)
    assert rec.host_net_area_m2 == pytest.approx(27.64)
    # Feature horizontal linings: bh(4.0) + cof(6.0) + sof(5.0) = 15.0
    assert rec.total_feature_horizontal_m2 == pytest.approx(15.0)
    # Vertical fascia/shaft: 8*0.4 (3.2) + 10*0.25 (2.5) + 6*0.6 (3.6) = 9.3
    assert rec.total_vertical_fascia_and_shaft_m2 == pytest.approx(9.3)
    assert rec.total_access_hatch_count == 1

    # Deductions exceeding host gross area fail closed
    too_big = measure_and_deduplicate_ceiling_features(
        host_ceiling_id="cl_small",
        source_sha256=SHA,
        revision_id="rev-1",
        host_gross_area_m2=5.0,
        features=feats,
    )
    assert too_big.status == EvidenceResolutionStatus.ABSTAINED
    assert too_big.reason_code == "feature_deductions_exceed_host_ceiling_area"

    with pytest.raises(TypeError, match="producer-owned"):
        CeilingFeatureCompositionReceipt(
            receipt_id="forged",
            host_ceiling_id="h",
            source_sha256=SHA,
            revision_id="rev-1",
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_code="forged",
            host_gross_area_m2=1.0,
            host_deducted_area_m2=0.0,
            host_net_area_m2=1.0,
            total_feature_horizontal_m2=0.0,
            total_vertical_fascia_and_shaft_m2=0.0,
            total_access_hatch_count=0,
        )


# --- AG33: Multi-sheet material schedule, hatch swatch, and legend binding ---


def test_multisheet_material_binding_native_ocr_agreement_and_conflicts():
    w1 = MultiSheetMaterialWitness(
        "w1", "A601", SHA, "rev-1", "material_schedule", "floor", "FT1",
        native_description="Porcelain Tile 600x600", ocr_description="Porcelain Tile 600x600",
    )
    w2 = MultiSheetMaterialWitness(
        "w2", "A101", SHA, "rev-1", "hatch_swatch", "floor", "FT1",
        native_description="Porcelain Tile 600x600", hatch_pattern_key="diag_45",
    )
    ok = bind_multisheet_material_specifications(source_sha256=SHA, revision_id="rev-1", witnesses=(w1, w2))
    assert ok.status == EvidenceResolutionStatus.CANDIDATE
    assert len(ok.specifications) == 1
    assert ok.specifications[0].native_ocr_agreed is True
    assert ok.specifications[0].hatch_pattern_keys == ("diag_45",)

    # Native vs OCR disagreement fails closed
    w_disagree = MultiSheetMaterialWitness(
        "w3", "A601", SHA, "rev-1", "material_schedule", "floor", "FT2",
        native_description="Sheet Vinyl", ocr_description="Carpet Tile",
    )
    bad = bind_multisheet_material_specifications(source_sha256=SHA, revision_id="rev-1", witnesses=(w1, w_disagree))
    assert bad.status == EvidenceResolutionStatus.ABSTAINED
    assert "floor:FT2" in bad.conflicted_codes

    # Ambiguous hatch pattern shared by two different codes fails closed
    w_ambig = MultiSheetMaterialWitness(
        "w4", "A102", SHA, "rev-1", "hatch_swatch", "floor", "FT3",
        native_description="Terrazzo", hatch_pattern_key="diag_45",
    )
    amb = bind_multisheet_material_specifications(source_sha256=SHA, revision_id="rev-1", witnesses=(w1, w2, w_ambig))
    assert amb.status == EvidenceResolutionStatus.ABSTAINED
    assert "floor:diag_45" in amb.conflicted_hatch_keys

    with pytest.raises(TypeError, match="producer-owned"):
        MultiSheetMaterialBindingReceipt(
            receipt_id="forged",
            source_sha256=SHA,
            revision_id="rev-1",
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_code="forged",
        )


def test_pr_c_modules_have_zero_job_specific_rules():
    for fname in (
        "pb_universal_source_neutral_floor_ceiling_issuer.py",
        "pb_universal_raked_pitched_ceiling_issuer.py",
        "pb_universal_ceiling_feature_measurement.py",
        "pb_universal_multisheet_material_binding.py",
    ):
        p = Path(fname)
        assert shared_audit.audit_shared_source(p.read_text(encoding="utf-8"), filename=fname) == ()
