"""Tests for generic multi-wall open-plan room-face composition shadow (Item 2)."""
from __future__ import annotations

from pathlib import Path
from dataclasses import replace

import pytest

from pb_source_multi_wall_open_room_face_shadow import (
    MarkedOpeningOrFinishThresholdInput,
    SourceWallSegmentInput,
    compose_multi_wall_open_room_face_shadow,
)
from tools.audit_no_job_specific_shared_rules import audit_shared_source

_SHA = "b" * 64


def _w(wid: str, p1, p2, *, sha=_SHA, page="1", vp="vp_1"):
    return SourceWallSegmentInput(
        segment_id=wid, p1_pts=p1, p2_pts=p2, stroke_width_pt=1.2,
        source_sha256=sha, page_id=page, viewport_id=vp,
    )


def _t(tid: str, kind: str, p1, p2, *, witness="wit_1", sha=_SHA, page="1", vp="vp_1"):
    return MarkedOpeningOrFinishThresholdInput(
        threshold_id=tid, kind=kind, p1_pts=p1, p2_pts=p2,
        witness_record_id=witness, source_sha256=sha, page_id=page, viewport_id=vp,
    )


def test_open_plan_l_shaped_room_composed_from_walls_and_witnessed_thresholds():
    # L-shaped living/dining zone: 5 walls + 1 doorway span + 1 finish transition line
    walls = (
        _w("w1", (0, 0), (100, 0)),
        _w("w2", (100, 0), (100, 40)),
        _w("w3", (100, 60), (100, 80)),      # 20pt opening gap between y=40..60
        _w("w4", (100, 80), (40, 80)),
        _w("w5", (0, 60), (0, 0)),
    )
    thresholds = (
        _t("t_door", "opening_span", (100, 40), (100, 60), witness="op_wit_1"),
        _t("t_fin1", "finish_transition", (40, 80), (40, 60), witness="fin_wit_1"),
        _t("t_fin2", "finish_transition", (40, 60), (0, 60), witness="fin_wit_2"),
    )
    res = compose_multi_wall_open_room_face_shadow(
        wall_segments=walls,
        thresholds=thresholds,
        room_label="OPEN_ZONE",
        room_label_anchor_pts=(50.0, 30.0),
        source_sha256=_SHA,
        page_id="1",
        viewport_id="vp_1",
        mm_per_pt_x=35.2778,
        mm_per_pt_y=35.2778,
    )
    assert res.resolved is True
    assert res.status == "CANDIDATE_MULTI_WALL_ROOM_FACE_COMPOSED"
    # Area = 100*80 - 40*20 = 7200 pts^2
    assert abs((res.area_pts2 or 0.0) - 7200.0) < 1e-2
    assert res.area_m2_non_commercial is not None and res.area_m2_non_commercial > 0
    assert res.commercial_projection_allowed is False
    assert res.shadow_only is True
    assert len(res.contributing_wall_segment_ids) == 5
    assert set(res.contributing_threshold_ids) == {"t_door", "t_fin1", "t_fin2"}


def test_unclosed_leak_without_threshold_abstains():
    walls = (
        _w("w1", (0, 0), (100, 0)),
        _w("w2", (100, 0), (100, 40)),
        _w("w3", (100, 60), (100, 80)),
        _w("w4", (100, 80), (0, 80)),
        _w("w5", (0, 80), (0, 0)),
    )
    res = compose_multi_wall_open_room_face_shadow(
        wall_segments=walls, thresholds=(),
        room_label="OPEN_ZONE", room_label_anchor_pts=(50.0, 40.0),
        source_sha256=_SHA, page_id="1", viewport_id="vp_1",
    )
    assert res.resolved is False
    assert "open_room_boundary_unclosed" in res.reason_codes


def test_unwitnessed_threshold_or_cross_revision_lineage_rejected():
    walls = (
        _w("w1", (0, 0), (100, 0)),
        _w("w2", (100, 0), (100, 80)),
        _w("w3", (100, 80), (0, 80)),
    )
    bad_t = (_t("t1", "finish_transition", (0, 80), (0, 0), witness=""),)
    r1 = compose_multi_wall_open_room_face_shadow(
        wall_segments=walls, thresholds=bad_t,
        room_label="R1", room_label_anchor_pts=(50.0, 40.0),
        source_sha256=_SHA, page_id="1", viewport_id="vp_1",
    )
    assert r1.resolved is False
    assert "unwitnessed_threshold_chord_rejected" in r1.reason_codes

    cross_sha = (_t("t1", "finish_transition", (0, 80), (0, 0), witness="ok", sha="c" * 64),)
    r2 = compose_multi_wall_open_room_face_shadow(
        wall_segments=walls, thresholds=cross_sha,
        room_label="R1", room_label_anchor_pts=(50.0, 40.0),
        source_sha256=_SHA, page_id="1", viewport_id="vp_1",
    )
    assert r2.resolved is False
    assert "lineage_mismatch_rejected" in r2.reason_codes


def test_threshold_only_box_without_sufficient_wall_support_rejected():
    walls = (_w("w1", (0, 0), (10, 0)),)
    thresholds = (
        _t("t1", "finish_transition", (10, 0), (100, 0)),
        _t("t2", "finish_transition", (100, 0), (100, 80)),
        _t("t3", "finish_transition", (100, 80), (0, 80)),
        _t("t4", "finish_transition", (0, 80), (0, 0)),
    )
    res = compose_multi_wall_open_room_face_shadow(
        wall_segments=walls, thresholds=thresholds,
        room_label="FAKE_BOX", room_label_anchor_pts=(50.0, 40.0),
        source_sha256=_SHA, page_id="1", viewport_id="vp_1",
    )
    assert res.resolved is False
    assert "wall_boundary_support_insufficient" in res.reason_codes


def test_zero_job_specific_shared_source_rules():
    path = Path(__file__).resolve().parents[1] / "pb_source_multi_wall_open_room_face_shadow.py"
    assert audit_shared_source(path.read_text(encoding="utf-8"), filename=path.name) == ()


def _compose(walls, thresholds=(), **kwargs):
    return compose_multi_wall_open_room_face_shadow(
        wall_segments=walls, thresholds=thresholds,
        room_label="ROOM", room_label_anchor_pts=(50, 40),
        source_sha256=_SHA, page_id="1", viewport_id="vp_1",
        **kwargs,
    )


@pytest.mark.parametrize("reverse", [False, True])
def test_duplicate_wall_strokes_cannot_supply_missing_perimeter(reverse):
    wall = _w("w", (0, 0), (100, 0))
    duplicates = tuple(replace(wall, segment_id=f"w{i}") for i in range(5))
    if reverse:
        duplicates = tuple(replace(w, p1_pts=w.p2_pts, p2_pts=w.p1_pts) for w in duplicates)
    thresholds = (
        _t("right", "finish_transition", (100, 0), (100, 80)),
        _t("top", "finish_transition", (100, 80), (0, 80)),
        _t("left", "finish_transition", (0, 80), (0, 0)),
    )
    result = _compose(duplicates, thresholds)
    assert not result.resolved
    assert result.reason_codes == ("wall_boundary_support_insufficient",)


def test_overlapping_wall_observations_count_their_union_once():
    walls = (
        _w("bottom", (0, 0), (100, 0)),
        _w("bottom_partial", (20, 0), (80, 0)),
        _w("right", (100, 0), (100, 80)),
    )
    thresholds = (
        _t("top", "finish_transition", (100, 80), (0, 80)),
        _t("left", "finish_transition", (0, 80), (0, 0)),
    )
    result = _compose(walls, thresholds)
    assert result.resolved
    assert result.wall_perimeter_fraction == 0.5
    assert result.area_pts2 == 8000
    assert set(result.contributing_wall_segment_ids) == {"bottom", "bottom_partial", "right"}


def test_nearby_wall_is_not_boundary_support():
    walls = (
        _w("bottom", (0, 0), (100, 0)),
        _w("right", (100, 0), (100, 80)),
        _w("near_top", (0, 80.125), (100, 80.125)),
    )
    thresholds = (
        _t("top", "finish_transition", (100, 80), (0, 80)),
        _t("left", "finish_transition", (0, 80), (0, 0)),
    )
    result = _compose(walls, thresholds, endpoint_snap_pt=0.125)
    assert result.resolved
    assert result.wall_perimeter_fraction == 0.5
    assert result.contributing_wall_segment_ids == ("bottom", "right")


def test_room_with_inner_boundary_abstains_until_holes_are_represented():
    walls = tuple(
        _w(f"w{i}", a, b)
        for i, (a, b) in enumerate((
            ((0, 0), (100, 0)), ((100, 0), (100, 80)),
            ((100, 80), (0, 80)), ((0, 80), (0, 0)),
            ((70, 50), (90, 50)), ((90, 50), (90, 70)),
            ((90, 70), (70, 70)), ((70, 70), (70, 50)),
        ))
    )
    result = _compose(walls)
    assert not result.resolved
    assert result.area_pts2 is None
    assert result.polygon_pdf_pts == ()
    assert result.reason_codes == ("room_face_interior_boundaries_unrepresented",)


def test_open_plan_sections_share_one_geometry_identity():
    walls = (
        _w("bottom", (0, 0), (100, 0)), _w("right", (100, 0), (100, 80)),
        _w("top", (100, 80), (0, 80)), _w("left", (0, 80), (0, 0)),
    )

    def section(label, anchor, segments):
        return compose_multi_wall_open_room_face_shadow(
            wall_segments=segments, thresholds=(), room_label=label,
            room_label_anchor_pts=anchor, source_sha256=_SHA,
            page_id="1", viewport_id="vp_1",
        )

    first = section("SECTION A", (25, 40), walls)
    reversed_walls = tuple(replace(w, p1_pts=w.p2_pts, p2_pts=w.p1_pts) for w in reversed(walls))
    second = section("SECTION B", (75, 40), reversed_walls)
    assert first.resolved and second.resolved
    assert first.room_label != second.room_label
    assert first.face_digest_sha256 == second.face_digest_sha256
    assert first.polygon_pdf_pts == second.polygon_pdf_pts
    assert first.area_pts2 == second.area_pts2 == 8000


def test_witnessed_threshold_keeps_separate_faces_and_identities():
    walls = (
        _w("bottom", (0, 0), (100, 0)), _w("right", (100, 0), (100, 80)),
        _w("top", (100, 80), (0, 80)), _w("left", (0, 80), (0, 0)),
    )
    threshold = _t("transition", "finish_transition", (50, 0), (50, 80))
    results = [
        compose_multi_wall_open_room_face_shadow(
            wall_segments=walls, thresholds=(threshold,), room_label="ROOM",
            room_label_anchor_pts=anchor, source_sha256=_SHA,
            page_id="1", viewport_id="vp_1",
        )
        for anchor in ((25, 40), (75, 40))
    ]
    assert all(r.resolved and r.area_pts2 == 4000 for r in results)
    assert all(r.contributing_threshold_ids == ("transition",) for r in results)
    assert results[0].face_digest_sha256 != results[1].face_digest_sha256


@pytest.mark.parametrize("fault", ["duplicate", "nan_point", "zero_stroke", "bad_snap", "weak_support"])
def test_invalid_boundary_evidence_abstains(fault):
    walls = (
        _w("a", (0, 0), (100, 0)), _w("b", (100, 0), (100, 80)),
        _w("c", (100, 80), (0, 80)), _w("d", (0, 80), (0, 0)),
    )
    kwargs = {}
    if fault == "duplicate":
        walls = (*walls, replace(walls[0], p2_pts=(50, 0)))
    elif fault == "nan_point":
        walls = (replace(walls[0], p1_pts=(float("nan"), 0)), *walls[1:])
    elif fault == "zero_stroke":
        walls = (replace(walls[0], stroke_width_pt=0), *walls[1:])
    elif fault == "bad_snap":
        kwargs["endpoint_snap_pt"] = float("nan")
    else:
        kwargs["min_wall_perimeter_fraction"] = 0.01
    result = _compose(walls, **kwargs)
    assert not result.resolved
    assert result.reason_codes == ("invalid_or_duplicate_boundary_evidence",)


@pytest.mark.parametrize("scale", [True, float("inf"), float("nan")])
def test_invalid_scale_cannot_compute_metric_area(scale):
    walls = (
        _w("a", (0, 0), (100, 0)), _w("b", (100, 0), (100, 80)),
        _w("c", (100, 80), (0, 80)), _w("d", (0, 80), (0, 0)),
    )
    result = _compose(walls, mm_per_pt_x=scale, mm_per_pt_y=35.0)
    assert result.resolved
    assert result.area_m2_non_commercial is None
