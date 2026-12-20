"""Cursor CUR-B02 grouped physical room closure — never FIRM / never invents walls."""
from __future__ import annotations

from types import SimpleNamespace

from pb_migration_contracts import EvidenceResolutionStatus
from pb_cursor_grouped_physical_room_closure_shadow import (
    candidate_room_rings,
    needs_outline_continuity_retry,
    public_summary_packet,
    resolve_grouped_physical_room_closure,
)
from pb_layered_wall_doorway_room_ring_shadow import REASON_OPEN_EXTERIOR


def _ring(*, record_id="ring-1", hole_count=0, holes=(), status=None, pts=None):
    poly = pts or ((0.0, 0.0), (100.0, 0.0), (100.0, 80.0), (0.0, 80.0), (0.0, 0.0))
    return SimpleNamespace(
        record_id=record_id,
        status=status or EvidenceResolutionStatus.CANDIDATE,
        polygon_pdf_pts=poly,
        hole_count=hole_count,
        interior_hole_rings_pdf_pts=holes,
        edge_owner_ids=tuple(f"e{i}" for i in range(len(poly))),
        source_sha256="a" * 64,
        page_index=6,
        reason_codes=(),
    )


def _result(*, rings=(), reason_codes=()):
    return SimpleNamespace(
        rings=tuple(rings),
        reason_codes=tuple(reason_codes),
        status=EvidenceResolutionStatus.CANDIDATE if rings else EvidenceResolutionStatus.ABSTAINED,
        closures=(),
        wall_strip_count=0,
        wall_gap_count=0,
        unresolved_gap_count=0,
    )


def test_needs_outline_retry_on_open_to_exterior():
    ordinary = _result(reason_codes=(REASON_OPEN_EXTERIOR,))
    assert needs_outline_continuity_retry(ordinary) is True
    assert needs_outline_continuity_retry(None) is True
    closed = _result(rings=(_ring(),))
    assert needs_outline_continuity_retry(closed) is False
    assert len(candidate_room_rings(closed)) == 1


def test_outline_retry_adopts_closed_candidates_without_firm():
    ordinary = _result(reason_codes=(REASON_OPEN_EXTERIOR,))
    outlined = _result(rings=(_ring(record_id="closed-parent"),))

    packet = resolve_grouped_physical_room_closure(
        (),
        source_sha256="a" * 64,
        page_index=6,
        ordinary_result=ordinary,
        outline_ring_result=outlined,
        open_section_labels=(),
    )
    assert packet["status"] == "CANDIDATE"
    assert packet["used_outline_continuity"] is True
    assert packet["adopt_ring_result_for_live_preview"] is True
    assert packet["measurement_authorized"] is False
    assert packet["commercial_publishable"] is False
    assert packet["invents_walls"] is False
    assert packet["wall_authority"] is False
    assert packet["ring_result"] is outlined
    summary = public_summary_packet(packet)
    assert "ring_result" not in summary
    assert summary["candidate_ring_count"] == 1


def test_hole_aware_parent_gets_boundary_and_metric_hooks():
    """Interior holes are exclusions, not invented section partitions."""
    hole = ((20.0, 20.0), (40.0, 20.0), (40.0, 40.0), (20.0, 40.0), (20.0, 20.0))
    parent = _ring(record_id="parent-hole", hole_count=1, holes=(hole,))
    # Labels: LIVING and DINING inside parent (open-plan group needs >=2)
    words = [
        (10, 10, 30, 18, "LIVING", 0, 0, 0),
        (50, 10, 70, 18, "DINING", 0, 1, 0),
    ]
    ordinary = _result(rings=(parent,))

    packet = resolve_grouped_physical_room_closure(
        (),
        source_sha256="a" * 64,
        page_index=6,
        native_words=words,
        ordinary_result=ordinary,
        open_section_labels=("LIVING", "DINING"),
        family="floor",
    )
    assert packet["status"] == "CANDIDATE"
    assert packet["used_outline_continuity"] is False
    assert packet["measurement_authorized"] is False
    assert packet["commercial_publishable"] is False
    # Boundary / metric hooks may abstain on incomplete ownership geometry,
    # but must never invent walls or flip commercial authority.
    for row in packet["boundary_packets"]:
        assert row.get("commercial_publishable") is False
        assert row.get("measurement_authorized") is False
    for row in packet["metric_packets"]:
        assert row.get("commercial_publishable") is False
        assert row.get("measurement_authorized") is False
    for row in packet["commercial_parent_room_receipts"]:
        assert row.get("commercial_publishable") is False
        assert row.get("measurement_authorized") is False


def test_ordinary_candidates_skip_outline_builder():
    calls = {"n": 0}

    def boom(_drawings):
        calls["n"] += 1
        raise AssertionError("outline builder must not run when ordinary closed")

    ordinary = _result(rings=(_ring(),))
    packet = resolve_grouped_physical_room_closure(
        (),
        source_sha256="a" * 64,
        page_index=0,
        ordinary_result=ordinary,
        outline_builder=boom,
    )
    assert calls["n"] == 0
    assert packet["used_outline_continuity"] is False
    assert packet["status"] == "CANDIDATE"


def test_production_review_reuses_exact_canonical_result_and_rejects_foreign_scope(monkeypatch):
    import pb_cursor_grouped_physical_room_closure_shadow as mod
    import pb_source_interior_face_open_plan_runtime as open_plan
    monkeypatch.setattr(open_plan, "_open_section_labels_present", lambda words: ("LIVING", "DINING"))
    def no_retry(*args, **kwargs):
        raise AssertionError("production review must not retrace")
    monkeypatch.setattr(mod, "build_outline_continuity_room_rings", no_retry)
    ordinary = _result(rings=(_ring(),), reason_codes=(REASON_OPEN_EXTERIOR,))
    page = SimpleNamespace(get_text=lambda mode: [])
    floor = SimpleNamespace(classification="floor_plan", page_index=6, is_mixed_sheet=False)
    args = dict(result=ordinary, page=page, page_role=floor, source_route="native_vector",
                source_sha256="a"*64, page_index=6)
    packet = mod.review_existing_canonical_grouped_rooms((), **args)
    assert packet["status"] == "CANDIDATE"
    assert not packet["adopt_ring_result_for_live_preview"]
    assert not packet["measurement_authorized"]
    assert mod.review_existing_canonical_grouped_rooms((), **dict(args, source_route="tiled_raster_underlay")) is None
    assert mod.review_existing_canonical_grouped_rooms((), **dict(args, page_role=SimpleNamespace(classification="not_floor_plan", page_index=6))) is None
    assert mod.review_existing_canonical_grouped_rooms((), **dict(args, page_role=SimpleNamespace(classification="floor_plan", page_index=5))) is None
    assert mod.review_existing_canonical_grouped_rooms((), **dict(args, page_role=SimpleNamespace(classification="floor_plan", page_index=6, is_mixed_sheet=True))) is None
