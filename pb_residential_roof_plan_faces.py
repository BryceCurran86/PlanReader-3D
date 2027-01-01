"""The roof as the roof plan draws it: every slope's outline, the way it falls, its printed pitch, and the wall line under it.

Review evidence only. A roof is returned only when the sheet itself proves it: a printed pitch inside every slope, or the printed roof
area agreeing with the slopes that were traced."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Iterator, Mapping, Optional, Sequence

import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polygonize, unary_union
from pb_imperial_sheets import ScalePattern

_ROOF_SCALE_RE = ScalePattern(r"1\s*:\s*", "50|75|100|125|150|200|250", r"\b")

PITCH_RE = re.compile(r"^(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:°|DEG(?:REES?)?\.?)$", re.I)
AREA_RE = re.compile(r"^(\d{2,4}(?:[.,]\d{1,2})?)\s*M(?:²|2|\u00b2)?$", re.I)
LABEL_PT = 30.0                                                 # a slope's pitch and area stand this close
SLOPE_AREA_RE = re.compile(r"^(\d{1,4}[.,]\d{1,2})\s*M(?:²|2)$", re.I)    # printed beside the pitch in one slope
HATCH_GAP_PT, HATCH_RUN = 6.0, 10           # this many evenly spaced parallel lines, this close together, are roof sheeting
MIN_FACE_M2, SAME_LINE_PT = 2.0, 0.6
MAX_PITCH_DEG, AREA_AGREES, SLOPES_AGREE = 45.0, 0.015, 0.05
MIN_EAVE_M, MAX_EAVE_M = 0.2, 1.3
ROOF_PLAN_RE = re.compile(r"\bROOF\s+(?:LEVEL\s+|DRAINAGE\s+|FRAMING\s+|&\s+\w+\s+)?(?:PLAN|LAYOUT)\b|\bROOF\s+AREA\b", re.I)
WALL_PAST_ROOF_M = 0.35                    # an outside wall that runs up past the edge of a roof
RIDGE_GAP_M = 0.16                         # a ridge or valley cap drawn as two lines


def _segments(page: Any) -> np.ndarray:
    """Every straight line on the sheet, in the page's own turned coordinates, with a number for the pen it was drawn in."""
    pens: dict[Any, int] = {}
    m = page.rotation_matrix
    out = []
    for d in page.get_drawings():
        ink = d.get("color") if d["type"] != "f" else d.get("fill")
        if not ink or min(ink) > 0.95:                                       # white does not show
            continue
        pen = pens.setdefault((str(d.get("color") or d.get("fill")), round(d.get("width") or 0.0, 2)), len(pens))
        for it in d["items"]:
            if it[0] == "l":
                out.append((*(it[1] * m), *(it[2] * m), pen))
            elif it[0] in ("re", "qu"):
                q = it[1].quad if it[0] == "re" else it[1]
                c = [tuple(p * m) for p in (q.ul, q.ur, q.lr, q.ll)]
                if d["type"] == "f" and (d.get("fill") or (1,))[0] > 0.95:
                    continue
                out += [(*c[i], *c[(i + 1) % 4], pen) for i in range(4)]
    return np.array(out, float).reshape(-1, 5)


def _picture_segments(page: Any, zoom: float = 3.0) -> np.ndarray:
    """The straight lines of a roof plan that was placed on the sheet as a picture: unbroken rows or columns of darker dots."""
    import fitz
    shot = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csGRAY)
    grey = np.frombuffer(shot.samples, np.uint8).reshape(shot.height, shot.stride)[:, :shot.width].astype(int)
    out = []
    for way, g in ((0, grey), (1, grey.T)):
        pad = np.pad(g, ((1, 1), (0, 0)), constant_values=255)
        ridge = (g < 215) & (g <= pad[:-2]) & (g <= pad[2:]) & ((pad[:-2] - g > 12) | (pad[2:] - g > 12))
        edge = np.diff(np.pad(ridge, ((0, 0), (1, 1))).astype(int), axis=1)
        for row in np.flatnonzero(ridge.any(axis=1)):
            a, b = np.flatnonzero(edge[row] == 1), np.flatnonzero(edge[row] == -1)
            keep = b - a >= 2.0 * zoom
            for i, j in zip(a[keep], b[keep]):
                pen = int(np.median(g[row, i:j]) // 24)
                at = (row + 0.5) / zoom
                out.append((i / zoom, at, j / zoom, at, pen) if way == 0 else (at, i / zoom, at, j / zoom, pen))
        if len(out) > 400_000:
            return np.zeros((0, 5))
    return np.array(out, float).reshape(-1, 5)


def _straight(segments: np.ndarray) -> dict[tuple[int, int], list[tuple[float, float]]]:
    """Lines running across or down the sheet, grouped by the line they lie on: (0 across / 1 down, place in tenths of a point)."""
    lines: dict[tuple[int, int], list[tuple[float, float]]] = defaultdict(list)
    for x0, y0, x1, y1 in segments:
        if abs(y1 - y0) < 0.15 and abs(x1 - x0) > 0.5:
            lines[(0, round((y0 + y1) * 5))].append((min(x0, x1), max(x0, x1)))
        elif abs(x1 - x0) < 0.15 and abs(y1 - y0) > 0.5:
            lines[(1, round((x0 + x1) * 5))].append((min(y0, y1), max(y0, y1)))
    return lines


def _without_sheeting(segments: np.ndarray) -> dict[tuple[int, int], list[tuple[float, float]]]:
    """The sheet's lines without the evenly spaced ones that stand for roof sheeting, pen by pen."""
    kept: dict[tuple[int, int], list[tuple[float, float]]] = defaultdict(list)
    for pen in np.unique(segments[:, 4]) if len(segments) else ():
        lines = _straight(segments[segments[:, 4] == pen][:, :4])
        for w_p in lines.keys() - _hatch_places(lines):
            kept[w_p] += lines[w_p]
    return kept


def _without_sheeting_by_run(segments: np.ndarray) -> dict[tuple[int, int], list[tuple[float, float]]]:
    """The same, judged run by run: on a hipped roof the sheeting lines get shorter one by one and change way from slope to slope. A run
    with five more beside it, evenly spaced and alongside most of it, is sheeting."""
    kept: dict[tuple[int, int], list[tuple[float, float]]] = defaultdict(list)
    for pen in np.unique(segments[:, 4]) if len(segments) else ():
        lines = _straight(segments[segments[:, 4] == pen][:, :4])
        runs = {w_p: _joined(s, 45.0) for w_p, s in lines.items()}             # carried across a label printed over the sheeting
        for way in (0, 1):
            places = np.array(sorted(p for w, p in lines if w == way and max(b - a for a, b in runs[(w, p)]) > 4.0))
            near = {g: int(np.isin(places + g, places).sum()) for g in range(8, int(HATCH_GAP_PT * 10) + 1)}
            near = {g: sum(near.get(g + d, 0) for d in (-1, 0, 1)) for g in near}
            step = next((g for g in sorted(near) if near[g] >= 0.8 * max(near.values())), 0) if len(places) else 0
            gaps = np.diff(places)
            gaps = gaps[np.abs(gaps - step) <= 1]
            even = float(gaps.mean()) if len(gaps) else 0.0
            for p in (q for w, q in lines if w == way):
                for a, b in runs[(way, p)]:
                    beside = 0
                    for n in (*range(-6, 0), *range(1, 7)) if near.get(step, 0) >= HATCH_RUN else ():
                        at, slide = p + n * even, abs(n) * step / 10.0 * 1.1 + 1.0       # beside a hip each run starts a step further on
                        beside += any(d - c >= 0.4 * (b - a) and (min(b, d) - max(a, c) >= 0.5 * (b - a) or (c >= a - slide and d <= b + slide))
                                      for q in range(int(round(at)) - 1, int(round(at)) + 2) for c, d in runs.get((way, q), ()))
                    if beside < 5:
                        kept[(way, p)] += [s for s in lines[(way, p)] if a - 0.01 <= s[0] and s[1] <= b + 0.01]
    return kept


def _picture_outline(segments: np.ndarray) -> dict[tuple[int, int], list[tuple[float, float]]]:
    """The sheet's lines from a picture. Sheeting in a picture is not evenly spaced to the dot, so where lines are packed together all of
    them go, and each end of a line crossing them is closed along the sheeting where a line was drawn there."""
    lines = _straight(segments[:, :4])
    long_enough: dict[int, list[tuple[float, float, float]]] = {}
    for way in (0, 1):
        rows = sorted((p / 10.0, a, b) for (w, p), s in lines.items() if w == way for a, b in _joined(s, 0.7) if b - a > 20.0)
        merged: list[list[float]] = []
        for at, a, b in rows:                                              # a line a few dots thick is one line
            if hit := next((q for q in reversed(merged[-40:]) if at - q[3] <= 0.7 and a <= q[2] + 3.0 and b >= q[1] - 3.0), None):
                hit[1:] = min(a, hit[1]), max(b, hit[2]), at               # carried across the seams between picture tiles
            else:
                merged.append([at, a, b, at])
        long_enough[way] = [((q[0] + q[3]) / 2, q[1], q[2]) for q in merged]
    out: dict[tuple[int, int], list[tuple[float, float]]] = defaultdict(list)
    packed: dict[int, list[tuple[float, float, float]]] = {}
    for way, rows in long_enough.items():
        beside = lambda r: sum(1 for q in rows if 0 < abs(q[0] - r[0]) < 2 * HATCH_GAP_PT and min(q[2], r[2]) - max(q[1], r[1]) > 0.6 * min(q[2] - q[1], r[2] - r[1]))
        packed[way] = [r for r in rows if beside(r) >= 4]
        for at, a, b in rows:
            if beside((at, a, b)) < 4:
                out[(way, round(at * 10))].append((a, b))
    for way in (0, 1):
        if len(packed[way]) < HATCH_RUN:
            continue
        crossing = [(p / 10.0, a, b) for (w, p), s in out.items() if w != way for a, b in s]
        for at, a, b in list(crossing):
            for end in (a, b):
                for sign in (-1, 1):
                    meets = sorted((q[0] for q in crossing if (q[0] - at) * sign > 3.0 and q[1] - 1.5 <= end <= q[2] + 1.5), key=lambda v: abs(v - at))
                    if not meets:
                        continue
                    lo, hi = sorted((at, meets[0]))
                    drawn = [(max(r[1], lo), min(r[2], hi)) for r in packed[way] if abs(r[0] - end) < 1.5]
                    if sum(y - x for x, y in _joined([d for d in drawn if d[1] > d[0]], 0.1)) >= 0.85 * (hi - lo):
                        out[(way, round(end * 10))].append((lo, hi))
    for (w, p), s in lines.items():                                        # broken lines are read from the short strokes
        out[(w, p)] += [q for q in s if 2.0 < q[1] - q[0] < 16.0]
    return out


def _hatch_places(lines: Mapping[tuple[int, int], Sequence[tuple[float, float]]]) -> set[tuple[int, int]]:
    """Lines that belong to a run of evenly spaced sheeting lines. A roof edge is drawn as two lines side by side, so a pair stays."""
    out: set[tuple[int, int]] = set()
    for way in (0, 1):
        ends = {p: (min(a for a, _ in s), max(b for _, b in s)) for (w, p), s in lines.items() if w == way}
        places = sorted(p for p, (a, b) in ends.items() if b - a > 20.0)
        if len(places) < HATCH_RUN:
            continue
        have = np.array(places)
        counts = {g: int(np.isin(have + g, have).sum()) for g in range(8, int(HATCH_GAP_PT * 10) + 1)}
        near = {g: sum(counts.get(g + d, 0) for d in (-1, 0, 1)) for g in counts}
        usual = next((g for g in sorted(near) if near[g] >= 0.8 * max(near.values())), 0)
        if near.get(usual, 0) < HATCH_RUN:
            continue
        step = [usual + d for d in (-1, 0, 1)]
        alike = lambda p, q: q in ends and min(abs(ends[p][0] - ends[q][0]), abs(ends[p][1] - ends[q][1])) < 1.5
        behind: dict[int, int] = {}
        ahead: dict[int, int] = {}
        for p in places:
            behind[p] = 1 + max(behind.get(p - s, 0) if alike(p, p - s) else 0 for s in step)
        for p in reversed(places):
            ahead[p] = 1 + max(ahead.get(p + s, 0) if alike(p, p + s) else 0 for s in step)
        for p in places:
            if ahead[p] + behind[p] <= HATCH_RUN:
                continue
            a, b = ends[p]
            if not any(0 < abs(q - p) < 0.45 * usual and max(abs(ends[q][0] - a), abs(ends[q][1] - b)) < 1.5 for q in places):
                out.add((way, p))
    return out


def _joined(spans: Sequence[tuple[float, float]], gap: float) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def _dashed_lines(lines: Mapping[tuple[int, int], Sequence[tuple[float, float]]]) -> list[tuple[int, float, float, float]]:
    """Broken lines: several short strokes end to end with regular gaps."""
    out = []
    for (way, place), spans in lines.items():
        short = sorted({(round(a, 1), round(b, 1)) for a, b in _joined(spans, 0.3) if 2.0 < b - a < 16.0})      # a stroke can be drawn in touching bits
        run: list[tuple[float, float]] = []
        for s in [*short, (1e9, 1e9)]:
            if run and not 0.5 < s[0] - run[-1][1] < 9.0:
                if len(run) >= 3:
                    out.append((way, place / 10.0, run[0][0], run[-1][1]))
                run = []
            run.append(s)
    return out


def _falls(face: Polygon, segments: np.ndarray, label: Point) -> Optional[str]:
    """The way the arrow beside the pitch points: its head is two short strokes meeting on the end of its shaft."""
    near = segments[np.hypot((segments[:, 0] + segments[:, 2]) / 2 - label.x, (segments[:, 1] + segments[:, 3]) / 2 - label.y) < 70.0]
    length = np.hypot(near[:, 2] - near[:, 0], near[:, 3] - near[:, 1])
    barbs = near[(length > 1.0) & (length < 14.0) & (np.abs(near[:, 2] - near[:, 0]) > 0.5) & (np.abs(near[:, 3] - near[:, 1]) > 0.5)]
    best = None
    for x0, y0, x1, y1 in near[(length > 8.0)]:
        if min(abs(x1 - x0), abs(y1 - y0)) > 0.3:
            continue
        for tip, tail in (((x0, y0), (x1, y1)), ((x1, y1), (x0, y0))):
            met = sum(1 for b in barbs if min(math.dist(b[:2], tip), math.dist(b[2:], tip)) < 0.8)
            if met >= 2:
                d = LineString([tip, tail]).distance(label)
                if best is None or d < best[0]:
                    dx, dy = tip[0] - tail[0], tip[1] - tail[1]
                    best = (d, ("right" if dx > 0 else "left") if abs(dx) > abs(dy) else ("bottom" if dy > 0 else "top"))
    return best[1] if best else None


def _lettered_in_outline(page: Any) -> bool:
    """Whether the drawing itself holds next to no text, its lettering drawn as shapes. A title block along the bottom or the right is left out."""
    r = page.rect
    inside = [w for w in page.get_text("words") if (p := (w[0] * page.rotation_matrix.a + w[1] * page.rotation_matrix.c + page.rotation_matrix.e,
                                                         w[0] * page.rotation_matrix.b + w[1] * page.rotation_matrix.d + page.rotation_matrix.f))[0] < 0.75 * r.width and p[1] < 0.75 * r.height]
    return len(inside) < 20


def read_roof_plan(page: Any, *, mm_per_pt: float, lines: Optional[dict[Any, Any]] = None, read_picture: Any = None) -> Optional[dict[str, Any]]:
    """The slopes drawn on one roof plan, or nothing when the sheet does not prove them."""
    return next(roof_plan_readings(page, mm_per_pt=mm_per_pt, lines=lines, read_picture=read_picture), None)


def roof_plan_readings(page: Any, *, mm_per_pt: float, lines: Optional[dict[Any, Any]] = None, read_picture: Any = None) -> Iterator[dict[str, Any]]:
    """Each way of leaving out the sheeting that gives slopes, the plainest first. ``read_picture`` gives the words of a sheet whose
    lettering is drawn as shapes, as (words, middle) in the turned sheet's points."""
    drawn = page.get_text("words")
    words = [(Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2), w[4].strip()) for w in drawn]
    words += [(Point((a[0] + b[2]) / 2, (a[1] + b[3]) / 2), f"{a[4].strip()} {b[4].strip()}") for a, b in zip(drawn, drawn[1:])      # "5 DEGREE" in two words
              if a[5:7] == b[5:7] and a[4].strip()[:1].isdigit() and re.match(r"DEG|°", b[4].strip(), re.I)]
    m = page.rotation_matrix
    if page.rotation:
        import fitz
        words = [(Point(*(fitz.Point(p.x, p.y) * m)), t) for p, t in words]
    if read_picture is not None and not any(PITCH_RE.match(t) for _, t in words) and _lettered_in_outline(page):
        words += [(Point(*at), t.strip()) for t, at in read_picture(page)]
    pitches = [(p, float(PITCH_RE.match(t).group(1).replace(",", "."))) for p, t in words if PITCH_RE.match(t)]
    pitches = [(p, v) for p, v in pitches if 0.0 < v <= MAX_PITCH_DEG]
    if not pitches:
        return
    areas = [(p, float(AREA_RE.match(t).group(1).replace(",", "."))) for p, t in words if AREA_RE.match(t)]
    printed = [v for _, v in areas]
    by_face = [(p, float(m[1].replace(",", "."))) for p, t in words if (m := SLOPE_AREA_RE.match(t))]
    lines = {} if lines is None else lines                      # kept between two tries of the same sheet at different scales
    strokes = lines[_segments] if _segments in lines else lines.setdefault(_segments, _segments(page))
    for lines_of in (_segments, _picture_segments):
        segments = lines[lines_of] if lines_of in lines else lines.setdefault(lines_of, lines_of(page))
        for outline in (_picture_outline,) if lines_of is _picture_segments else (_without_sheeting, _without_sheeting_by_run):
            if 0 < len(segments) <= 400_000 and (found := _slopes(segments, outline, strokes[:, :4], pitches, printed, mm_per_pt / 1000.0, page.rect.width * page.rect.height)):
                whole = unary_union([f["shape"] for f in found["faces"]]).convex_hull
                beside = [min(((p.distance(q), v) for q, v in by_face), default=(LABEL_PT, 0.0)) for p, _ in pitches if whole.contains(p)]
                by_slope = round(sum(v for _, v in beside), 2) if len(beside) > 1 and all(d < LABEL_PT for d, _ in beside) else None
                yield {**found, "printed_by_slope_m2": by_slope, "mm_per_pt": mm_per_pt, "drawn_as": "lines" if lines_of is _segments else "picture"}
        if not page.get_images():
            break


def _cells_of_one_slope(cells: Sequence[Polygon], pitches: Sequence[tuple[Point, float]], lines: Mapping) -> list[Polygon]:
    """In a picture a slope can be cut along its sheeting where an outline ends against it. Pieces side by side with no other pitch
    printed in one of them, or the same pitch in both, are one slope."""
    across = sum(b - a for (w, _), s in lines.items() for a, b in s if w == 0) >= sum(b - a for (w, _), s in lines.items() for a, b in s if w == 1)
    cells = list(cells)
    said = lambda c: {v for p, v in pitches if c.contains(p)}

    def meet(a: Polygon, b: Polygon) -> float:
        """How far two cells run beside each other along the sheeting."""
        (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = a.bounds, b.bounds
        shared = a.buffer(0.8, join_style=2).intersection(b.buffer(0.8, join_style=2))
        return sum((g.bounds[3] - g.bounds[1]) if across else (g.bounds[2] - g.bounds[0]) for g in getattr(shared, "geoms", [shared])
                   if g.geom_type == "Polygon" and ((g.bounds[2] - g.bounds[0]) if across else (g.bounds[3] - g.bounds[1])) < 3.0)

    while True:
        joins = [(meet(a, b), i, j) for i, a in enumerate(cells) for j, b in enumerate(cells[:i])
                 if (said(a) or said(b)) and len(said(a) | said(b)) == 1 and a.distance(b) < 1.0]
        joins = [q for q in joins if q[0] > 20.0]
        if not joins:
            return cells
        _, i, j = max(joins)
        one = unary_union([cells[i].buffer(0.8, join_style=2), cells[j].buffer(0.8, join_style=2)]).buffer(-0.8, join_style=2)
        cells = [c for n, c in enumerate(cells) if n not in (i, j)] + ([Polygon(one.exterior)] if one.geom_type == "Polygon" else [])


def _cells_joined_along_sheeting(cells: Sequence[Polygon], pitches: Sequence[tuple[Point, float]], segments: np.ndarray, small: float) -> list[Polygon]:
    """Join what a leftover sheeting line or a dimension line has cut apart. Such a line runs the way the sheeting does on both its
    sides; a ridge, hip, valley or gutter never does. Two pieces that each hold a printed pitch stay apart."""
    from shapely.strtree import STRtree

    runs = [(way, LineString([(a, p / 10.0), (b, p / 10.0)] if way == 0 else [(p / 10.0, a), (p / 10.0, b)])) for (way, p), spans in _straight(segments).items() for a, b in _joined(spans, 0.5)]
    tree = STRtree([g for _, g in runs])

    def sheeting(c: Polygon) -> Optional[int]:
        for near in (c.buffer(-0.5), c.buffer(0.3)):                          # what is drawn inside it, or a thin slice between two sheeting lines
            far = [0.0, 0.0]
            for i in tree.query(near) if not near.is_empty else ():
                far[runs[i][0]] += near.intersection(runs[i][1]).length
            if far[0] > 2.0 * far[1] or far[1] > 2.0 * far[0]:
                return 0 if far[0] > far[1] else 1
        return None

    parts = {n: (c, sheeting(c), sum(c.contains(p) for p, _ in pitches)) for n, c in enumerate(cells)}
    nxt, again = len(parts), True
    while again:
        again = False
        for i in list(parts):
            if i not in parts:
                continue
            c, way, said = parts[i]
            for j in list(parts):
                o, o_way, o_said = parts[j]
                if j == i or way is None or o_way != way or said and o_said or not c.intersects(o):
                    continue
                shared = [g for g in getattr(c.boundary.intersection(o.boundary), "geoms", [c.boundary.intersection(o.boundary)]) if g.geom_type == "LineString" and not g.is_empty]
                along = sum(g.length for g in shared if abs(g.coords[0][1 - way] - g.coords[-1][1 - way]) < 0.2)
                if along < 2.0 or along < 0.95 * sum(g.length for g in shared):
                    continue
                one = unary_union([c, o])
                if one.geom_type != "Polygon":
                    continue
                del parts[i], parts[j]
                parts[nxt], nxt, again = (Polygon(one.exterior), way, said + o_said), nxt + 1, True
                break
    for i in sorted(parts, key=lambda n: parts[n][0].area):                      # a scrap left where dimension lines cross goes with the slope beside it
        c, way, said = parts[i]
        if said or way is None or c.area >= small:
            continue
        beside = [(c.boundary.intersection(o.boundary).length, j) for j, (o, o_way, _) in parts.items() if j != i and o_way == way and c.intersects(o)]
        if beside and max(beside)[0] > 2.0:
            j = max(beside)[1]
            one = unary_union([c, parts[j][0]])
            if one.geom_type == "Polygon":
                parts[j] = (Polygon(one.exterior), way, parts[j][2])
                del parts[i]
    return [c for c, _, _ in parts.values()]


def _touching(s: np.ndarray, lines: np.ndarray, ways: np.ndarray) -> Iterator[tuple[Any, Any]]:
    """The lines, each with its direction, that have an end within reach of an end of ``s``."""
    apart = np.abs(lines.reshape(-1, 2, 1, 2) - s.reshape(1, 1, 2, 2)).max(axis=3)
    for i in np.flatnonzero((apart < 0.7).any(axis=(1, 2))):
        yield lines[i], ways[i]


def _slopes(segments: np.ndarray, outline: Any, strokes: np.ndarray, pitches: Sequence[tuple[Point, float]], printed: Sequence[float], k: float, sheet: float) -> Optional[dict[str, Any]]:
    """The closed shapes holding the printed pitches. ``k`` is metres to a point."""
    lines, picture = outline(segments), outline is _picture_outline
    segments = segments[:, :4]
    dashed = _dashed_lines(lines)
    long_pt = 0.9 / k
    solid = [LineString([(a - 0.4, p / 10.0), (b + 0.4, p / 10.0)] if way == 0 else [(p / 10.0, a - 0.4), (p / 10.0, b + 0.4)])
             for (way, p), spans in lines.items() for a, b in _joined(spans, 0.5) if b - a >= long_pt]
    skew = segments[(np.abs(segments[:, 2] - segments[:, 0]) >= 0.15) & (np.abs(segments[:, 3] - segments[:, 1]) >= 0.15)]
    size = np.hypot(skew[:, 2] - skew[:, 0], skew[:, 3] - skew[:, 1])
    short, skew = skew[(size < long_pt) & (size >= 0.3 / k)], skew[size >= long_pt]
    tips = np.array([q for line in solid for q in line.coords] or [(-9.0, -9.0)])
    while len(short) and 0 < len(skew) <= 400:                              # a hip or valley drawn in two lengths, or a short one between two others
        ends = np.vstack([skew.reshape(-1, 2), tips])
        ends = ends[np.argsort(ends[:, 0], kind="stable")]
        first, last = (np.searchsorted(ends[:, 0], short[:, ::2] + d) for d in (-0.7, 0.7))       # only the ends level with it can touch it
        met = [[bool((np.hypot(*(ends[i:j] - q).T) < 0.6).any()) for i, j, q in zip(f, l, (s[:2], s[2:]))] for s, f, l in zip(short, first, last)]
        ways = np.arctan2(skew[:, 3] - skew[:, 1], skew[:, 2] - skew[:, 0]) % math.pi
        runs_on = [all(m) or any(min(math.dist(s[i:i + 2], t[j:j + 2]) for i in (0, 2) for j in (0, 2)) < 0.6 and abs((math.atan2(s[3] - s[1], s[2] - s[0]) - w + 0.02) % math.pi) < 0.04
                       for t, w in _touching(s, skew, ways)) for s, m in zip(short, met)]
        take = np.array(runs_on)
        if not take.any():
            break
        short, skew = short[~take], np.vstack([skew, short[take]])
    if len(skew) <= 400:
        for x0, y0, x1, y1 in skew:
            u = (6.0 if outline is _without_sheeting_by_run else 3.0) / math.hypot(x1 - x0, y1 - y0)                          # a hip or valley stops at the fascia, just short of the gutter line
            solid.append(LineString([(x0 - u * (x1 - x0), y0 - u * (y1 - y0)), (x1 + u * (x1 - x0), y1 + u * (y1 - y0))]))
    drawn = unary_union(solid) if 0 < len(solid) <= 6000 else None
    for (way, p), spans in lines.items() if drawn is not None else ():      # a short step in an outline joins two long lines
        for a, b in _joined(spans, 0.5):
            if 1.5 <= b - a < long_pt:
                two = [Point(v, p / 10.0) if way == 0 else Point(p / 10.0, v) for v in (a, b)]
                if all(drawn.distance(q) < 1.2 for q in two):
                    two = [Point(v, p / 10.0) if way == 0 else Point(p / 10.0, v) for v in (a - 1.2, b + 1.2)]
                    solid.append(LineString(two))
    if not solid or len(solid) > 6000:
        return None
    pieces = [Polygon(c.exterior) for c in polygonize(unary_union(solid))]
    if outline is _without_sheeting_by_run and len(pieces) <= 1500:
        pieces = _cells_joined_along_sheeting([c for c in pieces if c.area < 0.4 * sheet], pitches, segments, MIN_FACE_M2 / (k * k))
    cells = [c for c in pieces if MIN_FACE_M2 <= Polygon(c.exterior).area * k * k and Polygon(c.exterior).area < 0.4 * sheet]
    if picture:
        cells = _cells_of_one_slope(cells, pitches, lines)
    faces: list[dict[str, Any]] = []
    for point, pitch in pitches:
        holding = [c for c in cells if c.contains(point)]
        if not holding:
            if any(c.distance(point) * k < 3.0 for c in cells if any(c.contains(p) for p, _ in pitches)):
                return None
            continue                                                         # a note well away from the roof
        shape = min(holding, key=lambda c: c.area)
        if same := next((f for f in faces if f["shape"].symmetric_difference(shape).area < 0.02 * shape.area), None):
            if abs(same["pitch_deg"] - pitch) > 0.01:
                return None
            same["fall"] = same["fall"] or _falls(shape, strokes, point)
            continue
        faces.append({"shape": shape, "pitch_deg": pitch, "fall": _falls(shape, strokes, point)})
    if not faces:
        return None
    if any(a["shape"].intersection(b["shape"]).area > 0.02 * min(a["shape"].area, b["shape"].area) for i, a in enumerate(faces) for b in faces[:i]):
        return None
    sloped = sum(f["shape"].area * k * k / math.cos(math.radians(f["pitch_deg"])) for f in faces)
    flat = sum(f["shape"].area for f in faces) * k * k
    agreeing = [v for v in printed if min(abs(v - sloped), abs(v - flat)) <= AREA_AGREES * v]
    return {"faces": faces, "dashed": dashed, "flat_m2": round(flat, 2), "sloped_m2": round(sloped, 2), "printed_m2": agreeing[0] if agreeing else None,
            "printed_all": list(printed)}


_WAY = {"top": (0.0, -1.0), "bottom": (0.0, 1.0), "left": (-1.0, 0.0), "right": (1.0, 0.0)}


_TURNED = {"top": "right", "right": "bottom", "bottom": "left", "left": "top"}


def _covers(roof: Any, house: Any, quarter: int) -> bool:
    """Whether the roof is the right size for the house, with or without a quarter turn."""
    size = [roof.bounds[2] - roof.bounds[0], roof.bounds[3] - roof.bounds[1]]
    size = size[::-1] if quarter else size
    body = house.buffer(-WALL_PAST_ROOF_M, join_style=2).buffer(WALL_PAST_ROOF_M, join_style=2)       # without wing walls, screens and steps
    house = max(getattr(body, "geoms", [body]), key=lambda g: g.area) if not body.is_empty else house
    extra = [size[i] - (house.bounds[i + 2] - house.bounds[i]) for i in (0, 1)]
    flush = max(extra) <= WALL_PAST_ROOF_M                     # a roof that ends at its walls can be a wall's thickness smaller than the house
    return -0.1 <= min(extra) and max(extra) <= 2 * MAX_EAVE_M + 6.0 and (0.95 if flush else 1.0) <= roof.area / max(house.area, 1.0) <= 2.0


def _edges(shape: Any) -> list[tuple[tuple[float, float], tuple[float, float], tuple[float, float]]]:
    """Each outside edge of a shape with the way it faces."""
    out = []
    for part in getattr(shape, "geoms", [shape]):
        if part.geom_type != "Polygon" or part.is_empty:
            continue
        ring = list(part.exterior.coords)
        turn = 1.0 if part.exterior.is_ccw else -1.0
        for a, b in zip(ring, ring[1:]):
            n = math.dist(a, b)
            if n > 1e-6:
                out.append((a, b, (turn * (b[1] - a[1]) / n, -turn * (b[0] - a[0]) / n)))
    return out


def _fall_from_shape(shape: Polygon, roof: Any) -> Optional[str]:
    """A slope with no arrow falls to its longest edge on the outside of the roof."""
    outside = roof.boundary.buffer(0.15)
    far: dict[str, float] = defaultdict(float)
    for a, b, (nx, ny) in _edges(shape):
        way = next((w for w, (x, y) in _WAY.items() if nx * x + ny * y > 0.99), None)
        if way and outside.contains(LineString([a, b]).centroid):
            far[way] += math.dist(a, b)
    best = sorted(far.items(), key=lambda q: -q[1])
    return best[0][0] if best and (len(best) == 1 or best[0][1] > 1.2 * best[1][1]) else None


def _shift_onto(house: Any, roof: Any, dashed: Sequence[tuple[int, float, float, float]], slack: float = 0.05) -> Optional[tuple[float, float]]:
    """How far the roof plan has to move for the broken wall line on it to lie on the floor plan's outside walls."""
    move = []
    for way in (1, 0):                                       # lines down the sheet fix it sideways, lines across fix it up and down
        walls = [(a[0] if way else a[1], math.dist(a, b)) for a, b, n in _edges(house) if abs(n[0] if way else n[1]) > 0.99]
        votes: list[tuple[float, float]] = [(wall - at, min(size, b - a)) for w, at, a, b in dashed if w == way for wall, size in walls if min(size, b - a) > 1.0]
        lo, hi = ((house.bounds[2] - roof.bounds[2], house.bounds[0] - roof.bounds[0]) if way else (house.bounds[3] - roof.bounds[3], house.bounds[1] - roof.bounds[1]))
        votes = [v for v in votes if min(lo, hi) - slack <= v[0] <= max(lo, hi) + slack]
        if not votes:
            return None
        best = max(votes, key=lambda v: sum(w for d, w in votes if abs(d - v[0]) < 0.08))[0]
        near = [(d, w) for d, w in votes if abs(d - best) < 0.08]
        move.append(sum(d * w for d, w in near) / sum(w for _, w in near))
    return move[0], move[1]


def _shift_under_walls(house: Any, roof: Any, dashed: Sequence[tuple[int, float, float, float]]) -> Optional[tuple[float, float]]:
    """The same where the roof stops against the inside of a wall that runs up past it. Four fifths of the wall line then has to be accounted for:
    under the roof along the broken line, or along the roof's edge."""
    from shapely.affinity import translate

    move = _shift_onto(house, roof, dashed, WALL_PAST_ROOF_M)
    if not move:
        return None
    lines = unary_union([LineString([(at, a), (at, b)] if w else [(a, at), (b, at)]) for w, at, a, b in dashed]).buffer(0.08)
    here, wall = translate(roof, *move), house.exterior
    along = wall.intersection(unary_union([translate(lines, *move), here.boundary.buffer(WALL_PAST_ROOF_M)])).length
    under = house.buffer(-WALL_PAST_ROOF_M, join_style=2).difference(here).area
    return move if under <= 0.015 * house.area and along >= 0.8 * wall.length else None


def _quarter_turn(faces: Sequence[Mapping[str, Any]], roof: Any, broken: Sequence[tuple[int, float, float, float]]) -> tuple[list[dict[str, Any]], Any, list]:
    from shapely.affinity import rotate

    return ([dict(f, shape=rotate(f["shape"], 90, origin=(0, 0)), fall=_TURNED.get(f["fall"])) for f in faces], rotate(roof, 90, origin=(0, 0)),
            [(1, -at, a, b) if w == 0 else (0, at, -b, -a) for w, at, a, b in broken])


def roof_over_house(doc: Any, footprint: Any, *, mm_per_pt: float, pages: Sequence[int], skip_page: int = -1, read_picture: Any = None) -> Optional[dict[str, Any]]:
    """The roof plan that belongs to this floor, measured, and laid over it when its wall line says where.

    ``footprint`` is the floor's outside wall line in the floor plan's points. All lengths come back in metres on the floor plan's axes."""
    from shapely.affinity import scale as scaled, translate

    k = float(mm_per_pt) / 1000.0
    house = scaled(footprint, k, k, origin=(0, 0)).simplify(0.05)
    tried = 0
    for index in sorted(pages, key=lambda n: ((n - skip_page) % max(1, len(doc)))):          # the next roof plan after this floor plan
        if index == skip_page:
            continue
        text = doc[index].get_text()
        if not ROOF_PLAN_RE.search(text):
            continue
        if tried >= 2:                                         # the roof plan that follows this floor prints its pitches: the next one is another house's
            break
        lines: dict[Any, Any] = {}
        unplaced: Optional[dict[str, Any]] = None
        flat: Optional[dict[str, Any]] = None
        ratios = [float(mm_per_pt)]
        for r in _ROOF_SCALE_RE.findall(text):
            ratios += [v for v in (int(r) * 25.4 / 72,) if all(abs(v - q) > 0.02 * q for q in ratios)]
        for mm, found in ((mm, found) for mm in ratios for found in roof_plan_readings(doc[index], mm_per_pt=mm, lines=lines, read_picture=read_picture)):
            if unplaced and found["drawn_as"] == "picture":
                break
            s = mm / 1000.0
            faces = [dict(f, shape=scaled(f["shape"], s, s, origin=(0, 0)).simplify(0.04)) for f in found["faces"]]
            roof = unary_union([f["shape"].buffer(RIDGE_GAP_M, join_style=2) for f in faces]).buffer(-RIDGE_GAP_M, join_style=2)
            if roof.geom_type != "Polygon":
                continue
            broken = [(w, at * s, a * s, b * s) for w, at, a, b in found["dashed"]]
            for _ in range((4 - doc[skip_page].rotation // 90) % 4 if 0 <= skip_page < len(doc) else 0):      # the floor plan's own points, before its sheet was turned
                faces, roof, broken = _quarter_turn(faces, roof, broken)
            turned = [q for q in (0, 90, 270) if _covers(roof, house, q)]          # the roof plan may stand the other way round on its sheet
            if not turned:
                continue
            if turned[0]:
                faces, roof, broken = _quarter_turn(faces, roof, broken)
            for f in faces:
                f["fall"] = f["fall"] or _fall_from_shape(f["shape"], roof)
            move = _shift_onto(house, roof, broken)
            if move and house.difference(translate(roof, *move)).area > 0.015 * house.area:
                move = None
            if not move:
                move = _shift_under_walls(house, roof, broken)
            if turned[0]:
                move = None                                    # which of the two ways round it stands is not proven
            if not move and tried:                   # a later roof plan in the set may be another house's
                continue
            out = _measured(faces, roof, house, broken, move, found, index, mm)
            said = found["printed_by_slope_m2"]
            on_slope = not said or abs(said - out["sloped_m2"]) <= SLOPES_AGREE * said
            if not on_slope and abs(said - out["roof_plan_m2"]) > SLOPES_AGREE * said:
                continue                                       # not the slopes the sheet puts areas to
            if move and 0 <= skip_page < len(doc):
                here = translate(roof, *move)
                out["covered_outside"] = _covered_outside(doc[skip_page], here, house, k, out["eave_widths_mm"])
                if out["covered_outside"]:          # a carport with no wall line round it on the roof plan is not eaves
                    under = _wall_line_outline(house, [(w, at + move[0 if w else 1], a + move[1 if w else 0], b + move[1 if w else 0]) for w, at, a, b in broken])
                    out["covered_lining_m2"] = round(here.intersection(unary_union([Polygon(c["outline_m"]) for c in out["covered_outside"]])).area, 2)
                    out["soffit_m2"] = round(here.difference(unary_union([under, *(Polygon(c["outline_m"]) for c in out["covered_outside"])])).area, 2)
            if not on_slope:                                   # agrees only if the sheet prints flat areas: used when no reading agrees on the slope
                flat = flat or out
                continue
            if move:
                return out
            unplaced = unplaced or out                         # another reading of the sheet may lie over the house
        if unplaced or flat:
            return unplaced or flat
        tried = max(tried, sum(1 for w in doc[index].get_text("words") if PITCH_RE.match(w[4].strip())))
    return None


ROOF_SURFACE_RE = re.compile(r"^ROOF\s+SURFACE\s+AREA\b", re.I)
ROOF_FLAT_RE = re.compile(r"^(?:FLAT\s+ROOF\s+AREA|(?:PLAN\s+)?AREA\s+OF\s+ROOF)\b(?!\s+CATCHMENT)(?!.*\bINCL)", re.I)       # never the one with the gutter in it
FIGURE_RE = re.compile(r"^(\d{2,4}(?:[.,]\d{1,3})?)\s*(?:M(?:²|2|\ufffd)?)?$", re.I)


def _table_figure(page: Any, label: Any) -> Optional[float]:
    """The figure on the same table line as a label: the nearest one before it, or straight after it."""
    words = [w for w in page.get_text("words")]
    turn = page.rotation_matrix
    import fitz
    at = [(fitz.Rect(w[:4]) * turn, w[4]) for w in words]
    for n, (box, _) in enumerate(at):
        line = [(b, t) for b, t in at[n:n + 14] if abs((b.y0 + b.y1) / 2 - (box.y0 + box.y1) / 2) < 2.0]
        said = " ".join(t for _, t in line)
        if not label.match(said):
            continue
        size, middle = box.y1 - box.y0, (box.y0 + box.y1) / 2
        row = sorted((box.x0 - b.x1, float(m[1].replace(",", ".")), t) for b, t in at if (m := FIGURE_RE.match(t)) and abs((b.y0 + b.y1) / 2 - middle) < 0.6 * size and 0 < box.x0 - b.x1 < 12 * size)
        if row:
            return row[0][1]
        if m := re.search(r":\s*(\d{2,4}(?:[.,]\d{1,3})?)\s*M", said, re.I):
            return float(m[1].replace(",", "."))
    return None


def _slope_areas(page: Any) -> Optional[tuple[float, float]]:
    """The sum of the areas a roof plan prints on its slopes, on the slope and laid flat, when every pitch has its own area beside it
    and no area is left over. Never on a sheet that draws the roofs of more than one unit."""
    import fitz

    turn = page.rotation_matrix
    words = [(Point(*((fitz.Rect(w[:4]) * turn).tl + (fitz.Rect(w[:4]) * turn).br) / 2), w[4].strip()) for w in page.get_text("words")]
    if len({re.sub(r"\s+", "", u).upper() for u in re.findall(r"\bUNIT\s*\d+\b", page.get_text(), re.I)}) > 1:
        return None
    pitches = [(p, v) for p, t in words if (m := PITCH_RE.match(t)) and 0 < (v := float(m[1].replace(",", "."))) <= MAX_PITCH_DEG]
    areas = [(p, float(m[1].replace(",", "."))) for p, t in words if (m := SLOPE_AREA_RE.match(t))]
    if len(pitches) < 2 or len(areas) != len(pitches):
        return None
    taken: dict[int, float] = {}
    for p, pitch in pitches:
        d, n = min((p.distance(q), n) for n, (q, _) in enumerate(areas))
        if d >= LABEL_PT or n in taken:
            return None
        taken[n] = pitch
    return round(sum(v for _, v in areas), 2), round(sum(v * math.cos(math.radians(taken[n])) for n, (_, v) in enumerate(areas)), 2)


def printed_roof_area(doc: Any, *, house_m2: float, pages: Sequence[int], skip_page: int, pitch_deg: Optional[float]) -> Optional[dict[str, Any]]:
    """The roof area the first roof sheet after this floor states in its table: the surface on the slope, or the flat area and the pitch."""
    first_plan = True
    for index in sorted(pages, key=lambda n: (n - skip_page) % max(1, len(doc))):
        if index == skip_page or not re.search(r"ROOF", doc[index].get_text(), re.I):
            continue
        surface, flat = _table_figure(doc[index], ROOF_SURFACE_RE), _table_figure(doc[index], ROOF_FLAT_RE)
        if not surface and not flat and first_plan and ROOF_PLAN_RE.search(doc[index].get_text()):
            first_plan = False                             # only the roof plan that follows this floor, never another house's
            if (slopes := _slope_areas(doc[index])) and 0.97 * house_m2 <= slopes[1] <= 1.6 * house_m2:          # laid flat, about the house's own size
                return {"page_index": index, "sloped_m2": slopes[0], "roof_plan_m2": slopes[1], "printed": "slopes"}
        if not surface and not flat:
            continue
        plan = flat
        slope = surface if surface else round(plan / math.cos(math.radians(pitch_deg)), 2) if pitch_deg and 0 < pitch_deg < 65 else None
        if slope is None or not 0.97 * house_m2 <= (plan or slope) <= 2.0 * house_m2 or plan and not plan <= slope <= 1.6 * plan:
            return None
        return {"page_index": index, "sloped_m2": slope, "roof_plan_m2": plan, "printed": "surface" if surface else "flat"}
    return None


OUTDOOR_NAME_RE = re.compile(r"^(?:PATIO|PORCH|ALFRESCO|VERANDAH?|DECK|PORTICO|BALCONY)$", re.I)
OUTDOOR_FLOOR_RE = re.compile(r"^(TILE|TIMBER|EXPOSED|BROOM|CONCRETE|DECKING)", re.I)


def _covered_outside(page: Any, roof: Any, house: Any, k: float, eaves: Sequence[int]) -> list[dict[str, Any]]:
    """The patios and porches: wherever the roof reaches past the walls by more than an eave, with the name and floor printed there."""
    eave = (eaves[0] if eaves else 450) / 1000.0
    wide = roof.buffer(-eave, join_style=2).difference(house.buffer(0.02, join_style=2)).buffer(-0.35, join_style=2).buffer(0.35, join_style=2)
    words = [(Point((w[0] + w[2]) / 2 * k, (w[1] + w[3]) / 2 * k), str(w[4]).strip()) for w in page.get_text("words")]
    out = []
    for g in getattr(wide, "geoms", [wide]):
        if g.geom_type != "Polygon" or g.area < 1.0:
            continue
        names = [(p, t.upper()) for p, t in words if OUTDOOR_NAME_RE.match(t) and g.buffer(0.3).contains(p)]
        floors = [(p, t.upper()) for p, t in words if OUTDOOR_FLOOR_RE.match(t) and g.buffer(0.1).contains(p)]
        out.append({"name": names[0][1] if names else None, "floor": floors[0][1] if floors else None, "area_m2": round(g.area, 2),
                    "outline_m": [[round(x, 3), round(y, 3)] for x, y in g.exterior.simplify(0.04).coords[:-1]]})
    return out


def _ridges_and_valleys(faces: Sequence[Mapping[str, Any]]) -> tuple[float, float]:
    """Metres of ridge and hip, and of valley, along the slope. Where two slopes meet, water runs away from a ridge or hip on both sides
    and towards a valley on both; anything else is a roof running into a wall or a step."""
    capping = valley = 0.0
    for f in faces:
        dx, dy = _WAY[f["fall"]]
        for a, b, (nx, ny) in _edges(f["shape"]):
            n = math.dist(a, b)
            for i in range(steps := max(1, round(n / 0.25))):
                t = (i + 0.5) / steps
                past = Point(a[0] + t * (b[0] - a[0]) + 0.12 * nx, a[1] + t * (b[1] - a[1]) + 0.12 * ny)
                other = next((g for g in faces if g is not f and g["shape"].distance(past) < 0.12), None)
                if other is None:
                    continue
                ox, oy = _WAY[other["fall"]]
                mine, theirs = nx * dx + ny * dy, -(nx * ox + ny * oy)
                rise = abs((b[0] - a[0]) * dx + (b[1] - a[1]) * dy) / n * math.tan(math.radians(f["pitch_deg"]))
                part = n / steps * math.hypot(1.0, rise) / 2.0                 # the slope on the other side counts the other half
                if mine < -0.1 and theirs < -0.1:
                    capping += part
                elif mine > 0.1 and theirs > 0.1:
                    valley += part
    return round(capping, 2), round(valley, 2)


def _measured(faces: Sequence[dict[str, Any]], roof: Any, house: Any, broken: Sequence[tuple[int, float, float, float]], move: Optional[tuple[float, float]],
              found: Mapping[str, Any], page: int, mm: float) -> dict[str, Any]:
    from shapely.affinity import translate

    if move:
        roof = translate(roof, *move)
        for f in faces:
            f["shape"] = translate(f["shape"], *move)
        broken = [(w, at + move[0 if w else 1], a + move[1 if w else 0], b + move[1 if w else 0]) for w, at, a, b in broken]
    gutters = verges = 0.0
    edge = roof.boundary.buffer(0.15)
    for f in faces:
        if not f["fall"]:
            gutters = None
            break
        dx, dy = _WAY[f["fall"]]
        for a, b, (nx, ny) in _edges(f["shape"]):
            if edge.contains(LineString([a, b]).interpolate(0.5, normalized=True)):
                if nx * dx + ny * dy > 0.7:
                    gutters += math.dist(a, b)
                else:
                    verges += math.dist(a, b)
    eaves = _eave_widths(roof, broken) if move else []
    lapped = _lower_slopes_under_upper(faces, roof, house, eaves) if move else 0.0
    whole = roof.area / sum(f["shape"].area for f in faces)                   # the width of a ridge cap between two slopes belongs to them
    sloped = whole * sum(f["shape"].area / math.cos(math.radians(f["pitch_deg"])) for f in faces) + lapped
    printed = next((v for v in found["printed_all"] if min(abs(v - sloped), abs(v - roof.area)) <= AREA_AGREES * v), None) or found.get("printed_by_slope_m2")
    under = _wall_line_outline(house, broken) if move else None
    ridge, valley = _ridges_and_valleys(faces) if gutters is not None else (None, None)
    from pb_residential_roof_parts import eaves_by_side, slope_edges
    return {
        "parts": slope_edges(faces, roof, under if under is not None else house if move else None) if gutters is not None else {},
        "eaves_by_side": eaves_by_side(roof, house, broken) if move else [],
        "page_index": page, "mm_per_pt": round(mm, 4), "drawn_as": found["drawn_as"], "roof_plan_m2": round(roof.area, 2), "sloped_m2": round(sloped, 2),
        "lapped_under_upper_roof_m2": round(lapped, 2), "printed_roof_area_m2": printed, "laid_over_floor_plan": move is not None,
        "gutter_lm": round(gutters, 2) if gutters is not None else None, "verge_lm": round(verges, 2) if gutters is not None else None,
        "ridge_and_hip_lm": ridge, "valley_lm": valley,
        "edge_lm": round(roof.exterior.length, 2), "eave_widths_mm": eaves, "soffit_m2": round(roof.difference(under).area, 2) if under is not None else None,
        "slopes": [{"pitch_deg": f["pitch_deg"], "falls_to": f["fall"], "plan_m2": round(f["shape"].area, 2),
                    "outline_m": [[round(x, 3), round(y, 3)] for x, y in f["shape"].exterior.coords[:-1]],
                    "laps_under_m": f.get("laps_under_m")} for f in faces],
    }


def _eave_widths(roof: Any, broken: Sequence[tuple[int, float, float, float]]) -> list[int]:
    """How far the roof runs past the broken wall line, commonest first, in millimetres."""
    seen: dict[int, float] = defaultdict(float)
    for a, b, (nx, ny) in _edges(roof):
        way, at, sign = (1, a[0], nx) if abs(nx) > 0.99 else (0, a[1], ny)
        lo, hi = sorted((a[1], b[1]) if way else (a[0], b[0]))
        gaps = [((at - line) * sign, min(hi, d) - max(lo, c)) for w, line, c, d in broken if w == way and min(hi, d) - max(lo, c) > 0.5]
        gaps = [g for g in gaps if MIN_EAVE_M <= g[0] <= MAX_EAVE_M]
        if gaps:
            d, run = min(gaps)
            seen[int(round(d * 20)) * 50] += run
    return [k for k, _ in sorted(seen.items(), key=lambda q: -q[1])]


def _wall_line_outline(house: Any, broken: Sequence[tuple[int, float, float, float]]) -> Any:
    """The floor under the roof inside the broken wall line: the house with its covered patio and porch, and without a court open to the sky."""
    lines = [LineString([(at, a - 0.25), (at, b + 0.25)] if w else [(a - 0.25, at), (b + 0.25, at)]) for w, at, a, b in broken]
    cells = [Polygon(c.exterior) for c in polygonize(unary_union([*lines, house.boundary]))]
    joined = unary_union([house, *(c for c in cells if c.area > 0.5 and c.buffer(0.1).intersects(house))])
    joined = joined if joined.geom_type == "Polygon" else house
    return joined.difference(unary_union([Polygon(i) for i in house.interiors])) if len(house.interiors) else joined


def _lower_slopes_under_upper(faces: Sequence[dict[str, Any]], roof: Any, house: Any, eaves: Sequence[int]) -> float:
    """Where two slopes rise to one line from opposite sides, the higher one runs past its wall and the lower one carries on beneath it."""
    hipped = any(min(abs(a[0] - b[0]), abs(a[1] - b[1])) > 0.5 for f in faces for a, b, _ in _edges(f["shape"]))      # its slopes meet at ridges, hips and valleys
    if not eaves or hipped:
        return 0.0
    more = 0.0
    for a in faces:
        for b in faces:
            if a is b or {a["fall"], b["fall"]} not in ({"top", "bottom"}, {"left", "right"}):
                continue
            k = 1 if a["fall"] in ("top", "bottom") else 0
            top = {id(f): _rise_at_meeting(f, k, other) for f, other in ((a, b), (b, a))}
            if top[id(a)] is None or top[id(b)] is None or top[id(a)] >= top[id(b)] - 0.15:
                continue                                        # ``a`` is the lower one
            near, (dx, dy) = b["shape"].buffer(0.12, join_style=2), _WAY[a["fall"]]
            run = sum(LineString([p, q]).intersection(near).length for p, q, (nx, ny) in _edges(a["shape"]) if nx * dx + ny * dy < -0.99)
            lap = eaves[0] / 1000.0
            a["laps_under_m"] = lap
            more += run * lap / math.cos(math.radians(a["pitch_deg"]))
    return more


def _rise_at_meeting(face: Mapping[str, Any], k: int, other: Mapping[str, Any]) -> Optional[float]:
    """How far a slope has climbed from its low edge where it meets the other one."""
    shared = face["shape"].buffer(0.08, join_style=2).intersection(other["shape"].buffer(0.08, join_style=2))
    if shared.is_empty or max(shared.bounds[2] - shared.bounds[0], shared.bounds[3] - shared.bounds[1]) < 1.0:
        return None
    lo, hi = face["shape"].bounds[k], face["shape"].bounds[k + 2]
    at = (shared.bounds[k] + shared.bounds[k + 2]) / 2.0
    run = at - lo if face["fall"] in ("top", "left") else hi - at
    return run * math.tan(math.radians(face["pitch_deg"]))
