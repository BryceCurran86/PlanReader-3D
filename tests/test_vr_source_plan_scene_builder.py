"""Tests for pb_vr_source_plan_scene_builder (Tasks 3-7, 9-16, 18, 26)."""
from __future__ import annotations

import copy
import hashlib
import math

import fitz
import pytest

from pb_vr_source_plan_scene_builder import (
    DocumentedVerticalEvidence,
    ExtractedSourcePlanGeometry,
    RejectedRoomDiagnostic,
    SourceOpeningCandidate,
    SourceRoomPolygon,
    SourceWallSegment,
    bridge_opening_wall_gaps,
    build_editable_vr_design_copy,
    consolidate_wall_segments,
    discover_floor_plan_page_index,
    export_source_plan_review_scene,
    extract_documented_vertical_evidence,
    render_source_plan_overlay_png,
    simplify_polygon_ring,
    triangulate_polygon_2d,
)
from pb_canonical_source_trace_runtime import trace_canonical_source_page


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


def test_canonical_identity_and_native_frame_survive_review_to_design(tmp_path):
    path = tmp_path / "canonical-plan.pdf"
    with fitz.open() as document:
        page = document.new_page(width=500, height=400)
        page.insert_text((30, 30), "GROUND FLOOR PLAN")
        for rect in (
            fitz.Rect(70, 70, 430, 82),
            fitz.Rect(70, 318, 430, 330),
            fitz.Rect(70, 70, 82, 330),
            fitz.Rect(418, 70, 430, 330),
        ):
            page.draw_rect(rect, color=(0, 0, 0), fill=(0, 0, 0))
        document.save(path)
    source_bytes = path.read_bytes()
    source_sha256 = hashlib.sha256(source_bytes).hexdigest()
    trace = trace_canonical_source_page(
        path,
        0,
        expected_source_sha256=source_sha256,
        include_preview_png=False,
    )
    extracted = ExtractedSourcePlanGeometry(
        source_sha256=source_sha256,
        file_name=path.name,
        page_index=0,
        scale_ratio=100.0,
        m_per_pt=0.03527778,
        origin_pdf_pts=(0.0, 0.0),
        footprint_extent_m=(4.0, 5.0),
        walls=(),
        openings=(),
        rooms=(),
        trace_summary=trace.summary,
    )

    review = export_source_plan_review_scene(extracted)
    contract = review["canonicalSourceTrace"]
    assert contract["traceModelId"] == trace.trace_model_id
    assert contract["nativePageFrame"] == trace.model["native_page_frame"]
    assert contract["physicalGeometryAuthenticated"] is False
    assert contract["measurementAuthorized"] is False
    assert contract["commercialPublicationAllowed"] is False

    design = build_editable_vr_design_copy(
        review,
        extracted,
        user_confirmed_nominal_wall_height_m=2.7,
    )
    assert design["source"]["canonicalSourceTrace"] == contract

    forged = copy.deepcopy(review)
    forged["canonicalSourceTrace"]["traceModelId"] = "forged"
    with pytest.raises(ValueError, match="canonical_scene_source_contract_mismatch"):
        build_editable_vr_design_copy(
            forged,
            extracted,
            user_confirmed_nominal_wall_height_m=2.7,
        )


def test_documented_vertical_evidence_extraction_and_fail_closed_conflict():
    doc = fitz.open()
    p1 = doc.new_page(width=400, height=400)
    p1.insert_text((20, 40), "ELEVATION NORTH\nFSL 68560\nTP 71150\nJL 70660\n22.5° PITCH\n125MM SLAB")
    raw = doc.tobytes()
    doc.close()

    ve = extract_documented_vertical_evidence(raw)
    assert math.isclose(ve.wall_height_m, 2.59, abs_tol=1e-4)
    assert ve.wall_height_authority == "tp_fsl_nominal"
    assert ve.nominal_ceiling_height_m == 2.59
    assert ve.ceiling_height_m is None
    assert math.isclose(ve.door_head_height_m, 2.10, abs_tol=1e-4)
    assert math.isclose(ve.roof_pitch_deg, 22.5, abs_tol=1e-4)
    assert ve.slab_thickness_mm == 125

    # Conflicting heights across two pages MUST fail closed to None / unknown_height.
    doc2 = fitz.open()
    a = doc2.new_page(width=400, height=400)
    a.insert_text((20, 40), "2700 CEILING HEIGHT")
    b = doc2.new_page(width=400, height=400)
    b.insert_text((20, 40), "2400 CEILING HEIGHT")
    raw2 = doc2.tobytes()
    doc2.close()

    ve2 = extract_documented_vertical_evidence(raw2)
    assert ve2.wall_height_m is None
    assert ve2.wall_height_authority == "unknown_height"


def test_bridge_opening_wall_gaps_creates_host_only_for_traced_openings():
    walls = (
        SourceWallSegment("int-1", "internal", (0.0, 2.0), (1.5, 2.0), 0.11, (10,)),
        SourceWallSegment("int-2", "internal", (2.4, 2.0), (4.0, 2.0), 0.11, (11,)),
        # Untraced 1.0m gap on y=5.0 — MUST NOT be bridged!
        SourceWallSegment("int-3", "internal", (0.0, 5.0), (1.5, 5.0), 0.11, (20,)),
        SourceWallSegment("int-4", "internal", (2.5, 5.0), (4.0, 5.0), 0.11, (21,)),
    )
    openings = (
        SourceOpeningCandidate("op-door-1", "door", "internal_swing", (1.95, 2.0), 0.88, True, door_mechanism="swing"),
    )
    bridged = bridge_opening_wall_gaps(walls, openings)
    assert len(bridged) == 3
    y2_walls = [w for w in bridged if math.isclose(w.start_m[1], 2.0, abs_tol=0.05)]
    y5_walls = [w for w in bridged if math.isclose(w.start_m[1], 5.0, abs_tol=0.05)]
    assert len(y2_walls) == 1
    assert math.isclose(y2_walls[0].length_m, 4.0, abs_tol=0.02)
    assert y2_walls[0].native_path_ids == (10, 11)
    assert len(y5_walls) == 2  # untraced gap preserved


def test_discover_floor_plan_page_index_and_source_height_design_copy(tmp_path):
    pdf_file = tmp_path / "multi_sheet.pdf"
    doc = fitz.open()
    p0 = doc.new_page(width=400, height=400)
    p0.insert_text((20, 40), "COVER SHEET PROJECT NOTES")
    p1 = doc.new_page(width=400, height=400)
    p1.insert_text((20, 40), "FLOOR PLAN 1:100\nKITCHEN LIVING BED BATH GARAGE LAUNDRY")
    shape = p1.new_shape()
    for i in range(60):
        shape.draw_line((10 + i * 3, 100), (10 + i * 3, 250))
    shape.finish(color=(0, 0, 0), width=1)
    shape.commit()
    doc.save(pdf_file)
    doc.close()

    assert discover_floor_plan_page_index(pdf_file) == 1

    # When vertical evidence carries a documented wall height, design copy uses it without nominal override.
    sha = "b" * 64
    ve = DocumentedVerticalEvidence(
        wall_height_m=2.59,
        wall_height_authority="section_derived",
        wall_height_witness="p4:TP-FSL=2.590m",
        door_head_height_m=2.10,
        roof_pitch_deg=22.5,
        slab_thickness_mm=125,
    )
    wall = SourceWallSegment("ext-1", "exterior", (0.0, 0.0), (5.0, 0.0), 0.14, (1,), height_m=2.59, height_authority="section_derived")
    opening = SourceOpeningCandidate("op-1", "door", "external_swing", (2.5, 0.0), 0.9, True, door_mechanism="swing")
    extracted = ExtractedSourcePlanGeometry(
        source_sha256=sha,
        file_name="multi_sheet.pdf",
        page_index=1,
        scale_ratio=100.0,
        m_per_pt=0.03527778,
        origin_pdf_pts=(0.0, 0.0),
        footprint_extent_m=(5.0, 4.0),
        walls=(wall,),
        openings=(opening,),
        rooms=(),
        vertical_evidence=ve,
    )
    review = export_source_plan_review_scene(extracted)
    assert review["objects"][0]["geometry"]["kind"] == "wallFace"
    assert math.isclose(review["objects"][0]["geometry"]["heightM"], 2.59, abs_tol=1e-4)

    design = build_editable_vr_design_copy(review, extracted)
    assert design["nominalAssumptions"]["sourceHeightAuthenticated"] is True
    assert design["geometry"]["walls"][0]["heightM"] == 2.59
    assert design["geometry"]["walls"][0]["openings"][0]["heightM"] == 2.10
    assert design["geometry"]["walls"][0]["openings"][0]["doorSwingUnverified"] is True
    assert design["shell"]["roof"] == "gable"
    assert design["shell"]["pitchDeg"] == 22.5
    assert design["slabs"][0]["thicknessMm"] == 125


def test_hole_aware_triangulation_excludes_interior_holes_and_preserves_net_area():
    # 10m x 10m room (100 m2) with a 2m x 2m structural island hole (4 m2) -> net area = 96 m2.
    outer = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))
    hole = ((4.0, 4.0), (6.0, 4.0), (6.0, 6.0), (4.0, 6.0))
    tris = triangulate_polygon_2d(outer, holes=(hole,))
    assert len(tris) >= 8
    tri_area = sum(_poly_area(t) for t in tris)
    assert math.isclose(tri_area, 96.0, abs_tol=1e-3)
    # No triangle centroid may fall strictly inside the excluded hole!
    for a, b, c in tris:
        cx = (a[0] + b[0] + c[0]) / 3.0
        cy = (a[1] + b[1] + c[1]) / 3.0
        assert not (4.01 < cx < 5.99 and 4.01 < cy < 5.99)


def test_inventory_tracks_rejected_rooms_exterior_covered_and_overlay_png(tmp_path):
    pdf_file = tmp_path / "plan.pdf"
    doc = fitz.open()
    doc.new_page(width=400, height=400)
    doc.save(pdf_file)
    doc.close()

    r_int = SourceRoomPolygon(
        "room-001", ((0.0, 0.0), (4.0, 0.0), (4.0, 3.0), (0.0, 3.0)), 12.0,
        (0.0, 0.0, 4.0, 3.0), triangulate_polygon_2d(((0.0, 0.0), (4.0, 0.0), (4.0, 3.0), (0.0, 3.0))),
        label="LIVING", space_class="internal",
    )
    r_alf = SourceRoomPolygon(
        "room-002", ((4.0, 0.0), (7.0, 0.0), (7.0, 3.0), (4.0, 3.0)), 9.0,
        (4.0, 0.0, 7.0, 3.0), triangulate_polygon_2d(((4.0, 0.0), (7.0, 0.0), (7.0, 3.0), (4.0, 3.0))),
        label="ALFRESCO", space_class="exterior_covered",
    )
    rej = RejectedRoomDiagnostic(3, "ring-3", 0.12, "below_min_room_area", "area_m2=0.12 < 0.4")
    extracted = ExtractedSourcePlanGeometry(
        source_sha256="c" * 64,
        file_name="plan.pdf",
        page_index=0,
        scale_ratio=100.0,
        m_per_pt=0.03527778,
        origin_pdf_pts=(20.0, 20.0),
        footprint_extent_m=(7.0, 3.0),
        walls=(SourceWallSegment("ext-1", "exterior", (0.0, 0.0), (7.0, 0.0), 0.14, (1,)),),
        openings=(),
        rooms=(r_int, r_alf),
        rejected_rooms=(rej,),
    )
    inv = extracted.inventory_summary()
    assert inv["internal_room_area_m2"] == 12.0
    assert inv["exterior_covered_area_m2"] == 9.0
    assert inv["rejected_room_count"] == 1
    assert inv["rejected_room_reasons"] == {"below_min_room_area": 1}

    png_out = render_source_plan_overlay_png(pdf_file, extracted, tmp_path / "overlay.png", dpi=72)
    assert png_out.is_file() and png_out.stat().st_size > 100


def test_detect_printed_scale_ignores_shower_fall_ratios():
    from pb_vr_source_plan_scene_builder import _detect_printed_scale_ratio

    doc = fitz.open()
    page = doc.new_page(width=400, height=400)
    page.insert_text((20, 40), "SHOWER MAX 1:80 FALL\nFLOOR PLAN\nSCALE 1 : 100 @A3")
    assert _detect_printed_scale_ratio(page) == 100.0

    page2 = doc.new_page(width=400, height=400)
    page2.insert_text((20, 40), "MAX 1:80 FALL\n1:100")
    assert _detect_printed_scale_ratio(page2) == 100.0
    doc.close()


def test_bridge_opening_wall_gaps_handles_corner_and_alcove_doorways():
    # Case 2 (corner-adjacent): horizontal stub x=[0..2.0] + doorway [2.0..2.9] + vertical wall at x=2.95.
    stub = SourceWallSegment("w-stub", "internal", (0.0, 3.0), (2.0, 3.0), 0.116, (1,))
    perp_r = SourceWallSegment("w-perp-r", "internal", (2.95, 0.0), (2.95, 6.0), 0.116, (2,))
    corner_door = SourceOpeningCandidate("op-corner", "door", "internal_swing", (2.45, 3.0), 0.90, True, door_mechanism="swing")
    bridged = bridge_opening_wall_gaps([stub, perp_r], [corner_door])
    h_walls = [w for w in bridged if abs(w.end_m[1] - w.start_m[1]) < 0.01]
    assert len(h_walls) == 1
    assert h_walls[0].end_m[0] >= 2.95

    # Case 3 (alcove/portal): no collinear stub, perpendicular walls at x=0.0 and x=1.5 framing a robe slider.
    perp_l = SourceWallSegment("w-perp-l", "internal", (0.0, 0.0), (0.0, 4.0), 0.116, (3,))
    perp_m = SourceWallSegment("w-perp-m", "internal", (1.5, 0.0), (1.5, 4.0), 0.116, (4,))
    alcove_door = SourceOpeningCandidate("op-robe", "door", "robe_slider", (0.75, 2.0), 1.40, True, door_mechanism="sliding")
    bridged_alcove = bridge_opening_wall_gaps([perp_l, perp_m], [alcove_door])
    portal = [w for w in bridged_alcove if w.wall_id == "portal-header-op-robe"]
    assert len(portal) == 1
    assert portal[0].length_m >= 1.45


def test_sliding_door_pocket_revalidated_against_later_neighbor_opening():
    from pb_vr_source_plan_scene_builder import _project_openings_onto_walls

    wall = SourceWallSegment("w1", "internal", (0.0, 0.0), (3.0, 0.0), 0.116, (1,))
    # Cavity slider at x=2.2 (width=0.9 -> 1.75..2.65) placed first has left pocket (0.85..1.75) clear;
    # later swing door at x=0.6 (width=1.0 -> 0.1..1.1) encroaches into that pocket -> must demote safely.
    cavity = SourceOpeningCandidate("op-cs", "door", "cavity_slider", (2.2, 0.0), 0.9, True, door_mechanism="cavity")
    swing = SourceOpeningCandidate("op-sw", "door", "internal_swing", (0.6, 0.0), 1.0, True, door_mechanism="swing")
    hosted = _project_openings_onto_walls([wall], [cavity, swing], wall_height_m=2.59)
    ops = {op["openingId"]: op for op in hosted["w1"]}
    assert ops["op-cs"]["doorMechanism"] == "cavity"
    assert ops["op-cs"]["doorMotionUnverified"] is True
    assert ops["op-sw"]["doorMechanism"] == "swing"


@pytest.mark.parametrize("mechanism,width", [("cavity", 0.8), ("sliding", 1.6)])
def test_source_non_swing_door_preserves_type_when_no_track_fits(mechanism, width):
    from pb_vr_source_plan_scene_builder import _project_openings_onto_walls

    wall = SourceWallSegment("w1", "internal", (0.0, 0.0), (width + 0.4, 0.0), 0.116, (1,))
    opening = SourceOpeningCandidate("door", "door", "source", ((width + 0.4) / 2, 0.0),
                                     width, True, door_mechanism=mechanism)
    row = _project_openings_onto_walls([wall], [opening], wall_height_m=2.59)["w1"][0]
    assert row["doorMechanism"] == mechanism
    assert row["doorMotionUnverified"] is True
    assert "doorSwingUnverified" not in row


def test_unverified_slider_reaches_review_design_without_publication_authority():
    wall = SourceWallSegment("wall", "internal", (0.0, 0.0), (1.2, 0.0), 0.116, (1,))
    opening = SourceOpeningCandidate("door", "door", "cavity_slider", (0.6, 0.0), 0.8, True,
                                     door_mechanism="cavity")
    extracted = ExtractedSourcePlanGeometry(
        source_sha256="b" * 64, file_name="synthetic.pdf", page_index=0,
        scale_ratio=100.0, m_per_pt=0.03527778, origin_pdf_pts=(0.0, 0.0),
        footprint_extent_m=(1.2, 1.0), walls=(wall,), openings=(opening,), rooms=(),
    )
    review = export_source_plan_review_scene(extracted, workspace_id=7, document_id=11, project_id="test")
    design = build_editable_vr_design_copy(review, extracted, user_confirmed_nominal_wall_height_m=2.7)
    row = design["geometry"]["walls"][0]["openings"][0]
    assert row["doorMechanism"] == "cavity" and row["doorMotionUnverified"] is True
    assert design["previewOnly"] is True and design["commercialPublicationAllowed"] is False


def test_source_openings_without_swing_handing_do_not_invent_swing():
    from pb_vr_source_plan_scene_builder import _project_openings_onto_walls

    wall = SourceWallSegment("w1", "internal", (0.0, 0.0), (12.0, 0.0), 0.116, (1,))
    openings = [
        SourceOpeningCandidate("unknown", "door", "unknown", (1.0, 0.0), 0.8, True),
        SourceOpeningCandidate("swing", "door", "internal_swing", (3.0, 0.0), 0.8, True, door_mechanism="swing"),
        SourceOpeningCandidate("sliding", "door", "robe_slider", (5.0, 0.0), 0.8, True, door_mechanism="sliding"),
        SourceOpeningCandidate("passage", "passage", "internal_passage", (9.0, 0.0), 0.8, True),
    ]

    hosted = _project_openings_onto_walls([wall], openings, wall_height_m=2.59)
    ops = {op["openingId"]: op for op in hosted["w1"]}
    assert all(op["widthUnverified"] is True for op in ops.values())
    assert ops["unknown"]["doorSwingUnverified"] is True
    assert ops["swing"]["doorMechanism"] == "swing"
    assert ops["swing"]["doorSwingUnverified"] is True
    assert ops["sliding"]["doorMechanism"] == "sliding"
    assert "doorSwingUnverified" not in ops["sliding"]
    assert "doorSwingUnverified" not in ops["passage"]


def test_source_garage_mechanism_survives_short_wall_height():
    from pb_vr_source_plan_scene_builder import _project_openings_onto_walls

    wall = SourceWallSegment("w1", "external", (0.0, 0.0), (5.0, 0.0), 0.14, (1,))
    garage = SourceOpeningCandidate("g", "door", "garage", (2.5, 0.0), 2.4, True, door_mechanism="garage")
    hosted = _project_openings_onto_walls([wall], [garage], wall_height_m=2.0)
    assert hosted["w1"][0]["doorMechanism"] == "garage"
    assert hosted["w1"][0]["heightUnverified"] is True


def test_raster_underlay_extractor_recovers_walls_l_corner_and_closed_room_with_hole(tmp_path):
    import cv2
    import numpy as np

    from pb_vr_source_plan_scene_builder import _extract_raster_underlay_walls_and_rooms

    # Build a synthetic 1:100 raster floor plan PNG (800x600 px at 150 dpi) with:
    # - Thick black exterior walls forming a 10m x 7m rectangle with a pillarless L-corner opening (thin track lines)
    # - A thick black interior pillar/hole inside the room
    img = np.full((600, 800), 255, dtype=np.uint8)
    # Outer thick walls (10px thick) on top (x=100..550), left (y=100..450), bottom (x=100..650), right (y=240..450)
    cv2.rectangle(img, (100, 100), (550, 110), 0, -1)
    cv2.rectangle(img, (100, 100), (110, 450), 0, -1)
    cv2.rectangle(img, (100, 440), (650, 450), 0, -1)
    cv2.rectangle(img, (640, 240), (650, 450), 0, -1)
    # Thin straight L-corner stacker tracks connecting (550, 105) -> (645, 105) -> (645, 240)
    cv2.line(img, (550, 105), (645, 105), 40, 2)
    cv2.line(img, (645, 105), (645, 240), 40, 2)
    # Interior hollow structural core/island (4 walls enclosing a 1.5m x 1.5m shaft)
    cv2.rectangle(img, (300, 220), (400, 230), 0, -1)
    cv2.rectangle(img, (300, 310), (400, 320), 0, -1)
    cv2.rectangle(img, (300, 220), (310, 320), 0, -1)
    cv2.rectangle(img, (390, 220), (400, 320), 0, -1)

    png_path = tmp_path / "raster_plan.png"
    cv2.imwrite(str(png_path), img)
    doc = fitz.open()
    page = doc.new_page(width=400, height=300)
    page.insert_image(fitz.Rect(0, 0, 400, 300), filename=str(png_path))
    m_per_pt = (25.4 / 72.0) * 100.0 / 1000.0
    _origin, _ext, walls, openings, rooms, _rej = _extract_raster_underlay_walls_and_rooms(
        page, [], m_per_pt=m_per_pt, dpi=150
    )
    doc.close()
    assert len(walls) >= 8
    assert len(openings) >= 2
    outer_rooms = [r for r in rooms if r.area_m2 > 30.0]
    assert len(outer_rooms) == 1
    assert len(outer_rooms[0].interior_holes_m) == 1
    assert len(outer_rooms[0].triangles_m) >= 6


def test_export_pdf_to_vr_house_cli_and_create_only_guard(tmp_path):
    # Build a synthetic vector + text floor plan PDF that triggers the raster or vector path cleanly.
    import cv2
    import numpy as np

    from tools.export_pdf_to_vr_house import main as cli_main

    img = np.full((600, 800), 255, dtype=np.uint8)
    cv2.rectangle(img, (120, 120), (620, 130), 0, -1)
    cv2.rectangle(img, (120, 120), (130, 440), 0, -1)
    cv2.rectangle(img, (120, 430), (620, 440), 0, -1)
    cv2.rectangle(img, (610, 120), (620, 440), 0, -1)
    png_path = tmp_path / "house.png"
    cv2.imwrite(str(png_path), img)

    pdf_path = tmp_path / "house_plan.pdf"
    doc = fitz.open()
    p1 = doc.new_page(width=400, height=300)
    p1.insert_image(fitz.Rect(0, 0, 400, 300), filename=str(png_path))
    p1.insert_text((20, 20), "FLOOR PLAN  SCALE 1:100  LIVING  BED  KITCHEN  BATH")
    p2 = doc.new_page(width=400, height=300)
    p2.insert_text((20, 40), "ELEVATION\nFSL 10000\nTP 12590\nJL 12100")
    doc.save(pdf_path)
    doc.close()

    out_dir = tmp_path / "out_vr"
    rc = cli_main(["--pdf", str(pdf_path), "--out-dir", str(out_dir), "--dpi", "72"])
    assert rc == 0
    assert (out_dir / "review_scene.json").is_file()
    assert (out_dir / "editable_design_copy.json").is_file()
    assert (out_dir / "actual_plan_overlay.png").is_file()
    assert (out_dir / "inventory_summary.json").is_file()

    # Second run against the same directory MUST fail closed (create-only overwrite protection).
    with pytest.raises((FileExistsError, SystemExit)):
        cli_main(["--pdf", str(pdf_path), "--out-dir", str(out_dir), "--dpi", "72"])


def test_exterior_covered_rooms_excluded_from_internal_vr_ceilings():
    r_int = SourceRoomPolygon(
        "room-001", ((0.0, 0.0), (5.0, 0.0), (5.0, 4.0), (0.0, 4.0)), 20.0,
        (0.0, 0.0, 5.0, 4.0), triangulate_polygon_2d(((0.0, 0.0), (5.0, 0.0), (5.0, 4.0), (0.0, 4.0))),
        label="LIVING", space_class="internal",
    )
    r_ext = SourceRoomPolygon(
        "room-002", ((5.0, 0.0), (9.0, 0.0), (9.0, 4.0), (5.0, 4.0)), 16.0,
        (5.0, 0.0, 9.0, 4.0), triangulate_polygon_2d(((5.0, 0.0), (9.0, 0.0), (9.0, 4.0), (5.0, 4.0))),
        label="ALFRESCO", space_class="exterior_covered",
    )
    extracted = ExtractedSourcePlanGeometry(
        source_sha256="e" * 64,
        file_name="plan.pdf",
        page_index=0,
        scale_ratio=100.0,
        m_per_pt=0.03527778,
        origin_pdf_pts=(0.0, 0.0),
        footprint_extent_m=(9.0, 4.0),
        walls=(SourceWallSegment("ext-1", "exterior", (0.0, 0.0), (9.0, 0.0), 0.14, (1,)),),
        openings=(),
        rooms=(r_int, r_ext),
    )
    review = export_source_plan_review_scene(extracted)
    design = build_editable_vr_design_copy(review, extracted, user_confirmed_nominal_wall_height_m=2.7)
    assert len(design["geometry"]["ceilings"]) == 1
    assert design["geometry"]["ceilings"][0]["proposalId"] == "design-ceiling-room-001"
    assert design["nominalAssumptions"]["exteriorCoveredRoomCount"] == 1
    assert design["nominalAssumptions"]["exteriorCoveredAreaM2"] == 16.0


def test_corroborate_unresolved_gaps_strictly_matches_aligned_door_marks_only():
    from types import SimpleNamespace

    from pb_vr_source_plan_scene_builder import (
        _corroborate_unresolved_gaps_with_door_marks,
    )

    m_per_pt = (25.4 / 72.0) * 100.0 / 1000.0  # ~0.03528 m/pt -> 25 pt = 0.88 m
    # Gap 1: horizontal 0.88m doorway at y=100..102, x=200..225 with aligned swing arc [200, 102.5, 225, 127.5] -> MATCH.
    g_match = SimpleNamespace(horizontal=True, band=(100.0, 102.0), lo=200.0, hi=225.0)
    # Gap 2: open archway 1.0m at y=100..102, x=300..328 with no nearby door mark -> NO MATCH.
    g_open = SimpleNamespace(horizontal=True, band=(100.0, 102.0), lo=300.0, hi=328.0)
    # Gap 3: perpendicular corner gap at x=225..227, y=70..98 near swing arc [200, 102.5, 225, 127.5] (0 parallel overlap) -> NO MATCH.
    g_corner = SimpleNamespace(horizontal=False, band=(225.0, 227.0), lo=70.0, hi=98.0)
    marks = [{"kind": "native_swing_arc_leaf", "bounds_pdf_pts": [200.0, 102.5, 225.0, 127.5]}]
    rects, ops = _corroborate_unresolved_gaps_with_door_marks([g_match, g_open, g_corner], marks, m_per_pt=m_per_pt)
    assert len(rects) == 1
    assert len(ops) == 1
    assert ops[0][1] == "native_swing_arc_leaf"


def test_raster_extractor_ignores_light_grey_ceiling_note_line_across_room(tmp_path):
    import cv2
    import numpy as np

    from pb_vr_source_plan_scene_builder import _extract_raster_underlay_walls_and_rooms

    img = np.full((600, 800), 255, dtype=np.uint8)
    # Closed 8m x 5m bedroom with thick black walls.
    cv2.rectangle(img, (100, 100), (600, 110), 0, -1)
    cv2.rectangle(img, (100, 100), (110, 420), 0, -1)
    cv2.rectangle(img, (100, 410), (600, 420), 0, -1)
    cv2.rectangle(img, (590, 100), (600, 420), 0, -1)
    # Add a short stub wall on the left at y=250 plus a light-grey (200) raked-ceiling note line across the room.
    cv2.rectangle(img, (100, 245), (140, 255), 0, -1)
    cv2.line(img, (140, 250), (590, 250), 200, 2)

    png_path = tmp_path / "grey_note_room.png"
    cv2.imwrite(str(png_path), img)
    doc = fitz.open()
    page = doc.new_page(width=400, height=300)
    page.insert_image(fitz.Rect(0, 0, 400, 300), filename=str(png_path))
    m_per_pt = (25.4 / 72.0) * 100.0 / 1000.0
    _origin, _ext, _walls, _ops, rooms, _rej = _extract_raster_underlay_walls_and_rooms(
        page, [], m_per_pt=m_per_pt, dpi=150
    )
    doc.close()
    # Bedroom must stay ONE single unified room (not bisected by the light-grey 200 note line!).
    assert len(rooms) == 1
    assert rooms[0].area_m2 > 35.0


def test_elevation_datum_chain_distinguishes_fcl_ceiling_from_tp_and_extracts_joinery_and_pitch():
    doc = fitz.open()
    for _ in range(2):
        p = doc.new_page(width=600, height=600)
        # Bare datum labels with rotated 90-degree vertical dimensions immediately left of each label.
        p.insert_text((180, 200), "TP", fontsize=8)
        p.insert_text((200, 202), "FCL", fontsize=8)
        p.insert_text((220, 218), "JOINERY", fontsize=8)
        p.insert_text((180, 268), "FFL", fontsize=8)
        p.insert_text((174, 245), "2,740", fontsize=8, rotate=90)
        p.insert_text((194, 245), "2,700", fontsize=8, rotate=90)
        p.insert_text((214, 252), "2,100", fontsize=8, rotate=90)
        p.insert_text((400, 140), "25.00°", fontsize=8)
        p.insert_text((40, 500), "-JOINERY HEIGHTS TO BE 2100 AFL U.N.O.", fontsize=8)
    ve = extract_documented_vertical_evidence(doc.tobytes())
    doc.close()
    assert ve.ceiling_height_m == 2.7
    assert ve.ceiling_height_authority == "elevation_datum_chain"
    assert ve.top_plate_height_m == 2.74
    assert ve.wall_height_m == 2.7
    assert ve.door_head_height_m == 2.1
    assert ve.roof_pitch_deg == 25.0


def test_discover_floor_plan_page_index_supports_titleblock_floor_plan_with_outlined_room_text(tmp_path):
    pdf_path = tmp_path / "outlined_house.pdf"
    doc = fitz.open()
    p1 = doc.new_page(width=600, height=400)
    p1.insert_text((20, 20), "Drawing title: Site Plan  Scale: 1:200")
    for k in range(30):
        p1.draw_line((10 + k * 5, 50), (10 + k * 5, 200))
    p2 = doc.new_page(width=600, height=400)
    p2.insert_text((20, 20), "Drawing title: Floor Plan  Scale: 1:100")
    for k in range(30):
        p2.draw_line((10 + k * 5, 50), (10 + k * 5, 200))
    p3 = doc.new_page(width=600, height=400)
    p3.insert_text((20, 20), "Drawing title: Roof Plan  Scale: 1:100")
    for k in range(30):
        p3.draw_line((10 + k * 5, 50), (10 + k * 5, 200))
    doc.save(pdf_path)
    doc.close()
    assert discover_floor_plan_page_index(pdf_path) == 1


def test_hollow_stroke_wall_pair_extractor_recovers_unlayered_double_stroke_house():
    from pb_vr_source_plan_scene_builder import _extract_hollow_stroke_walls_and_rooms

    doc = fitz.open()
    page = doc.new_page(width=600, height=400)
    shape = page.new_shape()
    # Draw hollow double-stroke walls (6 pt ~ 0.21 m thick at 1:100) forming a 10m x 6m house.
    # Outer rect (100, 100) .. (380, 270); inner rect (106, 106) .. (374, 264).
    shape.draw_rect(fitz.Rect(100, 100, 380, 270))
    shape.draw_rect(fitz.Rect(106, 106, 374, 264))
    shape.finish(color=(0.0, 0.0, 0.0), width=0.8)
    shape.commit()
    m_per_pt = (25.4 / 72.0) * 100.0 / 1000.0
    _orig, _ext, walls, _ops, rooms, _rej = _extract_hollow_stroke_walls_and_rooms(
        page, page.get_drawings(), [], m_per_pt=m_per_pt, dpi=150
    )
    doc.close()
    assert len(walls) >= 4
    assert len(rooms) == 1
    assert rooms[0].area_m2 > 45.0


def test_unhosted_openings_and_area_reconciliation_diagnostics():
    w1 = SourceWallSegment("w1", "exterior", (0.0, 0.0), (5.0, 0.0), 0.14, (1,))
    op_ok = SourceOpeningCandidate("op-ok", "window", "window", (2.0, 0.0), 1.2, True)
    op_overlap = SourceOpeningCandidate("op-ov", "window", "window", (2.1, 0.0), 1.2, True)
    op_orphan = SourceOpeningCandidate("op-far", "door", "internal_swing", (2.0, 4.0), 0.9, True, door_mechanism="swing")
    room = SourceRoomPolygon(
        "room-1", ((0.0, 0.0), (5.0, 0.0), (5.0, 4.0), (0.0, 4.0)), 20.0,
        (0.0, 0.0, 5.0, 4.0), triangulate_polygon_2d(((0.0, 0.0), (5.0, 0.0), (5.0, 4.0), (0.0, 4.0))),
        label="LIVING", space_class="internal",
    )
    extracted = ExtractedSourcePlanGeometry(
        source_sha256="d" * 64,
        file_name="diag.pdf",
        page_index=0,
        scale_ratio=100.0,
        m_per_pt=0.03527778,
        origin_pdf_pts=(0.0, 0.0),
        footprint_extent_m=(5.0, 4.0),
        walls=(w1,),
        openings=(op_ok, op_overlap, op_orphan),
        rooms=(room,),
    )
    inv = extracted.inventory_summary()
    assert inv["internal_room_union_m2"] == 20.0
    assert inv["room_overlap_m2"] == 0.0
    assert inv["wall_union_m2"] > 0.6

    review = export_source_plan_review_scene(extracted)
    design = build_editable_vr_design_copy(review, extracted, user_confirmed_nominal_wall_height_m=2.7)
    summary = design["nominalAssumptions"]["openingHostingSummary"]
    assert summary["tracedCount"] == 3
    assert summary["hostedCount"] == 1
    assert summary["unhostedCount"] == 2
    assert summary["unhostedByReason"] == {"overlapping_neighbor": 1, "no_matching_host_wall": 1}


def test_tp_fsl_nominal_height_authority_distinct_from_exact_fcl_clear_height():
    # Lot16-style TP-FSL only (no FCL): establishes tp_fsl_nominal = 2.59m while exact FCL remains None.
    doc = fitz.open()
    p = doc.new_page(width=400, height=400)
    p.insert_text((20, 40), "ELEVATION\nFSL 68560\nTP 71150\nJL 70660")
    ve = extract_documented_vertical_evidence(doc.tobytes())
    doc.close()
    assert ve.ceiling_height_m is None
    assert ve.ceiling_height_authority == "unknown_height"
    assert ve.nominal_ceiling_height_m == 2.59
    assert ve.nominal_ceiling_authority == "tp_fsl_nominal"
    assert ve.top_plate_height_m == 2.59
    assert ve.wall_height_m == 2.59
    assert ve.wall_height_authority == "tp_fsl_nominal"
    assert ve.door_head_height_m == 2.1

    # When explicit FCL IS present alongside TP, exact FCL takes precedence over TP-derived nominal.
    doc2 = fitz.open()
    p2 = doc2.new_page(width=400, height=400)
    p2.insert_text((20, 40), "ELEVATION\nFSL 10000\nFCL 12700\nTP 12740")
    ve2 = extract_documented_vertical_evidence(doc2.tobytes())
    doc2.close()
    assert ve2.ceiling_height_m == 2.7
    assert ve2.top_plate_height_m == 2.74
    assert ve2.nominal_ceiling_height_m is None
    assert ve2.wall_height_m == 2.7


def test_roof_plan_reclassifies_open_pergola_courtyard_as_exterior_uncovered():
    from pb_vr_source_plan_scene_builder import (
        _classify_uncovered_courtyards_from_roof_plan,
    )

    doc = fitz.open()
    # Page 0: Floor Plan (600x400, 1:100)
    p_fp = doc.new_page(width=600, height=400)
    p_fp.insert_text((20, 20), "FLOOR PLAN  SCALE 1:100")
    # Page 1: Roof Plan (600x400, 1:100) with vertical roof sheeting over rooms 1..3 (x=0..300)
    # and dense horizontal pergola slats over courtyard room 4 (x=320..500, y=50..250).
    p_rf = doc.new_page(width=600, height=400)
    p_rf.insert_text((20, 20), "ROOF PLAN  SCALE 1:100")
    sh = p_rf.new_shape()
    for x in range(10, 300, 5):
        sh.draw_line((x, 40), (x, 340))
    for y in range(52, 248, 3):
        sh.draw_line((322, y), (498, y))
    sh.finish(color=(0.4, 0.4, 0.4), width=0.5)
    sh.commit()
    pdf_bytes = doc.tobytes()
    doc.close()

    m_per_pt = (25.4 / 72.0) * 100.0 / 1000.0

    def _mk_room(rid: str, x0: float, y0: float, x1: float, y1: float) -> SourceRoomPolygon:
        pts = ((x0 * m_per_pt, y0 * m_per_pt), (x1 * m_per_pt, y0 * m_per_pt), (x1 * m_per_pt, y1 * m_per_pt), (x0 * m_per_pt, y1 * m_per_pt))
        area = (x1 - x0) * (y1 - y0) * (m_per_pt ** 2)
        return SourceRoomPolygon(rid, pts, area, (pts[0][0], pts[0][1], pts[2][0], pts[2][1]), triangulate_polygon_2d(pts))

    rooms = [
        _mk_room("r1", 20, 50, 110, 250),
        _mk_room("r2", 115, 50, 205, 250),
        _mk_room("r3", 210, 50, 295, 250),
        _mk_room("r4-court", 320, 50, 500, 250),
    ]
    out = _classify_uncovered_courtyards_from_roof_plan(
        pdf_bytes, floor_page_index=0, scale_ratio=100.0, origin_pdf_pts=(0.0, 0.0), m_per_pt=m_per_pt, rooms=rooms
    )
    by_id = {r.room_id: r for r in out}
    assert by_id["r1"].space_class == "internal"
    assert by_id["r2"].space_class == "internal"
    assert by_id["r3"].space_class == "internal"
    assert by_id["r4-court"].space_class == "exterior_uncovered"
    assert by_id["r4-court"].ceiling_profile == "none"

    extracted = ExtractedSourcePlanGeometry(
        source_sha256="a" * 64, file_name="court.pdf", page_index=0, scale_ratio=100.0, m_per_pt=m_per_pt,
        origin_pdf_pts=(0.0, 0.0), footprint_extent_m=(18.0, 10.0),
        walls=(SourceWallSegment("w1", "exterior", (0.0, 0.0), (18.0, 0.0), 0.14, (1,)),),
        openings=(), rooms=out,
    )
    review = export_source_plan_review_scene(extracted)
    design = build_editable_vr_design_copy(review, extracted, user_confirmed_nominal_wall_height_m=2.7)
    # Only the 3 internal rooms get flat ceilings — open courtyard gets NO ceiling over open sky!
    assert len(design["geometry"]["ceilings"]) == 3
    assert design["nominalAssumptions"]["exteriorUncoveredRoomCount"] == 1
    assert design["nominalAssumptions"]["exteriorUncoveredAreaM2"] > 10.0


def test_exact_clipped_set_difference_area_reconciliation_identity():
    # 10m x 10m gross footprint (100 m2) with a 0.2m wide wall across the middle and two 4.8m x 9.6m rooms.
    m_per_pt = 0.05
    ext_pts = [(0.0, 0.0), (200.0, 0.0), (200.0, 200.0), (0.0, 200.0), (0.0, 0.0)]
    r1 = SourceRoomPolygon(
        "r1", ((0.2, 0.2), (4.9, 0.2), (4.9, 9.8), (0.2, 9.8)), 45.12,
        (0.2, 0.2, 4.9, 9.8), triangulate_polygon_2d(((0.2, 0.2), (4.9, 0.2), (4.9, 9.8), (0.2, 9.8))),
    )
    r2 = SourceRoomPolygon(
        "r2", ((5.1, 0.2), (9.8, 0.2), (9.8, 9.8), (5.1, 9.8)), 45.12,
        (5.1, 0.2, 9.8, 9.8), triangulate_polygon_2d(((5.1, 0.2), (9.8, 0.2), (9.8, 9.8), (5.1, 9.8))),
    )
    w_mid = SourceWallSegment("w-mid", "internal", (5.0, 0.0), (5.0, 10.0), 0.20, (1,))
    extracted = ExtractedSourcePlanGeometry(
        source_sha256="b" * 64, file_name="fp.pdf", page_index=0, scale_ratio=100.0, m_per_pt=m_per_pt,
        origin_pdf_pts=(0.0, 0.0), footprint_extent_m=(10.0, 10.0),
        walls=(w_mid,), openings=(), rooms=(r1, r2),
        trace_summary={"external_wall_path_points": ext_pts},
    )
    inv = extracted.inventory_summary()
    assert inv["gross_footprint_m2"] == 100.0
    # Exact clipped set-difference identity: gross == wall_in_fp + room_in_fp - overlap + residual.
    lhs = inv["gross_footprint_m2"]
    rhs = (
        inv["wall_in_footprint_m2"]
        + inv["room_in_footprint_m2"]
        - inv["wall_room_overlap_in_footprint_m2"]
        + inv["net_residual_m2"]
    )
    assert math.isclose(lhs, rhs, abs_tol=0.01)


def test_mullion_clearance_trim_vs_genuine_overlap_rejection():
    from pb_vr_source_plan_scene_builder import _project_openings_onto_walls

    wall = SourceWallSegment("w-bank", "exterior", (0.0, 0.0), (5.0, 0.0), 0.14, (1,))
    # op1=[1.00, 1.80], op2=[1.77, 2.57] (30 mm grazing bleed -> trimmed cleanly to 10 mm mullion),
    # op3=[1.20, 1.70] (genuine nested duplicate overlap > 60 mm -> rejected as overlapping_neighbor).
    op1 = SourceOpeningCandidate("op-1", "window", "window", (1.40, 0.0), 0.80, horizontal=True)
    op2 = SourceOpeningCandidate("op-2", "window", "window", (2.17, 0.0), 0.80, horizontal=True)
    op3 = SourceOpeningCandidate("op-3", "door", "external_swing", (1.45, 0.0), 0.50, horizontal=True, door_mechanism="swing")
    unhosted: list[dict] = []
    hosted = _project_openings_onto_walls((wall,), (op1, op2, op3), wall_height_m=2.7, unhosted_out=unhosted)
    placed = hosted["w-bank"]
    assert [p["openingId"] for p in placed] == ["op-1", "op-2"]
    assert placed[1]["offsetM"] >= placed[0]["offsetM"] + placed[0]["widthM"] + 0.009
    assert len(unhosted) == 1
    assert unhosted[0]["openingId"] == "op-3"
    assert unhosted[0]["reasonCode"] == "overlapping_neighbor"


def test_bridge_opening_wall_gaps_prefers_closest_same_role_pair():
    from pb_vr_source_plan_scene_builder import bridge_opening_wall_gaps

    # Two internal jamb piers on y=2.00 flanking a 1.00m opening, plus a parallel
    # exterior stub tied at x=3.00 on y=2.22 (must NOT cause role mismatch).
    w_int_l = SourceWallSegment("int-l", "internal", (1.50, 2.00), (2.00, 2.00), 0.11, (1,))
    w_int_r = SourceWallSegment("int-r", "internal", (3.00, 2.00), (3.50, 2.00), 0.11, (2,))
    w_ext_tie = SourceWallSegment("ext-tie", "exterior", (3.00, 2.22), (3.40, 2.22), 0.14, (3,))
    op = SourceOpeningCandidate("op-win", "window", "window", (2.50, 2.00), 1.00, horizontal=True)
    bridged = bridge_opening_wall_gaps((w_int_l, w_int_r, w_ext_tie), (op,))
    int_walls = [w for w in bridged if w.role == "internal"]
    assert len(int_walls) == 1
    assert math.isclose(int_walls[0].length_m, 2.0, abs_tol=0.02)


def test_outlined_text_floor_plan_discovery_and_fail_closed_scale(tmp_path):
    import fitz

    from pb_source_vector_outlined_text_ocr_shadow import OcrRawToken
    from pb_vr_source_plan_scene_builder import (
        discover_floor_plan_page_index,
        extract_source_plan_geometry,
    )

    pdf_path = tmp_path / "outlined_cad.pdf"
    doc = fitz.open()
    # Page 0: elevation (thin lines only, no thick dark walls, >500 tiny vector strokes)
    p0 = doc.new_page(width=842, height=595)
    s0 = p0.new_shape()
    for k in range(520):
        s0.draw_line((40 + (k % 50) * 10, 40 + (k // 50) * 10), (45 + (k % 50) * 10, 40 + (k // 50) * 10))
    s0.finish(color=(0, 0, 0), width=0.5)
    s0.commit()
    # Page 1: outlined-text floor plan (thick solid dark orthogonal walls + >500 vector strokes, zero native text)
    p1 = doc.new_page(width=842, height=595)
    for rect in (
        fitz.Rect(100, 100, 500, 108),
        fitz.Rect(100, 380, 500, 388),
        fitz.Rect(100, 100, 108, 388),
        fitz.Rect(492, 100, 500, 388),
        fitz.Rect(280, 100, 286, 260),
        fitz.Rect(280, 310, 286, 388),
        fitz.Rect(100, 240, 240, 246),
    ):
        p1.draw_rect(rect, color=(0, 0, 0), fill=(0, 0, 0))
    # Add >500 tiny outlined-glyph strokes so detect_outlined_text_drawing_body classifies it as outlined text.
    for k in range(520):
        x = 60 + (k % 60) * 8
        y = 420 + (k // 60) * 6
        p1.draw_line((x, y), (x + 3, y + 3), color=(0, 0, 0), width=0.4)
    doc.save(pdf_path)
    doc.close()

    # 1. Auto-discovers page 1 (floor plan) over page 0 (elevation).
    assert discover_floor_plan_page_index(pdf_path) == 1

    # 2. Fails closed when neither native text nor OCR scale is available (never fabricates 1:100).
    with pytest.raises(ValueError, match="source_plan_outlined_text_scale_unauthenticated"):
        extract_source_plan_geometry(pdf_path, ocr_callable=lambda _png: [])

    # 3. Recovers 1:100 scale cleanly when multi-DPI OCR agrees on titleblock scale.
    def _mock_ocr(png_bytes: bytes) -> list[OcrRawToken]:
        # Scale pixel bbox proportionally to rendered PNG width (same physical PDF position across DPIs).
        pix = fitz.Pixmap(png_bytes)
        return [
            OcrRawToken(
                text="SCALE 1:100",
                bbox_px=(0.10 * pix.width, 0.20 * pix.height, 0.35 * pix.width, 0.35 * pix.height),
                confidence=0.95,
            )
        ]

    extracted = extract_source_plan_geometry(pdf_path, ocr_callable=_mock_ocr)
    assert extracted.page_index == 1
    assert extracted.scale_ratio == 100.0
    assert len(extracted.walls) >= 4
    assert len(extracted.rooms) >= 1


def test_cli_export_pdf_to_vr_house_stamps_git_head_and_rooms_breakdown(tmp_path):
    import json

    import fitz

    from tools.export_pdf_to_vr_house import main as cli_main

    pdf_path = tmp_path / "mini_house.pdf"
    doc = fitz.open()
    page = doc.new_page(width=842, height=595)
    page.insert_text((40, 30), "GROUND FLOOR PLAN  SCALE 1:100  CEILING HT 2700MM", fontsize=10)
    page.insert_text((160, 180), "LIVING", fontsize=10)
    page.insert_text((360, 180), "BEDROOM", fontsize=10)
    page.insert_text((160, 310), "KITCHEN", fontsize=10)
    for rect in (
        fitz.Rect(100, 100, 500, 108),
        fitz.Rect(100, 380, 500, 388),
        fitz.Rect(100, 100, 108, 388),
        fitz.Rect(492, 100, 500, 388),
        fitz.Rect(280, 100, 286, 388),
    ):
        page.draw_rect(rect, color=(0, 0, 0), fill=(0, 0, 0))
    for k in range(20):
        page.draw_line((40 + k * 5, 500), (43 + k * 5, 500), color=(0.5, 0.5, 0.5), width=0.4)
    doc.save(pdf_path)
    doc.close()

    out_dir = tmp_path / "out"
    rc = cli_main(["--pdf", str(pdf_path), "--out-dir", str(out_dir), "--git-head", "abc123456", "--dpi", "72"])
    assert rc == 0
    assert (out_dir / "review_scene.json").is_file()
    assert (out_dir / "editable_design_copy.json").is_file()
    assert (out_dir / "actual_plan_overlay.png").stat().st_size > 1000
    inv = json.loads((out_dir / "inventory_summary.json").read_text(encoding="utf-8"))
    assert inv["git_head"] == "abc123456"
    assert isinstance(inv["rooms_breakdown"], list)
    assert "opening_hosting_summary" in inv
    assert inv["artifacts"]["editable_design_copy_written"] is True


def test_common_footprint_summary_exact_hole_and_raked_surface_accounting():
    # Outer 10m x 5m = 50 m2 with a 1m x 2m = 2 m2 structural hole -> net = 48 m2;
    # second room 4m x 5m = 20 m2 with raked ceiling @ 20 deg pitch -> actual = 20 / cos(20 deg).
    outer1 = ((0.0, 0.0), (10.0, 0.0), (10.0, 5.0), (0.0, 5.0))
    hole1 = ((4.0, 1.5), (5.0, 1.5), (5.0, 3.5), (4.0, 3.5))
    r1 = SourceRoomPolygon(
        "r1", outer1, 48.0, (0.0, 0.0, 10.0, 5.0), triangulate_polygon_2d(outer1, holes=(hole1,)),
        ceiling_profile="flat", interior_holes_m=(hole1,),
    )
    outer2 = ((10.2, 0.0), (14.2, 0.0), (14.2, 5.0), (10.2, 5.0))
    r2 = SourceRoomPolygon(
        "r2", outer2, 20.0, (10.2, 0.0, 14.2, 5.0), triangulate_polygon_2d(outer2),
        ceiling_profile="raked",
    )
    extracted = ExtractedSourcePlanGeometry(
        source_sha256="c" * 64, file_name="common_fp.pdf", page_index=0, scale_ratio=100.0,
        m_per_pt=0.0352778, origin_pdf_pts=(0.0, 0.0), footprint_extent_m=(14.2, 5.0),
        walls=(SourceWallSegment("w1", "exterior", (0.0, 0.0), (14.2, 0.0), 0.14, (1,)),),
        openings=(), rooms=(r1, r2),
        vertical_evidence=DocumentedVerticalEvidence(roof_pitch_deg=20.0, roof_pitch_witness="p2:20deg"),
    )
    inv = extracted.inventory_summary()
    cf = inv["common_footprint_summary"]
    assert cf["outer_polygon_area_m2"] == 70.0
    assert cf["interior_holes_area_m2"] == 2.0
    assert cf["net_projected_area_m2"] == 68.0
    assert math.isclose(cf["outer_polygon_area_m2"] - cf["interior_holes_area_m2"], cf["net_projected_area_m2"], abs_tol=1e-3)
    assert cf["flat_ceiling_projected_area_m2"] == 48.0
    assert cf["raked_ceiling_projected_area_m2"] == 20.0
    assert math.isclose(cf["raked_ceiling_actual_surface_area_m2"], 20.0 / math.cos(math.radians(20.0)), abs_tol=0.01)


def test_negative_bridge_and_mullion_trim_reject_invalid_cases():
    from pb_vr_source_plan_scene_builder import (
        _project_openings_onto_walls,
        bridge_opening_wall_gaps,
    )

    # 1. Negative bridge: mismatched roles, oversized gap (> width + 0.60m), and excessive lateral offset must NOT bridge.
    w_ext = SourceWallSegment("ext-l", "exterior", (0.0, 0.0), (1.0, 0.0), 0.14, (1,))
    w_int = SourceWallSegment("int-r", "internal", (2.0, 0.0), (3.0, 0.0), 0.11, (2,))
    w_far_gap = SourceWallSegment("ext-far", "exterior", (3.0, 0.0), (4.0, 0.0), 0.14, (3,))
    w_lat_off = SourceWallSegment("ext-lat", "exterior", (2.0, 0.50), (3.0, 0.50), 0.14, (4,))
    op = SourceOpeningCandidate("op-1", "window", "window", (1.5, 0.0), 0.90, horizontal=True)
    out = bridge_opening_wall_gaps((w_ext, w_int, w_far_gap, w_lat_off), (op,))
    assert len(out) == 4  # zero false merges

    # 2. Negative mullion trim: genuine >60mm overlap AND trim that leaves <0.45m width must stay rejected.
    w_host = SourceWallSegment("host", "exterior", (0.0, 0.0), (4.0, 0.0), 0.14, (1,))
    o_base = SourceOpeningCandidate("base", "window", "window", (1.5, 0.0), 1.00, horizontal=True)
    o_deep_ov = SourceOpeningCandidate("deep", "window", "window", (1.90, 0.0), 0.80, horizontal=True)  # 0.50m overlap
    o_too_narrow = SourceOpeningCandidate("narrow", "window", "window", (2.20, 0.0), 0.48, horizontal=True)  # trim leaves 0.43m < 0.45m
    unhosted: list[dict] = []
    hosted = _project_openings_onto_walls((w_host,), (o_base, o_deep_ov, o_too_narrow), wall_height_m=2.7, unhosted_out=unhosted)
    assert [r["openingId"] for r in hosted["host"]] == ["base"]
    assert {u["openingId"] for u in unhosted} == {"deep", "narrow"}
    assert all(u["reasonCode"] == "overlapping_neighbor" for u in unhosted)


def test_multi_storey_discovery_deduplicates_electrical_overlays_and_exports_building(tmp_path):
    import fitz

    from pb_vr_source_plan_scene_builder import (
        build_building_editable_vr_design_copy,
        classify_pdf_sheets,
        discover_all_floor_plan_pages,
        export_building_review_scene,
        extract_building_source_plan,
    )

    pdf_path = tmp_path / "two_storey.pdf"
    doc = fitz.open()

    def _draw_walls(page, rects, extra_lines=22):
        for r in rects:
            page.draw_rect(r, color=(0, 0, 0), fill=(0, 0, 0))
        for k in range(extra_lines):
            page.draw_line((40 + k * 5, 520), (43 + k * 5, 520), color=(0.5, 0.5, 0.5), width=0.4)

    # Page 0: Ground Floor Plan (wide rectangle)
    p0 = doc.new_page(width=842, height=595)
    p0.insert_text((40, 30), "GROUND FLOOR PLAN  SCALE 1:100  CEILING HT 2700MM", fontsize=10)
    p0.insert_text((160, 180), "LIVING", fontsize=10)
    p0.insert_text((360, 180), "KITCHEN", fontsize=10)
    p0.insert_text((160, 300), "GARAGE", fontsize=10)
    p0.insert_text((300, 300), "STAIR", fontsize=10)
    _draw_walls(
        p0,
        (
            fitz.Rect(100, 100, 540, 108),
            fitz.Rect(100, 380, 540, 388),
            fitz.Rect(100, 100, 108, 388),
            fitz.Rect(532, 100, 540, 388),
            fitz.Rect(280, 100, 286, 388),
        ),
    )

    # Page 1: First Floor Plan (distinct smaller footprint)
    p1 = doc.new_page(width=842, height=595)
    p1.insert_text((40, 30), "FIRST FLOOR PLAN  SCALE 1:100", fontsize=10)
    p1.insert_text((160, 180), "BEDROOM", fontsize=10)
    p1.insert_text((320, 180), "BATHROOM", fontsize=10)
    p1.insert_text((160, 280), "ENSUITE", fontsize=10)
    _draw_walls(
        p1,
        (
            fitz.Rect(120, 120, 420, 128),
            fitz.Rect(120, 340, 420, 348),
            fitz.Rect(120, 120, 128, 348),
            fitz.Rect(412, 120, 420, 348),
            fitz.Rect(260, 120, 266, 348),
        ),
    )

    # Page 2: Electrical Ground Floor Plan (must be classified electrical and excluded from architectural storeys)
    p2 = doc.new_page(width=842, height=595)
    p2.insert_text((40, 30), "ELECTRICAL GROUND FLOOR PLAN  SCALE 1:100", fontsize=10)
    p2.insert_text((160, 180), "LIVING", fontsize=10)
    p2.insert_text((360, 180), "KITCHEN", fontsize=10)
    p2.insert_text((160, 300), "GARAGE", fontsize=10)
    _draw_walls(
        p2,
        (
            fitz.Rect(100, 100, 540, 108),
            fitz.Rect(100, 380, 540, 388),
            fitz.Rect(100, 100, 108, 388),
            fitz.Rect(532, 100, 540, 388),
            fitz.Rect(280, 100, 286, 388),
        ),
    )

    # Page 3: Elevations
    p3 = doc.new_page(width=842, height=595)
    p3.insert_text((40, 30), "ELEVATIONS  SCALE 1:100  22.5° ROOF PITCH", fontsize=10)
    doc.save(pdf_path)
    doc.close()

    sheets = classify_pdf_sheets(pdf_path)
    assert [s.sheet_kind for s in sheets] == ["floor_plan", "floor_plan", "electrical", "elevation"]

    pages = discover_all_floor_plan_pages(pdf_path)
    assert [(p.page_index, p.level_id) for p in pages] == [(0, "level-1"), (1, "level-2")]

    building = extract_building_source_plan(pdf_path)
    assert len(building.storeys) == 2
    assert building.storeys[0].scale_authority == "printed_text"
    assert len(building.storeys[0].stair_voids) >= 1

    review = export_building_review_scene(building, project_id="TWO-STOREY")
    assert review["readOnly"] is True
    assert {obj["levelId"] for obj in review["objects"]} == {"level-1", "level-2"}
    assert [row["levelId"] for row in review["canonicalSourceTraces"]] == ["level-1", "level-2"]

    incomplete_review = copy.deepcopy(review)
    incomplete_review["canonicalSourceTraces"].pop()
    with pytest.raises(ValueError, match="canonical_building_source_contract_mismatch"):
        build_building_editable_vr_design_copy(incomplete_review, building)

    # Reject foreign levels, malformed rows, extra keys and both identical
    # and mismatched duplicates, even when every valid row is also present.
    first = review["canonicalSourceTraces"][0]
    forged = copy.deepcopy(first)
    forged["contract"]["traceModelId"] = "forged"
    for extra in (
        first,
        forged,
        {**first, "levelId": "foreign"},
        {**first, "levelId": []},
        {**first, "extra": True},
        {"levelId": first["levelId"]},
        None,
    ):
        tampered = copy.deepcopy(review)
        tampered["canonicalSourceTraces"].append(copy.deepcopy(extra))
        with pytest.raises(ValueError, match="canonical_building_source_contract_mismatch"):
            build_building_editable_vr_design_copy(tampered, building)
    reordered = copy.deepcopy(review)
    reordered["canonicalSourceTraces"].reverse()
    build_building_editable_vr_design_copy(reordered, building)

    design = build_building_editable_vr_design_copy(review, building)
    design["source"]["canonicalSourceTraces"][0]["contract"]["traceModelId"] = "local-edit"
    assert review["canonicalSourceTraces"][0]["contract"]["traceModelId"] != "local-edit"
    assert design["nominalAssumptions"]["storeyCount"] == 2
    assert design["nominalAssumptions"]["scaleAuthority"] == "printed_text"
    assert design["nominalAssumptions"]["sourceScaleAuthenticated"] is True
    assert [lv["levelId"] for lv in design["levels"]] == ["level-1", "level-2"]
    assert design["levels"][0]["elevationM"] == 0.0
    assert design["levels"][1]["elevationM"] == 3.0  # 2.7m wall + 0.3m inter-storey floor
    # The stacked elevation is provisional metadata; every level's slab stays on that level's own floor datum.
    assert design["levels"][0]["elevationAuthority"] == "ground_datum"
    assert design["levels"][1]["elevationAuthority"] == "provisional_nominal_stack"
    assert design["nominalAssumptions"]["interStoreyFloorThicknessAuthority"] == "provisional_nominal_assumption"
    slab_tops = {sl["levelId"]: sl["topM"] for sl in design["slabs"] if "levelId" in sl}
    assert set(slab_tops) == {"level-1", "level-2"}
    assert slab_tops["level-1"] == slab_tops["level-2"] == 0.0
    assert {w["levelId"] for w in design["geometry"]["walls"]} == {"level-1", "level-2"}
    assert {c["levelId"] for c in design["geometry"]["ceilings"]} == {"level-1", "level-2"}

    # Confirm user override scale is strictly marked non-authoritative ("user_confirmed_override").
    override_b = extract_building_source_plan(pdf_path, scale_ratio=100.0)
    assert override_b.storeys[0].scale_authority == "user_confirmed_override"
    override_d = build_building_editable_vr_design_copy(export_building_review_scene(override_b), override_b)
    assert override_d["nominalAssumptions"]["scaleAuthority"] == "user_confirmed_override"
    assert override_d["nominalAssumptions"]["sourceScaleAuthenticated"] is False


def test_storey_discovery_ignores_notes_addresses_schedules_and_keeps_primary_page(tmp_path):
    """Negative cases: a numbered note, a title-block address, a schedule group heading and a
    floor plan that cross-references a slab plan must not move the primary page or add levels."""
    import fitz

    from pb_vr_source_plan_scene_builder import (
        _page_storey_title,
        discover_all_floor_plan_pages,
        discover_floor_plan_page_index,
    )

    def _walls(page, x0, y0, x1, y1):
        for r in (
            fitz.Rect(x0, y0, x1, y0 + 8),
            fitz.Rect(x0, y1 - 8, x1, y1),
            fitz.Rect(x0, y0, x0 + 8, y1),
            fitz.Rect(x1 - 8, y0, x1, y1),
        ):
            page.draw_rect(r, color=(0, 0, 0), fill=(0, 0, 0))
        for k in range(22):
            page.draw_line((40 + k * 5, 520), (43 + k * 5, 520), color=(0.5, 0.5, 0.5), width=0.4)

    pdf_path = tmp_path / "single_storey_with_traps.pdf"
    doc = fitz.open()
    # Page 0: door schedule with room words, a group heading and a numbered note.
    p0 = doc.new_page(width=842, height=595)
    p0.insert_text((40, 30), "DOOR SCHEDULE", fontsize=10)
    p0.insert_text((40, 60), "Ground Floor", fontsize=9)
    p0.insert_text((40, 80), "7. REFER TO FLOOR PLAN TO VERIFY DIRECTION OF DOOR SWING", fontsize=7)
    for k, word in enumerate(("BEDROOM", "BATHROOM", "KITCHEN", "LAUNDRY")):
        p0.insert_text((300, 120 + 20 * k), word, fontsize=9)
    _walls(p0, 300, 300, 500, 450)
    # Page 1: the real floor plan; its notes mention the slab plan and the title block has an address.
    p1 = doc.new_page(width=842, height=595)
    p1.insert_text((40, 30), "FLOOR PLAN  SCALE 1:100", fontsize=10)
    p1.insert_text((40, 560), "OFFICE 1, LEVEL 1, 12 EXAMPLE RD, TOWN 4000", fontsize=6)
    p1.insert_text((40, 545), "3. REFER SLAB PLAN FOR SET DOWNS", fontsize=6)
    for k, word in enumerate(("LIVING", "KITCHEN", "GARAGE", "BEDROOM", "BATHROOM", "LAUNDRY", "ENSUITE", "DINING")):
        p1.insert_text((120 + 50 * k, 180), word, fontsize=9)
    _walls(p1, 100, 100, 540, 388)
    doc.save(pdf_path)
    doc.close()

    assert _page_storey_title("OFFICE 1, LEVEL 1, 12 EXAMPLE RD, TOWN 4000") == (False, "")
    assert _page_storey_title("7. REFER TO FLOOR PLAN TO VERIFY DIRECTION") == (False, "")
    assert _page_storey_title("Ground Floor") == (False, "")
    assert _page_storey_title("ELECTRICAL FIRST FLOOR PLAN") == (False, "")
    assert _page_storey_title("FIRST FLOOR PLAN  SCALE 1:100") == (True, "FIRST FLOOR")

    assert discover_floor_plan_page_index(pdf_path) == 1
    pages = discover_all_floor_plan_pages(pdf_path)
    assert [p.page_index for p in pages] == [1]
    assert pages[0].storey_label == "FLOOR PLAN"


def _annotation_fixture(*, with_chain: bool, with_room_word: bool = True):
    import numpy as np

    from pb_vr_source_plan_scene_builder import _drop_unanchored_wall_clusters

    pt_per_px = 0.36
    m_per_px = pt_per_px * 0.0254 / 72.0 * 100.0  # 1:100
    walls = np.zeros((900, 1200), np.uint8)
    # Building: closed rectangle of 10 px walls, plus a detached post 190 px (~2.4 m) to the right.
    walls[100:110, 100:700] = 255
    walls[440:450, 100:700] = 255
    walls[100:450, 100:110] = 255
    walls[100:450, 690:700] = 255
    walls[200:260, 890:900] = 255
    # Heavy title-block graphics ~3.2 m below the building.
    for x in range(150, 400, 40):
        walls[700:760, x:x + 12] = 255
    words = []
    if with_room_word:
        words.append((140.0, 95.0, 152.0, 101.0, "BED"))
    if with_chain:
        for i, x in enumerate((60.0, 90.0, 120.0, 150.0)):
            words.append((x, 200.0, x + 12.0, 205.0, ("450", "2120", "1030", "6180")[i]))
    out = _drop_unanchored_wall_clusters(walls, words, pt_per_px=pt_per_px, m_per_px=m_per_px)
    return walls, out


def test_wall_like_graphics_beyond_dimension_chain_are_dropped() -> None:
    walls, out = _annotation_fixture(with_chain=True)
    assert not out[700:760, 150:400].any()
    # Building and the unlabelled detached post on the drawing side of the chain survive untouched.
    assert (out[:500, :] == walls[:500, :]).all()


def test_graphics_without_separating_dimension_chain_are_kept() -> None:
    walls, out = _annotation_fixture(with_chain=False)
    assert (out == walls).all()


def test_no_room_word_leaves_wall_mask_unchanged() -> None:
    walls, out = _annotation_fixture(with_chain=True, with_room_word=False)
    assert (out == walls).all()

def test_page_drawing_item_count_matches_full_drawing_items() -> None:
    from pb_vr_source_plan_scene_builder import _page_drawing_item_count

    doc = fitz.open()
    page = doc.new_page()
    shape = page.new_shape()
    shape.draw_line((10, 10), (200, 10))
    shape.draw_rect(fitz.Rect(20, 20, 120, 90))
    shape.draw_bezier((10, 100), (40, 150), (80, 60), (120, 110))
    shape.draw_polyline([(150, 150), (200, 160), (220, 220)])
    shape.finish(color=(0, 0, 0), width=2)
    shape.draw_circle((300, 300), 25)
    shape.finish(color=(0, 0, 0), fill=(0.5, 0.5, 0.5))
    shape.commit()
    expected = sum(len(d.get("items") or ()) for d in page.get_drawings())
    assert expected > 5
    assert _page_drawing_item_count(page) == expected
    assert _page_drawing_item_count(doc.new_page()) == 0
