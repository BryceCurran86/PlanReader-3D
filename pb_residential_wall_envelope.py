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
    r"\b(ALFRESCO|PORCH|POR'?|PORTICO|PATIO|DECK|VERANDAH|VERANDA|BALCONY|PERGOLA|COURTYARD|COURT|TERRACE|CARPORT|PRIVATE\s+OPEN\s+SPACE)\b",
    re.IGNORECASE,
)
MIN_ROOM_COVERAGE = 0.95
_EXTEND_PT = 0.3


def _face_lines(drawings, roi, heavy_wall_stroke_pt):
    from shapely.geometry import LineString

    from pb_residential_wall_gap_openings import _axis_segments

    lines = []
    for w, axis, lvl, lo, hi, _idx in _axis_segments(drawings, set()):
        if w < heavy_wall_stroke_pt:
            continue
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
BUMP_WIDTH_MM = 5000.0
MIN_WALL_MM = 70.0
PARTY_WALL_GAP_MM = 150.0
DOOR_REACH_MM = 120.0
MAX_ROOM_M2 = 150.0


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
        if len(pts) < 3 or OUTDOOR_SPACE_RE.search(name):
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
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union

    names = [Point(p) for p in room_names]
    half = WALL_CELL_MM / 2.0 / mm_per_pt
    room = MAX_ROOM_M2 * (1000.0 / mm_per_pt) ** 2     # names are printed in size strings and area tables too, outside the house

    def wide(c) -> bool:
        return not c.buffer(-half, join_style=2).is_empty

    def is_attachment(c) -> bool:
        # the space itself, or what its outer edge goes round: a pad drawn round a tank is as wide as the pad, not its rim
        return any(wide(s) and s.intersection(rooms_all).area < 0.2 * s.area and not (s.area <= room and any(s.contains(n) for n in names))
                   for s in ((c, Polygon(c.exterior)) if c.interiors else (c,)))

    loose = [c for c in cells if is_attachment(c)]
    kept = [c for c in cells if not is_attachment(c)]
    while loose:
        edge = unary_union([*kept, *loose])
        rim = unary_union([g.exterior for g in getattr(edge, "geoms", [edge])]).buffer(0.2)
        inner = [c for c in loose if c.exterior.intersection(rim).length <= 1.0]
        if len(inner) == len(loose):
            break
        loose = inner
    # walls stand against a space; a beam or low wall that runs on past the last one closes nothing in
    spaces = [c for c in kept + loose if wide(c)]
    if not spaces:
        return kept + loose
    reach = unary_union(spaces).buffer(BUMP_DEPTH_MM / mm_per_pt, join_style=2)
    walls = [c.intersection(reach) for c in kept + loose if not wide(c)]
    return spaces + [w for w in walls if w.area > 0]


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
) -> dict[str, Any]:
    from shapely.geometry import Polygon
    from shapely.ops import polygonize, unary_union

    base = {"schema_version": WALL_ENVELOPE_SCHEMA_VERSION, "review_only": True,
            "quantity_authorized": False, "commercial_publishable": False,
            "basis": "outer_ring_of_polygonized_wall_faces_closed_across_openings"}
    if not mm_per_pt or mm_per_pt <= 0:
        return dict(base, status="ABSTAINED", reason="scale_unauthenticated")
    lines = _face_lines(drawings, region_of_interest, heavy_wall_stroke_pt) + _opening_closures(openings)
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
    merged = unary_union(cells)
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
    if indoor:
        rooms = unary_union(indoor)
        coverage = rooms.intersection(outer).area / rooms.area if rooms.area > 0 else None
        outside_m2 = round(rooms.difference(outer).area * s * s, 3)
        if coverage is not None and coverage < MIN_ROOM_COVERAGE:
            return dict(base, status="ABSTAINED", reason="indoor_rooms_outside_traced_envelope",
                        indoor_room_coverage=round(coverage, 4), indoor_room_area_outside_m2=outside_m2,
                        candidate_perimeter_m=round(outer.exterior.length * s, 3))
    x0, y0, x1, y1 = outer.bounds
    return dict(
        base,
        status="CANDIDATE",
        reason=None,
        perimeter_m=round(outer.exterior.length * s, 3),
        footprint_area_m2=round(outer.area * s * s, 3),
        bbox_m=[round((x1 - x0) * s, 3), round((y1 - y0) * s, 3)],
        outer_ring_pdf_pts=[[round(x, 3), round(y, 3)] for x, y in outer.exterior.coords],
        detached_part_count=sum(1 for g in parts[1:] if g.area * s * s >= 1.0),
        indoor_room_coverage=None if coverage is None else round(coverage, 4),
        indoor_room_area_outside_m2=outside_m2,
        closed_opening_count=len(openings or ()),
    )


SCALE_AGREEMENT_FRACTION = 0.005
_ROOM_NAME_RE = re.compile(r"^(?:BED|BATH|ENS|KITCHEN|LIVING|FAMILY|DINING|LOUNGE|GARAGE|LAUNDRY|L'?DRY|WIR|STORE|STUDY|PORCH|PATIO|"
                           r"ALFRESCO|ENTRY|MASTER|THEATRE|MEALS|SUNROOM|RUMPUS)", re.IGNORECASE)
_OVERALL_FIGURE_RE = re.compile(r"^\d{1,2},?\d{3}$")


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


def envelope_at_sheet_wall_weight(envelope, drawings, words, *, mm_per_pt: float, wall_stroke_pt: float | None, **kw) -> dict[str, Any]:
    """The outer wall again, at the line weight this sheet draws its walls in, when the usual heavier weight left it open.

    Lighter lines also carry paving, boundaries and furniture, so the second reading stands only when the printed overall
    sizes agree with its width or its depth.
    """
    if envelope.get("status") == "CANDIDATE" or not wall_stroke_pt or wall_stroke_pt >= 0.7:
        return dict(envelope)
    again = trace_exterior_wall_envelope(drawings, mm_per_pt=mm_per_pt, heavy_wall_stroke_pt=0.97 * wall_stroke_pt,
                                         without_attachments=True, room_names=indoor_name_points(words), **kw)
    if again.get("status") != "CANDIDATE":
        return dict(envelope)
    check = cross_check_scale_against_printed_overalls(again, words, mm_per_pt=mm_per_pt)
    if check.get("status") not in ("VERIFIED", "PARTIAL"):
        return dict(envelope, lighter_line_reading="closed_but_no_printed_overall_agrees")
    return dict(again, wall_stroke_pt=round(wall_stroke_pt, 3))


__all__ = [
    "envelope_at_sheet_wall_weight",
    "indoor_name_points",
    "outer_wall_proved_by_printed_size",
    "OUTDOOR_SPACE_RE",
    "WALL_ENVELOPE_SCHEMA_VERSION",
    "cross_check_scale_against_printed_overalls",
    "trace_exterior_wall_envelope",
]
