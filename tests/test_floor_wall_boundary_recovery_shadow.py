"""Comprehensive AGENTS.md test matrix for pb_floor_wall_boundary_recovery_shadow (Batch A, Tasks 1-6).

Covers:
- Synthetic positives for Tasks 1-6 (bathroom, L-shaped living, ensuite separation,
  wet-area tiling partition, door-threshold closure, wall-face authentication)
- Look-alike negatives & uncorroborated evidence abstentions
- Ambiguity & conflict abstentions
- Translation, rotation, and scale metamorphic invariance
- Input-order and collinear segment-splitting invariance
- Unrelated-content and viewport-expansion invariance
- Deterministic replay, stable IDs, no-mutation, and shadow-only guarantees
"""

from __future__ import annotations

import copy
import math
from pathlib import Path

import pytest

from pb_floor_wall_boundary_recovery_shadow import (
    BoundarySegmentEvidence,
    DoorThresholdEvidence,
    DrawingEvidenceScope,
    RoomLabelEvidence,
    WallFinishCalloutEvidence,
    authenticate_finished_wall_faces_shadow,
    partition_wet_area_tiling_shadow,
    recover_finished_floor_boundaries_shadow,
    resolve_door_threshold_floor_boundary_shadow,
)
from pb_migration_contracts import EvidenceResolutionStatus


def _scope() -> DrawingEvidenceScope:
    return DrawingEvidenceScope(
        document_id="doc-synth-01",
        revision_id="rev-a",
        source_sha256="a" * 64,
        page_id="page-1",
        viewport_id="vp-floor-1",
    )


def _rect_walls_with_door(
    x0: float, y0: float, x1: float, y1: float, *, prefix: str, door_x0: float, door_x1: float
) -> tuple[list[BoundarySegmentEvidence], DoorThresholdEvidence]:
    """Build a rectangular room with a doorway gap along the bottom edge (y = y0)."""
    segs = [
        BoundarySegmentEvidence(f"{prefix}_b1", (x0, y0), (door_x0, y0), "wall_face", ("ev1",), f"{prefix}_w_bot"),
        BoundarySegmentEvidence(f"{prefix}_b2", (door_x1, y0), (x1, y0), "wall_face", ("ev2",), f"{prefix}_w_bot"),
        BoundarySegmentEvidence(f"{prefix}_r", (x1, y0), (x1, y1), "wall_face", ("ev3",), f"{prefix}_w_right"),
        BoundarySegmentEvidence(f"{prefix}_t", (x1, y1), (x0, y1), "wall_face", ("ev4",), f"{prefix}_w_top"),
        BoundarySegmentEvidence(f"{prefix}_l", (x0, y1), (x0, y0), "wall_face", ("ev5",), f"{prefix}_w_left"),
    ]
    door = DoorThresholdEvidence(
        opening_id=f"{prefix}_door_1",
        jamb_a=(door_x0, y0),
        jamb_b=(door_x1, y0),
        door_kind_corroborated=True,
        host_frame_corroborated=True,
        source_evidence_ids=("ev_door",),
    )
    return segs, door


def _transform_pt(p: tuple[float, float], *, dx: float, dy: float, theta: float, scale: float) -> tuple[float, float]:
    c, s = math.cos(theta), math.sin(theta)
    x, y = p[0] * scale, p[1] * scale
    return (x * c - y * s + dx, x * s + y * c + dy)


# ---------------------------------------------------------------------------
# 1. Synthetic Positives (Tasks 1-6)
# ---------------------------------------------------------------------------


def test_task1_and_task5_bathroom_finished_floor_with_door_threshold():
    scope = _scope()
    walls, door = _rect_walls_with_door(0.0, 0.0, 120.0, 100.0, prefix="bath", door_x0=40.0, door_x1=75.0)
    label = RoomLabelEvidence("lbl_bath", "BATHROOM", (60.0, 50.0), room_class="wet_room")

    results = recover_finished_floor_boundaries_shadow(
        scope=scope,
        wall_segments=walls,
        room_labels=[label],
        door_thresholds=[door],
        firm_scale_pt_per_m=40.0,
    )
    assert len(results) == 1
    res = results[0]
    assert res.status is EvidenceResolutionStatus.CANDIDATE
    assert res.diagnostic_only is True
    assert res.commercial_projection_allowed is False
    assert res.area_pt2 == pytest.approx(12000.0, abs=1e-4)
    assert res.perimeter_pt == pytest.approx(440.0, abs=1e-4)
    assert res.area_m2 == pytest.approx(12000.0 / 1600.0, abs=1e-4)
    assert res.vertex_count == 4
    assert res.threshold_opening_ids == ("bath_door_1",)


def test_task2_multi_wall_concave_living_area_floor_geometry():
    scope = _scope()
    # L-shaped living room: 200x150 minus 80x70 corner = 30000 - 5600 = 24400 pt^2
    pts = [
        (0.0, 0.0),
        (200.0, 0.0),
        (200.0, 80.0),
        (120.0, 80.0),
        (120.0, 150.0),
        (0.0, 150.0),
    ]
    walls = [
        BoundarySegmentEvidence(f"liv_w{i}", pts[i], pts[(i + 1) % len(pts)], "wall_face", (f"ev{i}",))
        for i in range(len(pts))
    ]
    label = RoomLabelEvidence("lbl_living", "LIVING", (50.0, 40.0), room_class="living")

    results = recover_finished_floor_boundaries_shadow(
        scope=scope,
        wall_segments=walls,
        room_labels=[label],
        firm_scale_pt_per_m=20.0,
    )
    res = results[0]
    assert res.status is EvidenceResolutionStatus.CANDIDATE
    assert res.vertex_count == 6
    assert res.area_pt2 == pytest.approx(24400.0, abs=1e-4)
    assert res.area_m2 == pytest.approx(24400.0 / 400.0, abs=1e-4)


def test_task3_ensuite_and_parent_bedroom_remain_strictly_separate():
    scope = _scope()
    # Bedroom [0..200] x [0..150] sharing partition wall at x=200 with Ensuite [200..300] x [0..150],
    # connected by an authenticated doorway threshold on the shared partition wall at y in [40..75].
    walls = [
        # Bedroom outer walls
        BoundarySegmentEvidence("bed_bot", (0.0, 0.0), (200.0, 0.0), "wall_face"),
        BoundarySegmentEvidence("bed_top", (200.0, 150.0), (0.0, 150.0), "wall_face"),
        BoundarySegmentEvidence("bed_left", (0.0, 150.0), (0.0, 0.0), "wall_face"),
        # Shared partition wall split by ensuite doorway [40..75]
        BoundarySegmentEvidence("part_lo", (200.0, 0.0), (200.0, 40.0), "wall_face"),
        BoundarySegmentEvidence("part_hi", (200.0, 75.0), (200.0, 150.0), "wall_face"),
        # Ensuite outer walls
        BoundarySegmentEvidence("ens_bot", (200.0, 0.0), (300.0, 0.0), "wall_face"),
        BoundarySegmentEvidence("ens_right", (300.0, 0.0), (300.0, 150.0), "wall_face"),
        BoundarySegmentEvidence("ens_top", (300.0, 150.0), (200.0, 150.0), "wall_face"),
    ]
    door = DoorThresholdEvidence(
        opening_id="ens_door",
        jamb_a=(200.0, 40.0),
        jamb_b=(200.0, 75.0),
        door_kind_corroborated=True,
        host_frame_corroborated=True,
    )
    labels = [
        RoomLabelEvidence("lbl_bed", "BEDROOM 1", (100.0, 75.0), room_class="general"),
        RoomLabelEvidence("lbl_ens", "ENSUITE", (250.0, 75.0), room_class="wet_room"),
    ]

    results = recover_finished_floor_boundaries_shadow(
        scope=scope,
        wall_segments=walls,
        room_labels=labels,
        door_thresholds=[door],
    )
    by_id = {r.room_label_id: r for r in results}
    assert by_id["lbl_bed"].status is EvidenceResolutionStatus.CANDIDATE
    assert by_id["lbl_ens"].status is EvidenceResolutionStatus.CANDIDATE
    assert by_id["lbl_bed"].area_pt2 == pytest.approx(30000.0, abs=1e-4)
    assert by_id["lbl_ens"].area_pt2 == pytest.approx(15000.0, abs=1e-4)
    assert by_id["lbl_bed"].candidate_id != by_id["lbl_ens"].candidate_id


def test_task4_separate_wet_area_tiling_from_general_flooring():
    scope = _scope()
    walls, door = _rect_walls_with_door(0.0, 0.0, 200.0, 100.0, prefix="rm", door_x0=80.0, door_x1=120.0)
    room_floor = recover_finished_floor_boundaries_shadow(
        scope=scope,
        wall_segments=walls,
        room_labels=[RoomLabelEvidence("lbl_rm", "LAUNDRY", (100.0, 50.0))],
        door_thresholds=[door],
    )[0]

    partition = partition_wet_area_tiling_shadow(
        room_floor=room_floor,
        wet_area_zones={
            "shower_hob": [(0.0, 0.0), (60.0, 0.0), (60.0, 50.0), (0.0, 50.0)],
            "vanity_splash": [(150.0, 0.0), (200.0, 0.0), (200.0, 40.0), (150.0, 40.0)],
        },
        firm_scale_pt_per_m=20.0,
    )
    assert partition.status is EvidenceResolutionStatus.CANDIDATE
    assert partition.diagnostic_only is True
    assert partition.commercial_projection_allowed is False
    assert partition.total_floor_area_pt2 == pytest.approx(20000.0, abs=1e-4)
    assert partition.wet_area_tiling_area_pt2 == pytest.approx(5000.0, abs=1e-4)
    assert partition.general_flooring_area_pt2 == pytest.approx(15000.0, abs=1e-4)
    assert partition.wet_area_tiling_area_pt2 + partition.general_flooring_area_pt2 == pytest.approx(
        partition.total_floor_area_pt2, abs=1e-6
    )
    assert partition.wet_area_tiling_m2 == pytest.approx(12.5, abs=1e-4)
    assert partition.general_flooring_m2 == pytest.approx(37.5, abs=1e-4)


def test_task6_authenticate_finished_wall_faces_against_original_drawings():
    scope = _scope()
    walls, door = _rect_walls_with_door(0.0, 0.0, 120.0, 80.0, prefix="wfa", door_x0=40.0, door_x1=70.0)
    room_floor = recover_finished_floor_boundaries_shadow(
        scope=scope,
        wall_segments=walls,
        room_labels=[RoomLabelEvidence("lbl_wfa", "BATH", (60.0, 40.0))],
        door_thresholds=[door],
    )[0]
    _, _, threshold_segs = resolve_door_threshold_floor_boundary_shadow(
        scope=scope,
        wall_segments=walls,
        door_thresholds=[door],
    )
    callouts = [
        WallFinishCalloutEvidence("c1", "WT-01", "wfa_r", ("ev_c1",)),
        WallFinishCalloutEvidence("c2", "PT-02", "wfa_t", ("ev_c2",)),
    ]
    auth = authenticate_finished_wall_faces_shadow(
        room_floor=room_floor,
        original_drawing_segments=tuple(walls) + threshold_segs,
        finish_callouts=callouts,
    )
    assert auth.status is EvidenceResolutionStatus.CANDIDATE
    assert auth.diagnostic_only is True
    assert auth.commercial_projection_allowed is False
    assert len(auth.authenticated_faces) == 4
    assert auth.uncorroborated_face_indices == ()
    finishes = {f.finish_code for f in auth.authenticated_faces if f.finish_code}
    assert finishes == {"WT-01", "PT-02"}


# ---------------------------------------------------------------------------
# 2. Look-Alike Negatives & Ambiguity / Conflict Abstentions
# ---------------------------------------------------------------------------


def test_unclosed_doorway_without_threshold_abstains():
    scope = _scope()
    walls, _door = _rect_walls_with_door(0.0, 0.0, 120.0, 100.0, prefix="open", door_x0=40.0, door_x1=75.0)
    results = recover_finished_floor_boundaries_shadow(
        scope=scope,
        wall_segments=walls,
        room_labels=[RoomLabelEvidence("lbl_open", "BATH", (60.0, 50.0))],
        door_thresholds=(),
    )
    assert results[0].status is EvidenceResolutionStatus.ABSTAINED
    assert results[0].area_pt2 is None


def test_uncorroborated_door_threshold_or_floating_jamb_abstains():
    scope = _scope()
    walls, _ = _rect_walls_with_door(0.0, 0.0, 120.0, 100.0, prefix="bad", door_x0=40.0, door_x1=75.0)

    uncorroborated = DoorThresholdEvidence("d1", (40.0, 0.0), (75.0, 0.0), False, True)
    st1, reasons1, _ = resolve_door_threshold_floor_boundary_shadow(
        scope=scope, wall_segments=walls, door_thresholds=[uncorroborated]
    )
    assert st1 is EvidenceResolutionStatus.ABSTAINED
    assert "uncorroborated_door_threshold_authority" in reasons1

    floating = DoorThresholdEvidence("d2", (42.0, 0.0), (75.0, 0.0), True, True)
    st2, reasons2, _ = resolve_door_threshold_floor_boundary_shadow(
        scope=scope, wall_segments=walls, door_thresholds=[floating]
    )
    assert st2 is EvidenceResolutionStatus.ABSTAINED
    assert "door_threshold_jamb_not_anchored_to_wall" in reasons2


def test_conflicting_room_labels_in_single_ring_fail_closed():
    scope = _scope()
    walls, door = _rect_walls_with_door(0.0, 0.0, 120.0, 100.0, prefix="conf", door_x0=40.0, door_x1=75.0)
    results = recover_finished_floor_boundaries_shadow(
        scope=scope,
        wall_segments=walls,
        room_labels=[
            RoomLabelEvidence("lbl_a", "BATHROOM", (40.0, 50.0)),
            RoomLabelEvidence("lbl_b", "ENSUITE", (80.0, 50.0)),
        ],
        door_thresholds=[door],
    )
    assert all(r.status is EvidenceResolutionStatus.CONFLICT for r in results)


def test_overlapping_or_out_of_bounds_wet_zones_conflict():
    scope = _scope()
    walls, door = _rect_walls_with_door(0.0, 0.0, 100.0, 100.0, prefix="wz", door_x0=40.0, door_x1=60.0)
    room_floor = recover_finished_floor_boundaries_shadow(
        scope=scope,
        wall_segments=walls,
        room_labels=[RoomLabelEvidence("lbl_wz", "BATH", (50.0, 50.0))],
        door_thresholds=[door],
    )[0]

    overlap = partition_wet_area_tiling_shadow(
        room_floor=room_floor,
        wet_area_zones={
            "z1": [(0.0, 0.0), (60.0, 0.0), (60.0, 60.0), (0.0, 60.0)],
            "z2": [(40.0, 40.0), (90.0, 40.0), (90.0, 90.0), (40.0, 90.0)],
        },
    )
    assert overlap.status is EvidenceResolutionStatus.CONFLICT

    exceeds = partition_wet_area_tiling_shadow(
        room_floor=room_floor,
        wet_area_zones={"z_out": [(80.0, 0.0), (130.0, 0.0), (130.0, 50.0), (80.0, 50.0)]},
    )
    assert exceeds.status is EvidenceResolutionStatus.CONFLICT


def test_uncorroborated_wall_face_abstains_and_conflicting_finish_conflicts():
    scope = _scope()
    walls, door = _rect_walls_with_door(0.0, 0.0, 100.0, 100.0, prefix="wf", door_x0=30.0, door_x1=60.0)
    room_floor = recover_finished_floor_boundaries_shadow(
        scope=scope,
        wall_segments=walls,
        room_labels=[RoomLabelEvidence("lbl_wf", "BATH", (50.0, 50.0))],
        door_thresholds=[door],
    )[0]
    _, _, threshold_segs = resolve_door_threshold_floor_boundary_shadow(
        scope=scope, wall_segments=walls, door_thresholds=[door]
    )

    # Drop one original wall segment -> must abstain!
    missing = authenticate_finished_wall_faces_shadow(
        room_floor=room_floor,
        original_drawing_segments=tuple(walls[:-1]) + threshold_segs,
    )
    assert missing.status is EvidenceResolutionStatus.ABSTAINED
    assert len(missing.uncorroborated_face_indices) == 1

    # Conflicting finish callouts on same wall -> must conflict!
    conflict = authenticate_finished_wall_faces_shadow(
        room_floor=room_floor,
        original_drawing_segments=tuple(walls) + threshold_segs,
        finish_callouts=[
            WallFinishCalloutEvidence("c1", "WT-01", "wf_r"),
            WallFinishCalloutEvidence("c2", "PT-99", "wf_r"),
        ],
    )
    assert conflict.status is EvidenceResolutionStatus.CONFLICT


# ---------------------------------------------------------------------------
# 3. Metamorphic, Invariance, Determinism & No-Mutation Tests
# ---------------------------------------------------------------------------


def test_translation_rotation_and_scale_metamorphic_invariance():
    scope = _scope()
    walls, door = _rect_walls_with_door(0.0, 0.0, 120.0, 80.0, prefix="meta", door_x0=40.0, door_x1=70.0)
    label = RoomLabelEvidence("lbl_m", "BATH", (60.0, 40.0))

    base = recover_finished_floor_boundaries_shadow(
        scope=scope, wall_segments=walls, room_labels=[label], door_thresholds=[door], firm_scale_pt_per_m=20.0
    )[0]

    dx, dy, theta, sf = 315.5, -142.25, math.radians(37.0), 2.5
    t_walls = [
        BoundarySegmentEvidence(
            s.segment_id,
            _transform_pt(s.start_pt, dx=dx, dy=dy, theta=theta, scale=sf),
            _transform_pt(s.end_pt, dx=dx, dy=dy, theta=theta, scale=sf),
            s.kind,
            s.source_evidence_ids,
            s.wall_id,
            s.opening_id,
        )
        for s in walls
    ]
    t_door = DoorThresholdEvidence(
        door.opening_id,
        _transform_pt(door.jamb_a, dx=dx, dy=dy, theta=theta, scale=sf),
        _transform_pt(door.jamb_b, dx=dx, dy=dy, theta=theta, scale=sf),
        True,
        True,
    )
    t_label = RoomLabelEvidence(
        label.label_id,
        label.label_text,
        _transform_pt(label.anchor_pt, dx=dx, dy=dy, theta=theta, scale=sf),
    )

    transformed = recover_finished_floor_boundaries_shadow(
        scope=scope,
        wall_segments=t_walls,
        room_labels=[t_label],
        door_thresholds=[t_door],
        firm_scale_pt_per_m=20.0 * sf,
    )[0]
    assert transformed.status is EvidenceResolutionStatus.CANDIDATE
    assert transformed.area_pt2 == pytest.approx(base.area_pt2 * sf * sf, rel=1e-5)
    assert transformed.area_m2 == pytest.approx(base.area_m2, rel=1e-5)
    assert transformed.vertex_count == base.vertex_count


def test_input_order_and_segment_splitting_invariance():
    scope = _scope()
    walls, door = _rect_walls_with_door(0.0, 0.0, 120.0, 80.0, prefix="inv", door_x0=40.0, door_x1=70.0)
    label = RoomLabelEvidence("lbl_inv", "BATH", (60.0, 40.0))

    base = recover_finished_floor_boundaries_shadow(
        scope=scope, wall_segments=walls, room_labels=[label], door_thresholds=[door]
    )[0]

    # Split top wall into 3 collinear sub-segments and reverse segment order + flip endpoints!
    split_walls = [
        BoundarySegmentEvidence("inv_t1", (120.0, 80.0), (80.0, 80.0), "wall_face", (), "inv_w_top"),
        BoundarySegmentEvidence("inv_t2", (40.0, 80.0), (80.0, 80.0), "wall_face", (), "inv_w_top"),
        BoundarySegmentEvidence("inv_t3", (40.0, 80.0), (0.0, 80.0), "wall_face", (), "inv_w_top"),
    ] + [
        BoundarySegmentEvidence(s.segment_id, s.end_pt, s.start_pt, s.kind, s.source_evidence_ids, s.wall_id)
        for s in reversed(walls)
        if s.segment_id != "inv_t"
    ]

    reordered = recover_finished_floor_boundaries_shadow(
        scope=scope, wall_segments=split_walls, room_labels=[label], door_thresholds=[door]
    )[0]
    assert reordered.status is EvidenceResolutionStatus.CANDIDATE
    assert reordered.polygon_pdf_pts == base.polygon_pdf_pts
    assert reordered.area_pt2 == base.area_pt2
    assert reordered.perimeter_pt == base.perimeter_pt
    assert reordered.candidate_id == base.candidate_id


def test_unrelated_content_and_viewport_expansion_invariance():
    scope = _scope()
    walls, door = _rect_walls_with_door(0.0, 0.0, 120.0, 80.0, prefix="vp", door_x0=40.0, door_x1=70.0)
    label = RoomLabelEvidence("lbl_vp", "BATH", (60.0, 40.0))

    base = recover_finished_floor_boundaries_shadow(
        scope=scope, wall_segments=walls, room_labels=[label], door_thresholds=[door]
    )[0]

    unrelated = [
        BoundarySegmentEvidence("far_1", (500.0, 500.0), (600.0, 500.0), "wall_face"),
        BoundarySegmentEvidence("far_2", (600.0, 500.0), (600.0, 600.0), "wall_face"),
        BoundarySegmentEvidence("far_3", (600.0, 600.0), (500.0, 600.0), "wall_face"),
        BoundarySegmentEvidence("far_4", (500.0, 600.0), (500.0, 500.0), "wall_face"),
        BoundarySegmentEvidence("spur_1", (120.0, 80.0), (160.0, 110.0), "wall_face"),
    ]
    expanded = recover_finished_floor_boundaries_shadow(
        scope=scope, wall_segments=walls + unrelated, room_labels=[label], door_thresholds=[door]
    )[0]
    assert expanded.polygon_pdf_pts == base.polygon_pdf_pts
    assert expanded.area_pt2 == base.area_pt2
    assert expanded.candidate_id == base.candidate_id


def test_deterministic_replay_no_mutation_and_no_project_shortcuts():
    scope = _scope()
    walls, door = _rect_walls_with_door(0.0, 0.0, 120.0, 80.0, prefix="det", door_x0=40.0, door_x1=70.0)
    labels = [RoomLabelEvidence("lbl_det", "BATH", (60.0, 40.0))]
    walls_before = copy.deepcopy(walls)
    labels_before = copy.deepcopy(labels)

    r1 = recover_finished_floor_boundaries_shadow(
        scope=scope, wall_segments=walls, room_labels=labels, door_thresholds=[door]
    )
    r2 = recover_finished_floor_boundaries_shadow(
        scope=scope, wall_segments=walls, room_labels=labels, door_thresholds=[door]
    )
    assert r1 == r2
    assert walls == walls_before
    assert labels == labels_before

    # Verify zero project-specific shortcuts or benchmark names in the module source.
    src = (Path(__file__).resolve().parents[1] / "pb_floor_wall_boundary_recovery_shadow.py").read_text(encoding="utf-8")
    for forbidden in ("Q5446", "Acacia", "Lot16", "Maryborough", "3Laurel"):
        assert forbidden.lower() not in src.lower()
