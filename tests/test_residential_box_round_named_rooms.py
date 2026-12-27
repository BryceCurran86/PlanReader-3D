"""How much of the sheet is read when hardly any wall was found on it."""
from pb_residential_ingestion_suite import _box_round_the_named_rooms

SHEET, MM = (2384.0, 1684.0), 35.277778
FOUND = (114.0, 500.0, 917.0, 1200.0)
ROOMS = [("BEDROOM", 200.0 + 60.0 * i, 400.0 + 30.0 * (i % 20)) for i in range(28)]


def test_a_second_block_full_of_named_rooms_is_read_too():
    x0, y0, x1, y1 = _box_round_the_named_rooms(FOUND, 6, ROOMS, SHEET, MM)
    assert x0 <= 114 and y0 < 400 and x1 > 1800 and y1 >= 1200


def test_a_sheet_with_walls_keeps_the_box_they_give():
    assert _box_round_the_named_rooms(FOUND, 60, ROOMS, SHEET, MM) == FOUND


def test_a_few_names_or_a_table_at_the_edge_stretch_nothing():
    assert _box_round_the_named_rooms(FOUND, 6, ROOMS[:5], SHEET, MM) == FOUND
    assert _box_round_the_named_rooms(FOUND, 6, [("BEDROOM", 2200.0, 100.0 + 10 * i) for i in range(40)], SHEET, MM) == FOUND
