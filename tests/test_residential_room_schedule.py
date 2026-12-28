"""Rooms numbered on the plan and named in a schedule."""
import fitz

from pb_residential_room_cells import names_a_room_in_words
from pb_residential_room_schedule import numbers_on_the_plan, schedule_in, schedule_of

ROOMS = [("1", "KITCHEN"), ("2", "OFFICE"), ("3", "LUNCH ROOM"), ("4", "DECK")]


def _table(page, x=600, title="Room Schedule", rows=ROOMS):
    page.insert_text((x, 100), title, fontsize=10)
    for n, (number, name) in enumerate(rows):
        page.insert_text((x, 118 + 12 * n), number, fontsize=8)
        page.insert_text((x + 30, 118 + 12 * n), name, fontsize=8)
        page.insert_text((x + 110, 118 + 12 * n), "14 m2", fontsize=8)


def _numbers(page, places, size=14):
    for number, x, y in places:
        page.insert_text((x, y), number, fontsize=size)


def test_a_room_schedule_gives_each_number_its_name():
    page = fitz.open().new_page(width=842, height=595)
    _table(page)
    page.insert_text((60, 118), "SIDES WITH 75 GOLD BATTS", fontsize=8)
    assert schedule_in(page.get_text("words"), names_a_room_in_words) == dict(ROOMS)


def test_a_door_schedule_with_room_names_is_not_one():
    page = fitz.open().new_page(width=842, height=595)
    _table(page, title="Door Schedule Room Name", rows=[(f"D0{n}", name) for n, name in ROOMS])
    assert schedule_in(page.get_text("words"), names_a_room_in_words) == {}


def test_the_numbers_on_the_plan_are_named_and_the_grid_bubbles_are_not(tmp_path):
    doc = fitz.open()
    doc.new_page(width=842, height=595)
    _table(doc.new_page(width=842, height=595))
    plan = doc[0]
    _numbers(plan, [("1", 100, 200), ("2", 250, 320), ("3", 380, 210), ("4", 200, 420)])
    _numbers(plan, [(str(n), 60 + 90 * n, 60) for n in range(1, 5)], size=18)                # the grid, in a line across the top
    doc.save(tmp_path / "set.pdf")
    names = dict(schedule_of(str(tmp_path / "set.pdf"), 0.0))
    assert names == dict(ROOMS)
    found = numbers_on_the_plan(plan, names, (0, 0, 842, 595))
    assert sorted(n for n, _x, _y in found) == ["DECK", "KITCHEN", "LUNCH ROOM", "OFFICE"] and all(y > 150 for _n, _x, y in found)


def test_a_number_two_storeys_name_differently_is_left_unnamed(tmp_path):
    doc = fitz.open()
    _table(doc.new_page(width=842, height=595))
    _table(doc.new_page(width=842, height=595), rows=[("1", "BED 1"), *ROOMS[1:]])
    doc.save(tmp_path / "set.pdf")
    assert "1" not in dict(schedule_of(str(tmp_path / "set.pdf"), 0.0))
