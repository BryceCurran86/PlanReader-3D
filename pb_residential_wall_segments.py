"""Which of the wall lines read off a plan are walls.

A strip between two parallel lines is a wall's shape, and so are a beam overhead drawn in two broken lines, the gap between two pillows,
the arm of a sofa, a table's edge and the box round an area figure. A beam is known by its broken lines. The others stand inside one room
at a thickness the plan hardly uses, and reach no wall, are thinner than any stud wall, or are left
empty on a plan that fills its walls in.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from statistics import median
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
LIGHT_PEN = 0.6                   # of the lightest pen the plan draws its partitions in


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


def _solid_shapes(drawings: Sequence[Mapping[str, Any]], mm_per_pt: float, palest: float = 0.75) -> list[Polygon]:
    """Shapes filled in a grey or black, at least as thick as a stud."""
    out = []
    for d in drawings:
        fill, r = d.get("fill"), d.get("rect")
        if not fill or r is None or max(fill) > palest or max(fill) - min(fill) > 0.06 or min(r[2] - r[0], r[3] - r[1]) * mm_per_pt < 40.0:
            continue
        rings: list[list[tuple[float, float]]] = [[]]
        for it in d.get("items") or ():
            if it[0] in ("l", "c"):
                a, b = ((float(q[0]), float(q[1])) for q in (it[1], it[-1]))
                if rings[-1] and math.dist(rings[-1][-1], a) > 0.01:          # the next of several shapes filled in one go
                    rings.append([])
                rings[-1] += [a, b]
            elif it[0] == "re":
                q = it[1]
                out.append(Polygon([(q[0], q[1]), (q[2], q[1]), (q[2], q[3]), (q[0], q[3])]).buffer(0))
        whole = Polygon()
        for shape in sorted((Polygon(ring).buffer(0) for ring in rings if len(ring) >= 4), key=lambda q: -q.area):
            whole = whole.difference(shape) if whole.contains(shape) else whole.union(shape)          # one inside another is a hole in it
        out.append(whole)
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


def _pen_of(line: LineString, inked: Sequence[tuple[LineString, float]], tree: STRtree, mm_per_pt: float) -> float:
    """How heavy the lighter of a strip's two faces is drawn, its width and its darkness together; 0 when a face is not drawn along most of it."""
    (ax, ay), (bx, by) = line.coords[0], line.coords[-1]
    long = line.length
    ux, uy = (bx - ax) / long, (by - ay) / long
    faces: dict[bool, list[tuple[float, float]]] = {True: [], False: []}
    for i in tree.query(line.buffer(230.0 / mm_per_pt, cap_style=2)):
        drawn, weight = inked[int(i)]
        ends = [(x - ax, y - ay) for x, y in (drawn.coords[0], drawn.coords[-1])]
        off = [y * ux - x * uy for x, y in ends]
        if abs(off[0] - off[1]) * mm_per_pt > 12.0 or abs(off[0]) * mm_per_pt > 230.0:
            continue
        lo, hi = sorted(x * ux + y * uy for x, y in ends)
        if min(hi, long) > max(lo, 0.0):
            faces[off[0] >= 0.0].append((weight, (min(hi, long) - max(lo, 0.0)) / long))
    return min(max((w for w, _ in face if sum(c for v, c in face if v >= 0.95 * w) >= 0.5), default=0.0) for face in faces.values())


def _unlike_the_walls(lines: Sequence[LineString], doubtful: Sequence[bool], parting: Sequence[bool], outer: Sequence[LineString],
                      drawings: Sequence[Mapping[str, Any]], mm_per_pt: float) -> list[bool]:
    """Strips inside one room that are not drawn as this plan draws the walls between its rooms: left empty where those are filled in,
    or in a much lighter pen; or with a face missing, in a group that reaches no wall, as a table's edges are."""
    none = [False] * len(lines)
    between = [line for line, p in zip(lines, parting) if p]
    total = sum(line.length for line in between)
    if not any(doubtful) or len(between) < 5:
        return none
    solid = _solid_shapes(drawings, mm_per_pt)
    shapes = STRtree(solid) if solid else None

    def filled(line: LineString, off: float = 20.0) -> float:
        near = [solid[int(i)] for i in shapes.query(line.buffer(off / mm_per_pt))] if shapes else []
        return unary_union(near).buffer(off / mm_per_pt).intersection(line).length / line.length if near else 0.0

    inked: list[tuple[LineString, float]] = []
    for d in drawings:
        colour = d.get("color")
        if not colour:
            continue
        weight = float(d.get("width") or 0.0) * (1.0 - 0.7 * sum(colour) / len(colour))
        for it in d.get("items") or ():
            if it[0] == "l":
                edges = [(it[1], it[2])]
            elif it[0] == "re":
                x0, y0, x1, y1 = it[1][0], it[1][1], it[1][2], it[1][3]
                edges = [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]
            else:
                continue
            inked += [(LineString([(float(a[0]), float(a[1])), (float(b[0]), float(b[1]))]), weight) for a, b in edges
                      if math.dist((a[0], a[1]), (b[0], b[1])) * mm_per_pt >= 60.0]
    tree = STRtree([line for line, _ in inked])
    reach = FREE_MM / mm_per_pt
    if sum(line.length for line in between if filled(line) >= 0.5) >= 0.55 * total:
        unlike = [d and filled(line) < 0.45 and filled(line, 48.0) < 0.9 for line, d in zip(lines, doubtful)]
        usual = median([_pen_of(line, inked, tree, mm_per_pt) for line in between])
        meets = lambda n, q: (any(w.distance(Point(*q)) <= reach for m, w in enumerate([*lines, *outer]) if m != n)
                              or (shapes is not None and len(shapes.query(Point(*q).buffer(60.0 / mm_per_pt), predicate="intersects")) > 0))
        steps = [(line, w) for line, w in inked if 600.0 <= line.length * mm_per_pt <= 2200.0]
        treads = STRtree([line for line, _ in steps]) if steps else None

        def beside_a_stair(line: LineString) -> bool:
            """Six treads or more end on it: the low wall or the balustrade of a flight."""
            (ax, ay), (bx, by) = line.coords[0], line.coords[-1]
            ux, uy = (bx - ax) / line.length, (by - ay) / line.length
            at = set()
            for k in treads.query(line.buffer(130.0 / mm_per_pt, cap_style=2)) if treads else ():
                ends = [(x - ax, y - ay) for x, y in (steps[int(k)][0].coords[0], steps[int(k)][0].coords[-1])]
                along = [x * ux + y * uy for x, y in ends]
                off = sorted(abs(y * ux - x * uy) * mm_per_pt for x, y in ends)
                if abs(along[0] - along[1]) * mm_per_pt <= 15.0 and off[0] <= 130.0 and off[1] >= 600.0:
                    at.add(round(along[0] * mm_per_pt / 20.0))
            rows = sorted(at)
            return sum(200.0 <= (q - p) * 20.0 <= 360.0 for p, q in zip(rows, rows[1:])) >= 5

        def still_a_wall(n: int, line: LineString) -> bool:
            """One left empty, or broken by a wide opening, from wall to wall in the walls' own pen or with a solid stub at an end."""
            if line.length * mm_per_pt < 1500.0:
                return False
            if beside_a_stair(line):
                return True
            return all(meets(n, q) for q in (line.coords[0], line.coords[-1])) and (
                filled(line) >= 0.08 or (usual > 0.0 and _pen_of(line, inked, tree, mm_per_pt) >= 0.95 * usual))

        return [u and not still_a_wall(n, line) for n, (u, line) in enumerate(zip(unlike, lines))]
    if not inked:
        return none
    pens = sorted(((_pen_of(line, inked, tree, mm_per_pt), line.length) for line in between), reverse=True)
    lightest, seen = 0.0, 0.0
    for weight, long in pens:                      # the pen that nine tenths of the partitions are drawn in, or heavier
        lightest, seen = weight, seen + long
        if seen >= 0.85 * total:
            break
    if lightest <= 0.0:
        return none
    firm = [line for line, d in zip(lines, doubtful) if not d] + list(outer)
    linked = {i for i, d in enumerate(doubtful) if d and any(w.distance(lines[i]) <= reach for w in firm)}
    grown = True
    while grown:
        more = {i for i, d in enumerate(doubtful) if d and i not in linked and any(lines[j].distance(lines[i]) <= reach for j in linked)}
        linked |= more
        grown = bool(more)
    out = []
    for i, (line, d) in enumerate(zip(lines, doubtful)):
        weight = _pen_of(line, inked, tree, mm_per_pt) if d else 0.0
        out.append(d and (0.0 < weight < LIGHT_PEN * lightest or (weight == 0.0 and i not in linked)))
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

    def parts_rooms(s: Mapping[str, Any]) -> bool:
        (ax, ay), (bx, by) = s["start"], s["end"]
        long = math.dist((ax, ay), (bx, by)) or 1.0
        nx, ny, x, y = -(by - ay) / long * off, (bx - ax) / long * off, (ax + bx) / 2.0, (ay + by) / 2.0
        a, b = (next((n for n, q in enumerate(rooms) if q.contains(Point(x + w * nx, y + w * ny))), None) for w in (1, -1))
        return long * mm_per_pt >= 400.0 and None not in (a, b) and a != b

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
    inside = [one_room(s) for s in segments]
    if drawings and any(inside):
        unlike = _unlike_the_walls(lines, inside, [parts_rooms(s) for s in segments], outer, drawings, mm_per_pt)
        keep = [n for n, u in enumerate(unlike) if not u]
        segments, lines, thick, rare, inside = ([v[n] for n in keep] for v in (segments, lines, thick, rare, inside))
    suspect = [r and one for r, one in zip(rare, inside)]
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
