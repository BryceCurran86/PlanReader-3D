"""Fail-closed canonical room edge-owner lineage at the production boundary."""
from __future__ import annotations

from copy import deepcopy

import pytest

from pb_canonical_source_trace_runtime import (
    CanonicalSourceTraceRouteError,
    _require_room_boundary_lineage,
    _require_room_identity,
)
from pb_layered_wall_doorway_room_ring_shadow import REASON_RING_CLOSED
from pb_migration_contracts import stable_contract_id


def _room():
    room = {
        "status": "candidate",
        "source_sha256": "a" * 64,
        "page_index": 0,
        "polygon_pdf_pts": [[0.0, 0.0], [4.0, 0.0], [4.0, 3.0], [0.0, 3.0]],
        "bounding_wall_path_indices": [10, 11],
        "bounding_closure_ids": ["door-1"],
        "reason_codes": [REASON_RING_CLOSED],
        "edge_owner_ids": [
            ["layered_wall_strip:10"],
            ["layered_wall_fill:20"],
            ["layered_doorway_closure:door-1"],
            ["layered_wall_strip:11"],
        ],
    }
    room["trace_room_id"] = stable_contract_id(
        "layered_wall_doorway_room_ring",
        {
            "source_sha256": room["source_sha256"],
            "page_index": room["page_index"],
            "polygon": room["polygon_pdf_pts"],
            "closures": sorted(room["bounding_closure_ids"]),
            "reasons": room["reason_codes"],
            "owners": room["edge_owner_ids"],
        },
        digest_chars=32,
    )
    return room


def _validate(room):
    _require_room_boundary_lineage(
        room,
        closure_ids={"door-1"},
        wall_fill_path_ids={20},
    )


def test_source_owned_room_boundary_lineage_is_accepted():
    _validate(_room())


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [
        (lambda room: room["edge_owner_ids"].pop(), "boundary_shape_invalid"),
        (
            lambda room: room["edge_owner_ids"].__setitem__(0, []),
            "edge_owner_invalid",
        ),
        (
            lambda room: room["edge_owner_ids"].__setitem__(
                0, ["layered_wall_strip:999"]
            ),
            "wall_lineage_mismatch",
        ),
        (
            lambda room: room["edge_owner_ids"].__setitem__(
                1, ["layered_wall_fill:999"]
            ),
            "wall_lineage_mismatch",
        ),
        (
            lambda room: room["edge_owner_ids"].__setitem__(
                2, ["layered_doorway_closure:foreign"]
            ),
            "closure_lineage_mismatch",
        ),
        (
            lambda room: room["edge_owner_ids"].__setitem__(
                0, ["invented_wall:10"]
            ),
            "edge_owner_invalid",
        ),
    ],
)
def test_foreign_or_incomplete_edge_owner_lineage_fails_closed(mutation, reason):
    room = deepcopy(_room())
    mutation(room)
    with pytest.raises(CanonicalSourceTraceRouteError, match=reason):
        _validate(room)


def test_abstained_room_may_preserve_an_unowned_edge_for_review():
    room = _room()
    room["status"] = "abstained"
    room["edge_owner_ids"][0] = []
    _validate(room)


def test_owner_and_boundary_order_do_not_change_acceptance():
    room = _room()
    room["bounding_wall_path_indices"].reverse()
    room["bounding_closure_ids"].reverse()
    room["edge_owner_ids"][0].append("layered_wall_strip:10")
    _validate(room)


def test_exact_producer_owned_room_identity_is_accepted():
    _require_room_identity(_room())


@pytest.mark.parametrize(
    "mutation",
    [
        lambda room: room.__setitem__("trace_room_id", "foreign-room"),
        lambda room: room["polygon_pdf_pts"][0].__setitem__(0, 1.0),
        lambda room: room["bounding_closure_ids"].append("door-2"),
        lambda room: room["reason_codes"].append("foreign-reason"),
        lambda room: room["edge_owner_ids"][0].append("layered_wall_strip:11"),
    ],
)
def test_foreign_or_stale_room_identity_fails_closed(mutation):
    room = deepcopy(_room())
    mutation(room)
    with pytest.raises(CanonicalSourceTraceRouteError, match="room_identity_mismatch"):
        _require_room_identity(room)
