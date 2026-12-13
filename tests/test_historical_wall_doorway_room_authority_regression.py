"""Permanent regression: recovered walls/doorways/rooms stay non-authoritative until firm seams.

Locks the owner checklist that recovery code may restore legitimate geometry and
doorway closures, authenticate physical-room candidates, and connect only through
existing review/preview contracts — never invent FIRM measurement or commercial
publishable authority from recovery alone.
"""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest


def test_historical_wall_recovery_never_self_authorizes_measurement(monkeypatch):
    import pb_source_historical_wall_recovery_review as review
    from shapely.geometry import box

    rows = [{} for _ in range(6)]

    def strip(*ids):
        return NS(native_path_indices=lambda: ids, polygon=box(0, 0, 10, 2))

    monkeypatch.setattr(review, "_clip_drawing_items", lambda r, v: r)
    monkeypatch.setattr(review, "_entry_primitive_count", lambda r: 6)
    monkeypatch.setattr(review, "collect_source_black_segmented_door_swings", lambda r: ())
    monkeypatch.setattr(review, "_collect_stroke_pair_strips", lambda r: [strip(0, 1)])
    monkeypatch.setattr(
        review, "_collect_merged_collinear_dark_face_strips", lambda r: [strip(2, 3)]
    )
    monkeypatch.setattr(review, "recover_source_painted_body_strips", lambda r: [])
    monkeypatch.setattr(
        review,
        "_collect_door_jamb_return_strips",
        lambda r, w, hosts: [strip(4, 5)] if len(hosts) == 1 else [],
    )
    out = review.review_scoped_historical_wall_candidates(rows, viewport=(0, 0, 20, 20))
    assert out is not None
    for row in (
        *out["merged_face_candidates"],
        *out["door_jamb_candidates"],
        *out.get("double_outline_junction_candidates", ()),
        *out.get("source_painted_body_candidates", ()),
    ):
        assert row["physical_wall_authenticated"] is False
        assert row["measurement_authorized"] is False
        assert row["commercial_publishable"] is False


def test_doorway_frame_host_lineage_connects_to_canonical_trace_authority():
    """Framed swing recovery must survive the existing canonical identity gate."""
    from pb_canonical_source_trace_runtime import (
        CanonicalSourceTraceRouteError,
        _require_opening_identity,
    )
    import pb_next_wall_ring_preview as preview
    from test_source_wall_outline_continuity_shadow import Sheet, _door_scene

    sheet = Sheet()
    walls, _door = _door_scene(sheet)
    strips = tuple(
        NS(polygon=p, native_path_indices=lambda i=i: (i,))
        for i, p in enumerate(sorted(walls.geoms, key=lambda p: p.bounds), start=500)
    )
    arc = dict(arc=100, leaf=101, centre=(200.0, 100.0), closed_tip=(252.0, 100.0))
    ((closure, barrier),) = preview._recover_unplaced_framed_swings(
        sheet.rows, strips, (arc,), (), (), (), source_sha256="a" * 64, page_index=0
    )
    row = dict(
        trace_opening_id=closure.closure_id,
        source_sha256="a" * 64,
        page_index=0,
        kind=closure.kind,
        horizontal=closure.horizontal,
        bounds_pdf_pts=list(barrier.bounds),
        native_path_indices=list(closure.native_path_indices),
        native_word_refs=[],
        wall_path_indices=list(closure.wall_path_indices),
        frame_host_paths=list(closure.frame_host_paths),
        physical_opening_authenticated=False,
        measurement_authorized=False,
        commercial_publishable=False,
    )
    _require_opening_identity(row)
    assert row["measurement_authorized"] is False
    assert row["commercial_publishable"] is False
    with pytest.raises(CanonicalSourceTraceRouteError, match="frame_host_lineage"):
        _require_opening_identity(dict(row, frame_host_paths=[500, 502]))


def test_paired_jamb_retry_requires_labelled_physical_room_candidate():
    import pb_source_historical_wall_recovery_review as review

    def state(strips=(), rooms=(), closures=()):
        return NS(strips=dict.fromkeys(strips), fills={}, closures=dict.fromkeys(closures)), NS(
            rings=rooms, closures=[NS(closure_id=c) for c in closures]
        )

    old, before = state(("old",))
    room = NS(
        record_id="r",
        status=NS(value="candidate"),
        polygon_pdf_pts=((2, 2), (20, 2), (20, 20), (2, 20)),
        interior_hole_rings_pdf_pts=(),
    )
    rec, after = state(("old", "new"), (room,))
    # Unlabelled new room must not authenticate through recovery retry.
    assert not review.accepts_paired_jamb_retry(
        before, after, old, rec, viewport=(0, 0, 30, 30), source_words=[]
    )
    # Labelled candidate may accept topology retry; still not measurement authority.
    assert review.accepts_paired_jamb_retry(
        before,
        after,
        old,
        rec,
        viewport=(0, 0, 30, 30),
        source_words=[(5, 5, 10, 8, "OFFICE", 0, 0, 0)],
    )
