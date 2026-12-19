"""CL21/CL22/CL25: rooms closed by the drawn wall faces and the openings in them.

The room tracer works on a picture of the walls, and one gap it cannot see joins a whole house into one space. Here the wall
faces, at the line weight the sheet draws its walls in, are closed across every opening read. Each space they enclose is a
room. This is used only to part a traced space that holds several printed room names, to add a named room nothing traced, and
to name spaces from the PDF's own text. A space already traced on its own keeps its traced shape.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

_NOT_A_ROOM_RE = re.compile(r"^(?:TO|FROM|REFER|SEE)\b|^\d+\s*BED(?:ROOM)?\s+(?:UNIT|APARTMENT|DWELLING|HOUSE|HOME|TYPE)", re.IGNORECASE)
MIN_ROOM_WIDTH_MM = 800.0
MIN_ROOM_M2 = 0.8
INSIDE = 0.85
MOSTLY = 0.70
COVERED = 0.70
WALL_STRIP_MM = 200.0
SOLID_TOUCH_MM = 45.0
MIN_OUTDOOR_M2 = 2.0
SAME_SPACE = 0.9
MAX_ROOM_M2 = 150.0


NOTE_ABOUT_A_ROOM_RE = re.compile(r"\b(?:WALLS?|TO|ABOVE|HIGH|FOR|CEILINGS?)\b", re.IGNORECASE)      # "BATH WALL TILES TO 1200 HIGH" names no room


def printed_room_names(words: Sequence[Sequence[Any]], pattern) -> list[tuple[str, float, float]]:
    """Room names as printed, a number kept with its word: "BED 01"."""
    out = []
    for text, x, y, _height in _lines(words):
        if text.upper() == "PRIVATE":                  # "PRIVATE / OPEN / SPACE", a word to a line on apartment plans
            out.append(("PRIVATE OPEN SPACE", x, y))
            continue
        if len(text) > 30 or not pattern.search(text) or any(c in text for c in ":=") or _NOT_A_ROOM_RE.match(text) \
                or NOTE_ABOUT_A_ROOM_RE.search(text):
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


def _between_solid_walls(solid_walls, openings, mm_per_pt: float):
    """What is left inside walls drawn as solid shapes once each opening is filled in. Shapes a hair apart are taken to touch."""
    from shapely.geometry import Polygon, box
    from shapely.ops import unary_union

    if len(solid_walls) < 4:
        return []
    touch = SOLID_TOUCH_MM / mm_per_pt
    boxes = [box(*(float(v) for v in o["bounds_pdf_pts"])) for o in openings or ()
             if o.get("axis") != "angled" and len(o.get("bounds_pdf_pts") or ()) == 4]
    solid = unary_union([g.buffer(touch, join_style=2) for g in (*solid_walls, *boxes)]).buffer(-touch, join_style=2)
    return [Polygon(ring) for g in getattr(solid, "geoms", [solid]) if g.geom_type == "Polygon" for ring in g.interiors]


def wall_cells(drawings, openings, *, mm_per_pt: float, wall_stroke_pt: float, region_of_interest=None, solid_walls=()):
    """Spaces closed by wall face lines, or by the edges of walls drawn as solid shapes, and by the openings between them."""
    from shapely.ops import polygonize, unary_union

    from pb_residential_wall_envelope import _face_lines, _opening_closures

    lines = _face_lines(drawings, region_of_interest, 0.97 * wall_stroke_pt) + _opening_closures(openings)
    spaces = list(polygonize(unary_union(lines))) if len(lines) >= 4 else []
    # a wall drawn filled and outlined gives the same space twice; a space is kept once
    spaces += [c for c in _between_solid_walls(solid_walls, openings, mm_per_pt)
               if not any(c.intersection(s).area >= SAME_SPACE * max(c.area, s.area) for s in spaces)]
    half, m2 = MIN_ROOM_WIDTH_MM / 2.0 / mm_per_pt, (mm_per_pt / 1000.0) ** 2
    return [c for c in spaces
            if MIN_ROOM_M2 <= c.area * m2 <= MAX_ROOM_M2 and not c.buffer(-half, join_style=2).is_empty]


def named_rooms_left_inside(outer_wall, regions, names, drawings, openings, *, mm_per_pt: float, wall_stroke_pt: float, finishes=()) -> list[dict[str, Any]]:
    """Rooms inside the traced outer wall that nothing read, where a room name is printed in the space.

    The space is what the outer wall encloses, less every room already read and less the walls themselves. A room open to the next
    one has no wall on that side and is bounded there by the room already read.
    """
    from shapely.geometry import Point, Polygon, box
    from shapely.ops import polygonize, unary_union

    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE, WALL_CELL_MM, _face_lines, _opening_closures

    ring = (outer_wall or {}).get("outer_ring_pdf_pts")
    if (outer_wall or {}).get("status") != "CANDIDATE" or not ring:
        return []
    half, m2 = WALL_CELL_MM / 2.0 / mm_per_pt, (mm_per_pt / 1000.0) ** 2
    lines = _face_lines(drawings, None, 0.97 * wall_stroke_pt) + _opening_closures(openings)
    walls = [c for c in polygonize(unary_union(lines)) if c.buffer(-half, join_style=2).is_empty]
    walls += [box(*(float(v) for v in o["bounds_pdf_pts"])) for o in openings or () if len(o.get("bounds_pdf_pts") or ()) == 4 and o.get("axis") != "angled"]
    read = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if len(r.get("polygon_pdf_pts") or ()) >= 3]
    left = Polygon(ring).buffer(0).difference(unary_union([*read, *walls]))
    wide = MIN_ROOM_WIDTH_MM / 2.0 / mm_per_pt
    left = left.buffer(-wide, join_style=2).buffer(wide, join_style=2)
    out: list[dict[str, Any]] = []
    for c in sorted(getattr(left, "geoms", [left]), key=lambda g: -g.area):
        found = list(dict.fromkeys(text for text, x, y in names if c.contains(Point(x, y)) and not OUTDOOR_SPACE_RE.search(text)))
        if not found or not MIN_ROOM_M2 <= c.area * m2 <= MAX_ROOM_M2:
            continue
        near = list(dict.fromkeys(f for f, x, y, h in finishes if c.contains(Point(x, y))
                                  and any(c.contains(Point(a, b)) and Point(a, b).distance(Point(x, y)) <= FINISH_REACH * h for _t, a, b in names)))
        out.append({"region_id": f"inside-outer-wall-region-{len(out) + 1}", "labels": found, "display_name": " / ".join(found[:4]), "role": "named_region",
                    "area_m2": round(c.area * m2, 3), "polygon_pdf_pts": [[round(x, 3), round(y, 3)] for x, y in c.exterior.coords[:-1]],
                    "interior_hole_rings_pdf_pts": [], "holes_pdf_pts": [], "finish_hints": near,
                    "room_basis": "named_space_left_inside_the_outer_wall"})
    return out


def rooms_from_wall_cells(regions: Sequence[Mapping[str, Any]], cells, names, *, mm_per_pt: float, keep=(), finishes=()) -> list[dict[str, Any]]:
    """The regions, with merged ones parted, missing named rooms added and unnamed ones named. ``keep`` ids are never parted."""
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union

    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE

    m2 = (mm_per_pt / 1000.0) ** 2
    points = [(text, Point(x, y)) for text, x, y in names]

    def inside(shape) -> list[str]:
        return list(dict.fromkeys(text for text, p in points if shape.contains(p)))

    def finishes_in(shape) -> list[str]:
        near = [(f, Point(x, y), h) for f, x, y, h in finishes if shape.contains(Point(x, y))]
        return list(dict.fromkeys(f for f, at, h in near if any(shape.contains(p) and p.distance(at) <= FINISH_REACH * h for _t, p in points)))

    def same_name(one, other) -> bool:
        a, b = (re.sub(r"[^A-Z0-9]", "", str(t).upper()) for t in (one, other))
        return bool(a and b) and (a in b or b in a)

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

    def clear_of(cell, others):
        """The space without floor another room already counts, and without a sliver of it left around that room."""
        taken = [o for o in others if not o.is_empty and cell.intersection(o).area * m2 > 0.005]
        if not taken:
            return cell
        for grow in (0.01, WALL_STRIP_MM / mm_per_pt):
            left = cell.difference(unary_union(taken).buffer(grow, join_style=2))
            left = max(getattr(left, "geoms", [left]), key=lambda g: g.area)
            if len(left.interiors) <= len(cell.interiors):
                break
        return left

    out: list[dict[str, Any]] = []
    used: list[Any] = []
    for k, (r, shape) in enumerate(zip(regions, shapes)):
        rid = str(r.get("region_id") or "")
        if rid in keep or shape.is_empty:
            out.append(dict(r))
            continue
        parts = [(c, found) for c, found in named_cells if c.intersection(shape).area >= INSIDE * c.area
                 and all(c.intersection(o).area <= 0.1 * c.area for j, o in enumerate(shapes) if j != k)]
        apart: list[tuple[Any, list[str]]] = []
        for c, found in sorted(parts, key=lambda p: -p[0].area):      # floor goes to one part only
            if all(c.intersection(o).area <= 0.1 * c.area for o, _f in apart):
                apart.append((c, found))
        parts = apart
        if sum(bool(found) for _c, found in parts) >= 2 and sum(c.area for c, _f in parts) >= COVERED * shape.area:
            for n, (c, found) in enumerate(sorted(parts, key=lambda p: -p[0].area), 1):
                c = clear_of(c, [o for j, o in enumerate(shapes) if j != k])
                out.append(made(c, inside(c), f"{rid}-{n}", "parted_by_wall_faces_closed_across_openings"))
                used.append(c)
            continue
        # an indoor space traced together with the balcony or yard beyond its closed wall and door
        most = [(c, found) for c, found in named_cells if found and c.intersection(shape).area >= MOSTLY * c.area
                and all(c.intersection(o).area <= 0.15 * c.area for j, o in enumerate(shapes) if j != k)]
        indoor = [(c, found) for c, found in most if not any(OUTDOOR_SPACE_RE.search(t) for t in found)]
        if len(indoor) == 1 and len(most) == 1:
            c, found = indoor[0]
            rest = shape.difference(c.buffer(0.01, join_style=2)).buffer(-200.0 / mm_per_pt, join_style=2).buffer(200.0 / mm_per_pt, join_style=2)
            rest = max(getattr(rest, "geoms", [rest]), key=lambda g: g.area) if not rest.is_empty else rest
            outside = [] if rest.is_empty else inside(rest)
            if outside and all(OUTDOOR_SPACE_RE.search(t) for t in outside) and rest.area * m2 >= MIN_OUTDOOR_M2:
                c = clear_of(c, [o for j, o in enumerate(shapes) if j != k])
                out.append(made(c, inside(c), f"{rid}-1", "parted_by_wall_faces_closed_across_openings"))
                out.append(made(rest, outside, f"{rid}-2", "outdoor_part_beyond_the_closed_wall"))
                used += [c, rest]
                continue
        row = dict(r)
        if row.get("role") == "named_region" and row.get("labels") and not any(same_name(t, p) for t in row["labels"] for p in inside(shape)):
            # the name it carries is not printed in it: take the one that is, and never one printed in another space
            if found := inside(shape):
                row.update(labels=found, display_name=" / ".join(found[:4]), name_basis="pdf_text_inside_the_space")
            elif all((at := [p for text, p in points if same_name(t, text)])
                     and all(any(o.contains(p) for j, o in enumerate(shapes) if j != k) for p in at) for t in row["labels"]):
                row.update(labels=[], display_name="Unlabelled region — review", role="unclassified_enclosed_region",
                           name_basis="its_name_is_printed_in_another_space")
        if row.get("role") != "named_region" and (found := inside(shape)):
            row.update(labels=found, display_name=" / ".join(found[:4]), role="named_region", name_basis="pdf_text_inside_the_space")
            row["finish_hints"] = list(row.get("finish_hints") or ()) or finishes_in(shape)
        out.append(row)
        used.append(shape)
    used += [s for r, s in zip(regions, shapes) if str(r.get("region_id") or "") in keep]
    extra = 0
    for c, found in sorted(named_cells, key=lambda p: -p[0].area):
        if found and all(c.intersection(u).area <= 0.1 * c.area for u in used):
            clear = clear_of(c, used)
            if not (found := inside(clear)):
                continue
            extra += 1
            out.append(made(clear, found, f"wall-cell-region-{extra}", "enclosed_by_wall_faces_closed_across_openings"))
            used.append(c)
    return out


HALL_DOORWAYS = 3
MIN_HALL_M2 = 1.5


def halls_by_their_doorways(regions, openings, outer_ring, *, mm_per_pt: float) -> list[dict[str, Any]]:
    """A space with no name on the plan, inside the outer wall and with three or more doorways into it, is the hall between those rooms."""
    from shapely.geometry import Polygon, box

    outer = Polygon(outer_ring).buffer(0) if outer_ring and len(outer_ring) >= 4 else None
    doorways = [box(*o["bounds_pdf_pts"]) for o in openings or () if o.get("bounds_pdf_pts")
                and o.get("opening_category") in ("door", "hinged_door", "cavity_slider", "open_passage", "sliding_door")]
    out = []
    for r in regions:
        row = dict(r)
        if row.get("role") == "unclassified_enclosed_region" and outer is not None and len(row.get("polygon_pdf_pts") or ()) >= 3:
            shape = Polygon(row["polygon_pdf_pts"]).buffer(0)
            if (shape.area * (mm_per_pt / 1000.0) ** 2 >= MIN_HALL_M2 and shape.intersection(outer).area >= 0.95 * shape.area
                    and sum(d.distance(shape) * mm_per_pt <= 150.0 for d in doorways) >= HALL_DOORWAYS):
                row.update(labels=["HALL"], display_name="HALL (no name on plan)", role="named_region", name_basis="three_or_more_doorways_open_into_it")
        out.append(row)
    return out
