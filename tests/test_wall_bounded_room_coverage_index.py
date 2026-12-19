"""The face index in _coverage must give exactly the brute-force result."""
import math
import random

import pb_source_wall_bounded_room_dimension_shadow as M


def _brute(bodies, face, lo, hi, along_x):
    pieces = []
    at_lo = at_hi = False
    for x0, y0, x1, y1 in bodies:
        faces, a, b = ((y0, y1), x0, x1) if along_x else ((x0, x1), y0, y1)
        if min(abs(f - face) for f in faces) > M._FACE_TOL_PT:
            continue
        a2, b2 = max(a, lo), min(b, hi)
        if b2 > a2:
            pieces.append((a2, b2))
            at_lo = at_lo or a2 <= lo + M._FACE_TOL_PT
            at_hi = at_hi or b2 >= hi - M._FACE_TOL_PT
    total, end = 0.0, -math.inf
    for a, b in sorted(pieces):
        if b > end:
            total += b - max(a, end)
            end = b
    return total / (hi - lo), at_lo, at_hi


def test_indexed_coverage_matches_brute_force():
    rng = random.Random(7)
    for _ in range(40):
        bodies = []
        for _ in range(rng.randint(0, 60)):
            x0, y0 = rng.uniform(0, 200), rng.uniform(0, 200)
            bodies.append((x0, y0, x0 + rng.uniform(0.5, 80), y0 + rng.uniform(0.5, 80)))
        for _ in range(60):
            along_x = rng.random() < 0.5
            src = rng.choice(bodies) if bodies and rng.random() < 0.7 else (0, 0, 0, 0)
            face = rng.choice(src) + rng.choice((0.0, 1.0, -1.0, 0.999, 1.0001, rng.uniform(-2, 2)))
            lo = rng.uniform(0, 150)
            hi = lo + rng.uniform(1, 100)
            assert M._coverage(bodies, face, lo, hi, along_x) == _brute(bodies, face, lo, hi, along_x)


def test_index_rebuilt_when_list_grows():
    bodies = [(0.0, 10.0, 50.0, 12.0)]
    assert M._coverage(bodies, 10.0, 0.0, 100.0, True)[0] == 0.5
    bodies.append((50.0, 10.0, 100.0, 12.0))
    assert M._coverage(bodies, 10.0, 0.0, 100.0, True)[0] == 1.0
