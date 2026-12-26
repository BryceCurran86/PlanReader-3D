"""A basement is a storey, and a storey title may carry on to a second line above its scale."""
import pytest

from pb_source_floor_plan_page_scope import _leading_floor_plan_title


def sheet(*lines):
    """(text, y) lines of one title block column, 10 pt high."""
    return [(10.0, text, (100.0, float(y), 180.0, float(y) + 10.0)) for text, y in lines]


@pytest.mark.parametrize("title", ["BASEMENT PLAN", "Basement 2 GA Plan", "BASEMENT LEVEL 1 PLAN", "BASEMENT FLOOR PLAN 2"])
def test_a_basement_plan_is_a_floor_plan(title):
    assert _leading_floor_plan_title(sheet((title, 100), ("1:200", 130))) == title


def test_a_storey_carried_on_to_a_second_line_is_its_title():
    assert _leading_floor_plan_title(sheet(("GROUND FLOOR -", 100), ("SHOPS | STORE", 111), ("1:200@A3", 140))) == "GROUND FLOOR -"


@pytest.mark.parametrize("lines", [
    (("ALT. GROUND FLOOR -", 100), ("BASEMENT", 111), ("1:200@A3", 125)),        # another version of the floor
    (("GROUND FLOOR -", 100), ("SHOPS", 111)),                                  # no scale: a note or a level mark
    (("GROUND FLOOR", 100), ("see detail", 111), ("1:200", 140)),
])
def test_an_alternative_a_note_or_a_mark_is_not(lines):
    assert _leading_floor_plan_title(sheet(*lines)) is None


def test_a_title_that_leads_into_its_storey_on_the_second_line_is_kept():
    lines = sheet(("DWELLING 1 - PROPOSED", 100), ("LOWER FLOOR", 111), ("1 : 100", 135))
    assert _leading_floor_plan_title(lines) == "LOWER FLOOR"
