"""One sheet with a small building's floor plan and its elevations: the plan is read from its own part of the sheet."""
import re

import fitz
import pytest

from pb_residential_plan_beside_elevations import plan_part_of_sheet, within

ROOM = re.compile(r"BATH|STORE|GYM", re.IGNORECASE)


def _page(rotation=0):
    page = fitz.open().new_page(width=800, height=600)
    page.set_rotation(rotation)
    return page


def _token(text, x, y):
    return {"text": text, "bbox": [x, y, x + 5.0 * len(text), y + 10.0]}


def _ink(*box):
    return {"rect": fitz.Rect(*box)}


BORDER = _ink(5, 5, 795, 595)
DRAWN = [BORDER, _ink(100, 50, 600, 180), _ink(100, 220, 600, 235), _ink(100, 300, 600, 380), _ink(100, 430, 600, 500)]
TITLES = [_token("Bathroom", 200, 100), _token("Floor Plan", 100, 195), _token("South Elevation", 100, 385), _token("North Elevation", 100, 505),
          _token("Shed Floor Plan & Elevations", 600, 570)]


def test_the_sheet_is_parted_between_the_plan_and_the_first_elevation():
    part = plan_part_of_sheet(_page(), TITLES, DRAWN, ROOM)
    assert part[:3] == (0.0, 0.0, 800.0) and 235 < part[3] < 300
    assert within(DRAWN[1]["rect"], part) and not within(DRAWN[3]["rect"], part) and not within(TITLES[2]["bbox"], part)


def test_a_sheet_stored_on_its_side_is_parted_the_same():
    page = _page(270)                      # shown 600 wide and 800 high
    back = page.derotation_matrix
    turn = lambda b: fitz.Rect(*b) * back
    shown = [(50, 50, 400, 200), (50, 320, 400, 420)]
    tokens = [{"text": t, "bbox": list(turn(b))} for t, b in (("Gym", (100, 100, 120, 110)), ("Floor Plan", (50, 210, 100, 220)), ("East Elevation", (50, 430, 120, 440)))]
    part = plan_part_of_sheet(page, tokens, [{"rect": turn(b)} for b in shown], ROOM)
    assert within(turn(shown[0]), part) and not within(turn(shown[1]), part)


@pytest.mark.parametrize("tokens", [
    TITLES[1:],                                                         # no room named
    [t for t in TITLES if "Elevation" not in t["text"]],                # nothing else titled
    [*TITLES, _token("First Floor Plan", 100, 540)],                    # two plans
    [*TITLES, _token("Roof Plan", 100, 20)],                            # another drawing on the plan's other side
    [*TITLES, _token("Store", 200, 340)],                               # a room named beyond the cut
])
def test_a_sheet_that_cannot_be_told_apart_stays_unread(tokens):
    assert plan_part_of_sheet(_page(), tokens, DRAWN, ROOM) is None


def test_no_blank_strip_no_cut():
    assert plan_part_of_sheet(_page(), TITLES, [*DRAWN, _ink(300, 180, 310, 320)], ROOM) is None
