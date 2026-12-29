"""The two faces of a wall that turns a corner in a curve look like two door swings, and are neither."""
import pytest

from pb_residential_swing_door_arcs import SwingArc, _without_curved_walls


def _arc(radius_mm, centre=(100.0, 100.0), flip=False, mm=35.28):
    r = radius_mm / mm
    a, b = (centre[0] + r, centre[1]), (centre[0], centre[1] - r)
    return SwingArc(centre=centre, radius_pt=r, start=b if flip else a, end=a if flip else b, sweep_deg=90.0, path_index=int(radius_mm))


@pytest.mark.parametrize("flip", [False, True])
def test_the_two_faces_of_a_curved_wall_are_no_doors(flip):
    door = _arc(820, centre=(300.0, 300.0))
    assert _without_curved_walls([_arc(860), door, _arc(769, flip=flip)], 35.28) == [door]


def test_two_leaves_off_one_hinge_line_and_a_leaf_drawn_twice_stay():
    twice = [_arc(820), _arc(820)]
    thick = [_arc(820), _arc(785)]                              # the leaf's own two edges
    apart = [_arc(860), _arc(769, centre=(100.0, 160.0))]       # another doorway along the wall
    for arcs in (twice, thick, apart):
        assert _without_curved_walls(arcs, 35.28) == arcs


def test_curves_turning_different_corners_stay():
    a = _arc(860)
    b = SwingArc(centre=(100.0, 100.0), radius_pt=769 / 35.28, start=(100.0 - 769 / 35.28, 100.0), end=(100.0, 100.0 + 769 / 35.28), sweep_deg=90.0, path_index=2)
    assert _without_curved_walls([a, b], 35.28) == [a, b]
