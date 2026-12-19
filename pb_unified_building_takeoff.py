"""Unified 9-trade residential/building takeoff over locked ordered geometry.

Acknowledges, verifies and measures all nine core building elements directly
from the ordered geometry pipeline without fabricating missing dimensions or
hardcoding any project:
  1. Walls (gross & net m², lengths, heights, opening deductions)
  2. Doors (all types, jamb-authenticated widths, counts & areas)
  3. Windows (widths, heights, sills, glazing types, counts & areas)
  4. Ceilings (flat, raked/pitched, bulkheads, skylights, independent m²)
  5. Floors (raw & finished installation m² by finish, ≥11 mm rule, transitions)
  6. Skirting (net lm per room deducting doorways, wet-area exclusions, mitres)
  7. Architraves (lm per jamb-authenticated door/window using Bryce's jamb rule)
  8. Cabinetry & Joinery (kitchen, island, pantry, vanity, laundry, robes/WIR)
  9. Framing (wall frames, lintels per authenticated opening, roof pitch/trusses;
     reuses pb_carpentry_trade_authority when source stud spacing is printed)
"""
from __future__ import annotations

from collections import Counter
import math
import re
from typing import Any, Mapping, Optional, Sequence

from shapely.geometry import Polygon, box

from pb_carpentry_trade_authority import (
    CarpentryElementSpec,
    calculate_wall_framing_items,
)
from pb_residential_materials_measurements import (
    MIN_FLOORING_EXTENSION_MM,
    compute_independent_residential_measurements,
)
from pb_residential_opening_rules import (
    classify_opening_category,
    measure_opening_with_jamb_rule,
    room_is_at_opening,
)
from pb_shared_native_vector_inventory import page_text

UNIFIED_TAKEOFF_SCHEMA_VERSION = "1.0.0"

_SKIRTING_EXCLUDED_CLASSES = frozenset({
    "wet_area",
    "wc_toilet",
    "garage",
    "outdoor_covered",
    "narrow_residual_unresolved",
    "unresolved_enclosed_space",
})

_CABINETRY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("kitchen_joinery", re.compile(r"\b(?:KITCHEN|KIT|ISLAND|BENCH\s*TOP|OVERHEAD\s+CUPBOARD|FRIDGE\s+SPACE|COOKTOP|OVEN)\b", re.IGNORECASE)),
    ("pantry_shelving", re.compile(r"\b(?:PANTRY|WIP|BUTLER|SHELV(?:ES|ING))\b", re.IGNORECASE)),
    ("bathroom_vanity", re.compile(r"\b(?:VANITY|UNDERMOUNT\s+SINKS?|SHAVING\s+CABINET|MIRROR\s+CABINET|BASIN|BATH|ENS\.?|ENSUITE)\b", re.IGNORECASE)),
    ("laundry_joinery", re.compile(r"\b(?:LAUNDRY|L'DRY|TROUGH|WM\s+SPACE|BROOM)\b", re.IGNORECASE)),
    ("robe_wir_joinery", re.compile(r"\b(?:ROBE|WIR|BIR|LINEN|LIN|HANGING\s+RAIL)\b", re.IGNORECASE)),
)

_STUD_SPACING_RE = re.compile(r"\bSTUDS?\s*(?:@|AT)\s*(450|600)\s*(?:MM)?\s*(?:CRS|CENTRES|CENTERS|CTS)?\b", re.IGNORECASE)
_TRUSS_SPACING_RE = re.compile(r"\bTRUSS(?:ES)?\s*(?:@|AT)\s*(600|900|1200)\s*(?:MM)?\s*(?:CRS|CENTRES|CENTERS|CTS)?\b", re.IGNORECASE)
_BATTEN_SPACING_RE = re.compile(r"\bBATTENS?\s*(?:SPACED\s+AT|@|AT)\s*(450|600|900|1200)\s*(?:MM)?\s*(?:CRS|CENTRES|CENTERS|CTS)?\b", re.IGNORECASE)


def _polygon_from_region(region: Mapping[str, Any]) -> Optional[Polygon]:
    pts = region.get("polygon_pdf_pts")
    if not pts or len(pts) < 3:
        return None
    holes = region.get("interior_hole_rings_pdf_pts") or ()
    poly = Polygon(pts, holes)
    if not poly.is_valid:
        poly = poly.buffer(0)
    if poly.is_empty or poly.geom_type != "Polygon":
        return None
    return poly


def _count_internal_external_corners(poly: Polygon) -> tuple[int, int]:
    """Count internal (convex) and external (reflex/concave) wall corners for skirting mitres."""
    coords = list(poly.exterior.coords)[:-1]
    n = len(coords)
    if n < 3:
        return 0, 0
    signed = sum(
        coords[i][0] * coords[(i + 1) % n][1] - coords[(i + 1) % n][0] * coords[i][1]
        for i in range(n)
    )
    pts = list(reversed(coords)) if signed < 0 else coords
    internal = 0
    external = 0
    for i in range(n):
        p0, p1, p2 = pts[(i - 1) % n], pts[i], pts[(i + 1) % n]
        cross = (p1[0] - p0[0]) * (p2[1] - p1[1]) - (p1[1] - p0[1]) * (p2[0] - p1[0])
        if abs(cross) <= 1e-3:
            continue
        if cross > 0:
            internal += 1
        else:
            external += 1
    return internal, external


def compute_skirting_takeoff(
    regions: Sequence[Mapping[str, Any]],
    openings: Sequence[Mapping[str, Any]],
    *,
    mm_per_pt: Optional[float],
    space_accounting: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Trade 6: Net skirting linear metres per room, deducting doorways and excluding wet/garage rooms."""
    if not isinstance(mm_per_pt, (int, float)) or mm_per_pt <= 0:
        return {
            "acknowledged": False,
            "status": "ABSTAINED_MISSING_SOURCE_EVIDENCE",
            "reason": "authenticated_scale_required",
            "total_net_skirting_lm": None,
            "rooms": [],
        }

    scale_m_per_pt = float(mm_per_pt) / 1000.0
    class_by_id = {
        str(s.get("region_id")): str(s.get("space_class"))
        for s in ((space_accounting or {}).get("spaces") or ())
    }
    op_boxes: list[tuple[str, Mapping[str, Any], Any]] = []
    for op in openings:
        b = op.get("bounds_pdf_pts")
        if isinstance(b, (list, tuple)) and len(b) == 4:
            op_boxes.append((str(op.get("opening_id") or ""), op, box(*b)))

    rows: list[dict[str, Any]] = []
    total_gross_lm = 0.0
    total_deduct_lm = 0.0
    total_net_lm = 0.0
    total_wet_tile_skirting_lm = 0.0
    total_int_corners = 0
    total_ext_corners = 0

    for reg in regions:
        rid = str(reg.get("region_id") or "")
        poly = _polygon_from_region(reg)
        if poly is None:
            continue
        sclass = class_by_id.get(rid, "unresolved_enclosed_space")
        name = str(reg.get("display_name") or rid)
        gross_lm = poly.length * scale_m_per_pt
        deduct_lm = 0.0
        deducted_ids: set[str] = set()
        for oid, op, obox in op_boxes:
            if oid in deducted_ids:
                continue
            cat = classify_opening_category(op)
            if cat == "window":
                continue  # windows sit above skirting height
            if not room_is_at_opening(poly, obox, mm_per_pt):
                continue
            w_mm = op.get("takeoff_width_mm") or op.get("printed_width_mm") or op.get("width_mm") or op.get("geometric_width_mm")
            if isinstance(w_mm, (int, float)) and w_mm > 0:
                deduct_lm += float(w_mm) / 1000.0
                deducted_ids.add(oid)
        net_lm = max(0.0, gross_lm - deduct_lm)

        if sclass in _SKIRTING_EXCLUDED_CLASSES:
            is_wet_tile = sclass in ("wet_area", "wc_toilet")
            if is_wet_tile:
                total_wet_tile_skirting_lm += net_lm
            rows.append({
                "region_id": rid,
                "display_name": name,
                "space_class": sclass,
                "excluded": True,
                "skirting_type": "tile_skirting" if is_wet_tile else "none",
                "exclusion_reason": f"timber_skirting_excluded_for_{sclass}",
                "gross_perimeter_lm": round(gross_lm, 3),
                "doorway_deduction_lm": round(deduct_lm, 3),
                "net_skirting_lm": 0.0,
                "wet_area_tile_skirting_lm": round(net_lm, 3) if is_wet_tile else 0.0,
            })
            continue

        int_c, ext_c = _count_internal_external_corners(poly)
        total_gross_lm += gross_lm
        total_deduct_lm += deduct_lm
        total_net_lm += net_lm
        total_int_corners += int_c
        total_ext_corners += ext_c
        rows.append({
            "region_id": rid,
            "display_name": name,
            "space_class": sclass,
            "excluded": False,
            "skirting_type": "timber_skirting",
            "gross_perimeter_lm": round(gross_lm, 3),
            "doorway_deduction_lm": round(deduct_lm, 3),
            "net_skirting_lm": round(net_lm, 3),
            "wet_area_tile_skirting_lm": 0.0,
            "internal_corners": int_c,
            "external_corners": ext_c,
            "deducted_opening_ids": sorted(deducted_ids),
        })

    return {
        "acknowledged": True,
        "status": "MEASURED" if total_net_lm > 0 else "ABSTAINED_MISSING_SOURCE_EVIDENCE",
        "total_gross_perimeter_lm": round(total_gross_lm, 3),
        "total_doorway_deduction_lm": round(total_deduct_lm, 3),
        "total_net_skirting_lm": round(total_net_lm, 3),
        "total_wet_area_tile_skirting_lm": round(total_wet_tile_skirting_lm, 3),
        "total_internal_corners": total_int_corners,
        "total_external_corners": total_ext_corners,
        "rooms": rows,
    }


def compute_architrave_takeoff(
    openings: Sequence[Mapping[str, Any]],
    *,
    default_head_height_mm: Optional[float] = None,
) -> dict[str, Any]:
    """Trade 7: Architrave linear metres per opening using Bryce's jamb-boundary rule.

    Architrave terminates at the jamb boundary (±1-2 mm ignored). Zero invented
    frame allowances. Internal doors get 2 trimmed sides; exterior doors and
    windows get 1 internal trimmed side; square-set openings and garage doors
    get 0 architraves unless explicitly specified.
    """
    items: list[dict[str, Any]] = []
    total_lm = 0.0
    unresolved = 0

    for op in openings:
        oid = str(op.get("opening_id") or "")
        cat = classify_opening_category(op)
        w_mm = op.get("takeoff_width_mm") or op.get("printed_width_mm") or op.get("width_mm") or op.get("geometric_width_mm")
        h_mm = op.get("opening_height_mm") or op.get("height_mm") or (default_head_height_mm if cat != "window" else None)

        if cat in ("open_passage", "garage_door"):
            items.append({
                "opening_id": oid,
                "opening_category": cat,
                "label": op.get("label"),
                "trimmed_sides": 0,
                "architrave_lm": 0.0,
                "note": "square_set_or_garage_no_standard_architrave",
            })
            continue

        if not (isinstance(w_mm, (int, float)) and w_mm > 0 and isinstance(h_mm, (int, float)) and h_mm > 0):
            unresolved += 1
            items.append({
                "opening_id": oid,
                "opening_category": cat,
                "label": op.get("label"),
                "status": "UNRESOLVED_HEIGHT_OR_WIDTH",
                "architrave_lm": None,
            })
            continue

        wall_loc = str(op.get("wall_location") or "").lower()
        if cat == "window":
            # Full 4-sided internal window architrave (2 jambs + head + sill)
            sides = 1
            per_side_lm = (2.0 * float(h_mm) + 2.0 * float(w_mm)) / 1000.0
            profile = "4_sided_internal_window_architrave"
        elif cat in ("stacker", "corner_stacker", "bifold", "sliding_door") or wall_loc == "external":
            # Exterior door / glazed assembly: 1 internal side (2 jambs + head)
            sides = 1
            per_side_lm = (2.0 * float(h_mm) + float(w_mm)) / 1000.0
            profile = "3_sided_internal_face_external_door_architrave"
        elif cat == "robe_slider":
            # Built-in robe slider: 1 room-facing side (2 jambs + head)
            sides = 1
            per_side_lm = (2.0 * float(h_mm) + float(w_mm)) / 1000.0
            profile = "3_sided_single_face_robe_architrave"
        else:
            # Internal hinged / cavity door: 2 sides (2 jambs + head each side)
            sides = 2
            per_side_lm = (2.0 * float(h_mm) + float(w_mm)) / 1000.0
            profile = "3_sided_both_faces_door_architrave"

        lm = round(per_side_lm * sides, 3)
        total_lm += lm
        items.append({
            "opening_id": oid,
            "opening_category": cat,
            "label": op.get("label"),
            "boundary_reference": "jamb",
            "invented_allowance_mm": 0.0,
            "width_mm": float(w_mm),
            "height_mm": float(h_mm),
            "trimmed_sides": sides,
            "profile": profile,
            "architrave_lm": lm,
        })

    status = "MEASURED" if (total_lm > 0 and unresolved == 0) else ("ACKNOWLEDGED_PARTIAL" if total_lm > 0 else "ABSTAINED_MISSING_SOURCE_EVIDENCE")
    return {
        "acknowledged": len(items) > 0,
        "status": status,
        "boundary_rule": "jamb_boundary_architrave_zero_invented_allowance",
        "total_architrave_lm": round(total_lm, 3),
        "unresolved_opening_count": unresolved,
        "items": items,
    }


def compute_cabinetry_takeoff(
    regions: Sequence[Mapping[str, Any]],
    openings: Sequence[Mapping[str, Any]],
    page_words: Sequence[tuple[Any, ...]],
    *,
    mm_per_pt: Optional[float] = None,
    internal_elevation_cabinetry: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Trade 8: Acknowledge & measure cabinetry/joinery assemblies from genuine source evidence."""
    lines: dict[tuple[Any, Any], list[tuple[Any, ...]]] = {}
    for w in page_words:
        if len(w) >= 8:
            lines.setdefault((w[5], w[6]), []).append(w)

    text_items: list[tuple[str, Any]] = []
    for ws in lines.values():
        ws = sorted(ws, key=lambda x: x[7])
        txt = " ".join(str(w[4]) for w in ws)
        bbox = box(
            min(float(w[0]) for w in ws),
            min(float(w[1]) for w in ws),
            max(float(w[2]) for w in ws),
            max(float(w[3]) for w in ws),
        )
        text_items.append((txt, bbox))

    assemblies: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    seen_room_cat: set[tuple[str, str]] = set()
    scale_m = (float(mm_per_pt) / 1000.0) if (isinstance(mm_per_pt, (int, float)) and mm_per_pt > 0) else None

    for reg in regions:
        rid = str(reg.get("region_id") or "")
        name = str(reg.get("display_name") or "")
        poly = _polygon_from_region(reg)
        if poly is None:
            continue
        room_texts = [name] + [txt for txt, bb in text_items if poly.covers(bb.centroid)]
        for cab_type, pat in _CABINETRY_PATTERNS:
            hits = [t for t in room_texts if pat.search(t)]
            if hits and (rid, cab_type) not in seen_room_cat:
                seen_room_cat.add((rid, cab_type))
                counts[cab_type] += 1
                # Measure robe/linen/pantry frontage length from actual polygon span only for dedicated storage enclosures
                measured_frontage_lm: Optional[float] = None
                if scale_m and cab_type in ("robe_wir_joinery", "pantry_shelving") and poly.area * scale_m * scale_m <= 8.0:
                    x0, y0, x1, y1 = poly.bounds
                    measured_frontage_lm = round(max(x1 - x0, y1 - y0) * scale_m, 3)
                assemblies.append({
                    "region_id": rid,
                    "room_name": name,
                    "cabinetry_type": cab_type,
                    "evidence_text": hits[:4],
                    "measured_frontage_lm": measured_frontage_lm,
                    "bench_length_requires_internal_elevation_dimensions": measured_frontage_lm is None,
                })

    # Also measure robe-slider opening frontages directly from authenticated openings
    robe_frontage_lm = 0.0
    for op in openings:
        if classify_opening_category(op) == "robe_slider":
            w_mm = op.get("takeoff_width_mm") or op.get("geometric_width_mm")
            if isinstance(w_mm, (int, float)) and w_mm > 0:
                robe_frontage_lm += float(w_mm) / 1000.0

    measured_total_lm = round(
        sum(a["measured_frontage_lm"] for a in assemblies if isinstance(a.get("measured_frontage_lm"), (int, float))),
        3,
    )
    elev_obs = (internal_elevation_cabinetry or {}).get("observation_count", 0)
    return {
        "acknowledged": len(assemblies) > 0,
        "status": "MEASURED" if (assemblies and measured_total_lm > 0 and elev_obs > 0) else ("ACKNOWLEDGED_PARTIAL" if assemblies else "ABSTAINED_MISSING_SOURCE_EVIDENCE"),
        "assembly_count": len(assemblies),
        "counts_by_type": dict(sorted(counts.items())),
        "measured_storage_frontage_lm": measured_total_lm,
        "robe_slider_opening_lm": round(robe_frontage_lm, 3),
        "internal_elevation_observation_count": elev_obs,
        "assemblies": assemblies,
    }


def compute_framing_takeoff(
    regions: Sequence[Mapping[str, Any]],
    openings: Sequence[Mapping[str, Any]],
    *,
    mm_per_pt: Optional[float],
    wall_height_mm: Optional[float],
    dominant_pitch_degrees: Optional[float] = None,
    page_words: Sequence[tuple[Any, ...]] = (),
    companion_framing_specs: Optional[Mapping[str, Any]] = None,
    exact_exterior_wall_run_lm: Optional[float] = None,
    exact_internal_wall_run_lm: Optional[float] = None,
    outer_wall_unread: bool = False,
) -> dict[str, Any]:
    """Trade 9: Wall framing, wall plates, opening lintels & roof framing evidence."""
    if not isinstance(mm_per_pt, (int, float)) or mm_per_pt <= 0:
        return {
            "acknowledged": False,
            "status": "ABSTAINED_MISSING_SOURCE_EVIDENCE",
            "reason": "authenticated_scale_required",
        }

    scale_m = float(mm_per_pt) / 1000.0
    specs = companion_framing_specs or {}
    # Detect explicit stud/truss/batten spacing from floor plan + companion sheets (never invent 450/600/900 mm!)
    full_text = " ".join(str(w[4]) for w in page_words if len(w) >= 5)
    stud_m = _STUD_SPACING_RE.search(full_text)
    truss_m = _TRUSS_SPACING_RE.search(full_text)
    batten_m = _BATTEN_SPACING_RE.search(full_text)
    stud_spacing_mm = int(stud_m.group(1)) if stud_m else int(specs.get("stud_spacing_mm") or 0)
    truss_spacing_mm = (int(truss_m.group(1)) if truss_m else specs.get("truss_spacing_mm"))
    batten_spacing_mm = (int(batten_m.group(1)) if batten_m else specs.get("batten_spacing_mm"))

    # Compute exact structural wall frame run (external + internal partitions without double counting)
    total_room_perim_m = 0.0
    total_footprint_m2 = 0.0
    all_x: list[float] = []
    all_y: list[float] = []
    for reg in regions:
        poly = _polygon_from_region(reg)
        if poly is not None:
            total_room_perim_m += poly.length * scale_m
            total_footprint_m2 += poly.area * scale_m * scale_m
            bx0, by0, bx1, by1 = poly.bounds
            all_x.extend([bx0 * scale_m, bx1 * scale_m])
            all_y.extend([by0 * scale_m, by1 * scale_m])

    if exact_exterior_wall_run_lm is not None and exact_internal_wall_run_lm is not None:
        ext_run_m = round(float(exact_exterior_wall_run_lm), 3)
        int_run_m = round(float(exact_internal_wall_run_lm), 3)
        wall_run_m = round(ext_run_m + int_run_m, 3)
        wall_run_basis = "exact_envelope_and_shared_partition_geometry"
    elif outer_wall_unread:
        ext_run_m = int_run_m = None
        wall_run_m = 0.0
        wall_run_basis = "outer_wall_line_not_traced"
    else:
        ext_run_m = None
        int_run_m = None
        wall_run_m = round(total_room_perim_m * 0.55, 2) if total_room_perim_m > 0 else 0.0
        wall_run_basis = "perimeter_fallback"

    # Standard timber wall plates: 1 bottom plate + 2 top plates = 3 × wall frame linear run
    bottom_plate_lm = round(wall_run_m, 3)
    double_top_plate_lm = round(wall_run_m * 2.0, 3)
    total_wall_plates_lm = round(wall_run_m * 3.0, 3)

    # Opening lintel schedule: clear span + 150 mm bearing each end (300 mm total) = order length
    lintels: list[dict[str, Any]] = []
    total_lintel_lm = 0.0
    total_lintel_order_lm = 0.0
    for op in openings:
        w_mm = op.get("takeoff_width_mm") or op.get("printed_width_mm") or op.get("width_mm") or op.get("geometric_width_mm")
        if isinstance(w_mm, (int, float)) and w_mm > 0:
            span_m = round(float(w_mm) / 1000.0, 3)
            order_m = round(span_m + 0.30, 3)
            total_lintel_lm += span_m
            total_lintel_order_lm += order_m
            lintels.append({
                "opening_id": op.get("opening_id"),
                "opening_category": classify_opening_category(op),
                "wall_location": op.get("wall_location"),
                "label": op.get("label"),
                "clear_span_lm": span_m,
                "order_length_lm": order_m,
            })

    # Roof framing: sloped roof area + truss count when truss_spacing_mm is documented on sheets
    sloped_roof_m2: Optional[float] = None
    if total_footprint_m2 > 0 and isinstance(dominant_pitch_degrees, (int, float)) and 0 < dominant_pitch_degrees < 65:
        sloped_roof_m2 = round(total_footprint_m2 / math.cos(math.radians(float(dominant_pitch_degrees))), 3)

    estimated_truss_count: Optional[int] = None
    if truss_spacing_mm and all_x and all_y:
        building_length_m = max(max(all_x) - min(all_x), max(all_y) - min(all_y))
        if building_length_m > 0:
            estimated_truss_count = int(math.floor(building_length_m / (float(truss_spacing_mm) / 1000.0))) + 1

    # Reuse pb_carpentry_trade_authority when both wall height and explicit stud spacing are authenticated
    carpentry_items: list[dict[str, Any]] = []
    wall_h_m = (float(wall_height_mm) / 1000.0) if (isinstance(wall_height_mm, (int, float)) and wall_height_mm > 0) else None
    if wall_h_m and wall_run_m > 0 and stud_spacing_mm > 0:
        spec = CarpentryElementSpec(
            element_type="wall_frame",
            element_id="RESIDENTIAL_WALL_FRAME_SUMMARY",
            description="Authenticated residential timber wall framing",
            length_m=wall_run_m,
            height_m=wall_h_m,
            stud_spacing_mm=stud_spacing_mm,
        )
        for item in calculate_wall_framing_items(spec):
            carpentry_items.append({
                "element": item.element,
                "quantity": round(item.quantity, 2),
                "unit": item.unit,
                "confidence": item.confidence,
                "notes": item.notes,
            })

    return {
        "acknowledged": total_room_perim_m > 0 or len(lintels) > 0,
        "status": "MEASURED" if (wall_h_m and stud_spacing_mm > 0) else "ACKNOWLEDGED_PARTIAL",
        "source_stud_spacing_mm": stud_spacing_mm if stud_spacing_mm > 0 else None,
        "source_truss_spacing_mm": truss_spacing_mm,
        "source_batten_spacing_mm": batten_spacing_mm,
        "wind_class": specs.get("wind_class"),
        "timber_frame_sizes_mm": specs.get("timber_frame_sizes_mm", []),
        "timber_grades": specs.get("timber_grades", []),
        "stud_spacing_note": (
            f"authenticated_source_spacing_{stud_spacing_mm}mm"
            if stud_spacing_mm > 0
            else "stud_spacing_not_printed_on_sheets_no_450_or_600_invented"
        ),
        "wall_height_mm": wall_height_mm,
        "wall_run_basis": wall_run_basis,
        "exterior_wall_frame_run_lm": ext_run_m,
        "internal_wall_frame_run_lm": int_run_m,
        "estimated_wall_frame_run_lm": wall_run_m if not outer_wall_unread else None,
        "bottom_plate_lm": bottom_plate_lm if not outer_wall_unread else None,
        "double_top_plate_lm": double_top_plate_lm if not outer_wall_unread else None,
        "total_wall_plates_lm": total_wall_plates_lm if not outer_wall_unread else None,
        "lintel_count": len(lintels),
        "total_lintel_clear_span_lm": round(total_lintel_lm, 3),
        "total_lintel_order_length_lm": round(total_lintel_order_lm, 3),
        "lintels": lintels,
        "roof_pitch_degrees": dominant_pitch_degrees,
        "building_footprint_m2": round(total_footprint_m2, 3),
        "sloped_roof_framing_area_m2": sloped_roof_m2,
        "estimated_truss_count": estimated_truss_count,
        "carpentry_authority_items": carpentry_items,
    }


def build_unified_nine_trade_takeoff(
    *,
    regions: Sequence[Mapping[str, Any]],
    openings: Sequence[Mapping[str, Any]],
    rejected_openings: Sequence[Mapping[str, Any]] = (),
    mm_per_pt: Optional[float],
    wall_height_mm: Optional[float],
    joinery_head_height_mm: Optional[float],
    dominant_pitch_degrees: Optional[float] = None,
    page_words: Sequence[tuple[Any, ...]] = (),
    space_accounting: Optional[Mapping[str, Any]] = None,
    ceiling_features: Optional[Mapping[str, Any]] = None,
    wall_finishes: Optional[Mapping[str, Any]] = None,
    internal_elevation_cabinetry: Optional[Mapping[str, Any]] = None,
    companion_framing_specs: Optional[Mapping[str, Any]] = None,
    figured_room_matches: Optional[Mapping[str, Mapping[str, Any]]] = None,
    exterior_wall_envelope: Mapping[str, Any] | None = None,
    source_sha256: str = "residential-source",
) -> dict[str, Any]:
    """Assemble the complete 9-trade building takeoff ledger from locked ordered geometry."""
    from pb_residential_materials_measurements import DEFAULT_PLASTERBOARD_ALLOWANCE_MM, read_dimension_face_basis
    face_basis = read_dimension_face_basis(page_words)
    to_frame = face_basis["basis"] == "wall_frame"
    bound_openings = [
        measure_opening_with_jamb_rule(
            {
                **op,
                "width_mm": op.get("width_mm") or op.get("printed_width_mm") or op.get("takeoff_width_mm"),
                "height_mm": op.get("height_mm") or op.get("opening_height_mm"),
            },
            mm_per_pt=mm_per_pt,
            default_head_height_mm=joinery_head_height_mm,
            wall_height_mm=wall_height_mm,
        ).to_dict()
        for op in openings
    ]
    base_meas = compute_independent_residential_measurements(
        regions,
        bound_openings,
        mm_per_pt=mm_per_pt,
        wall_height_mm=wall_height_mm,
        page_words=page_words,
        dominant_pitch_degrees=dominant_pitch_degrees,
        plasterboard_allowance_mm=DEFAULT_PLASTERBOARD_ALLOWANCE_MM if to_frame else 0.0,
        apply_plasterboard_allowance=to_frame,
        figured_sizes_run_to_frame=to_frame,
        apply_flooring_extension=True,
        flooring_extension_mm=MIN_FLOORING_EXTENSION_MM,
        apply_doorway_extensions=True,
        require_explicit_ceiling_profile=False,
        figured_room_matches=figured_room_matches,
        exterior_wall_envelope=exterior_wall_envelope,
        source_sha256=source_sha256,
    )

    doors = [o for o in bound_openings if classify_opening_category(o) not in ("window", "open_passage")]
    windows = [o for o in bound_openings if classify_opening_category(o) == "window"]

    # skirting runs round the open-plan room once, not again round each zone inside it
    from pb_residential_materials_measurements import zones_inside_their_parent
    inside_parent = zones_inside_their_parent(regions, figured_room_matches)
    skirting = compute_skirting_takeoff([r for r in regions if str(r.get("region_id") or "") not in inside_parent], bound_openings, mm_per_pt=mm_per_pt, space_accounting=space_accounting)
    architraves = compute_architrave_takeoff(bound_openings, default_head_height_mm=joinery_head_height_mm)
    cabinetry = compute_cabinetry_takeoff(
        regions,
        bound_openings,
        page_words,
        mm_per_pt=mm_per_pt,
        internal_elevation_cabinetry=internal_elevation_cabinetry,
    )
    wall_m = base_meas.get("wall_measurements") or {}
    framing = compute_framing_takeoff(
        regions, bound_openings,
        mm_per_pt=mm_per_pt,
        wall_height_mm=wall_height_mm,
        dominant_pitch_degrees=dominant_pitch_degrees,
        page_words=page_words,
        companion_framing_specs=companion_framing_specs,
        exact_exterior_wall_run_lm=wall_m.get("exterior_perimeter_m"),
        exact_internal_wall_run_lm=wall_m.get("internal_wall_frame_run_lm"),
        outer_wall_unread=wall_m.get("exterior_perimeter_basis") == "outer_wall_line_not_traced",
    )

    door_area_m2 = round(sum(float(d.get("opening_area_m2") or 0.0) for d in doors), 3)
    win_area_m2 = round(sum(float(w.get("opening_area_m2") or 0.0) for w in windows), 3)
    floor_total_m2 = round(
        sum(
            float(r.get("finished_installation_area_m2") or 0.0)
            for r in base_meas.get("floor_measurements") or ()
            if not r.get("included_in_parent_figured_region_id")
        ),
        3,
    )

    ledger = [
        {
            "trade": "1_walls",
            "acknowledged": len(regions) > 0,
            "status": "MEASURED" if wall_m.get("status") == "COMPUTED" else "ABSTAINED_MISSING_SOURCE_EVIDENCE",
            "primary_quantity": wall_m.get("total_net_wall_area_m2"),
            "gross_quantity": wall_m.get("total_gross_wall_area_m2"),
            "external_net_quantity": wall_m.get("external_wall_net_area_m2"),
            "external_gross_quantity": wall_m.get("external_wall_gross_area_m2"),
            "unit": "m²",
            "notes": (
                f"internal_net={wall_m.get('total_net_wall_area_m2')} m² "
                f"(dry={wall_m.get('internal_dry_plasterboard_net_m2')}, wet={wall_m.get('internal_wet_area_net_m2')}, garage={wall_m.get('internal_garage_net_m2')}), "
                f"external_facade_net={wall_m.get('external_wall_net_area_m2')} m² (gross={wall_m.get('external_wall_gross_area_m2')}), "
                f"deducted={wall_m.get('total_opening_deduction_m2')} m², wall_above_head={wall_m.get('total_preserved_wall_above_head_m2')} m²"
            ),
        },
        {
            "trade": "2_doors",
            "acknowledged": len(doors) > 0,
            "status": "MEASURED" if doors else "ABSTAINED_MISSING_SOURCE_EVIDENCE",
            "primary_quantity": len(doors),
            "area_m2": door_area_m2,
            "unit": "No.",
            "notes": f"categories={dict(sorted(Counter(classify_opening_category(d) for d in doors).items()))}",
        },
        {
            "trade": "3_windows",
            "acknowledged": len(windows) > 0,
            "status": "MEASURED" if windows else "ABSTAINED_MISSING_SOURCE_EVIDENCE",
            "primary_quantity": len(windows),
            "area_m2": win_area_m2,
            "unit": "No.",
            "notes": f"glazing={dict(sorted(Counter(w.get('glazing_type') or 'unspecified' for w in windows).items()))}",
        },
        {
            "trade": "4_ceilings",
            "acknowledged": len(base_meas.get("ceiling_measurements") or ()) > 0,
            "status": "MEASURED" if base_meas.get("total_ceiling_area_m2") is not None else "ACKNOWLEDGED_PARTIAL",
            "primary_quantity": base_meas.get("total_ceiling_area_m2"),
            "unit": "m²",
            "notes": f"features={(ceiling_features or {}).get('feature_counts', {})}, pitch={dominant_pitch_degrees}",
        },
        {
            "trade": "5_floors",
            "acknowledged": len(base_meas.get("floor_measurements") or ()) > 0,
            "status": "MEASURED" if floor_total_m2 > 0 else "ABSTAINED_MISSING_SOURCE_EVIDENCE",
            "primary_quantity": floor_total_m2,
            "unit": "m²",
            "notes": f"by_finish={base_meas.get('floor_totals_by_finish_m2', {})}, transitions={len(base_meas.get('doorway_finish_transitions') or ())}",
        },
        {
            "trade": "6_skirting",
            "acknowledged": skirting["acknowledged"],
            "status": skirting["status"],
            "primary_quantity": skirting.get("total_net_skirting_lm"),
            "wet_area_tile_skirting_lm": skirting.get("total_wet_area_tile_skirting_lm"),
            "unit": "lm",
            "notes": f"timber={skirting.get('total_net_skirting_lm')} lm, wet_tile_skirting={skirting.get('total_wet_area_tile_skirting_lm')} lm, deducted_doorways={skirting.get('total_doorway_deduction_lm')} lm, corners={skirting.get('total_internal_corners')}/{skirting.get('total_external_corners')}",
        },
        {
            "trade": "7_architraves",
            "acknowledged": architraves["acknowledged"],
            "status": architraves["status"],
            "primary_quantity": architraves.get("total_architrave_lm"),
            "unit": "lm",
            "notes": f"unresolved_openings={architraves.get('unresolved_opening_count')}, rule=jamb_boundary",
        },
        {
            "trade": "8_cabinetry",
            "acknowledged": cabinetry["acknowledged"],
            "status": cabinetry["status"],
            "primary_quantity": cabinetry.get("assembly_count"),
            "measured_frontage_lm": cabinetry.get("measured_storage_frontage_lm"),
            "unit": "No.",
            "notes": f"types={cabinetry.get('counts_by_type', {})}, robe_sliders={cabinetry.get('robe_slider_opening_lm')} lm",
        },
        {
            "trade": "9_framing",
            "acknowledged": framing["acknowledged"],
            "status": framing["status"],
            "primary_quantity": framing.get("total_lintel_clear_span_lm"),
            "wall_frame_run_lm": framing.get("estimated_wall_frame_run_lm"),
            "wall_plates_lm": framing.get("total_wall_plates_lm"),
            "unit": "lm",
            "notes": (
                f"wall_run={framing.get('estimated_wall_frame_run_lm')} lm "
                f"(ext={framing.get('exterior_wall_frame_run_lm')}, int={framing.get('internal_wall_frame_run_lm')}), "
                f"plates={framing.get('total_wall_plates_lm')} lm, lintels={framing.get('lintel_count')} ({framing.get('total_lintel_order_length_lm')} lm order), "
                f"truss_spacing={framing.get('source_truss_spacing_mm')}, trusses={framing.get('estimated_truss_count')}, "
                f"stud_spacing={framing.get('source_stud_spacing_mm')}, wind={framing.get('wind_class')}, pitch={dominant_pitch_degrees}"
            ),
        },
    ]

    return {
        "schema_version": UNIFIED_TAKEOFF_SCHEMA_VERSION,
        "trades_acknowledged_count": sum(1 for row in ledger if row["acknowledged"]),
        "total_trades": 9,
        "trade_ledger": ledger,
        "openings": bound_openings,
        "dimension_face_basis": face_basis,
        "measurements": base_meas,
        "skirting": skirting,
        "architraves": architraves,
        "cabinetry": cabinetry,
        "framing": framing,
        "rejected_opening_count": len(rejected_openings),
        "quantity_authorized": False,
        "commercial_publishable": False,
    }


import csv
import io
from pathlib import Path
import fitz
import pb_takeoff_row_contract as takeoff_contract

_TIMBER_SIZE_RE = re.compile(r"\b(70|90|140|190|240)\s*[xX×]\s*(35|45)\b")
_TIMBER_GRADE_RE = re.compile(r"\b(MGP\s*10|MGP\s*12|F7|F17|LVL)\b", re.IGNORECASE)
_WIND_CLASS_RE = re.compile(
    r"\b(?:WIND\s+(?:CLASS(?:IFICATION)?|RATING)\s*[:=-]?\s*([NC][1-4])|([NC][1-4])\s*[-–]?\s*BRACING\s+SCHEDULE)\b",
    re.IGNORECASE,
)


def extract_cabinetry_from_internal_elevations(
    pdf_path: str | Path,
    *,
    page_indices: Optional[Sequence[int]] = None,
) -> dict[str, Any]:
    """T24: extract genuine cabinetry & joinery notes from internal elevation/detail sheets."""
    observations: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    with fitz.open(pdf_path) as doc:
        indices = list(page_indices) if page_indices is not None else []
        for idx in indices:
            if not (0 <= idx < len(doc)):
                continue
            for raw in (page_text(doc[idx], "text") or "").splitlines():
                line = " ".join(raw.strip().split())
                if not line:
                    continue
                for cab_type, pat in _CABINETRY_PATTERNS:
                    if pat.search(line):
                        counts[cab_type] += 1
                        observations.append({
                            "page_index": idx,
                            "cabinetry_type": cab_type,
                            "source_text": line,
                        })
                        break
    return {
        "counts_by_type": dict(sorted(counts.items())),
        "observation_count": len(observations),
        "observations": observations[:60],
    }


def extract_framing_specs_from_sheets(
    pdf_path: str | Path,
    *,
    page_indices: Optional[Sequence[int]] = None,
) -> dict[str, Any]:
    """T25: extract genuine stud/truss spacing, timber frame sizes, grades & wind class."""
    studs: Counter[int] = Counter()
    trusses: Counter[int] = Counter()
    battens: Counter[int] = Counter()
    sizes: Counter[str] = Counter()
    grades: Counter[str] = Counter()
    winds: Counter[str] = Counter()

    with fitz.open(pdf_path) as doc:
        indices = list(page_indices) if page_indices is not None else []
        for idx in indices:
            if not (0 <= idx < len(doc)):
                continue
            txt = page_text(doc[idx], "text") or ""
            for m in _STUD_SPACING_RE.finditer(txt):
                studs[int(m.group(1))] += 1
            for m in _TRUSS_SPACING_RE.finditer(txt):
                trusses[int(m.group(1))] += 1
            for m in _BATTEN_SPACING_RE.finditer(txt):
                battens[int(m.group(1))] += 1
            for m in _TIMBER_SIZE_RE.finditer(txt):
                sizes[f"{m.group(1)}x{m.group(2)}"] += 1
            for m in _TIMBER_GRADE_RE.finditer(txt):
                grades[re.sub(r"\s+", "", m.group(1).upper())] += 1
            for m in _WIND_CLASS_RE.finditer(txt):
                wc = (m.group(1) or m.group(2) or "").upper()
                if wc:
                    winds[wc] += 1

    return {
        "stud_spacing_mm": studs.most_common(1)[0][0] if studs else None,
        "truss_spacing_mm": trusses.most_common(1)[0][0] if trusses else None,
        "batten_spacing_mm": battens.most_common(1)[0][0] if battens else None,
        "timber_frame_sizes_mm": [k for k, _ in sizes.most_common(5)],
        "timber_grades": [k for k, _ in grades.most_common(5)],
        "wind_class": winds.most_common(1)[0][0] if winds else None,
    }


def emit_canonical_takeoff_rows(
    nine_trade_takeoff: Mapping[str, Any],
    *,
    workspace_id: int = 0,
    now_stamp: str = "2026-12-17T00:00:00Z",
    source_page: str = "Floor Plan",
) -> list[dict[str, Any]]:
    """T27: emit canonical 21-field pb_takeoff_row_contract provisional rows for all 9 trades."""
    rows: list[dict[str, Any]] = []
    for entry in nine_trade_takeoff.get("trade_ledger") or ():
        qty = entry.get("primary_quantity")
        if not isinstance(qty, (int, float)) or qty <= 0:
            continue
        unit = str(entry.get("unit") or "item")
        if unit not in takeoff_contract.TAKEOFF_UNITS:
            unit = "item"
        trade_name = str(entry.get("trade") or "trade")
        rows.append({
            "workspace_id": int(workspace_id),
            "section": "Unified 9-Trade Takeoff",
            "element": trade_name,
            "location": "Whole Building (Ordered Geometry Review)",
            "substrate": "Source Documented",
            "finish_system": str(entry.get("status") or "PROVISIONAL"),
            "quantity": round(float(qty), 2),
            "unit": unit,
            "quantity_status": "Estimated",
            "source_page": str(source_page),
            "source_reference": "pb_unified_building_takeoff (CANDIDATE_ONLY)",
            "inclusion_status": "PROVISIONAL",
            "coats": 1,
            "coverage_m2_per_litre": 0.0,
            "productivity_m2_per_hour": 0.0,
            "rate_per_unit": 0.0,
            "confidence": "Provisional",
            "notes": str(entry.get("notes") or ""),
            "row_role": "candidate_review",
            "created_at": str(now_stamp),
            "updated_at": str(now_stamp),
        })
    return rows


def export_nine_trade_boq_csv(nine_trade_takeoff: Mapping[str, Any]) -> str:
    """T30: export the 9-trade Bill of Quantities ledger + detailed trade breakdown to clean CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Trade", "Acknowledged", "Status", "Primary Quantity", "Unit", "Notes", "Authorised"])
    for row in nine_trade_takeoff.get("trade_ledger") or ():
        writer.writerow([
            row.get("trade", ""),
            "YES" if row.get("acknowledged") else "NO",
            row.get("status", ""),
            "" if row.get("primary_quantity") is None else row.get("primary_quantity"),
            row.get("unit", ""),
            row.get("notes", ""),
            "NO (Review Only)",
        ])
    # Detailed sub-lines for purchasing & trade breakdown
    wall_m = (nine_trade_takeoff.get("measurements") or {}).get("wall_measurements") or {}
    if wall_m.get("external_wall_net_area_m2") is not None:
        writer.writerow(["1a_external_facade_walls_net", "YES", "MEASURED", wall_m["external_wall_net_area_m2"], "m²", f"gross={wall_m.get('external_wall_gross_area_m2')} m², ext_perim={wall_m.get('exterior_perimeter_m')} m", "NO (Review Only)"])
    if wall_m.get("internal_dry_plasterboard_net_m2") is not None:
        writer.writerow(["1b_internal_dry_plasterboard_walls_net", "YES", "MEASURED", wall_m["internal_dry_plasterboard_net_m2"], "m²", "dry rooms internal faces", "NO (Review Only)"])
    if wall_m.get("internal_wet_area_net_m2") is not None:
        writer.writerow(["1c_internal_wet_area_walls_net", "YES", "MEASURED", wall_m["internal_wet_area_net_m2"], "m²", "bath/ensuite/laundry/WC internal faces", "NO (Review Only)"])
    sk = nine_trade_takeoff.get("skirting") or {}
    if sk.get("total_wet_area_tile_skirting_lm"):
        writer.writerow(["6b_wet_area_tile_skirting", "YES", "MEASURED", sk["total_wet_area_tile_skirting_lm"], "lm", "wet rooms perimeter minus doorways", "NO (Review Only)"])
    fr = nine_trade_takeoff.get("framing") or {}
    if fr.get("total_wall_plates_lm"):
        writer.writerow(["9b_wall_plates_bottom_and_double_top", "YES", "MEASURED", fr["total_wall_plates_lm"], "lm", f"1x bottom ({fr.get('bottom_plate_lm')} lm) + 2x top ({fr.get('double_top_plate_lm')} lm)", "NO (Review Only)"])
    if fr.get("total_lintel_order_length_lm"):
        writer.writerow(["9c_lintels_order_length_incl_150mm_bearing", "YES", "MEASURED", fr["total_lintel_order_length_lm"], "lm", f"{fr.get('lintel_count')} openings (+300 mm bearing per opening)", "NO (Review Only)"])
    if fr.get("estimated_truss_count"):
        writer.writerow(["9d_roof_trusses_at_documented_centres", "YES", "MEASURED", fr["estimated_truss_count"], "No.", f"truss_spacing={fr.get('source_truss_spacing_mm')} mm, sloped_roof={fr.get('sloped_roof_framing_area_m2')} m²", "NO (Review Only)"])
    rext = nine_trade_takeoff.get("roof_and_exterior") or {}
    rd = rext.get("roof_and_drainage") or {}
    if rd.get("secondary_patio_roof_sheeting_area_m2"):
        writer.writerow(["10b_patio_alfresco_porch_roof_sheeting", "YES", "MEASURED", rd["secondary_patio_roof_sheeting_area_m2"], "m²", f"zones={rd.get('outdoor_covered_zones_m2')}, secondary_pitch={rd.get('secondary_pitches_degrees')}", "NO (Review Only)"])
    if rd.get("eaves_soffit_area_m2"):
        writer.writerow(["10c_eaves_soffit_lining", "YES", "MEASURED", rd["eaves_soffit_area_m2"], "m²", f"overhang={rd.get('eave_overhang_mm')} mm, spec={rd.get('eaves_soffit_lining_spec')}", "NO (Review Only)"])
    if rd.get("external_soffit_beading_lm"):
        writer.writerow(["10c2_external_soffit_timber_beading", "YES", "MEASURED", rd["external_soffit_beading_lm"], "lm", f"spec={rd.get('external_soffit_beading_spec')}", "NO (Review Only)"])
    if rd.get("fascia_lm"):
        writer.writerow(["10d_fascia", "YES", "MEASURED", rd["fascia_lm"], "lm", f"spec={rd.get('fascia_and_gutter_spec')}", "NO (Review Only)"])
    if rd.get("gutter_lm"):
        writer.writerow(["10e_eaves_gutters", "YES", "MEASURED", rd["gutter_lm"], "lm", f"spec={rd.get('fascia_and_gutter_spec')}", "NO (Review Only)"])
    if rd.get("downpipe_count"):
        writer.writerow(["10f_downpipes", "YES", "MEASURED", rd["downpipe_count"], "No.", f"total_drop={rd.get('total_downpipe_drop_lm')} lm (source page {rd.get('downpipe_source_page')})", "NO (Review Only)"])
    gables = rd.get("gables") or {}
    if gables:
        writer.writerow(["10g_gables_separate_from_roof", "YES", gables.get("status", ""), "" if gables.get("gable_wall_area_m2") is None else gables.get("gable_wall_area_m2"), "m²", "kept strictly separate from roof sheeting", "NO (Review Only)"])
    cj = rext.get("ceiling_wall_junctions") or {}
    if cj.get("square_set_lm"):
        writer.writerow(["12a_ceiling_junction_square_set", "YES", "MEASURED", cj["square_set_lm"], "lm", f"rooms={cj.get('square_set_target_rooms_detected')}", "NO (Review Only)"])
    if cj.get("shadowline_lm"):
        writer.writerow(["12b_ceiling_junction_shadowline", "YES", "MEASURED", cj["shadowline_lm"], "lm", "P50/shadowline perimeter", "NO (Review Only)"])
    if cj.get("cornice_lm"):
        writer.writerow(["12c_ceiling_junction_cornice", "YES", "MEASURED", cj["cornice_lm"], "lm", f"style={cj.get('primary_cornice_style')}", "NO (Review Only)"])
    ct = nine_trade_takeoff.get("complete_trades") or {}
    wt_sp = ct.get("wall_tiling_and_painting_split") or {}
    if wt_sp.get("internal_wall_tiling_m2"):
        writer.writerow(["1d_internal_wall_tiling_zero_overlap", "YES", wt_sp.get("wall_tiling_status") or "MEASURED", wt_sp["internal_wall_tiling_m2"], "m²", f"basis={wt_sp.get('wall_tiling_basis')}", "NO (Review Only)"])
    if wt_sp.get("total_internal_wall_painting_m2"):
        writer.writerow(["1e_internal_wall_painting_net_excl_tiles", "YES", "MEASURED", wt_sp["total_internal_wall_painting_m2"], "m²", f"dry={wt_sp.get('internal_dry_wall_painting_m2')}, wet_untiled={wt_sp.get('internal_wet_wall_painting_m2')}, garage={wt_sp.get('internal_garage_wall_painting_m2')}", "NO (Review Only)"])
    cab_d = ct.get("detailed_cabinetry") or {}
    if cab_d.get("estimated_benchtop_area_m2"):
        writer.writerow(["8b_cabinetry_benchtops_and_joinery_run", "YES", "MEASURED", cab_d["estimated_benchtop_area_m2"], "m²", f"total_run={cab_d.get('total_joinery_linear_m')} lm (kit={cab_d.get('kitchen_cabinetry_run_lm')}, ldry={cab_d.get('laundry_cabinetry_run_lm')}, vanity={cab_d.get('vanity_run_lm')}, storage={cab_d.get('storage_robe_pantry_run_lm')})", "NO (Review Only)"])
    bs = ct.get("bracing_and_steel") or {}
    if bs.get("estimated_stud_count"):
        writer.writerow(["9e_wall_studs_and_noggings", "YES", "MEASURED", bs["estimated_stud_count"], "No.", f"spacing={bs.get('effective_stud_spacing_mm')} mm ({bs.get('stud_spacing_source')}), noggings={bs.get('nogging_run_lm')} lm", "NO (Review Only)"])
    return buf.getvalue()


def build_discrepancy_review_checklist(evidence: Mapping[str, Any]) -> dict[str, Any]:
    """T31: consolidate every unresolved opening, space, hash and missing spec into one checklist."""
    items: list[dict[str, Any]] = []
    oa = evidence.get("opening_completeness_audit") or {}
    for rej in oa.get("rejected_candidates") or ():
        if rej.get("classification") == "non_opening_numeric_annotation":
            continue
        items.append({"category": "rejected_opening_candidate", "detail": f"{rej.get('label')} ({rej.get('reason')})"})
    for op in oa.get("openings") or ():
        if op.get("width_reconciliation_status") == "DISCREPANCY_REVIEW":
            items.append({"category": "opening_width_discrepancy", "detail": f"{op.get('opening_id')} {op.get('label')} delta={op.get('printed_vs_geometric_delta_mm')}mm"})
    drawn = evidence.get("drawn_opening_audit") or {}
    for row in drawn.get("printed_tags_exceed_openings") or ():
        items.append({"category": "tagged_openings_not_read", "detail": f"the plan prints {row['tags_printed']} {row['kind']} tags ({', '.join(row['tags'])}) but only {row['openings_read']} {row['kind']} openings were read; add the missing ones before using wall areas"})
    if drawn.get("sliding_panels_without_a_name"):
        rows = drawn["sliding_panels_without_a_name"]
        items.append({"category": "sliding_panels_without_a_name", "detail": f"{len(rows)} sets of sliding panels have nothing printed to say whether they are a door, robe or window ({', '.join(str(round(r['gap_width_mm'])) for r in rows)} mm wide); name them before using wall areas"})
    if drawn.get("abstained_arcs"):
        items.append({"category": "door_swings_without_a_doorway", "detail": f"{len(drawn['abstained_arcs'])} of {drawn.get('swing_arc_count')} drawn door swings could not be tied to one doorway"})
    walls = ((evidence.get("unified_nine_trade_takeoff") or {}).get("measurements") or {}).get("wall_measurements") or {}
    if walls.get("exterior_perimeter_basis") == "outer_wall_line_not_traced":
        items.append({"category": "outer_wall_line_not_traced", "detail": "the outer wall line did not close, so outside walls, wall framing, slab edge, roof, eaves, fascia and gutters are not measured; trace it or enter the lengths"})
    merged = ((evidence.get("complete_trades") or {}).get("waterproofing") or {}).get("unresolved_wet_rooms") or ()
    if merged:
        items.append({"category": "wet_room_joined_to_dry_rooms", "detail": f"{', '.join(merged)} traced as one space, so the wet part's waterproofing is not measured; split the room or enter it"})
    tiling = (evidence.get("complete_trades") or {}).get("wall_tiling_and_painting_split") or {}
    if tiling.get("wall_tiling_status") == "ASSUMED_EXTENT_NEEDS_REVIEW":
        items.append({"category": "wall_tiling_extent_not_drawn", "detail": f"the plans mention wall tiles but do not draw which walls carry them; {tiling.get('internal_wall_tiling_m2')} m2 is an assumption, so confirm or enter the wall tiling"})
    sp = evidence.get("space_accounting") or {}
    if sp.get("unresolved_region_count", 0) > 0:
        items.append({"category": "unresolved_enclosed_spaces", "detail": f"{sp['unresolved_region_count']} unlabelled/narrow regions retained for review"})
    for name in sp.get("printed_spaces_without_region") or ():
        items.append({"category": "printed_space_without_region", "detail": str(name)})
    tb = evidence.get("title_block") or {}
    if tb.get("non_construction_issue"):
        items.append({"category": "non_construction_issue_status", "detail": f"title block issue status {tb.get('issue_status')} ({tb.get('issue_status_basis')}), revision {tb.get('revision')}"})
    sc = evidence.get("scale_cross_check") or {}
    chain = evidence.get("scale_chain_check") or {}
    fixed = evidence.get("scale_set_by_dimensions") or {}
    if fixed:
        printed = fixed.get("printed_scale_ratio")
        items.append({"category": "scale_set_by_printed_dimensions", "detail": (
            f"the sheet prints 1:{printed} but {fixed.get('agreeing_intervals')} of its {fixed.get('intervals_measured')} printed sizes show it was saved at {fixed.get('sheet_size_factor')} of full size; measured from the printed sizes. Check the other sheets of this set the same way"
            if printed else f"no usable scale is printed; measured from {fixed.get('agreeing_intervals')} printed sizes that agree")})
    if chain.get("status") == "MISMATCH":
        items.append({"category": "scale_contradicted_by_dimension_chains", "detail": f"scale in use {chain.get('scale_in_use_mm_per_pt')} mm/pt, printed sizes agree on {chain.get('chains_scale_mm_per_pt')} ({float(chain.get('chains_scale_error') or 0) * 100:+.2f}%)"})
    elif chain.get("status") == "UNAVAILABLE":
        items.append({"category": "scale_rests_on_printed_scale_only", "detail": "this plan prints no size over a drawn interval, so its scale cannot be checked; confirm one known length on site or with the designer"})
    elif chain.get("status") == "UNVERIFIED":
        items.append({"category": "scale_not_verified_against_dimension_chains", "detail": f"{chain.get('agreeing_intervals')} of {chain.get('intervals_measured')} printed sizes agree; at least three chains in both directions are needed"})
    sums = evidence.get("dimension_chain_sums") or {}
    for row in sums.get("open") or ():
        items.append({"category": "dimensions_do_not_add_up", "detail": f"{' + '.join(f'{v:g}' for v in row['sizes_mm'])} = {sum(row['sizes_mm']):g}, overall printed {row['overall_mm']:g} ({row['difference_mm']:+g} mm)"})
    if sums.get("gap_count"):
        worst = max(sums.get("gaps") or ({},), key=lambda row: row.get("unprinted_mm") or 0)
        items.append({"category": "dimension_runs_with_an_unread_part", "detail": f"{sums['gap_count']} runs have a part with no size printed or read; largest {worst.get('unprinted_mm', 0):g} mm of {worst.get('overall_mm', 0):g}"})
    if sc.get("status") in ("UNVERIFIED", "PARTIAL") and chain.get("status") == "VERIFIED":
        items.append({"category": "outside_walls_differ_from_printed_overalls", "detail": "scale is verified by dimension chains; " + ", ".join(f"{k} traced {v.get('traced_extent_mm')} vs printed {v.get('nearest_printed_mm')}" for k, v in (sc.get('axes') or {}).items() if not v.get('verified'))})
    elif sc.get("status") in ("UNVERIFIED", "PARTIAL"):
        items.append({"category": "scale_not_verified_against_printed_overalls", "detail": f"{sc.get('status')}: " + ", ".join(f"{k} traced {v.get('traced_extent_mm')} vs printed {v.get('nearest_printed_mm')}" for k, v in (sc.get('axes') or {}).items() if not v.get('verified'))})
    da = evidence.get("dimension_authority") or {}
    if da.get("unmatched_dimension_hash_count", 0) > 0:
        items.append({"category": "unmatched_dimension_hashes", "detail": f"{da['unmatched_dimension_hash_count']} printed sizes do not run wall to wall or to an opening (posts, setbacks, fixtures or a wall not traced)"})
    no_height = [o for o in oa.get("openings") or () if o.get("takeoff_width_mm") and not o.get("opening_area_m2")]
    heights = {str(o.get("opening_id")) for o in (evidence.get("unified_nine_trade_takeoff") or {}).get("openings") or () if o.get("opening_area_m2")}
    no_height = [o for o in no_height if str(o.get("opening_id")) not in heights]
    if no_height:
        items.append({"category": "openings_without_a_height", "detail": (f"{len(no_height)} openings have" if len(no_height) != 1 else "1 opening has") + " no height on the drawings read, so that area is still inside the wall quantities; enter the height"})
    if evidence.get("storeys_not_stacked"):
        items.append({"category": "storeys_not_stacked", "detail": "several floor plans with no stair drawn on every one; roof and slab are measured on each plan separately and may be counted more than once"})
    nt = evidence.get("unified_nine_trade_takeoff") or {}
    roof = (nt.get("roof_and_exterior") or {}).get("roof_and_drainage") or {}
    if roof.get("fascia_and_gutter_basis") == "wall_line_eave_not_read":
        items.append({"category": "eave_width_not_read", "detail": "no eave width was read, so roof area, fascia and gutter are measured on the wall line and are short by the overhang"})
    for row in nt.get("trade_ledger") or ():
        if row.get("status") not in ("MEASURED", "NOT_APPLICABLE_STOREY_BELOW", "COUNTED_ON_LOWEST_STOREY"):
            items.append({"category": "partial_or_abstained_trade", "detail": f"{row.get('trade')}: {row.get('status')} ({row.get('notes')})"})
    return {
        "total_review_items": len(items),
        "signoff_ready": len(items) == 0,
        "items": items,
    }


def build_vr_scene_handoff_from_ordered_geometry(
    page_result: Mapping[str, Any],
    *,
    evidence: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """T32/T34: build a clean, identity-bound VR Editor scene handoff from ordered geometry.

    Passes locked room polygons, real doors (with swing/cavity direction),
    windows (with real sill/head & glazing opacity), ceiling heights/pitches,
    and live 9-trade summary into VR without mutating locked geometry or
    authorising commercial publication.
    """
    ev = evidence if evidence is not None else (page_result.get("residential_review") or {})
    da = ev.get("dimension_authority") or {}
    mm_per_pt = da.get("mm_per_pt")
    scale_m = (float(mm_per_pt) / 1000.0) if (isinstance(mm_per_pt, (int, float)) and mm_per_pt > 0) else None
    he = ev.get("heights_evidence") or {}
    wall_h_mm = he.get("ceiling_height_mm") or he.get("plate_height_mm")
    head_h_mm = he.get("joinery_head_height_mm")
    cf = ev.get("ceiling_features") or {}
    pitch_deg = cf.get("dominant_pitch_degrees")
    oa = ev.get("opening_completeness_audit") or {}
    nt = ev.get("unified_nine_trade_takeoff") or {}

    vr_rooms: list[dict[str, Any]] = []
    for r in page_result.get("regions") or ():
        pts = r.get("polygon_pdf_pts") or ()
        if scale_m and len(pts) >= 3:
            pts_m = [[round(float(x) * scale_m, 4), round(float(y) * scale_m, 4)] for x, y in pts]
            vr_rooms.append({
                "room_id": r.get("region_id"),
                "name": r.get("display_name"),
                "role": r.get("role"),
                "polygon_m": pts_m,
                "ceiling_height_m": round(float(wall_h_mm) / 1000.0, 3) if wall_h_mm else None,
                "roof_pitch_degrees": pitch_deg,
            })

    vr_openings: list[dict[str, Any]] = []
    for op in oa.get("openings") or ():
        b = op.get("bounds_pdf_pts")
        cat = classify_opening_category(op)
        is_glazed = cat in ("window", "sliding_door", "stacker", "corner_stacker", "bifold")
        vr_openings.append({
            "opening_id": op.get("opening_id"),
            "category": cat,
            "label": op.get("label"),
            "host_wall_id": op.get("host_wall_id"),
            "wall_location": op.get("wall_location"),
            "adjacent_room_ids": op.get("adjacent_room_ids") or [],
            "adjacent_room_names": op.get("adjacent_room_names") or [],
            "width_m": round(float(op["takeoff_width_mm"]) / 1000.0, 4) if op.get("takeoff_width_mm") else None,
            "height_m": round(float(op["opening_height_mm"] or head_h_mm) / 1000.0, 4) if (op.get("opening_height_mm") or head_h_mm) else None,
            "sill_m": round(float(op["sill_height_mm"]) / 1000.0, 4) if op.get("sill_height_mm") is not None else 0.0,
            "swing_direction": op.get("swing_direction"),
            "glazing_transparent": is_glazed,
            "glazing_opacity": 0.35 if is_glazed else 1.0,
            "jamb_boundary_rule": True,
            "bounds_m": [round(float(v) * scale_m, 4) for v in b] if (scale_m and isinstance(b, (list, tuple)) and len(b) == 4) else None,
        })

    return {
        "schema_version": UNIFIED_TAKEOFF_SCHEMA_VERSION,
        "source_sha256": page_result.get("source_sha256"),
        "page_index": page_result.get("page_index"),
        "wall_inventory_sha256": page_result.get("wall_inventory_sha256"),
        "scale_mm_per_pt": mm_per_pt,
        "wall_height_m": round(float(wall_h_mm) / 1000.0, 3) if wall_h_mm else None,
        "roof_pitch_degrees": pitch_deg,
        "room_count": len(vr_rooms),
        "opening_count": len(vr_openings),
        "rooms": vr_rooms,
        "openings": vr_openings,
        "live_nine_trade_ledger": nt.get("trade_ledger") or [],
        "live_recalculation_supported": True,
        "quantity_authorized": False,
        "commercial_publishable": False,
    }


def recalculate_nine_trade_on_room_edit(
    regions: Sequence[Mapping[str, Any]],
    openings: Sequence[Mapping[str, Any]],
    *,
    edited_region_id: str,
    new_polygon_pdf_pts: Sequence[Sequence[float]],
    mm_per_pt: float,
    wall_height_mm: Optional[float],
    joinery_head_height_mm: Optional[float],
    dominant_pitch_degrees: Optional[float] = None,
    space_accounting: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """T34: live-recalculate all 9 trades when a user moves/resizes a room wall in VR."""
    updated_regions = [
        (
            {**r, "polygon_pdf_pts": [tuple(pt) for pt in new_polygon_pdf_pts]}
            if str(r.get("region_id")) == str(edited_region_id)
            else dict(r)
        )
        for r in regions
    ]
    return build_unified_nine_trade_takeoff(
        regions=updated_regions,
        openings=openings,
        mm_per_pt=mm_per_pt,
        wall_height_mm=wall_height_mm,
        joinery_head_height_mm=joinery_head_height_mm,
        dominant_pitch_degrees=dominant_pitch_degrees,
        space_accounting=space_accounting,
    )
