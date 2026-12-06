"""Parity for source-neutral spatial ceiling proximity fast path."""
import math
import random

import pytest

from pb_source_spatial_ceiling_label_association_shadow import _nearest_two


def _reference(center, rows):
    return sorted(
        [(math.hypot(center[0] - rc[0], center[1] - rc[1]), room)
         for room, rc in rows],
        key=lambda pair: pair[0],
    )[:2]


@pytest.mark.parametrize("count", [0, 1, 2, 100, 10000])
def test_nearest_two_matches_stable_exhaustive_sort(count):
    rng = random.Random(49)
    rows = tuple((i, (rng.randrange(-20, 21), rng.randrange(-20, 21)))
                 for i in range(count))
    for center in [(0, 0), (3, 7), (50, -2)]:
        assert _nearest_two(center, rows) == _reference(center, rows)


def test_equal_distance_preserves_input_order():
    rows = (("b", (1, 0)), ("a", (-1, 0)), ("c", (0, 1)))
    assert _nearest_two((0, 0), rows) == [(1.0, "b"), (1.0, "a")]


def test_nonfinite_distances_keep_legacy_sort_order():
    rows = (("a", (4, 0)), ("bad", (math.nan, 0)),
            ("b", (1, 0)), ("inf", (math.inf, 0)))
    actual = _nearest_two((0, 0), rows)
    expected = _reference((0, 0), rows)
    assert [room for _, room in actual] == [room for _, room in expected]
    for (a, _), (b, _) in zip(actual, expected):
        assert a == b or (math.isnan(a) and math.isnan(b))
