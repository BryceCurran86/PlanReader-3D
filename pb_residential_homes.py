"""The homes side by side on one floor, and the party walls between them.

Rooms joined by a door or an open passage are one home. A group is a home of its own only when it holds a kitchen and a wet room, or the plan
prints a home's own name in it ("DWELLING B"): a house with a door that was not read must not be taken for two."""
from __future__ import annotations

import re
from typing import Any, Mapping, Optional, Sequence

LEAST_HOME_M2 = 25.0
ACROSS_A_PARTY_WALL_MM = 420.0
LEAST_PARTY_WALL_M = 2.0
BESIDE_A_HOME_MM = (150.0, 220.0)
_KITCHEN_RE = re.compile(r"\bKIT(?:CHEN(?:ETTE)?)?\b", re.IGNORECASE)
_WET_RE = re.compile(r"\b(?:BATH(?:ROOM)?|ENS(?:UITE)?|SHOWER|WET\s+ROOM)\b", re.IGNORECASE)
_HOME_NAME_RE = re.compile(r"^(?:DWELLING|UNIT|TOWNHOUSE|TH|APARTMENT|APT|VILLA|RESIDENCE)\s*([A-Z]|\d{1,3}[A-Z]?)$", re.IGNORECASE)
_COMMON_RE = re.compile(r"\b(?:LOBBY|CORRIDOR|FIRE\s+STAIR|LIFT)\b", re.IGNORECASE)


def _printed_homes(words: Sequence[Sequence[Any]]) -> list[tuple[str, float, float]]:
    lines: dict[Any, list[Any]] = {}
    for w in words or ():
        if len(w) >= 8:
            lines.setdefault(tuple(w[5:7]), []).append(w)
    out = []
    for ws in lines.values():
        if m := _HOME_NAME_RE.match(" ".join(str(w[4]) for w in sorted(ws, key=lambda w: w[7])).strip()):
            out.append((m.group(1).upper(), (min(w[0] for w in ws) + max(w[2] for w in ws)) / 2.0, (min(w[1] for w in ws) + max(w[3] for w in ws)) / 2.0))
    return out


def homes_on_this_floor(regions: Sequence[Mapping[str, Any]], openings: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]],
                        mm_per_pt: float | None, stairs: Sequence[Mapping[str, Any]] = ()) -> Optional[dict[str, Any]]:
    """{homes, home_areas_m2, party_wall_lm}; None when the floor is one home or cannot be told apart."""
    from shapely.geometry import Point, Polygon, box
    from shapely.ops import unary_union

    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE

    if not mm_per_pt:
        return None
    rooms = [(str(r.get("display_name") or ""), Polygon(r["polygon_pdf_pts"]).buffer(0)) for r in regions or ()
             if r.get("role") == "named_region" and len(r.get("polygon_pdf_pts") or ()) >= 3]
    rooms = [(n, g) for n, g in rooms if not OUTDOOR_SPACE_RE.search(n) and not _COMMON_RE.search(n)]
    parent = list(range(len(rooms)))

    def root(i: int) -> int:
        while parent[i] != i:
            i = parent[i]
        return i

    for i, (_n, a) in enumerate(rooms):
        near = a.buffer(10.0 / mm_per_pt)
        for j in range(i):
            if near.intersects(rooms[j][1]):
                parent[root(i)] = root(j)
    for o in openings or ():
        b = o.get("bounds_pdf_pts")
        if not b or len(b) != 4 or o.get("opening_category") == "window":
            continue
        at = box(*(float(v) for v in b)).buffer(120.0 / mm_per_pt)
        either = sorted(((g.intersection(at).area, i) for i, (_n, g) in enumerate(rooms) if g.intersects(at)), reverse=True)[:2]
        if len(either) == 2:
            parent[root(either[0][1])] = root(either[1][1])
    groups: dict[int, list[int]] = {}
    for i in range(len(rooms)):
        groups.setdefault(root(i), []).append(i)
    to_m2, printed = mm_per_pt * mm_per_pt / 1e6, _printed_homes(words)
    homes, left, loose = [], 0.0, []
    for members in groups.values():
        shape = unary_union([rooms[i][1] for i in members])
        names = " / ".join(rooms[i][0] for i in members)
        inside = {t for t, x, y in printed if shape.contains(Point(x, y))}
        whole = shape.area * to_m2 >= LEAST_HOME_M2 and (bool(_KITCHEN_RE.search(names) and _WET_RE.search(names)) or len(inside) == 1)
        if len(inside) > 1 or len(_KITCHEN_RE.findall(names)) > 1 and not inside:
            return None                                       # two homes were read as one, so nothing here can be told apart
        if whole:
            homes.append((shape, next(iter(inside), None)))
        else:
            left += shape.area * to_m2
            loose += [rooms[i][1] for i in members]
    named = [h for _s, h in homes if h]
    if len(homes) < 2 or len(named) != len(set(named)) or left > 0.15 * sum(s.area for s, _h in homes) * to_m2:
        return None
    # a room whose door was not read, a stair or a cupboard with no name belongs to the home it lies along
    spare = [*loose] + [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if r.get("role") != "named_region" and len(r.get("polygon_pdf_pts") or ()) >= 3]
    spare += [box(*(float(v) for v in s["bbox_pdf_pts"])) for s in stairs or () if s.get("bbox_pdf_pts")]
    more: list[list[Any]] = [[] for _h in homes]
    rooms_too = [0.0 for _h in homes]
    for at, g in enumerate(spare):
        for near in BESIDE_A_HOME_MM:                         # a thin party wall is within the longer reach, so the shorter goes first
            beside = [g.boundary.intersection(s.buffer(near / mm_per_pt)).length for s, _h in homes]
            best = max(range(len(homes)), key=beside.__getitem__)
            if beside[best] >= 0.25 * g.length and beside[best] > 1.5 * sum(b for k, b in enumerate(beside) if k != best):
                more[best].append(g)
                rooms_too[best] += g.area if at < len(loose) else 0.0
                break
    sizes = sorted((round((s.area + extra) * to_m2, 1) for (s, _h), extra in zip(homes, rooms_too)), reverse=True)
    homes = [(unary_union([s, *extra]), h) for (s, h), extra in zip(homes, more)]
    reach, run = ACROSS_A_PARTY_WALL_MM / mm_per_pt, 0.0
    for i, (a, _h) in enumerate(homes):
        for b, _k in homes[:i]:
            if a.distance(b) > reach:
                continue
            both = [p.boundary.intersection(q.buffer(reach, cap_style=2, join_style=2)) for p, q in ((a, b), (b, a))]
            side = [_along(g, q, reach) for g, q in zip(both, (b, a))]
            run += sum(side) / 2.0 * mm_per_pt / 1000.0
    return {"homes": len(homes), "home_areas_m2": sizes,
            "party_wall_lm": round(run, 2) if run >= LEAST_PARTY_WALL_M else None}


def _along(edge: Any, other: Any, reach: float) -> float:
    """How much of an edge faces the other home square on: the ends that only turn towards it are not party wall."""
    import math

    from shapely.geometry import LineString

    total = 0.0
    for line in getattr(edge, "geoms", [edge]):
        if line.geom_type != "LineString":
            continue
        c = list(line.coords)
        for a, b in zip(c, c[1:]):
            n = math.dist(a, b)
            if n <= 0:
                continue
            nx, ny = (b[1] - a[1]) / n * reach, (a[0] - b[0]) / n * reach
            steps = max(1, int(n / max(reach / 8.0, 1e-6)))
            hit = 0
            for k in range(steps):
                t = (k + 0.5) / steps
                x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                hit += any(LineString([(x, y), (x + s * nx, y + s * ny)]).intersects(other) for s in (1.0, -1.0))
            total += n * hit / steps
    return total


__all__ = ["homes_on_this_floor"]
