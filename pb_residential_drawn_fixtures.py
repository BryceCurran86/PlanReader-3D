"""Kitchens, bathrooms and laundries read from the symbols a floor plan draws.

A cooktop is a group of burners, a sink or basin a rounded bowl, a shower a tray with lines from its corners, a bath a long rounded tub. A bench,
an island or a vanity is then the pair of lines that shuts in the fitting standing on it, as long as its front line is drawn. Nothing is placed
where the plan draws nothing."""
from __future__ import annotations

import math
from functools import lru_cache
import re
from typing import Any, Mapping, Optional, Sequence

import shapely
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import polygonize, unary_union
from shapely.strtree import STRtree

WET_RE = re.compile(r"\b(?:W\.?C\.?|TOILET|PDR|PWD|POWDER|BATH|BATHROOM|ENS|ENSUITE|SHR|SHW|SHOWER|WET ROOM)\b", re.IGNORECASE)
LAUNDRY_RE = re.compile(r"\bL'?D?RY\b|\bL'DRY\b|\bLAUNDRY\b|\bLDY\b", re.IGNORECASE)
NOT_HERE_RE = re.compile(r"\b(?:GARAGE|CARPORT|PORCH|PATIO|ALFRESCO|DECK|VERANDAH?|COURT|ROBE|W\.?I\.?R\.?|BED|BEDROOM|LINEN)\b", re.IGNORECASE)
KITCHEN_RE = re.compile(r"KIT|KTCH|PANTRY|\bW\.?I\.?P\b|SCULLERY|BUTLER|\bBAR\b|LIVING|DINING|MEALS|FAMILY|OPEN PLAN|UNNAMED|UNLABELLED|NO NAME", re.IGNORECASE)
FRIDGE_RE = re.compile(r"(?:REF|FR|FRIDGE|REFRIGERATOR|F/F)[.']?", re.IGNORECASE)
FAINTEST = 0.86
LINE_TOLERANCE_MM = 14.0
LINE_GAP_MM = 45.0
BENCH_DEPTH_MM = (400.0, 780.0)
ISLAND_DEPTH_MM = (600.0, 1350.0)
FRONT_LINE_MM = (450.0, 6500.0)


def _linework(drawings: Sequence[Mapping[str, Any]], area: tuple[float, float, float, float], mm: float) -> list[tuple[tuple[float, float], tuple[float, float], int]]:
    """Every drawn stroke in ``area`` as straight pieces, with 1 for a dashed one and 2 for a tile joint or a floorboard. A door's swing is too big a curve to belong to a fixture."""
    out, styles = [], []
    for d in drawings:
        r = d.get("rect")
        if r is None or r[0] > area[2] or r[2] < area[0] or r[1] > area[3] or r[3] < area[1]:
            continue
        colour = d.get("color")
        if colour is None:
            if min(d.get("fill") or (1,)) > 0.93 or len(d.get("items") or ()) > 60:
                continue
        elif max(colour) > FAINTEST:
            continue
        dashed = int(bool(re.search(r"\[\s*[\d.]", str(d.get("dashes") or ""))))
        style = (tuple(round(v, 2) for v in colour or ()), round(float(d.get("width") or 0.0), 2))
        for it in d.get("items") or ():
            if it[0] == "l":
                p = [(float(q[0]), float(q[1])) for q in it[1:3]]
            elif it[0] == "re":
                q = it[1]
                p = [(q[0], q[1]), (q[2], q[1]), (q[2], q[3]), (q[0], q[3]), (q[0], q[1])]
            elif it[0] == "qu":
                q = it[1]
                p = [(float(v[0]), float(v[1])) for v in (q.ul, q.ur, q.lr, q.ll, q.ul)]
            elif it[0] == "c":
                c = [(float(q[0]), float(q[1])) for q in it[1:5]]
                if max(math.dist(c[0], q) for q in c) * mm > 560.0:
                    continue
                p = []
                for k in range(7):
                    t = k / 6.0
                    w = ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3)
                    p.append((sum(a * v[0] for a, v in zip(w, c)), sum(a * v[1] for a, v in zip(w, c))))
            else:
                continue
            for a, b in zip(p, p[1:]):
                if math.dist(a, b) * mm > 0.3:
                    out.append((a, b, dashed))
                    styles.append(style)
    return [(a, b, 2 if k in hatch else dashed) for hatch in (_hatching(out, styles, mm),) for k, (a, b, dashed) in enumerate(out)]


def _hatching(strokes, styles, mm: float) -> set[int]:
    """Strokes of one pen that run side by side at one spacing, five or more in a row: tiles or boards, not a bench's edge."""
    held: set[int] = set()
    for k in (0, 1):
        by_style: dict[Any, list[tuple[float, float, float, int]]] = {}
        for i, (a, b, _dashed) in enumerate(strokes):
            if abs(a[1 - k] - b[1 - k]) * mm <= 4.0 and abs(a[k] - b[k]) * mm >= 90.0:
                by_style.setdefault(styles[i], []).append(((a[1 - k] + b[1 - k]) / 2.0 * mm, min(a[k], b[k]) * mm, max(a[k], b[k]) * mm, i))
        for rows in by_style.values():
            at: dict[int, list[tuple[float, float, float, int]]] = {}
            for r in rows:
                at.setdefault(round(r[0]), []).append(r)
            places = sorted(at)

            def beside(r, where):
                return next((q for d in (0, 1, -1, 2, -2) for q in at.get(where + d, ()) if min(q[2], r[2]) - max(q[1], r[1]) >= 60.0), None)

            for n, p in enumerate(places):
                for r in at[p]:
                    if r[3] in held:
                        continue
                    for q in places[n + 1:n + 40]:
                        step = q - p
                        if step > 700:
                            break
                        if step < 60:
                            continue
                        run = [r]
                        while (nxt := beside(run[-1], round(run[-1][0]) + step)) is not None:
                            run.append(nxt)
                        if len(run) >= 5:
                            held.update(v[3] for v in run)
                            break
    return held


def _joined_dashes(strokes, mm: float) -> list[tuple[tuple[float, float], tuple[float, float], int]]:
    """Lines drawn as three or more separate short pieces, each read as one stroke from end to end."""
    rows: dict[tuple[int, int], list[tuple[float, float]]] = {}
    for a, b, dashed in strokes:
        long = math.dist(a, b) * mm
        if dashed == 2 or not 12.0 <= long <= 330.0:
            continue
        turn = math.atan2(b[1] - a[1], b[0] - a[0]) % math.pi
        turn = 0.0 if turn > math.pi - 0.01 else turn
        ux, uy = math.cos(turn), math.sin(turn)
        t = sorted((a[0] * ux + a[1] * uy, b[0] * ux + b[1] * uy))
        rows.setdefault((round(math.degrees(turn)), round((a[0] * uy - a[1] * ux) * mm / 9.0)), []).append((t[0], t[1], turn, a[0] * uy - a[1] * ux))
    out = []
    for g in rows.values():
        g.sort()
        run = [g[0]]
        for q in [*g[1:], None]:
            end = max(v[1] for v in run)
            if q is not None and (q[0] - end) * mm <= (145.0 if min(abs(math.sin(q[2])), abs(math.cos(q[2]))) < 0.05 else 260.0):
                run.append(q)
                continue
            gaps = sum(1 for v, w in zip(run, run[1:]) if (w[0] - v[1]) * mm >= 15.0)
            if gaps >= 1 and (end - run[0][0]) * mm >= 200.0:
                turn, off = run[0][2], run[0][3]
                ux, uy = math.cos(turn), math.sin(turn)
                out.append(((run[0][0] * ux + off * uy, run[0][0] * uy - off * ux), (end * ux + off * uy, end * uy - off * ux), 0))
            if q is not None:
                run = [q]
    return out


def _long_lines(strokes, mm: float, upright: bool, dashes: bool = False) -> list[tuple[float, float, float]]:
    """(where, from, to) of the lines along one axis, collinear pieces joined over small gaps. With ``dashes`` broken lines are read as whole."""
    gap = (260.0 if dashes else LINE_GAP_MM) / mm
    k = 1 if upright else 0
    rows = sorted((round((a[1 - k] + b[1 - k]) / 2.0, 3), min(a[k], b[k]), max(a[k], b[k])) for a, b, dashed in strokes
                  if (dashed < 2 if dashes else not dashed) and abs(a[1 - k] - b[1 - k]) * mm <= 6.0 and abs(a[k] - b[k]) * mm >= 25.0)
    groups: list[list[tuple[float, float, float]]] = []
    for r in rows:
        if groups and r[0] - groups[-1][0][0] <= LINE_TOLERANCE_MM / mm:
            groups[-1].append(r)
        else:
            groups.append([r])
    out = []
    for g in groups:
        g.sort(key=lambda r: r[1])
        at, lo, hi = g[0]
        for w, a, b in g[1:]:
            if a - hi <= gap:
                hi = max(hi, b)
            else:
                out.append((at, lo, hi))
                at, lo, hi = w, a, b
        out.append((at, lo, hi))
    return [r for r in out if (r[2] - r[1]) * mm >= 180.0]


def _shape(face: Polygon, mm: float) -> dict[str, Any]:
    """The size and roundness of an outline, taken round its outside so that a tap drawn across its edge does not count against it."""
    ring = Polygon(face.exterior).convex_hull
    x0, y0, x1, y1 = ring.bounds
    w, h = (x1 - x0) * mm, (y1 - y0) * mm
    return {"poly": ring, "b": (x0, y0, x1, y1), "w": w, "h": h, "short": min(w, h), "long": max(w, h),
            "fills": ring.area / max(1e-9, (x1 - x0) * (y1 - y0)), "round": 4 * math.pi * ring.area / max(1e-9, ring.length ** 2),
            "corners": len(ring.simplify(4.0 / mm).exterior.coords) - 1}


def _closed_shapes(strokes, mm: float, pen_mm: float = 7.0) -> list[Polygon]:
    """Every outline the solid strokes close, a gap of a pen's width in it or not. The same strokes asked for again are not read again."""
    return list(_outlines_closed(tuple((tuple(a), tuple(b), dashed) for a, b, dashed in strokes), mm, pen_mm))


def _apart_by(a: Polygon, b: Polygon) -> float:
    """The area in one of two outlines and not the other. One that crosses itself by a hair is cleaned first."""
    try:
        return a.symmetric_difference(b).area
    except shapely.errors.GEOSException:
        return a.buffer(0).symmetric_difference(b.buffer(0)).area


@lru_cache(maxsize=4)
def _outlines_closed(strokes, mm: float, pen_mm: float) -> tuple[Polygon, ...]:
    from pb_residential_drawn_toilets import _chains

    pen = pen_mm / mm
    lines = [LineString([a, b]) for a, b, dashed in strokes if not dashed and math.dist(a, b) * mm <= 2300.0]
    ink = unary_union(shapely.buffer(lines, pen, quad_segs=1, cap_style="square"))
    out: list[Polygon] = []
    for g in getattr(ink, "geoms", [ink]):
        for ring in g.interiors:
            f = Polygon(ring).buffer(pen, join_style=2)
            if f.geom_type == "Polygon" and 60.0 <= f.exterior.length * mm and f.area * mm * mm <= 3.2e6:
                out.append(f)
    # an outline a tap or a pipe is drawn across is whole only without the pen's width
    have = STRtree(out) if out else None
    loops = [Polygon(c) for c in _chains([(a, b) for a, b, dashed in strokes if not dashed and math.dist(a, b) * mm <= 2300.0]) if len(c) >= 5 and math.dist(c[0], c[-1]) * mm <= 25.0]
    for f in [*polygonize(unary_union(lines)), *(q for q in loops if q.is_valid)]:
        if 60.0 <= f.exterior.length * mm and f.area * mm * mm <= 3.2e6 and not (
                have is not None and any(_apart_by(out[int(i)], Polygon(f.exterior)) < 0.12 * f.area for i in have.query(f.centroid.buffer(1e-3)))):
            out.append(f)
    return tuple(out)


def _merge(boxes: list[tuple[float, float, float, float]], reach: float) -> list[tuple[float, float, float, float]]:
    out: list[tuple[float, float, float, float]] = []
    for b in boxes:
        b = tuple(b)
        while True:
            hit = next((o for o in out if o[0] - reach <= b[2] and o[2] + reach >= b[0] and o[1] - reach <= b[3] and o[3] + reach >= b[1]), None)
            if hit is None:
                break
            out.remove(hit)
            b = (min(b[0], hit[0]), min(b[1], hit[1]), max(b[2], hit[2]), max(b[3], hit[3]))
        out.append(b)
    return out


def _turn(back: str) -> int:
    return {"north": 0, "west": 1, "south": 2, "east": 3}[back]


def _no_bench(room: str) -> bool:
    return bool(NOT_HERE_RE.search(room)) and not re.search(rf"{WET_RE.pattern}|{LAUNDRY_RE.pattern}|KITCHEN|LIVING|MEALS|DINING|ENTRY|STUDY", room, re.IGNORECASE)


class _Plan:
    def __init__(self, strokes, walls, rooms, mm: float, past: Sequence[float] = (40.0, 55.0, 70.0)):
        self.past = past                       # how far beyond a fitting the floor is looked for
        self.mm, self.rooms, self.strokes = mm, rooms, strokes
        self.joined: list[Any] = []
        self.named: dict[str, list[tuple[float, float]]] = {}      # where each word of the plan is printed
        self.tops: list[Any] = []              # outlines the size of a cooktop
        self.outlines: list[Any] = []          # every closed outline drawn, for an island whose long line is broken by its stools
        self.lines = {up: _long_lines(strokes, mm, up) for up in (False, True)}
        self.any_lines = {up: _long_lines(strokes, mm, up, True) for up in (False, True)}
        # a bar shorter than a bench is as often the edge of a sink or a vanity as a wall
        inside = [p.buffer(-60.0 / mm) for _n, p in rooms]

        def real(w):                            # a bar in the open floor of one room is a dimension line or an island
            line = LineString(w[:2])
            return all(p.intersection(line).length < 0.6 * line.length for p in inside)

        bars = [(math.dist(w[0], w[1]) * mm, LineString(w[:2]).buffer(max(20.0, float(w[2]) / 2.0 if len(w) > 2 else 60.0) / mm, cap_style=3))
                for w in walls if math.dist(w[0], w[1]) > 0 and real(w)]
        self.wall_bars = [b for _long, b in bars]
        self.walls = unary_union([b for long, b in bars if long >= 900.0] or [Polygon()])
        self.taken: list[Polygon] = []         # trays, tubs and pans: a bench stops at them
        floor = unary_union([p for _n, p in rooms])
        # an island the room was traced round is no wall
        islands = [Polygon(h) for g in getattr(floor, "geoms", [floor]) for h in g.interiors]
        islands = [h for h in islands if not any(h.contains(p.representative_point()) for _n, p in rooms)]          # nor is another room, which has its walls
        self.floor = unary_union([floor, *(h for h in islands if not h.buffer(-180.0 / mm).is_empty)])

    def room_at(self, x: float, y: float) -> str:
        """The room a fitting stands in or, where the room was traced round its bench, stands beside. Where a kitchen was read as one with a
        bathroom or a laundry, the name printed nearest says which of them it is."""
        name = self._room_at(x, y)
        parts = name.split(" / ")
        other = [p for p in parts if WET_RE.search(p) or LAUNDRY_RE.search(p)]
        if not other or not re.search(r"KIT|KTCH|PANTRY|DINING|LIVING|MEALS|FAMILY", name, re.IGNORECASE):
            return name
        best = None
        for p in parts:
            for w in re.findall(r"[A-Z']{3,}", p.upper()):
                for q in self.named.get(w, ()):
                    d = math.dist(q, (x, y))
                    best = (d, p) if best is None or d < best[0] else best
        laundry = next((p for p in other if LAUNDRY_RE.search(p)), None)
        if laundry and (best is None or best[1] != laundry):         # a flat's laundry is often marked with its first letter alone
            marks = [math.dist(q, (x, y)) * self.mm for w in ("L", "LDY", "LDRY", "LAUNDRY", "L'DRY", "WM") for q in self.named.get(w, ())]
            if marks and min(marks) <= 1100.0 and (best is None or min(marks) < best[0] * self.mm):
                return laundry
            if best is None and len(other) == 1:
                best = (0.0, "")
        if best and best[1] in other:
            return best[1]
        return " / ".join(p for p in parts if p not in other) if best else name

    def _room_at(self, x: float, y: float) -> str:
        here = Point(x, y)
        inside = [(p.area, n) for n, p in self.rooms if p.contains(here)]
        if inside:
            return min(inside)[1]
        d, n = min((p.distance(here), n) for n, p in self.rooms)
        return n if d * self.mm <= 700.0 else ""

    def wall_behind(self, x: float, y: float, way: tuple[int, int]) -> int:
        """How surely a wall stands within its own thickness beyond the point: 2 where a wall was read or the floor stops, 1 where only its two faces are drawn, 0 for none."""
        mm = self.mm
        if self.walls.intersects(LineString([(x, y), (x + way[0] * 60.0 / mm, y + way[1] * 60.0 / mm)])):
            return 2
        if any(self.floor.distance(Point(x + way[0] * n / mm, y + way[1] * n / mm)) * mm > 25.0 for n in self.past):
            return 2
        up = way[0] != 0
        at, along, sign = (x, y, way[0]) if up else (y, x, way[1])
        faces = sorted((r[0] - at) * sign * mm for r in self.lines[up] if r[1] <= along <= r[2] and (r[2] - r[1]) * mm >= 900.0 and -20.0 <= (r[0] - at) * sign * mm <= 320.0)
        return int(any(60.0 <= b - a <= 290.0 for a, b in zip(faces, faces[1:]) if a <= 20.0))

    def long_tops(self, upright: bool, deepest: float = ISLAND_DEPTH_MM[1]) -> list[tuple[float, float, float, float]]:
        """Rectangles the size of an island: two lines of one length, a bench's depth apart, closed at both ends."""
        near, out = 35.0 / self.mm, []
        rows = [r for r in self.lines[upright] if 1500.0 <= (r[2] - r[1]) * self.mm <= 4500.0]
        for n, p in enumerate(rows):
            for q in rows[n + 1:]:
                if not (550.0 <= (q[0] - p[0]) * self.mm <= deepest and abs(p[1] - q[1]) <= near and abs(p[2] - q[2]) <= near):
                    continue
                if all(any(abs(e[0] - end) <= near and e[1] <= p[0] + near and e[2] >= q[0] - near for e in self.lines[not upright]) for end in (p[1], p[2])):
                    out.append((p[0], p[1], q[0], p[2]) if upright else (p[1], p[0], p[2], q[0]))
        return out

    def stands_free(self, b) -> bool:
        """No wall along it, and nothing drawn across its edges as the chairs of a table are."""
        x0, y0, x1, y1 = b
        sides = (((x0 + x1) / 2, y0, (0, -1)), ((x0 + x1) / 2, y1, (0, 1)), (x0, (y0 + y1) / 2, (-1, 0)), (x1, (y0 + y1) / 2, (1, 0)))
        if any(self.wall_behind(x, y, way) == 2 for x, y, way in sides):
            return False
        edge = box(*b).exterior
        return sum(1 for p, q, _d in self.strokes if math.dist(p, q) * self.mm <= 700.0 and LineString([p, q]).crosses(edge)
                   and box(*b).contains(Point(p)) != box(*b).contains(Point(q)) and min(edge.distance(Point(p)), edge.distance(Point(q))) * self.mm > 40.0) <= 3

    def own_side(self, bounds, fitting, look=None):
        """The part of a bench on the fitting's side of any wall, tray, tub or pan its front line runs on past."""
        x0, y0, x1, y1 = bounds
        k = 1 if (y1 - y0) > (x1 - x0) else 0
        lo, hi, middle = bounds[k], bounds[k + 2], (fitting[k] + fitting[k + 2]) / 2.0
        across = bounds[3 - k] - bounds[1 - k]
        for g, share in [*((w, 0.9) for w in self.wall_bars), *((t, 0.25) for t in self.taken)]:
            g = g.bounds
            if min(g[3 - k], bounds[3 - k]) - max(g[1 - k], bounds[1 - k]) < share * across or g[k] >= hi or g[k + 2] <= lo:
                continue
            if g[k + 2] <= middle:
                lo = max(lo, g[k + 2])
            elif g[k] >= middle:
                hi = min(hi, g[k])
        if look is not None:                    # a vanity ends at the first line drawn right across it
            slack, clear = 0.05 * across, 25.0 / self.mm
            for r in self.lines[not k]:
                if lo < r[0] < hi and r[1] <= bounds[1 - k] + slack and r[2] >= bounds[3 - k] - slack:
                    if r[0] <= fitting[k] - clear:
                        lo = max(lo, r[0])
                    elif r[0] >= fitting[k + 2] + clear:
                        hi = min(hi, r[0])
        return (x0, lo, x1, hi) if k else (lo, y0, hi, y1)

    def bench_round(self, b: tuple[float, float, float, float], standing: bool = True) -> dict[str, Any] | None:
        """The bench, island or vanity a fitting stands on: the two lines before and behind it that shut it in, as long as the front one runs."""
        mm, found = self.mm, []
        for upright in (False, True):
            k = 1 if upright else 0            # k: along the bench; 1-k: across it
            lo, hi, near, far = b[k], b[k + 2], b[1 - k], b[3 - k]
            slack = 45.0 / mm
            over = [r for r in self.lines[upright] if r[1] <= lo + slack and r[2] >= hi - slack]
            # the wall's line behind a basin is broken where its tap crosses it
            part = [r for r in self.lines[upright] if min(r[2], hi) > max(r[1], lo) and r not in over]
            over += [(p[0], p[1], q[2]) for p in part for q in part if abs(p[0] - q[0]) * mm <= 15.0 and 0.0 <= (q[1] - p[2]) * mm <= TAP_MM
                     and p[1] <= lo + slack and q[2] >= hi - slack]
            before = sorted((r for r in over if r[0] <= near + slack and (near - r[0]) * mm <= 720.0), key=lambda r: -r[0])
            after = sorted((r for r in over if r[0] >= far - slack and (r[0] - far) * mm <= 720.0), key=lambda r: r[0])
            # the fitting's own edge is not its bench's: that one runs on past it
            own = lambda r: r[1] >= lo - slack and r[2] <= hi + slack and min(abs(r[0] - near), abs(r[0] - far)) * mm <= 12.0
            before, after = [r for r in before if not own(r)] or before, [r for r in after if not own(r)] or after
            tubs = [t.bounds for t in self.taken if WET_RE.search(self.room_at(t.centroid.x, t.centroid.y))]
            beside = lambda r: any(min(abs(r[0] - t[1 - k]), abs(r[0] - t[3 - k])) * mm <= 25.0 and min(r[2], t[k + 2]) - max(r[1], t[k]) >= 0.6 * (r[2] - r[1]) for t in tubs)
            before, after = ([r for r in rs if not beside(r)] for rs in (before, after))       # the edge of a bath is no bench's front
            for p in before[:6]:
                for q in after[:6]:
                    reach = max((near - p[0]) * mm, (q[0] - far) * mm)                      # the stools' side of an island hangs out further than a bench does
                    deep = (q[0] - p[0]) * mm
                    if deep < BENCH_DEPTH_MM[0] or deep > ISLAND_DEPTH_MM[1]:
                        continue
                    mid = (lo + hi) / 2.0
                    way = (1, 0) if upright else (0, 1)
                    ends = [(p, (-way[0], -way[1])), (q, way)]
                    spot = lambda r, w=(0, 0), n=0.0: ((r[0] + w[0] * n / mm, mid) if upright else (mid, r[0] + w[1] * n / mm))
                    behind = [self.wall_behind(*spot(r, w), w) for r, w in ends]
                    for i in (0, 1):
                        if not behind[i] or deep > BENCH_DEPTH_MM[1] or reach > 520.0:
                            continue
                        front, look = ends[1 - i]
                        x, y = spot(front, look, 200.0)
                        if self.walls.intersects(LineString([spot(front), spot(front, look, 60.0)])):
                            continue                               # wall to wall is the room, not a bench
                        room = self.room_at(x, y)
                        bounds = self.own_side((p[0], front[1], q[0], front[2]) if upright else (front[1], p[0], front[2], q[0]), b,
                                               (look[0] or look[1]) if WET_RE.search(room) else None)
                        long = (bounds[k + 2] - bounds[k]) * mm
                        if not FRONT_LINE_MM[0] <= long <= FRONT_LINE_MM[1]:
                            continue
                        side = ("west", "east")[i] if upright else ("north", "south")[i]
                        # the floor starts at a bench's front, in a room that has benches
                        cost = 2.0 * abs(deep - 560.0) - min(long, 4200.0) + 6.0 * min(400.0, self.floor.distance(Point(*spot(front, look, 20.0))) * mm)
                        cost += (200.0 if behind[i] == 1 else 0.0) + (3000.0 if not room or _no_bench(room) else 0.0)
                        found.append(((0 if behind[i] == 2 or WET_RE.search(room) else 2, cost), {"b": bounds, "back": side, "upright": upright, "long": long, "deep": deep, "room": room}))
                    if 2 in behind or not standing or deep < ISLAND_DEPTH_MM[0]:
                        continue
                    a, z = max(p[1], q[1]), min(p[2], q[2])
                    if abs(p[1] - q[1]) * mm > 160.0 or abs(p[2] - q[2]) * mm > 160.0:
                        # an island is one rectangle: its long lines end together, or a line closes each end where a bulkhead's runs on along one of them
                        shut = [e[0] for e in self.lines[not upright] if abs(e[1] - p[0]) <= slack and abs(e[2] - q[0]) <= slack and a - slack <= e[0] <= z + slack]
                        a, z = max((e for e in shut if e <= lo), default=None), min((e for e in shut if e >= hi), default=None)
                        if a is None or z is None or (z - a) * mm < 1500.0 or self.room_at((p[0] + q[0]) / 2.0 if upright else mid, mid if upright else (p[0] + q[0]) / 2.0) == "":
                            continue
                    long = (z - a) * mm
                    if 1100.0 <= long <= FRONT_LINE_MM[1]:
                        found.append(((1, -long + 2.0 * abs(deep - 900.0)),
                                      {"b": (p[0], a, q[0], z) if upright else (a, p[0], z, q[0]), "back": None, "upright": upright, "long": long, "deep": deep, "room": ""}))
        for q in self.outlines if standing else ():
            x0, y0, x1, y1 = q["b"]
            if not box(x0, y0, x1, y1).buffer(20.0 / mm).contains(box(*b)):
                continue
            upright = q["h"] > q["w"]
            sides = ((x0, (y0 + y1) / 2, (-1, 0)), (x1, (y0 + y1) / 2, (1, 0))) if upright else (((x0 + x1) / 2, y0, (0, -1)), ((x0 + x1) / 2, y1, (0, 1)))
            if any(self.wall_behind(x, y, way) == 2 for x, y, way in sides) or not KITCHEN_RE.search(self.room_at((x0 + x1) / 2, (y0 + y1) / 2)):
                continue
            found.append(((1, -q["long"] + 2.0 * abs(q["short"] - 900.0)), {"b": q["b"], "back": None, "upright": upright, "long": q["long"], "deep": q["short"], "room": ""}))
        return min(found, key=lambda f: f[0])[1] if found else None

    def this_side_of_the_wall(self, b):
        """A fitting read a little through the wall behind it, with a line of the next room, ends at that wall."""
        mm, b = self.mm, list(b)
        slack = 45.0 / mm
        for upright in (False, True):
            k = 1 if upright else 0
            lo, hi, mid = b[k], b[k + 2], (b[k] + b[k + 2]) / 2.0
            for end, sign in ((1 - k, -1), (3 - k, 1)):
                reach = 0.3 * (b[3 - k] - b[1 - k])
                for r in self.lines[upright]:
                    if (0.0 < (b[end] - r[0]) * sign <= reach and r[1] <= lo - slack and r[2] >= hi + slack and (r[2] - r[1]) * mm >= 900.0
                            and self.wall_behind(*((r[0], mid) if upright else (mid, r[0])), (sign, 0) if upright else (0, sign)) == 2):
                        b[end] = r[0]
        return tuple(b)

    def carried_round_corners(self, benches: list[dict[str, Any]]) -> None:
        """Kitchen benches run on into the corner they share, and round it into a leg that stands out in the room."""
        mm = self.mm
        near = 45.0 / mm
        kitchens = [o for o in benches if o["back"] and not (o["wet"] or o["laundry"])]
        for o in kitchens:                      # two along walls that meet
            for q in kitchens:
                if o["upright"] or not q["upright"] or o["room"] != q["room"]:
                    continue
                a, b = o["b"], q["b"]
                beside = b[0] - a[2] if q["back"] == "east" else a[0] - b[2]
                ahead = b[1] - a[3] if o["back"] == "north" else a[1] - b[3]
                if -near <= beside <= 450.0 / mm and -near <= ahead <= 450.0 / mm:
                    o["b"] = (a[0], a[1], b[2], a[3]) if q["back"] == "east" else (b[0], a[1], a[2], a[3])
                    q["b"] = (b[0], a[3], b[2], b[3]) if o["back"] == "north" else (b[0], b[1], b[2], a[1])
        for o in kitchens:                      # a leg with no wall behind it
            k = 1 if o["upright"] else 0
            out = 1 if o["back"] in ("west", "north") else -1
            front = o["b"][3 - k] if out > 0 else o["b"][1 - k]
            for way, end in ((-1, o["b"][k]), (1, o["b"][k + 2])):
                for p in self.lines[not o["upright"]]:
                    start, stop = (p[1], p[2]) if out > 0 else (p[2], p[1])
                    if abs(p[0] - end) > near or abs(start - front) > near or not 800.0 <= abs(stop - front) * mm <= 3500.0:
                        continue
                    for q in self.lines[not o["upright"]]:
                        if not 550.0 <= (q[0] - p[0]) * way * mm <= 1000.0 or abs((q[2] if out > 0 else q[1]) - stop) > near or (q[1] > front + near if out > 0 else q[2] < front - near):
                            continue
                        lo, hi = sorted((p[0], q[0]))
                        if not any(abs(e[0] - stop) <= near and e[1] <= lo + near and e[2] >= hi - near for e in self.lines[o["upright"]]):
                            continue
                        leg = (min(front, stop), lo, max(front, stop), hi) if o["upright"] else (lo, min(front, stop), hi, max(front, stop))
                        if any(box(*leg).buffer(-near).intersects(box(*other["b"])) for other in benches) or self.walls.intersects(box(*leg).buffer(-near)):
                            continue
                        b = list(o["b"])
                        b[k + 2 if way > 0 else k] = q[0]
                        o["b"] = tuple(b)
                        benches.append({"b": leg, "back": None, "upright": not o["upright"], "long": abs(stop - front) * mm, "deep": (hi - lo) * mm, "room": o["room"],
                                        "wet": False, "laundry": False, "on": []})
                        break
                    else:
                        continue
                    break
        for o in kitchens:
            k = 1 if o["upright"] else 0
            o["long"] = (o["b"][k + 2] - o["b"][k]) * mm


def _bowls_and_burners(shapes, words, mm: float, wet=None, kitchen=None, living=None):
    circles = [s for s in shapes if s["round"] > 0.84 and s["short"] > 0.8 * s["long"]]
    drains = [s for s in circles if 18.0 <= s["long"] <= 125.0]
    burners = [s for s in circles if 45.0 <= s["long"] <= 300.0]
    named = [Point((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0) for w in words or ()
             if len(re.sub(r"\W", "", str(w[4]))) >= 3 and not re.fullmatch(r"[\d,.]+", str(w[4]).strip())]        # a size is printed in a basin, a name is not
    tubs = [s for s in shapes if 175.0 <= s["short"] <= 540.0 and s["long"] <= 720.0 and s["fills"] >= 0.70]
    lettered = [Point((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0) for w in words or () if re.search(r"[A-Za-z]", str(w[4]))]
    bowls = []
    for s in tubs:
        if any(s["poly"].contains(w) for w in named):
            continue
        middle = s["poly"].centroid
        inner = any(o is not s and 0.3 * s["poly"].area < o["poly"].area < 0.93 * s["poly"].area and s["poly"].buffer(6.0 / mm).contains(o["poly"])
                    and o["poly"].centroid.distance(middle) * mm < 0.22 * s["long"] for o in tubs)
        drain = any(s["poly"].contains(d["poly"].centroid) and d["long"] < 0.5 * s["short"] for d in drains)
        if (inner and (s["corners"] >= 6 or (s["short"] >= 320.0 and wet is not None and wet.contains(middle)))) or (drain and (s["corners"] >= 5 or (s["short"] >= 250.0 and wet is not None and wet.contains(middle)))):
            bowls.append(s)
            continue
        # drawn as an outline alone: a round basin on its vanity, a round-cornered sink in the kitchen
        if wet is not None and s["round"] > 0.9 and 300.0 <= s["short"] <= 480.0 and wet.contains(middle) and any(
                o["fills"] >= 0.97 and 400.0 <= o["short"] <= 750.0 and 500.0 <= o["long"] <= 2400.0 and o["poly"].contains(s["poly"].buffer(-10.0 / mm)) for o in shapes):
            bowls.append(s)
        elif wet is not None and s["fills"] >= 0.97 and 270.0 <= s["short"] <= 450.0 and 330.0 <= s["long"] <= 620.0 and s["long"] >= 1.1 * s["short"] and wet.contains(middle) and any(
                o["fills"] >= 0.97 and 400.0 <= o["short"] <= 650.0 and 650.0 <= o["long"] <= 2400.0 and o["poly"].contains(s["poly"].buffer(-8.0 / mm))
                and abs(o["h"] - s["h"]) * 1.0 >= 40.0 and abs(o["w"] - s["w"]) >= 40.0 for o in shapes):
            bowls.append(s)                     # a square basin with clear top all round it
        elif kitchen is not None and s["fills"] >= 0.93 and s["corners"] >= 9 and 300.0 <= s["short"] <= 480.0 and 330.0 <= s["long"] <= 720.0 and kitchen.contains(middle) and not any(
                s["poly"].contains(w) for w in lettered):               # "WM" and "DW" are named, a tub is not
            bowls.append(s)
    if living is not None:
        have = [s["poly"] for s in bowls]
        square = [s for s in shapes if s["fills"] >= 0.9 and 270.0 <= s["short"] <= 480.0 and s["long"] <= 560.0 and living.contains(s["poly"].centroid)
                  and not any(h.contains(s["poly"].centroid) for h in have) and not any(s["poly"].contains(w) for w in lettered)]
        held = [s for s in square if 1 == len([d for d in _apart_points([d["poly"].centroid for d in drains if 35.0 <= d["long"]], 60.0 / mm) if s["poly"].contains(d)])
                and any(d["poly"].centroid.distance(s["poly"].centroid) * mm <= 70.0 for d in drains)]
        for n, s in enumerate(square):
            for o in square[n + 1:]:
                if max(abs(s["w"] - o["w"]), abs(s["h"] - o["h"])) > 25.0:
                    continue
                (ax, ay), (bx, by) = s["poly"].centroid.coords[0], o["poly"].centroid.coords[0]
                for off, along, side in ((abs(ax - bx), abs(ay - by), s["h"]), (abs(ay - by), abs(ax - bx), s["w"])):
                    if off * mm <= 20.0 and 5.0 <= along * mm - side <= 90.0 and sum(1 for q in square if min(
                            abs(q["poly"].centroid.x - ax), abs(q["poly"].centroid.y - ay)) * mm <= 20.0 and 20.0 < q["poly"].centroid.distance(Point(ax, ay)) * mm <= 1500.0) <= 2:
                        held += [s, o]
        bowls += held
    return bowls, burners


def _apart_points(points, near: float) -> list[Any]:
    out: list[Any] = []
    for p in points:
        if all(p.distance(q) > near for q in out):
            out.append(p)
    return out


def _rings(strokes, mm: float) -> list[Polygon]:
    """Outlines whose pieces are drawn one after another and come back to where they began, whatever is drawn across them."""
    out, run = [], []

    def close():
        if len(run) >= 5 and math.dist(run[0], run[-1]) * mm <= max(25.0, min(90.0, 0.06 * sum(math.dist(a, b) for a, b in zip(run, run[1:])) * mm)):
            q = Polygon(run).convex_hull
            if q.geom_type == "Polygon" and 18.0 <= max(q.bounds[2] - q.bounds[0], q.bounds[3] - q.bounds[1]) * mm <= 2000.0:
                out.append(q)

    for a, b, dashed in strokes:
        if run and (dashed or math.dist(run[-1], a) * mm > 3.0):
            close()
            run = []
        if dashed:
            continue
        run = run or [a]
        run.append(b)
        if len(run) >= 5 and math.dist(run[0], b) * mm <= 3.0:
            close()
            run = []
    close()
    return out


def _sinks_in(top: Polygon, burners, bowls, mm: float) -> bool:
    """Whether what stands in the outline is one to three bowls. An outline round two rings or more is a cooktop's glass or trivet, not a bowl."""
    rings: list[Any] = []
    for q in burners:
        c = q["poly"].centroid
        if q["long"] >= 45.0 and all(c.distance(r) * mm > 60.0 for r in rings):
            rings.append(c)
    apart: list[Any] = []
    for o in bowls:
        c = o["poly"].centroid
        if o["fills"] >= 0.9 and top.contains(c) and sum(o["poly"].contains(r) for r in rings) < 2 and all(c.distance(q) * mm > 150.0 for q in apart):
            apart.append(c)
    return 1 <= len(apart) <= 3


def _drainers(shapes, plan: _Plan, mm: float) -> list[tuple[float, float, float, float]]:
    """The sinks with a grooved drainer: the outline round five or more short lines side by side."""
    out = []
    for up in (False, True):
        k = 1 if up else 0
        rows = [r for r in plan.lines[up] if 220.0 <= (r[2] - r[1]) * mm <= 620.0]
        for n, r in enumerate(rows):
            run = [r]
            for q in rows[n + 1:]:
                step = (q[0] - run[-1][0]) * mm
                if step > 80.0:
                    break
                if step >= 25.0 and abs(q[1] - r[1]) * mm <= 60.0 and abs(q[2] - r[2]) * mm <= 60.0:
                    run.append(q)
            if len(run) < 5:
                continue
            at, along = (run[0][0] + run[-1][0]) / 2.0, (r[1] + r[2]) / 2.0
            c = Point(at, along) if k else Point(along, at)
            round_it = [s["b"] for s in shapes if 360.0 <= s["short"] <= 660.0 and 600.0 <= s["long"] <= 1300.0 and s["fills"] >= 0.75 and s["poly"].contains(c)]
            if round_it:
                out.append(min(round_it, key=lambda b: (b[2] - b[0]) * (b[3] - b[1])))
    return _merge(out, 0.0)


def _sheeted_sinks(strokes, shapes, plan: _Plan, mm: float) -> list[tuple[float, float, float, float]]:
    """A kitchen sink drawn whole: its sheet, with two or three bowls side by side set in from the edge, or one bowl beside its grooves."""
    rings = _apart_points([q["poly"].centroid for q in shapes if q["round"] > 0.84 and 90.0 <= q["long"] <= 300.0], 60.0 / mm)
    small = [q for q in shapes if q["fills"] >= 0.93 and 180.0 <= q["short"] <= 480.0 and 280.0 <= q["long"] <= 520.0]
    out = []
    for sheet in shapes:
        if not (sheet["fills"] >= 0.96 and 340.0 <= sheet["short"] <= 620.0 and 540.0 <= sheet["long"] <= 1250.0):
            continue
        c = sheet["poly"].centroid
        if not KITCHEN_RE.search(plan.room_at(c.x, c.y)) or sum(sheet["poly"].contains(r) for r in rings) >= 3:
            continue
        inner, bowls = box(*sheet["b"]).buffer(-8.0 / mm), []
        for q in sorted((q for q in small if inner.contains(q["poly"])), key=lambda q: -q["poly"].area):
            if not any(q["poly"].intersects(o["poly"]) for o in bowls):
                bowls.append(q)
        k = 1 if sheet["h"] > sheet["w"] else 0                      # the way the sheet runs
        level = lambda q, o: min(q["b"][3 - k], o["b"][3 - k]) - max(q["b"][1 - k], o["b"][1 - k]) >= 0.7 * min(q["b"][3 - k] - q["b"][1 - k], o["b"][3 - k] - o["b"][1 - k])
        whole = 2 <= len(bowls) <= 3 and all(level(bowls[0], o) for o in bowls[1:])
        if not whole and len(bowls) == 1:
            bare = inner.difference(box(*bowls[0]["b"]))
            for i in (0, 1):
                at = sorted((a[1 - i] + b[1 - i]) / 2.0 * mm for a, b, *_ in strokes if abs(a[1 - i] - b[1 - i]) * mm <= 5.0 and 180.0 <= abs(a[i] - b[i]) * mm <= 560.0
                            and bare.contains(Point(a)) and bare.contains(Point(b)))
                whole = whole or len([1 for p, q in zip(at, at[1:]) if 12.0 <= q - p <= 90.0]) >= 3
        if whole:
            out.append(tuple(sheet["b"]))
    return _merge(out, 0.0)


def _top_round(sink, plan: _Plan, room: str, mm: float) -> dict[str, Any] | None:
    """The bench or peninsula a whole sink is set in: its front and back lines run on past the sink both ways, out to the lines or walls that close its ends."""
    up = (sink[3] - sink[1]) > (sink[2] - sink[0])
    k = 1 if up else 0                                          # along the sink, and across it
    lo, hi, near, far = sink[k], sink[k + 2], sink[1 - k], sink[3 - k]
    slack, middle = 20.0 / mm, (lo + hi) / 2.0
    past = [r for r in plan.lines[up] if r[1] <= lo - 1.5 * slack and r[2] >= hi + 1.5 * slack and (r[2] - r[1]) >= (hi - lo) + 150.0 / mm]
    ways = ("west", "east") if up else ("north", "south")
    edge, back = [0.0, 0.0], None
    for n, (at, sign) in enumerate(((near, -1), (far, 1))):
        found = min((r[0] for r in past if -5.0 <= (r[0] - at) * sign * mm <= 480.0), key=lambda v: abs(v - at), default=None)
        if back is None and found is not None and abs(found - at) * mm <= 200.0:          # its own back line: a strip drawn behind it may be a breakfast bar
            back = ways[n] if plan.wall_behind(*((found, middle) if up else (middle, found)), (sign, 0) if up else (0, sign)) == 2 else None
            edge[n] = found
            continue
        for step in range(0, 200, 20) if back is None else ():
            v = at + sign * step / mm
            if found is not None and (v - found) * sign * mm > 20.0:
                break
            if plan.walls.intersects(LineString([(v, lo), (v, hi)] if up else [(lo, v), (hi, v)])):
                found, back = v, ways[n]
                break
        if found is None:
            return None
        edge[n] = found
    deep = (edge[1] - edge[0]) * mm
    if not 450.0 <= deep <= ISLAND_DEPTH_MM[1]:
        return None
    line = [r for r in past if min(abs(r[0] - v) for v in edge) * mm <= 5.0]
    if not line:
        return None
    ends = [max(r[1] for r in line), min(r[2] for r in line)]
    for r in plan.lines[not up]:
        if (min(r[2], edge[1]) - max(r[1], edge[0])) * mm >= 0.94 * deep:           # a machine or the sink itself stops short of the edges
            if ends[0] < r[0] <= lo + slack:
                ends[0] = r[0]
            elif hi - slack <= r[0] < ends[1]:
                ends[1] = r[0]
    long = (ends[1] - ends[0]) * mm
    if not (hi - lo) * mm <= long <= 6500.0:
        return None
    b = (edge[0], ends[0], edge[1], ends[1]) if up else (ends[0], edge[0], ends[1], edge[1])
    return {"b": b, "back": back, "upright": up, "long": long, "deep": deep, "room": room}


def _gridded_tops(burners, bowls, plan: _Plan, mm: float) -> list[tuple[float, float, float, float]]:
    """A cooktop whose corner burners are lost under its trivets: a top's rectangle round a middle burner, ruled across both ways."""
    out = []
    for s in burners:
        if not 90.0 <= s["long"] <= 200.0:
            continue
        c = s["poly"].centroid
        for deep_up in (True, False):
            wide, deep = plan.lines[deep_up], plan.lines[not deep_up]
            cx, cy = (c.x, c.y) if deep_up else (c.y, c.x)
            across = [r for r in wide if r[1] * mm <= cy * mm - 350.0 and r[2] * mm >= cy * mm + 350.0 and (r[2] - r[1]) * mm <= 1250.0]
            ends = [r for r in deep if r[1] <= cx <= r[2] and (r[2] - r[1]) * mm <= 700.0]
            for a in across:
                for b in across:
                    if not 420.0 <= (b[0] - a[0]) * mm <= 640.0 or not a[0] < cx < b[0] or abs(a[1] - b[1]) * mm > 60.0 or abs(a[2] - b[2]) * mm > 60.0:
                        continue
                    level = [r for r in ends if a[1] <= r[0] <= a[2] and (min(r[2], b[0]) - max(r[1], a[0])) * mm >= 250.0]
                    inside = [r for r in wide if a[0] < r[0] < b[0] and (r[2] - r[1]) * mm >= 200.0 and r[1] >= a[1] - 30 / mm and r[2] <= a[2] + 30 / mm]
                    top = (a[0], a[1], b[0], a[2]) if deep_up else (a[1], a[0], a[2], b[0])
                    if len(level) >= 5 and len(inside) >= 4 and not _sinks_in(box(*top), [], bowls, mm):
                        out.append(top)
    return _merge(out, 0.0)


def _four_square(points, mm: float) -> bool:
    """Whether four of these stand at the corners of a level rectangle the size of a hob's burners."""
    near = lambda p, q: abs(p.x - q.x) * mm <= 35.0 and abs(p.y - q.y) * mm <= 35.0
    return any(150.0 <= (c.x - a.x) * mm <= 560.0 and 150.0 <= (c.y - a.y) * mm <= 460.0 and any(near(q, Point(a.x, c.y)) for q in points) and any(near(q, Point(c.x, a.y)) for q in points)
               for a in points for c in points)


def _crosses(strokes, top, mm: float) -> list[Any]:
    """The middles of the crosses drawn in an outline: a level and an upright line of a trivet's length, each halved by the other."""
    runs: dict[bool, list[tuple[float, float]]] = {True: [], False: []}
    for up in (True, False):
        k = 1 if up else 0
        lines = sorted(((a[1 - k] + b[1 - k]) / 2.0, min(a[k], b[k]), max(a[k], b[k])) for a, b, *_ in strokes
                       if abs(a[1 - k] - b[1 - k]) * mm <= 4.0 and 30.0 <= abs(a[k] - b[k]) * mm <= 340.0 and top.contains(Point(a)) and top.contains(Point(b)))
        spans = [r for r in lines if (r[2] - r[1]) * mm >= 90.0]
        spans += [(p[0], p[1], q[2]) for p in lines for q in lines if abs(p[0] - q[0]) * mm <= 3.0 and p is not q and -3.0 <= (q[1] - p[2]) * mm <= 25.0]          # its two arms, drawn apart
        runs[up] = [(r[0], (r[1] + r[2]) / 2.0) for r in spans if 90.0 <= (r[2] - r[1]) * mm <= 340.0]
    middles = [Point((x + mx) / 2.0, (y + my) / 2.0) for x, my in runs[True] for y, mx in runs[False] if abs(x - mx) * mm <= 22.0 and abs(y - my) * mm <= 22.0]
    return _apart_points(middles, 110.0 / mm)


def _tops_by_their_marks(shapes, plan: _Plan, mm: float, strokes: Sequence[Any] = ()) -> list[tuple[float, float, float, float]]:
    """A hob's outline that holds four like marks at the corners of a rectangle, or a row of four knobs or more, or four knobs beside one ring: burners are not always drawn round.
    Three crosses or more in it are burners too, and so are two rings one behind the other in a narrow one."""
    small = [s for s in shapes if s["long"] <= 300.0]
    out = []
    rings = [s for s in small if s["round"] > 0.9 and 120.0 <= s["short"] <= 260.0]
    for s in shapes if rings else ():
        if s["fills"] >= 0.97 and 250.0 <= s["short"] <= 400.0 and 430.0 <= s["long"] <= 620.0:
            held = _apart_points([q["poly"].centroid for q in sorted(rings, key=lambda q: -q["long"]) if s["poly"].contains(q["poly"])], 60.0 / mm)
            c, i = s["poly"].centroid, 0 if s["h"] > s["w"] else 1
            if len(held) == 2 and all(abs(h.coords[0][i] - c.coords[0][i]) * mm <= 35.0 for h in held) and (held[0].coords[0][1 - i] - c.coords[0][1 - i]) * (held[1].coords[0][1 - i] - c.coords[0][1 - i]) < 0:
                out.append(tuple(s["b"]))
    for top in plan.tops:
        inside = [s for s in small if top.contains(s["poly"])]
        marks: list[Any] = []
        for s in sorted(inside, key=lambda s: -s["long"]):
            if 95.0 <= s["short"] and all(s["poly"].centroid.distance(o["poly"].centroid) * mm > 120.0 for o in marks):
                marks.append(s)
        like = bool(marks) and max(s["long"] for s in marks) <= 2.6 * min(s["long"] for s in marks)
        knobs = _apart_points([s["poly"].centroid for s in inside if 10.0 <= s["long"] <= 50.0 and s["round"] > 0.75], 25.0 / mm)
        row = False
        for k in knobs:
            for i in (0, 1):
                line = sorted(q.coords[0][i] for q in knobs if abs(q.coords[0][1 - i] - k.coords[0][1 - i]) * mm <= 12.0)
                steps = [(b - a) * mm for a, b in zip(line, line[1:])]
                row = row or (len(line) >= 4 and min(steps) >= 35.0 and max(steps) <= 150.0 and max(steps) <= 1.6 * min(steps))
        if (4 <= len(marks) <= 5 and like and _four_square([s["poly"].centroid for s in marks], mm)) or row or (
                len(knobs) >= 4 and len(marks) <= 3 and any(s["round"] > 0.84 and 150.0 <= s["short"] <= 300.0 for s in inside)):
            out.append(tuple(top.bounds))
        elif not any(220.0 <= s["short"] and s["fills"] >= 0.75 and s["poly"].area < 0.7 * top.area and top.contains(s["poly"]) for s in shapes) and len(_crosses(strokes, top, mm)) >= 3:          # no bowl in it
            out.append(tuple(top.bounds))
    return _merge(out, 0.0)


def _cooktops(burners, bowls, plan: _Plan, mm: float) -> list[tuple[float, float, float, float]]:
    """Four burners or more standing together, out to the edges of the top drawn round them."""
    single: list[dict[str, Any]] = []
    for s in sorted(burners, key=lambda s: -s["long"]):          # rings drawn inside one another are one burner
        if all(s["poly"].centroid.distance(o["poly"].centroid) * mm > 0.6 * o["long"] for o in single):
            single.append(s)
    groups: list[list[Any]] = []
    for s in single:
        c = s["poly"].centroid
        # one top drawn round them all may hold a wider pair either side of a griddle
        near = [g for g in groups if any(c.distance(o) * mm <= 430.0 or (c.distance(o) * mm <= 700.0 and any(t.contains(c) and t.contains(o) for t in plan.tops)) for o in g)]
        groups = [g for g in groups if g not in near] + [[c, *(o for g in near for o in g)]]
    out = []
    for g in groups:
        x0, x1, y0, y1 = min(c.x for c in g), max(c.x for c in g), min(c.y for c in g), max(c.y for c in g)
        w, h = (x1 - x0) * mm, (y1 - y0) * mm
        if len(g) < 4 or not (180.0 <= min(w, h) <= 460.0 and 220.0 <= max(w, h) <= 800.0):
            continue
        # burners stand at every side of the top; a drainer's holes or a row of knobs do not
        mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        if min(sum(c.x < mx - 60 / mm for c in g), sum(c.x > mx + 60 / mm for c in g), sum(c.y < my - 40 / mm for c in g), sum(c.y > my + 40 / mm for c in g)) < 1:
            continue
        if not (len(g) <= 6 and _four_square(g, mm)) and _sinks_in(box(x0, y0, x1, y1).buffer(60.0 / mm), single, bowls, mm):
            continue                                               # a pair of sinks with its taps and wastes
        reach = 330.0 / mm

        def edge(rows, at, way, lo, hi):
            ends = [r[0] for r in rows if r[1] <= lo and r[2] >= hi and 60.0 / mm <= (r[0] - at) * way <= reach]
            return (max(ends) if way > 0 else min(ends)) if ends else at + way * 110.0 / mm

        ups, flats = ([r for r in plan.lines[u] if (r[2] - r[1]) * mm <= 1250.0] for u in (True, False))
        b = (edge(ups, x0, -1, my, my), edge(flats, y0, -1, mx, mx), edge(ups, x1, 1, my, my), edge(flats, y1, 1, mx, mx))
        out.append(b)
    return _merge(out, 0.0)


def _drawn_share(rows, at: float, lo: float, hi: float, tol: float) -> float:
    """How much of one side of a tray has a line on it."""
    along = [LineString([(max(lo, r[1]), 0.0), (min(hi, r[2]), 0.0)]) for r in rows if abs(r[0] - at) <= tol and min(hi, r[2]) - max(lo, r[1]) > 0.0]
    return unary_union(along).length / (hi - lo) if along else 0.0


def _sized_trays(words, shapes, plan: "_Plan", mm: float) -> list[tuple[float, float, float, float]]:
    """Trays drawn plain: a rectangle in a wet room with a drain midway along it and its own two sizes printed in it."""
    marks = [s for s in shapes if 40.0 <= s["short"] and s["long"] <= 220.0 and s["short"] >= 0.75 * s["long"]]
    said: list[tuple[float, float, float]] = []
    pairs: list[tuple[tuple[float, float, float], tuple[float, float, float]]] = []        # "900x1900" is one tray's size; "1200 HIGH" beside it is no side of it
    for w in words or ():
        x, y, text = (float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0, str(w[4]).replace(",", "").strip(" .()")
        metres = re.fullmatch(r"([0-2]\.\d{1,2})\s*[xX×]\s*([0-2]\.\d{1,2})m?", text)
        if metres:
            text = "x".join(str(round(float(v) * 1000.0)) for v in metres.groups())
        if re.fullmatch(r"\d{3,4}(?:\s*[xX×]\s*\d{3,4})?", text) and WET_RE.search(plan.room_at(x, y)):
            sizes = [(x, y, float(n)) for n in re.findall(r"\d{3,4}", text) if 700 <= int(n) <= 2400]
            if len(sizes) == 2:
                pairs.append((sizes[0], sizes[1]))
            else:
                said += sizes
    ups, flats, tol, out = plan.any_lines[True], plan.any_lines[False], 45.0 / mm, []
    pairs += [(one, other) for i, one in enumerate(said) for other in said[i + 1:]]
    for (xa, ya, a), (xb, yb, b) in pairs:
        if math.dist((xa, ya), (xb, yb)) * mm <= 1800.0 and min(a, b) <= 1300.0:
            for wide, high in {(a, b), (b, a)}:
                for left in ups:
                    x0 = left[0]
                    if not (x0 < min(xa, xb) and max(xa, xb) < x0 + (wide + 40.0) / mm):
                        continue
                    x1 = next((u[0] for u in sorted(ups, key=lambda u: abs(u[0] - x0 - wide / mm)) if abs(u[0] - x0 - wide / mm) * mm <= 40.0), None)
                    for top in flats if x1 is not None else ():
                        y0 = top[0]
                        if not (y0 < min(ya, yb) and max(ya, yb) < y0 + (high + 40.0) / mm):
                            continue
                        y1 = next((f[0] for f in sorted(flats, key=lambda f: abs(f[0] - y0 - high / mm)) if abs(f[0] - y0 - high / mm) * mm <= 40.0), None)
                        if y1 is None:
                            continue
                        drawn = sorted((_drawn_share(ups, x0, y0, y1, tol), _drawn_share(ups, x1, y0, y1, tol), _drawn_share(flats, y0, x0, x1, tol), _drawn_share(flats, y1, x0, x1, tol)))
                        halves = box((x0 + x1) / 2 - 0.15 * (x1 - x0), y0, (x0 + x1) / 2 + 0.15 * (x1 - x0), y1).union(
                            box(x0, (y0 + y1) / 2 - 0.15 * (y1 - y0), x1, (y0 + y1) / 2 + 0.15 * (y1 - y0)))         # a drain stands midway along one side at least
                        if drawn[1] >= 0.9 and drawn[0] >= 0.3 and any(halves.contains(m["poly"].centroid) for m in marks):
                            out.append((-sum(drawn), (x0, y0, x1, y1)))
    kept: list[tuple[float, float, float, float]] = []
    for _n, b in sorted(out):
        if not any(box(*b).buffer(-tol).intersects(box(*o).buffer(-tol)) for o in kept):
            kept.append(b)
    return kept


def _drained_trays(shapes, plan: "_Plan", taken: Sequence[Polygon], mm: float) -> list[tuple[float, float, float, float]]:
    """A square-cornered patch of a wet room the size of a tray with a round waste in it: on a picture its falls are too pale to follow."""
    wastes = [s["poly"].centroid for s in shapes if 40.0 <= s["short"] and s["long"] <= 130.0 and s["short"] >= 0.7 * s["long"] and s["round"] > 0.75]
    fits = [s for s in shapes if 720.0 <= s["short"] <= 1300.0 and s["long"] <= 2300.0 and s["fills"] >= 0.9
            and WET_RE.search(plan.room_at(s["poly"].centroid.x, s["poly"].centroid.y)) and any(s["poly"].buffer(-120.0 / mm).contains(w) for w in wastes)
            and not any(s["poly"].intersects(t.buffer(-60.0 / mm)) for t in taken)
            and not any(p.intersects(s["poly"]) and p.area < 1.25 * s["poly"].intersection(p).area for _n, p in plan.rooms)]         # that is the whole room
    return _apart_by_size(fits)


def _symbols(drawings, plan: "_Plan", taken: Sequence[Polygon], mm: float) -> list[tuple[str, tuple[float, float, float, float]]]:
    """Basins, tubs, sinks and cooktops known by their whole outline on a picture."""
    out: list[tuple[str, tuple[float, float, float, float]]] = []
    for d in drawings:
        if not d.get("symbol"):
            continue
        q = _shape(Polygon([(it[1].x, it[1].y) for it in d["items"]]), mm)
        c = q["poly"].centroid
        room = plan.room_at(c.x, c.y)
        if q["fills"] < 0.72 or any(t.intersection(q["poly"]).area > 0.3 * q["poly"].area for t in taken):
            continue
        if WET_RE.search(room) or LAUNDRY_RE.search(room):
            if q["fills"] < 0.955 and 300.0 <= q["short"] <= 450.0 and 480.0 <= q["long"] <= 760.0 and q["long"] >= 1.3 * q["short"]:
                continue                                           # round before: a pan
            if 250.0 <= q["short"] <= 560.0 and q["long"] <= 720.0 and q["short"] >= 0.55 * q["long"]:
                out.append(("bowl", q["b"]))
        elif KITCHEN_RE.search(room) and 360.0 <= q["short"] <= 600.0 and 400.0 <= q["long"] <= 1250.0:
            out.append((d["symbol"], q["b"]))
    return out


def _named_trays(words, plan: "_Plan", mm: float) -> list[tuple[float, float, float, float]]:
    """The smallest rectangle a tray's size drawn round the word SHOWER in a wet room."""
    ups, flats, tol, out = plan.any_lines[True], plan.any_lines[False], 45.0 / mm, []
    for w in words or ():
        x, y = (float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0
        if not re.fullmatch(r"SHOWER|SHWR|SHR|SHW", str(w[4]).strip(" .,:()").upper()) or not WET_RE.search(plan.room_at(x, y)):
            continue
        best = None
        for x0 in {u[0] for u in ups if 0.0 < (x - u[0]) * mm <= 1500.0}:
            for x1 in {u[0] for u in ups if 750.0 <= (u[0] - x0) * mm <= 2000.0 and u[0] > x}:
                for y0 in {f[0] for f in flats if 0.0 < (y - f[0]) * mm <= 1500.0}:
                    for y1 in {f[0] for f in flats if 750.0 <= (f[0] - y0) * mm <= 2000.0 and f[0] > y}:
                        size = (x1 - x0) * (y1 - y0)
                        if min(x1 - x0, y1 - y0) * mm > 1300.0 or (best and size >= best[0]):
                            continue
                        drawn = sorted((_drawn_share(ups, x0, y0, y1, tol), _drawn_share(ups, x1, y0, y1, tol), _drawn_share(flats, y0, x0, x1, tol), _drawn_share(flats, y1, x0, x1, tol)))
                        if drawn[1] >= 0.9 and drawn[0] >= 0.25:              # its door stands open in the last side
                            best = (size, (x0, y0, x1, y1))
        if best:
            out.append(best[1])
    return out


def _ringed_trays(shapes, plan: "_Plan", mm: float) -> list[tuple[float, float, float, float]]:
    """A tray drawn as one outline inside another with an even rim, and its waste inside."""
    wet = [s for s in shapes if s["fills"] >= 0.93 and 700.0 <= s["short"] <= 1250.0 and s["long"] <= 1800.0 and WET_RE.search(plan.room_at(*s["poly"].centroid.coords[0]))]
    wastes = [s["poly"].centroid for s in shapes if 25.0 <= s["short"] and s["long"] <= 160.0 and s["round"] > 0.75]
    fits = []
    for o in wet:
        for i in wet:
            rim = [(a - b) * mm * way for a, b, way in zip(i["b"], o["b"], (1, 1, -1, -1))]
            if 15.0 <= min(rim) and max(rim) <= 130.0 and max(rim) - min(rim) <= 60.0 and any(i["poly"].contains(w) for w in wastes):
                fits.append(o)
                break
    return _apart_by_size(fits)


SHOWERED_RE = re.compile(r"\b(?:BATH|BATHROOM|ENS|ENSUITE|SHR|SHW|SHOWER|WET ROOM)\b", re.IGNORECASE)


def _screened_showers(strokes, plan: "_Plan", taken: Sequence[Polygon], mm: float, trays: Sequence[Any] = ()) -> list[tuple[float, float, float, float]]:
    """A shower with no tray: the end of a wet room behind a pane of glass that stands out from the wall, with a mixer or a rose in it."""
    small = [((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0) for a, b, d in strokes if d != 2 and math.dist(a, b) * mm <= 160.0]
    out = []
    for name, room in plan.rooms:
        x0, y0, x1, y1 = room.bounds
        if not SHOWERED_RE.search(name) or any(room.contains(box(*b).centroid) for b in trays) or room.area * (mm / 1000.0) ** 2 > 14.0:
            continue
        for up in (True, False):
            lo, hi = (x0, x1) if up else (y0, y1)
            if (hi - lo) * mm < 1700.0:
                continue
            for at, a, b in (r[:3] for r in plan.lines[up]):
                end = min((lo, hi), key=lambda e: abs(e - at))
                if not lo < at < hi or not 740.0 <= abs(end - at) * mm <= 1300.0:
                    continue
                part = room.intersection(box(min(at, end), y0, max(at, end), y1) if up else box(x0, min(at, end), x1, max(at, end)))
                if part.is_empty or part.area < 0.93 * box(*part.bounds).area:          # the end of the room is a plain rectangle
                    continue
                near, far = part.bounds[1::2] if up else part.bounds[::2]
                long = (min(b, far) - max(a, near)) * mm
                if not 800.0 <= (far - near) * mm <= 2400.0 or long < 450.0 or a < near - 150.0 / mm or b > far + 150.0 / mm:
                    continue
                if min(abs(a - near), abs(b - far)) * mm > 130.0:                 # glass stands out from a wall
                    continue
                strip = (min(at, end), near, max(at, end), far) if up else (near, min(at, end), far, max(at, end))
                body = box(*strip).buffer(-40.0 / mm)
                pane = LineString([(at, max(a, near)), (at, min(b, far))] if up else [(max(a, near), at), (min(b, far), at)]).buffer(60.0 / mm, cap_style=2)
                back = -200.0 / mm if end > at else 200.0 / mm          # the side of the glass the room is on: a tray is often left out of the room's own floor
                before = Point(pane.centroid.x + (back if up else 0), pane.centroid.y + (0 if up else back)).buffer(100.0 / mm)
                if plan.walls.intersection(pane).area > 0.35 * pane.area or (room.buffer(-80.0 / mm).intersection(pane).area < 0.55 * pane.area and not before.intersection(room).area > 0.7 * before.area):
                    continue
                if any(t.intersection(body).area > 0.02 * body.area or t.intersects(pane) for t in taken):          # a bath's edge or a cistern's back is no glass
                    continue
                inside = [q for q in small if strip[0] < q[0] < strip[2] and strip[1] < q[1] < strip[3]]
                mixer = max((sum(math.dist(q, o) * mm <= 170.0 for o in inside) for q in inside), default=0)
                if mixer >= 10:
                    out.append((-mixer, strip))
    kept: list[tuple[float, float, float, float]] = []
    for _n, b in sorted(out):
        if not any(box(*b).buffer(-45.0 / mm).intersects(box(*o).buffer(-45.0 / mm)) for o in kept):
            kept.append(b)
    return kept


def _cut_corner_trays(shapes, plan: "_Plan", mm: float) -> list[tuple[float, float, float, float]]:
    """A tray with one corner cut off for its door: five sides, standing in the corner of a wet room."""
    fits = []
    for s in shapes:
        if not (780.0 <= s["short"] and s["long"] <= 1300.0 and 0.8 <= s["fills"] <= 0.95) or not WET_RE.search(plan.room_at(*s["poly"].centroid.coords[0])):
            continue
        x0, y0, x1, y1 = s["b"]
        ring = s["poly"].simplify(25.0 / mm)
        cut = [c for c in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)) if ring.distance(Point(c)) * mm > 120.0]
        if len(ring.exterior.coords) - 1 != 5 or len(cut) != 1:
            continue
        cx, cy = cut[0]
        backs = ((x0 if cx == x1 else x1, (y0 + y1) / 2.0, (-1 if cx == x1 else 1, 0)), ((x0 + x1) / 2.0, y0 if cy == y1 else y1, (0, -1 if cy == y1 else 1)))
        if all(any(plan.wall_behind(x + w[0] * n / mm, y + w[1] * n / mm, w) for n in (0, 50, 100)) for x, y, w in backs):
            fits.append(s)
    return _apart_by_size(fits)


# what a plan marks with its letters: (kind, 3D item, what the outline round the letters measures, width, depth and height where none is drawn)
MARKED = {
    "fridge": ("cabinets-freestanding-fridge-700-mm-stainless-steel", (500.0, 900.0, 550.0, 1250.0), (700.0, 680.0, 1.75)),
    "pantry_cabinet": ("cabinets-tall-pantry-cabinet-polar-white", (350.0, 750.0, 400.0, 1300.0), None),
    "oven_tower": ("cabinets-tall-pantry-cabinet-polar-white", (480.0, 750.0, 500.0, 1000.0), None),
    "washing_machine": ("cabinets-washing-machine-600-mm-white", (480.0, 760.0, 500.0, 800.0), (600.0, 600.0, 0.85)),
    "dryer": ("cabinets-clothes-dryer-600-mm-white", (480.0, 760.0, 500.0, 800.0), (600.0, 600.0, 0.85)),
    "dishwasher": ("cabinets-dishwasher-600-mm-stainless-steel", (430.0, 700.0, 500.0, 800.0), (600.0, 590.0, 0.86)),
}
MARKS = {"REF": "fridge", "FS": "fridge", "FRIDGE": "fridge", "FR": "fridge", "F/F": "fridge", "REFRIGERATOR": "fridge", "F": "fridge", "REFRIG": "fridge",
         "PANTRY": "pantry_cabinet", "PTY": "pantry_cabinet", "P'TRY": "pantry_cabinet", "PA": "pantry_cabinet", "P": "pantry_cabinet", "W/O": "oven_tower", "WO": "oven_tower",
         "WM": "washing_machine", "W/M": "washing_machine", "W.M": "washing_machine", "DRY": "dryer", "DRYER": "dryer", "DR": "dryer",
         "DW": "dishwasher", "D/W": "dishwasher", "D.W": "dishwasher", "DISHWASHER": "dishwasher"}
TALL = ("fridge", "pantry_cabinet", "oven_tower")


def _marked(words, shapes, plan: "_Plan", mm: float) -> list[dict[str, Any]]:
    """Fridges, pantries, washing machines and dishwashers a kitchen or a laundry marks with their letters, each in the outline drawn round them."""
    out: list[dict[str, Any]] = []
    ups, flats, tol = plan.any_lines[True], plan.any_lines[False], 45.0 / mm
    for w in words or ():
        kind = MARKS.get(str(w[4]).strip(" .,:()").upper())
        if not kind:
            continue
        x, y = (float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0
        room = plan.room_at(x, y)
        kitchen = bool(re.search(r"KIT|KTCH|PANTRY|SCULLERY|BUTLER|W\.?I\.?P", room, re.IGNORECASE))
        laundry = bool(LAUNDRY_RE.search(room))
        letters = re.sub(r"\W", "", str(w[4]))
        kitchen = kitchen or (len(letters) >= 2 and bool(re.search(r"LIVING|DINING|MEALS|FAMILY", room, re.IGNORECASE)))           # the kitchen is often read with the room it opens to
        if not (laundry if kind in ("washing_machine", "dryer") else kitchen):
            continue
        a, b, c, e = MARKED[kind][1]
        fits = [s["b"] for s in shapes if a <= s["short"] <= b and c <= s["long"] <= e and s["fills"] >= 0.95 and s["poly"].contains(Point(x, y))]
        if not fits:                            # drawn in dashes, or sharing its sides with the bench
            for x0 in {u[0] for u in ups if 0.0 < (x - u[0]) * mm <= e}:
                for x1 in {u[0] for u in ups if u[0] > x and a <= (u[0] - x0) * mm <= e}:
                    for y0 in {f[0] for f in flats if 0.0 < (y - f[0]) * mm <= e}:
                        for y1 in {f[0] for f in flats if f[0] > y and a <= (f[0] - y0) * mm <= e}:
                            if min(x1 - x0, y1 - y0) * mm <= b and max(x1 - x0, y1 - y0) * mm >= c and min(
                                    _drawn_share(ups, x0, y0, y1, tol), _drawn_share(ups, x1, y0, y1, tol), _drawn_share(flats, y0, x0, x1, tol), _drawn_share(flats, y1, x0, x1, tol)) >= 0.8:
                                fits.append((x0, y0, x1, y1))
        if len(str(w[4]).strip(" .,:()")) == 1 and not fits:
            continue
        if not fits or any(box(*fits[0]).intersects(box(*o["b"]).buffer(-40.0 / mm)) for o in out):
            continue
        fit = min(fits, key=lambda q: (q[2] - q[0]) * (q[3] - q[1]))
        if not any(box(*fit).buffer(-40.0 / mm).intersects(box(*o["b"])) for o in out):
            out.append({"kind": kind, "b": fit, "room": room})
    return out


OVERHEAD_RE = re.compile(r"(?:O\.?/?H\.?(?:C'?S?\.?)?|O/?HEADS?|OVERHEADS?)", re.IGNORECASE)
TAP_MM = 130.0
OVERHEAD_OFF_THE_WALL_MM = (280.0, 375.0)


def _overheads(benches, strokes, words, plan: "_Plan", mm: float) -> list[dict[str, Any]]:
    """Cupboards on the wall over a bench: a broken line along it, a cupboard's depth off the wall. A whole line counts where the plan names them there."""
    named = [Point((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0) for w in words or () if OVERHEAD_RE.fullmatch(str(w[4]).strip(" .,:()"))]
    out = []
    for o in benches:
        if not o["back"] or o["wet"]:
            continue
        up, b = o["upright"], o["b"]
        k = 1 if up else 0                                          # k: along the bench
        wall, into = {"north": (b[1], 1), "south": (b[3], -1), "west": (b[0], 1), "east": (b[2], -1)}[o["back"]]
        said = any(box(*b).distance(q) * mm <= 700.0 for q in named)
        rows: dict[int, list[tuple[float, float]]] = {}
        for p, q, dashed in [*((p, q, d == 1) for p, q, d in strokes if d != 2), *((t[0], t[1], True) for t in plan.joined)]:
            off = (p[1 - k] - wall) * into * mm
            if not (dashed or said) or abs(p[1 - k] - q[1 - k]) * mm > 6.0 or not OVERHEAD_OFF_THE_WALL_MM[0] <= off <= OVERHEAD_OFF_THE_WALL_MM[1]:
                continue
            lo, hi = max(min(p[k], q[k]), b[k]), min(max(p[k], q[k]), b[k + 2])
            if hi > lo:
                rows.setdefault(round(off / 12.0), []).append((lo, hi))
        best: tuple[float, float, list[tuple[float, float]]] | None = None
        for r in rows:
            runs: list[list[float]] = []
            for lo, hi in sorted(rows[r] + rows.get(r + 1, [])):
                if runs and (lo - runs[-1][1]) * mm <= (330.0 if said else 160.0):        # long dashes
                    runs[-1][1] = max(runs[-1][1], hi)
                else:
                    runs.append([lo, hi])
            long = [(lo, hi) for lo, hi in runs if (hi - lo) * mm >= 550.0
                    and not any(what != "top" and lo >= c[k] - 60.0 / mm and hi <= c[k + 2] + 60.0 / mm for what, c in o["on"])]        # a sink's own edge
            total = sum(hi - lo for lo, hi in long)
            if long and (best is None or total > best[0]):
                best = (total, r * 12.0, long)
        for lo, hi in best[2] if best else ():
            front = wall + into * best[1] / mm
            a, z = sorted((wall, front))
            out.append({"b": (a, lo, z, hi) if up else (lo, a, hi, z), "long": (hi - lo) * mm, "deep": best[1], "back": o["back"], "room": o["room"], "turn": o["turn"]})
    return out


KITCHEN_WORD_RE = re.compile(r"KITCHEN(?:ETTE)?|KIT", re.IGNORECASE)
PLAIN_BENCH_DEEP_MM = (520.0, 780.0)


def _plain_benches(words, plan: "_Plan", benches, mm: float) -> list[dict[str, Any]]:
    """The benches of a kitchen drawn with nothing on them: a bench's depth off a wall, closed at both ends, by the word KITCHEN. Only where no bench was found there."""
    out: list[dict[str, Any]] = []
    for w in words or ():
        if not KITCHEN_WORD_RE.fullmatch(str(w[4]).strip(" .,:()/")):
            continue
        x, y = (float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0
        room, here = plan.room_at(x, y), Point(x, y)
        if not re.search(r"KIT|KTCH", room, re.IGNORECASE) or any(box(*o["b"]).distance(here) * mm <= 3200.0 and not o["wet"] for o in benches):
            continue
        found = []
        for up in (False, True):
            k = 1 if up else 0
            for r in plan.lines[up]:
                across, along = (x, y) if up else (y, x)
                if not 1200.0 <= (r[2] - r[1]) * mm <= 6500.0 or math.hypot(r[0] - across, max(r[1] - along, along - r[2], 0.0)) * mm > 3200.0:
                    continue
                way = -1.0 if (x if up else y) > r[0] else 1.0                     # a bench is behind its front, seen from the room's name
                at, mid, half = r[0] + way * 300.0 / mm, (r[1] + r[2]) / 2.0, 130.0 / mm
                b = plan.bench_round((at - half, mid - half, at + half, mid + half) if up else (mid - half, at - half, mid + half, at + half), standing=False)
                if not b or not b["back"] or b["upright"] != up or not PLAIN_BENCH_DEEP_MM[0] <= b["deep"] <= PLAIN_BENCH_DEEP_MM[1] or b["long"] < 1200.0:
                    continue
                if min(abs(b["b"][1 - k] - r[0]), abs(b["b"][3 - k] - r[0])) * mm > 15.0 or b["room"] != room:
                    continue
                ends = [(at, b["b"][k], (0, -1)), (at, b["b"][k + 2], (0, 1))] if up else [(b["b"][k], at, (-1, 0)), (b["b"][k + 2], at, (1, 0))]
                shut = [plan.wall_behind(*e) == 2 or any(abs(c[0] - e[k]) * mm <= 45.0 and c[1] <= at + 120.0 / mm and c[2] >= at - 120.0 / mm for c in plan.lines[not up]) for e in ends]
                # or it turns the corner into the next bench, whose front starts where this one's ends
                turned = [any(abs(c[0] - e[k]) * mm <= 45.0 and min(abs(c[1] - r[0]), abs(c[2] - r[0])) * mm <= 45.0 for c in plan.lines[not up]) for e in ends]
                if all(a or t for a, t in zip(shut, turned)):
                    found.append(b)
        for b in sorted(found, key=lambda b: -b["long"]):
            if not any(box(*b["b"]).buffer(-30.0 / mm).intersects(box(*o["b"])) for o in [*out, *benches]):
                out.append(dict(b, room=room, wet=False, laundry=False, on=[]))
    return out


def _apart_by_size(fits) -> list[tuple[float, float, float, float]]:
    kept: list[dict[str, Any]] = []
    for s in sorted(fits, key=lambda s: -s["poly"].area):
        if not any(s["poly"].intersection(o["poly"]).area > 0.2 * s["poly"].area for o in kept):
            kept.append(s)
    return [s["b"] for s in kept]


def _wide_gapped(slant) -> list[tuple[Any, Any, bool]]:
    """A tray's falls drawn as a tick at the corner and a tick at the waste, with a gap as long as either between them: the whole line from corner to waste."""
    at = STRtree([Point(p) for s in slant for p in s[:2]])
    out = []
    for a, b, lean in slant:
        long = math.dist(a, b)
        for p, q in ((a, b), (b, a)):           # on past q
            step = ((q[0] - p[0]), (q[1] - p[1]))
            for gap in (0.7, 1.05, 1.4):
                start = (q[0] + gap * step[0], q[1] + gap * step[1])
                stop = (start[0] + step[0], start[1] + step[1])
                for i in at.query(Point(start).buffer(0.2 * long)):
                    c, d, other = slant[int(i) // 2]
                    near, far = (c, d) if int(i) % 2 == 0 else (d, c)
                    if (other == lean and math.dist(near, start) <= 0.2 * long and abs(math.dist(near, far) - long) <= 0.15 * long and math.dist(far, stop) <= 0.25 * long
                            and LineString([p, far]).distance(Point(q)) <= 0.05 * long):
                        out.append((p, far, lean))
    return out


def _room_it_opens_to(tray, shapes, plan: _Plan, mm: float) -> Optional[str]:
    """The bathroom beside an alcove that holds a marked tray, where the alcove itself was read with the room behind it: the tray has its waste in its middle."""
    x0, y0, x1, y1 = tray
    middle = Point((x0 + x1) / 2.0, (y0 + y1) / 2.0)
    if max(x1 - x0, y1 - y0) * mm > 1400.0 or min(x1 - x0, y1 - y0) * mm < 750.0:
        return None
    if not any(s["round"] > 0.75 and 25.0 <= s["short"] and s["long"] <= 200.0 and s["poly"].centroid.distance(middle) * mm <= 60.0 for s in shapes):
        return None
    near = [(room.distance(box(*tray)) * mm, name) for name, room in plan.rooms if SHOWERED_RE.search(name) and room.distance(box(*tray)) * mm <= 200.0]
    return min(near)[1] if near else None


def _finely_dashed(slant, mm: float) -> list[tuple[Any, Any, bool]]:
    """A tray's falls drawn in many short dashes: the whole line, from the first dash to the last."""
    dashes = sorted({(a, b) if a[0] <= b[0] else (b, a) for a, b in (((round(a[0], 2), round(a[1], 2)), (round(b[0], 2), round(b[1], 2))) for a, b, _lean in slant) if 70.0 <= math.dist(a, b) * mm <= 320.0})
    if len(dashes) < 5:
        return []
    starts, after, led = STRtree([Point(d[0]) for d in dashes]), {}, set()
    for n, (a, b) in enumerate(dashes):
        long = math.dist(a, b)
        ux, uy = (b[0] - a[0]) / long, (b[1] - a[1]) / long
        best = None
        for m in starts.query(Point(b).buffer(135.0 / mm)):
            c, d = dashes[int(m)]
            on, off = (c[0] - b[0]) * ux + (c[1] - b[1]) * uy, abs((c[0] - b[0]) * uy - (c[1] - b[1]) * ux)
            step = math.dist(c, d)
            if int(m) != n and 15.0 <= on * mm <= 130.0 and off * mm <= 14.0 and abs(ux * (d[1] - c[1]) - uy * (d[0] - c[0])) <= 0.07 * step and (best is None or on < best[0]):
                best = (on, int(m))
        if best:
            after[n] = best[1]
            led.add(best[1])
    out = []
    for n in after:
        if n in led:
            continue
        run = [n]
        while run[-1] in after and after[run[-1]] not in run:
            run.append(after[run[-1]])
        a, b = dashes[run[0]][0], dashes[run[-1]][1]
        line = LineString([a, b])
        if len(run) >= 5 and line.length * mm >= 700.0 and all(line.distance(Point(q)) * mm <= 20.0 for m in run for q in dashes[m]):
            out.append((a, b, (b[0] - a[0]) * (b[1] - a[1]) > 0))
    return out


def _grated_showers(strokes, plan: "_Plan", taken: Sequence[Polygon], mm: float) -> list[tuple[float, float, float, float]]:
    """A shower with no tray whose long floor grate lies along its wall: a narrow band ruled across from end to end."""
    out = []
    for up in (True, False):                     # the way the grate runs
        k = 1 if up else 0
        bands: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
        for a, b, *_ in strokes:
            lo, hi = sorted((a[1 - k], b[1 - k]))
            if abs(a[k] - b[k]) * mm <= 3.0 and 45.0 <= (hi - lo) * mm <= 140.0:
                bands.setdefault((round(lo * mm / 8.0), round(hi * mm / 8.0)), []).append((a[k], lo, hi))
        for ticks in bands.values():
            ticks.sort()
            run = [ticks[0]]
            for t in [*ticks[1:], (float("inf"), 0.0, 0.0)]:
                if (t[0] - run[-1][0]) * mm <= 45.0:
                    run.append(t)
                    continue
                places = [q[0] for i, q in enumerate(run) if not i or (q[0] - run[i - 1][0]) * mm > 4.0]
                first, last, lo, hi = run[0][0], run[-1][0], run[0][1], run[0][2]
                run = [t]
                if len(places) < 18 or not 550.0 <= (last - first) * mm <= 1800.0:
                    continue
                at, across = (first + last) / 2.0, (lo + hi) / 2.0
                room = plan.room_at(*((across, at) if up else (at, across)))
                if not SHOWERED_RE.search(room):
                    continue
                walls = []
                for edge, sign in ((lo, -1), (hi, 1)):
                    step = next((n for n in range(0, 320, 20) if plan.wall_behind(*((edge + sign * n / mm, at) if up else (at, edge + sign * n / mm)), (sign, 0) if up else (0, sign))), None)
                    if step is not None:
                        walls.append((step, edge + sign * step / mm, -sign))
                if not walls:
                    continue
                _n, back, into = min(walls)
                ends = []
                for end, sign in ((first, -1), (last, 1)):
                    step = next((n for n in range(0, 420, 20) if plan.wall_behind(*((across, end + sign * n / mm) if up else (end + sign * n / mm, across)), (0, sign) if up else (sign, 0))), 0)
                    ends.append(end + sign * step / mm)
                a, z = sorted((back, back + into * 900.0 / mm))
                b = (a, ends[0], z, ends[1]) if up else (ends[0], a, ends[1], z)
                if not any(o.intersection(box(*b)).area > 0.25 * box(*b).area for o in taken) and not any(box(*b).intersects(box(*o)) for o in out):
                    out.append(b)
    return out


def _showers(strokes, plan: _Plan, mm: float) -> list[tuple[float, float, float, float]]:
    """Trays: a rectangle, walled or drawn on three sides, with slanting lines from at least two of its corners that lean different ways."""
    slant, short = [], []
    for a, b, _dashed in [*strokes, *plan.joined]:
        dx, dy = abs(a[0] - b[0]) * mm, abs(a[1] - b[1]) * mm
        if math.hypot(dx, dy) >= 70.0 and min(dx, dy) >= 0.2 * max(dx, dy):
            (slant if math.hypot(dx, dy) >= 150.0 else short).append((a, b, (b[0] - a[0]) * (b[1] - a[1]) > 0))
    dashes = _finely_dashed([*slant, *short], mm)
    broken = {id(t[0]) for t in plan.joined}
    tol, sizes = 45.0 / mm, (680.0 / mm, 2600.0 / mm)
    ups, flats = plan.any_lines[True], plan.any_lines[False]
    out = []
    if not (slant or dashes) or len(slant) > 4000:
        return out
    slant += _wide_gapped(slant)
    slant += dashes
    reach = STRtree([Point(p) for s in slant for p in s[:2]])
    ends = [(p, s[2]) for s in slant for p in s[:2]]
    starts = [p for p, _lean in ends]
    for a, b, _d in plan.joined:                # a broken line's dash may begin well short of its corner: carry it on
        long = math.dist(a, b)
        if min(abs(a[0] - b[0]), abs(a[1] - b[1])) < 0.2 * long:
            continue
        for p, q in ((a, b), (b, a)):
            for step in (80.0, 160.0, 240.0, 320.0) if long * mm >= 250.0 else ():
                t = step / mm / long
                starts.append((p[0] + (p[0] - q[0]) * t, p[1] + (p[1] - q[1]) * t))
    # each upright pair and each level pair that could be a tray's edges, tried only where a slanting line starts
    seen = set()
    for p in starts:
        near_up = [u for u in ups if abs(u[0] - p[0]) <= tol and u[1] - tol <= p[1] <= u[2] + tol]
        near_flat = [f for f in flats if abs(f[0] - p[1]) <= tol and f[1] - tol <= p[0] <= f[2] + tol]
        if not near_up or not near_flat:
            continue
        x, y = near_up[0][0], near_flat[0][0]
        for u in ups:
            if not sizes[0] <= abs(u[0] - x) <= sizes[1] or not (min(u[2], near_up[0][2]) - max(u[1], near_up[0][1])) * mm >= 300.0:
                continue
            for f in flats:
                if not sizes[0] <= abs(f[0] - y) <= sizes[1]:
                    continue
                x0, x1, y0, y1 = min(x, u[0]), max(x, u[0]), min(y, f[0]), max(y, f[0])
                k = (round(x0 / tol), round(x1 / tol), round(y0 / tol), round(y1 / tol))
                if k in seen:
                    continue
                seen.add(k)
                if min(x1 - x0, y1 - y0) * mm > 1500.0:
                    continue
                def edge(rows, at, lo, hi):
                    return any(abs(r[0] - at) <= tol and r[1] <= lo + 3 * tol and r[2] >= hi - 3 * tol for r in rows)
                sides = ((ups, x0, y0, y1), (ups, x1, y0, y1), (flats, y0, x0, x1), (flats, y1, x0, x1))
                whole = [edge(*e) for e in sides]
                # the way in may stand open beside a short piece of glass
                if sum(whole) < 3:
                    continue
                gaping = sum(whole) == 3 and _drawn_share(*sides[whole.index(False)], tol) < 0.35        # its door stands open: lines from all four corners must say so
                corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
                hits = {}
                for n, c in enumerate(corners):
                    for i in reach.query(Point(c).buffer(340.0 / mm)):
                        q, lean = ends[int(i)]
                        far = slant[int(i) // 2][1 - int(i) % 2]
                        off = abs((far[0] - q[0]) * (c[1] - q[1]) - (far[1] - q[1]) * (c[0] - q[0])) / max(math.dist(q, far), 1e-9)
                        aims = id(slant[int(i) // 2][0]) in broken and off <= tol and math.dist(q, c) < math.dist(far, c)      # a dash short of the corner
                        if (math.dist(q, c) <= 1.7 * tol or aims) and x0 - tol <= far[0] <= x1 + tol and y0 - tol <= far[1] <= y1 + tol:
                            if n not in hits or math.dist(far, c) > math.dist(hits[n][1], c):        # the whole line, not its first dash
                                hits[n] = (lean, far)
                spread = max((math.dist(a[1], b[1]) for a in hits.values() for b in hits.values()), default=0.0)
                middle = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
                deep_in = sum(math.dist(h[1], middle) * mm <= 0.33 * math.dist((x0, y0), (x1, y1)) * mm or max(abs(h[1][0] - corners[n][0]) / (x1 - x0), abs(h[1][1] - corners[n][1]) / (y1 - y0)) >= 0.9 for n, h in hits.items())
                if len({h[0] for h in hits.values()}) == 2 and deep_in == len(hits) and (len(hits) >= (4 if gaping else 3) or (len(hits) == 2 and sum(whole) == 4 and spread * mm <= 160.0)):
                    out.append((-len(hits), (x1 - x0) * (y1 - y0), (x0, y0, x1, y1)))
    kept: list[tuple[float, float, float, float]] = []
    for _n, _a, b in sorted(out):
        if not any(box(*b).buffer(-tol).intersects(box(*o).buffer(-tol)) for o in kept):
            kept.append(b)
    return kept


def _not_roof_windows(trays, strokes, plan: "_Plan", mm: float) -> list[tuple[float, float, float, float]]:
    """Trays whose slanting lines are not drawn again, the same length and lean, in a room that is not wet: that is a roof window overhead."""
    slant = [(a, b) for a, b, _dashed in [*plan.joined, *strokes]
             if math.dist(a, b) * mm >= 500.0 and min(abs(a[0] - b[0]), abs(a[1] - b[1])) >= 0.1 * max(abs(a[0] - b[0]), abs(a[1] - b[1]))]
    middle = lambda q: ((q[0][0] + q[1][0]) / 2.0, (q[0][1] + q[1][1]) / 2.0)
    lean = lambda q: ((q[1][0] - q[0][0]) * (1 if q[1][1] >= q[0][1] else -1), abs(q[1][1] - q[0][1]))
    kept = []
    for b in trays:
        whole = box(*b).buffer(300.0 / mm)
        own = [q for q in slant if whole.contains(Point(q[0])) and whole.contains(Point(q[1]))]
        twin = [q for q in own if any(math.dist(lean(q), lean(o)) * mm <= 25.0 and (at := plan.room_at(*middle(o))) and not WET_RE.search(at) and not at.startswith("Unlabelled")
                                      for o in slant if o is not q and not whole.contains(Point(middle(o))))]
        if len({lean(q)[0] > 0 for q in twin}) < 2:
            kept.append(b)
    return kept


def _baths(shapes, mm: float) -> list[tuple[float, float, float, float]]:
    tubs = [s for s in shapes if 1150.0 <= s["long"] <= 1950.0 and 420.0 <= s["short"] <= 1000.0 and 0.72 <= s["fills"] and s["corners"] >= 8 and s["round"] <= 0.9]
    out = []
    for t in _merge([s["b"] for s in sorted(tubs, key=lambda s: -s["poly"].area)], -40.0 / mm):
        middle = Point((t[0] + t[2]) / 2.0, (t[1] + t[3]) / 2.0)
        hob = [s["b"] for s in shapes if s["poly"].contains(middle) and s["long"] <= 2100.0 and s["short"] <= 1050.0 and s["fills"] > 0.9
               and s["b"][0] <= t[0] and s["b"][1] <= t[1] and s["b"][2] >= t[2] and s["b"][3] >= t[3]]
        out.append(max(hob, key=lambda b: (b[2] - b[0]) * (b[3] - b[1])) if hob else t)
    # a square-edged tub: one rectangle in another with an even rim
    plain = [s for s in shapes if s["fills"] >= 0.97 and 1000.0 <= s["long"] <= 2100.0]
    for i in plain:
        if not (480.0 <= i["short"] <= 760.0 or 380.0 <= i["short"] < 480.0) or any(box(*b).intersects(i["poly"]) for b in out):
            continue
        for o in plain:
            rim = [(a - b) * mm * way for a, b, way in zip(i["b"], o["b"], (1, 1, -1, -1))]
            if o["short"] <= 1100.0 and o["long"] <= 2100.0 and min(rim) >= 60.0 and max(rim) <= 330.0:
                out.append(o["b"])
                break
    return [b for b in out if max(b[2] - b[0], b[3] - b[1]) * mm >= 1300.0]


ON_A_PAN = frozenset(("WC", "W", "C", "EX", "P", "S"))             # what a plan does print on a toilet


def _tagged(poly, plan: _Plan, mm: float) -> bool:
    """A bin with its letter in it, or a finish tag in its bubble."""
    there = poly.buffer(60.0 / mm)
    return any(there.contains(Point(*q)) for text, at in plan.named.items() if 1 <= len(text) <= 2 and text not in ON_A_PAN for q in at)


def _evenness(poly) -> tuple[float, float]:
    """How far a shape is the same either side of its middle line, up the sheet and across it: the worse first."""
    from shapely.affinity import scale

    x0, y0, x1, y1 = poly.bounds
    at = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
    worse, better = sorted(poly.intersection(scale(poly, *by, origin=at)).area / poly.area for by in ((-1, 1), (1, -1)))
    return worse, better


def _like_a_pan(s) -> bool:
    """A pan is alike either side of its middle line, which tiling cut by a door's swing is not. Alike at both ends too and square, it is a bin."""
    worse, better = _evenness(s["poly"])
    return better >= 0.84 and not (worse >= 0.97 and s["fills"] >= 0.88)


def _square_pan(s, plan: "_Plan") -> bool:
    """A pan drawn as a plain box: believed only in a room the plan names as a bathroom."""
    room = plan.room_at(*s["poly"].centroid.coords[0])
    return s["fills"] >= 0.97 and s["long"] >= 1.08 * s["short"] and bool(WET_RE.search(room)) and room != BY_ITS_PAN and not room.endswith("?")


ONE_TOILET_M2 = 9.0


def _one_to_a_bathroom(toilets, plan: _Plan, mm: float) -> list[dict[str, Any]]:
    """A small bathroom has one toilet: of two shapes read as one there, the one most like a pan."""
    sizes: dict[str, int] = {}
    for t in toilets:
        t["in"] = next((k for k, (_n, p) in enumerate(plan.rooms) if p.contains(Point(*t["c"]))), None)
        sizes[t["in"]] = sizes.get(t["in"], 0) + 1
    small = {k for k, n in sizes.items() if k is not None and n > 1 and plan.rooms[k][1].area * (mm / 1000.0) ** 2 <= ONE_TOILET_M2}
    best = {k: max((t for t in toilets if t["in"] == k), key=lambda t: t.get("even", 0.0)) for k in small}
    return [t for t in toilets if t["in"] not in small or t is best[t["in"]]]


def _pans_with_cisterns(shapes, plan: _Plan, mm: float) -> list[dict[str, Any]]:
    """A pan with its cistern behind it: a box as wide as the pan, its back to a wall."""
    pans = [s for s in shapes if 270.0 <= s["short"] <= 480.0 and 330.0 <= s["long"] <= 640.0 and s["fills"] >= 0.68 and s["corners"] >= 6
            and (_like_a_pan(s) or _square_pan(s, plan)) and not _tagged(s["poly"], plan, mm)]
    boxes = [s for s in shapes if 90.0 <= s["short"] <= 290.0 and 275.0 <= s["long"] <= 560.0 and s["fills"] >= 0.8]
    out = []
    for c in boxes:
        x0, y0, x1, y1 = c["b"]
        up = c["h"] > c["w"]
        for side, way in ((("west", (-1, 0)), ("east", (1, 0))) if up else (("north", (0, -1)), ("south", (0, 1)))):
            face = ((x0 if way[0] < 0 else x1) if up else (x0 + x1) / 2.0, (y0 + y1) / 2.0 if up else (y0 if way[1] < 0 else y1))
            if not any(plan.wall_behind(face[0] + way[0] * r / mm, face[1] + way[1] * r / mm, way) for r in (0, 40, 80)):
                continue
            for p in pans:
                px0, py0, px1, py1 = p["b"]
                off = abs((py0 + py1) / 2 - (y0 + y1) / 2) if up else abs((px0 + px1) / 2 - (x0 + x1) / 2)
                gap = ((px0 - x1) if way[0] < 0 else (x0 - px1)) if up else ((py0 - y1) if way[1] < 0 else (y0 - py1))
                if off * mm <= 60.0 and -70.0 <= gap * mm <= 90.0 and WET_RE.search(plan.room_at((px0 + px1) / 2, (py0 + py1) / 2)):
                    b = (min(x0, px0), min(y0, py0), max(x1, px1), max(y1, py1))
                    if 480.0 <= max(b[2] - b[0], b[3] - b[1]) * mm <= 860.0:
                        mid = ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)
                        if all(math.dist(mid, o["c"]) * mm > 500.0 for o in out):
                            out.append({"side": side, "c": mid, "b": b, "even": round(_evenness(p["poly"])[1], 3) if _like_a_pan(p) else 0.0})
    return out


UNNAMED_RE = re.compile(r"UNNAMED|UNLABELLED|NO NAME", re.IGNORECASE)
BY_ITS_PAN = "BATHROOM (toilet drawn)"
NOT_A_BATHROOM = re.compile(r"(?:KITCHEN|KIT|LIVING|DINING|MEALS|FAMILY|LOUNGE|BED|BEDROOM|STUDY|GARAGE|BIN|BINS|LAUNDRY|LDY|LDRY)")


def _rooms_by_their_pans(rooms, shapes, plan: _Plan, mm: float):
    """A small room the plan gives no name, with a toilet drawn in it, is read as a bathroom."""
    bare = [k for k, (n, p) in enumerate(rooms) if UNNAMED_RE.search(n) and 0.8 <= p.area * (mm / 1000.0) ** 2 <= 16.0]
    if not bare:
        return rooms
    plan.rooms = [(f"BATHROOM {k} ?" if k in bare else n, p) for k, (n, p) in enumerate(rooms)]
    other = [Point(*q) for text, at in plan.named.items() if NOT_A_BATHROOM.fullmatch(text) for q in at]
    bare = [k for k in bare if not any(rooms[k][1].contains(q) for q in other)]
    with_pan = {plan.room_at(*t["c"]) for t in _pans_with_cisterns(shapes, plan, mm)}
    plan.rooms = rooms
    return [(BY_ITS_PAN if f"BATHROOM {k} ?" in with_pan and k in bare else n, p) for k, (n, p) in enumerate(rooms)]


BASIN_TO_PAN_MM = 2600.0
LAUNDRY_M2 = 8.0


def _bowls_by_their_company(shapes, plan: _Plan, pans, mm: float):
    """What a bowl is where the plan names no bathroom, laundry or kitchen: a basin with a toilet near it and no wall between,
    a laundry tub
    by the word laundry or in a small room of its own without a toilet, or the toilet's own pan."""
    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE

    held: list[Any] = []

    def company(room: str, x: float, y: float) -> str:
        if re.search(r"KIT|KTCH|PANTRY|SCULLERY|BUTLER|\bBAR\b|GARDEN|PLANT|LAWN", room, re.IGNORECASE) or OUTDOOR_SPACE_RE.search(room):
            return ""
        if any(math.dist(q, (x, y)) * mm <= 900.0 for w, at in plan.named.items() if LAUNDRY_RE.fullmatch(w) for q in at):
            return "laundry"
        if not held:
            named, plan.rooms = plan.rooms, [("BATHROOM ?", p) for _n, p in plan.rooms]
            try:
                held.append([t["c"] for t in _pans_with_cisterns(shapes, plan, mm)] + list(pans))
            finally:
                plan.rooms = named
        if any(math.dist(c, (x, y)) * mm <= 380.0 for c in held[0]):
            return "pan"
        if any(math.dist(c, (x, y)) * mm <= BASIN_TO_PAN_MM and not plan.walls.intersects(LineString([c, (x, y)])) for c in held[0]):
            return "basin"
        own = min((p.area for _n, p in plan.rooms if p.buffer(300.0 / mm).contains(Point(x, y))), default=None)
        return "tub" if UNNAMED_RE.search(room) and own and own * (mm / 1000.0) ** 2 <= LAUNDRY_M2 else ""

    return company


def _pan_of(at, room, pans, plan: _Plan, mm: float, near: float) -> dict[str, Any] | None:
    """The pan outline at a counted toilet, or anywhere in its room, that has its cistern's gap to a wall behind it and clear floor before it."""
    best = None
    for s in pans:
        c = s["poly"].centroid
        if c.distance(Point(*at)) * mm > near or plan.room_at(c.x, c.y) != room:
            continue
        x0, y0, x1, y1 = s["b"]
        for side, way in (("north", (0, -1)), ("south", (0, 1)), ("west", (-1, 0)), ("east", (1, 0))):
            up = way[0] == 0
            along, across = (s["h"], s["w"]) if up else (s["w"], s["h"])
            if along < 0.93 * across:
                continue
            face = (c.x, y0 if way[1] < 0 else y1) if up else (x0 if way[0] < 0 else x1, c.y)
            gap = next((g for g in range(0, 360, 20) if plan.wall_behind(face[0] + way[0] * g / mm, face[1] + way[1] * g / mm, way) == 2), None)
            if gap is None or not 440.0 <= along + gap <= 880.0:
                continue
            wall = (face[0] + way[0] * gap / mm, face[1] + way[1] * gap / mm)
            deep = (along + gap) / mm
            other = (wall[0] - way[0] * deep, wall[1] - way[1] * deep)
            half = across / 2.0 / mm
            b = ((c.x - half, min(wall[1], other[1]), c.x + half, max(wall[1], other[1])) if up else (min(wall[0], other[0]), c.y - half, max(wall[0], other[0]), c.y + half))
            score = abs(along + gap - 660.0) + 0.2 * c.distance(Point(*at)) * mm - 0.3 * along
            if best is None or score < best[0]:
                best = (score, {"side": side, "c": ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0), "b": b})
    return best[1] if best else None


def drawn_fixtures(drawings: Sequence[Mapping[str, Any]], regions: Sequence[Mapping[str, Any]], *, mm_per_pt: float,
                   walls: Sequence[Any] = (), words: Sequence[Sequence[Any]] = (), page: Any = None, pictured: bool = False) -> list[dict[str, Any]]:
    """The kitchen, bathroom and laundry fittings drawn on the plan, in page points, each with its size and the way it faces.

    ``pictured``: the lines were traced from a picture, where a tray's pale falls are lost and an outline standing clear is seen to do so."""
    from pb_residential_drawn_toilets import drawn_toilets

    mm = float(mm_per_pt)
    rooms = [(str(r.get("display_name") or ""), Polygon(r["polygon_pdf_pts"]).buffer(0)) for r in regions or () if len(r.get("polygon_pdf_pts") or ()) >= 3]
    rooms = [(n, p) for n, p in rooms if not p.is_empty]
    # a hall that runs right round other rooms stops at their walls
    rings = {str(r.get("display_name") or ""): [Polygon(h).buffer(0) for h in r.get("interior_hole_rings_pdf_pts") or () if len(h) >= 3] for r in regions or ()}
    for k, (n, p) in enumerate(rooms):
        for h in rings.get(n, ()):
            if p.contains(h.representative_point()) and any(j != k and h.contains(q.representative_point()) for j, (_m, q) in enumerate(rooms)):
                p = p.difference(h)
        rooms[k] = (n, p)
    if not rooms or not mm:
        return []
    whole = unary_union([p for _n, p in rooms]).bounds
    margin = 900.0 / mm
    area = (whole[0] - margin, whole[1] - margin, whole[2] + margin, whole[3] + margin)
    strokes = _linework(drawings, area, mm)
    if len(strokes) < 40:
        return []
    edges = [(a, b, 0) for n, p in rooms if pictured and (WET_RE.search(n) or LAUNDRY_RE.search(n) or KITCHEN_RE.search(n))
             for g in getattr(p, "geoms", [p]) for a, b in zip(g.exterior.coords, g.exterior.coords[1:])]          # a tap drawn to the wall breaks the wall's own line
    plan = _Plan([*strokes, *edges], walls, rooms, mm, (40.0, 55.0, 70.0, 120.0, 170.0) if pictured else (40.0, 55.0, 70.0))      # a room off a picture may run into its window
    for w in words or ():
        plan.named.setdefault(re.sub(r"[^A-Z']", "", str(w[4]).upper()), []).append(((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0))
    fitted = unary_union([p.buffer(150.0 / mm) for n, p in rooms if WET_RE.search(n) or LAUNDRY_RE.search(n) or KITCHEN_RE.search(n)])
    inside = [t for t in strokes if t[2] < 2 and math.dist(t[0], t[1]) * mm <= 330.0 and fitted.contains(Point(t[0])) and fitted.contains(Point(t[1]))]
    plan.joined = _joined_dashes(inside, mm)
    shapes = [_shape(f, mm) for f in [*_closed_shapes(strokes, mm), *_rings(strokes, mm)]]
    plan.tops = [q["poly"] for q in shapes if q["fills"] >= 0.97 and 400.0 <= q["short"] <= 620.0 and 550.0 <= q["long"] <= 1000.0]
    plan.rooms = rooms = _rooms_by_their_pans(rooms, shapes, plan, mm)
    plan.outlines = [q for q in shapes if q["fills"] >= 0.985 and ISLAND_DEPTH_MM[0] - 50.0 <= q["short"] <= ISLAND_DEPTH_MM[1] and 1500.0 <= q["long"] <= 4500.0]
    level = [t for t in plan.joined if min(abs(t[0][0] - t[1][0]), abs(t[0][1] - t[1][1])) * mm <= 9.0 and math.dist(t[0], t[1]) * mm <= 800.0]
    if level:
        near = unary_union([LineString(t[:2]).buffer(30.0 / mm) for t in level])
        pieces = [(a, b, 0) for a, b, _d in inside if near.intersects(LineString([a, b]))]
        rings = [q["poly"].centroid for q in shapes if q["round"] > 0.84 and 80.0 <= q["long"] <= 300.0]
        shapes += [q for q in (_shape(f, mm) for f in _closed_shapes([*level, *pieces], mm, 12.0)) if q["corners"] >= 5 and sum(q["poly"].contains(c) for c in rings) < 2 and 175.0 <= q["short"] <= 540.0 and q["long"] <= 720.0]
    basins_in = [p.buffer(700.0 / mm) for n, p in rooms if WET_RE.search(n) or LAUNDRY_RE.search(n)]
    bowls, burners = _bowls_and_burners(shapes, words, mm, unary_union(basins_in) if basins_in else None,
                                         unary_union([p for n, p in rooms if re.search(r"KIT|KTCH", n, re.I) or LAUNDRY_RE.search(n)]) or None,
                                         unary_union([p for n, p in rooms if re.search(r"KIT|KTCH", n, re.I)]).buffer(300.0 / mm) or None)
    tubs = [box(*b) for b in _baths(shapes, mm) if any(q["corners"] >= 8 and q["fills"] < 0.985 and box(*b).symmetric_difference(box(*q["b"])).area < 0.05 * box(*b).area for q in shapes)]
    in_a_tub = lambda q: any(t.contains(q["poly"].centroid) for t in tubs)            # the lines inside a round-cornered bath are no pan
    toilets = _pans_with_cisterns([q for q in shapes if not in_a_tub(q)], plan, mm)
    # tiles are often trimmed round a pan and leave its outline in pieces: a broader pen closes it
    wet = [p.buffer(150.0 / mm) for n, p in rooms if WET_RE.search(n)]
    there = unary_union(wet) if wet else None
    loose = [t for t in strokes if not t[2] and math.dist(t[0], t[1]) * mm <= 700.0 and there is not None and there.contains(Point(t[0])) and there.contains(Point(t[1]))]
    pan_shapes = [q for q in [*shapes, *(_shape(f, mm) for pen in (32.0, 46.0) for f in _closed_shapes(loose, mm, pen))] if 280.0 <= q["short"] <= 500.0 and 330.0 <= q["long"] <= 800.0
                  and 0.68 <= q["fills"] and q["corners"] >= 6 and there is not None and there.contains(q["poly"].centroid) and not in_a_tub(q) and not _tagged(q["poly"], plan, mm)]
    counted = drawn_toilets(drawings, regions, mm_per_pt=mm, words=words, page=page)
    for k, at in enumerate(counted.get("points_pdf_pts") or ()):
        here = plan.room_at(*at)
        if here == BY_ITS_PAN:                  # named by a pan that is already counted: a door's swing or a basin is no second one
            continue
        if any(math.dist(at, t["c"]) * mm <= 700.0 for t in toilets) or (k >= (counted.get("drawn") or 0) and any(plan.room_at(*t["c"]) == here for t in toilets)):
            continue
        if found := _pan_of(at, here, pan_shapes, plan, mm, 420.0 if k < (counted.get("drawn") or 0) else 4000.0):
            toilets.append(found)
    if pictured:                                # a basin between its cupboards is square-cornered; a pan is round before
        square = [q["poly"] for q in (_shape(Polygon([(it[1].x, it[1].y) for it in d["items"]]), mm) for d in drawings if d.get("symbol"))
                  if q["fills"] >= 0.955 and q["long"] <= 1.45 * q["short"] and q["short"] >= 240.0]
        toilets = [t for t in toilets if not any(box(*t["b"]).intersection(q).area > 0.6 * q.area for q in square)]
    toilets = _one_to_a_bathroom(toilets, plan, mm)
    pans = [t["c"] for t in toilets] + [tuple(q) for q in counted.get("points_pdf_pts") or ()]
    if pictured:
        for d in drawings:                      # a pan whose cistern runs into the wall behind it
            q = _shape(Polygon([(it[1].x, it[1].y) for it in d["items"]]), mm) if d.get("symbol") else None
            if not q or not (0.7 <= q["fills"] < 0.955 and 300.0 <= q["short"] <= 450.0 and 480.0 <= q["long"] <= 760.0 and q["long"] >= 1.3 * q["short"]):
                continue
            c, (x0, y0, x1, y1) = q["poly"].centroid, q["b"]
            ends = {"north": (c.x, y0, (0, -1)), "south": (c.x, y1, (0, 1))} if q["h"] > q["w"] else {"west": (x0, c.y, (-1, 0)), "east": (x1, c.y, (1, 0))}
            side = next((k for reach in (0.0, 60.0, 120.0) for k, (x, y, way) in ends.items() if plan.wall_behind(x + way[0] * reach / mm, y + way[1] * reach / mm, way)), None)
            if side and WET_RE.search(plan.room_at(c.x, c.y)) and all(math.dist(t["c"], (c.x, c.y)) * mm > 600.0 for t in toilets):
                toilets.append({"side": side, "c": (c.x, c.y), "b": q["b"]})
        pans = [t["c"] for t in toilets]
    bowls = [s for s in bowls if all(s["poly"].centroid.distance(Point(*q)) * mm > 380.0 for q in pans)]
    if pictured:                                # square bowls, each with its waste in the middle
        wastes = [s["poly"].centroid for s in shapes if 30.0 <= s["short"] and s["long"] <= 130.0 and s["short"] >= 0.7 * s["long"]]
        small = [s["poly"].centroid for s in shapes if 18.0 <= s["long"] <= 260.0]
        bowls = [s for s in bowls if any(s["poly"].buffer(-25.0 / mm).contains(c) for c in small)]                 # an empty pill is a door's or a window's tag
        bowls += [s for s in shapes if s["fills"] >= 0.9 and 280.0 <= s["short"] and s["long"] <= 520.0 and re.search(r"KIT|NO NAME|LIVING|DINING", plan.room_at(*s["poly"].centroid.coords[0]), re.I)
                  and any(w.distance(s["poly"].centroid) * mm <= 70.0 for w in wastes)]
    out: list[dict[str, Any]] = []

    def put(kind, item_id, room, b, *, wide, deep, high, turn, back=None, **more):
        out.append({"kind": kind, "item_id": item_id, "room_name": room, "cx_pt": round((b[0] + b[2]) / 2.0, 2), "cy_pt": round((b[1] + b[3]) / 2.0, 2),
                    "width_m": round(wide / 1000.0, 3), "depth_m": round(deep / 1000.0, 3), "height_m": high, "turn": turn, "wall_side": back,
                    "bounds_pt": tuple(round(v, 2) for v in b), "source": "drawn", **more})

    # wet areas first: a tub or a tray can hold a drain like a basin's
    taken: list[Polygon] = []
    for b in _baths(shapes, mm):
        room = plan.room_at((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)
        if not WET_RE.search(room) or any(box(*b).contains(Point(*t["c"])) for t in toilets):
            continue
        w, h = (b[2] - b[0]) * mm, (b[3] - b[1]) * mm
        put("bath", f"bathroom-freestanding-bath-{'1700' if max(w, h) >= 1600 else '1500'}-mm-white", room, b, wide=max(w, h), deep=min(w, h), high=0.58,
            turn=0 if w >= h else 1)
        taken.append(box(*b))
    sized = _sized_trays(words, shapes, plan, mm) or (_drained_trays(shapes, plan, [*taken, *(box(*t["b"]) for t in toilets)], mm) if pictured else [])              # the size printed in a tray beats lines that may be its tiles
    apart = lambda found, kept: [b for b in found if not any(box(*b).buffer(-80.0 / mm).intersects(box(*o)) for o in kept)]
    trays = [*sized, *apart(_not_roof_windows(_showers(strokes, plan, mm), strokes, plan, mm), sized)]
    trays += apart(_cut_corner_trays(shapes, plan, mm), trays)
    trays += apart(_ringed_trays(shapes, plan, mm), trays)
    trays += apart(_named_trays(words, plan, mm), trays)                                   # its name alone, only where no tray was drawn
    trays += apart(_screened_showers(strokes, plan, [*taken, *(box(*t["b"]) for t in toilets), *(box(*s["b"]) for s in bowls)], mm, trays), trays)
    grated = apart(_grated_showers(strokes, plan, [*taken, *(box(*t["b"]) for t in toilets)], mm), trays)
    trays += grated
    bowls = [s for s in bowls if not any(box(*b).distance(s["poly"].centroid) * mm <= 250.0 for b in grated)]          # its mixer is no basin
    for b in trays:
        room = plan.room_at((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)
        if not WET_RE.search(room):
            room = _room_it_opens_to(b, shapes, plan, mm) or room
        if not WET_RE.search(room) or any(t.intersects(box(*b).buffer(-80.0 / mm)) for t in taken):
            continue
        x0, y0, x1, y1 = b
        w, h = (x1 - x0) * mm, (y1 - y0) * mm
        sides = {"north": ((x0 + x1) / 2, y0, (0, -1)), "south": ((x0 + x1) / 2, y1, (0, 1)), "west": (x0, (y0 + y1) / 2, (-1, 0)), "east": (x1, (y0 + y1) / 2, (1, 0))}
        open_ = [s for s, (x, y, way) in sides.items() if not plan.wall_behind(x, y, way)]
        # the glass stands along the longest side without a wall
        side = max(open_ or ["south"], key=lambda s: w if s in ("north", "south") else h)
        long = w if side in ("north", "south") else h
        edge = {"north": (x0, y0, x1, y0), "south": (x0, y1, x1, y1), "west": (x0, y0, x0, y1), "east": (x1, y0, x1, y1)}[side]
        out.append({"kind": "shower", "item_id": f"bathroom-walk-in-shower-screen-{'1200' if long >= 1200 else '900'}-mm-white", "room_name": room,
                    "cx_pt": round((edge[0] + edge[2]) / 2.0, 2), "cy_pt": round((edge[1] + edge[3]) / 2.0, 2), "width_m": round(min(long * 0.72, 1400.0) / 1000.0, 3),
                    "depth_m": 0.045, "height_m": 2.0, "turn": 0 if side in ("north", "south") else 1, "wall_side": None,
                    "bounds_pt": tuple(round(v, 2) for v in b), "source": "drawn"})
        taken.append(box(*b))

    toilets = [t for t in toilets if not any(b.contains(Point(*t["c"])) for b in taken)]
    for t in toilets:
        put("toilet", "bathroom-close-coupled-toilet-white", plan.room_at(*t["c"]), t["b"], wide=390.0, deep=660.0, high=0.79, turn=_turn(t["side"]), back=t["side"])

    fittings = [("cooktop", b) for b in _cooktops(burners, bowls, plan, mm)]
    fittings += [("cooktop", b) for b in _gridded_tops(burners, bowls, plan, mm) if not any(box(*b).intersects(box(*c)) for _k, c in fittings)]
    fittings += [("cooktop", b) for b in _tops_by_their_marks(shapes, plan, mm, strokes) if re.search(r"KIT|KTCH|LIVING|DINING|MEALS|FAMILY|NO NAME", plan.room_at((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0), re.I)
                 and not any(box(*b).intersects(box(*c)) for _k, c in fittings)]
    marked = _marked(words, shapes, plan, mm)
    machines = [box(*(m.get("drawn") or m["b"])) for m in marked]                          # the drum or the tray drawn in a machine is no sink
    bowls = [s for s in bowls if not any(m.contains(s["poly"].centroid) for m in machines) and not (UNNAMED_RE.search(plan.room_at(*s["poly"].centroid.coords[0])) and _tagged(s["poly"], plan, mm))]
    drainers = [b for b in _drainers(shapes, plan, mm) if not any(box(*b).intersects(box(*c)) for _k, c in fittings)]
    drainers += [b for b in _sheeted_sinks(strokes, shapes, plan, mm) if not any(box(*b).intersects(box(*c)) for c in [*drainers, *(c for _k, c in fittings)])]
    if pictured:
        found = _symbols(drawings, plan, [*taken, *(box(*t["b"]) for t in toilets)], mm)
        whole = unary_union([box(*b).buffer(60.0 / mm) for _k, b in found]) if found else Polygon()
        fittings = [*found, *((k, b) for k, b in fittings if not whole.intersects(box(*b)))]
        bowls = [s for s in bowls if not whole.contains(s["poly"].centroid)]
    # the rings of a basin's tap and wastes may look like four burners: nothing cooks in a bathroom, so there the basin stands
    cooks = [c for k, c in fittings if not (k == "cooktop" and WET_RE.search(plan.room_at((c[0] + c[2]) / 2.0, (c[1] + c[3]) / 2.0)))]
    basins = _merge([*drainers] + [s["b"] for s in bowls if not any(t.contains(s["poly"].centroid) for t in taken)
                     and not any(box(*c).buffer(40.0 / mm).contains(s["poly"].centroid) for c in (cooks if WET_RE.search(plan.room_at(*s["poly"].centroid.coords[0])) else
                                                                                                 [c for _k, c in fittings]))], 70.0 / mm)
    fittings += [("bowl", b) for b in basins]
    # an island or a bench whose cooktop is only named
    at_words = [((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0, str(w[4]).strip(" .,:()").upper()) for w in words or ()]
    for x, y, text in at_words:
        if text in ("C/TOP", "CT", "C/T", "HP", "H/P", "HOB", "CTOP", "SINK") and re.search(r"KIT|KTCH", plan.room_at(x, y), re.I):
            said = "bowl" if text == "SINK" else "cooktop"
            tops = [s["b"] for s in shapes if 330.0 <= s["short"] <= 640.0 and 400.0 <= s["long"] <= 1000.0 and s["fills"] >= 0.95 and s["poly"].contains(Point(x, y))] or [
                s["b"] for s in shapes if 400.0 <= s["short"] <= 640.0 and s["long"] <= 1000.0 and s["fills"] >= 0.97 and s["poly"].distance(Point(x, y)) * mm <= 130.0]      # or written beside it
            if tops and not any(k == said and math.dist((x, y), ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)) * mm < 1500.0 for k, b in fittings):
                fittings.append((said, min(tops, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))))
        if (text in ("COOKTOP", "HOTPLATE", "HOTPLATES") or text in ("C/TOP", "CTOP", "HOB")) and not any(k == "cooktop" and math.dist((x, y), ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)) * mm < 1500.0 for k, b in fittings):
            fittings.append(("cooktop", (x - 250.0 / mm, y - 200.0 / mm, x + 250.0 / mm, y + 200.0 / mm)))
        if text in ("ISLAND", "BREAKFAST", "SERVERY"):
            tops = [s["b"] for s in shapes if ISLAND_DEPTH_MM[0] <= s["short"] <= ISLAND_DEPTH_MM[1] and 1100.0 <= s["long"] <= 4500.0 and s["fills"] >= 0.97 and s["poly"].contains(Point(x, y))]
            if tops and KITCHEN_RE.search(plan.room_at(x, y)):
                fittings.append(("top", max(tops, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))))
    benches: list[dict[str, Any]] = []
    what_bowl = _bowls_by_their_company(shapes, plan, pans, mm)
    # no benchtop runs over a fridge, a full-height pantry or an oven tower
    plan.taken = [*taken, *(box(*t["b"]) for t in toilets), *(box(*m["b"]) for m in marked if m["kind"] in TALL)]
    for what, b in fittings:
        b = plan.this_side_of_the_wall(b) if what == "cooktop" else b
        x, y = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
        room, bench = plan.room_at(x, y), plan.bench_round(b) if what != "top" else None
        if what == "top":
            up = (b[3] - b[1]) > (b[2] - b[0])
            bench = {"b": b, "back": None, "upright": up, "long": max(b[2] - b[0], b[3] - b[1]) * mm, "deep": min(b[2] - b[0], b[3] - b[1]) * mm, "room": room}
        if bench and bench["back"]:             # a bench belongs to the room before it, not the one behind its wall
            room = bench["room"] or room
        if bench and not bench["back"] and (WET_RE.search(room) or LAUNDRY_RE.search(room) or _no_bench(room)):
            bench = plan.bench_round(b, standing=False)
            room = (bench or {}).get("room") or room
        wet, laundry = bool(WET_RE.search(room)), bool(LAUNDRY_RE.search(room))
        if what == "bowl" and not wet and not laundry and b not in drainers:
            it_is = what_bowl(room, x, y)
            if it_is == "pan":
                continue
            wet, laundry = it_is == "basin", bool(bench) and (it_is == "laundry" or it_is == "tub" and not any(k == "cooktop" for k, _c in fittings))
            if (wet or laundry) and bench and not bench["back"]:
                bench = plan.bench_round(b, standing=False)
        if what == "bowl" and max(b[2] - b[0], b[3] - b[1]) * mm < 300.0:
            continue                                               # a shower's rose or a floor waste in its box
        if what == "bowl" and b not in drainers and room and not (wet or laundry or KITCHEN_RE.search(room)):
            continue
        if not room or _no_bench(room) or (what == "cooktop" and wet):
            continue
        if bench is None and not wet and not laundry:
            bench = next((o for o in benches if not o["back"] and box(*o["b"]).contains(box(*b))), None)
            if bench is None and b in drainers:                     # the top drawn round a whole sink, out from a wall or between two cupboards
                bench = _top_round(b, plan, room, mm)
        if bench is None:
            if what == "cooktop" or not (wet or laundry):
                continue
            # a basin or tub standing by itself: its own size, against the nearest wall
            sides = {"north": (x, b[1], (0, -1)), "south": (x, b[3], (0, 1)), "west": (b[0], y, (-1, 0)), "east": (b[2], y, (1, 0))}
            step = next(((s, r) for r in range(0, 320, 20) for s, (px, py, way) in sides.items()
                         if plan.wall_behind(px + way[0] * r / mm, py + way[1] * r / mm, way)), None)
            if step is None:
                continue
            side, r = step
            g = list(b)
            g[{"north": 1, "south": 3, "west": 0, "east": 2}[side]] += {"north": -1, "south": 1, "west": -1, "east": 1}[side] * r / mm
            up = side in ("west", "east")
            long, deep = ((g[3] - g[1]) * mm, (g[2] - g[0]) * mm) if up else ((g[2] - g[0]) * mm, (g[3] - g[1]) * mm)
            bench = {"b": tuple(g), "back": side, "upright": up, "long": max(450.0, long + 80.0), "deep": max(400.0, deep + 40.0)}
        same = next((o for o in benches if box(*o["b"]).buffer(-30.0 / mm).intersects(box(*bench["b"]).buffer(-30.0 / mm))), None)
        if same is None:
            same = dict(bench, room=room, wet=wet, laundry=laundry, on=[])
            benches.append(same)
        elif what != "top" and bench["back"] == same["back"] and bench["back"] and abs(bench["deep"] - same["deep"]) <= 120.0 and bench["long"] > same["long"] and box(*bench["b"]).buffer(220.0 / mm).contains(box(*same["b"])):
            same.update({k: bench[k] for k in ("b", "long", "deep")})          # seen whole from the sink, where a narrow hob's own edges cut it short
        same["on"].append((what, b))
    benches += _plain_benches(words, plan, benches, mm)
    plan.carried_round_corners(benches)
    # an island with nothing but its outline: it stands square before the cooktop or the sink, a step away
    for o in [o for o in benches if o["back"] and not (o["wet"] or o["laundry"])]:
        if any(not q["back"] and q["room"] == o["room"] for q in benches):
            continue
        i = 0 if o["upright"] else 1
        ahead = 1 if o["back"] in ("west", "north") else -1
        front = o["b"][i + 2] if ahead > 0 else o["b"][i]
        best = None
        for b in plan.long_tops(o["upright"]):
            away = (b[i] - front if ahead > 0 else front - b[i + 2]) * mm
            beside = (min(b[3 - i], o["b"][3 - i]) - max(b[1 - i], o["b"][1 - i])) * mm
            if 750.0 <= away <= 1700.0 and beside >= 0.6 * (b[3 - i] - b[1 - i]) * mm and plan.room_at((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0) == o["room"] and plan.stands_free(b):
                best = max(best or b, b, key=lambda v: (v[2] - v[0]) * (v[3] - v[1]))
        if not best and pictured:               # its seats or its overhang cross the line, but the outline itself is whole
            best = next((q["b"] for q in sorted(plan.outlines, key=lambda q: -q["poly"].area) if q["short"] >= 550.0 and (q["h"] > q["w"]) == o["upright"]
                         and 750.0 <= ((q["b"][i] - front) if ahead > 0 else (front - q["b"][i + 2])) * mm <= 1700.0
                         and plan.room_at(*q["poly"].centroid.coords[0]) == o["room"]), None)
        bowl = None
        for b in plan.long_tops(o["upright"], 1600.0) if not best else ():             # a wide one, with the square of its sink in it
            held = _merge([t["b"] for t in shapes if 400.0 <= t["short"] <= 560.0 and t["long"] <= 1000.0 and t["fills"] >= 0.97 and box(*b).buffer(-20.0 / mm).contains(box(*t["b"]))], 0.0)
            if len(held) == 1 and 750.0 <= ((b[i] - front) if ahead > 0 else (front - b[i + 2])) * mm <= 1900.0 and plan.room_at((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0) == o["room"] and plan.stands_free(b):
                best, bowl = b, held[0]
                break
        if best:
            up = o["upright"]
            benches.append({"b": best, "back": None, "upright": up, "long": max(best[2] - best[0], best[3] - best[1]) * mm, "deep": min(best[2] - best[0], best[3] - best[1]) * mm,
                            "room": o["room"], "wet": False, "laundry": False, "on": [("bowl", bowl)] if bowl else []})
    for k, o in enumerate(benches):
        turn = _turn(o["back"]) if o["back"] else (1 if o["upright"] else 0)
        if o["wet"]:
            kind, item, high = "vanity", "cabinets-double-vanity-1200-mm-polar-white" if len(o["on"]) > 1 else "cabinets-vanity-900-mm-polar-white", 0.84
        elif o["laundry"]:
            kind, item, high = "laundry_cabinet", "cabinets-base-cabinet-600-mm-polar-white", 0.90
        elif o["back"]:
            kind, item, high = "kitchen_bench", "cabinets-drawer-base-cabinet-900-mm-polar-white", 0.90
        else:
            kind, item, high = "kitchen_island", "cabinets-kitchen-island-2100-mm-polar-white", 0.90
            cook = next((q for q in benches if q["back"] and any(w == "cooktop" for w, _b in q["on"]) and q["upright"] == o["upright"]), None)
            if cook:                        # its drawers face the cook
                i = 0 if o["upright"] else 1
                turn += 2 if (cook["b"][i] > o["b"][i]) else 0
                turn = (turn + 2) % 4
        put(kind, item, o["room"], o["b"], wide=o["long"], deep=o["deep"], high=high, turn=turn, back=o["back"], bench=k)
        o["turn"] = turn
        if o["wet"]:
            continue
        for what, b in o["on"]:
            if what == "top":
                continue
            w, h = (b[2] - b[0]) * mm, (b[3] - b[1]) * mm
            if what == "cooktop":
                put("cooktop", "cabinets-induction-cooktop-600-mm-matte-black", o["room"], b, wide=min(max(w, h), 900.0), deep=min(w, h, 550.0), high=0.045, turn=turn, host_kind=kind, bench=k)
            else:
                double = max(w, h) >= 560.0 and not o["laundry"]
                put("kitchen_sink", f"bathroom-{'double' if double else 'single'}-bowl-kitchen-sink-white", o["room"], b, wide=760.0 if double else 450.0, deep=390.0, high=0.085, turn=turn,
                    host_kind=kind, bench=k)
    for m in _overheads(benches, strokes, words, plan, mm):
        put("overhead_cupboard", "cabinets-overhead-cupboard-600-mm-polar-white", m["room"], m["b"], wide=m["long"], deep=m["deep"], high=0.72, turn=m["turn"], back=m["back"])
    for m in marked:
        b, item = m["b"], MARKED[m["kind"]][0]
        high = (MARKED[m["kind"]][2] or (0, 0, 2.1))[2]
        x, y = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
        under = max(benches, key=lambda o: box(*o["b"]).intersection(box(*b)).area, default=None)
        if under and box(*under["b"]).intersection(box(*b)).area >= 0.5 * box(*b).area:
            if m["kind"] in TALL:
                continue                        # the bench could not be stopped at it: one or the other, never both
            # under the benchtop: only its front shows
            up, q, turn = under["upright"], under["b"], int(under["turn"]) % 4
            thin = 50.0 / mm
            face = {0: (b[0], q[3] - 0.6 * thin, b[2], q[3] + 0.4 * thin), 1: (q[2] - 0.6 * thin, b[1], q[2] + 0.4 * thin, b[3]),
                    2: (b[0], q[1] - 0.4 * thin, b[2], q[1] + 0.6 * thin), 3: (q[0] - 0.4 * thin, b[1], q[0] + 0.6 * thin, b[3])}[turn]
            put(m["kind"], item, m["room"], face, wide=((face[3] - face[1]) if up else (face[2] - face[0])) * mm, deep=50.0, high=0.85, turn=turn, under_bench=True)
            continue
        sides = {"north": (x, b[1], (0, -1)), "south": (x, b[3], (0, 1)), "west": (b[0], y, (-1, 0)), "east": (b[2], y, (1, 0))}
        beside = next((o["back"] for o in benches if o["back"] and box(*o["b"]).distance(box(*b)) * mm <= 120.0 and any(
            plan.wall_behind(sides[o["back"]][0] + sides[o["back"]][2][0] * r / mm, sides[o["back"]][1] + sides[o["back"]][2][1] * r / mm, sides[o["back"]][2]) for r in (0, 60, 120))), None)
        back = beside or next((s for r in range(0, 260, 20) for s, (px, py, way) in sides.items() if plan.wall_behind(px + way[0] * r / mm, py + way[1] * r / mm, way)), None)
        if back is None:
            continue
        up = back in ("west", "east")
        put(m["kind"], item, m["room"], b, wide=((b[3] - b[1]) if up else (b[2] - b[0])) * mm, deep=((b[2] - b[0]) if up else (b[3] - b[1])) * mm, high=high, turn=_turn(back), back=back)
    return out
