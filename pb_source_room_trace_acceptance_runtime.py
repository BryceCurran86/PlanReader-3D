"""Production helpers for #4549-21..31 room/trace acceptance.

Watertight polygons, doorway room splits, open-plan merge, green exclusion,
overlays, live trace steps, uncertainty queue, boundary crop, finished-face
measure policy, cross-scale invariants, and regression packet scaffolding.
Fail-closed; no FIRM/customer/frozen120 authority.
"""
from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class RoomRing:
    room_id: str
    polygon_pdf_pts: tuple[tuple[float, float], ...]
    split_by: str = "none"  # none | doorway | marked_transition | furniture_rejected


def validate_watertight_polygon(
    points: Sequence[tuple[float, float]],
) -> dict[str, object]:
    """#21 — self-intersection / zero-length / overlap diagnostics."""
    pts = [(float(x), float(y)) for x, y in points]
    if len(pts) < 4:
        return {
            "status": "ABSTAINED",
            "reason": "polygon_too_few_vertices",
            "watertight": False,
            "measurement_authorized": False,
        }
    zero_len = 0
    for i in range(len(pts) - 1):
        if math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) <= 1e-6:
            zero_len += 1
    # Simple segment-segment intersection count (skip adjacent).
    crossings = 0
    for i in range(len(pts) - 1):
        for j in range(i + 1, len(pts) - 1):
            if abs(i - j) <= 1 or (i == 0 and j == len(pts) - 2):
                continue
            if _segments_cross(pts[i], pts[i + 1], pts[j], pts[j + 1]):
                crossings += 1
    closed = pts[0] == pts[-1]
    ok = closed and zero_len == 0 and crossings == 0
    return {
        "status": "CANDIDATE" if ok else "ABSTAINED",
        "reason": "watertight" if ok else "polygon_diagnostics_failed",
        "watertight": ok,
        "zero_length_edges": zero_len,
        "self_intersections": crossings,
        "closed": closed,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def _orient(a, b, c) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_seg(a, b, c) -> bool:
    return (
        min(a[0], b[0]) - 1e-9 <= c[0] <= max(a[0], b[0]) + 1e-9
        and min(a[1], b[1]) - 1e-9 <= c[1] <= max(a[1], b[1]) + 1e-9
    )


def _segments_cross(a, b, c, d) -> bool:
    o1, o2 = _orient(a, b, c), _orient(a, b, d)
    o3, o4 = _orient(c, d, a), _orient(c, d, b)
    if o1 == 0 and _on_seg(a, b, c):
        return True
    if o2 == 0 and _on_seg(a, b, d):
        return True
    if o3 == 0 and _on_seg(c, d, a):
        return True
    if o4 == 0 and _on_seg(c, d, b):
        return True
    return (o1 > 0) != (o2 > 0) and (o3 > 0) != (o4 > 0)


def split_rooms_by_door_thresholds(
    rooms: Sequence[RoomRing],
    *,
    doorway_splits: Sequence[str] = (),
    furniture_lines: Sequence[str] = (),
) -> dict[str, object]:
    """#22 — only doorway/marked transitions split; furniture rejected."""
    rejected = tuple(furniture_lines)
    accepted = []
    for room in rooms:
        if room.room_id in rejected:
            continue
        split = room.split_by
        if split == "furniture_rejected":
            continue
        if split in {"doorway", "marked_transition"} or room.room_id in doorway_splits:
            accepted.append(
                {
                    "room_id": room.room_id,
                    "split_by": split if split != "none" else "doorway",
                    "vertex_count": len(room.polygon_pdf_pts),
                }
            )
        elif split == "none":
            accepted.append(
                {
                    "room_id": room.room_id,
                    "split_by": "none",
                    "vertex_count": len(room.polygon_pdf_pts),
                }
            )
    return {
        "status": "CANDIDATE",
        "reason": "doorway_threshold_room_splits",
        "rooms": accepted,
        "furniture_splits_rejected": len(rejected),
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def combine_open_plan_sections(
    room_labels: Sequence[str], *, has_physical_or_marked_boundary: bool,
    parent_polygon=(), native_words=(), physical_room_id=None,
) -> dict[str, object]:
    """Owner rule: semantic labels never create additional physical rooms."""
    labels = tuple(dict.fromkeys(str(x).strip().upper() for x in room_labels if str(x).strip()))
    combined = len(labels) > 1 and not has_physical_or_marked_boundary
    result = {
        "status": "CANDIDATE" if labels else "ABSTAINED",
        "reason": "open_plan_sections_combined" if combined else "rooms_kept_separate_or_empty",
        "combined_label": "_".join(labels) if combined else None,
        "section_labels": labels if combined else (),
        "physical_room_count": 1 if combined else len(labels),
        "quantity_owner_count": 1 if combined else len(labels),
        "quantity_scope": "shared_physical_room" if combined else "individual_room",
        "independent_section_quantities_required": False if combined else bool(labels),
        "invented_partition": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }
    if combined and parent_polygon and native_words and physical_room_id:
        from pb_source_cross_view_floor_correspondence_shadow import classify_open_plan_room_sections
        result["source_section_ownership"] = classify_open_plan_room_sections(
            parent_polygon, native_words, tuple(tuple(x.split()) for x in labels),
            physical_room_id)
    return result


def combine_open_plan_living_kitchen(
    room_labels: Sequence[str], *, has_physical_or_marked_boundary: bool,
) -> dict[str, object]:
    """Compatibility wrapper for callers of the former named-room rule."""
    result = combine_open_plan_sections(room_labels,
        has_physical_or_marked_boundary=has_physical_or_marked_boundary)
    if result["combined_label"] and set(result["section_labels"]) == {"LIVING", "KITCHEN"}:
        result["combined_label"] = "LIVING_KITCHEN"
        result["reason"] = "open_plan_living_kitchen_combined"
    return result


def filter_green_exclusion_graphics(
    *,
    wall_candidates: int,
    green_mask_pixels: int,
    green_as_wall_promotions: int,
) -> dict[str, object]:
    """#24 — ignore green exclusion as walls; retain masks."""
    if green_as_wall_promotions > 0:
        return {
            "status": "ABSTAINED",
            "reason": "green_exclusion_promoted_as_wall",
            "wall_candidates": wall_candidates,
            "green_mask_retained": green_mask_pixels > 0,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    return {
        "status": "CANDIDATE",
        "reason": "green_exclusion_ignored_for_walls_mask_retained",
        "wall_candidates": wall_candidates,
        "green_mask_retained": True,
        "green_mask_pixels": green_mask_pixels,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def build_room_edge_overlay_legend() -> dict[str, object]:
    """#25 — distinct colours for external vs internal walls (non-commercial)."""
    return {
        "status": "CANDIDATE",
        "reason": "room_edge_overlay_legend",
        "external_wall_rgba": [0.10, 0.35, 0.85, 1.0],
        "internal_wall_rgba": [0.85, 0.45, 0.10, 1.0],
        "doorway_closure_rgba": [0.20, 0.75, 0.35, 0.7],
        "commercial_publishable": False,
        "measurement_authorized": False,
    }


def emit_live_trace_steps(
    steps: Sequence[dict[str, object]],
) -> dict[str, object]:
    """#26 — ordered trace steps with evidence + confidence."""
    ordered = []
    for i, step in enumerate(steps):
        conf = step.get("confidence")
        if conf is None or not isinstance(conf, (int, float)) or not (0 <= float(conf) <= 1):
            return {
                "status": "ABSTAINED",
                "reason": "trace_step_missing_confidence",
                "steps": [],
                "measurement_authorized": False,
                "commercial_publishable": False,
            }
        ordered.append(
            {
                "order": i,
                "evidence": step.get("evidence"),
                "confidence": float(conf),
                "action": step.get("action"),
            }
        )
    return {
        "status": "CANDIDATE" if ordered else "ABSTAINED",
        "reason": "live_trace_steps_emitted" if ordered else "no_trace_steps",
        "steps": ordered,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def build_uncertainty_queue(
    *,
    open_corners: Sequence[tuple[float, float]] = (),
    unmatched_endpoints: Sequence[tuple[float, float]] = (),
) -> dict[str, object]:
    """#27 — abstain instead of fabricating edges for open geometry."""
    items = []
    for c in open_corners:
        items.append({"kind": "open_corner", "pdf_pts": list(c), "fabricate_edge": False})
    for e in unmatched_endpoints:
        items.append(
            {"kind": "unmatched_endpoint", "pdf_pts": list(e), "fabricate_edge": False}
        )
    return {
        "status": "CANDIDATE" if items else "ABSTAINED",
        "reason": "uncertainty_queue_abstain_fabrication",
        "items": items,
        "fabricated_edge_count": 0,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def refuse_title_block_as_walls(
    *,
    candidate_bbox: tuple[float, float, float, float],
    page_bounds: tuple[float, float, float, float],
    title_band_fraction: float = 0.18,
) -> dict[str, object]:
    """#28 — boundary crop: title/legend/setback bands are not walls."""
    x0, y0, x1, y1 = candidate_bbox
    px0, py0, px1, py1 = page_bounds
    ph = py1 - py0
    in_title = y0 >= py1 - ph * title_band_fraction
    near_frame = (
        x0 <= px0 + 8 or y0 <= py0 + 8 or x1 >= px1 - 8 or y1 >= py1 - 8
    )
    if in_title or near_frame:
        return {
            "status": "ABSTAINED",
            "reason": "title_block_or_page_frame_refused_as_wall",
            "accepted_as_wall": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    return {
        "status": "CANDIDATE",
        "reason": "candidate_outside_title_and_frame_bands",
        "accepted_as_wall": True,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def inside_finished_face_measurement_policy(
    *,
    measured_to: str,
) -> dict[str, object]:
    """#29 — measure inside finished face; reject centerline/under-wall."""
    allowed = {"inside_finished_face"}
    if measured_to not in allowed:
        return {
            "status": "ABSTAINED",
            "reason": f"measurement_basis_refused:{measured_to}",
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    return {
        "status": "CANDIDATE",
        "reason": "inside_finished_face_basis",
        "measured_to": measured_to,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def cross_scale_invariant_check(
    *,
    area_a: float,
    area_b: float,
    scale_ratio: float,
    rel_tol: float = 0.02,
) -> dict[str, object]:
    """#30 — rescaled/shifted plans preserve area within tolerance."""
    if scale_ratio <= 0 or not all(math.isfinite(v) for v in (area_a, area_b, scale_ratio)):
        return {
            "status": "ABSTAINED",
            "reason": "invalid_scale_or_area",
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    expected = area_a * (scale_ratio ** 2)
    if expected <= 0:
        return {
            "status": "ABSTAINED",
            "reason": "nonpositive_expected_area",
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    err = abs(area_b - expected) / expected
    ok = err <= rel_tol
    return {
        "status": "CANDIDATE" if ok else "ABSTAINED",
        "reason": "cross_scale_area_invariant" if ok else "cross_scale_area_drift",
        "relative_error": round(err, 6),
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def build_source_trace_regression_packet(
    *,
    project_key: str,
    source_sha256: str,
    before_polygon: Sequence[tuple[float, float]],
    after_polygon: Sequence[tuple[float, float]],
) -> dict[str, object]:
    """Project-neutral, SHA-bound before/after trace diagnostics (no gold use)."""
    if not isinstance(project_key, str) or not project_key.strip():
        return {
            "status": "ABSTAINED",
            "reason": "project_key_required",
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    if not isinstance(source_sha256, str) or re.fullmatch(r"[0-9a-fA-F]{64}", source_sha256) is None:
        return {
            "status": "ABSTAINED",
            "reason": "source_sha_required",
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
    return {
        "status": "CANDIDATE",
        "reason": "source_trace_regression_packet",
        "project_key": project_key,
        "source_sha256": source_sha256,
        "before_vertex_count": len(before_polygon),
        "after_vertex_count": len(after_polygon),
        "uses_benchmark_gold_as_input": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "official_frozen120_score_change": 0,
    }


def measure_open_plan_section_finishes(ownership, *, floor_parent=None,
                                      floor_sections=(), ceiling_parent=None,
                                      ceiling_sections=(), ceiling_ownership=None):
    """Map independently witnessed floor and RCP sections on their own metric planes."""
    from pb_gpt1_figured_metric_plane_shadow import (
        resolve_source_figured_metric_plane_shadow,
        measure_source_internal_sections_on_metric_plane_shadow,
    )
    from pb_migration_contracts import EvidenceResolutionStatus
    result = {"floor": (), "ceiling": (), "shared_room_areas": (),
              "measurement_authorized": False, "commercial_publishable": False}
    if not ownership:
        return result
    from shapely.geometry import Polygon, box
    for family, parent, sections, local_owner in (
        ("floor", floor_parent, floor_sections, ownership),
        ("ceiling", ceiling_parent, ceiling_sections, ceiling_ownership),
    ):
        if parent is None or not local_owner:
            continue
        if parent.physical_room_id != ownership["physical_room_id"] or parent.physical_room_id != local_owner["physical_room_id"]:
            continue
        allowed = {x["section_id"]: x for x in local_owner["sections"]}
        if set(allowed) != {x["section_id"] for x in ownership["sections"]}:
            continue
        if not sections:
            # Measure the complete physical parent once. Semantic labels are
            # aliases, not artificial polygons or repeated takeoff quantities.
            plane = resolve_source_figured_metric_plane_shadow(parent)
            if plane.status is EvidenceResolutionStatus.CANDIDATE:
                try:
                    poly = Polygon(parent.source_vertices_pdf_pts)
                    area = float(parent.candidate_area_m2)
                    if (math.isfinite(area) and area > 0 and poly.is_valid
                            and len(allowed) > 1 and all(poly.contains(box(*row["label_bounds_pdf_pts"]))
                                                        for row in allowed.values())):
                        result["shared_room_areas"] += ({
                            "family": family, "physical_room_id": parent.physical_room_id,
                            "section_ids": tuple(sorted(allowed)),
                            "section_labels": tuple(sorted(row.get("label",key) for key,row in allowed.items())),
                            "candidate_room_area_m2": area,
                            "quantity_scope": "shared_physical_room",
                            "material_continuity_required": True,
                            "commercial_publishable": False},)
                except (ValueError, TypeError, KeyError):
                    pass
            continue
        try:
            labels = {key: box(*value["label_bounds_pdf_pts"]) for key, value in allowed.items()}
            valid = True
            for section in sections:
                polygon = Polygon(section.source_pdf_ring)
                key = section.source_section_id
                if (key not in labels or not polygon.is_valid or polygon.area <= 0
                        or not polygon.contains(labels[key])
                        or any(polygon.intersects(glyph) for other, glyph in labels.items() if other != key)):
                    valid = False
                    break
            if not valid:
                continue
        except (KeyError, TypeError, ValueError):
            continue
        plane = resolve_source_figured_metric_plane_shadow(parent)
        measured = measure_source_internal_sections_on_metric_plane_shadow(
            parent, plane, sections)
        if measured.status is EvidenceResolutionStatus.CANDIDATE:
            result[family] = measured.measured_section_areas_m2
            result[family+"_unallocated_m2"] = measured.remaining_unallocated_room_area_m2
    return result


def authenticate_marked_section_boundaries(drawings, ownership, parent_ring, *, family, interior_holes=()):
    """Resolve explicit, closed native finish-zone ink within its physical parent.

    Only named finish-boundary layers qualify. Never extend a partial divider
    or infer a section boundary from a label or the desired quantity.
    """
    from shapely.geometry import Polygon, box
    from pb_gpt1_figured_metric_plane_shadow import OriginalInternalSourceSection
    from pb_migration_contracts import stable_contract_id
    import math
    parent = Polygon(parent_ring, holes=interior_holes)
    if not parent.is_valid or parent.area <= 0 or family not in ("floor", "ceiling"):
        return ()
    labels = {}
    for row in ownership["sections"]:
        key = row["section_id"]
        bounds = row["label_bounds_pdf_pts"]
        if (type(key) is not str or not key or key.strip() != key
                or key in labels or len(bounds) != 4
                or not all(type(v) in (int, float) and math.isfinite(v) for v in bounds)
                or bounds[0] >= bounds[2] or bounds[1] >= bounds[3]):
            return ()
        glyph = box(*bounds)
        if not parent.contains(glyph) or parent.boundary.intersects(glyph):
            return ()
        labels[key] = glyph
    candidates = {key: [] for key in labels}
    for index, drawing in enumerate(drawings):
        layer = "".join(c for c in str(drawing.get("layer") or "").lower() if c.isalnum())
        if not (family in layer and "finish" in layer and
                ("boundary" in layer or "zone" in layer)):
            continue
        from pb_layered_wall_doorway_room_ring_shadow import _explicit_equipment_layer
        if _explicit_equipment_layer(drawing) or any(x in layer for x in (
                "equipment", "fixture", "furniture", "furnishing", "annotation", "dimension", "grid")):
            continue
        if ("s" not in str(drawing.get("type", "")) or
                not isinstance(drawing.get("stroke_opacity"), (int, float)) or
                not 0 < drawing["stroke_opacity"] <= 1 or
                not isinstance(drawing.get("width"), (int, float)) or
                not math.isfinite(drawing["width"]) or drawing["width"] <= 0 or
                "".join(str(drawing.get("dashes") or "").split()) not in ("", "[]0")):
            continue
        points = []
        items = drawing.get("items") or ()
        if len(items) == 1 and items[0][0] == "re":
            r = items[0][1]
            points = [(r.x0,r.y0),(r.x1,r.y0),(r.x1,r.y1),(r.x0,r.y1),(r.x0,r.y0)]
        else:
            for item in items:
                if item[0] != "l":
                    points = []
                    break
                a,b = (tuple(float(x) for x in pt) for pt in item[1:3])
                if points and points[-1] != a:
                    points = []
                    break
                if not points:
                    points.append(a)
                points.append(b)
        # PDF closepath is an explicit native closing edge, not a guessed gap.
        if len(points) >= 3 and points[0] != points[-1] and drawing.get("closePath") is True:
            points.append(points[0])
        if len(points) < 4 or points[0] != points[-1] or not all(
                math.isfinite(v) for pt in points for v in pt):
            continue
        poly = Polygon(points)
        if not poly.is_valid or poly.area <= 0 or not parent.covers(poly):
            continue
        owners = [key for key, glyph in labels.items() if poly.contains(glyph)]
        if len(owners) != 1 or any(poly.intersects(glyph) for key,glyph in labels.items() if key != owners[0]):
            continue
        key = owners[0]
        candidates[key].append((poly, index, tuple(points[:-1])))
    selected = []
    for key, matches in candidates.items():
        if len(matches) != 1:
            continue
        poly, index, points = matches[0]
        if any(poly.intersection(other).area > 0 for other, _ in selected):
            return ()
        receipt = stable_contract_id("native_section_boundary", {
            "parent": ownership["physical_room_id"], "family": family,
            "path_index": index, "points": points})
        selected.append((poly, OriginalInternalSourceSection(
            key, (receipt,), points, (receipt,))))
    return tuple(section for _, section in selected)


def recover_unlayered_section_boundaries(drawings, ownership, parent_ring, *,
                                         family, native_words, finish_code, interior_holes=()):
    """Native unlayered section candidates; preserve actual linework only.

    Exact closed cycles must own a unique label and one complete source finish
    occurrence. No gap extensions, midpoint dividers or guessed metric areas.
    This is candidate evidence, not authenticated material or wall authority.
    """
    from collections import defaultdict
    from shapely.geometry import Polygon, LineString, box
    from shapely.ops import polygonize, unary_union
    from pb_gpt1_figured_metric_plane_shadow import OriginalInternalSourceSection
    from pb_migration_contracts import stable_contract_id
    if family not in ("floor", "ceiling") or not finish_code:
        return ()
    parent = Polygon(parent_ring, holes=interior_holes)
    if not parent.is_valid or parent.area <= 0:
        return ()
    labels = {row["section_id"]: box(*row["label_bounds_pdf_pts"])
              for row in ownership["sections"]}
    if len(labels) != len(ownership["sections"]) or any(
            not glyph.is_valid or glyph.area <= 0 or not parent.contains(glyph)
            for glyph in labels.values()):
        return ()
    marks = [(tuple(w[:4]), tuple(w[5:8])) for w in native_words
             if len(w) >= 8 and str(w[4]).strip().upper() == str(finish_code).upper()]
    if not marks:
        return ()
    groups = defaultdict(list)
    for index, d in enumerate(drawings):
        if d.get("layer") or "s" not in str(d.get("type", "")):
            continue
        try:
            opacity = float(d.get("stroke_opacity") or 0)
            width = float(d.get("width") or 0)
            color = tuple(float(x) for x in d.get("color") or ())
        except (TypeError, ValueError):
            continue
        if not (0 < opacity <= 1 and math.isfinite(width) and width > 0
                and color and all(math.isfinite(c) and 0 <= c <= 1 for c in color)
                and "".join(str(d.get("dashes") or "").split()) in ("", "[]0")):
            continue
        items = tuple(d.get("items") or ())
        # Preserve a PDF's explicit closepath only for a single continuous
        # line subpath. Never connect disjoint subpaths or an open stroke.
        if (d.get("closePath") is True and len(items) >= 2
                and all(item[0] == "l" for item in items)
                and all(tuple(a[2]) == tuple(b[1]) for a,b in zip(items,items[1:]))
                and tuple(items[-1][2]) != tuple(items[0][1])):
            items += (("l", items[-1][2], items[0][1]),)
        for j, item in enumerate(items):
            if item[0] == "l":
                pairs = [(tuple(item[1]),tuple(item[2]))]
            elif item[0] == "re":
                r = item[1]
                pts = [(r.x0,r.y0),(r.x1,r.y0),(r.x1,r.y1),(r.x0,r.y1)]
                pairs = list(zip(pts,pts[1:]+pts[:1]))
            else:
                continue
            for a,b in pairs:
                if not all(math.isfinite(v) for pt in (a,b) for v in pt) or a == b:
                    continue
                line = LineString((a,b))
                if parent.covers(line):
                    groups[(width,color,opacity)].append((line,(index,j)))
    candidates = defaultdict(list)
    for rows in groups.values():
        if len(rows) > 4000:
            continue  # no unbounded source-wide linework inference
        if not rows:
            continue
        for poly in polygonize(unary_union([line for line,_ in rows])):
            if not poly.is_valid or poly.interiors or not parent.covers(poly):
                continue
            owners = [key for key,glyph in labels.items() if poly.contains(glyph)]
            if len(owners) != 1 or any(poly.intersects(glyph) for key,glyph in labels.items() if key != owners[0]):
                continue
            local_marks = [(bounds,address) for bounds,address in marks if poly.contains(box(*bounds))]
            if len(local_marks) != 1:
                continue
            source_ids = tuple(sorted({ref for line,ref in rows
                if line.intersection(poly.boundary).length > 0}))
            if not source_ids:
                continue
            candidates[owners[0]].append((poly,source_ids,local_marks[0][1]))
    chosen = []
    for key, matches in candidates.items():
        if len(matches) != 1:
            continue
        poly, refs, mark = matches[0]
        if any(poly.intersection(other).area > 0 for other,_ in chosen):
            return ()
        receipt = stable_contract_id("unlayered_native_section_boundary", {
            "parent": ownership["physical_room_id"], "family": family,
            "paths": refs, "polygon": tuple(poly.exterior.coords)})
        mark_id = stable_contract_id("native_section_finish_occurrence", {
            "parent": ownership["physical_room_id"], "family": family, "word": mark})
        chosen.append((poly, OriginalInternalSourceSection(
            key,(receipt,),tuple(poly.exterior.coords)[:-1],(mark_id,))))
    return tuple(section for _,section in chosen)


def recover_material_owned_section_candidates(drawings, ownership, parent_ring, *,
                                               family, native_words, finish_code,
                                               interior_holes=()):
    """Review closed native finish regions by their material glyph, not room text.

    The canonical parent remains the physical owner. A candidate cannot confer
    wall, metric or commercial authority. All marks retain their native word
    addresses and repeated marks remain distinct.
    """
    from shapely.geometry import Polygon, box
    from pb_migration_contracts import stable_contract_id
    parent = Polygon(parent_ring, holes=interior_holes)
    if not parent.is_valid or parent.area <= 0 or not finish_code:
        return ()
    code = str(finish_code).strip().upper()
    rows = []
    seen = set()
    for w in native_words:
        if len(w) < 8 or str(w[4]).strip().upper() != code:
            continue
        glyph = box(*w[:4])
        if glyph.area <= 0 or not parent.contains(glyph):
            continue
        address = tuple(w[5:8])
        if address in seen:
            return ()
        seen.add(address)
        rows.append({"section_id": stable_contract_id("native_material_section", {
            "parent": ownership["physical_room_id"], "family": family,
            "word": address, "bounds": tuple(w[:4]), "code": code}),
            "label": code, "label_bounds_pdf_pts": tuple(w[:4])})
    if not rows:
        return ()
    material_ownership = {"physical_room_id": ownership["physical_room_id"],
                          "sections": tuple(rows)}
    return recover_unlayered_section_boundaries(
        drawings, material_ownership, parent_ring, family=family,
        native_words=native_words, finish_code=code, interior_holes=interior_holes)


def recover_bounded_section_parent(drawings, native_words, *, label, labels,
                                   source_sha256, page_index, builder=None, source_opening_words=()):
    """Retry a label-owned enclosure in bounded original native drawing scopes.

    Preserve native path indices; no viewport edge is added to source ink.
    Reject rings that touch the viewport, lack edge owners or compete.
    """
    from collections import defaultdict
    from shapely.geometry import Polygon, box
    from pb_layered_wall_doorway_room_ring_shadow import build_layered_wall_doorway_room_rings
    from pb_source_open_plan_room_ring_shadow import audit_open_plan_room_rings
    builder = builder or build_layered_wall_doorway_room_rings
    groups = defaultdict(list)
    for w in native_words:
        if len(w) >= 8:
            groups[w[5],w[6]].append(w)
    target = []
    for words in groups.values():
        words.sort(key=lambda w:w[7])
        if " ".join(str(w[4]).strip().upper() for w in words) == label:
            target.append(box(min(w[0] for w in words),min(w[1] for w in words),
                              max(w[2] for w in words),max(w[3] for w in words)))
    if len(target) != 1:
        return None
    glyph = target[0]
    # Expand from original label bounds, not job-specific page coordinates.
    # Keep only whole native paths, preserving their original ordinal indices.
    bounds = []
    for d in drawings:
        try:
            rect = tuple(float(x) for x in d["rect"])
            bounds.append(rect if len(rect)==4 and all(math.isfinite(x) for x in rect) else None)
        except (KeyError,TypeError,ValueError):
            bounds.append(None)
    matches = {}
    for radius in (120., 240., 480.):
        viewport = glyph.buffer(radius,cap_style=3).envelope
        x0,y0,x1,y1 = viewport.bounds
        inside = [i for i,r in enumerate(bounds) if r is not None and
                  x0 <= r[0] <= r[2] <= x1 and y0 <= r[1] <= r[3] <= y1]
        if not inside or len(inside)>20000:
            continue
        selected = set(inside)
        scope = tuple(d if i in selected else {} for i,d in enumerate(drawings))
        result = builder(scope,source_sha256=source_sha256,page_index=page_index,
            dark_painted_wall_source=True,door_jamb_returns=True,
            jamb_caps_must_be_wall_ends=True,wall_mounted_symbol_exclusion=True,
            sliding_leaf_frame_closure=True,aperture_complete_closures=True,
            wall_end_stroke_closures=True,
            source_opening_words=tuple(note for note in source_opening_words
                if viewport.covers(box(*note.bbox_pdf_pts))))
        audit = audit_open_plan_room_rings(scope,source_sha256=source_sha256,
            page_index=page_index,open_section_labels=labels,
            native_words=native_words,ring_result=result)
        connected = [owner for owner in audit.connected_physical_rooms
                     if label in owner["section_labels"]]
        for owner in connected or audit.source_section_ownership:
            if not any(row["label"]==label for row in owner["sections"]):
                continue
            parent_id = owner.get("source_ring_id", owner.get("physical_room_id"))
            parents = [r for r in result.rings if r.record_id == parent_id]
            if len(parents) != 1:
                continue
            ring = parents[0]
            poly = Polygon(ring.polygon_pdf_pts, holes=getattr(ring, 'interior_hole_rings_pdf_pts', ()))
            if not viewport.contains(poly) or poly.distance(viewport.boundary)<=0.75:
                continue
            # Any closure must have both native opening ink and native host ink.
            closures = {c.closure_id:c for c in result.closures}
            if any(cid not in closures or not closures[cid].native_path_indices
                   or not closures[cid].wall_path_indices
                   for cid in ring.bounding_closure_ids):
                continue
            matches[ring.record_id]=(result,owner,poly)
    if not matches:
        return None
    entries=list(matches.values())
    if any(not entries[0][2].equals(row[2]) for row in entries[1:]):
        return None
    return entries[0][:2]


def _label_line_boxes(words, label):
    """All exact native text-line boxes, without guessing the owner of a repeat."""
    from collections import defaultdict
    groups = defaultdict(list)
    for row in words:
        if isinstance(row, (tuple, list)) and len(row) >= 8:
            groups[row[5], row[6]].append(row)
    boxes = []
    for group in groups.values():
        group.sort(key=lambda row: row[7])
        if " ".join(str(row[4]).strip().upper() for row in group) == label:
            boxes.append((min(float(r[0]) for r in group), min(float(r[1]) for r in group),
                          max(float(r[2]) for r in group), max(float(r[3]) for r in group)))
    return tuple(boxes)


def _label_line_box(words, label):
    """The unique exact native text line; None when absent or repeated."""
    boxes = _label_line_boxes(words, label)
    return boxes[0] if len(boxes) == 1 else None


def _inside(outer, inner):
    return (outer[0] <= inner[0] and outer[1] <= inner[1]
            and inner[2] <= outer[2] and inner[3] <= outer[3])


def selected_view_opening_words(page, words, label, *, source_sha256, page_index, viewport_boxes=None):
    """Printed opening notes of the floor-plan viewport holding this section's own label, bound to this page.

    The page's notes are read first: with none, no viewport is resolved. The label must lie in exactly one
    authoritative floor-plan viewport and only notes wholly inside that viewport are returned, so a note in an
    elevation, detail or second plan on the same sheet never opens a cut here. Anything unresolved returns ().
    """
    from pb_layered_wall_doorway_room_ring_shadow import source_opening_words_from_page
    notes = source_opening_words_from_page(page, source_sha256=source_sha256, page_index=page_index)
    if not notes:
        return ()
    label_box = _label_line_box(words, label)
    if label_box is None:
        return ()
    if viewport_boxes is None:
        try:
            from pb_hosted_opening_instance_adapter import authoritative_floor_plan_viewports
            viewport_boxes = [tuple(float(v) for v in viewport.bounding_box)
                              for viewport in authoritative_floor_plan_viewports(page, page_number=page_index + 1)]
        except Exception:
            return ()
    owners = [box for box in viewport_boxes if _inside(box, label_box)]
    if len(owners) != 1:
        return ()
    return tuple(note for note in notes if _inside(owners[0], note.bbox_pdf_pts))


def _directed_wall_end_thresholds(ring, parent):
    """Extend a source-owned wall cap to the first opposing finished wall face.

    Unlike a collinear gap, a passage at the end of a partition has a
    perpendicular host on the far side. Require a short cap, two long
    parallel wall faces and native ownership at both endpoints. The
    threshold is virtual and does not contribute physical wall area.
    """
    from shapely.geometry import LineString, Point
    coords = tuple(ring.polygon_pdf_pts)
    owners = getattr(ring, "edge_owner_ids", ())
    if len(coords) != len(owners):
        return
    n=len(coords)
    def native(i):
        return tuple(o for o in owners[i%n] if o.startswith(("layered_wall_strip:", "layered_wall_fill:")))
    for i,(a,b) in enumerate(zip(coords,coords[1:]+coords[:1])):
        dx,dy=b[0]-a[0],b[1]-a[1]
        width=(dx*dx+dy*dy)**.5
        if not .5 <= width <= 18 or min(abs(dx),abs(dy))>.18 or not native(i):
            continue
        before,after=coords[(i-1)%n],coords[(i+2)%n]
        v=(a[0]-before[0],a[1]-before[1]); w=(after[0]-b[0],after[1]-b[1])
        if not native(i-1) or not native(i+1):
            continue
        if min((v[0]**2+v[1]**2)**.5,(w[0]**2+w[1]**2)**.5)<max(8,2*width):
            continue
        if abs(v[0]*dx+v[1]*dy)> .18*width or abs(w[0]*dx+w[1]*dy)>.18*width or v[0]*w[0]+v[1]*w[1]>=0:
            continue
        mid=((a[0]+b[0])/2,(a[1]+b[1])/2)
        ux,uy=v[0]/((v[0]**2+v[1]**2)**.5),v[1]/((v[0]**2+v[1]**2)**.5)
        if not parent.contains(Point(mid[0]+ux*.25,mid[1]+uy*.25)):
            continue
        ray=LineString([mid,(mid[0]+ux*140,mid[1]+uy*140)])
        hits=[]
        for j,(c,d) in enumerate(zip(coords,coords[1:]+coords[:1])):
            if j in (i,(i-1)%n,(i+1)%n) or not native(j):
                continue
            # Opposing face must be parallel to the cap, not a corner or furniture stub.
            ex,ey=d[0]-c[0],d[1]-c[1]
            if abs(ex*ux+ey*uy)>.18 or (ex*ex+ey*ey)**.5<max(8,2*width):
                continue
            hit=ray.intersection(LineString([c,d]))
            if hit.geom_type!="Point" or hit.is_empty:
                continue
            distance=Point(mid).distance(hit)
            if max(4,2*width)<=distance<=140 and min(hit.distance(Point(c)),hit.distance(Point(d)))>.18:
                hits.append((distance,j,hit))
        if not hits:
            continue
        distance,j,hit=min(hits,key=lambda x:x[0])
        chord=LineString([mid,(hit.x,hit.y)])
        if not parent.buffer(.001).covers(chord):
            continue
        # Interior of the opening must be free on both sides of the chord.
        if not parent.covers(chord.interpolate(.5,normalized=True).buffer(min(width/4,.5))):
            continue
        yield chord, {"kind":"native_wall_end_to_opposing_face", "endpoints_pdf_pts":tuple(chord.coords),
            "cap_owner_ids":native(i),"opposing_face_owner_ids":native(j),"topology_only":True}


def recover_directed_opening_boundary(ring_result, words, *, required_labels, excluded_labels):
    """Find a unique native wall interruption separating explicitly directed groups.

    This is a virtual measurement threshold, not a new physical wall. The
    entire gap must lie inside the source room, both native wall ends must
    touch its boundary, and the cut must yield exactly two valid components.
    No arbitrary line between label centres is allowed.
    """
    from shapely.geometry import Polygon, box, LineString
    required = tuple(dict.fromkeys(required_labels))
    excluded = tuple(dict.fromkeys(excluded_labels))
    if not required or not excluded or set(required)&set(excluded):
        return None
    glyphs = {label: _label_line_box(words, label) for label in (*required,*excluded)}
    if any(glyphs[label] is None for label in required):
        return None
    glyphs = {label:box(*bounds) for label,bounds in glyphs.items() if bounds is not None}
    if not any(label in glyphs for label in excluded):
        return None
    if getattr(ring_result,"unresolved_gap_witness_count",len(ring_result.unresolved_gap_witnesses)) > len(ring_result.unresolved_gap_witnesses):
        return None  # a sampled inventory cannot establish uniqueness
    candidates = []
    for ring in ring_result.rings:
        parent = Polygon(ring.polygon_pdf_pts, holes=getattr(ring,'interior_hole_rings_pdf_pts',()))
        if not parent.is_valid or not all(parent.contains(glyphs[label]) for label in required):
            continue
        outside = [glyphs[label] for label in excluded if label in glyphs and parent.contains(glyphs[label])]
        if not outside:
            continue
        from shapely.ops import split
        for chord, witness in _directed_wall_end_thresholds(ring, parent):
            pieces=split(parent,chord)
            if len(pieces.geoms)!=2:
                continue
            for selected,other in (tuple(pieces.geoms),tuple(reversed(pieces.geoms))):
                if selected.is_valid and other.is_valid and all(selected.contains(glyphs[label]) for label in required) and all(other.contains(glyph) for glyph in outside):
                    candidates.append((selected,ring,witness))
        for gap in ring_result.unresolved_gap_witnesses:
            if not gap.get('source_path_side_partition_proven'):
                continue
            left = tuple(gap.get('left_wall_native_path_indices',()))
            right = tuple(gap.get('right_wall_native_path_indices',()))
            if not left or not right or set(left)&set(right):
                continue
            a,b = gap['band_pdf_pts']; lo,hi = gap['gap_interval_pdf_pts']
            if not (0 < b-a and 0 < hi-lo <= 140):
                continue
            horizontal=gap['horizontal']
            cut=box(lo,a,hi,b) if horizontal else box(a,lo,b,hi)
            ends=(LineString(((lo,a),(lo,b))),LineString(((hi,a),(hi,b)))) if horizontal else (LineString(((a,lo),(b,lo))),LineString(((a,hi),(b,hi))))
            if any(parent.boundary.distance(end) > .18 for end in ends):
                continue
            if not parent.buffer(.02).covers(cut):
                continue
            parts=parent.difference(cut)
            if parts.geom_type!='MultiPolygon' or len(parts.geoms)!=2:
                continue
            for selected,other in (tuple(parts.geoms),tuple(reversed(parts.geoms))):
                if not selected.is_valid or not other.is_valid:
                    continue
                if not all(selected.contains(glyphs[label]) for label in required):
                    continue
                if not all(other.contains(glyph) for glyph in outside):
                    continue
                candidates.append((selected,ring,gap))
    if not candidates or any(not candidates[0][0].equals(c[0]) for c in candidates[1:]):
        return None
    poly,ring,gap=candidates[0]
    return dict(parent_polygon_pdf_pts=tuple(poly.exterior.coords)[:-1],
        interior_holes_pdf_pts=tuple(tuple(h.coords)[:-1] for h in poly.interiors),
        source_ring_id=ring.record_id, measurement_threshold=gap,
        section_labels=required, quantity_owner_count=1, invented_wall=False,
        commercial_publishable=False, measurement_authorized=False)


def resolve_registered_finished_face_polygon(ring, face_matches, translation, *,
        max_face_offset_pts=18.0, virtual_edges=(), interior_holes=()):
    """Reconstruct a closed orthogonal face candidate from registered native lines.

    Coalesce sub-point drawing seams, retain the nearest independently supported
    face within the registration uncertainty, and reject equally plausible
    separated faces. Virtual thresholds are topology only. This produces review
    geometry, not a measurement receipt; exclusions require separate authority.
    """
    from shapely.geometry import Polygon
    from shapely.affinity import translate
    import math
    original=Polygon(ring)
    if not original.is_valid or original.area<=0:
        return None
    dx,dy=translation
    points=list(original.simplify(1.05,preserve_topology=True).exterior.coords)[:-1]
    if len(points)<4:
        return None
    lines=[]
    for a,b in zip(points,points[1:]+points[:1]):
        horizontal=abs(a[1]-b[1])<=1.05
        vertical=abs(a[0]-b[0])<=1.05
        if horizontal==vertical:
            return None
        axis="H" if horizontal else "V"
        coord=(a[1]+b[1])/2 if horizontal else (a[0]+b[0])/2
        predicted=coord+(dy if horizontal else dx)
        matches=[m for m in face_matches if m["axis"]==axis and abs(m["source_coord"]-coord)<=1.05]
        if not matches:
            # An explicitly recorded virtual threshold can be retained, but
            # never substitute an unsupported physical edge.
            if not any(abs(v[0][0]-a[0])+abs(v[0][1]-a[1])+abs(v[1][0]-b[0])+abs(v[1][1]-b[1])<=2 or abs(v[1][0]-a[0])+abs(v[1][1]-a[1])+abs(v[0][0]-b[0])+abs(v[0][1]-b[1])<=2 for v in virtual_edges):
                return None
            chosen=predicted
        else:
            # Every collinear subedge must support the selected face. Merge
            # only sub-point aliases, not distinct wall faces.
            options=sorted({float(c) for m in matches for c,cov in m["alternatives"] if cov>=.9 and abs(c-predicted)<=max_face_offset_pts and all(math.isfinite(v) for v in (c,cov))})
            options=[c for c in options if all(any(abs(c-float(t))<=.5 and cov>=.9 for t,cov in m["alternatives"]) for m in matches)]
            if not options:
                return None
            options.sort(key=lambda c:abs(c-predicted))
            chosen=options[0]
            if any(abs(c-chosen)>.5 and abs(abs(c-predicted)-abs(chosen-predicted))<=.25 for c in options[1:]):
                return None
        if lines and lines[-1][0]==axis:
            if abs(lines[-1][1]-chosen)>.5:return None
            continue
        lines.append((axis,chosen))
    if lines[0][0]==lines[-1][0]:
        if abs(lines[0][1]-lines[-1][1])>.5:return None
        lines.pop()
    vertices=[]
    for a,b in zip(lines[-1:]+lines[:-1],lines):
        if a[0]==b[0]:return None
        vertices.append((a[1],b[1]) if a[0]=="V" else (b[1],a[1]))
    shape=Polygon(vertices)
    projected=translate(original,xoff=dx,yoff=dy)
    if not shape.is_valid or shape.area<=0 or shape.intersection(projected).area/shape.union(projected).area<.95:
        return None
    return {"finished_face_candidate_pdf_pts":tuple(shape.exterior.coords)[:-1],
            "finished_face_candidate_area_pdf_pts2":shape.area,
            "finished_face_selection":"nearest_registered_native_face_review_only",
            "target_finished_geometry_authenticated":False,
            "target_interior_exclusions_authenticated":False}


def classify_registered_exclusions(projected_holes, target_words, legend_lines):
    """Classify target-sheet fixtures only when a native label and legend agree.

    Absence of a matching symbol is not evidence of a clear surface. Unknown
    exclusions remain unresolved; neither projected holes nor proximity alone
    authorizes a structural deduction.
    """
    from shapely.geometry import Polygon, box
    import re
    fixtures={}
    definitions={}
    lines=[str(v).strip().upper() for v in legend_lines]
    for code, description in zip(lines,lines[1:]):
        if re.fullmatch(r"[A-Z][A-Z0-9]{1,5}",code) and re.match(r"^(BUCKET TRAP|HAND BASIN|TUNDISH|DISHWASHER|SINK)(?:\s|$)",description):
            definitions.setdefault(code,set()).add(description)
    fixtures={code:next(iter(values)) for code,values in definitions.items() if len(values)==1}
    rows=[]
    for hole in projected_holes:
        shape=Polygon(hole)
        if not shape.is_valid or shape.is_empty or shape.area<=0:
            rows.append({"classification":"unresolved_invalid_polygon"});continue
        labels=[(str(w[4]).strip().upper(),tuple(w[:4])) for w in target_words if len(w)>=5 and str(w[4]).strip().upper() in fixtures and shape.covers(box(*w[:4]))]
        if len(labels)==1:
            code,bounds=labels[0]
            rows.append({"classification":"nonstructural_fixture","legend_code":code,"legend_description":fixtures[code],"native_label_bbox":bounds,"polygon_pdf_pts":tuple(hole),"structural_deduction_authorized":False})
        else:
            rows.append({"classification":"unresolved","polygon_pdf_pts":tuple(hole),"structural_deduction_authorized":False})
    return {"exclusion_classifications":tuple(rows),"target_interior_exclusions_authenticated":all(r["classification"]=="nonstructural_fixture" for r in rows) and bool(rows),"structural_holes_pdf_pts":()}


def classify_architectural_symbol_holes(holes, drawings, words, legend_lines, *, discover_fixture_masks=False):
    """Identify source-owned fixture fragments and rectangular swing leaves.

    A source classification never proves the target sheet has no other island.
    Preserve native mask and swing path IDs for subsequent independent review.
    """
    from math import hypot, atan2, pi
    from shapely.geometry import Polygon, box
    from collections import defaultdict
    masks=[]; strokes=[]
    for i,d in enumerate(drawings):
        r=d.get("rect"); items=d.get("items",())
        if r is not None and d.get("fill")== (1.,1.,1.) and d.get("fill_opacity")==1 and len(items)==1 and items[0][0]=="re" and r.width>0 and r.height>0:
            masks.append((i,box(*r)))
        if d.get("color")!=(0.,0.,0.) or len(items)!=1 or items[0][0]!="l":continue
        a,b=map(tuple,items[0][1:3]); strokes.append((i,a,b))
    # Adjacent legend-authenticated fixture labels are accepted only for a
    # compact mask with its own local black outline, never for a long wall.
    codes={}
    import re
    lines=[str(x).strip().upper() for x in legend_lines]
    for code,desc in zip(lines,lines[1:]):
        if re.fullmatch(r"[A-Z][A-Z0-9]{1,5}",code) and re.match(r"^(BUCKET TRAP|HAND BASIN|TUNDISH|DISHWASHER|SINK)(?:\s|$)",desc):codes.setdefault(code,set()).add(desc)
    labels=[(str(w[4]).upper(),box(*w[:4])) for w in words if len(w)>=5 and len(codes.get(str(w[4]).upper(),()))==1]
    # Spatial index is a broad-phase only: keep the original endpoint tests
    # and source ordering. Avoid a full stroke scan for every white mask.
    from shapely.strtree import STRtree
    stroke_tree = STRtree([box(min(a[0],b[0]),min(a[1],b[1]),max(a[0],b[0]),max(a[1],b[1])) for _,a,b in strokes])
    label_tree = STRtree([b for _,b in labels])
    def local_labels(m, distance):
        x,y,X,Y=m.bounds
        return [labels[int(i)] for i in sorted(label_tree.query(box(x-distance,y-distance,X+distance,Y+distance)))]
    def classify_mask(mid,m):
        x,y,X,Y=m.bounds; width=X-x;height=Y-y; small=min(width,height);long=max(width,height)
        if long/small<=2:
            # A compact mask can never be a long door leaf. Prove its unique
            # legend label before doing any expensive line geometry work.
            hits=[(code,b) for code,b in local_labels(m,small*.3) if m.distance(b)<=small*.3 and (m.covers(b) or abs(m.centroid.y-b.centroid.y)<=height*.35 or abs(m.centroid.x-b.centroid.x)<=width*.35)]
            if len(hits)!=1:
                return None
            # The original broad query included a full mask-width margin.
            # A covered segment must intersect the expanded mask's bounds.
            # Restrict only this broad phase; retain the exact GEOS covers
            # and length predicates, and the original native path order.
            import shapely
            expanded=m.buffer(.6)
            candidates=[strokes[int(j)] for j in sorted(stroke_tree.query(box(*expanded.bounds)))]
            if len(candidates)<8:
                return None
            geometry=shapely.linestrings([[a,b] for _,a,b in candidates])
            shapely.prepare(expanded)
            accepted=shapely.covers(expanded,geometry) & (shapely.length(geometry)>.5)
            outline=[i for (i,_,_),keep in zip(candidates,accepted) if keep]
            if len(outline)>=8:
                code,b=hits[0];return {"classification":"nonstructural_fixture","legend_code":code,"legend_description":next(iter(codes[code])),"native_label_bbox":tuple(b.bounds),"source_path_ids":(mid,*outline)}
            return None
        if long/small<6:return None
        nearby=[(i,a,b) for i,a,b in (strokes[int(j)] for j in sorted(stroke_tree.query(box(x-long-3,y-long-3,X+long+3,Y+long+3)))) if x-long-3<=a[0]<=X+long+3 and y-long-3<=a[1]<=Y+long+3 and x-long-3<=b[0]<=X+long+3 and y-long-3<=b[1]<=Y+long+3]
        # A door leaf has a narrow filled rectangle and a connected quarter
        # circle starting at its free end. The hinge can sit beyond the mask.
        axis=0 if width>height else 1; normal=1-axis
        center=((x+X)/2,(y+Y)/2); limits=(x,X) if axis==0 else (y,Y)
        matches=[]
        for tip,hinge in (limits,limits[::-1]):
            for sign in (-1,1):
                for extra in (0,small*.4,small*.8):
                    h=list(center);h[axis]=hinge+sign*extra;h=tuple(h);radius=abs(tip-h[axis]);tol=max(.4,small*.25)
                    if radius<long*.9 or radius>long*1.1:continue
                    arc=[]
                    for i,a,b in nearby:
                        ra=hypot(a[0]-h[0],a[1]-h[1]);rb=hypot(b[0]-h[0],b[1]-h[1]);length=hypot(a[0]-b[0],a[1]-b[1])
                        if abs(ra-radius)<=tol and abs(rb-radius)<=tol and radius*.04<length<radius*.35:arc.append((i,a,b))
                    for side in (-1,1):
                        start=list(center);start[axis]=tip; current=tuple(start);used=[]
                        while True:
                            options=[(i,b if hypot(a[0]-current[0],a[1]-current[1])<tol else a) for i,a,b in arc if i not in used and min(hypot(a[0]-current[0],a[1]-current[1]),hypot(b[0]-current[0],b[1]-current[1]))<tol]
                            options=[(i,q) for i,q in options if side*(q[normal]-current[normal])>0 and abs(q[axis]-h[axis])<abs(current[axis]-h[axis])+tol]
                            if len(options)!=1:break
                            i,current=options[0];used.append(i)
                        if len(used)>=5 and abs(current[axis]-h[axis])<=tol*2 and abs(abs(current[normal]-h[normal])-radius)<=tol*2:matches.append(tuple(used))
        if matches and len(set(matches))==1:return {"classification":"nonstructural_door_leaf","source_path_ids":(mid,*matches[0])}
        return None
    if discover_fixture_masks:
        # Discovery uses the SAME compact-mask and legend ownership proof as
        # registered finish exclusions, without requiring an existing room.
        output = []
        for mid, m in masks:
            x,y,X,Y = m.bounds
            small, long = min(X-x,Y-y), max(X-x,Y-y)
            if long/small > 2 or not any(m.distance(b)<=small*.3 for _,b in local_labels(m,small*.3)):
                continue
            receipt = classify_mask(mid,m)
            if receipt and receipt["classification"] == "nonstructural_fixture":
                output.append(receipt)
        # One native label occurrence cannot own both a compact symbol and
        # a larger enclosing white paint mask. The larger mask can contain
        # walls, openings and unrelated strokes. Resolve only a unique
        # innermost candidate; tied or non-nested competitors stay review-only.
        by_label = defaultdict(list)
        mask_by_id = dict(masks)
        for receipt in output:
            by_label[(receipt["legend_code"], receipt["native_label_bbox"])].append(receipt)
        selected = set()
        for group in by_label.values():
            if len(group) == 1:
                selected.add(group[0]["source_path_ids"][0])
                continue
            local = [
                receipt for receipt in group
                if all(
                    other is receipt or (
                        mask_by_id[other["source_path_ids"][0]].contains(
                            mask_by_id[receipt["source_path_ids"][0]])
                        and not mask_by_id[other["source_path_ids"][0]].equals(
                            mask_by_id[receipt["source_path_ids"][0]])
                    ) for other in group
                )
            ]
            if len(local) == 1:
                selected.add(local[0]["source_path_ids"][0])
        return tuple(r for r in output if r["source_path_ids"][0] in selected)
    output=[];cache={}
    for hole in holes:
        shape=Polygon(hole); candidates=[]
        if shape.is_valid and shape.area>0:
            for mid,m in masks:
                if m.buffer(.3).intersection(shape).area/shape.area<.98:continue
                if mid not in cache:cache[mid]=classify_mask(mid,m)
                if cache[mid]:candidates.append(cache[mid])
        output.append({**(candidates[0] if len(candidates)==1 else {"classification":"unresolved"}),"polygon_pdf_pts":tuple(hole),"structural_deduction_authorized":False})
    return tuple(output)


def recover_native_annotation_leader_paths(drawings, words):
    """Own a bent leader only from an open arrowhead to nearby native prose.

    Trace exact connected thin strokes, rejecting branches and ambiguous arrows.
    Do not remove a wall merely because text is nearby.
    """
    from collections import defaultdict
    from math import hypot
    from shapely.geometry import Point, box
    import re
    graph=defaultdict(list)
    for i,d in enumerate(drawings):
        items=d.get("items",())
        if d.get("type")!="s" or d.get("color")!=(0.,0.,0.) or not 0<(d.get("width") or 0)<=.65 or len(items)!=1 or items[0][0]!="l":continue
        a,b=(tuple(round(float(v),2) for v in p) for p in items[0][1:3])
        if a==b:continue
        graph[a].append((i,b));graph[b].append((i,a))
    prose=[box(*w[:4]) for w in words if len(w)>=5 and re.fullmatch(r"[A-Za-z]{2,}[.,]?",str(w[4]))]
    owned=set()
    for tip,edges in graph.items():
        if len(edges)!=3:continue
        for rail,end in edges:
            dx=end[0]-tip[0];dy=end[1]-tip[1]
            length=hypot(dx,dy)
            if length<10 or min(abs(dx),abs(dy))>.03:continue
            axis=0 if abs(dx)>abs(dy) else 1;normal=1-axis;direction=1 if end[axis]>tip[axis] else -1
            wings=[(i,q) for i,q in edges if i!=rail]
            offsets=[(direction*(q[axis]-tip[axis]),q[normal]-tip[normal]) for i,q in wings]
            if not all(2<=a<=10 and 2<=abs(b)<=10 and abs(a-abs(b))<=1 for a,b in offsets):continue
            if offsets[0][1]*offsets[1][1]>=0 or abs(offsets[0][0]-offsets[1][0])>1 or abs(abs(offsets[0][1])-abs(offsets[1][1]))>1:continue
            if any(len(graph[q])!=1 for _,q in wings):continue
            ids={rail};prev=tip;current=end;turns=0;distance=length
            while len(graph[current])==2 and len(ids)<12 and distance<=250:
                i,q=next((i,q) for i,q in graph[current] if q!=prev)
                if i in ids:break
                vx=q[0]-current[0];vy=q[1]-current[1]
                if min(abs(vx),abs(vy))>.03:break
                oldaxis=0 if abs(current[0]-prev[0])>abs(current[1]-prev[1]) else 1
                newaxis=0 if abs(vx)>abs(vy) else 1
                turns+=oldaxis!=newaxis
                if turns>1:break
                ids.add(i);distance+=hypot(vx,vy);prev,current=current,q
            if turns!=1 or len(graph[current])!=1 or distance>250:continue
            point=Point(current)
            nearby=[b for b in prose if b.distance(point)<=18]
            if len(nearby)>=2:owned.update(ids|{i for i,_ in wings})
    return frozenset(owned)


def recover_nested_mechanical_frame_paths(strokes, label):
    """Recover complete paired rectangular frames even when other ink crosses them.

    Require four independently supported sides on both frames, consistent inset,
    and an enclosed native label. Never claim crossing strokes outside the frames.
    """
    from collections import defaultdict
    from shapely.geometry import box
    rails={0:defaultdict(list),1:defaultdict(list)}
    for i,line in strokes:
        a,b=line.coords[0],line.coords[-1]
        for axis in (0,1):
            n=1-axis
            if abs(a[n]-b[n])<.02 and abs(a[axis]-b[axis])>.3:
                rails[axis][round(a[n],2)].append((min(a[axis],b[axis]),max(a[axis],b[axis]),i))
    def covers(axis,station,lo,hi):
        reach=lo;ids=set()
        for a,b,i in sorted(rails[axis].get(station,())):
            if a<lo-.04 or b>hi+.04 or b<=reach:continue
            if a>reach+.04:break
            reach=b;ids.add(i)
        return reach>=hi-.04
    # A complete frame has original endpoints at its corners; use endpoints
    # rather than polygonized cells, which split at unrelated crossing ink.
    x0,y0,x1,y1=label.bounds
    frames=[]
    for y in rails[0]:
        if y>=y0:continue
        for a,b,_ in rails[0][y]:
            if a>=x0 or b<=x1 or b-a>240:continue
            x,X=round(a,2),round(b,2)
            for Y in rails[0]:
                if Y<=y1 or Y-y>160:continue
                if covers(0,y,x,X) and covers(0,Y,x,X) and covers(1,x,y,Y) and covers(1,X,y,Y):
                    frames.append((x,y,X,Y))
    frames=sorted(set(frames));pairs=[]
    for outer in frames:
        for inner in frames:
            gaps=(inner[0]-outer[0],inner[1]-outer[1],outer[2]-inner[2],outer[3]-inner[3])
            if min(gaps)>=.5 and max(gaps)<=8 and max(gaps)-min(gaps)<=.7:pairs.append((outer,inner))
    if len(pairs)!=1:return None
    outer,inner=map(lambda b:box(*b),pairs[0]);boundary=outer.boundary.union(inner.boundary).buffer(.04)
    ids={i for i,line in strokes if boundary.covers(line)}
    if len(ids)<8:return None
    return outer,ids


def audit_target_structural_clearance(candidate, drawings, words, legend_lines, *, dimension_witnesses=()):
    """Inventory independent target wall hypotheses, excluding proven symbol ink.

    A partially owned strip remains unresolved. A lack of detected strips is
    a clearance review, not proof of complete finish or structural coverage.
    """
    import re
    from shapely.geometry import Polygon, box, LineString
    from shapely.ops import polygonize, unary_union
    from pb_layered_wall_doorway_room_ring_shadow import (
        _collect_strips, _collect_dark_painted_source_wall_strips,
        _collect_stroke_pair_strips, _collect_merged_collinear_dark_face_strips)
    ring=candidate.get("finished_face_candidate_pdf_pts")
    if not ring:return {"status":"ABSTAIN","reason":"missing_target_polygon"}
    shape=Polygon(ring)
    if not shape.is_valid or shape.is_empty:return {"status":"ABSTAIN","reason":"invalid_target_polygon"}
    zone=shape.buffer(20); interior=shape.buffer(-2)
    if interior.is_empty:return {"status":"ABSTAIN","reason":"empty_interior"}
    local=[v if v.get("rect") is not None and zone.intersects(box(*v["rect"])) else {} for v in drawings]
    strips,other=_collect_strips(local)
    strips+=_collect_dark_painted_source_wall_strips(local)+_collect_stroke_pair_strips(local)+_collect_merged_collinear_dark_face_strips(local)
    # Only dimension paths from the same native drawing are eligible. A
    # dimension extension is never sufficient to erase a dark filled wall.
    dim_ids={i for w in dimension_witnesses for i in w.source_path_ids if 0<=i<len(drawings) and drawings[i].get("type")=="s"}
    from pb_source_same_page_figured_scale_shadow import recover_ticked_dimension_ink
    dim_ids.update(recover_ticked_dimension_ink(drawings))
    # Closed native mechanical outlines must contain their own legend code.
    # No nearest-label or whole-room erasure of ceiling linework.
    definitions={}; lines=[str(v).strip().upper() for v in legend_lines]
    for code,desc in zip(lines,lines[1:]):
        if re.fullmatch(r"[A-Z][A-Z0-9]{1,5}",code) and re.search(r"(?:REGISTER|GRILLE|DIFFUSER|EXHAUST HOOD).*MECH\.",desc):definitions.setdefault(code,set()).add(desc)
    labels=[(str(w[4]).upper(),box(*w[:4])) for w in words if len(w)>=5 and len(definitions.get(str(w[4]).upper(),()))==1 and shape.buffer(80).intersects(box(*w[:4]))]
    fixture_paths=set(); fixture_receipts=[]
    for code,label in labels:
        # A bounded local search avoids joining independent room walls.
        window=label.buffer(160); strokes=[]
        # The label and part of the fixture may cross the measured room
        # boundary. Recover the entire closed outline from the source sheet,
        # not just the portion clipped by the structural scan window.
        for i,d in enumerate(drawings):
            if d.get("type")!="s" or d.get("color")!=(0.,0.,0.):continue
            r=d.get("rect")
            if r is None or not window.intersects(box(*r)):continue
            for item in d.get("items",()):
                if item[0]=="l":
                    line=LineString([tuple(item[1]),tuple(item[2])])
                    if window.covers(line) and line.length>.3:strokes.append((i,line))
        if not strokes:continue
        frame=recover_nested_mechanical_frame_paths(strokes,label)
        if frame is not None:
            face,ids=frame
            if face.intersects(shape):
                fixture_paths.update(ids);fixture_receipts.append({"code":code,"source_path_ids":tuple(sorted(ids)),"bounds":tuple(face.bounds)})
        # Polygonize nested outlines as a union of bounded cells. Recover
        # enclosing rectangles from the cells, including their inner rings.
        cells=list(polygonize(unary_union([l for _,l in strokes])))
        shells=[]
        for cell in cells:
            outer=Polygon(cell.exterior)
            if outer.covers(label) and outer.equals(outer.envelope) and 0<outer.area<=window.area*.5:
                shells.append(outer)
        if not shells:continue
        face=max(shells,key=lambda q:q.area)
        if not face.intersects(shape):continue
        if any(not face.covers(q) for q in shells):continue
        # Preserve nested ring boundaries and joined segments split into
        # multiple polygonized cells. Never remove a path extending outside.
        boundary=unary_union([c.boundary for c in cells if face.buffer(.05).covers(c)])
        ids={i for i,l in strokes if face.buffer(.05).covers(l) and boundary.buffer(.05).covers(l)}
        if len(ids)>=4:
            fixture_paths.update(ids);fixture_receipts.append({"code":code,"source_path_ids":tuple(sorted(ids)),"bounds":tuple(face.bounds)})
    annotation_ids=recover_native_annotation_leader_paths(drawings,words)
    holes=[Polygon(r["polygon_pdf_pts"]) for r in candidate.get("exclusion_classifications",()) if r.get("classification")=="nonstructural_fixture"]
    resolved=[];unresolved=[]
    for strip in strips:
        overlap=strip.polygon.intersection(interior)
        if overlap.area<=1:continue
        ids=set(strip.native_path_indices()); row={"source_path_ids":tuple(sorted(ids)),"bounds":tuple(strip.polygon.bounds),"interior_overlap_pdf_pts2":overlap.area}
        if ids and ids<=dim_ids:row["classification"]="dimension_ink"
        elif ids and ids<=fixture_paths:row["classification"]="mechanical_fixture_ink"
        elif ids and ids<=annotation_ids:row["classification"]="annotation_leader_ink"
        elif any(h.buffer(.3).covers(strip.polygon) for h in holes):row["classification"]="legend_owned_plumbing_fixture"
        else:unresolved.append(row);continue
        resolved.append(row)
    for i,p in other:
        if p.intersection(interior).area>1:unresolved.append({"source_path_ids":(i,),"bounds":tuple(p.bounds),"classification":"other_native_fill"})
    return {"status":"CLEARANCE_REVIEW_NO_REMAINING_STRIPS" if not unresolved else "CLEARANCE_REVIEW_UNRESOLVED","resolved":tuple(resolved),"unresolved":tuple(unresolved),"mechanical_fixture_receipts":tuple(fixture_receipts),"commercial_publishable":False}


def reconcile_registered_net_exclusions(candidate):
    """Reconcile source symbol holes without treating projected ink as voids.

    This is net surface review, not commercial authority. Require unique
    source registration, one-to-one translated hole correspondence, native
    architectural symbol ownership and independent target clearance. Unknown
    architectural holes or competing target structural evidence block net area.
    """
    from shapely.geometry import Polygon
    from shapely.affinity import translate
    import math
    def blocked(reason):return {"status":"ABSTAIN","reason":reason,"structural_holes_pdf_pts":None}
    if candidate.get("registration",{}).get("is_unique") is not True:
        return blocked("registration_not_unique")
    clearance=candidate.get("target_clearance_review",{})
    if clearance.get("status")!="CLEARANCE_REVIEW_NO_REMAINING_STRIPS" or clearance.get("unresolved")!=() and clearance.get("unresolved")!=[]:
        return blocked("target_structural_clearance_unresolved")
    if any(r.get("classification") not in {"dimension_ink","mechanical_fixture_ink","annotation_leader_ink","legend_owned_plumbing_fixture"} or not r.get("source_path_ids") for r in clearance.get("resolved",())):
        return blocked("target_clearance_ownership_missing")
    source=candidate.get("architectural_exclusion_classifications")
    target=candidate.get("exclusion_classifications")
    projected=candidate.get("interior_holes_pdf_pts")
    if source is None or target is None or projected is None or len(source)!=len(target) or len(source)!=len(projected):
        return blocked("incomplete_exclusion_inventory")
    try:
        dx,dy=candidate["registration_translation_pdf_pts"]
        if not all(math.isfinite(v) for v in (dx,dy)):return blocked("invalid_registration")
        remaining=list(range(len(target)));receipts=[]
        for row in source:
            if row.get("classification") not in {"nonstructural_fixture","nonstructural_door_leaf"} or not row.get("source_path_ids") or row.get("structural_deduction_authorized") is not False:
                return blocked("unclassified_architectural_exclusion")
            if row["classification"]=="nonstructural_fixture" and not row.get("legend_code"):
                return blocked("missing_fixture_legend")
            original=Polygon(row["polygon_pdf_pts"])
            if not original.is_valid or original.area<=0:return blocked("invalid_architectural_hole")
            moved=translate(original,xoff=dx,yoff=dy)
            matches=[i for i in remaining if moved.equals_exact(Polygon(projected[i]),.001,normalize=True) and moved.equals_exact(Polygon(target[i]["polygon_pdf_pts"]),.001,normalize=True)]
            if len(matches)!=1:return blocked("ambiguous_projected_exclusion")
            i=matches[0];remaining.remove(i);tr=target[i]
            if tr.get("classification") not in {"unresolved","nonstructural_fixture"} or tr.get("structural_deduction_authorized") is not False:
                return blocked("competing_target_exclusion")
            if tr.get("classification")=="nonstructural_fixture" and (row["classification"]!="nonstructural_fixture" or tr.get("legend_code")!=row.get("legend_code")):
                return blocked("conflicting_fixture_identity")
            receipts.append({"classification":row["classification"],"architectural_source_path_ids":tuple(row["source_path_ids"]),"target_classification":tr["classification"],"polygon_pdf_pts":tuple(projected[i]),"structural_deduction_authorized":False})
        if remaining:return blocked("unmatched_target_exclusion")
    except (KeyError,TypeError,ValueError,AttributeError):return blocked("invalid_exclusion_evidence")
    return {"status":"NET_EXCLUSION_REVIEW_CORROBORATED","structural_holes_pdf_pts":(),"exclusion_receipts":tuple(receipts),"commercial_publishable":False}


def review_registered_polygon_metric(candidate, *, scale_report, source_sha256,
        page_number, viewport_id, independently_verified_holes=None):
    """Keep gross review area distinct from net authenticated exclusion area."""
    from pb_source_same_page_figured_scale_shadow import measure_polygon_from_same_page_scale_shadow
    ring=candidate.get("finished_face_candidate_pdf_pts")
    if not ring:return None
    args=dict(scale_report=scale_report,polygon_pdf_pts=ring,source_sha256=source_sha256,
              page_number=page_number,viewport_id=viewport_id)
    gross=measure_polygon_from_same_page_scale_shadow(**args)
    if gross is None:return None
    net=None
    if independently_verified_holes is not None and candidate.get("target_interior_exclusions_authenticated") is True:
        net=measure_polygon_from_same_page_scale_shadow(**args,interior_holes_pdf_pts=independently_verified_holes)
    return {"gross_review_area_m2":gross["area_m2"],"net_review_area_m2":None if net is None else net["area_m2"],
            "gross_metric_receipt":gross,"net_metric_receipt":net,"measurement_authorized":False}


def native_capped_opening_face_segments(drawings):
    """Recover virtual face continuity across two source-owned jamb caps.

    Both sides of the wall band must terminate at the same two caps. Only
    short, bounded gaps between opposed caps qualify. The returned segments
    are for face matching, not physical wall or material area.
    """
    from collections import defaultdict
    from pb_source_same_page_figured_scale_shadow import recover_ticked_dimension_ink
    dim_ids=recover_ticked_dimension_ink(drawings)
    rails={"H":defaultdict(list),"V":defaultdict(list)}
    for i,d in enumerate(drawings):
        if i in dim_ids or d.get("type")!="s" or d.get("color")!=(0.,0.,0.):continue
        for item in d.get("items",()):
            if item[0]!="l":continue
            a,b=(tuple(round(float(v),2) for v in p) for p in item[1:3])
            for axis,k in (("H",0),("V",1)):
                if abs(a[1-k]-b[1-k])<=.02 and abs(a[k]-b[k])>.1:
                    rails[axis][a[1-k]].append((min(a[k],b[k]),max(a[k],b[k]),i))
    result=[]
    for axis,k in (("H",0),("V",1)):
        cross=rails["V" if axis=="H" else "H"]
        parallel=rails[axis]
        for st,rows in parallel.items():
            # Native caps provide the opposite wall face and exact jamb position.
            caps=[]
            for lo,hi,i in rows:
                for tip,side in ((lo,-1),(hi,1)):
                    for a,b,j in cross.get(tip,()):
                        if not .5<=b-a<=18:continue
                        other=b if abs(a-st)<=.03 else a if abs(b-st)<=.03 else None
                        if other is None:continue
                        for u,v,l in parallel.get(other,()):
                            if abs((u if side==-1 else v)-tip)<=.03 and (max(hi-lo,v-u)>=2*(b-a) or any(c<=st+.03 and d>=st-.03 and d-c>=2*(b-a) for c,d,_ in cross.get(lo if side==1 else hi,()))):
                                caps.append((tip,side,other,(i,j,l)))
            for a,side,other,ids in caps:
                if side!=1:continue
                for b,side2,other2,ids2 in caps:
                    if side2!=-1 or other2!=other or not max(4,2*abs(other-st))<=b-a<=140:continue
                    if any(u<b-.03 and v>a+.03 for u,v,_ in rows):continue
                    # A one-sided opening may retain a continuous opposite
                    # lining (pass-through, recess or closed door projection).
                    # Require an actual native bridge between the same caps,
                    # not an arbitrary overlapping parallel segment.
                    opposite=[(u,v,i) for u,v,i in parallel.get(other,()) if u<b-.03 and v>a+.03]
                    bridge=[i for u,v,i in opposite if abs(u-a)<=.03 and abs(v-b)<=.03]
                    if opposite and not bridge:continue
                    if bridge:ids2=tuple(sorted(set(ids2)|set(bridge)))
                    # No intervening complete jamb can be skipped.
                    if any(a<t<b and o==other for t,_,o,_ in caps):continue
                    seg={"x1":a if k==0 else st,"y1":st if k==0 else a,"x2":b if k==0 else st,"y2":st if k==0 else b}
                    result.append({"segment":seg,"source_path_ids":tuple(sorted(set(ids+ids2))),"topology_only":True})
    merged={}
    for row in result:
        key=tuple(row["segment"].values())
        if key not in merged:merged[key]=row
        else:merged[key]["source_path_ids"]=tuple(sorted(set(merged[key]["source_path_ids"])|set(row["source_path_ids"])))
    return tuple(merged.values())


def authenticate_registered_face_coverage(candidate, drawings, threshold):
    """Require complete native edge coverage, including source-owned virtual cuts.

    Keep this receipt distinct from material/lining and commercial authority.
    A registered threshold may close a measurement group, never a physical wall.
    """
    from shapely.geometry import Polygon, LineString, box
    from shapely.ops import unary_union
    from shapely.affinity import translate
    from pb_source_same_page_figured_scale_shadow import recover_ticked_dimension_ink
    def blocked(reason):return {"status":"ABSTAIN","reason":reason}
    if candidate.get("registration",{}).get("is_unique") is not True:return blocked("registration_not_unique")
    if threshold.get("kind")!="native_wall_end_to_opposing_face" or threshold.get("topology_only") is not True or not threshold.get("cap_owner_ids") or not threshold.get("opposing_face_owner_ids"):return blocked("threshold_ownership_missing")
    shape=Polygon(candidate["finished_face_candidate_pdf_pts"])
    if not shape.is_valid or shape.area<=0:return blocked("invalid_polygon")
    dx,dy=candidate["registration_translation_pdf_pts"]
    chord=translate(LineString(threshold["endpoints_pdf_pts"]),xoff=dx,yoff=dy)
    dims=recover_ticked_dimension_ink(drawings)
    openings=native_capped_opening_face_segments(drawings)
    native=[]
    for i,d in enumerate(drawings):
        if i in dims or d.get("type")!="s" or d.get("color")!=(0.,0.,0.) or d.get("rect") is None:continue
        if not shape.buffer(1).intersects(box(*d["rect"])):continue
        for item in d.get("items",()):
            if item[0]=="l":native.append((i,LineString([tuple(item[1]),tuple(item[2])])))
    rows=[]; coords=list(shape.exterior.coords)
    for a,b in zip(coords,coords[1:]):
        edge=LineString([a,b]);zone=edge.buffer(.4);parts=[];ids=set();virtual=[]
        def parallel(line):
            u,v=line.coords[0],line.coords[-1]
            return line.length>0 and abs((b[0]-a[0])*(v[1]-u[1])-(b[1]-a[1])*(v[0]-u[0]))<=.03*edge.length*line.length
        for i,line in native:
            if parallel(line) and zone.intersects(line):
                hit=line.intersection(zone)
                if hit.length>.01:parts.append(hit);ids.add(i)
        for o in openings:
            seg=o["segment"];line=LineString([(seg["x1"],seg["y1"]),(seg["x2"],seg["y2"])])
            if parallel(line) and zone.covers(line):parts.append(line);virtual.append(o)
        # Threshold endpoints may move only along their adjoining authenticated
        # edges by the source registration seam tolerance. No arbitrary cut.
        if parallel(chord) and chord.distance(edge)<=.001 and max(chord.distance(__import__("shapely").geometry.Point(a)),chord.distance(__import__("shapely").geometry.Point(b)))<=1.05 and max(edge.distance(__import__("shapely").geometry.Point(p)) for p in chord.coords)<=1.05:
            parts.append(edge);virtual.append({"kind":"registered_architectural_threshold","source_owner_ids":tuple(threshold["cap_owner_ids"])+tuple(threshold["opposing_face_owner_ids"]),"topology_only":True})
        uncovered=edge.difference(unary_union(parts).buffer(.45)).length if parts else edge.length
        rows.append({"edge_pdf_pts":(a,b),"uncovered_pdf_pts":uncovered,"native_path_ids":tuple(sorted(ids)),"virtual_receipts":tuple(virtual)})
    failed=[r for r in rows if r["uncovered_pdf_pts"]>.05]
    return {"status":"FINISHED_FACE_COVERAGE_CORROBORATED" if not failed else "ABSTAIN","edge_receipts":tuple(rows),"unresolved_edges":tuple(failed),"commercial_publishable":False}


def register_directed_perimeter_to_finish(plan_review, target_drawings, target_words, *,
                                          required_labels, excluded_labels, finish_code, architectural_drawings=None):
    """Register an architectural polygon using independent target wall strokes.

    The virtual opening chord is excluded from wall matching. Every substantial
    physical face must be supported on the finish sheet, and a unique placement
    must preserve the directed labels. A finish tag is evidence of material
    presence only; it does not independently authenticate the whole region.
    """
    from shapely.geometry import Polygon, box, LineString
    from shapely.affinity import translate
    from pb_source_cross_view_floor_correspondence_shadow import (
        build_lines, _extract_segments_from_drawings, rank_registrations,
        registration_uniqueness, null_support, LineIndex, axis_support)
    if plan_review.get("status")!="CANDIDATE" or not finish_code:
        return None
    coords=tuple(tuple(p) for p in plan_review.get("parent_polygon_pdf_pts",()))
    if len(coords)<3:
        return None
    parent=Polygon(coords,holes=plan_review.get("interior_holes_pdf_pts",()))
    threshold=plan_review.get("measurement_threshold",{})
    if not parent.is_valid or threshold.get("kind")!="native_wall_end_to_opposing_face":
        return None
    chord=LineString(threshold["endpoints_pdf_pts"])
    edges=[]
    for a,b in zip(coords,coords[1:]+coords[:1]):
        line=LineString([a,b])
        if line.length<3 or chord.buffer(.02).covers(line):
            continue
        edges.append({"x1":a[0],"y1":a[1],"x2":b[0],"y2":b[1]})
    src=build_lines(edges)
    # Only achromatic native structural strokes participate. Tile grids and
    # annotation strokes can still compete, so require independent face coverage.
    def dark(row):
        return any(c is not None and len(c)==3 and max(c)<=.5 and max(c)-min(c)<.01 for c in (row.get("color"),row.get("fill")))
    from pb_source_same_page_figured_scale_shadow import recover_ticked_dimension_ink
    dimension_ids=recover_ticked_dimension_ink(target_drawings)
    opening_faces=native_capped_opening_face_segments(target_drawings)
    dst=build_lines([*_extract_segments_from_drawings([r for i,r in enumerate(target_drawings) if dark(r) and i not in dimension_ids]),
                     *(r["segment"] for r in opening_faces)],min_len=3)
    if not all(src[o] and dst[o] for o in "HV"):
        return None
    # Register the drawing, not a small repeated room silhouette. Same-view
    # native linework gives a much stronger pose discriminator; the individual
    # room face checks below remain independent and mandatory.
    if architectural_drawings is not None:
        source_sheet=build_lines(_extract_segments_from_drawings([r for r in architectural_drawings if dark(r)]),min_len=30)
        target_sheet=build_lines(_extract_segments_from_drawings([r for r in target_drawings if dark(r)]),min_len=30)
        ranked=rank_registrations(source_sheet,target_sheet,identity_only=True,topn=12,tol=.3)
        verdict=registration_uniqueness(ranked,null_support(source_sheet,target_sheet,trials=100))
    else:
        ranked=rank_registrations(src,dst,topn=16,tol=.75)
        verdict=registration_uniqueness(ranked,null_support(src,dst,trials=24))
    top=verdict.get("top")
    if not top or top["orientation"]!="identity" or top["scale"]!=1:
        return None
    dx,dy=top["dx"],top["dy"]
    index=LineIndex(dst)
    # Different drawing conventions shift the visible face within a wall band.
    # Retain each independently matched face, without pretending the translated
    # architectural polygon is the finished target surface.
    face_matches=[]
    for edge in edges:
        single=build_lines([edge]); total=sum(hi-lo for o in "HV" for ivs in single[o].values() for lo,hi in ivs)
        if not total:
            continue
        orient=next(o for o in "HV" if single[o]); coord=next(iter(single[orient]))
        shift=dy if orient=="H" else dx
        alternatives=[]
        for target_coord in index.near(orient,coord+shift,18):
            offset=target_coord-coord
            tx,ty=(dx,offset) if orient=="H" else (offset,dy)
            coverage=axis_support(single,index,orient,tx,ty,tol=.3)/total
            if coverage>=.90:
                alternatives.append((target_coord,coverage))
        if not alternatives:
            return None
        face_matches.append({"axis":orient,"source_coord":coord,"alternatives":tuple(alternatives)})
    if not verdict["is_unique"]:
        return None
    moved=translate(parent,xoff=dx,yoff=dy)
    present=[]
    for label in required_labels:
        boxes = _label_line_boxes(target_words, label)
        # A separate legend, note or other view does not own this surface.
        # Only a unique whole label inside the independently registered
        # parent may corroborate it. Retain the legacy rejection of an
        # explicitly present label whose only witnesses are outside.
        local = [box(*b) for b in boxes if moved.intersects(box(*b))]
        if boxes and (len(local) != 1 or not moved.contains(local[0])):
            return None
        if local:
            present.append(label)
    if len(present)<2:
        return None
    # A repeated excluded label is still a veto if ANY instance intersects
    # the selected parent; document-wide ambiguity cannot hide an exclusion.
    if any(moved.intersects(box(*b)) for label in excluded_labels
           for b in _label_line_boxes(target_words, label)):
        return None
    marks=tuple(tuple(w[:4]) for w in target_words if len(w)>=5 and str(w[4]).strip().upper()==finish_code.upper() and moved.contains(box(*w[:4])))
    if not marks:
        return None
    face_candidate=resolve_registered_finished_face_polygon(coords,face_matches,(dx,dy),
        virtual_edges=(threshold["endpoints_pdf_pts"],))
    return {**(face_candidate or {}),"parent_polygon_pdf_pts":tuple(moved.exterior.coords)[:-1],
            "interior_holes_pdf_pts":tuple(tuple(h.coords)[:-1] for h in moved.interiors),
            "registration_translation_pdf_pts":(dx,dy),"registration":verdict,"target_face_matches":tuple(face_matches),"target_native_opening_face_receipts":opening_faces,
            "target_finished_geometry_authenticated":False,
            "target_interior_exclusions_authenticated":False,
            "interior_holes_provenance":"architectural_projection_only",
            "section_labels":tuple(required_labels),"independently_present_labels":tuple(present),
            "finish_code":finish_code,"finish_mark_boxes_pdf_pts":marks,
            "commercial_publishable":False,"measurement_authorized":False}


def registered_polygon_within_viewport(polygon, viewport_bbox):
    """Match native PDF geometry across float32 and rounded vector coordinates.

    The 0.001 pt match-only slack follows the source plan title receipt
    tolerance. It neither expands the issued viewport nor changes area.
    """
    from shapely.geometry import box
    if polygon is None or polygon.is_empty or not polygon.is_valid:
        return False
    if viewport_bbox is None:
        return False
    extent = box(*viewport_bbox)
    return extent.buffer(0.001, join_style=2).covers(polygon)


def review_original_section_quantity(document, *, source_sha256, page_id, room_label,
                                     family, ring_result=None, finish_code=None,
                                     required_labels=(), excluded_labels=(), architectural_page_id=None, source_bytes=None):
    """Source-reachable review bridge for a named section, never a FIRM issuer.

    An open physical enclosure and a section are different entities. A missing
    sectional metric boundary must remain visible to both quantity consumers.
    """
    from pb_source_interior_face_open_plan_runtime import _open_section_labels_present
    from pb_source_open_plan_room_ring_shadow import audit_open_plan_room_rings
    from pb_layered_wall_doorway_room_ring_shadow import build_layered_wall_doorway_room_rings
    result = {"family": family, "page_id": str(page_id), "section_label": room_label,
              "status": "ABSTAINED", "reason": "independent_section_boundary_required",
              "measurement_authorized": False, "commercial_publishable": False,
              "candidate_area_m2": None}
    if family not in ("floor", "ceiling"):
        return result
    if source_bytes is not None:
        from hashlib import sha256
        if type(source_bytes) is not bytes or sha256(source_bytes).hexdigest()!=source_sha256:
            result["reason"]="immutable_source_bytes_mismatch"
            return result
    try:
        page = document[int(page_id) - 1]
        words = page.get_text("words") or ()
        labels = _open_section_labels_present(words)
        label = " ".join(str(room_label).upper().split())
        if label not in labels:
            result["reason"] = "section_label_missing_or_ambiguous"
            return result
        drawings = page.get_drawings() or ()
        opening_words = ()
        own_ring = ring_result is None

        def outline_retry(*, complete_gap_inventory=False):
            # The ordinary source path and any caller-owned ring remain
            # unchanged. On original-byte recovery, reuse exactly the masks
            # from the existing production room-face fallback (#1813cde).
            # Never feed the masked drawings to finish/scale/exclusion proof.
            outline_drawings = drawings
            if source_bytes is not None:
                from pb_layered_wall_doorway_room_ring_shadow import mask_native_outline_recovery_drawings
                outline_drawings = mask_native_outline_recovery_drawings(
                    drawings, words, page.get_text("text").splitlines())
            return build_layered_wall_doorway_room_rings(
                outline_drawings, source_sha256=source_sha256, page_index=int(page_id)-1,
                dark_painted_wall_source=True, door_jamb_returns=True,
                jamb_caps_must_be_wall_ends=True, wall_mounted_symbol_exclusion=True,
                sliding_leaf_frame_closure=True, aperture_complete_closures=True,
                wall_end_stroke_closures=True, source_opening_words=opening_words,
                complete_gap_inventory=complete_gap_inventory,
                wall_outline_continuity=True)

        if ring_result is None:
            # Open-passage evidence: only this section's own floor-plan viewport's printed opening notes.
            opening_words = selected_view_opening_words(
                page, words, label, source_sha256=source_sha256, page_index=int(page_id)-1)
            ring_result = build_layered_wall_doorway_room_rings(
                drawings, source_sha256=source_sha256, page_index=int(page_id)-1,
                source_opening_words=opening_words)
            # Retry when unrelated rings exist but none owns the requested label.
            initial = audit_open_plan_room_rings(drawings, source_sha256=source_sha256,
                page_index=int(page_id)-1, native_words=words, open_section_labels=labels,
                ring_result=ring_result)
            if (required_labels and excluded_labels) or not any(any(row["label"] == label for row in owner["sections"])
                       for owner in (*initial.connected_physical_rooms, *initial.source_section_ownership)):
                ring_result = build_layered_wall_doorway_room_rings(
                    drawings, source_sha256=source_sha256, page_index=int(page_id)-1,
                    dark_painted_wall_source=True, door_jamb_returns=True,
                    jamb_caps_must_be_wall_ends=True, wall_mounted_symbol_exclusion=True,
                    sliding_leaf_frame_closure=True, aperture_complete_closures=True,
                    wall_end_stroke_closures=True,
                    complete_gap_inventory=bool(required_labels and excluded_labels),
                    source_opening_words=opening_words)
        audit = audit_open_plan_room_rings(
            drawings, source_sha256=source_sha256, page_index=int(page_id)-1,
            native_words=words, open_section_labels=labels, ring_result=ring_result)
        # Native connected components are the preferred source of shared
        # physical room ownership, including real wall islands. Retain
        # unresolved components for review, never convert them to quantities.
        connected = [owner for owner in audit.connected_physical_rooms
                     if label in owner["section_labels"]]
        result["unresolved_connected_components"] = tuple(
            owner for owner in audit.unresolved_connected_components
            if label in owner["section_labels"])
        matches = connected or [owner for owner in audit.source_section_ownership
                   if any(row["label"] == label for row in owner["sections"])]
        if required_labels and excluded_labels:
            directed = recover_directed_opening_boundary(ring_result, words,
                required_labels=required_labels, excluded_labels=excluded_labels)
            if directed is None and own_ring and source_bytes is not None:
                # The directed branch used to return before the established
                # outline-continuity recovery could run. Try that existing
                # source-only pathway with the complete native gap inventory.
                # The SAME directed threshold/ownership gates still decide.
                outlined = outline_retry(complete_gap_inventory=True)
                directed = recover_directed_opening_boundary(outlined, words,
                    required_labels=required_labels, excluded_labels=excluded_labels)
                if directed is not None:
                    result["parent_ring_evidence"] = "source_wall_outline_continuity"
            # A finish sheet's topology alone cannot complete its metric review.
            # When an architectural support view is supplied, independently
            # register the finished faces even if the target has its own cut.
            if directed and (architectural_page_id is None or str(architectural_page_id)==str(page_id) or not finish_code):
                result.update(directed, status="CANDIDATE", reason="directed_native_opening_threshold",
                              quantity_scope="shared_physical_room")
                return result
            # A failed directed split must never fall back to an oversized
            # undirected room. Keep source diagnostics but withhold geometry.
            if architectural_page_id is not None and str(architectural_page_id)!=str(page_id) and finish_code:
                plan=review_original_section_quantity(document,source_sha256=source_sha256,
                    page_id=architectural_page_id,room_label=room_label,family="floor",
                    required_labels=required_labels,excluded_labels=excluded_labels,
                    source_bytes=source_bytes)
                registered=register_directed_perimeter_to_finish(plan,drawings,words,
                    required_labels=required_labels,excluded_labels=excluded_labels,finish_code=finish_code,
                    architectural_drawings=document[int(architectural_page_id)-1].get_drawings())
                if registered:
                    result.update(registered,status="CANDIDATE",reason="registered_directed_perimeter_finish_presence",
                                  quantity_scope="shared_physical_room")
                    result.update(classify_registered_exclusions(registered.get("interior_holes_pdf_pts",()),
                        words,page.get_text().splitlines()))
                    architectural_page=document[int(architectural_page_id)-1]
                    result["architectural_exclusion_classifications"]=classify_architectural_symbol_holes(
                        plan.get("interior_holes_pdf_pts",()),architectural_page.get_drawings(),
                        architectural_page.get_text("words"),architectural_page.get_text().splitlines())
                    from pb_source_same_page_figured_scale_shadow import recover_native_crossed_scale_witnesses
                    native_page_box=tuple(page.rect*page.derotation_matrix)
                    witnesses=recover_native_crossed_scale_witnesses(drawings,words,source_sha256=source_sha256,
                        page_number=int(page_id),viewport_id="unresolved-page-review",viewport_bbox=native_page_box)
                    result["target_clearance_review"]=audit_target_structural_clearance(result,drawings,words,
                        page.get_text().splitlines(),dimension_witnesses=witnesses)
                    result["finished_face_coverage_review"]=authenticate_registered_face_coverage(result,drawings,plan.get("measurement_threshold",{}))
                    result["net_exclusion_review"]=reconcile_registered_net_exclusions(result)
                    from pb_source_same_page_figured_scale_shadow import resolve_registered_metric_review
                    from pb_viewport_segmentation import segment_page_viewports, is_authoritative_derived_viewport, is_segment_page_viewports_product
                    from shapely.geometry import Polygon, box
                    polygon=Polygon(result["finished_face_candidate_pdf_pts"]) if result.get("finished_face_candidate_pdf_pts") else None
                    expected_views={"reflected_ceiling_plan"} if family=="ceiling" else {"floor_plan","floor_finish_plan"}
                    # Reuse the original-source material producer's three F.07
                    # recovery gates. Keep their scope local to finish review;
                    # ordinary viewport consumers retain their existing contract.
                    views=[v for v in segment_page_viewports(page,page_number=int(page_id),
                           source_connected_table_cell_shadow=True,
                           source_native_multipath_semantic_frame_shadow=True,
                           source_connected_text_cell_plan_frame_shadow=True)
                           if v.view_type in expected_views and is_segment_page_viewports_product(v) and (v.status=="resolved" or is_authoritative_derived_viewport(v)) and v.bounding_box is not None and polygon is not None and registered_polygon_within_viewport(polygon, v.bounding_box)]
                    if not views and family == "floor" and polygon is not None:
                        # Reuse the historical immutable source producer, not a
                        # guessed sheet crop or a fabricated drawing title.
                        from hashlib import sha256
                        from pathlib import Path
                        from pb_source_visibility_authority import SourceVisibilityProducer
                        from pb_viewport_segmentation import segment_source_page_viewports
                        source_name = getattr(document, "name", None)
                        payload = source_bytes
                        if payload is None and source_name and Path(source_name).is_file():
                            payload = Path(source_name).read_bytes()
                        if type(payload) is bytes:
                            if sha256(payload).hexdigest() == source_sha256:
                                source = SourceVisibilityProducer(
                                    producer_method="registered-finish-viewport",
                                    producer_version="1.0",
                                    source_native_finish_text_shadow=True,
                                    source_glyph_ledger_text_trust=True)
                                published = source.ingest_native_pdf_bytes(
                                    document_id=source_sha256, source_bytes=payload,
                                    source_locator=str(source_name or "immutable-pdf-bytes"), page_ids=(str(page_id),))
                                if published is not None:
                                    views = [v for v in segment_source_page_viewports(
                                        source, revision_id=published.revision.revision_id,
                                        page_id=str(page_id), physical_plan_view_shadow=True)
                                        if v.view_type in expected_views
                                        and is_segment_page_viewports_product(v)
                                        and (v.status == "resolved" or is_authoritative_derived_viewport(v))
                                        and v.bounding_box is not None and registered_polygon_within_viewport(polygon, v.bounding_box)]
                    result["registered_metric_review"]={"status":"ABSTAIN","reason":"unresolved_target_viewport"}
                    if len(views)==1:
                        v=views[0]
                        result["registered_viewport_bbox_pdf_pts"]=tuple(v.bounding_box)
                        result["registered_metric_review"]=resolve_registered_metric_review(result,drawings,words,
                            source_sha256=source_sha256,page_number=int(page_id),page_rect=native_page_box,
                            viewport_id=v.view_id,viewport_bbox=tuple(v.bounding_box))
                    return result
            result["reason"] = "directed_native_opening_threshold_unresolved"
            return result
        if len(matches) != 1:
            recovered = recover_bounded_section_parent(
                drawings, words, label=label, labels=labels,
                source_sha256=source_sha256, page_index=int(page_id)-1,
                source_opening_words=opening_words)
            if recovered:
                ring_result, owner = recovered
                matches = [owner]
        if not matches and own_ring:
            # Last resort, only when no reading above owns this label: the same build, with the source's own door frames,
            # short wall steps and unbroken floor pattern read as evidence. Candidate topology for review only.
            outlined = outline_retry()
            retried = audit_open_plan_room_rings(
                drawings, source_sha256=source_sha256, page_index=int(page_id)-1,
                native_words=words, open_section_labels=labels, ring_result=outlined)
            owners = [owner for owner in retried.connected_physical_rooms if label in owner["section_labels"]]
            if len(owners) == 1:
                ring_result, matches = outlined, owners
                result["parent_ring_evidence"] = "source_wall_outline_continuity"
                result["unresolved_connected_components"] = tuple(
                    owner for owner in retried.unresolved_connected_components if label in owner["section_labels"])
        if len(matches) != 1:
            result["reason"] = "section_parent_ring_unresolved_or_ambiguous"
            result["ring_reason"] = audit.reason
            return result
        result["source_section_ownership"] = matches[0]
        parent_id = matches[0].get("source_ring_id", matches[0]["physical_room_id"])
        parents = [r for r in ring_result.rings if r.record_id == parent_id]
        if len(parents) != 1:
            result["reason"] = "section_parent_ring_unresolved_or_ambiguous"
            return result
        parent = parents[0]
        # Hole-aware physical grouping does not yet authorize hole-blind
        # section extraction. Preserve all native exclusions for review.
        holes = getattr(parent, "interior_hole_rings_pdf_pts", ())
        result["parent_polygon_pdf_pts"] = parent.polygon_pdf_pts
        result["interior_holes_pdf_pts"] = holes
        # Only the original-byte review path can use the selected native
        # parent to reconcile Cursor's exclusion and grouping candidates.
        if own_ring and source_bytes is not None:
            from pb_source_grouped_room_net_review import review_selected_grouped_room_net
            result["grouped_net_source_review"] = review_selected_grouped_room_net(
                parent=parent, ownership=matches[0], drawings=drawings, words=words,
                legend_lines=page.get_text().splitlines(), source_sha256=source_sha256,
                page_index=int(page_id)-1, family=family, page=page)
            from pb_cursor_commercial_parent_room_receipt_shadow import build_commercial_parent_room_receipt_shadow
            result["commercial_parent_room_receipt_shadow"] = build_commercial_parent_room_receipt_shadow(
                result["grouped_net_source_review"])
        # A section disjoint from structural exclusions is still valid.
        # Reject any simple section polygon covering a hole; the section
        # receipt cannot yet encode interior rings.
        sections = authenticate_marked_section_boundaries(
            drawings, matches[0], parent.polygon_pdf_pts, family=family,
            interior_holes=holes)
        if not sections and finish_code:
            sections = recover_unlayered_section_boundaries(
                drawings, matches[0], parent.polygon_pdf_pts, family=family,
                native_words=words, finish_code=finish_code, interior_holes=holes)
        if finish_code:
            material_sections = recover_material_owned_section_candidates(
                drawings, matches[0], parent.polygon_pdf_pts, family=family,
                native_words=words, finish_code=finish_code, interior_holes=holes)
            result["material_owned_boundary_candidates"] = tuple({
                "section_id": section.source_section_id,
                "polygon_pdf_pts": section.source_pdf_ring,
                "boundary_receipt_ids": section.source_section_boundary_ids,
                "commercial_publishable": False,
            } for section in material_sections)
        result["section_boundaries"] = tuple({
            "section_id": section.source_section_id,
            "polygon_pdf_pts": section.source_pdf_ring,
            "boundary_receipt_ids": section.source_section_boundary_ids,
        } for section in sections)
        result["status"] = "CANDIDATE"
        if not sections:
            result["reason"] = "shared_physical_room_measure_once"
            result["quantity_scope"] = "shared_physical_room"
            result["independent_section_quantities_required"] = False
            result["section_labels"] = tuple(sorted({row["label"] for row in matches[0]["sections"]}))
            # Labels within the same source enclosure are not measurement boundaries.
            result["quantity_owner_count"] = 1
            result["measurement_owner_ring_id"] = parent.record_id
            result["section_label_is_measurement_boundary"] = False
        if any(row["section_id"] == section.source_section_id
               and row["label"] == label for row in matches[0]["sections"]
               for section in sections):
            result["reason"] = "native_section_boundary_candidate_metric_authority_required"
        return result
    except (ValueError, RuntimeError, TypeError, IndexError, AttributeError):
        result["reason"] = "section_source_geometry_unavailable"
        return result


def run_room_trace_acceptance_stage(**kwargs) -> dict[str, object]:
    """Bundle #21..31 for the original-app runtime path."""
    open_plan = combine_open_plan_sections(
        kwargs.get("room_labels") or (),
        has_physical_or_marked_boundary=bool(kwargs.get("has_physical_or_marked_boundary", False)),
        parent_polygon=kwargs.get("polygon_pdf_pts") or (),
        native_words=kwargs.get("native_words") or (),
        physical_room_id=kwargs.get("physical_room_id"),
    )
    if kwargs.get("open_passage_results") and kwargs.get("source_section_ids"):
        from pb_source_open_passage_connection_shadow import group_open_passage_sections
        open_plan["connected_physical_rooms"] = group_open_passage_sections(
            kwargs["source_section_ids"], kwargs["open_passage_results"],
            source_sha256=kwargs.get("source_sha256"),
            document_id=kwargs.get("document_id"),revision_id=kwargs.get("revision_id"),
            snapshot_id=kwargs.get("snapshot_id"),page_id=kwargs.get("page_id"))
    open_plan["section_finish_quantities"] = measure_open_plan_section_finishes(
        open_plan.get("source_section_ownership"),
        floor_parent=kwargs.get("floor_parent"), floor_sections=kwargs.get("floor_sections") or (),
        ceiling_parent=kwargs.get("ceiling_parent"), ceiling_sections=kwargs.get("ceiling_sections") or (),
        ceiling_ownership=kwargs.get("ceiling_ownership"),
    )
    return {
        "watertight": validate_watertight_polygon(
            kwargs.get("polygon_pdf_pts") or ()
        ),
        "doorway_splits": split_rooms_by_door_thresholds(
            kwargs.get("rooms") or (),
            doorway_splits=kwargs.get("doorway_splits") or (),
            furniture_lines=kwargs.get("furniture_lines") or (),
        ),
        "open_plan": open_plan,
        "green_exclusion": filter_green_exclusion_graphics(
            wall_candidates=int(kwargs.get("wall_candidates") or 0),
            green_mask_pixels=int(kwargs.get("green_mask_pixels") or 0),
            green_as_wall_promotions=int(kwargs.get("green_as_wall_promotions") or 0),
        ),
        "overlay_legend": build_room_edge_overlay_legend(),
        "live_trace": emit_live_trace_steps(kwargs.get("trace_steps") or ()),
        "uncertainty_queue": build_uncertainty_queue(
            open_corners=kwargs.get("open_corners") or (),
            unmatched_endpoints=kwargs.get("unmatched_endpoints") or (),
        ),
        "title_block_guard": refuse_title_block_as_walls(
            candidate_bbox=kwargs.get("candidate_bbox") or (0, 0, 1, 1),
            page_bounds=kwargs.get("page_bounds") or (0, 0, 100, 100),
        ),
        "finished_face_policy": inside_finished_face_measurement_policy(
            measured_to=str(kwargs.get("measured_to") or "inside_finished_face"),
        ),
        "cross_scale": cross_scale_invariant_check(
            area_a=float(kwargs.get("area_a") or 0),
            area_b=float(kwargs.get("area_b") or 0),
            scale_ratio=float(kwargs.get("scale_ratio") or 1),
        ),
        "regression_packet": build_source_trace_regression_packet(
            project_key=str(kwargs.get("project_key") or ""),
            source_sha256=str(kwargs.get("source_sha256") or ""),
            before_polygon=kwargs.get("before_polygon") or (),
            after_polygon=kwargs.get("after_polygon") or (),
        ),
        "tasks_covered": [str(i) for i in range(21, 32)],
        "measurement_authorized": False,
        "commercial_publishable": False,
        "official_frozen120_score_change": 0,
    }
