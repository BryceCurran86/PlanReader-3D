"""Native filled wall paths must preserve their source segment connections."""

import fitz
import pytest

import pb_layered_wall_doorway_room_ring_shadow as original
import pb_next_wall_ring_preview as preview


def _items(points):
    return [("l", fitz.Point(*a), fitz.Point(*b)) for a, b in zip(points, points[1:])]


def _row(items):
    points = [point for item in items for point in item[1:]]
    return {
        "type": "f", "layer": "Enclosure_WallExternal",
        "fill": (0, 0, 0), "color": None, "fill_opacity": 1,
        "rect": fitz.Rect(
            min(p.x for p in points), min(p.y for p in points),
            max(p.x for p in points), max(p.y for p in points),
        ),
        "items": items,
    }


@pytest.mark.parametrize("engine", [original, preview])
@pytest.mark.parametrize("size", [(12, 2), (100, 4)])
@pytest.mark.parametrize("reverse", [False, True])
def test_continuous_short_and_long_source_walls_survive(engine, size, reverse):
    width, height = size
    points = [(0, 0), (width, 0), (width, height), (0, height), (0, 0)]
    items = _items(points[::-1] if reverse else points)
    strips, other = engine._collect_strips([_row(items)])
    assert other == []
    strip, = strips
    assert strip.polygon.area == width * height
    assert strip.native_path_indices() == (0,)
    assert engine._rect_of_closed_line_path(items) == (0, 0, width, height)


@pytest.mark.parametrize("engine", [original, preview])
def test_pdf_implicit_fill_closure_is_preserved(engine):
    items = _items([(0, 0), (12, 0), (12, 2), (0, 2)])
    strips, other = engine._collect_strips([_row(items)])
    strip, = strips
    assert strip.polygon.area == 24
    assert other == []


@pytest.mark.parametrize("engine", [original, preview])
def test_disconnected_duplicate_strokes_cannot_become_a_wall_rectangle(engine):
    items = [
        ("l", fitz.Point(0, 0), fitz.Point(100, 0)),
        ("l", fitz.Point(0, 4), fitz.Point(100, 4)),
        ("l", fitz.Point(100, 4), fitz.Point(0, 4)),
        ("l", fitz.Point(100, 0), fitz.Point(0, 0)),
    ]
    assert engine._rect_of_closed_line_path(items) is None
    assert engine._collect_strips([_row(items)]) == ([], [])


@pytest.mark.parametrize("engine", [original, preview])
def test_extra_subpath_after_closed_wall_is_not_silently_discarded(engine):
    items = _items([(0, 0), (100, 0), (100, 4), (0, 4), (0, 0)])
    items += _items([(150, 0), (170, 0)])
    assert engine._collect_strips([_row(items)]) == ([], [])
