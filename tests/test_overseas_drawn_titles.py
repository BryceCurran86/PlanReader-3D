"""The floor plan of a sheet whose titles are drawn as lines (made-up sheet, no plan data)."""
import fitz

from pb_overseas_drawn_titles import floor_plan_by_its_drawn_title


def _sheet(name="FOUNDATION, FLOOR AND ROOF PLANS"):
    page = fitz.open().new_page(width=1200, height=800)
    for x0, y0 in ((50, 50), (600, 50), (50, 450)):
        for k in range(120):
            page.draw_rect(fitz.Rect(x0 + k, y0 + k, x0 + 300 - k, y0 + 280 - k))
    page.insert_text((700, 780), name, fontsize=9)
    return page


def _lines(page):
    return [{"text": "".join(s["text"] for s in line["spans"]), "bbox": line["bbox"]} for b in page.get_text("dict")["blocks"] for line in b.get("lines") or ()]


SEEN = [("FOUNDATION PLAN", (50, 336, 160, 350)), ("FLOOR PLAN", (600, 336, 690, 350)), ("ROOF PLAN", (50, 736, 130, 750)), ("KITCHEN/LIVING", (700, 150, 780, 160))]
_keep = lambda page, lines, again: None
IS_ROOM = lambda text: text in ("KITCHEN", "LIVING")


def test_the_other_drawings_go_and_the_floor_plan_is_named():
    page = _sheet()
    assert floor_plan_by_its_drawn_title(page, _lines(page), IS_ROOM, _keep, read=lambda p: SEEN)
    left = [d["rect"] for d in page.get_drawings()]
    assert len(left) == 120 and all(r.x0 >= 599 for r in left)
    assert "FLOOR PLAN\n" in page.get_text()


def test_otherwise_the_sheet_is_left_as_it_is():
    never = lambda p: (_ for _ in ()).throw(AssertionError("the picture is read only for a sheet of several plans"))
    page = _sheet("SITE PLAN")
    assert not floor_plan_by_its_drawn_title(page, _lines(page), IS_ROOM, _keep, read=never)
    for seen in (SEEN[:1] + SEEN[2:], SEEN + [("FLOOR PLAN", (300, 700, 390, 714))], SEEN[:3]):          # none, two, or no rooms
        page = _sheet()
        assert not floor_plan_by_its_drawn_title(page, _lines(page), IS_ROOM, _keep, read=lambda p, s=seen: s)
        assert len(page.get_drawings()) == 360
