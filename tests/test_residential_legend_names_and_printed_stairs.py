"""A word in the sheet's legend is no room, and a stair keeps the risers printed on the sheet below it."""
from pb_residential_room_cells import names_outside_the_legend
from pb_residential_stair_takeoff import stairs_on_this_floor, with_printed_sizes

MM = 35.277778


def _legend(rows):
    out = []
    for i, (code, meaning) in enumerate(rows):
        y = 100.0 + 7.0 * i
        out += [[604.0, y, 613.0, y + 7.0, code], [619.0, y, 640.0, y + 7.0, meaning]]
    return out


def test_a_name_in_a_column_of_codes_and_meanings_is_the_legend():
    words = _legend([("FR", "FRIDGE"), ("PA", "PANTRY"), ("RO", "ROBE"), ("DE", "DESK"), ("LI", "LINEN")])
    names = [("PANTRY", 629.0, 110.5), ("ROBE", 629.0, 117.5), ("ROBE", 300.0, 117.5)]
    assert names_outside_the_legend(names, words) == [("ROBE", 300.0, 117.5)]


def test_a_code_beside_a_room_name_on_the_plan_is_not():
    words = _legend([("W1", "PANTRY"), ("D2", "ROBE")])
    names = [("PANTRY", 629.0, 103.5), ("ROBE", 629.0, 110.5)]
    assert names_outside_the_legend(names, words) == names


def test_the_floor_above_takes_the_risers_printed_on_the_floor_below():
    stair = {"bbox_pdf_pts": [100.0, 100.0, 130.0, 130.0], "tread_lines": [5], "going_mm": 250}
    below = with_printed_sizes([stair], [[100.0, 85.0, 145.0, 93.0, "17 RISERS @ 176.5mm"]], MM)
    assert below[0]["printed_sizes"] == [[[17, 176]], []]
    assert "printed_sizes" not in with_printed_sizes([stair], [], MM)[0]
    above = stairs_on_this_floor([stair], [], MM, storey={"storey_below": 1, "stairs_from_below": [0], "stair_sizes_below": {0: below[0]["printed_sizes"]}})
    assert (above["risers"], above["printed"]) == (17, True)
    assert stairs_on_this_floor([stair], [], MM, storey={"storey_below": 1})["risers"] == 5
