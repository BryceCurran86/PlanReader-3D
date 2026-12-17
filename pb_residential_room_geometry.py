"""Residential room geometry, wall-face reconciliation and space accounting (AG36-AG40).

Read-only analysis over locked candidate wall inventories and bounded room
polygons. Never mutates walls, never invents partitions, and keeps every
enclosed space explicitly accounted for.
"""
from __future__ import annotations

from collections import Counter
import math
import re
from typing import Any, Mapping, Optional, Sequence

from shapely.geometry import Polygon

RESIDENTIAL_ROOM_GEOMETRY_SCHEMA_VERSION = "1.0.0"

_SPACE_CLASS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("wc_toilet", re.compile(r"\b(?:WC|TOILET|PWD|POWDER)\b", re.IGNORECASE)),
    ("robe_storage", re.compile(r"\b(?:ROBE|WIR|BIR|LINEN|LIN|STORE|STORAGE|COAT)\b", re.IGNORECASE)),
    ("pantry", re.compile(r"\b(?:PANTRY|WIP|BUTLER)\b", re.IGNORECASE)),
    ("wet_area", re.compile(r"\b(?:BATH|ENS|ENSUITE|LAUNDRY|L'DRY|SHOWER)\b", re.IGNORECASE)),
    ("bedroom", re.compile(r"\b(?:BED|MASTER|GUEST|STUDY)\b", re.IGNORECASE)),
    ("living_open_plan", re.compile(r"\b(?:LIVING|DINING|KITCHEN|KIT|FAMILY|MEALS|MEDIA|LOUNGE|RUMPUS)\b", re.IGNORECASE)),
    ("garage", re.compile(r"\b(?:GARAGE|CARPORT)\b", re.IGNORECASE)),
    ("circulation", re.compile(r"\b(?:HALL|HALLWAY|ENTRY|FOYER|PASSAGE|CORRIDOR|STAIR)\b", re.IGNORECASE)),
    ("outdoor_covered", re.compile(r"\b(?:ALFRESCO|PORCH|PATIO|VERANDAH|BALCONY|DECK)\b", re.IGNORECASE)),
)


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


def reconcile_wall_faces(
    *,
    nominal_internal_thickness_mm: Optional[float],
    nominal_external_thickness_mm: Optional[float] = None,
    plasterboard_lining_mm: float = 10.0,
    wall_inventory_sha256: Optional[str] = None,
) -> dict[str, Any]:
    """AG37: establish consistent centreline, internal-face and external-face offsets."""
    if not isinstance(nominal_internal_thickness_mm, (int, float)) or nominal_internal_thickness_mm <= 0:
        return {
            "schema_version": RESIDENTIAL_ROOM_GEOMETRY_SCHEMA_VERSION,
            "status": "ABSTAINED",
            "reason": "authenticated_wall_thickness_required",
            "wall_inventory_sha256": wall_inventory_sha256,
        }
    int_t = float(nominal_internal_thickness_mm)
    ext_t = float(nominal_external_thickness_mm) if (
        isinstance(nominal_external_thickness_mm, (int, float)) and nominal_external_thickness_mm > 0
    ) else int_t
    lining = max(0.0, float(plasterboard_lining_mm))

    return {
        "schema_version": RESIDENTIAL_ROOM_GEOMETRY_SCHEMA_VERSION,
        "status": "RECONCILED",
        "wall_inventory_sha256": wall_inventory_sha256,
        "internal_wall": {
            "structural_thickness_mm": round(int_t, 1),
            "centreline_to_structural_face_mm": round(int_t / 2.0, 2),
            "lining_thickness_per_face_mm": round(lining, 1),
            "centreline_to_finished_face_mm": round(int_t / 2.0 + lining, 2),
            "total_finished_thickness_mm": round(int_t + 2.0 * lining, 1),
        },
        "external_wall": {
            "structural_thickness_mm": round(ext_t, 1),
            "centreline_to_internal_structural_face_mm": round(ext_t / 2.0, 2),
            "centreline_to_external_face_mm": round(ext_t / 2.0, 2),
            "internal_lining_thickness_mm": round(lining, 1),
        },
        "wall_inventory_unchanged": True,
    }


def _classify_space(name: str, role: str) -> str:
    for cls_name, pat in _SPACE_CLASS_PATTERNS:
        if pat.search(name):
            return cls_name
    if role == "fixture_supported_wc_candidate":
        return "wc_toilet"
    if role == "circulation_candidate":
        return "circulation"
    if role == "narrow_void_review":
        return "narrow_residual_unresolved"
    return "unresolved_enclosed_space"


def audit_complete_space_accounting(
    regions: Sequence[Mapping[str, Any]],
    *,
    mm_per_pt: Optional[float] = None,
) -> dict[str, Any]:
    """AG38 + AG39: account for every enclosed space and analyze complex room geometry."""
    scale_m_per_pt = (float(mm_per_pt) / 1000.0) if (isinstance(mm_per_pt, (int, float)) and mm_per_pt > 0) else None
    area_factor = (scale_m_per_pt * scale_m_per_pt) if scale_m_per_pt else None

    class_counts: Counter[str] = Counter()
    complex_counts: Counter[str] = Counter()
    entries: list[dict[str, Any]] = []
    unresolved_ids: list[str] = []

    for reg in regions:
        rid = str(reg.get("region_id") or "")
        name = str(reg.get("display_name") or "")
        role = str(reg.get("role") or "")
        labels = list(reg.get("labels") or ())
        poly = _polygon_from_region(reg)
        space_class = _classify_space(name, role)
        class_counts[space_class] += 1
        if space_class in ("unresolved_enclosed_space", "narrow_residual_unresolved"):
            unresolved_ids.append(rid)

        vertex_count = 0
        hole_count = 0
        concave_count = 0
        is_irregular = False
        is_l_shaped = False
        is_open_plan_shared = len(labels) >= 2
        area_m2: Optional[float] = None

        if poly is not None:
            coords = list(poly.exterior.coords)[:-1]
            vertex_count = len(coords)
            hole_count = len(list(poly.interiors))
            # Count concave corners (recesses / L-corners)
            if vertex_count >= 4:
                signed = sum(
                    coords[i][0] * coords[(i + 1) % vertex_count][1]
                    - coords[(i + 1) % vertex_count][0] * coords[i][1]
                    for i in range(vertex_count)
                )
                pts = list(reversed(coords)) if signed < 0 else coords
                for i in range(vertex_count):
                    p0, p1, p2 = pts[(i - 1) % vertex_count], pts[i], pts[(i + 1) % vertex_count]
                    cross = (p1[0] - p0[0]) * (p2[1] - p1[1]) - (p1[1] - p0[1]) * (p2[0] - p1[0])
                    if cross < -1e-3:
                        concave_count += 1
            is_irregular = vertex_count > 4 or hole_count > 0
            is_l_shaped = concave_count >= 1
            if area_factor is not None:
                area_m2 = round(poly.area * area_factor, 4)

        if is_l_shaped:
            complex_counts["l_shaped_or_recessed"] += 1
        if is_irregular:
            complex_counts["irregular_polygon"] += 1
        if hole_count > 0:
            complex_counts["with_internal_holes"] += 1
        if is_open_plan_shared:
            complex_counts["shared_open_plan_spaces"] += 1

        entries.append({
            "region_id": rid,
            "display_name": name,
            "role": role,
            "space_class": space_class,
            "labels": labels,
            "vertex_count": vertex_count,
            "hole_count": hole_count,
            "concave_corner_count": concave_count,
            "is_l_shaped_or_recessed": is_l_shaped,
            "is_irregular_polygon": is_irregular,
            "is_shared_open_plan": is_open_plan_shared,
            "raw_area_m2": area_m2,
            "artificial_partitions_invented": False,
        })

    return {
        "schema_version": RESIDENTIAL_ROOM_GEOMETRY_SCHEMA_VERSION,
        "total_enclosed_regions": len(regions),
        "accounted_regions": len(entries),
        "unresolved_region_count": len(unresolved_ids),
        "unresolved_region_ids": unresolved_ids,
        "counts_by_space_class": dict(sorted(class_counts.items())),
        "complex_geometry_counts": dict(sorted(complex_counts.items())),
        "artificial_partitions_invented": False,
        "spaces": entries,
    }


def authenticate_multi_sheet_alignment(
    registration: Mapping[str, Any],
    *,
    floor_plan_page_index: int,
) -> dict[str, Any]:
    """AG40: authenticate cross-sheet scale, datum and reference alignment."""
    sheets = {s["page_index"]: s for s in (registration.get("sheets") or ())}
    fp = sheets.get(floor_plan_page_index) or {}
    links = [
        lnk for lnk in (registration.get("cross_sheet_links") or ())
        if lnk.get("floor_plan_page_index") == floor_plan_page_index
    ]

    aligned_sheets: list[dict[str, Any]] = []
    scale_aligned = 0
    datum_aligned = 0
    reference_aligned = 0

    for lnk in links:
        tidx = lnk.get("target_page_index")
        target = sheets.get(tidx) or {}
        basis = list(lnk.get("evidence_basis") or ())
        has_scale = "shared_printed_scale" in basis
        has_datum = bool(lnk.get("shared_datums")) or "target_sheet_datum_levels_present" in basis
        has_ref = bool(lnk.get("shared_section_refs")) or bool(lnk.get("shared_opening_codes"))
        if has_scale:
            scale_aligned += 1
        if has_datum:
            datum_aligned += 1
        if has_ref:
            reference_aligned += 1
        aligned_sheets.append({
            "target_page_index": tidx,
            "target_role": lnk.get("target_role"),
            "target_title": target.get("title"),
            "scale_aligned": has_scale,
            "datum_aligned": has_datum,
            "reference_aligned": has_ref,
            "shared_scales": list(lnk.get("shared_scales") or ()),
            "shared_opening_codes": list(lnk.get("shared_opening_codes") or ()),
            "spatial_coordinate_transform_authenticated": False,
        })

    return {
        "schema_version": RESIDENTIAL_ROOM_GEOMETRY_SCHEMA_VERSION,
        "floor_plan_page_index": floor_plan_page_index,
        "floor_plan_scales": list(fp.get("printed_scales") or ()),
        "linked_sheet_count": len(aligned_sheets),
        "scale_aligned_count": scale_aligned,
        "datum_aligned_count": datum_aligned,
        "reference_aligned_count": reference_aligned,
        "spatial_coordinate_transform_authenticated": False,
        "status": "ALIGNED_EVIDENCE" if aligned_sheets else "ABSTAINED",
        "aligned_sheets": aligned_sheets,
    }


_FINISHED_FACE_NOTE_RE = re.compile(
    r"\b(?:OUTSIDE\s+OF\s+(?:THE\s+)?PLASTERBOARD|FINISHED\s+(?:WALL\s+)?FACE|PLASTERBOARD\s+TO\s+PLASTERBOARD)\b",
    re.IGNORECASE,
)
_FRAME_FACE_NOTE_RE = re.compile(
    r"\b(?:OUTSIDE\s+OF\s+(?:THE\s+)?TIMBER\s+FRAME|STUD\s+TO\s+STUD|FRAME\s+TO\s+FRAME|STRUCTURAL\s+FRAME\s+FACE)\b",
    re.IGNORECASE,
)


def detect_dimension_reference_convention(page_texts: Sequence[str]) -> dict[str, Any]:
    """T15: detect whether drawings dimension to finished plasterboard or structural frame."""
    finished_hits: list[str] = []
    frame_hits: list[str] = []
    for txt in page_texts:
        for raw_line in str(txt or "").splitlines():
            line = " ".join(raw_line.strip().split())
            if not line:
                continue
            if _FINISHED_FACE_NOTE_RE.search(line):
                finished_hits.append(line)
            if _FRAME_FACE_NOTE_RE.search(line):
                frame_hits.append(line)

    if finished_hits and not frame_hits:
        conv = "finished_plasterboard_face"
    elif frame_hits and not finished_hits:
        conv = "structural_timber_frame_face"
    elif finished_hits and frame_hits:
        conv = "mixed_explicit_notes_check_per_sheet"
    else:
        conv = "unspecified_verify_against_spec"

    return {
        "convention": conv,
        "finished_face_evidence": finished_hits[:6],
        "frame_face_evidence": frame_hits[:6],
    }
