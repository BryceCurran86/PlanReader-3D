"""Fail-closed canonical room geometry at every production boundary."""
from __future__ import annotations

from copy import deepcopy

import pytest

from pb_canonical_source_trace_runtime import (
    CanonicalSourceTraceRouteError,
    _require_room_geometry_integrity,
)


def _room(room_id: str, x0: float, x1: float, *, status: str = "candidate"):
    return {
        "trace_room_id": room_id,
        "status": status,
        "polygon_pdf_pts": [
            [x0, 0.0],
            [x1, 0.0],
            [x1, 4.0],
            [x0, 4.0],
        ],
        "interior_hole_rings_pdf_pts": [],
    }


def test_valid_candidate_rooms_may_share_a_boundary_without_overlapping():
    _require_room_geometry_integrity([
        _room("left", 0.0, 4.0),
        _room("right", 4.0, 8.0),
    ])


@pytest.mark.parametrize(
    "polygon",
    [
        [[0.0, 0.0], [4.0, 4.0], [0.0, 4.0], [4.0, 0.0]],
        [[0.0, 0.0], [4.0, 0.0], [float("inf"), 4.0], [0.0, 4.0]],
        [[0.0, 0.0], [4.0, 0.0], [0.0, 0.0]],
    ],
)
def test_invalid_or_nonfinite_room_shell_fails_closed(polygon):
    room = _room("invalid", 0.0, 4.0)
    room["polygon_pdf_pts"] = polygon
    with pytest.raises(CanonicalSourceTraceRouteError, match="room_polygon_invalid"):
        _require_room_geometry_integrity([room])


@pytest.mark.parametrize(
    "holes",
    [
        [[[5.0, 1.0], [6.0, 1.0], [6.0, 2.0], [5.0, 2.0]]],
        [
            [[1.0, 1.0], [3.0, 1.0], [3.0, 3.0], [1.0, 3.0]],
            [[2.0, 2.0], [3.5, 2.0], [3.5, 3.5], [2.0, 3.5]],
        ],
    ],
)
def test_outside_or_overlapping_hole_fails_closed(holes):
    room = _room("invalid-hole", 0.0, 4.0)
    room["interior_hole_rings_pdf_pts"] = holes
    with pytest.raises(CanonicalSourceTraceRouteError, match="room_hole_invalid"):
        _require_room_geometry_integrity([room])


def test_positive_area_candidate_overlap_fails_closed():
    with pytest.raises(CanonicalSourceTraceRouteError, match="candidate_overlap"):
        _require_room_geometry_integrity([
            _room("left", 0.0, 4.0),
            _room("right", 3.0, 7.0),
        ])


def test_explicit_abstained_alternatives_may_overlap_for_review():
    left = _room("left", 0.0, 4.0, status="abstained")
    right = deepcopy(_room("right", 3.0, 7.0, status="abstained"))
    _require_room_geometry_integrity([left, right])
