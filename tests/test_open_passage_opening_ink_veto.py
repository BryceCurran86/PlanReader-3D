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
