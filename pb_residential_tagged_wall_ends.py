"""A tagged window or door nothing else read: it stands between the two wall ends nearest its tag.

A wall ends where its two heavy faces stop level with one another, or where a heavy line closes them. Whatever is drawn between two such
ends (glass, a roller, panels half in a pocket) differs from office to office; the ends and the tag do not. Dimension strips repeat the
tags with thin lines, so only lines of wall weight make an end.
"""

from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

END_MM = (45.0, 500.0)
SHORTEST_FACE_MM = 60.0
LEVEL_PT = 0.7
WIDE_MM = {"W": (400.0, 6500.0), "D": (600.0, 4500.0), "RD": (2000.0, 6500.0)}
WIDEST_HUNG_MM = 1850.0       # a pair of 870 leaves in its frame; anything wider is glass panels, and they are drawn from end to end
WIDEST_TO_A_CORNER_MM = 3600.0
TAG_REACH_MM = 1300.0
AGAINST_MM = 150.0
DRAWN_SHARE = 0.8
BOTH_FACES = 0.6
OVER_SCHEDULED_MM = (-40.0, 130.0)       # the frame round the scheduled size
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


def _frame_ends(segs, axis: int, angled_ends, pt: float) -> list[tuple[float, float, float, int]]:
    """The end of a frame that stands against a wall running off at an angle: that wall has no square end of its own."""
    out = []
    for _w, ax, k, lo, hi in segs:
        if ax == axis or not END_MM[0] * pt <= hi - lo <= END_MM[1] * pt:
            continue
        for side in (-1, 1):
            beside = [q for q in angled_ends if lo - AGAINST_MM * pt <= q[1 - axis] <= hi + AGAINST_MM * pt
                      and -0.1 <= (q[axis] - k) * side <= AGAINST_MM * pt]
            if len({round(q[1 - axis]) for q in beside}) >= 2:         # both its faces
                out.append((k, lo, hi, side))
    return out


def _drawn_across(segs, axis: int, lo: float, hi: float, p: float, q: float) -> bool:
    """Something (glass, a sill) is drawn along the wall most of the way from one end to the other."""
    pieces = sorted((max(a, p), min(b, q)) for _w, ax, k, a, b in segs if ax == axis and lo - LEVEL_PT <= k <= hi + LEVEL_PT and min(b, q) > max(a, p))
    at, covered = p, 0.0
    for a, b in pieces:
        covered += max(0.0, b - max(a, at))
        at = max(at, b)
    return covered >= DRAWN_SHARE * (q - p)


def _corners_of_glass(segs, wanted, ends, pt: float) -> list[tuple]:
    """Two tagged windows that meet at a corner with no post: each runs from a wall end to where the two cross."""
    out = []
    for i, (tag, kind, x, y) in enumerate(wanted):
        for other, kind2, x2, y2 in wanted[i + 1:]:
            if kind != "W" or kind2 != "W":
                continue
            best = []
            for (ta, xa, ya), (tb, xb, yb) in (((tag, x, y), (other, x2, y2)), ((other, x2, y2), (tag, x, y))):      # a level, b upright
                for ka, la, ha, sa in ends[0]:
                    if max(la - ya, ya - ha, 0.0) > TAG_REACH_MM * pt:
                        continue
                    for kb, lb, hb, sb in ends[1]:
                        if max(lb - xb, xb - hb, 0.0) > TAG_REACH_MM * pt:
                            continue
                        pa, qa = (ka, hb) if sa < 0 else (lb, ka)
                        pb, qb = (kb, ha) if sb < 0 else (la, kb)
                        if not (all(WIDE_MM["W"][0] * pt <= q - p <= WIDEST_TO_A_CORNER_MM * pt for p, q in ((pa, qa), (pb, qb)))
                                and pa <= xa <= qa and pb <= yb <= qb):
                            continue
                        if _drawn_across(segs, 0, la, ha, pa, qa) and _drawn_across(segs, 1, lb, hb, pb, qb):
                            best.append(((qa - pa) + (qb - pb), -(ha - la) - (hb - lb), (ta, 0, pa, qa, la, ha), (tb, 1, pb, qb, lb, hb)))
            if best:
                out.append(min(best))
    return out


def openings_between_wall_ends(segs: Sequence[tuple], tags: Sequence[tuple[str, float, float]], *, mm_per_pt: float, weight: float,
                               taken: Sequence[Sequence[float]] = (), angled_ends: Sequence[tuple[float, float]] = (),
                               widths: Mapping[str, float] | None = None) -> list[dict[str, Any]]:
    """``segs`` are (stroke, axis, level, from, to); ``tags`` (text, x, y) of the tags no opening carries yet; ``angled_ends`` the points
    where wall lines at an angle stop. With ``widths``, the sizes the set's schedule gives the tags, only a gap of that size is taken."""
    pt = 1.0 / mm_per_pt
    wanted = [(t, m.group(1), x, y) for t, x, y in tags if (m := TAG_RE.fullmatch(t))]
    if not wanted:
        return []
    ends = [_ends(segs, axis, weight, pt) for axis in (0, 1)]
    against = [_frame_ends(segs, axis, angled_ends, pt) for axis in (0, 1)] if angled_ends else [[], []]
    found = []
    for tag, kind, x, y in wanted:
        least, most = (v * pt for v in WIDE_MM[kind])
        for axis in (0, 1):
            at, off = (x, y) if axis == 0 else (y, x)
            near = [e for e in [*ends[axis], *against[axis]] if max(e[1] - off, off - e[2], 0.0) <= TAG_REACH_MM * pt and abs(e[0] - at) <= most]
            for p, p0, p1, _s in (e for e in near if e[3] < 0 and e[0] <= at):
                for q, q0, q1, _t in (e for e in near if e[3] > 0 and e[0] >= at):
                    lo, hi = max(p0, q0), min(p1, q1)
                    if not least <= q - p <= most or hi - lo < END_MM[0] * pt - 0.05:
                        continue
                    if widths is not None and not OVER_SCHEDULED_MM[0] <= (q - p) * mm_per_pt - widths.get(tag, -1e9) <= OVER_SCHEDULED_MM[1]:
                        continue
                    filled = [k for w, ax, k, a, b in segs
                              if ax == axis and w >= weight and lo - LEVEL_PT <= k <= hi + LEVEL_PT and min(b, q) - max(a, p) > 0.2 * (q - p)]
                    # one line across a gap of the scheduled size is the edge of a floor; a wall has a line on both faces
                    if filled and (widths is None or max(filled) - min(filled) >= BOTH_FACES * (hi - lo)):
                        continue      # wall runs on between them
                    if (kind == "W" or kind == "D" and q - p > WIDEST_HUNG_MM * pt and widths is None) and not _drawn_across(segs, axis, lo, hi, p, q):
                        continue      # two wall ends with nothing between them are no window
                    away = max(lo - off, off - hi, 0.0)
                    found.append((round(away * mm_per_pt / 100.0), q - p, lo - hi, tag, kind, axis, p, q, lo, hi))
    out: list[dict[str, Any]] = []

    def add(tag, kind, axis, p, q, lo, hi):
        box = (p, lo, q, hi) if axis == 0 else (lo, p, hi, q)
        if any(o["label"] == tag for o in out) or any(
                min(box[2], b[2]) - max(box[0], b[0]) > 0.1 and min(box[3], b[3]) - max(box[1], b[1]) > 0.1
                for b in [*taken, *(o["bounds_pdf_pts"] for o in out if o["gap_kind"] != "to_a_corner_of_glass")]):
            return
        out.append({
            "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
            "gap_width_mm": round((q - p) * mm_per_pt, 1), "wall_thickness_mm": round((hi - lo) * mm_per_pt, 1),
            "glazing_line_count": 0, "inner_line_intervals_pdf_pts": [], "gap_kind": gap_kind, "label": tag, "tag_bound": True,
            "opening_category": {"W": "window", "D": "open_passage", "RD": "garage_door"}[kind],
            "evidence_basis": "tag_beside_the_gap_between_two_wall_ends",
        })

    gap_kind = "between_wall_ends"
    for _a, _w, _d, tag, kind, axis, p, q, lo, hi in sorted(found):
        add(tag, kind, axis, p, q, lo, hi)
    gap_kind = "to_a_corner_of_glass"
    placed = {o["label"] for o in out}
    for _w, _d, a, b in _corners_of_glass(segs, [w for w in wanted if w[0] not in placed], ends, pt) if widths is None else ():
        for tag, axis, p, q, lo, hi in (a, b):
            add(tag, "W", axis, p, q, lo, hi)
    return out


__all__ = ["openings_between_wall_ends"]
