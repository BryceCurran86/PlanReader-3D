"""Connect native open-plan ownership to MB05/06/07 without promoting hints.

One selected original ring, not the largest page ring. The native symbol
classifier can restore removable ink; a structural cavity still needs its
own independently issued boundary receipt. No ceiling area is copied from
a floor plan, and no commercial quantity is granted here.
"""
from __future__ import annotations

import math

from shapely.geometry import Polygon, box
from pb_migration_contracts import EvidenceResolutionStatus

from pb_cursor_mb_exclusion_net_openplan_shadow import (
    classify_internal_exclusion_rings_shadow,
    net_physical_room_area_candidate_shadow,
    grouped_open_plan_section_floor_evidence_shadow,
)


def review_selected_grouped_room_net(*, parent, ownership, drawings, words,
                                     legend_lines, source_sha256, page_index, family):
    blocked = {"status": "ABSTAINED", "measurement_authorized": False,
               "commercial_publishable": False, "net_area_m2": None,
               "family": family, "source_sha256": source_sha256, "page_index": page_index}
    if (family not in ("floor", "ceiling")
            or getattr(parent, "source_sha256", None) != source_sha256
            or getattr(parent, "page_index", None) != page_index
            or getattr(parent, "status", None) is not EvidenceResolutionStatus.CANDIDATE
            or ownership.get("source_ring_id", ownership.get("physical_room_id")) != parent.record_id):
        return {**blocked, "reason": "original_parent_lineage_unresolved"}
    holes = tuple(getattr(parent, "interior_hole_rings_pdf_pts", ()))
    if getattr(parent, "hole_count", None) != len(holes):
        return {**blocked, "reason": "incomplete_native_exclusion_inventory"}
    try:
        outer = Polygon(parent.polygon_pdf_pts)
        net = Polygon(parent.polygon_pdf_pts, holes=holes)
        if (not outer.is_valid or not net.is_valid or net.area <= 0
                or not math.isfinite(net.area)):
            return {**blocked, "reason": "invalid_native_parent_geometry"}
        labels = []
        for row in ownership.get("sections", ()):
            bounds = row.get("label_bounds_pdf_pts")
            if bounds is None or not net.contains(box(*bounds)):
                return {**blocked, "reason": "section_not_inside_selected_native_parent"}
            labels.append({"text": row["label"], "bbox": bounds})
    except (ValueError, TypeError, KeyError, AttributeError):
        return {**blocked, "reason": "invalid_native_parent_geometry"}

    from pb_source_room_trace_acceptance_runtime import classify_architectural_symbol_holes
    native = classify_architectural_symbol_holes(holes, drawings, words, legend_lines) if holes else ()
    # Cursor's hints are constrained to this exact ring; neither a compact
    # shape nor a shared exterior wall ID is structural evidence.
    hints = classify_internal_exclusion_rings_shadow(
        parent_ring_pdf_pts=parent.polygon_pdf_pts,
        interior_hole_rings_pdf_pts=holes,
        source_sha256=source_sha256, page_index=page_index)
    classes = []
    for i, hole in enumerate(holes):
        evidence = native[i] if i < len(native) else {}
        proven_symbol = (evidence.get("classification") in
                         ("nonstructural_fixture", "nonstructural_door_leaf")
                         and bool(evidence.get("source_path_ids"))
                         and evidence.get("structural_deduction_authorized") is False)
        classes.append({
            "exclusion_index": i, "area_pt2": Polygon(hole).area,
            "classification": "removable_fixture" if proven_symbol else "ambiguous_exclusion",
            "native_evidence": evidence, "polygon_pdf_pts": hole,
        })
    area = net_physical_room_area_candidate_shadow(
        parent_ring_pdf_pts=parent.polygon_pdf_pts,
        exclusion_classifications=classes, source_sha256=source_sha256, page_index=page_index)
    grouping = grouped_open_plan_section_floor_evidence_shadow(
        section_labels=labels, parent_ring_pdf_pts=parent.polygon_pdf_pts,
        source_sha256=source_sha256, page_index=page_index)
    # The source-owned room audit, rather than the label bbox heuristic,
    # establishes which parent these labels refer to. Still review only.
    return {**blocked, "status": area["status"],
            "reason": area["reason"], "source_ring_id": parent.record_id,
            "physical_room_id": ownership["physical_room_id"],
            "native_exclusion_classifications": tuple(classes),
            "cursor_exclusion_hints": hints, "net_review": area,
            "section_group_review": grouping,
            "native_drawn_void_area_pt2": outer.area - net.area,
            "metric_authority_required": True}
