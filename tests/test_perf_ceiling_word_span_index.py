"""Exact span-index parity, independent of drawing or material vocabulary."""
from itertools import accumulate
import random

import pytest

from pb_source_ceiling_finish_evidence import _matching_word_indexes


def _spans(words):
    starts = (0, *accumulate(len(word) + 1 for word in words[:-1]))
    return tuple((start, start + len(word)) for start, word in zip(starts, words))


@pytest.mark.parametrize("words", [
    ("GRID", "2400", "PLASTERBOARD", "3000"),
    ("raked", "acoustic", "ceiling", "lining", "on", "angled", "wing"),
    ("FPB", "FPB", "GRID", "GRID"),
    ("a", "é", "天井", "longer-word"),
])
def test_every_valid_character_interval_matches_exhaustive_selection(words):
    spans = _spans(words)
    starts, ends = zip(*spans)
    for left in range(ends[-1] + 2):
        for right in range(left, ends[-1] + 2):
            expected = tuple(i for i, (a, b) in enumerate(spans)
                             if b > left and a < right)
            assert tuple(_matching_word_indexes(starts, ends, left, right)) == expected


def test_large_native_line_exact_order_and_duplicates():
    rng = random.Random(407)
    spans = _spans(tuple("x" * rng.randint(1, 24) for _ in range(10000)))
    starts, ends = zip(*spans)
    for _ in range(250):
        left = rng.randrange(ends[-1] + 1)
        right = min(ends[-1] + 1, left + rng.randrange(1, 400))
        expected = tuple(i for i, (a, b) in enumerate(spans)
                         if b > left and a < right)
        assert tuple(_matching_word_indexes(starts, ends, left, right)) == expected


def test_empty_line_and_nonoverlapping_gap():
    assert not _matching_word_indexes((), (), 0, 1)
    assert not _matching_word_indexes((0, 5), (4, 9), 4, 5)
