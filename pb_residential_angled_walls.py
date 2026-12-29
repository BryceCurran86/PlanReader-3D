"""Openings in walls that are neither level nor upright on the sheet (CL07/CL16).

The sheet is turned until those walls are square to it, the same opening reader is run, and what it finds is turned back.
Nothing here measures differently from the square walls.
"""
from __future__ import annotations

import math
from typing import Any, Callable, Mapping, Sequence

MIN_WALL_LENGTH_MM = 700.0
MIN_FAMILY_MM = 2400.0                # total of paired wall faces in one direction
FACE_APART_MM = (70.0, 400.0)
SAME_DIRECTION_DEG = 0.35
MAX_FAMILIES = 10
JAMB_TOUCH_MM = 45.0
SHORTEST_STUB_MM = 200.0
STUB_REACH_MM = 2000.0


def _lines(drawings, least_pt: float, weight: float):
    for d in drawings:
        if float(d.get("width") or 0.0) < weight or d.get("color") is None or sum(tuple(d["color"])[:3]) > 1.2:
            continue
        for item in d.get("items") or ():
            if item[0] == "l":
                (ax, ay), (bx, by) = (float(item[1][0]), float(item[1][1])), (float(item[2][0]), float(item[2][1]))
                if math.hypot(bx - ax, by - ay) >= least_pt:
                    yield ax, ay, bx, by


HATCH_LINES = 6
HATCH_APART_MM = 600.0


def _without_hatching(lines, mm_per_pt: float) -> list[tuple[float, float, float, float]]:
    """A wall has two faces. A line with others beside it, all the same distance on from one another, is hatching, tiling or stair treads."""
    from bisect import bisect_left

    groups: dict[int, list] = {}
    for n, (ax, ay, bx, by) in enumerate(lines):
        groups.setdefault(round(math.degrees(math.atan2(by - ay, bx - ax)) % 180.0) % 180, []).append(n)
    far, hatched = HATCH_APART_MM / mm_per_pt, set()
    for deg, members in groups.items():
        if len(members) < HATCH_LINES:
            continue
        ax, ay, bx, by = lines[members[0]]
        long = math.hypot(bx - ax, by - ay)
        c, s = (bx - ax) / long, (by - ay) / long
        rows = sorted((-(p[0] + p[2]) / 2 * s + (p[1] + p[3]) / 2 * c, *sorted((p[0] * c + p[1] * s, p[2] * c + p[3] * s)), n)
                      for n in members for p in (lines[n],))
        levels = [r[0] for r in rows]

        def beside(level, lo, hi, slack):
            k = bisect_left(levels, level - slack)
            while k < len(rows) and rows[k][0] <= level + slack:
                if min(rows[k][2], hi) > max(rows[k][1], lo):
                    return rows[k]
                k += 1
            return None

        for k, (v, lo, hi, n) in enumerate(rows):
            if n in hatched:
                continue
            steps = []
            for r in rows[k + 1:]:
                if r[0] - v > far or len(steps) >= 4:
                    break
                if r[0] - v > 0.3 and min(r[2], hi) > max(r[1], lo) and not any(abs(r[0] - v - d) <= 0.1 for d in steps):
                    steps.append(r[0] - v)
            for d in steps:
                run, at = [(v, lo, hi, n)], (v, lo, hi, n)
                while (r := beside(at[0] + d, at[1], at[2], min(0.12, 0.08 * d))) is not None:
                    run.append(r)
                    at = r
                if len(run) >= HATCH_LINES:
                    hatched.update(r[3] for r in run)
                    break
    return [line for n, line in enumerate(lines) if n not in hatched]


def wall_directions(drawings, *, mm_per_pt: float, weight: float) -> list[float]:
    """Directions, in degrees from square (0 to 90, not 0), in which wall faces are drawn in pairs a wall apart."""
    return [key for key, _boxes in _paired_faces(drawings, mm_per_pt=mm_per_pt, weight=weight)]


def stub_walls_as_lines(drawings, *, mm_per_pt: float, weight: float):
    """The same drawings, with short walls drawn as one closed four-cornered shape given as the four lines round it.

    Only on a sheet with angled walls, where a stub between an angled wall and a square one is drawn so."""
    if not wall_directions(drawings, mm_per_pt=mm_per_pt, weight=weight):
        return drawings

    def askew(q):
        c = [q[k] for k in (0, 1, 3, 2)]
        return any(min(abs(a[0] - b[0]), abs(a[1] - b[1])) > 0.3 for a, b in zip(c, [*c[1:], c[0]]))

    ends = [p for q in angled_lines(drawings, mm_per_pt=mm_per_pt, weight=weight) for p in ((q[0], q[1]), (q[2], q[3]))]
    near = STUB_REACH_MM / mm_per_pt

    def by_its_edge(d, q):
        if askew(q):
            return True
        # a square one is read as the solid shape it is, unless an angled wall ends beside it
        x0, x1, y0, y1 = min(p[0] for p in q), max(p[0] for p in q), min(p[1] for p in q), max(p[1] for p in q)
        return d.get("fill") is None and max(x1 - x0, y1 - y0) * mm_per_pt >= SHORTEST_STUB_MM and any(x0 - near <= x <= x1 + near and y0 - near <= y <= y1 + near for x, y in ends)

    out = []
    for d in drawings:
        items = d.get("items") or ()
        if float(d.get("width") or 0.0) >= weight and d.get("color") is not None and any(i[0] == "qu" and by_its_edge(d, i[1]) for i in items):
            lines = []
            for i in items:
                q = [i[1][k] for k in (0, 1, 3, 2)] if i[0] == "qu" and by_its_edge(d, i[1]) else None      # its corners as they come
                lines += [("l", q[k], q[(k + 1) % 4]) for k in range(4)] if q else [i]
            d = {**d, "items": lines}
        out.append(d)
    return out


NEXT_TO_THE_HOUSE_MM = 1000.0


def box_with_angled_walls(box, drawings, *, mm_per_pt: float, weight: float) -> tuple[float, float, float, float]:
    """The part of the sheet to read, stretched over a wing whose walls stand at an angle, when it adjoins the walls already in it."""
    x0, y0, x1, y1 = box
    walls = [b for _key, boxes in _paired_faces(drawings, mm_per_pt=mm_per_pt, weight=weight) for b in boxes]
    near = NEXT_TO_THE_HOUSE_MM / mm_per_pt
    while True:
        reached = [b for b in walls if b[0] <= x1 + near and b[2] >= x0 - near and b[1] <= y1 + near and b[3] >= y0 - near]
        if not reached:
            break
        walls = [b for b in walls if b not in reached]
        x0, y0 = min(x0, *(b[0] - 5.0 for b in reached)), min(y0, *(b[1] - 5.0 for b in reached))
        x1, y1 = max(x1, *(b[2] + 5.0 for b in reached)), max(y1, *(b[3] + 5.0 for b in reached))
    return x0, y0, x1, y1


def _paired_faces(drawings, *, mm_per_pt: float, weight: float) -> list[tuple[float, list[tuple[float, float, float, float]]]]:
    """Each direction walls are drawn in, longest first, with the box round every pair of faces a wall apart."""
    families: dict[float, list] = {}
    for ax, ay, bx, by in _without_hatching(list(_lines(drawings, MIN_WALL_LENGTH_MM / mm_per_pt, weight)), mm_per_pt):
        deg = math.degrees(math.atan2(by - ay, bx - ax)) % 180.0
        if min(deg % 90.0, 90.0 - deg % 90.0) <= SAME_DIRECTION_DEG:
            continue
        key = next((k for k in families if abs(k - deg % 90.0) <= SAME_DIRECTION_DEG), deg % 90.0)
        families.setdefault(key, []).append((ax, ay, bx, by, deg))
    found = []
    for key, rows in families.items():
        paired, boxes = 0.0, []
        for quarter in (0, 1):
            t = math.radians(key + 90.0 * quarter)
            c, s = math.cos(t), math.sin(t)
            runs = []
            for ax, ay, bx, by, deg in rows:
                if abs((deg - key - 90.0 * quarter + 90.0) % 180.0 - 90.0) <= 2 * SAME_DIRECTION_DEG:
                    u0, u1 = sorted((ax * c + ay * s, bx * c + by * s))
                    runs.append((-ax * s + ay * c, u0, u1))
            runs.sort()
            for i, (v, lo, hi) in enumerate(runs):
                best = 0.0
                for v2, lo2, hi2 in runs[i + 1:]:
                    if (v2 - v) * mm_per_pt > FACE_APART_MM[1]:
                        break
                    if (v2 - v) * mm_per_pt >= FACE_APART_MM[0]:
                        best = max(best, min(hi, hi2) - max(lo, lo2))
                paired += max(0.0, best) * mm_per_pt
                if best * mm_per_pt >= MIN_WALL_LENGTH_MM:
                    ends = [(u * c - v * s, u * s + v * c) for u in (lo, hi)]
                    boxes.append((min(p[0] for p in ends), min(p[1] for p in ends), max(p[0] for p in ends), max(p[1] for p in ends)))
        if paired >= MIN_FAMILY_MM:
            found.append((paired, key, boxes))
    return [(key, boxes) for _p, key, boxes in sorted(found, reverse=True)[:MAX_FAMILIES]]


SHORTEST_FACE_MM = 60.0
REACH_PT = 0.6
JAMB_REACH_MM = 60.0


def _faces_of_walls(lines, mm_per_pt: float) -> list[tuple[float, float, float, float]]:
    """The lines with another beside them a wall's thickness away, and the short ones that close such a pair. A screen, a roof line or a dashed
    line over is no wall."""
    import numpy as np

    if not lines:
        return []
    q = np.asarray(lines, dtype=float)
    d = q[:, 2:] - q[:, :2]
    long = np.hypot(d[:, 0], d[:, 1])
    u = d / long[:, None]
    mid = (q[:, :2] + q[:, 2:]) / 2
    kept = np.zeros(len(q), dtype=bool)
    for i in range(len(q)):
        same = np.abs(u[:, 0] * u[i, 1] - u[:, 1] * u[i, 0]) <= math.sin(math.radians(SAME_DIRECTION_DEG))
        r = mid - mid[i]
        off = np.abs(-r[:, 0] * u[i, 1] + r[:, 1] * u[i, 0]) * mm_per_pt
        along = np.abs(r @ u[i])
        meet = (long + long[i]) / 2 - along
        kept[i] = bool(np.any(same & (off >= FACE_APART_MM[0]) & (off <= FACE_APART_MM[1]) & (meet >= 0.5 * np.minimum(long, long[i])) & (long >= 0.2 * long[i])))
    ends = np.vstack([q[kept, :2], q[kept, 2:]]) if kept.any() else np.empty((0, 2))
    near = JAMB_TOUCH_MM / mm_per_pt
    for i in np.flatnonzero(~kept & (long * mm_per_pt <= FACE_APART_MM[1])):
        if len(ends) and all(np.min(np.hypot(*(ends - e).T)) <= near for e in (q[i, :2], q[i, 2:])):
            kept[i] = True
    return [line for line, k in zip(lines, _with_corner_pieces(q, long, kept, mm_per_pt)) if k]


CORNER_PIECE_MM = 1500.0


def _with_corner_pieces(q, long, kept, mm_per_pt: float):
    """A return or a jamb drawn in two or three parts: short pieces joined end to end that lead from one wall face to another."""
    from shapely.geometry import LineString, MultiLineString, Point
    from shapely.strtree import STRtree

    loose = [int(i) for i in range(len(q)) if not kept[i] and long[i] * mm_per_pt <= CORNER_PIECE_MM]
    if not loose or not kept.any():
        return kept
    near = JAMB_TOUCH_MM / mm_per_pt
    faces = MultiLineString([[(a, b), (c, d)] for a, b, c, d in q[kept]])
    pieces = [LineString([(q[i][0], q[i][1]), (q[i][2], q[i][3])]) for i in loose]
    tree, group = STRtree(pieces), list(range(len(loose)))

    def root(k):
        while group[k] != k:
            k = group[k]
        return k

    for k, piece in enumerate(pieces):
        for e in (Point(piece.coords[0]), Point(piece.coords[-1])):
            for m in tree.query(e.buffer(near)):
                if m != k and min(e.distance(Point(c)) for c in pieces[m].coords) <= near:
                    group[root(k)] = root(int(m))
    chains: dict[int, list[int]] = {}
    for k in range(len(loose)):
        chains.setdefault(root(k), []).append(k)
    kept = kept.copy()
    for chain in chains.values():
        touching = [e for k in chain for c in pieces[k].coords if (e := Point(c)).distance(faces) <= near]
        if sum(pieces[k].length for k in chain) * mm_per_pt <= CORNER_PIECE_MM and any(a.distance(b) > 2 * near for a in touching for b in touching):
            for k in chain:
                kept[loose[k]] = True
    return kept


def angled_lines(drawings, *, mm_per_pt: float, weight: float, directions=None) -> list[tuple[float, float, float, float]]:
    """The wall faces drawn in the directions angled walls run in."""
    directions = wall_directions(drawings, mm_per_pt=mm_per_pt, weight=weight) if directions is None else directions
    if not directions:
        return []
    lying = []
    for ax, ay, bx, by in _without_hatching(list(_lines(drawings, SHORTEST_FACE_MM / mm_per_pt, weight)), mm_per_pt):
        deg = math.degrees(math.atan2(by - ay, bx - ax)) % 90.0
        if min(deg, 90.0 - deg) > SAME_DIRECTION_DEG and any(abs(deg - d) <= 2 * SAME_DIRECTION_DEG for d in directions):
            lying.append((ax, ay, bx, by))
    return _faces_of_walls(lying, mm_per_pt)


def angled_faces(drawings, openings, *, mm_per_pt: float, weight: float, region_of_interest=None) -> list[Any]:
    """The wall faces drawn in the directions angled walls run in, and the sides of the openings in them that carry them on."""
    from shapely.geometry import LineString

    directions = wall_directions(drawings, mm_per_pt=mm_per_pt, weight=weight)
    if not directions:
        return []

    def drawn_on(a, b, reach=REACH_PT):
        long = math.hypot(b[0] - a[0], b[1] - a[1])
        ux, uy = (b[0] - a[0]) / long * reach, (b[1] - a[1]) / long * reach
        return LineString([(a[0] - ux, a[1] - uy), (b[0] + ux, b[1] + uy)])

    out, roi = [], region_of_interest
    for ax, ay, bx, by in angled_lines(drawings, mm_per_pt=mm_per_pt, weight=weight, directions=directions):
        if roi is None or roi[0] <= (ax + bx) / 2 <= roi[2] and roi[1] <= (ay + by) / 2 <= roi[3]:
            out.append(drawn_on((ax, ay), (bx, by), JAMB_REACH_MM / mm_per_pt))
    for o in openings or ():
        q = o.get("corners_pdf_pts") if o.get("axis") == "angled" else None
        if q and len(q) == 4:
            # the two sides along the wall
            sides = ((q[0], q[1]), (q[3], q[2])) if math.dist(q[0], q[1]) >= math.dist(q[1], q[2]) else ((q[1], q[2]), (q[0], q[3]))
            out += [drawn_on(a, b, JAMB_REACH_MM / mm_per_pt) for a, b in sides if math.dist(a, b) > 0]
            # the wall ends at each jamb: a line across it meets the faces of the wall, which can stand proud of the door
            out += [drawn_on(sides[0][i], sides[1][i], JAMB_REACH_MM / mm_per_pt) for i in (0, 1) if math.dist(sides[0][i], sides[1][i]) > 0]
    return out


def _turned(drawings, turn: Callable[[float, float], tuple[float, float]]):
    out = []
    for d in drawings:
        items = []
        for item in d.get("items") or ():
            if item[0] in ("l", "c"):
                items.append((item[0], *(turn(float(p[0]), float(p[1])) for p in item[1:])))
            elif item[0] == "re":
                x0, y0, x1, y1 = (float(v) for v in tuple(item[1])[:4])
                q = [turn(x0, y0), turn(x1, y0), turn(x1, y1), turn(x0, y1)]
                items += [("l", q[k], q[(k + 1) % 4]) for k in range(4)]
            elif item[0] == "qu":
                q = [turn(float(p[0]), float(p[1])) for p in (item[1][0], item[1][1], item[1][3], item[1][2])]
                items += [("l", q[k], q[(k + 1) % 4]) for k in range(4)]
        xs = [p[0] for i in items for p in i[1:]]
        ys = [p[1] for i in items for p in i[1:]]
        out.append({**d, "items": items, "rect": (min(xs), min(ys), max(xs), max(ys)) if xs else d.get("rect")})
    return out


def angled_wall_openings(
    drawings: Sequence[Mapping[str, Any]], *, mm_per_pt: float, weight: float, words=(), tag_words=(),
    region_of_interest=None, taken=(), read: Callable[..., Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Openings in angled walls, with their true four corners. ``read`` is the square-wall opening reader."""
    out: list[dict[str, Any]] = []
    for deg in wall_directions(drawings, mm_per_pt=mm_per_pt, weight=weight):
        t = math.radians(deg)
        c, s = math.cos(t), math.sin(t)

        def turn(x, y, c=c, s=s):
            return x * c + y * s, -x * s + y * c

        def back(u, v, c=c, s=s):
            return u * c - v * s, u * s + v * c

        def turn_word(w):
            x, y = turn((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)
            hw, hh = (float(w[2]) - float(w[0])) / 2, (float(w[3]) - float(w[1])) / 2
            return (x - hw, y - hh, x + hw, y + hh, *tuple(w)[4:])

        found = read(_turned(drawings, turn), mm_per_pt=mm_per_pt, words=[turn_word(w) for w in words],
                     tag_words=[turn_word(w) for w in tag_words], include_open_passages=False)
        for o in found.get("openings") or ():
            x0, y0, x1, y1 = o["bounds_pdf_pts"]
            corners = [back(x0, y0), back(x1, y0), back(x1, y1), back(x0, y1)]
            cx, cy = sum(p[0] for p in corners) / 4, sum(p[1] for p in corners) / 4
            if region_of_interest and not (region_of_interest[0] <= cx <= region_of_interest[2] and region_of_interest[1] <= cy <= region_of_interest[3]):
                continue
            box = [min(p[0] for p in corners), min(p[1] for p in corners), max(p[0] for p in corners), max(p[1] for p in corners)]
            if any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in [*taken, *(r["bounds_pdf_pts"] for r in out)]):
                continue
            swing = {k: [[round(v, 3) for v in back(*p)] for p in o[k]] for k in ("hinge_pdf_pts", "closed_line_pdf_pts", "open_leaf_end_pdf_pts") if o.get(k)}
            out.append({**o, **swing, "bounds_pdf_pts": [round(v, 3) for v in box], "corners_pdf_pts": [[round(v, 3) for v in p] for p in corners],
                        "wall_angle_deg": round(deg if o.get("axis") == "horizontal" else deg + 90.0, 2), "axis": "angled"})
    return out
