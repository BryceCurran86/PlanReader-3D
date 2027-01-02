"""Rooms on plans from overseas that were read as one though a wall stands between them.

Inside the outside wall, the space is parted again by the two faces of every wall, each doorway shut in line with its wall. A room read
across two such spaces is cut where the wall is, and what it had of a neighbour goes back to the neighbour. A single line is furniture, a
stair or a bath, not a wall, so it parts nothing. Rooms that already keep to their walls are left as they are.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from pb_overseas_outside_wall import OVERSEAS, _grey_walls, _levels, _lines_of, _polygons

LINE_MM, SMALL_BREAK_MM = 15.0, 60.0
DOORWAY_MM, WALL_MM = (550.0, 1300.0), (50.0, 480.0)
IN_LINE_MM = 40.0
SINGLE_LINE_MM = 45.0                   # two spaces this close have one line, or the edge of a bed, between them and not a wall
MIN_SIDE_MM = 300.0
MIN_PART_M2 = 1.0
MIN_SPACE_M2 = 0.3
LEAST_PIECE_M2 = 0.1
MOSTLY = 0.7
RIM_MM = 150.0
BATH_MM, BATH_RIM_MM = ((450.0, 900.0), (1050.0, 1900.0)), 130.0
FEWEST_TRACED, PEN_SHARE = 40, 0.5
SAME_PRINT_MM = 300.0                    # a name read twice, off the page and off the picture
SPILT_SHARE = 0.02
ISLAND_M2 = 4.5                         # a bed, a bath or a bench with two lines round it, and floor all round that
WIDEST_DOORWAY_MM = 1500.0
BASIS = "parted_by_the_walls_between"


def _applies(mm_per_pt) -> bool:
    from pb_imperial_sheets import country_of_the_plans, reading_feet

    return bool(mm_per_pt) and (country_of_the_plans() in OVERSEAS or reading_feet())


def _doorways(lines, mm_per_pt: float) -> list:
    """Where both faces of a wall stop and go on again together, a door's width apart."""
    from shapely.geometry import box

    runs: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
    for axis, level, lo, hi in _levels(lines):
        runs.setdefault((axis, round(level * 2)), []).append((lo, hi, level))
    gaps, out = [], []
    for (axis, _key), pieces in sorted(runs.items()):
        pieces.sort()
        reach = pieces[0][1]
        for lo, hi, level in pieces[1:]:
            if DOORWAY_MM[0] <= (lo - reach) * mm_per_pt <= DOORWAY_MM[1]:
                gaps.append((axis, level, reach, lo))
            reach = max(reach, hi)
    for n, (axis, level, lo, hi) in enumerate(gaps):
        for other, across, lo2, hi2 in gaps[n + 1:]:
            if axis == other and WALL_MM[0] <= abs(level - across) * mm_per_pt <= WALL_MM[1] and max(abs(lo - lo2), abs(hi - hi2)) * mm_per_pt < IN_LINE_MM:
                a, b, c, d = min(lo, lo2), min(level, across), max(hi, hi2), max(level, across)
                out.append(box(a, b, c, d) if axis == 0 else box(b, a, d, c))
    return out


def names_in_drawn_lettering(anchors: Sequence[Mapping[str, Any]], tokens: Sequence[Mapping[str, Any]]) -> list[tuple[str, float, float]]:
    """Room names on a sheet whose lettering is drawn as lines: the ones already known, and the country's own words for rooms."""
    from pb_imperial_sheets import country_of_the_plans, reading_feet
    from pb_overseas_room_names import known_name

    country = country_of_the_plans() or ("US" if reading_feet() else None)
    if country not in OVERSEAS:
        return []
    out = [(str(a["name"]), float(a["cx"]), float(a["cy"])) for a in anchors]
    for token in tokens:
        now = known_name(str(token.get("text") or ""), country)
        if now and not any(abs(token["cx"] - x) < 4.0 and abs(token["cy"] - y) < 4.0 for _n, x, y in out):
            out.append((now, float(token["cx"]), float(token["cy"])))
    return out


def rooms_named_together(anchors, tokens) -> int:
    """How many rooms an overseas plan names, each of "KITCHEN/DINING/LIVING" counted: a studio has few names and many uses. None elsewhere."""
    return len({part.strip() for name, _x, _y in names_in_drawn_lettering(anchors, tokens) for part in name.split("/") if part.strip()})


def _own_pen(drawings, envelope, region_of_interest, mm_per_pt: float) -> list | None:
    """Where the walls were told by their two faces, furniture was told with them. The pen that drew the outside wall drew the others too."""
    from shapely.geometry import Polygon

    traced = [d for d in drawings if _told_by_faces(d)]
    if len(traced) < FEWEST_TRACED:
        return None
    sheet = [d for d in drawings if not _told_by_faces(d)]
    ring = Polygon(envelope["outer_ring_pdf_pts"]).exterior
    beside, best = ring.buffer(LINE_MM / mm_per_pt), (0.0, None)
    for weight in sorted({round(float(d.get("width") or 0.0), 2) for d in sheet} - {0.0}):
        lines = _lines_of([d for d in sheet if abs(float(d.get("width") or 0.0) - weight) < 0.01], weight, region_of_interest, mm_per_pt)
        along = sum(line.intersection(beside).length for line in lines if line.intersection(beside).length > 0.9 * line.length)
        best = max(best, (along, weight, lines), key=lambda x: x[0])
    return best[2] if best[0] >= PEN_SHARE * ring.length else None


def _told_by_faces(d) -> bool:
    from pb_residential_one_weight_walls import WALL_PEN_PT

    return d.get("color") == (0.0, 0.0, 0.0) and d.get("width") == WALL_PEN_PT and len(d.get("items") or ()) == 1 and not d.get("seqno")


def _wall_lines(drawings, envelope, region_of_interest, mm_per_pt: float) -> tuple[list, list]:
    from shapely.geometry import LineString

    grey = _grey_walls(drawings, mm_per_pt)
    edges = [LineString(pair) for g in grey for pair in zip(g.exterior.coords, g.exterior.coords[1:])]
    lines = _own_pen(drawings, envelope, region_of_interest, mm_per_pt)
    if lines is None:
        lines = _lines_of(drawings, float(envelope.get("wall_stroke_pt") or 0.7), region_of_interest, mm_per_pt)
    return lines + edges, grey


def openings_not_through_walls(openings: Sequence[Mapping[str, Any]], drawings, envelope: Mapping[str, Any], *, mm_per_pt: float, region_of_interest=None) -> list:
    """A wide gap with no door or glass in it is not one opening when a wall runs across the middle of it."""
    from shapely.geometry import box

    openings = list(openings or ())
    if not _applies(mm_per_pt) or envelope.get("status") != "CANDIDATE":
        return openings
    lines = _levels(_wall_lines(drawings, envelope, region_of_interest, mm_per_pt)[0])
    edge, kept = 2 * IN_LINE_MM / mm_per_pt, []
    for o in openings:
        b = o.get("bounds_pdf_pts") or ()
        if o.get("kind") == "wall_gap_open" and len(b) == 4 and max(b[2] - b[0], b[3] - b[1]) * mm_per_pt > WIDEST_DOORWAY_MM:
            along = 0 if b[2] - b[0] >= b[3] - b[1] else 1
            across = {round(level, 1) for axis, level, lo, hi in lines if axis != along and b[along] + edge < level < b[along + 2] - edge
                      and lo < b[1 - along] - edge and hi > b[3 - along] + edge}
            if len(across) >= 2 and any(WALL_MM[0] <= abs(x - y) * mm_per_pt <= WALL_MM[1] for x in across for y in across):
                continue
        kept.append(o)
    return kept


def _spaces(envelope, drawings, openings, region_of_interest, mm_per_pt: float):
    """The floor between the faces of the walls, every doorway shut; and the whole of it inside the outside wall."""
    import shapely
    from shapely.geometry import Polygon, box

    whole = shapely.union_all([Polygon(r).buffer(0) for r in (envelope["outer_ring_pdf_pts"], *(envelope.get("other_outer_rings_pdf_pts") or ()))])
    lines, grey = _wall_lines(drawings, envelope, region_of_interest, mm_per_pt)
    lines = [line for line in lines if line.intersects(whole)]
    shut = [box(*o["bounds_pdf_pts"]) for o in openings if len(o.get("bounds_pdf_pts") or ()) == 4] + _doorways(lines, mm_per_pt)
    half, closed = LINE_MM / mm_per_pt, SMALL_BREAK_MM / mm_per_pt
    barrier = shapely.union_all([*(line.buffer(half, cap_style=3) for line in lines), *grey, *(b.buffer(half, join_style=2) for b in shut)])
    m2 = (mm_per_pt / 1000.0) ** 2
    # the hollow of a wall is a space between lines too, and no wider than a wall
    hollow = (WALL_MM[1] / 2 - LINE_MM - SMALL_BREAK_MM) / mm_per_pt
    found = [g.buffer(closed + half, join_style=2) for g in _polygons(whole.difference(barrier).buffer(-closed, join_style=2)) if not g.buffer(-hollow, join_style=2).is_empty]
    found = sorted((g for g in found if g.area * m2 >= 0.05), key=lambda g: -g.area)
    near, least = SINGLE_LINE_MM / mm_per_pt, MIN_SIDE_MM / mm_per_pt
    joined: list = []
    while found:
        g, rest, grew = found.pop(0), [], True
        while grew:
            grew, rest = False, []
            reach = g.buffer(near, join_style=2)
            for other in found:
                if reach.intersects(other) and (other.area * m2 <= ISLAND_M2 and Polygon(g.exterior).contains(other) or reach.intersection(other.exterior).length >= least):
                    g, grew = shapely.union_all([g, other]).buffer(near, join_style=2).buffer(-near, join_style=2), True
                    g = max(_polygons(g), key=lambda x: x.area)
                    reach = g.buffer(near, join_style=2)
                else:
                    rest.append(other)
            found = rest
        joined.append(Polygon(g.exterior, [h for h in g.interiors if Polygon(h).area * m2 > ISLAND_M2]))
    joined = [g for g in joined if not any(o is not g and o.area > g.area and o.intersection(g).area > 0.9 * g.area for o in joined)]
    return [g for g in joined if g.area * m2 >= MIN_SPACE_M2], whole


def printed_at(names) -> list[tuple[str, Any]]:
    from shapely.geometry import Point

    return [(str(n[0]).strip(), Point(float(n[1]), float(n[2]))) for n in names or ()]


def _no_name(region) -> bool:
    return not region.get("labels") or "no name on plan" in str(region.get("display_name"))


def _with_the_floor_under_the_bath(regions, spaces, printed, openings, mm_per_pt: float) -> list[dict[str, Any]]:
    """A space the size of a bath, a bath's rim away from a bathroom, with no door and no name, is a bath. The floor goes on under it."""
    import math

    import shapely
    from shapely.geometry import Polygon, box

    from pb_residential_planted_ground import _with_shape

    m2, out = (mm_per_pt / 1000.0) ** 2, list(regions)
    doors = [box(*o["bounds_pdf_pts"]) for o in openings if len(o.get("bounds_pdf_pts") or ()) == 4]
    for space in spaces:
        corners = list(space.minimum_rotated_rectangle.exterior.coords)
        sides = sorted(math.dist(a, b) * mm_per_pt for a, b in (corners[:2], corners[1:3]))
        if not all(low <= side <= high for side, (low, high) in zip(sides, BATH_MM)) or any(space.covers(at) for _said, at in printed):
            continue
        if any(d.distance(space) * mm_per_pt <= BATH_RIM_MM for d in doors):
            continue
        rooms = [(Polygon(r["polygon_pdf_pts"]).buffer(0), k) for k, r in enumerate(out) if r.get("role") == "named_region" and len(r.get("polygon_pdf_pts") or ()) >= 3
                 and {"BATHROOM", "ENSUITE"} & set(str(r.get("display_name")).split(" / "))]
        room, k = min(rooms, key=lambda x: x[0].distance(space), default=(None, None))
        if room is None or not 0 < (rim := room.distance(space)) * mm_per_pt <= BATH_RIM_MM:
            continue
        if room.buffer(1.2 * rim, join_style=2).intersection(space.exterior).length * mm_per_pt < 0.8 * sides[0]:
            continue                                                         # it only touches at a corner
        others = [Polygon(r["polygon_pdf_pts"]).buffer(0) for n, r in enumerate(out) if n != k and len(r.get("polygon_pdf_pts") or ()) >= 3 and _no_name(r)]
        named = [Polygon(r["polygon_pdf_pts"]).buffer(0) for n, r in enumerate(out) if n != k and len(r.get("polygon_pdf_pts") or ()) >= 3 and not _no_name(r)]
        bath = space.buffer(rim, join_style=2).difference(shapely.union_all(named))
        whole = max(_polygons(shapely.union_all([room, bath]).buffer(0.3, join_style=2).buffer(-0.3, join_style=2)), key=lambda g: g.area)
        out[k] = {**_with_shape(out[k], whole, m2), "room_basis": BASIS}
        inside = [o for o in others if o.intersection(bath).area > MOSTLY * o.area]
        out = [r for r in out if not _no_name(r) or len(r.get("polygon_pdf_pts") or ()) < 3 or not any(Polygon(r["polygon_pdf_pts"]).buffer(0).equals(o) for o in inside)]
    return out


def _rooms_of_the_spaces(regions, names, spaces, whole, m2: float, mm_per_pt: float) -> list[dict[str, Any]]:
    """On a sheet whose furniture was taken for walls, the rooms are the spaces themselves, each with the names printed in it."""
    import shapely
    from shapely.geometry import Point, Polygon

    from pb_residential_planted_ground import _with_shape

    old = [(r, Polygon(r["polygon_pdf_pts"]).buffer(0)) for r in regions if len(r.get("polygon_pdf_pts") or ()) >= 3]
    printed = [(str(n[0]).strip(), Point(float(n[1]), float(n[2]))) for n in names]
    out = [r for r, s in old if r.get("role") == "named_region" and s.intersection(whole).area < 0.5 * s.area and any(s.covers(at) for _said, at in printed)]
    for k, place in enumerate(spaces):
        inside = list(dict.fromkeys(said for said, at in printed if place.buffer(LINE_MM / mm_per_pt).covers(at)))
        under = sorted((x for x in old if x[1].intersection(place).area > 0), key=lambda x: -x[1].intersection(place).area)
        base = under[0][0] if under else {"vertex_count": 0}
        if not inside and not under:
            continue
        part = {**_with_shape(base, place, m2), "region_id": f"between-walls-region-{k + 1}", "room_basis": BASIS, "labels": inside, "role": "named_region"}
        part["display_name"] = " / ".join(inside) if inside else f"Unlabelled space {k + 1} — review"
        if not inside:
            part["role"] = "unclassified_enclosed_region"
        out.append(part)
    return out


def rooms_between_their_walls(regions: Sequence[Mapping[str, Any]], names: Sequence[Any], openings: Sequence[Mapping[str, Any]], drawings,
                              envelope: Mapping[str, Any], *, mm_per_pt: float, region_of_interest=None) -> list[dict[str, Any]]:
    regions = [dict(r) for r in regions]
    if not _applies(mm_per_pt) or envelope.get("status") != "CANDIDATE" or not envelope.get("outer_ring_pdf_pts"):
        return regions
    import shapely
    from shapely.geometry import Polygon

    from pb_residential_planted_ground import _with_shape

    m2 = (mm_per_pt / 1000.0) ** 2
    spaces, whole = _spaces(envelope, drawings, openings, region_of_interest, mm_per_pt)
    if (names and sum(g.area for g in spaces) >= MOSTLY * whole.area and _own_pen(drawings, envelope, region_of_interest, mm_per_pt) is not None):
        return _with_the_floor_under_the_bath(_rooms_of_the_spaces(regions, names, spaces, whole, m2, mm_per_pt), spaces, printed_at(names), openings, mm_per_pt)
    shapes = {n: Polygon(r["polygon_pdf_pts"], [h for h in r.get("interior_hole_rings_pdf_pts") or () if len(h) > 2]).buffer(0)
              for n, r in enumerate(regions) if len(r.get("polygon_pdf_pts") or ()) >= 3}
    beyond = [g for s in shapes.values() for g in _polygons(s.difference(whole.buffer(2 * IN_LINE_MM / mm_per_pt, join_style=2))) if g.area * m2 >= MIN_PART_M2]
    places = [*spaces, *beyond]
    held = {n: [k for k, g in enumerate(places) if s.intersects(g) and s.intersection(g).area * m2 >= MIN_PART_M2] for n, s in shapes.items()}
    run_on = {n for n, where in held.items() if len(where) > 1 and regions[n].get("role") == "named_region"}
    printed = printed_at(names)
    # a bed or a bath read as a cupboard, and the hollow of a thick wall
    boxes = {n for n in shapes if str(regions[n].get("region_id")).startswith("cupboard-region") and not any(shapes[n].covers(at) for _said, at in printed)}
    gone = {n for n in boxes if all(shapes[n].intersection(g).area < 0.3 * shapes[n].area for g in spaces)
            or any(shapes[n].intersection(g).area > MOSTLY * shapes[n].area and any(g.covers(at) for _said, at in printed) and g.area > 1.5 * shapes[n].area for g in spaces)}
    for n, s in shapes.items():
        if n in run_on or n in gone or regions[n].get("role") != "named_region" or len(held[n]) != 1:
            continue
        place = places[held[n][0]]
        rim = RIM_MM / 2 / mm_per_pt                                         # the bath in a bathroom is floor of the room
        floor = shapely.union_all([place, *(g for g in spaces if g is not place and g.area * m2 < MIN_PART_M2 and g.intersection(s).area > MOSTLY * g.area)])
        floor = floor.buffer(rim, join_style=2).buffer(LINE_MM / mm_per_pt - rim, join_style=2)
        kept = max(_polygons(s.intersection(floor)), key=lambda g: g.area, default=s)
        if s.area * 0.7 < kept.area < (1 - SPILT_SHARE) * s.area:           # it runs on into the wall
            shapes[n], regions[n] = kept, _with_shape(regions[n], kept, m2)
    beds = [shapes[n] for n in gone]
    for k, place in enumerate(spaces):
        inside = [b for b in beds if b.intersection(place).area > MOSTLY * b.area]
        if inside:
            places[k] = max(_polygons(shapely.union_all([place, *inside]).buffer(1.5, join_style=2).buffer(-1.5, join_style=2)), key=lambda g: g.area)
    for n in list(shapes):
        if n not in run_on and n not in gone and regions[n].get("role") == "named_region" and len(held[n]) == 1:
            inside = [b for b in beds if b.intersection(places[held[n][0]]).area > MOSTLY * b.area and b.buffer(3 * LINE_MM / mm_per_pt).intersects(shapes[n])]
            if inside:
                whole_room = shapely.union_all([shapes[n], *inside]).buffer(1.5, join_style=2).buffer(-1.5, join_style=2)
                shapes[n] = max(_polygons(whole_room), key=lambda g: g.area)
                regions[n] = _with_shape(regions[n], shapes[n], m2)
    for k, place in enumerate(places):
        same: dict[str, list[int]] = {}
        for n in shapes:
            if n not in run_on and n not in gone and regions[n].get("role") == "named_region" and held[n] == [k]:
                same.setdefault(str(regions[n].get("display_name")), []).append(n)
        for name, halves in same.items():
            there = [at for said, at in printed if said == name and place.covers(at)]
            times = sum(not any(at.distance(was) * mm_per_pt < SAME_PRINT_MM for was in there[:i]) for i, at in enumerate(there))
            if len(halves) > 1 and times == 1:                  # one room with its name printed once, read in two halves
                together = shapely.union_all([shapes[n] for n in halves]).buffer(RIM_MM / 2 / mm_per_pt, join_style=2).buffer(-RIM_MM / 2 / mm_per_pt, join_style=2)
                if len(_polygons(together)) == 1:
                    first = halves[0]
                    shapes[first] = _polygons(together.intersection(place.buffer(LINE_MM / mm_per_pt, join_style=2)))[0]
                    regions[first] = {**_with_shape(regions[first], shapes[first], m2), "room_basis": BASIS}
                    gone |= set(halves[1:])
    for n in gone:
        shapes.pop(n)
    for n in run_on:                                    # the last corner of a room cut up goes with the rest
        held[n] = [k for k, g in enumerate(places) if shapes[n].intersection(g).area * m2 >= LEAST_PIECE_M2]
    mine, new = {n: [] for n in run_on}, []
    for k in sorted({k for n in run_on for k in held[n]}):
        place = places[k]
        others = [n for n, s in shapes.items() if n not in run_on and s.intersection(place).area > 0.5 * s.area]
        owner = max(run_on, key=lambda n: shapes[n].intersection(place).area)
        others = [n for n in others if n not in gone]
        others = [n for n in others if n not in boxes] or others            # a room with a name before a cupboard without
        if not others:
            mine[owner].append(place)
            continue
        loose = place.difference(shapely.union_all([shapes[n].buffer(0.3, join_style=2) for n in others]))
        for piece in _polygons(loose):
            if piece.area * m2 >= LEAST_PIECE_M2:
                to = max(others, key=lambda n: (shapes[n].buffer(3 * LINE_MM / mm_per_pt).intersection(piece).area, -n))
                grown = _polygons(shapely.union_all([shapes[to], piece]).buffer(1.0, join_style=2).buffer(-1.0, join_style=2).intersection(place))
                if grown and max(grown, key=lambda g: g.area).area > shapes[to].area:
                    shapes[to] = max(grown, key=lambda g: g.area)
                    regions[to] = {**_with_shape(regions[to], shapes[to], m2), "room_basis": BASIS}
    for n, r in enumerate(regions):
        if n not in run_on:
            if n not in gone:
                new.append(r)
            continue
        both = [x.strip() for x in str(r.get("display_name") or "").split("/") if x.strip()]
        said = [list(dict.fromkeys(x for x, at in printed if g.covers(at) and (x in both or len(x) < 30))) for g in mine[n]]
        if not any(said):
            best = max(range(len(mine[n])), key=lambda i: mine[n][i].area, default=None)
            if best is None:
                continue
            elsewhere = [shapes[o] for o in shapes if o != n and regions[o].get("display_name") == r.get("display_name")]
            if mine[n][best].area * m2 < MIN_PART_M2 and any(g.covers(at) for g in elsewhere for x, at in printed if x in both):
                new.append({**_with_shape(r, mine[n][best], m2), "room_basis": BASIS, "labels": [], "display_name": "CUPBOARD (no name on plan)"})
                continue                                 # a cupboard through the wall from the room that has the name
            said[best] = both
        parts = sorted(zip(mine[n], said), key=lambda x: -x[0].area)
        for small, inside in [x for x in parts if not x[1] and x[0].area * m2 < MIN_PART_M2]:          # a bath inside its rim, a machine in its recess
            near = min((k for k, x in enumerate(parts) if x[0] is not small), key=lambda k: parts[k][0].distance(small), default=None)
            if near is not None and (gap := parts[near][0].distance(small)) * mm_per_pt <= RIM_MM:
                together = shapely.union_all([parts[near][0], small]).buffer(gap / 2 + 0.3, join_style=2).buffer(-gap / 2 - 0.3, join_style=2)
                parts[near] = (max(_polygons(together), key=lambda g: g.area), parts[near][1])
                parts = [x for x in parts if x[0] is not small]
        for i, (place, inside) in enumerate(sorted(parts, key=lambda x: (not x[1], -x[0].area))):
            part = {**_with_shape(r, place, m2), "region_id": r["region_id"] if i == 0 else f"{r['region_id']}-past-wall-{i}", "room_basis": BASIS, "labels": inside}
            part["display_name"] = " / ".join(inside) if inside else f"Unlabelled space {i} — review"
            if not inside:
                part["role"] = "unclassified_enclosed_region"
            new.append(part)
    return _with_the_floor_under_the_bath(new, spaces, printed, openings, mm_per_pt)


__all__ = ["names_in_drawn_lettering", "openings_not_through_walls", "rooms_named_together", "rooms_between_their_walls"]
