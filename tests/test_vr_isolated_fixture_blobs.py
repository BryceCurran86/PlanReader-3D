"""Detached fixture symbols that reach the VR wall producers are not walls.

Synthetic segments only; no job names, coordinates or expected values.
"""
from __future__ import annotations

from types import SimpleNamespace

from pb_vr_source_plan_scene_builder import SourceWallSegment, _drop_isolated_fixture_blobs


def _w(wid, a, b, t=0.1, role="internal"):
    return SourceWallSegment(wall_id=wid, role=role, start_m=a, end_m=b, thickness_m=t)


ROOM = (
    _w("n", (0, 0), (5, 0)), _w("s", (0, 4), (5, 4)),
    _w("w", (0, 0), (0, 4)), _w("e", (5, 0), (5, 4)),
)


def test_compact_square_blob_inside_a_room_is_dropped():
    blob = _w("bin", (2.0, 2.0), (2.35, 2.0), t=0.35)
    out = _drop_isolated_fixture_blobs((*ROOM, blob))
    assert [w.wall_id for w in out] == ["n", "s", "w", "e"]


def test_plus_shaped_tap_symbol_of_two_short_strokes_is_dropped():
    a = _w("t1", (2.0, 2.0), (2.3, 2.0), t=0.09)
    b = _w("t2", (2.15, 1.85), (2.15, 2.25), t=0.09)
    assert len(_drop_isolated_fixture_blobs((*ROOM, a, b))) == 4


def test_short_stub_touching_a_wall_is_kept():
    nib = _w("nib", (5, 2), (4.6, 2), t=0.1)
    assert len(_drop_isolated_fixture_blobs((*ROOM, nib))) == 5


def test_detached_long_wall_is_kept():
    free = _w("free", (1, 2), (3, 2), t=0.1)
    assert len(_drop_isolated_fixture_blobs((*ROOM, free))) == 5


def test_group_of_short_pieces_larger_than_a_fixture_is_kept():
    chain = tuple(_w(f"c{i}", (1 + 0.5 * i, 2), (1.5 + 0.5 * i, 2), t=0.1) for i in range(4))
    assert len(_drop_isolated_fixture_blobs((*ROOM, *chain))) == 8


def test_blob_beside_an_opening_is_kept_as_a_jamb():
    blob = _w("jamb", (2.0, 2.0), (2.3, 2.0), t=0.3)
    op = SimpleNamespace(center_m=(2.6, 2.0), width_m=0.8)
    assert len(_drop_isolated_fixture_blobs((*ROOM, blob), (op,))) == 5


def test_party_wall_is_never_dropped():
    party = _w("pw", (2.0, 2.0), (2.3, 2.0), t=0.3, role="party_wall")
    assert len(_drop_isolated_fixture_blobs((*ROOM, party))) == 5


def test_order_and_identity_preserved():
    blob = _w("bin", (2.0, 2.0), (2.3, 2.0), t=0.3)
    walls = (ROOM[0], blob, *ROOM[1:])
    out = _drop_isolated_fixture_blobs(walls)
    assert out == ROOM and all(a is b for a, b in zip(out, ROOM))
