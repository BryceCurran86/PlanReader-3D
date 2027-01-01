"""The outside wall carried out to the brick drawn round its frame.

A brick veneer wall is drawn as a frame, a gap and a skin of hatched brick. When the trace settles on the frame, the
building reads one wall short on that side. The skin is recognised by its own drawing only: a line along the wall a brick
and a cavity further out, with hatching slanted between the frame and it. Nothing moves on a line alone.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from shapely.geometry import Polygon

NEAREST_MM, FURTHEST_MM = 90.0, 340.0      # a skin of brick alone, and one with a wide cavity
SHORTEST_SIDE_MM = 600.0
ALONG = 0.45                               # of the side; windows and doors break the brick
HATCH_PER_M = 2.0
FEWEST_HATCHES = 3
SAME_MM = 30.0


def _strokes(drawings):
    for d in drawings or ():
        if d.get("color") is None and d.get("type") == "s":
            continue
        for it in d.get("items") or ():
            if it[0] == "l":
                yield it[1][0], it[1][1], it[2][0], it[2][1]
            elif it[0] == "re":
                r = it[1]
                yield from ((r.x0, r.y0, r.x1, r.y0), (r.x0, r.y1, r.x1, r.y1), (r.x0, r.y0, r.x0, r.y1), (r.x1, r.y0, r.x1, r.y1))


def _covered(runs, lo: float, hi: float) -> tuple[float, float, float]:
    """(length covered, first, last) of ``runs`` inside lo to hi."""
    total, first, last = 0.0, hi, lo
    at = lo
    for a, b in sorted(runs):
        a, b = max(a, at), min(b, hi)
        if b > a:
            total, at = total + b - a, b
            first, last = min(first, a), max(last, b)
    return total, first, last


def brick_outside(ring: Sequence[Sequence[float]], drawings, *, mm_per_pt: float) -> list[float]:
    """How far out the drawn brick stands, in points, on each side of ``ring``; 0 where none is drawn."""
    per = 1.0 / mm_per_pt
    shape = Polygon(ring)
    strokes = list(_strokes(drawings))
    out = []
    for (ax, ay), (bx, by) in zip(ring, ring[1:]):
        k = 0 if abs(ax - bx) < 0.2 else 1 if abs(ay - by) < 0.2 else None       # the axis the side is square to
        length = math.hypot(bx - ax, by - ay)
        if k is None or length < SHORTEST_SIDE_MM * per:
            out.append(0.0)
            continue
        at = (ax, ay)[k]
        lo, hi = sorted(((ax, ay)[1 - k], (bx, by)[1 - k]))
        mid = [(ax + bx) / 2, (ay + by) / 2]
        mid[k] += 0.5
        from shapely.geometry import Point
        way = -1.0 if shape.contains(Point(mid)) else 1.0
        near, far = NEAREST_MM * per, FURTHEST_MM * per
        lines: dict[float, list[tuple[float, float]]] = {}
        slanted: list[tuple[float, float, float]] = []                           # (along, nearest, furthest)
        for x0, y0, x1, y1 in strokes:
            p, q = (x0, y0), (x1, y1)
            u, v = (p[k] - at) * way, (q[k] - at) * way
            s, t = p[1 - k], q[1 - k]
            if max(s, t) < lo - far or min(s, t) > hi + far or max(u, v) < -1.0 or min(u, v) > far + 1.0:
                continue
            if abs(u - v) < 0.2 and abs(s - t) > 2.0:
                if near <= u <= far:
                    lines.setdefault(round(u, 1), []).append((min(s, t), max(s, t)))
            elif abs(u - v) >= 0.4 and abs(s - t) >= 0.4 and min(u, v) >= -1.0 and max(u, v) <= far + 1.0:
                if 0.35 <= abs(u - v) / abs(s - t) <= 3.0:
                    slanted.append(((s + t) / 2, min(u, v), max(u, v)))
        best = 0.0
        for u, runs in lines.items():
            whole = [r for w, rr in lines.items() if abs(w - u) <= SAME_MM * per / 2 for r in rr]
            long, first, last = _covered(whole, lo, hi)
            if long < ALONG * length or u <= best:
                continue
            # brick hatching runs right to the outer line, and no further out
            hatch = [c for c, a, b in slanted if first - 1.0 <= c <= last + 1.0 and b <= u + 0.6 and b - a >= 40.0 * per]
            touching = [c for c, a, b in slanted if first - 1.0 <= c <= last + 1.0 and abs(b - u) <= 25.0 * per and b - a >= 40.0 * per]
            if len(touching) >= max(FEWEST_HATCHES, HATCH_PER_M * long * mm_per_pt / 1000.0) and len(hatch) >= len(touching):
                best = u
        out.append(best)
    return out


def solid_outside(ring: Sequence[Sequence[float]], drawings, *, mm_per_pt: float) -> list[float]:
    """How far out a wall painted solid stands on each side of ``ring``, where the trace settled on its inner face."""
    from shapely.geometry import Point

    from pb_residential_sized_openings import solid_strips

    shape, strips, out = Polygon(ring), solid_strips(drawings), []
    for (ax, ay), (bx, by) in zip(ring, ring[1:]):
        k = 0 if abs(ax - bx) < 0.2 else 1 if abs(ay - by) < 0.2 else None
        lo, hi = sorted(((ax, ay)[1 - k], (bx, by)[1 - k])) if k is not None else (0.0, 0.0)
        best = 0.0
        if hi - lo >= SHORTEST_SIDE_MM / mm_per_pt:
            at, mid = (ax, ay)[k], [(ax + bx) / 2, (ay + by) / 2]
            mid[k] += 0.5
            outwards = not shape.contains(Point(mid))
            runs: dict[float, list[tuple[float, float]]] = {}
            for face, back, a, b in strips[1 - k]:
                if abs((face if outwards else back) - at) <= 0.6 and SOLID_MM[0] <= (back - face) * mm_per_pt <= SOLID_MM[1]:
                    runs.setdefault(round(back - face, 1), []).append((a, b))
            best = max((t for t, r in runs.items() if _covered(r, lo, hi)[0] >= ALONG * (hi - lo)), default=0.0)
        out.append(best)
    return out


SOLID_MM = (60.0, 400.0)
WALL_MM = 3000.0               # a shorter piece of brick is a pier or a feature, not the wall


def wall_out_to_its_brick(envelope: Mapping[str, Any], drawings, sizes: Sequence[Mapping[str, Any]] = (), *, mm_per_pt: float) -> dict[str, Any]:
    """The traced outside wall with each side carried out to the brick drawn along it.

    A side the printed sizes already prove stays where it is, and so does the whole wall when the result is no longer one plain shape."""
    from pb_residential_outline_on_marks import SCALE_AGREES, outline_on_the_marks

    kept = dict(envelope)
    ring = [tuple(map(float, q[:2])) for q in kept.get("outer_ring_pdf_pts") or ()]
    if kept.get("status") != "CANDIDATE" or len(ring) < 5 or kept.get("other_outer_rings_pdf_pts") or not mm_per_pt or not Polygon(ring).is_valid:
        return kept
    far = brick_outside(ring, drawings, mm_per_pt=mm_per_pt)
    sizes = [s for s in sizes if abs(s["mm_per_pt"] / mm_per_pt - 1.0) <= SCALE_AGREES]
    proved = outline_on_the_marks(ring, sizes, mm_per_pt=mm_per_pt)
    bounds = [(min(q[k] for q in ring), max(q[k] for q in ring)) for k in (0, 1)]
    sides = list(zip(ring, ring[1:]))
    long = [math.dist(a, b) * mm_per_pt for a, b in sides]
    solid = solid_outside(ring, drawings, mm_per_pt=mm_per_pt)
    # every side on the inner face of a solid wall: the sizes printed inside face to inside face prove the room, not the building
    inner_face = all(solid) and not any(far)
    if inner_face:
        far = solid
    for n, (a, b) in enumerate(() if inner_face else sides):
        k = 0 if abs(a[0] - b[0]) < 0.2 else 1
        if far[n] and proved["hv"[k]] and min(abs(a[k] - bounds[k][0]), abs(a[k] - bounds[k][1])) < 1.0:
            far[n] = 0.0
    whole = {n for n, f in enumerate(far) if f and long[n] >= WALL_MM}
    level = lambda n: (0, round(sides[n][0][0])) if abs(sides[n][0][0] - sides[n][1][0]) < 0.2 else (1, round(sides[n][0][1]))
    lines = {level(n) for n in whole}
    move = {n: f for n, f in enumerate(far) if f and (n in whole or level(n) in lines or (n - 1) % len(far) in whole or (n + 1) % len(far) in whole)}
    if not move:
        return kept
    shape, new = Polygon(ring), []
    for n, f in move.items():
        (ax, ay), (bx, by) = sides[n]
        ux, uy = (bx - ax) / math.dist(*sides[n]), (by - ay) / math.dist(*sides[n])
        from shapely.geometry import Point
        out = (uy, -ux) if not shape.contains(Point((ax + bx) / 2 + uy * 0.5, (ay + by) / 2 - ux * 0.5)) else (-uy, ux)
        # round a corner whose other side has its own brick, the two skins meet
        back, on = move.get((n - 1) % len(far), 0.0), move.get((n + 1) % len(far), 0.0)
        s, e = (ax - ux * back, ay - uy * back), (bx + ux * on, by + uy * on)
        new.append(Polygon([s, e, (e[0] + out[0] * f, e[1] + out[1] * f), (s[0] + out[0] * f, s[1] + out[1] * f)]))
    from shapely.ops import unary_union
    grown = unary_union([shape, *new]).buffer(0.05, join_style=2).buffer(-0.05, join_style=2).simplify(0.05)
    if grown.geom_type != "Polygon" or grown.interiors:
        return kept
    now = outline_on_the_marks(list(grown.exterior.coords), sizes, mm_per_pt=mm_per_pt)
    if any(proved[k] and not now[k] for k in proved) or inner_face and not all(now.values()):
        return kept
    points = [[round(x, 3), round(y, 3)] for x, y in grown.exterior.coords]
    kept.update(outer_ring_pdf_pts=points, perimeter_m=round(grown.length * mm_per_pt / 1000.0, 3), footprint_area_m2=round(grown.area * mm_per_pt ** 2 / 1e6, 3),
                bbox_m=[round((grown.bounds[2] - grown.bounds[0]) * mm_per_pt / 1000.0, 3), round((grown.bounds[3] - grown.bounds[1]) * mm_per_pt / 1000.0, 3)],
                on_dimension_marks=now, **{"carried_out_to_the_outer_face_mm" if inner_face else "carried_out_to_brick_mm": sorted({round(f * mm_per_pt) for f in move.values()})})
    return kept
