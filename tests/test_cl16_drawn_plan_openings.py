"""CL16-CL18/CL20: drawn-ink door, window and passage recovery (synthetic, source-neutral)."""
from __future__ import annotations

import math

import fitz
import pytest

from pb_residential_swing_door_arcs import detect_swing_doors, find_swing_arcs
from pb_residential_wall_gap_openings import (
    detect_drawn_plan_openings,
    detect_wall_gap_openings,
)

MM_PER_PT = 25.4 / 72 * 100  # 1:100
T = 90 / MM_PER_PT  # 90 mm stud wall
HEAVY = 0.96
THIN = 0.24


def _pt(mm: float) -> float:
    return mm / MM_PER_PT


def _hwall(page, y, x0, x1, t=T):
    for yy in (y, y + t):
        page.draw_line((x0, yy), (x1, yy), color=(0, 0, 0), width=HEAVY)


def _vwall(page, x, y0, y1, t=T):
    for xx in (x, x + t):
        page.draw_line((xx, y0), (xx, y1), color=(0, 0, 0), width=HEAVY)


def _cap_h(page, x, y, t=T):
    page.draw_line((x, y), (x, y + t), color=(0, 0, 0), width=HEAVY)


def _polyline_arc(page, c, r, a0, a1, n=16, width=0.72):
    pts = [(c[0] + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
            c[1] + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
    shape = page.new_shape()
    shape.draw_polyline(pts)
    shape.finish(color=(0, 0, 0), width=width, closePath=False)
    shape.commit()


def _bezier_arc(page, c, r, a0, a1, width=0.72):
    # One cubic per quarter: k = 0.5523 * r.
    k = 0.5523 * r * (1 if a1 > a0 else -1)
    p0 = (c[0] + r * math.cos(math.radians(a0)), c[1] + r * math.sin(math.radians(a0)))
    p3 = (c[0] + r * math.cos(math.radians(a1)), c[1] + r * math.sin(math.radians(a1)))
    t0 = (-math.sin(math.radians(a0)), math.cos(math.radians(a0)))
    t1 = (-math.sin(math.radians(a1)), math.cos(math.radians(a1)))
    p1 = (p0[0] + k * t0[0], p0[1] + k * t0[1])
    p2 = (p3[0] - k * t1[0], p3[1] - k * t1[1])
    shape = page.new_shape()
    shape.draw_bezier(p0, p1, p2, p3)
    shape.finish(color=(0, 0, 0), width=width, closePath=False)
    shape.commit()


def _dashed_arc(page, c, r, a0, a1, dashes=16, width=0.24):
    """Each dash its own path; every other dash bends at a vertex (two segments)."""
    step = (a1 - a0) / dashes
    for i in range(dashes):
        s0, s1 = a0 + step * i, a0 + step * (i + 0.6)
        pts = [(c[0] + r * math.cos(math.radians(a)), c[1] + r * math.sin(math.radians(a)))
               for a in ((s0, s1) if i % 2 else (s0, (s0 + s1) / 2, s1))]
        shape = page.new_shape()
        shape.draw_polyline(pts)
        shape.finish(color=(0.1, 0.1, 0.1), width=width, closePath=False)
        shape.commit()


def _plan(arc_kind="polyline"):
    """A 6 m x 4 m room, one 820 door on the bottom wall, one 1810 window on the top."""
    doc = fitz.open()
    page = doc.new_page(width=842, height=595)
    x0, y0 = 100.0, 100.0
    w, h = _pt(6000), _pt(4000)
    door_lo, door_hi = x0 + _pt(1000), x0 + _pt(1000) + _pt(820)
    win_lo, win_hi = x0 + _pt(2000), x0 + _pt(2000) + _pt(1810)
    # Top wall with window gap + caps + glazing lines.
    _hwall(page, y0, x0, win_lo)
    _hwall(page, y0, win_hi, x0 + w)
    _cap_h(page, win_lo, y0)
    _cap_h(page, win_hi, y0)
    for f in (0.35, 0.65):
        page.draw_line((win_lo, y0 + f * T), (win_hi, y0 + f * T), color=(0, 0, 0), width=THIN)
    # Bottom wall with door gap + caps.
    yb = y0 + h
    _hwall(page, yb, x0, door_lo)
    _hwall(page, yb, door_hi, x0 + w)
    _cap_h(page, door_lo, yb)
    _cap_h(page, door_hi, yb)
    # Side walls.
    _vwall(page, x0, y0, yb + T)
    _vwall(page, x0 + w - T, y0, yb + T)
    # Door: hinge at the left jamb (inner face), swings into the room (up).
    hinge = (door_lo, yb)
    r = _pt(820)
    if arc_kind == "polyline":
        _polyline_arc(page, hinge, r, 0, -90)
    elif arc_kind == "dashed":
        _dashed_arc(page, hinge, r, 0, -90)
    else:
        _bezier_arc(page, hinge, r, 0, -90)
    page.draw_line(hinge, (hinge[0] + r * math.cos(math.radians(-70)), hinge[1] + r * math.sin(math.radians(-70))),
                   color=(0, 0, 0), width=0.48)
    page.insert_text((door_lo + 5, yb - 20), "820", fontsize=6)
    page.insert_text((win_lo + 20, y0 - 6), "W01", fontsize=6)
    return doc, page, (door_lo, door_hi), (win_lo, win_hi)


@pytest.mark.parametrize("arc_kind", ["polyline", "bezier", "dashed"])
def test_swing_arc_found_in_both_encodings(arc_kind):
    doc, page, _, _ = _plan(arc_kind)
    arcs = find_swing_arcs(page.get_drawings(), MM_PER_PT)
    assert len(arcs) == 1
    assert arcs[0].radius_pt * MM_PER_PT == pytest.approx(820, abs=15)
    doc.close()


@pytest.mark.parametrize("arc_kind", ["polyline", "bezier", "dashed"])
def test_drawn_openings_one_door_one_window_no_double_count(arc_kind):
    doc, page, (dlo, _dhi), _ = _plan(arc_kind)
    res = detect_drawn_plan_openings(page.get_drawings(), mm_per_pt=MM_PER_PT, words=page.get_text("words"))
    cats = res["counts_by_category"]
    assert cats == {"door": 1, "window": 1}, res["openings"]
    door = next(o for o in res["openings"] if o["opening_category"] == "door")
    win = next(o for o in res["openings"] if o["opening_category"] == "window")
    # Jamb-to-jamb drawn gap, printed nominal bound only because it agrees.
    assert door["measured_opening_width_mm"] == pytest.approx(820, abs=5)
    assert door["printed_width_mm"] == 820
    assert door["closed_line_pdf_pts"][0][0] == pytest.approx(dlo, abs=0.5)
    assert win["measured_opening_width_mm"] == pytest.approx(1810, abs=5)
    assert win["label"] == "W01"
    assert res["one_record_per_gap"] is True
    assert res["quantity_authorized"] is False and res["commercial_publishable"] is False
    doc.close()


def test_door_abstains_without_a_wall_gap():
    """An arc drawn over continuous wall ink (no aperture) must not become a door."""
    doc = fitz.open()
    page = doc.new_page(width=600, height=400)
    _hwall(page, 200, 50, 500)
    _polyline_arc(page, (200, 200), _pt(820), 0, -90)
    res = detect_drawn_plan_openings(page.get_drawings(), mm_per_pt=MM_PER_PT)
    assert res["counts_by_category"] == {}
    assert [a["reason"] for a in res["abstained_arcs"]] == ["no_unique_wall_gap_for_closed_leaf"]
    doc.close()


def test_printed_width_not_bound_when_it_disagrees_with_drawing():
    doc, page, _, _ = _plan()
    page.insert_text((300, 300), "920", fontsize=6)  # nearby but wrong
    # remove the agreeing label by building words without "820"
    words = [w for w in page.get_text("words") if w[4] != "820"]
    res = detect_drawn_plan_openings(page.get_drawings(), mm_per_pt=MM_PER_PT, words=words)
    door = next(o for o in res["openings"] if o["opening_category"] == "door")
    assert door["printed_width_mm"] is None
    assert door["width_reconciliation_status"] == "drawn_leaf_only_no_printed_width"
    doc.close()


def test_double_door_pair_is_one_opening():
    doc = fitz.open()
    page = doc.new_page(width=600, height=400)
    y = 200.0
    r = _pt(620)
    lo, hi = 150.0, 150.0 + 2 * r
    _hwall(page, y, 40, lo)
    _hwall(page, y, hi, 500)
    _cap_h(page, lo, y)
    _cap_h(page, hi, y)
    _polyline_arc(page, (lo, y), r, 0, -90)
    _polyline_arc(page, (hi, y), r, 180, 270)
    res = detect_drawn_plan_openings(page.get_drawings(), mm_per_pt=MM_PER_PT)
    assert res["counts_by_category"] == {"door": 1}
    door = res["openings"][0]
    assert door["kind"] == "double_swing"
    assert door["measured_opening_width_mm"] == pytest.approx(1240, abs=10)
    doc.close()


def test_open_passage_needs_jamb_caps_and_no_parallel_wall_alongside():
    doc = fitz.open()
    page = doc.new_page(width=600, height=400)
    y = 200.0
    _hwall(page, y, 40, 200)
    _hwall(page, y, 200 + _pt(900), 500)
    # Without caps: no passage.
    res = detect_wall_gap_openings(page.get_drawings(), mm_per_pt=MM_PER_PT)
    assert [o for o in res["openings"] if o["opening_category"] == "open_passage"] == []
    _cap_h(page, 200, y)
    _cap_h(page, 200 + _pt(900), y)
    res = detect_wall_gap_openings(page.get_drawings(), mm_per_pt=MM_PER_PT)
    passages = [o for o in res["openings"] if o["opening_category"] == "open_passage"]
    assert len(passages) == 1 and passages[0]["gap_width_mm"] == pytest.approx(900, abs=5)
    # A heavy wall running alongside the "gap" means it is a symbol, not a passage.
    page.draw_line((40, y - 2.0), (500, y - 2.0), color=(0, 0, 0), width=HEAVY)
    res = detect_wall_gap_openings(page.get_drawings(), mm_per_pt=MM_PER_PT)
    assert [o for o in res["openings"] if o["opening_category"] == "open_passage"] == []
    doc.close()


def test_tag_refines_category_cavity_slider_and_sliding_door():
    doc, page, _, (wlo, _whi) = _plan()
    words = [w for w in page.get_text("words") if w[4] != "W01"]
    words.append((wlo + 20, 92.0, wlo + 40, 98.0, "CS720", 0, 0, 0))
    res = detect_drawn_plan_openings(page.get_drawings(), mm_per_pt=MM_PER_PT, words=words)
    assert res["counts_by_category"].get("cavity_slider") == 1
    words[-1] = (wlo + 20, 92.0, wlo + 40, 98.0, "SD02", 0, 0, 0)
    res = detect_drawn_plan_openings(page.get_drawings(), mm_per_pt=MM_PER_PT, words=words)
    assert res["counts_by_category"].get("sliding_door") == 1
    doc.close()


def test_scale_unauthenticated_abstains():
    doc, page, _, _ = _plan()
    res = detect_swing_doors(page.get_drawings(), mm_per_pt=0)
    assert res["status"] == "ABSTAINED" and res["openings"] == []
    doc.close()


def test_dashed_straight_lines_and_rectangles_are_not_swings():
    """Hidden-line dashes (straight runs, dashed boxes) never stitch into a door arc."""
    doc = fitz.open()
    page = doc.new_page(width=600, height=400)
    for i in range(30):
        x = 50 + i * 4.0
        page.draw_line((x, 100), (x + 2.4, 100), color=(0, 0, 0), width=0.24)
    for i in range(10):  # dashed square corner: two straight runs meeting at 90 degrees
        page.draw_line((300 + i * 4.0, 200), (302.4 + i * 4.0, 200), color=(0, 0, 0), width=0.24)
        page.draw_line((340, 200 + i * 4.0), (340, 202.4 + i * 4.0), color=(0, 0, 0), width=0.24)
    assert find_swing_arcs(page.get_drawings(), MM_PER_PT) == []
    doc.close()


def test_tag_binds_only_beside_its_own_gap():
    """A tag printed beside a different wall, or past the gap's ends, is not bound."""
    from pb_residential_wall_gap_openings import _tag_near

    box = (100.0, 200.0, 160.0, 203.0)  # horizontal 60 pt gap in a 3 pt wall band
    beside = (125.0, 206.0, 135.0, 211.0, "SD3")   # just below the band, within its length
    far_across = (125.0, 300.0, 135.0, 305.0, "W6")  # ~100 pt away across the wall
    past_end = (175.0, 206.0, 185.0, 211.0, "W7")   # beside the wall but past the gap end
    used: set = set()
    assert _tag_near([far_across, past_end], box, 120.0, used, beside_pt=25.5) == (None, None)
    assert _tag_near([far_across, beside, past_end], box, 120.0, used, beside_pt=25.5) == ("SD", "SD3")
