"""Consumer of a READY room-boundary handoff: the per-edge wall-owner receipts a W4 room-face record carries (pure).

``pb_structural_room_boundary_handoff.room_boundary_handoff`` types and orders one region's boundary and, from the caller's
authenticated wall-owner map, names the one wall owning every physical edge. The sealed W4 room-face record checked by
``pb_gpt2_w4_original_floor_handoff.audit_gpt2_w4_bound_original_floor`` needs exactly that as ``boundary_wall_edges``:
``((wall_id, (start, end)), ...)`` with every owner among ``bounding_wall_ids`` and every bounding wall present.

This module only converts and re-checks. It never seals a record, never publishes a face, never assigns a wall to a doorway
chord, and never treats an open-plan parent (several printed names in one region) as a room. Whatever is not exactly one
clean, closed, singly-owned ring is refused with every reason that applies; no partial receipt list is returned.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import List, Tuple

from pb_structural_room_boundary_handoff import (
    KIND_PHYSICAL,
    KIND_UNOWNED,
    KIND_VIRTUAL,
    STATUS_OPEN_SECTION,
    STATUS_READY,
    RoomBoundaryHandoff,
)

W4_EDGE_RECEIPTS_SCHEMA_VERSION = "1.0.0"

STATUS_RECEIPTS = "w4_boundary_wall_edge_receipts_candidate"
STATUS_REFUSED = "refused"

REASON_NOT_A_HANDOFF = "input_is_not_a_room_boundary_handoff"
REASON_OPEN_SECTION = "open_section_parent_is_not_a_room_face"
REASON_HANDOFF_NOT_READY = "handoff_not_ready_for_authority"
REASON_BINDING_INCOMPLETE = "handoff_source_binding_incomplete"
REASON_NO_PHYSICAL_EDGE = "no_physical_wall_edge"
REASON_UNOWNED_EDGE = "edge_without_source_barrier"
REASON_PHYSICAL_WITHOUT_OWNER = "physical_edge_without_one_wall_owner"
REASON_VIRTUAL_WITH_OWNER = "doorway_edge_carries_a_wall_owner"
REASON_DEGENERATE_EDGE = "degenerate_edge"
REASON_DUPLICATE_EDGE = "edge_repeated"
REASON_REVERSED_EDGE = "edge_repeated_in_reverse"
REASON_RING_NOT_CLOSED = "edges_do_not_form_one_closed_ordered_ring"
REASON_ROSTER_DUPLICATE = "bounding_wall_roster_repeats_a_wall"
REASON_ROSTER_INCOMPLETE = "bounding_wall_roster_and_edge_owners_differ"

JOIN_TOL_PT = 1e-6


@dataclass(frozen=True)
class W4BoundaryWallEdges:
    handoff_id: str
    region_id: str
    status: str
    reason_codes: Tuple[str, ...]
    boundary_wall_edges: Tuple[Tuple[str, Tuple[Tuple[float, float], Tuple[float, float]]], ...]
    bounding_wall_ids: Tuple[str, ...]
    virtual_edge_ids: Tuple[str, ...]
    schema_version: str = W4_EDGE_RECEIPTS_SCHEMA_VERSION
    sealed: bool = False                      # this module never seals or publishes a W4 record
    room_authority_granted: bool = False
    measurement_authorized: bool = False


def _point(value) -> Tuple[float, float]:
    x, y = value
    return float(x), float(y)


def _same(a: Tuple[float, float], b: Tuple[float, float]) -> bool:
    return math.dist(a, b) <= JOIN_TOL_PT


def _refused(handoff_id: str, region_id: str, reasons: List[str]) -> W4BoundaryWallEdges:
    return W4BoundaryWallEdges(handoff_id, region_id, STATUS_REFUSED, tuple(sorted(set(reasons))), (), (), ())


def w4_boundary_wall_edges(handoff: RoomBoundaryHandoff) -> W4BoundaryWallEdges:
    """``boundary_wall_edges`` receipts for one READY handoff, in ring order, or a refusal naming every reason."""
    if type(handoff) is not RoomBoundaryHandoff:
        return _refused("", "", [REASON_NOT_A_HANDOFF])
    hid, rid = str(handoff.handoff_id), str(handoff.region_id)
    reasons: List[str] = []
    if handoff.status == STATUS_OPEN_SECTION:
        reasons.append(REASON_OPEN_SECTION)
    elif handoff.status != STATUS_READY or handoff.reason_codes:
        reasons.append(REASON_HANDOFF_NOT_READY)
    if not handoff.binding.complete():
        reasons.append(REASON_BINDING_INCOMPLETE)

    edges: List[Tuple[str, Tuple[Tuple[float, float], Tuple[float, float]]]] = []
    seen: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    ring: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    for segment in handoff.segments:
        try:
            a, b = _point(segment.start), _point(segment.end)
        except (TypeError, ValueError):
            reasons.append(REASON_DEGENERATE_EDGE)
            continue
        if not all(math.isfinite(v) for v in (*a, *b)) or _same(a, b):
            reasons.append(REASON_DEGENERATE_EDGE)
            continue
        for p, q in seen:
            if _same(p, a) and _same(q, b):
                reasons.append(REASON_DUPLICATE_EDGE)
            elif _same(p, b) and _same(q, a):
                reasons.append(REASON_REVERSED_EDGE)
        seen.append((a, b))
        ring.append((a, b))
        owner = segment.wall_id
        if segment.kind == KIND_PHYSICAL:
            if not isinstance(owner, str) or not owner.strip() or owner != owner.strip():
                reasons.append(REASON_PHYSICAL_WITHOUT_OWNER)
            else:
                edges.append((owner, (a, b)))
        elif segment.kind == KIND_VIRTUAL:
            if owner is not None:
                reasons.append(REASON_VIRTUAL_WITH_OWNER)
        else:                                  # KIND_UNOWNED or anything unknown
            reasons.append(REASON_UNOWNED_EDGE)

    # One closed ring, in order: every edge starts where the previous one ended, and the last returns to the first.
    if len(ring) < 3 or any(not _same(ring[k - 1][1], ring[k][0]) for k in range(len(ring))):
        reasons.append(REASON_RING_NOT_CLOSED)
    if not edges:
        reasons.append(REASON_NO_PHYSICAL_EDGE)
    roster = tuple(handoff.bounding_wall_ids)
    if len(set(roster)) != len(roster):
        reasons.append(REASON_ROSTER_DUPLICATE)
    if {owner for owner, _edge in edges} != set(roster):
        reasons.append(REASON_ROSTER_INCOMPLETE)

    if reasons:
        return _refused(hid, rid, reasons)
    return W4BoundaryWallEdges(
        handoff_id=hid,
        region_id=rid,
        status=STATUS_RECEIPTS,
        reason_codes=(),
        boundary_wall_edges=tuple(edges),
        bounding_wall_ids=tuple(sorted(roster)),
        virtual_edge_ids=tuple(handoff.virtual_edge_ids),
    )


__all__ = [
    "W4BoundaryWallEdges",
    "w4_boundary_wall_edges",
    "STATUS_RECEIPTS",
    "STATUS_REFUSED",
]
