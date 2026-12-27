"""A tagged window or door nothing else read: it stands between the two wall ends nearest its tag.

A wall ends where its two heavy faces stop level with one another, or where a heavy line closes them. Whatever is drawn between two such
ends (glass, a roller, panels half in a pocket) differs from office to office; the ends and the tag do not. Dimension strips repeat the
tags with thin lines, so only lines of wall weight make an end.
"""

from __future__ import annotations

import re
from typing import Any, Sequence

END_MM = (45.0, 500.0)
SHORTEST_FACE_MM = 60.0
LEVEL_PT = 0.7
WIDE_MM = {"W": (400.0, 6500.0), "D": (600.0, 6500.0), "RD": (2000.0, 6500.0)}
TAG_REACH_MM = 1300.0
TAG_RE = re.compile(r"(RD|W|D)\s*-?\s*\d{1,3}[A-Z]?")


def _ends(segs, axis: int, weight: float, pt: float) -> list[tuple[float, float, float, int]]:
    """(where, across from, across to, side): side -1 for wall lying before the end, 1 for wall lying after it."""
    faces = [(k, lo, hi) for w, ax, k, lo, hi in segs if ax == axis and w >= weight and hi - lo >= SHORTEST_FACE_MM * pt]
    caps = [(k, lo, hi) for w, ax, k, lo, hi in segs if ax != axis and w >= weight and END_MM[0] * pt <= hi - lo <= END_MM[1] * pt]
    out = []
    for side, at in ((-1, 2), (1, 1)):
        for i, a in enumerate(faces):
            for b in faces[i + 1:]:
                if abs(a[at] - b[at]) <= LEVEL_PT and END_MM[0] * pt <= abs(a[0] - b[0]) <= END_MM[1] * pt:
                    out.append(((a[at] + b[at]) / 2, min(a[0], b[0]), max(a[0], b[0]), side))
        for k, lo, hi in caps:
            # a line across the wall closes it only where a face of the wall meets it
            if any(lo - LEVEL_PT <= f[0] <= hi + LEVEL_PT and abs(f[at] - k) <= LEVEL_PT for f in faces):
                out.append((k, lo, hi, side))
    return out


def openings_between_wall_ends(segs: Sequence[tuple], tags: Sequence[tuple[str, float, float]], *, mm_per_pt: float, weight: float,
                               taken: Sequence[Sequence[float]] = ()) -> list[dict[str, Any]]:
    """``segs`` are (stroke, axis, level, from, to); ``tags`` (text, x, y) of the tags no opening carries yet."""
    pt = 1.0 / mm_per_pt
    wanted = [(t, m.group(1), x, y) for t, x, y in tags if (m := TAG_RE.fullmatch(t))]
    if not wanted:
        return []
    ends = [_ends(segs, axis, weight, pt) for axis in (0, 1)]
    found = []
    for tag, kind, x, y in wanted:
        least, most = (v * pt for v in WIDE_MM[kind])
        for axis in (0, 1):
            at, off = (x, y) if axis == 0 else (y, x)
            near = [e for e in ends[axis] if max(e[1] - off, off - e[2], 0.0) <= TAG_REACH_MM * pt and abs(e[0] - at) <= most]
            for p, p0, p1, _s in (e for e in near if e[3] < 0 and e[0] <= at):
                for q, q0, q1, _t in (e for e in near if e[3] > 0 and e[0] >= at):
                    lo, hi = max(p0, q0), min(p1, q1)
                    if not least <= q - p <= most or hi - lo < END_MM[0] * pt - 0.05:
                        continue
                    filled = max((min(b, q) - max(a, p) for w, ax, k, a, b in segs
                                  if ax == axis and w >= weight and lo - LEVEL_PT <= k <= hi + LEVEL_PT), default=0.0)
                    if filled > 0.2 * (q - p):
                        continue      # wall runs on between them
                    away = max(lo - off, off - hi, 0.0)
                    found.append((round(away * mm_per_pt / 100.0), q - p, lo - hi, tag, kind, axis, p, q, lo, hi))
    out: list[dict[str, Any]] = []
    for _a, _w, _d, tag, kind, axis, p, q, lo, hi in sorted(found):
        box = (p, lo, q, hi) if axis == 0 else (lo, p, hi, q)
        if any(o["label"] == tag for o in out) or any(
                min(box[2], b[2]) - max(box[0], b[0]) > 0.1 and min(box[3], b[3]) - max(box[1], b[1]) > 0.1
                for b in [*taken, *(o["bounds_pdf_pts"] for o in out)]):
            continue
        out.append({
            "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
            "gap_width_mm": round((q - p) * mm_per_pt, 1), "wall_thickness_mm": round((hi - lo) * mm_per_pt, 1),
            "glazing_line_count": 0, "inner_line_intervals_pdf_pts": [], "gap_kind": "between_wall_ends", "label": tag, "tag_bound": True,
            "opening_category": {"W": "window", "D": "open_passage", "RD": "garage_door"}[kind],
            "evidence_basis": "tag_beside_the_gap_between_two_wall_ends",
        })
    return out


__all__ = ["openings_between_wall_ends"]
