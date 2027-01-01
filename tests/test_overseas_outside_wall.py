"""The outside wall on British and American plans: the first wall met coming in from outside."""
import pytest

from pb_imperial_sheets import plans_from
from pb_overseas_outside_wall import outside_wall_overseas

MM = 25.4 / 72 * 50                      # 1:50
HELD = {"schema_version": "v", "review_only": True, "status": "ABSTAINED", "reason": "indoor_rooms_outside_traced_envelope"}


def _pt(*mm):
    return tuple(v / MM for v in mm)


def _line(x0, y0, x1, y1, width=1.44, colour=(0, 0, 0)):
    a, b = _pt(1000 + x0, 1000 + y0), _pt(1000 + x1, 1000 + y1)
    return {"type": "s", "width": width, "color": colour, "fill": None, "items": [("l", a, b)], "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))}


def _filled(x0, y0, x1, y1, grey=0.5):
    box = (*_pt(1000 + x0, 1000 + y0), *_pt(1000 + x1, 1000 + y1))
    return {"type": "f", "width": None, "color": None, "fill": (grey,) * 3, "items": [("re", box, 1)], "rect": box}


def _box(x0, y0, x1, y1, **kw):
    return [_line(x0, y0, x1, y0, **kw), _line(x1, y0, x1, y1, **kw), _line(x1, y1, x0, y1, **kw), _line(x0, y1, x0, y0, **kw)]


def _room(name, x0, y0, x1, y1):
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return {"display_name": name, "role": "named_region", "polygon_pdf_pts": [_pt(1000 + x, 1000 + y) for x, y in corners]}


def _name(text, x, y):
    return (text, *_pt(1000 + x, 1000 + y))


def _terrace(shared_face_open=300):
    """8 x 7 m outside, 300 mm walls. The shared wall on the left has its outer face drawn short at both ends."""
    o = shared_face_open
    return [_line(0, 0, 8000, 0), _line(8000, 0, 8000, 7000), _line(8000, 7000, 0, 7000), _line(0, o, 0, 7000 - o), *_box(300, 300, 7700, 6700),
            _line(4000, 300, 4000, 6700), _line(4100, 300, 4100, 6700)]


ROOMS = [_room("LOUNGE", 300, 300, 4000, 6700), _room("KITCHEN", 4100, 300, 7700, 6700)]


def _read(drawings, regions=ROOMS, *, envelope=HELD, openings=(), names=(), country="GB"):
    with plans_from(country):
        return outside_wall_overseas(dict(envelope), drawings, list(openings), regions, list(names), mm_per_pt=MM)


def _size(found):
    return found["bbox_m"], found["footprint_area_m2"]


def test_a_shared_wall_open_at_its_ends_is_taken_to_its_outer_face():
    found = _read(_terrace())
    assert found["status"] == "CANDIDATE" and found["reason"] is None
    assert found["outline_stroke_pt"] == 1.44 and found["wall_stroke_pt"] == 0.7          # lighter walls inside still part the rooms
    assert _size(found) == (pytest.approx([8.0, 7.0], abs=0.02), pytest.approx(56.0, abs=0.2))


def test_an_australian_or_unknown_plan_is_never_touched():
    for country in ("AU", None):
        assert _read(_terrace(), country=country) == HELD


def test_an_outline_already_right_stays():
    right = _read(_terrace())
    right["basis"] = "another"
    dimension_box = _box(0, 7000, 8000, 7900, width=0.72)
    assert _read([*_terrace(), *dimension_box], envelope=right) == right


def test_an_outline_that_cut_a_corner_of_the_house_out_gives_way():
    right = _read(_terrace())
    corner = [_pt(1000 + x, 1000 + y) for x, y in ((0, 0), (8000, 0), (8000, 4000), (4100, 4000), (4100, 7000), (0, 7000))]
    wrong = dict(right, outer_ring_pdf_pts=corner, footprint_area_m2=44.3)
    assert _read([*_terrace(), _line(4100, 4000, 7700, 4000)], [ROOMS[0]], envelope=wrong)["footprint_area_m2"] == pytest.approx(56.0, abs=0.2)


def test_a_canopy_on_thin_lines_is_not_the_house():
    found = _read([*_terrace(), *_box(5000, 7000, 7000, 8000, width=0.72), *(_line(300, 300 + 100 * n, 4000, 300 + 100 * n, width=0.72) for n in range(12))])
    assert _size(found) == (pytest.approx([8.0, 7.0], abs=0.02), pytest.approx(56.0, abs=0.2))


def test_an_open_porch_is_left_out_and_folding_doors_are_closed():
    walls = [_line(0, 0, 8000, 0), _line(8000, 0, 8000, 7000), _line(8000, 7000, 5500, 7000), _line(1500, 7000, 0, 7000), _line(0, 7000, 0, 0),
             *_box(5500, 7000, 8000, 8500), *_box(300, 300, 7700, 4000)]
    found = _read(walls, [_room("KITCHEN", 300, 300, 7700, 6800), _room("PORCH", 5600, 7100, 7900, 8400)])
    assert _size(found) == (pytest.approx([8.0, 7.0], abs=0.05), pytest.approx(56.0, abs=0.4))


def test_walls_filled_grey_and_the_arrows_from_notes():
    walls = [_filled(0, 0, 8000, 140), _filled(7860, 0, 8000, 7000), _filled(0, 6860, 8000, 7000), _filled(0, 0, 140, 7000)]
    arrows = [_line(0, 3000, -900, 3600, width=0.84), _line(0, 3800, -900, 3600, width=0.84)]
    inside = [_line(140, 140 + 300 * n, 7860, 140 + 300 * n, width=0.84) for n in range(10)]
    found = _read([*walls, *arrows, *inside], [_room("LIVING", 140, 140, 7860, 6860)], country="US")
    assert _size(found) == (pytest.approx([8.0, 7.0], abs=0.02), pytest.approx(56.0, abs=0.2))


def test_a_room_only_named_on_the_plan_is_taken_in():
    # the utility's own outer wall stops for a door wider than a small break
    walls = [*_terrace(0), _line(8000, 2000, 10000, 2000), _line(10000, 2000, 10000, 3800), _line(10000, 4200, 10000, 5000), _line(10000, 5000, 8000, 5000)]
    found = _read(walls, names=[_name("UTILITY", 9000, 3500)])
    assert found["footprint_area_m2"] == pytest.approx(62.0, abs=0.3)


def test_a_house_whose_walls_do_not_close_is_left_to_review():
    assert _read([_line(0, 0, 8000, 0), _line(8000, 0, 8000, 7000), *(_line(300, 300 + 400 * n, 7700, 300 + 400 * n) for n in range(6))]) == HELD
