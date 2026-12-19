"""CL21/CL22/CL25: rooms closed by the drawn wall faces and the openings in them.

The room tracer works on a picture of the walls, and one gap it cannot see joins a whole house into one space. Here the wall
faces, at the line weight the sheet draws its walls in, are closed across every opening read. Each space they enclose is a
room. This is used only to part a traced space that holds several printed room names, to add a named room nothing traced, and
to name spaces from the PDF's own text. A space already traced on its own keeps its traced shape.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

MIN_ROOM_WIDTH_MM = 800.0
MIN_ROOM_M2 = 0.8
INSIDE = 0.85
COVERED = 0.70
MAX_ROOM_M2 = 150.0


def printed_room_names(words: Sequence[Sequence[Any]], pattern) -> list[tuple[str, float, float]]:
    """Room names as printed, a number kept with its word: "BED 01"."""
    out = []
    for text, x, y, _height in _lines(words):
        if len(text) > 30 or not pattern.search(text) or any(c in text for c in ":=") or text.upper().startswith(("TO ", "FROM ", "REFER", "SEE ")):
            continue
        out.append((text.upper().strip(" ,."), x, y))
    return out


FINISH_REACH = 3.0


def printed_finishes(words: Sequence[Sequence[Any]], pattern) -> list[tuple[str, float, float, float]]:
    """A finish printed on a line of its own, as it is under a room name: "CARPET", "TILES". Notes that mention one are left out."""
    out = []
    for text, x, y, height in _lines(words):
        m = pattern.search(text)
        if m and len(text) <= len(m.group(0)) + 2:
            f = m.group(1).upper()
            out.append((" ".join(f.split()) if f not in ("TILE", "TILED") else "TILES", x, y, height))
    return out


def _lines(words: Sequence[Sequence[Any]]) -> list[tuple[str, float, float, float]]:
    """Printed lines as (text, centre x, centre y, letter height). A block's lines are parted where its words stand apart."""
    groups: dict[tuple, list] = {}
    for k, w in enumerate(words or ()):
        groups.setdefault((w[5], w[6]) if len(w) >= 8 and w[7] is not None else (k,), []).append(w)
    out = []
    for ws in groups.values():
        box = (min(float(w[0]) for w in ws), min(float(w[1]) for w in ws), max(float(w[2]) for w in ws), max(float(w[3]) for w in ws))
        out.append((" ".join(str(w[4]).strip() for w in ws).strip(), (box[0] + box[2]) / 2, (box[1] + box[3]) / 2,
                    min(box[2] - box[0], box[3] - box[1])))
    return out


def wall_cells(drawings, openings, *, mm_per_pt: float, wall_stroke_pt: float, region_of_interest=None):
    from shapely.ops import polygonize, unary_union

    from pb_residential_wall_envelope import _face_lines, _opening_closures

    lines = _face_lines(drawings, region_of_interest, 0.97 * wall_stroke_pt) + _opening_closures(openings)
    if len(lines) < 4:
        return []
    half, m2 = MIN_ROOM_WIDTH_MM / 2.0 / mm_per_pt, (mm_per_pt / 1000.0) ** 2
    return [c for c in polygonize(unary_union(lines))
            if MIN_ROOM_M2 <= c.area * m2 <= MAX_ROOM_M2 and not c.buffer(-half, join_style=2).is_empty]


def rooms_from_wall_cells(regions: Sequence[Mapping[str, Any]], cells, names, *, mm_per_pt: float, keep=(), finishes=()) -> list[dict[str, Any]]:
    """The regions, with merged ones parted, missing named rooms added and unnamed ones named. ``keep`` ids are never parted."""
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union

    m2 = (mm_per_pt / 1000.0) ** 2
    points = [(text, Point(x, y)) for text, x, y in names]

    def inside(shape) -> list[str]:
        return list(dict.fromkeys(text for text, p in points if shape.contains(p)))

    def finishes_in(shape) -> list[str]:
        near = [(f, Point(x, y), h) for f, x, y, h in finishes if shape.contains(Point(x, y))]
        return list(dict.fromkeys(f for f, at, h in near if any(shape.contains(p) and p.distance(at) <= FINISH_REACH * h for _t, p in points)))

    shapes = []
    for r in regions:
        pts = r.get("polygon_pdf_pts") or ()
        shapes.append(Polygon(pts).buffer(0) if len(pts) >= 3 else Polygon())
    named_cells = [(c, inside(c)) for c in cells]

    def made(cell, found, region_id, basis) -> dict[str, Any]:
        return {"region_id": region_id, "labels": found, "display_name": " / ".join(found[:4]) if found else "Unlabelled region — review",
                "role": "named_region" if found else "unclassified_enclosed_region", "area_m2": round(cell.area * m2, 3),
                "polygon_pdf_pts": [[round(x, 3), round(y, 3)] for x, y in cell.exterior.coords[:-1]],
                "interior_hole_rings_pdf_pts": [[[round(x, 3), round(y, 3)] for x, y in ring.coords[:-1]] for ring in cell.interiors],
                "holes_pdf_pts": [], "finish_hints": finishes_in(cell), "room_basis": basis}

    out: list[dict[str, Any]] = []
    used: list[Any] = []
    for k, (r, shape) in enumerate(zip(regions, shapes)):
        rid = str(r.get("region_id") or "")
        if rid in keep or shape.is_empty:
            out.append(dict(r))
            continue
        parts = [(c, found) for c, found in named_cells if c.intersection(shape).area >= INSIDE * c.area
                 and all(c.intersection(o).area <= 0.1 * c.area for j, o in enumerate(shapes) if j != k)]
        if sum(bool(found) for _c, found in parts) >= 2 and sum(c.area for c, _f in parts) >= COVERED * shape.area:
            for n, (c, found) in enumerate(sorted(parts, key=lambda p: -p[0].area), 1):
                out.append(made(c, found, f"{rid}-{n}", "parted_by_wall_faces_closed_across_openings"))
                used.append(c)
            continue
        row = dict(r)
        if row.get("role") != "named_region" and (found := inside(shape)):
            row.update(labels=found, display_name=" / ".join(found[:4]), role="named_region", name_basis="pdf_text_inside_the_space")
            row["finish_hints"] = list(row.get("finish_hints") or ()) or finishes_in(shape)
        out.append(row)
        used.append(shape)
    used += [s for r, s in zip(regions, shapes) if str(r.get("region_id") or "") in keep]
    extra = 0
    for c, found in sorted(named_cells, key=lambda p: -p[0].area):
        if found and all(c.intersection(u).area <= 0.1 * c.area for u in used):
            clear = c.difference(unary_union([u for u in used if not u.is_empty]).buffer(0.01, join_style=2))      # floor already counted is not counted again
            clear = max(getattr(clear, "geoms", [clear]), key=lambda g: g.area)
            extra += 1
            out.append(made(clear, found, f"wall-cell-region-{extra}", "enclosed_by_wall_faces_closed_across_openings"))
            used.append(c)
    return out
