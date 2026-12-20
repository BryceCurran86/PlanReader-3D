"""CL11/CL15: what each printed size on the plan runs between.

A size is drawn between two ticks. Each tick is held against the traced wall faces, the outer wall line and the
opening edges that cross the same line. Where the plan prints the wall's own thickness from that tick to an owned one
(3510 | 90 | 3300), the tick is the other side of that wall. An end that meets none of them is reported as unowned with its value and
position: it usually sets out a fixture, a slab edge or an eave, and nothing is guessed for it. The drawn sizes are
never used to move a wall.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

from pb_residential_scale_chains import MAX_PLAUSIBLE_ERROR, _axis_segments, _distinct, _small_sizes, dimension_intervals

TOLERANCE_MM = 35.0     # half the thinnest wall, so one face is never taken for the other
MAX_WALL_MM = 400.0
MIN_FACE_MM = 200.0
MAX_LISTED = 60


def _edges(points: Sequence[Sequence[float]], minimum: float) -> list[tuple[str, float, float, float]]:
    """(axis a size reads along, where the edge stands, from, to) for every square edge of an outline."""
    out = []
    for a, b in zip(points, list(points[1:]) + [points[0]]):
        dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
        if dx <= 0.02 * dy and dy >= minimum:
            out.append(("h", (a[0] + b[0]) / 2, min(a[1], b[1]), max(a[1], b[1])))
        elif dy <= 0.02 * dx and dx >= minimum:
            out.append(("v", (a[1] + b[1]) / 2, min(a[0], b[0]), max(a[0], b[0])))
    return out


def _opening_edges(opening: Mapping[str, Any]) -> list[tuple[str, float, float, float]]:
    ends = opening.get("closed_line_pdf_pts")
    if ends and len(ends) == 2 and all(len(e) >= 2 for e in ends):
        (x0, y0), (x1, y1) = (ends[0][:2], ends[1][:2])
        if abs(y0 - y1) <= 0.1 * abs(x0 - x1):
            return [("h", x0, y0, y0), ("h", x1, y1, y1)]
        if abs(x0 - x1) <= 0.1 * abs(y0 - y1):
            return [("v", y0, x0, x0), ("v", y1, x1, x1)]
        return []
    box = opening.get("bounds_pdf_pts") or opening.get("bbox_pdf_pts")
    if not box or len(box) != 4:
        return []
    x0, y0, x1, y1 = box
    return ([("h", x0, y0, y1), ("h", x1, y0, y1)] if x1 - x0 >= y1 - y0 else [("v", y0, x0, x1), ("v", y1, x0, x1)])


def own_printed_dimensions(
    tokens: Iterable[tuple[str, tuple[float, float, float, float]]],
    drawings: Iterable[Mapping[str, Any]],
    *,
    mm_per_pt: float,
    regions: Sequence[Mapping[str, Any]],
    outer_wall_rings: Sequence[Sequence[Sequence[float]]] = (),
    wall_segments: Sequence[Mapping[str, Any]] = (),
    openings: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    minimum = MIN_FACE_MM / mm_per_pt
    faces: list[tuple[str, float, float, float, str, str]] = []
    for region in regions:
        points = region.get("polygon_pdf_pts") or ()
        if len(points) >= 3:
            faces += [(*e, "wall_face", str(region.get("display_name") or region.get("region_id"))) for e in _edges(points, minimum)]
    for ring in outer_wall_rings:
        if len(ring) >= 3:
            faces += [(*e, "outer_wall", "outer wall") for e in _edges(ring, minimum)]
    for wall in wall_segments:
        a, b = wall.get("start"), wall.get("end")
        half = float(wall.get("thickness_mm") or 0.0) / 2 / mm_per_pt
        if not a or not b:
            continue
        for axis, at, lo, hi in _edges([a, b], minimum)[:1]:
            faces += [(axis, at + s * half, lo, hi, "wall_face", "traced wall") for s in ((-1, 1) if half else (0,))]
    for o in openings:
        faces += [(*e, "opening_edge", str(o.get("label") or o.get("opening_id"))) for e in _opening_edges(o)]
    reach = TOLERANCE_MM / mm_per_pt

    def owner(axis: str, at: float, level: float) -> dict[str, Any] | None:
        hits = []
        for ax, pos, lo, hi, kind, name in faces:
            if ax == axis and abs(pos - at) <= reach:
                away = max(lo - level, level - hi, 0.0)
                hits.append((round(away, 1), abs(pos - at), kind != "outer_wall", name, kind))
        if not hits:
            return None
        away, off, _, name, kind = min(hits)
        return {"kind": kind, "name": name, "offset_mm": round(off * mm_per_pt, 1)}

    tokens, drawings = list(tokens), list(drawings)
    small, segments = _small_sizes(tokens), _axis_segments(drawings)

    def across_the_wall(axis: str, at: float, level: float) -> dict[str, Any] | None:
        """The other face of an owned wall, when the thickness between the two ticks is printed there."""
        for other in sorted({p for p, a, b in segments["v" if axis == "h" else "h"] if a - 0.6 <= level <= b + 0.6}, key=lambda p: abs(p - at)):
            thick = abs(other - at) * mm_per_pt
            if not 40.0 <= thick <= MAX_WALL_MM:
                continue
            middle = (other + at) / 2
            if any(abs(v - thick) <= 6.0 and abs((x if axis == "h" else y) - middle) <= 22.0 and abs((y if axis == "h" else x) - level) <= 16.0
                   for v, x, y in small):
                held = owner(axis, other, level)
                if held and held["kind"] != "opening_edge":
                    return {**held, "kind": "other_side_of_wall", "printed_thickness_mm": round(thick)}
        return None

    rows = []
    for i in _distinct(dimension_intervals(tokens, drawings)):
        if abs(i["mm_per_pt"] / mm_per_pt - 1.0) > MAX_PLAUSIBLE_ERROR:
            continue
        ends = [owner(i["axis"], i[k], i["level_pt"]) or across_the_wall(i["axis"], i[k], i["level_pt"]) for k in ("from_pt", "to_pt")]
        rows.append({"value_mm": i["value_mm"], "axis": i["axis"], "level_pt": round(i["level_pt"], 1),
                     "from_pt": round(i["from_pt"], 1), "to_pt": round(i["to_pt"], 1), "from": ends[0], "to": ends[1],
                     "status": ("UNOWNED", "ONE_END_OWNED", "OWNED")[sum(e is not None for e in ends)]})
    count = {s: sum(r["status"] == s for r in rows) for s in ("OWNED", "ONE_END_OWNED", "UNOWNED")}
    return {"schema_version": "1.0.0", "tolerance_mm": TOLERANCE_MM, "printed_sizes": len(rows), "owned": count["OWNED"],
            "one_end_owned": count["ONE_END_OWNED"], "unowned": count["UNOWNED"],
            "every_size_accounted_for": sum(count.values()) == len(rows),
            "sizes": rows, "open_sizes": [r for r in rows if r["status"] != "OWNED"][:MAX_LISTED]}
