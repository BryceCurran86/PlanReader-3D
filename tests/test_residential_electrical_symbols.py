"""Electrical points counted from the symbols on the plan, looked up in the sheet's own legend."""
import fitz

from pb_residential_electrical_symbols import legend_rows, points_by_group, symbols_on_the_plan


def _power_point(p, x, y, s=1.0):
    p.draw_line((x, y), (x, y + 8 * s)); p.draw_line((x - 5 * s, y), (x + 5 * s, y)); p.draw_line((x - 5 * s, y), (x, y - 6 * s)); p.draw_line((x + 5 * s, y), (x, y - 6 * s))


def _downlight(p, x, y):
    p.draw_circle((x, y), 4); p.draw_line((x - 4, y), (x + 4, y)); p.draw_line((x, y - 4), (x, y + 4))


def _fan(p, x, y):
    p.draw_circle((x, y), 5)
    for dx, dy in ((0, -14), (12, 7), (-12, 7)):
        p.draw_line((x, y), (x + dx, y + dy))


def _detector(p, x, y):
    p.draw_rect((x - 5, y - 5, x + 5, y + 5)); p.draw_line((x - 5, y - 5), (x + 5, y + 5)); p.draw_line((x - 5, y + 5), (x + 5, y - 5))


def _sheet(fans=2, blank_box=False):
    p = fitz.open().new_page(width=900, height=600)
    p.insert_text((60, 40), "ELECTRICAL LEGEND", fontsize=10)
    for k, (name, draw) in enumerate((("DOUBLE GPO", _power_point), ("LED DOWNLIGHT", _downlight), ("CEILING FAN", _fan), ("SMOKE ALARM", _detector))):
        y = 80 + 45 * k
        p.insert_text((100, y + 3), name, fontsize=8)
        if name == "SMOKE ALARM" and blank_box:
            p.draw_rect((55, y - 5, 65, y + 5))
        else:
            draw(p, 60, y)
    p.draw_rect((350, 100, 800, 500))
    for x in (400, 500, 600):
        _power_point(p, x, 150)
    for x in (400, 450, 500, 550):
        _downlight(p, x, 300)
    for k in range(fans):
        _fan(p, 450 + 150 * k, 400)
    _detector(p, 700, 250)
    return p


def _groups(p):
    return points_by_group(symbols_on_the_plan(p.get_drawings(), p.get_text("words")))


def test_each_symbol_is_counted_on_the_plan_and_not_in_the_legend():
    g = _groups(_sheet())
    assert {k: v["count"] for k, v in g.items()} == {"gpo_power_point": 3, "downlight_led": 4, "ceiling_fan": 2, "smoke_alarm": 1}
    assert all(v["settled"] for v in g.values())


def test_a_symbol_that_is_never_drawn_settles_nothing():
    assert not _groups(_sheet(fans=0))["ceiling_fan"]["settled"]


def test_a_plain_box_cannot_be_told_from_the_building():
    g = _groups(_sheet(blank_box=True))["smoke_alarm"]
    assert not g["settled"] and g["not_told"] == ["SMOKE ALARM"]


def test_no_legend_no_count():
    p = fitz.open().new_page()
    _downlight(p, 200, 200); p.insert_text((50, 50), "ELECTRICAL PLAN")
    assert legend_rows(p.get_text("words")) == [] and symbols_on_the_plan(p.get_drawings(), p.get_text("words")) == []
