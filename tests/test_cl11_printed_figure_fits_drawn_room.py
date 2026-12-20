"""CL11: of two printed sizes beside a room, the one that fits the drawn walls is taken."""
from shapely.geometry import box

from pb_residential_ingestion_suite import _drawn_clear_spans_mm, _figure_for_room

MM = 35.28
# a 4000 x 3230 room with 240 mm walls; the left wall has a window gap near the label
W, H, T = 4000 / MM, 3230 / MM, 240 / MM
WALLS = [box(-T, -T, W + T, 0), box(-T, H, W + T, H + T), box(W, 0, W + T, H),
         box(-T, 0, 0, H / 2 - 12), box(-T, H / 2 - 3, 0, H)]


def test_clear_spans_are_measured_between_walls():
    down = _drawn_clear_spans_mm(W / 2, H / 2, "v", WALLS, MM)
    assert len(down) == 13 and all(abs(v - 3230) < 1 for v in down)
    across = _drawn_clear_spans_mm(W / 2, H / 2, "h", WALLS, MM)
    assert 3 <= len(across) < 13 and all(abs(v - 4000) < 1 for v in across)   # the window lines have no left wall
    assert _drawn_clear_spans_mm(W / 2, H / 2, "h", WALLS[:3], MM) == []


def test_room_size_beats_the_size_over_walls_however_close_the_label():
    through_a_doorway = [6100.0] * 5 + [3217.0] * 4
    for nudge in (-0.5, 0.5):
        assert _figure_for_room([(3710.0, 100.0), (3230.0, 100.0 + nudge)], 100.0, through_a_doorway) == 3230.0


def test_position_decides_only_without_enough_agreeing_lines():
    values = [(3710.0, 100.0), (3230.0, 101.0)]
    assert _figure_for_room(values, 100.0, []) == 3710.0
    assert _figure_for_room(values, 100.0, [5200.0] * 9) == 3710.0
    assert _figure_for_room(values, 100.0, [3230.0] * 2) == 3710.0
