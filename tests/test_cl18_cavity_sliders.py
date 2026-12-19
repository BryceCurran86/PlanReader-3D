"""CL18: a cavity slider is a wall gap with a leaf of its own width sliding into the wall at one end."""
from test_cl16_tagged_windows_in_drawn_walls import MM, line

from pb_residential_wall_gap_openings import detect_drawn_plan_openings

W = 0.9


def leaf(x0, x1, y0=102.5, y1=106.5):
    return [line((x0, y0), (x1, y0), 0.2), line((x0, y1), (x1, y1), 0.2), line((x0, y0), (x0, y1), 0.2), line((x1, y0), (x1, y1), 0.2)]


def wall_with_gap(far_cap=True):
    """Capped wall to x=200, gap to 282, then the pocket side, whose end is open."""
    return [line((0, 100), (200, 100), W), line((0, 109), (200, 109), W), line((200, 100), (200, 109), W),
            line((282, 100), (700, 100), W), line((282, 109), (700, 109), W)]


def kinds(drawings):
    return [(o["opening_category"], o["bounds_pdf_pts"], o["gap_width_mm"]) for o in detect_drawn_plan_openings(drawings, mm_per_pt=MM)["openings"]]


SLIDER = [("cavity_slider", [200, 100, 282, 109], 820.0)]


def test_leaf_half_out_of_its_pocket():
    assert kinds(wall_with_gap() + leaf(240, 322)) == SLIDER


def test_leaf_almost_fully_open():
    assert kinds(wall_with_gap() + leaf(278, 360)) == SLIDER


def test_no_slider_without_the_leaf_or_with_one_that_does_not_fit():
    assert kinds(wall_with_gap()) == []
    assert kinds(wall_with_gap() + leaf(240, 300)) == []          # 600 mm leaf, 820 mm gap
    assert kinds(wall_with_gap() + leaf(282, 364)) == []          # stays in the wall: a pier or a niche
    assert kinds(wall_with_gap() + leaf(240, 322, 120, 124)) == []          # beside the wall, not in it


def test_slider_closing_against_a_crossing_wall_with_a_slotted_pocket_mouth():
    plan = [line((176, 0), (176, 300), W), line((200, 0), (200, 300), W),
            line((282, 100), (700, 100), W), line((282, 109), (700, 109), W),
            line((282, 100), (282, 102.4), W), line((282, 106.6), (282, 109), W)]
    assert kinds(plan + leaf(277, 359)) == SLIDER
    assert kinds(plan) == []
