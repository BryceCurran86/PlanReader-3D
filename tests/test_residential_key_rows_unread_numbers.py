"""A room list's rows give the numbers that were not read, once three read ones agree with their rows."""
from pb_residential_room_cells import key_numbers_by_row

NAMES = ["LANDING", "BEDROOM 1", "RUMPUS", "ENSUITE", "BATHROOM", "STORAGE", "BEDROOM 2", "BEDROOM 3", "BEDROOM 4"]
ROWS = [{"text": n, "cx": 100.0, "cy": 100.0 + 8 * i} for i, n in enumerate(NAMES)]


def key(*numbers):
    return {str(n): NAMES[n - 1] for n in numbers}


def test_three_agreeing_rows_number_the_rest():
    assert key_numbers_by_row(key(2, 6, 8), ROWS) == key(1, 2, 3, 4, 5, 6, 7, 8)


def test_two_are_too_few_and_a_list_out_of_order_is_left_alone():
    assert key_numbers_by_row(key(2, 8), ROWS) == key(2, 8)
    muddled = {**key(2, 8), "4": "BATHROOM"}
    assert key_numbers_by_row(muddled, ROWS) == muddled


def test_a_dimension_beside_a_small_number_is_no_room_key():
    from pb_residential_room_cells import names_a_room_in_words
    assert [n for n in ("3500", "1 280", "2480", "BED 1", "WC", "W.C.", "BATH") if names_a_room_in_words(n)] == ["BED 1", "WC", "W.C.", "BATH"]
