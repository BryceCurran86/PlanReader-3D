"""CL13/CL29/CL30: what each storey's roof, slab and eaves are measured on.

* A storey's footprint is the outer wall line together with the covered outdoor spaces traced beside it. It is not the
  sum of the rooms: joining rooms across wall thicknesses leaves slits, and every slit adds its two edges to the eaves.
* A lower storey has roof only where the storey above does not stand on it, and only the ground storey has a slab.
  Storeys are stacked only when one stair is drawn on every level, going up on the lower and down on the upper.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Optional, Sequence

from shapely.affinity import affine_transform
from shapely.geometry import Polygon
from shapely.ops import unary_union

# Two drawn outlines of one wall on two sheets differ by less than this; a thinner strip is not a piece of roof.
OUTLINE_TOLERANCE_MM = 300.0
_OPEN_TO_SKY_RE = re.compile(r"\b(?:COURT|COURT\s?YARD|LIGHT\s?WELL|OPEN\s+TO\s+SKY|DRIVEWAY|GARDEN|PLANTER)\b", re.IGNORECASE)


_STOREY_RE = re.compile(r"\b(LOWER GROUND|UPPER GROUND|BASEMENT(?: LEVEL)?(?: \d+)?|MEZZANINE|LOFT|ATTIC|GROUND|LOWER|UPPER|FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|"
                        r"(?:LEVEL|STOREY) \d+)\b", re.IGNORECASE)
_HOME_RE = re.compile(r"\b(?:UNIT|DWELLING|TOWNHOUSE|VILLA|LOT|TYPE|APARTMENT) ?[A-Z0-9]+\b", re.IGNORECASE)


def may_be_storeys_of_one_building(titles: Sequence[Optional[str]]) -> bool:
    """False only when the plan titles show no plan stands on another: every one names the same storey, or each names its own home."""
    storeys = [tuple(sorted({m.upper() for m in _STOREY_RE.findall(str(t or ""))})) for t in titles]
    homes = [tuple(sorted({m.upper() for m in _HOME_RE.findall(str(t or ""))})) for t in titles]
    if all(storeys) and len(set(storeys)) == 1:
        return False
    return not (not any(storeys) and all(homes) and len(set(homes)) == len(homes))


def _polygon(points) -> Optional[Polygon]:
    if not points or len(points) < 3:
        return None
    poly = Polygon([(float(p[0]), float(p[1])) for p in points]).buffer(0)
    return poly if poly.geom_type in ("Polygon", "MultiPolygon") and not poly.is_empty else None


def storey_footprint(envelope: Mapping[str, Any] | None, regions: Sequence[Mapping[str, Any]], mm_per_pt: float):
    """The storey's outline in PDF points, or None when its outer wall line was not traced."""
    if not mm_per_pt or not envelope or envelope.get("status") != "CANDIDATE":
        return None
    outer = _polygon(envelope.get("outer_ring_pdf_pts"))
    if outer is None:
        return None
    names = [(r, str(r.get("display_name") or "")) for r in regions]
    spaces = [p for r, name in names if r.get("role") == "named_region" and not _OPEN_TO_SKY_RE.search(name)
              and (p := _polygon(r.get("polygon_pdf_pts"))) is not None]
    reach = OUTLINE_TOLERANCE_MM / 2.0 / mm_per_pt
    joined = unary_union([outer, *spaces]).buffer(reach, join_style=2).buffer(-reach, join_style=2)
    for r, name in names:
        court = _polygon(r.get("polygon_pdf_pts")) if _OPEN_TO_SKY_RE.search(name) else None
        if court is not None:
            joined = joined.difference(court)
    return joined if not joined.is_empty else None


def stacked_storeys(pages: Sequence[Mapping[str, Any]]) -> dict[int, dict[str, Any]]:
    """Per page index: whether a storey is below it, and the outline of the storey above in that page's own points."""
    from pb_residential_stair_wells import shared_stair_corners_m

    levels = [p for p in pages if p.get("status") == "CANDIDATE" and p.get("regions")]
    if len(levels) < 2:
        return {}
    unproven = {int(p["page_index"]): {"stacking_unproven": True} for p in levels}
    corners = shared_stair_corners_m(levels)
    if not corners:
        return unproven
    marks = [set(p["stair_wells"][0].get("directions") or ()) for p in levels]
    if len(levels) == 2 and "DN" in marks[0] and "UP" in marks[1] and "UP" not in marks[0]:
        levels, corners, marks = levels[::-1], corners[::-1], marks[::-1]
    if any("UP" not in m for m in marks[:-1]) or any("DN" not in m for m in marks[1:]):
        return unproven
    out: dict[int, dict[str, Any]] = {}
    for i, page in enumerate(levels):
        above = None
        if i + 1 < len(levels):
            upper = levels[i + 1]
            outline = storey_footprint(upper.get("exterior_wall_envelope"), upper["regions"], upper["mm_per_pt"])
            if outline is not None:
                s_up, s_here = upper["mm_per_pt"] / 1000.0, page["mm_per_pt"] / 1000.0
                k = s_up / s_here
                above = affine_transform(outline, [k, 0, 0, k, (corners[i][0] - corners[i + 1][0]) / s_here,
                                                   (corners[i][1] - corners[i + 1][1]) / s_here])
        s_low, s_here = levels[0]["mm_per_pt"] / 1000.0, page["mm_per_pt"] / 1000.0
        # moves this storey's points onto the lowest storey's, where both are drawn at one scale
        shift = ((corners[0][0] - corners[i][0]) / s_low, (corners[0][1] - corners[i][1]) / s_low) if abs(s_low / s_here - 1.0) <= 0.01 else None
        out[int(page["page_index"])] = {"level": i, "shift_to_lowest_pts": shift, "storey_below": i > 0, "storey_above": i + 1 < len(levels), "outline_above": above}
    return out


def roof_of_storey(footprint, outline_above, eave_mm: float, mm_per_pt: float) -> dict[str, Any]:
    """Roof outline, its plan area, the eaves length and the soffit area, leaving out what the storey above covers."""
    from shapely.geometry import MultiPolygon

    scale = mm_per_pt / 1000.0
    reach = OUTLINE_TOLERANCE_MM / 2.0 / mm_per_pt
    under = footprint
    if outline_above is not None:
        under = footprint.difference(outline_above).buffer(-reach, join_style=2).buffer(reach, join_style=2)
        under = under.difference(outline_above)
    roof = under.buffer(eave_mm / mm_per_pt, join_style=2) if eave_mm > 0 and not under.is_empty else under
    if outline_above is not None:
        roof = roof.difference(outline_above)
    parts = [g for g in getattr(roof, "geoms", [roof]) if g.geom_type == "Polygon" and g.area * scale * scale >= 0.5]
    roof = MultiPolygon(parts)
    edge = unary_union([g.exterior for g in parts]) if parts else None
    if edge is not None and outline_above is not None:       # where the roof meets the upper wall there is no gutter
        edge = edge.difference(outline_above.buffer(2.0 * reach, join_style=2))
    pieces = []
    for g in parts:
        x0, y0, x1, y1 = g.bounds
        w, d = (x1 - x0) * scale, (y1 - y0) * scale
        touch = g.exterior.intersection(outline_above.buffer(reach, join_style=2)) if outline_above is not None else None
        if touch is None or touch.length < reach:
            pieces.append({"span_m": round(w, 3), "run_m": round(d, 3), "against_storey_above": False})
            continue
        # the roof runs away from the longer side it leans on
        along_x = sum(abs(b[0] - a[0]) for s in getattr(touch, "geoms", [touch]) if s.geom_type == "LineString" for a, b in zip(s.coords, s.coords[1:]))
        along_x = along_x >= touch.length / 2.0
        pieces.append({"span_m": round(w if along_x else d, 3), "run_m": round(d if along_x else w, 3), "against_storey_above": True})
    return {
        "pieces": pieces, "outline": roof, "plan_area_m2": round(roof.area * scale * scale, 3),
        "eaves_lm": round(edge.length * scale, 3) if edge is not None else 0.0,
        "soffit_m2": round(max(0.0, roof.difference(under).area) * scale * scale, 3) if eave_mm > 0 else 0.0,
        "wall_under_eaves_lm": round(sum(g.exterior.difference(outline_above.buffer(2.0 * reach, join_style=2)).length if outline_above is not None
                                         else g.exterior.length for g in getattr(under, "geoms", [under]) if g.geom_type == "Polygon") * scale, 3),
    }
