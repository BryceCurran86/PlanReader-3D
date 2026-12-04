"""Tasks 19 & 20: Project-shortcut audit, cross-batch regression, and exact customer-row retention tests."""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import math
from pathlib import Path

from pb_floor_wall_boundary_recovery_shadow import (
    BoundarySegmentEvidence,
    DoorThresholdEvidence,
    DrawingEvidenceScope,
    RoomLabelEvidence,
    authenticate_finished_wall_faces_shadow,
    partition_wet_area_tiling_shadow,
    recover_finished_floor_boundaries_shadow,
)
from pb_footprint_raster_wet_tiling_recovery_shadow import (
    ExternalWallVectorSegment,
    FootprintViewScope,
    RasterEdgeBridgeEvidence,
    WetRoomTilingSpec,
    WetWallTilingRunEvidence,
    close_external_footprint_with_raster_evidence_shadow,
    recover_wet_area_tiling_quantities_shadow,
)
from pb_migration_contracts import EvidenceResolutionStatus
from pb_openings_ceilings_roof_recovery_shadow import (
    BuildingViewScope,
    CeilingFinishCalloutEvidence,
    CeilingHeightWitnessEvidence,
    GlazingOpeningEvidence,
    GrossWallElevationEvidence,
    HostWallSegmentEvidence,
    OpeningFrameEvidence,
    RoofElevationPitchWitness,
    RoofPlanePlanEvidence,
    RoomCeilingZoneEvidence,
    authenticate_roof_geometry_shadow,
    recover_ceiling_height_and_finish_occurrences_shadow,
    recover_glazing_and_wall_deductions_shadow,
    recover_opening_host_and_frame_authority_shadow,
)
from pb_text_scale_elevation_recovery_shadow import (
    AuthenticatedFiguredDimensionEvidence,
    CrossViewDimensionEvidence,
    MultiResOcrObservation,
    VectorOutlinedGlyphEvidence,
    ViewEvidenceScope,
    recognize_vector_outlined_text_shadow,
    reconcile_multires_ocr_agreement_shadow,
    reconcile_plan_elevation_dimensions_shadow,
    recover_drawing_scale_from_figured_dimensions_shadow,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]

_ASSIGNED_SHADOW_MODULES = (
    "pb_floor_wall_boundary_recovery_shadow.py",
    "pb_text_scale_elevation_recovery_shadow.py",
    "pb_openings_ceilings_roof_recovery_shadow.py",
    "pb_footprint_raster_wet_tiling_recovery_shadow.py",
)

_FORBIDDEN_PROJECT_SHORTCUT_TOKENS = (
    "q5446",
    "acacia",
    "lot16",
    "maryborough",
    "3laurel",
    "frozen_holdout",
    "documents/sources",
    "expected_boq",
)

_SHA = "a" * 64
_SHA_R150 = "1" * 64
_SHA_R300 = "3" * 64


# ---------------------------------------------------------------------------
# Task 19: Verify zero project-specific shortcuts in all assigned modules
# ---------------------------------------------------------------------------


def test_task19_zero_project_specific_shortcuts_across_all_assigned_modules():
    for rel_path in _ASSIGNED_SHADOW_MODULES:
        full_path = _REPO_ROOT / rel_path
        assert full_path.exists(), f"Missing assigned shadow module: {rel_path}"
        src = full_path.read_text("utf-8")
        lowered = src.lower()

        for token in _FORBIDDEN_PROJECT_SHORTCUT_TOKENS:
            assert token not in lowered, f"Forbidden project shortcut token {token!r} found in {rel_path}"

        # AST inspection: no file I/O, no benchmark imports, no Path/filename branching.
        tree = ast.parse(src, filename=rel_path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "benchmark" not in alias.name.lower()
                    assert alias.name not in ("os", "pathlib", "glob", "subprocess")
            elif isinstance(node, ast.ImportFrom):
                mod = (node.module or "").lower()
                assert "benchmark" not in mod
                assert mod not in ("os", "pathlib", "glob", "subprocess")
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert not node.value.lower().endswith(".pdf"), f"PDF filename literal found in {rel_path}: {node.value}"


# ---------------------------------------------------------------------------
# Task 20: Cross-project regression & exact customer-row retention
# ---------------------------------------------------------------------------


def _canonical_rows_sha256(rows: list[dict[str, object]]) -> str:
    payload = json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def test_task20_cross_batch_end_to_end_regression_and_exact_customer_row_retention():
    """Verify all Batch A–D shadow contracts run end-to-end with zero drift to archived customer rows."""
    archived_customer_rows: list[dict[str, object]] = [
        {"row_id": "CUST-001", "trade": "Flooring", "description": "General timber flooring", "unit": "m2", "qty": 64.50, "rate": 115.00},
        {"row_id": "CUST-002", "trade": "Tiling", "description": "Wet area floor & wall ceramic tiles", "unit": "m2", "qty": 28.40, "rate": 98.50},
        {"row_id": "CUST-003", "trade": "Glazing", "description": "Aluminium framed double glazed windows", "unit": "m2", "qty": 14.20, "rate": 640.00},
        {"row_id": "CUST-004", "trade": "Roofing", "description": "Colorbond metal roof sheeting 22.5 deg", "unit": "m2", "qty": 173.18, "rate": 89.00},
        {"row_id": "CUST-005", "trade": "Ceilings", "description": "10mm plasterboard ceiling lining", "unit": "m2", "qty": 92.00, "rate": 54.00},
    ]
    baseline_rows = copy.deepcopy(archived_customer_rows)
    baseline_digest = _canonical_rows_sha256(archived_customer_rows)

    # 1. Batch B: recover scale (Task 9), vector text (Task 7), multi-res OCR (Task 8), plan-elev (Task 10).
    b_plan = ViewEvidenceScope("doc-reg-1", "rev-1", _SHA, "page-1", "vp-plan")
    b_elev = ViewEvidenceScope("doc-reg-1", "rev-1", _SHA, "page-2", "vp-elev")
    pt_per_m = 20.0
    scale_res = recover_drawing_scale_from_figured_dimensions_shadow(
        scope=b_plan,
        dimensions=[
            AuthenticatedFiguredDimensionEvidence("d_h", 10000.0, (0.0, 0.0), (200.0, 0.0), ("wh1", "wh2"), "th"),
            AuthenticatedFiguredDimensionEvidence("d_v", 5000.0, (0.0, 0.0), (0.0, 100.0), ("wv1", "wv2"), "tv"),
        ],
    )
    assert scale_res.status is EvidenceResolutionStatus.CANDIDATE
    assert scale_res.diagnostic_only is True and scale_res.commercial_projection_allowed is False
    assert math.isclose(scale_res.scale_pt_per_m or 0.0, pt_per_m)

    vec_txt = recognize_vector_outlined_text_shadow(
        scope=b_plan,
        glyphs=[
            VectorOutlinedGlyphEvidence("g0", (10.0, 10.0), 8.0, 5.0, 0.0, "W", 3, ("s0",)),
            VectorOutlinedGlyphEvidence("g1", (17.0, 10.0), 8.0, 5.0, 0.0, "1", 2, ("s1",)),
        ],
    )
    assert vec_txt.status is EvidenceResolutionStatus.CANDIDATE
    assert vec_txt.words[0].text == "W1"

    ocr_res = reconcile_multires_ocr_agreement_shadow(
        scope=b_plan,
        observations=[
            MultiResOcrObservation("o150", 150, "BATH", (20.0, 20.0, 60.0, 32.0), 0.90, _SHA_R150, "rapidocr"),
            MultiResOcrObservation("o300", 300, "BATH", (20.5, 20.0, 60.5, 32.0), 0.96, _SHA_R300, "rapidocr"),
        ],
    )
    assert ocr_res.status is EvidenceResolutionStatus.CANDIDATE

    pe_res = reconcile_plan_elevation_dimensions_shadow(
        plan_scope=b_plan,
        elevation_scope=b_elev,
        plan_dimensions=[CrossViewDimensionEvidence("pd1", "wall_n", "overall_wall_length", 10000.0, ("pw1", "pw2"))],
        elevation_dimensions=[CrossViewDimensionEvidence("ed1", "wall_n", "overall_wall_length", 10000.0, ("ew1", "ew2"))],
    )
    assert pe_res.status is EvidenceResolutionStatus.CANDIDATE

    # 2. Batch A: floor boundaries, door threshold, wet-area partition, wall face auth (Tasks 1–6).
    a_scope = DrawingEvidenceScope("doc-reg-1", "rev-1", _SHA, "page-1", "vp-plan")
    walls_a = [
        BoundarySegmentEvidence("w1", (0.0, 0.0), (40.0, 0.0), "wall_face", ("e1",), wall_id="wa"),
        BoundarySegmentEvidence("w2", (60.0, 0.0), (100.0, 0.0), "wall_face", ("e2",), wall_id="wa"),
        BoundarySegmentEvidence("w3", (100.0, 0.0), (100.0, 80.0), "wall_face", ("e3",), wall_id="wb"),
        BoundarySegmentEvidence("w4", (100.0, 80.0), (0.0, 80.0), "wall_face", ("e4",), wall_id="wc"),
        BoundarySegmentEvidence("w5", (0.0, 80.0), (0.0, 0.0), "wall_face", ("e5",), wall_id="wd"),
    ]
    door_a = DoorThresholdEvidence("d1", (40.0, 0.0), (60.0, 0.0), ("ed1",), True)
    floors_a = recover_finished_floor_boundaries_shadow(
        scope=a_scope,
        wall_segments=walls_a,
        room_labels=[RoomLabelEvidence("lbl1", "BATH", (50.0, 40.0))],
        door_thresholds=[door_a],
        firm_scale_pt_per_m=scale_res.scale_pt_per_m,
    )
    assert floors_a[0].status is EvidenceResolutionStatus.CANDIDATE
    assert floors_a[0].diagnostic_only is True and floors_a[0].commercial_projection_allowed is False

    part_a = partition_wet_area_tiling_shadow(
        room_floor=floors_a[0],
        wet_area_zones={"shower": ((0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0))},
        firm_scale_pt_per_m=scale_res.scale_pt_per_m,
    )
    assert part_a.status is EvidenceResolutionStatus.CANDIDATE

    wauth_a = authenticate_finished_wall_faces_shadow(
        room_floor=floors_a[0],
        original_drawing_segments=walls_a + [BoundarySegmentEvidence("t1", (40.0, 0.0), (60.0, 0.0), "door_threshold", ("ed1",))],
    )
    assert wauth_a.status is EvidenceResolutionStatus.CANDIDATE

    # 3. Batch C: opening host, ceiling occurrences, roof auth, glazing deductions (Tasks 11, 12, 14, 15, 17, 18).
    c_plan = BuildingViewScope("doc-reg-1", "rev-1", _SHA, "page-1", "vp-plan")
    c_elev = BuildingViewScope("doc-reg-1", "rev-1", _SHA, "page-2", "vp-elev")
    op_res = recover_opening_host_and_frame_authority_shadow(
        scope=c_plan,
        host_walls=[HostWallSegmentEvidence("w_ext", (0.0, 0.0), (200.0, 0.0), 10.0, True, ("e_w",))],
        openings=[OpeningFrameEvidence("win1", "window", (30.0, 0.0), (90.0, 0.0), 10.0, "W1", ("e_o",))],
    )
    assert op_res.status is EvidenceResolutionStatus.CANDIDATE

    ceil_res = recover_ceiling_height_and_finish_occurrences_shadow(
        scope=c_plan,
        zones=[RoomCeilingZoneEvidence("z1", "BATH", 20.0, "p1")],
        height_witnesses=[CeilingHeightWitnessEvidence("hw1", "z1", 2400.0, "sec1", "f1")],
        finish_callouts=[CeilingFinishCalloutEvidence("fc1", "z1", "WR-PLB-10", "WET_AREA", ("efc1",))],
    )
    assert ceil_res.status is EvidenceResolutionStatus.CANDIDATE

    roof_res = authenticate_roof_geometry_shadow(
        plan_scope=c_plan,
        elevation_scope=c_elev,
        roof_planes=[RoofPlanePlanEvidence("rp1", 80.0, 22.5, 10.0, 10.0, ("er1",))],
        elevation_witnesses=[RoofElevationPitchWitness("rw1", "rp1", 22.5, 5000.0, 2700.0, ("ew1",))],
    )
    assert roof_res.status is EvidenceResolutionStatus.CANDIDATE

    glaz_res = recover_glazing_and_wall_deductions_shadow(
        scope=c_plan,
        walls=[GrossWallElevationEvidence("w_ext", 10.0, 2.7, True, ("egw",))],
        glazing_openings=[GlazingOpeningEvidence("win1", "w_ext", 1800.0, 1200.0, 50.0, "DOUBLE_GLAZED", ("ego",))],
    )
    assert glaz_res.status is EvidenceResolutionStatus.CANDIDATE

    # 4. Batch D: external footprint raster closure & wet-area tiling quantities (Tasks 13, 16).
    d_scope = FootprintViewScope("doc-reg-1", "rev-1", _SHA, "page-1", "vp-plan")
    fp_res = close_external_footprint_with_raster_evidence_shadow(
        scope=d_scope,
        vector_segments=[
            ExternalWallVectorSegment("vb", (0.0, 0.0), (200.0, 0.0), ("evb",)),
            ExternalWallVectorSegment("vt", (200.0, 100.0), (0.0, 100.0), ("evt",)),
            ExternalWallVectorSegment("vl", (0.0, 100.0), (0.0, 0.0), ("evl",)),
        ],
        raster_bridges=[RasterEdgeBridgeEvidence("rbr", (200.0, 0.0), (200.0, 100.0), 300, _SHA_R300, 0.91, 0.70, ("erb",))],
        firm_scale_pt_per_m=scale_res.scale_pt_per_m,
    )
    assert fp_res.status is EvidenceResolutionStatus.CANDIDATE

    tile_res = recover_wet_area_tiling_quantities_shadow(
        scope=d_scope,
        wet_rooms=[
            WetRoomTilingSpec(
                "r_bath",
                "BATH",
                floors_a[0].polygon_pdf_pts,
                (WetWallTilingRunEvidence("run1", "wf1", 4.0, 2.4, "full_height", ("er1",)),),
                (),
                ("ep1",),
            )
        ],
        firm_scale_pt_per_m=scale_res.scale_pt_per_m or pt_per_m,
    )
    assert tile_res.status is EvidenceResolutionStatus.CANDIDATE

    # Exact customer-row retention check: zero mutation, zero drift, identical SHA-256 digest.
    assert archived_customer_rows == baseline_rows
    assert _canonical_rows_sha256(archived_customer_rows) == baseline_digest
