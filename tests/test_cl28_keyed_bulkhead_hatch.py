"""CL28: bulkheads drawn with the page's own keyed hatch are measured; anything else is not."""
from types import SimpleNamespace as P

import pytest

from pb_residential_bulkhead_hatch import find_keyed_bulkheads

MM = 35.277778
KEY = (1000.0, 50.0, 1100.0, 60.0, "DENOTES 300mm DEEP BULKHEAD TO", 0, 0, 0)


def hatch(x0, y0, x1, y1, step=2.54, pen=0.24, flip=False, skip=()):
    """45 degree hatch clipped to a box, one drawing per stroke."""
    out, c, n = [], x0 + y0 + step / 2, 0
    while c < x1 + y1:
        ax, bx = max(x0, c - y1), min(x1, c - y0)
        if bx - ax > 0.6 and n not in skip:
            a, b = (ax, c - ax), (bx, c - bx)
            if flip:
                a, b = (x0 + x1 - a[0], a[1]), (x0 + x1 - b[0], b[1])
            out.append({"color": (0.0, 0.0, 0.0), "width": pen, "items": [("l", P(x=a[0], y=a[1]), P(x=b[0], y=b[1]))]})
        c, n = c + step, n + 1
    return out


SWATCH = hatch(950, 48, 990, 70)
WIDE = hatch(400, 300, 442.5, 305.1)      # 1500 x 180 mm
UPRIGHT = hatch(500, 300, 502.6, 332)     # 1130 x 92 mm


def test_hatched_bulkheads_are_measured_with_the_printed_depth():
    got = find_keyed_bulkheads(SWATCH + WIDE + UPRIGHT, [KEY], MM)
    assert got["status"] == "CANDIDATE" and got["quantity_authorized"] is False
    assert len(got["bulkheads"]) == 2
    for zone, printed in zip(got["bulkheads"], (1500, 1130)):
        assert abs(zone["length_mm"] - printed) <= zone["length_tolerance_mm"] and zone["printed_depth_mm"] == 300


def test_one_missing_hatch_line_does_not_split_a_bulkhead():
    got = find_keyed_bulkheads(SWATCH + hatch(500, 300, 502.6, 332, skip=(6,)), [KEY], MM)
    assert len(got["bulkheads"]) == 1


def test_other_hatches_are_not_bulkheads():
    others = (hatch(400, 300, 442.5, 305.1, step=5.0) + hatch(500, 300, 542.5, 305.1, pen=0.5)
              + hatch(600, 300, 642.5, 305.1, flip=True) + hatch(300, 400, 400, 500))
    assert find_keyed_bulkheads(SWATCH + others, [KEY], MM)["status"] == "KEY_WITHOUT_PLAN_HATCH"


@pytest.mark.parametrize("drawings,words,scale,status", [
    (SWATCH + WIDE, [(*KEY[:4], "NOTE: BULKHEADS & NIBS ARE", 0, 0, 0)], MM, "NO_KEY"),
    (WIDE, [KEY], MM, "KEY_WITHOUT_SWATCH"),
    (SWATCH + WIDE, [KEY], None, "NO_SCALE"),
    (SWATCH + WIDE, [KEY, (1000.0, 90.0, 1100.0, 100.0, "DENOTES 450mm DEEP BULKHEAD", 0, 0, 0)], MM, "CONFLICTING_KEYS"),
])
def test_nothing_is_reported_without_one_clear_key_swatch_and_scale(drawings, words, scale, status):
    got = find_keyed_bulkheads(drawings, words, scale)
    assert got["status"] == status and not got["bulkheads"]


def test_garbled_key_beside_a_swatch_is_read_again_only_there():
    garbled, far = (*KEY[:4], "DCNOUEU D SUTO", 0, 0, 0), (100.0, 700.0, 200.0, 710.0, "SCALE 1:100", 0, 0, 0)
    asked = []

    def reread(box):
        asked.append(box)
        return "DENOTES 300mm DEEP BULKHEAD TO"
    got = find_keyed_bulkheads(SWATCH + WIDE, [far, garbled], MM, reread)
    assert got["status"] == "CANDIDATE" and len(asked) == 1 and asked[0][1] < 60
    assert find_keyed_bulkheads(SWATCH + WIDE, [far, garbled], MM, lambda box: "ILLEGIBLE")["status"] == "NO_KEY"
