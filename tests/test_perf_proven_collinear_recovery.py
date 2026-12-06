"""Exact face-break parity for the recovered proof reuse path."""
import random
import math

import pytest
import pb_physical_opening_authority as opening


@pytest.mark.parametrize("tolerance", [None, 0.01, 0.15])
def test_proven_collinear_break_parity(tolerance):
    rng = random.Random(20261206)
    cases = [
        ((0., 0., 10., 0.), (20., 0., 30., 0.)),
        ((0., 0., 10., 0.), (10., 0., 30., 0.)),
        ((0., 0., 10., 0.), (5., 0., 30., 0.)),
        ((0., 0., 10., 0.), (20., 1., 30., 1.)),
    ]
    for _ in range(120):
        angle = rng.uniform(-math.pi, math.pi)
        u = (math.cos(angle), math.sin(angle))
        x, y = rng.uniform(-100, 100), rng.uniform(-100, 100)
        def point(t, offset=0.):
            return (x + t*u[0] - offset*u[1], y + t*u[1] + offset*u[0])
        offset = rng.choice((0., 0.005, 0.05, 1.))
        a = (*point(0), *point(10))
        b = (*point(20, offset), *point(30, offset))
        cases.extend(((a, b), (b, a)))
    records = (object(), object())
    checked = 0
    for a, b in cases:
        pairs = opening._candidate_collinear_record_pairs(
            records, line_geometries=(a, b), tolerance=tolerance
        )
        for i, j in pairs:
            lines = (a, b)
            kw = dict(first_line=lines[i], second_line=lines[j], tolerance=tolerance)
            expected = opening._face_break(records[i], records[j], **kw)
            actual = opening._face_break_from_proven_collinear_lines(records[i], records[j], **kw)
            assert actual == expected
            checked += 1
    assert checked > 30


def test_proven_builder_does_not_repeat_collinearity(monkeypatch):
    a = (0., 0., 10., 0.)
    b = (20., 0., 30., 0.)
    first, second = object(), object()
    assert opening._candidate_collinear_record_pairs(
        (first, second), line_geometries=(a, b)
    ) == ((0, 1),)
    expected = opening._face_break(first, second, first_line=a, second_line=b)
    def unexpected(*args, **kwargs):
        pytest.fail("already-proven collinearity was recomputed")
    monkeypatch.setattr(opening, "_collinear", unexpected)
    assert opening._face_break_from_proven_collinear_lines(
        first, second, first_line=a, second_line=b
    ) == expected
