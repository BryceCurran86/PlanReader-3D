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


def review_rcp_equipment_tags(holes, words, legend_lines):
    """Native legend/label correspondence, not permission to deduct a cutout."""
    import re
    definitions = {}
    lines = [str(line).strip().upper() for line in legend_lines]
    for code, description in zip(lines, lines[1:]):
        if (re.fullmatch(r"[A-Z][A-Z0-9-]{1,7}", code)
                and re.search(r"\b(?:LIGHT|DOWNLIGHT|TROFFER|SENSOR|GRILLE|AIR REGISTER|EXHAUST HOOD|EXIT SIGN)\b", description)
                and re.search(r"\b(?:ELEC|MECH)\.", description)):
            definitions.setdefault(code, set()).add(description)
    result = []
    for i, hole in enumerate(holes):
        shape = Polygon(hole)
        matches = [(str(w[4]).strip().upper(), tuple(w[:4])) for w in words
                   if len(w) >= 5 and len(definitions.get(str(w[4]).strip().upper(), ())) == 1
                   and shape.contains(box(*w[:4])) and box(*w[:4]).area > 0]
        if len(matches) == 1:
            code, bounds = matches[0]
            result.append({"exclusion_index": i, "legend_code": code,
                           "legend_description": next(iter(definitions[code])),
                           "native_label_bbox": bounds, "status": "EQUIPMENT_TAG_REVIEW",
                           "structural_deduction_authorized": False,
                           "ceiling_penetration_authenticated": False})
    return tuple(result)


def review_native_wall_island(*, hole, wall_path_ids, drawings, source_sha256,
                              page_index, family):
    """Independently re-read the exact retained native wall fill paths.

    Only a floor-plan island wholly occupied by explicit wall-layer paint
    qualifies for this source review. A centreline, a wall-adjacent fixture,
    an empty cavity surrounded by walls or a projected architectural island
    on an RCP cannot establish an actual net-surface deduction.
    """
    from shapely.errors import GEOSException
    from shapely.ops import unary_union
    from pb_layered_wall_doorway_room_ring_shadow import (
        _is_black, _polygon_of_closed_line_path,
    )
    from pb_wall_layer_evidence_shadow import is_explicit_wall_layer_name
    from pb_migration_contracts import stable_contract_id

    if (family != "floor" or not wall_path_ids
            or any(type(i) is not int or i < 0 or i >= len(drawings)
                   for i in wall_path_ids)
            or len(set(wall_path_ids)) != len(wall_path_ids)):
        return None
    try:
        shape = Polygon(hole)
        if not shape.is_valid or shape.area <= 0:
            return None
        parts = []
        ids = tuple(sorted(wall_path_ids))
        for i in ids:
            row = drawings[i]
            layer = row.get("layer")
            if (type(layer) is not str or not is_explicit_wall_layer_name(layer)
                    or not _is_black(row.get("fill"))
                    or type(row.get("fill_opacity")) not in (int, float)
                    or row["fill_opacity"] != 1
                    or row.get("scissor") is not None):
                return None
            items = tuple(row.get("items", ()))
            if len(items) == 1 and items[0][0] == "re":
                part = box(*items[0][1])
            else:
                # A single explicitly closed, straight source path only.
                if not row.get("closePath"):
                    return None
                part = _polygon_of_closed_line_path(items)
            if (part is None or not part.is_valid or part.area <= 0
                    or part.intersection(shape).area <= 0):
                return None
            parts.append(part)
        # Compare actual paint footprint, not its bounding rectangle. No
        # buffering to invent the missing portion of a structural island.
        painted = unary_union(parts)
        if not painted.equals(shape):
            return None
        # Later opaque or translucent foreign fill may conceal/change this
        # native wall. Reject any intersecting paint that we cannot re-prove.
        owned = set(ids)
        for i in range(ids[0] + 1, len(drawings)):
            if i in owned:
                continue
            row = drawings[i]
            if row.get("fill") is None:
                continue
            rect = row.get("rect")
            if rect is None:
                return None
            if box(*rect).intersection(shape).area > 0:
                return None
        receipt = {
            "source_sha256": source_sha256, "page_index": page_index,
            "family": family, "polygon_pdf_pts": tuple(tuple(p) for p in hole),
            "native_wall_path_indices": ids,
            "area_pt2": float(shape.area),
        }
        return {**receipt, "record_id": stable_contract_id(
            "native_grouped_floor_wall_island_review", receipt, digest_chars=32),
            "status": "NATIVE_WALL_FILL_REVIEW_CORROBORATED",
            "commercial_publishable": False}
    except (GEOSException, ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError):
        return None


def _measure_reviewed_net(*, area, parent_ring, structural_holes, measure, scope):
    """Allocate the independently measured surface around proven exclusions."""
    if (area.get("status") != "CANDIDATE"
            or area.get("ambiguous_exclusion_pt2") != 0):
        return None
    try:
        parent = Polygon(parent_ring, holes=structural_holes)
        outer = Polygon(parent_ring)
        if not parent.is_valid or parent.area <= 0:
            return None
        if (not math.isclose(outer.area - parent.area, area["structural_exclusion_pt2"],
                             rel_tol=1e-9, abs_tol=1e-9)
                or not math.isclose(parent.area, area["net_area_pt2"],
                                    rel_tol=1e-9, abs_tol=1e-9)):
            return None
        return measure(polygon_pdf_pts=parent_ring,
                       interior_holes_pdf_pts=structural_holes, **scope)
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def review_independent_grouped_metric(*, page, parent_ring, area, drawings, words,
                                      source_sha256, page_index, family,
                                      structural_holes=()):
    """Same original plan view, its own figured dimensions; never floor copying."""
    from pb_viewport_segmentation import (
        segment_page_viewports, is_segment_page_viewports_product,
        is_authoritative_derived_viewport, validate_non_overlapping_viewports,
    )
    from pb_source_same_page_figured_scale_shadow import (
        recover_native_ticked_scale_witnesses, corroborate_same_page_figured_scale_shadow,
        measure_polygon_from_same_page_scale_shadow,
    )
    from dataclasses import asdict
    blocked = {"status": "ABSTAINED", "gross_metric": None, "net_metric": None,
               "measurement_authorized": False, "commercial_publishable": False}
    shape = Polygon(parent_ring)
    allowed = {"reflected_ceiling_plan"} if family == "ceiling" else {"floor_plan", "floor_finish_plan"}
    views = tuple(segment_page_viewports(page, page_number=page_index+1,
                    source_connected_table_cell_shadow=True,
                    source_native_multipath_semantic_frame_shadow=True,
                    source_connected_text_cell_plan_frame_shadow=True))
    if not views or not all(is_segment_page_viewports_product(v) for v in views) or not validate_non_overlapping_viewports(views):
        return {**blocked, "reason": "original_plan_view_inventory_unresolved"}
    matching = [v for v in views if v.view_type in allowed
                and (v.status == "resolved" or is_authoritative_derived_viewport(v))
                and v.bounding_box is not None and box(*v.bounding_box).covers(shape)]
    if len(matching) != 1:
        return {**blocked, "reason": "independent_plan_view_not_unique"}
    view = matching[0]
    scope = dict(source_sha256=source_sha256, page_number=page_index+1,
                 viewport_id=view.view_id)
    witnesses = recover_native_ticked_scale_witnesses(drawings, words, **scope,
                    viewport_bbox=tuple(view.bounding_box))
    scale = corroborate_same_page_figured_scale_shadow(source_sha256=source_sha256,
        page_number=page_index+1, target_viewport_id=view.view_id,
        page_rect_pts=tuple(page.rect*page.derotation_matrix),
        target_viewport_bbox_pdf_pts=tuple(view.bounding_box),
        target_room_bbox_pdf_pts=tuple(shape.bounds), witnesses=witnesses)
    gross = measure_polygon_from_same_page_scale_shadow(scale_report=scale,
                    polygon_pdf_pts=parent_ring, **scope)
    # Independent same-view scale, with the exact reviewed deduction rings.
    # A scalar exclusion total is never enough to compute the net surface.
    net = (_measure_reviewed_net(
        area=area, parent_ring=parent_ring, structural_holes=structural_holes,
        measure=measure_polygon_from_same_page_scale_shadow,
        scope={**scope, "scale_report": scale}) if gross is not None else None)
    return {**blocked, "status": "METRIC_REVIEW_COMPUTED" if gross else "ABSTAINED",
            "reason": "same_page_figured_scale_review" if gross else "same_page_scale_unresolved",
            "viewport_id": view.view_id, "scale": asdict(scale),
            "gross_metric": gross, "net_metric": net}


def review_selected_grouped_room_net(*, parent, ownership, drawings, words,
                                     legend_lines, source_sha256, page_index, family, page=None):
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
    # The builder's complete per-hole strip coverage is a stronger review
    # input than exterior-wall proximity. It is NOT a W4 structural receipt.
    local_paths = getattr(parent, "bounding_wall_path_indices_per_hole", ())
    if len(local_paths) != len(holes):
        local_paths = tuple(() for _ in holes)
    hints = classify_internal_exclusion_rings_shadow(
        parent_ring_pdf_pts=parent.polygon_pdf_pts,
        interior_hole_rings_pdf_pts=holes,
        bounding_wall_path_indices_per_hole=local_paths,
        source_sha256=source_sha256, page_index=page_index)
    classes = []
    for i, hole in enumerate(holes):
        evidence = native[i] if i < len(native) else {}
        proven_symbol = (evidence.get("classification") in
                         ("nonstructural_fixture", "nonstructural_door_leaf")
                         and bool(evidence.get("source_path_ids"))
                         and evidence.get("structural_deduction_authorized") is False)
        wall_support = tuple(local_paths[i])
        structural = review_native_wall_island(
            hole=hole, wall_path_ids=wall_support, drawings=drawings,
            source_sha256=source_sha256, page_index=page_index, family=family)
        symbol_paths = tuple(evidence.get("source_path_ids", ())) if proven_symbol else ()
        # A fixture proof may explain all heuristic wall paths, but never
        # override an independently proved wall footprint or foreign paths.
        symbol_owns_support = (proven_symbol and structural is None
                               and set(wall_support).issubset(symbol_paths))
        classification = ("structural_wall_cavity" if structural and not proven_symbol
                          else "removable_fixture" if symbol_owns_support
                          else "ambiguous_exclusion")
        classes.append({
            "exclusion_index": i, "area_pt2": Polygon(hole).area,
            "classification": classification,
            "native_evidence": evidence, "polygon_pdf_pts": hole,
            "candidate_wall_path_indices": wall_support,
            "native_structural_review": structural,
        })
    # A native symbol/paint receipt cannot explain multiple disjoint holes.
    from collections import Counter
    def owned_paths(row):
        if row["classification"] == "structural_wall_cavity":
            return set(row["native_structural_review"]["native_wall_path_indices"])
        if row["classification"] == "removable_fixture":
            return set(row["native_evidence"]["source_path_ids"])
        return set()
    counts = Counter(path for row in classes for path in owned_paths(row))
    for row in classes:
        if any(counts[path] != 1 for path in owned_paths(row)):
            row["classification"] = "ambiguous_exclusion"
    structural_holes = tuple(row["polygon_pdf_pts"] for row in classes
                             if row["classification"] == "structural_wall_cavity")
    area = net_physical_room_area_candidate_shadow(
        parent_ring_pdf_pts=parent.polygon_pdf_pts,
        exclusion_classifications=classes, source_sha256=source_sha256, page_index=page_index)
    grouping = grouped_open_plan_section_floor_evidence_shadow(
        section_labels=labels, parent_ring_pdf_pts=parent.polygon_pdf_pts,
        source_sha256=source_sha256, page_index=page_index)
    equipment = review_rcp_equipment_tags(holes, words, legend_lines) if family == "ceiling" else ()
    metric = (review_independent_grouped_metric(
        page=page, parent_ring=parent.polygon_pdf_pts, area=area,
        drawings=drawings, words=words, source_sha256=source_sha256,
        page_index=page_index, family=family,
        structural_holes=structural_holes) if page is not None else None)
    # The source-owned room audit, rather than the label bbox heuristic,
    # establishes which parent these labels refer to. Still review only.
    return {**blocked, "status": area["status"],
            "reason": area["reason"], "source_ring_id": parent.record_id,
            "physical_room_id": ownership["physical_room_id"],
            "native_exclusion_classifications": tuple(classes),
            "reviewed_structural_hole_rings_pdf_pts": structural_holes,
            "cursor_exclusion_hints": hints, "net_review": area,
            "section_group_review": grouping,
            "native_drawn_void_area_pt2": outer.area - net.area,
            "rcp_equipment_tag_reviews": equipment,
            "independent_metric_review": metric,
            "metric_authority_required": True}
