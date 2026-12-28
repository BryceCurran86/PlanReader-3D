"""Walls drawn whole under white patches, and sizes written with a space for the thousands."""
from types import SimpleNamespace

import fitz

from pb_residential_drawn_over import whole_plan_as_seen
from pb_residential_scale_chains import check_scale_against_chains, with_spaced_thousands

MM = 25.4 / 72.0 * 100.0


def _line(a, b, width=0.7, color=(0.0, 0.0, 0.0)):
    return {"color": color, "fill": None, "width": width, "rect": fitz.Rect(min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]) + 0.01, max(a[1], b[1]) + 0.01),
            "items": [("l", fitz.Point(*a), fitz.Point(*b))]}


def _patch(x0, y0, x1, y1):
    """As a CAD program paints a solid: two triangles in one path."""
    p = [fitz.Point(x1, y1), fitz.Point(x1, y0), fitz.Point(x0, y1), fitz.Point(x0, y0)]
    order = (0, 1, 2), (1, 2, 3)
    return {"color": None, "fill": (1.0, 1.0, 1.0), "fill_opacity": 1.0, "width": 0.0, "rect": fitz.Rect(x0, y0, x1, y1),
            "items": [("l", p[t[k]], p[t[(k + 1) % 3]]) for t in order for k in range(3)]}


def _sheet(doors=3, words=()):
    drawings = [_line((0, 100), (400, 100)), _line((0, 102), (400, 102))]
    swings = []
    for k in range(doors):
        x = 40 + 100 * k
        drawings.append(_patch(x, 99.6, x + 24, 102.4))
        swings.append(SimpleNamespace(centre=(x + 0.5, 100.0), radius_pt=23.0))
    return drawings, swings


def _left(drawings):
    return sorted((round(i[1].x), round(i[2].x)) for d in drawings if d["color"] for i in d["items"] if abs(i[1].y - 100) < 0.1)


def test_walls_under_white_patches_are_cut_where_doors_hang():
    drawings, swings = _sheet()
    seen = whole_plan_as_seen(drawings, swings, (), mm_per_pt=MM)
    assert len(seen) == len(drawings) and _left(seen) == [(0, 40), (64, 140), (164, 240), (264, 400)]


def test_patches_without_doors_or_behind_words_cut_nothing():
    drawings, swings = _sheet()
    assert whole_plan_as_seen(drawings, [], (), mm_per_pt=MM) is None
    assert whole_plan_as_seen(drawings, swings, [(40, 99, 64, 103, "BED"), (140, 99, 164, 103, "BED")], mm_per_pt=MM) is None
    drawings, swings = _sheet(doors=2)
    assert whole_plan_as_seen(drawings, swings, (), mm_per_pt=MM) is None


def _spaced(values, y=50.0, x=10.0):
    words, at = [], x
    for v in values:
        long = v / MM
        head, tail = str(v // 1000), f"{v % 1000:03d}"
        mid = at + long / 2
        words += [(head, (mid - 8, y - 7, mid - 4, y)), (tail, (mid - 2, y - 7, mid + 8, y))]
        at += long
    return words


def test_sizes_with_a_space_for_the_thousands_are_one_number():
    words = _spaced([3500, 2830, 1780, 5030, 1000, 14390])
    assert [t for t, _b in with_spaced_thousands(words)] == ["3500", "2830", "1780", "5030", "1000", "14390"]
    assert with_spaced_thousands(words[:8]) == [(t, tuple(map(float, b))) for t, b in words[:8]]            # four could be chance
    apart = [("90", (0, 0, 8, 7)), ("910", (10, 0, 22, 7))] * 8
    assert all(t in ("90", "910") for t, _b in with_spaced_thousands(apart))


def test_the_box_a_number_stands_in_is_not_its_ticks():
    drawings, words, x = [], [], 10.0
    for y in (50.0, 90.0):
        x = 10.0
        for v in (3500, 2830, 4780):
            long = v / MM
            drawings += [_line((x, y + 1), (x + long, y + 1), 0.2), _line((x, y - 3), (x, y + 5), 0.2), _line((x + long, y - 3), (x + long, y + 5), 0.2)]
            mid = x + long / 2
            words.append((str(v), (mid - 9, y - 7, mid + 9, y + 0.5)))
            for a, b in (((mid - 9.5, y - 7.2), (mid + 9.5, y - 7.2)), ((mid - 9.5, y + 2), (mid + 9.5, y + 2)), ((mid - 9.5, y - 7.2), (mid - 9.5, y + 2)), ((mid + 9.5, y - 7.2), (mid + 9.5, y + 2))):
                drawings.append(_line(a, b, 0.1))
            x += long
    checked = check_scale_against_chains(words, drawings, MM)
    assert checked["agreeing_intervals"] == checked["intervals_measured"] == 6
