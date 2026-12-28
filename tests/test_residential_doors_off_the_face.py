"""A door symbol drawn a little off the wall's face, with its hinge in from the jamb, still closes the gap it stands before."""
import math

import pytest

from pb_residential_swing_door_arcs import detect_swing_doors

MM = 35.277778
PT = 1.0 / MM
R = 836 * PT


def _arc(cx, cy, down=True):
    """A quarter circle from the latch, level with the hinge at (cx, cy), to the open leaf."""
    s, k = (1 if down else -1), 0.5522847
    P = lambda x, y: __import__("fitz").Point(x, y)
    return {"type": "s", "color": (0, 0, 0), "width": 0.7, "items": [("c", P(cx - R, cy), P(cx - R, cy + s * k * R), P(cx - k * R, cy + s * R), P(cx, cy + s * R))]}


def _gap(width=970, x=100.0):
    return {"axis": "horizontal", "bounds_pdf_pts": [x, 200.0, x + width * PT, 200.0 + 90 * PT], "gap_width_mm": float(width), "gap_kind": "open", "wall_thickness_mm": 90.0,
            "glazing_line_count": 0, "inner_line_intervals_pdf_pts": []}


def _doors(gap, off_mm, down=True, hinge_in=130):
    x0, _y0, x1, y1 = gap["bounds_pdf_pts"]
    return detect_swing_doors([_arc(x1 - hinge_in * PT, y1 + off_mm * PT, down)], mm_per_pt=MM, wall_gaps=[gap])["openings"]


def test_a_door_80_mm_off_the_face_closes_the_gap_before_it():
    (door,) = _doors(_gap(), 80)
    assert door["measured_opening_width_mm"] == pytest.approx(970, abs=1) and door["measured_leaf_width_mm"] == pytest.approx(836, abs=8)


@pytest.mark.parametrize("gap,off", [(_gap(970), 200), (_gap(1500), 80), (_gap(780), 80)])
def test_one_further_off_or_a_gap_of_another_width_is_not_its_doorway(gap, off):
    assert _doors(gap, off) == []


def test_a_door_swinging_back_through_the_wall_it_stands_off_is_not_read():
    assert math.isfinite(R) and _doors(_gap(), 80, down=False) == []


def test_a_shower_screen_swinging_beside_a_window_does_not_make_it_a_door():
    assert _doors({**_gap(), "gap_kind": "glazed", "glazing_line_count": 2}, 80) == []
