"""An interrupted partition is a free passage only when no opening ink lies in its own band.

#5072 lets two wall stubs whose ends sit on one connected ring keep that ring as one room.
These tests pin the other half: a leaf, sill, track or frame drawn inside the span (on any
layer) is an unresolved doorway, so the merged ring keeps abstaining. Ink that only crosses
the band (hatching, a leader) does not block the passage. Both orientations are tested, plus
a rigid rotation (a second drafting placement). Nothing here invents a wall, chord or door.
"""
import pytest

from pb_layered_wall_doorway_room_ring_shadow import (
    REASON_OPEN_GAP,
    _Gap,
    _gap_carries_opening_ink,
    build_layered_wall_doorway_room_rings,
)
from test_layered_wall_doorway_room_ring_shadow_v1 import SHA, candidates, line, room, strip

ROTATED = lambda x, y: (200 - y, x + 10)  # noqa: E731
PLACEMENTS = [pytest.param(lambda x, y: (x, y), id="upright"), pytest.param(ROTATED, id="rotated")]


def _stubs(tf, extra=()):
    """Vertical partition x 49..51 with an open span y 30..70 inside a closed 100 x 100 room."""
    return room(tf, door=False, extra=strip(49, 2, 51, 30, tf) + strip(49, 70, 51, 98, tf) + list(extra))


def _build(rows):
    return build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)


@pytest.mark.parametrize("tf", PLACEMENTS)
def test_bare_span_between_stubs_stays_one_room(tf):
    assert len(candidates(_build(_stubs(tf)))) == 1


@pytest.mark.parametrize("tf", PLACEMENTS)
@pytest.mark.parametrize("ink", [
    pytest.param(((50.0, 32.0), (50.0, 68.0), "A-WALL"), id="leaf-in-band"),
    pytest.param(((49.0, 30.0), (49.0, 70.0), "A-DOOR"), id="sill-on-face-other-layer"),
    pytest.param(((51.5, 40.0), (51.5, 60.0), "A-GLAZ"), id="track-just-off-face"),
])
def test_opening_ink_in_the_span_keeps_the_merged_ring_abstaining(tf, ink):
    a, b, layer = ink
    result = _build(_stubs(tf, [line(a, b, tf, layer)]))
    assert candidates(result) == []
    assert not result.closures  # nothing was invented to close it
    assert any(REASON_OPEN_GAP in r.reason_codes for r in result.rings)


@pytest.mark.parametrize("tf", PLACEMENTS)
def test_ink_crossing_the_band_is_not_opening_evidence(tf):
    hatch = [line((20.0, 50.0), (80.0, 50.0), tf, "A-FLOR-PATT")]  # runs across the partition line
    assert len(candidates(_build(_stubs(tf, hatch)))) == 1


@pytest.mark.parametrize("tf", PLACEMENTS)
def test_ink_beyond_the_span_is_not_opening_evidence(tf):
    beside = [line((50.0, 10.0), (50.0, 25.0), tf, "A-DOOR")]  # parallel but only beside a wall stub
    far = [line((80.0, 40.0), (80.0, 60.0), tf, "A-DOOR")]  # parallel and in the span, far from the band
    assert len(candidates(_build(_stubs(tf, beside + far)))) == 1


@pytest.mark.parametrize("horizontal", [False, True])
def test_helper_ignores_wall_paths_and_reads_both_orientations(horizontal):
    gap = _Gap(horizontal, (49.0, 51.0), 30.0, 70.0, (0,), (1,), True)
    a, b = ((50.0, 35.0), (50.0, 65.0)) if not horizontal else ((35.0, 50.0), (65.0, 50.0))
    rows = [line(a, b, layer="A-DOOR")]
    assert _gap_carries_opening_ink(rows, frozenset(), gap)
    assert not _gap_carries_opening_ink(rows, frozenset({0}), gap)  # its own wall path
    assert not _gap_carries_opening_ink([None, {"items": None}], frozenset(), gap)


def _dimension_band(tf, mid=(10.0, 11.0)):
    """A long, shallow ring (two dimension strings and their end ticks drawn heavy enough to pair as walls) split by a
    middle string that breaks for a 60 pt text gap: the classic 'dimension strip'."""
    rows = strip(0, 0, 300, 2, tf) + strip(0, 20, 300, 22, tf) + strip(0, 2, 2, 20, tf) + strip(298, 2, 300, 20, tf)
    rows += strip(2, mid[0], 100, mid[1], tf) + strip(160, mid[0], 298, mid[1], tf)
    return rows


@pytest.mark.parametrize("tf", PLACEMENTS)
def test_a_dimension_strip_with_a_text_break_never_becomes_a_room(tf):
    result = _build(_dimension_band(tf))
    assert candidates(result) == []
    assert not result.closures
    assert any(REASON_OPEN_GAP in r.reason_codes for r in result.rings)


@pytest.mark.parametrize("tf", PLACEMENTS)
def test_a_deep_room_behind_the_same_break_is_still_one_room(tf):
    # same stubs and 60 pt break, but each face opens into a room deeper than the break is wide
    rows = strip(0, 0, 300, 2, tf) + strip(0, 198, 300, 200, tf) + strip(0, 2, 2, 198, tf) + strip(298, 2, 300, 198, tf)
    rows += strip(2, 99, 100, 101, tf) + strip(160, 99, 298, 101, tf)
    assert len(candidates(_build(rows))) == 1


@pytest.mark.parametrize("tf", PLACEMENTS)
@pytest.mark.parametrize("span,is_room", [(6.0, False), (7.9, False), (8.1, True), (40.0, True)])
def test_a_break_narrower_than_four_of_its_own_bands_is_not_a_passage(tf, span, is_room):
    # 2 pt partition band; a tick or extension line broken by a dimension string is only a few bands wide
    lo = 50.0 - span / 2.0
    rows = room(tf, door=False, extra=strip(49, 2, 51, lo, tf) + strip(49, lo + span, 51, 98, tf))
    assert (len(candidates(_build(rows))) == 1) is is_room
