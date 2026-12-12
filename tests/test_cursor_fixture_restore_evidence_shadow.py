"""Cursor FX01/FX02 fixture restore evidence — never FIRM / wall topology."""
from __future__ import annotations

import fitz

from pb_cursor_fixture_restore_evidence_shadow import (
    classify_fixture_type_token,
    cursor_fixture_restore_evidence_packet,
    fx01_immutable_blanked_fixture_receipts,
    fx02_typed_fixture_identity_candidates,
)


def _stroke(a, b, **kw):
    return dict(
        type="s",
        color=(0.0, 0.0, 0.0),
        width=0.5,
        items=[("l", fitz.Point(*a), fitz.Point(*b))],
        **kw,
    )


def test_classify_fixture_type_token_unique_families():
    assert classify_fixture_type_token("HAND BASIN") == "plumbing_sanitary"
    assert classify_fixture_type_token("A-FURNITURE") == "furnishings"
    assert classify_fixture_type_token("kitchen joinery") == "kitchen_joinery"
    assert classify_fixture_type_token("WALL") is None
    assert classify_fixture_type_token("basin furniture") is None  # ambiguous


def test_fx01_retains_blanked_path_indices_immutably():
    drawings = [
        _stroke((0, 0), (10, 0), layer="WALL"),
        _stroke((1, 1), (2, 2), layer="Furniture"),
        _stroke((3, 3), (4, 4), layer="Fixtures"),
    ]
    packet = fx01_immutable_blanked_fixture_receipts(
        drawings,
        blanked_path_indices=(1, 2),
        blanking_counts={"named_nonstructural": 2},
        page_index=0,
        source_sha256="a" * 64,
    )
    assert packet["status"] == "CANDIDATE"
    assert packet["path_index_length_preserved"] is True
    assert packet["wall_authority"] is False
    assert packet["introduces_fixture_into_wall_topology"] is False
    idxs = {r["native_path_index"] for r in packet["receipts"]}
    assert idxs == {1, 2}
    assert all(r["source_sha256"] == "a" * 64 for r in packet["receipts"])
    assert all(r["page_index"] == 0 for r in packet["receipts"])


def test_fx02_typed_and_review_candidates():
    drawings = [
        _stroke((0, 0), (10, 0), layer="WALL"),
        _stroke((1, 1), (2, 2), layer="Furniture"),
        _stroke((5, 5), (6, 6), layer="A-SANITARY"),
    ]
    words = (
        (10.0, 10.0, 40.0, 18.0, "BASIN", 0, 0, 0),
        (50.0, 10.0, 80.0, 18.0, "THING", 0, 1, 0),
    )
    legend = ("HB", "HAND BASIN", "XX", "UNKNOWN WIDGET")
    packet = fx02_typed_fixture_identity_candidates(
        drawings=drawings,
        words=words,
        legend_lines=legend,
        blanked_path_indices=(1, 2),
        page_index=2,
    )
    assert packet["measurement_authorized"] is False
    assert packet["commercial_publishable"] is False
    assert packet["typed_count"] >= 1
    types = {c["fixture_type"] for c in packet["candidates"] if c.get("fixture_type")}
    assert "plumbing_sanitary" in types
    assert any(c.get("legend_code") == "HB" for c in packet["candidates"])


def test_full_packet_never_grants_host_or_wall():
    drawings = [
        _stroke((0, 0), (40, 0), layer="WALL"),
        _stroke((40, 0), (40, 20), layer="A-DOOR"),
        _stroke((5, 5), (8, 8), layer="Furniture"),
        _stroke((12, 12), (14, 14), layer="Fixtures"),
    ]
    packet = cursor_fixture_restore_evidence_packet(
        drawings,
        words=((20.0, 20.0, 50.0, 28.0, "SINK", 0, 0, 0),),
        legend_lines=("SK", "SINK"),
        page_index=0,
        source_sha256="b" * 64,
    )
    assert packet["wall_authority"] is False
    assert packet["host_authenticated"] is False
    assert packet["measurement_authorized"] is False
    assert packet["commercial_publishable"] is False
    assert packet["introduces_fixture_into_wall_topology"] is False
    assert packet["ready_for_fx03_host_bind"] is False
    assert packet["live_preview_attachable"] is True
    fx01 = packet["fx01_immutable_blanked_fixture_receipts"]
    assert fx01["path_index_length_preserved"] is True
    removal = packet["removal_verification"]
    assert removal["path_index_length_preserved"] is True
    assert 0 in removal["retained_protected_path_indices"]
    assert 1 in removal["retained_protected_path_indices"]
