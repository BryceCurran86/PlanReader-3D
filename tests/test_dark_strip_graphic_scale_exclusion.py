"""A graphic checkerboard scale bar is not a painted wall.

Drawing styles covered: rectangle ('re') blocks and closed-line blocks, horizontal
and vertical scales, two different block modules. Real wall bars (collinear runs,
offset steps not equal to the thickness, two-block pairs) must still be admitted.
"""
from __future__ import annotations

import fitz
from shapely.geometry import box

from pb_layered_wall_doorway_room_ring_shadow import (
    _collect_dark_painted_source_wall_strips,
    _graphic_scale_block_paths,
    _Strip,
)


def _re_row(x0, y0, x1, y1, fill=(0.0, 0.0, 0.0)):
    return {"fill": fill, "color": None, "fill_opacity": 1.0, "layer": "",
            "items": [("re", fitz.Rect(x0, y0, x1, y1), 1)]}


def _line_row(x0, y0, x1, y1, fill=(0.0, 0.0, 0.0)):
    p = [fitz.Point(x0, y0), fitz.Point(x1, y0), fitz.Point(x1, y1), fitz.Point(x0, y1)]
    return {"fill": fill, "color": None, "fill_opacity": 1.0, "layer": "",
            "items": [("l", p[0], p[1]), ("l", p[1], p[2]), ("l", p[2], p[3]), ("l", p[3], p[0])]}


def _checkerboard(row, origin, module, thick, count, *, vertical=False):
    x, y = origin
    rows = []
    for i in range(count):
        offset = thick if i % 2 else 0.0
        if vertical:
            rows.append(row(x + offset, y + i * module, x + offset + thick, y + (i + 1) * module))
        else:
            rows.append(row(x + i * module, y + offset, x + (i + 1) * module, y + offset + thick))
    return rows


def _paths(rows):
    return {s.path_index for s in _collect_dark_painted_source_wall_strips(rows)}


def test_horizontal_checkerboard_scale_of_closed_line_blocks_is_not_wall():
    # Metric 1:100 style: 1 m blocks, 2.83 pt bars, drawn as closed line paths.
    rows = _checkerboard(_line_row, (870.74, 747.54), 28.3465, 2.8346, 10)
    assert _paths(rows) == set()


def test_vertical_checkerboard_scale_of_rectangles_is_not_wall():
    # Imperial 1/8" style: 36 pt blocks, 3 pt bars, drawn as rectangles, vertical.
    rows = _checkerboard(_re_row, (40.0, 100.0), 36.0, 3.0, 5, vertical=True)
    assert _paths(rows) == set()


def test_walls_next_to_a_scale_are_kept():
    scale = _checkerboard(_re_row, (500.0, 700.0), 28.3465, 2.8346, 6)
    wall = [_re_row(100.0, 200.0, 400.0, 206.0), _line_row(100.0, 206.0, 106.0, 500.0)]
    rows = wall + scale
    assert _paths(rows) == {0, 1}


def test_collinear_wall_segments_on_one_row_are_kept():
    # A wall split into equal abutting segments stays on one row: not a scale.
    rows = [_re_row(100.0 + 50 * i, 200.0, 150.0 + 50 * i, 206.0) for i in range(5)]
    assert _paths(rows) == set(range(5))


def test_wall_jog_not_equal_to_thickness_is_kept():
    # Steps sideways by 20 pt (not the 6 pt thickness): a staggered wall, not a scale.
    rows = [_re_row(100.0 + 60 * i, 200.0 + (20.0 if i % 2 else 0.0),
                    160.0 + 60 * i, 206.0 + (20.0 if i % 2 else 0.0)) for i in range(4)]
    assert _paths(rows) == set(range(4))


def test_two_blocks_are_not_enough_evidence_of_a_scale():
    rows = _checkerboard(_re_row, (100.0, 100.0), 40.0, 4.0, 2)
    assert _paths(rows) == {0, 1}


def test_unequal_block_lengths_are_not_a_scale():
    rows = [
        _re_row(100.0, 100.0, 140.0, 104.0),
        _re_row(140.0, 104.0, 200.0, 108.0),
        _re_row(200.0, 100.0, 230.0, 104.0),
    ]
    assert _paths(rows) == {0, 1, 2}


def test_staggered_wall_connected_to_perpendicular_wall_is_kept():
    """True staggered-wall negative: alternating thickness-offset wall runs connected
    to a perpendicular room wall must NOT be misclassified as a graphic scale bar."""
    staggered = _checkerboard(_re_row, (100.0, 200.0), 40.0, 4.0, 4)
    perp_return = _re_row(100.0, 200.0, 104.0, 320.0)
    rows = staggered + [perp_return]
    assert _paths(rows) == set(range(len(rows)))


def test_detector_is_non_vacuously_input_order_invariant():
    """Non-vacuous input-order invariance on unfiltered mixed strips (scale + wall)."""
    scale_strips = [
        _Strip(
            i,
            10.0 + i * 30.0,
            10.0 + (3.0 if i % 2 else 0.0),
            10.0 + (i + 1) * 30.0,
            10.0 + (6.0 if i % 2 else 3.0),
            box(
                10.0 + i * 30.0,
                10.0 + (3.0 if i % 2 else 0.0),
                10.0 + (i + 1) * 30.0,
                10.0 + (6.0 if i % 2 else 3.0),
            ),
        )
        for i in range(7)
    ]
    wall_strip = _Strip(99, 0.0, 300.0, 300.0, 306.0, box(0.0, 300.0, 300.0, 306.0))
    unfiltered = scale_strips + [wall_strip]

    forward = _graphic_scale_block_paths(unfiltered)
    backward = _graphic_scale_block_paths(list(reversed(unfiltered)))
    interleaved = _graphic_scale_block_paths(unfiltered[::2] + unfiltered[1::2])

    assert forward == set(range(7))  # non-vacuous: all 7 scale blocks detected, wall 99 kept
    assert forward == backward == interleaved

    # End-to-end collector order invariance on raw drawing rows.
    raw_rows = _checkerboard(_re_row, (10.0, 10.0), 30.0, 3.0, 7) + [_re_row(0.0, 300.0, 300.0, 306.0)]
    kept_fwd = [(s.x0, s.y0, s.x1, s.y1) for s in _collect_dark_painted_source_wall_strips(raw_rows)]
    kept_rev = [(s.x0, s.y0, s.x1, s.y1) for s in _collect_dark_painted_source_wall_strips(list(reversed(raw_rows)))]
    assert kept_fwd == [(0.0, 300.0, 300.0, 306.0)]
    assert kept_rev == kept_fwd
