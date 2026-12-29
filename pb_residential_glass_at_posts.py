"""Two tagged glass walls that meet at a thin corner post.

The post is drawn with thin lines, so no wall ends there and neither opening is read. Each runs from a heavy wall to the same small
closed box, the two lie square to one another, and at least one has its tag beside it; the lines tell what the other is.
Anything less says nothing.
"""
from __future__ import annotations

import re
from typing import Any, Sequence

POST_MM = (80.0, 260.0)
WIDE_MM = (600.0, 6500.0)
JAMB_MM = 100.0
TAG_REACH_MM = 1300.0
LEAST_DEPTH_MM = 45.0
DRAWN_SHARE = 0.9
PANEL_SHARE = (0.35, 0.7)
SAME_PT = 0.4
TAG_RE = re.compile(r"(W|SD|SGD|ASD)\s*-?\s*\d{1,3}[A-Z]?")


def _posts(segs, weight: float, pt: float) -> list[tuple[float, float, float, float]]:
    """Small closed boxes of thin lines, square to the sheet."""
    thin = [[(k, lo, hi) for w, ax, k, lo, hi in segs if ax == axis and w < weight] for axis in (0, 1)]
    least, most = (v * pt for v in POST_MM)
    sides = sorted({(round(k, 2), round(lo, 2), round(hi, 2)) for k, lo, hi in thin[1] if least <= hi - lo <= most})
    out = []
    for i, (x0, lo, hi) in enumerate(sides):
        for x1, lo2, hi2 in sides[i + 1:]:
            if x1 - x0 > most:
                break
            if x1 - x0 >= least and abs(lo - lo2) <= SAME_PT and abs(hi - hi2) <= SAME_PT and all(
                    any(abs(k - y) <= SAME_PT and a <= x0 + SAME_PT and b >= x1 - SAME_PT and b - a <= 2 * most for k, a, b in thin[0]) for y in (lo, hi)):
                out.append((x0, lo, x1, hi))
    return out


def _glass(segs, axis: int, lo: float, hi: float, p: float, q: float) -> str | None:
    """Glass drawn from end to end, in two lines or more: a fixed pane's run right along ("W"), a slider's each cover its own panel ("SD")."""
    by_level: dict[float, float] = {}
    for _w, ax, k, a, b in segs:
        if ax == axis and lo - SAME_PT <= k <= hi + SAME_PT and min(b, q) > max(a, p):
            key = round(k, 1)
            by_level[key] = by_level.get(key, 0.0) + min(b, q) - max(a, p)
    shares = [v / (q - p) for v in by_level.values()]
    if max(shares, default=0.0) < DRAWN_SHARE or sum(v >= PANEL_SHARE[0] for v in shares) < 2:
        return None
    return "SD" if sum(PANEL_SHARE[0] <= v <= PANEL_SHARE[1] for v in shares) >= 2 else "W"


def glass_from_wall_to_post(segs: Sequence[tuple], tags: Sequence[tuple[str, float, float]], *, mm_per_pt: float, weight: float,
                            taken: Sequence[Sequence[float]] = ()) -> list[dict[str, Any]]:
    """``segs`` are (stroke, axis, level, from, to); ``tags`` (text, x, y) of the tags no opening carries yet."""
    pt = 1.0 / mm_per_pt
    wanted = [(t, m.group(1), x, y) for t, x, y in tags if (m := TAG_RE.fullmatch(t))]
    if not wanted:
        return []
    heavy = [[(k, lo, hi) for w, ax, k, lo, hi in segs if ax == axis and w >= weight] for axis in (0, 1)]
    out: list[dict[str, Any]] = []
    for post in _posts(segs, weight, pt):
        if not any(max(post[0] - x, x - post[2], post[1] - y, y - post[3]) <= WIDE_MM[1] * pt for _t, _k, x, y in wanted):
            continue
        found: list[list[tuple]] = [[], []]
        for axis in (0, 1):
            lo, hi = post[1 - axis], post[3 - axis]
            for way in (-1, 1):
                near = post[axis] if way < 0 else post[axis + 2]
                walls = [k for k, a, b in heavy[1 - axis] if WIDE_MM[0] * pt <= (k - near) * way <= WIDE_MM[1] * pt
                         and min(b, hi) - max(a, lo) >= max(LEAST_DEPTH_MM * pt, 0.6 * (hi - lo))]
                if not walls:
                    continue
                wall = min(walls, key=lambda k: abs(k - near))
                p, q = min(wall, near), max(wall, near)
                inset = JAMB_MM * pt
                glass = _glass(segs, axis, lo, hi, p + inset, q - inset)
                if glass is None or any(
                        lo - SAME_PT <= k <= hi + SAME_PT and min(b, q) - max(a, p) > 0.1 * (q - p) for k, a, b in heavy[axis]):
                    continue
                beside = [(max(lo - v, v - hi, 0.0), t, kind) for t, kind, x, y in wanted for u, v in [(x, y) if axis == 0 else (y, x)]
                          if p <= u <= q and max(lo - v, v - hi, 0.0) <= TAG_REACH_MM * pt]
                found[axis].append((min(beside, default=(0.0, None, glass)), axis, p, q, lo, hi))
        if len(found[0]) != 1 or len(found[1]) != 1 or found[0][0][0][1] == found[1][0][0][1]:
            continue
        both = []
        for (_off, tag, kind), axis, p, q, lo, hi in (found[0][0], found[1][0]):
            box = (p, lo, q, hi) if axis == 0 else (lo, p, hi, q)
            both.append({
                "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
                "gap_width_mm": round((q - p) * mm_per_pt, 1), "wall_thickness_mm": round((hi - lo) * mm_per_pt, 1),
                "glazing_line_count": 2, "inner_line_intervals_pdf_pts": [[round(p, 3), round(q, 3)]], "gap_kind": "glazed", "label": tag, "tag_bound": tag is not None,
                "opening_category": "window" if kind == "W" else "sliding_door", "evidence_basis": "tagged_glass_from_a_wall_to_a_corner_post",
            })
        if any(o["label"] in {b["label"] for b in both if b["label"]} for o in out) or any(
                min(o["bounds_pdf_pts"][2], b[2]) - max(o["bounds_pdf_pts"][0], b[0]) > 0.3 and min(o["bounds_pdf_pts"][3], b[3]) - max(o["bounds_pdf_pts"][1], b[1]) > 0.3
                for o in both for b in taken):
            continue
        out += both
    return out
