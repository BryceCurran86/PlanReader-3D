"""Detached fixture symbols that reach the VR wall producers are dropped only on positive source evidence.

Shape and isolation make a group a candidate; the page must also name a fixture beside it (a printed fixture term,
or a code its legend defines as one) with nothing structural named there. Size alone never deletes a wall.
Synthetic segments and words only; no job names, coordinates or expected values.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from pb_vr_source_plan_scene_builder import (
    SourceWallSegment,
    _drop_isolated_fixture_blobs,
    fixture_symbol_witness,
)


def _w(wid, a, b, t=0.1, role="internal"):
    return SourceWallSegment(wall_id=wid, role=role, start_m=a, end_m=b, thickness_m=t)


ROOM = (
    _w("n", (0, 0), (5, 0)), _w("s", (0, 4), (5, 4)),
    _w("w", (0, 0), (0, 4)), _w("e", (5, 0), (5, 4)),
)
# Two symbol styles: a compact filled square (bucket trap, bin) and a "+" of two short strokes (a tap).
SQUARE = (_w("sq", (2.0, 2.0), (2.35, 2.0), t=0.35),)
PLUS = (_w("t1", (2.0, 2.0), (2.3, 2.0), t=0.09), _w("t2", (2.15, 1.85), (2.15, 2.25), t=0.09))
SYMBOLS = [SQUARE, PLUS]
SYMBOL_IDS = ["square", "plus"]

# A legend block far from the plan: code on its own line, definition on the next (one block per entry).
LEGEND = (
    (20.0, 1.0, 20.2, 1.1, "BT", 90, 0, 0), (20.0, 1.2, 20.8, 1.3, "BUCKET", 90, 1, 0),
    (20.9, 1.2, 21.4, 1.3, "TRAP", 90, 1, 1),
    (20.0, 2.0, 20.2, 2.1, "KR", 91, 0, 0), (20.0, 2.2, 20.8, 2.3, "KERB", 91, 1, 0),
    (20.9, 2.2, 21.4, 2.3, "RAMP", 91, 1, 1),
    (20.0, 3.0, 20.2, 3.1, "CL", 92, 0, 0), (20.0, 3.2, 20.8, 3.3, "STEEL", 92, 1, 0),
    (20.9, 3.2, 21.6, 3.3, "COLUMN", 92, 1, 1),
)


def _tag(text, x=2.45, y=2.1, block=200):
    return (x, y, x + 0.2, y + 0.1, text, block, 0, 0)


def _witness(*words):
    return fixture_symbol_witness(LEGEND + tuple(words), (0.0, 0.0), 1.0)


def _ids(walls):
    return [w.wall_id for w in walls]


@pytest.mark.parametrize("symbol", SYMBOLS, ids=SYMBOL_IDS)
@pytest.mark.parametrize("tag", ["TAP", "BT"], ids=["printed_fixture_term", "legend_defined_code"])
def test_an_isolated_symbol_named_a_fixture_by_the_source_is_dropped(symbol, tag):
    assert _ids(_drop_isolated_fixture_blobs((*ROOM, *symbol), (), _witness(_tag(tag)))) == ["n", "s", "w", "e"]


@pytest.mark.parametrize("symbol", SYMBOLS, ids=SYMBOL_IDS)
def test_shape_and_isolation_alone_never_delete_a_wall(symbol):
    walls = (*ROOM, *symbol)
    assert _drop_isolated_fixture_blobs(walls) == walls  # no witness at all
    assert _drop_isolated_fixture_blobs(walls, (), _witness()) == walls  # words, but none beside it


@pytest.mark.parametrize("symbol", SYMBOLS, ids=SYMBOL_IDS)
@pytest.mark.parametrize("tag", ["KR", "WALL"], ids=["legend_code_not_a_fixture", "plain_non_fixture_word"])
def test_a_non_fixture_name_beside_the_symbol_keeps_it(symbol, tag):
    walls = (*ROOM, *symbol)
    assert _drop_isolated_fixture_blobs(walls, (), _witness(_tag(tag))) == walls


@pytest.mark.parametrize("symbol", SYMBOLS, ids=SYMBOL_IDS)
@pytest.mark.parametrize("veto", ["CL", "COLUMN"], ids=["legend_defined_column", "printed_column"])
def test_a_structural_name_in_reach_vetoes_the_fixture_witness(symbol, veto):
    walls = (*ROOM, *symbol)
    words = (_tag("TAP"), _tag(veto, x=1.7, y=1.8, block=201))
    assert _drop_isolated_fixture_blobs(walls, (), _witness(*words)) == walls


@pytest.mark.parametrize("symbol", SYMBOLS, ids=SYMBOL_IDS)
def test_a_fixture_name_beyond_the_bounded_reach_does_not_witness(symbol):
    walls = (*ROOM, *symbol)
    assert _drop_isolated_fixture_blobs(walls, (), _witness(_tag("TAP", x=3.3, y=2.9))) == walls


def test_the_legend_entry_itself_never_labels_a_symbol_drawn_beside_the_legend():
    blob = (_w("lg", (20.5, 1.6), (20.85, 1.6), t=0.35),)
    walls = (*ROOM, *blob)
    assert _drop_isolated_fixture_blobs(walls, (), _witness()) == walls


def test_short_stub_touching_a_wall_is_kept_even_when_named():
    nib = _w("nib", (5, 2), (4.6, 2), t=0.1)
    assert len(_drop_isolated_fixture_blobs((*ROOM, nib), (), _witness(_tag("TAP", x=4.5)))) == 5


def test_detached_long_wall_is_kept_even_when_named():
    free = _w("free", (1, 2), (3, 2), t=0.1)
    assert len(_drop_isolated_fixture_blobs((*ROOM, free), (), _witness(_tag("TAP")))) == 5


def test_group_of_short_pieces_larger_than_a_fixture_is_kept_even_when_named():
    chain = tuple(_w(f"c{i}", (1 + 0.5 * i, 2), (1.5 + 0.5 * i, 2), t=0.1) for i in range(4))
    assert len(_drop_isolated_fixture_blobs((*ROOM, *chain), (), _witness(_tag("TAP")))) == 8


def test_blob_beside_an_opening_is_kept_as_a_jamb_even_when_named():
    blob = _w("jamb", (2.0, 2.0), (2.3, 2.0), t=0.3)
    op = SimpleNamespace(center_m=(2.6, 2.0), width_m=0.8)
    assert len(_drop_isolated_fixture_blobs((*ROOM, blob), (op,), _witness(_tag("TAP")))) == 5


def test_party_wall_is_never_dropped_even_when_named():
    party = _w("pw", (2.0, 2.0), (2.3, 2.0), t=0.3, role="party_wall")
    assert len(_drop_isolated_fixture_blobs((*ROOM, party), (), _witness(_tag("TAP")))) == 5


def test_order_and_identity_preserved():
    blob = _w("bin", (2.0, 2.0), (2.3, 2.0), t=0.3)
    walls = (ROOM[0], blob, *ROOM[1:])
    out = _drop_isolated_fixture_blobs(walls, (), _witness(_tag("BT")))
    assert out == ROOM and all(a is b for a, b in zip(out, ROOM))


def test_witness_reads_page_points_through_the_plan_origin_and_scale():
    # The same tag in page points maps onto the symbol only through the plan's own origin and metres-per-point.
    origin, m_per_pt = (100.0, 50.0), 0.01
    page_tag = (100.0 + 245.0, 50.0 + 210.0, 100.0 + 265.0, 50.0 + 220.0, "TAP", 200, 0, 0)
    witness = fixture_symbol_witness((page_tag,), origin, m_per_pt)
    assert _ids(_drop_isolated_fixture_blobs((*ROOM, *SQUARE), (), witness)) == ["n", "s", "w", "e"]
    shifted = fixture_symbol_witness((page_tag,), (0.0, 0.0), m_per_pt)
    assert len(_drop_isolated_fixture_blobs((*ROOM, *SQUARE), (), shifted)) == 5


@pytest.mark.parametrize("symbol", SYMBOLS, ids=SYMBOL_IDS)
@pytest.mark.parametrize("mark", ["D13", "D1", "D07"], ids=["two_digit", "one_digit", "zero_padded"])
def test_a_door_mark_in_reach_makes_the_piece_a_jamb_nib_not_a_fixture(symbol, mark):
    # A fixture code printed beside a short piece, with a door mark also in reach: a doorway is there, so the piece is
    # the nib of a real wall at the door and is kept.
    walls = (*ROOM, *symbol)
    words = (_tag("BT"), _tag(mark, x=1.7, y=1.8, block=202))
    assert _drop_isolated_fixture_blobs(walls, (), _witness(*words)) == walls


@pytest.mark.parametrize("symbol", SYMBOLS, ids=SYMBOL_IDS)
@pytest.mark.parametrize("word", ["D0", "DTR", "DP", "D13A"], ids=["zero", "code_word", "downpipe", "suffixed"])
def test_words_that_only_look_like_door_marks_do_not_veto(symbol, word):
    walls = (*ROOM, *symbol)
    words = (_tag("BT"), _tag(word, x=1.7, y=1.8, block=203))
    assert _ids(_drop_isolated_fixture_blobs(walls, (), _witness(*words))) == ["n", "s", "w", "e"]


@pytest.mark.parametrize("symbol", SYMBOLS, ids=SYMBOL_IDS)
def test_a_door_mark_beyond_reach_does_not_veto(symbol):
    walls = (*ROOM, *symbol)
    words = (_tag("BT"), _tag("D13", x=3.6, y=3.2, block=204))
    assert _ids(_drop_isolated_fixture_blobs(walls, (), _witness(*words))) == ["n", "s", "w", "e"]
