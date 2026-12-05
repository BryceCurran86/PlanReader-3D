"""A dash of an annotation outline paired with a solid line is not an outside wall band.

Synthetic drawings only (no job names, pages or coordinates). Two drafting styles, each drawn
upright and on its side: an outline drawn as separate dash pieces, and one native dashed path.
The pairing is proven only by its native topology: one face is a dash of a dashed run, the other
face continues across that dash's gaps, the bar ends where the dash ends, and text sits inside
the outline. Two dashed faces, no text, text outside, a bar longer than its dash, irregular dashes,
a partner that stops at the gap, and a real block beside a tag all keep the ABSTAIN.
"""
from __future__ import annotations

from types import SimpleNamespace

import fitz
import pytest
from shapely.geometry import Polygon

from pb_new_exterior_wall_preflight import _dashed_annotation_pairing_bars

SEPARATION = 3.1
DASH, GAP, PIECES, START = 7.2, 7.0, 7, 60.0


def _frame(upright):
    def p(along, across):
        return fitz.Point(400.0 + across, along) if upright else fitz.Point(along, 400.0 + across)
    return p


def _line(p, a, b, *, dashes=None, width=0.24):
    return {"color": (0.0, 0.0, 0.0), "fill": None, "width": width, "dashes": dashes or "[] 0",
            "items": (("l", p(*a), p(*b)),)}


def _outline_drawings(p, *, native, partner_dashed=False, dash_lengths=None, gaps=None, partner_span=(0.0, 300.0)):
    """[0] the solid partner face, then the dashed outline side at SEPARATION."""
    drawings = []
    if partner_dashed:
        drawings += [_line(p, (START + i * (DASH + GAP), 0.0), (START + i * (DASH + GAP) + DASH, 0.0))
                     for i in range(PIECES)]
    else:
        drawings.append(_line(p, (partner_span[0], 0.0), (partner_span[1], 0.0)))
    partner = tuple(range(len(drawings)))
    if native:
        end = START + PIECES * (DASH + GAP) - GAP
        drawings.append(_line(p, (START, SEPARATION), (end, SEPARATION), dashes="[ 7.2 7 ] 0"))
        dash = len(drawings) - 1
        span = (START, end)
    else:
        at, dash = START, None
        lengths = dash_lengths or [DASH] * PIECES
        spacing = gaps or [GAP] * (PIECES - 1)
        for i, length in enumerate(lengths):
            drawings.append(_line(p, (at, SEPARATION), (at + length, SEPARATION)))
            if dash is None:
                dash, span = len(drawings) - 1, (at, at + length)
            at += length + (spacing[i] if i < len(spacing) else 0.0)
    return drawings, partner, dash, span


def _bar_between(p, span, indices):
    corners = [p(span[0], 0.0), p(span[1], 0.0), p(span[1], SEPARATION), p(span[0], SEPARATION)]
    return SimpleNamespace(polygon=Polygon([(c.x, c.y) for c in corners]), path_index=indices[0],
                           path_indices=tuple(indices), layer="")


def _word(p, along, across, text):
    a, b = p(along, across), p(along + 10.0, across + 6.0)
    return (min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y), text, 1, 0, 0)


OUTER = Polygon([(0, 0), (300, 0), (300, 300), (0, 300)], [[(6, 6), (294, 6), (294, 294), (6, 294)]])
STYLES = [(False, True), (False, False), (True, True), (True, False)]
STYLE_IDS = ["pieces_upright", "pieces_on_side", "native_upright", "native_on_side"]


def _case(native, upright, **kwargs):
    p = _frame(upright)
    drawings, partner, dash, span = _outline_drawings(p, native=native, **kwargs)
    bar = _bar_between(p, span, (dash,) + partner)
    return p, drawings, bar


def _inside(p):
    return (_word(p, START + 20.0, SEPARATION + 12.0, "UNDER"), _word(p, START + 34.0, SEPARATION + 12.0, "REVIEW"))


@pytest.mark.parametrize("native,upright", STYLES, ids=STYLE_IDS)
def test_a_review_outline_dash_paired_with_a_solid_line_is_not_a_wall_band(native, upright):
    p, drawings, bar = _case(native, upright)
    assert _dashed_annotation_pairing_bars(OUTER, [bar], drawings, _inside(p)) == {id(bar)}


@pytest.mark.parametrize("native,upright", STYLES, ids=STYLE_IDS)
def test_a_dashed_outline_with_no_text_inside_keeps_the_abstain(native, upright):
    p, drawings, bar = _case(native, upright)
    assert _dashed_annotation_pairing_bars(OUTER, [bar], drawings, ()) == set()
    outside = (_word(p, START + 20.0, -14.0, "UNDER"),)  # beyond the solid face, outside the outline
    assert _dashed_annotation_pairing_bars(OUTER, [bar], drawings, outside) == set()


@pytest.mark.parametrize("upright", [True, False], ids=["upright", "on_side"])
def test_two_dashed_faces_are_a_dashed_physical_structure_and_keep_the_abstain(upright):
    # A hidden or overhead wall: both faces dashed in step. Neither face continues across the gaps.
    p, drawings, bar = _case(False, upright, partner_dashed=True)
    assert _dashed_annotation_pairing_bars(OUTER, [bar], drawings, _inside(p)) == set()


@pytest.mark.parametrize("upright", [True, False], ids=["upright", "on_side"])
def test_a_partner_that_stops_at_the_gap_is_a_real_short_band(upright):
    p, drawings, bar = _case(False, upright, partner_span=(START - 30.0, START + DASH))
    assert _dashed_annotation_pairing_bars(OUTER, [bar], drawings, _inside(p)) == set()


@pytest.mark.parametrize("upright", [True, False], ids=["upright", "on_side"])
def test_a_bar_longer_than_its_dash_is_not_a_pairing(upright):
    p, drawings, bar = _case(False, upright)
    long_bar = _bar_between(p, (START, START + DASH + GAP + DASH), bar.path_indices)
    assert _dashed_annotation_pairing_bars(OUTER, [long_bar], drawings, _inside(p)) == set()


@pytest.mark.parametrize("upright", [True, False], ids=["upright", "on_side"])
def test_irregular_collinear_pieces_are_not_a_dashed_run(upright):
    p, drawings, bar = _case(False, upright, gaps=[3.0, 12.0, 3.0, 12.0, 3.0, 12.0])
    assert _dashed_annotation_pairing_bars(OUTER, [bar], drawings, _inside(p)) == set()
    p, drawings, bar = _case(False, upright, dash_lengths=[DASH, DASH], gaps=[GAP])
    assert _dashed_annotation_pairing_bars(OUTER, [bar], drawings, _inside(p)) == set()


@pytest.mark.parametrize("upright", [True, False], ids=["upright", "on_side"])
def test_a_solid_block_beside_a_sheet_reference_tag_keeps_the_abstain(upright):
    # A real post or block: two solid faces, with a section-marker tag printed beside it.
    p = _frame(upright)
    drawings = [_line(p, (0.0, 0.0), (300.0, 0.0)), _line(p, (START, SEPARATION), (START + DASH, SEPARATION))]
    bar = _bar_between(p, (START, START + DASH), (1, 0))
    words = (_word(p, START, SEPARATION + 10.0, "2"), _word(p, START + 12.0, SEPARATION + 10.0, "A210"))
    assert _dashed_annotation_pairing_bars(OUTER, [bar], drawings, words) == set()


def test_a_pairing_touching_the_candidate_loop_keeps_the_abstain():
    p = lambda along, across: fitz.Point(along, 294.0 + across)  # noqa: E731 - partner on the loop's inner face
    drawings, partner, dash, span = _outline_drawings(p, native=False)
    bar = _bar_between(p, span, (dash,) + partner)
    assert _dashed_annotation_pairing_bars(OUTER, [bar], drawings, _inside(p)) == set()
