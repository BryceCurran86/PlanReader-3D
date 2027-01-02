"""Windows and doors in the outside wall, by the pen that drew it (made-up house, no plan data)."""
import fitz
import pytest

from pb_imperial_sheets import plans_from
from pb_overseas_outer_openings import openings_in_the_outer_wall

RING = [[0, 0], [800, 0], [800, 400], [0, 400], [0, 0]]
ENVELOPE = {"status": "CANDIDATE", "outer_ring_pdf_pts": RING}


def _pen(x0, y0, x1, y1):
    return {"type": "s", "items": [("l", fitz.Point(x0, y0), fitz.Point(x1, y1))], "color": (0.1, 0.1, 0.1), "fill": None, "width": 0.54, "seqno": 9}


def _house(line_across=False):
    """A 180 mm wall with three openings in its top side: windows at 100 and 300, and a bare gap at 500, each 60 wide."""
    lines = [_pen(800, 0, 800, 400), _pen(800, 400, 0, 400), _pen(0, 400, 0, 0), _pen(782, 18, 782, 382), _pen(782, 382, 18, 382), _pen(18, 382, 18, 18)]
    for a, b in ((0, 100), (160, 300), (360, 500), (560, 800)):
        lines += [_pen(a, 0, b, 0), _pen(max(a, 18), 18, min(b, 782), 18)]
    for x in (100, 104, 156, 160, 300, 304, 356, 360, 500, 560):
        lines.append(_pen(x, 0, x, 18))
    lines += [_pen(104, 10, 156, 10), _pen(304, 10, 356, 10)]
    return lines + ([_pen(250, 0, 420, 0)] if line_across else [])


def _told_by_faces():
    return [{"type": "s", "items": [("l", fitz.Point(200, 100 + k), fitz.Point(400, 100 + k))], "color": (0.0, 0.0, 0.0), "fill": None, "width": 0.7, "layer": "", "seqno": 0}
            for k in range(0, 200, 4)]


def _read(drawings, country="CA", openings=()):
    with plans_from(country):
        return [(o["kind"], o["measured_opening_width_mm"]) for o in openings_in_the_outer_wall(openings, drawings, ENVELOPE, mm_per_pt=10.0)]


@pytest.mark.parametrize("line_across", [False, True])
def test_glass_in_the_gap_is_a_window_and_a_bare_gap_stays_a_gap(line_across):
    got = _read(_house(line_across) + _told_by_faces())
    assert sorted(got) == [("wall_gap_glazed", 600.0), ("wall_gap_glazed", 600.0), ("wall_gap_open", 600.0)]


def test_an_opening_already_read_is_not_read_again():
    got = _read(_house() + _told_by_faces(), openings=[{"kind": "window", "measured_opening_width_mm": 1.0, "bounds_pdf_pts": [100, 0, 160, 18]}])
    assert len(got) == 3


def test_australian_plans_and_sheets_read_by_their_own_walls_are_untouched():
    assert _read(_house() + _told_by_faces(), country="AU") == []
    assert _read(_house()) == []


def test_two_printed_garage_doors_are_not_counted_again():
    from pb_overseas_outer_openings import garage_doors_once

    def door(basis, axis, *bounds):
        return {"opening_category": "garage_door", "axis": axis, "evidence_basis": basis, "bounds_pdf_pts": list(bounds)}

    printed = "printed_garage_door_beside_facing_wall_ends"
    two = [door(printed, "vertical", 10, 0, 16, 230), door(printed, "vertical", 10, 260, 16, 490)]
    more = [door("dashed_open_door_from_both_ends_of_the_doorway", "vertical", 3, 0, 10, 490), door("raised_door_drawn_in_the_garage", "horizontal", 20, 500, 550, 510)]
    elsewhere = door("dashed_open_door_from_both_ends_of_the_doorway", "vertical", 900, 0, 910, 240)
    with plans_from("CA"):
        assert garage_doors_once([*two, *more, elsewhere], mm_per_pt=10.0) == [*two, elsewhere]
        assert garage_doors_once(more, mm_per_pt=10.0) == more
    with plans_from("AU"):
        assert garage_doors_once([*two, *more], mm_per_pt=10.0) == [*two, *more]
