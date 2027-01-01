"""CL10: exterior wall envelope from drawn wall faces, closed across openings.

The building's external wall line is the outer boundary of the heavy wall
face ink once every aperture is closed. This module polygonizes axis-aligned
heavy face lines together with the two band-face lines across each detected
opening (from :mod:`pb_residential_wall_gap_openings`), then takes the outer
ring of the largest resulting area. Room polygons are not used, so missing or
jagged rooms cannot inflate the perimeter.

Checks (fail closed, never snapped or guessed):

* the envelope must contain the named indoor rooms (unclassified regions,
  which may be roof-below areas, are not used; outdoor spaces named ALFRESCO / PORCH / PATIO / DECK / VERANDAH / BALCONY are
  outside external walls by definition and are excluded from this check);
* indoor room area outside the envelope is reported, not absorbed;
* angled walls are not read in this version: when indoor rooms fall outside
  the envelope the result abstains instead of under-measuring.
"""
from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from typing import Any

WALL_ENVELOPE_SCHEMA_VERSION = "pb_residential_wall_envelope.v1"
OUTDOOR_SPACE_RE = re.compile(
    r"\b(ALFRESCO|PORCH|POR'?|PORTICO|PATIO|DECK|VERANDAH|VERANDA|BALCONY|PERGOLA|COURTYARD|COURT|TERRACE|CARPORT|PRIVATE\s+OPEN\s+SPACE|P\.?O\.?S\.?)\b",
    re.IGNORECASE,
)
_GARDEN_RE = re.compile(r"\b(GARDEN|COURT\w*|LAWN)\b", re.IGNORECASE)
MIN_ROOM_COVERAGE = 0.95
_EXTEND_PT = 0.3


SAME_LEVEL_PT = 0.02


def _one_level(segments):
    """Pieces of one wall face drawn a hair apart, put on one level: two parallel lines never meet, so the face would not close."""
    levels: dict[tuple[int, float], float] = {}
    last: dict[int, float] = {}
    for axis, lvl in sorted({(s[1], s[2]) for s in segments}):
        if axis not in last or lvl - last[axis] > SAME_LEVEL_PT:
            last[axis] = lvl
        levels[(axis, lvl)] = last[axis]
    return [(w, axis, levels[(axis, lvl)], lo, hi, idx) for w, axis, lvl, lo, hi, idx in segments]


def _face_lines(drawings, roi, heavy_wall_stroke_pt):
    from shapely.geometry import LineString

    from pb_residential_wall_gap_openings import _axis_segments

    lines = []
    for w, axis, lvl, lo, hi, _idx in _one_level([s for s in _axis_segments(drawings, set()) if s[0] >= heavy_wall_stroke_pt]):
        if roi is not None:
            x0, y0, x1, y1 = roi
            if axis == 0 and not (y0 <= lvl <= y1 and hi >= x0 and lo <= x1):
                continue
            if axis == 1 and not (x0 <= lvl <= x1 and hi >= y0 and lo <= y1):
                continue
        if axis == 0:
            lines.append(LineString([(lo - _EXTEND_PT, lvl), (hi + _EXTEND_PT, lvl)]))
        else:
            lines.append(LineString([(lvl, lo - _EXTEND_PT), (lvl, hi + _EXTEND_PT)]))
    return lines


MIN_ANGLED_WALL_MM = 1200.0


def _angled_lines(drawings, roi, heavy_wall_stroke_pt, mm_per_pt: float):
    """Heavy straight lines at any other angle, as a wall along a skew boundary is drawn. A door leaf is shorter than these."""
    from shapely.geometry import LineString

    out = []
    for d in drawings:
        if float(d.get("width") or 0.0) < heavy_wall_stroke_pt or d.get("color") is None:
            continue
        for it in d.get("items") or ():
            if it[0] != "l":
                continue
            (x0, y0), (x1, y1) = ((float(q[0]), float(q[1])) for q in it[1:3])
            long = math.hypot(x1 - x0, y1 - y0)
            if long * mm_per_pt < MIN_ANGLED_WALL_MM or min(abs(x1 - x0), abs(y1 - y0)) <= 0.02 * long:
                continue
            if roi is not None and not (roi[0] <= (x0 + x1) / 2 <= roi[2] and roi[1] <= (y0 + y1) / 2 <= roi[3]):
                continue
            ux, uy = (x1 - x0) / long * _EXTEND_PT, (y1 - y0) / long * _EXTEND_PT
            out.append(LineString([(x0 - ux, y0 - uy), (x1 + ux, y1 + uy)]))
    return out


def _opening_closures(openings, reach_pt: float = _EXTEND_PT):
    from shapely.geometry import LineString

    out = []
    for o in openings or ():
        b = o.get("bounds_pdf_pts")
        if not (isinstance(b, (list, tuple)) and len(b) == 4) or o.get("axis") == "angled":
            continue
        x0, y0, x1, y1 = (float(v) for v in b)
        horizontal = o.get("axis") == "horizontal" if o.get("axis") else (x1 - x0) >= (y1 - y0)
        if horizontal:
            out += [LineString([(x0 - reach_pt, y0), (x1 + reach_pt, y0)]),
                    LineString([(x0 - reach_pt, y1), (x1 + reach_pt, y1)])]
        else:
            out += [LineString([(x0, y0 - reach_pt), (x0, y1 + reach_pt)]),
                    LineString([(x1, y0 - reach_pt), (x1, y1 + reach_pt)])]
    return out


SPIKE_MM = 260.0
WALL_CELL_MM = 420.0
BUMP_DEPTH_MM = 450.0
FRAME_STEP_MM = 120.0
BUMP_WIDTH_MM = 5000.0
MIN_WALL_MM = 70.0
PARTY_WALL_GAP_MM = 150.0
MIN_SECOND_OUTLINE_M2 = 8.0
MIN_ROOMS_IN_SECOND = 0.5
DOOR_REACH_MM = 120.0
MAX_ROOM_M2 = 150.0


_STAIR_ALONE_RE = re.compile(r"\s*(?:STAIRS?|STAIRWELL|STAIRCASE|LIFT|RISER|VOID)\b.*", re.IGNORECASE)


def not_round_a_stair_alone(envelope: Mapping[str, Any], regions: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The outline, unless a stair is all it holds: that is the stair's own wall, and the floor it stands on is still to be found."""
    from shapely.geometry import Polygon

    shape = outline_shape(envelope) if envelope.get("status") == "CANDIDATE" else None
    if shape is None:
        return dict(envelope)
    rooms = [(str(r.get("display_name") or ""), Polygon(r["polygon_pdf_pts"]).buffer(0)) for r in regions if len(r.get("polygon_pdf_pts") or ()) >= 3]
    held = [(name, room.intersection(shape).area) for name, room in rooms if room.area and room.intersection(shape).area >= 0.5 * room.area]
    if not held or not all(_STAIR_ALONE_RE.fullmatch(name) for name, _a in held) or sum(a for _n, a in held) < 0.5 * shape.area:
        return dict(envelope)
    return {k: v for k, v in dict(envelope, status="ABSTAINED", reason="goes_round_a_stair_alone").items()
            if k not in ("outer_ring_pdf_pts", "other_outer_rings_pdf_pts", "perimeter_m", "footprint_area_m2", "bbox_m")}


def outline_shape(envelope: Mapping[str, Any] | None):
    """The ground the traced outer wall goes round, or None. A sheet with two storeys or a separate building on it has more than one outline."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    rings = [(envelope or {}).get("outer_ring_pdf_pts"), *((envelope or {}).get("other_outer_rings_pdf_pts") or ())]
    shapes = [Polygon(r).buffer(0) for r in rings if r and len(r) >= 4]
    if (envelope or {}).get("status") != "CANDIDATE" or not shapes:
        return None
    return unary_union(shapes) if len(shapes) > 1 else shapes[0]


def _indoor_space(regions, openings, mm_per_pt: float):
    """The floor of every traced space that is indoors.

    A porch, patio or alfresco stands outside the outer wall. A space with no name may be a tank or a plant pad, so it counts as
    indoors only when a door or passage opens into it.
    """
    from shapely.geometry import Polygon, box
    from shapely.ops import unary_union

    near = DOOR_REACH_MM / mm_per_pt
    ways = [box(*(float(v) for v in o["bounds_pdf_pts"])).buffer(near, join_style=2) for o in openings or ()
            if len(o.get("bounds_pdf_pts") or ()) == 4 and o.get("opening_category") not in (None, "window")]
    out = []
    for r in regions or ():
        pts, name = r.get("polygon_pdf_pts") or (), str(r.get("display_name") or "")
        if len(pts) < 3 or OUTDOOR_SPACE_RE.search(name) or r.get("roof_below"):
            continue
        p = Polygon(pts).buffer(0)
        if r.get("role") in (None, "named_region") or any(w.intersects(p) for w in ways):
            out.append(p)
    return unary_union(out)


def _without_bumps(ring, rooms, mm_per_pt: float):
    """The outer line without what stands proud of the wall and has no room in it: a window sill, a meter box, a brick nib.

    A bump is one step out, a run and one step back. It goes when it is no deeper than BUMP_DEPTH_MM and the wall left behind it
    is still at least the thickness of a frame outside every room.
    """
    from shapely.geometry import Polygon

    deep, wide = BUMP_DEPTH_MM / mm_per_pt, BUMP_WIDTH_MM / mm_per_pt
    walled = rooms.buffer(MIN_WALL_MM / mm_per_pt, join_style=2)
    poly = Polygon(ring.exterior).simplify(0.05)
    changed = True
    while changed:
        changed = False
        pts = list(poly.exterior.coords)[:-1]
        n = len(pts)
        if n <= 4:
            break
        for i in range(n):
            a, b, c, d = (pts[(i + k) % n] for k in range(4))
            out, run, back = ((q[0] - p[0], q[1] - p[1]) for p, q in ((a, b), (b, c), (c, d)))
            u, v, w = math.hypot(*out), math.hypot(*back), math.hypot(*run)
            if not (min(u, v) <= deep and w <= wide and out[0] * back[0] + out[1] * back[1] < -0.99 * u * v):
                continue
            step = min(u, v)
            inner = [(b[0] - out[0] / u * step, b[1] - out[1] / u * step), (c[0] + back[0] / v * step, c[1] + back[1] / v * step)]
            gone = Polygon([b, c, inner[1], inner[0]])
            if gone.area <= 0 or gone.intersection(poly).area < 0.99 * gone.area or gone.intersection(walled).area > 0.02 * gone.area:
                continue
            less = Polygon([inner[0] if p is b else inner[1] if p is c else p for p in pts]).buffer(0).simplify(0.05)
            if less.geom_type == "Polygon" and less.area < poly.area:
                poly, changed = less, True
                break
    return poly


def _without_attachments(cells, rooms_all, room_names, mm_per_pt: float):
    """Drop what is only drawn against the outside of the wall: a tank, a plant pad, a step.

    Worked inwards from the edge. A space goes when it is wider than any wall, no traced room lies in it and no room name is
    printed in it. The wall behind it is then the edge, and stays because it is as thin as a wall.
    """
    import shapely
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union

    names = [Point(p) for p in room_names]
    half = WALL_CELL_MM / 2.0 / mm_per_pt
    room = MAX_ROOM_M2 * (1000.0 / mm_per_pt) ** 2     # names are printed in size strings and area tables too, outside the house

    known: dict[int, bool] = {}

    def is_wide(c) -> bool:
        x0, y0, x1, y1 = c.bounds
        return min(x1 - x0, y1 - y0) >= 2.0 * half and not c.buffer(-half, join_style=2).is_empty

    def wide(c) -> bool:
        if id(c) not in known:
            known[id(c)] = is_wide(c)
        return known[id(c)]

    def is_attachment(c) -> bool:
        # the space itself, or what its outer edge goes round: a pad drawn round a tank is as wide as the pad, not its rim
        return any(broad(s) and s.intersection(rooms_all).area < 0.2 * s.area and not (s.area <= room and any(s.contains(n) for n in names))
                   for s, broad in (((c, wide), (Polygon(c.exterior), is_wide)) if c.interiors else ((c, wide),)))

    cells = list(cells)
    # a sheet can close thousands of cells: the plainly narrow ones are told apart together
    x0, y0, x1, y1 = shapely.bounds(cells).reshape(-1, 4).T
    known.update((id(c), False) for c, broad in zip(cells, (x1 - x0 >= 2.0 * half) & (y1 - y0 >= 2.0 * half)) if not broad)
    apart = [is_attachment(c) for c in cells]
    loose = [c for c, out in zip(cells, apart) if out]
    kept = [c for c, out in zip(cells, apart) if not out]
    fixed = unary_union(kept) if loose else None      # joined once: only the loose ones change from round to round
    while loose:
        edge = unary_union([fixed, *loose])
        rim = unary_union([g.exterior for g in getattr(edge, "geoms", [edge])]).buffer(0.2)
        shapely.prepare(rim)                     # most lie well inside and never meet the edge
        inner = [c for c, meets in zip(loose, shapely.intersects(rim, shapely.get_exterior_ring(loose)))
                 if not meets or c.exterior.intersection(rim).length <= 1.0]
        if len(inner) == len(loose):
            break
        loose = inner
    # walls stand against a space; a beam or low wall that runs on past the last one closes nothing in
    spaces = [c for c in kept + loose if wide(c)]
    if not spaces:
        return kept + loose
    reach = unary_union(spaces).buffer(BUMP_DEPTH_MM / mm_per_pt, join_style=2)
    narrow = [c for c in kept + loose if not wide(c)]
    walls = shapely.intersection(narrow, reach)
    return spaces + [w for w, area in zip(walls, shapely.area(walls)) if area > 0]


NEAR_THE_HOUSE_MM = 4000.0


def named_rooms_just_outside(envelope, names, *, mm_per_pt: float) -> list[tuple[str, float, float]]:
    """Indoor room names printed close by a traced outline but not in it: the line ran behind a room it could not close."""
    from shapely.geometry import Point

    outline = outline_shape(envelope)
    if outline is None:
        return []
    # a name on the wall line itself is a label pushed aside, not a room left out
    return [(t, x, y) for t, x, y in names if not OUTDOOR_SPACE_RE.search(t)
            and 500.0 < outline.distance(Point(x, y)) * mm_per_pt <= NEAR_THE_HOUSE_MM]


ROOMS_THAT_SHOW_A_WING = 2
_SAME_ROOM = ((re.compile(r"\bL'?DRY\b"), "LAUNDRY"), (re.compile(r"\bENS\b"), "ENSUITE"), (re.compile(r"\bBED\b"), "BEDROOM"),
              (re.compile(r"\b(?:WC|W\.C\.?)(?!\w)"), "TOILET"), (re.compile(r"\bKIT\b"), "KITCHEN"),
              (re.compile(r"\bPDR\b"), "POWDER"))


def rooms_only_outside(left_out, names, regions, envelope, *, mm_per_pt: float) -> list[str]:
    """The rooms named just outside an outline that are named nowhere inside it.

    Plans print the room names again along their dimension lines, so a name outside means little while the same room stands inside.
    Rooms found only outside are a wing of the house the line ran behind."""
    from shapely.geometry import Point

    def kinds(text) -> set[str]:
        text = str(text).upper().replace("\u2019", "'")
        for short, full in _SAME_ROOM:
            text = short.sub(full, text)
        return {w.rstrip("S") for w in re.findall(r"[A-Z]{3,}", text.replace("'", ""))}

    outline = outline_shape(envelope)
    if outline is None:
        return []
    inside = [t for t, x, y in names if outline.distance(Point(x, y)) * mm_per_pt <= 500.0]
    inside += [t for r in regions or () for t in r.get("labels") or ()]
    held = set().union(*(kinds(t) for t in inside)) if inside else set()
    out: dict[str, str] = {}
    for text, _x, _y in left_out:
        new = kinds(text) - held
        if new and new == kinds(text) and not re.search(r"\d{3}", text):
            out.setdefault(" ".join(sorted(new)), text)
    # "ENTRY - RUMPUS" says nothing "ENTRY" and "RUMPUS" have not said
    return [t for k, t in out.items() if len(k.split()) == 1]


def takes_the_named_rooms_in(envelope, left_out, first) -> bool:
    """Whether another outline holds every room name the first left outside, and all the first one held."""
    from shapely.geometry import Point

    outline, before = outline_shape(envelope), outline_shape(first)
    return outline is not None and before is not None and all(outline.contains(Point(x, y)) for _t, x, y in left_out) \
        and before.difference(outline).area <= 0.02 * before.area


def trace_exterior_wall_envelope(
    drawings: Sequence[Mapping[str, Any]],
    *,
    mm_per_pt: float,
    openings: Sequence[Mapping[str, Any]] = (),
    regions: Sequence[Mapping[str, Any]] = (),
    region_of_interest: tuple[float, float, float, float] | None = None,
    heavy_wall_stroke_pt: float = 0.7,
    without_attachments: bool = False,
    room_names: Sequence[tuple[float, float]] = (),
    gap_reach_mm: float = 0.0,
    rooms_closed_across_gaps: Sequence[Sequence[Sequence[float]]] = (),
) -> dict[str, Any]:
    from shapely.geometry import Polygon
    from shapely.ops import polygonize, unary_union

    base = {"schema_version": WALL_ENVELOPE_SCHEMA_VERSION, "review_only": True,
            "quantity_authorized": False, "commercial_publishable": False,
            "basis": "outer_ring_of_polygonized_wall_faces_closed_across_openings"}
    if not mm_per_pt or mm_per_pt <= 0:
        return dict(base, status="ABSTAINED", reason="scale_unauthenticated")
    lines = _face_lines(drawings, region_of_interest, heavy_wall_stroke_pt) + _opening_closures(openings)
    if gap_reach_mm and lines:
        lines = _gaps_closed(lines, gap_reach_mm, mm_per_pt) + _angled_lines(drawings, region_of_interest, heavy_wall_stroke_pt, mm_per_pt)
    if len(lines) < 4:
        return dict(base, status="ABSTAINED", reason="insufficient_wall_faces")
    cells = [c for c in polygonize(unary_union(lines)) if c.area > 0]
    if not cells:
        return dict(base, status="ABSTAINED", reason="wall_faces_do_not_close")
    if without_attachments:
        rooms_all = _indoor_space(regions, openings, mm_per_pt)
        cells = _without_attachments(cells, rooms_all, room_names, mm_per_pt)
        if not cells:
            return dict(base, status="ABSTAINED", reason="wall_faces_do_not_close")
    # the outer wall goes round a room whose own wall line had to be carried across a gap
    merged = unary_union([*cells, *(Polygon(r).buffer(0.05, join_style=2) for r in rooms_closed_across_gaps)])
    if without_attachments:
        spike = SPIKE_MM / 2.0 / mm_per_pt       # a downpipe or meter box against the wall; the wall itself is never this thin
        merged = merged.buffer(-spike, join_style=2).buffer(spike, join_style=2)
        if merged.is_empty:
            return dict(base, status="ABSTAINED", reason="wall_faces_do_not_close")
        # two homes drawn either side of a party wall are one building
        gap = PARTY_WALL_GAP_MM / 2.0 / mm_per_pt
        merged = merged.buffer(gap, join_style=2).buffer(-gap, join_style=2)
    parts = sorted(getattr(merged, "geoms", [merged]), key=lambda g: -g.area)
    outer = Polygon(parts[0].exterior)
    if without_attachments:
        roofs = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if r.get("roof_below")]
        if roofs:
            # the edge of the roof below is drawn like a wall round this storey; without the roof it is a strip too thin to stay
            less = outer.difference(unary_union(roofs).buffer(0.1)).buffer(-spike, join_style=2).buffer(spike, join_style=2)
            if not less.is_empty:
                outer = Polygon(max(getattr(less, "geoms", [less]), key=lambda g: g.area).exterior)
        outer = _without_bumps(outer, rooms_all, mm_per_pt)
    s = mm_per_pt / 1000.0

    indoor = []
    for r in regions or ():
        name = str(r.get("display_name") or "")
        if r.get("role") not in (None, "named_region") or OUTDOOR_SPACE_RE.search(name):
            continue
        try:
            p = Polygon(r["polygon_pdf_pts"])
        except (KeyError, TypeError, ValueError):
            continue
        if not p.is_valid:
            p = p.buffer(0)
        if p.area > 0:
            indoor.append(p)
    coverage = None
    outside_m2 = None
    others = []
    if indoor:
        rooms = unary_union(indoor)
        coverage = rooms.intersection(outer).area / rooms.area if rooms.area > 0 else None
        if coverage is not None and coverage < MIN_ROOM_COVERAGE and without_attachments:
            # a second storey or building drawn on the same sheet has an outer wall of its own
            for part in parts[1:]:
                ring = Polygon(part.exterior)
                if ring.area * s * s >= MIN_SECOND_OUTLINE_M2 and ring.intersection(rooms).area >= MIN_ROOMS_IN_SECOND * ring.area:
                    ring = _without_bumps(ring, rooms_all, mm_per_pt)
                    others.append(Polygon(ring.exterior))
            coverage = rooms.intersection(unary_union([outer, *others])).area / rooms.area
        outside_m2 = round(rooms.difference(unary_union([outer, *others]) if others else outer).area * s * s, 3)
        if coverage is not None and coverage < MIN_ROOM_COVERAGE:
            return dict(base, status="ABSTAINED", reason="indoor_rooms_outside_traced_envelope",
                        indoor_room_coverage=round(coverage, 4), indoor_room_area_outside_m2=outside_m2,
                        candidate_perimeter_m=round(outer.exterior.length * s, 3))
    x0, y0, x1, y1 = outer.bounds
    return dict(
        base,
        status="CANDIDATE",
        reason=None,
        perimeter_m=round(sum(o.exterior.length for o in (outer, *others)) * s, 3),
        footprint_area_m2=round(sum(o.area for o in (outer, *others)) * s * s, 3),
        bbox_m=[round((x1 - x0) * s, 3), round((y1 - y0) * s, 3)],
        outer_ring_pdf_pts=[[round(x, 3), round(y, 3)] for x, y in outer.exterior.coords],
        detached_part_count=sum(1 for g in parts[1:] if g.area * s * s >= 1.0),
        indoor_room_coverage=None if coverage is None else round(coverage, 4),
        indoor_room_area_outside_m2=outside_m2,
        closed_opening_count=len(openings or ()),
        **({"other_outer_rings_pdf_pts": [[[round(x, 3), round(y, 3)] for x, y in o.exterior.coords] for o in others]} if others else {}),
    )


SCALE_AGREEMENT_FRACTION = 0.005
_ROOM_NAME_RE = re.compile(r"^(?:BED|BATH|ENS|KITCHEN|LIVING|FAMILY|DINING|LOUNGE|GARAGE|LAUNDRY|L'?DRY|WIR|STORE(?!Y)|STUDY|PORCH|PATIO|"
                           r"ALFRESCO|ENTRY|MASTER|THEATRE|MEALS|SUNROOM|RUMPUS|ENTERTAINMENT|OFFICE|(?:TOI(?:LET)?|W\.?C|HALL|ROOM)\.?$)", re.IGNORECASE)
# the rooms of an apartment block's basement or ground floor; each takes two words, so the line they stand on is read
_BUILDING_ROOM_RE = re.compile(r"^(?:MAIN\s+)?(?:COMMS|SWITCH|PUMP|FIRE\s+PUMP|BIKE|BICYCLE|PLANT|METER|WASTE|BIN|GARBAGE|STORAGE)\s+(?:ROOM|STORE)\b|^CAR\s?PARK(?:ING)?$", re.IGNORECASE)
_OVERALL_FIGURE_RE = re.compile(r"^\d{1,2},?\d{3}$")
_CHAIN_FIGURE_RE = re.compile(r"^(?:\d{1,2},?\d{3}|\d{2,3})$")
CHAIN_PLACE_MM = 450.0          # a size too small for its space is printed a little to one side


def _chain_over(words, axis: int, lo: float, hi: float, across: tuple[float, float], mm_per_pt: float) -> float | None:
    """The sum of a string of sizes printed beside the house from one end of it to the other, each size standing over its own part."""
    rows: dict[int, list[tuple[float, float]]] = {}
    for w in words or ():
        text = str(w[4]).strip()
        if not _CHAIN_FIGURE_RE.match(text):
            continue
        a0, b0, a1, b1 = (float(v) for v in w[:4])
        if len(text.replace(",", "")) > 2 and ((b1 - b0) > (a1 - a0)) != bool(axis):
            continue
        at, level = ((a0 + a1) / 2, (b0 + b1) / 2) if axis == 0 else ((b0 + b1) / 2, (a0 + a1) / 2)
        if across[0] <= level <= across[1]:
            continue
        for key in {round(level / 4.0), round(level / 4.0 + 0.5)}:
            rows.setdefault(key, []).append((at, float(text.replace(",", ""))))
    best, whole = None, (hi - lo) * mm_per_pt
    for row in rows.values():
        row = sorted(set(row))
        for i, (at, size) in enumerate(row):
            if abs((at - lo) * mm_per_pt - size / 2) > CHAIN_PLACE_MM:
                continue
            total, n = 0.0, 0
            for at, size in row[i:]:
                if abs((at - lo) * mm_per_pt - total - size / 2) > CHAIN_PLACE_MM:
                    break
                total, n = total + size, n + 1
                if n >= 2 and (best is None or abs(total - whole) < abs(best - whole)):
                    best = total
    return best


def cross_check_scale_against_printed_overalls(
    envelope: Mapping[str, Any],
    words: Sequence[Sequence[Any]],
    *,
    mm_per_pt: float,
) -> dict[str, Any]:
    """CL03: independent check of the locked scale against printed overall dimensions.

    The traced wall envelope's width and depth (measured at the locked scale)
    are compared with printed figures >= 3,000 mm placed outside the envelope
    on the matching sides (horizontal-reading figures above/below for width,
    vertical-reading figures left/right for depth). An axis is VERIFIED when a
    printed figure agrees within 0.5 %. Disagreement is reported as
    UNVERIFIED with the nearest deltas: an overall chain may legitimately
    measure to a different target (cladding, eaves, the storey below), so the
    scale is never changed here.
    """
    out: dict[str, Any] = {"method": "envelope_extent_vs_printed_overall_dimension",
                           "agreement_fraction": SCALE_AGREEMENT_FRACTION}
    ring = envelope.get("outer_ring_pdf_pts") if isinstance(envelope, Mapping) else None
    if envelope.get("status") != "CANDIDATE" or not ring or not mm_per_pt:
        return dict(out, status="UNAVAILABLE", reason="no_traced_envelope")
    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    extent = {"width": (x1 - x0) * mm_per_pt, "depth": (y1 - y0) * mm_per_pt}
    figs: dict[str, list[float]] = {"width": [], "depth": []}
    for w in words or ():
        txt = str(w[4]).strip()
        if not _OVERALL_FIGURE_RE.match(txt):
            continue
        val = float(txt.replace(",", ""))
        if val < 3000:
            continue
        wx0, wy0, wx1, wy1 = (float(v) for v in w[:4])
        cx, cy = (wx0 + wx1) / 2, (wy0 + wy1) / 2
        vertical_text = (wy1 - wy0) > (wx1 - wx0)
        if not vertical_text and x0 - 1 <= cx <= x1 + 1 and (cy < y0 or cy > y1):
            figs["width"].append(val)
        elif vertical_text and y0 - 1 <= cy <= y1 + 1 and (cx < x0 or cx > x1):
            figs["depth"].append(val)
    for axis, size in (("width", _chain_over(words, 0, x0, x1, (y0, y1), mm_per_pt)), ("depth", _chain_over(words, 1, y0, y1, (x0, x1), mm_per_pt))):
        if size is not None:
            figs[axis].append(size)
    axes = {}
    for axis, ext in extent.items():
        best = min(figs[axis], key=lambda v: abs(v - ext) / v, default=None)
        rel = None if best is None else abs(best - ext) / best
        axes[axis] = {
            "traced_extent_mm": round(ext, 1),
            "nearest_printed_mm": best,
            "relative_difference": None if rel is None else round(rel, 5),
            "verified": rel is not None and rel <= SCALE_AGREEMENT_FRACTION,
        }
    verified = sum(1 for a in axes.values() if a["verified"])
    return dict(out, status="VERIFIED" if verified == 2 else ("PARTIAL" if verified == 1 else "UNVERIFIED"),
                verified_axis_count=verified, axes=axes)


def indoor_name_points(words) -> list[tuple[float, float]]:
    """Where indoor room names are printed. A space with one of these in it is never taken for something outside the house."""
    return [((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2) for w in words or ()
            if _ROOM_NAME_RE.search(str(w[4])) and not OUTDOOR_SPACE_RE.search(str(w[4]))]


def outer_wall_proved_by_printed_size(drawings, words, *, mm_per_pt: float, openings, regions) -> dict[str, Any] | None:
    """The outer wall for a route that does not trace it itself, or None. It stands only when a printed overall size agrees."""
    if not mm_per_pt:
        return None
    ring = trace_exterior_wall_envelope(drawings, mm_per_pt=mm_per_pt, openings=openings, regions=regions, heavy_wall_stroke_pt=0.68,
                                        without_attachments=True, room_names=indoor_name_points(words))
    check = cross_check_scale_against_printed_overalls(ring, words, mm_per_pt=mm_per_pt)
    return dict(ring, printed_overall_check=check) if check.get("status") in ("VERIFIED", "PARTIAL") else None


ROOMS_IN_SOLID_WALLS = 0.98
WALL_BEHIND_FURNITURE_MM = 1500.0


UNREAD_WINDOW_MM = 2400.0
UNIT_AREA_AGREES = 0.02
DWELLING_SHADES_BASIS = "outline_of_dwellings_whose_shaded_area_agrees_with_the_area_printed_in_them"
MIN_UNIT_M2 = 25.0
_PRINTED_AREA_RE = re.compile(r"(\d{2,3}(?:\.\d{1,2})?)\s*(?:m2|m²|sqm)", re.IGNORECASE)


_DWELLING_TAG_RE = re.compile(r"^(?:UNIT|APT|APARTMENT|TYPE|BDRM|DWELLING|(?:U|UNIT|APT)\.?\d{1,3}[A-Z]?)$", re.IGNORECASE)


def _filled_shapes(drawings, with_colour: bool = False):
    """Each filled path as a shape, its corners taken in the order it is drawn; with its fill colour when asked."""
    from shapely.geometry import Polygon

    out = []
    for d in drawings or ():
        if not d.get("fill"):
            continue
        pts = []
        for it in d.get("items") or ():
            if it[0] == "l":
                pts += [(float(it[1][0]), float(it[1][1])), (float(it[2][0]), float(it[2][1]))]
            elif it[0] == "c":
                pts += [(float(it[1][0]), float(it[1][1])), (float(it[4][0]), float(it[4][1]))]
            elif it[0] == "re":
                r = it[1]
                pts += [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]
            elif it[0] == "qu":
                pts += [(float(q[0]), float(q[1])) for q in it[1]]
        if len(pts) >= 3:
            g = Polygon(pts).buffer(0)
            if not g.is_empty and g.area > 0:
                out.append((tuple(round(float(v), 2) for v in d["fill"]), g) if with_colour else g)
    return out


def envelope_of_printed_units(envelope, drawings, words, *, mm_per_pt: float) -> dict[str, Any]:
    """The outer walls of the dwellings on a sheet that shades each one and prints its area inside it.

    A shade counts as a dwelling only when its own area agrees with the area printed in it, and at least two do: the plan then proves
    each outline itself. Dwellings that share a wall are one outline; the stairs, lifts and lobbies between them are not in it.
    """
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union

    if envelope.get("status") == "CANDIDATE" or not mm_per_pt:
        return dict(envelope)
    s = mm_per_pt / 1000.0
    flat = [(float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4])) for w in words or ()]
    printed = []
    for i, (x0, y0, x1, y1, t) in enumerate(flat):
        m = _PRINTED_AREA_RE.fullmatch(t)
        if not m and re.fullmatch(r"\d{2,3}(?:\.\d{1,2})?", t) and i + 1 < len(flat) and re.fullmatch(r"m2|m²|sqm", flat[i + 1][4], re.IGNORECASE):
            m = re.match(r"(.*)", t)
        if m and float(m.group(1)) >= MIN_UNIT_M2:
            printed.append((float(m.group(1)), Point((x0 + x1) / 2, (y0 + y1) / 2)))
    if len(printed) < 2:
        return dict(envelope)
    coloured = [(c, g) for c, g in _filled_shapes(drawings, with_colour=True) if g.area * s * s >= 0.5 * MIN_UNIT_M2]
    shapes = [g for _c, g in coloured]
    tags = [Point((x0 + x1) / 2, (y0 + y1) / 2) for x0, y0, x1, y1, t in flat if _DWELLING_TAG_RE.fullmatch(t)]
    tagged = {i for i, g in enumerate(shapes) if any(g.contains(t) for t in tags)}
    units, used = [], set()
    for value, at in printed:
        fits = [(abs(g.area * s * s / value - 1.0), i) for i, g in enumerate(shapes) if i not in used and i in tagged and g.contains(at)]
        close = sorted(f for f in fits if f[0] <= UNIT_AREA_AGREES)
        if close:
            used.add(close[0][1])
            units.append(shapes[close[0][1]])
    if len(units) < 2:
        return dict(envelope, printed_unit_reading="fewer_than_two_shaded_dwellings_agree_with_their_printed_areas")
    # a dwelling whose printed area is rounded or left as its type's is still shaded like the ones that agree, and tagged as a dwelling
    proven_colours = {coloured[i][0] for i in used}
    others = [i for i in tagged - used if coloured[i][0] in proven_colours and MIN_UNIT_M2 <= shapes[i].area * s * s <= MAX_ROOM_M2 * 2
              and not any(shapes[i].contains(shapes[j]) or shapes[j].contains(shapes[i]) for j in used)]
    # a shade drawn round a smaller one of the same dwelling is not a second dwelling
    others = [i for i in others if not any(j != i and shapes[i].contains(shapes[j]) for j in others)]
    units += [shapes[i] for i in others]
    gap = WALL_CELL_MM / 2.0 / mm_per_pt                    # the shades stop at the wall: dwellings either side of one wall are one outline
    joined = unary_union(units).buffer(gap, join_style=2).buffer(-gap, join_style=2)
    parts = sorted((Polygon(g.exterior) for g in getattr(joined, "geoms", [joined]) if g.geom_type == "Polygon"), key=lambda g: -g.area)
    x0, y0, x1, y1 = parts[0].bounds
    rings = [[[round(x, 3), round(y, 3)] for x, y in g.exterior.coords] for g in parts]
    return dict({k: envelope[k] for k in ("schema_version", "review_only", "quantity_authorized", "commercial_publishable") if k in envelope},
                basis=DWELLING_SHADES_BASIS, status="CANDIDATE", reason=None, measured_to="inside_face_of_the_outer_walls",
                perimeter_m=round(sum(g.exterior.length for g in parts) * s, 3), footprint_area_m2=round(sum(g.area for g in parts) * s * s, 3),
                bbox_m=[round((x1 - x0) * s, 3), round((y1 - y0) * s, 3)], outer_ring_pdf_pts=rings[0],
                **({"other_outer_rings_pdf_pts": rings[1:]} if rings[1:] else {}),
                dwellings_proved_by_printed_area=len(used), dwellings_shaded_alike=len(others), indoor_room_coverage=None, closed_opening_count=0)


def _straight_lines(drawings, within):
    """Every straight line drawn inside within, as one shape."""
    from shapely.geometry import LineString
    from shapely.ops import unary_union

    lines = [LineString([(float(it[1][0]), float(it[1][1])), (float(it[2][0]), float(it[2][1]))])
             for d in drawings or () for it in d.get("items") or () if it[0] == "l"]
    lines += [LineString([(float(r.x0), y), (float(r.x1), y)]) for d in drawings or () for it in d.get("items") or () if it[0] == "re"
              for r in (it[1],) for y in (float(r.y0), float(r.y1))]
    lines += [LineString([(x, float(r.y0)), (x, float(r.y1))]) for d in drawings or () for it in d.get("items") or () if it[0] == "re"
              for r in (it[1],) for x in (float(r.x0), float(r.x1))]
    return unary_union([g for g in lines if g.length > 0 and g.intersects(within)]) if lines else None


def _closed_along_the_walls(walls, gap: float, outdoors=None, glass=None):
    """Each wall carried on along its own line until it meets another wall no further than gap away, across a window that was not read.

    The window's glass is drawn along the wall across the break: a break with nothing drawn in it may be a wall that is missing.
    Nothing is joined sideways from one wall to the next, and a wall is not carried across the open side of a porch or patio.
    """
    from shapely.affinity import scale
    from shapely.geometry import box
    from shapely.ops import unary_union

    k, bridges, run = 40.0, [], gap / 4.0
    for fx, fy in ((1.0, k), (k, 1.0)):
        # only the walls that run this way: what is longer this way than a quarter of the gap
        lengthwise = scale(scale(walls, fx, fy, origin=(0, 0)).buffer(-run / 2.0, cap_style=3, join_style=2).buffer(run / 2.0, cap_style=3, join_style=2),
                           1.0 / fx, 1.0 / fy, origin=(0, 0))
        for bar in getattr(lengthwise, "geoms", [lengthwise]):
            if bar.is_empty:
                continue
            x0, y0, x1, y1 = bar.bounds
            ends = ((box(x1, y0, x1 + gap, y1), 0, 1), (box(x0 - gap, y0, x0, y1), 2, -1)) if fx == 1.0 else (
                (box(x0, y1, x1, y1 + gap), 1, 1), (box(x0, y0 - gap, x1, y0), 3, -1))
            for probe, side, way in ends:
                hit = walls.intersection(probe)
                # the wall it runs into lies right across it: a frame or sill beside the line is not one
                across = [g for g in getattr(hit, "geoms", [hit]) if g.area > 0 and (
                    (g.bounds[3] - g.bounds[1] if fx == 1.0 else g.bounds[2] - g.bounds[0]) >= 0.9 * ((y1 - y0) if fx == 1.0 else (x1 - x0)))]
                if not across:
                    continue
                if fx == 1.0:
                    near = min(g.bounds[0] for g in across) if way > 0 else max(g.bounds[2] for g in across)
                    bridge = box(min(x1 if way > 0 else x0, near), y0, max(x1 if way > 0 else x0, near), y1)
                else:
                    near = min(g.bounds[1] for g in across) if way > 0 else max(g.bounds[3] for g in across)
                    bridge = box(x0, min(y1 if way > 0 else y0, near), x1, max(y1 if way > 0 else y0, near))
                if bridge.area <= 0 or (outdoors is not None and bridge.buffer(gap / 20.0).intersects(outdoors)):
                    continue
                span = (bridge.bounds[2] - bridge.bounds[0]) if fx == 1.0 else (bridge.bounds[3] - bridge.bounds[1])
                drawn = glass.intersection(bridge) if glass is not None else None
                if drawn is not None and not drawn.is_empty and max(
                        ((g.bounds[2] - g.bounds[0]) if fx == 1.0 else (g.bounds[3] - g.bounds[1])) for g in getattr(drawn, "geoms", [drawn])) >= 0.8 * span:
                    bridges.append(bridge)
    return unary_union([walls, *bridges])


def _level_at_openings(poly, boxes, mm_per_pt: float):
    """The outer line carried straight past each window: its sill or frame stands a little proud of the wall, or its glass a little back in it.

    One step, a run as long as the openings beside it, and one step back to the same line. Nothing deeper than FRAME_STEP_MM is touched."""
    from shapely.geometry import Polygon

    deep, near = FRAME_STEP_MM / mm_per_pt, 60.0 / mm_per_pt
    pts = list(poly.simplify(0.05).exterior.coords)[:-1]
    changed = True
    while changed and len(pts) > 4:
        changed = False
        n = len(pts)
        for i in range(n):
            a, b, c, d = (pts[(i + k) % n] for k in range(4))
            axis = 0 if abs(b[1] - c[1]) <= 0.05 else 1 if abs(b[0] - c[0]) <= 0.05 else None         # the way the wall runs
            if axis is None or abs(a[axis] - b[axis]) > 0.05 or abs(c[axis] - d[axis]) > 0.05 or abs(a[1 - axis] - d[1 - axis]) > 0.6:
                continue
            step = abs(a[1 - axis] - b[1 - axis])
            lo, hi = sorted((b[axis], c[axis]))
            if not 0.05 < step <= deep:
                continue
            at = lo                                            # one opening, or a window and door side by side, fill the run from end to end
            for o in sorted((o for o in boxes if o[1 - axis] - near <= b[1 - axis] <= o[3 - axis] + near and o[axis + 2] - o[axis] > o[3 - axis] - o[1 - axis]),
                            key=lambda o: o[axis]):
                if o[axis] >= lo - near and o[axis + 2] <= hi + near and abs(o[axis] - at) <= near:
                    at = o[axis + 2]
            if abs(at - hi) > near:
                continue
            keep = [p for p in pts if p is not b and p is not c]
            less = Polygon(keep).buffer(0).simplify(0.05)
            if less.geom_type == "Polygon" and not less.is_empty:
                pts, changed = list(less.exterior.coords)[:-1], True
                break
    return Polygon(pts)


def envelope_of_solid_walls(envelope, solid_walls, openings, regions, *, mm_per_pt: float, drawings=()) -> dict[str, Any]:
    """The outer wall where walls are drawn as filled shapes: the filled walls and the openings in them, when they close by themselves.

    It stands only when every indoor room lies inside the closed line, so a wall that was not read leaves the sheet held.
    """
    from shapely.geometry import Polygon, box
    from shapely.ops import unary_union

    solid_walls = [w for w in solid_walls or () if not w.is_empty]
    if envelope.get("status") == "CANDIDATE" or not solid_walls or not mm_per_pt:
        return dict(envelope)
    rooms = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if r.get("role") == "named_region" and len(r.get("polygon_pdf_pts") or ()) >= 3
             and not OUTDOOR_SPACE_RE.search(str(r.get("display_name") or ""))]
    if not rooms:
        return dict(envelope)
    touch, s = DOOR_REACH_MM / mm_per_pt, mm_per_pt / 1000.0
    indoors = unary_union(rooms)
    outdoor_spaces = unary_union([Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if len(r.get("polygon_pdf_pts") or ()) >= 3
                                  and OUTDOOR_SPACE_RE.search(str(r.get("display_name") or ""))]) or None
    pieces = [*solid_walls, *(box(*(float(v) for v in o["bounds_pdf_pts"])) for o in openings or () if len(o.get("bounds_pdf_pts") or ()) == 4)]
    blade = WALL_CELL_MM / mm_per_pt                        # a fence or blade wall that runs on past the house encloses nothing
    # furniture drawn against a wall can hold the floor read a sofa's depth off it, so the wall is looked for further out when it must be
    for reach_mm, along in ((WALL_CELL_MM, 0.0), (WALL_BEHIND_FURNITURE_MM, 0.0), (WALL_BEHIND_FURNITURE_MM, UNREAD_WINDOW_MM)):
        near = indoors.buffer(reach_mm / mm_per_pt, join_style=2)
        walls = unary_union([w for w in pieces if w.intersects(near)])
        if along:
            # a window that was not read leaves a break in the wall's own line, no wider than a window: bridge it along that line only
            walls = _closed_along_the_walls(walls, along / mm_per_pt, outdoors=outdoor_spaces, glass=_straight_lines(drawings, near))
        closed = walls.buffer(touch, join_style=2).buffer(-touch, join_style=2)
        whole = unary_union([Polygon(g.exterior) for g in getattr(closed, "geoms", [closed]) if g.geom_type == "Polygon"])
        whole = whole.buffer(-blade, join_style=2).buffer(blade, join_style=2).simplify(0.05)
        parts = sorted((g for g in getattr(whole, "geoms", [whole]) if g.geom_type == "Polygon" and g.intersects(indoors)
                        and g.area * s * s >= MIN_SECOND_OUTLINE_M2), key=lambda g: -g.area)
        share = indoors.intersection(unary_union(parts)).area / indoors.area if parts and indoors.area else 0.0
        if share >= ROOMS_IN_SOLID_WALLS:
            break
    if share < ROOMS_IN_SOLID_WALLS:
        return dict(envelope, solid_wall_reading="filled_walls_do_not_close_round_every_room", solid_wall_room_coverage=round(share, 3))
    glazed = [o["bounds_pdf_pts"] for o in openings or () if len(o.get("bounds_pdf_pts") or ()) == 4 and o.get("axis") != "angled"]
    parts = [_level_at_openings(g, glazed, mm_per_pt) for g in parts]
    x0, y0, x1, y1 = parts[0].bounds
    rings = [[[round(x, 3), round(y, 3)] for x, y in g.exterior.coords] for g in parts]
    return dict({k: envelope[k] for k in ("schema_version", "review_only", "quantity_authorized", "commercial_publishable") if k in envelope},
                basis="outline_of_filled_walls_and_their_openings", status="CANDIDATE", reason=None,
                perimeter_m=round(sum(g.exterior.length for g in parts) * s, 3), footprint_area_m2=round(sum(g.area for g in parts) * s * s, 3),
                bbox_m=[round((x1 - x0) * s, 3), round((y1 - y0) * s, 3)], outer_ring_pdf_pts=rings[0],
                **({"other_outer_rings_pdf_pts": rings[1:]} if rings[1:] else {}),
                indoor_room_coverage=round(share, 4), closed_opening_count=len(openings or ()))


FEWEST_NAMES = 4
MIN_SHADE_M2 = 2.0


_OPENING_LABEL_RE = re.compile(r"(?:W|D|SD|SGD|GD)\.?-?\d{1,3}[A-Z]?", re.IGNORECASE)


def _named_dwellings(words) -> list[tuple[str, tuple[float, float]]]:
    """The dwellings a sheet names: APT 101, UNIT 2, DWELLING B or U.03. A word alone ("indoor unit") names none, and U2 W09 is a window's label."""
    rows = [(str(w[4]).strip(), *(float(v) for v in w[:4])) for w in words or ()]
    out = []
    for t, x0, y0, x1, y1 in rows:
        if not _DWELLING_TAG_RE.fullmatch(t):
            continue
        tall = max(1.0, min(x1 - x0, y1 - y0))
        after = [u for u, a0, b0, a1, b1 in rows if (abs(b0 - y0) < 0.5 * tall and -1.0 < a0 - x1 < 1.2 * tall)
                 or (abs(a0 - x0) < 0.5 * tall and (-1.0 < y0 - b1 < 1.2 * tall or -1.0 < b0 - y1 < 0.4 * tall))]
        at = ((x0 + x1) / 2, (y0 + y1) / 2)
        if any(c.isdigit() for c in t):
            if not any(_OPENING_LABEL_RE.fullmatch(u) for u in after):
                out.append((re.sub(r"\D", "", t), at))
        else:
            out += [(u.upper(), at) for u in after if re.fullmatch(r"\d{1,4}[A-Z]?|[A-Z]", u, re.IGNORECASE)][:1]
    return out


def _bounds_of(shapes) -> tuple[float, float, float, float]:
    boxes = [g.bounds for g in shapes]
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def leaves_a_dwelling_outside(envelope, walls, words) -> bool:
    """True when the traced line holds some of the dwellings named among the walls and leaves others out: it is one flat, not the floor."""
    from shapely.geometry import Point
    from shapely.ops import unary_union

    line, walls = outline_shape(envelope), [w for w in walls or () if not w.is_empty]
    if line is None or line.is_empty or not walls:
        return False
    x0, y0, x1, y1 = _bounds_of(walls)
    held: dict[bool, set[str]] = {True: set(), False: set()}
    for name, (x, y) in _named_dwellings(words):
        if x0 <= x <= x1 and y0 <= y <= y1:
            held[line.buffer(1.0).contains(Point(x, y))].add(name)
    return bool(held[True]) and bool(held[False] - held[True])


DECK_EDGE_MM, DECK_STEPS_MM = 150.0, 600.0
LEAST_DECK_M2 = 2.0


def outline_without_decks(envelope, regions, *, mm_per_pt: float) -> dict[str, Any]:
    """The traced outer wall with a deck or porch at its edge left out: a balustrade drawn as heavy as a wall closes the line round it too.

    Only a space named outdoors and nothing else, standing at the edge of the line, goes. A courtyard with the house all round it stays,
    and so does everything when a room would lose floor or the house would fall in two."""
    from shapely.geometry import Polygon

    line = outline_shape(envelope)
    if line is None or line.geom_type != "Polygon" or (envelope or {}).get("other_outer_rings_pdf_pts"):
        return dict(envelope)
    s, edge, half = mm_per_pt / 1000.0, DECK_EDGE_MM / mm_per_pt, DECK_STEPS_MM / 2 / mm_per_pt
    shape = lambda r: Polygon(r["polygon_pdf_pts"]).buffer(0)
    known = [r for r in regions or () if len(r.get("polygon_pdf_pts") or ()) >= 3]
    decks = [shape(r) for r in known if _all_outdoors(str(r.get("display_name") or ""))]
    rooms = [shape(r) for r in known if r.get("role") == "named_region" and not _all_outdoors(str(r.get("display_name") or ""))]
    left = line
    for deck in decks:
        if deck.area * s * s < LEAST_DECK_M2 or deck.intersection(left).area < 0.9 * deck.area:
            continue
        if left.exterior.intersection(deck.buffer(edge, join_style=2)).length < 0.3 * deck.length:
            continue
        rest = left.difference(deck)
        solid = rest.buffer(-half, join_style=2).buffer(half, join_style=2)
        for strip in getattr(rest.difference(solid), "geoms", [rest.difference(solid)]):
            if not strip.is_empty and strip.distance(deck) <= 0.5:
                rest = rest.difference(strip.buffer(0.01, join_style=2))      # the balustrade itself, or the steps up
        parts = [g for g in getattr(rest, "geoms", [rest]) if g.geom_type == "Polygon" and g.area * s * s >= 0.05]
        if len(parts) == 1 and all(r.difference(parts[0]).area <= r.difference(left).area + 0.02 * r.area for r in rooms):
            left = Polygon(parts[0].exterior).simplify(0.05)
    if left is line:
        return dict(envelope)
    x0, y0, x1, y1 = left.bounds
    return dict(envelope, outer_ring_pdf_pts=[[round(x, 3), round(y, 3)] for x, y in left.exterior.coords], perimeter_m=round(left.exterior.length * s, 3),
                footprint_area_m2=round(left.area * s * s, 3), bbox_m=[round((x1 - x0) * s, 3), round((y1 - y0) * s, 3)], decks_left_out=True)


_MAIN_ROOMS = {"bed": re.compile(r"\bBED|\bMASTER\b", re.I), "kitchen": re.compile(r"\bKIT(?:CHEN)?\b", re.I),
               "living": re.compile(r"\b(?:LIVING|DINING|FAMILY|LOUNGE|MEALS)\b", re.I)}
BESIDE_THE_LINE_MM = 3000.0


def holds_only_a_corner_of_the_home(envelope, names, *, mm_per_pt: float) -> bool:
    """True when the traced line holds a named room but no bedroom, kitchen or living room, and two of those kinds stand just outside it.

    A line round a bathroom and its robe closes as well as one round the home. Counting names would not tell them apart: a sheet
    may draw a second plan beside the first, or print room names again along its dimension lines."""
    from shapely.geometry import Point

    line = outline_shape(envelope)
    if line is None or line.is_empty:
        return False
    line = line.buffer(1.0)
    far, inside, beside = BESIDE_THE_LINE_MM / float(mm_per_pt), False, set()
    for text, x, y in names or ():
        kinds, gap = {k for k, r in _MAIN_ROOMS.items() if r.search(text)}, line.distance(Point(x, y))
        if gap == 0.0:
            if kinds:
                return False
            inside = True
        elif gap <= far:
            beside |= kinds
    return inside and len(beside) >= 2


def envelope_round_named_dwellings(envelope, walls, openings, words, regions=(), *, mm_per_pt: float, drawings=()) -> dict[str, Any]:
    """The outer walls of a floor drawn in solid fill that prints the name of each dwelling, or of its rooms, whether or not they were read.

    The walls and the openings in them must close by themselves. They stand only when every dwelling and room name printed among
    the walls lies inside the closed line and no patio or balcony does. Blocks that stand apart are outlines of their own.
    """
    from shapely.geometry import Point, Polygon, box
    from shapely.ops import unary_union

    walls = [w for w in walls or () if not w.is_empty]
    if envelope.get("status") == "CANDIDATE" or not walls or not mm_per_pt:
        return dict(envelope)
    x0, y0, x1, y1 = _bounds_of(walls)
    at = [(str(w[4]).strip(), Point((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)) for w in words or ()]
    at = [(t, p) for t, p in at if x0 <= p.x <= x1 and y0 <= p.y <= y1]
    dwellings = [Point(x, y) for _name, (x, y) in _named_dwellings(words) if x0 <= x <= x1 and y0 <= y <= y1]
    indoors = dwellings + [p for t, p in at if _ROOM_NAME_RE.search(t) and not OUTDOOR_SPACE_RE.search(t)]
    from pb_residential_room_cells import _lines, _with_room_below
    indoors += [Point(x, y) for t, x, y, _h in _with_room_below(_lines(words or ())) if _BUILDING_ROOM_RE.search(t) and x0 <= x <= x1 and y0 <= y <= y1]
    outdoors = [p for t, p in at if OUTDOOR_SPACE_RE.search(t)]
    if len(dwellings) < 2 and len(indoors) < FEWEST_NAMES:
        return dict(envelope)
    s, touch, blade = mm_per_pt / 1000.0, DOOR_REACH_MM / mm_per_pt, WALL_CELL_MM / mm_per_pt
    joined = unary_union([*walls, *(box(*(float(v) for v in o["bounds_pdf_pts"])) for o in openings or () if len(o.get("bounds_pdf_pts") or ()) == 4)])
    # a window with no tag still has its glass drawn along the wall's own line
    joined = _closed_along_the_walls(joined, UNREAD_WINDOW_MM / mm_per_pt, glass=_straight_lines(drawings, joined.buffer(blade)))
    closed = joined.buffer(touch, join_style=2).buffer(-touch, join_style=2)
    whole = unary_union([Polygon(g.exterior) for g in getattr(closed, "geoms", [closed]) if g.geom_type == "Polygon"])
    whole = whole.buffer(-blade, join_style=2).buffer(blade, join_style=2).simplify(0.05)
    parts = sorted((g for g in getattr(whole, "geoms", [whole]) if g.geom_type == "Polygon" and g.area * s * s >= MIN_SECOND_OUTLINE_M2
                    and any(g.contains(p) for p in indoors)), key=lambda g: -g.area)
    left_out = sum(not any(g.contains(p) for g in parts) for p in indoors)
    rooms = unary_union([Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if r.get("role") == "named_region" and len(r.get("polygon_pdf_pts") or ()) >= 3
                         and not OUTDOOR_SPACE_RE.search(str(r.get("display_name") or ""))])
    room_share = rooms.intersection(unary_union(parts)).area / rooms.area if parts and rooms.area else 1.0
    held = unary_union(parts)
    beyond = [g for r in regions or () if len(r.get("polygon_pdf_pts") or ()) >= 3 and not OUTDOOR_SPACE_RE.search(str(r.get("display_name") or ""))
              for g in (Polygon(r["polygon_pdf_pts"]).buffer(0),) if g.intersection(held).area < 0.5 * g.area]
    inner = [box(*(float(v) for v in o["bounds_pdf_pts"])).buffer(touch) for o in openings or () if len(o.get("bounds_pdf_pts") or ()) == 4 and not o.get("label")]
    # a room outside the line with a door from inside it is a room of the dwelling that the line cuts off
    cut_off = sum(any(d.intersects(g) and d.intersects(held.buffer(-blade)) for d in inner) for g in beyond)
    if cut_off:
        return dict(envelope, named_dwelling_reading="a_room_with_a_door_into_a_dwelling_is_outside_the_line", rooms_cut_off=cut_off)
    # a window beyond the line, or a piece of a dwelling's shade, shows that a room was cut off
    around = held.buffer(touch, join_style=2)
    windows = [box(*(float(v) for v in o["bounds_pdf_pts"])) for o in openings or () if len(o.get("bounds_pdf_pts") or ()) == 4 and o.get("opening_category") == "window"]
    if any(not around.intersects(w) for w in windows):
        return dict(envelope, named_dwelling_reading="a_window_is_outside_the_line")
    shades = [(c, g) for c, g in _filled_shapes(drawings, with_colour=True) if g.area * s * s >= MIN_SHADE_M2 and 0.98 > min(c) and max(c) > 0.5
              and max(c) - min(c) >= 0.02]
    colours = {c for c, g in shades if any(g.contains(p) for p in dwellings)}
    if any(g.difference(around).area > (1.0 - ROOMS_IN_SOLID_WALLS) * g.area for c, g in shades if c in colours):
        return dict(envelope, named_dwelling_reading="part_of_a_shaded_dwelling_is_outside_the_line")
    if not parts or left_out or room_share < ROOMS_IN_SOLID_WALLS or any(g.contains(p) for g in parts for p in outdoors):
        return dict(envelope, named_dwelling_reading="walls_do_not_close_round_every_dwelling", dwellings_or_rooms_left_out=left_out)
    a0, b0, a1, b1 = parts[0].bounds
    rings = [[[round(x, 3), round(y, 3)] for x, y in g.exterior.coords] for g in parts]
    return dict({k: envelope[k] for k in ("schema_version", "review_only", "quantity_authorized", "commercial_publishable") if k in envelope},
                basis="outline_of_filled_walls_and_their_openings_round_every_named_dwelling", status="CANDIDATE", reason=None,
                perimeter_m=round(sum(g.exterior.length for g in parts) * s, 3), footprint_area_m2=round(sum(g.area for g in parts) * s * s, 3),
                bbox_m=[round((a1 - a0) * s, 3), round((b1 - b0) * s, 3)], outer_ring_pdf_pts=rings[0],
                **({"other_outer_rings_pdf_pts": rings[1:]} if rings[1:] else {}),
                named_dwellings=len(dwellings), indoor_room_coverage=None, closed_opening_count=len(openings or ()))


MAX_BUILT_IN_M2 = 4.0
ON_A_WALL_MM = 40.0
MAX_OFF_THE_WALLS = 0.06
MAX_OPEN_STRETCH_MM = 1500.0
MAX_ENTRY_MM = 2400.0           # a double front door that was not read
MAX_OUTLINE_TO_ROOMS = 1.7


def _walls_and_cupboards(cells, spaces, half: float, max_cupboard: float):
    """Between the heavy lines: what is no wider than a wall, and the small wide parts where nobody read a room.

    A wall whose end was left open runs into a room or a cupboard as one shape, so each shape is taken apart by width."""
    walls, cupboards = [], []
    for c in cells:
        wide = c.buffer(-half, join_style=2).buffer(half, join_style=2)
        if wide.is_empty:
            walls.append(c)
            continue
        walls += [g for g in getattr(c.difference(wide), "geoms", [c.difference(wide)]) if g.geom_type == "Polygon" and g.area > 0]
        cupboards += [g for g in getattr(wide, "geoms", [wide]) if g.geom_type == "Polygon" and 0 < g.area <= max_cupboard
                      and g.intersection(spaces).area <= 0.1 * g.area]
    return walls, cupboards


MIN_FACE_PAIR_MM = 60.0
MIN_FACE_RUN_MM = 400.0


def _walls_between_face_pairs(lines, spaces, mm_per_pt: float) -> list:
    """The strip between two wall faces that run side by side, whatever happens at its ends. No room may lie in it."""
    from shapely.geometry import box

    runs: tuple[list, list] = ([], [])
    for line in lines:
        (x0, y0), (x1, y1) = line.coords[0], line.coords[-1]
        axis = 0 if abs(y1 - y0) < abs(x1 - x0) else 1
        lo, hi, level = (min(x0, x1), max(x0, x1), y0) if axis == 0 else (min(y0, y1), max(y0, y1), x0)
        if (hi - lo) * mm_per_pt >= MIN_FACE_RUN_MM:
            runs[axis].append((level, lo, hi))
    out = []
    for axis, faces in enumerate(runs):
        faces.sort()
        for i, (level, lo, hi) in enumerate(faces):
            for other, low, high in faces[i + 1:]:
                gap = (other - level) * mm_per_pt
                if gap > WALL_CELL_MM:
                    break
                a, b = max(lo, low), min(hi, high)
                if gap < MIN_FACE_PAIR_MM or (b - a) * mm_per_pt < MIN_FACE_RUN_MM:
                    continue
                strip = box(a, level, b, other) if axis == 0 else box(level, a, other, b)
                if strip.intersection(spaces).area <= 0.1 * strip.area:
                    out.append(strip)
    return out


def _walls_between_angled_faces(lines, spaces, deg: float, mm_per_pt: float) -> list:
    """The same strips where the walls run at an angle: found with the sheet turned until those walls stand square."""
    from shapely import affinity
    from shapely.geometry import LineString

    square = []
    for line in lines:
        (x0, y0), (x1, y1) = affinity.rotate(line, -deg, origin=(0, 0)).coords
        if min(abs(x1 - x0), abs(y1 - y0)) <= 0.02 * max(abs(x1 - x0), abs(y1 - y0)):
            level = abs(y1 - y0) < abs(x1 - x0)
            square.append(LineString([(x0, (y0 + y1) / 2), (x1, (y0 + y1) / 2)] if level else [((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1)]))
    return [affinity.rotate(g, deg, origin=(0, 0)) for g in _walls_between_face_pairs(square, affinity.rotate(spaces, -deg, origin=(0, 0)), mm_per_pt)]


def _all_outdoors(name: str) -> bool:
    """An open-plan space that takes in a patio is still indoors; one is outdoors only when every name in it is."""
    parts = [p for p in name.split("/") if p.strip()]
    return bool(parts) and all(OUTDOOR_SPACE_RE.search(p) or _GARDEN_RE.search(p) for p in parts)


def envelope_round_rooms_and_walls(envelope, drawings, solid_walls, openings, regions, *, mm_per_pt: float, wall_strokes_pt, region_of_interest=None) -> dict[str, Any]:
    """The outer wall as the edge of everything built: rooms, walls, built-in cupboards and openings, joined.

    Fins, thick walls with shelves in them and a front door that was not read all leave the wall lines open, so the rooms hold the
    shape together there. The edge must still be drawn: it stands only when nearly all of it lies on a wall or an opening and no
    stretch off them is longer than a doorway. Walls that run on to enclose a room nobody read stay in, so that floor shows as unread.
    """
    import shapely
    from shapely.geometry import Polygon, box
    from shapely.ops import polygonize, unary_union

    from pb_residential_angled_walls import angled_faces, wall_directions

    if envelope.get("status") == "CANDIDATE" or not mm_per_pt:
        return dict(envelope)
    rooms = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if r.get("role") == "named_region" and len(r.get("polygon_pdf_pts") or ()) >= 3
             and not _all_outdoors(str(r.get("display_name") or ""))]
    if not rooms:
        return dict(envelope)
    s, mm = mm_per_pt / 1000.0, 1.0 / mm_per_pt
    indoors = unary_union(rooms)
    spaces = unary_union([Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if len(r.get("polygon_pdf_pts") or ()) >= 3])
    frames = [box(*(float(v) for v in o["bounds_pdf_pts"])) for o in openings or () if len(o.get("bounds_pdf_pts") or ()) == 4 and o.get("axis") != "angled"]
    frames += [Polygon(o["corners_pdf_pts"]).buffer(0) for o in openings or () if o.get("axis") == "angled" and len(o.get("corners_pdf_pts") or ()) == 4]
    touch, half, blade = DOOR_REACH_MM * mm, WALL_CELL_MM / 2.0 * mm, WALL_CELL_MM * mm
    closures = _opening_closures(openings)
    for stroke in sorted({round(float(w), 3) for w in wall_strokes_pt if w}, reverse=True):
        lines = _face_lines(drawings, region_of_interest, 0.97 * stroke)
        if len(lines) < 4:
            continue
        askew = angled_faces(drawings, openings, mm_per_pt=mm_per_pt, weight=0.97 * stroke, region_of_interest=region_of_interest)
        drawn_lines = lines + closures + askew
        cells = [c for c in polygonize(shapely.unary_union(drawn_lines, grid_size=0.05) if askew else unary_union(drawn_lines)) if c.area > 0]
        thin, built_in = _walls_and_cupboards(cells, spaces, half, MAX_BUILT_IN_M2 / (s * s))
        walls = [*thin, *solid_walls, *_walls_between_face_pairs(lines, spaces, mm_per_pt)]
        for deg in wall_directions(drawings, mm_per_pt=mm_per_pt, weight=0.97 * stroke) if askew else ():
            walls += _walls_between_angled_faces(askew, spaces, deg, mm_per_pt)
        closed = unary_union([*rooms, *walls, *built_in, *frames]).buffer(touch, join_style=2).buffer(-touch, join_style=2)
        whole = unary_union([Polygon(g.exterior) for g in getattr(closed, "geoms", [closed]) if g.geom_type == "Polygon" and g.intersects(indoors)])
        whole = whole.buffer(-blade, join_style=2).buffer(blade, join_style=2)
        # a door in the outer wall that was not read leaves a notch no deeper than the wall
        filled = whole.buffer(MAX_OPEN_STRETCH_MM / 2 * mm, join_style=2).buffer(-MAX_OPEN_STRETCH_MM / 2 * mm, join_style=2).difference(whole)
        notches = [g for g in getattr(filled, "geoms", [filled]) if g.geom_type == "Polygon" and g.area > 0 and g.buffer(-half, join_style=2).is_empty
                   and g.distance(indoors) <= ON_A_WALL_MM * mm]
        whole = unary_union([whole, *(n.buffer(0.05, join_style=2) for n in notches)]).simplify(0.05)
        parts = sorted((Polygon(g.exterior) for g in getattr(whole, "geoms", [whole]) if g.geom_type == "Polygon" and g.intersects(indoors)
                        and g.area * s * s >= MIN_SECOND_OUTLINE_M2), key=lambda g: -g.area)
        if not parts or indoors.intersection(unary_union(parts)).area < ROOMS_IN_SOLID_WALLS * indoors.area:
            continue
        if sum(g.area for g in parts) > MAX_OUTLINE_TO_ROOMS * indoors.area:
            continue
        drawn = unary_union([*walls, *built_in, *frames, *(n.buffer(0.1) for n in notches)]).buffer(ON_A_WALL_MM * mm)
        length = sum(g.exterior.length for g in parts)
        off = unary_union([g.exterior for g in parts]).difference(drawn)
        bare = [g.length for g in getattr(off, "geoms", [off]) if not g.is_empty]
        if sum(bare) > MAX_OFF_THE_WALLS * length or max(bare, default=0.0) * mm_per_pt > MAX_ENTRY_MM:
            continue
        x0, y0, x1, y1 = parts[0].bounds
        rings = [[[round(x, 3), round(y, 3)] for x, y in g.exterior.coords] for g in parts]
        return dict({k: envelope[k] for k in ("schema_version", "review_only", "quantity_authorized", "commercial_publishable") if k in envelope},
                    basis="edge_of_rooms_walls_and_openings_lying_on_drawn_walls", status="CANDIDATE", reason=None, wall_stroke_pt=stroke,
                    perimeter_m=round(length * s, 3), footprint_area_m2=round(sum(g.area for g in parts) * s * s, 3),
                    bbox_m=[round((x1 - x0) * s, 3), round((y1 - y0) * s, 3)], outer_ring_pdf_pts=rings[0],
                    **({"other_outer_rings_pdf_pts": rings[1:]} if rings[1:] else {}),
                    indoor_room_coverage=1.0, outline_on_drawn_walls=round(1.0 - sum(bare) / length, 4), closed_opening_count=len(openings or ()))
    return dict(envelope)


NICK_MM = 150.0


def _nicks_closed(lines, mm_per_pt: float):
    """A long wall face that stops a nick short of the wall it runs into, carried on to it: nothing opens in less than a wall's thickness."""
    from shapely.geometry import LineString

    runs: tuple[list, list] = ([], [])
    for line in lines:
        (x0, y0), (x1, y1) = line.coords[0], line.coords[-1]
        axis = 0 if abs(y1 - y0) < abs(x1 - x0) else 1
        runs[axis].append((min(x0, x1), max(x0, x1), y0) if axis == 0 else (min(y0, y1), max(y0, y1), x0))
    reach, long, out = NICK_MM / mm_per_pt, MIN_CORNER_WALL_MM / mm_per_pt, []
    for axis in (0, 1):
        for lo, hi, level in runs[axis]:
            if hi - lo < long:
                continue
            crossing = [at for a, b, at in runs[1 - axis] if a - 0.01 <= level <= b + 0.01]
            for end, way in ((lo, -1), (hi, 1)):
                ahead = [way * (at - end) for at in crossing if 0.0 < way * (at - end) <= reach]
                if ahead and not any(abs(at - end) <= _EXTEND_PT for at in crossing):
                    to = end + way * (min(ahead) + _EXTEND_PT)
                    out.append(LineString([(end, level), (to, level)] if axis == 0 else [(level, end), (level, to)]))
    return out


def _gaps_closed(lines, reach_mm: float, mm_per_pt: float):
    """The wall lines, with each line carried across the gaps in it: a window or garage door that was not read leaves one."""
    from shapely.geometry import LineString

    levels: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
    for line in lines:
        (x0, y0), (x1, y1) = line.coords[0], line.coords[-1]
        axis = 0 if abs(y1 - y0) < abs(x1 - x0) else 1
        lo, hi, level = (min(x0, x1), max(x0, x1), y0) if axis == 0 else (min(y0, y1), max(y0, y1), x0)
        levels.setdefault((axis, round(level * 2)), []).append((lo, hi, level))
    out = list(lines)
    for (axis, _key), runs in levels.items():
        runs.sort()
        end = runs[0][1]
        for lo, hi, level in runs[1:]:
            if 0 < (lo - end) * mm_per_pt <= reach_mm:
                a, b = end - _EXTEND_PT, lo + _EXTEND_PT
                out.append(LineString([(a, level), (b, level)] if axis == 0 else [(level, a), (level, b)]))
            end = max(end, hi)
    return out + _nicks_closed(out, mm_per_pt)


MIN_CORNER_WALL_MM = 1000.0


def _corners_closed(lines, reach_mm: float, mm_per_pt: float):
    """The two walls either side of a missing corner, carried on until they meet: glass round a corner leaves both ends open."""
    from shapely.geometry import LineString

    runs: tuple[list, list] = ([], [])
    for line in lines:
        (x0, y0), (x1, y1) = line.coords[0], line.coords[-1]
        axis = 0 if abs(y1 - y0) < abs(x1 - x0) else 1
        lo, hi, level = (min(x0, x1), max(x0, x1), y0) if axis == 0 else (min(y0, y1), max(y0, y1), x0)
        if (hi - lo) * mm_per_pt >= MIN_CORNER_WALL_MM:
            runs[axis].append((lo, hi, level))
    out, reach = [], reach_mm / mm_per_pt
    for lo, hi, y in runs[0]:
        for end, way in ((lo, -1), (hi, 1)):
            met = []
            for low, high, x in runs[1]:
                across = way * (x - end)
                up = min(((low - y), low), ((y - high), high))[1] if y < low or y > high else None
                if up is not None and 0.0 <= across <= reach and 1.0 < abs(up - y) <= reach:
                    met.append((across + abs(up - y), x, up))
            if met:
                _d, x, up = min(met)
                out += [LineString([(end - way * _EXTEND_PT, y), (x + way * _EXTEND_PT, y)]), LineString([(x, y), (x, up)])]
    return list(lines) + out


MIN_WALL_LINE_M = 40.0
MAX_WALL_WEIGHTS = 5
GAP_REACH_MM = 6200.0


def _line_weights(drawings, mm_per_pt: float) -> list[float]:
    """The line weights this sheet draws enough long straight lines in to be a house, heaviest first."""
    from pb_residential_wall_gap_openings import _axis_segments

    length: dict[float, float] = {}
    for w, _axis, _level, lo, hi, _idx in _axis_segments(drawings, set()):
        if 600.0 <= (hi - lo) * mm_per_pt <= 18000.0 and w >= 0.1:
            length[round(w, 2)] = length.get(round(w, 2), 0.0) + (hi - lo) * mm_per_pt / 1000.0
    return sorted((w for w, total in length.items() if total >= MIN_WALL_LINE_M), reverse=True)[:MAX_WALL_WEIGHTS]


def envelope_at_sheet_wall_weight(envelope, drawings, words, *, mm_per_pt: float, wall_stroke_pt: float | None, **kw) -> dict[str, Any]:
    """The outer wall again, at the line weight this sheet draws its walls in, when the usual heavier weight left it open.

    Lighter lines also carry paving, boundaries and furniture, so the second reading stands only when the printed overall
    sizes agree with its width or its depth. Any other weight, and any reading with gaps in the wall line carried across, stands
    only when the printed sizes agree with both.
    """
    if envelope.get("status") == "CANDIDATE":
        return dict(envelope)
    held = dict(envelope)
    names = indoor_name_points(words)

    def read(weight: float, gaps_closed: bool):
        ring = trace_exterior_wall_envelope(drawings, mm_per_pt=mm_per_pt, heavy_wall_stroke_pt=0.97 * weight, without_attachments=True,
                                            room_names=names, gap_reach_mm=GAP_REACH_MM if gaps_closed else 0.0, **kw)
        if ring.get("status") != "CANDIDATE":
            return ring, None
        return ring, cross_check_scale_against_printed_overalls(ring, words, mm_per_pt=mm_per_pt).get("status")

    if wall_stroke_pt and wall_stroke_pt < 0.7:
        again, check = read(wall_stroke_pt, False)
        if check in ("VERIFIED", "PARTIAL"):
            return dict(again, wall_stroke_pt=round(wall_stroke_pt, 3))
        if check is not None:
            held["lighter_line_reading"] = "closed_but_no_printed_overall_agrees"
    weights = _line_weights(drawings, mm_per_pt)
    for gaps_closed in (False, True):
        for weight in weights:
            again, check = read(weight, gaps_closed)
            # the overall sizes do not show a recess left out of the line: every room read must stand inside it too
            if check == "VERIFIED" and (again.get("indoor_room_coverage") or 0.0) >= 0.99:
                return dict(again, wall_stroke_pt=round(weight, 3), wall_line_gaps_closed=gaps_closed, outline_proof="printed_sizes_agree_with_both_ways")
    return held


__all__ = [
    "envelope_of_printed_units",
    "envelope_round_named_dwellings",
    "holds_only_a_corner_of_the_home",
    "outline_without_decks",
    "leaves_a_dwelling_outside",
    "DWELLING_SHADES_BASIS",
    "envelope_of_solid_walls",
    "outline_shape",
    "envelope_at_sheet_wall_weight",
    "indoor_name_points",
    "outer_wall_proved_by_printed_size",
    "OUTDOOR_SPACE_RE",
    "WALL_ENVELOPE_SCHEMA_VERSION",
    "cross_check_scale_against_printed_overalls",
    "trace_exterior_wall_envelope",
]
