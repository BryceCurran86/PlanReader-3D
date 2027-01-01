"""What the 3D editor has to know to draw the pages a plan set does not have.

The pages the set does have, by their own printed titles, and which of the model's sizes were not read from the plans. The editor draws a missing page only
once every item on it is accounted for, so a size nobody printed has to be named here. Nothing in this file changes a reading or a quantity.
"""
from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence

_READ_ROOFS = ("authenticated_pitch", "authenticated_flat_or_low_pitch", "slopes_traced_on_the_roof_plan", "two_printed_pitches_meeting_where_the_sloping_ceilings_top_out")
_TOLD = ("unhostedOpenings", "servicesNotPlaced", "fixturesOutsideHouse", "doorsCoveredOver")


def pages_in_the_set(report: Optional[Mapping[str, Any]]) -> Optional[list[dict[str, Any]]]:
    """Every page with its title and what it draws; None when the reading kept no list of pages."""
    sheets = ((report or {}).get("drawing_set_registration") or {}).get("sheets")
    if not sheets:
        return None
    out = []
    for sheet in sheets:
        role = str(sheet.get("sheet_role") or "")
        kinds = [str(k) for k in sheet.get("page_kinds") or ()] or ([role] if role and role not in ("unproven", "other_drawing") else [])
        # A page measured as a floor plan is one, whatever else its title says.
        if sheet.get("classification") == "floor_plan" and "floor_plan" not in kinds:
            kinds.append("floor_plan")
        out.append({"page": int(sheet.get("page_index", 0)) + 1, "title": str(sheet.get("page_title") or sheet.get("title") or ""), "kinds": kinds})
    return out


def sizes_not_read(page: Mapping[str, Any]) -> dict[str, str]:
    """Openings whose size was not read from the plans, and what was used for it."""
    from pb_residential_heights_ceilings import window_height_is_assumed

    out = {}
    for o in ((page.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}).get("openings") or ():
        name, source = str(o.get("opening_id") or ""), str((o.get("height_evidence") or {}).get("height_source") or "")
        if not name:
            continue
        if not o.get("takeoff_width_mm"):
            out[name] = "no width was read"
        elif not o.get("opening_height_mm"):
            out[name] = "no height was read"
        elif window_height_is_assumed(o) or source.startswith("standard_"):
            out[name] = f"a standard height of {float(o['opening_height_mm']):,.0f} mm is used, because the plans print none"
    return out


def plan_pages_for_the_editor(report: Optional[Mapping[str, Any]], pages: Sequence[Mapping[str, Any]], design: Mapping[str, Any]) -> dict[str, Any]:
    """The note kept with the 3D model. One entry per storey, lowest first, in step with the model's take-off reference."""
    from pb_vr_ordered_geometry_exporter import takeoff_reference

    summary = design.get("orderedGeometrySummary") or {}
    by_page: dict[int, dict[str, str]] = {}
    for p in pages:                      # two storeys drawn on one sheet share its page
        by_page.setdefault(int(p.get("page_index", 0)) + 1, {}).update(sizes_not_read(p))
    storeys = [by_page[s["page"]] for s in takeoff_reference(pages, design)["storeys"]]
    return {
        "pages": pages_in_the_set(report),
        "sizesNotRead": storeys,
        "wallHeightRead": summary.get("heightAuthority") == "authenticated_source_height",
        "slabThicknessRead": summary.get("slabThicknessAuthority") == "documented",
        "roofRead": summary.get("roofAuthority") in _READ_ROOFS,
        **{k: int(summary.get(k) or 0) for k in _TOLD},
    }


__all__ = ["pages_in_the_set", "plan_pages_for_the_editor", "sizes_not_read"]
