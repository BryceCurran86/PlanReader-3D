"""GD is a ground floor door where the windows are tagged GW, and the lines round a lift car are no windows."""
from pb_residential_garage_doors import garage_door_names, storey_letter, without_storey_letter
from pb_residential_wall_gap_openings import without_lift_cars

MM = 35.28


def word(text, x=0, y=0):
    return (x, y, x + 20, y + 8, text, 0, 0, 0)


def texts(*tags):
    words = [word(t, i * 40) for i, t in enumerate(tags)]
    return [w[4] for w in without_storey_letter(words, letter)] if (letter := storey_letter(words)) else list(tags)


def test_the_storey_letter_comes_off_the_tags():
    assert texts("GD01", "GW01", "GW02", "RD01", "GARAGE") == ["D01", "W01", "W02", "RD01", "GARAGE"]
    assert texts("FD08", "FW01", "FW10") == ["D08", "W01", "W10"]


def test_gd_on_its_own_is_still_a_garage_door():
    assert texts("GD01", "W01", "W02") == ["GD01", "W01", "W02"]
    assert garage_door_names([word("GD01")])[0][0] == "GD01"


def test_two_letters_on_one_sheet_say_nothing():
    assert texts("GW01", "GW02", "FW01", "FW02") == ["GW01", "GW02", "FW01", "FW02"]


def window(x, y, **kw):
    return {"opening_category": "window", "bounds_pdf_pts": [x - 1, y - 1, x + 1, y + 1], **kw}


SIDES = [window(100, 78), window(100, 122), window(78, 100), window(122, 100)]


def test_the_sides_of_a_lift_car_are_no_windows():
    far = window(100, 160)
    assert without_lift_cars([*SIDES, far], [word("LIFT", 90, 96)], mm_per_pt=MM) == [far]


def test_windows_stay_without_a_lift_or_when_one_wall_only_is_near_it():
    assert without_lift_cars(SIDES, [word("STORE", 90, 96)], mm_per_pt=MM) == SIDES
    assert without_lift_cars(SIDES[:2], [word("LIFT", 90, 96)], mm_per_pt=MM) == SIDES[:2]
