"""A sheet plotted in one hairline weight: walls told by their two faces."""
import fitz

from pb_residential_one_weight_walls import drawn_in_one_weight, walls_in_a_wall_pen

MM = 25.4 / 72.0 * 100.0


def _line(x0, y0, x1, y1, width=0.0):
    return {"color": (0.0, 0.0, 0.0), "fill": None, "width": width, "dashes": "[] 0", "items": [("l", fitz.Point(x0, y0), fitz.Point(x1, y1))]}


def _room(x, y, w, h, t=90 / MM):
    return [_line(*s) for s in ((x, y, x + w, y), (x, y + h, x + w, y + h), (x, y, x, y + h), (x + w, y, x + w, y + h),
                                (x + t, y + t, x + w - t, y + t), (x + t, y + h - t, x + w - t, y + h - t),
                                (x + t, y + t, x + t, y + h - t), (x + w - t, y + t, x + w - t, y + h - t))]


def _sheet(width=0.0):
    rooms = [d for k in range(5) for d in _room(100 * k, 0, 80, 90)]
    stairs = [_line(600, 10 + 7 * k, 630, 10 + 7 * k) for k in range(12)]
    letters = [_line(700 + (k % 40), 300 + k // 40, 700.4 + (k % 40), 300.4 + k // 40) for k in range(400)]
    return [dict(d, width=width) for d in rooms + stairs + letters], stairs


def test_the_two_faces_of_a_wall_are_drawn_in_the_wall_pen_and_stairs_are_not():
    drawings, stairs = _sheet()
    assert drawn_in_one_weight(drawings)
    seen = walls_in_a_wall_pen(drawings, mm_per_pt=MM)
    heavy = [d for d in seen if d["width"] == 0.7]
    assert seen[:len(drawings)] == drawings and len(heavy) >= 40
    assert not any(d["items"][0][1].x >= 600 for d in heavy)


def test_a_sheet_with_its_own_pens_is_left_alone():
    assert walls_in_a_wall_pen(_sheet(0.35)[0], mm_per_pt=MM) is None
    drawings, _ = _sheet()
    mixed = [dict(d, width=0.5) if k < 60 else d for k, d in enumerate(drawings)]
    assert walls_in_a_wall_pen(mixed, mm_per_pt=MM) is None
    assert walls_in_a_wall_pen(drawings[:200], mm_per_pt=MM) is None


def test_a_sheet_that_gave_no_walls_is_looked_at_again_whatever_its_pen():
    drawings = _sheet(0.35)[0]
    assert walls_in_a_wall_pen(drawings, mm_per_pt=MM) is None
    assert walls_in_a_wall_pen(drawings, mm_per_pt=MM, no_walls_found=True)
    assert walls_in_a_wall_pen([], mm_per_pt=MM, no_walls_found=True) is None
