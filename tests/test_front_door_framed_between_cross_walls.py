"""A front door and its sidelight framed between two walls that stand across it; the open leaf passes over the frame's inner line."""
import math

import fitz
import pytest

from pb_residential_wall_gap_openings import detect_drawn_plan_openings, frames_between_heavy_walls

MM = 25.4 / 72 * 100
PT = 1 / MM


def sheet(*, leaf_edges=True, swing=True):
    page = fitz.open().new_page(width=700, height=500)

    def line(x0, y0, x1, y1, w=0.12):
        page.draw_line((200 + x0 * PT, 200 + y0 * PT), (200 + x1 * PT, 200 + y1 * PT), width=w)

    for y in (-110, 0):
        line(-2000, y, 110, y, 1.08)                  # the wall above, standing across
    line(110, -110, 110, 0, 1.08)
    line(-2000, 1620, 110, 1620, 1.08)                # the wall below; its end runs on in line with the frame
    line(110, 1620, 110, 1770, 1.08)
    line(-2000, 1770, 110, 1770, 1.08)
    line(0, 40, 0, 1580)
    line(110, 40, 110, 130), line(110, 168, 110, 1580)          # broken where the leaf passes
    line(55, 60, 55, 1120), line(55, 1180, 55, 1560)            # glass, with a post between
    if leaf_edges:
        for y in (130, 168):
            line(60, y, 1000, y)
    if swing:
        r, n = 950, 12
        at = [(60 + r * math.sin(math.radians(90 * k / n)), 168 + r * math.cos(math.radians(90 * k / n))) for k in range(n + 1)]
        page.draw_polyline([(200 + x * PT, 200 + y * PT) for x, y in at], width=0.12)
    return page.get_drawings()


def test_the_swing_claims_the_frame_with_its_sidelight():
    out = detect_drawn_plan_openings(sheet(), mm_per_pt=MM)
    (door,) = [o for o in out["openings"] if o["opening_category"] == "door"]
    assert door["measured_leaf_width_mm"] == pytest.approx(950, abs=15)
    assert door["sidelight_width_mm"] == pytest.approx(670, abs=30)


def test_a_line_broken_with_no_leaf_across_it_is_not_joined():
    kw = dict(mm_per_pt=MM, wall_stroke_pt=0.7)
    assert len(frames_between_heavy_walls(sheet(swing=False), **kw)) == 1
    assert frames_between_heavy_walls(sheet(leaf_edges=False, swing=False), **kw) == []
