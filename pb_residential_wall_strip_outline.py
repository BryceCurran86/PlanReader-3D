"""The outer wall from the pairs of heavy lines that draw each wall, at any angle.

Two heavy lines running side by side a wall's thickness apart are a wall. Where a wall stops, it is carried on along its own line to the next
wall only if something is drawn all the way across the gap: the glass of a window, a door's sill, a garage door. The line stands only when every
room named on the plan is inside it and no porch, balcony or alfresco is."""
from __future__ import annotations

import itertools
import math
import re
from typing import Any

BASIS = "outline_of_walls_drawn_as_pairs_of_heavy_lines"
THIN_MM, THICK_MM = 60.0, 350.0
LEAST_LINE_MM, LEAST_STRIP_MM = 50.0, 60.0
MAX_GAP_MM = 6500.0
DRAWN_ACROSS = 0.85
TOUCH_MM, BLADE_MM = 75.0, 230.0
LEAST_BUILDING_M2 = 25.0
LEAST_WALL_RUN_M = 30.0
LEAST_SOLID_RUN_M = 15.0
FIGURE_BESIDE_MM = 700.0
BESIDE_MM = 6000.0                # a room named this near the line belongs to the house
MOST_LINES = 6000
OTHER_ROOM_RE = re.compile(r"^(?:FLEX(?:IBLE)?|OFFICE|MEDIA|SITTING|RETREAT|ROBE|WIP|PANTRY|SCULLERY|SCUL|KIT|MUD|GYM|WORKSHOP|HALL|HALLWAY|FOYER|STUDIO|PDR|P'DR|LDY|LDRY)$", re.IGNORECASE)
FEWEST_READ_NAMES = 3             # where the names had to be read off the picture
ROOMS_INSIDE = 0.97


def _lines(drawings, mm_per_pt: float) -> list[tuple[float, tuple, tuple, float]]:
    out = []
    for d in drawings or ():
        if not d.get("color"):
            continue
        for it in d.get("items") or ():
            if it[0] == "l":
                pairs = [(it[1], it[2])]
            elif it[0] == "re":
                x0, y0, x1, y1 = (float(v) for v in tuple(it[1])[:4])
                c = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
                pairs = list(zip(c, c[1:] + c[:1]))
            else:
                continue
            for a, b in pairs:
                a, b = (float(a[0]), float(a[1])), (float(b[0]), float(b[1]))
                n = math.dist(a, b)
                if n * mm_per_pt >= LEAST_LINE_MM:
                    out.append((float(d.get("width") or 0.0), a, b, n))
    return out


def solid_wall_faces(drawings, mm_per_pt: float, region_of_interest=None) -> list[tuple[float, tuple, tuple, float]]:
    """The edges of walls filled in one solid grey: existing walls beside new ones drawn in outline. The grey with the longest run of wall-thick shapes."""
    from pb_residential_shaded_floor_outline import _shape_of

    tones: dict[tuple, list] = {}
    for d in drawings or ():
        f = d.get("fill")
        if not f or len(f) != 3 or max(f) - min(f) > 0.04 or not 0.2 <= max(f) <= 0.75 or (d.get("fill_opacity") or 1.0) < 0.99:
            continue
        g = _shape_of(d)
        if g is None or g.area <= 0:
            continue
        if region_of_interest and not (region_of_interest[0] <= g.centroid.x <= region_of_interest[2] and region_of_interest[1] <= g.centroid.y <= region_of_interest[3]):
            continue
        if THIN_MM <= 2.0 * g.area / g.length * mm_per_pt <= THICK_MM:
            tones.setdefault(tuple(round(float(v), 2) for v in f), []).append(g)
    if not tones:
        return []
    gs = max(tones.values(), key=lambda v: sum(g.length for g in v))
    if sum(g.length for g in gs) / 2.0 * mm_per_pt / 1000.0 < LEAST_SOLID_RUN_M:
        return []
    out = []
    for g in gs:
        for part in getattr(g, "geoms", [g]):
            for ring in (part.exterior, *part.interiors):
                c = [tuple(p) for p in ring.simplify(0.05).coords]
                out += [(99.0, a, b, math.dist(a, b)) for a, b in itertools.pairwise(c) if math.dist(a, b) * mm_per_pt >= LEAST_LINE_MM]
    return out


def wall_strips(lines, mm_per_pt: float) -> list[tuple[Any, tuple[float, float], float, float]]:
    """(shape, direction, thickness, length) between each two lines that run side by side. At a corner the longer face runs on, and so does the wall."""
    from shapely import STRtree
    from shapely.geometry import LineString, Polygon

    pt, out = 1.0 / mm_per_pt, []
    shapes = [LineString(ln[1:3]) for ln in lines]
    tree = STRtree(shapes)
    for _w, a, b, n in lines:
        ux, uy = (b[0] - a[0]) / n, (b[1] - a[1]) / n

        def at(s, t, a=a, ux=ux, uy=uy):
            return a[0] + s * ux - t * uy, a[1] + s * uy + t * ux

        for j in tree.query(LineString((a, b)).buffer((THICK_MM + 10.0) * pt)):
            _w2, c, d, m = lines[j]
            (s0, t0), (s1, t1) = (((p[0] - a[0]) * ux + (p[1] - a[1]) * uy, (p[1] - a[1]) * ux - (p[0] - a[0]) * uy) for p in (c, d))
            off = (t0 + t1) / 2.0
            if m > n or not THIN_MM <= abs(off) * mm_per_pt <= THICK_MM or abs(t0 - t1) > 0.03 * m:
                continue
            lo, hi = max(0.0, min(s0, s1)), min(n, max(s0, s1))
            if (hi - lo) * mm_per_pt < LEAST_STRIP_MM:
                continue
            more = THICK_MM * pt                        # the outer face goes on past the inner one by the other wall's thickness
            lo, hi = (0.0 if lo <= more else lo), (n if n - hi <= more else hi)
            out.append((Polygon([at(lo, 0), at(hi, 0), at(hi, off), at(lo, off)]), (ux, uy), abs(off), hi - lo))
    return out


def _drawn_gaps(strips, body, light, mm_per_pt: float) -> list[Any]:
    """Each stretch from a wall's end, along its own line, to the next wall, that some line crosses from end to end."""
    from shapely import STRtree, prepare
    from shapely.geometry import Point, Polygon, box
    from shapely.ops import unary_union

    pt, out = 1.0 / mm_per_pt, []
    prepare(body)
    tree = STRtree(light)
    for shape, (ux, uy), thick, n in strips:
        c, h = shape.centroid, thick / 2.0
        for way in (1.0, -1.0):
            def at(s, t, way=way, c=c, ux=ux, uy=uy):
                return c.x + way * s * ux - t * uy, c.y + way * s * uy + t * ux

            def seen(p, way=way, c=c, ux=ux, uy=uy):
                return way * ((p[0] - c.x) * ux + (p[1] - c.y) * uy), (p[1] - c.y) * ux - (p[0] - c.x) * uy

            # butted into a wall across it, this wall may go on beyond that one
            start = next((n / 2 + k * 20.0 * pt for k in range(int((THICK_MM + 60.0) / 20.0)) if not body.contains(Point(at(n / 2 + (k * 20.0 + 45.0) * pt, 0)))), None)
            if start is None:
                continue
            far = start + MAX_GAP_MM * pt
            met = body.intersection(Polygon([at(start + 0.2, -h), at(far, -h), at(far, h), at(start + 0.2, h)]))
            ends = []
            for g in getattr(met, "geoms", [met]):
                if g.geom_type == "Polygon" and not g.is_empty:
                    w = [seen(p) for p in g.exterior.coords]
                    s0 = min(s for s, _t in w)
                    if (s0 - start) * mm_per_pt >= 40.0 and max(t for _s, t in w) - min(t for _s, t in w) >= h:
                        ends.append(s0)
            if not ends:
                continue
            end = min(ends)
            gap = Polygon([at(start - 0.3, -h), at(end + 0.3, -h), at(end + 0.3, h), at(start - 0.3, h)])
            band, along = gap.buffer(40.0 * pt), []
            for j in tree.query(band):
                q = light[j].intersection(band)
                if q.is_empty or q.geom_type != "LineString":
                    continue
                (s0, t0), (s1, t1) = seen(q.coords[0]), seen(q.coords[-1])
                if s0 != s1 and abs(t1 - t0) <= 0.04 * abs(s1 - s0):
                    along.append(box(min(s0, s1), 0, max(s0, s1), 1))
            if along and unary_union(along).intersection(box(start, 0, end, 1)).area >= DRAWN_ACROSS * (end - start):
                out.append(gap)
    return out


def _as_wall(b, mm_per_pt: float):
    x0, y0, x1, y1 = b.bounds
    long, thick = max(x1 - x0, y1 - y0), min(x1 - x0, y1 - y0)
    if not THIN_MM <= thick * mm_per_pt <= THICK_MM or long < 2.0 * thick:
        return None
    return b, ((1.0, 0.0) if x1 - x0 >= y1 - y0 else (0.0, 1.0)), thick, long


def envelope_of_wall_strips(envelope, drawings, openings, regions, words, *, mm_per_pt: float, region_of_interest=None) -> dict[str, Any]:
    # the part of the sheet looked at stops at the rooms that were read, and one that was not read lies beyond it: then the whole sheet
    out = dict(envelope)
    for part in ([region_of_interest, None] if region_of_interest else [None]):
        out = _read_strips(envelope, drawings, openings, regions, words, mm_per_pt=mm_per_pt, region_of_interest=part)
        if out.get("status") == "CANDIDATE":
            break
    return out


_COURT_RE = re.compile(r"(?:[A-Z]+\s+){0,2}(?:COURT|COURT\s?YARD|LIGHT\s?WELL)", re.IGNORECASE)          # the names open_to_sky takes out of the floor
LEAST_WALL_ROUND_A_COURT_MM = 60.0


def _read_strips(envelope, drawings, openings, regions, words, *, mm_per_pt: float, region_of_interest=None) -> dict[str, Any]:
    from shapely import STRtree
    from shapely.geometry import LineString, Point, Polygon, box
    from shapely.ops import unary_union

    from pb_residential_shaded_floor_outline import doors_and_glass_between_walls
    from pb_residential_wall_envelope import (
        _ROOM_NAME_RE,
        FEWEST_NAMES,
        OUTDOOR_SPACE_RE,
    )

    if envelope.get("status") == "CANDIDATE" or not mm_per_pt:
        return dict(envelope)
    s, pt = mm_per_pt / 1000.0, 1.0 / mm_per_pt
    lines = _lines(drawings, mm_per_pt)
    if region_of_interest:
        x0, y0, x1, y1 = region_of_interest
        lines = [ln for ln in lines if x0 <= (ln[1][0] + ln[2][0]) / 2 <= x1 and y0 <= (ln[1][1] + ln[2][1]) / 2 <= y1]
    every_word = list(words or ())
    # a room's name stands by itself; "kitchen, bathroom and laundry to have..." is a note
    in_line: dict[tuple, int] = {}
    for w in words or ():
        in_line[tuple(w[5:7])] = in_line.get(tuple(w[5:7]), 0) + 1
    words = [w for w in words or () if not str(w[4]).strip().endswith(",") and (len(w) < 7 or in_line[tuple(w[5:7])] <= 5)]
    beds = {(w[5], w[6], w[7] + 1) for w in words if len(w) >= 8 and str(w[4]).strip().upper() in ("GARDEN", "PLANTING", "PLANTER")}      # "garden bed"
    words = [w for w in words if len(w) < 8 or (w[5], w[6], w[7]) not in beds]
    named = [(str(w[4]).strip(), Point((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)) for w in words or ()]
    outdoors = [p for t, p in named if OUTDOOR_SPACE_RE.search(t)]
    indoors = [p for t, p in named if _ROOM_NAME_RE.search(t) and not OUTDOOR_SPACE_RE.search(t)]
    boxes = [(o, box(*(float(v) for v in o["bounds_pdf_pts"]))) for o in openings or () if len(o.get("bounds_pdf_pts") or ()) == 4]
    rooms = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if r.get("role") == "named_region" and len(r.get("polygon_pdf_pts") or ()) >= 3
             and not OUTDOOR_SPACE_RE.search(str(r.get("display_name") or ""))]
    courts = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if len(r.get("polygon_pdf_pts") or ()) >= 3
              and _COURT_RE.fullmatch(str(r.get("display_name") or "").strip())]
    if len(indoors) < FEWEST_NAMES:
        # lettering drawn as lines is no text; the names read off the sheet stand in the rooms they were read in
        for r in regions or ():
            if r.get("role") == "named_region" and len(r.get("polygon_pdf_pts") or ()) >= 3:
                names = [str(t) for t in r.get("labels") or (r.get("display_name"),)]
                at = Polygon(r["polygon_pdf_pts"]).buffer(0).representative_point()
                indoors += [at for t in names if _ROOM_NAME_RE.search(t) and not OUTDOOR_SPACE_RE.search(t)]
                outdoors += [at for t in names if OUTDOOR_SPACE_RE.search(t)]
    more_rooms = [p for t, p in named if OTHER_ROOM_RE.search(t)]
    if len(indoors) < (FEWEST_NAMES if any(_ROOM_NAME_RE.search(t) for t, _p in named) else FEWEST_READ_NAMES) or not rooms:
        return dict(envelope)
    weights: dict[float, float] = {}
    for w, _a, _b, n in lines:
        weights[round(w, 1)] = weights.get(round(w, 1), 0.0) + n * s
    light = [LineString(ln[1:3]) for ln in lines]
    fault = "no_heavy_wall_lines"
    solid = solid_wall_faces(drawings, mm_per_pt, region_of_interest)

    figures = [Point((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2) for w in every_word if re.fullmatch(r"\d{3,5}", str(w[4]).strip())]

    def on_a_dimension(p) -> bool:
        """The name stands in a row of sizes, saying which room each size is of."""
        return any(p.distance(f) * mm_per_pt <= FIGURE_BESIDE_MM for f in figures)

    def outline(pieces):
        g = unary_union(pieces).buffer(TOUCH_MM * pt, join_style=2).buffer(-TOUCH_MM * pt, join_style=2)
        g = unary_union([Polygon(x.exterior) for x in getattr(g, "geoms", [g]) if x.geom_type == "Polygon"])
        g = g.buffer(-BLADE_MM * pt, join_style=2).buffer(BLADE_MM * pt, join_style=2).simplify(0.1)
        return [x for x in getattr(g, "geoms", [g]) if x.geom_type == "Polygon" and x.area * s * s >= LEAST_BUILDING_M2]

    # the heaviest lines first, without and then with the glass drawn between walls; lighter lines take in steps and paving
    heaviest = sorted((w for w, run in weights.items() if run >= LEAST_WALL_RUN_M and w > min(weights)), reverse=True)[:3]
    of_weight: dict[float, Any] = {}
    gaps_of: dict[float, list[Any]] = {}
    for weight, glass in ((w, g) for w in heaviest for g in (False, True)):
        heavy = [ln for ln in lines if ln[0] >= weight - 0.06] + solid
        if len(heavy) > MOST_LINES:
            break
        strips = of_weight[weight] if weight in of_weight else wall_strips(heavy, mm_per_pt)
        of_weight[weight] = strips
        if sum(x[3] for x in strips) * s < LEAST_WALL_RUN_M:
            continue
        body = unary_union([x[0] for x in strips] + [b for _o, b in boxes])
        solid_and_boxes = body.buffer(30.0 * pt, join_style=2)
        if weight not in gaps_of:
            gaps_of[weight] = _drawn_gaps(strips, solid_and_boxes, light, mm_per_pt)
        gaps = list(gaps_of[weight])
        if glass:           # a wall goes on past a door read in it, and glass may run from the corner of one wall to another
            gaps += _drawn_gaps([d for _o, b in boxes if (d := _as_wall(b, mm_per_pt))], solid_and_boxes, light, mm_per_pt)
            gaps += doors_and_glass_between_walls(light, body, mm_per_pt)
        # only the outer edge is asked for, and what is drawn within a ring of walls never moves it
        body = unary_union([Polygon(x.exterior) for x in getattr(body, "geoms", [body]) if x.geom_type == "Polygon"])
        parts = outline([body, *gaps])

        def held(ps, points):
            return sum(any(g.contains(p) for g in ps) for p in points)

        def held_outdoors(ps):
            """Outdoor names inside the line. A court with walls on every side is inside it, and is taken out of the floor, slab and roof later."""
            walled = [c for c in courts if any(g.buffer(-LEAST_WALL_ROUND_A_COURT_MM * pt, join_style=2).contains(c) for g in ps)]
            return held(ps, [p for p in outdoors if not any(c.buffer(0.1).contains(p) for c in walled)])

        # a step or a roof edge drawn across a porch reads like a sill: it goes if the rooms stay enclosed without it
        margin = 4.0 * (TOUCH_MM + BLADE_MM) * pt

        def edges(ps):
            """The edges of the outlines that hold an outdoor name: a gap away from all of them has no say in it, whether it stands within or without."""
            return unary_union([g.exterior for g in ps if any(g.contains(p) for p in outdoors)]).buffer(margin)

        near, now, every_gap = edges(parts), held_outdoors(parts), list(gaps)
        tree = STRtree(every_gap)
        by_the_edge = {id(g) for g in every_gap if g.intersects(near)} if now else set()
        for gap in sorted(gaps, key=lambda g: -g.area):
            if not now:
                break
            alike = {id(g) for k in tree.query(gap, predicate="intersects") if (g := every_gap[int(k)]) is gap or g.intersection(gap).area > 0.6 * min(g.area, gap.area)}
            if not alike & by_the_edge:
                continue
            fewer = [g for g in gaps if id(g) not in alike]
            tried = outline([body, *fewer])
            if held_outdoors(tried) < now and held(tried, indoors) == held(parts, indoors):
                gaps, parts = fewer, tried
                near, now = edges(parts), held_outdoors(parts)
                by_the_edge = {id(g) for g in every_gap if g.intersects(near)}
        parts = [g for g in parts if any(g.contains(p) for p in indoors)]
        if not parts:
            fault = "the_walls_do_not_close"
            continue
        whole = unary_union(parts)
        room = unary_union(rooms)
        around = whole.buffer(150.0 * pt)
        if held_outdoors(parts):
            fault = "a_porch_or_balcony_is_inside_the_line"
        elif any(g.intersection(room).area < 0.1 * g.area for g in parts):
            fault = "a_building_with_no_room_read_in_it"
        elif any(not any(g.contains(p) for g in parts) and not on_a_dimension(p) for p in indoors) or any(whole.convex_hull.buffer(BESIDE_MM * pt).contains(p) and not around.contains(p) for p in more_rooms):
            fault = "a_room_name_is_outside_the_line"
        elif room.intersection(whole).area < ROOMS_INSIDE * room.area:
            fault = "a_room_is_outside_the_line"
        elif any(o.get("opening_category") == "window" and not around.intersects(b) for o, b in boxes):
            fault = "a_window_is_outside_the_line"
        else:
            parts.sort(key=lambda g: -g.area)
            rings = [[[round(x, 3), round(y, 3)] for x, y in g.exterior.coords] for g in parts]
            a0, b0, a1, b1 = parts[0].bounds
            return dict({k: envelope[k] for k in ("schema_version", "review_only", "quantity_authorized", "commercial_publishable") if k in envelope},
                        basis=BASIS, status="CANDIDATE", reason=None, perimeter_m=round(sum(g.exterior.length for g in parts) * s, 3),
                        footprint_area_m2=round(sum(g.area for g in parts) * s * s, 3), bbox_m=[round((a1 - a0) * s, 3), round((b1 - b0) * s, 3)],
                        outer_ring_pdf_pts=rings[0], **({"other_outer_rings_pdf_pts": rings[1:]} if rings[1:] else {}), wall_stroke_pt=weight,
                        indoor_room_coverage=round(room.intersection(whole).area / room.area, 4), closed_opening_count=len(boxes),
                        gaps_closed_where_something_is_drawn=len(gaps))
    return dict(envelope, wall_strip_reading=fault)
