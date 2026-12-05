"""Hairline frames hugging a text label are drafting, not wall ink.

Synthetic rows only: no job coordinates, names or expected values.
"""
from __future__ import annotations

from pb_new_source_annotation_layer_scope import blank_text_frame_strokes


def _line(a, b, width=0.34, layer="Walls"):
    return {"type": "s", "fill": None, "width": width, "layer": layer, "items": (("l", a, b),)}


def _fill(x0, y0, x1, y1):
    return {"type": "f", "fill": (0, 0, 0), "width": None, "layer": "Walls",
            "items": (("re", (x0, y0, x1, y1)),)}


def _word(x0, y0, x1, y1, text, block=0, line=0, n=0):
    return (x0, y0, x1, y1, text, block, line, n)


def _blanked(rows, words):
    out, n = blank_text_frame_strokes(rows, rows, words)
    return n, [i for i, (a, b) in enumerate(zip(rows, out)) if a is not b]


# A vertical (rotated) tag beside a wall, framed on three sides and open to the wall.
WALL = _fill(100.0, 0.0, 102.5, 200.0)
TAG_WORDS = [
    _word(90.0, 60.0, 98.0, 70.0, "asw", 3, 0, 0),
    _word(90.0, 72.0, 98.0, 88.0, "1,510", 3, 0, 1),
    _word(90.0, 90.0, 98.0, 100.0, "600", 3, 0, 2),
]


def test_three_sided_tag_frame_on_a_wall_layer_is_blanked():
    rows = [
        WALL,
        _line((89.0, 59.0), (100.0, 59.0)),
        _line((89.0, 59.0), (89.0, 101.0)),
        _line((89.0, 101.0), (100.0, 101.0)),
    ]
    n, idx = _blanked(rows, TAG_WORDS)
    assert (n, idx) == (3, [1, 2, 3])


def test_closed_rectangle_around_horizontal_text_is_blanked():
    # Different drafting style: one polyline row per side, horizontal text.
    words = [_word(200.0, 300.0, 230.0, 308.0, "D07", 9, 1, 0)]
    rows = [
        _line((198.0, 298.0), (232.0, 298.0)),
        _line((232.0, 298.0), (232.0, 310.0)),
        _line((198.0, 310.0), (232.0, 310.0)),
        _line((198.0, 298.0), (198.0, 310.0)),
    ]
    assert _blanked(rows, words) == (4, [0, 1, 2, 3])


def test_wall_and_dimension_lines_beside_text_are_kept():
    # A long wall line and a dimension line run past the label: never frame edges.
    words = [_word(50.0, 40.0, 70.0, 46.0, "3,130", 1, 0, 0)]
    rows = [
        _line((0.0, 47.0), (300.0, 47.0)),   # dimension line under the text
        _line((48.0, 0.0), (48.0, 300.0)),   # wall line beside it
        _line((72.0, 0.0), (72.0, 300.0)),
    ]
    assert _blanked(rows, words) == (0, [])


def test_two_sided_frame_is_not_enough():
    rows = [
        _line((89.0, 59.0), (100.0, 59.0)),
        _line((89.0, 59.0), (89.0, 101.0)),
    ]
    assert _blanked(rows, TAG_WORDS) == (0, [])


def test_room_label_inside_a_small_room_is_kept():
    # Room walls are filled bands, and their hairline faces run past the label.
    words = [_word(110.0, 110.0, 130.0, 118.0, "WIR", 2, 0, 0)]
    rows = [
        _fill(100.0, 100.0, 140.0, 102.5),
        _line((100.0, 102.5), (140.0, 102.5)),
        _line((102.5, 100.0), (102.5, 140.0)),
        _line((137.5, 100.0), (137.5, 140.0)),
    ]
    assert _blanked(rows, words) == (0, [])


def test_line_inside_the_margin_without_a_corner_is_kept():
    # A window line within the margin of the tag that does not meet the frame corners.
    rows = [
        _line((89.0, 59.0), (100.0, 59.0)),
        _line((89.0, 59.0), (89.0, 101.0)),
        _line((89.0, 101.0), (100.0, 101.0)),
        _line((99.7, 62.0), (99.7, 98.0)),
    ]
    n, idx = _blanked(rows, TAG_WORDS)
    assert idx == [0, 1, 2]


def test_filled_or_thick_rows_and_no_words_are_untouched():
    rows = [
        _line((89.0, 59.0), (100.0, 59.0), width=1.2),
        _line((89.0, 59.0), (89.0, 101.0), width=1.2),
        _line((89.0, 101.0), (100.0, 101.0), width=1.2),
    ]
    assert _blanked(rows, TAG_WORDS) == (0, [])
    assert _blanked([_line((0, 0), (1, 0))], []) == (0, [])


def test_row_indices_are_preserved():
    rows = [WALL, _line((89.0, 59.0), (100.0, 59.0)), _line((89.0, 59.0), (89.0, 101.0)),
            _line((89.0, 101.0), (100.0, 101.0))]
    out, _n = blank_text_frame_strokes(rows, rows, TAG_WORDS)
    assert len(out) == len(rows) and out[0] is WALL
    assert all(not out[i]["items"] for i in (1, 2, 3))
