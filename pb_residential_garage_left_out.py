"""A garage the outside wall was closed without: named on the plan, shown by its raised door, and walled on the sides the house does not close.

Used only where the raised door is drawn in front of the garage's name and a wall line runs down each side from it to the house,
so nothing is added on the name alone.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from shapely.geometry import LineString, Point, Polygon, box

from pb_residential_garage_door_boxes import CORNER_MM, DEEP_MM, ENDS_LEVEL_MM, WALL_MM, WIDE_MM, _lines

LOOKED_IN_MM = 9000.0
BESIDE_THE_DOOR_MM = 1800.0          # from the end of the door to the side wall
SIDE_DRAWN = 0.6                     # of a side wall's length; the rest may be windows and a door
GARAGE_M2 = (12.0, 70.0)


def _drawn(lines: Sequence[tuple[float, float, float]], at: float, lo: float, hi: float, same: float) -> float:
    """The share of ``lo`` to ``hi`` a line is drawn along at ``at``."""
    spans = sorted((max(a, lo), min(b, hi)) for level, a, b in lines if abs(level - at) <= same and min(b, hi) > max(a, lo))
    done, upto = 0.0, lo
    for a, b in spans:
        done, upto = done + max(0.0, b - max(a, upto)), max(upto, b)
    return done / (hi - lo) if hi > lo else 0.0


def with_the_garage_left_out(envelope: Mapping[str, Any] | None, regions: Sequence[Mapping[str, Any]], names: Sequence[tuple[str, float, float]],
                             drawings: Sequence[Mapping[str, Any]], *, mm_per_pt: float | None) -> tuple[Any, list[dict[str, Any]]]:
    """The outside wall taken round each such garage, and the garages as rooms."""
    ring = (envelope or {}).get("outer_ring_pdf_pts") if (envelope or {}).get("status") == "CANDIDATE" else None
    if not ring or len(ring) < 4 or not mm_per_pt or mm_per_pt <= 0:
        return envelope, []
    mm = 1.0 / mm_per_pt
    house = Polygon(ring).buffer(0)
    read = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions if len(r.get("polygon_pdf_pts") or ()) >= 4]
    rooms: list[dict[str, Any]] = []
    for name, x, y in names:
        at = Point(x, y)
        if "GARAGE" not in str(name).upper() or house.geom_type != "Polygon" or house.contains(at) or any(p.contains(at) for p in read):
            continue
        reach = LOOKED_IN_MM * mm
        lines = _lines(drawings, (x - reach, y - reach, x + reach, y + reach), mm_per_pt)
        found = _garage_at(x, y, lines, house, mm)
        if found is None:
            continue
        inside, outside = found
        joined = house.union(outside)
        if inside.intersection(house).area > 0.02 * inside.area or any(p.intersection(inside).area > 0.05 * inside.area for p in read):
            continue
        if joined.geom_type != "Polygon" or joined.interiors:
            continue
        house = joined
        read.append(inside)
        rooms.append({"region_id": f"garage-left-out-region-{len(rooms) + 1}", "labels": [str(name)], "display_name": str(name), "role": "named_region",
                      "area_m2": round(inside.area * mm_per_pt ** 2 / 1e6, 3), "polygon_pdf_pts": [[round(a, 3), round(b, 3)] for a, b in inside.exterior.coords[:-1]],
                      "interior_hole_rings_pdf_pts": [], "holes_pdf_pts": [], "finish_hints": [], "room_basis": "garage_by_its_raised_door_and_side_walls"})
    if not rooms:
        return envelope, []
    x0, y0, x1, y1 = house.bounds
    m = mm_per_pt / 1000.0
    return dict(envelope, outer_ring_pdf_pts=[[round(a, 3), round(b, 3)] for a, b in house.exterior.coords], perimeter_m=round(house.length * m, 3),
                footprint_area_m2=round(house.area * m * m, 3), bbox_m=[round((x1 - x0) * m, 3), round((y1 - y0) * m, 3)],
                garages_taken_in=len(rooms)), rooms


def _garage_at(x: float, y: float, lines: Mapping[int, Sequence[tuple[float, float, float]]], house: Polygon, mm: float) -> tuple[Polygon, Polygon] | None:
    for axis in (0, 1):
        along, across = (x, y) if axis == 0 else (y, x)
        shape = (lambda p, a, q, b: box(p, a, q, b)) if axis == 0 else (lambda p, a, q, b: box(a, p, b, q))
        sides = lines[1 - axis]
        for far, p, q in lines[axis]:
            if not WIDE_MM[0] * mm <= q - p <= WIDE_MM[1] * mm or not p < along < q:
                continue
            for way in (1, -1):
                if (far - across) * way < -500.0 * mm:             # the door stands beyond the name, not behind it
                    continue
                ends = [[(hi if way > 0 else lo) for at, lo, hi in sides if abs(at - corner) <= CORNER_MM * mm and abs((lo if way > 0 else hi) - far) <= CORNER_MM * mm
                         and DEEP_MM[0] * mm <= hi - lo <= DEEP_MM[1] * mm] for corner in (p, q)]
                pairs = [(a, b) for a in ends[0] for b in ends[1] if abs(a - b) <= ENDS_LEVEL_MM * mm]
                if not pairs:
                    continue
                near = way * max(way * v for pair in pairs for v in pair)
                back = _house_behind(axis, (p + q) / 2, far, way, house, mm)
                if back is None:
                    continue
                lo, hi = sorted((back, near))
                walls = []
                for end, out in ((p, -1), (q, 1)):
                    level = sorted((at for at, _a, _b in sides if -CORNER_MM * mm <= (at - end) * out <= BESIDE_THE_DOOR_MM * mm
                                    and _drawn(sides, at, lo, hi, 0.15) >= SIDE_DRAWN), key=lambda at, out=out: at * out)
                    if not level:
                        break
                    inner = level[0]
                    faces = [(at, a, b) for at, a, b in sides if WALL_MM[0] * mm <= (at - inner) * out <= WALL_MM[1] * mm
                             and _drawn(sides, at, lo, hi, 0.15) >= SIDE_DRAWN]
                    if not faces:
                        break
                    outer = out * max(out * f[0] for f in faces)
                    reached = [(b if way > 0 else a) for at, a, b in faces if abs(at - outer) <= 0.15]
                    walls.append((inner, outer, way * max(way * v for v in reached)))
                if len(walls) != 2:
                    continue
                front = min((w[2] for w in walls), key=lambda v: abs(v - near))
                if not WALL_MM[0] * mm <= (front - near) * way <= WALL_MM[1] * mm:
                    front = near + way * 90.0 * mm
                inside = shape(walls[0][0], lo, walls[1][0], hi)
                a, b = sorted((back - way * 1.0 * mm, front))
                outside = shape(walls[0][1], a, walls[1][1], b)
                if GARAGE_M2[0] <= inside.area / mm ** 2 / 1e6 <= GARAGE_M2[1] and inside.contains(Point(x, y)):
                    return inside, outside
    return None


def _house_behind(axis: int, along: float, far: float, way: int, house: Polygon, mm: float) -> float | None:
    """Where the house's own wall closes the garage, straight back from the middle of its door."""
    end = far - way * LOOKED_IN_MM * mm
    ray = LineString([(along, far), (along, end)] if axis == 0 else [(far, along), (end, along)])
    met = house.boundary.intersection(ray)
    levels = [(g.centroid.y if axis == 0 else g.centroid.x) for g in getattr(met, "geoms", [met]) if not g.is_empty]
    return way * max(way * v for v in levels) if levels else None


__all__ = ["with_the_garage_left_out"]
