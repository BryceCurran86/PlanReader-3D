"""An electrical plan with no legend is read by what it draws over the floor plan."""
import fitz

from pb_residential_electrical_overlay import marks_added, points_added
from pb_residential_takeoff_schedule import build_takeoff_schedule  # noqa: F401  (the schedule module loads with the rule in it)

ROOM = [{"region_id": "r1", "polygon_pdf_pts": [[100, 100], [500, 100], [500, 400], [100, 400]]}]


def _sheet(move=(0.0, 0.0), rings=(), extra=False):
    page = fitz.open().new_page(width=900, height=700)
    for i in range(80):
        x, long = 105 + 4.7 * i, 20 + 1.3 * i
        page.draw_line((x + move[0], 110 + move[1]), (x + move[0], 110 + long + move[1]))
    for x, y in rings:
        page.draw_circle((x + move[0], y + move[1]), 3.6)
    if extra:
        page.draw_line((120 + move[0], 380 + move[1]), (300 + move[0], 390 + move[1]))
    return page.get_drawings()


def test_only_what_the_electrical_sheet_adds_is_found_where_the_plan_sits_elsewhere_on_it():
    boxes = marks_added(_sheet((-34, 12), rings=[(200, 330), (400, 360)]), _sheet(), ROOM, mm_per_pt=35.28)
    assert sorted((round((b[0] + b[2]) / 2), round((b[1] + b[3]) / 2)) for b in boxes) == [(166, 342), (366, 372)]
    assert points_added(boxes, lambda b: "SA")["smoke_alarm"].__len__() == 2


def test_one_mark_that_cannot_be_read_leaves_the_count_to_a_person():
    boxes = marks_added(_sheet(rings=[(200, 330), (400, 360)]), _sheet(), ROOM, mm_per_pt=35.28)
    assert points_added(boxes, lambda b: "SA" if b[0] < 300 else "") is None
    assert points_added(boxes, lambda b: "SA" if b[0] < 300 else "XQ") is None


def test_a_wire_or_wall_drawn_only_there_is_no_mark():
    boxes = marks_added(_sheet(rings=[(200, 330)], extra=True), _sheet(), ROOM, mm_per_pt=35.28)
    assert points_added(boxes, lambda b: "SA") is None


def test_sheets_that_do_not_share_their_lines_are_not_laid_together():
    page = fitz.open().new_page(width=900, height=700)
    for i in range(80):
        page.draw_line((105 + 4 * i, 110), (105 + 4 * i, 300 + (i * 37) % 71))
    assert marks_added(page.get_drawings(), _sheet(), ROOM, mm_per_pt=35.28) is None
