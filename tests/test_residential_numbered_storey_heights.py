"""Ceiling heights from sections that name storeys by number."""
import fitz
import pytest

from pb_residential_numbered_storey_heights import (
    height_of_numbered_storeys,
    storeys_and_sizes,
    storeys_titled,
)

PT = 72.0 / 25.4 / 50.0      # 1:50, points per mm


def section(levels, sizes, *, slip=None):
    """levels {name: RL m}; sizes [(floor RL m, height mm)], each standing on that floor's line."""
    page = fitz.open().new_page(width=600, height=900)
    y = lambda level: 800 - (level - 100.0) * 1000 * PT
    for name, level in levels.items():
        page.insert_text((300, y(level) - 10), name, fontsize=8)
        page.insert_text((300, y(level) - 1), f"RL. {(slip or {}).get(name, level):.3f}", fontsize=8)
    for floor, height in sizes:
        length = fitz.get_text_length(str(height), fontsize=8)
        page.insert_text((280, y(floor) - height * PT / 2 + length / 2), str(height), fontsize=8, rotate=90)
    return page


LEVELS = {"GROUND": 100.0, "LEVEL 1": 103.1, "LEVEL 2": 106.2, "LEVEL 3": 109.6}


def test_a_storey_not_sized_takes_the_height_of_one_with_the_same_rise_only():
    sheets = [storeys_and_sizes(section(LEVELS, [(103.1, 2700)]))]
    assert sheets[0][1] == {1: {2700}}
    assert height_of_numbered_storeys(sheets, "LEVEL 1 PLAN") == (2700.0, "ceiling_height_sized_on_this_storey")
    assert height_of_numbered_storeys(sheets, "GROUND FLOOR PLAN")[0] == 2700.0
    assert height_of_numbered_storeys(sheets, "LEVEL 2 PLAN") == (None, "")        # 3.4 m to the next floor
    assert height_of_numbered_storeys(sheets, "FLOOR PLAN") == (None, "")


def test_floor_to_floor_sizes_and_sizes_off_the_floor_are_not_ceiling_heights():
    assert storeys_and_sizes(section(LEVELS, [(103.1, 3100)]))[1] == {}
    assert storeys_and_sizes(section(LEVELS, [(103.6, 2400)]))[1] == {}


def test_a_level_printed_wrong_for_where_it_is_drawn_is_not_used():
    levels, sized = storeys_and_sizes(section(LEVELS, [(103.1, 2700)], slip={"LEVEL 3": 112.4}))
    assert 3 not in levels and levels[2] == 106200 and sized == {1: {2700}}


def test_sizes_that_disagree_give_nothing():
    sheets = [storeys_and_sizes(section(LEVELS, [(103.1, h)])) for h in (2700, 2600)]
    assert height_of_numbered_storeys(sheets, "LEVEL 1 PLAN") == (None, "")


@pytest.mark.parametrize("title, storeys", [("LEVEL 1, 2 & 3 PLAN", {1, 2, 3}), ("Level 5-6 (Typical) GA Plan", {5, 6}), ("GROUND PLAN", {0}),
                                            ("BASEMENT LEVEL 1 PLAN", set()), ("LOWER GROUND FLOOR", set()), (None, set())])
def test_storeys_named_in_a_title(title, storeys):
    assert storeys_titled(title) == storeys
