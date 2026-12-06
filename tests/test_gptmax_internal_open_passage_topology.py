"""Internal open passage versus external perimeter breach, native topology only."""
import pytest
from shapely.geometry import box, Polygon
from shapely.ops import unary_union
from pb_layered_wall_doorway_room_ring_shadow import (
    SourceOpeningWord, _Gap, _unresolved_collinear_gap_breaches_outer_ring,
    build_layered_wall_doorway_room_rings,
)
from test_layered_wall_doorway_room_ring_shadow_v1 import (
    SHA, room, strip, candidates, _open_gap_room,
)

@pytest.mark.parametrize("horizontal", [False, True])
def test_both_wall_ends_on_same_ring_do_not_close_internal_passage(horizontal):
    gap = _Gap(horizontal, (49., 51.), 30., 70., (4,), (5,), True)
    walls = ([box(2, 49, 30, 51), box(70, 49, 98, 51)] if horizontal
             else [box(49, 2, 51, 30), box(49, 70, 51, 98)])
    part = box(2, 2, 98, 98).difference(unary_union(walls))
    assert isinstance(part, Polygon)
    # geometry alone is never a passage (MAX 7455776711): the bare cut stays a breach
    assert _unresolved_collinear_gap_breaches_outer_ring(part, gap)
    assert not _unresolved_collinear_gap_breaches_outer_ring(part, gap, source_opening=True)

@pytest.mark.parametrize("horizontal", [False, True])
def test_one_sided_perimeter_gap_still_vetoes(horizontal):
    gap = _Gap(horizontal, (0., 2.), 30., 70., (1,), (2,), True)
    part = box(2, 30, 98, 70) if not horizontal else box(30, 2, 70, 98)
    assert _unresolved_collinear_gap_breaches_outer_ring(part, gap)
    assert _unresolved_collinear_gap_breaches_outer_ring(part, gap, source_opening=True)

def test_obstruction_inside_passage_is_not_treated_as_open():
    gap = _Gap(False, (49., 51.), 30., 70., (4,), (5,), True)
    part = box(2, 2, 98, 98).difference(unary_union([
        box(49, 2, 51, 30), box(49, 70, 51, 98), box(49, 45, 51, 55),
    ]))
    assert _unresolved_collinear_gap_breaches_outer_ring(part, gap, source_opening=True)

@pytest.mark.parametrize("tf", [lambda x,y:(x,y), lambda x,y:(200-y,x+10)])
def test_native_opposing_wall_stubs_keep_one_connected_room(tf):
    walls = room(tf, door=False, extra=strip(49,2,51,30,tf)+strip(49,70,51,98,tf))
    bare = build_layered_wall_doorway_room_rings(walls, source_sha256=SHA, page_index=0)
    assert not candidates(bare) and not bare.closures      # no source evidence: baseline abstention
    cx, cy = tf(50, 50)
    word = SourceOpeningWord("w", "OPENING", (cx - 3, cy - 1, cx + 3, cy + 1), SHA, 0)
    result = build_layered_wall_doorway_room_rings(walls, source_sha256=SHA, page_index=0, source_opening_words=(word,))
    rings = candidates(result)
    assert len(rings) == 1
    assert not result.closures
    assert rings[0].area_pt2 == pytest.approx(96*96-2*28*2, abs=.1)
    assert not rings[0].commercial_projection_allowed

def test_real_swing_still_closes_and_exterior_gap_stays_open():
    closed = build_layered_wall_doorway_room_rings(room(), source_sha256=SHA, page_index=0)
    assert len(candidates(closed)) == 1 and len(closed.closures) == 1
    opened = build_layered_wall_doorway_room_rings(_open_gap_room(), source_sha256=SHA, page_index=0)
    assert not candidates(opened) and not opened.closures
