"""The outside wall stands at the outer face of the brick drawn round its frame."""
import fitz
import pytest

from pb_residential_brick_skin import wall_out_to_its_brick

MM = 35.277778
M = 1000.0 / MM
X0, Y0, X1, Y1 = 100.0, 100.0, 100.0 + 9 * M, 100.0 + 6 * M
RING = [[X0, Y0], [X1, Y0], [X1, Y1], [X0, Y1], [X0, Y0]]
WALL = {"status": "CANDIDATE", "outer_ring_pdf_pts": RING, "perimeter_m": 30.0, "footprint_area_m2": 54.0}
OFF, SKIN = 0.15 * M, 0.11 * M


def _page(top=True, right=True, hatch=True, gap=None):
    page = fitz.open().new_page(width=700, height=600)
    line = lambda a, b: page.draw_line(a, b, color=(0, 0, 0), width=0.5)
    if top:
        y = Y0 - OFF
        for a, b in ([(X0, X1 + (OFF if right else 0))] if not gap else [(X0, X0 + gap[0] * M), (X0 + gap[1] * M, X1 + (OFF if right else 0))]):
            line((a, y), (b, y))
            line((a, y + SKIN), (b, y + SKIN))
            x = a + 2
            while hatch and x + SKIN < b:
                line((x, y + SKIN), (x + SKIN, y))
                x += 8
    if right:
        x = X1 + OFF
        line((x, Y0 - OFF), (x, Y1))
        line((x - SKIN, Y0), (x - SKIN, Y1))
        y = Y0 + 2
        while hatch and y + SKIN < Y1:
            line((x - SKIN, y + SKIN), (x, y))
            y += 8
    return page.get_drawings()


def _size(axis, lo, hi):
    return {"axis": axis, "level_pt": 40.0, "from_pt": lo, "to_pt": hi, "mm_per_pt": MM}


def test_two_sides_move_out_and_meet_at_the_corner():
    out = wall_out_to_its_brick(WALL, _page(), mm_per_pt=MM)
    assert out["footprint_area_m2"] == pytest.approx(9.15 * 6.15, abs=0.03)
    assert out["perimeter_m"] == pytest.approx(30.6, abs=0.02) and out["carried_out_to_brick_mm"][0] == pytest.approx(150, abs=3)


def test_windows_break_the_brick_and_the_side_still_moves_whole():
    out = wall_out_to_its_brick(WALL, _page(right=False, gap=(3, 5)), mm_per_pt=MM)
    assert out["footprint_area_m2"] == pytest.approx(9 * 6.15, abs=0.03)


def test_lines_with_no_brick_drawn_between_them_move_nothing():
    assert wall_out_to_its_brick(WALL, _page(hatch=False), mm_per_pt=MM) == WALL
    assert wall_out_to_its_brick(WALL, _page(right=False, gap=(0.8, 8.2)), mm_per_pt=MM) == WALL            # two short piers


def test_a_side_the_printed_sizes_prove_stays():
    proved = [_size("h", X0, X1), _size("v", Y0, Y1)]
    assert wall_out_to_its_brick(WALL, _page(), proved, mm_per_pt=MM)["footprint_area_m2"] == 54.0
    to_the_brick = [_size("h", X0, X1 + OFF), _size("v", Y0 - OFF, Y1)]
    assert wall_out_to_its_brick(WALL, _page(), to_the_brick, mm_per_pt=MM)["on_dimension_marks"] == {"h": True, "v": True}


def test_a_wall_that_did_not_close_is_left_alone():
    open_wall = dict(WALL, status="ABSTAINED")
    assert wall_out_to_its_brick(open_wall, _page(), mm_per_pt=MM) == open_wall
