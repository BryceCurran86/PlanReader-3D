"""Regression: historical recovered room IDs survive canonical transport."""
import copy

import pytest

from pb_migration_contracts import layered_room_ring_identity, stable_contract_id
from pb_canonical_source_trace_runtime import (
    CanonicalSourceTraceRouteError, _require_room_identity,
    _require_room_geometry_integrity,
)


def room(extended=True):
    row = {
        "source_sha256": "a" * 64, "page_index": 6,
        "polygon_pdf_pts": [[0., 0.], [10., 0.], [10., 10.], [0., 10.]],
        "interior_hole_rings_pdf_pts": [[[2.123456789, 2.], [4., 2.],
                                         [4., 4.], [2.123456789, 4.]]],
        "bounding_closure_ids": [],
        "bounding_wall_path_indices": [1, 2],
        "edge_owner_ids": [["layered_wall_strip:1"]] * 4,
        "reason_codes": ["layered_wall_ring_closed_by_source_ink"],
        "status": "candidate",
    }
    payload = dict(source_sha256=row["source_sha256"], page_index=6,
                   polygon=row["polygon_pdf_pts"], closures=[],
                   reasons=row["reason_codes"], owners=row["edge_owner_ids"])
    if extended:
        row["bounding_wall_path_indices_per_hole"] = [[2]]
        payload.update(interior_hole_rings=row["interior_hole_rings_pdf_pts"],
                       interior_wall_paths=[[2]])
    row["trace_room_id"] = stable_contract_id(
        "layered_wall_doorway_room_ring", payload, digest_chars=32)
    return row


@pytest.mark.parametrize("extended", [True, False])
def test_historical_and_next_identities_preserved(extended):
    row = room(extended)
    _require_room_geometry_integrity([row])
    _require_room_identity(row)


@pytest.mark.parametrize("field,value", [
    ("interior_hole_rings_pdf_pts", [[[2.5, 2.], [4., 2.], [4., 4.], [2.5, 4.]]]),
    ("bounding_wall_path_indices_per_hole", [[1]]),
    ("bounding_wall_path_indices_per_hole", [[999]]),
    ("bounding_wall_path_indices_per_hole", []),
])
def test_extended_identity_rejects_changed_geometry_or_ownership(field, value):
    row = room()
    row[field] = value
    with pytest.raises(CanonicalSourceTraceRouteError):
        _require_room_identity(row)


def test_no_holes_preserve_original_payload():
    row = room(False)
    args = dict(source_sha256=row["source_sha256"], page_index=6,
                polygon=row["polygon_pdf_pts"], closures=[],
                reasons=row["reason_codes"], owners=row["edge_owner_ids"])
    assert layered_room_ring_identity(**args, interior_hole_rings=(),
                                     interior_wall_paths=()) == row["trace_room_id"]


def test_incomplete_hole_support_is_not_invented():
    row = room()
    row["bounding_wall_path_indices_per_hole"] = [[]]
    row["trace_room_id"] = layered_room_ring_identity(
        source_sha256=row["source_sha256"], page_index=6,
        polygon=row["polygon_pdf_pts"], closures=[],
        reasons=row["reason_codes"], owners=row["edge_owner_ids"],
        interior_hole_rings=row["interior_hole_rings_pdf_pts"],
        interior_wall_paths=[[]])
    _require_room_identity(row)
    assert row["bounding_wall_path_indices_per_hole"] == [[]]
