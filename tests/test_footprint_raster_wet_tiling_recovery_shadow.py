"""Comprehensive AGENTS.md test matrix for Batch D shadow contracts (Tasks 13 & 16)."""

from __future__ import annotations

import copy
import math

from pb_footprint_raster_wet_tiling_recovery_shadow import (
    ExternalWallVectorSegment,
    FootprintViewScope,
    RasterEdgeBridgeEvidence,
    WetRoomTilingSpec,
    WetWallOpeningDeductionEvidence,
    WetWallTilingRunEvidence,
    close_external_footprint_with_raster_evidence_shadow,
    recover_wet_area_tiling_quantities_shadow,
)
from pb_migration_contracts import EvidenceResolutionStatus

_SHA_DOC = "a" * 64
_SHA_R300 = "3" * 64


def _scope() -> FootprintViewScope:
    return FootprintViewScope(
        document_id="doc-synth-d",
        revision_id="rev-1",
        source_sha256=_SHA_DOC,
        page_id="page-1",
        viewport_id="vp-ground",
    )


# ---------------------------------------------------------------------------
# Task 13: External footprint closure using raster evidence
# ---------------------------------------------------------------------------


def test_task13_external_footprint_closure_with_raster_bridge_positive():
    scope = _scope()
    # 3 sides of a 200x100 rectangle as vector segments; right edge (200,0)-(200,100) bridged by raster.
    vecs = [
        ExternalWallVectorSegment("v_bot", (0.0, 0.0), (200.0, 0.0), ("ev_vb",)),
        ExternalWallVectorSegment("v_top", (200.0, 100.0), (0.0, 100.0), ("ev_vt",)),
        ExternalWallVectorSegment("v_left", (0.0, 100.0), (0.0, 0.0), ("ev_vl",)),
    ]
    bridge = RasterEdgeBridgeEvidence(
        bridge_id="rb_right",
        start_pt=(200.0, 0.0),
        end_pt=(200.0, 100.0),
        render_dpi=300,
        render_sha256=_SHA_R300,
        edge_support_ratio=0.92,
        mean_contrast=0.68,
        source_evidence_ids=("ev_rb1",),
    )
    res = close_external_footprint_with_raster_evidence_shadow(
        scope=scope,
        vector_segments=vecs,
        raster_bridges=[bridge],
        firm_scale_pt_per_m=20.0,
    )
    assert res.status is EvidenceResolutionStatus.CANDIDATE
    assert res.diagnostic_only is True
    assert res.commercial_projection_allowed is False
    assert math.isclose(res.area_pt2 or 0.0, 20000.0)
    assert math.isclose(res.perimeter_pt or 0.0, 600.0)
    assert math.isclose(res.area_m2 or 0.0, 50.0)
    assert math.isclose(res.perimeter_m or 0.0, 30.0)
    assert res.raster_bridge_ids == ("rb_right",)
    assert res.render_sha256s == (_SHA_R300,)


def test_task13_external_footprint_abstains_and_conflicts():
    scope = _scope()
    vecs = [
        ExternalWallVectorSegment("v_bot", (0.0, 0.0), (200.0, 0.0), ("ev_vb",)),
        ExternalWallVectorSegment("v_top", (200.0, 100.0), (0.0, 100.0), ("ev_vt",)),
        ExternalWallVectorSegment("v_left", (0.0, 100.0), (0.0, 0.0), ("ev_vl",)),
    ]
    # Unclosed gap without bridge -> ABSTAINED.
    res_open = close_external_footprint_with_raster_evidence_shadow(scope=scope, vector_segments=vecs)
    assert res_open.status is EvidenceResolutionStatus.ABSTAINED
    assert "external_footprint_unclosed_gap" in res_open.reason_codes

    # Weak raster support -> ABSTAINED.
    weak = RasterEdgeBridgeEvidence("rb_w", (200.0, 0.0), (200.0, 100.0), 300, _SHA_R300, 0.45, 0.60, ("ev_rb",))
    res_weak = close_external_footprint_with_raster_evidence_shadow(scope=scope, vector_segments=vecs, raster_bridges=[weak])
    assert res_weak.status is EvidenceResolutionStatus.ABSTAINED
    assert "insufficient_raster_bridge_evidence" in res_weak.reason_codes

    # Floating unanchored raster bridge -> ABSTAINED.
    floating = RasterEdgeBridgeEvidence("rb_f", (250.0, 0.0), (250.0, 100.0), 300, _SHA_R300, 0.95, 0.70, ("ev_rb",))
    res_flt = close_external_footprint_with_raster_evidence_shadow(scope=scope, vector_segments=vecs, raster_bridges=[floating])
    assert res_flt.status is EvidenceResolutionStatus.ABSTAINED
    assert "raster_bridge_not_anchored_to_vector_gap" in res_flt.reason_codes

    # Branching extra wall -> CONFLICT.
    branch_vecs = vecs + [
        ExternalWallVectorSegment("v_right", (200.0, 0.0), (200.0, 100.0), ("ev_vr",)),
        ExternalWallVectorSegment("v_spur", (200.0, 0.0), (260.0, 0.0), ("ev_vs",)),
        ExternalWallVectorSegment("v_spur2", (260.0, 0.0), (200.0, 100.0), ("ev_vs2",)),
    ]
    res_br = close_external_footprint_with_raster_evidence_shadow(scope=scope, vector_segments=branch_vecs)
    assert res_br.status is EvidenceResolutionStatus.CONFLICT
    assert "ambiguous_or_branching_external_footprint" in res_br.reason_codes


# ---------------------------------------------------------------------------
# Task 16: Wet-area tiling boundaries and quantities
# ---------------------------------------------------------------------------


def test_task16_wet_area_tiling_boundaries_and_quantities_positive():
    scope = _scope()
    # 3m x 2m bathroom at 20 pt/m -> 60pt x 40pt = 6.0 m2 floor, 10.0 m perimeter.
    bath = WetRoomTilingSpec(
        room_id="wet_bath_1",
        room_label="BATHROOM",
        floor_tile_polygon_pdf_pts=((0.0, 0.0), (60.0, 0.0), (60.0, 40.0), (0.0, 40.0)),
        wall_tiling_runs=(
            WetWallTilingRunEvidence("r_shower_1", "wf_n", 3.0, 2.4, "full_height", ("ev_r1",)),
            WetWallTilingRunEvidence("r_vanity_1", "wf_s", 2.0, 1.2, "splashback", ("ev_r2",)),
        ),
        opening_deductions=(
            WetWallOpeningDeductionEvidence("d_win_1", "r_shower_1", 0.9, 1.0, ("ev_d1",)),
        ),
        source_evidence_ids=("ev_bath_poly",),
    )
    res = recover_wet_area_tiling_quantities_shadow(scope=scope, wet_rooms=[bath], firm_scale_pt_per_m=20.0)
    assert res.status is EvidenceResolutionStatus.CANDIDATE
    assert res.diagnostic_only is True
    assert res.commercial_projection_allowed is False
    # Gross wall = 3.0*2.4 + 2.0*1.2 = 7.2 + 2.4 = 9.6 m2; deduction = 0.9 m2; net = 8.7 m2.
    assert math.isclose(res.total_floor_tiling_m2 or 0.0, 6.0)
    assert math.isclose(res.total_gross_wall_tiling_m2 or 0.0, 9.6)
    assert math.isclose(res.total_wall_deduction_m2 or 0.0, 0.9)
    assert math.isclose(res.total_net_wall_tiling_m2 or 0.0, 8.7)
    assert math.isclose((res.total_net_wall_tiling_m2 or 0.0) + (res.total_wall_deduction_m2 or 0.0), res.total_gross_wall_tiling_m2 or 0.0)


def test_task16_wet_area_tiling_conflicts_and_abstentions():
    scope = _scope()
    # Oversized opening deduction -> CONFLICT.
    bad_ded = WetRoomTilingSpec(
        room_id="wet_1",
        room_label="ENSUITE",
        floor_tile_polygon_pdf_pts=((0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0)),
        wall_tiling_runs=(WetWallTilingRunEvidence("r1", "wf1", 2.0, 2.0, "full_height", ("e1",)),),
        opening_deductions=(WetWallOpeningDeductionEvidence("d1", "r1", 2.5, 1.0, ("e2",)),),
        source_evidence_ids=("e_p",),
    )
    res_bad = recover_wet_area_tiling_quantities_shadow(scope=scope, wet_rooms=[bad_ded], firm_scale_pt_per_m=20.0)
    assert res_bad.status is EvidenceResolutionStatus.CONFLICT
    assert "wet_wall_deduction_exceeds_run_bounds" in res_bad.reason_codes

    # Self-intersecting bowtie floor polygon -> CONFLICT.
    bowtie = WetRoomTilingSpec(
        room_id="wet_bow",
        room_label="LAUNDRY",
        floor_tile_polygon_pdf_pts=((0.0, 0.0), (40.0, 40.0), (40.0, 0.0), (0.0, 40.0)),
        wall_tiling_runs=(),
        opening_deductions=(),
        source_evidence_ids=("e_p",),
    )
    res_bow = recover_wet_area_tiling_quantities_shadow(scope=scope, wet_rooms=[bowtie], firm_scale_pt_per_m=20.0)
    assert res_bow.status is EvidenceResolutionStatus.CONFLICT
    assert "non_simple_wet_floor_tiling_polygon" in res_bow.reason_codes


# ---------------------------------------------------------------------------
# Metamorphic, order invariance, replay, and no-mutation tests
# ---------------------------------------------------------------------------


def test_task13_metamorphic_order_invariance_and_no_mutation():
    scope = _scope()
    vecs = [
        ExternalWallVectorSegment("v_bot", (0.0, 0.0), (200.0, 0.0), ("ev_vb",)),
        ExternalWallVectorSegment("v_top", (200.0, 100.0), (0.0, 100.0), ("ev_vt",)),
        ExternalWallVectorSegment("v_left", (0.0, 100.0), (0.0, 0.0), ("ev_vl",)),
    ]
    bridge = RasterEdgeBridgeEvidence("rb_r", (200.0, 0.0), (200.0, 100.0), 300, _SHA_R300, 0.90, 0.65, ("ev_rb",))
    snap_v = copy.deepcopy(vecs)
    r1 = close_external_footprint_with_raster_evidence_shadow(scope=scope, vector_segments=vecs, raster_bridges=[bridge])
    r2 = close_external_footprint_with_raster_evidence_shadow(scope=scope, vector_segments=list(reversed(vecs)), raster_bridges=[bridge])
    assert r1 == r2
    assert vecs == snap_v

    # Translation + rotation + uniform scaling equivariance.
    theta, scale, tx, ty = 0.55, 1.5, 80.0, -30.0
    c, s = math.cos(theta), math.sin(theta)

    def _xform(pt: tuple[float, float]) -> tuple[float, float]:
        x, y = pt[0] * scale, pt[1] * scale
        return (c * x - s * y + tx, s * x + c * y + ty)

    x_vecs = [ExternalWallVectorSegment(v.segment_id, _xform(v.start_pt), _xform(v.end_pt), v.source_evidence_ids) for v in vecs]
    x_br = RasterEdgeBridgeEvidence(bridge.bridge_id, _xform(bridge.start_pt), _xform(bridge.end_pt), bridge.render_dpi, bridge.render_sha256, bridge.edge_support_ratio, bridge.mean_contrast, bridge.source_evidence_ids)
    rx = close_external_footprint_with_raster_evidence_shadow(scope=scope, vector_segments=x_vecs, raster_bridges=[x_br])
    assert rx.status is EvidenceResolutionStatus.CANDIDATE
    assert math.isclose(rx.area_pt2 or 0.0, (r1.area_pt2 or 0.0) * (scale * scale), rel_tol=1e-5)
    assert math.isclose(rx.perimeter_pt or 0.0, (r1.perimeter_pt or 0.0) * scale, rel_tol=1e-5)
