"""Tests for AG21 (hatch exclusions vs local finish patches), AG22/AG30 (figured scale metric), and AG23 (multi-sheet RCP alignment)."""
from __future__ import annotations

from pathlib import Path

import pytest

from pb_migration_contracts import EvidenceResolutionStatus
from pb_universal_figured_scale_metric_authority import (
    AuthenticatedMetricScaleReceipt,
    FiguredDimensionSegment,
    MM_PER_PT_FULL_SCALE,
    authenticate_figured_scale_metric,
)
from pb_universal_local_hatch_exclusion_classifier import (
    HatchZoneRole,
    HatchedZoneCandidate,
    RoomHatchExclusionReceipt,
    classify_room_hatch_exclusions,
)
from pb_universal_multisheet_rcp_alignment import (
    MultiSheetRcpAlignmentReceipt,
    RcpLegendScheduleEntry,
    RcpViewportCeilingObservation,
    align_multisheet_rcp_viewports,
)
from tools import audit_no_job_specific_shared_rules as shared_audit

SHA = "b" * 64


# --- AG21: Cold-room / epoxy / green-hatch exclusion vs local finish patch ---


def test_distinguishes_cold_room_deduction_from_epoxy_local_finish_patch():
    room = ((0, 0), (100, 0), (100, 100), (0, 100))  # 10,000 pt²
    cold_room = HatchedZoneCandidate(
        zone_id="z_cold",
        polygon_pdf_pts=((0, 0), (30, 0), (30, 50), (0, 50)),  # 1,500 pt²
        hatch_style="green_hatch",
        corroborated_labels=("COLD ROOM - BY OTHERS",),
        legend_role="exclusion",
        perimeter_wall_enclosed=True,
    )
    epoxy_patch = HatchedZoneCandidate(
        zone_id="z_epoxy",
        polygon_pdf_pts=((50, 0), (90, 0), (90, 20), (50, 20)),  # 800 pt²
        hatch_style="diagonal_hatch",
        corroborated_labels=("NON-SLIP EPOXY FLOOR FINISH",),
        legend_role="finish",
    )
    rec = classify_room_hatch_exclusions(
        room_id="room_1",
        source_sha256=SHA,
        revision_id="rev-1",
        room_polygon_pdf_pts=room,
        hatched_zones=(cold_room, epoxy_patch),
    )
    assert rec.status == EvidenceResolutionStatus.CANDIDATE
    assert rec.room_excluded_entirely is False
    assert rec.deducted_exclusion_area_pdf_pt2 == pytest.approx(1500.0)
    assert rec.room_net_area_pdf_pt2 == pytest.approx(8500.0)
    by_id = {z.zone_id: z for z in rec.zones}
    assert by_id["z_cold"].role == HatchZoneRole.PARTIAL_EXCLUSION_DEDUCTION
    assert by_id["z_epoxy"].role == HatchZoneRole.LOCAL_FINISH_PATCH
    assert by_id["z_epoxy"].deduct_from_room_net_area is False


def test_whole_room_exclusion_and_uncorroborated_hatch_fail_closed():
    room = ((0, 0), (100, 0), (100, 100), (0, 100))
    whole = HatchedZoneCandidate(
        zone_id="z_all",
        polygon_pdf_pts=((0, 0), (100, 0), (100, 100), (0, 100)),
        hatch_style="green_hatch",
        corroborated_labels=("FREEZER NOT IN CONTRACT",),
        legend_role="exclusion",
    )
    rec = classify_room_hatch_exclusions(
        room_id="room_frz",
        source_sha256=SHA,
        revision_id="rev-1",
        room_polygon_pdf_pts=room,
        hatched_zones=(whole,),
    )
    assert rec.status == EvidenceResolutionStatus.CANDIDATE
    assert rec.room_excluded_entirely is True
    assert rec.room_net_area_pdf_pt2 == 0.0

    # Uncorroborated hatch with no legend/text role abstains
    mystery = HatchedZoneCandidate(
        zone_id="z_unk",
        polygon_pdf_pts=((10, 10), (40, 10), (40, 40), (10, 40)),
        hatch_style="green_hatch",
    )
    bad = classify_room_hatch_exclusions(
        room_id="room_m",
        source_sha256=SHA,
        revision_id="rev-1",
        room_polygon_pdf_pts=room,
        hatched_zones=(mystery,),
    )
    assert bad.status == EvidenceResolutionStatus.ABSTAINED

    with pytest.raises(TypeError, match="producer-owned"):
        RoomHatchExclusionReceipt(
            receipt_id="forged",
            room_id="r",
            source_sha256=SHA,
            revision_id="rev-1",
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_code="forged",
            room_excluded_entirely=False,
            room_gross_area_pdf_pt2=1.0,
            deducted_exclusion_area_pdf_pt2=0.0,
            room_net_area_pdf_pt2=1.0,
        )


# --- AG22 / AG30: Independent figured-dimension & calibrated-scale metric authority ---


def test_figured_chain_summation_and_scale_calibration_for_nonrectangular_polygon():
    # 1:100 scale -> 1 pt = 25.4/72 * 100 = 35.277778 mm
    rate = MM_PER_PT_FULL_SCALE * 100.0
    # Two contiguous X segments: 0..60 pt and 60..100 pt -> total 100 pt
    sx1 = FiguredDimensionSegment("dx1", SHA, "rev-1", "1", "vp1", "x", (0, 0), (60, 0), 60 * rate)
    sx2 = FiguredDimensionSegment("dx2", SHA, "rev-1", "1", "vp1", "x", (60, 0), (100, 0), 40 * rate)
    sy1 = FiguredDimensionSegment("dy1", SHA, "rev-1", "1", "vp1", "y", (0, 0), (0, 80), 80 * rate)

    l_poly = ((0, 0), (100, 0), (100, 40), (50, 40), (50, 80), (0, 80))  # 6000 pt²
    rec = authenticate_figured_scale_metric(
        target_id="room_L",
        source_sha256=SHA,
        revision_id="rev-1",
        page_id="1",
        viewport_id="vp1",
        segments=(sx1, sx2, sy1),
        target_polygon_pdf_pts=l_poly,
        declared_scale_denominator=100.0,
    )
    assert rec.status == EvidenceResolutionStatus.CANDIDATE
    assert rec.calibrated_mm_per_pt == pytest.approx(rate, rel=1e-4)
    expected_m2 = 6000.0 * (rate ** 2) / 1_000_000.0
    assert rec.authenticated_area_m2 == pytest.approx(expected_m2, abs=1e-4)
    assert rec.used_dimension_ids == ("dx1", "dx2", "dy1")


def test_title_block_only_foreign_viewport_and_scale_conflict_abstain():
    rate = MM_PER_PT_FULL_SCALE * 100.0
    # Title-block-only (empty segments) abstains
    tb_only = authenticate_figured_scale_metric(
        target_id="room_1",
        source_sha256=SHA,
        revision_id="rev-1",
        page_id="1",
        viewport_id="vp1",
        segments=(),
        declared_scale_denominator=100.0,
    )
    assert tb_only.status == EvidenceResolutionStatus.ABSTAINED
    assert tb_only.reason_code == "title_block_only_or_missing_figured_dimensions"

    # Foreign viewport dimension rejected
    sx_bad_vp = FiguredDimensionSegment("dx", SHA, "rev-1", "1", "vp_OTHER", "x", (0, 0), (100, 0), 100 * rate)
    sy = FiguredDimensionSegment("dy", SHA, "rev-1", "1", "vp1", "y", (0, 0), (0, 100), 100 * rate)
    foreign = authenticate_figured_scale_metric(
        target_id="room_1",
        source_sha256=SHA,
        revision_id="rev-1",
        page_id="1",
        viewport_id="vp1",
        segments=(sx_bad_vp, sy),
    )
    assert foreign.status == EvidenceResolutionStatus.ABSTAINED
    assert foreign.reason_code == "foreign_viewport_or_source_dimension_segment"

    # Declared 1:50 contradicting 1:100 figured dimensions fails closed
    sx = FiguredDimensionSegment("dx", SHA, "rev-1", "1", "vp1", "x", (0, 0), (100, 0), 100 * rate)
    bad_scale = authenticate_figured_scale_metric(
        target_id="room_1",
        source_sha256=SHA,
        revision_id="rev-1",
        page_id="1",
        viewport_id="vp1",
        segments=(sx, sy),
        declared_scale_denominator=50.0,
    )
    assert bad_scale.status == EvidenceResolutionStatus.ABSTAINED
    assert bad_scale.reason_code == "declared_scale_contradicts_figured_dimensions"

    with pytest.raises(TypeError, match="producer-owned"):
        AuthenticatedMetricScaleReceipt(
            receipt_id="forged",
            target_id="t",
            source_sha256=SHA,
            revision_id="rev-1",
            page_id="1",
            viewport_id="vp1",
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_code="forged",
        )


# --- AG23: Multi-sheet RCP viewport, legend, and schedule alignment ---


def test_multisheet_rcp_alignment_resolves_and_abstains_on_conflict():
    e1 = RcpLegendScheduleEntry("leg1", "A201", SHA, "rev-1", "rcp_legend", "C1", "Flush Set Plasterboard", 2700.0)
    e2 = RcpLegendScheduleEntry("sch1", "A601", SHA, "rev-1", "material_schedule", "C1", "Flush Set Plasterboard", 2700.0)
    obs = RcpViewportCeilingObservation("o1", "A201", "vp_rcp_1", SHA, "rev-1", "reg_1", "C1", 2700.0, 18.5)

    ok = align_multisheet_rcp_viewports(
        source_sha256=SHA,
        revision_id="rev-1",
        legend_and_schedule_entries=(e1, e2),
        observations=(obs,),
    )
    assert ok.status == EvidenceResolutionStatus.CANDIDATE
    assert len(ok.aligned_ceilings) == 1
    assert ok.aligned_ceilings[0].ceiling_height_mm == 2700.0
    assert ok.aligned_ceilings[0].corroborating_entry_ids == ("leg1", "sch1")

    # Conflicting cross-sheet schedule definition for C1 abstains
    e_conf = RcpLegendScheduleEntry("sch2", "A602", SHA, "rev-1", "material_schedule", "C1", "Acoustic Grid Tile", 2400.0)
    bad = align_multisheet_rcp_viewports(
        source_sha256=SHA,
        revision_id="rev-1",
        legend_and_schedule_entries=(e1, e_conf),
        observations=(obs,),
    )
    assert bad.status == EvidenceResolutionStatus.ABSTAINED
    assert bad.conflicted_codes == ("C1",)

    with pytest.raises(TypeError, match="producer-owned"):
        MultiSheetRcpAlignmentReceipt(
            receipt_id="forged",
            source_sha256=SHA,
            revision_id="rev-1",
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_code="forged",
        )


def test_pr_b_modules_have_zero_job_specific_rules():
    for fname in (
        "pb_universal_local_hatch_exclusion_classifier.py",
        "pb_universal_figured_scale_metric_authority.py",
        "pb_universal_multisheet_rcp_alignment.py",
    ):
        p = Path(fname)
        assert shared_audit.audit_shared_source(p.read_text(encoding="utf-8"), filename=fname) == ()
