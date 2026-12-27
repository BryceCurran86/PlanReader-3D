"""Electrical points come from the quantities printed in the legend, item by item."""
from pb_residential_complete_trades import extract_electrical_and_plumbing_fixtures
from pb_residential_electrical_legend import group_of, one_building_of_sheets, printed_quantities, totals_by_group


def row(y, count, item, x=100.0, count_x=60.0):
    out, at = [(count_x, y, count_x + 4.0 * len(count), y + 8.0, count)], x
    for w in item.split():
        out.append((at, y, at + 4.5 * len(w), y + 8.0, w))
        at += 4.5 * len(w) + 3.0
    return out


ITEMS = [("12", "DOUBLE GPO"), ("5", "SINGLE GPO"), ("18", "DOWNLIGHT POINT"), ("3", "EXHAUST FAN LIGHT"), ("5", "SMOKE ALARM"), ("1", "TV POINT")]


def table(count_x, x, heads):
    words = [(60, 0, 110, 10, "ELECTRICAL"), (113, 0, 145, 10, "LEGEND"), *heads]
    for i, (n, item) in enumerate(ITEMS):
        words += row(30.0 + 12.0 * i, n, item, x=x, count_x=count_x)
    return words


def test_counts_left_or_right_of_the_item():
    left = table(60, 100, [(55, 15, 80, 23, "Quantity"), (100, 15, 125, 23, "Name")])
    right = table(200, 60, [(196, 15, 210, 23, "No.")])
    for words in (left, right):
        assert [(r["count"], r["item"]) for r in printed_quantities(words)] == [(int(n), i) for n, i in ITEMS]


def test_a_legend_with_no_count_column_gives_nothing():
    assert printed_quantities(table(60, 100, [(100, 15, 125, 23, "Name")])) == []


def test_room_names_far_from_the_table_are_not_part_of_an_item():
    words = table(200, 100, [(196, 15, 210, 23, "Qty")]) + [(-60, 42, -30, 50, "KITCHEN")]
    assert printed_quantities(words)[1]["item"] == "SINGLE GPO"


def test_items_fall_in_the_right_group():
    want = {"GPO - Double with isolation switch": "gpo_power_point", "ISOLATION SWITCH": "switch_control", "EXHAUST FAN with LIGHT": "exhaust_fan",
            "CEILING FAN LIGHT": "ceiling_fan", "EXTERNAL LED DOWNLIGHT": "spotlight_exterior", "PENDANT LIGHT": "other_light", "METER BOX": "switchboard_meter",
            "FLOOD LIGHT WITH SENSOR": "spotlight_exterior", "NATIONAL BROADBAND POINT": "data_tv_nbn", "DUCTED HEATING POINT": "air_conditioning"}
    assert {k: group_of(k) for k in want} == want
    assert totals_by_group(printed_quantities(table(200, 60, [(196, 15, 210, 23, "No.")])))["gpo_power_point"] == 17


def test_one_list_per_level_adds_up_and_one_per_house_type_does_not():
    level = [{"page_index": 1, "title": "Electrical plan ground floor"}, {"page_index": 2, "title": "Electrical plan first floor"}]
    house = [{"page_index": 1, "title": "Electrical plan type A"}, {"page_index": 2, "title": "Electrical plan type B"}]
    assert one_building_of_sheets(level, [1, 2]) and not one_building_of_sheets(house, [1, 2]) and one_building_of_sheets([], [4])


def test_printed_quantities_replace_word_counts(tmp_path):
    import fitz

    doc = fitz.open()
    page = doc.new_page(width=600, height=400)
    for x0, _y0, _x1, y1, t in table(200, 60, [(196, 15, 210, 23, "No.")]):
        page.insert_text((x0, y1 + 20), t, fontsize=7)
    page.insert_text((300, 200), "GPO", fontsize=7)
    path = tmp_path / "e.pdf"
    doc.save(path)
    got = extract_electrical_and_plumbing_fixtures(path)["electrical"]
    assert got["counts_by_type"]["gpo_power_point"] == 17 and got["total_fixture_count"] == 44 and got["one_building"]


def test_a_note_is_not_a_point(tmp_path):
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 50), "ELECTRICAL PLAN", fontsize=9)
    page.insert_text((50, 80), "ENSURE ALL GPO AND SWITCHES ARE CLEAR OF THE BATH", fontsize=9)
    page.insert_text((50, 110), "SD", fontsize=9)
    path = tmp_path / "n.pdf"
    doc.save(path)
    assert extract_electrical_and_plumbing_fixtures(path)["electrical"]["counts_by_type"] == {"smoke_alarm": 1}


def test_an_item_on_two_lines_and_a_room_name_beside_the_table():
    words = [(60, 0, 110, 10, "ELECTRICAL"), (113, 0, 145, 10, "LEGEND"), (200, 15, 214, 23, "Count"), (60, 15, 80, 23, "Type")]
    for i, (n, item) in enumerate([("4", "TWO WAY SWITCH"), ("3", "DATA POINT"), ("9", ""), ("2", "TELEPHONE")]):
        words += row(40.0 + 30.0 * i, n, item, x=60.0, count_x=205.0)
    words += row(95.0, "", "Heating Cooling", x=60.0)[1:] + row(105.0, "", "Unit", x=60.0)[1:] + [(-40, 100, -20, 108, "BATH")]
    assert [(r["count"], r["item"]) for r in printed_quantities(words)][2] == (9, "Heating Cooling Unit")


def test_lighting_tables_side_by_side_leave_their_totals_out():
    words = []
    for x, items in ((0, [("40", "DOWNLIGHT"), ("2", "HANGING PENDANT"), ("42", "Grand total")]), (300, [("3", "DOUBLE FLOODLIGHT"), ("3", "Grand total")])):
        words += [(x + 30, 0, x + 70, 10, "Lighting"), (x + 73, 0, x + 115, 10, "Analysis"), (x + 140, 25, x + 165, 35, "Count"), (x + 180, 25, x + 215, 35, "Wattage")]
        for i, (n, item) in enumerate(items):
            words += row(50.0 + 20.0 * i, n, item, x=x + 5.0, count_x=x + 150.0) + [(x + 190, 50.0 + 20.0 * i, x + 198, 58.0 + 20.0 * i, "11")]
    assert [(r["count"], r["item"]) for r in printed_quantities(words)] == [(40, "DOWNLIGHT"), (2, "HANGING PENDANT"), (3, "DOUBLE FLOODLIGHT")]
