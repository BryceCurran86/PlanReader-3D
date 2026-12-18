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
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import Any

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
_CATEGORY_BY_TAG = {"CS": "cavity_slider", "BF": "bifold_door", "GD": "garage_door"}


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
    lo_band, hi_band = MIN_WALL_MM / mm_per_pt, MAX_WALL_MM / mm_per_pt
    jamb_min = MIN_JAMB_MM / mm_per_pt
    join = 0.6
    doors = []
    for line in door_closed_lines or ():
        (ax, ay), (bx, by) = line
        doors.append((min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)))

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
                kind = "glazed" if inside else "open"
                if kind == "open":
                    if not include_open_passages:
                        continue
                    caps = _jamb_caps(cross_levels.get(1 - axis, {}), (g_lo, g_hi), (l1, l2))
                    if caps < 2:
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
            near = [x if axis == 0 else y for x, y, _r in swings if l1 - 1.5 <= (y if axis == 0 else x) <= l2 + 1.5]
            if near:
                for box, gap_mm in _gaps_beside_cross_walls(both, near, f1 + f2, (l1, l2), cross_levels.get(1 - axis, {}), mm_per_pt):
                    found.setdefault(("cross", axis, round(l1, 1), round(box[0], 1), round(box[1], 1)), {
                        "axis": "horizontal" if axis == 0 else "vertical",
                        "bounds_pdf_pts": [round(v, 3) for v in ((box[0], l1, box[1], l2) if axis == 0 else (l1, box[0], l2, box[1]))],
                        "gap_width_mm": round(gap_mm, 1), "wall_thickness_mm": round(sep * mm_per_pt, 1),
                        "glazing_line_count": 0, "inner_line_intervals_pdf_pts": [], "gap_kind": "beside_cross_wall",
                    })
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


def _gaps_beside_cross_walls(band, hinges, faces, levels, crossing, mm_per_pt: float):
    """Door-sized spaces between the end of a wall and a wall standing across its line.

    A door hung hard against a cross wall has no wall of its own on that side. The space is only a place a door may
    close: a drawn swing has to confirm it, and without one it is never reported.
    """
    l1, l2 = levels
    sep = l2 - l1

    def covers(rows) -> bool:
        return sum(max(0.0, min(b, l2) - max(a, l1)) for a, b, _ in rows) >= 0.8 * sep

    walls = sorted(at for at, rows in crossing.items() if covers(rows))
    lo_mm, hi_mm, thin, thick = 450.0, 2700.0, MIN_WALL_MM / mm_per_pt, MAX_WALL_MM / mm_per_pt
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
    if gap_kind != "glazed":
        return "open_passage"
    if tag_kind in _SLIDING_TAGS:
        return "sliding_door"
    if tag_kind in _WINDOW_TAGS or tag_kind is None:
        return "window"
    return "door"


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


def printed_tag_shortfall(words, openings, region_of_interest=None) -> list[dict[str, Any]]:
    """Tagged windows and doors the plan prints more of than were read. A tag is counted once however often it is printed."""
    printed: dict[str, set[str]] = {"window": set(), "door": set()}
    for w in words or ():
        m = re.fullmatch(r"(W|D)\s*-?\s*(\d{1,3})([A-Z]?)", str(w[4]).strip().upper())
        if not m:
            continue
        x, y = (float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2
        if region_of_interest and not (region_of_interest[0] <= x <= region_of_interest[2] and region_of_interest[1] <= y <= region_of_interest[3]):
            continue
        printed["window" if m.group(1) == "W" else "door"].add(f"{m.group(1)}{m.group(2)}{m.group(3)}")
    glazed = sum(o.get("gap_kind") == "glazed" for o in openings)
    read = {"window": glazed, "door": len(openings) - glazed}
    return [{"kind": kind, "tags_printed": len(tags), "openings_read": read[kind], "tags": sorted(tags)}
            for kind, tags in printed.items() if len(tags) > read[kind]]


def detect_drawn_plan_openings(
    drawings: Sequence[Mapping[str, Any]],
    *,
    mm_per_pt: float,
    words: Sequence[Sequence[Any]] = (),
    region_of_interest: tuple[float, float, float, float] | None = None,
    include_open_passages: bool = True,
    tag_words: Sequence[Sequence[Any]] = (),
) -> dict[str, Any]:
    """Doors, windows, sliders and open passages from drawn ink, one per gap.

    Order: swing arcs are found first and excluded from wall-face ink, wall
    gaps are found once, each swing door must close along exactly one gap,
    and every remaining gap is classified by what is drawn in it. A gap is
    therefore reported once, either as a door or as a gap opening.
    """
    from pb_residential_swing_door_arcs import (
        _leaf_lines,
        leaf_box_paths,
        _straight_segments,
        detect_swing_doors,
        find_swing_arcs,
    )

    arcs = find_swing_arcs(drawings, mm_per_pt) if mm_per_pt and mm_per_pt > 0 else []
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
    if mm_per_pt and mm_per_pt > 0 and 2 * closed < len(arcs):
        for other, paths in _wall_readings(drawings):
            rows, found = read(other, paths)
            n = resolved(found)
            if n > closed and n >= first_closed + MIN_EXTRA_DOORS:
                closed, weight, wall_paths, gap_rows, doors = n, other, paths, rows, found
    if (weight, wall_paths) != (DEFAULT_WALL_STROKE_PT, None):
        # a sheet may draw outside walls heavier than inside ones: windows read at the heavier weight still stand
        gap_rows = gap_rows + [g for g in first_glazed
                               if not any(_overlap(g["bounds_pdf_pts"], k["bounds_pdf_pts"]) for k in gap_rows)]
    claimed = {d["wall_gap_index"] for d in doors.get("openings") or ()}
    remaining = [g for k, g in enumerate(gap_rows) if k not in claimed and g["gap_kind"] != "beside_cross_wall"]
    if not include_open_passages:
        remaining = [g for g in remaining if g["gap_kind"] != "open"]
    # Re-bind tags now that door gaps are gone (a door tag never names a window).
    used: set = set()
    others = []
    for g in remaining:
        g = dict(g)
        tag_kind, tag = _tag_near(words, g["bounds_pdf_pts"], max(1200.0 / mm_per_pt, 2 * (g["gap_width_mm"] / mm_per_pt)), used, beside_pt=TAG_BESIDE_WALL_MM / mm_per_pt)
        g["label"], g["tag_bound"] = tag, tag is not None
        g["opening_category"] = _category(g["gap_kind"], tag_kind)
        others.append(g)
    for k, g in enumerate(others, 1):
        g["opening_id"] = f"gap-opening-{k:03d}"
    openings = list(doors.get("openings") or ()) + others
    around = None     # an opening's tag stands outside its wall, up to a couple of metres off
    if region_of_interest is not None:
        m = TAG_AROUND_PLAN_MM / mm_per_pt
        around = (region_of_interest[0] - m, region_of_interest[1] - m, region_of_interest[2] + m, region_of_interest[3] + m)
    from collections import Counter
    return {
        "schema_version": WALL_GAP_OPENINGS_SCHEMA_VERSION,
        "status": "CANDIDATE" if openings else "ABSTAINED",
        "reason": None if openings else "no_drawn_openings",
        "openings": openings,
        "counts_by_category": dict(sorted(Counter(o["opening_category"] for o in openings).items())),
        "printed_tags_exceed_openings": printed_tag_shortfall([*words, *tag_words], openings, around),
        "swing_arc_count": doors.get("arc_count", 0),
        "wall_line_reading": {"stroke_pt": round(weight, 3), "source_wall_layers_only": wall_paths is not None,
                              "swings_closed": closed, "swings_closed_at_default": first_closed},
        "abstained_arcs": doors.get("abstained_arcs") or [],
        "not_covered": ["angled_walls", "cavity_sliders_without_gap"],
        "one_record_per_gap": True,
        "review_only": True, "quantity_authorized": False, "commercial_publishable": False,
    }


__all__ = ["WALL_GAP_OPENINGS_SCHEMA_VERSION", "detect_drawn_plan_openings", "detect_wall_gap_openings"]
