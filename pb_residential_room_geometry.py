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
    ("garage", re.compile(r"^STORE ST-\d+$")),                        # a storage cage on the car park floor
    ("bedroom", re.compile(r"^ROOM WITH NO FITTINGS\b")),            # dry, and lined and trimmed like one
    ("wc_toilet", re.compile(r"\b(?:WC\d*|TOILET|TOI|PWD|PWDR|PDR|P['\u2019]DR|POWDER)\b", re.IGNORECASE)),
    ("robe_storage", re.compile(r"\b(?:ROBES?|WIR|WIL|BIR|LINEN|LIN|STORE|STOREROOM|STORAGE|COATS?|CUPBOARD|CPD|CPBD)\b", re.IGNORECASE)),
    ("pantry", re.compile(r"\b(?:PANTRY|WIP|BUTLER'?S?|SCULLERY)\b", re.IGNORECASE)),
    ("wet_area", re.compile(r"\b(?:BATH\d*|BATHROOM\d*|ENS\d*|ENSUITE\d*|LAUNDRY|L['\u2019]?DRY|SHOWER|WET\s+ROOM|DOG\s+WASH)\b(?!\s+CHUTE)", re.IGNORECASE)),
    ("bedroom", re.compile(r"\b(?:BED\d*|BEDROOM\d*|MASTER|GUEST|STUDY|OFFICE|NURSERY)\b", re.IGNORECASE)),
    ("living_open_plan", re.compile(r"\b(?:LIVING|DINING|KITCHEN|KIT|FAMILY|MEALS|MEDIA|LOUNGE|RUMPUS|THEATRE|SITTING|RETREAT|MPR|MULTI-?\s*PURPOSE|FLEX(?:IBLE)?\s+ROOM|ACTIVITY|GAMES|ENTERTAINMENT|RECEPTION|STUDIO|SUN\s?ROOM|LUNCH\s?ROOM|BOARD\s?ROOM|CONFERENCE|MEETING(?:\s+ROOM)?|MULTI-?\s*FUNCTION|LIBRARY|GYM|MUSIC|CINEMA)\b", re.IGNORECASE)),
    # a garage, and the rooms with the same bare concrete floor and no timber skirting
    ("garage", re.compile(r"\b(?:GARAGE|WORKSHOP|SHED|CAR\s?PARK|BIKES?(?:\s+(?:ROOM|STORE))?|(?:GARBAGE|WASTE|BIN|BINS|PUMP|PLANT|COMMS|SWITCH|METER|BOILER)\s*(?:ROOM|STORE|AREA)|BULKY\s+WASTE)\b", re.IGNORECASE)),
    ("circulation", re.compile(r"\b(?:HALL|HALLWAY|ENTRY|FOYER|PASSAGE|CORRIDOR|STAIRS?|LOBBY|LANDING|MUD\s?ROOM|VESTIBULE)\b", re.IGNORECASE)),
    ("outdoor_covered", re.compile(r"\b(?:ALFRESCO|CARPORT|PORCH|POR['\u2019]|PATIO|VERANDAH|BALCONY|DECK|TERRACE|COURT\s?YARD|COURT|GARDEN|OPEN\s+SPACE|POS)(?![A-Z])", re.IGNORECASE)),
)
# "Living Court", "Dining Terrace", "Master Balcony": the last word says what it is, the first only what it belongs to
_ENDS_OUTDOORS_RE = re.compile(r"\b(?:ALFRESCO|CARPORT|PORCH|PORTICO|PATIO|VERANDAH?|PERGOLA|BALCONY|DECK|TERRACE|COURT\s?YARD|COURT|GARDEN)\s*\d*\s*$", re.IGNORECASE)
_LETTERS_WITH_STOPS_RE = re.compile(r"\b(?:[A-Z]\.){1,3}[A-Z]\b\.?", re.IGNORECASE)
# floor nobody walks on: open air, a shaft, or a lift
_NO_FLOOR_RE = re.compile(r"\b(?:VOID|CHUTE|LIFT|DUCT|RISER|SHAFT|SERVICES?)\b", re.IGNORECASE)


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
    name = _LETTERS_WITH_STOPS_RE.sub(lambda m: m.group(0).replace(".", ""), name)          # W.I.R, M.P.R
    parts = [next((c for c, pat in _SPACE_CLASS_PATTERNS if pat.search(part)), None) for part in name.split("/")]
    if all(_ENDS_OUTDOORS_RE.search(part) for part in name.split("/")):
        return "outdoor_covered"
    found = next((c for c, pat in _SPACE_CLASS_PATTERNS if pat.search(name)), None)
    if found in ("wet_area", "wc_toilet") and (dry := next((c for c in parts if c in ("living_open_plan", "circulation", "bedroom")), None)):
        return dry                                          # a laundry read together with the living room it opens into
    if found:
        return found
    if role == "fixture_supported_wc_candidate":
        return "wc_toilet"
    if role == "circulation_candidate":
        return "circulation"
    if role == "narrow_void_review":
        return "narrow_residual_unresolved"
    return "unresolved_enclosed_space"


def names_the_lists_do_not_know(regions: Sequence[Mapping[str, Any]]) -> list[str]:
    """Rooms printed with a name that says neither what kind of room they are nor that they have no floor."""
    out = []
    for r in regions or ():
        name = str(r.get("display_name") or "")
        if r.get("role") == "named_region" and r.get("labels") and not _NO_FLOOR_RE.search(name) and _classify_space(name, "") == "unresolved_enclosed_space":
            out.append(name)
    return list(dict.fromkeys(out))


def wet_rooms_read_with_a_dry_one(regions: Sequence[Mapping[str, Any]]) -> list[str]:
    """Rooms measured as one that name both a wet room and a living room, bedroom or hall: how much of them is tiled is not known."""
    out = []
    for r in regions or ():
        kinds = {_classify_space(part.strip(), "") for part in str(r.get("display_name") or "").split("/")}
        if kinds & {"wet_area", "wc_toilet"} and kinds & {"living_open_plan", "circulation", "bedroom"}:
            out.append(str(r["display_name"]))
    return list(dict.fromkeys(out))


def voids_with_a_hall_in_them(regions: Sequence[Mapping[str, Any]], openings: Sequence[Mapping[str, Any]], mm_per_pt: Optional[float]) -> list[tuple[str, float]]:
    """A space named only as a void that two or more doors open into: the landing or hall beside the void was read with it."""
    from shapely.geometry import box

    out = []
    if not mm_per_pt:
        return out
    for r in regions or ():
        name = str(r.get("display_name") or "")
        poly = _polygon_from_region(r) if re.search(r"\bVOID\b", name, re.IGNORECASE) and _classify_space(name, "") == "unresolved_enclosed_space" else None
        if poly is None:
            continue
        near = poly.buffer(200.0 / mm_per_pt)
        doors = sum(near.intersects(box(*(float(v) for v in o["bounds_pdf_pts"]))) for o in openings or ()
                    if len(o.get("bounds_pdf_pts") or ()) == 4 and "door" in str(o.get("opening_category") or ""))
        if doors >= 2:
            out.append((name, round(poly.area * (mm_per_pt / 1000.0) ** 2, 1)))
    return out


def _space_key(name: str) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", str(name).upper()).strip()


def audit_complete_space_accounting(
    regions: Sequence[Mapping[str, Any]],
    *,
    mm_per_pt: Optional[float] = None,
    printed_space_names: Sequence[str] = (),
) -> dict[str, Any]:
    """AG38 + AG39: account for every enclosed space and analyze complex room geometry.

    CL21: every space *named on the sheet* (room key legend entries, unbound
    room labels) must be bound to a traced region by name, or it is listed in
    ``printed_spaces_without_region``. A printed space is never dropped
    silently, and none is invented: unmatched names carry no area.
    """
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

    region_keys = set()
    for reg in regions:
        for nm in [reg.get("display_name") or ""] + list(reg.get("labels") or ()):
            for part in str(nm).split("/"):
                if _space_key(part):
                    region_keys.add(_space_key(part))
    printed = []
    for nm in printed_space_names or ():
        k = _space_key(nm)
        if k and k not in printed:
            printed.append(k)
    missing = [k for k in printed if k not in region_keys]
    # Printed room labels already bound to a traced region are printed spaces
    # too; placeholder names of unlabelled regions are not.
    bound_keys = set()
    for reg in regions:
        if str(reg.get("role") or "") == "unclassified_enclosed_region":
            continue
        for nm in [reg.get("display_name") or ""] + list(reg.get("labels") or ()):
            if str(nm).upper().startswith("UNLABELLED"):
                continue
            for part in str(nm).split("/"):
                if _space_key(part):
                    bound_keys.add(_space_key(part))
    return {
        "schema_version": RESIDENTIAL_ROOM_GEOMETRY_SCHEMA_VERSION,
        "printed_space_count": len(set(printed) | bound_keys),
        "printed_spaces_bound_to_region_count": len(bound_keys),
        "printed_spaces_listed_without_binding_count": len(printed),
        "printed_spaces_without_region": missing,
        "printed_space_accounting_complete": not missing,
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


def consolidate_fixture_split_subregions(
    regions: Sequence[Mapping[str, Any]],
    openings: Sequence[Mapping[str, Any]] = (),
    *,
    mm_per_pt: Optional[float],
    nominal_wall_thickness_mm: Optional[float],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Consolidate unlabelled sub-regions separated from a unique named room only by thin non-wall lines.

    General architectural rule (zero job-specific logic, zero wall mutation):
      - A genuine structural wall between two rooms is >= 0.55 * nominal_wall_thickness_mm.
      - Thin interior fixture lines (shower screens, bath outlines, benchtops,
        window reveal lines) are <= 0.35 * nominal_wall_thickness_mm.
      - An unlabelled enclosed region separated from ONE unique named room by a
        thin non-wall gap (<= 0.35 * wall thickness) with no opening threshold on
        that shared boundary is physically part of that parent room (e.g. an
        L-shaped ensuite shower leg or laundry bench alcove).
      - Ambiguous sub-regions touching two different named rooms via thin lines
        are never merged (fail-closed).
    """
    from shapely.geometry import box as shapely_box
    from shapely.ops import unary_union

    if (
        not isinstance(mm_per_pt, (int, float)) or mm_per_pt <= 0
        or not isinstance(nominal_wall_thickness_mm, (int, float)) or nominal_wall_thickness_mm <= 0
    ):
        return [dict(r) for r in regions], {"consolidated_count": 0, "status": "ABSTAINED_SCALE_OR_THICKNESS_MISSING"}

    thin_gap_pt = (0.35 * float(nominal_wall_thickness_mm)) / float(mm_per_pt)
    op_boxes = [
        shapely_box(*op["bounds_pdf_pts"]).buffer(0.5)
        for op in openings
        if isinstance(op.get("bounds_pdf_pts"), (list, tuple)) and len(op["bounds_pdf_pts"]) == 4
    ]

    parsed: list[tuple[int, dict[str, Any], Optional[Polygon]]] = [
        (i, dict(r), _polygon_from_region(r)) for i, r in enumerate(regions)
    ]
    named_indices = [i for i, r, p in parsed if r.get("labels") and p is not None]
    unlabelled_indices = [i for i, r, p in parsed if not r.get("labels") and p is not None]

    # Map each qualifying unlabelled sub-region to its unique named parent room
    parent_map: dict[int, int] = {}
    for ui in unlabelled_indices:
        _, ureg, upoly = parsed[ui]
        if upoly is None:
            continue
        # Only consolidate genuine fixture/alcove sub-regions (<= 3.5 m^2)
        u_area_m2 = upoly.area * ((float(mm_per_pt) / 1000.0) ** 2)
        if u_area_m2 > 3.5:
            continue
        touching_named: list[int] = []
        for ni in named_indices:
            _, nreg, npoly = parsed[ni]
            if npoly is None:
                continue
            d = upoly.distance(npoly)
            if d > thin_gap_pt:
                continue
            # Reject if an authenticated opening threshold sits between them
            bridge = upoly.buffer(thin_gap_pt * 0.6).intersection(npoly.buffer(thin_gap_pt * 0.6))
            if bridge.is_empty:
                continue
            if any(bridge.intersects(ob) for ob in op_boxes):
                continue
            touching_named.append(ni)
        if len(touching_named) == 1:
            parent_map[ui] = touching_named[0]

    # Merge consolidated sub-regions into their unique named parent polygons
    children_by_parent: dict[int, list[int]] = {}
    for ui, ni in parent_map.items():
        children_by_parent.setdefault(ni, []).append(ui)

    out_regions: list[dict[str, Any]] = []
    merges: list[dict[str, Any]] = []
    for i, reg, poly in parsed:
        if i in parent_map:
            continue
        if i in children_by_parent and poly is not None:
            child_ids = children_by_parent[i]
            # Close the thin fixture gap cleanly when uniting parent + fixture sub-region
            pieces = [poly] + [parsed[ci][2] for ci in child_ids if parsed[ci][2] is not None]
            merged = unary_union([p.buffer(thin_gap_pt * 0.55) for p in pieces]).buffer(-thin_gap_pt * 0.55)
            if merged.geom_type == "MultiPolygon":
                merged = max(merged.geoms, key=lambda g: g.area)
            if merged.geom_type == "Polygon" and merged.is_valid and not merged.is_empty:
                area_scale = (float(mm_per_pt) / 1000.0) ** 2
                reg["primary_region_area_m2"] = round(float(poly.area) * area_scale, 4)
                reg["attached_subregion_areas_m2"] = [
                    round(float(parsed[ci][2].area) * area_scale, 4)
                    for ci in child_ids
                    if parsed[ci][2] is not None
                ]
                reg["polygon_pdf_pts"] = list(merged.exterior.coords)[:-1]
                reg["interior_hole_rings_pdf_pts"] = [list(h.coords)[:-1] for h in merged.interiors]
                reg["consolidated_subregion_ids"] = [parsed[ci][1].get("region_id") for ci in child_ids]
                merges.append({
                    "parent_region_id": reg.get("region_id"),
                    "parent_name": reg.get("display_name"),
                    "primary_area_m2": reg["primary_region_area_m2"],
                    "attached_subregion_areas_m2": reg["attached_subregion_areas_m2"],
                    "merged_total_area_m2": round(float(merged.area) * area_scale, 4),
                    "merged_subregions": reg["consolidated_subregion_ids"],
                })
        out_regions.append(reg)

    return out_regions, {
        "status": "CONSOLIDATED",
        "thin_line_threshold_pt": round(thin_gap_pt, 3),
        "thin_line_threshold_mm": round(0.35 * float(nominal_wall_thickness_mm), 1),
        "consolidated_count": len(parent_map),
        "merges": merges,
        "wall_inventory_unchanged": True,
    }
