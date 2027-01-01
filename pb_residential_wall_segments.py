"""Which of the wall lines read off a plan are walls.

A strip between two parallel lines is a wall's shape, and so are a beam overhead drawn in two broken lines, the gap between two pillows,
the arm of a sofa, a table's edge and the box round an area figure. A beam is known by its broken lines. The others stand inside one room
at a thickness the plan hardly uses, and reach no wall, are thinner than any stud wall, or are left
empty on a plan that fills its walls in.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from shapely import STRtree
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from pb_residential_drawn_fixtures import _linework

BESIDE_MM = 300.0                 # the floor looked at on each side of a wall
RARE_SHARE = 0.09                 # of the length of every wall line on the sheet
FREE_MM = 250.0                   # an end nearer a wall than this meets it
THIN_MM = 76.0                    # a stud and nothing on it
SHORTEST_LEFT_MM = 250.0
SOLID_SHARE = 0.6                 # a plan that fills its walls in does not draw one in outline


def _cut(lo: float, hi: float, cuts: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    out, at = [], lo
    for a, b in sorted(cuts):
        if a > at:
            out.append((at, min(a, hi)))
        at = max(at, b)
        if at >= hi:
            break
    return out + ([(at, hi)] if at < hi else [])


def _joined(spans: Sequence[tuple[float, float]], gap: float) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + gap:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _solid_shapes(drawings: Sequence[Mapping[str, Any]], mm_per_pt: float) -> list[Polygon]:
    """Shapes filled in a grey or black, at least as thick as a stud."""
    out = []
    for d in drawings:
        fill, r = d.get("fill"), d.get("rect")
        if not fill or r is None or max(fill) > 0.75 or max(fill) - min(fill) > 0.06 or min(r[2] - r[0], r[3] - r[1]) * mm_per_pt < 40.0:
            continue
        points: list[tuple[float, float]] = []
        for it in d.get("items") or ():
            if it[0] == "l":
                points += [(float(q[0]), float(q[1])) for q in it[1:3]]
            elif it[0] == "re":
                q = it[1]
                out.append(Polygon([(q[0], q[1]), (q[2], q[1]), (q[2], q[3]), (q[0], q[3])]).buffer(0))
        if len(points) >= 4:
            out.append(Polygon(points).buffer(0))
    return [q for q in out if not q.is_empty]


def without_beams(segments: Sequence[Mapping[str, Any]], drawings: Sequence[Mapping[str, Any]], mm_per_pt: float) -> list[dict[str, Any]]:
    """The wall lines without the lengths drawn in nothing but two broken lines, which is a beam or a bulkhead overhead."""
    if not segments:
        return []
    xs = [v for s in segments for v in (s["start"][0], s["end"][0])]
    ys = [v for s in segments for v in (s["start"][1], s["end"][1])]
    edge = 400.0 / mm_per_pt
    area = (min(xs) - edge, min(ys) - edge, max(xs) + edge, max(ys) + edge)
    rows: tuple[dict[int, list[tuple[float, float, float, bool]]], ...] = ({}, {})
    for a, b, dashed in _linework(drawings, area, mm_per_pt):
        for k in (0, 1):
            if dashed < 2 and abs(a[1 - k] - b[1 - k]) * mm_per_pt <= 6.0 and abs(a[k] - b[k]) * mm_per_pt >= 25.0:
                at = (a[1 - k] + b[1 - k]) / 2.0
                rows[k].setdefault(int(at * mm_per_pt // 100.0), []).append((at, min(a[k], b[k]), max(a[k], b[k]), bool(dashed)))
    tones: list[tuple[float, float, float, float]] = []
    for d in drawings:
        fill, r = d.get("fill"), d.get("rect")
        if fill and r is not None and max(fill) <= 0.86 and max(fill) - min(fill) <= 0.06 and min(r[2] - r[0], r[3] - r[1]) * mm_per_pt >= 40.0:
            tones.append((r[0], r[1], r[2], r[3]))
    out: list[dict[str, Any]] = []
    for s in segments:
        (x0, y0), (x1, y1) = s["start"], s["end"]
        k = 0 if abs(x1 - x0) >= abs(y1 - y0) else 1
        lo, hi = sorted((s["start"][k], s["end"][k]))
        at = (s["start"][1 - k] + s["end"][1 - k]) / 2.0
        if s.get("angled") or abs(s["start"][1 - k] - s["end"][1 - k]) * mm_per_pt > 12.0:
            out.append(dict(s))
            continue
        reach = (float(s["thickness_mm"]) / 2.0 + 45.0) / mm_per_pt
        near = [r for n in range(int((at - reach) * mm_per_pt // 100.0), int((at + reach) * mm_per_pt // 100.0) + 1) for r in rows[k].get(n, ())
                if abs(r[0] - at) <= reach and r[1] < hi and r[2] > lo]
        broken: dict[int, list[tuple[float, float]]] = {}
        for r in near:
            if r[3]:
                broken.setdefault(round(r[0] * mm_per_pt / 12.0), []).append((r[1], r[2]))
        faces = [(n * 12.0, _joined(v, 60.0 / mm_per_pt)) for n, v in sorted(broken.items())]
        both = [(max(a, c), min(b, d)) for i, (p, u) in enumerate(faces) for q, v in faces[i + 1:] if q - p >= 45.0
                for a, b in u for c, d in v if (min(b, d) - max(a, c)) * mm_per_pt >= 600.0]
        if not both:
            out.append(dict(s))
            continue
        solid = [(r[1], r[2]) for r in near if not r[3] and (r[2] - r[1]) * mm_per_pt >= 250.0]
        solid += [(t[k], t[k + 2]) for t in tones if t[1 - k] - reach <= at <= t[3 - k] + reach and (t[3 - k] - t[1 - k]) * mm_per_pt <= 420.0
                  and (t[k + 2] - t[k]) * mm_per_pt >= 250.0]
        walls = _joined(solid, 30.0 / mm_per_pt)
        cuts = [piece for a, b in _joined(both, 0.0) for piece in _cut(max(a, lo), min(b, hi), walls)]
        if not cuts:
            out.append(dict(s))
            continue
        for a, b in _cut(lo, hi, cuts):
            if (b - a) * mm_per_pt >= SHORTEST_LEFT_MM:
                new = dict(s)
                new["start"], new["end"] = ([round(a, 2), round(at, 2)], [round(b, 2), round(at, 2)]) if k == 0 else ([round(at, 2), round(a, 2)], [round(at, 2), round(b, 2)])
                out.append(new)
    return out


def without_furniture(segments: Sequence[Mapping[str, Any]], regions: Sequence[Mapping[str, Any]], envelope: Mapping[str, Any] | None,
                      mm_per_pt: float, drawings: Sequence[Mapping[str, Any]] = ()) -> list[dict[str, Any]]:
    """The wall lines without the strips that part no rooms, are of a thickness the plan hardly uses, and reach no wall or are thinner than a stud wall."""
    lines = [LineString([s["start"], s["end"]]) for s in segments]
    total = sum(line.length for line in lines)
    rooms = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions if len(r.get("polygon_pdf_pts") or ()) >= 4]
    if total <= 0 or not rooms:
        return [dict(s) for s in segments]
    ring = (envelope or {}).get("outer_ring_pdf_pts") or ()
    outer = [LineString([*ring, ring[0]])] if len(ring) >= 4 else []
    off = BESIDE_MM / mm_per_pt

    def one_room(s: Mapping[str, Any]) -> bool:
        (ax, ay), (bx, by) = s["start"], s["end"]
        long = math.dist((ax, ay), (bx, by)) or 1.0
        nx, ny = -(by - ay) / long * off, (bx - ax) / long * off
        same = 0
        for t in (0.1, 0.3, 0.5, 0.7, 0.9):
            x, y = ax + (bx - ax) * t, ay + (by - ay) * t
            a, b = (next((n for n, q in enumerate(rooms) if q.contains(Point(x + w * nx, y + w * ny))), None) for w in (1, -1))
            same += a is not None and a == b
        return same >= 4

    thick = [float(s.get("main_thickness_mm") or s["thickness_mm"]) for s in segments]
    rare = [sum(line.length for line, t in zip(lines, thick) if abs(t - mine) <= 12.0) < RARE_SHARE * total for mine in thick]
    suspect = [r and one_room(s) for r, s in zip(rare, segments)]
    all_solid = False
    if any(suspect) and drawings and (solid := _solid_shapes(drawings, mm_per_pt)):
        tree = STRtree(solid)
        filled = [unary_union([solid[i] for i in tree.query(line)]).buffer(20.0 / mm_per_pt).intersection(line).length >= 0.5 * line.length for line in lines]
        suspect = [s and not f for s, f in zip(suspect, filled)]             # one filled in solid is a wall at any thickness
        ordinary = sum(line.length for line, s in zip(lines, rare) if not s) or 1.0
        all_solid = sum(line.length for line, f, s in zip(lines, filled, rare) if f and not s) >= SOLID_SHARE * ordinary
    firm = [line for line, s in zip(lines, suspect) if not s] + outer
    kept = []
    for s, t, doubtful in zip(segments, thick, suspect):
        if doubtful and (all_solid or t <= THIN_MM or all(min((w.distance(Point(*q)) for w in firm), default=1e9) * mm_per_pt > FREE_MM for q in (s["start"], s["end"]))):
            continue
        kept.append(dict(s))
    return kept


def without_breakfast_bars(segments: Sequence[Mapping[str, Any]], regions: Sequence[Mapping[str, Any]], fixtures: Sequence[Mapping[str, Any]],
                           mm_per_pt: float) -> list[dict[str, Any]]:
    """The wall lines without the raised bar along a kitchen bench: as deep as a shelf, against the bench for most of its length, and one room round both."""
    benches = [box(*f["bounds_pt"]) for f in fixtures if f.get("kind") in ("kitchen_bench", "kitchen_island") and f.get("source") == "drawn" and len(f.get("bounds_pt") or ()) == 4]
    rooms = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions if len(r.get("polygon_pdf_pts") or ()) >= 4]
    kept = []
    for s in segments:
        deep = float(s.get("main_thickness_mm") or s["thickness_mm"])
        line = LineString([s["start"], s["end"]])
        if 200.0 <= deep <= 450.0 and not s.get("angled"):
            body = line.buffer((deep / 2.0 + 40.0) / mm_per_pt, cap_style=2)
            beside = [b for b in benches if body.intersects(b)]
            k = 0 if abs(s["end"][0] - s["start"][0]) >= abs(s["end"][1] - s["start"][1]) else 1
            off = (deep / 2.0 + 250.0) / mm_per_pt
            c = line.centroid
            against = [b for b in beside if min(b.bounds[k + 2], max(s["start"][k], s["end"][k])) - max(b.bounds[k], min(s["start"][k], s["end"][k])) >= 0.6 * line.length
                       and not b.contains(c)]
            open_sides = [Point(c.x, c.y + w * off) if k == 0 else Point(c.x + w * off, c.y) for w in (1, -1)]
            if line.length * mm_per_pt >= 1200.0 and any(q.contains(o) and not b.contains(o) and q.buffer(0.3 * 1000.0 / mm_per_pt).contains(b.centroid)
                                                         for b in against for o in open_sides for q in rooms):
                continue
        kept.append(dict(s))
    return kept


def walls_among(segments: Sequence[Mapping[str, Any]], drawings: Sequence[Mapping[str, Any]], regions: Sequence[Mapping[str, Any]],
                envelope: Mapping[str, Any] | None, mm_per_pt: float) -> list[dict[str, Any]]:
    return without_furniture(without_beams(segments, drawings, mm_per_pt), regions, envelope, mm_per_pt, drawings)


__all__ = ["walls_among", "without_beams", "without_breakfast_bars", "without_furniture"]
