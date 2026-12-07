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
    SourceOpeningWord,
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


def _opening(tf, x, y, text="OPENING", word_id="w-open", sha=SHA, page=0):
    """A printed opening word centred at (x, y) in the upright frame, mapped through the same placement."""
    cx, cy = tf(x, y)
    return SourceOpeningWord(word_id, text, (cx - 3.0, cy - 1.0, cx + 3.0, cy + 1.0), sha, page)


def _build(rows, words=()):
    return build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0, source_opening_words=words)


@pytest.mark.parametrize("tf", PLACEMENTS)
def test_a_span_with_a_printed_opening_word_stays_one_room(tf):
    assert len(candidates(_build(_stubs(tf), [_opening(tf, 50.0, 50.0)]))) == 1


@pytest.mark.parametrize("tf", PLACEMENTS)
def test_a_bare_span_without_source_evidence_keeps_abstaining(tf):
    result = _build(_stubs(tf))
    assert candidates(result) == [] and not result.closures
    assert any(REASON_OPEN_GAP in r.reason_codes for r in result.rings)


@pytest.mark.parametrize("tf", PLACEMENTS)
@pytest.mark.parametrize("ink", [
    pytest.param(((50.0, 32.0), (50.0, 68.0), "A-WALL"), id="leaf-in-band"),
    pytest.param(((49.0, 30.0), (49.0, 70.0), "A-DOOR"), id="sill-on-face-other-layer"),
    pytest.param(((51.5, 40.0), (51.5, 60.0), "A-GLAZ"), id="track-just-off-face"),
])
def test_opening_ink_in_the_span_keeps_the_merged_ring_abstaining(tf, ink):
    a, b, layer = ink
    result = _build(_stubs(tf, [line(a, b, tf, layer)]), [_opening(tf, 50.0, 50.0)])
    assert candidates(result) == []
    assert not result.closures  # nothing was invented to close it
    assert any(REASON_OPEN_GAP in r.reason_codes for r in result.rings)


@pytest.mark.parametrize("tf", PLACEMENTS)
def test_ink_crossing_the_band_is_not_opening_evidence(tf):
    hatch = [line((20.0, 50.0), (80.0, 50.0), tf, "A-FLOR-PATT")]  # runs across the partition line
    assert len(candidates(_build(_stubs(tf, hatch), [_opening(tf, 50.0, 50.0)]))) == 1


@pytest.mark.parametrize("tf", PLACEMENTS)
def test_ink_beyond_the_span_is_not_opening_evidence(tf):
    beside = [line((50.0, 10.0), (50.0, 25.0), tf, "A-DOOR")]  # parallel but only beside a wall stub
    far = [line((80.0, 40.0), (80.0, 60.0), tf, "A-DOOR")]  # parallel and in the span, far from the band
    assert len(candidates(_build(_stubs(tf, beside + far), [_opening(tf, 50.0, 50.0)]))) == 1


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
    result = _build(_dimension_band(tf), [_opening(tf, 130.0, 10.5)])
    assert candidates(result) == []
    assert not result.closures
    assert any(REASON_OPEN_GAP in r.reason_codes for r in result.rings)


@pytest.mark.parametrize("tf", PLACEMENTS)
def test_a_deep_room_behind_the_same_break_is_still_one_room(tf):
    # same stubs and 60 pt break, but each face opens into a room deeper than the break is wide
    rows = strip(0, 0, 300, 2, tf) + strip(0, 198, 300, 200, tf) + strip(0, 2, 2, 198, tf) + strip(298, 2, 300, 198, tf)
    rows += strip(2, 99, 100, 101, tf) + strip(160, 99, 298, 101, tf)
    assert len(candidates(_build(rows, [_opening(tf, 130.0, 100.0)]))) == 1


@pytest.mark.parametrize("tf", PLACEMENTS)
@pytest.mark.parametrize("span,is_room", [(6.0, False), (7.9, False), (8.1, True), (40.0, True)])
def test_a_break_narrower_than_four_of_its_own_bands_is_not_a_passage(tf, span, is_room):
    # 2 pt partition band; a tick or extension line broken by a dimension string is only a few bands wide
    lo = 50.0 - span / 2.0
    rows = room(tf, door=False, extra=strip(49, 2, 51, lo, tf) + strip(49, lo + span, 51, 98, tf))
    assert (len(candidates(_build(rows, [_opening(tf, 50.0, 50.0)]))) == 1) is is_room


@pytest.mark.parametrize("tf", PLACEMENTS)
@pytest.mark.parametrize("text,xy", [
    pytest.param("KITCHEN", (50.0, 50.0), id="room-name-over-the-gap"),
    pytest.param("OPEN PLAN", (50.0, 50.0), id="not-an-opening-phrase"),
    pytest.param("OPENING", (50.0, 20.0), id="beside-a-wall-stub-not-the-span"),
    pytest.param("OPENING", (80.0, 50.0), id="too-far-from-the-band"),
])
def test_only_an_opening_word_over_the_exact_span_is_evidence(tf, text, xy):
    assert candidates(_build(_stubs(tf), [_opening(tf, *xy, text=text)])) == []


@pytest.mark.parametrize("text", ["OPENING", "Cased Opening", "ARCH", "archway", "NO DOOR", "opening only"])
def test_opening_phrases_are_read_case_and_space_insensitively(text):
    assert len(candidates(_build(_stubs(lambda x, y: (x, y)), [_opening(lambda x, y: (x, y), 50.0, 50.0, text=text)]))) == 1


def _two_partitions(tf):
    """Two parallel partitions (x 39..41 and x 57..59), each cut y 42..58: 16 pt passages 16 pt apart."""
    extra = []
    for x in (39, 57):
        extra += strip(x, 2, x + 2, 42, tf) + strip(x, 58, x + 2, 98, tf)
    return room(tf, door=False, extra=extra)


@pytest.mark.parametrize("tf", PLACEMENTS)
def test_one_word_over_two_interruptions_vouches_for_neither(tf):
    # centre (49, 50) is within half a span of BOTH cuts' bands: it cannot say which one is the opening
    assert candidates(_build(_two_partitions(tf), [_opening(tf, 49.0, 50.0)])) == []
    # one word on each cut: both are evidenced, the three lobes are one room
    words = [_opening(tf, 40.0, 50.0, word_id="a"), _opening(tf, 58.0, 50.0, word_id="b")]
    assert len(candidates(_build(_two_partitions(tf), words))) == 1
    # a word on only one cut leaves the other a breach
    assert candidates(_build(_two_partitions(tf), words[:1])) == []


def test_a_missing_wall_piece_with_an_alcove_behind_still_abstains_without_evidence():
    tf = lambda x, y: (x, y)  # noqa: E731
    # the bottom wall of the room is cut 40..60 and a 20 x 20 alcove closes behind the cut
    rows = (strip(0, 0, 100, 2, tf) + strip(0, 2, 2, 98, tf) + strip(98, 2, 100, 98, tf)
            + strip(0, 98, 40, 100, tf) + strip(60, 98, 100, 100, tf)
            + strip(38, 100, 40, 122, tf) + strip(60, 100, 62, 122, tf) + strip(38, 120, 62, 122, tf))
    result = _build(rows)
    assert candidates(result) == [] and not result.closures


@pytest.mark.parametrize("sha,page", [("cd" * 32, 0), (SHA, 1)])
def test_evidence_from_another_source_or_page_is_refused(sha, page):
    with pytest.raises(ValueError):
        _build(_stubs(lambda x, y: (x, y)), [_opening(lambda x, y: (x, y), 50.0, 50.0, sha=sha, page=page)])


def test_untyped_evidence_is_refused():
    with pytest.raises(TypeError):
        _build(_stubs(lambda x, y: (x, y)), [{"text": "OPENING", "bbox_pdf_pts": (47, 49, 53, 51)}])


@pytest.mark.parametrize("tf", PLACEMENTS)
@pytest.mark.parametrize("x,is_room", [(58.9, True), (59.1, False)])
def test_a_note_must_sit_within_four_bands_of_the_cut(tf, x, is_room):
    # band x 49..51 (2 pt): a note centred more than 8 pt off the band face (x 51) is about the room, not this cut
    assert (len(candidates(_build(_stubs(tf), [_opening(tf, x, 50.0)]))) == 1) is is_room


@pytest.mark.parametrize("text", ["2110 SQ. SET OPENING", "SQUARE SET OPENING", "2340mm high sq set opening"])
def test_square_set_opening_notes_are_opening_evidence(text):
    tf = lambda x, y: (x, y)  # noqa: E731
    assert len(candidates(_build(_stubs(tf), [_opening(tf, 50.0, 50.0, text=text)]))) == 1
