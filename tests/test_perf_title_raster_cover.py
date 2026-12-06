"""Raster coverage optimisation retains the exact sampled union."""
import random

import pytest

from pb_page_title_authority import _cover


def _reference(boxes, region, steps):
    x0, y0, x1, y1 = region
    if x1 <= x0 or y1 <= y0:
        return 0.0
    rows = [bytearray(steps) for _ in range(steps)]
    sx, sy = steps / (x1 - x0), steps / (y1 - y0)
    for box in boxes:
        c0 = max(0, int(round((box[0] - x0) * sx)))
        c1 = min(steps, int(round((box[2] - x0) * sx)))
        r0 = max(0, int(round((box[1] - y0) * sy)))
        r1 = min(steps, int(round((box[3] - y0) * sy)))
        if c1 > c0:
            for row in rows[r0:r1]:
                row[c0:c1] = b"\x01" * (c1 - c0)
    return sum(row.count(1) for row in rows) / float(steps * steps)


@pytest.mark.parametrize("region", [(0., 0., 842., 1191.), (10., 20., 1191., 842.)])
@pytest.mark.parametrize("steps", [1, 7, 64, 128])
def test_sampled_cover_exact_parity(region, steps):
    rng = random.Random(82)
    boxes = []
    for _ in range(80):
        x, y = rng.uniform(-100, 1300), rng.uniform(-100, 1300)
        boxes.append((x, y, x + rng.uniform(0, 500), y + rng.uniform(0, 500)))
    for subset in [[], boxes[:1], boxes[:10], boxes]:
        assert _cover(subset, region, steps) == _reference(subset, region, steps)
