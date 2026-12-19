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


def _opening_closures(openings):
    from shapely.geometry import LineString

    out = []
    for o in openings or ():
        b = o.get("bounds_pdf_pts")
        if not (isinstance(b, (list, tuple)) and len(b) == 4) or o.get("axis") == "angled":
            continue
        x0, y0, x1, y1 = (float(v) for v in b)
        horizontal = o.get("axis") == "horizontal" if o.get("axis") else (x1 - x0) >= (y1 - y0)
        if horizontal:
            out += [LineString([(x0 - _EXTEND_PT, y0), (x1 + _EXTEND_PT, y0)]),
                    LineString([(x0 - _EXTEND_PT, y1), (x1 + _EXTEND_PT, y1)])]
        else:
            out += [LineString([(x0, y0 - _EXTEND_PT), (x0, y1 + _EXTEND_PT)]),
                    LineString([(x1, y0 - _EXTEND_PT), (x1, y1 + _EXTEND_PT)])]
    return out


SPIKE_MM = 260.0
WALL_CELL_MM = 420.0


def _without_attachments(cells, regions, room_names, mm_per_pt: float):
    """Drop what is only drawn against the outside of the wall: a tank, a plant pad, a step.

    Worked inwards from the edge. A space goes when it is wider than any wall, no traced room lies in it and no room name is
    printed in it. The wall behind it is then the edge, and stays because it is as thin as a wall.
    """
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union

    rooms = []
    for r in regions or ():
        pts = r.get("polygon_pdf_pts") or ()
        if len(pts) >= 3:
            rooms.append(Polygon(pts).buffer(0))
    rooms_all = unary_union(rooms) if rooms else Polygon()
    names = [Point(p) for p in room_names]
    half = WALL_CELL_MM / 2.0 / mm_per_pt

    def is_attachment(c) -> bool:
        return (not c.buffer(-half, join_style=2).is_empty and c.intersection(rooms_all).area < 0.2 * c.area
                and not any(c.contains(n) for n in names))

    loose = [c for c in cells if is_attachment(c)]
    kept = [c for c in cells if not is_attachment(c)]
    while loose:
        edge = unary_union([*kept, *loose])
        rim = unary_union([g.exterior for g in getattr(edge, "geoms", [edge])]).buffer(0.2)
        inner = [c for c in loose if c.exterior.intersection(rim).length <= 1.0]
        if len(inner) == len(loose):
            break
        loose = inner
    return kept + loose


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
        cells = _without_attachments(cells, regions, room_names, mm_per_pt)
        if not cells:
            return dict(base, status="ABSTAINED", reason="wall_faces_do_not_close")
    merged = unary_union(cells)
    if without_attachments:
        spike = SPIKE_MM / 2.0 / mm_per_pt       # a downpipe or meter box against the wall; the wall itself is never this thin
        merged = merged.buffer(-spike, join_style=2).buffer(spike, join_style=2)
        if merged.is_empty:
            return dict(base, status="ABSTAINED", reason="wall_faces_do_not_close")
    parts = sorted(getattr(merged, "geoms", [merged]), key=lambda g: -g.area)
    outer = Polygon(parts[0].exterior)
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


def envelope_at_sheet_wall_weight(envelope, drawings, words, *, mm_per_pt: float, wall_stroke_pt: float | None, **kw) -> dict[str, Any]:
    """The outer wall again, at the line weight this sheet draws its walls in, when the usual heavier weight left it open.

    Lighter lines also carry paving, boundaries and furniture, so the second reading stands only when the printed overall
    sizes agree with its width or its depth.
    """
    if envelope.get("status") == "CANDIDATE" or not wall_stroke_pt or wall_stroke_pt >= 0.7:
        return dict(envelope)
    names = [((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2) for w in words or () if _ROOM_NAME_RE.search(str(w[4]))]
    again = trace_exterior_wall_envelope(drawings, mm_per_pt=mm_per_pt, heavy_wall_stroke_pt=0.97 * wall_stroke_pt,
                                         without_attachments=True, room_names=names, **kw)
    if again.get("status") != "CANDIDATE":
        return dict(envelope)
    check = cross_check_scale_against_printed_overalls(again, words, mm_per_pt=mm_per_pt)
    if check.get("status") not in ("VERIFIED", "PARTIAL"):
        return dict(envelope, lighter_line_reading="closed_but_no_printed_overall_agrees")
    return dict(again, wall_stroke_pt=round(wall_stroke_pt, 3))


__all__ = [
    "envelope_at_sheet_wall_weight",
    "OUTDOOR_SPACE_RE",
    "WALL_ENVELOPE_SCHEMA_VERSION",
    "cross_check_scale_against_printed_overalls",
    "trace_exterior_wall_envelope",
]
