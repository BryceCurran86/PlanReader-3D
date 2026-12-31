"""Two floors placed over each other by a stair whose treads are numbered on both sheets."""
import numpy as np
import pytest
from shapely.geometry import box

from pb_residential_storey_footprints import place_by_numbered_treads

MM = 10.0                                   # millimetres to a point
LOWER, UPPER = box(0, 0, 900, 900), box(1000, 500, 2200, 1400)


def flight(x, y, first, last, side=10.0, wide=100.0, going=25.0):
    """Treads ``first`` to ``last`` going down the page from (x, y), numbered ``side`` in from the left."""
    n = range(first, last + 1)
    lines = [(x, y + going * (k - first), x + wide, y + going * (k - first)) for k in [*n, last + 1]]
    return {k: [(x + side, y + going * (k - first) + going / 2)] for k in n}, lines


def place(low, high, lower=LOWER, upper=UPPER):
    return place_by_numbered_treads(lower, upper, MM, low[0], high[0], np.array(low[1], dtype=float).reshape(-1, 4), np.array(high[1], dtype=float).reshape(-1, 4))


def test_the_same_numbers_put_one_floor_on_the_other():
    assert place(flight(100, 300, 1, 8), flight(1300, 900, 1, 14)) == pytest.approx((-1200, -600), abs=3)


def test_numbers_printed_at_the_other_side_of_the_flight_do_not_shift_the_floor():
    assert place(flight(100, 300, 1, 8), flight(1300, 900, 1, 14, side=90.0)) == pytest.approx((-1200, -600), abs=3)


def test_four_steps_outside_are_too_few():
    assert place(flight(100, 300, 1, 4), flight(1300, 900, 1, 4)) is None


def test_two_flights_numbered_alike_do_not_say_which():
    a, b = flight(100, 300, 1, 8), flight(600, 300, 1, 8)
    both = ({n: a[0][n] + b[0][n] for n in a[0]}, a[1] + b[1])
    assert place(both, flight(1300, 900, 1, 8)) is None


def test_numbers_without_treads_drawn_are_not_a_stair():
    assert place((flight(100, 300, 1, 8)[0], []), flight(1300, 900, 1, 14)) is None


def test_a_floor_left_hanging_beside_the_other_is_not_placed():
    assert place(flight(100, 300, 1, 8), flight(1300, 900, 1, 14), upper=box(1280, 880, 3000, 3000), lower=box(0, 0, 220, 520)) is None
