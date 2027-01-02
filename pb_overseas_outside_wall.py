"""The outside wall on plans from overseas, found by coming in from outside the house until a wall stops the way.

British plans hatch a cavity wall between two heavy lines and break a shared wall off with a mark, so its outer face is open at the end and
an outline closed line by line jumps to the inner face. American plans fill their walls grey. Coming in from outside, a small break does not
let anything through, and the line met first is the outer face. The outline stands only when it lies on drawn walls and openings nearly all
the way round and every room is inside it, and it takes the place of another only when it lies on the walls better than that one.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

OVERSEAS = ("GB", "US", "CA", "NZ")
BREAKS_MM = (150.0, 320.0, 480.0)       # the break in a wall line that lets nothing through: a shared wall is open at its end by its own width
ON_A_WALL_MM = 40.0
BLADE_MM = 420.0                        # a fence, fin or free-standing wall is no wider than this
MIN_OUTLINE_M2 = 9.0
ROOMS_INSIDE = 0.98
MAX_OFF_THE_WALLS = 0.05
MAX_OPEN_STRETCH_MM = 2400.0
BETTER_BY = 0.01
MIN_DOOR_MM, WIDEST_DOORS_MM = 320.0, 6200.0
BEHIND_A_DOOR_MM = 600.0                # the room starts no further behind the wall's outer face than a thick wall
CUT_CORNER_MM = 700.0
NARROW_MM = 1800.0
THINNEST_WALL_MM = 60.0
MIN_ANGLED_MM = 500.0                   # a hatch line across a wall is shorter
NEXT_ROOM_MM = 3000.0
ROUND_A_NAME_MM = 1200.0
SAME_LENGTH_MM = 150.0
INSIDE_WALL_PT = 0.7
TO_ITS_WALLS_MM = 200.0                 # a porch is read a little inside the walls round it
WALL_SHADES = (0.25, 0.8)               # a grey fill; black is lettering, arrows and north points, and lighter is floor


def _polygons(shape) -> list:
    return [g for g in getattr(shape, "geoms", [shape]) if g.geom_type == "Polygon" and not g.is_empty]


def _thickened(lines, by: float):
    """The lines given a width. Taken one by one and then joined: a big sheet's thousands of crossing lines at once take minutes."""
    import shapely

    return shapely.union_all(shapely.buffer(shapely.get_parts(lines), by, join_style="mitre", cap_style="square"))


def _corners(quad) -> list[tuple[float, float]]:
    return [tuple(c)[:2] for c in ([quad.ul, quad.ur, quad.lr, quad.ll] if hasattr(quad, "ul") else quad)]


def _carry_on(rings: list, start, end) -> None:
    if rings[-1] and math.dist(rings[-1][-1], start) > 0.05:
        rings.append([])
    rings[-1] += [end] if rings[-1] else [start, end]


def _grey_walls(drawings, mm_per_pt: float) -> list:
    """The filled shapes no wider than a wall, in the grey this sheet fills its walls with."""
    from shapely.geometry import Polygon, box

    half, out = BLADE_MM / 2 / mm_per_pt, []
    for d in drawings:
        fill = d.get("fill")
        if not fill or max(fill) - min(fill) > 0.06 or not WALL_SHADES[0] <= sum(fill) / len(fill) <= WALL_SHADES[1]:
            continue
        rings: list[list] = [[]]                # one fill can hold many walls, each its own ring
        for item in d.get("items") or ():
            if item[0] == "re":
                r = item[1]
                out.append(box(min(r[0], r[2]), min(r[1], r[3]), max(r[0], r[2]), max(r[1], r[3])))
            elif item[0] == "qu":
                out.append(Polygon(_corners(item[1])).buffer(0))
            elif item[0] == "l":
                _carry_on(rings, tuple(item[1]), tuple(item[2]))
            elif item[0] == "c":
                _carry_on(rings, tuple(item[1]), tuple(item[4]))
        out += [Polygon(points).buffer(0) for points in rings if len(points) >= 3]
    return [g for shape in out for g in _polygons(shape) if g.area > 0 and g.buffer(-half, join_style=2).is_empty]


def _lines_of(drawings, weight: float, roi, mm_per_pt: float) -> list:
    """Every black or grey stroke at least this heavy, straight at any angle."""
    from shapely.geometry import LineString

    out, angled = [], []
    for d in drawings:
        colour = d.get("color")
        if (d.get("width") or 0.0) < 0.97 * weight or "s" not in str(d.get("type") or "") or not colour or max(colour) - min(colour) > 0.06 or max(colour) > 0.75:
            continue
        for item in d.get("items") or ():
            if item[0] == "l":
                pairs = [(item[1], item[2])]
            elif item[0] == "re":
                x0, y0, x1, y1 = (float(v) for v in tuple(item[1])[:4])
                c = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
                pairs = list(zip(c, c[1:] + c[:1]))
            elif item[0] == "qu":                    # a wall drawn as its four corners
                c = _corners(item[1])
                short, long = sorted((math.dist(c[0], c[1]) * mm_per_pt, math.dist(c[1], c[2]) * mm_per_pt))
                if not THINNEST_WALL_MM <= short <= BLADE_MM + 80.0 or long < 2.5 * short:          # a door's leaf is thinner, a basin is not so long
                    continue
                pairs = list(zip(c, c[1:] + c[:1]))
            else:
                continue
            for a, b in pairs:
                a, b = tuple(a)[:2], tuple(b)[:2]
                askew = min(abs(a[0] - b[0]), abs(a[1] - b[1])) > 0.05
                if askew and math.dist(a, b) * mm_per_pt < MIN_ANGLED_MM:
                    continue
                if a != b and (roi is None or all(roi[0] - 1 <= x <= roi[2] + 1 and roi[1] - 1 <= y <= roi[3] + 1 for x, y in (a, b))):
                    (angled if askew else out).append(LineString([a, b]))
    return out + [line for n, line in enumerate(angled) if any(_other_face(line, other, mm_per_pt) for m, other in enumerate(angled) if m != n)]


def _other_face(line, other, mm_per_pt: float) -> bool:
    """An angled wall has two faces side by side; the arrow from a note has none."""
    (ax, ay), (bx, by) = line.coords
    (cx, cy), (dx, dy) = other.coords
    ux, uy, vx, vy = bx - ax, by - ay, dx - cx, dy - cy
    if abs(ux * vy - uy * vx) > 0.02 * math.hypot(ux, uy) * math.hypot(vx, vy):
        return False
    return 50.0 <= line.distance(other) * mm_per_pt <= BLADE_MM + 80.0


def _polygon(region):
    from shapely.geometry import Polygon

    return Polygon(region["polygon_pdf_pts"]).buffer(0)


def _off_the_walls(rings, walls, mm_per_pt: float) -> tuple[float, float]:
    """The share of the outline that lies on no wall or opening, and its longest such stretch in mm."""
    from shapely.ops import unary_union

    line = unary_union([g.exterior for g in rings])
    reach = ON_A_WALL_MM / mm_per_pt
    off = line.difference(walls.intersection(line.buffer(2 * reach, join_style=2)).buffer(reach, join_style=2, cap_style=3))
    bare = [g.length for g in getattr(off, "geoms", [off]) if not g.is_empty]
    return sum(bare) / line.length, max(bare, default=0.0) * mm_per_pt


def _levels(lines) -> list[tuple[int, float, float, float]]:
    """The level or upright lines as (axis, level, from, to)."""
    out = []
    for line in lines:
        (x0, y0), (x1, y1) = line.coords[0], line.coords[-1]
        if abs(y1 - y0) <= 0.05 and abs(x1 - x0) > 0.5:
            out.append((0, (y0 + y1) / 2, min(x0, x1), max(x0, x1)))
        elif abs(x1 - x0) <= 0.05 and abs(y1 - y0) > 0.5:
            out.append((1, (x0 + x1) / 2, min(y0, y1), max(y0, y1)))
    return out


def _wide_doors(lines, rooms, mm_per_pt: float) -> list:
    """Where a wall's face stops and goes on in the same line within the width of folding doors, with a room right behind it all the way."""
    from shapely.geometry import LineString

    runs: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
    for axis, level, lo, hi in _levels(lines):
        runs.setdefault((axis, round(level * 2)), []).append((lo, hi, level))
    behind, out = rooms.buffer(BEHIND_A_DOOR_MM / mm_per_pt, join_style=2), []
    for (axis, _key), pieces in runs.items():
        pieces.sort()
        reach = pieces[0][1]
        for lo, hi, level in pieces[1:]:
            if MIN_DOOR_MM <= (lo - reach) * mm_per_pt <= WIDEST_DOORS_MM:
                line = LineString([(reach, level), (lo, level)] if axis == 0 else [(level, reach), (level, lo)])
                if line.intersection(behind).length >= 0.95 * line.length:
                    out.append(line)
            reach = max(reach, hi)
    return out


def _square_corners(ring, mm_per_pt: float):
    """A corner cut off where two wall faces stop a little short of each other goes out to where they meet."""
    from shapely.geometry import Polygon

    points = [tuple(p) for p in ring.exterior.coords[:-1]]
    most = CUT_CORNER_MM / mm_per_pt
    for _ in range(len(points)):
        n = len(points)
        if n < 5:
            break
        for k in range(n):
            a, b, c, d = (points[(k + m) % n] for m in range(4))
            dx, dy = abs(c[0] - b[0]), abs(c[1] - b[1])
            if min(dx, dy) < 0.05 or max(dx, dy) > most:
                continue
            before, after = (abs(b[0] - a[0]), abs(b[1] - a[1])), (abs(d[0] - c[0]), abs(d[1] - c[1]))
            if before[1] < 0.05 and after[0] < 0.05:
                corner = (c[0], b[1])
            elif before[0] < 0.05 and after[1] < 0.05:
                corner = (b[0], c[1])
            else:
                continue
            drop = {(k + 1) % n, (k + 2) % n}
            points = [corner if m == (k + 1) % n else q for m, q in enumerate(points) if m not in drop or m == (k + 1) % n]
            break
        else:
            break
    again = Polygon(points)
    return again if again.is_valid and again.area > 0 else ring


def _not_the_house(shape, heavy, thick, rooms, names, mm_per_pt: float):
    """A canopy, a step or a pair of dimension lines against the wall: beyond a wall's own line, no room in it, and its edge not drawn as a wall."""
    from shapely.geometry import Point

    on, half = ON_A_WALL_MM / mm_per_pt, NARROW_MM / 2 / mm_per_pt
    broad = shape.buffer(-half, join_style=2).buffer(half * 1.0001, join_style=2)
    pieces = _polygons(shape.difference(thick)) + _polygons(shape.difference(broad))
    goes, edges = [], shape.exterior.buffer(2 * on, join_style=2)
    drawn = _thickened(heavy.intersection(edges), 2 * on)
    for piece in pieces:
        if piece.area * mm_per_pt ** 2 < 2e4 or piece.intersection(rooms).area > 0.1 * piece.area or any(piece.contains(Point(n)) for n in names):
            continue
        edge = shape.exterior.intersection(piece.buffer(2 * on))
        if edge.length * mm_per_pt > 500 and edge.difference(drawn).length > 0.5 * edge.length:
            goes.append(piece)
    for piece in goes:
        # a cupboard that opens outdoors fills a corner of the house: without it there is more wall, not less
        kept = _polygons(shape.difference(piece.buffer(1.5 * on, join_style=2)))
        less = max(kept, key=lambda g: g.area, default=None)
        if less is not None and less.length * mm_per_pt < shape.length * mm_per_pt + SAME_LENGTH_MM:
            shape = less
    return shape


def _out_to_its_walls(outdoors, walls, mm_per_pt: float):
    """A porch as far as the walls round it."""
    import shapely

    grown = outdoors.buffer(TO_ITS_WALLS_MM / mm_per_pt, join_style=2).difference(_thickened(walls, 0.1))
    return shapely.union_all([outdoors, *(g for g in _polygons(grown) if g.intersection(outdoors).area > 0.5 * g.area)])


def _from_outside(barrier, outdoors, rooms, break_mm: float, mm_per_pt: float) -> list:
    """What nothing from outside reaches, the free-standing walls left out."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    half, blade = break_mm / 2 / mm_per_pt, BLADE_MM / 2 / mm_per_pt
    thick = _thickened(barrier, half)
    shut = unary_union([Polygon(g.exterior) for g in _polygons(thick)]).buffer(-half, join_style=2)
    if outdoors is not None:
        shut = shut.difference(outdoors)
    shut = shut.buffer(-blade, join_style=2).buffer(blade * 1.0001, join_style=2).intersection(shut).simplify(0.05)
    return [Polygon(g.exterior) for g in _polygons(shut) if g.intersection(rooms).area > 0.2 * g.area and g.area * (mm_per_pt / 1000) ** 2 >= MIN_OUTLINE_M2]


def _indoors_and_outdoors(regions, names, frames):
    """The rooms read, and the porches and decks. A room read on through its front door onto the porch is parted from it at that door."""
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union

    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE, _all_outdoors

    doors, inside, outside = unary_union([f.buffer(0.5, join_style=2) for f in frames]), [], []
    for r in regions or ():
        if len(r.get("polygon_pdf_pts") or ()) < 3 or r.get("role") != "named_region":
            continue
        name, whole = str(r.get("display_name") or ""), Polygon(r["polygon_pdf_pts"]).buffer(0)
        if _all_outdoors(name):
            outside.append(whole)
            continue
        porches = []
        if OUTDOOR_SPACE_RE.search(name):
            for part in _polygons(whole.difference(doors)):
                here = [bool(OUTDOOR_SPACE_RE.search(str(n[0]))) for n in names if part.contains(Point(n[1], n[2]))]
                if here and all(here):
                    porches.append(part)
        outside += porches
        inside.append(whole.difference(unary_union(porches).buffer(0.5, join_style=2)) if porches else whole)
    return unary_union(inside), unary_union(outside)


def outside_wall_overseas(envelope: Mapping[str, Any], drawings: Sequence[Mapping[str, Any]], openings: Sequence[Mapping[str, Any]],
                          regions: Sequence[Mapping[str, Any]], names: Sequence[Any], *, mm_per_pt: float, region_of_interest=None) -> dict[str, Any]:
    from pb_imperial_sheets import country_of_the_plans, reading_feet

    if country_of_the_plans() not in OVERSEAS and not reading_feet() or not mm_per_pt:
        return envelope
    import shapely
    from shapely.geometry import Point, Polygon, box

    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE, _level_at_openings, _line_weights

    glazed = [tuple(float(v) for v in o["bounds_pdf_pts"]) for o in openings or () if len(o.get("bounds_pdf_pts") or ()) == 4]
    frames = [box(*b) for b in glazed]
    indoors, outdoors = _indoors_and_outdoors(regions, names, frames)
    if indoors.is_empty:
        return envelope
    unread = [(float(n[1]), float(n[2])) for n in names or () if not OUTDOOR_SPACE_RE.search(str(n[0])) and not indoors.contains(Point(n[1], n[2]))
              and indoors.distance(Point(n[1], n[2])) * mm_per_pt <= NEXT_ROOM_MM]
    site = indoors.buffer(NEXT_ROOM_MM * 1.5 / mm_per_pt, join_style=2).envelope
    spaces = shapely.union_all([indoors, *(Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if r.get("role") != "named_region" and len(r.get("polygon_pdf_pts") or ()) >= 3),
                                *(Point(n).buffer(ROUND_A_NAME_MM / mm_per_pt) for n in unread)])
    grey = [g for g in _grey_walls(drawings, mm_per_pt) if g.intersects(site)]
    weights = _line_weights(drawings, mm_per_pt)
    best = None
    for weight in weights:
        lines = [line for line in _lines_of(drawings, weight, region_of_interest, mm_per_pt) if line.intersects(site)]
        if len(lines) < 4:
            continue
        if weight == weights[0]:
            strong = lines
        doors = _wide_doors(lines, spaces, mm_per_pt)
        walls = shapely.union_all([*lines, *doors, *grey, *frames])
        heavy = shapely.union_all([*strong, *doors, *grey, *frames])
        thick = _thickened(heavy, ON_A_WALL_MM / mm_per_pt)
        porches = None if outdoors.is_empty else _out_to_its_walls(outdoors, walls, mm_per_pt)
        for break_mm in BREAKS_MM:
            parts = [_not_the_house(g, heavy, thick, indoors, unread, mm_per_pt) for g in _from_outside(walls, porches, indoors, break_mm, mm_per_pt)]
            parts = [_square_corners(_level_at_openings(g, glazed, mm_per_pt), mm_per_pt) for g in parts]
            parts = sorted((g for g in parts if g.geom_type == "Polygon"), key=lambda g: -g.area)
            together = shapely.union_all(parts) if parts else None
            if not parts or indoors.intersection(together).area < ROOMS_INSIDE * indoors.area:
                continue
            share, longest = _off_the_walls(parts, walls, mm_per_pt)
            if share > MAX_OFF_THE_WALLS or longest > MAX_OPEN_STRETCH_MM:
                continue
            missed = sum(not together.contains(Point(n)) for n in unread)
            if best and missed >= best[0]:
                # no more rooms in it: it is better only by taking in the rest of a wall, to its outer face
                more = together.difference(best[-1])
                if missed > best[0] or more.area * mm_per_pt ** 2 < 2e5 or best[-1].difference(together).area > 0.005 * best[-1].area or not more.buffer(
                        -(BLADE_MM / 2 + 20) / mm_per_pt, join_style=2).is_empty or (share - best[1]) * sum(g.length for g in parts) * mm_per_pt > 2 * break_mm:          # open at its two ends, nowhere else
                    continue
            best = (missed, share, parts, weight, break_mm, walls, together)
        if best and not best[0]:
            break
    if best is None:
        return envelope
    _missed, share, parts, weight, break_mm, walls, together = best
    if envelope.get("status") == "CANDIDATE":
        was = [Polygon(r).buffer(0) for r in (envelope["outer_ring_pdf_pts"], *(envelope.get("other_outer_rings_pdf_pts") or ()))]
        before, _longest = _off_the_walls([g for w in was for g in _polygons(w)], walls, mm_per_pt)
        old = shapely.union_all(was)
        more = together.difference(old)
        sound = (before <= share + BETTER_BY and indoors.intersection(old).area >= ROOMS_INSIDE * indoors.area and old.difference(together).area <= 0.02 * old.area
                 and sum(not old.contains(Point(n)) for n in unread) <= _missed)
        # one that is sound gives way only to the rest of its own wall, or to a corner of the house it had cut out
        rest_of_the_wall = more.area * mm_per_pt ** 2 >= 2e5 and more.buffer(-(BLADE_MM / 2 + 20) / mm_per_pt, join_style=2).is_empty
        corner = more.area >= 0.003 * old.area and sum(g.length for g in parts) < 0.99 * sum(g.length for w in was for g in _polygons(w))
        if sound and not rest_of_the_wall and not corner:
            return envelope
    s, (x0, y0, x1, y1) = mm_per_pt / 1000.0, parts[0].bounds
    rings = [[[round(x, 3), round(y, 3)] for x, y in g.exterior.coords] for g in parts]
    return dict({k: envelope[k] for k in ("schema_version", "review_only", "quantity_authorized", "commercial_publishable") if k in envelope},
                basis="first_wall_met_from_outside", status="CANDIDATE", reason=None, outline_stroke_pt=round(weight, 3),
                # the walls inside are often drawn lighter than the outside one, and the rooms are finished by this weight
                wall_stroke_pt=envelope.get("wall_stroke_pt") or round(min(weight, INSIDE_WALL_PT), 3), wall_break_closed_mm=break_mm,
                perimeter_m=round(sum(g.exterior.length for g in parts) * s, 3), footprint_area_m2=round(sum(g.area for g in parts) * s * s, 3),
                bbox_m=[round((x1 - x0) * s, 3), round((y1 - y0) * s, 3)], outer_ring_pdf_pts=rings[0],
                **({"other_outer_rings_pdf_pts": rings[1:]} if rings[1:] else {}),
                indoor_room_coverage=round(indoors.intersection(together).area / indoors.area, 4), outline_on_drawn_walls=round(1.0 - share, 4),
                closed_opening_count=len(openings or ()))


__all__ = ["outside_wall_overseas"]
