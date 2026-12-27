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


def test_a_box_with_letters_is_counted_by_its_letters():
    p = _sheet()
    for y, name, mark in ((260, "AIR CONDITIONING UNIT", "A/C"), (305, "WALL MOUNTED LIGHT", "WL")):
        p.insert_text((100, y + 3), name, fontsize=8)
        p.draw_rect((50, y - 7, 72, y + 7))
        p.insert_text((55, y + 3), mark, fontsize=6)
    p.insert_text((640, 350), "WL", fontsize=6)
    p.insert_text((440, 220), "WL", fontsize=6)
    p.insert_text((420, 560), "ALL A/C UNITS TO HAVE AN ISOLATOR", fontsize=8)
    g = _groups(p)
    assert (g["other_light"]["count"], g["other_light"]["settled"]) == (2, True)
    assert (g["air_conditioning"]["count"], g["air_conditioning"]["settled"]) == (0, True)


def test_a_light_on_a_sensor_is_a_light():
    from pb_residential_electrical_legend import group_of

    assert group_of("LED LIGHT/ LED ON SENSOR") == "downlight_led"
    assert group_of("LED FLOOD LIGHT WITH SENSOR") == "spotlight_exterior"
    assert group_of("MOTION SENSOR") == "switch_control"


def test_a_plain_box_cannot_be_told_from_the_building():
    g = _groups(_sheet(blank_box=True))["smoke_alarm"]
    assert not g["settled"] and g["not_told"] == ["SMOKE ALARM"]


def test_no_legend_no_count():
    p = fitz.open().new_page()
    _downlight(p, 200, 200); p.insert_text((50, 50), "ELECTRICAL PLAN")
    assert legend_rows(p.get_text("words")) == [] and symbols_on_the_plan(p.get_drawings(), p.get_text("words")) == []


def test_a_switched_socket_is_a_power_point_and_a_light_strip_is_no_point():
    from pb_residential_electrical_legend import group_of
    assert group_of("Double switch socket outlet at 300mm above FFL") == group_of("DOUBLE SWITCHED SOCKET") == "gpo_power_point"
    assert group_of("Light switch") == "switch_control" and group_of("Switchboard") == "switchboard_meter"
    p = fitz.open().new_page(width=900, height=600)
    p.insert_text((60, 40), "ELECTRICAL LEGEND", fontsize=10)
    for k, (name, draw) in enumerate((("DOUBLE GPO", _power_point), ("LED STRIP LIGHTING", _downlight), ("CEILING FAN", _fan), ("SMOKE ALARM", _detector))):
        p.insert_text((100, 83 + 45 * k), name, fontsize=8); draw(p, 60, 80 + 45 * k)
    p.draw_rect((350, 100, 800, 500))
    for x in (400, 450, 500):
        _downlight(p, x, 300)
    g = _groups(p)["downlight_led"]
    assert not g["settled"] and g["count"] == 0 and g["not_told"] == ["LED STRIP LIGHTING"]


def test_two_items_set_close_together_in_the_legend_stay_two():
    p = fitz.open().new_page(width=900, height=600)
    p.insert_text((60, 40), "ELECTRICAL LEGEND", fontsize=10)
    for y, t in ((80, "DOUBLE GPO"), (110, "Sensor"), (121, "Electrical Meterbox"), (150, "SMOKE ALARM to be wired"), (161, "to the mains"), (190, "CEILING FAN")):
        p.insert_text((100, y), t, fontsize=8)
    assert [n for n, _b in legend_rows(p.get_text("words"))] == ["DOUBLE GPO", "Sensor", "Electrical Meterbox", "SMOKE ALARM to be wired to the mains", "CEILING FAN"]


def test_points_of_one_sheet_on_two_floor_plans_are_ordered_once():
    from pb_residential_takeoff_schedule import points_listed_on_each_plan
    make = lambda: {"rows": [{"key": k, "of": o, "quantity": 5, "status": "Estimate", "note": "n"} for k, o in (("electrical", None), ("electrical.ceiling_fan", "electrical"), ("floor", None))]}
    a, b, c = make(), make(), make()
    points_listed_on_each_plan([a, b, c], [[10], [10], []])
    assert [r["status"] for r in a["rows"]] == [r["status"] for r in b["rows"]] == ["Needs review", "Needs review", "Estimate"]
    assert all(r["status"] == "Estimate" for r in c["rows"]) and "order it once" in b["rows"][1]["note"]
