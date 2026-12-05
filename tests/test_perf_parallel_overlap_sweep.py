"""Exact worker overlap telemetry parity, independent of project data."""
import random
import math
import pytest

from pb_stage_checkpoint_and_parallel_runtime import _intervals_overlap


def reference(rows):
    return any(a != b and s < v and u < t
               for i, (a, s, t) in enumerate(rows)
               for b, u, v in rows[i + 1:])


@pytest.mark.parametrize("seed", range(20))
def test_random_interval_parity(seed):
    rng = random.Random(seed)
    for size in (0, 1, 2, 20, 100):
        rows = [(rng.randrange(4), start, start + rng.randrange(1, 9))
                for start in (rng.randrange(100) for _ in range(size))]
        assert _intervals_overlap(rows) == reference(rows)


@pytest.mark.parametrize("rows", [
    [(1, 0, 10), (1, 1, 9), (2, 10, 11)],
    [(1, 0, 10), (1, 1, 3), (2, 5, 6)],
    [(1, 0, 10), (2, 5, 5)],
    [(1, 0, 10), (2, 7, 4)],
    [(1, math.nan, 10), (2, 0, 9)],
    [(1, 0, math.inf), (2, 1, 2)],
])
def test_boundary_and_legacy_malformed_parity(rows):
    assert _intervals_overlap(rows) == reference(rows)


def test_large_serial_and_same_worker_runs():
    assert not _intervals_overlap([(i % 2, i, i + 1) for i in range(20000)])
    assert not _intervals_overlap([(1, i, i + 100) for i in range(20000)])
    assert _intervals_overlap([(1, i, i + 100) for i in range(20000)] + [(2, 20000, 20001)])
