"""Which drawn swings are no doorway."""
import math
from types import SimpleNamespace

from pb_residential_swings_not_doors import told_apart

MM = 10.0


def line(*p, dashes="[] 0"):
    return {"color": (0, 0, 0), "fill": None, "dashes": dashes, "items": [("l", (p[0], p[1]), (p[2], p[3]))]}


def swing(x, y, r, shut=(1, 0), open_=(0, 1)):
    return SimpleNamespace(centre=(x, y), radius_pt=r, start=(x + r * shut[0], y + r * shut[1]), end=(x + r * open_[0], y + r * open_[1]))


def test_robe_doors_along_their_own_front_are_cupboard_doors():
    robe = [line(0, 0, 180, 0), line(0, -60, 180, -60), line(0, 0, 0, -60), line(90, 0, 90, -60), line(180, 0, 180, -60)]
    doors = [swing(0, 0, 45), swing(90, 0, 45, (-1, 0)), swing(90, 0, 45), swing(180, 0, 45, (-1, 0))]
    leaves = [line(x, 0, x, 45, dashes="[3 3] 0") for x in (0, 90, 180)]
    assert set(told_apart(doors, robe + leaves, MM).values()) == {"cupboard_door"} and len(told_apart(doors, robe + leaves, MM)) == 4


def test_a_door_in_a_wall_and_one_with_its_sill_drawn_are_left_alone():
    wall = [line(-100, 0, 0, 0), line(-100, -9, 0, -9), line(0, 0, 0, -9), line(82, 0, 200, 0), line(82, -9, 200, -9), line(82, 0, 82, -9)]
    leaf = [line(0, 0, 0, 82)]
    door = [swing(0, 0, 82)]
    assert told_apart(door, wall + leaf, MM) == {}
    sill = [line(0, 0, 82, 0), line(0, -9, 82, -9), line(0, -60, 82, -60), line(0, 0, 0, -60)]
    assert told_apart(door, wall + leaf + sill, MM) == {}


def test_a_curve_with_no_leaf_is_no_door():
    curve = [line(80 * math.cos(a / 10), 80 * math.sin(a / 10), 80 * math.cos((a + 1) / 10), 80 * math.sin((a + 1) / 10)) for a in range(15)]
    assert told_apart([swing(0, 0, 80)], curve, MM) == {0: "no_leaf_drawn"}
