"""Tests for pb_vr_source_plan_scene_builder (Tasks 3-7, 9-16, 18, 26)."""
from __future__ import annotations

import copy
import math

import pytest

from pb_vr_source_plan_scene_builder import (
    ExtractedSourcePlanGeometry,
    SourceOpeningCandidate,
    SourceRoomPolygon,
    SourceWallSegment,
    build_editable_vr_design_copy,
    consolidate_wall_segments,
    export_source_plan_review_scene,
    simplify_polygon_ring,
    triangulate_polygon_2d,
)


def _poly_area(pts):
    return abs(
        sum(
            pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
            for i in range(len(pts))
        )
    ) * 0.5


def test_consolidate_merges_collinear_fragments_and_preserves_doorway_gaps():
    segs = [
        SourceWallSegment("w1", "internal", (0.0, 0.0), (1.5, 0.0), 0.11, (10,)),
        SourceWallSegment("w2", "internal", (1.52, 0.01), (3.0, 0.0), 0.12, (11, 12)),
        # 0.90m doorway gap — MUST NOT be bridged!
        SourceWallSegment("w3", "internal", (3.90, 0.0), (6.0, 0.0), 0.11, (13,)),
        # Different role at same line — MUST NOT merge with internal!
        SourceWallSegment("w4", "party_wall", (0.0, 0.0), (1.5, 0.0), 0.19, (20,)),
    ]
    merged = consolidate_wall_segments(segs)
    internals = [w for w in merged if w.role == "internal"]
    parties = [w for w in merged if w.role == "party_wall"]

    assert len(internals) == 2
    assert len(parties) == 1
    first = min(internals, key=lambda w: w.start_m[0])
    second = max(internals, key=lambda w: w.start_m[0])
    assert math.isclose(first.length_m, 3.0, abs_tol=0.02)
    assert first.native_path_ids == (10, 11, 12)
    assert math.isclose(second.length_m, 2.1, abs_tol=0.02)
    assert second.native_path_ids == (13,)


def test_irregular_concave_l_shaped_room_simplification_and_triangulation():
    # L-shaped room with extra collinear vertices along straight walls.
    raw_l = [
        (0.0, 0.0),
        (2.0, 0.0),  # collinear intermediate
        (4.0, 0.0),
        (4.0, 2.0),
        (2.0, 2.0),
        (2.0, 5.0),
        (0.0, 5.0),
        (0.0, 2.5),  # collinear intermediate
    ]
    simplified = simplify_polygon_ring(raw_l)
    assert len(simplified) == 6
    expected_area = 4.0 * 2.0 + 2.0 * 3.0  # 14.0 m2
    assert math.isclose(_poly_area(simplified), expected_area, abs_tol=1e-4)

    tris = triangulate_polygon_2d(simplified)
    assert len(tris) == 4  # n - 2 triangles for 6-gon
    tri_area = sum(_poly_area(t) for t in tris)
    assert math.isclose(tri_area, expected_area, abs_tol=1e-4)


def test_review_scene_is_immutable_and_design_copy_is_explicitly_separated():
    sha = "a" * 64
    l_room = ((0.0, 0.0), (4.0, 0.0), (4.0, 2.0), (2.0, 2.0), (2.0, 5.0), (0.0, 5.0))
    walls = (
        SourceWallSegment("exterior-wall-001", "exterior", (0.0, 0.0), (4.0, 0.0), 0.14, (1, 2)),
        SourceWallSegment("party_wall-wall-002", "party_wall", (4.0, 0.0), (4.0, 5.0), 0.19, (3,)),
        SourceWallSegment("internal-wall-003", "internal", (0.0, 2.0), (4.0, 2.0), 0.11, (4, 5)),
    )
    openings = (
        SourceOpeningCandidate("op-window-001", "window", "window", (2.0, 0.0), 1.2, True),
        SourceOpeningCandidate(
            "op-robe_slider-002",
            "door",
            "robe_slider",
            (2.0, 2.0),
            1.5,
            True,
            topology_only=True,
            physical_opening_authenticated=False,
            door_mechanism="sliding",
        ),
    )
    rooms = (
        SourceRoomPolygon(
            room_id="room-001",
            polygon_m=l_room,
            area_m2=14.0,
            bbox_m=(0.0, 0.0, 4.0, 5.0),
            triangles_m=triangulate_polygon_2d(l_room),
            label="LIVING",
        ),
    )
    extracted = ExtractedSourcePlanGeometry(
        source_sha256=sha,
        file_name="Plan.pdf",
        page_index=2,
        scale_ratio=100.0,
        m_per_pt=0.03527778,
        origin_pdf_pts=(0.0, 0.0),
        footprint_extent_m=(4.0, 5.0),
        walls=walls,
        openings=openings,
        rooms=rooms,
    )

    review = export_source_plan_review_scene(extracted, workspace_id=7, document_id=11, project_id="PROJ-7")
    review_before = copy.deepcopy(review)

    # Review scene must stay read-only, non-commercial, and never invent heights.
    assert review["readOnly"] is True
    assert review["commercialQuantityPublicationAllowed"] is False
    assert len(review["objects"]) == 3
    assert all(o["renderState"] == "review" and o["canEdit"] is False for o in review["objects"])
    assert all(o["geometry"]["kind"] == "wallLine" and "heightM" not in o["dimensions"] for o in review["objects"])

    # Invalid/missing nominal height must fail closed.
    with pytest.raises(ValueError, match="nominal_wall_height"):
        build_editable_vr_design_copy(review, extracted, user_confirmed_nominal_wall_height_m=0.0)

    # Explicit user-confirmed local editable design copy.
    design = build_editable_vr_design_copy(
        review,
        extracted,
        user_confirmed_nominal_wall_height_m=2.7,
        user_confirmed_nominal_ceiling_height_m=2.7,
    )
    # Immutable review scene untouched!
    assert review == review_before
    assert design["format"] == "planreader-local-vr-review"
    assert design["previewOnly"] is True
    assert design["commercialPublicationAllowed"] is False
    assert design["designCopyNotice"] == "USER_CONFIRMED_LOCAL_DESIGN_COPY_NOT_SOURCE_AUTHORITY"
    assert len(design["geometry"]["walls"]) == 3
    assert len(design["geometry"]["ceilings"]) == 1
    assert len(design["geometry"]["ceilings"][0]["polygon"]) == 6
    assert len(design["slabs"]) == 1
    total_hosted_openings = sum(len(w["openings"]) for w in design["geometry"]["walls"])
    assert total_hosted_openings == 2
