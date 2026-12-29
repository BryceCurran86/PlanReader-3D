"""CL07/CL16: a wall drawn at an angle gives the same openings and sizes as the same wall drawn square."""
import math

import pytest

from pb_residential_angled_walls import wall_directions
from pb_residential_wall_gap_openings import detect_drawn_plan_openings

MM = 35.0


def house(deg):
    """A 240 mm wall 10 m long with a glazed window and a bare doorway, turned by ``deg``."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))

    def at(x, y):
        return 300 + x * c - y * s, 300 + x * s + y * c

    t = 240 / MM
    rows = [((a, y), (b, y), 0.71) for y in (0, t) for a, b in ((0, 80), (120, 200), (230, 300))]
    rows += [((x, 0), (x, t), 0.71) for x in (0, 80, 120, 200, 230, 300)]
    rows += [((80, y), (120, y), 0.2) for y in (2.0, 3.4, 4.8)]
    return [{"type": "s", "color": (0, 0, 0), "width": w, "items": [("l", at(*a), at(*b))]} for a, b, w in rows]


def seen(deg):
    r = detect_drawn_plan_openings(house(deg), mm_per_pt=MM)
    return [(o["opening_category"], o["gap_width_mm"], o["wall_thickness_mm"]) for o in r["openings"] if o["gap_kind"] == "glazed"], r


@pytest.mark.parametrize("deg", [12.0, 30.0, 45.0, 71.5, 135.0])
def test_turned_wall_gives_the_same_window(deg):
    square, _ = seen(0.0)
    turned, r = seen(deg)
    assert len(square) == 1
    assert turned[0][0] == square[0][0] == "window" and len(turned) == 1
    assert turned[0][1] == pytest.approx(square[0][1], abs=2.0) and turned[0][2] == pytest.approx(square[0][2], abs=2.0)
    o = r["openings"][0]
    p, q = o["corners_pdf_pts"][0], o["corners_pdf_pts"][1]
    long_side = max(math.dist(p, q), math.dist(q, o["corners_pdf_pts"][2]))
    assert long_side * MM == pytest.approx(1400.0, abs=2.0) and o["axis"] == "angled"


def test_square_walls_and_single_slanting_lines_start_nothing():
    assert wall_directions(house(0.0), mm_per_pt=MM, weight=0.7) == []
    assert wall_directions([house(30.0)[0]], mm_per_pt=MM, weight=0.7) == []       # a roof or section line has no second face


def test_a_doors_hinge_and_swing_are_given_where_they_are_on_the_page():
    from pb_residential_angled_walls import angled_wall_openings

    def read(drawings, **_):          # a door found in the turned page: its box, and the leaf it shuts and opens on
        return {"openings": [{"axis": "horizontal", "opening_category": "door", "bounds_pdf_pts": [500.0, 20.0, 524.0, 27.0], "hinge_pdf_pts": [[500.0, 20.0]],
                              "closed_line_pdf_pts": [[500.0, 20.0], [524.0, 20.0]], "open_leaf_end_pdf_pts": [[500.0, -4.0]]}]}

    door = angled_wall_openings(house(30.0), read=read, mm_per_pt=MM, weight=0.7, words=[], tag_words=[])[0]
    corners = [tuple(c) for c in door["corners_pdf_pts"]]
    assert min(math.dist(door["hinge_pdf_pts"][0], c) for c in corners) < 0.01 and min(math.dist(door["closed_line_pdf_pts"][1], c) for c in corners) < 0.01
    assert math.dist(door["hinge_pdf_pts"][0], door["open_leaf_end_pdf_pts"][0]) == pytest.approx(24.0, abs=0.01)
