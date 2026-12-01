"""Regression parity for bounded cross-sheet registration voting."""
from collections import Counter
import random

from pb_source_cross_view_floor_correspondence_shadow import LineIndex, _shift_votes


def _reference(src, dst, topn, limit):
    votes = {o: Counter() for o in "HV"}
    for o in "HV":
        for k, intervals in src[o].items():
            for k2 in dst.keys[o]:
                delta = k2 - k
                if abs(delta) > limit:
                    continue
                votes[o][round(delta / 0.04) * 0.04] += min(
                    sum(hi - lo for lo, hi in intervals),
                    sum(hi - lo for lo, hi in dst.lines[o][k2]),
                )
    return tuple(
        [x for x, _ in sorted(votes[o].items(), key=lambda kv: (-kv[1], kv[0]))[:topn]]
        for o in "VH"
    )


def test_vote_window_matches_exhaustive_search():
    rng = random.Random(347)
    for offset in (0.0, 1e6, -1e6):
        src = {
            o: {offset + rng.uniform(-9000, 9000): [(0, rng.uniform(1, 50))]
                for _ in range(35)}
            for o in "HV"
        }
        dst = LineIndex({
            o: {offset + rng.uniform(-9000, 9000): [(0, rng.uniform(1, 50))]
                for _ in range(60)}
            for o in "HV"
        })
        for limit in (0.0, 0.04, 3000.0, 20000.0):
            assert _shift_votes(src, dst, 30, limit) == _reference(src, dst, 30, limit)


def test_vote_window_keeps_exact_subtraction_boundaries_and_ties():
    for center in (0.1, -0.1, 1e6, -1e6):
        src = {o: {center: [(0, 5)]} for o in "HV"}
        dst = LineIndex({
            o: {center + delta: [(0, 5)] for delta in (-1.000000001, -1, 0, 1, 1.000000001)}
            for o in "HV"
        })
        for limit in (0.0, 1.0, -1.0, float("inf")):
            assert _shift_votes(src, dst, 30, limit) == _reference(src, dst, 30, limit)
