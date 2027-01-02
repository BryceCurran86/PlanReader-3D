"""Kitchens and bathrooms in rooms that stand at an angle on the sheet.

The sheet is turned until those rooms are square to it, the same fittings reader is run, and what it finds is turned back. Each fitting then
carries the angle of its room and its box in the turned sheet, so that it is measured exactly as one in a square room is.
"""
from __future__ import annotations

import math
from typing import Any, Callable, Mapping, Sequence

LEAST_ANGLE_DEG = 2.0
SAME_ANGLE_DEG = 1.5
MOST_OF_ITS_WALLS = 0.55
ROUND_THE_ROOMS_MM = 900.0


def room_angle(ring: Sequence[Sequence[float]]) -> float:
    """How far a room is turned from square to the sheet, within 45 degrees either way; nought when its walls have no one direction."""
    sides = []
    for a, b in zip(ring, [*ring[1:], ring[0]]):
        long = math.dist(a[:2], b[:2])
        if long > 1e-6:
            sides.append((math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 90.0, long))
    whole = sum(n for _d, n in sides)
    off = lambda a, b: (a - b + 45.0) % 90.0 - 45.0
    best, share = 0.0, 0.0
    for d, _n in sides:
        near = [(off(o, d), n) for o, n in sides if abs(off(o, d)) <= SAME_ANGLE_DEG]
        if sum(n for _o, n in near) > share:
            share = sum(n for _o, n in near)
            best = d + sum(o * n for o, n in near) / share
    if not whole or share < MOST_OF_ITS_WALLS * whole:
        return 0.0
    best = (best + 45.0) % 90.0 - 45.0
    return best if abs(best) >= LEAST_ANGLE_DEG else 0.0


def turner(deg: float) -> tuple[Callable[[float, float], tuple[float, float]], Callable[[float, float], tuple[float, float]]]:
    """(onto the turned sheet, back again)"""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return (lambda x, y: (x * c + y * s, -x * s + y * c)), (lambda u, v: (u * c - v * s, u * s + v * c))


def _box_of(points) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _corners(b) -> list[tuple[float, float]]:
    return [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])]


def turned_box(b: Sequence[float], deg: float, corners: Sequence[Sequence[float]] | None = None) -> tuple[float, float, float, float]:
    """A box on the sheet, or its true four corners, as a box on the sheet turned by ``deg``."""
    onto, _back = turner(deg)
    return _box_of([onto(float(p[0]), float(p[1])) for p in corners or _corners(b)])


def fittings_at_every_angle(regions: Sequence[Mapping[str, Any]], drawings: Sequence[Mapping[str, Any]], walls: Sequence[Any], words: Sequence[Sequence[Any]],
                            mm_per_pt: float, read: Callable[..., list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """``read(drawings, regions, walls, words, square)`` is the reader for square rooms."""
    from pb_residential_angled_walls import _turned

    square, groups = [], []
    for r in regions or ():
        ring = r.get("polygon_pdf_pts") or ()
        deg = room_angle(ring) if len(ring) >= 3 else 0.0
        if not deg:
            square.append(r)
            continue
        here = next((g for g in groups if abs((g["deg"] - deg + 45.0) % 90.0 - 45.0) <= SAME_ANGLE_DEG), None)
        if here is None:
            groups.append({"deg": deg, "rooms": [r], "most": float(r.get("area_m2") or 0.0)})
        else:
            here["rooms"].append(r)
            if float(r.get("area_m2") or 0.0) > here["most"]:          # the biggest room gives the direction best
                here["deg"], here["most"] = deg, float(r.get("area_m2") or 0.0)
    out = read(drawings, square, walls, words, True) if square else []
    for g in groups:
        onto, back = turner(g["deg"])
        x0, y0, x1, y1 = _box_of([p for r in g["rooms"] for p in r["polygon_pdf_pts"]])
        off = ROUND_THE_ROOMS_MM / mm_per_pt
        near = [d for d in drawings if d.get("rect") is not None and d["rect"][0] <= x1 + off and d["rect"][2] >= x0 - off
                and d["rect"][1] <= y1 + off and d["rect"][3] >= y0 - off]
        rooms = [{**r, "polygon_pdf_pts": [list(onto(float(p[0]), float(p[1]))) for p in r["polygon_pdf_pts"]]} for r in g["rooms"]]

        def word(w):
            x, y = onto((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)
            hw, hh = (float(w[2]) - float(w[0])) / 2, (float(w[3]) - float(w[1])) / 2
            return (x - hw, y - hh, x + hw, y + hh, *tuple(w)[4:])

        for f in read(_turned(near, onto), rooms, [(onto(*a[:2]), onto(*b[:2]), *more) for a, b, *more in walls or () if a and b], [word(w) for w in words or ()], False):
            b = f["bounds_pt"]
            cx, cy = back(float(f["cx_pt"]), float(f["cy_pt"]))
            corners = [back(*p) for p in _corners(b)]
            out.append({**f, "angle_deg": round(g["deg"], 2), "square_bounds_pt": tuple(b), "cx_pt": round(cx, 2), "cy_pt": round(cy, 2),
                        "corners_pt": [[round(v, 2) for v in p] for p in corners], "bounds_pt": tuple(round(v, 2) for v in _box_of(corners))})
    return _benches_numbered_apart(out)


def _benches_numbered_apart(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each reading numbers its benches from the start, and a sink names its bench by that number."""
    seen: dict[Any, int] = {}
    for f in rows:
        if f.get("bench") is not None and any(r.get("angle_deg") for r in rows):
            f["bench"] = seen.setdefault((f.get("angle_deg"), f["bench"]), len(seen))
    return rows


__all__ = ["fittings_at_every_angle", "room_angle", "turned_box", "turner"]
