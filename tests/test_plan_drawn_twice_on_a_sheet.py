"""One plan with the sizes, the same plan beside it with the room names: one house, not two."""
import fitz
import pytest

import pb_imperial_sheets as sheets
from pb_plan_drawn_twice_on_a_sheet import sizes_onto_the_named_plan

ROOMS = {"BEDROOM": (90, 90), "KITCHEN": (250, 90), "BATHROOM": (90, 240)}
MM = 25.4 / 72 * 48


def _plan(page, x, *, names, odd=0.0):
    walls = [(0, 0, 320, 0), (0, 300, 320, 300), (0, 0, 0, 300), (320, 0, 320, 300), (170, 0, 170, 300), (0, 170, 170, 170)]
    walls += [(a + 7, b + 7, c - 7 * (c > a), d - 7 * (d > b)) for a, b, c, d in walls]
    walls += [(20 + 11 * n, 200 + 3 * n, 40 + 12 * n + odd * n, 200 + 3 * n) for n in range(20)]          # fittings, each its own length
    for a, b, c, d in walls:
        page.draw_line((x + a, 120 + b), (x + c, 120 + d))
    for text, (u, v) in ROOMS.items() if names else ():
        page.insert_text((x + u, 120 + v), text, fontsize=9)


def _dimensions(page, x, ratio=1.0):
    """Three sizes along the top and three down the side, each between two ticks."""
    for n, (a, b) in enumerate(((0, 320), (0, 170), (170, 320))):
        y = 100 - 16 * n
        page.draw_line((x + a, y), (x + b, y))
        for t in (a, b):
            page.draw_line((x + t, y - 4), (x + t, y + 4))
        text = f"{(b - a) * MM * ratio:.0f}"
        page.insert_text((x + (a + b) / 2 - fitz.get_text_length(text, fontsize=7) / 2, y - 2), text, fontsize=7)
    for n, (a, b) in enumerate(((0, 300), (0, 170), (170, 300))):
        u = x - 20 - 16 * n
        page.draw_line((u, 120 + a), (u, 120 + b))
        for t in (a, b):
            page.draw_line((u - 4, 120 + t), (u + 4, 120 + t))
        text = f"{(b - a) * MM * ratio:.0f}"
        page.insert_text((u - 2, 120 + (a + b) / 2 + fitz.get_text_length(text, fontsize=7) / 2), text, fontsize=7, rotate=90)


def _sheet(*, odd=0.0, titles=("DIMENSIONED FLOOR PLAN", "FLOOR PLAN"), printed="1:48", ratio=1.0):
    page = fitz.open().new_page(width=1200, height=800)
    _plan(page, 80, names=False)
    _dimensions(page, 80, ratio)
    _plan(page, 700, names=True, odd=odd)
    page.insert_text((200, 320), "914x2032", fontsize=8)
    for x, title in zip((100, 720), titles):
        page.insert_text((x, 700), title, fontsize=12)
        page.insert_text((x, 715), printed, fontsize=8)
    return page


def _take(page):
    return sizes_onto_the_named_plan(page, sheets._lines(page), lambda text: text in ROOMS, sheets._write)


def _where(page):
    return sorted((line["text"].strip(), *(round(v) for v in line["bbox"])) for line in sheets._lines(page))


def test_the_sizes_go_to_their_openings_on_the_named_plan():
    page = _sheet()
    before = {t: box for t, *box in _where(page)}
    assert _take(page)["sizes_moved"] == 1
    after = {t: box for t, *box in _where(page)}
    assert after["914x2032"][0] + after["914x2032"][2] == pytest.approx(before["914x2032"][0] + before["914x2032"][2] + 2 * 620, abs=4)
    assert all(after[name] == before[name] for name in ROOMS)
    assert "FLOOR PLAN" in after and "DIMENSIONED FLOOR PLAN" not in after
    assert min(d["rect"].x0 for d in page.get_drawings()) > 690           # the plan with sizes is off the copy, its dimension lines too


@pytest.mark.parametrize("sheet", [
    {"titles": ("FIRST FLOOR PLAN", "SECOND FLOOR PLAN")},                # two storeys
    {"titles": ("FLOOR PLAN", "ROOF PLAN")},
    {"odd": 2.0},                                                         # the fittings are not the same
    {"printed": "1:96"}, {"ratio": 1.04},                                 # the dimensions do not bear the printed scale out
])
def test_otherwise_the_sheet_is_left_as_it_is(sheet):
    page = _sheet(**sheet)
    before = _where(page), len(page.get_drawings())
    assert _take(page) is None
    assert (_where(page), len(page.get_drawings())) == before


def test_two_windows_on_one_line_are_both_sizes():
    assert sheets.in_millimetres("2646 SH 2646 SH") == "762x1372 SH 762x1372 SH"


def test_only_a_plan_in_a_ruled_panel_of_its_own_has_the_others_cleared():
    from pb_plan_drawn_twice_on_a_sheet import other_panels

    sheet = (0.0, 0.0, 1000.0, 800.0)
    frame = [(10, 10, 990, 10), (10, 790, 990, 790), (10, 10, 10, 790), (990, 10, 990, 790)]
    ruled = [*frame, (500, 10, 500, 790), (10, 400, 990, 400)]
    titles = [(100, 370, 200, 385), (100, 770, 200, 785)]                      # a roof plan top left, an electrical plan bottom left
    plan = (600, 100, 800, 300)
    assert other_panels(ruled, titles, plan, sheet) == [(10, 10, 500, 400), (10, 400, 500, 790)]
    assert other_panels(frame, titles, plan, sheet) == []                       # no lines between them: nothing says where one ends
    assert other_panels(ruled, titles, (450, 100, 800, 300), sheet) == []       # the plan runs across the line
