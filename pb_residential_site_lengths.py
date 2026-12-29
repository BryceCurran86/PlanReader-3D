"""How long the new retaining walls and fences on a site plan are.

A length counts when the sheet itself says which lines are the wall or fence: a printed length with its dimension line drawn
as long as it says, a layer named for it, or lines drawn the way the sheet's legend shows it. Anything else stays unmeasured.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Mapping, Optional, Sequence

import shapely
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from pb_shared_native_vector_inventory import shared_native_drawings

KINDS = {"retaining": re.compile(r"\bRETAINING\b", re.IGNORECASE), "fence": re.compile(r"\bFENC(?:E|ES|ING)\b", re.IGNORECASE)}
_LAYER = {"retaining": re.compile(r"RETAINING", re.IGNORECASE), "fence": re.compile(r"(?<![A-Z])FENC(?:E|ES|ING)(?![A-Z])", re.IGNORECASE)}
_NOT_BUILT_RE = re.compile(r"SEDIMENT|SILT|TREE|TEMPORARY|\bEXIST|(?<![A-Z])EX(?![A-Z])|_EL_|ELEV|DESC|TEXT|DEMO", re.IGNORECASE)
_PLAIN_NAME_RE = re.compile(r"^(?:(?:NEW|PROPOSED|DIVIDING|SIDE|REAR|FRONT|BOUNDARY)\s+)*(?:FENCE|FENCING|RETAINING\s+WALL)$", re.IGNORECASE)
_MILLIMETRES_RE = re.compile(r"^\d{1,2}[ ,]?\d{3}$")
WIDEST_WALL_MM, SHORTEST_RUN_MM, CLOSES_MM = 900.0, 900.0, 150.0
LABEL_REACH_PT = 110.0


def _ribbon(shape: Any, reach: float) -> Optional[tuple[float, float]]:
    """Length and width of a long thin shape that was swollen by ``reach`` all round, or None when it is not one."""
    solid = Polygon(shape.exterior, [h for h in shape.interiors if Polygon(h).area > (6.0 * reach) ** 2])
    frame = solid.minimum_rotated_rectangle
    if not solid.interiors and frame.geom_type == "Polygon" and solid.area >= 0.8 * frame.area:       # one straight run, however rough its edge
        sides = sorted(math.dist(frame.exterior.coords[k], frame.exterior.coords[k + 1]) for k in (0, 1))
        return sides[1] - 2.0 * reach, sides[0] - 2.0 * reach
    even = solid.buffer(3.0 * reach, join_style="mitre").buffer(-3.0 * reach, join_style="mitre").simplify(reach)
    solid = even if even.geom_type == "Polygon" and not even.is_empty else solid
    half, area = solid.length / 2.0, solid.area
    if solid.interiors:                          # a run that comes back on itself has no ends
        return half, area / half - 2.0 * reach
    if half * half < 4.0 * area:
        return None
    wide = (half - math.sqrt(half * half - 4.0 * area)) / 2.0
    return half - wide - 2.0 * reach, wide - 2.0 * reach


def _ink(drawings: Sequence[Mapping[str, Any]]) -> list[Any]:
    out: list[Any] = []
    for d in drawings:
        for it in d.get("items") or ():
            if it[0] == "l":
                out.append(LineString([(it[1].x, it[1].y), (it[2].x, it[2].y)]))
            elif it[0] == "c":
                out.append(LineString([(p.x, p.y) for p in it[1:5]]))
            elif it[0] == "re":
                out.append(box(it[1].x0, it[1].y0, it[1].x1, it[1].y1))
            elif it[0] == "qu":
                out.append(LineString([(q.x, q.y) for q in (it[1].ul, it[1].ur, it[1].lr, it[1].ll, it[1].ul)]))
    return [g for g in out if g.length > 0]


def _runs(ink: Sequence[Any], mm_per_pt: float, reach: float) -> list[tuple[Any, float, float]]:
    """The long thin things the ink makes: shape, length in metres and width in millimetres."""
    if not ink:
        return []
    joined = unary_union(shapely.buffer(list(ink), reach, cap_style="square", join_style="mitre"))
    out = []
    for g in getattr(joined, "geoms", [joined]):
        got = _ribbon(g, reach) if g.geom_type == "Polygon" else None
        if got and got[0] * mm_per_pt >= SHORTEST_RUN_MM and got[1] * mm_per_pt <= WIDEST_WALL_MM and got[0] >= 3.0 * max(got[1], 0.0):
            out.append((g, got[0] * mm_per_pt / 1000.0, max(0.0, got[1] * mm_per_pt)))
    return out


def _notes(lines: Sequence[tuple[str, Any, float]]) -> list[tuple[str, tuple[float, float, float, float]]]:
    """Lines of one note set under each other, read as one."""
    out: list[tuple[str, tuple[float, float, float, float]]] = []
    for t, b, _a in sorted(lines, key=lambda q: (q[1][1], q[1][0])):
        high = min(b[3] - b[1], b[2] - b[0])
        for k, (said, c) in enumerate(out):
            if abs(c[0] - b[0]) <= 3.0 and -0.4 * high <= b[1] - c[3] <= 0.9 * high and len(said) < 120:
                out[k] = (f"{said} {t}", (min(c[0], b[0]), c[1], max(c[2], b[2]), b[3]))
                break
        else:
            out.append((t, tuple(b)))
    return out


def _printed(lines: Sequence[tuple[str, Any, float]], drawings: Sequence[Mapping[str, Any]], mm_per_pt: float) -> dict[str, list[float]]:
    """Lengths printed on a dimension with "FENCE" or "RETAINING WALL" beside the figure, where that dimension is drawn as long as it says."""
    named = [(k, t, b, a) for t, b, a in lines for k, r in KINDS.items() if _PLAIN_NAME_RE.match(t.strip()) and r.search(t)]
    if not named:
        return {}
    straight = [g for g in _ink(drawings) if g.geom_type == "LineString" and len(g.coords) == 2]
    if not straight:
        return {}
    tree = shapely.STRtree(straight)
    out: dict[str, list[float]] = {}
    for kind, _t, b, a in named:
        for u, c, way in lines:
            if not _MILLIMETRES_RE.match(u.strip()) or min(abs(way - a), 180.0 - abs(way - a)) > 2.0:
                continue
            if max(b[0] - c[2], c[0] - b[2]) > 5.0 or max(b[1] - c[3], c[1] - b[3]) > 5.0:
                continue
            value = float(re.sub(r"[ ,]", "", u))
            at, along = Point((c[0] + c[2]) / 2.0, (c[1] + c[3]) / 2.0), math.radians(way)
            tall = min(c[2] - c[0], c[3] - c[1])
            for k in tree.query(at.buffer(2.0 * tall)):
                line = straight[int(k)]
                (px, py), (qx, qy) = line.coords
                if line.length <= 10.0 or abs(math.sin(math.atan2(qy - py, qx - px) - along)) >= 0.02 or line.distance(at) > 2.0 * tall:
                    continue
                marks = [0.0, line.length]                                    # its ends, and every line across it close to an end
                for m in tree.query(line, predicate="intersects"):
                    other = straight[int(m)]
                    (rx, ry), (sx, sy) = other.coords
                    if abs(math.sin(math.atan2(sy - ry, sx - rx) - along)) > 0.3:
                        d = line.project(line.intersection(other).centroid)
                        if min(d, line.length - d) <= 12.0:
                            marks.append(d)
                if any(abs(abs(m - n) * mm_per_pt - value) <= max(60.0, 0.006 * value) for i, m in enumerate(marks) for n in marks[:i]):
                    out.setdefault(kind, []).append(value / 1000.0)
                    break
    return out


def _by_layer(kind: str, drawings: Sequence[Mapping[str, Any]], mm_per_pt: float) -> list[tuple[Any, float, float]]:
    mine = [d for d in drawings if (name := str(d.get("layer") or "")) and _LAYER[kind].search(name) and not _NOT_BUILT_RE.search(name)]
    return _runs(_ink(mine), mm_per_pt, CLOSES_MM / mm_per_pt)


def _pen(d: Mapping[str, Any]) -> tuple[Any, ...]:
    return round(float(d.get("width") or 0.0), 2), tuple(round(float(c), 2) for c in d.get("color") or ())


def _by_legend(kind: str, lines: Sequence[tuple[str, Any, float]], drawings: Sequence[Mapping[str, Any]], mm_per_pt: float) -> list[tuple[Any, float, float]]:
    """Runs filled the way the legend's own sample is: the same pen, as wide, and as thick with strokes. A plain line is no such sample."""
    out: list[tuple[Any, float, float]] = []
    strokes = [(d, d["rect"]) for d in drawings if d.get("type") == "s" and len(d.get("items") or ()) == 1 and d["items"][0][0] == "l"]
    for t, b, a in lines:
        if not KINDS[kind].search(t) or _NOT_BUILT_RE.search(t) or min(a, 180.0 - a) > 1.0 or len(t) > 44:
            continue
        mid = (b[1] + b[3]) / 2.0
        sample = [(d, r) for d, r in strokes if b[0] - 90.0 <= r.x0 and r.x1 <= b[0] - 2.0 and abs((r.y0 + r.y1) / 2.0 - mid) <= 6.0]
        if len(sample) < 8:
            continue
        pen, n = Counter(_pen(d) for d, _r in sample).most_common(1)[0]
        sample = [(d, r) for d, r in sample if _pen(d) == pen]
        x0, x1 = min(r.x0 for _d, r in sample), max(r.x1 for _d, r in sample)
        y0, y1 = min(r.y0 for _d, r in sample), max(r.y1 for _d, r in sample)
        longest = max(math.hypot(r.width, r.height) for _d, r in sample)
        if n < 8 or not 1.0 <= y1 - y0 <= 12.0 or x1 - x0 < 3.0 * (y1 - y0) or longest > 0.6 * (x1 - x0):
            continue
        same = [d for d, r in strokes if _pen(d) == pen and math.hypot(r.width, r.height) <= 1.1 * longest]
        reach = max(0.6, 0.15 * (y1 - y0))
        ink = _ink(same)
        near = shapely.STRtree(shapely.centroid(ink))
        around = [len(near.query(g.centroid, predicate="dwithin", distance=0.5 * (y1 - y0))) for g in ink]
        own = sorted(c for c, g in zip(around, ink) if g.within(box(x0 - 0.1, y0 - 0.1, x1 + 0.1, y1 + 0.1)))
        ink = [g for g, c in zip(ink, around) if own and c >= 0.35 * own[len(own) // 2]]     # a stray line in the same pen is not wall
        middles = shapely.STRtree([g.centroid for g in ink])
        thick = len(sample) / ((x1 - x0) * (y1 - y0))
        for g, long, wide in _runs(ink, mm_per_pt, reach):
            if g.intersects(box(x0, y0, x1, y1)) or not 0.5 * (y1 - y0) <= wide / mm_per_pt <= 1.5 * (y1 - y0):
                continue
            count = len(middles.query(g, predicate="contains"))
            if 0.35 * thick <= count / (long * 1000.0 * wide / mm_per_pt ** 2) <= 2.0 * thick and not any(g.intersects(o[0]) for o in out):
                out.append((g, long, wide))
    return out


def lengths_on_site(page: Any, lines: Sequence[tuple[str, Any, float]], mm_per_pt: float) -> dict[str, dict[str, Any]]:
    """For each of retaining walls and fences: the metres to build, how they were read, and what the plan says is there already."""
    drawings = shared_native_drawings(page)
    printed = _printed(lines, drawings, mm_per_pt)
    notes = _notes(lines)
    out: dict[str, dict[str, Any]] = {}
    for kind, says in KINDS.items():
        if printed.get(kind):
            out[kind] = {"length_lm": round(sum(printed[kind]), 2), "runs": len(printed[kind]), "basis": "printed", "existing_lm": 0.0}
            continue
        basis, runs = "layer", _by_layer(kind, drawings, mm_per_pt)
        if not runs and kind == "retaining":          # a fence is drawn as a plain line, and so is much else
            basis, runs = "legend", _by_legend(kind, lines, drawings, mm_per_pt)
        labels = [(t, box(*b)) for t, b in notes if says.search(t)]
        new = old = 0.0
        n = 0
        for g, long, _wide in runs:
            near = min(((g.distance(b), t) for t, b in labels), default=(math.inf, ""))
            if near[0] <= LABEL_REACH_PT and re.search(r"\bEXIST", near[1], re.IGNORECASE):
                old += long
            else:
                new, n = new + long, n + 1
        if new or old:
            out[kind] = {"length_lm": round(new, 1), "runs": n, "basis": basis, "existing_lm": round(old, 1)}
    return out


__all__ = ["lengths_on_site"]
