"""British planning drawings: the whole job on one sheet, each drawing titled with its own scale."""
import fitz
import pytest

import pb_plans_on_a_full_sheet as full

ROOMS = (("KITCHEN", 60, 60), ("HALL", 60, 160), ("LOUNGE", 200, 60))


def _house(page, x, y):
    for n in range(0, 9):
        page.draw_line((x + 30 * n, y), (x + 30 * n, y + 200))
        page.draw_line((x, y + 25 * n), (x + 240, y + 25 * n))
    for d in range(0, 240, 10):
        page.draw_line((x + d, y), (x + d + 10, y + 10))
    for text, u, v in ROOMS:
        page.insert_text((x + u, y + v), text, fontsize=9)


def _sheet(*, titles=("AS PROPOSED GROUND FLOOR PLAN - 1:50", "AS PROPOSED FIRST FLOOR PLAN - 1:50"), apart=440):
    doc = fitz.open()
    page = doc.new_page(width=2384, height=1684)
    for n, title in enumerate(titles):
        _house(page, 200 + apart * n, 900)
        page.insert_text((200 + apart * n, 1130), title, fontsize=14)
    for n in range(40):
        page.draw_line((300 + 5 * n, 200), (300 + 5 * n, 400))
    page.insert_text((300, 430), "FRONT ELEVATION - 1:100", fontsize=14)
    page.insert_text((1500, 300), "Kitchen to have mechanical ventilation with an extract rate of 60 l/s", fontsize=8)
    return doc.tobytes()


def _texts(page):
    return {" ".join(line.split()) for line in page.get_text().split("\n") if line.strip()}


@pytest.mark.parametrize("line, found", [
    ("AS PROPOSED GROUND FLOOR PLAN - 1:50", ("PROPOSED GROUND FLOOR PLAN", "1:50", True, False)),
    ("As Existing First Floor Plan 1:100", ("EXISTING FIRST FLOOR PLAN", "1:100", True, True)),
    ("SITE LOCATION PLAN 1:1250", ("SITE LOCATION PLAN", "1:1250", False, False)),
    ("ELEVATION ON A - 1:100", ("ELEVATION ON A", "1:100", False, False)),
    ("AS PROPOSED PLANS AND ELEVATIONS", None),
    ("THIS BAR SHOULD SCALE 5M @ 1:50", None),
])
def test_a_drawing_is_known_by_its_title_and_scale(line, found):
    got = full.titled_drawings([{"text": line}])
    assert [(d["title"], d["scale"], d["floor_plan"], d["existing"]) for d in got] == ([found] if found else [])


def test_each_floor_has_its_own_page_and_the_elevations_are_kept():
    payload, holds, without = full.british_sheets_taken_apart(_sheet())
    assert holds == {0: (0, 0), 1: (0, 1), 2: (0, 2)} and without == [2]
    doc = fitz.open("pdf", payload)
    ground, first, rest = (_texts(page) for page in doc)
    assert {"PROPOSED GROUND FLOOR PLAN", "SCALE 1:50", "KITCHEN", "HALL", "LOUNGE"} == ground
    assert "PROPOSED FIRST FLOOR PLAN" in first and "PROPOSED GROUND FLOOR PLAN" not in first
    assert "FRONT ELEVATION - 1:100" in rest and "KITCHEN" not in rest
    assert all(d["rect"].x0 >= 195 and d["rect"].x1 <= 460 and d["rect"].y0 >= 890 for d in doc[0].get_drawings())        # nothing moved


@pytest.mark.parametrize("sheet", [
    {"titles": ("AS EXISTING GROUND FLOOR PLAN - 1:50",)},                                                # the house as it stands
    {"titles": ("AS PROPOSED GROUND FLOOR PLAN - 1:50",) * 2},                                            # which is upstairs is not said
    {"titles": ("PROPOSED PLAN", "PROPOSED PLAN")},
    {"apart": 180},                                                                                       # one drawn over the other
])
def test_a_sheet_that_cannot_be_told_apart_is_left_as_it_is(sheet):
    payload = _sheet(**sheet)
    assert full.british_sheets_taken_apart(payload) == (payload, {}, [])


def test_what_is_cleared_covers_all_but_the_plans():
    boxes = full.all_but((0, 0, 100, 100), [(20, 20, 60, 60)])
    assert sum((b[2] - b[0]) * (b[3] - b[1]) for b in boxes) == 100 * 100 - 40 * 40
