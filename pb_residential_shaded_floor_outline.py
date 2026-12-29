"""The outer wall of an apartment floor drawn with solid grey walls and a tint over each flat's floor.

The tint runs up to the wall, or to the glass in it, so the walls and the tinted floors together are the building, whatever angle its walls
run at. Balconies are tinted otherwise or not at all. Lobbies, stairs and lifts carry no tint: the way in between two flats is closed straight
across only where one of them is named behind it. The outline stands only when every flat and room named on the floor lies inside it."""
from __future__ import annotations

import math
import re
from typing import Any

BASIS = "outline_of_solid_walls_and_the_tinted_floors_between_them"
FLAT_TAG_RE = re.compile(r"^(?!NO\.|RL|IL|FL|FFL)(?:[A-Z]{1,3}\d?\.\d{2}|(?:APT|UNIT)\.?\d{1,3})$")     # not a neighbour's number or a level
SHARED_RE = re.compile(r"^(?:LOBBY|CORRIDOR|FOYER|STAIRS?|LIFT(?:-?\d+)?|[BF]S-?\d+|SERVICES)$", re.IGNORECASE)
ROOM_RE = re.compile(r"^(?:MEETING|FITNESS|GYM|MULTI-FUNCTION|LOUNGE|BICYCLE|WC-SHOWER|CHANGE|OFFICE|RETAIL)$", re.IGNORECASE)
OUTSIDE_RE = re.compile(r"BALCONY|TERRACE|FORECOURT|COURTYARD|GARDEN|PATIO|LAWN|OPEN|\bPOS\b|DECK", re.IGNORECASE)
MAX_WALL_MM = 700.0                 # a basement's retaining wall
LEAST_WALL_RUN_M = 60.0
TOUCH_MM = 150.0                    # a floor's tint stops at the wall's face, or at the glass
BLADE_MM = 230.0
WAYS_IN_MM = (1500.0, 3000.0, 5200.0)
STEP_MM, STEP_SPAN_MM = 450.0, 7500.0
POCKET_MM, MAX_POCKET_M2 = 6000.0, 25.0
LEAST_BUILDING_M2 = 60.0
FEWEST_FLATS = 2
SWING_DOOR_MM = 1300.0
DOOR_ENDS_MM, DOOR_SPAN_MM, DOOR_DEEP_MM = 120.0, (600.0, 7000.0), (30.0, 320.0)      # a car park's roller door is the widest


def _shape_of(drawing):
    """A filled path as it paints: its loops one by one, a loop inside another cut out of it, curves followed."""
    from shapely.geometry import Polygon, box

    loops, cur = [], []

    def close():
        if len(cur) >= 3:
            g = Polygon(cur).buffer(0)
            if g.area > 0:
                loops.append(g)
        cur.clear()

    for it in drawing.get("items") or ():
        if it[0] in ("l", "c"):
            a, b = it[1], it[-1]
            if cur and math.dist(cur[-1], (a[0], a[1])) > 0.01:
                close()
            if not cur:
                cur.append((float(a[0]), float(a[1])))
            if it[0] == "c":
                p = it[1:5]
                cur.extend(tuple((1 - t) ** 3 * p[0][j] + 3 * t * (1 - t) ** 2 * p[1][j] + 3 * t * t * (1 - t) * p[2][j] + t ** 3 * p[3][j] for j in (0, 1))
                           for t in (k / 6 for k in range(1, 7)))
            else:
                cur.append((float(b[0]), float(b[1])))
        else:
            close()
            loops.append(box(*(float(v) for v in tuple(it[1])[:4])) if it[0] == "re" else Polygon([(float(q[0]), float(q[1])) for q in (it[1].ul, it[1].ur, it[1].lr, it[1].ll)]).buffer(0))
    close()
    out = None
    for g in loops:
        out = g if out is None else out.symmetric_difference(g)
    return out


def _parts(g) -> list[Any]:
    return [x for x in getattr(g, "geoms", [g]) if x.geom_type == "Polygon" and not x.is_empty]


def _whole(g):
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    return unary_union([Polygon(x.exterior) for x in _parts(g)])


def straight_across_steps(ring, mm_per_pt: float, *, outside=None, open_air=(), off_mm: float = 90.0, least_mm: float = 120.0) -> list[tuple[float, float]]:
    """The ring with each shallow step in one wall face run straight across: at a window the outline steps in to the glass and out again.

    Furniture left white against a window makes a deeper pocket. On a sheet that names its balconies (outside) a pocket with none of them in it
    is floor too, unless it is the open air beyond a lobby's own glass (open_air)."""
    from shapely.geometry import Polygon

    def is_floor(pts, depth) -> bool:
        if depth <= STEP_MM:
            return True
        g = Polygon(pts).buffer(0)
        return outside is not None and depth <= POCKET_MM and g.area * (mm_per_pt / 1000.0) ** 2 <= MAX_POCKET_M2 and not any(g.distance(p) * mm_per_pt <= 300.0 for p in outside) and not any(g.intersection(o).area > 0.3 * o.area for o in open_air)

    q = [tuple(p) for p in ring]
    q = q[:-1] if q[0] == q[-1] else q
    if not Polygon(q).exterior.is_ccw:
        q = q[::-1]
    again = True
    while again:
        again, n = False, len(q)
        for i in range(n):
            a, b = q[i - 1], q[i]
            run = math.dist(a, b)
            if run * mm_per_pt < least_mm:
                continue
            ux, uy = (b[0] - a[0]) / run, (b[1] - a[1]) / run

            def seen(p, b=b, ux=ux, uy=uy):
                return ((p[0] - b[0]) * ux + (p[1] - b[1]) * uy) * mm_per_pt, ((p[1] - b[1]) * ux - (p[0] - b[0]) * uy) * mm_per_pt

            for k in range(2, min(60, n - 2)):
                (x, y), (x2, y2) = seen(q[(i + k) % n]), seen(q[(i + k + 1) % n])
                if x > 2.0 * STEP_SPAN_MM:
                    break
                if 0 < x <= STEP_SPAN_MM and abs(y) <= off_mm and x2 - x >= least_mm and abs(y2 - y) <= 0.05 * (x2 - x):
                    between = [seen(q[(i + m) % n]) for m in range(1, k)]
                    deep = max(v for _u, v in between)
                    if min(v for _u, v in between) < -40.0 or (deep <= STEP_MM and not all(-40.0 <= u <= x + 40.0 for u, _v in between)) or not is_floor(
                            [q[(i + m) % n] for m in range(k + 1)], deep):
                        continue
                    drop = {(i + m) % n for m in range(1, k)}
                    q = [p for m, p in enumerate(q) if m not in drop]
                    again = True
                    break
            if again:
                break
    return q


def _up_to_its_window(space, mouth, lines, named, mm_per_pt: float):
    """The space behind an open end, cut off at the outermost line drawn right across it: the window or door that closes it. None if there is none."""
    from shapely.affinity import rotate
    from shapely.geometry import Point, box
    from shapely.ops import unary_union

    a, b = mouth.coords[0], mouth.coords[-1]
    if math.dist(a, b) * mm_per_pt < 600.0:
        return None
    turn = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
    g, base = rotate(space, -turn, origin=a), a[1]
    inward = 1.0 if g.representative_point().y > base else -1.0
    rows: dict[int, list] = {}
    for ln in lines:
        if ln.intersects(space):
            (x0, y0), (x1, y1) = rotate(ln, -turn, origin=a).coords
            if abs(y1 - y0) <= 0.03 * abs(x1 - x0) and abs(x1 - x0) * mm_per_pt >= 100.0:
                rows.setdefault(round((y0 + y1) / 2 * mm_per_pt / 20.0), []).append((min(x0, x1), max(x0, x1)))
    inside = [rotate(Point(p), -turn, origin=a) for p in named]
    right_across = []
    for row in sorted(rows, key=lambda v: inward * v):
        y = row * 20.0 / mm_per_pt
        if inward * (y - base) < -0.5 or any(inward * (y - p.y) >= 0 for p in inside):
            continue
        x0, _y, x1, _z = g.bounds
        across = [c for c in _parts(g.intersection(box(x0, y - 0.3, x1, y + 0.3)))]
        drawn = unary_union([box(u, y - 0.3, v, y + 0.3) for u, v in rows[row]]).buffer(60.0 / mm_per_pt, join_style=2)
        wide = sum(c.bounds[2] - c.bounds[0] for c in across)
        if wide * mm_per_pt >= 600.0 and sum(c.intersection(drawn).area for c in across) >= 0.9 * sum(c.area for c in across):
            right_across.append(y)
    if not right_across:
        return None
    # glass is two lines or more close together; one line alone may be only a slab's edge beyond it
    y = next((v for v in right_across if any(30.0 <= inward * (o - v) * mm_per_pt <= 250.0 for o in right_across)), right_across[0])
    x0, _y, x1, _z = g.bounds
    return rotate(g.intersection(box(x0 - 1, min(y, y + inward * 1e4), x1 + 1, max(y, y + inward * 1e4))), turn, origin=a)


def doors_and_glass_between_walls(lines, walls, mm_per_pt: float) -> list[Any]:
    """Two lines close together that both run from one solid wall to another: the door, roller door or glass that closes the opening.

    One line alone may be a tile joint, a step or a slab's edge, so it closes nothing, unless a door leaf as long as it stands open at its end."""
    import shapely
    from shapely.geometry import LineString, Point
    from shapely.ops import unary_union
    from shapely.strtree import STRtree

    pt = 1.0 / mm_per_pt
    near, thick = walls.buffer(DOOR_ENDS_MM * pt, join_style=2), walls.buffer(1.0)
    shapely.prepare(near)
    spans = [ln for ln in lines if DOOR_SPAN_MM[0] <= ln.length * mm_per_pt <= DOOR_SPAN_MM[1]
             and near.covers(Point(ln.coords[0])) and near.covers(Point(ln.coords[-1])) and ln.intersection(thick).length <= 0.25 * ln.length]
    if not spans:
        return []
    tree, out = STRtree(spans), []
    ends = STRtree([Point(c) for ln in lines for c in (ln.coords[0], ln.coords[-1])])
    for i, a in enumerate(spans):
        (ax, ay), (bx, by) = a.coords[0], a.coords[-1]
        ux, uy = (bx - ax) / a.length, (by - ay) / a.length
        if a.length * mm_per_pt <= SWING_DOOR_MM:
            leaves = (lines[k // 2] for c in (a.coords[0], a.coords[-1]) for k in ends.query(Point(c).buffer(DOOR_ENDS_MM * pt), predicate="intersects"))
            if any(0.7 * a.length <= g.length <= 1.1 * a.length
                   and abs((g.coords[-1][0] - g.coords[0][0]) * ux + (g.coords[-1][1] - g.coords[0][1]) * uy) <= 0.5 * g.length for g in leaves):
                out.append(a.buffer(20.0 * pt, cap_style=2))
        for j in tree.query(a.buffer(DOOR_DEEP_MM[1] * pt)):
            if j <= i:
                continue
            along = [((x - ax) * ux + (y - ay) * uy, (y - ay) * ux - (x - ax) * uy) for x, y in (spans[j].coords[0], spans[j].coords[-1])]
            off = [abs(v) * mm_per_pt for _u, v in along]
            if abs(along[0][1] - along[1][1]) > 0.02 * spans[j].length or not all(DOOR_DEEP_MM[0] <= v <= DOOR_DEEP_MM[1] for v in off):
                continue
            lo, hi = sorted(u for u, _v in along)
            if min(hi, a.length) - max(lo, 0.0) >= 0.9 * max(a.length, spans[j].length):
                q = list(spans[j].coords)
                out.append(unary_union([a, spans[j], LineString([a.coords[0], q[0]]), LineString([a.coords[-1], q[-1]])]).convex_hull)
    return out


def _fills(drawings) -> dict[tuple, list]:
    fills: dict[tuple, list] = {}
    for d in drawings or ():
        if d.get("fill") and max(d["fill"]) < 0.99 or d.get("fill") and max(d["fill"]) - min(d["fill"]) >= 0.02:
            g = _shape_of(d)
            if g is not None and g.area > 0:
                fills.setdefault(tuple(round(float(v), 2) for v in d["fill"]), []).append(g)
    return fills


def _grey_walls(fills, mm_per_pt: float) -> tuple[tuple | None, list]:
    """The walls: the grey that draws the longest run of wall-thick shapes."""
    walls_of = {c: [g for g in gs if 2.0 * g.area / g.length * mm_per_pt <= MAX_WALL_MM] for c, gs in fills.items() if max(c) - min(c) <= 0.08 and 0.2 <= max(c) <= 0.75}
    runs = {c: sum(g.length for g in gs if 2.0 * g.area / g.length * mm_per_pt >= 60.0) / 2000.0 * mm_per_pt for c, gs in walls_of.items()}
    tone = max(runs, key=runs.get, default=None)
    return (tone, walls_of[tone]) if tone is not None and runs[tone] >= LEAST_WALL_RUN_M else (None, [])


LIFT_SIDE_MM = (1400.0, 3600.0)
NO_FLOOR_WORDS = {"VOID": "void", "LIFT": "lift_shaft"}


def crossed_boxes(drawings, *, mm_per_pt: float) -> list[Any]:
    """Lift shafts: a box of a lift's size, at any angle, with a line from corner to corner both ways."""
    from shapely.geometry import Polygon

    least, most = (v * math.sqrt(2.0) / mm_per_pt for v in LIFT_SIDE_MM)
    lines = []
    for d in drawings or ():
        for it in d.get("items") or ():
            if it[0] == "l":
                a, b = ((float(p[0]), float(p[1])) for p in it[1:3])
                if least <= math.dist(a, b) <= most:
                    lines.append(((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0, a, b))
    lines.sort()
    near, out = 40.0 / mm_per_pt, []
    for i, (x, y, a, b) in enumerate(lines):
        for x2, y2, c, d in lines[i + 1:]:
            if x2 - x > near:
                break
            if abs(y2 - y) > near or abs(math.dist(a, b) - math.dist(c, d)) > near:
                continue
            sides = sorted((math.dist(a, c), math.dist(c, b)))
            if LIFT_SIDE_MM[0] <= sides[0] * mm_per_pt and sides[1] * mm_per_pt <= LIFT_SIDE_MM[1]:
                box = Polygon([a, c, b, d])
                if not any(box.intersection(g).area > 0.5 * box.area for g in out):
                    out.append(box)
    return out


def no_floor_names(words) -> list[list[Any]]:
    """Where the plan says there is no floor: [["void" or "lift_shaft", x, y]]."""
    said = ((re.sub(r"[^A-Z]", "", str(w[4]).upper()), w) for w in words or ())
    return [[NO_FLOOR_WORDS[t], round((float(w[0]) + float(w[2])) / 2, 1), round((float(w[1]) + float(w[3])) / 2, 1)] for t, w in said if t in NO_FLOOR_WORDS]


def solid_grey_walls(drawings, *, mm_per_pt: float) -> list[Any]:
    """The solid walls an outline of tinted floors was proved from, and the lift shafts between them, which are no floor either."""
    return _grey_walls(_fills(drawings), mm_per_pt)[1] + crossed_boxes(drawings, mm_per_pt=mm_per_pt)


def envelope_of_tinted_floors(envelope, drawings, words, *, mm_per_pt: float) -> dict[str, Any]:
    """Read from walls and floors alone; where that leaves something named outside the line, read again with the doors drawn in the walls."""
    first = _read(envelope, drawings, words, mm_per_pt=mm_per_pt)
    if first.get("tinted_floor_reading") != "a_name_or_floor_is_outside_the_line":
        return first
    again = _read(envelope, drawings, words, mm_per_pt=mm_per_pt, close_at_doors=True)
    return again if again.get("status") == "CANDIDATE" else first


def _read(envelope, drawings, words, *, mm_per_pt: float, close_at_doors: bool = False) -> dict[str, Any]:
    from shapely.geometry import LineString, Point, Polygon
    from shapely.ops import linemerge, unary_union

    if envelope.get("status") == "CANDIDATE" or not mm_per_pt:
        return dict(envelope)
    s, pt = mm_per_pt / 1000.0, 1.0 / mm_per_pt
    named = [(str(w[4]).strip(" ,."), Point((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)) for w in words or ()]
    flats = [p for t, p in named if FLAT_TAG_RE.fullmatch(t)]
    if len(flats) < FEWEST_FLATS:
        return dict(envelope)
    rooms = [p for t, p in named if ROOM_RE.fullmatch(t)]
    shared = [p for t, p in named if SHARED_RE.fullmatch(t)]
    outside = [p for t, p in named if OUTSIDE_RE.search(t)]

    fills = _fills(drawings)
    tone, wall_shapes = _grey_walls(fills, mm_per_pt)
    if not wall_shapes:
        return dict(envelope, tinted_floor_reading="no_solid_grey_walls")
    walls = unary_union(wall_shapes)
    tints = {c: [g for g in gs if g.area * s * s >= 0.5] for c, gs in fills.items() if c != tone and max(c) - min(c) >= 0.02}
    reach = 1000.0 * pt
    floors = [g for c, gs in tints.items() if any(g.distance(p) <= reach for g in gs for p in (*flats, *rooms))
              and not any(g.contains(p) for g in gs for p in outside) for g in gs]
    # a basement tints nothing: there the solid walls must close by themselves round every bay, stair and lift named

    def closed(g, r, join):
        return _whole(g.buffer(r, join_style=join).buffer(-r, join_style=join))

    lines = [LineString([(float(it[1][0]), float(it[1][1])), (float(it[2][0]), float(it[2][1]))]) for d in drawings or () for it in d.get("items") or ()
             if it[0] == "l" and math.dist((it[1][0], it[1][1]), (it[2][0], it[2][1])) * mm_per_pt >= 100.0]
    doors = doors_and_glass_between_walls(lines, walls, mm_per_pt) if close_at_doors else []
    while True:
        body = closed(unary_union([walls, *floors, *doors]), TOUCH_MM * pt, 2)
        rooms_of_air = [g for g in _parts(body.difference(unary_union([walls, *floors, *doors]).buffer(TOUCH_MM * pt, join_style=2))) if any(g.contains(p) for p in outside)]
        kept = [d for d in doors if not any(g.distance(d) <= 2.0 * TOUCH_MM * pt for g in rooms_of_air)]
        if len(kept) == len(doors):
            break
        doors = kept                          # glass round a balcony closes the balcony, not the building
    body = body.buffer(-BLADE_MM * pt, join_style=2).buffer(BLADE_MM * pt, join_style=2)
    at_windows = straight = 0
    open_air: list[Any] = []
    for way in WAYS_IN_MM:
        left = [p for p in shared if not body.contains(p)]
        if not left:
            break
        got = []
        for g in _parts(closed(body, way * pt / 2.0, 1).difference(body).buffer(-0.3).buffer(0.4)):
            if any(g.contains(p) for p in left) and not any(g.contains(p) for p in outside):
                mouth = g.boundary.difference(body.buffer(1.0))
                mouth = linemerge(mouth) if mouth.geom_type == "MultiLineString" else mouth
                ends = [ln for ln in getattr(mouth, "geoms", [mouth]) if len(ln.coords) >= 2 and ln.length * mm_per_pt >= 600.0]
                g = unary_union([g, *(Polygon(ln.coords).buffer(1.2, join_style=2) for ln in ends if len(ln.coords) >= 3)])
                for ln in ends:
                    cut = _up_to_its_window(g, ln, lines, [p for p in left if g.contains(p)], mm_per_pt)
                    if cut is not None:
                        open_air += [o for o in _parts(g.difference(cut)) if o.area * s * s >= 0.5]
                    at_windows, straight, g = (at_windows + 1, straight, cut) if cut is not None else (at_windows, straight + 1, g)
                got.append(g)
        body = _whole(unary_union([body.buffer(0.05), *got]))
    parts = sorted((Polygon(straight_across_steps(g.exterior.coords, mm_per_pt, outside=outside if len(outside) >= FEWEST_FLATS else None, open_air=open_air)).buffer(0) for g in _parts(body.simplify(0.3)) if g.area * s * s >= LEAST_BUILDING_M2),
                   key=lambda g: -g.area)
    held = unary_union(parts)
    left_out = sum(not held.contains(p) for p in (*flats, *rooms, *shared) if held.is_empty or held.convex_hull.buffer(reach).contains(p))
    # a schedule beside the plan lists the flats again; a flat printed only outside the line is one the line missed
    inside = {t for t, p in named if held.contains(p)}
    left_out += sum(1 for t, p in named if FLAT_TAG_RE.fullmatch(t) and t not in inside)
    beyond = sum(g.difference(held).area for g in floors) / max(sum(g.area for g in floors), 1e-9)
    if not parts or left_out or beyond > 0.01 or any(held.contains(p) for p in outside) or any(g.geom_type != "Polygon" for g in parts):
        return dict(envelope, tinted_floor_reading="a_name_or_floor_is_outside_the_line", names_left_out=left_out, tinted_floor_outside_share=round(beyond, 4))
    x0, y0, x1, y1 = parts[0].bounds
    rings = [[[round(x, 3), round(y, 3)] for x, y in g.exterior.coords] for g in parts]
    return dict({k: envelope[k] for k in ("schema_version", "review_only", "quantity_authorized", "commercial_publishable") if k in envelope},
                basis=BASIS, status="CANDIDATE", reason=None, perimeter_m=round(sum(g.exterior.length for g in parts) * s, 3),
                footprint_area_m2=round(sum(g.area for g in parts) * s * s, 3), bbox_m=[round((x1 - x0) * s, 3), round((y1 - y0) * s, 3)],
                outer_ring_pdf_pts=rings[0], **({"other_outer_rings_pdf_pts": rings[1:]} if rings[1:] else {}),
                named_dwellings=len(flats), indoor_room_coverage=None, closed_opening_count=0,
                shared_ends_closed_at_their_window=at_windows, shared_ends_closed_straight_across=straight, doors_drawn_between_walls=len(doors))
