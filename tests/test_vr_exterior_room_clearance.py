"""VR-only exterior wall depth from the clearance to the adjacent traced room.

Synthetic geometry only. Source wall bands are never overridden; room
clearance is a VR-only label and abstains on missing, ambiguous or
out-of-range evidence. No job coordinates, names or expected values.
"""
from __future__ import annotations

import pytest

from pb_vr_exterior_wall_inward_offset import (
    THICKNESS_MIXED,
    THICKNESS_PROVISIONAL_DEFAULT,
    THICKNESS_ROOM_CLEARANCE,
    THICKNESS_SOURCE_APERTURE_SPAN,
    THICKNESS_SOURCE_WALL_BAND,
    inward_normal,
    merged_thickness_authority,
    room_clearance_edge_thickness_pt,
    signed_ring_area,
)
from pb_vr_source_plan_scene_builder import _exterior_wall_centrelines_m

M_PER_PT = 0.01  # 1 pt = 10 mm
MIN_PT, MAX_PT = 7.0, 14.0  # 0.07 .. 0.14 m
FACE = [(0.0, 0.0), (1000.0, 0.0), (1000.0, 600.0), (0.0, 600.0)]


def _rect(x0: float, y0: float, x1: float, y1: float):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _bottom_clearance(rooms):
    n = inward_normal(FACE[0], FACE[1], signed_ring_area(FACE))
    return room_clearance_edge_thickness_pt(
        FACE[0], FACE[1], n, rooms, min_pt=MIN_PT, max_pt=MAX_PT, m_per_pt=M_PER_PT
    )


def test_consistent_room_clearance_sets_the_depth():
    assert _bottom_clearance([_rect(10, 10, 990, 590)]) == pytest.approx(10.0)


def test_missing_adjacent_room_abstains():
    assert _bottom_clearance([]) is None
    # A room far from this edge (beyond the search range) is not adjacent.
    assert _bottom_clearance([_rect(10, 300, 990, 590)]) is None


@pytest.mark.parametrize("inset", [4.0, 18.0])
def test_clearance_outside_the_allowed_range_abstains(inset):
    assert _bottom_clearance([_rect(inset, inset, 1000 - inset, 600 - inset)]) is None


def test_ambiguous_room_edges_along_one_wall_abstain():
    rooms = [_rect(10, 8, 500, 590), _rect(500, 13, 990, 590)]
    assert _bottom_clearance(rooms) is None


def test_opening_gaps_in_the_room_edge_do_not_decide_when_most_samples_agree():
    # Room edge recessed away (no hit within range) over the middle 30 % of the wall.
    rooms = [_rect(10, 10, 350, 590), _rect(650, 10, 990, 590), _rect(350, 40, 650, 590)]
    assert _bottom_clearance(rooms) == pytest.approx(10.0)


def test_room_reaching_only_a_corner_of_the_edge_abstains():
    # Corner region (first 15 %) is skipped; a room only there gives no evidence.
    assert _bottom_clearance([_rect(10, 10, 120, 590)]) is None


def test_room_clearance_merge_never_becomes_source():
    assert merged_thickness_authority([THICKNESS_ROOM_CLEARANCE]) == THICKNESS_ROOM_CLEARANCE
    assert merged_thickness_authority([THICKNESS_ROOM_CLEARANCE, THICKNESS_SOURCE_WALL_BAND]) == THICKNESS_MIXED
    assert merged_thickness_authority([THICKNESS_ROOM_CLEARANCE, THICKNESS_SOURCE_APERTURE_SPAN]) == THICKNESS_MIXED
    assert merged_thickness_authority([THICKNESS_ROOM_CLEARANCE, THICKNESS_PROVISIONAL_DEFAULT]) == THICKNESS_PROVISIONAL_DEFAULT
    assert merged_thickness_authority([THICKNESS_SOURCE_WALL_BAND]) == THICKNESS_SOURCE_WALL_BAND


def _to_m(x: float, y: float):
    return (round(x * M_PER_PT, 4), round(y * M_PER_PT, 4))


def _centrelines(face, rooms, drawings=(), band_ids=()):
    closed = list(face) + [face[0]]
    trace = {"external_wall_native_source_paths": list(band_ids)}
    return _exterior_wall_centrelines_m(closed, list(drawings), trace, _to_m, M_PER_PT, room_rings_pt=rooms)


def test_plain_rectangle_takes_room_clearance_on_every_edge():
    out = _centrelines(FACE, [_rect(11, 11, 989, 589)])
    assert [a for *_x, a in out] == [THICKNESS_ROOM_CLEARANCE] * 4
    assert all(t == pytest.approx(0.11) for _p0, _p1, t, _a in out)
    # Centreline sits half the depth inside the traced face (bottom edge y = 0).
    assert out[0][0][1] == pytest.approx(0.055)


def test_without_rooms_output_is_unchanged_provisional():
    with_none = _centrelines(FACE, [])
    assert [a for *_x, a in with_none] == [THICKNESS_PROVISIONAL_DEFAULT] * 4
    closed = list(FACE) + [FACE[0]]
    legacy = _exterior_wall_centrelines_m(closed, [], {}, _to_m, M_PER_PT)
    assert with_none == legacy


def test_l_shape_source_band_is_never_overridden_by_room_clearance():
    # L-shaped footprint (different plan style) with a dark source band flush inside the bottom edge.
    face = [(0.0, 0.0), (800.0, 0.0), (800.0, 300.0), (400.0, 300.0), (400.0, 600.0), (0.0, 600.0)]
    band = {"fill": (0.0, 0.0, 0.0), "rect": (0.0, 0.0, 800.0, 9.0)}
    rooms = [_rect(12, 12, 788, 288), _rect(12, 288, 388, 588)]
    out = _centrelines(face, rooms, drawings=[band], band_ids=[0])
    assert out[0][3] == THICKNESS_SOURCE_WALL_BAND
    assert out[0][2] == pytest.approx(0.09)
    others = [a for _p0, _p1, _t, a in out[1:]]
    assert THICKNESS_SOURCE_WALL_BAND not in others
    assert set(others) <= {THICKNESS_ROOM_CLEARANCE, THICKNESS_PROVISIONAL_DEFAULT}
    assert others.count(THICKNESS_ROOM_CLEARANCE) >= 3
