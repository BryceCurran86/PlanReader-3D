"""A door drawn standing part open is still a door, hung where its leaf meets the wall."""
import math

import fitz
import pytest

from pb_residential_swing_door_arcs import detect_swing_doors, find_swing_arcs

MM = 35.277778
PT = 1.0 / MM
R = 920 * PT


def part_open(degrees=30.0, leaf=True, leaf_length=1.0, hinge=(200.0, 100.0)):
    """Hinge at the right, shut to the left, the leaf standing ``degrees`` open above the wall."""
    p, (x, y), a = fitz.Point, hinge, math.radians(degrees)
    k = 4 / 3 * math.tan(a / 4)
    end = (x - R * math.cos(a), y - R * math.sin(a))
    curve = ("c", p(x - R, y), p(x - R, y - k * R), p(end[0] - k * R * math.sin(a), end[1] + k * R * math.cos(a)), p(*end))
    ink = [{"type": "s", "color": (0, 0, 0), "width": 0.1, "items": [curve]}]
    if leaf:
        tip = (x - leaf_length * R * math.cos(a), y - leaf_length * R * math.sin(a))
        ink.append({"type": "s", "color": (0, 0, 0), "width": 0.1, "items": [("l", p(x, y), p(*tip))]})
    return ink


@pytest.mark.parametrize("degrees", [30.0, 45.0, 60.0])
def test_it_is_read_as_the_quarter_turn_it_is_part_of(degrees):
    (arc,) = find_swing_arcs(part_open(degrees), MM)
    assert arc.centre == pytest.approx((200.0, 100.0), abs=0.2) and arc.radius_pt * MM == pytest.approx(920, abs=8)
    assert arc.start == pytest.approx((200.0 - R, 100.0), abs=0.2) and arc.end == pytest.approx((200.0, 100.0 - R), abs=0.5)
    assert set(arc.paths) == {0, 1}


def test_it_hangs_in_its_doorway():
    gap = {"axis": "horizontal", "bounds_pdf_pts": [200.0 - R, 100.0, 200.0, 103.0], "gap_width_mm": 920.0, "gap_kind": "open", "wall_thickness_mm": 106.0,
           "glazing_line_count": 0, "inner_line_intervals_pdf_pts": []}
    (door,) = detect_swing_doors(part_open(), mm_per_pt=MM, wall_gaps=[gap])["openings"]
    assert door["kind"] == "swing" and door["measured_leaf_width_mm"] == pytest.approx(920, abs=8)


def test_a_rounded_corner_or_a_marked_angle_is_no_door():
    assert find_swing_arcs(part_open(leaf=False), MM) == []
    assert find_swing_arcs(part_open(leaf_length=1.6), MM) == []


def test_it_draws_no_line_for_the_room_tracer():
    """A line along where it would stand fully open, or a doorway shut early, hid the end of wall the opening beside it is closed from."""
    from pb_residential_ingestion_suite import _swing_doorway_chords

    (arc,) = find_swing_arcs(part_open(), MM)
    assert arc.part_open and _swing_doorway_chords(part_open(), MM) == []


def test_a_small_one_in_no_wall_is_a_cupboard_or_a_shower_and_a_room_sized_one_is_still_reported():
    from dataclasses import replace

    from pb_residential_swings_not_doors import told_apart

    (arc,) = find_swing_arcs(part_open(), MM)
    drawn = part_open()
    assert told_apart([arc], drawn, MM) == {}                                        # 920 wide: a door the plan draws and nothing placed
    small = MM * 700.0 / 920.0                                                       # the same drawing at the scale that makes it 700
    assert told_apart([arc], drawn, small) == {0: "small_part_open_leaf"}
    assert told_apart([replace(arc, part_open=False)], drawn, small) != {0: "small_part_open_leaf"}
