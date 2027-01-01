"""One plan with the sizes, the same plan beside it with the room names: one house, not two."""
import fitz
import pytest

import pb_imperial_sheets as sheets
from pb_plan_drawn_twice_on_a_sheet import names_onto_the_plan_with_sizes

ROOMS = {"BEDROOM": (90, 90), "KITCHEN": (250, 90), "BATHROOM": (90, 240)}


def _plan(page, x, *, names, odd=0.0):
    walls = [(0, 0, 320, 0), (0, 300, 320, 300), (0, 0, 0, 300), (320, 0, 320, 300), (170, 0, 170, 300), (0, 170, 170, 170)]
    walls += [(a + 7, b + 7, c - 7 * (c > a), d - 7 * (d > b)) for a, b, c, d in walls]
    walls += [(20 + 11 * n, 200 + 3 * n, 40 + 12 * n + odd * n, 200 + 3 * n) for n in range(20)]          # fittings, each its own length
    for a, b, c, d in walls:
        page.draw_line((x + a, 100 + b), (x + c, 100 + d))
    for text, (u, v) in ROOMS.items() if names else ():
        page.insert_text((x + u, 100 + v), text, fontsize=9)


def _sheet(*, odd=0.0, titles=("DIMENSIONED FLOOR PLAN", "FLOOR PLAN")):
    doc = fitz.open()
    page = doc.new_page(width=1200, height=800)
    _plan(page, 80, names=False)
    _plan(page, 700, names=True, odd=odd)
    page.insert_text((200, 300), "3068", fontsize=8)
    for x, title in zip((100, 720), titles):
        page.insert_text((x, 700), title, fontsize=12)
    return page


def _room(text):
    return text in ROOMS


def _where(page):
    return {line["text"].strip(): line["bbox"] for line in sheets._lines(page)}


def test_the_names_go_to_the_same_spot_on_the_plan_with_sizes():
    page = _sheet()
    before = _where(page)
    assert names_onto_the_plan_with_sizes(page, sheets._lines(page), _room, sheets._write)
    after = _where(page)
    for name in ROOMS:
        assert (after[name][0] + after[name][2]) / 2 == pytest.approx((before[name][0] + before[name][2]) / 2 - 620, abs=1.5)
    assert "3068" in after and "FLOOR PLAN" not in after and "DIMENSIONED FLOOR PLAN" in after
    assert all(d["rect"].x1 < 450 for d in page.get_drawings())           # the second house is off the copy


@pytest.mark.parametrize("sheet", [
    {"titles": ("FIRST FLOOR PLAN", "SECOND FLOOR PLAN")},                # two storeys
    {"titles": ("FLOOR PLAN", "ROOF PLAN")},
])
def test_two_different_plans_are_left_as_they_are(sheet):
    page = _sheet(**sheet)
    before = _where(page)
    assert names_onto_the_plan_with_sizes(page, sheets._lines(page), _room, sheets._write) is None
    assert _where(page) == before


def test_a_plan_of_another_shape_is_not_the_same_plan():
    page = _sheet(odd=2.0)
    assert names_onto_the_plan_with_sizes(page, sheets._lines(page), _room, sheets._write) is None
