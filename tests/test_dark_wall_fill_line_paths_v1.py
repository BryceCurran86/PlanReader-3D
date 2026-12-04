"""Equivalent native dark paint must keep its source topology and authority."""

import copy

import fitz
import pytest

from pb_layered_wall_doorway_room_ring_shadow import (
    _collect_dark_painted_source_wall_strips,
    build_layered_wall_doorway_room_rings,
)
from pb_migration_contracts import EvidenceResolutionStatus as S


def _paint(points, *, closed=True, reverse=False, split=False, **overrides):
    points = list(reversed(points)) if reverse else list(points)
    if closed:
        points.append(points[0])
    items = []
    for a, b in zip(points, points[1:]):
        ends = [a, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), b] if split else [a, b]
        items.extend(("l", fitz.Point(*x), fitz.Point(*y)) for x, y in zip(ends, ends[1:]))
    return dict(fill=(.195, .195, .195), fill_opacity=1., color=None,
                layer="", items=items, **overrides)


def _corners(bounds):
    x0, y0, x1, y1 = bounds
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


@pytest.mark.parametrize("closed", [False, True])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("split", [False, True])
@pytest.mark.parametrize("bounds", [(0, 0, 12, 2), (17, -43, 21, 57)])
def test_connected_painted_line_rectangle_keeps_native_wall_source(closed, reverse, split, bounds):
    source = [{}, _paint(_corners(bounds), closed=closed, reverse=reverse, split=split)]
    before = copy.deepcopy(source)
    wall, = _collect_dark_painted_source_wall_strips(source)
    assert wall.polygon.bounds == bounds
    assert wall.native_path_indices() == (1,)
    assert source == before


@pytest.mark.parametrize("shape", [
    [(0, 0), (100, 0), (100, 4), (30, 4), (30, 2), (0, 2)],  # L-shaped paint
    [(0, 0), (100, 0), (100, 4)],  # triangular paint, not its bounding rectangle
    [(0, 0), (4, 0), (4, 4), (0, 4)],  # square symbol
    [(0, 0), (7, 0), (7, 1.5), (0, 1.5)],  # too short
])
def test_nonwall_paint_is_not_replaced_by_its_rectangle(shape):
    assert not _collect_dark_painted_source_wall_strips([_paint(shape)])


def test_disconnected_lines_and_trailing_subpaths_cannot_create_a_dark_wall():
    source = _paint(_corners((0, 0, 100, 4)))
    source["items"][1] = ("l", fitz.Point(0, 4), fitz.Point(100, 4))
    assert not _collect_dark_painted_source_wall_strips([source])
    source = _paint(_corners((0, 0, 100, 4)))
    source["items"].append(("l", fitz.Point(150, 0), fitz.Point(170, 0)))
    assert not _collect_dark_painted_source_wall_strips([source])


@pytest.mark.parametrize("field,value", [
    ("fill", (1., 1., 1.)), ("fill", (.4, .4, .4)),
    ("fill", (.1, .2, .1)), ("fill_opacity", .5), ("color", (0., 0., 0.)),
])
def test_line_path_does_not_bypass_existing_paint_gates(field, value):
    source = _paint(_corners((0, 0, 100, 4)))
    source[field] = value
    assert not _collect_dark_painted_source_wall_strips([source])


@pytest.mark.parametrize("width,height", [(100, 80), (180, 120)])
@pytest.mark.parametrize("rotation", [0, 90])
def test_complete_source_room_matches_rectangle_paint_and_remains_candidate(width, height, rotation):
    boxes = [(0, 0, width, 4), (0, 4, 4, height-4),
             (width-4, 4, width, height-4), (0, height-4, width, height)]
    def transform(point):
        x, y = point
        return (17-y, -43+x) if rotation else (17+x, -43+y)
    paths = [_paint([transform(p) for p in _corners(b)], split=True) for b in boxes]
    rectangles = []
    for row in paths:
        points = [p for item in row["items"] for p in item[1:]]
        bounds = (min(p.x for p in points), min(p.y for p in points),
                  max(p.x for p in points), max(p.y for p in points))
        rectangles.append(dict(row, items=[("re", fitz.Rect(*bounds), 1)]))
    def build(rows, **flags):
        return build_layered_wall_doorway_room_rings(
            rows, source_sha256="ab" * 32, page_index=0, **flags)
    assert build(paths) == build(paths, dark_painted_wall_source=False)
    assert not build(paths).rings
    before = copy.deepcopy(paths)
    result = build(paths, dark_painted_wall_source=True)
    assert result == build(rectangles, dark_painted_wall_source=True)
    ring, = result.rings
    assert ring.status is S.CANDIDATE
    assert set(ring.bounding_wall_path_indices) == {0, 1, 2, 3}
    assert not ring.metric_area_issued and not ring.commercial_projection_allowed
    assert not ring.takeoff_eligible and not result.closures
    assert paths == before
