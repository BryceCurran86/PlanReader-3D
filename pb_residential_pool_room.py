"""The room an indoor pool is in: named by the pool drawn in it, with the water left out of its floor.

Only a space inside the traced outer wall that no other name was read in, and only where the pool's own edge is drawn round the word. The
ceiling runs over the water; nobody lays floor there."""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from shapely.geometry import Point, Polygon, box

_POOL_RE = re.compile(r"(?:(?:INDOOR|SWIMMING|LAP|PLUNGE|HEATED)\s+)*POOL", re.IGNORECASE)
LEAST_POOL_M2, MOST_OF_THE_ROOM = 5.0, 0.85
MOSTLY_INSIDE, GLASS_MM = 0.85, 100.0      # a room read through its sliding doors runs out under the eaves; it stops at the glass


def _closed_shapes(drawings: Iterable[Mapping[str, Any]]):
    for d in drawings:
        if d.get("type") == "f" or d.get("color") is None:
            continue
        items = d.get("items") or ()
        if len(items) == 1 and items[0][0] == "re":
            yield box(*(float(v) for v in items[0][1]))
        elif 4 <= len(items) <= 80 and all(i[0] == "l" for i in items):
            path = [(float(i[1][0]), float(i[1][1])) for i in items]
            end = (float(items[-1][2][0]), float(items[-1][2][1]))
            if (d.get("closePath") or Point(end).distance(Point(path[0])) < 0.5) and all(
                    Point(float(a[2][0]), float(a[2][1])).distance(Point(b)) < 0.5 for a, b in zip(items, path[1:])):
                yield Polygon(path).buffer(0)


def pool_rooms_named(regions: Sequence[Mapping[str, Any]], words: Iterable[Sequence[Any]], drawings: Iterable[Mapping[str, Any]],
                     outer_wall: Mapping[str, Any] | None, *, mm_per_pt: float) -> list[dict[str, Any]]:
    rows = [dict(r) for r in regions]
    said = [Point((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2) for w in words if _POOL_RE.fullmatch(" ".join(str(w[4]).split()))]
    ring = (outer_wall or {}).get("outer_ring_pdf_pts") or ()
    if not said or len(ring) < 4 or (outer_wall or {}).get("status") != "CANDIDATE":
        return rows
    house, m2, shapes = Polygon(ring).buffer(0), (mm_per_pt / 1000.0) ** 2, None
    for r in rows:
        if r.get("role") != "unclassified_enclosed_region" or len(r.get("polygon_pdf_pts") or ()) < 3:
            continue
        room = Polygon(r["polygon_pdf_pts"]).buffer(0)
        here = [p for p in said if room.contains(p)]
        if not here or room.intersection(house).area < MOSTLY_INSIDE * room.area:
            continue
        past = room.difference(house).area * m2 >= 0.5
        if past:
            parts = room.intersection(house.buffer(-GLASS_MM / mm_per_pt, join_style=2))
            room = max(getattr(parts, "geoms", [parts]), key=lambda g: g.area)
        shapes = list(_closed_shapes(drawings)) if shapes is None else shapes
        pools = [s for s in shapes if any(s.contains(p) for p in here) and LEAST_POOL_M2 <= s.area * m2 <= MOST_OF_THE_ROOM * room.area * m2
                 and s.intersection(room).area >= 0.98 * s.area]
        if pools:
            water = max(pools, key=lambda s: s.area)
            if past:
                r.update(polygon_pdf_pts=[[round(x, 3), round(y, 3)] for x, y in list(room.exterior.coords)[:-1]], area_m2=round(room.area * m2, 3),
                         room_basis="stopped_at_the_outer_wall")
            r.update(labels=["POOL"], display_name="POOL ROOM", role="named_region", name_basis="the_pool_drawn_in_it", pool_m2=round(water.area * m2, 3))
    return rows


__all__ = ["pool_rooms_named"]
