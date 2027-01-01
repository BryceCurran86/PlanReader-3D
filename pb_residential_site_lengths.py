"""How long the new retaining walls and fences on a site plan are.

A length counts when the sheet itself says which lines are the wall or fence: a printed length with its dimension line drawn
as long as it says, a layer named for it, lines drawn the way the sheet's legend shows it, or the line its name is written along. Anything else stays
unmeasured.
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


_SCALE_RE = re.compile(r"(?<![\d:.])1\s*:\s*(\d{2,4})(?![\d.])")
_SLOPE_RE = re.compile(r"FALL|GRADE|GRADIENT|SLOPE|RAMP|BATTER|CROSS", re.IGNORECASE)
_PAPER_MM = {"A0": 1189.0, "A1": 841.0, "A2": 594.0, "A3": 420.0, "A4": 297.0}
SITE_SCALES = (100, 125, 150, 200, 250, 300, 400, 500)


def scale_of_sheet(page: Any, lines: Sequence[tuple[str, Any, float]]) -> Optional[int]:
    """The one scale a sheet is drawn at. A sheet that gives one for A1 and another for A3 is read at the size this page is; a fall of 1:100 is no scale."""
    longest = max(page.rect.width, page.rect.height) * 25.4 / 72.0
    paper = next((k for k, mm in _PAPER_MM.items() if abs(longest - mm) <= 0.02 * mm), None)
    plain, sized = set(), {}
    for t, _b, _a in lines:
        if _SLOPE_RE.search(t):
            continue
        for m in _SCALE_RE.finditer(t):
            n = int(m.group(1))
            if n not in SITE_SCALES:
                continue
            after = re.match(r"\s*(?:@|AT|ON|\()\s*(A[0-4])\b", t[m.end():], re.IGNORECASE)
            before = re.search(r"\b(A[0-4])\b\s*[:=)-]?\s*$", t[:m.start()], re.IGNORECASE)
            if tag := after or before:
                sized.setdefault(tag.group(1).upper(), set()).add(n)
            else:
                plain.add(n)
    if paper in sized and len(sized) > 1 and len(sized[paper]) == 1:
        other = set().union(*sized.values())
        if plain <= other:
            return next(iter(sized[paper]))
    every = plain.union(*sized.values())
    return next(iter(every)) if len(every) == 1 and (len(sized) <= 1) else None


_NEW_RE = re.compile(r"\b(?:NEW|PROPOSED)\b|\b[12][ .,]?\d{1,3}\s*(?:MM|M)?\s*(?:H|HIGH|HT)\b|\b[12]\.\d{1,2}\s?M\b|\b(?:1[2-9]|2[0-4])\d0\s*(?:MM)?\b", re.IGNORECASE)
_OTHER_THING_RE = re.compile(r"\bPOOL\b|\bGATES?\b|\bMATCH\b|TOP\s+OF|BOTTOM\s+OF|\bBASE\b|DETAIL|ELEVATION|SECTION|\bBY\b|REFER|DEMOLISH|REMOVE|\bNO\b|\bNOT\b|LEVEL", re.IGNORECASE)
WALL_MM = (90.0, 450.0)
BESIDE_PT, LONGEST_RUN_M = 14.0, 80.0


def _straights(drawings: Sequence[Mapping[str, Any]], shortest: float, closes: float) -> list[tuple[float, float, float, float, tuple[Any, ...]]]:
    """Straight lines on the sheet, pieces that run on joined up: way, distance from the corner of the sheet, and where each starts and ends along itself."""
    found: dict[tuple[Any, ...], list[tuple[float, float, float, float]]] = {}
    for d in drawings:
        if d.get("type") == "f":
            sides = [(it[1].tl, it[1].tr, it[1].br, it[1].bl, it[1].tl) for it in d.get("items") or () if it[0] == "re"]
            pen: tuple[Any, ...] = ("fill", tuple(round(float(c), 2) for c in d.get("fill") or ()))
            if not d.get("fill") or min(d["fill"]) > 0.93:
                continue
        else:
            sides, pen = [], _pen(d)
            if d.get("color") is None or min(d["color"]) > 0.9:
                continue
        pairs = [(it[1], it[2]) for it in d.get("items") or () if it[0] == "l"] + [(a, b) for q in sides for a, b in zip(q, q[1:])]
        if d.get("type") != "f":
            for it in d.get("items") or ():
                if it[0] == "re":
                    q = (it[1].tl, it[1].tr, it[1].br, it[1].bl, it[1].tl)
                    pairs += list(zip(q, q[1:]))
        for a, b in pairs:
            long = math.hypot(b.x - a.x, b.y - a.y)
            if long < 0.8:
                continue
            way = math.degrees(math.atan2(b.y - a.y, b.x - a.x)) % 180.0
            way = 0.0 if way > 179.9 else way
            ux, uy = math.cos(math.radians(way)), math.sin(math.radians(way))
            s, e = sorted((a.x * ux + a.y * uy, b.x * ux + b.y * uy))
            found.setdefault(pen, []).append((way, -a.x * uy + a.y * ux, s, e))
    out = []
    for pen, rows in found.items():
        long_ones = sorted(rows, key=lambda q: (round(q[0], 1), round(q[1], 1), q[2]))
        run = None
        for way, off, s, e in long_ones:
            if run and abs(run[0] - way) <= 0.15 and abs(run[1] - off) <= 0.25 and s <= run[3] + closes:
                run = (run[0], run[1], run[2], max(run[3], e))
                continue
            if run and run[3] - run[2] >= shortest:
                out.append((*run, pen))
            run = (way, off, s, e)
        if run and run[3] - run[2] >= shortest:
            out.append((*run, pen))
    return out


_SURVEY_RE = re.compile(r"\b(?:DETAIL|CONTOUR|IDENTIFICATION|FEATURE)\b.{0,24}\bSURVEY\b|\bSURVEY\s+PLAN\b|\bPLAN\s+OF\s+(?:DETAIL|SURVEY)\b", re.IGNORECASE)
_BY_OTHERS_RE = re.compile(r"\bINSTALLED\b|\bBY\s+OTHERS\b|\bBY\s+DEVELOPER\b|\bSUBDIVISION\s+WORKS\b", re.IGNORECASE)
_FIGURE_RE = re.compile(r"^\d{1,2}[ ,.]?\d{3}$|^\d{3}$")


def _has_figures(one: Sequence[Any], lines: Sequence[tuple[str, Any, float]]) -> bool:
    """A dimension line: a length in millimetres is written along it."""
    _apart, way, off, s, e, _pen_ = one
    wx, wy = math.cos(math.radians(way)), math.sin(math.radians(way))
    for t, b, a in lines:
        if _FIGURE_RE.match(t.strip()) and min(abs(way - a), 180.0 - abs(way - a)) <= 3.0:
            x, y = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
            if s - 2.0 <= x * wx + y * wy <= e + 2.0 and abs(-x * wy + y * wx - off) <= 1.1 * min(b[2] - b[0], b[3] - b[1]) + 1.0:
                return True
    return False


def _bends_on(one: Sequence[Any], every_line: Sequence[tuple[float, float, float, float, tuple[Any, ...]]]) -> bool:
    """The same pen carries on from an end of this line, turned a little: a curve or a bending boundary, not a corner."""
    _apart, way, off, s, e, pen = one
    point = lambda w, o, at: (at * math.cos(math.radians(w)) - o * math.sin(math.radians(w)), at * math.sin(math.radians(w)) + o * math.cos(math.radians(w)))
    ends = (point(way, off, s), point(way, off, e))
    for w, o, a, b, other in every_line:
        turn = min(abs(w - way), 180.0 - abs(w - way))
        if other == pen and 0.15 < turn < 40.0 and any(math.dist(p, q) <= 0.6 for p in ends for q in (point(w, o, a), point(w, o, b))):
            return True
    return False


def _along_its_name(kind: str, lines: Sequence[tuple[str, Any, float]], drawings: Sequence[Mapping[str, Any]], mm_per_pt: float, in_key: Any = None) -> list[tuple[Any, float, float]]:
    """A wall drawn as two lines, or a fence drawn as one, that runs beside its own name. A survey's name for a fence already there is not one to build."""
    named = [(t, b, a) for t, b, a in lines if KINDS[kind].search(t) and len(t) <= 48 and not _OTHER_THING_RE.search(t) and not _NOT_BUILT_RE.search(t)
             and (kind == "retaining" and re.search(r"\bWALLS?\b", t, re.IGNORECASE) and not KINDS["fence"].search(t) or kind == "fence" and _NEW_RE.search(t)) and not (in_key and in_key(b))]
    every = " ".join(t for t, _b, _a in lines)
    if not named or len(_SURVEY_RE.findall(every)) >= 1 and not re.search(r"\b(?:PROPOSED|NEW)\b", every, re.IGNORECASE):
        return []                                        # a survey shows what is there already
    if any(KINDS[kind].search(t) and _BY_OTHERS_RE.search(t) for t, _b, _a in lines):
        return []                                        # some are there already, and a plain name does not say which
    straight = _straights(drawings, 1200.0 / mm_per_pt, CLOSES_MM / mm_per_pt)
    every_line = _straights(drawings, 0.8, 0.3)
    out: list[tuple[Any, float, float]] = []
    for _t, b, a in named:
        high = b[3] - b[1]
        if a % 180.0 < 3.0 and any(_OTHER_THING_RE.search(t) and abs(c[0] - b[0]) <= high and min(abs(c[1] - b[3]), abs(b[1] - c[3])) <= 0.6 * high for t, c, _a in lines):
            continue                                     # one line of a longer note: "new gate to match / new fencing"
        ux, uy = math.cos(math.radians(a)), math.sin(math.radians(a))
        corners = [(x, y) for x in (b[0], b[2]) for y in (b[1], b[3])]
        mid = ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)
        along = abs(ux) * (b[2] - b[0]) + abs(uy) * (b[3] - b[1]) if min(a % 90.0, 90.0 - a % 90.0) < 3.0 else 0.8 * math.dist(corners[0], corners[3])
        tall = min(b[2] - b[0], b[3] - b[1]) if min(a % 90.0, 90.0 - a % 90.0) < 3.0 else 8.0
        near = []
        for way, off, s, e, pen in straight:
            if min(abs(way - a), 180.0 - abs(way - a)) > 3.0:
                continue
            wx, wy = math.cos(math.radians(way)), math.sin(math.radians(way))
            apart = abs(-mid[0] * wy + mid[1] * wx - off) - tall / 2.0
            at = mid[0] * wx + mid[1] * wy
            beside = min(e, at + along / 2.0) - max(s, at - along / 2.0)
            if -0.25 * tall <= apart <= BESIDE_PT and beside >= 0.6 * along and e - s >= 1.1 * along and (e - s) * mm_per_pt <= LONGEST_RUN_M * 1000.0:
                near.append((max(0.0, apart), way, off, s, e, pen))
        near = [q for q in near if not _has_figures(q, lines)]
        near.sort(key=lambda q: q[0])
        best = None
        if kind == "retaining":
            for one in near:
                for two in straight:
                    wide = abs(two[1] - one[2]) * mm_per_pt
                    if two[4] != one[5] or min(abs(two[0] - one[1]), 180.0 - abs(two[0] - one[1])) > 0.5 or not WALL_MM[0] <= wide <= WALL_MM[1]:
                        continue
                    shared = min(one[4], two[3]) - max(one[3], two[2])
                    if shared >= 0.9 * max(one[4] - one[3], two[3] - two[2]):
                        best = (one, (one[4] - one[3]) * mm_per_pt / 1000.0, wide)
                        break
                if best:
                    break
        elif near and near[0][0] <= 0.9 * tall:
            one = max((q for q in near if q[0] <= near[0][0] + 1.0), key=lambda q: q[4] - q[3])
            best = (one, (one[4] - one[3]) * mm_per_pt / 1000.0, 0.0)
        if best is None:
            continue
        _apart, way, off, s, e, _p = best[0]
        wx, wy = math.cos(math.radians(way)), math.sin(math.radians(way))
        if _bends_on(best[0], every_line):                # only one straight of a longer, bending run was found
            continue
        shape = LineString([(s * wx - off * wy, s * wy + off * wx), (e * wx - off * wy, e * wy + off * wx)]).buffer(max(1.0, best[2] / mm_per_pt))
        if not any(shape.intersection(o[0]).area > 0.3 * shape.area for o in out):        # named twice along the one run
            out.append((shape, best[1], best[2]))
    return out


def lengths_on_site(page: Any, lines: Sequence[tuple[str, Any, float]], mm_per_pt: float, in_key: Any = None) -> dict[str, dict[str, Any]]:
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
        if not runs:
            basis, runs = "name", _along_its_name(kind, lines, drawings, mm_per_pt, in_key)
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


__all__ = ["lengths_on_site", "scale_of_sheet"]
