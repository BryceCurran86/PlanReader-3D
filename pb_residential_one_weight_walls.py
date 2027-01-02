"""Sheets drawn in one line weight: the walls are told by their two faces, not by a heavier pen.

Some offices plot everything at the same hairline. Walls are then the pairs of long parallel lines one wall thickness apart, and are
handed on at the weight other sheets draw them, so the same reading serves both.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Mapping, Sequence

HAIRLINE_PT = 0.2                       # heavier than this and the sheet's own pens tell the walls
ONE_WEIGHT_SHARE = 0.97
FEWEST_LINES = 400
WALL_MM = (65.0, 360.0)
LEAST_FACE_MM = 300.0
STAIR_LINES = 4                         # so many lines the same short step apart are treads, decking or a pergola
WALL_PEN_PT = 0.7
FEWEST_WALLS = 12


def _black(drawing: Mapping[str, Any]) -> bool:
    colour = drawing.get("color")
    return bool(colour) and max(colour) <= 0.35 and str(drawing.get("dashes") or "").strip() in ("", "[] 0")


def drawn_in_one_weight(drawings: Sequence[Mapping[str, Any]]) -> bool:
    weights: Counter = Counter()
    for d in drawings:
        if _black(d):
            weights[round(float(d.get("width") or 0.0), 2)] += sum(1 for i in d.get("items") or () if i[0] == "l")
    total = sum(weights.values())
    if total < FEWEST_LINES:
        return False
    weight, lines = weights.most_common(1)[0]
    return weight < HAIRLINE_PT and lines >= ONE_WEIGHT_SHARE * total


def _straight_lines(drawings) -> dict[str, list[tuple[float, float, float]]]:
    """Level and across lines as (level, from, to), touching pieces joined."""
    raw: dict[str, dict[float, list[list[float]]]] = {"h": defaultdict(list), "v": defaultdict(list)}
    for d in drawings:
        if not _black(d):
            continue
        for item in d.get("items") or ():
            if item[0] == "l":
                sides = [(item[1].x, item[1].y, item[2].x, item[2].y)]
            elif item[0] == "re":
                r = item[1]
                sides = [(r.x0, r.y0, r.x1, r.y0), (r.x0, r.y1, r.x1, r.y1), (r.x0, r.y0, r.x0, r.y1), (r.x1, r.y0, r.x1, r.y1)]
            else:
                continue
            for x0, y0, x1, y1 in sides:
                if abs(y0 - y1) <= 0.1 < abs(x0 - x1):
                    raw["h"][round((y0 + y1) / 2, 1)].append([min(x0, x1), max(x0, x1)])
                elif abs(x0 - x1) <= 0.1 < abs(y0 - y1):
                    raw["v"][round((x0 + x1) / 2, 1)].append([min(y0, y1), max(y0, y1)])
    out: dict[str, list[tuple[float, float, float]]] = {"h": [], "v": []}
    for axis, levels in raw.items():
        for level, pieces in levels.items():
            pieces.sort()
            run = list(pieces[0])
            for lo, hi in pieces[1:]:
                if lo <= run[1] + 0.3:
                    run[1] = max(run[1], hi)
                else:
                    out[axis].append((level, run[0], run[1]))
                    run = [lo, hi]
            out[axis].append((level, run[0], run[1]))
    return out


def _wall_faces(lines: list[tuple[float, float, float]], mm_per_pt: float) -> list[tuple[float, float, float]]:
    """The stretches of these parallel lines that face another one wall thickness away."""
    lines = sorted(l for l in lines if l[2] - l[1] >= 60.0 / mm_per_pt)
    near, far, least = WALL_MM[0] / mm_per_pt, WALL_MM[1] / mm_per_pt, LEAST_FACE_MM / mm_per_pt
    beside = lambda a, b: min(a[2], b[2]) - max(a[1], b[1])
    alike = lambda a, b: beside(a, b) >= 0.7 * max(a[2] - a[1], b[2] - b[1])
    treads = set()
    for i, a in enumerate(lines):
        for b in lines[i + 1:]:
            step = b[0] - a[0]
            if step > far:
                break
            if step < 0.6 * near or not alike(a, b):
                continue
            row, last = [a, b], b
            for c in lines:
                if abs(c[0] - last[0] - step) <= 0.12 * step and alike(last, c):
                    row.append(c)
                    last = c
            if len(row) >= STAIR_LINES:
                treads.update(row)
    faces = []
    for i, a in enumerate(lines):
        if a in treads:
            continue
        for b in lines[i + 1:]:
            gap = b[0] - a[0]
            if gap > far + 0.2:
                break
            if gap < near - 0.1 or b in treads:
                continue
            lo, hi = max(a[1], b[1]), min(a[2], b[2])
            if hi - lo < least or hi - lo < 1.5 * gap:
                continue
            reach = far + 0.5                                        # a face runs on past its partner's end, round the corner
            for level, start, end in (a, b):
                faces.append((level, max(start, lo - reach), min(end, hi + reach)))
    return faces


def walls_in_a_wall_pen(drawings: Sequence[Mapping[str, Any]], *, mm_per_pt: float, no_walls_found: bool = False) -> list[Any] | None:
    """The drawings with the walls' two faces added in the weight walls are usually drawn, or None where the sheet has its own pens.

    ``no_walls_found``: the sheet was read and gave none, so its faces are looked for whatever pen they are in."""
    import fitz

    if not mm_per_pt or not (no_walls_found or drawn_in_one_weight(drawings)):
        return None
    lines = _straight_lines(drawings)
    added = []
    for axis, rows in lines.items():
        for level, lo, hi in sorted(set(_wall_faces(rows, mm_per_pt))):
            a, b = (fitz.Point(lo, level), fitz.Point(hi, level)) if axis == "h" else (fitz.Point(level, lo), fitz.Point(level, hi))
            added.append({"type": "s", "items": [("l", a, b)], "color": (0.0, 0.0, 0.0), "fill": None, "width": WALL_PEN_PT, "dashes": "[] 0",
                          "stroke_opacity": 1.0, "fill_opacity": None, "even_odd": None, "closePath": False, "lineCap": (0, 0, 0), "lineJoin": 0.0,
                          "layer": "", "seqno": 0, "rect": fitz.Rect(min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y))})
    return [*drawings, *added] if len(added) >= 2 * FEWEST_WALLS else None


__all__ = ["drawn_in_one_weight", "walls_in_a_wall_pen"]
