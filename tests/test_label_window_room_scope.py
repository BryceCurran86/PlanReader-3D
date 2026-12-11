"""A room read through a window round its name must not depend on the window.

Synthetic ink only. The window replaces a crop, never a wall or an exterior.
"""
from __future__ import annotations

from types import SimpleNamespace

import fitz
import pytest
from shapely.geometry import Point

import pb_source_native_tiled_room_face_authority as authority
from pb_external_footprint_first_trace import (
    ExternalFootprintTrace,
    bound_native_drawings_to_footprint,
    bound_native_drawings_to_window,
)
from pb_source_native_tiled_room_face_authority import (
    _label_window_scopes,
    _rings_agreed_by_both_windows,
)

SHA = "a" * 64
ROOM = ((40.0, 40.0), (60.0, 40.0), (60.0, 60.0), (40.0, 60.0))
WIDE, NARROW = (0.0, 0.0, 100.0, 100.0), (25.0, 25.0, 75.0, 75.0)


def _ring(points=ROOM, paths=(1, 2, 3, 4)):
    return SimpleNamespace(polygon_pdf_pts=points, bounding_wall_path_indices=paths)


def _bar(x0, y0, x1, y1, items=1):
    rect = fitz.Rect(x0, y0, x1, y1)
    return {"rect": rect, "fill": (0.0, 0.0, 0.0), "color": None, "type": "f",
            "layer": "", "width": None, "items": [("re", rect, 1)] * items}


def _page(width=1000.0, height=800.0):
    return SimpleNamespace(mediabox=fitz.Rect(0, 0, width, height))


def test_same_room_in_both_windows_is_kept():
    ring = _ring()
    assert _rings_agreed_by_both_windows(
        (((ring,), WIDE), ((_ring(),), NARROW))) == (ring,)


def test_the_wider_window_may_credit_more_wall_paths():
    wide = _ring(paths=(1, 2, 3, 4, 5))
    assert _rings_agreed_by_both_windows(
        (((wide,), WIDE), ((_ring(),), NARROW))) == (wide,)


@pytest.mark.parametrize("narrow", [
    (),                                                           # not found twice
    (_ring(paths=(1, 2, 3, 9)),),                                 # other walls own it
    (_ring(points=((40.0, 40.0), (61.0, 40.0), (61.0, 60.0), (40.0, 60.0))),),
])
def test_a_room_the_window_changed_is_refused(narrow):
    assert _rings_agreed_by_both_windows((((_ring(),), WIDE), (narrow, NARROW))) == ()


def test_a_room_touching_the_smaller_window_is_refused():
    edge = _ring(points=((25.0, 40.0), (60.0, 40.0), (60.0, 60.0), (25.0, 60.0)))
    assert _rings_agreed_by_both_windows((((edge,), WIDE), ((edge,), NARROW))) == ()


def test_two_different_windows_are_needed(monkeypatch):
    drawings = [_bar(480, 380, 520, 383)]
    scopes = _label_window_scopes(drawings, _page(), 1, Point(500, 400))
    assert len(scopes) == 2
    (_, wide), (_, narrow) = scopes
    assert wide[0] < narrow[0] and wide[2] > narrow[2]
    monkeypatch.setattr(authority, "LABEL_WINDOW_PAGE_DIVISORS", (1,))
    assert _label_window_scopes(drawings, _page(), 1, Point(500, 400)) == ()


def test_dense_ink_far_from_the_room_does_not_raise_the_cap():
    far = _bar(5, 5, 30, 8, items=20_001)
    near = _bar(480, 380, 520, 383)
    scopes = _label_window_scopes([far, near], _page(), 1, Point(500, 400))
    assert [scope.selected_source_path_indices for scope, _ in scopes] == [(1,), (1,)]
    beside = _bar(480, 420, 520, 423, items=20_001)
    assert _label_window_scopes([beside, near], _page(), 1, Point(500, 400)) == ()


def test_page_without_wall_ink_has_no_window():
    assert _label_window_scopes([], _page(), 1, Point(500, 400)) == ()


def test_footprint_crop_is_the_same_window_crop():
    drawings = [_bar(480, 380, 520, 383), _bar(5, 5, 30, 8)]
    box = (400.0, 300.0, 600.0, 500.0)
    trace = ExternalFootprintTrace(SHA, 0, "CANDIDATE", "synthetic",
                                   bbox_pdf_pts=box, candidate_count=1)
    by_footprint = bound_native_drawings_to_footprint(
        drawings, trace=trace, expected_source_sha256=SHA)
    assert by_footprint == bound_native_drawings_to_window(
        drawings, native_bbox=box, page_index=0)
    assert by_footprint.selected_source_path_indices == (0,)
    with pytest.raises(ValueError):
        bound_native_drawings_to_window(
            drawings, native_bbox=(10.0, 0.0, 10.0, 5.0), page_index=0)
