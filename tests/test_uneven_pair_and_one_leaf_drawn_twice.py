"""A wide door leaf beside a narrow one is one pair, and a leaf drawn with its thickness is one door."""
import fitz
import pytest

from pb_residential_swing_door_arcs import detect_swing_doors

MM = 35.277778
PT = 1.0 / MM
K = 0.5522847


def arc(hinge_x, leaf_mm, way, y=200.0, off=0.0):
    """Quarter circle from the closed end (``way`` = +1 shuts to the right) to the leaf standing open below the wall."""
    r, x, y = leaf_mm * PT, hinge_x + off * PT, y
    p = fitz.Point
    return {"type": "s", "color": (0, 0, 0), "width": 0.7, "items": [("c", p(x + way * r, y), p(x + way * r, y + K * r), p(x + way * K * r, y + r), p(x, y + r))]}


def gap(width, x=100.0):
    return {"axis": "horizontal", "bounds_pdf_pts": [x, 200.0 - 110 * PT, x + width * PT, 200.0], "gap_width_mm": float(width), "gap_kind": "open",
            "wall_thickness_mm": 110.0, "glazing_line_count": 0, "inner_line_intervals_pdf_pts": []}


def read(arcs, g):
    return detect_swing_doors(arcs, mm_per_pt=MM, wall_gaps=[g])


@pytest.mark.parametrize("left,right", [(920, 920), (920, 520), (520, 920), (1200, 500)])
def test_two_leaves_that_meet_are_one_pair(left, right):
    g = gap(left + right)
    got = read([arc(100.0, left, 1), arc(100.0 + (left + right) * PT, right, -1)], g)
    (door,) = got["openings"]
    assert door["kind"] == "double_swing" and len(door["hinge_pdf_pts"]) == 2
    assert door["measured_opening_width_mm"] == pytest.approx(left + right, abs=2) and got["abstained_arcs"] == []


def test_two_leaves_that_do_not_meet_are_no_pair():
    got = read([arc(100.0, 920, 1), arc(100.0 + 1900 * PT, 520, -1)], gap(1900))
    assert got["openings"] == [] and len(got["abstained_arcs"]) == 2


def test_both_edges_of_one_leaf_are_one_door():
    got = read([arc(100.0, 870, 1), arc(100.0, 830, 1, off=40)], gap(870))
    (door,) = got["openings"]
    assert door["measured_opening_width_mm"] == pytest.approx(870, abs=1) and got["abstained_arcs"] == []


def test_two_doors_hung_from_either_side_of_one_gap_still_settle_nothing():
    got = read([arc(100.0, 870, 1), arc(100.0 + 870 * PT, 870, -1)], gap(870))
    assert got["openings"] == [] and len(got["abstained_arcs"]) == 2
