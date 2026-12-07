"""W4 boundary-wall-edge receipts from a READY room-boundary handoff: conversion and every refusal, both ring orientations."""
from dataclasses import replace

import pytest

from pb_structural_room_boundary_handoff import (
    KIND_PHYSICAL, KIND_UNOWNED, KIND_VIRTUAL, STATUS_OPEN_SECTION, STATUS_READY,
    BoundarySegment, RoomBoundaryHandoff, SourceBinding,
)
from pb_w4_room_face_edge_receipts import (
    REASON_BINDING_INCOMPLETE, REASON_DEGENERATE_EDGE, REASON_DUPLICATE_EDGE, REASON_HANDOFF_NOT_READY,
    REASON_NOT_A_HANDOFF, REASON_OPEN_SECTION, REASON_PHYSICAL_WITHOUT_OWNER, REASON_REVERSED_EDGE,
    REASON_RING_NOT_CLOSED, REASON_ROSTER_DUPLICATE, REASON_ROSTER_INCOMPLETE, REASON_UNOWNED_EDGE,
    REASON_VIRTUAL_WITH_OWNER, STATUS_RECEIPTS, STATUS_REFUSED, w4_boundary_wall_edges,
)
from test_structural_room_boundary_handoff import BIND, _handoff, _left, _open_plan, _scene

# 0..100 square: bottom wall w-s, right wall w-e with a 20 pt doorway chord, top wall w-n, left wall w-w
CCW = [((0, 0), (100, 0), KIND_PHYSICAL, "w-s"), ((100, 0), (100, 40), KIND_PHYSICAL, "w-e"),
       ((100, 40), (100, 60), KIND_VIRTUAL, None), ((100, 60), (100, 100), KIND_PHYSICAL, "w-e"),
       ((100, 100), (0, 100), KIND_PHYSICAL, "w-n"), ((0, 100), (0, 0), KIND_PHYSICAL, "w-w")]


def _cw(ring):
    return [(b, a, kind, owner) for a, b, kind, owner in reversed(ring)]


def _turn(ring):
    """A second drafting placement: quarter turn and offset."""
    t = lambda p: (300.0 - p[1], p[0] + 40.0)  # noqa: E731
    return [(t(a), t(b), kind, owner) for a, b, kind, owner in ring]


ORIENTATIONS = [pytest.param(CCW, id="ccw"), pytest.param(_cw(CCW), id="cw"), pytest.param(_turn(CCW), id="turned")]


def _h(ring, *, status=STATUS_READY, reasons=(), roster=None, binding=BIND):
    segments = tuple(
        BoundarySegment(tuple(map(float, a)), tuple(map(float, b)), kind,
                        ("chord-1",) if kind == KIND_VIRTUAL else (f"p-{i}",), owner, 0.0)
        for i, (a, b, kind, owner) in enumerate(ring))
    if roster is None:
        roster = tuple(sorted({o for _a, _b, k, o in ring if k == KIND_PHYSICAL and o}))
    return RoomBoundaryHandoff("h-1", "r-1", binding, ("BED 1",), segments, roster, ("chord-1",), 10000.0, status,
                               tuple(reasons))


@pytest.mark.parametrize("ring", ORIENTATIONS)
def test_a_ready_ring_gives_one_receipt_per_physical_edge_in_ring_order(ring):
    out = w4_boundary_wall_edges(_h(ring))
    assert out.status == STATUS_RECEIPTS and out.reason_codes == ()
    phys = [(o, (tuple(map(float, a)), tuple(map(float, b)))) for a, b, k, o in ring if k == KIND_PHYSICAL]
    assert list(out.boundary_wall_edges) == phys
    assert out.bounding_wall_ids == ("w-e", "w-n", "w-s", "w-w")
    assert all(owner for owner, _edge in out.boundary_wall_edges)            # the doorway chord carries no wall
    assert out.sealed is False and out.room_authority_granted is False and out.measurement_authorized is False


@pytest.mark.parametrize("ring", ORIENTATIONS)
def test_a_repeated_edge_is_refused(ring):
    out = w4_boundary_wall_edges(_h(ring + [ring[0]]))
    assert out.status == STATUS_REFUSED and REASON_DUPLICATE_EDGE in out.reason_codes and not out.boundary_wall_edges


@pytest.mark.parametrize("ring", ORIENTATIONS)
def test_an_edge_repeated_in_reverse_is_refused(ring):
    a, b, kind, owner = ring[0]
    out = w4_boundary_wall_edges(_h(ring + [(b, a, kind, owner)]))
    assert out.status == STATUS_REFUSED and REASON_REVERSED_EDGE in out.reason_codes


@pytest.mark.parametrize("ring", ORIENTATIONS)
@pytest.mark.parametrize("roster", [("w-e", "w-n", "w-s"), ("w-e", "w-n", "w-s", "w-w", "w-x")])
def test_an_owner_roster_that_misses_or_adds_a_wall_is_refused(ring, roster):
    out = w4_boundary_wall_edges(_h(ring, roster=roster))
    assert out.status == STATUS_REFUSED and REASON_ROSTER_INCOMPLETE in out.reason_codes


def test_a_roster_that_repeats_a_wall_is_refused():
    out = w4_boundary_wall_edges(_h(CCW, roster=("w-e", "w-n", "w-s", "w-w", "w-w")))
    assert REASON_ROSTER_DUPLICATE in out.reason_codes


@pytest.mark.parametrize("ring", ORIENTATIONS)
def test_an_edge_out_of_ring_order_is_refused(ring):
    swapped = [ring[1], ring[0]] + ring[2:]
    assert REASON_RING_NOT_CLOSED in w4_boundary_wall_edges(_h(swapped)).reason_codes


def test_an_open_chain_is_refused():
    assert REASON_RING_NOT_CLOSED in w4_boundary_wall_edges(_h(CCW[:-1], roster=("w-e", "w-n", "w-s"))).reason_codes


@pytest.mark.parametrize("owner", [None, "", " w-s", ("w-s", "w-e")])
def test_a_physical_edge_without_exactly_one_clean_owner_is_refused(owner):
    ring = [(CCW[0][0], CCW[0][1], KIND_PHYSICAL, owner)] + CCW[1:]
    out = w4_boundary_wall_edges(_h(ring, roster=("w-e", "w-n", "w-s", "w-w")))
    assert REASON_PHYSICAL_WITHOUT_OWNER in out.reason_codes


def test_a_doorway_edge_given_a_wall_is_refused():
    ring = CCW[:2] + [(CCW[2][0], CCW[2][1], KIND_VIRTUAL, "w-e")] + CCW[3:]
    assert REASON_VIRTUAL_WITH_OWNER in w4_boundary_wall_edges(_h(ring)).reason_codes


def test_an_unowned_edge_is_refused():
    ring = CCW[:2] + [(CCW[2][0], CCW[2][1], KIND_UNOWNED, None)] + CCW[3:]
    assert REASON_UNOWNED_EDGE in w4_boundary_wall_edges(_h(ring)).reason_codes


def test_a_degenerate_edge_is_refused():
    ring = CCW + [((0.0, 0.0), (0.0, 0.0), KIND_PHYSICAL, "w-w")]
    assert REASON_DEGENERATE_EDGE in w4_boundary_wall_edges(_h(ring)).reason_codes


def test_an_open_section_parent_is_never_a_room_face():
    out = w4_boundary_wall_edges(_h(CCW, status=STATUS_OPEN_SECTION, reasons=("region_with_more_than_one_printed_room_name",)))
    assert out.status == STATUS_REFUSED and REASON_OPEN_SECTION in out.reason_codes and not out.boundary_wall_edges


@pytest.mark.parametrize("status,reasons", [("abstained", ("x",)), (STATUS_READY, ("leftover",))])
def test_a_handoff_that_is_not_cleanly_ready_is_refused(status, reasons):
    assert REASON_HANDOFF_NOT_READY in w4_boundary_wall_edges(_h(CCW, status=status, reasons=reasons)).reason_codes


def test_an_incomplete_binding_is_refused():
    out = w4_boundary_wall_edges(_h(CCW, binding=replace(BIND, viewport_id="")))
    assert REASON_BINDING_INCOMPLETE in out.reason_codes


def test_a_lookalike_record_is_refused():
    assert w4_boundary_wall_edges({"status": STATUS_READY}).reason_codes == (REASON_NOT_A_HANDOFF,)


def test_a_real_handoff_converts_and_matches_its_own_roster():
    segments, gaps, report = _scene()
    h = _handoff(_left(report), segments, gaps, expected_room_text="BED 1")
    assert h.status == STATUS_READY
    out = w4_boundary_wall_edges(h)
    assert out.status == STATUS_RECEIPTS
    assert {o for o, _e in out.boundary_wall_edges} == set(h.bounding_wall_ids)
    assert len(out.boundary_wall_edges) == sum(1 for s in h.segments if s.kind == KIND_PHYSICAL)


def test_a_real_open_plan_parent_is_refused():
    segments, region = _open_plan()
    h = _handoff(region, segments, ())
    assert h.status == STATUS_OPEN_SECTION                     # every edge is physically owned: only the names are many
    out = w4_boundary_wall_edges(h)
    assert out.status == STATUS_REFUSED and REASON_OPEN_SECTION in out.reason_codes
