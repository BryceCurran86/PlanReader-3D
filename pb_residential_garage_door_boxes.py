"""A garage door shown by its raised leaf: a box drawn inside the garage, as wide as the door and as deep as the door is high.

The long side against the wall is the doorway. Only looked for inside a space the plan names a garage, and only where no
opening has been read already.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from shapely.geometry import LineString, Point, Polygon, box

WIDE_MM, DEEP_MM = (2300.0, 5700.0), (1700.0, 2900.0)
DASH_GAP_MM = 350.0
CORNER_MM, ENDS_LEVEL_MM, FROM_WALL_MM = 60.0, 150.0, 400.0
WALL_MM = (70.0, 500.0)
USUAL_WALL_MM = 200.0


def _lines(drawings: Sequence[Mapping[str, Any]], within, mm_per_pt: float) -> dict[int, list[tuple[float, float, float]]]:
    """Level and upright lines as (place, from, to), the dashes of one line joined."""
    pieces: dict[tuple[int, float], list[tuple[float, float]]] = {}
    for d in drawings:
        if not d.get("color") or d.get("type") == "f":
            continue
        for item in d.get("items") or ():
            if item[0] == "l":
                sides = [(item[1], item[2])]
            elif item[0] == "re":
                r = item[1]
                sides = [((r.x0, r.y0), (r.x1, r.y0)), ((r.x1, r.y0), (r.x1, r.y1)), ((r.x0, r.y1), (r.x1, r.y1)), ((r.x0, r.y0), (r.x0, r.y1))]
            else:
                continue
            for a, b in sides:
                (ax, ay), (bx, by) = (float(a[0]), float(a[1])), (float(b[0]), float(b[1]))
                if not (within[0] <= min(ax, bx) and max(ax, bx) <= within[2] and within[1] <= min(ay, by) and max(ay, by) <= within[3]):
                    continue
                if abs(ay - by) <= 0.1 < abs(ax - bx):
                    pieces.setdefault((0, round((ay + by) / 2, 1)), []).append((min(ax, bx), max(ax, bx)))
                elif abs(ax - bx) <= 0.1 < abs(ay - by):
                    pieces.setdefault((1, round((ax + bx) / 2, 1)), []).append((min(ay, by), max(ay, by)))
    out: dict[int, list[tuple[float, float, float]]] = {0: [], 1: []}
    for (axis, at), spans in pieces.items():
        spans.sort()
        lo, hi = spans[0]
        for a, b in spans[1:]:
            if a - hi > DASH_GAP_MM / mm_per_pt:
                out[axis].append((at, lo, hi))
                lo, hi = a, b
            else:
                hi = max(hi, b)
        out[axis].append((at, lo, hi))
    return out


def garage_doors_shown_raised(drawings: Sequence[Mapping[str, Any]], regions: Sequence[Mapping[str, Any]], openings: Sequence[Mapping[str, Any]],
                              envelope: Mapping[str, Any] | None, *, mm_per_pt: float | None) -> list[dict[str, Any]]:
    """An opening for every raised door drawn in a garage whose doorway was not read."""
    if not mm_per_pt or mm_per_pt <= 0:
        return []
    mm = 1.0 / mm_per_pt
    ring = (envelope or {}).get("outer_ring_pdf_pts") if (envelope or {}).get("status") == "CANDIDATE" else None
    outer = Polygon(ring).buffer(0) if ring and len(ring) >= 4 else None
    taken = [box(*o["bounds_pdf_pts"]) for o in openings if len(o.get("bounds_pdf_pts") or ()) == 4]
    out: list[dict[str, Any]] = []
    for region in regions:
        if "GARAGE" not in str(region.get("display_name") or "").upper() or len(region.get("polygon_pdf_pts") or ()) < 4:
            continue
        room = Polygon(region["polygon_pdf_pts"]).buffer(0)
        if room.is_empty:
            continue
        x0, y0, x1, y1 = room.bounds
        reach = WALL_MM[1] * mm
        lines = _lines(drawings, (x0 - reach, y0 - reach, x1 + reach, y1 + reach), mm_per_pt)
        for axis in (0, 1):
            point = (lambda along, across: (along, across)) if axis == 0 else (lambda along, across: (across, along))
            for far, p, q in lines[axis]:
                if not WIDE_MM[0] * mm <= q - p <= WIDE_MM[1] * mm or not room.contains(Point(point((p + q) / 2, far))):
                    continue
                for way in (1, -1):
                    ends = []
                    for corner in (p, q):
                        fits = [(hi if way > 0 else lo) for at, lo, hi in lines[1 - axis] if abs(at - corner) <= CORNER_MM * mm
                                and abs((lo if way > 0 else hi) - far) <= CORNER_MM * mm and DEEP_MM[0] * mm <= hi - lo <= DEEP_MM[1] * mm]
                        ends.append(fits)
                    pairs = [(a, b) for a in ends[0] for b in ends[1] if abs(a - b) <= ENDS_LEVEL_MM * mm]
                    if not pairs:
                        continue
                    near = way * max(way * v for pair in pairs for v in pair)
                    middle = Point(point((p + q) / 2, near))
                    if room.boundary.distance(middle) > FROM_WALL_MM * mm:
                        continue
                    # the wall the door stands in: from the room's own edge out to the outer wall line
                    ray = LineString([point((p + q) / 2, far + way * DEEP_MM[0] * 0.5 * mm), point((p + q) / 2, near + way * (FROM_WALL_MM + WALL_MM[1]) * mm)])
                    across = lambda shape: [c for g in getattr(shape, "geoms", [shape]) if not g.is_empty for c in [(g.centroid.y if axis == 0 else g.centroid.x)]]
                    inner = across(room.boundary.intersection(ray))
                    if not inner:
                        continue
                    inside = way * min(way * v for v in inner)
                    beyond = []
                    for start in (inside, near) if outer is not None else ():      # the room's edge may already run out through the doorway
                        beyond = [v for v in across(outer.boundary.intersection(ray)) if WALL_MM[0] * mm <= way * (v - start) <= WALL_MM[1] * mm]
                        if beyond:
                            inside = start
                            break
                    if outer is not None and not beyond:                          # the box itself drawn out to the wall's outer face
                        beyond = [v for v in across(outer.boundary.intersection(ray)) if abs(v - near) <= CORNER_MM * mm]
                        inside = beyond[0] - way * USUAL_WALL_MM * mm if beyond else inside
                    if outer is not None and not beyond:
                        continue                                # an inside wall: a car does not go through it
                    outside = way * min(way * v for v in beyond) if beyond else inside + way * USUAL_WALL_MM * mm
                    lo, hi = sorted((inside, outside))
                    bounds = (p, lo, q, hi) if axis == 0 else (lo, p, hi, q)
                    door = box(*bounds)
                    gap = next((o for o in openings if o.get("opening_category") == "open_passage" and not o.get("label") and len(o.get("bounds_pdf_pts") or ()) == 4
                                and box(*o["bounds_pdf_pts"]).buffer(60.0 * mm).intersects(door) and abs(float(o.get("gap_width_mm") or 0.0) - (q - p) * mm_per_pt) <= 150.0), None)
                    if gap is not None and not any(o["opening_id"] == gap.get("opening_id") for o in out):       # read as a gap with no door: this is its door
                        out.append({**gap, "opening_category": "garage_door", "named_by": "GARAGE", "evidence_basis": "raised_door_drawn_in_the_garage"})
                        continue
                    if any(t.buffer(60.0 * mm).intersects(door) for t in [*taken, *(box(*o["bounds_pdf_pts"]) for o in out)]):
                        continue
                    out.append({
                        "opening_id": f"raised-door-{len(out) + 1:03d}", "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in bounds],
                        "gap_width_mm": round((q - p) * mm_per_pt, 1), "wall_thickness_mm": round((hi - lo) * mm_per_pt, 1), "glazing_line_count": 0,
                        "inner_line_intervals_pdf_pts": [], "gap_kind": "wide_doorway", "label": None, "tag_bound": False, "opening_category": "garage_door",
                        "named_by": "GARAGE", "evidence_basis": "raised_door_drawn_in_the_garage",
                    })
    return out


__all__ = ["garage_doors_shown_raised"]
