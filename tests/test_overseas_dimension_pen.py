"""Dimension lines as heavy as another office's walls are told by the sizes printed beside them (made-up sheet)."""
import fitz

from pb_imperial_sheets import plans_from
from pb_overseas_dimension_pen import without_dimension_lines


def _line(x0, y0, x1, y1, pen):
    return {"type": "s", "items": [("l", fitz.Point(x0, y0), fitz.Point(x1, y1))], "color": (0.0, 0.0, 0.0), "width": pen}


def _sheet(sizes_match=True, walls=1.42):
    lines, words = [], []
    for n in range(8):                                             # eight walls 10 m long, each two faces 150 mm apart
        lines += [_line(100, 100 + 60 * n, 1100, 100 + 60 * n, walls), _line(100, 115 + 60 * n, 1100, 115 + 60 * n, walls)]
    for n in range(40):
        x0, y, long = 100 + 200 * (n % 5), 700 + 20 * (n // 5), 100 + n
        lines.append(_line(x0, y, x0 + long, y, 0.7))
        words.append((x0 + long / 2 - 10, y - 9, x0 + long / 2 + 10, y - 1, str(10 * long if sizes_match else 5000)))
    lines += [_line(100, 690, 100, 704, 0.7), _line(150, 1000, 900, 1000, 0.7)]     # a line out to a wall, and a step
    lines += [_line(100 + 30 * n, 1100, 120 + 30 * n, 1100, walls) for n in range(12)]                # a roof edge in dashes
    lines += [_line(1100, 1110 + 30 * n, 1100, 1130 + 30 * n, walls) for n in range(3)]               # and round its corner
    return lines, words


def _pens(country="US", **how):
    lines, words = _sheet(**how)
    with plans_from(country):
        got = without_dimension_lines(lines, words, mm_per_pt=10.0)
    return got and [(d["width"], tuple(d["items"][0][1])[1]) for d in got]


def test_the_dimension_lines_go_and_the_walls_and_the_pens_other_lines_stay():
    got = _pens()
    assert len([1 for pen, _y in got if pen == 1.42]) == 16
    assert [y for pen, y in got if pen == 0.7] == [1000.0]


def test_without_proof_the_sheet_is_left_as_it_is():
    assert _pens(sizes_match=False) is None          # the lighter pen may be the inner walls'
    assert _pens(walls=0.8) is None                  # no heavier pen for the walls
    assert _pens(country="AU") is None
