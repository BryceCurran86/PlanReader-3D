"""Comprehensive TC05 test suite: flat, raked/pitched, bulkhead, coffered, hatch & RCP bubble guards."""
from __future__ import annotations

import math
from pathlib import Path

import pytest

from pb_migration_contracts import EvidenceResolutionStatus
from pb_pitched_ceiling_readiness_shadow import assess_pitched_ceiling_readiness_shadow
from pb_source_ceiling_access_hatch_shadow import SourceCeilingAccessHatchShadowAuthority
from pb_source_feature_raked_ceiling_authority_shadow import (
    BulkheadZoneSpec,
    CeilingAccessHatchSpec,
    CeilingProfileKind,
    CofferRecessSpec,
    CorroboratedCeilingFootprint,
    CrossSheetPitchBinding,
    DocumentedCeilingPitchSpec,
    FeatureRakedCeilingMeasurementReceipt,
    measure_source_ceiling_shadow,
)
from pb_source_rcp_bubble_height_material_shadow import (
    RcpCeilingZonePolygon,
    RcpLineageRef,
    RcpMaterialHeightBubble,
    associate_rcp_bubbles_to_ceiling_zones_shadow,
    parse_rcp_bubble_material_and_height,
)
from pb_source_rcp_bulkhead_soffit_geometry_shadow import SourceRcpBulkheadSoffitGeometryShadowAuthority
from tools.audit_no_job_specific_shared_rules import audit_shared_source


def _footprint(
    vertices=((0.0, 0.0), (5000.0, 0.0), (5000.0, 4000.0), (0.0, 4000.0)),
    page_id="9",
):
    return CorroboratedCeilingFootprint(
        physical_ceiling_surface_id="ceil_01",
        document_id="doc_01",
        revision_id="rev_01",
        source_sha256="a" * 64,
        page_id=page_id,
        viewport_id="vp_rcp_1",
        metric_vertices_mm=vertices,
        footprint_evidence_ids=("ev_fp_1",),
        material_code="FPB",
        flat_height_mm=2700.0,
    )


def test_flat_ceiling_with_and_without_access_hatch_deduction():
    fp = _footprint()
    flat = measure_source_ceiling_shadow(footprint=fp, profile_kind=CeilingProfileKind.FLAT)
    assert flat.status is EvidenceResolutionStatus.CANDIDATE
    assert flat.plan_area_m2 == pytest.approx(20.0)
    assert flat.gross_lining_area_m2 == pytest.approx(20.0)
    assert flat.net_lining_area_m2 == pytest.approx(20.0)
    assert flat.shadow_only is True and flat.commercial_projection_allowed is False and flat.takeoff_eligible is False

    hatch = CeilingAccessHatchSpec(
        hatch_id="ah_1",
        opening_vertices_mm=((1000.0, 1000.0), (1600.0, 1000.0), (1600.0, 1600.0), (1000.0, 1600.0)),
        evidence_ids=("ev_hatch_1",),
    )
    flat_h = measure_source_ceiling_shadow(
        footprint=fp, profile_kind=CeilingProfileKind.FLAT, access_hatches=(hatch,)
    )
    assert flat_h.status is EvidenceResolutionStatus.CANDIDATE
    assert flat_h.hatch_deduction_area_m2 == pytest.approx(0.36)
    assert flat_h.hatch_trim_perimeter_m == pytest.approx(2.4)
    assert flat_h.net_lining_area_m2 == pytest.approx(19.64)


def test_raked_ceiling_same_sheet_and_cross_sheet_correspondence():
    fp = _footprint()
    pitch_same = DocumentedCeilingPitchSpec(
        physical_ceiling_surface_id="ceil_01",
        document_id="doc_01",
        revision_id="rev_01",
        source_sha256="a" * 64,
        page_id="9",
        pitch_evidence_ids=("ev_pitch_1",),
        slope_degrees=20.0,
    )
    res = measure_source_ceiling_shadow(footprint=fp, profile_kind=CeilingProfileKind.RAKED, pitch=pitch_same)
    assert res.status is EvidenceResolutionStatus.CANDIDATE
    assert res.plan_area_m2 == pytest.approx(20.0)
    assert res.gross_lining_area_m2 == pytest.approx(20.0 / math.cos(math.radians(20.0)), rel=1e-6)
    assert res.resolved_pitch_degrees == pytest.approx(20.0)

    # Cross-sheet pitch WITHOUT explicit correspondence MUST ABSTAIN
    pitch_foreign = DocumentedCeilingPitchSpec(
        physical_ceiling_surface_id="ceil_01",
        document_id="doc_01",
        revision_id="rev_01",
        source_sha256="a" * 64,
        page_id="14",
        pitch_evidence_ids=("ev_sec_pitch",),
        rise_mm=1000.0,
        run_mm=4000.0,
    )
    blocked = measure_source_ceiling_shadow(footprint=fp, profile_kind=CeilingProfileKind.RAKED, pitch=pitch_foreign)
    assert blocked.status is EvidenceResolutionStatus.ABSTAINED
    assert blocked.reason_codes == ("cross_sheet_pitch_correspondence_unproven",)

    # Cross-sheet pitch WITH corroborated correspondence succeeds
    binding = CrossSheetPitchBinding(
        binding_id="link_9_14",
        document_id="doc_01",
        revision_id="rev_01",
        source_sha256="a" * 64,
        ceiling_page_id="9",
        pitch_source_page_id="14",
        physical_ceiling_surface_id="ceil_01",
        correspondence_evidence_ids=("ev_section_cut_A",),
    )
    pitch_linked = DocumentedCeilingPitchSpec(
        physical_ceiling_surface_id="ceil_01",
        document_id="doc_01",
        revision_id="rev_01",
        source_sha256="a" * 64,
        page_id="14",
        pitch_evidence_ids=("ev_sec_pitch",),
        rise_mm=1000.0,
        run_mm=4000.0,
        cross_sheet_binding=binding,
    )
    linked = measure_source_ceiling_shadow(footprint=fp, profile_kind=CeilingProfileKind.RAKED, pitch=pitch_linked)
    assert linked.status is EvidenceResolutionStatus.CANDIDATE
    expected_area = 20.0 * math.sqrt(1.0 + (1000.0 / 4000.0) ** 2)
    assert linked.gross_lining_area_m2 == pytest.approx(expected_area, rel=1e-6)

    # Competing angle vs rise/run MUST CONFLICT
    competing = DocumentedCeilingPitchSpec(
        physical_ceiling_surface_id="ceil_01",
        document_id="doc_01",
        revision_id="rev_01",
        source_sha256="a" * 64,
        page_id="9",
        pitch_evidence_ids=("ev_pitch_1",),
        slope_degrees=25.0,
        rise_mm=1000.0,
        run_mm=4000.0,
    )
    conf = measure_source_ceiling_shadow(footprint=fp, profile_kind=CeilingProfileKind.RAKED, pitch=competing)
    assert conf.status is EvidenceResolutionStatus.CONFLICT


def test_bulkhead_stepped_and_coffered_ceilings_with_adversarial_negatives():
    fp = _footprint()
    bh = BulkheadZoneSpec(
        bulkhead_id="bh_1",
        soffit_vertices_mm=((0.0, 0.0), (5000.0, 0.0), (5000.0, 1000.0), (0.0, 1000.0)),
        high_level_mm=3000.0,
        low_level_mm=2400.0,
        exposed_step_length_mm=5000.0,
        evidence_ids=("ev_bh_1",),
    )
    bh_res = measure_source_ceiling_shadow(
        footprint=fp, profile_kind=CeilingProfileKind.BULKHEAD_STEPPED, bulkheads=(bh,)
    )
    assert bh_res.status is EvidenceResolutionStatus.CANDIDATE
    assert bh_res.vertical_fascia_area_m2 == pytest.approx(3.0)  # 5.0m * 0.6m
    assert bh_res.gross_lining_area_m2 == pytest.approx(23.0)

    # Overlapping bulkheads must CONFLICT
    bh_overlap = BulkheadZoneSpec(
        bulkhead_id="bh_2",
        soffit_vertices_mm=((2000.0, 0.0), (4000.0, 0.0), (4000.0, 1500.0), (2000.0, 1500.0)),
        high_level_mm=3000.0,
        low_level_mm=2500.0,
        exposed_step_length_mm=3000.0,
        evidence_ids=("ev_bh_2",),
    )
    bh_conf = measure_source_ceiling_shadow(
        footprint=fp, profile_kind=CeilingProfileKind.BULKHEAD_STEPPED, bulkheads=(bh, bh_overlap)
    )
    assert bh_conf.status is EvidenceResolutionStatus.CONFLICT

    # Coffered ceiling: 20m2 host + 3m x 2m inner coffer (10m perimeter) * 0.25m depth = 2.5m2 return
    coffer = CofferRecessSpec(
        coffer_id="cf_1",
        recess_vertices_mm=((1000.0, 1000.0), (4000.0, 1000.0), (4000.0, 3000.0), (1000.0, 3000.0)),
        recess_depth_mm=250.0,
        evidence_ids=("ev_cf_1",),
    )
    cf_res = measure_source_ceiling_shadow(
        footprint=fp, profile_kind=CeilingProfileKind.COFFERED, coffers=(coffer,)
    )
    assert cf_res.status is EvidenceResolutionStatus.CANDIDATE
    assert cf_res.vertical_fascia_area_m2 == pytest.approx(2.5)
    assert cf_res.gross_lining_area_m2 == pytest.approx(22.5)

    # Coffer touching/crossing outer boundary abstains
    coffer_bad = CofferRecessSpec(
        coffer_id="cf_bad",
        recess_vertices_mm=((0.0, 1000.0), (4000.0, 1000.0), (4000.0, 3000.0), (0.0, 3000.0)),
        recess_depth_mm=250.0,
        evidence_ids=("ev_cf_bad",),
    )
    cf_abstain = measure_source_ceiling_shadow(
        footprint=fp, profile_kind=CeilingProfileKind.COFFERED, coffers=(coffer_bad,)
    )
    assert cf_abstain.status is EvidenceResolutionStatus.ABSTAINED


def test_metamorphic_rotation_translation_and_producer_seal():
    def xform(pts, dx, dy, deg):
        rad = math.radians(deg)
        c, s = math.cos(rad), math.sin(rad)
        return tuple((dx + x * c - y * s, dy + x * s + y * c) for x, y in pts)

    base_host = ((0.0, 0.0), (5000.0, 0.0), (5000.0, 4000.0), (0.0, 4000.0))
    base_coffer = ((1000.0, 1000.0), (4000.0, 1000.0), (4000.0, 3000.0), (1000.0, 3000.0))
    r0 = measure_source_ceiling_shadow(
        footprint=_footprint(base_host),
        profile_kind=CeilingProfileKind.COFFERED,
        coffers=(CofferRecessSpec("cf_1", base_coffer, 200.0, ("ev_c1",)),),
    )
    r1 = measure_source_ceiling_shadow(
        footprint=_footprint(xform(base_host, 1234.5, -678.9, 37.0)),
        profile_kind=CeilingProfileKind.COFFERED,
        coffers=(CofferRecessSpec("cf_1", xform(base_coffer, 1234.5, -678.9, 37.0), 200.0, ("ev_c1",)),),
    )
    assert r0.gross_lining_area_m2 == pytest.approx(r1.gross_lining_area_m2, rel=1e-6)
    assert r0.vertical_fascia_area_m2 == pytest.approx(r1.vertical_fascia_area_m2, rel=1e-6)

    with pytest.raises(TypeError, match="producer-owned"):
        FeatureRakedCeilingMeasurementReceipt(
            receipt_id="forged", physical_ceiling_surface_id="c", profile_kind=CeilingProfileKind.FLAT,
            status=EvidenceResolutionStatus.CANDIDATE, reason_codes=(), document_id="d",
            revision_id="r", source_sha256="a" * 64, page_id="1", viewport_id="v",
            plan_area_m2=10.0, horizontal_plane_area_m2=10.0, vertical_fascia_area_m2=0.0,
            hatch_deduction_area_m2=0.0, hatch_trim_perimeter_m=0.0,
            gross_lining_area_m2=10.0, net_lining_area_m2=10.0,
            resolved_pitch_degrees=None, evidence_ids=("e",),
        )


def test_pitched_readiness_domain_and_explicit_unit_guards():
    # >= 90 deg must fail closed (never divide by zero or emit negative area)
    for bad_deg in (90.0, 95.0, 120.0):
        out = assess_pitched_ceiling_readiness_shadow(
            room_or_plane_id="r1", plan_area_m2=20.0, plan_area_authority="firm",
            pitch_ratio_or_degrees=bad_deg, pitch_authority="firm",
        )
        assert out["surface_area_m2_review_only"] is None
        assert out["first_remaining_gate"] == "ceiling_pitch_outside_physical_domain"

    # Explicit pitch_unit="degrees" prevents 1.0 deg from being misread as 1.0 ratio (45 deg)
    low_deg = assess_pitched_ceiling_readiness_shadow(
        room_or_plane_id="r1", plan_area_m2=20.0, plan_area_authority="firm",
        pitch_ratio_or_degrees=1.0, pitch_authority="firm", pitch_unit="degrees",
    )
    assert low_deg["surface_area_m2_review_only"] == pytest.approx(20.0 / math.cos(math.radians(1.0)))

    # Explicit pitch_unit="ratio" treats 1.0 as 45 deg rise/run
    ratio_1 = assess_pitched_ceiling_readiness_shadow(
        room_or_plane_id="r1", plan_area_m2=20.0, plan_area_authority="firm",
        pitch_ratio_or_degrees=1.0, pitch_authority="firm", pitch_unit="ratio",
    )
    assert ratio_1["surface_area_m2_review_only"] == pytest.approx(20.0 * math.sqrt(2.0))


def test_rcp_bubble_conflicting_material_codes_in_single_bubble_fails_closed():
    mat, h, raked = parse_rcp_bubble_material_and_height(("CT1 / CT2", "2700"))
    assert mat is None
    assert h == 2700 and raked is None

    lin = RcpLineageRef("doc", "rev", "9" * 64, "p9", "vp")
    zone = RcpCeilingZonePolygon("z1", lin, ((0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)))
    bubble = RcpMaterialHeightBubble("b1", lin, (50.0, 50.0), ("CT1 / CT2", "2700"))
    report = associate_rcp_bubbles_to_ceiling_zones_shadow((zone,), (bubble,))
    assert report.associations[0].abstained is True
    assert "conflicting_material_codes_in_single_bubble" in report.associations[0].blocking_reasons


def test_bulkhead_and_access_hatch_reject_negative_or_nonfinite_inputs():
    bh_auth = SourceRcpBulkheadSoffitGeometryShadowAuthority()
    with pytest.raises(ValueError):
        bh_auth.compute_bulkhead_step(
            bulkhead_id="b", room_id="r", high_level_pt=100.0, low_level_pt=80.0,
            step_length_pt=-5.0, soffit_polygon=((0, 0), (10, 0), (10, 10), (0, 10)),
        )
    with pytest.raises(ValueError):
        bh_auth.compute_bulkhead_step(
            bulkhead_id="b", room_id="r", high_level_pt=float("nan"), low_level_pt=80.0,
            step_length_pt=10.0, soffit_polygon=((0, 0), (10, 0), (10, 10), (0, 10)),
        )

    ah_auth = SourceCeilingAccessHatchShadowAuthority()
    with pytest.raises(ValueError):
        ah_auth.compute_access_hatch(room_id="r", center_pt=(10.0, 10.0), width_pt=-4.0, length_pt=10.0)
    with pytest.raises(ValueError):
        ah_auth.compute_access_hatch(room_id="r", center_pt=(float("inf"), 10.0), width_pt=10.0, length_pt=10.0)


def test_tc05_modules_pass_zero_job_specific_audit():
    root = Path(__file__).resolve().parents[1]
    for name in (
        "pb_pitched_ceiling_readiness_shadow.py",
        "pb_source_rcp_bubble_height_material_shadow.py",
        "pb_source_rcp_bulkhead_soffit_geometry_shadow.py",
        "pb_source_ceiling_access_hatch_shadow.py",
        "pb_source_feature_raked_ceiling_authority_shadow.py",
    ):
        assert audit_shared_source((root / name).read_text(encoding="utf-8"), filename=name) == ()
