"""CL16/CL18/CL20: source-neutral wall-gap openings (windows, sliders, passages).

A wall on a floor plan is a band between two heavy face lines a wall
thickness apart. Where both faces stop together and resume further along the
same band, the wall has a physical gap (an aperture). This module finds those
gaps from drawn ink only and classifies them by what is drawn inside them:

* ``glazed``  - thin lines run along the band across >= 80 % of the gap
  (window glass / sill lines or a sliding-door track); a nearby ``W``/``SD``
  style tag, when supplied, refines it to window or sliding door;
* ``door_swing`` - a swing-door closed line (from
  :mod:`pb_residential_swing_door_arcs`) lies in the gap: reported there, so
  it is skipped here (never double counted);
* ``open``    - nothing is drawn across the gap: an open passage / square-set
  opening (CL20). Open gaps are reported only for internal-thickness bands
  with jambs on both sides, so drawing-edge breaks are not promoted.

Only axis-aligned bands are read in this version; angled walls are left to
other producers and listed as not covered. No width, height or tag is
invented: the width is the measured jamb-to-jamb gap and the tag is bound
only when one sits beside the gap. Review-only; nothing is authorised.
"""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import Any

from pb_once_per_drawing import once_per_drawing

WALL_GAP_OPENINGS_SCHEMA_VERSION = "pb_residential_wall_gap_openings.v1"

MIN_WALL_MM = 70.0
MAX_WALL_MM = 400.0
MIN_GAP_MM = 300.0
MAX_GAP_MM = 6500.0
TAG_BESIDE_WALL_MM = 900.0  # a printed opening tag sits beside its own wall
TAG_AROUND_PLAN_MM = 2500.0
MIN_JAMB_MM = 40.0
GLAZING_SPAN_SHARE = 0.80
_AXIS_TOL_PT = 0.15
_LEVEL_TOL_PT = 0.35
_TAG_RE = re.compile(r"^(W|SD|SGD|D|FD|GD|CS|BF|ST)\s*-?\s*(\d{1,4}[A-Z]?)$", re.IGNORECASE)
_WINDOW_TAGS = {"W"}
_SLIDING_TAGS = {"SD", "SGD", "ST"}
_CATEGORY_BY_TAG = {"CS": "cavity_slider", "BF": "bifold", "GD": "garage_door"}


def _xy(p: Any) -> tuple[float, float]:
    try:
        return float(p.x), float(p.y)
    except AttributeError:
        return float(p[0]), float(p[1])


def _is_dark(color: Any) -> bool:
    if color is None:
        return False
    try:
        return max(float(c) for c in color) <= 0.45
    except TypeError:
        return False


@once_per_drawing
def _axis_segments(drawings, exclude: set[int]):
    """(width_pt, axis, level, lo, hi, path_index) for axis-aligned dark lines."""
    out = []
    for idx, d in enumerate(drawings):
        if idx in exclude or not _is_dark(d.get("color")):
            continue
        w = float(d.get("width") or 0.0)
        for item in d.get("items") or ():
            if item[0] != "l":
                continue
            (x0, y0), (x1, y1) = _xy(item[1]), _xy(item[2])
            if abs(y1 - y0) <= _AXIS_TOL_PT and abs(x1 - x0) > 0.3:
                out.append((w, 0, (y0 + y1) / 2, min(x0, x1), max(x0, x1), idx))
            elif abs(x1 - x0) <= _AXIS_TOL_PT and abs(y1 - y0) > 0.3:
                out.append((w, 1, (x0 + x1) / 2, min(y0, y1), max(y0, y1), idx))
    return out


def _rect_edges(drawings):
    """The four sides of every dark stroked rectangle, as `_axis_segments` gives lines."""
    out = []
    for idx, d in enumerate(drawings):
        if _is_dark(d.get("color")):
            w = float(d.get("width") or 0.0)
            for item in d.get("items") or ():
                if item[0] == "re":
                    x0, y0, x1, y1 = (float(v) for v in item[1])
                    out += [(w, 0, y, x0, x1, idx) for y in (y0, y1)] + [(w, 1, x, y0, y1, idx) for x in (x0, x1)]
    return out


def _merge(intervals, join: float):
    merged: list[list[float]] = []
    for lo, hi in sorted(intervals):
        if merged and lo <= merged[-1][1] + join:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return merged


def _levels(segs):
    """Cluster face segments per axis by level -> {(axis, level): [(lo, hi, idx)]}."""
    by_axis: dict[int, list] = defaultdict(list)
    for _w, axis, level, lo, hi, idx in segs:
        by_axis[axis].append((level, lo, hi, idx))
    out: dict[tuple[int, float], list] = {}
    for axis, rows in by_axis.items():
        rows.sort()
        cluster: list = []
        for row in rows:
            if cluster and row[0] - cluster[0][0] > _LEVEL_TOL_PT:
                lvl = sum(r[0] for r in cluster) / len(cluster)
                out[(axis, round(lvl, 3))] = [(r[1], r[2], r[3]) for r in cluster]
                cluster = []
            cluster.append(row)
        if cluster:
            lvl = sum(r[0] for r in cluster) / len(cluster)
            out[(axis, round(lvl, 3))] = [(r[1], r[2], r[3]) for r in cluster]
    return out


def _tag_near(words, box, max_dist_pt: float, used: set, beside_pt: float = math.inf):
    best = None
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    for wi, w in enumerate(words or ()):
        if wi in used:
            continue
        m = _TAG_RE.match(str(w[4]).strip().replace(" ", ""))
        if not m:
            continue
        wx, wy = (float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2
        # The tag must sit beside the gap: inside its along-wall extent and
        # within ``beside_pt`` of the wall band across it.
        horizontal = (box[2] - box[0]) >= (box[3] - box[1])
        along_lo, along_hi, along = (box[0], box[2], wx) if horizontal else (box[1], box[3], wy)
        across_lo, across_hi, across = (box[1], box[3], wy) if horizontal else (box[0], box[2], wx)
        if not along_lo - 1.0 <= along <= along_hi + 1.0:
            continue
        if max(across_lo - across, across - across_hi, 0.0) > beside_pt:
            continue
        d = math.dist((wx, wy), (cx, cy))
        if d <= max_dist_pt and (best is None or d < best[0]):
            best = (d, wi, m.group(1).upper(), f"{m.group(1).upper()}{m.group(2).upper()}")
    if best is None:
        return None, None
    used.add(best[1])
    return best[2], best[3]


def detect_wall_gap_openings(
    drawings: Sequence[Mapping[str, Any]],
    *,
    mm_per_pt: float,
    heavy_wall_stroke_pt: float = 0.7,
    words: Sequence[Sequence[Any]] = (),
    door_closed_lines: Sequence[Sequence[Sequence[float]]] = (),
    exclude_path_indices: Sequence[int] = (),
    region_of_interest: tuple[float, float, float, float] | None = None,
    include_open_passages: bool = True,
    id_prefix: str = "wall-gap",
    wall_paths: set[int] | None = None,
    swings: Sequence[tuple[float, float, float]] = (),
) -> dict[str, Any]:
    base = {"schema_version": WALL_GAP_OPENINGS_SCHEMA_VERSION, "review_only": True,
            "quantity_authorized": False, "commercial_publishable": False,
            "not_covered": ["angled_walls"]}
    if not mm_per_pt or mm_per_pt <= 0:
        return dict(base, status="ABSTAINED", reason="scale_unauthenticated", openings=[])
    segs = _axis_segments(drawings, set(exclude_path_indices))
    if region_of_interest is not None:
        x0, y0, x1, y1 = region_of_interest
        segs = [s for s in segs if (y0 <= s[2] <= y1 and s[4] >= x0 and s[3] <= x1) if s[1] == 0] + \
               [s for s in segs if (x0 <= s[2] <= x1 and s[4] >= y0 and s[3] <= y1) if s[1] == 1]
    heavy = [s for s in segs if s[0] >= heavy_wall_stroke_pt and (wall_paths is None or s[5] in wall_paths)]
    thin = [s for s in segs if s[0] < heavy_wall_stroke_pt or (wall_paths is not None and s[5] not in wall_paths)]
    # Layer names are not always kept line by line: a line without one, as heavy as a wall, still counts against a gap.
    unnamed = _levels([s for s in thin if s[0] >= 0.97 * heavy_wall_stroke_pt and not drawings[s[5]].get("layer")]) \
        if wall_paths is not None else {}
    levels = _levels(heavy)
    cross_levels: dict[int, dict[float, list]] = defaultdict(dict)
    for (ax, lvl), rows in levels.items():
        cross_levels[ax][lvl] = rows
    thin_levels = _levels(thin)
    thin_at = {ax: sorted(level for a, level in thin_levels if a == ax) for ax in (0, 1)}
    lo_band, hi_band = MIN_WALL_MM / mm_per_pt, MAX_WALL_MM / mm_per_pt
    jamb_min = MIN_JAMB_MM / mm_per_pt
    join = 0.6
    doors = []
    for line in door_closed_lines or ():
        (ax, ay), (bx, by) = line
        doors.append((min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)))

    leaves = _leaf_boxes([s[1:5] for s in segs], mm_per_pt)
    pockets = _pockets([s[1:5] for s in segs], mm_per_pt)
    found: dict[tuple, dict[str, Any]] = {}
    keys = sorted(levels)
    for i, (axis, l1) in enumerate(keys):
        f1 = _merge([(a, b) for a, b, _ in levels[(axis, l1)]], join)
        for axis2, l2 in keys[i + 1:]:
            if axis2 != axis:
                continue
            sep = l2 - l1
            if sep < lo_band:
                continue
            if sep > hi_band:
                break
            f2 = _merge([(a, b) for a, b, _ in levels[(axis, l2)]], join)
            # Band coverage: where BOTH faces are drawn.
            both = []
            for a1, b1 in f1:
                for a2, b2 in f2:
                    lo, hi = max(a1, a2), min(b1, b2)
                    if hi - lo >= jamb_min:
                        both.append((lo, hi))
            both = _merge(both, join)
            for (_pa, pb), (na, _nb) in pairwise(both):
                g_lo, g_hi = pb, na
                gap_mm = (g_hi - g_lo) * mm_per_pt
                if not MIN_GAP_MM <= gap_mm <= MAX_GAP_MM:
                    continue
                # Neither face may run through the gap (true aperture).
                if any(a < g_hi - 0.5 and b > g_lo + 0.5 for a, b in f1 + f2):
                    continue
                # A face of an intermediate level between l1 and l2 crossing
                # the whole gap means a different, thinner wall: skip.
                # A heavy face at an intermediate level running along the gap
                # means the band is not one wall: skip.
                if any(
                    l1 + 0.2 < lm < l2 - 0.2
                    and sum(max(0.0, min(b, g_hi) - max(a, g_lo)) for a, b, _ in rows) >= 0.5 * (g_hi - g_lo)
                    for (axm, lm), rows in levels.items() if axm == axis
                ):
                    continue
                if any(
                    sum(b - a for a, b in _merge([(max(a, g_lo), min(b, g_hi)) for a, b, _ in rows if b > g_lo and a < g_hi], join))
                    >= 0.5 * (g_hi - g_lo)
                    for (axm, lm), rows in unnamed.items() if axm == axis and l1 - 0.4 <= lm <= l2 + 0.4
                ):
                    continue
                if axis == 0:
                    box = (g_lo, l1, g_hi, l2)
                else:
                    box = (l1, g_lo, l2, g_hi)
                if any(_overlap(box, d) for d in doors):
                    continue
                inside = []
                inner_intervals: list[tuple[float, float]] = []
                for (ax2, tl), rows in thin_levels.items():
                    if ax2 != axis or not (l1 + 0.2 < tl < l2 - 0.2):
                        continue
                    clipped = [(max(a, g_lo), min(b, g_hi)) for a, b in _merge([(a, b) for a, b, _ in rows], join)
                               if min(b, g_hi) > max(a, g_lo)]
                    inner_intervals.extend(clipped)
                    span = sum(b - a for a, b in clipped)
                    if span >= GLAZING_SPAN_SHARE * (g_hi - g_lo):
                        inside.append(tl)
                slides = _slides_into_wall(leaves, axis, (l1, l2), (g_lo, g_hi), mm_per_pt) or _pocket_opens_into(pockets, axis, (l1, l2), (g_lo, g_hi), mm_per_pt)
                kind = "cavity_slider" if slides else "glazed" if inside else "open"
                if kind == "open":
                    if not include_open_passages:
                        continue
                    caps = _jamb_caps(cross_levels.get(1 - axis, {}), (g_lo, g_hi), (l1, l2))
                    if caps < 2:
                        continue
                    if _between_two_crossing_walls(cross_levels.get(1 - axis, {}), (g_lo, g_hi), (l1, l2)) and not any(
                            abs(tl - face) <= 0.4 and sum(max(0.0, min(b, g_hi) - max(a, g_lo)) for a, b, _ in rows) >= 0.3 * (g_hi - g_lo)
                            for (axm, tl), rows in thin_levels.items() if axm == axis for face in (l1, l2)):
                        continue
                    # A real passage has no wall running alongside it within
                    # one wall thickness: such a band is a symbol beside a wall.
                    if any(
                        (l1 - sep <= lm < l1 - 0.2 or l2 + 0.2 < lm <= l2 + sep)
                        and sum(max(0.0, min(b, g_hi) - max(a, g_lo)) for a, b, _ in rows) >= 0.5 * (g_hi - g_lo)
                        for (axm, lm), rows in levels.items() if axm == axis
                    ):
                        continue
                key = (axis, round(l1, 1), round(g_lo, 1), round(g_hi, 1))
                found[key] = {
                    "axis": "horizontal" if axis == 0 else "vertical",
                    "bounds_pdf_pts": [round(v, 3) for v in box],
                    "gap_width_mm": round(gap_mm, 1),
                    "wall_thickness_mm": round(sep * mm_per_pt, 1),
                    "glazing_line_count": len(inside),
                    "inner_line_intervals_pdf_pts": [list(v) for v in _merge(inner_intervals, join)],
                    "gap_kind": kind,
                }
            crossing = cross_levels.get(1 - axis, {})
            # A window there has both sill lines on the wall's faces, a cavity slider a leaf between them: look no further
            # without one. A pocket's mouth is a slot, so its wall end is only drawn either side of the leaf.
            sills = all(any(abs(tl - at) <= 0.4 for tl in thin_at[axis][bisect_left(thin_at[axis], at - 0.41):bisect_right(thin_at[axis], at + 0.41)])
                        for at in (l1, l2))
            pocket = any(ax == axis and l1 < (u1 + u2) / 2 < l2 for ax, u1, u2, _a, _b in leaves)
            for g_lo, g_hi in _gaps_up_to_crossing_lines(both if sills or pocket else [], (l1, l2), crossing, mm_per_pt, 0.5 if pocket else 0.8):
                box = (g_lo, l1, g_hi, l2) if axis == 0 else (l1, g_lo, l2, g_hi)
                if any(a < g_hi - 0.5 and b > g_lo + 0.5 for a, b in f1 + f2) or any(
                    l1 + 0.2 < lm < l2 - 0.2 and any(a < g_hi - 0.5 and b > g_lo + 0.5 for a, b, _ in rows)
                    for (axm, lm), rows in levels.items() if axm == axis
                ):
                    continue
                lines = [(tl, a, b) for (axm, tl), rows in thin_levels.items() if axm == axis and l1 - 0.4 <= tl <= l2 + 0.4
                         for a, b, _ in rows if b > g_lo + 0.5 and a < g_hi - 0.5]
                count = _drawn_window_frame(lines, (l1, l2), (g_lo, g_hi), mm_per_pt)
                slides = _slides_into_wall(leaves, axis, (l1, l2), (g_lo, g_hi), mm_per_pt)
                if count or slides:
                    found.setdefault((axis, round(l1, 1), round(g_lo, 1), round(g_hi, 1)), {
                        "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
                        "gap_width_mm": round((g_hi - g_lo) * mm_per_pt, 1), "wall_thickness_mm": round(sep * mm_per_pt, 1),
                        "glazing_line_count": count, "inner_line_intervals_pdf_pts": [] if slides else [[g_lo, g_hi]],
                        "gap_kind": "cavity_slider" if slides else "glazed",
                    })
            near = [x if axis == 0 else y for x, y, _r in swings if l1 - 1.5 <= (y if axis == 0 else x) <= l2 + 1.5]
            if near:
                for box, gap_mm in _gaps_beside_cross_walls(both, near, f1 + f2, (l1, l2), cross_levels.get(1 - axis, {}), mm_per_pt):
                    found.setdefault(("cross", axis, round(l1, 1), round(box[0], 1), round(box[1], 1)), {
                        "axis": "horizontal" if axis == 0 else "vertical",
                        "bounds_pdf_pts": [round(v, 3) for v in ((box[0], l1, box[1], l2) if axis == 0 else (l1, box[0], l2, box[1]))],
                        "gap_width_mm": round(gap_mm, 1), "wall_thickness_mm": round(sep * mm_per_pt, 1),
                        "glazing_line_count": 0, "inner_line_intervals_pdf_pts": [], "gap_kind": "beside_cross_wall",
                    })
    _drop_beams_drawn_across_the_floor(found, mm_per_pt)
    # Prefer the thickest band per gap (faces of a cavity wall pair up twice).
    rows = sorted(found.values(), key=lambda r: (r["gap_kind"] == "beside_cross_wall", -r["wall_thickness_mm"]))
    kept: list[dict[str, Any]] = []
    for r in rows:
        if any(_overlap(r["bounds_pdf_pts"], k["bounds_pdf_pts"], share=0.5) for k in kept):
            continue
        kept.append(r)
    used: set = set()
    openings = []
    for r in sorted(kept, key=lambda r: (r["bounds_pdf_pts"][1], r["bounds_pdf_pts"][0])):
        tag_kind, tag = _tag_near(words, r["bounds_pdf_pts"], max(1200.0 / mm_per_pt, 2 * (r["gap_width_mm"] / mm_per_pt)), used, beside_pt=TAG_BESIDE_WALL_MM / mm_per_pt)
        cat = _category(r["gap_kind"], tag_kind)
        openings.append(dict(
            r, kind="wall_gap_" + r["gap_kind"], opening_category=cat, detector="wall_band_gap",
            label=tag, measured_opening_width_mm=r["gap_width_mm"],
            width_basis="jamb_to_jamb_drawn_gap", physical_opening_authenticated=False,
            tag_bound=tag is not None,
        ))
    for k, o in enumerate(openings, 1):
        o["opening_id"] = f"{id_prefix}-{k:03d}"
    return dict(base, status="CANDIDATE" if openings else "ABSTAINED",
                reason=None if openings else "no_wall_gaps", openings=openings)


def _gaps_up_to_crossing_lines(band, levels, crossing, mm_per_pt: float, covered: float = 0.8):
    """Gaps that stop at the face of a wall standing across the band, at one end or both.

    Where walls meet, one face line runs on past the junction and the other does not, so the opening ends at the
    crossing wall's face rather than at the end of its own wall. Only a drawn window frame makes one an opening.
    """
    if not band:
        return []
    l1, l2 = levels
    faces = sorted(at for at, rows in crossing.items()
                   if sum(b - a for a, b in _merge([(max(a, l1), min(b, l2)) for a, b, _ in rows if b > l1 and a < l2], 0.0))
                   >= covered * (l2 - l1))
    reach, lo, hi = MAX_WALL_MM / mm_per_pt, MIN_GAP_MM / mm_per_pt, MAX_GAP_MM / mm_per_pt
    ends = {*(("end", b) for _a, b in band), *(("start", a) for a, _b in band)}
    left = {f for f in faces if any(kind == "end" and -0.5 <= f - v <= reach for kind, v in ends)}
    right = {f for f in faces if any(kind == "start" and -0.5 <= v - f <= reach for kind, v in ends)}
    thick = [f for f in faces if any(MIN_WALL_MM / mm_per_pt <= abs(f - g) <= reach for g in faces)]
    if not left and not right:
        return []
    out = set()
    for a in left | set(thick):
        for b in right | set(thick):
            if lo <= b - a <= hi and (a in left or b in right) and not any(a + 0.5 < f < b - 0.5 for f in faces):
                out.add((a, b))
    return sorted(out)


def _drawn_window_frame(lines, levels, gap, mm_per_pt: float) -> int:
    """Number of frame lines when a window or sliding door is drawn in the gap, else 0.

    Both sill lines and at least one line of glass between them must fill the gap, and none may run out of it.
    """
    l1, l2 = levels
    g_lo, g_hi = gap
    edge = 130.0 / mm_per_pt
    rows: dict[float, list] = {}
    for level, a, b in lines:
        if a < g_lo - 0.5 or b > g_hi + 0.5:
            return 0
        rows.setdefault(next((k for k in rows if abs(k - level) <= 0.2), level), []).append((a, b))

    def fills(spans) -> bool:
        run = _merge(spans, 60.0 / mm_per_pt)
        return len(run) == 1 and run[0][0] <= g_lo + edge and run[0][1] >= g_hi - edge

    inset = 30.0 / mm_per_pt     # glass stands inside the wall; a screen or shelf edge lies on its face
    glass = {k: v for k, v in rows.items() if l1 + inset < k < l2 - inset}
    sills = [any(abs(k - at) <= 0.4 and fills(v) for k, v in rows.items()) for at in (l1, l2)]
    if not all(sills) or not fills([s for v in glass.values() for s in v] or [(0.0, 0.0)]):
        return 0
    return len(rows)


def _gaps_beside_cross_walls(band, hinges, faces, levels, crossing, mm_per_pt: float):
    """Door-sized spaces between the end of a wall and a wall standing across its line.

    A door hung hard against a cross wall has no wall of its own on that side. The space is only a place a door may
    close: a drawn swing has to confirm it, and without one it is never reported.
    """
    l1, l2 = levels
    sep = l2 - l1

    def covers(rows) -> bool:
        return sum(max(0.0, min(b, l2) - max(a, l1)) for a, b, _ in rows) >= 0.8 * sep

    lo_mm, hi_mm, thin, thick = 450.0, 2700.0, MIN_WALL_MM / mm_per_pt, MAX_WALL_MM / mm_per_pt
    hung = [end for lo, hi in band for end, way in ((hi, 1.0), (lo, -1.0)) if any(-2.0 <= (h - end) * way <= hi_mm / mm_per_pt for h in hinges)]
    reach = hi_mm / mm_per_pt + thick + 0.1                 # no wall further from a hung end than this is looked at below
    walls = sorted(at for at, rows in crossing.items() if any(abs(at - end) <= reach for end in hung) and covers(rows))
    out = []
    for lo, hi in band:
        for end, way in ((hi, 1.0), (lo, -1.0)):
            if not any(-2.0 <= (h - end) * way <= hi_mm / mm_per_pt for h in hinges):
                continue
            for at in walls if way > 0 else reversed(walls):
                gap = (at - end) * way * mm_per_pt
                if gap < lo_mm:
                    continue
                if gap > hi_mm:
                    break
                if not any(thin <= (w - at) * way <= thick for w in walls):
                    continue      # a single line across is not a wall
                g_lo, g_hi = min(end, at), max(end, at)
                if not any(a < g_hi - 0.5 and b > g_lo + 0.5 for a, b in faces):
                    out.append(((g_lo, g_hi), gap))
                break
    return out


def _category(gap_kind: str, tag_kind: str | None) -> str:
    """Opening category from drawn content, refined only by a bound tag."""
    if tag_kind in _CATEGORY_BY_TAG:
        return _CATEGORY_BY_TAG[tag_kind]
    if gap_kind == "cavity_slider":
        return "cavity_slider"
    if gap_kind != "glazed":
        return "open_passage"
    if tag_kind in _SLIDING_TAGS:
        return "sliding_door"
    if tag_kind in _WINDOW_TAGS or tag_kind is None:
        return "window"
    return "door"


LIFT_HALF_MM = 1100.0


def without_lift_cars(openings, words, *, mm_per_pt: float) -> list[dict[str, Any]]:
    """The two lines round a lift car look like glass in a wall. No window looks into a lift, so those beside its name go."""
    lifts = [((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2) for w in words or () if re.fullmatch(r"LIFT(?:[ -]?\d{1,2})?", str(w[4]).strip().upper())]
    reach = LIFT_HALF_MM / mm_per_pt

    def side_of_a_lift(o):
        b = o["bounds_pdf_pts"]
        x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        return o["opening_category"] == "window" and not o.get("label") and any(math.dist((x, y), p) <= reach for p in lifts)

    boxed = [o for o in openings if side_of_a_lift(o)]
    return [o for o in openings if len(boxed) < 3 or not any(o is b for b in boxed)]      # a car has sides all round


BEAM_BAY_MM, LEAST_PIER_MM = 2000.0, 120.0


def _drop_beams_drawn_across_the_floor(found, mm_per_pt: float) -> None:
    """Wide passages end to end in one band with no pier between them are a beam or portal frame drawn over the floor, not a wall."""
    wide = [(key, r) for key, r in found.items() if r["gap_kind"] == "open" and r["gap_width_mm"] >= BEAM_BAY_MM]
    beams = set()
    for i, (key, r) in enumerate(wide):
        for other, q in wide[i + 1:]:
            if r["axis"] != q["axis"]:
                continue
            k = 0 if r["axis"] == "horizontal" else 1
            a, b = r["bounds_pdf_pts"], q["bounds_pdf_pts"]
            pier = (max(a[k], b[k]) - min(a[k + 2], b[k + 2])) * mm_per_pt
            if abs(a[1 - k] - b[1 - k]) <= 0.5 and abs(a[3 - k] - b[3 - k]) <= 0.5 and 0.0 <= pier < LEAST_PIER_MM:
                beams |= {key, other}
    for key in beams:
        del found[key]


def _between_two_crossing_walls(crossing, gap, levels) -> bool:
    """Both ends of the gap are the face of a wall that runs on past it either way: two walls happen to line up across a room.

    A passage has a wall end of its own at one side at least, or its head drawn across it."""
    l1, l2 = levels
    past = l2 - l1
    return all(any(abs(level - end) <= 0.6 and any(a <= l1 - past and b >= l2 + past for a, b in _merge([(a, b) for a, b, _ in rows], 0.6 + past))
                   for level, rows in crossing.items()) for end in gap)


def _jamb_caps(perp_levels: Mapping[float, list], gap: tuple[float, float], band: tuple[float, float]) -> int:
    """Number of gap ends closed by a drawn jamb cap spanning the wall band."""
    sep = band[1] - band[0]
    ends = 0
    for end in gap:
        for lvl, rows in perp_levels.items():
            if abs(lvl - end) > 0.8:
                continue
            cover = sum(max(0.0, min(b, band[1]) - max(a, band[0])) for a, b, _ in rows)
            if cover >= 0.8 * sep:
                ends += 1
                break
    return ends


def _overlap(a, b, share: float = 0.2) -> bool:
    ix = min(a[2], b[2]) - max(a[0], b[0])
    iy = min(a[3], b[3]) - max(a[1], b[1])
    if ix < -0.5 or iy < -0.5:
        return False
    # Degenerate (line) boxes: treat touching as overlap along the long axis.
    la = max(a[2] - a[0], a[3] - a[1])
    lb = max(b[2] - b[0], b[3] - b[1])
    along = max(ix, iy)
    return along >= share * min(la, lb)




DEFAULT_WALL_STROKE_PT = 0.7
MIN_WALL_STROKE_PT = 0.2
MIN_EXTRA_DOORS = 2


def _wall_readings(drawings) -> list[tuple[float, set[int] | None]]:
    """Ways the sheet may draw its walls: each pen weight it uses, and the same on layers the source names as walls."""
    from pb_source_layer_roles import is_source_wall_layer

    segs = [s for s in _axis_segments(drawings, set()) if s[0] >= MIN_WALL_STROKE_PT]
    length: dict[float, float] = defaultdict(float)
    for w, _axis, _level, lo, hi, _idx in segs:
        length[w] += hi - lo
    weights = sorted((w for w in length if length[w] >= 0.01 * sum(length.values())), reverse=True)
    on_layers = {i for i, d in enumerate(drawings) if is_source_wall_layer(str(d.get("layer") or ""))}
    layer_weights = sorted({s[0] for s in segs if s[5] in on_layers}, reverse=True)
    return [(w - 1e-6, None) for w in weights] + [(w - 1e-6, on_layers) for w in layer_weights]


def _in_solid_fill(drawings, axis: int, p: float, q: float, m: float, n: float) -> bool:
    """Whether a dark filled shape covers the middle of the place: that is wall, however its edges look."""
    from shapely.geometry import Point, Polygon

    spots = [((p + (q - p) * k), (m + n) / 2) for k in (0.25, 0.5, 0.75)]
    spots = [s if axis == 0 else s[::-1] for s in spots]
    for d in drawings:
        fill, r = d.get("fill"), d.get("rect")
        if fill is None or max(fill) > 0.75 or r is None or not any(r[0] <= x <= r[2] and r[1] <= y <= r[3] for x, y in spots):
            continue
        ring = [tuple(i[1]) for i in d.get("items") or () if i[0] == "l"]
        if any(i[0] in ("re", "qu") for i in d.get("items") or ()):
            return True
        if len(ring) >= 3 and any(Polygon(ring).buffer(0).contains(Point(s)) for s in spots):
            return True
    return False


def doorways_under_swings(drawings, arcs, *, mm_per_pt: float, taken=()) -> list[dict[str, Any]]:
    """Doorways whose two jambs are drawn, for swings that close across no gap because a line runs over the threshold.

    The closed leaf must reach from one jamb to the other, the same wall must carry on past both jambs (or, at one of
    them, a wall must stand across), and it must not run on through the opening. A swing that fits two ways is left unresolved.
    """
    from pb_residential_swing_door_arcs import FAR_FACE_SHARE

    pt = 1.0 / mm_per_pt
    segs = [(ax, level, lo, hi, w) for w, ax, level, lo, hi, _i in _axis_segments(drawings, set())]     # a jamb can share a path with the leaf or run on from the arc
    out: list[dict[str, Any]] = []
    for arc in arcs:
        fits, corners = [], []
        for end in (arc.start, arc.end):
            dx, dy = end[0] - arc.centre[0], end[1] - arc.centre[1]
            axis = 0 if abs(dx) >= abs(dy) else 1
            if min(abs(dx), abs(dy)) > FAR_FACE_SHARE * arc.radius_pt:
                continue
            h, e = arc.centre[axis], end[axis]
            off = arc.centre[1 - axis]
            lo, hi = min(h, e), max(h, e)
            slack, wide = 75.0 * pt, MAX_WALL_MM * pt
            hinge = 135.0 * pt                    # some symbols set the hinge in from the jamb by the frame and its stop; the latch still meets its own
            lines = [s[1:] for s in segs if s[0] == axis and abs(s[1] - off) <= wide and s[3] > lo - 600.0 * pt and s[2] < hi + 600.0 * pt]
            across = [s[1:4] for s in segs if s[0] != axis and lo - hinge <= s[1] <= hi + hinge and s[2] <= off + slack and s[3] >= off - slack]
            if not across:
                continue
            best = None
            caps: dict[float, list] = {}
            for level, a, b in sorted(across):
                key = next((k for k in caps if abs(k - level) <= _LEVEL_TOL_PT), level)
                caps.setdefault(key, []).append((a, b))
            caps_around: dict[float, list] = {}
            for ax, level, a, b, w in segs:
                if ax != axis and lo - wide - slack <= level <= hi + wide + slack and a <= off + wide and b >= off - wide:
                    caps_around.setdefault((level, w), []).append((a, b))
            jambs = [(k, a, b) for k, spans in caps.items() for a, b in _merge(spans, 0.2) if (b - a) * mm_per_pt >= MIN_WALL_MM - 5.0]
            for p, p0, p1 in jambs:
                for q, q0, q1 in jambs:
                    at_hinge, at_latch = (abs(p - lo), abs(q - hi)) if h <= e else (abs(q - hi), abs(p - lo))
                    if not (at_latch <= slack and at_hinge <= (hinge if (p <= lo + slack and q >= hi - slack) else slack) and q > p):
                        continue
                    if max(p0, q0) > off + slack or min(p1, q1) < off - slack:
                        continue

                    def faces(at):
                        return sorted({round(level, 1) for level, a, b, _w in lines if a <= at <= b})

                    def turns_away(at, way):
                        """Both faces of a wall standing across, one behind the other, from this jamb on."""
                        found = sorted({round(k, 1) for (k, _w), spans in caps_around.items() if -0.5 <= (k - at) * way and (k - at) * way * mm_per_pt <= MAX_WALL_MM
                                        and any(b - a >= 600.0 * pt and a <= off + wide and b >= off - wide for a, b in _merge(spans, 0.2))})
                        return any(MIN_WALL_MM - 5.0 <= (n - m) * mm_per_pt <= MAX_WALL_MM for i, m in enumerate(found) for n in found[i + 1:])

                    in_a_corner = False
                    sides = [faces(p - 40.0 * pt), faces(q + 40.0 * pt)]     # a stub beside a cross wall can be 50 mm
                    pairs = [[(m, n) for m in f for n in f if MIN_WALL_MM - 5.0 <= (n - m) * mm_per_pt <= MAX_WALL_MM
                              and m - slack <= off <= n + slack and m >= max(p0, q0) - 1.0 and n <= min(p1, q1) + 1.0] for f in sides]
                    if not pairs[0] and not pairs[1]:
                        continue
                    if not pairs[0] or not pairs[1]:
                        # Hung hard against a wall standing across: that wall shows both its faces there, and the wall on
                        # the latch side has to run on, so that a bench or cupboard edge is not taken for one.
                        bare = 0 if not pairs[0] else 1
                        at, way = (p, -1.0) if bare == 0 else (q, 1.0)
                        cross = [w for (k, w), spans in caps_around.items()
                                 if MIN_WALL_MM <= (k - at) * way * mm_per_pt <= MAX_WALL_MM
                                 and any(b - a >= 300.0 * pt and a <= off + wide and b >= off - wide for a, b in _merge(spans, 0.2))]
                        far = (q + 250.0 * pt) if bare == 0 else (p - 250.0 * pt)
                        runs = {round(level, 1) for level, a, b, w in lines if a <= far <= b and cross and w >= 0.8 * max(cross)}
                        pairs[bare] = [x for x in pairs[1 - bare] if x[0] in runs and x[1] in runs] if cross else []
                        if cross and not pairs[bare] and turns_away(p, -1.0) and turns_away(q, 1.0):
                            pairs[bare] = list(pairs[1 - bare])            # a door in the corner of two walls: each turns away at its jamb
                            in_a_corner = bool(pairs[bare])
                    shared = [x for x in pairs[0] if any(abs(x[0] - y[0]) <= 0.5 and abs(x[1] - y[1]) <= 0.5 for y in pairs[1])]
                    if not shared:
                        continue
                    m, n = max(shared, key=lambda x: x[1] - x[0])
                    weight = max((w for level, a, b, w in lines if min(abs(level - m), abs(level - n)) <= 0.1
                                  and (a <= p - 40.0 * pt <= b or a <= q + 40.0 * pt <= b)), default=0.0)
                    through = [level for level, a, b, w in lines if w >= 0.8 * weight and m - 0.5 <= level <= n + 0.5
                               and min(b, q) - max(a, p) >= 0.8 * (q - p)]
                    if through and (max(through) - min(through)) * mm_per_pt >= MIN_WALL_MM - 5.0:
                        continue      # both faces run on: that is wall
                    key = abs(p - lo) + abs(q - hi)
                    if in_a_corner:
                        if (q - p) * mm_per_pt - arc.radius_pt * mm_per_pt <= 150.0 and not _in_solid_fill(drawings, axis, p, q, m, n):
                            corners.append((key, axis, p, q, m, n))
                    elif best is None or key < best[0]:
                        best = (key, axis, p, q, m, n)
            if best:
                fits.append(best)
        if not fits and corners and len({(c[1], round(c[2]), round(c[3])) for c in corners}) == 1:
            fits = [min(corners)]                      # taken only where nothing plainer fits the swing
        if len(fits) != 1:
            continue
        _k, axis, p, q, m, n = fits[0]
        box = (p, m, q, n) if axis == 0 else (m, p, n, q)
        if any(_overlap(box, o) for o in [*taken, *(r["bounds_pdf_pts"] for r in out)]):
            continue
        out.append({
            "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
            "gap_width_mm": round((q - p) * mm_per_pt, 1), "wall_thickness_mm": round((n - m) * mm_per_pt, 1),
            "glazing_line_count": 0, "inner_line_intervals_pdf_pts": [], "gap_kind": "between_drawn_jambs",
        })
    return out


_WINDOW_TAG_RE = re.compile(r"WT?\s*-?\s*\d{1,3}[A-Z]?")
_DOOR_TAG_RE = re.compile(r"D[RT]?\s*-?\s*\d{1,3}[A-Z]?")
_SLIDER_TAG_RE = re.compile(r"SG?D\s*-?\s*\d{1,3}[A-Z]?")
FRAME_TO_JAMB_MM = 130.0
WALL_AT_FRAME_MM = 60.0
MIN_WINDOW_MM, MAX_WINDOW_MM = 300.0, 4500.0


THICKEST_USUAL_WALL_MM, SQUARE_FITTING = 330.0, 1.25


def tagged_windows_in_drawn_walls(drawings, *, mm_per_pt: float, words, region_of_interest=None, taken=(), tag_re=None, category="window") -> list[dict[str, Any]]:
    """Windows drawn between two jamb lines in a wall whose faces are not broken there.

    Many offices run a sill or face line straight past a window, so there is no gap to find. Such a window is accepted
    only where everything agrees: a printed window tag beside it, a jamb line across the wall at each end, at least
    three frame lines that start and stop between those jambs, and wall faces carrying on past both jambs.
    """
    if not mm_per_pt or mm_per_pt <= 0:
        return []
    pt = 1.0 / mm_per_pt
    segs = [(ax, level, lo, hi) for _w, ax, level, lo, hi, _i in _axis_segments(drawings, set())]
    for d in drawings:
        if _is_dark(d.get("color")):
            for item in d.get("items") or ():
                if item[0] == "re":
                    x0, y0, x1, y1 = (float(v) for v in tuple(item[1])[:4])
                    segs += [(0, y0, x0, x1), (0, y1, x0, x1), (1, x0, y0, y1), (1, x1, y0, y1)]
    import numpy as np

    table = np.array(segs, dtype=float).reshape(-1, 4)
    best: dict[tuple, tuple] = {}
    for w in words or ():
        text = str(w[4]).strip().upper()
        if not (tag_re or _WINDOW_TAG_RE).fullmatch(text):
            continue
        at = ((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)
        pick = None
        for layers, axis in ((False, 0), (False, 1), (True, 0), (True, 1)):
            if layers and (pick or category != "window"):
                break
            along, off = at[axis], at[1 - axis]
            reach, deep = (MAX_WINDOW_MM + 500.0) * pt, (TAG_AROUND_PLAN_MM + MAX_WALL_MM) * pt
            same, level, lo_at, hi_at = table[:, 0] == axis, table[:, 1], table[:, 2], table[:, 3]
            local = [segs[i] for i in np.flatnonzero(
                (same & (np.abs(level - off) <= deep) & (hi_at > along - reach) & (lo_at < along + reach))
                | (~same & (np.abs(level - along) <= reach) & (hi_at > off - deep) & (lo_at < off + deep)))]
            lines = [s[1:] for s in local if s[0] == axis]
            across: dict[float, list] = {}
            for s in sorted((s for s in local if s[0] != axis), key=lambda s: s[1]):
                key = next((k for k in across if abs(k - s[1]) <= _LEVEL_TOL_PT), s[1])
                across.setdefault(key, []).append((s[2], s[3]))
            jambs = [(k, lo, hi) for k, spans in across.items()
                     for lo, hi in {*map(tuple, _merge(spans, 0.2)), *spans}     # a jamb may run on into a cross wall
                     if MIN_WALL_MM <= (hi - lo) * mm_per_pt <= MAX_WALL_MM + 100.0]
            crossing = []
            if category == "sliding_door":     # one runs from wall to wall more often than a window does
                crossing = [(k, lo, hi) for k, spans in across.items() for lo, hi in _merge(spans, 0.2) if (hi - lo) * mm_per_pt > MAX_WALL_MM + 100.0]
            for p, p0, p1 in jambs:
                if p > along:
                    continue
                for q, q0, q1 in jambs:
                    b0, b1 = max(p0, q0), min(p1, q1)
                    near = 0.0 if b0 <= off <= b1 else min(abs(off - b0), abs(off - b1))
                    if q < along or near > TAG_AROUND_PLAN_MM * pt or (pick and near * mm_per_pt > 100.0 * (pick[0] + 1)):
                        continue
                    count = _frame_between_jambs(lines, jambs, p, q, b0, b1, mm_per_pt, crossing, layers)
                    key = (round(near * mm_per_pt / 100.0), -round(q - p, 1), -(b1 - b0))
                    if count and (pick is None or key < pick[:3]):
                        pick = (*key, axis, p, q, b0, b1, count, lines, jambs)
        if pick is None:
            continue
        _near, _w, _d, axis, p, q, b0, b1, count, lines, jambs = pick
        # The line at one end may be a mullion: take in the lights drawn hard against this one in the same wall.
        # A pier of wall there has only the wall's own lines, the ones also drawn past the window's other end.
        def more_than_wall(a, b, wall_at) -> bool:
            wall = [level for level, lo, hi in lines if lo <= wall_at <= hi]
            extra = {round(level, 1) for level, lo, hi in lines if b0 <= level <= b1 and hi - lo >= 0.8 * (b - a)
                     and a - 0.3 <= lo and hi <= b + 0.3 and all(abs(level - k) > 6.0 * pt for k in wall)}
            return len(extra) >= 2

        first = (p, q)
        grown = True
        while grown:
            grown = False
            for a, a0, a1 in jambs:
                for b, c0, c1 in jambs:
                    joins = abs(a - q) * mm_per_pt <= 60.0 and b > q or abs(b - p) * mm_per_pt <= 60.0 and a < p
                    if joins and (max(b, q) - min(a, p)) * mm_per_pt <= MAX_WINDOW_MM \
                            and more_than_wall(a, b, first[0] - 45.0 * pt if b > q else first[1] + 45.0 * pt) \
                            and _frame_between_jambs(lines, jambs, a, b, max(a0, c0, b0), min(a1, c1, b1), mm_per_pt):
                        p, q, grown = min(a, p), max(b, q), True
        box = (p, b0, q, b1) if axis == 0 else (b0, p, b1, q)
        if region_of_interest is not None:
            cx, cy, m = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2, MAX_WALL_MM * pt
            if not (region_of_interest[0] - m <= cx <= region_of_interest[2] + m and region_of_interest[1] - m <= cy <= region_of_interest[3] + m):
                continue
        key = tuple(round(v) for v in box)
        if key not in best or pick[0] < best[key][0]:
            best[key] = (pick[0], text, axis, box, count)
    out: list[dict[str, Any]] = []
    for _near, text, axis, box, count in sorted(best.values(), key=lambda r: (r[0], r[1])):
        if any(_boxes_meet(box, o) for o in [*taken, *(r["bounds_pdf_pts"] for r in out)]):
            continue
        long, deep = ((box[2 + axis] - box[axis]) * mm_per_pt, (box[3 - axis] - box[1 - axis]) * mm_per_pt)
        if deep > THICKEST_USUAL_WALL_MM and long < SQUARE_FITTING * deep:
            continue                                  # a square this deep is a tub or a sink with its code beside it, not glass in a wall
        out.append({
            "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
            "gap_width_mm": round((box[2 + axis] - box[axis]) * mm_per_pt, 1),
            "wall_thickness_mm": round((box[3 - axis] - box[1 - axis]) * mm_per_pt, 1),
            "glazing_line_count": count, "inner_line_intervals_pdf_pts": [], "gap_kind": "glazed",
            "label": text, "tag_bound": True, "opening_category": category,
            "evidence_basis": f"printed_{'window' if category == 'window' else 'door'}_tag_beside_frame_between_jamb_lines",
        })
    return out


SCAN_TAGS = ((re.compile(r"W\d{1,3}[A-Z]?"), "window"), (re.compile(r"(?:SD|SGD|SL)\d{1,3}[A-Z]?"), "sliding_door"), (re.compile(r"(?:RD|GD)\d{1,3}[A-Z]?"), "garage_door"))
HEAVY_PT, FINER = 0.6, 0.78


def tagged_openings_in_redrawn_walls(drawings, *, mm_per_pt: float, words, region_of_interest, taken=()) -> list[dict[str, Any]]:
    """Windows on a plan that was a picture, where the lines of the glass have run together.

    What a picture still shows is the wall: heavy lines on both faces, a line across it at each end of the window, and between those two lines
    one face or both drawn finer, or not as a line at all. With the window's printed tag beside it, that is the window.
    """
    pt = 1.0 / mm_per_pt
    table = [(w, ax, level, lo, hi) for w, ax, level, lo, hi, _i in _axis_segments(drawings, set())]
    found: dict[tuple, tuple] = {}
    for word in words or ():
        tag = re.sub(r"[\s-]", "", str(word[4]).upper())
        kind = next((k for rule, k in SCAN_TAGS if rule.fullmatch(tag)), None)
        if kind is None:
            continue
        at = ((float(word[0]) + float(word[2])) / 2, (float(word[1]) + float(word[3])) / 2)
        most = MAX_GAP_MM if kind != "window" else MAX_WINDOW_MM
        best = None
        for axis in (0, 1):
            along, off = at[axis], at[1 - axis]
            reach, deep = (most + 500.0) * pt, (TAG_AROUND_PLAN_MM + MAX_WALL_MM) * pt
            faces = [s for s in table if s[1] == axis and abs(s[2] - off) <= deep and s[4] > along - reach and s[3] < along + reach]
            ends = [s for s in table if s[1] != axis and abs(s[2] - along) <= reach and s[0] >= 0.45
                    and MIN_WALL_MM <= (s[4] - s[3]) * mm_per_pt <= MAX_WALL_MM + 100.0 and min(abs(s[3] - off), abs(s[4] - off)) <= deep]

            def pen(level: float, where: float) -> float:
                return max((w for w, _a, lv, lo, hi in faces if abs(lv - level) <= 35.0 * pt and lo - 0.2 <= where <= hi + 0.2), default=0.0)

            for _w, _a, p, p0, p1 in ends:
                if p > along:
                    continue
                for _v, _b, q, q0, q1 in ends:
                    b0, b1 = max(p0, q0), min(p1, q1)
                    wide, thick = (q - p) * mm_per_pt, (b1 - b0) * mm_per_pt
                    if q < along or not MIN_WINDOW_MM <= wide <= most or not MIN_WALL_MM <= thick <= MAX_WALL_MM:
                        continue
                    near = 0.0 if b0 <= off <= b1 else min(abs(off - b0), abs(off - b1))
                    if near > TAG_AROUND_PLAN_MM * pt:
                        continue
                    past = [(pen(b0, x), pen(b1, x)) for x in (p - 130.0 * pt, q + 130.0 * pt)]
                    if min(min(pair) for pair in past) < HEAVY_PT:
                        continue
                    usual = [min(pair[side] for pair in past) for side in (0, 1)]
                    points = [p + (q - p) * k / 25.0 for k in range(1, 25)]
                    open_there = [any(pen(b, x) <= FINER * u for b, u in ((b0, usual[0]), (b1, usual[1]))) for x in points]
                    if sum(open_there) < 0.85 * len(points):
                        continue
                    key = (round(near * mm_per_pt / 150.0), -round(q - p, 1))
                    if best is None or key < best[0]:
                        best = (key, axis, (p, b0, q, b1) if axis == 0 else (b0, p, b1, q), sum(pen(b, (p + q) / 2) > 0 for b in (b0, b1)))
        if best is not None and (region_of_interest is None or _centre_inside(best[2], region_of_interest, MAX_WALL_MM * pt)):
            spot = tuple(round(v) for v in best[2])
            if spot not in found or best[0] < found[spot][0]:
                found[spot] = (best[0], tag, kind, best[1], best[2], best[3])
    out: list[dict[str, Any]] = []
    for _key, tag, kind, axis, box, lines in sorted(found.values(), key=lambda r: (r[0], r[1])):
        if any(_boxes_meet(box, o) for o in [*taken, *(r["bounds_pdf_pts"] for r in out)]):
            continue
        out.append({
            "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
            "gap_width_mm": round((box[2 + axis] - box[axis]) * mm_per_pt, 1), "wall_thickness_mm": round((box[3 - axis] - box[1 - axis]) * mm_per_pt, 1),
            "glazing_line_count": lines, "inner_line_intervals_pdf_pts": [], "gap_kind": "glazed" if kind != "garage_door" else "wide_doorway",
            "label": tag, "tag_bound": True, "opening_category": kind, "evidence_basis": "printed_tag_beside_a_break_in_the_wall_of_a_picture",
        })
    return out


WALL_LAYERS_CUT = 2


def _frame_between_jambs(lines, jambs, p: float, q: float, b0: float, b1: float, mm_per_pt: float, crossing=(), layers: bool = False) -> int:
    """Number of frame lines between the jambs at p and q across the wall band b0..b1, or 0 when this is no window.

    ``crossing`` are the long lines across it: at one of its ends the frame may stop against such a wall instead of in its own.
    """
    pt = 1.0 / mm_per_pt
    if not MIN_WINDOW_MM <= (q - p) * mm_per_pt <= MAX_WINDOW_MM or (b1 - b0) * mm_per_pt < MIN_WALL_MM - 5.0:
        return 0
    inside: dict[float, list] = {}
    past: list[list[float]] = [[], []]
    for level, lo, hi in lines:
        if not b0 - 200.0 * pt <= level <= b1 + 200.0 * pt:
            continue
        for side, point in enumerate((p - 45.0 * pt, q + 45.0 * pt)):
            if lo <= point <= hi:
                past[side].append(level)
        if b0 - 0.3 <= level <= b1 + 0.3 and hi > p + 0.3 and lo < q - 0.3:
            key = next((k for k in inside if abs(k - level) <= 6.0 * pt), level)
            inside.setdefault(key, []).append((lo, hi))
    ends = [bool(side) and (max(side) - min(side)) * mm_per_pt >= MIN_WALL_MM - 5.0 for side in past]
    for k, at in enumerate((p, q)):
        if not ends[k] and ends[1 - k]:
            ends[k] = any(abs(x - at) <= WALL_AT_FRAME_MM * pt and lo <= b0 + 0.3 * (b1 - b0) and hi >= b1 - 0.3 * (b1 - b0) for x, lo, hi in crossing)
    if not all(ends):
        return 0
    reach = FRAME_TO_JAMB_MM * pt
    merged = {level: _merge(spans, 60.0 * pt) for level, spans in inside.items()}
    merged = {level: runs for level, runs in merged.items() if runs[0][0] >= p - 0.3 and runs[-1][1] <= q + 0.3}
    full = sum(len(r) == 1 and r[0][0] <= p + reach and r[0][1] >= q - reach for r in merged.values())
    if layers:
        # the layers of the wall stop at one jamb and start again at the other, with glass between: only the outer face runs past
        near = 0.6
        stops = {round(level, 1) for level, lo, hi in lines if b0 + 0.3 < level < b1 - 0.3 and abs(hi - p) <= near and hi - lo >= 60.0 * pt}
        starts = {round(level, 1) for level, lo, hi in lines if b0 + 0.3 < level < b1 - 0.3 and abs(lo - q) <= near and hi - lo >= 60.0 * pt}
        return len(merged) if full >= 1 and len(stops & starts) >= WALL_LAYERS_CUT and not any(
            p + reach < k < q - reach and min(hi, b1) - max(lo, b0) >= 0.5 * (b1 - b0) for k, lo, hi in jambs) else 0
    if full < 2 or len(merged) < 3 or (max(merged) - min(merged)) * mm_per_pt < 15.0:
        return 0
    if full >= 3:
        return len(merged)
    # Two sashes may sit on different lines, so the third line is counted along the opening. A line right across the
    # wall in between is another jamb: that is two windows and the wall between them, not one.
    if any(p + reach < k < q - reach and min(hi, b1) - max(lo, b0) >= 0.8 * (b1 - b0) for k, lo, hi in jambs):
        return 0
    points = [p + reach + (q - p - 2 * reach) * k / 40.0 for k in range(41)]
    met = sum(sum(any(lo <= x <= hi for lo, hi in runs) for runs in merged.values()) >= 3 for x in points)
    return len(merged) if met >= 38 else 0


SIZE_TO_TAG_PT = 25.0
SAME_GAP_PT = 0.5
DOOR_GAP_OVER_MM = 160.0    # a door set in a frame both sides, taken only when no closer gap is by its tag
PIER_FACES_WALL = 0.6
LAYERS_APART_MM = 100.0    # the cavity between two layers of one wall
MAX_PIER_MM = 600.0         # the short wall left between two openings at a corner
_TYPE_TAG_RE = re.compile(r"[WD]T\s*-?\s*\d")   # WT02, DT05: a type, printed at each window or door of it
FEWEST_TYPED = 3
GAP_OVER_PRINTED_MM = (-15.0, 90.0)     # a door's gap takes in its frame


def tagged_gaps_in_solid_walls(solid_walls, *, mm_per_pt: float, words, taken=(), scheduled_widths: Mapping[str, float] | None = None, sized_at_tag=()) -> list[dict[str, Any]]:
    """Openings in walls drawn as solid fill: two wall ends facing each other, as far apart as the width printed with the tag beside them.

    ``scheduled_widths`` are the widths the set's own schedule gives its tags, for plans that print the tag alone.
    The tags in ``sized_at_tag`` have their own size printed beside them, so one may stand past the end of its window or further off:
    the only gap of that width there is still its own.
    """
    from shapely.geometry import box as shapely_box

    from pb_residential_opening_heights import _stacked_sizes

    if not mm_per_pt or mm_per_pt <= 0 or not solid_walls:
        return []
    mm = mm_per_pt
    tags = [(str(w[4]).strip().upper(), tuple(float(v) for v in w[:4])) for w in words or ()]
    tags = [(t, b) for t, b in tags if _WINDOW_TAG_RE.fullmatch(t) or _DOOR_TAG_RE.fullmatch(t)]
    if not tags:
        return []

    def apart(a, b) -> float:
        return math.hypot(max(a[0] - b[2], b[0] - a[2], 0.0), max(a[1] - b[3], b[1] - a[3], 0.0))

    ends: tuple[list, list] = ([], [])                             # (place along the wall, band across it) of each wall end
    faces: tuple[list, list] = ([], [])                            # and of each longer side: a wall that runs across
    for wall in solid_walls:
        shape = wall.simplify(0.02)
        for (x0, y0), (x1, y1) in pairwise(shape.exterior.coords):
            if MIN_WALL_MM <= math.hypot(x1 - x0, y1 - y0) * mm <= MAX_WALL_MM:
                if abs(x1 - x0) <= _AXIS_TOL_PT:
                    ends[0].append((x0, min(y0, y1), max(y0, y1)))
                elif abs(y1 - y0) <= _AXIS_TOL_PT:
                    ends[1].append((y0, min(x0, x1), max(x0, x1)))
        for ring in (shape.exterior, *shape.interiors):
            for (x0, y0), (x1, y1) in pairwise(ring.coords):
                if math.hypot(x1 - x0, y1 - y0) * mm > MAX_WALL_MM:
                    if abs(x1 - x0) <= _AXIS_TOL_PT:
                        faces[0].append((x0, min(y0, y1), max(y0, y1)))
                    elif abs(y1 - y0) <= _AXIS_TOL_PT:
                        faces[1].append((y0, min(x0, x1), max(x0, x1)))

    def in_a_corner(width: float, at, over: float = GAP_OVER_PRINTED_MM[1]) -> list[tuple]:
        """The gap from a wall's end to the side of the wall it runs into: an opening hard up against a corner."""
        rows = []
        for axis in (0, 1):
            along, off = (at[axis] + at[axis + 2]) / 2, (at[1 - axis] + at[3 - axis]) / 2
            piers = [v for v in faces[axis] if (v[2] - v[1]) * mm <= MAX_PIER_MM]
            for e, a0, a1 in [*ends[axis], *piers]:
                if max(a0 - off, off - a1, 0.0) * mm > TAG_BESIDE_WALL_MM:
                    continue
                for f, b0, b1 in [*faces[axis], *ends[axis]]:
                    p, q = min(e, f), max(e, f)
                    if p < along < q and GAP_OVER_PRINTED_MM[0] <= (q - p) * mm - width <= over:
                        c0, c1 = max(a0, b0), min(a1, b1)      # a thin pier may stand a little proud of the wall it faces
                        if c1 - c0 < max(PIER_FACES_WALL * (a1 - a0), MIN_WALL_MM / mm):
                            continue
                        gap = (p, c0, q, c1) if axis == 0 else (c0, p, c1, q)
                        inside = (p + 1.0, c0 + 0.5, q - 1.0, c1 - 0.5) if axis == 0 else (c0 + 0.5, p + 1.0, c1 - 0.5, q - 1.0)
                        if not any(w.intersects(shapely_box(*inside)) for w in solid_walls):
                            rows.append((max(a0 - off, off - a1, 0.0), axis, gap))
        return rows

    out: list[dict[str, Any]] = []
    wanted = []
    for sizes, box in _stacked_sizes(words):
        near = sorted((apart(box, b), t, b) for t, b in tags)
        if near[0][0] > SIZE_TO_TAG_PT or (len(near) > 1 and near[1][1] != near[0][1] and near[1][0] < near[0][0] + 3.0):
            continue
        wanted.append((sizes[0], near[0][1], near[0][2], True))
    sized = {at for _w, _t, at, _p in wanted}
    wanted += [(scheduled_widths[key], t, b, False) for t, b in tags if b not in sized and (key := re.sub(r"[\s-]", "", t)) in (scheduled_widths or {})]
    def between_ends(width: float, at, over: float = GAP_OVER_PRINTED_MM[1], slip: float = 0.0, reach: float = TAG_BESIDE_WALL_MM) -> list[tuple]:
        """The gaps between two wall ends that face each other, as wide as the opening."""
        found = []
        for axis in (0, 1):
            along, off = (at[axis] + at[axis + 2]) / 2, (at[1 - axis] + at[3 - axis]) / 2
            for p, a0, a1 in ends[axis]:
                for q, b0, b1 in ends[axis]:
                    if not (p - slip < along < q + slip and GAP_OVER_PRINTED_MM[0] <= (q - p) * mm - width <= over):
                        continue
                    if abs(a0 - b0) * mm > 30.0 or abs(a1 - b1) * mm > 30.0:
                        continue
                    away = max(a0 - off, off - a1, 0.0)
                    gap = (p, a0, q, a1) if axis == 0 else (a0, p, a1, q)
                    inside = (gap[0] + 1.0, gap[1] + 0.5, gap[2] - 1.0, gap[3] - 0.5) if axis == 0 else (gap[0] + 0.5, gap[1] + 1.0, gap[2] - 0.5, gap[3] - 1.0)
                    if away * mm <= reach and not any(w.intersects(shapely_box(*inside)) for w in solid_walls):
                        found.append((away, axis, gap))
        return found

    for width, tag, at, printed in wanted:
        found = between_ends(width, at) or in_a_corner(width, at)
        if not found and _DOOR_TAG_RE.fullmatch(tag):
            found = between_ends(width, at, DOOR_GAP_OVER_MM) or in_a_corner(width, at, DOOR_GAP_OVER_MM)
        if not found and tag in sized_at_tag:
            found = between_ends(width, at, slip=TAG_PAST_THE_END_MM / mm, reach=SIZED_TAG_REACH_MM)
        if not found:
            continue
        # a wall drawn in layers has the one gap in each of them: the face by the tag is taken. Two places settle nothing.
        _away, axis, gap = min(found)
        if any(f[1] != axis or abs(f[2][axis] - gap[axis]) > SAME_GAP_PT or abs(f[2][axis + 2] - gap[axis + 2]) > SAME_GAP_PT
               or max(f[2][1 - axis], gap[1 - axis]) - min(f[2][3 - axis], gap[3 - axis]) > max(SAME_GAP_PT, LAYERS_APART_MM / mm) for f in found):
            continue
        if any(_boxes_meet(gap, b) and not _corner_to_corner(gap, b) for b in [*taken, *(o["bounds_pdf_pts"] for o in out)]):
            continue
        window = _WINDOW_TAG_RE.fullmatch(tag) is not None
        out.append({
            "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in gap],
            "gap_width_mm": round((gap[2 + axis] - gap[axis]) * mm, 1), "wall_thickness_mm": round((gap[3 - axis] - gap[1 - axis]) * mm, 1),
            "glazing_line_count": 0, "inner_line_intervals_pdf_pts": [], "gap_kind": "glazed" if window else "printed_width",
            "label": tag, "tag_bound": True, "width_mm": width, "printed_width_mm": width,
            "opening_category": "window" if window else "sliding_door" if width > 1300.0 else "door",
            "evidence_basis": "gap_in_solid_wall_as_wide_as_the_size_printed_with_its_tag" if printed else "gap_in_solid_wall_as_wide_as_its_tag_is_scheduled",
        })
    return out


RETAINING_WALL_MM, LEAST_RETAINING_RUN = 700.0, 6.0


def _is_a_retaining_wall(shape, mm_per_pt: float) -> bool:
    """A straight solid strip thicker than a house wall and many times as long as it is thick: a basement's outer wall."""
    x0, y0, x1, y1 = shape.bounds
    thick, run = sorted((x1 - x0, y1 - y0))
    return thick * mm_per_pt <= RETAINING_WALL_MM and run >= LEAST_RETAINING_RUN * thick and shape.area >= 0.98 * thick * run


@once_per_drawing
def walls_as_painted(drawings, *, mm_per_pt: float) -> list[Any]:
    """The dark fills as they show on the sheet: a later white shape laid over one, as a window or doorway is, is cut out of it."""
    from shapely import STRtree
    from shapely.geometry import Polygon
    from shapely.geometry import box as shapely_box
    from shapely.ops import unary_union

    dark, light = [], []
    for i, d in enumerate(drawings):
        fill = d.get("fill")
        if fill is None or d.get("rect") is None or len(d.get("items") or ()) > 60:
            continue
        white = min(fill) >= 0.98
        if not white and not _is_dark(fill):
            continue
        pts: list[tuple[float, float]] = []
        for it in d["items"]:
            if it[0] == "l":
                pts += [(float(q[0]), float(q[1])) for q in (it[1], it[2]) if not pts or pts[-1] != (float(q[0]), float(q[1]))]
            elif it[0] == "re" and len(d["items"]) == 1:
                pts = list(shapely_box(*(float(v) for v in tuple(it[1])[:4])).exterior.coords)
            else:
                pts = []
                break
        if len(pts) < 3:
            continue
        shape = Polygon(pts)
        shape = shape if shape.is_valid else shape.buffer(0)
        if shape.is_empty or shape.area <= 0:
            continue
        if white:
            light.append((i, shape))
        elif 2.0 * shape.area / shape.length * mm_per_pt <= MAX_WALL_MM or _is_a_retaining_wall(shape, mm_per_pt):
            dark.append((i, shape))
    if not dark:
        return []
    tree = STRtree([s for _i, s in light])
    out = []
    for i, shape in dark:
        over = [light[k][1] for k in tree.query(shape) if light[k][0] > i]
        out.append(shape.difference(unary_union(over)) if over else shape)
    seen = unary_union([g for g in out if not g.is_empty])
    return [g for g in (getattr(seen, "geoms", None) or [seen]) if g.geom_type == "Polygon" and g.area > 0]


BACKED_MM, BACKED_SHARE = 100.0, 0.85


def backed_by_solid_wall(bounds, walls, mm_per_pt: float) -> bool:
    """Solid wall painted along the whole length of a would-be window, on either side: a bench, a stair or a wall's own cavity, not glass."""
    from shapely.geometry import box as shapely_box

    x0, y0, x1, y1 = (float(v) for v in bounds)
    k = BACKED_MM / mm_per_pt
    sides = ((x0, y0 - k, x1, y0), (x0, y1, x1, y1 + k)) if x1 - x0 >= y1 - y0 else ((x0 - k, y0, x0, y1), (x1, y0, x1 + k, y1))
    for side in map(lambda b: shapely_box(*b), sides):
        if side.area > 0 and sum(side.intersection(w).area for w in walls if w.intersects(side)) >= BACKED_SHARE * side.area:
            return True
    return False


FRAME_DEPTH_MM = (40.0, 200.0)     # a stair's treads are further apart
GLAZED_FRAME_DEPTH_MM = 270.0      # with the glass drawn between them, as deep as the wall
FRAME_THIN_SHARE = 0.6
WALL_DEPTH_MM = 400.0
GLASS_SHARE = 0.7
GLASS_IN_MM = 30.0                  # a line closer to the wall's face is a screen on it


LEAF_ACROSS_MM = 55.0


def _joined_over_a_leaf(spans, level: float, crossing, mm_per_pt: float) -> list[tuple[float, float]]:
    """A frame line stops where the open leaf passes over it: the two parts are one line when both edges of the leaf are drawn at the break."""
    places = [c[0] for c in crossing]

    def edge(at: float) -> bool:
        return any(c[1] <= level + 0.1 and c[2] >= level - 0.1 for c in crossing[bisect_left(places, at - 0.15):bisect_right(places, at + 0.15)])

    out: list[tuple[float, float]] = []
    for a, b in spans:
        if out and 0 < (a - out[-1][1]) * mm_per_pt <= LEAF_ACROSS_MM and edge(out[-1][1]) and edge(a):
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def frames_between_heavy_walls(drawings, *, mm_per_pt: float, wall_stroke_pt: float, exclude_paths=(), taken=()) -> list[dict[str, Any]]:
    """Glass drawn between walls that do not end square to each other: at a corner, or between two fins.

    The frame is two thin lines with the same two ends. At both ends a heavy wall line stands across it, and beside at least one
    end a heavy wall face carries on in line with the frame. Nothing heavy runs along inside it."""
    pt = 1.0 / mm_per_pt
    heavy: dict[int, list] = {0: [], 1: []}
    thin: dict[int, dict[float, list]] = {0: {}, 1: {}}
    every_line = _axis_segments(drawings, set())            # the leaf itself is among the paths left out
    left_out = set(exclude_paths)
    for w, ax, level, lo, hi, i in every_line:
        if i in left_out:
            continue
        if w >= 0.97 * wall_stroke_pt:
            heavy[ax].append((level, lo, hi))
        elif w <= FRAME_THIN_SHARE * wall_stroke_pt:
            thin[ax].setdefault(round(level, 2), []).append((lo, hi))
    out: list[dict[str, Any]] = []
    for axis in (0, 1):
        across = sorted(heavy[1 - axis])
        places = [c[0] for c in across]
        along = sorted(heavy[axis])
        levels = [a[0] for a in along]
        leaf_edges = sorted((level, a, b) for w, ax, level, a, b, _i in every_line if ax != axis and w <= FRAME_THIN_SHARE * wall_stroke_pt)
        runs = sorted((level, a, b) for level, spans in thin[axis].items() for a, b in _joined_over_a_leaf(_merge(spans, 0.3), level, leaf_edges, mm_per_pt)
                      if MIN_GAP_MM * 1.5 <= (b - a) * mm_per_pt <= MAX_GAP_MM)
        starts = [r[0] for r in runs]
        thin_levels = sorted(thin[axis])
        reach = FRAME_TO_JAMB_MM * pt

        def jamb(end: float, way: int, m: float, n: float):
            lo, hi = (end - 0.5, end + reach) if way > 0 else (end - reach, end + 0.5)
            near = [c for c in across[bisect_left(places, lo):bisect_right(places, hi)] if c[1] <= m + 0.5 and c[2] >= n - 0.5]
            return min((c[0] for c in near), key=lambda x: abs(x - end), default=None)

        found = []
        for k, (m, a, b) in enumerate(runs):
            for n, c, d in runs[bisect_left(starts, m + FRAME_DEPTH_MM[0] * pt):bisect_right(starts, m + GLAZED_FRAME_DEPTH_MM * pt)]:
                if abs(a - c) > 0.6 or abs(b - d) > 0.6:
                    continue
                p, q = jamb(min(a, c), -1, m, n), jamb(max(b, d), 1, m, n)
                if p is None or q is None or q <= p:
                    continue
                glass = _merge([span for lv in thin_levels[bisect_left(thin_levels, m + GLASS_IN_MM * pt):bisect_right(thin_levels, n - GLASS_IN_MM * pt)] for span in thin[axis][lv]], 0.3)
                post = DOOR_FRAME_MM * pt                      # the glass lines stop at each post of the frame
                panes = _merge([(max(g, p) - post / 2, min(h, q) + post / 2) for g, h in glass if min(h, q) > max(g, p)], 0.3)
                panes = [(p if g - p <= post / 2 else g, q if q - h <= post / 2 else h) for g, h in panes]
                glass = sum(min(h, q) - max(g, p) for g, h in glass if min(h, q) > max(g, p)) >= GLASS_SHARE * (q - p)
                if not glass and (n - m) > FRAME_DEPTH_MM[1] * pt:
                    continue
                beside = along[bisect_left(levels, m - 25.0 * pt):bisect_right(levels, n + 25.0 * pt)]
                if any(min(h, q) - max(g, p) > 0.2 * (q - p) for _l, g, h in beside):
                    continue
                on = [any(g <= at + 0.5 and h >= at - 0.5 and h - g >= 60.0 * pt and (g < p - 40.0 * pt if way < 0 else h > q + 40.0 * pt) for _l, g, h in beside)
                      for at, way in ((p, -1), (q, 1))]
                # a wall whose other face also stops here is thicker than these two lines: they are a screen or one side of a window
                wide = along[bisect_left(levels, n - WALL_DEPTH_MM * pt):bisect_right(levels, m + WALL_DEPTH_MM * pt)]
                if not glass and any((lv < m - 25.0 * pt or lv > n + 25.0 * pt) and min(abs(h - p), abs(g - q)) <= 0.5 and h - g >= 60.0 * pt and
                       any(min(abs(c[0] - p), abs(c[0] - q)) <= 0.5 and abs(min(m, lv) - c[1]) <= 0.5 and abs(max(n, lv) - c[2]) <= 0.5 for c in across)
                       for lv, g, h in wide):
                    continue
                if any(on):
                    found.append((n - m, (p, m, q, n) if axis == 0 else (m, p, n, q), panes if glass else []))
        for _depth, box, panes in sorted(found, reverse=True):
            if any(min(box[2], o[2]) - max(box[0], o[0]) > 0.3 and min(box[3], o[3]) - max(box[1], o[1]) > 0.3
                   for o in [*taken, *(r["bounds_pdf_pts"] for r in out)]):
                continue      # one that only touches it stands round the corner
            out.append({
                "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
                "gap_width_mm": round((box[2 + axis] - box[axis]) * mm_per_pt, 1),
                "wall_thickness_mm": round((box[3 - axis] - box[1 - axis]) * mm_per_pt, 1),
                "glazing_line_count": 2, "inner_line_intervals_pdf_pts": [[round(v, 3) for v in pane] for pane in panes], "gap_kind": "glazed",
            })
    return out


POCKET_WALL_SHARE = 0.4          # the wall may step out part way along the leaf
LEAF_PAST_THE_WALL_MM = (5.0, 200.0)


def sliders_out_of_a_pocket(drawings, *, mm_per_pt: float, wall_stroke_pt: float, exclude_paths=(), taken=()) -> list[dict[str, Any]]:
    """Sliding doors drawn open: a leaf inside a wall, its end just past the wall's end, that shuts against a wall standing across.

    A wall face runs along both sides of the leaf. From the wall's end to the first heavy line across its way is the leaf's own length,
    and nothing heavy runs along inside that space."""
    pt = 1.0 / mm_per_pt
    segs = _axis_segments(drawings, set(exclude_paths))
    heavy: dict[int, list] = {0: [], 1: []}
    for w, ax, level, lo, hi, _i in segs:
        if w >= 0.97 * wall_stroke_pt:
            heavy[ax].append((level, lo, hi))
    leaves = _leaf_boxes([(ax, level, lo, hi) for w, ax, level, lo, hi, _i in segs if w <= FRAME_THIN_SHARE * wall_stroke_pt], mm_per_pt)
    out: list[dict[str, Any]] = []
    for ax, l1, l2, a, b in leaves:
        mid, length = (l1 + l2) / 2, b - a

        def wall_beside(levels) -> tuple[float, list] | None:
            """The nearest face on one side of the leaf, when it covers most of its length."""
            for level in levels:
                spans = _merge([(g, h) for lv, g, h in heavy[ax] if abs(lv - level) <= 0.4], 0.3)
                if sum(max(0.0, min(h, b) - max(g, a)) for g, h in spans) >= POCKET_WALL_SHARE * length:
                    return level, spans
            return None

        reach = MAX_WALL_MM * pt
        below = wall_beside(sorted({lv for lv, _g, _h in heavy[ax] if mid - reach <= lv <= l1 + 0.2}, reverse=True))
        above = wall_beside(sorted({lv for lv, _g, _h in heavy[ax] if l2 - 0.2 <= lv <= mid + reach}))
        if not below or not above or not MIN_WALL_MM <= (above[0] - below[0]) * mm_per_pt <= MAX_WALL_MM:
            continue
        m, n = below[0], above[0]
        for tip, way in ((b, 1.0), (a, -1.0)):
            stops = [max((h if way > 0 else -g) for g, h in spans if (g if way > 0 else -h) < tip * way) for _lv, spans in (below, above)
                     if any((g if way > 0 else -h) < tip * way for g, h in spans)]
            if len(stops) < 2:
                continue
            mouth = max(stops) * way
            if not LEAF_PAST_THE_WALL_MM[0] <= (tip - mouth) * way * mm_per_pt <= LEAF_PAST_THE_WALL_MM[1]:
                continue
            far = min(((lv - mouth) * way for lv, g, h in heavy[1 - ax]
                       if (lv - tip) * way > 0 and min(h, n) - max(g, m) >= 0.5 * (n - m)), default=None)
            if far is None or abs(far - length) * mm_per_pt > LEAF_TO_OPENING_MM:
                continue
            g_lo, g_hi = sorted((mouth, mouth + far * way))
            if any(m - 0.4 <= lv <= n + 0.4 and min(h, g_hi) - max(g, g_lo) > 0.2 * (g_hi - g_lo) for lv, g, h in heavy[ax]):
                continue
            box = (g_lo, m, g_hi, n) if ax == 0 else (m, g_lo, n, g_hi)
            if any(_boxes_meet(box, o) and not _corner_to_corner(box, o) for o in [*taken, *(r["bounds_pdf_pts"] for r in out)]):
                continue
            out.append({
                "axis": "horizontal" if ax == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
                "gap_width_mm": round((g_hi - g_lo) * mm_per_pt, 1), "wall_thickness_mm": round((n - m) * mm_per_pt, 1),
                "glazing_line_count": 0, "inner_line_intervals_pdf_pts": [], "gap_kind": "cavity_slider",
            })
    return out


def windows_cut_into_solid_walls(drawings, *, mm_per_pt: float, taken=()) -> list[dict[str, Any]]:
    """Windows drawn as a white strip over part of the depth of a solid dark wall, with their frame lines along it.

    The dark fill runs on behind the window, so there is no gap in it to find. The strip must lie in the wall, the wall must
    run on past both its ends, and at least two lines must run the length of the strip, with a line across it at an end.
    A strip painted over the wall's whole depth is a window too when its glass is a line down the middle of it.
    """
    if not mm_per_pt or mm_per_pt <= 0:
        return []
    mm = mm_per_pt
    walls, strips = [], []
    for i, d in enumerate(drawings):
        box, fill = d.get("rect"), d.get("fill")
        if fill is not None and box is not None:
            x0, y0, x1, y1 = (float(v) for v in tuple(box)[:4])
            for axis, (lo, hi, b0, b1) in enumerate(((x0, x1, y0, y1), (y0, y1, x0, x1))):
                deep, run = (b1 - b0) * mm, (hi - lo) * mm
                if run < 2.0 * deep or len(d.get("items") or ()) > 5:
                    continue
                if _is_dark(fill) and MIN_WALL_MM - 5.0 <= deep <= MAX_WALL_MM:
                    walls.append((i, axis, lo, hi, b0, b1))
                elif min(fill) >= 0.98 and 40.0 <= deep <= MAX_WALL_MM and MIN_WINDOW_MM <= run <= MAX_WINDOW_MM:
                    strips.append((i, axis, lo, hi, b0, b1))
    if not walls or not strips:
        return []
    lines = _axis_segments(drawings, set())
    edge, out = 25.0 / mm, []
    for i, axis, lo, hi, b0, b1 in strips:
        for w, w_axis, w_lo, w_hi, c0, c1 in walls:
            if w > i or w_axis != axis or w_lo > lo - 45.0 / mm or w_hi < hi + 45.0 / mm or min(b1, c1) - max(b0, c0) < 0.6 * (b1 - b0):
                continue
            if b1 - b0 > 0.9 * (c1 - c0) or min(b0 - c0, c1 - b1) > edge:      # all of the wall, or a strip down its middle
                continue
            along = {round(level, 1) for _t, ax, level, p, q, _i in lines if ax == axis and b0 - 0.3 <= level <= b1 + 0.3
                     and p >= lo - 0.3 and q <= hi + 0.3 and q - p >= 0.9 * (hi - lo)}
            capped = any(ax != axis and min(abs(level - lo), abs(level - hi)) <= 0.3 and p <= b0 + 0.3 and q >= b1 - 0.3
                         for _t, ax, level, p, q, _i in lines)
            # a window has its frame drawn inside the strip; a niche in a shower wall is the strip's outline alone
            framed = any(ax == axis and b0 - 0.3 <= level <= b1 + 0.3 and lo + 15.0 / mm <= p and q <= hi - 15.0 / mm and q - p >= 0.85 * (hi - lo)
                         for _t, ax, level, p, q, _i in lines)
            box = (lo, c0, hi, c1) if axis == 0 else (c0, lo, c1, hi)
            if len(along) < 2 or not capped or not framed or any(_boxes_meet(box, t) for t in [*taken, *(o["bounds_pdf_pts"] for o in out)]):
                continue
            out.append({
                "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
                "gap_width_mm": round((hi - lo) * mm, 1), "wall_thickness_mm": round((c1 - c0) * mm, 1),
                "glazing_line_count": len(along), "inner_line_intervals_pdf_pts": [], "gap_kind": "glazed",
                "evidence_basis": "white_strip_with_frame_lines_cut_into_a_solid_wall",
            })
            break
        else:
            same = [(w_lo, w_hi) for w, w_axis, w_lo, w_hi, c0, c1 in walls if w < i and w_axis == axis and abs(c0 - b0) <= 0.8 and abs(c1 - b1) <= 0.8]
            runs_on = any(p <= lo - 45.0 / mm and q >= lo for p, q in same) and any(q >= hi + 45.0 / mm and p <= hi for p, q in same)
            third = (b1 - b0) / 3.0
            glass = any(ax == axis and b0 + third <= level <= b1 - third and p <= lo + 0.5 and q >= hi - 0.5 and q - p <= (hi - lo) + 1.5
                        for _t, ax, level, p, q, _i in lines)
            box = (lo, b0, hi, b1) if axis == 0 else (b0, lo, b1, hi)
            if drawings[i].get("color") is not None and runs_on and glass and not any(_boxes_meet(box, t) for t in [*taken, *(o["bounds_pdf_pts"] for o in out)]):
                out.append({
                    "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
                    "gap_width_mm": round((hi - lo) * mm, 1), "wall_thickness_mm": round((b1 - b0) * mm, 1),
                    "glazing_line_count": 1, "inner_line_intervals_pdf_pts": [], "gap_kind": "glazed",
                    "evidence_basis": "white_strip_over_a_solid_wall_with_its_glass_down_the_middle",
                })
    return out


def _lines_of_any_ink(drawings, exclude: set[int]) -> list[tuple[int, float, float, float]]:
    """(axis, level, lo, hi) of every straight line and box edge that shows on the paper: frames and glass are often drawn grey."""
    out = []
    for idx, d in enumerate(drawings):
        color = d.get("color")
        if idx in exclude or color is None or not len(color) or min(float(c) for c in color) > 0.9:
            continue
        for item in d.get("items") or ():
            if item[0] == "l":
                pts = [_xy(item[1]), _xy(item[2])]
            elif item[0] == "re":
                r = item[1]
                pts = [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1), (r.x0, r.y0)]
            elif item[0] == "qu":
                q = item[1]
                pts = [_xy(v) for v in (q.ul, q.ur, q.lr, q.ll, q.ul)]
            else:
                continue
            for (x0, y0), (x1, y1) in pairwise(pts):
                if abs(y1 - y0) <= _AXIS_TOL_PT and abs(x1 - x0) > 0.3:
                    out.append((0, (y0 + y1) / 2, min(x0, x1), max(x0, x1)))
                elif abs(x1 - x0) <= _AXIS_TOL_PT and abs(y1 - y0) > 0.3:
                    out.append((1, (x0 + x1) / 2, min(y0, y1), max(y0, y1)))
    return out


LEAF_WALL_MM = 200.0
LEAF_WIDTHS_MM = (600.0, 1300.0)


def white_leaves(drawings) -> list[tuple[float, float, float, float]]:
    """White shapes with a drawn edge: a sliding door shut in its wall is one of them."""
    return [tuple(float(v) for v in tuple(d["rect"])[:4]) for d in drawings
            if d.get("fill") is not None and min(d["fill"]) >= 0.98 and d.get("rect") is not None]


def _leaf_shut_in(gap, axis: int, leaves, mm_per_pt: float) -> bool:
    """A white shape fills the gap from wall end to wall end, and is no thicker than the wall."""
    slack = 40.0 / mm_per_pt
    return any(abs(b[axis] - gap[axis]) <= slack and abs(b[axis + 2] - gap[axis + 2]) <= slack
               and b[1 - axis] >= gap[1 - axis] - slack and b[3 - axis] <= gap[3 - axis] + slack
               and b[3 - axis] - b[1 - axis] >= 0.5 * (gap[3 - axis] - gap[1 - axis]) for b in leaves)


def gaps_between_solid_walls(solid_walls, drawings, arcs, *, mm_per_pt: float, exclude_paths=(), taken=(), leaves=()) -> list[dict[str, Any]]:
    """Gaps between walls drawn as solid shapes: a wall's end, and the wall it faces across the gap.

    Only a gap something is drawn in counts: a swing hung at one end that closes to the other, or glass lines running through it.
    An empty gap is left alone."""
    from shapely.geometry import box as shapely_box
    from shapely.ops import unary_union
    from shapely.strtree import STRtree

    if not mm_per_pt or mm_per_pt <= 0 or len(solid_walls) < 4:
        return []
    pt = 1.0 / mm_per_pt
    solid = unary_union([w.buffer(0.05, join_style=2) for w in solid_walls])
    parts = [g for g in getattr(solid, "geoms", [solid]) if g.geom_type == "Polygon"]
    tree = STRtree(parts)
    lines = _lines_of_any_ink(drawings, set(exclude_paths))
    found: dict[tuple, dict[str, Any]] = {}
    for part in parts:
        for ring in (part.exterior, *part.interiors):
            pts = list(ring.simplify(0.1).coords)
            for (x0, y0), (x1, y1) in pairwise(pts):
                if not MIN_WALL_MM <= math.hypot(x1 - x0, y1 - y0) * mm_per_pt <= MAX_WALL_MM:
                    continue
                axis = 0 if abs(x1 - x0) <= _AXIS_TOL_PT else 1 if abs(y1 - y0) <= _AXIS_TOL_PT else None
                if axis is None:
                    continue
                at = x0 if axis == 0 else y0
                m, n = sorted((y0, y1) if axis == 0 else (x0, x1))
                probe = (at + 0.2, (m + n) / 2) if axis == 0 else ((m + n) / 2, at + 0.2)
                way = -1 if part.covers(shapely_box(probe[0] - 0.05, probe[1] - 0.05, probe[0] + 0.05, probe[1] + 0.05)) else 1
                reach = MAX_GAP_MM * pt

                def strip(a, b):
                    a, b = min(a, b), max(a, b)
                    return shapely_box(a, m + 0.4, b, n - 0.4) if axis == 0 else shapely_box(m + 0.4, a, n - 0.4, b)

                ray = strip(at + way * 0.2, at + way * reach)
                hits = [parts[i].intersection(ray) for i in tree.query(ray)]
                edges = [h.bounds[axis] if way > 0 else h.bounds[axis + 2] for h in hits if not h.is_empty]
                if not edges:
                    continue
                far = min(edges) if way > 0 else max(edges)
                width = abs(far - at)
                if width * mm_per_pt < MIN_GAP_MM:
                    continue
                face = strip(far + way * 0.1, far + way * 0.6)
                if solid.intersection(face).area < 0.9 * face.area:
                    continue                                    # it meets only a corner of the wall it faces
                p, q = sorted((at, far))
                gap = (p, m, q, n) if axis == 0 else (m, p, n, q)
                if any(_overlap(gap, t) for t in taken):
                    continue
                kind = None
                for arc in arcs:
                    c, off = arc.centre[axis], arc.centre[1 - axis]
                    if (m - 150.0 * pt <= off <= n + 150.0 * pt and min(abs(c - p), abs(c - q)) <= 75.0 * pt
                            and abs(arc.radius_pt - (q - p)) <= 160.0 * pt):
                        kind = "between_drawn_jambs"
                levels: dict[float, list] = {}
                if (kind is None and leaves and LEAF_WIDTHS_MM[0] <= width * mm_per_pt <= LEAF_WIDTHS_MM[1] and (n - m) * mm_per_pt <= LEAF_WALL_MM
                        and _leaf_shut_in(gap, axis, leaves, mm_per_pt)):
                    kind = "leaf_shut_in_the_wall"
                if kind is None:
                    for ax, level, lo, hi in lines:
                        if ax == axis and m - 0.1 <= level <= n + 0.1 and min(hi, q) > max(lo, p) and lo >= p - 1.0 and hi <= q + 1.0:
                            levels.setdefault(round(level, 1), []).append((max(lo, p), min(hi, q)))
                    long = {k: sum(b - a for a, b in _merge(v, 0.3)) for k, v in levels.items()}
                    drawn = sum(b - a for a, b in _merge([x for v in levels.values() for x in v], 1.0))
                    if drawn >= 0.9 * (q - p) and sum(v >= 0.35 * (q - p) for v in long.values()) >= 2:
                        kind = "glazed"
                if kind is None:
                    continue
                found[tuple(round(v) for v in gap)] = {
                    "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in gap],
                    "gap_width_mm": round((q - p) * mm_per_pt, 1), "wall_thickness_mm": round((n - m) * mm_per_pt, 1),
                    "glazing_line_count": len(levels), "inner_line_intervals_pdf_pts": [], "gap_kind": kind,
                }
    out: list[dict[str, Any]] = []
    for row in sorted(found.values(), key=lambda r: r["gap_width_mm"]):
        if not any(_overlap(row["bounds_pdf_pts"], o["bounds_pdf_pts"]) for o in out):
            out.append(row)
    return out


_PRINTED_SIZE_RE = re.compile(r"^(\d?,?\d{3})\s*[-xX\u00d7]\s*(\d?,?\d{3})$")     # "2,100-600": width, then height
SIZE_BESIDE_TAG_MM, SIZED_TAG_REACH_MM, SIZED_GAP_MM = 900.0, 1500.0, 40.0
INSIDE_DOOR_WIDTHS_MM = {620, 670, 720, 770, 820, 870, 920}
SLIDER_LEAST_MM = 1500.0
DOOR_FRAME_MM = 80.0
TAG_PAST_THE_END_MM = 600.0
POCKET_MM = 45.0
LEAST_PASSAGE_MM = 500.0            # the back of a dining chair has a gap too; nobody walks through one


_SIZE_IN_HUNDREDS_RE = re.compile(r"^(\d{2})-(\d{2})\s*(AW|SW|FW|DH|SD|SGD|SSD|FG|LV|AS|CW|SL)$")     # "18-21AW": 1,800 high, 2,100 wide


def widths_printed_at_tags(words, *, mm_per_pt: float) -> dict[str, tuple[float, bool]]:
    """(width, whether the size says sliding door) of each window and door the plan tags once and prints the size of right beside the tag."""
    mid = lambda w: ((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)
    sizes = []
    for w in words or ():
        text = str(w[4]).strip().upper()
        if m := _PRINTED_SIZE_RE.match(text):
            sizes.append((float(m.group(1).replace(",", "")), False, mid(w)))
        elif m := _SIZE_IN_HUNDREDS_RE.match(text):
            sizes.append((int(m.group(2)) * 100.0, m.group(3) in ("SD", "SGD", "SSD"), mid(w)))
    places: dict[str, list[tuple[float, float]]] = {}
    for w in words or () if sizes else ():
        tag, at = str(w[4]).strip().upper(), mid(w)
        if (_DOOR_TAG_RE.fullmatch(tag) or _WINDOW_TAG_RE.fullmatch(tag)) and not any(math.dist(at, p) <= 2.0 for p in places.get(tag, ())):
            places.setdefault(tag, []).append(at)
    out = {}
    for tag, at in places.items():
        off, wide, slides = min((math.dist(at[0], p), s, k) for s, k, p in sizes)
        if len(at) == 1 and off * mm_per_pt <= SIZE_BESIDE_TAG_MM:
            out[tag] = (wide, slides)
    return out


FEWEST_SIZED_LINES, DOOR_HIGH_MM = 3, (1950.0, 2750.0)
SAME_AS_PRINTED_MM = (-80.0, 200.0)


def widths_in_the_tags_line(words) -> dict[str, float]:
    """The width of each window and door tagged once in full, "W04 - 600 x 2400" or "D03 2100 x 820", the size following in the tag's own words.

    Which number is the height is told by the doors: the one that is a door's height on every one of them. No doors, or no telling: nothing.
    """
    read: dict[str, set[tuple[float, float]]] = {}
    texts = [str(w[4]).strip().upper() for w in words or ()]
    for i, tag in enumerate(texts):
        if not (_WINDOW_TAG_RE.fullmatch(tag) or _DOOR_TAG_RE.fullmatch(tag)):
            continue
        run = "".join(texts[i + 1:i + 5])
        if m := re.match(r"^[-\u2013:]?(\d?,?\d{3})[X\u00d7](\d?,?\d{3})(?!\d)", run):
            read.setdefault(tag, set()).add(tuple(float(v.replace(",", "")) for v in m.groups()))
    sizes = {t: next(iter(v)) for t, v in read.items() if len(v) == 1}
    if len(sizes) < FEWEST_SIZED_LINES:
        return {}
    doors = [v for t, v in sizes.items() if _DOOR_TAG_RE.fullmatch(t)]
    as_high = [bool(doors) and all(DOOR_HIGH_MM[0] <= v[k] <= DOOR_HIGH_MM[1] for v in doors) for k in (0, 1)]
    if as_high[0] == as_high[1]:
        return {}
    return {t: v[1] if as_high[0] else v[0] for t, v in sizes.items()}


def _shares_the_gap(a, b, near_pt: float) -> bool:
    """Two boxes that lie the same way, one against the other's face, along the same length of wall."""
    k = 0 if a[2] - a[0] >= a[3] - a[1] else 1
    if k != (0 if b[2] - b[0] >= b[3] - b[1] else 1):
        return False
    along = min(a[k + 2], b[k + 2]) - max(a[k], b[k])
    return along >= 0.85 * max(a[k + 2] - a[k], b[k + 2] - b[k]) and max(a[1 - k], b[1 - k]) - min(a[3 - k], b[3 - k]) <= near_pt


def one_record_per_doorway(doors, others, *, mm_per_pt: float) -> list[dict[str, Any]]:
    """Brickwork or cladding is drawn with its own gap in front of the door in the frame wall: both are the one door, which keeps the tag."""
    kept = []
    for o in others:
        door = next((d for d in doors if o["opening_category"] == "open_passage"
                     and _shares_the_gap(o["bounds_pdf_pts"], d["bounds_pdf_pts"], 60.0 / mm_per_pt)), None)
        if door is None:
            kept.append(o)
        else:
            # the doorway goes through the whole wall, not its frame alone
            a, b = door["bounds_pdf_pts"], o["bounds_pdf_pts"]
            door["bounds_pdf_pts"] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
            if o.get("label") and not door.get("label"):
                door["label"], door["tag_bound"] = o["label"], True
    return kept


def sizes_at_door_tags(openings, words, *, mm_per_pt: float) -> list[tuple[str, float, float, float]]:
    """(tag, x, y, printed width) of each wide door the plan tags once, with its size, that no opening carries yet."""
    mid = lambda w: ((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)
    sizes = [(float(m.group(1).replace(",", "")), mid(w)) for w in words or () if (m := _PRINTED_SIZE_RE.match(str(w[4]).strip()))]
    named = {str(o.get("label") or "").upper() for o in openings}
    tags: dict[str, list[tuple[float, float]]] = {}
    for w in words or () if sizes else ():
        tag, at = str(w[4]).strip().upper(), mid(w)
        if _DOOR_TAG_RE.fullmatch(tag) and tag not in named and not any(math.dist(at, p) <= 2.0 for p in tags.get(tag, ())):
            tags.setdefault(tag, []).append(at)
    out = []
    for tag, places in tags.items():
        wide, off = min(((s, math.dist(places[0], p)) for s, p in sizes), key=lambda t: t[1])
        if len(places) == 1 and off * mm_per_pt <= SIZE_BESIDE_TAG_MM and wide >= SLIDER_LEAST_MM:
            out.append((tag, *places[0], wide))
    return out


def name_by_printed_sizes(openings, words, *, mm_per_pt: float) -> None:
    """A tag printed with its size, "D04" by "2,100-2,100", names the gap of exactly that width in the wall it stands beside."""
    mid = lambda w: ((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)
    sizes = [(float(m.group(1).replace(",", "")), mid(w)) for w in words or () if (m := _PRINTED_SIZE_RE.match(str(w[4]).strip()))]
    named = {str(o.get("label") or "").upper() for o in openings}
    for w in words or () if sizes else ():
        tag, at = str(w[4]).strip().upper(), mid(w)
        if tag in named or not (_DOOR_TAG_RE.fullmatch(tag) or _WINDOW_TAG_RE.fullmatch(tag)):
            continue
        wide, off = min(((s, math.dist(at, p)) for s, p in sizes), key=lambda t: t[1])
        if off * mm_per_pt > SIZE_BESIDE_TAG_MM:
            continue
        fits = []
        for o in openings:
            b = o["bounds_pdf_pts"]
            k = 0 if b[2] - b[0] >= b[3] - b[1] else 1
            away = max(b[1 - k] - at[1 - k], at[1 - k] - b[3 - k], 0.0) * mm_per_pt
            if not o.get("label") and abs((b[k + 2] - b[k]) * mm_per_pt - wide) <= SIZED_GAP_MM and b[k] <= at[k] <= b[k + 2] and away <= SIZED_TAG_REACH_MM:
                fits.append((away, id(o), o))
        if len(fits) == 1:
            o = fits[0][2]
            o["label"], o["tag_bound"], o["printed_width_mm"] = tag, True, wide
            named.add(tag)
            if tag.startswith("D") and o["opening_category"] == "window":
                o["opening_category"] = "sliding_door" if wide >= SLIDER_LEAST_MM else "door"


def between_two_walls(bounds, walls, mm_per_pt: float, *, deep_mm: float = 60.0, share: float = 0.4) -> bool:
    """A doorway has solid wall at both its ends; an open door leaf has it at one."""
    from shapely.geometry import box

    x0, y0, x1, y1 = (float(v) for v in bounds)
    reach = deep_mm / mm_per_pt
    ends = ((box(x0 - reach, y0, x0, y1), box(x1, y0, x1 + reach, y1)) if x1 - x0 >= y1 - y0
            else (box(x0, y0 - reach, x1, y0), box(x0, y1, x1, y1 + reach)))
    return all(sum(w.intersection(e).area for w in walls) >= share * e.area for e in ends)


COLUMN_MM = (150.0, 700.0)


def round_columns(drawings, *, mm_per_pt: float) -> list[Any]:
    """Round columns drawn in solid dark fill: a wall runs up to one as it does to another wall."""
    from shapely.geometry import Point

    out = []
    for d in drawings:
        if d.get("fill") is None or not _is_dark(d["fill"]) or d.get("rect") is None or not d.get("items") or any(it[0] not in ("c", "l") for it in d["items"]):
            continue
        if sum(it[0] == "c" for it in d["items"]) < 4:
            continue
        x0, y0, x1, y1 = (float(v) for v in tuple(d["rect"])[:4])
        wide, high = (x1 - x0) * mm_per_pt, (y1 - y0) * mm_per_pt
        if COLUMN_MM[0] <= wide <= COLUMN_MM[1] and abs(wide - high) <= 0.03 * wide:
            out.append(Point((x0 + x1) / 2, (y0 + y1) / 2).buffer((x1 - x0) / 2))
    return out


def pockets_filled(walls, mm_per_pt: float) -> list[Any]:
    """The walls with the pocket of each cavity door filled: it splits the end of the wall the door slides into."""
    from shapely.ops import unary_union

    if not walls:
        return []
    slit = POCKET_MM / 2 / mm_per_pt
    joined = unary_union(list(walls)).buffer(slit, join_style=2).buffer(-slit, join_style=2)
    return [g for g in getattr(joined, "geoms", [joined]) if not g.is_empty]


def doors_of_plain_printed_width(walls, words, *, mm_per_pt: float, taken=()) -> list[dict[str, Any]]:
    """Doors that slide: a gap in the wall with its door's width, "870", printed in it and no swing.

    The pocket of a cavity door splits the end of the wall it slides into: with that slit filled the wall ends square again."""
    near = 300.0 / mm_per_pt
    plain, seen = [], []
    for w in words or ():
        at = ((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)
        if str(w[4]).strip().isdecimal() and int(w[4]) in INSIDE_DOOR_WIDTHS_MM and not any(math.dist(at, q) <= 2.0 for q in seen):
            seen.append(at)
            plain.append((at, float(w[4]), w))
    out: list[dict[str, Any]] = []
    if not plain or not walls:
        return out
    filled = pockets_filled(walls, mm_per_pt)
    for at, wide, w in plain:
        if any(x0 - near <= at[0] <= x1 + near and y0 - near <= at[1] <= y1 + near for x0, y0, x1, y1 in taken):
            continue                                       # the width of a door already read
        find = lambda solid: tagged_gaps_in_solid_walls(solid, mm_per_pt=mm_per_pt, words=[(*w[:4], "D1")], scheduled_widths={"D1": wide},
                                                        taken=[*taken, *(o["bounds_pdf_pts"] for o in out)])
        plain_gap = find(walls)
        for g in plain_gap or find(filled):
            b = g["bounds_pdf_pts"]
            if b[0] - near <= at[0] <= b[2] + near and b[1] - near <= at[1] <= b[3] + near:
                out.append({**g, "label": None, "tag_bound": False, "named_by": f"{wide:.0f}",
                            "opening_category": "sliding_door" if plain_gap else "cavity_slider",
                            "evidence_basis": "gap_in_painted_wall_as_wide_as_the_door_width_printed_in_it"})
    return out


def passages_with_a_door_width(openings, words, *, mm_per_pt: float) -> None:
    """An open passage with its door's width, "870", printed right in it has a door: drawn half open, its swing is not a quarter circle."""
    beside = 100.0 / mm_per_pt
    plain = [((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2, float(w[4])) for w in words or ()
             if str(w[4]).strip().isdecimal() and int(w[4]) in INSIDE_DOOR_WIDTHS_MM]
    for o in openings:
        if o.get("opening_category") != "open_passage" or o.get("label"):
            continue
        b = o["bounds_pdf_pts"]
        k = 0 if b[2] - b[0] >= b[3] - b[1] else 1
        clear = (b[k + 2] - b[k]) * mm_per_pt
        fits = {wide for *at, wide in plain if b[k] <= at[k] <= b[k + 2] and b[1 - k] - beside <= at[1 - k] <= b[3 - k] + beside
                and -10.0 <= clear - wide <= DOOR_FRAME_MM}
        if len(fits) == 1:
            o.update(opening_category="door", named_by=f"{fits.pop():.0f}", evidence_basis="door_width_printed_in_the_passage")


def sliding_doors_inside(openings, words, *, mm_per_pt: float) -> None:
    """On a sheet that tags its windows, a glazed-looking gap with no tag and a door's width printed at it is a sliding leaf, not glass."""
    if sum(1 for o in openings if _WINDOW_TAG_RE.fullmatch(str(o.get("label") or "").upper())) < FEWEST_TYPED:
        return
    widths = [(float(w[4]), (float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2) for w in words or ()
              if str(w[4]).strip().isdecimal() and int(w[4]) in INSIDE_DOOR_WIDTHS_MM]
    for o in openings:
        if o["opening_category"] != "window" or o.get("label"):
            continue
        b, near = o["bounds_pdf_pts"], 300.0 / mm_per_pt
        long = max(b[2] - b[0], b[3] - b[1]) * mm_per_pt
        at = [v for v, x, y in widths if b[0] - near <= x <= b[2] + near and b[1] - near <= y <= b[3] + near and -40.0 <= long - v <= 100.0]
        if at:
            o.update(opening_category="sliding_door", printed_width_mm=at[0], named_by=f"{at[0]:.0f}")



_CAVITY_CODE_RE = re.compile(r"(?:CSD|CSLD)\s?-?(\d{3,4})|(\d{3,4})\s?(?:CSD|CSLD)")


def cavity_doors_by_their_code(openings, words, *, mm_per_pt: float) -> None:
    """A glazed-looking gap with "CSD870" printed at it, and as wide as that, is a cavity sliding door."""
    codes = [(float(m.group(1) or m.group(2)), (float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2) for w in words or ()
             if (m := _CAVITY_CODE_RE.fullmatch(str(w[4]).strip().upper()))]
    for o in openings if codes else ():
        if o["opening_category"] not in ("window", "open_passage", "sliding_door") or o.get("label"):
            continue
        b, near = o["bounds_pdf_pts"], 400.0 / mm_per_pt
        long = max(b[2] - b[0], b[3] - b[1]) * mm_per_pt
        at = [v for v, x, y in codes if b[0] - near <= x <= b[2] + near and b[1] - near <= y <= b[3] + near and -60.0 <= long - v <= 100.0]
        if at:
            o.update(opening_category="cavity_slider", printed_width_mm=at[0], named_by=f"CSD{at[0]:.0f}")


SAME_LEAF_MM, MARK_ON_A_LEADER_MM = 15.0, 900.0


def doors_by_the_mark_beside(openings, words, *, mm_per_pt: float) -> None:
    """A gap read as glass with a door's number printed against it, and no window's, is a door; no swing is drawn in it, so it slides.

    The same number printed again names the gap of the same size near it, where that print is led off to one side.
    """
    marks = []
    for w in words or ():
        tag = str(w[4]).strip().upper()
        if _DOOR_TAG_RE.fullmatch(tag) or _WINDOW_TAG_RE.fullmatch(tag):
            at = tuple(float(v) for v in w[:4])
            if not any(t == tag and math.dist(at[:2], b[:2]) <= 2.0 for t, b in marks):
                marks.append((tag, at))
    bare = [o for o in openings if o["opening_category"] == "window" and not o.get("label")]
    named, used = [], set()

    def name(o, mark) -> None:
        o.update(opening_category="sliding_door", label=mark[0], tag_bound=True, named_by=mark[0], evidence_basis="door_number_printed_beside_the_gap")
        named.append((o, mark[0]))
        used.add(mark)

    def beside_a_swing(b) -> bool:
        """The number stands level with a hinged door near it, which is the door it names."""
        for k in openings:
            d = k["bounds_pdf_pts"]
            if k["opening_category"] not in ("door", "hinged_door") or k.get("label"):
                continue
            i = 0 if d[2] - d[0] >= d[3] - d[1] else 1
            if d[i] <= (b[i] + b[i + 2]) / 2 <= d[i + 2] and max(d[1 - i] - b[3 - i], b[1 - i] - d[3 - i], 0.0) * mm_per_pt <= MARK_ON_A_LEADER_MM:
                return True
        return False

    for o in bare:
        on = [m for m in marks if _tag_sits_on(o, m[1])]
        if len(on) == 1 and _DOOR_TAG_RE.fullmatch(on[0][0]) and not beside_a_swing(on[0][1]) and sum(1 for k in openings if _tag_sits_on(k, on[0][1])) == 1:
            name(o, on[0])
    wide = lambda o: float(o.get("gap_width_mm") or 0.0)
    for first, tag in list(named):
        for mark in marks:
            if mark[0] != tag or mark in used or any(_tag_sits_on(k, mark[1]) for k in openings):
                continue
            off = lambda o, b=mark[1]: math.hypot(max(o["bounds_pdf_pts"][0] - b[2], b[0] - o["bounds_pdf_pts"][2], 0.0),
                                                  max(o["bounds_pdf_pts"][1] - b[3], b[1] - o["bounds_pdf_pts"][3], 0.0)) * mm_per_pt
            near = [o for o in bare if not o.get("label") and off(o) <= MARK_ON_A_LEADER_MM]
            if len(near) == 1 and abs(wide(near[0]) - wide(first)) <= SAME_LEAF_MM:
                name(near[0], mark)


FEWEST_NATIVE_TAGS = 4
LEAST_GLASS_SLIDER_MM = 1400.0


def _tag_already_served(word, boxes, reach: float) -> bool:
    """True when an opening already read stands right beside this printed tag."""
    x, y = (float(word[0]) + float(word[2])) / 2, (float(word[1]) + float(word[3])) / 2
    return any(x0 <= x <= x1 and y0 - reach <= y <= y1 + reach if x1 - x0 > y1 - y0 else
               y0 <= y <= y1 and x0 - reach <= x <= x1 + reach for x0, y0, x1, y1 in boxes)


def _boxes_meet(a, b) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > -1.0 and min(a[3], b[3]) - max(a[1], b[1]) > -1.0


def _corner_to_corner(a, b) -> bool:
    """True for two openings either side of one pier, in walls that turn at it: they touch at a point and overlap nowhere."""
    return max(min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])) <= 1.0


LEAF_MIN_MM, LEAF_MAX_MM = 550.0, 1300.0
def _centre_inside(box, region, margin: float) -> bool:
    if region is None:
        return True
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return region[0] - margin <= cx <= region[2] + margin and region[1] - margin <= cy <= region[3] + margin


LEAF_TO_OPENING_MM = 150.0


def _leaf_boxes(segs, mm_per_pt: float):
    """Closed thin boxes the size of a door leaf: (axis, level, level, start, end)."""
    pt = 1.0 / mm_per_pt
    by_axis: dict[int, list] = {0: [], 1: []}
    for ax, level, lo, hi in segs:
        by_axis[ax].append((level, lo, hi))
    out = set()
    for ax, rows in by_axis.items():
        ends = sorted(r for r in by_axis[1 - ax] if (r[2] - r[1]) * mm_per_pt <= 400.0)
        levels = [r[0] for r in ends]
        sides = sorted(r for r in rows if LEAF_MIN_MM <= (r[2] - r[1]) * mm_per_pt <= LEAF_MAX_MM)
        for i, (l1, a, b) in enumerate(sides):
            for l2, a2, b2 in sides[i + 1:]:
                if (l2 - l1) * mm_per_pt > 60.0:
                    break
                if (l2 - l1) * mm_per_pt < 15.0 or abs(a - a2) > 0.4 or abs(b - b2) > 0.4:
                    continue
                if all(any(abs(k - x) <= 0.4 and lo <= l1 + 0.3 and hi >= l2 - 0.3 for k, lo, hi in ends[bisect_left(levels, x - 0.41):bisect_right(levels, x + 0.41)])
                       for x in (a, b)):
                    out.add((ax, l1, l2, a, b))
    return sorted(out, key=lambda r: (r[0], r[1], r[3]))


def _pockets(segs, mm_per_pt: float):
    """Slots drawn in a wall for a door to slide into: two lines the length of a leaf, shut at the back and open at the mouth.

    Each is (axis, level, level, mouth, back)."""
    pt = 1.0 / mm_per_pt
    out = set()
    for ax in (0, 1):
        ends = [r[1:] for r in segs if r[0] == 1 - ax and 15.0 <= (r[3] - r[2]) * mm_per_pt <= MAX_WALL_MM]
        sides = sorted(r[1:] for r in segs if r[0] == ax and LEAF_MIN_MM <= (r[3] - r[2]) * mm_per_pt <= LEAF_MAX_MM)
        for i, (l1, a, b) in enumerate(sides):
            for l2, a2, b2 in sides[i + 1:]:
                if (l2 - l1) * mm_per_pt > 90.0:
                    break
                if (l2 - l1) * mm_per_pt < 25.0 or abs(a - a2) > 0.4 or abs(b - b2) > 0.4:
                    continue
                shut = [any(abs(k - x) <= 0.4 and lo <= l1 + 0.3 and hi >= l2 - 0.3 for k, lo, hi in ends) for x in (a, b)]
                if shut[0] != shut[1]:
                    out.add((ax, l1, l2, b, a) if shut[0] else (ax, l1, l2, a, b))
    return sorted(out)


def _pocket_opens_into(pockets, axis: int, band: tuple[float, float], gap: tuple[float, float], mm_per_pt: float) -> bool:
    """Whether a slot inside this wall has its mouth at one end of the gap and is as long as the gap is wide."""
    return any(ax == axis and band[0] + 0.1 < l1 and l2 < band[1] - 0.1 and abs(abs(mouth - back) - (gap[1] - gap[0])) * mm_per_pt <= LEAF_TO_OPENING_MM
               and (abs(mouth - gap[0]) <= 0.5 and back < mouth or abs(mouth - gap[1]) <= 0.5 and back > mouth)
               for ax, l1, l2, mouth, back in pockets)


def _slides_into_wall(leaves, axis: int, band: tuple[float, float], gap: tuple[float, float], mm_per_pt: float) -> bool:
    """True when a door leaf as wide as the gap is drawn in the wall at one end of it, reaching the gap: a cavity slider."""
    pt = 1.0 / mm_per_pt
    g_lo, g_hi = gap
    for ax, l1, l2, a, b in leaves:
        if ax != axis or not band[0] < (l1 + l2) / 2 < band[1] or abs((b - a) - (g_hi - g_lo)) * mm_per_pt > LEAF_TO_OPENING_MM:
            continue
        if a <= g_lo - 150.0 * pt and g_lo + 20.0 * pt <= b <= g_hi + 1.0 or b >= g_hi + 150.0 * pt and g_lo - 1.0 <= a <= g_hi - 20.0 * pt:
            return True
    return False


def printed_tag_shortfall(words, openings, region_of_interest=None, storey: str = "") -> list[dict[str, Any]]:
    """Tagged windows and doors the plan prints more of than were read. A tag is counted once however often it is printed.

    ``storey`` is the floor letter put back on the openings' own tags ("GW01"), which ``words`` carry without it."""
    from pb_residential_opening_rules import classify_opening_category

    printed: dict[str, set[str]] = {"window": set(), "door": set()}
    at: dict[str, list[tuple[float, float, float, float]]] = {}
    for w in words or ():
        m = re.fullmatch(r"(W|D)\s*-?\s*(\d{1,3})([A-Z]?)", str(w[4]).strip().upper())
        if not m:
            continue
        x, y = (float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2
        if region_of_interest and not (region_of_interest[0] <= x <= region_of_interest[2] and region_of_interest[1] <= y <= region_of_interest[3]):
            continue
        printed["window" if m.group(1) == "W" else "door"].add(f"{m.group(1)}{m.group(2)}{m.group(3)}")
        at.setdefault(f"{m.group(1)}{m.group(2)}{m.group(3)}", []).append(tuple(float(v) for v in w[:4]))
    typed = _types_not_placed(words, openings, region_of_interest)
    read = {"window": 0, "door": 0}
    door_categories = {"door", "hinged_door", "sliding_door", "cavity_slider", "garage_door", "robe_slider",
                       "bifold", "stacker", "corner_stacker"}
    carried: set[str] = set()
    for opening in openings:
        own = re.sub(r"[\s-]", "", str(opening.get("label") or "").strip().upper().removeprefix(storey))
        kind = next((k for k in printed if own and own in printed[k]), None)
        if kind:                                            # it carries the tag itself, whatever is drawn in it
            read[kind] += 1
            carried.add(own)
            continue
        category = classify_opening_category(opening)
        glazed = opening.get("gap_kind") == "glazed" and opening.get("opening_category") != "door"
        if category == "sliding_door" and _WINDOW_TAG_RE.fullmatch(str(opening.get("label") or "")):
            read["window"] += 1                            # a slider tagged along with the windows
        elif glazed and category in ("window", "unclassified_opening"):
            read["window"] += 1
        elif category in door_categories and (not glazed or _DOOR_TAG_RE.fullmatch(str(opening.get("label") or ""))):
            read["door"] += 1
        elif category == "open_passage" and _DOOR_TAG_RE.fullmatch(str(opening.get("label") or "")):
            read["door"] += 1                              # named a door on the plan, whatever is drawn in it
        if category in ("door", "hinged_door") and not opening.get("label") and any(
                _tag_sits_on(opening, box) for tag in printed["window"] for box in at[tag]):
            read["window"] += 1                            # a glazed door numbered along with the windows
    return [{"kind": kind, "tags_printed": len(tags), "openings_read": read[kind], "tags": sorted(tags),
             **({"tags_without_an_opening": [storey + t for t in sorted(tags - carried)]} if len(tags - carried) == len(tags) - read[kind] else {})}
            for kind, tags in printed.items() if len(tags) > read[kind]] + typed


def _tag_sits_on(opening, tag) -> bool:
    """True when the tag is printed right beside the opening, level with it: not merely somewhere near."""
    b = opening.get("bounds_pdf_pts")
    if not b:
        return False
    along, across = (0, 1) if b[2] - b[0] >= b[3] - b[1] else (1, 0)
    height = min(tag[2] - tag[0], tag[3] - tag[1])
    apart = max(b[across], tag[across]) - min(b[across + 2], tag[across + 2])
    return b[along] <= (tag[along] + tag[along + 2]) / 2 <= b[along + 2] and apart <= height


def _types_not_placed(words, openings, region) -> list[dict[str, Any]]:
    """Types are printed once at each window or door: every print with no opening beside it is one not read."""
    out = []
    for letter, kind in (("W", "window"), ("D", "door")):
        prints: list[tuple[str, tuple[float, float]]] = []
        for w in words or ():
            tag = re.sub(r"[\s-]", "", str(w[4]).strip().upper())
            at = ((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)
            if re.fullmatch(letter + r"T\d{1,3}[A-Z]?", tag) and _centre_inside((*at, *at), region, 0.0) and not any(
                    t == tag and math.dist(at, p) <= 2.0 for t, p in prints):
                prints.append((tag, at))
        lost = [t for t, p in prints if not any(_beside(p, o["bounds_pdf_pts"]) for o in openings)]
        if lost:
            out.append({"kind": kind, "tags_printed": len(prints), "openings_read": len(prints) - len(lost), "tags": sorted(set(lost))})
    return out


def _beside(at, box) -> bool:
    """The point lies along the opening's own length, no further off than the opening is long or 20 pt."""
    along = 0 if box[2] - box[0] >= box[3] - box[1] else 1
    off = max(box[1 - along] - at[1 - along], at[1 - along] - box[3 - along], 0.0)
    return box[along] - 1.0 <= at[along] <= box[along + 2] + 1.0 and off <= max(20.0, box[along + 2] - box[along])


def _without_other_types(words, scheduled_widths) -> list[Any]:
    """WT17 is a wall type on one set and a window type on another: it names openings only where the set's own schedule sizes such types."""
    if any(_TYPE_TAG_RE.match(str(t).upper()) for t in scheduled_widths or ()):
        return list(words or ())
    return [w for w in words or () if not _TYPE_TAG_RE.match(str(w[4]).strip().upper())]


def _share_only_a_corner(a, b) -> bool:
    """One level and one upright, lying over each other no more than the square where the two walls cross."""
    across = lambda r: r[2] - r[0] >= r[3] - r[1]
    if across(a) == across(b):
        return False
    level, up = (a, b) if across(a) else (b, a)
    wide, deep = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    at_end = min(abs(up[0] - level[0]), abs(up[2] - level[2])) <= 1.0 and min(abs(level[1] - up[1]), abs(level[3] - up[3])) <= 1.0
    return at_end and wide <= 1.2 * (up[2] - up[0]) and deep <= 1.2 * (level[3] - level[1])


def _under_white_patches(drawings, read_so_far, *, mm_per_pt: float, words, tag_words, region_of_interest, **given) -> list[dict[str, Any]]:
    """Openings for the tags nothing carries yet, read again from only the lines the sheet still shows.

    A wall drawn whole with a white patch laid over it for a window hides its gap from the first reading.
    """
    from pb_residential_drawn_over import as_seen, frames_with_glass

    carried = {re.sub(r"[\s-]", "", str(o.get("label") or "").upper()) for o in read_so_far}
    unnamed = [o["bounds_pdf_pts"] for o in read_so_far if not o.get("label")]
    left = {}
    for w in tag_words or words:
        text = str(w[4]).strip().upper()
        if ((_WINDOW_TAG_RE.fullmatch(text) or _DOOR_TAG_RE.fullmatch(text)) and re.sub(r"[\s-]", "", text) not in carried
                and _centre_inside(w[:4], region_of_interest, TAG_AROUND_PLAN_MM / mm_per_pt)
                and not _tag_already_served(w, unnamed, TAG_BESIDE_WALL_MM / mm_per_pt)):
            left[re.sub(r"[\s-]", "", text)] = ((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)
    seen = as_seen(drawings, list(left.values()), mm_per_pt=mm_per_pt) if left else None
    again = {} if seen is None else detect_drawn_plan_openings(
        seen, mm_per_pt=mm_per_pt, words=words, tag_words=tag_words, region_of_interest=region_of_interest, second_look=False, **given)
    windows = {t: at for t, at in left.items() if _WINDOW_TAG_RE.fullmatch(t)}
    out: list[dict[str, Any]] = []
    for o in [*(again.get("openings") or ()), *(frames_with_glass(drawings, windows, mm_per_pt=mm_per_pt, widths=given.get("scheduled_widths")) if windows else ())]:
        tag = re.sub(r"[\s-]", "", str(o.get("label") or "").upper())
        if tag in left and not any(_boxes_meet(o["bounds_pdf_pts"], k["bounds_pdf_pts"]) and not _corner_to_corner(o["bounds_pdf_pts"], k["bounds_pdf_pts"])
                                   and not _share_only_a_corner(o["bounds_pdf_pts"], k["bounds_pdf_pts"]) for k in [*read_so_far, *out]):
            out.append({**o, "read_from": "lines_not_painted_over"})
            left.pop(tag)
    return out


HINGE_AT_THE_JAMB_MM, OFF_THE_GAP_MM, LEAF_IN_GAP_MM = 130.0, 80.0, (-60.0, 200.0)


def hang_the_swings_left_over(openings, abstained, arcs, mm_per_pt: float) -> list[dict[str, Any]]:
    """A gap in a wall read as an open passage, with a swing hung at its jamb that fits it, is that door. Returns the swings still left over.

    ``openings`` are changed in place. A swing at a door already read is that door's too, and is not left over."""
    if not mm_per_pt or not abstained:
        return list(abstained)
    left = [(x, next((a for a in arcs if math.dist(a.centre, x["centre_pdf_pts"]) < 0.01), None)) for x in abstained]
    gone: set[int] = set()
    for o in openings:
        if o.get("opening_category") not in ("open_passage", "door") or not o.get("bounds_pdf_pts"):
            continue
        b = [float(v) for v in o["bounds_pdf_pts"]]
        ax = 0 if b[2] - b[0] >= b[3] - b[1] else 1
        wide = (b[ax + 2] - b[ax]) * mm_per_pt
        here = []
        for k, (_x, a) in enumerate(left):
            if a is None or k in gone:
                continue
            c = a.centre
            end = min((0, 1), key=lambda e: abs(c[ax] - b[ax + 2 * e]))
            if abs(c[ax] - b[ax + 2 * end]) * mm_per_pt <= HINGE_AT_THE_JAMB_MM and max(b[1 - ax] - c[1 - ax], c[1 - ax] - b[3 - ax]) * mm_per_pt <= OFF_THE_GAP_MM:
                here.append((k, end, a))
        fits = lambda leaves: LEAF_IN_GAP_MM[0] <= wide - leaves * mm_per_pt <= LEAF_IN_GAP_MM[1]
        single = [h for h in here if fits(h[2].radius_pt)]
        pair = len(here) == 2 and here[0][1] != here[1][1] and abs(here[0][2].radius_pt - here[1][2].radius_pt) <= 0.1 * here[0][2].radius_pt and fits(2 * here[0][2].radius_pt)
        hung = here if pair else single if len(single) == 1 else []
        if not hung:
            continue
        gone.update(h[0] for h in hung)
        if o["opening_category"] == "door":
            continue
        shut = []
        for _k, end, a in hung:
            ends = sorted((a.start, a.end), key=lambda e, a=a, end=end: -(e[ax] - a.centre[ax]) * (1 if end == 0 else -1))
            shut.append((a, ends[0], ends[1]))
        o.update(kind="double_swing" if pair else "swing", opening_category="door", detector="drawn_swing_arc",
                 hinge_pdf_pts=[[round(v, 3) for v in a.centre] for a, _s, _o in shut],
                 closed_line_pdf_pts=[[round(v, 3) for v in shut[0][0].centre], [round(v, 3) for v in (shut[1][0].centre if pair else shut[0][1])]],
                 open_leaf_end_pdf_pts=[[round(v, 3) for v in open_] for _a, _s, open_ in shut],
                 measured_leaf_width_mm=round(sum(a.radius_pt for a, _s, _o in shut) / len(shut) * mm_per_pt, 1), printed_width_mm=o.get("printed_width_mm"), printed_label=o.get("printed_label"),
                 width_reconciliation_status="drawn_leaf_only_no_printed_width", arc_path_indices=sorted({i for a, _s, _o in shut for i in a.paths}))
    return [x for k, (x, _a) in enumerate(left) if k not in gone]


def _what_they_are(abstained, arcs, drawings, mm_per_pt) -> list[dict[str, Any]]:
    """The swings no opening was found for, with a cupboard's door or a curve that is no door told from a doorway that was missed."""
    from pb_residential_swings_not_doors import told_apart

    left = {k: next((a for a in arcs if math.dist(a.centre, x["centre_pdf_pts"]) < 0.01), None) for k, x in enumerate(abstained)
            if x.get("reason") == "no_unique_wall_gap_for_closed_leaf"}
    left = {k: a for k, a in left.items() if a is not None}
    why = told_apart(list(left.values()), drawings, mm_per_pt) if left and mm_per_pt else {}
    named = {k: why[i] for i, k in enumerate(left) if i in why}
    return [dict(x, reason=named[k]) if k in named else dict(x, swing_ends_pdf_pts=[[round(v, 3) for v in e] for e in (left[k].start, left[k].end)]) if k in left else x
            for k, x in enumerate(abstained)]


def _accounted_for(abstained, openings, arcs, drawings, words, mm_per_pt) -> list[dict[str, Any]]:
    from pb_residential_doors_at_solid_ends import swings_accounted_for

    ends = {k: a for k, x in enumerate(abstained) for a in arcs if math.dist(a.centre, x["centre_pdf_pts"]) < 0.01}
    return swings_accounted_for([dict(x, swing_ends_pdf_pts=[[round(v, 3) for v in e] for e in (ends[k].start, ends[k].end)]) if k in ends and not x.get("swing_ends_pdf_pts") else x
                                 for k, x in enumerate(abstained)], openings, drawings, words, mm_per_pt)


def still_unnamed(panels, openings, mm_per_pt) -> list[dict[str, Any]]:
    """The panels no reader has placed as an opening: one that lies along them for most of their length has."""
    near = 100.0 / mm_per_pt if mm_per_pt else 0.0

    def placed(b, o) -> bool:
        k = 0 if b[2] - b[0] >= b[3] - b[1] else 1
        return min(b[k + 2], o[k + 2]) - max(b[k], o[k]) >= 0.6 * (b[k + 2] - b[k]) and min(b[3 - k], o[3 - k]) - max(b[1 - k], o[1 - k]) >= -near

    return [r for r in panels if not any(placed(r["bounds_pdf_pts"], o["bounds_pdf_pts"]) for o in openings)]


def detect_drawn_plan_openings(
    drawings: Sequence[Mapping[str, Any]],
    *,
    mm_per_pt: float,
    words: Sequence[Sequence[Any]] = (),
    region_of_interest: tuple[float, float, float, float] | None = None,
    include_open_passages: bool = True,
    tag_words: Sequence[Sequence[Any]] = (),
    angled_walls: bool = True,
    solid_walls: Sequence[Any] = (),
    scheduled_widths: Mapping[str, float] | None = None,
    second_look: bool = True,
    from_a_scan: bool = False,
) -> dict[str, Any]:
    """Doors, windows, sliders and open passages from drawn ink, one per gap.

    Order: swing arcs are found first and excluded from wall-face ink, wall
    gaps are found once, each swing door must close along exactly one gap,
    and every remaining gap is classified by what is drawn in it. A gap is
    therefore reported once, either as a door or as a gap opening.
    """
    words, tag_words = _without_other_types(words, scheduled_widths), _without_other_types(tag_words, scheduled_widths)
    from pb_residential_garage_doors import storey_letter, without_storey_letter

    if storey := storey_letter([*words, *tag_words]):
        words, tag_words = without_storey_letter(words, storey), without_storey_letter(tag_words, storey)
    from pb_residential_swing_door_arcs import (
        SWING_ONLY_GAPS,
        _leaf_lines,
        leaf_box_paths,
        _straight_segments,
        detect_swing_doors,
        each_drawn_once, find_swing_arcs,
    )

    arcs = each_drawn_once(find_swing_arcs(drawings, mm_per_pt), mm_per_pt) if mm_per_pt and mm_per_pt > 0 else []
    arc_paths = {i for a in arcs for i in a.paths}
    segs = [s for s in _straight_segments(drawings) if s[0] not in arc_paths]
    hinge_tol = max(0.6, 25.0 / mm_per_pt) if mm_per_pt else 0.6
    leaf_paths = {i for a in arcs for i in (*_leaf_lines(a, segs, hinge_tol), *leaf_box_paths(a, segs, hinge_tol, mm_per_pt))}

    def read(weight: float, wall_paths: set[int] | None):
        rows = detect_wall_gap_openings(
            drawings, mm_per_pt=mm_per_pt, words=(), exclude_path_indices=sorted(arc_paths | leaf_paths),
            region_of_interest=region_of_interest, include_open_passages=True, id_prefix="gap",
            heavy_wall_stroke_pt=weight, wall_paths=wall_paths, swings=[(*a.centre, a.radius_pt) for a in arcs],
        ).get("openings") or []
        return rows, detect_swing_doors(drawings, mm_per_pt=mm_per_pt, wall_gaps=rows, words=words,
                                        region_of_interest=region_of_interest, id_prefix="door")

    # How heavy a wall line is differs from office to office. The drawn door swings tell which reading is right: each
    # must close across a gap in a wall, and furniture, roof or dimension lines do not leave gaps under door swings.
    weight, wall_paths = DEFAULT_WALL_STROKE_PT, None
    gap_rows, doors = read(weight, wall_paths)


    def resolved(found) -> int:
        return len(arcs) - len(found.get("abstained_arcs") or ())

    closed = first_closed = resolved(doors)
    first_glazed = [g for g in gap_rows if g["gap_kind"] == "glazed"]
    first_gaps = bool(gap_rows)
    if mm_per_pt and mm_per_pt > 0 and 2 * closed < len(arcs):
        for other, paths in _wall_readings(drawings):
            rows, found = read(other, paths)
            n = resolved(found)
            # a small floor has too few swings to compare: where the usual weight finds no wall gap at all, every swing
            # must close and a window must show in the same walls
            small = not first_gaps and 0 < n == len(arcs) < MIN_EXTRA_DOORS and any(g["gap_kind"] == "glazed" for g in rows)
            if n > closed and (n >= first_closed + MIN_EXTRA_DOORS or small):
                closed, weight, wall_paths, gap_rows, doors = n, other, paths, rows, found
    if (weight, wall_paths) != (DEFAULT_WALL_STROKE_PT, None):
        # a sheet may draw outside walls heavier than inside ones: windows read at the heavier weight still stand
        gap_rows = gap_rows + [g for g in first_glazed
                               if not any(_overlap(g["bounds_pdf_pts"], k["bounds_pdf_pts"]) for k in gap_rows)]
    loose = [a for a in doors.get("abstained_arcs") or () if a.get("reason") == "no_unique_wall_gap_for_closed_leaf"]
    if loose:
        extra = doorways_under_swings(
            drawings, [a for a in arcs if any(math.dist(a.centre, x["centre_pdf_pts"]) < 0.01 for x in loose)],
            mm_per_pt=mm_per_pt,
            taken=[g["bounds_pdf_pts"] for g in gap_rows if g["gap_kind"] != "beside_cross_wall"])
        if extra:
            gap_rows = gap_rows + extra
            doors = detect_swing_doors(drawings, mm_per_pt=mm_per_pt, wall_gaps=gap_rows, words=words,
                                       region_of_interest=region_of_interest, id_prefix="door")
    loose = [a for a in doors.get("abstained_arcs") or () if a.get("reason") in ("no_unique_wall_gap_for_closed_leaf", "wall_gap_wider_than_leaf_without_drawn_sidelight")]
    if loose:
        from pb_residential_door_frames import doorways_in_their_frames, less_the_doorways

        framed = doorways_in_their_frames(
            drawings, [a for a in arcs if any(math.dist(a.centre, x["centre_pdf_pts"]) < 0.01 for x in loose)],
            mm_per_pt=mm_per_pt, taken=[o["bounds_pdf_pts"] for o in doors.get("openings") or ()])
        if framed:
            kept = less_the_doorways(gap_rows, framed, mm_per_pt, drawings)
            hung = detect_swing_doors(drawings, mm_per_pt=mm_per_pt, wall_gaps=kept + framed, words=words,
                                      region_of_interest=region_of_interest, id_prefix="door")
            if resolved(hung) > resolved(doors):
                gap_rows, doors = kept + framed, hung
    if solid_walls and mm_per_pt and mm_per_pt > 0:
        from pb_residential_door_frames import in_front_of_a_doorway

        hung_already = [o["bounds_pdf_pts"] for o in doors.get("openings") or ()]
        loose = [a for a in doors.get("abstained_arcs") or () if a.get("reason") == "no_unique_wall_gap_for_closed_leaf"]
        extra = [g for g in gaps_between_solid_walls(
            solid_walls, drawings, [a for a in arcs if any(math.dist(a.centre, x["centre_pdf_pts"]) < 0.01 for x in loose)],
            mm_per_pt=mm_per_pt, exclude_paths=arc_paths | leaf_paths,
            taken=[g["bounds_pdf_pts"] for g in gap_rows if g["gap_kind"] not in ("open", *SWING_ONLY_GAPS)])
            if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt) and not in_front_of_a_doorway(g["bounds_pdf_pts"], hung_already, mm_per_pt)]
        if extra:
            gap_rows = [g for g in gap_rows if not any(_overlap(g["bounds_pdf_pts"], e["bounds_pdf_pts"]) for e in extra)] + extra
            doors = detect_swing_doors(drawings, mm_per_pt=mm_per_pt, wall_gaps=gap_rows, words=words,
                                       region_of_interest=region_of_interest, id_prefix="door")
    shut_leaves: list[dict[str, Any]] = []
    loose = [a for a in doors.get("abstained_arcs") or () if a.get("reason") == "no_unique_wall_gap_for_closed_leaf"]
    if angled_walls and loose and mm_per_pt and mm_per_pt > 0:
        # doorways cut into solid walls by painting white over them, as the sheet shows them
        painted = pockets_filled(walls_as_painted(drawings, mm_per_pt=mm_per_pt), mm_per_pt)
        sound = [o["bounds_pdf_pts"] for o in doors.get("openings") or () if between_two_walls(o["bounds_pdf_pts"], painted, mm_per_pt)]
        doubtful = [o["bounds_pdf_pts"] for o in doors.get("openings") or () if o["bounds_pdf_pts"] not in sound]
        beside = 150.0 / mm_per_pt

        def hung_at(arc, boxes) -> bool:
            return any(b[0] - beside <= arc.centre[0] <= b[2] + beside and b[1] - beside <= arc.centre[1] <= b[3] + beside for b in boxes)

        extra = [g for g in gaps_between_solid_walls(
            painted, drawings,
            [a for a in arcs if any(math.dist(a.centre, x["centre_pdf_pts"]) < 0.01 for x in loose)
             or hung_at(a, doubtful) and not hung_at(a, sound)],
            mm_per_pt=mm_per_pt, exclude_paths=arc_paths | leaf_paths, leaves=white_leaves(drawings),
            taken=[*sound, *(g["bounds_pdf_pts"] for g in gap_rows if g["gap_kind"] == "glazed")])
            if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt)
            # the thin stub a glass shower screen hangs on is no wall: its door is no doorway
            and between_two_walls(g["bounds_pdf_pts"], painted, mm_per_pt, deep_mm=40.0, share=0.75)]
        swung = [g for g in extra if g["gap_kind"] == "between_drawn_jambs"]
        if swung:
            shut_leaves = [g for g in extra if g["gap_kind"] == "leaf_shut_in_the_wall"]      # the walls read this way: so do their sliding doors
            # a door read across its own open leaf gives way to the doorway in the wall
            leaves_read = [b for b in doubtful if any(hung_at(a, [b]) and hung_at(a, [g["bounds_pdf_pts"] for g in swung]) for a in arcs)]
            gap_rows = [g for g in gap_rows if not any(_overlap(g["bounds_pdf_pts"], e) for e in (*leaves_read, *(e["bounds_pdf_pts"] for e in swung)))] + swung
            doors = detect_swing_doors(drawings, mm_per_pt=mm_per_pt, wall_gaps=gap_rows, words=words,
                                       region_of_interest=region_of_interest, id_prefix="door")
    loose = [a for a in doors.get("abstained_arcs") or () if a.get("reason") == "no_unique_wall_gap_for_closed_leaf"]
    # last, for the swings no wall has placed: a figure can be printed beside the open leaf as well as in the doorway
    if loose and mm_per_pt and mm_per_pt > 0:
        from pb_residential_door_frames import doorways_of_leaves_that_meet, doorways_with_their_width_printed, less_the_doorways

        thick = sorted(float(o["wall_thickness_mm"]) for o in doors.get("openings") or () if o.get("wall_thickness_mm"))
        printed = doorways_with_their_width_printed(
            drawings, [a for a in arcs if any(math.dist(a.centre, x["centre_pdf_pts"]) < 0.01 for x in loose)], [*words, *(tag_words or ())],
            mm_per_pt=mm_per_pt, wall_mm=thick[len(thick) // 2] if thick else 110.0, solid_walls=solid_walls or (),
            taken=[o["bounds_pdf_pts"] for o in doors.get("openings") or ()], wall_stroke_pt=weight)
        met = doorways_of_leaves_that_meet(
            [a for a in arcs if any(math.dist(a.centre, x["centre_pdf_pts"]) < 0.01 for x in loose)], mm_per_pt=mm_per_pt,
            wall_mm=thick[len(thick) // 2] if thick else 110.0, taken=[o["bounds_pdf_pts"] for o in doors.get("openings") or ()])
        printed = met + [p for p in printed if not any(_overlap(p["bounds_pdf_pts"], q["bounds_pdf_pts"]) for q in met)]
        if printed:
            kept = less_the_doorways(gap_rows, printed, mm_per_pt, drawings) + printed
            hung = detect_swing_doors(drawings, mm_per_pt=mm_per_pt, wall_gaps=kept, words=words,
                                      region_of_interest=region_of_interest, id_prefix="door")
            if resolved(hung) > resolved(doors):
                gap_rows, doors = kept, hung
    if mm_per_pt and mm_per_pt > 0:
        framed = [g for g in frames_between_heavy_walls(
            drawings, mm_per_pt=mm_per_pt, wall_stroke_pt=weight, exclude_paths=arc_paths | leaf_paths,
            taken=[*(g["bounds_pdf_pts"] for g in gap_rows), *(o["bounds_pdf_pts"] for o in doors.get("openings") or ())])
            if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt)]
        gap_rows = gap_rows + framed + [g for g in sliders_out_of_a_pocket(
            drawings, mm_per_pt=mm_per_pt, wall_stroke_pt=weight, exclude_paths=arc_paths | leaf_paths,
            taken=[*(g["bounds_pdf_pts"] for g in [*gap_rows, *framed] if g["gap_kind"] not in ("open", *SWING_ONLY_GAPS)), *(o["bounds_pdf_pts"] for o in doors.get("openings") or ())])
            if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt)]
        if framed and any(a.get("reason") == "no_unique_wall_gap_for_closed_leaf" for a in doors.get("abstained_arcs") or ()):
            # a frame a swing shuts in is a door, with whatever glass stands beside it
            hung = detect_swing_doors(drawings, mm_per_pt=mm_per_pt, wall_gaps=gap_rows, words=words,
                                      region_of_interest=region_of_interest, id_prefix="door")
            if resolved(hung) > resolved(doors):
                doors = hung
        gap_rows = gap_rows + [g for g in windows_cut_into_solid_walls(
            drawings, mm_per_pt=mm_per_pt,
            taken=[*(g["bounds_pdf_pts"] for g in gap_rows if g["gap_kind"] not in ("open", *SWING_ONLY_GAPS)), *(o["bounds_pdf_pts"] for o in doors.get("openings") or ())])
            if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt)]
    claimed = {d["wall_gap_index"] for d in doors.get("openings") or ()}
    remaining = [g for k, g in enumerate(gap_rows) if k not in claimed and g["gap_kind"] not in SWING_ONLY_GAPS]
    if not include_open_passages:
        remaining = [g for g in remaining if g["gap_kind"] != "open"]
    untyped: list[dict[str, Any]] = []
    # Re-bind tags now that door gaps are gone (a door tag never names a window).
    used: set = set()
    others = []
    # the PDF's own text is exact where it carries the tags; recognised text drops some and misreads others
    printed = {str(w[4]).strip().upper() for w in tag_words if _WINDOW_TAG_RE.fullmatch(str(w[4]).strip().upper()) or _DOOR_TAG_RE.fullmatch(str(w[4]).strip().upper())}
    beside_gaps = tag_words if len(printed) >= FEWEST_NATIVE_TAGS else words
    for g in remaining:
        g = dict(g)
        tag_kind, tag = _tag_near(beside_gaps, g["bounds_pdf_pts"], max(1200.0 / mm_per_pt, 2 * (g["gap_width_mm"] / mm_per_pt)), used, beside_pt=TAG_BESIDE_WALL_MM / mm_per_pt)
        g["label"], g["tag_bound"] = tag, tag is not None
        g["opening_category"] = _category(g["gap_kind"], tag_kind)
        if tag_kind == "D" and g["gap_kind"] == "glazed" and g["gap_width_mm"] >= LEAST_GLASS_SLIDER_MM:
            g["opening_category"] = "sliding_door"                  # glass from jamb to jamb and no leaf that swings
        if storey and tag_kind == "W" and g["opening_category"] == "open_passage":
            g["opening_category"] = "window"
        others.append(g)
    if mm_per_pt and mm_per_pt > 0 and any(o["opening_category"] == "window" and not o["tag_bound"] for o in others):
        as_painted = walls_as_painted(drawings, mm_per_pt=mm_per_pt)
        others = [o for o in others if o["opening_category"] != "window" or o["tag_bound"] or not backed_by_solid_wall(o["bounds_pdf_pts"], as_painted, mm_per_pt)]
    others += [{**g, "label": None, "tag_bound": False, "opening_category": "sliding_door", "evidence_basis": "white_leaf_shut_in_the_wall"}
               for g in shut_leaves if not any(_overlap(g["bounds_pdf_pts"], o["bounds_pdf_pts"]) for o in [*others, *(doors.get("openings") or ())])]
    # CL18: robe doors and stackers are drawn as panels passing one another, in a gap already found or beside the wall line.
    unnamed_panels: list[dict[str, Any]] = []
    if mm_per_pt and mm_per_pt > 0:
        from pb_residential_sliding_panels import leaves_between_solid_walls, pair_of_leaves_printed, robe_beside, sliding_panel_runs

        if angled_walls:
            passages_with_a_door_width(others, [*words, *tag_words], mm_per_pt=mm_per_pt)      # a width printed in the gap is its door's
        for o in others:
            if o["opening_category"] == "open_passage" and not o["tag_bound"] and (both := pair_of_leaves_printed(o["bounds_pdf_pts"], [*words, *tag_words], mm_per_pt=mm_per_pt)):
                lapping = max(o["bounds_pdf_pts"][2] - o["bounds_pdf_pts"][0], o["bounds_pdf_pts"][3] - o["bounds_pdf_pts"][1]) * mm_per_pt < both
                o.update(opening_category="robe_slider" if lapping else "door", printed_width_mm=both, evidence_basis="gap_as_wide_as_the_pair_of_leaves_printed_at_it")
            elif o["opening_category"] in ("window", "open_passage") and not o["tag_bound"] and (robe := robe_beside(o["bounds_pdf_pts"], [*words, *tag_words], mm_per_pt=mm_per_pt)):
                o.update(opening_category="robe_slider", named_by=robe, evidence_basis="gap_in_a_thin_wall_along_a_named_robe")
        if angled_walls:
            shut = [o["bounds_pdf_pts"] for o in [*(doors.get("openings") or ()), *(o for o in others if o["opening_category"] != "open_passage")]]
            leaves_across = [g for g in leaves_between_solid_walls([s[1:5] for s in _axis_segments(drawings, arc_paths)], walls_as_painted(drawings, mm_per_pt=mm_per_pt),
                                                                   mm_per_pt=mm_per_pt, words=[*words, *tag_words])
                             if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt) and not any(_boxes_meet(g["bounds_pdf_pts"], b) for b in shut)]
            others = [o for o in others if not any(_boxes_meet(o["bounds_pdf_pts"], g["bounds_pdf_pts"]) for g in leaves_across)] + leaves_across
        panels = sliding_panel_runs([s[1:5] for s in _axis_segments(drawings, arc_paths)], mm_per_pt=mm_per_pt, words=[*words, *tag_words])
        swung = [o["bounds_pdf_pts"] for o in doors.get("openings") or ()]
        for kind, rows in panels.items():
            for row in rows:
                box = row["bounds_pdf_pts"]
                if not _centre_inside(box, region_of_interest, MAX_WALL_MM / mm_per_pt) or any(_boxes_meet(box, b) for b in swung):
                    continue
                same = [o for o in others if _boxes_meet(box, o["bounds_pdf_pts"])]
                if kind == "unnamed":
                    unnamed_panels += [] if same else [row]
                elif not same:
                    others.append(row)
                elif len(same) == 1 and not same[0].get("tag_bound") and same[0]["opening_category"] in ("window", "sliding_door", "open_passage"):
                    same[0].update({k: row[k] for k in ("opening_category", "panel_count", "named_by", "evidence_basis")})
    others += tagged_windows_in_drawn_walls(
        drawings, mm_per_pt=mm_per_pt, words=[*words, *tag_words], region_of_interest=region_of_interest,
        taken=[o["bounds_pdf_pts"] for o in [*(doors.get("openings") or ()), *others]],
    )
    read_so_far = [o["bounds_pdf_pts"] for o in [*(doors.get("openings") or ()), *others]]
    others += tagged_windows_in_drawn_walls(
        drawings, mm_per_pt=mm_per_pt, region_of_interest=region_of_interest, taken=read_so_far,
        words=[w for w in [*words, *tag_words] if not _tag_already_served(w, read_so_far, TAG_BESIDE_WALL_MM / mm_per_pt)],
        tag_re=_SLIDER_TAG_RE, category="sliding_door",
    )
    # The same drawing with a door tag and no swing is a sliding or folding door; which of them is not claimed here.
    read_so_far = [o["bounds_pdf_pts"] for o in [*(doors.get("openings") or ()), *others]]
    others += tagged_windows_in_drawn_walls(
        drawings, mm_per_pt=mm_per_pt, region_of_interest=region_of_interest, taken=read_so_far,
        words=[w for w in [*words, *tag_words] if not _tag_already_served(w, read_so_far, TAG_BESIDE_WALL_MM / mm_per_pt)],
        tag_re=_DOOR_TAG_RE, category="door",
    )
    if from_a_scan:
        read_so_far = [o["bounds_pdf_pts"] for o in [*(doors.get("openings") or ()), *others]]
        others += tagged_openings_in_redrawn_walls(
            drawings, mm_per_pt=mm_per_pt, region_of_interest=region_of_interest, taken=read_so_far,
            words=[w for w in [*words, *tag_words] if not _tag_already_served(w, read_so_far, TAG_BESIDE_WALL_MM / mm_per_pt)])
        from pb_residential_picture_frames import frames_in_redrawn_walls

        read_so_far = [o["bounds_pdf_pts"] for o in [*(doors.get("openings") or ()), *others]]
        others += frames_in_redrawn_walls(
            _axis_segments(drawings, set()), mm_per_pt=mm_per_pt, region_of_interest=region_of_interest, taken=read_so_far, tags=SCAN_TAGS,
            words=[w for w in [*words, *tag_words] if not _tag_already_served(w, read_so_far, TAG_BESIDE_WALL_MM / mm_per_pt)])
    others += tagged_gaps_in_solid_walls(
        [w for w in solid_walls if _centre_inside(w.bounds, region_of_interest, max(w.bounds[2] - w.bounds[0], w.bounds[3] - w.bounds[1]))],
        mm_per_pt=mm_per_pt, words=tag_words, taken=[o["bounds_pdf_pts"] for o in [*(doors.get("openings") or ()), *others]],
        scheduled_widths=scheduled_widths)
    at_tag: dict[str, tuple[float, bool]] = {}
    if angled_walls and mm_per_pt and mm_per_pt > 0:                 # not again when the sheet is read turned
        # no schedule in the set: the size printed at a tag gives its width as well, for the tags nothing carries yet
        carried = {str(o.get("label") or "").upper() for o in [*(doors.get("openings") or ()), *others]}
        at_tag = widths_printed_at_tags([*words, *tag_words], mm_per_pt=mm_per_pt)
        scheduled_widths = {**{t: v[0] for t, v in at_tag.items() if t not in carried}, **(scheduled_widths or {})}
    if scheduled_widths and mm_per_pt and mm_per_pt > 0:
        served = [(re.sub(r"[\s-]", "", str(o["label"]).upper()), o["bounds_pdf_pts"]) for o in others if o.get("evidence_basis") == "gap_in_solid_wall_as_wide_as_its_tag_is_scheduled"]
        painted = tagged_gaps_in_solid_walls(
            walls_as_painted(drawings, mm_per_pt=mm_per_pt), mm_per_pt=mm_per_pt, scheduled_widths=scheduled_widths, sized_at_tag=set(at_tag),
            words=[w for w in tag_words if _centre_inside(w[:4], region_of_interest, TAG_AROUND_PLAN_MM / mm_per_pt)
                   and not _tag_already_served(w, [b for t, b in served if t == re.sub(r"[\s-]", "", str(w[4]).upper())], TAG_BESIDE_WALL_MM / mm_per_pt)])
        for g in painted:
            box = g["bounds_pdf_pts"]
            hung = [o for o in doors.get("openings") or () if _boxes_meet(box, o["bounds_pdf_pts"]) and not _corner_to_corner(box, o["bounds_pdf_pts"])]
            if hung:
                if len(hung) == 1 and not hung[0].get("label"):      # its swing was read; the tag says which door it is
                    hung[0].update(label=g["label"], tag_bound=True)
                continue
            same = [o for o in others if _boxes_meet(box, o["bounds_pdf_pts"]) and not _corner_to_corner(box, o["bounds_pdf_pts"])]
            if not same:
                others.append(g)
            elif len(same) == 1 and not same[0].get("tag_bound"):      # read already, without its tag
                same[0].update(g)
        reach = TAG_BESIDE_WALL_MM / mm_per_pt
        types = [w for w in tag_words if _TYPE_TAG_RE.match(str(w[4]).strip().upper())]      # also one the schedule gives no size
        if sum(1 for o in others if o.get("tag_bound") and _TYPE_TAG_RE.match(str(o.get("label") or ""))) >= FEWEST_TYPED:
            # the sheet names the type of every window it draws: a duct, a basin or a shower screen has no such name beside it
            untyped = [o for o in others if o["opening_category"] == "window" and not o.get("tag_bound")
                       and not any(_tag_already_served(w, [o["bounds_pdf_pts"]], reach) for w in types)]
            others = [o for o in others if o not in untyped]
    from pb_residential_sliding_panels import mouths_of_recesses, name_sliders_by_their_size, openings_of_printed_width, sliders_of_printed_size, window_of_printed_size_between_jambs

    swung = [o["bounds_pdf_pts"] for o in doors.get("openings") or ()]
    printed_sliders = []
    for s in [*sliders_of_printed_size(drawings, [*words, *tag_words], mm_per_pt=mm_per_pt),
              *openings_of_printed_width(drawings, [*words, *tag_words], mm_per_pt=mm_per_pt)]:
        box = s["bounds_pdf_pts"]
        if not _centre_inside(box, region_of_interest, MAX_WALL_MM / mm_per_pt) or any(_overlap(box, b) for b in swung):
            continue
        lies = lambda b: b[2] - b[0] >= b[3] - b[1]
        same = [o for o in others if _boxes_meet(box, o["bounds_pdf_pts"]) and lies(box) == lies(o["bounds_pdf_pts"])]   # not one round the corner
        if not same:
            printed_sliders.append(s)
        elif (s["gap_kind"] == "printed_size_frame" and len(same) == 1 and not same[0].get("tag_bound")
              and same[0]["opening_category"] in ("window", "open_passage")):
            same[0].update({k: s[k] for k in ("opening_category", "panel_count", "named_by", "evidence_basis", "label", "tag_bound",
                                              "height_mm", "width_mm", "printed_width_mm")})
    others += printed_sliders
    for g in window_of_printed_size_between_jambs(drawings, [*words, *tag_words], mm_per_pt=mm_per_pt,
                                                  taken=[*swung, *(o["bounds_pdf_pts"] for o in others if o.get("tag_bound"))]):
        if not _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt):
            continue
        same = [o for o in others if _boxes_meet(g["bounds_pdf_pts"], o["bounds_pdf_pts"])]
        if not same:
            others.append(g)
        elif len(same) == 1 and same[0]["opening_category"] == "window" and abs(float(same[0].get("gap_width_mm") or 0.0) - g["width_mm"]) <= 60.0:      # read already, without its tag
            same[0].update({k: g[k] for k in ("label", "tag_bound", "named_by", "height_mm", "width_mm", "printed_width_mm", "evidence_basis")})
    if mm_per_pt and mm_per_pt > 0:
        name_sliders_by_their_size(others, [*words, *tag_words], mm_per_pt=mm_per_pt)
    mouths = set(mouths_of_recesses(others, mm_per_pt=mm_per_pt))
    others = [o for i, o in enumerate(others) if i not in mouths]
    if mm_per_pt and mm_per_pt > 0:
        from pb_residential_garage_doors import garage_door_names, garage_doors_between_jambs, name_garage_doors

        unread = name_garage_doors(others, garage_door_names([*words, *tag_words]), mm_per_pt=mm_per_pt)
        others += [g for g in garage_doors_between_jambs(
            [s[1:5] for s in _axis_segments(drawings, arc_paths)], unread, mm_per_pt=mm_per_pt,
            taken=[o["bounds_pdf_pts"] for o in [*(doors.get("openings") or ()), *others]],
        ) if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt)]
    abstained = list(doors.get("abstained_arcs") or ())
    if angled_walls and mm_per_pt and mm_per_pt > 0:
        from functools import partial

        from pb_residential_angled_walls import angled_wall_openings

        turned = angled_wall_openings(
            drawings, mm_per_pt=mm_per_pt, weight=weight, words=words, tag_words=tag_words, region_of_interest=region_of_interest,
            taken=[o["bounds_pdf_pts"] for o in [*(doors.get("openings") or ()), *others]],
            read=partial(detect_drawn_plan_openings, angled_walls=False, second_look=False))
        others += turned
        hung = [o["bounds_pdf_pts"] for o in turned if o["opening_category"] == "door"]
        near = 150.0 / mm_per_pt
        abstained = [a for a in abstained if not any(
            b[0] - near <= a["centre_pdf_pts"][0] <= b[2] + near and b[1] - near <= a["centre_pdf_pts"][1] <= b[3] + near for b in hung)]
    if second_look and angled_walls and mm_per_pt and mm_per_pt > 0:
        others += _under_white_patches(
            drawings, [*(doors.get("openings") or ()), *others], mm_per_pt=mm_per_pt, words=words, tag_words=tag_words,
            region_of_interest=region_of_interest, solid_walls=solid_walls, scheduled_widths=scheduled_widths)
    if mm_per_pt and mm_per_pt > 0:
        from pb_residential_angled_walls import angled_lines
        from pb_residential_tagged_wall_ends import openings_between_wall_ends, sliders_of_scheduled_width

        askew = angled_lines(drawings, mm_per_pt=mm_per_pt, weight=0.97 * weight) if angled_walls else []
        # only where walls run off at an angle do the readers above miss a plain gap beside its tag; a sheet read turned is always one of those
        if askew or not angled_walls:
            read_so_far = [*(doors.get("openings") or ()), *others]
            carried = {str(o.get("label") or "").upper() for o in read_so_far}
            others = [o for i, o in enumerate(others) if o.get("gap_kind") not in ("between_wall_ends", "to_a_corner_of_glass")
                      or not any(p.get("label") == o["label"] for p in [*(doors.get("openings") or ()), *others[:i]])]
            beside = [o["bounds_pdf_pts"] for o in read_so_far if not o.get("label")]      # its tag was not matched to it, but it is read
            others += [g for g in openings_between_wall_ends(
                [q[:5] for q in _axis_segments(drawings, arc_paths)],
                [(str(w[4]).strip().upper(), (float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2) for w in tag_words or words
                 if str(w[4]).strip().upper() not in carried and not _tag_already_served(w, beside, TAG_BESIDE_WALL_MM / mm_per_pt)],
                mm_per_pt=mm_per_pt, weight=0.97 * weight, taken=[o["bounds_pdf_pts"] for o in read_so_far],
                angled_ends=[p for q in askew for p in ((q[0], q[1]), (q[2], q[3]))],
            ) if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt)]
        given = {t: w for t, w in (scheduled_widths or {}).items() if t not in at_tag} if angled_walls and not askew else {}
        in_line = widths_in_the_tags_line(tag_words) if angled_walls and not askew else {}
        if in_line:           # the plan itself prints the width in the tag's line: one read much narrower or wider is not all of it
            wrong = [o for o in others if (wide := in_line.get(str(o.get("label") or "").upper()))
                     and not SAME_AS_PRINTED_MM[0] <= float(o.get("gap_width_mm") or wide) - wide <= SAME_AS_PRINTED_MM[1]]
            for strength in (0.7 * weight, 0.3):
                sound = [*(doors.get("openings") or ()), *(o for o in others if o not in wrong)]
                carried = {str(o.get("label") or "").upper() for o in sound}
                segs_here = [q[:5] for q in _axis_segments(drawings, arc_paths)]
                left = [(t, (float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2) for w in tag_words
                        if (t := str(w[4]).strip().upper()) in in_line and t not in carried]
                # what was read there without a name is this one, and takes its name and its full width
                named = [o["bounds_pdf_pts"] for o in sound if o.get("label")]
                got = openings_between_wall_ends(segs_here, left, mm_per_pt=mm_per_pt, weight=strength, taken=named, widths=in_line)
                got += sliders_of_scheduled_width(segs_here, [t for t in left if t[0] not in {g["label"] for g in got}],
                                                  mm_per_pt=mm_per_pt, weight=strength, taken=[*named, *(g["bounds_pdf_pts"] for g in got)], widths=in_line)
                for g in got:
                    box, wide = g["bounds_pdf_pts"], in_line[g["label"]]
                    if not _centre_inside(box, region_of_interest, MAX_WALL_MM / mm_per_pt):
                        continue
                    hung = [o for o in doors.get("openings") or () if _boxes_meet(box, o["bounds_pdf_pts"]) and not _corner_to_corner(box, o["bounds_pdf_pts"])]
                    if hung:             # the swing was read: the tag says which door it is
                        if len(hung) == 1 and not hung[0].get("label"):
                            hung[0].update(label=g["label"], tag_bound=True, printed_width_mm=wide)
                        continue
                    others = [o for o in others if not (_boxes_meet(box, o["bounds_pdf_pts"]) and not _corner_to_corner(box, o["bounds_pdf_pts"]))
                              and not any(o is x and x["label"] == g["label"] for x in wrong)]
                    others.append(dict(g, printed_width_mm=wide, width_mm=wide,
                                       opening_category=g["opening_category"] if g["opening_category"] != "open_passage" else "sliding_door" if wide > 1300.0 else "door",
                                       evidence_basis="gap_between_wall_ends_as_wide_as_the_size_in_its_tags_line"))
        if given:             # the schedule says how wide each one is: a gap of that size beside its tag
            read_so_far = [*(doors.get("openings") or ()), *others]
            carried = {re.sub(r"[\s-]", "", str(o.get("label") or "").upper()) for o in read_so_far}
            beside = [o["bounds_pdf_pts"] for o in read_so_far if not o.get("label")]
            plain = [(re.sub(r"[\s-]", "", str(w[4]).strip().upper()), w) for w in tag_words or words]
            others += [dict(g, printed_width_mm=given[g["label"]], width_mm=given[g["label"]],
                            opening_category=g["opening_category"] if g["opening_category"] != "open_passage" else "sliding_door" if given[g["label"]] > 1300.0 else "door",
                            evidence_basis="gap_between_wall_ends_as_wide_as_its_tag_is_scheduled")
                       for g in openings_between_wall_ends(
                [q[:5] for q in _axis_segments(drawings, arc_paths)],
                [(tag, (float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2) for tag, w in plain
                 if tag in given and tag not in carried
                 and not _tag_already_served(w, beside, TAG_BESIDE_WALL_MM / mm_per_pt)],
                mm_per_pt=mm_per_pt, weight=0.7 * weight, taken=[o["bounds_pdf_pts"] for o in read_so_far], widths=given,
            ) if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt)]
            read_so_far = [*(doors.get("openings") or ()), *others]
            carried = {re.sub(r"[\s-]", "", str(o.get("label") or "").upper()) for o in read_so_far}
            beside = [o["bounds_pdf_pts"] for o in read_so_far if not o.get("label")]
            others += [dict(g, opening_category="robe_slider", named_by=robe) if g["opening_category"] == "sliding_door" and (
                robe := robe_beside(g["bounds_pdf_pts"], [*words, *tag_words], mm_per_pt=mm_per_pt)) else g for g in sliders_of_scheduled_width(
                [q[:5] for q in _axis_segments(drawings, arc_paths)],
                [(tag, (float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2) for tag, w in plain
                 if tag in given and tag not in carried and not _tag_already_served(w, beside, TAG_BESIDE_WALL_MM / mm_per_pt)],
                mm_per_pt=mm_per_pt, weight=0.7 * weight, taken=[o["bounds_pdf_pts"] for o in read_so_far], widths=given,
            ) if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt)]
        if angled_walls:
            from pb_residential_glass_at_posts import glass_from_wall_to_post
            read_so_far = [*(doors.get("openings") or ()), *others]
            carried = {str(o.get("label") or "").upper() for o in read_so_far}
            unserved = [(t, (float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2) for w in [*words, *tag_words]
                        if (t := str(w[4]).strip().upper()) not in carried]
            others += [g for g in glass_from_wall_to_post(
                [q[:5] for q in _axis_segments(drawings, set())], unserved,
                mm_per_pt=mm_per_pt, weight=0.97 * weight, taken=[o["bounds_pdf_pts"] for o in read_so_far])
                if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt)]
        others = one_record_per_doorway(doors.get("openings") or (), others, mm_per_pt=mm_per_pt)
        name_by_printed_sizes([*(doors.get("openings") or ()), *others], [*words, *tag_words], mm_per_pt=mm_per_pt)
        at_tags = sizes_at_door_tags([*(doors.get("openings") or ()), *others], [*words, *tag_words], mm_per_pt=mm_per_pt)
        for g in garage_doors_between_jambs([s[1:5] for s in _axis_segments(drawings, arc_paths)], [t[:3] for t in at_tags], mm_per_pt=mm_per_pt,
                                            taken=[o["bounds_pdf_pts"] for o in [*(doors.get("openings") or ()), *others]],
                                            printed_mm={t[0]: t[3] for t in at_tags}):
            if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt):
                # what kind of door it is follows from the room it opens into
                others.append({**g, "opening_category": "open_passage", "evidence_basis": "wall_ends_as_far_apart_as_the_width_printed_at_the_tag"})
        from pb_residential_sized_openings import garage_doors_drawn_open, glass_in_solid_walls, openings_by_their_size_code, without_what_is_read

        drawn_segs, said = [*_axis_segments(drawings, arc_paths), *_rect_edges(drawings)], [*words, *tag_words]
        def glass(segs, near, *, mm_per_pt):
            return [dict(g, opening_category="robe_slider", named_by=robe) if g["opening_category"] == "sliding_door" and (
                robe := robe_beside(g["bounds_pdf_pts"], near, mm_per_pt=mm_per_pt)) else g for g in glass_in_solid_walls(segs, drawings, mm_per_pt=mm_per_pt)]

        from pb_residential_openings_in_plain_pen import cavity_doors_half_open, coloured_boxes_over_walls

        def boxes(segs, near, *, mm_per_pt):
            return coloured_boxes_over_walls(drawings, segs, near, mm_per_pt=mm_per_pt)

        for reader in (openings_by_their_size_code, garage_doors_drawn_open, glass, boxes, cavity_doors_half_open):
            read_so_far = [*(doors.get("openings") or ()), *others]
            others += [g for g in without_what_is_read(reader(drawn_segs, said, mm_per_pt=mm_per_pt), read_so_far)
                       if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt)]
        if angled_walls:
            passages_with_a_door_width(others, [*words, *tag_words], mm_per_pt=mm_per_pt)
            others = [o for o in others if o["opening_category"] != "open_passage" or o.get("label") or (o.get("gap_width_mm") or 1e9) >= LEAST_PASSAGE_MM]
            others += [g for g in doors_of_plain_printed_width(
                walls_as_painted(drawings, mm_per_pt=mm_per_pt), [*words, *tag_words], mm_per_pt=mm_per_pt,
                taken=[o["bounds_pdf_pts"] for o in [*(doors.get("openings") or ()), *others]])
                if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt)]
        for o in others:
            if o["opening_category"] == "window" and at_tag.get(str(o.get("label") or "").upper(), (0.0, False))[1]:
                o["opening_category"] = "sliding_door"              # tagged with the windows, sized "21-21SD"
        others = without_lift_cars(others, [*words, *tag_words], mm_per_pt=mm_per_pt)
        cavity_doors_by_their_code(others, [*words, *tag_words], mm_per_pt=mm_per_pt)
        sliding_doors_inside(others, [*words, *tag_words], mm_per_pt=mm_per_pt)
        doors_by_the_mark_beside([*(doors.get("openings") or ()), *others], [*words, *tag_words], mm_per_pt=mm_per_pt)
    if mm_per_pt and (loose := [a for a in arcs if any(math.dist(a.centre, x["centre_pdf_pts"]) < 0.01 for x in abstained)]):
        from pb_residential_openings_in_plain_pen import doorways_in_a_glass_frame

        others += doorways_in_a_glass_frame([s[:5] for s in _axis_segments(drawings, set())], loose, mm_per_pt=mm_per_pt,
                                            glass=[o["bounds_pdf_pts"] for o in others if o["opening_category"] == "window"],
                                            taken=[o["bounds_pdf_pts"] for o in [*(doors.get("openings") or ()), *others]])
        if angled_walls:             # a turned copy of the sheet is read for its square walls alone
            from pb_residential_doors_at_solid_ends import doors_at_solid_ends

            hung = [g for g in doors_at_solid_ends(drawings, loose, mm_per_pt=mm_per_pt, taken=[o["bounds_pdf_pts"] for o in [*(doors.get("openings") or ()), *others]])
                    if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt)]
            others += hung
            abstained = [x for x in abstained if not any(math.dist(g["hinge_pdf_pts"][0], x["centre_pdf_pts"]) < 0.01 for g in hung)]
    if mm_per_pt and unnamed_panels:
        from pb_residential_doors_at_solid_ends import panels_at_solid_ends

        others += panels_at_solid_ends(still_unnamed(unnamed_panels, [*(doors.get("openings") or ()), *others], mm_per_pt), drawings, [*words, *tag_words], mm_per_pt=mm_per_pt)
    if mm_per_pt and (loose := [a for a in arcs if any(math.dist(a.centre, x["centre_pdf_pts"]) < 0.01 for x in abstained)]):
        from pb_residential_doors_at_solid_ends import doors_beside_their_side_window, doors_drawn_shut

        shut = [g for g in doors_drawn_shut(drawings, loose, mm_per_pt=mm_per_pt, taken=[o["bounds_pdf_pts"] for o in [*(doors.get("openings") or ()), *others]])
                if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt)]
        others += shut
        abstained = [x for x in abstained if not any(math.dist(g["hinge_pdf_pts"][0], x["centre_pdf_pts"]) < 0.01 for g in shut)]
        others = doors_beside_their_side_window(others, loose, drawings, mm_per_pt=mm_per_pt)
        placed = [o["hinge_pdf_pts"][0] for o in others if o.get("evidence_basis") == "a_door_and_its_side_window_in_one_gap" and o.get("hinge_pdf_pts")]
        abstained = [x for x in abstained if not any(math.dist(h, x["centre_pdf_pts"]) < 0.01 for h in placed)]
    if mm_per_pt and angled_walls:
        from pb_residential_garage_doors import garage_bays

        others += [g for g in garage_bays(drawings, [*words, *tag_words], mm_per_pt=mm_per_pt, taken=[*(doors.get("openings") or ()), *others])
                   if _centre_inside(g["bounds_pdf_pts"], region_of_interest, MAX_WALL_MM / mm_per_pt)]
    for k, g in enumerate(others, 1):
        g["opening_id"] = f"gap-opening-{k:03d}"
    openings = list(doors.get("openings") or ()) + others
    abstained = hang_the_swings_left_over(openings, abstained, arcs, mm_per_pt)
    for o in openings if storey else ():
        for key in ("label", "named_by"):
            if re.fullmatch(r"[WD]-?\d{1,3}[A-Z]?", str(o.get(key) or "")):
                o[key] = storey + o[key]
    around = None     # an opening's tag stands outside its wall, up to a couple of metres off
    if region_of_interest is not None:
        m = TAG_AROUND_PLAN_MM / mm_per_pt
        around = (region_of_interest[0] - m, region_of_interest[1] - m, region_of_interest[2] + m, region_of_interest[3] + m)
    # Where the PDF's own text carries the tags it is exact; recognised text can misread one into a tag that is not there.
    from collections import Counter
    return {
        "schema_version": WALL_GAP_OPENINGS_SCHEMA_VERSION,
        "status": "CANDIDATE" if openings else "ABSTAINED",
        "reason": None if openings else "no_drawn_openings",
        "openings": openings,
        "counts_by_category": dict(sorted(Counter(o["opening_category"] for o in openings).items())),
        "printed_tags_exceed_openings": printed_tag_shortfall(tag_words if any(_WINDOW_TAG_RE.fullmatch(str(w[4]).strip().upper()) for w in tag_words) else words, openings, around, storey or ""),
        "sliding_panels_without_a_name": still_unnamed(unnamed_panels, [*(doors.get("openings") or ()), *others], mm_per_pt),
        "windows_left_out_for_want_of_a_type": untyped,
        "swing_arc_count": doors.get("arc_count", 0),
        "wall_line_reading": {"stroke_pt": round(weight, 3), "source_wall_layers_only": wall_paths is not None,
                              "swings_closed": closed, "swings_closed_at_default": first_closed},
        "abstained_arcs": _accounted_for(_what_they_are(abstained, arcs, drawings, mm_per_pt), openings, arcs, drawings, [*words, *tag_words], mm_per_pt),
        "not_covered": ["cavity_sliders_without_gap"],
        "one_record_per_gap": True,
        "review_only": True, "quantity_authorized": False, "commercial_publishable": False,
    }


__all__ = ["WALL_GAP_OPENINGS_SCHEMA_VERSION", "detect_drawn_plan_openings", "detect_wall_gap_openings"]
