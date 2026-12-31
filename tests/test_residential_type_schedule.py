"""Heights off a schedule of types, for plans that print no mark beside their glass."""
from types import SimpleNamespace as NS

import pb_residential_type_schedule as T

MM = 35.0


def _p(x, y):
    return NS(x=float(x), y=float(y))


def _line(x0, y0, x1, y1, pen=0.28):
    return {"color": (0, 0, 0), "width": pen, "items": [("l", _p(x0, y0), _p(x1, y1))]}


def _arrow(x, y, way):
    """A shaft 6 pt long with its point at the ``way`` end."""
    tip = x + 6 if way > 0 else x
    return [_line(x, y, x + 6, y), _line(tip, y, tip - 1.2 * way, y - 1.2), _line(tip, y, tip - 1.2 * way, y + 1.2)]


def _table(*rows):
    words, y = [], 10.0
    for row in (("Mark", "Level", "Width", "Height", "Sill"), *rows):
        for x, cell in zip((10, 70, 140, 210, 280), row):
            for part in cell.split():
                words.append((x, y, x + 4.0 * len(part), y + 8, part))
                x += 4.0 * len(part) + 2
        y += 10
    return words


ROWS = (("D1", "Level 1", "<varies>", "3000", "0"), ("W1", "Level 1", "<varies>", "2000", "900"), ("D2", "Level 1", "3000", "3000", "0"),
        ("F1", "Level 1", "1000", "1800", "900"), ("D1", "Level 2", "<varies>", "<varies>", "0"))
PICTURED = {"D1": "<", "W1": "<", "D2": "<>", "F1": ""}


def _glass(oid, x, wide_mm, pen, arrows=()):
    """An opening in a 280 mm wall lying across the page, its two faces drawn with ``pen``."""
    x1 = x + wide_mm / MM
    op = {"opening_id": oid, "opening_category": "window", "bounds_pdf_pts": [x, 100.0, x1, 108.0], "gap_width_mm": wide_mm, "wall_thickness_mm": 280.0}
    return op, [_line(x, 100, x1, 100, pen), _line(x, 108, x1, 108, pen), *[d for at, way in arrows for d in _arrow(x + at, 112, way)]]


def _read(*glass, storey=(1.0, 1.0)):
    plan = {"page_index": 3, "openings": [g[0] for g in glass], "storey": storey, "drawings": [d for g in glass for d in g[1]], "mm_per_pt": MM}
    return {k[1]: v for k, v in T.heights_by_type([plan], T.read_type_table(_table(*ROWS)), PICTURED).items()}


KNOWN = (_glass("s1", 0, 3000, 0.5, ((10, -1), (60, 1))), _glass("s2", 200, 3000, 0.5, ((10, -1), (60, 1))),
         _glass("f1", 400, 1000, 0.25), _glass("f2", 500, 1000, 0.25))


def test_the_table_is_read_with_its_storeys_and_what_varies():
    rows = T.read_type_table(_table(*ROWS))
    assert [(r["mark"], r["storeys"], r["width_mm"], r["height_mm"], r["sill_mm"]) for r in rows][:2] == [
        ("D1", (1.0, 1.0), None, 3000.0, 0.0), ("W1", (1.0, 1.0), None, 2000.0, 900.0)]
    assert rows[-1]["height_mm"] is None and len(rows) == 5


def test_an_arrow_needs_both_its_barbs():
    assert len(T.arrows(_arrow(10, 10, 1), MM)) == 1
    assert not T.arrows(_arrow(10, 10, 1)[:2], MM)


def test_a_width_and_a_way_of_sliding_settle_the_type():
    got = _read(*KNOWN)
    assert {k: v["height_mm"] for k, v in got.items()} == {"s1": 3000.0, "s2": 3000.0, "f1": 1800.0, "f2": 1800.0}


def test_a_slider_that_could_be_a_door_or_a_window_goes_by_the_pen_across_it():
    got = _read(*KNOWN, _glass("door", 600, 2200, 0.5, ((20, -1),)), _glass("window", 800, 2200, 0.25, ((20, -1),)))
    assert (got["door"]["height_mm"], got["door"]["marks"]) == (3000.0, ["D1"])
    assert (got["window"]["height_mm"], got["window"]["sill_mm"]) == (2000.0, 900.0)


def test_it_is_left_without_a_height_where_the_pens_say_nothing():
    door, window = _glass("door", 600, 2200, 0.25, ((20, -1),)), _glass("window", 800, 2200, 0.25, ((20, -1),))
    same_pen = [_glass(o["opening_id"], o["bounds_pdf_pts"][0], o["gap_width_mm"], 0.25, a) for (o, _d), a in
                zip(KNOWN, (((10, -1), (60, 1)), ((10, -1), (60, 1)), (), ()))]
    got = _read(*same_pen, door, window)
    assert "door" not in got and "window" not in got


def test_a_height_that_varies_or_a_storey_not_named_gives_nothing():
    assert _read(_glass("a", 0, 2200, 0.5, ((20, -1),)), storey=(2.0, 2.0)) == {}
    assert _read(*KNOWN, storey=None) == {}
