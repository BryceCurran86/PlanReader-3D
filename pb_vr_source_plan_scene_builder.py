"""General PDF house-plan to editable-VR scene & local design-copy builder.

This module bridges PlanReader's source-native geometry extraction
(``pb_new_source_trace_preview``, ``pb_layered_wall_doorway_room_ring_shadow``,
``pb_user_assisted_review_topology``, ``pb_source_layer_roles``) to:

1. An **immutable, read-only** source-bound VR review ``SceneManifest``
   (via ``pb_vr_editor_workspace_review_export.export_workspace_review_scene``)
   containing the consolidated exterior perimeter, inter-dwelling party walls,
   and internal wall network with native thicknesses and exact PDF provenance
   (never fabricating source heights or commercial quantities).
2. An **explicitly opt-in, user-confirmed local editable design copy** in
   ``planreader-local-vr-review`` (schema v1) format for ``vr-editor``,
   populated with 3D editable wall solids, hosted openings (external doors,
   internal swing doors, topology-only cavity/robe sliders, windows), actual
   closed room polygons (for triangulated floor meshes and irregular ceiling
   meshes), and a footprint slab.

Zero job-specific logic: no hardcoded project names, room names, page numbers,
coordinates, SHA routing, or expected measurements. Works across any
architectural floor-plan PDF whose native walls and rooms are traced by the
general engine.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import fitz
from shapely.geometry import Polygon as ShapelyPolygon
from shapely.geometry import box as shapely_box
from shapely.ops import triangulate as shapely_triangulate

from pb_editable_3d_correction_model import EditableGeometryObject
from pb_layered_wall_doorway_room_ring_shadow import KIND_SLIDING_LEAF
from pb_canonical_source_trace_runtime import (
    trace_canonical_source_page,
    validate_canonical_source_trace_model,
)
from pb_source_layer_roles import (
    WALL_ROLE_EXTERNAL,
    WALL_ROLE_INTERNAL,
    source_wall_layer_role,
)
from pb_vr_editor_workspace_review_export import export_workspace_review_scene
from pb_vr_exterior_wall_inward_offset import (
    THICKNESS_PROVISIONAL_DEFAULT,
    THICKNESS_ROOM_CLEARANCE,
    THICKNESS_SOURCE_WALL_BAND,
    room_clearance_edge_thickness_pt,
    dark_fill_rect,
    inherit_aperture_span_thickness,
    merged_thickness_authority,
    inward_normal,
    authenticated_edge_thickness_pt,
    inward_offset_ring_edges,
    signed_ring_area,
)

_SCALE_RATIO_RE = re.compile(r"\b1\s*:\s*(\d{2,4})\b")
_EXPLICIT_SCALE_RATIO_RE = re.compile(r"\bSCALE\s*[:=@]?\s*1\s*:\s*(\d{2,4})\b", re.IGNORECASE)
_SLOPE_FALL_SCALE_RE = re.compile(
    r"\b1[ \t]*:[ \t]*(\d{2,4})[ \t]+(?:FALL|SLOPE|GRADIENT|MIN|MAX)\b"
    r"|\b(?:FALL|SLOPE|GRADIENT|MAX|MIN)[ \t]+1[ \t]*:[ \t]*(\d{2,4})\b",
    re.IGNORECASE,
)
_ELEV_DATUM_RE = re.compile(r"\b(FSL|FFL|FCL|TP|CLG|CEILING|JL|HEAD)\s*[:=@]?\s*(\d{4,6}|\d{2,3}\.\d{2,3})\b", re.IGNORECASE)
_JOINERY_AFL_RE = re.compile(r"\bJOINERY\s+(?:HEIGHTS?\s+)?(?:TO\s+BE\s+)?(\d{4})\s*AFL\b", re.IGNORECASE)
_DEGREE_PITCH_RE = re.compile(r"\b(\d{1,2}(?:\.\d{1,2})?)\s*°")
_FLOOR_PLAN_TITLE_RE = re.compile(r"\b(?:GROUND\s+|MAIN\s+|LOWER\s+|UPPER\s+)?FLOOR\s+PLAN\b", re.IGNORECASE)
_NON_FLOOR_PLAN_TITLE_RE = re.compile(
    r"\b(?:ROOF|SITE|SLAB|FOOTING|ELECTRICAL|SETOUT|SET-OUT|REFLECTED\s+CEILING|RCP|DRAINAGE|HYDRAULIC|BRACING|FRAMING)\s+PLAN\b",
    re.IGNORECASE,
)
_EXPLICIT_CEIL_H_RE = re.compile(
    r"(?:\b(?:CEILING|CLG)(?:\s+(?:HT|HEIGHT))?\s*[:=@]?\s*(\d{4}|\d\.\d{1,2})\s*(?:MM|M)?\b"
    r"|\b(\d{4}|\d\.\d{1,2})\s*(?:MM|M)?\s+(?:CEILING|CLG)(?:\s+(?:HT|HEIGHT))?\b)",
    re.IGNORECASE,
)
_ROOF_PITCH_RE = re.compile(
    r"(?:\b(\d{1,2}(?:\.\d)?)\s*°\s*(?:ROOF\s*)?PITCH\b"
    r"|\b(?:ROOF\s*)?PITCH\s*[:=@]?\s*(\d{1,2}(?:\.\d)?)\s*°)",
    re.IGNORECASE,
)
_SLAB_THICK_RE = re.compile(
    r"(?:\b(\d{2,3})\s*MM\s*(?:CONC(?:RETE)?\s*)?SLAB\b"
    r"|\bSLAB\s*(?:THICKNESS)?\s*[:=@]?\s*(\d{2,3})\s*MM\b)",
    re.IGNORECASE,
)
_FLOOR_PLAN_ROOM_TOKENS = frozenset(
    {"BED", "BEDROOM", "KITCHEN", "BATH", "BATHROOM", "LIVING", "GARAGE", "LAUNDRY", "ENSUITE", "DINING", "WC", "ROBE", "PORCH", "ALFRESCO", "MEDIA", "STUDY", "WIR", "PANTRY"}
)
_FLOOR_FINISH_TOKENS = frozenset(
    {"TILES", "TILED", "TILE", "VINYL", "CARPET", "TIMBER", "CONCRETE", "EPOXY", "LAMINATE", "HYBRID"}
)
_EXTERIOR_COVERED_TOKENS = frozenset(
    {"ALFRESCO", "PORCH", "PATIO", "VERANDAH", "VERANDA", "BALCONY", "CARPORT", "DECK", "PORTICO"}
)
_MIN_WALL_LENGTH_M = 0.08
_MIN_WALL_THICKNESS_M = 0.05
_MAX_WALL_THICKNESS_M = 0.60
_DEFAULT_INTERNAL_THICKNESS_MM = 116
_DEFAULT_EXTERNAL_THICKNESS_MM = 140
_DEFAULT_PARTY_THICKNESS_MM = 190
_MIN_ROOM_AREA_M2 = 0.40
# VR-only exterior depth from room clearance is accepted only from this (m) up to the provisional default.
_ROOM_CLEARANCE_MIN_M = 0.07
_MAX_POLYGON_VERTICES = 128


@dataclass(frozen=True)
class DocumentedVerticalEvidence:
    """Source-documented heights, roof pitch, and slab thickness from PDF text/elevations.

    Fail-closed: absent or conflicting readings remain ``None`` / ``"unknown_height"``.
    Ceiling height (``FCL``/``CLG``) is kept strictly distinct from top plate (``TP``).
    """

    wall_height_m: float | None = None
    wall_height_authority: str = "unknown_height"
    wall_height_witness: str = ""
    ceiling_height_m: float | None = None
    ceiling_height_authority: str = "unknown_height"
    ceiling_height_witness: str = ""
    nominal_ceiling_height_m: float | None = None
    nominal_ceiling_authority: str = "unknown_height"
    nominal_ceiling_witness: str = ""
    top_plate_height_m: float | None = None
    top_plate_witness: str = ""
    door_head_height_m: float | None = None
    door_head_witness: str = ""
    roof_pitch_deg: float | None = None
    roof_pitch_witness: str = ""
    slab_thickness_mm: int | None = None
    slab_witness: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "wallHeightM": self.wall_height_m,
            "wallHeightAuthority": self.wall_height_authority,
            "wallHeightWitness": self.wall_height_witness,
            "ceilingHeightM": self.ceiling_height_m,
            "ceilingHeightAuthority": self.ceiling_height_authority,
            "ceilingHeightWitness": self.ceiling_height_witness,
            "nominalCeilingHeightM": self.nominal_ceiling_height_m,
            "nominalCeilingAuthority": self.nominal_ceiling_authority,
            "nominalCeilingWitness": self.nominal_ceiling_witness,
            "topPlateHeightM": self.top_plate_height_m,
            "topPlateWitness": self.top_plate_witness,
            "doorHeadHeightM": self.door_head_height_m,
            "doorHeadWitness": self.door_head_witness,
            "roofPitchDeg": self.roof_pitch_deg,
            "roofPitchWitness": self.roof_pitch_witness,
            "slabThicknessMm": self.slab_thickness_mm,
            "slabWitness": self.slab_witness,
        }


@dataclass(frozen=True)
class SourceWallSegment:
    """One consolidated physical wall segment in local metric plan coordinates."""

    wall_id: str
    role: str  # "exterior", "party_wall", or "internal"
    start_m: tuple[float, float]
    end_m: tuple[float, float]
    thickness_m: float
    native_path_ids: tuple[int, ...] = ()
    layer_name: str = ""
    height_m: float | None = None
    height_authority: str = "unknown_height"
    # Where thickness_m came from. "source_wall_band": a native source wall
    # fill; "provisional_default_vr_only": a default, VR geometry only and
    # never measurement authority; "" when not attributed (legacy rows).
    thickness_authority: str = ""

    @property
    def length_m(self) -> float:
        return math.hypot(self.end_m[0] - self.start_m[0], self.end_m[1] - self.start_m[1])


@dataclass(frozen=True)
class SourceOpeningCandidate:
    """One traced opening candidate projected onto local metric plan coordinates."""

    opening_id: str
    opening_kind: str  # "door", "window", or "passage"
    family: str  # "external_swing", "external_sliding", "garage", "internal_swing", "internal_passage", "cavity_slider", "robe_slider", "window"
    center_m: tuple[float, float]
    width_m: float
    horizontal: bool
    topology_only: bool = True
    physical_opening_authenticated: bool = False
    native_path_ids: tuple[int, ...] = ()
    door_mechanism: str | None = None  # "hinged", "sliding", or None
    host_wall_path_ids: tuple[int, ...] = ()  # canonical threshold wall witnesses, not opening-symbol paths


@dataclass(frozen=True)
class RejectedRoomDiagnostic:
    """Explicit reason-coded diagnostic for every skipped room ring (no silent drops)."""

    ring_index: int
    record_id: str
    area_m2: float
    reason_code: str
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "ringIndex": self.ring_index,
            "recordId": self.record_id,
            "areaM2": round(self.area_m2, 4),
            "reasonCode": self.reason_code,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class SourceRoomPolygon:
    """One actual closed room polygon from traced wall rings (zero fabricated closures)."""

    room_id: str
    polygon_m: tuple[tuple[float, float], ...]
    area_m2: float
    bbox_m: tuple[float, float, float, float]
    triangles_m: tuple[tuple[tuple[float, float], tuple[float, float], tuple[float, float]], ...]
    label: str = ""
    floor_finish_hint: str = ""
    space_class: str = "internal"  # "internal", "exterior_covered", or "exterior_uncovered"
    ceiling_profile: str = "flat"  # "flat" or "raked"
    wall_path_ids: tuple[int, ...] = ()
    closure_ids: tuple[str, ...] = ()
    interior_holes_m: tuple[tuple[tuple[float, float], ...], ...] = ()
    # Area of the traced ring before polygon simplification; ``area_m2`` is the exported polygon's own area.
    traced_area_m2: float | None = None


@dataclass(frozen=True)
class ClassifiedSheetInfo:
    """Universal per-page architectural sheet classification (zero hardcoded page numbers)."""

    page_index: int
    sheet_kind: str  # "floor_plan", "roof_plan", "elevation", "section", "rcp", "structural", "site_plan", "electrical", "schedule_or_notes", "other"
    storey_label: str = ""
    is_outlined_text: bool = False
    has_floor_plan_scale: bool = False
    wall_plan_score: float = 0.0


@dataclass(frozen=True)
class DiscoveredFloorPlanPage:
    """One authenticated architectural building-level floor plan discovered in a PDF."""

    page_index: int
    storey_index: int
    level_id: str
    storey_label: str
    is_outlined_text: bool = False
    wall_plan_score: float = 0.0


@dataclass(frozen=True)
class ExtractedSourcePlanGeometry:
    """Complete source-bound plan geometry ready for VR review & optional local design copy."""

    source_sha256: str
    file_name: str
    page_index: int
    scale_ratio: float
    m_per_pt: float
    origin_pdf_pts: tuple[float, float]
    footprint_extent_m: tuple[float, float]
    walls: tuple[SourceWallSegment, ...]
    openings: tuple[SourceOpeningCandidate, ...]
    rooms: tuple[SourceRoomPolygon, ...]
    rejected_rooms: tuple[RejectedRoomDiagnostic, ...] = ()
    vertical_evidence: DocumentedVerticalEvidence = field(default_factory=DocumentedVerticalEvidence)
    trace_summary: Mapping[str, Any] = field(default_factory=dict)
    scale_authority: str = "printed_text"  # "printed_text", "outlined_ocr_agreed", or "user_confirmed_override"
    level_id: str = "level-1"
    storey_label: str = ""
    stair_voids: tuple[dict[str, Any], ...] = ()
    native_swing_arcs: tuple = ()

    def inventory_summary(self) -> dict[str, Any]:
        by_role: dict[str, int] = {}
        for w in self.walls:
            by_role[w.role] = by_role.get(w.role, 0) + 1
        by_family: dict[str, int] = {}
        by_kind: dict[str, int] = {}
        topo_only_count = 0
        phys_auth_count = 0
        for o in self.openings:
            by_family[o.family] = by_family.get(o.family, 0) + 1
            by_kind[o.opening_kind] = by_kind.get(o.opening_kind, 0) + 1
            if o.physical_opening_authenticated:
                phys_auth_count += 1
            if o.topology_only:
                topo_only_count += 1
        rej_counts: dict[str, int] = {}
        for r in self.rejected_rooms:
            rej_counts[r.reason_code] = rej_counts.get(r.reason_code, 0) + 1
        internal_rooms = [r for r in self.rooms if r.space_class == "internal"]
        ext_covered = [r for r in self.rooms if r.space_class == "exterior_covered"]
        ext_uncovered = [r for r in self.rooms if r.space_class == "exterior_uncovered"]
        flat_rooms = [r for r in internal_rooms if r.ceiling_profile == "flat"]
        raked_rooms = [r for r in internal_rooms if r.ceiling_profile == "raked"]

        # Exact Shapely clipped set-difference area reconciliation & common footprint parity.
        from shapely.geometry import LineString as _LineString
        from shapely.ops import unary_union as _unary_union

        room_polys: list[Any] = []
        poly_area_sum = 0.0
        outer_area_sum = 0.0
        holes_area_sum = 0.0
        for r in internal_rooms:
            if len(r.polygon_m) >= 3:
                outer_sp = ShapelyPolygon(r.polygon_m).buffer(0)
                if not outer_sp.is_empty and outer_sp.area > 0:
                    outer_area_sum += float(outer_sp.area)
                valid_holes = [list(h) for h in r.interior_holes_m if len(h) >= 3]
                sp = ShapelyPolygon(r.polygon_m, valid_holes).buffer(0)
                if not sp.is_empty and sp.area > 0:
                    room_polys.append(sp)
                    poly_area_sum += float(sp.area)
                    holes_area_sum += max(0.0, float(outer_sp.area) - float(sp.area))
        room_union_geom = _unary_union(room_polys) if room_polys else ShapelyPolygon()
        room_union_m2 = float(room_union_geom.area)
        room_overlap_m2 = max(0.0, poly_area_sum - room_union_m2)

        wall_polys: list[Any] = []
        for w in self.walls:
            if w.length_m >= _MIN_WALL_LENGTH_M:
                wall_polys.append(_LineString([w.start_m, w.end_m]).buffer(0.5 * w.thickness_m, cap_style=2))
        wall_union_geom = _unary_union(wall_polys) if wall_polys else ShapelyPolygon()
        wall_union_m2 = float(wall_union_geom.area)

        gross_footprint_m2: float | None = None
        wall_in_fp_m2: float | None = None
        room_in_fp_m2: float | None = None
        wall_room_overlap_in_fp_m2: float | None = None
        net_residual_m2: float | None = None
        residual_top_components: list[dict[str, Any]] = []
        ext_pts = self.trace_summary.get("external_wall_path_points") if isinstance(self.trace_summary, Mapping) else None
        if ext_pts and len(ext_pts) >= 4:
            ox, oy = self.origin_pdf_pts
            fp_pts = [((float(p[0]) - ox) * self.m_per_pt, (float(p[1]) - oy) * self.m_per_pt) for p in ext_pts]
            fp_poly = ShapelyPolygon(fp_pts).buffer(0)
            if not fp_poly.is_empty and fp_poly.area > 1.0:
                gross_footprint_m2 = round(float(fp_poly.area), 3)
                w_in = wall_union_geom.intersection(fp_poly)
                r_in = room_union_geom.intersection(fp_poly)
                wr_ov = w_in.intersection(r_in)
                covered = _unary_union([w_in, r_in])
                residual = fp_poly.difference(covered)
                wall_in_fp_m2 = round(float(w_in.area), 3)
                room_in_fp_m2 = round(float(r_in.area), 3)
                wall_room_overlap_in_fp_m2 = round(float(wr_ov.area), 3)
                net_residual_m2 = round(float(residual.area), 3)
                res_parts = list(residual.geoms) if hasattr(residual, "geoms") else ([residual] if not residual.is_empty else [])
                res_parts.sort(key=lambda g: -float(g.area))
                for part in res_parts[:5]:
                    if float(part.area) < 0.05:
                        continue
                    bx0, by0, bx1, by1 = part.bounds
                    residual_top_components.append(
                        {
                            "areaM2": round(float(part.area), 3),
                            "widthM": round(float(bx1 - bx0), 3),
                            "heightM": round(float(by1 - by0), 3),
                        }
                    )

        raw_internal_sum = sum(r.area_m2 for r in internal_rooms)
        flat_proj_m2 = sum(r.area_m2 for r in flat_rooms)
        raked_proj_m2 = sum(r.area_m2 for r in raked_rooms)
        pitch = self.vertical_evidence.roof_pitch_deg
        raked_actual_m2 = (
            round(raked_proj_m2 / math.cos(math.radians(pitch)), 3)
            if (raked_proj_m2 > 0.0 and pitch is not None and 0.0 < pitch < 75.0)
            else None
        )
        return {
            "source_sha256": self.source_sha256,
            "level_id": self.level_id,
            "storey_label": self.storey_label,
            "page_index": self.page_index,
            "scale_ratio": self.scale_ratio,
            "scale_authority": self.scale_authority,
            "footprint_extent_m": [round(self.footprint_extent_m[0], 3), round(self.footprint_extent_m[1], 3)],
            "wall_count": len(self.walls),
            "walls_by_role": by_role,
            "opening_count": len(self.openings),
            "openings_by_family": by_family,
            "opening_census": {
                "total": len(self.openings),
                "by_kind": by_kind,
                "by_family": by_family,
                "topology_only_count": topo_only_count,
                "physical_authenticated_count": phys_auth_count,
            },
            "room_count": len(self.rooms),
            "internal_room_count": len(internal_rooms),
            "internal_room_area_m2": round(raw_internal_sum, 3),
            # Exported-polygon area vs. traced-ring area, so a change of area definition stays visible.
            "internal_room_traced_area_m2": (
                round(sum(r.traced_area_m2 for r in internal_rooms), 3)
                if internal_rooms and all(r.traced_area_m2 is not None for r in internal_rooms)
                else None
            ),
            "internal_room_outer_area_m2": round(outer_area_sum, 3),
            "internal_room_holes_area_m2": round(holes_area_sum, 3),
            "internal_room_polygon_area_m2": round(poly_area_sum, 3),
            "simplification_delta_m2": round(poly_area_sum - raw_internal_sum, 3),
            "internal_room_union_m2": round(room_union_m2, 3),
            "room_overlap_m2": round(room_overlap_m2, 3),
            "common_footprint_summary": {
                "outer_polygon_area_m2": round(outer_area_sum, 3),
                "interior_holes_area_m2": round(holes_area_sum, 3),
                "net_projected_area_m2": round(poly_area_sum, 3),
                "flat_ceiling_projected_area_m2": round(flat_proj_m2, 3),
                "raked_ceiling_projected_area_m2": round(raked_proj_m2, 3),
                "raked_ceiling_actual_surface_area_m2": raked_actual_m2,
                "roof_pitch_deg": pitch,
            },
            "wall_union_m2": round(wall_union_m2, 3),
            "exterior_wall_thickness_authority_counts": {
                k: sum(1 for w in self.walls if w.role == "exterior" and (w.thickness_authority or "unattributed") == k)
                for k in sorted({(w.thickness_authority or "unattributed") for w in self.walls if w.role == "exterior"})
            },
            "gross_footprint_m2": gross_footprint_m2,
            "wall_in_footprint_m2": wall_in_fp_m2,
            "room_in_footprint_m2": room_in_fp_m2,
            "wall_room_overlap_in_footprint_m2": wall_room_overlap_in_fp_m2,
            "net_residual_m2": net_residual_m2,
            "residual_top_components_m2": residual_top_components,
            "raked_room_count": len(raked_rooms),
            "raked_room_projected_area_m2": round(raked_proj_m2, 3),
            "exterior_covered_count": len(ext_covered),
            "exterior_covered_area_m2": round(sum(r.area_m2 for r in ext_covered), 3),
            "exterior_uncovered_count": len(ext_uncovered),
            "exterior_uncovered_area_m2": round(sum(r.area_m2 for r in ext_uncovered), 3),
            "stair_void_count": len(self.stair_voids),
            "total_room_area_m2": round(sum(r.area_m2 for r in self.rooms), 3),
            "total_floor_triangles": sum(len(r.triangles_m) for r in self.rooms),
            "rejected_room_count": len(self.rejected_rooms),
            "rejected_room_reasons": rej_counts,
            "vertical_evidence": self.vertical_evidence.to_dict(),
        }


def _signed_area_2d(pts: Sequence[tuple[float, float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    total = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        total += x0 * y1 - x1 * y0
    return 0.5 * total


def simplify_polygon_ring(
    pts: Sequence[tuple[float, float]],
    *,
    collinear_tol_m: float = 0.02,
    min_edge_m: float = 0.06,
    max_vertices: int = _MAX_POLYGON_VERTICES,
) -> tuple[tuple[float, float], ...]:
    """Remove short edges, collinear vertices, and reversal spikes while preserving true corners."""
    cleaned: list[tuple[float, float]] = []
    for x, y in pts:
        p = (round(float(x), 3), round(float(y), 3))
        if not cleaned or math.hypot(p[0] - cleaned[-1][0], p[1] - cleaned[-1][1]) >= min_edge_m:
            cleaned.append(p)
    while len(cleaned) >= 3 and math.hypot(cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]) < min_edge_m:
        cleaned.pop()
    if len(cleaned) < 3:
        return tuple(cleaned)

    # Iteratively drop short edges, collinear intermediate vertices, and 180-degree reversal spikes.
    changed = True
    while changed and len(cleaned) > 3:
        changed = False
        nxt: list[tuple[float, float]] = []
        n = len(cleaned)
        for i in range(n):
            a = cleaned[(i - 1) % n]
            b = cleaned[i]
            c = cleaned[(i + 1) % n]
            if math.hypot(b[0] - a[0], b[1] - a[1]) < min_edge_m:
                changed = True
                continue
            abx, aby = b[0] - a[0], b[1] - a[1]
            acx, acy = c[0] - a[0], c[1] - a[1]
            ac_len = math.hypot(acx, acy)
            if ac_len < 1e-9:
                changed = True
                continue
            perp = abs(abx * acy - aby * acx) / ac_len
            if perp <= collinear_tol_m:
                changed = True
                continue
            # Drop 180-degree reversal spikes (a->b->c folding back onto itself).
            dot_rev = (a[0] - b[0]) * (c[0] - b[0]) + (a[1] - b[1]) * (c[1] - b[1])
            if abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])) <= 1e-6 and dot_rev > 1e-6:
                changed = True
                continue
            nxt.append(b)
        if len(nxt) >= 3:
            cleaned = nxt
        else:
            break

    # If a complex polygon still exceeds max_vertices, progressively relax tolerance.
    tol = collinear_tol_m
    while len(cleaned) > max_vertices and tol < 0.25:
        tol *= 1.6
        reduced: list[tuple[float, float]] = []
        n = len(cleaned)
        for i in range(n):
            a = cleaned[(i - 1) % n]
            b = cleaned[i]
            c = cleaned[(i + 1) % n]
            ac_len = math.hypot(c[0] - a[0], c[1] - a[1])
            if ac_len < 1e-9:
                continue
            perp = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / ac_len
            if perp <= tol and len(cleaned) - (i - len(reduced)) > 3:
                continue
            reduced.append(b)
        if len(reduced) >= 3 and len(reduced) < len(cleaned):
            cleaned = reduced
        else:
            break

    return tuple(cleaned[:max_vertices])


def triangulate_polygon_2d(
    pts: Sequence[tuple[float, float]],
    holes: Sequence[Sequence[tuple[float, float]]] = (),
) -> tuple[tuple[tuple[float, float], tuple[float, float], tuple[float, float]], ...]:
    """Hole-aware triangulation for arbitrary simple (including concave/L-shaped) polygons.

    When interior holes/structural exclusions are supplied, triangulation is
    computed strictly on the punched polygon ``Polygon(outer, holes)`` so NO
    triangle ever covers an excluded interior hole.
    """
    valid_holes = [list(h) for h in holes if len(h) >= 3]
    if valid_holes:
        poly = ShapelyPolygon(pts, valid_holes).buffer(0)
        if poly.is_empty or poly.area <= 1e-6:
            return ()
        try:
            from shapely import constrained_delaunay_triangles

            tri_coll = constrained_delaunay_triangles(poly)
            raw_tris = list(tri_coll.geoms) if hasattr(tri_coll, "geoms") else [tri_coll]
        except (ImportError, ValueError, RuntimeError):
            raw_tris = list(shapely_triangulate(poly))
        out_tris: list[tuple[tuple[float, float], tuple[float, float], tuple[float, float]]] = []
        for t in raw_tris:
            if not isinstance(t, ShapelyPolygon) or t.area <= 1e-7:
                continue
            if not poly.contains(t.representative_point()):
                continue
            coords = list(t.exterior.coords)[:3]
            if len(coords) == 3:
                out_tris.append(
                    (
                        (float(coords[0][0]), float(coords[0][1])),
                        (float(coords[1][0]), float(coords[1][1])),
                        (float(coords[2][0]), float(coords[2][1])),
                    )
                )
        return tuple(out_tris)

    ring = list(pts)
    if len(ring) < 3:
        return ()
    # Ensure CCW winding for standard ear test.
    if _signed_area_2d(ring) < 0:
        ring.reverse()

    def _cross(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def _point_in_tri(
        p: tuple[float, float],
        a: tuple[float, float],
        b: tuple[float, float],
        c: tuple[float, float],
    ) -> bool:
        c1 = _cross(a, b, p)
        c2 = _cross(b, c, p)
        c3 = _cross(c, a, p)
        return c1 >= -1e-9 and c2 >= -1e-9 and c3 >= -1e-9

    tris: list[tuple[tuple[float, float], tuple[float, float], tuple[float, float]]] = []
    guard = len(ring) * len(ring) + 16
    while len(ring) > 3 and guard > 0:
        guard -= 1
        ear_found = False
        n = len(ring)
        for i in range(n):
            a = ring[(i - 1) % n]
            b = ring[i]
            c = ring[(i + 1) % n]
            if _cross(a, b, c) <= 1e-9:
                continue
            if any(
                ring[j] not in (a, b, c) and _point_in_tri(ring[j], a, b, c)
                for j in range(n)
            ):
                continue
            tris.append((a, b, c))
            ring.pop(i)
            ear_found = True
            break
        if not ear_found:
            break
    if len(ring) == 3 and abs(_cross(ring[0], ring[1], ring[2])) > 1e-9:
        tris.append((ring[0], ring[1], ring[2]))
    return tuple(tris)


# Storage words that authenticate a sliding gap as a robe/cupboard slider.
_STORAGE_STEMS = ("ROBE", "WARDROBE", "LINEN", "PANTRY", "CUPBOARD", "STORE")
_CALLOUT_WORD_RE = re.compile(r"[A-Z0-9]+")


def _callout_words(texts: Any) -> tuple[str, ...]:
    """Uppercase alphanumeric words of nearby plan text (never a joined substring soup)."""
    return tuple(w for t in texts for w in _CALLOUT_WORD_RE.findall(str(t).upper()))


def _callout_hit(
    words: Sequence[str], *, codes: Sequence[str] = (), stems: Sequence[str] = ()
) -> bool:
    """True when a nearby word IS an opening callout.

    ``codes`` match a whole word, optionally followed by a schedule number and
    suffix (``AW``, ``AW1``, ``SGW02A``); ``stems`` match the start of a word
    (``SLID`` -> ``SLIDING``). "DRAWERS" is not an ``AW`` window and
    "WINTER" is not a ``WIN`` window.
    """
    for word in words:
        for code in codes:
            if word == code or re.fullmatch(re.escape(code) + r"\d+[A-Z]?", word):
                return True
        if any(word.startswith(stem) for stem in stems):
            return True
    return False


def consolidate_wall_segments(
    segments: Sequence[SourceWallSegment],
    *,
    lateral_tol_m: float = 0.09,
    gap_tol_m: float = 0.08,
    angle_tol_deg: float = 3.0,
) -> tuple[SourceWallSegment, ...]:
    """Merge collinear touching/overlapping wall fragments while retaining all native path IDs.

    Never bridges across doorways (> ``gap_tol_m``) and never merges walls of
    different structural roles (``exterior``, ``party_wall``, ``internal``).
    """
    cos_tol = math.cos(math.radians(angle_tol_deg))

    def compatible_band(a, d, thickness, t0, t1, path_ids):
        separation = abs(a["d"]-d)
        if separation > max(lateral_tol_m, 0.6*max(a["thickness_m"],thickness)):
            return False
        # Never collapse distinct, side-by-side source-owned internal bands.
        # Preserve established consolidation for overlapping bodies, mitered
        # end fragments, exterior-ring offsets and provisional raster rows.
        if (a["role"] == "internal" and a["path_ids"] and path_ids
                and a["path_ids"].isdisjoint(path_ids)
                and min(a["t1"],t1)-max(a["t0"],t0) > .15
                and separation > (a["thickness_m"]+thickness)/2 + .002):
            return False
        return True
    # Represent each segment as canonical direction (ux, uy) with ux > 0 or (ux == 0 and uy > 0).
    groups: list[dict[str, Any]] = []

    def _canonical(seg: SourceWallSegment):
        dx = seg.end_m[0] - seg.start_m[0]
        dy = seg.end_m[1] - seg.start_m[1]
        length = math.hypot(dx, dy)
        if length < _MIN_WALL_LENGTH_M:
            return None
        ux, uy = dx / length, dy / length
        if ux < -1e-9 or (abs(ux) <= 1e-9 and uy < 0):
            ux, uy = -ux, -uy
        # Normal coordinate d = -uy * x + ux * y; axial projection t = ux * x + uy * y.
        nx, ny = -uy, ux
        d = nx * seg.start_m[0] + ny * seg.start_m[1]
        t0 = ux * seg.start_m[0] + uy * seg.start_m[1]
        t1 = ux * seg.end_m[0] + uy * seg.end_m[1]
        if t1 < t0:
            t0, t1 = t1, t0
        return ux, uy, d, t0, t1

    prepared = []
    for seg in segments:
        c = _canonical(seg)
        if c is not None:
            prepared.append((seg, *c))

    # Deterministic order: role, normal offset, axial start.
    prepared.sort(key=lambda item: (item[0].role, round(item[3], 2), item[4]))

    for seg, ux, uy, d, t0, t1 in prepared:
        matched_group = None
        for g in groups:
            if g["role"] != seg.role:
                continue
            dot = abs(g["ux"] * ux + g["uy"] * uy)
            if dot < cos_tol:
                continue
            if not compatible_band(g,d,seg.thickness_m,t0,t1,set(seg.native_path_ids)):
                continue
            # Check axial overlap or tight touch (never bridge doorways).
            if t0 <= g["t1"] + gap_tol_m and t1 >= g["t0"] - gap_tol_m:
                matched_group = g
                break
        if matched_group is None:
            groups.append(
                {
                    "role": seg.role,
                    "ux": ux,
                    "uy": uy,
                    "d": d,
                    "t0": t0,
                    "t1": t1,
                    "thickness_m": seg.thickness_m,
                    "thickness_weight": t1 - t0,
                    "path_ids": set(seg.native_path_ids),
                    "layer_name": seg.layer_name,
                    "height_m": seg.height_m,
                    "height_authority": seg.height_authority,
                    "thickness_authorities": [seg.thickness_authority],
                }
            )
        else:
            w_old = matched_group["thickness_weight"]
            w_new = t1 - t0
            total_w = w_old + w_new
            matched_group["d"] = (matched_group["d"] * w_old + d * w_new) / total_w
            matched_group["thickness_m"] = (
                matched_group["thickness_m"] * w_old + seg.thickness_m * w_new
            ) / total_w
            matched_group["thickness_weight"] = total_w
            matched_group["t0"] = min(matched_group["t0"], t0)
            matched_group["t1"] = max(matched_group["t1"], t1)
            matched_group["path_ids"].update(seg.native_path_ids)
            matched_group["thickness_authorities"].append(seg.thickness_authority)
            if not matched_group["layer_name"] and seg.layer_name:
                matched_group["layer_name"] = seg.layer_name

    # Second pass: merge any chains that became adjacent after first-pass expansion.
    merged = True
    while merged:
        merged = False
        i = 0
        while i < len(groups):
            j = i + 1
            while j < len(groups):
                a, b = groups[i], groups[j]
                if (
                    a["role"] == b["role"]
                    and abs(a["ux"] * b["ux"] + a["uy"] * b["uy"]) >= cos_tol
                    and compatible_band(a,b["d"],b["thickness_m"],b["t0"],b["t1"],b["path_ids"])
                    and b["t0"] <= a["t1"] + gap_tol_m
                    and b["t1"] >= a["t0"] - gap_tol_m
                ):
                    wa, wb = a["thickness_weight"], b["thickness_weight"]
                    a["d"] = (a["d"] * wa + b["d"] * wb) / (wa + wb)
                    a["thickness_m"] = (a["thickness_m"] * wa + b["thickness_m"] * wb) / (wa + wb)
                    a["thickness_weight"] = wa + wb
                    a["t0"] = min(a["t0"], b["t0"])
                    a["t1"] = max(a["t1"], b["t1"])
                    a["path_ids"].update(b["path_ids"])
                    a["thickness_authorities"].extend(b["thickness_authorities"])
                    groups.pop(j)
                    merged = True
                    continue
                j += 1
            i += 1

    out: list[SourceWallSegment] = []
    for idx, g in enumerate(groups, start=1):
        ux, uy, d = g["ux"], g["uy"], g["d"]
        nx, ny = -uy, ux
        p0 = (round(ux * g["t0"] + nx * d, 4), round(uy * g["t0"] + ny * d, 4))
        p1 = (round(ux * g["t1"] + nx * d, 4), round(uy * g["t1"] + ny * d, 4))
        if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < _MIN_WALL_LENGTH_M:
            continue
        out.append(
            SourceWallSegment(
                wall_id=f"{g['role']}-wall-{idx:03d}",
                role=g["role"],
                start_m=p0,
                end_m=p1,
                thickness_m=round(min(_MAX_WALL_THICKNESS_M, max(_MIN_WALL_THICKNESS_M, g["thickness_m"])), 4),
                native_path_ids=tuple(sorted(g["path_ids"])),
                layer_name=g["layer_name"],
                height_m=g["height_m"],
                height_authority=g["height_authority"],
                thickness_authority=merged_thickness_authority(g["thickness_authorities"]),
            )
        )
    return tuple(out)


def _detect_printed_scale_ratio_with_authority(
    page: fitz.Page,
    *,
    source_sha256: str = "",
    page_index: int = 0,
    ocr_callable: Any = None,
) -> tuple[float, str]:
    """Read printed architectural drawing scale and return ``(ratio, scale_authority)``.

    Ignores shower/drainage fall slopes (e.g. ``MAX 1:80 FALL``). For
    outlined-text vector PDFs (no native text in the drawing body), reuses
    ``pb_source_vector_outlined_text_ocr_shadow`` on bounded title-block clips
    when an OCR backend is available, and fails closed with
    ``source_plan_outlined_text_scale_unauthenticated`` otherwise (never
    fabricating a scale ratio).
    """

    def _parse_scale_from_text(text_str: str) -> float | None:
        explicit_matches = [
            float(m) for m in _EXPLICIT_SCALE_RATIO_RE.findall(text_str) if 10.0 <= float(m) <= 2000.0
        ]
        if explicit_matches:
            return explicit_matches[-1]
        cleaned = _SLOPE_FALL_SCALE_RE.sub(" ", text_str)
        bare_matches = [float(m) for m in _SCALE_RATIO_RE.findall(cleaned) if 10.0 <= float(m) <= 2000.0]
        if bare_matches:
            plan_scales = [s for s in bare_matches if 50.0 <= s <= 200.0]
            return plan_scales[0] if plan_scales else bare_matches[0]
        return None

    text = page.get_text("text")
    parsed = _parse_scale_from_text(text)
    if parsed is not None:
        return parsed, "printed_text"

    # Check if this is an outlined-text CAD sheet (reusing repo outlined-text shadow module).
    from pb_source_vector_outlined_text_ocr_shadow import (
        detect_outlined_text_drawing_body,
        extract_vector_outlined_text_multi_dpi_shadow,
    )

    assessment = detect_outlined_text_drawing_body(page, page_index=page_index)
    if assessment.outlined_text_suspected:
        if source_sha256 and len(source_sha256) >= 16:
            w, h = float(page.rect.width), float(page.rect.height)
            titleblock_clips = (
                (w * 0.65, h * 0.80, w, h),
                (0.0, h * 0.82, w, h),
            )
            for clip_box in titleblock_clips:
                try:
                    ocr_res = extract_vector_outlined_text_multi_dpi_shadow(
                        page=page,
                        source_sha256=source_sha256,
                        page_index=page_index,
                        region_bbox_pts=clip_box,
                        render_dpis=(216, 288),
                        ocr_callable=ocr_callable,
                    )
                except (ImportError, OSError, RuntimeError):
                    break
                if ocr_res.agreed_tokens:
                    joined = " ".join(t.normalized_text for t in ocr_res.agreed_tokens)
                    ocr_scale = _parse_scale_from_text(joined)
                    if ocr_scale is not None:
                        return ocr_scale, "outlined_ocr_agreed"
        raise ValueError("source_plan_outlined_text_scale_unauthenticated")

    raise ValueError("source_plan_printed_scale_ratio_not_found")


def _detect_printed_scale_ratio(
    page: fitz.Page,
    *,
    source_sha256: str = "",
    page_index: int = 0,
    ocr_callable: Any = None,
) -> float:
    ratio, _auth = _detect_printed_scale_ratio_with_authority(
        page,
        source_sha256=source_sha256,
        page_index=page_index,
        ocr_callable=ocr_callable,
    )
    return ratio


# An opening candidate whose centreline is at least this fraction solid wall is rejected.
_WALLED_GAP_COVERAGE = 0.8
# Raster wall ink: dark poché below this grey level.
_POCHE_DARK_MAX = 90
# Edge strokes enclosing a poché band may be antialiased up to this grey level.
_POCHE_EDGE_MAX = 130
# Mid-tone poché (coloured or grey wall fill) lies in [_POCHE_DARK_MAX, this); lighter is room fill/paper.
_POCHE_MID_MAX = 185
# A mid-tone band counts as wall only when dark edges enclose it within this thickness.
_MAX_POCHE_BAND_THICKNESS_M = 0.35


# Door-swing arc evidence: sampled angles (deg) along the quarter arc, the radial band (fractions of
# the gap, tolerating the hinge sitting on a wall face rather than the centreline) and the share of
# angles that must find ink inside that band.
_SWING_ARC_ANGLES_DEG = tuple(range(15, 80, 5))
_SWING_ARC_RADIUS_FRACTIONS = (0.90, 0.93, 0.96, 0.99, 1.02, 1.05, 1.08)
_SWING_ARC_MIN_HIT = 0.75


def _raster_swing_arc_evidence(ink: Any, cx_px: float, cy_px: float, span_px: float, *, horizontal: bool) -> bool:
    """True when a quarter-circle of ink pivots on either jamb of a gap, on either side.

    A drafted swing door shows its leaf sweep as an arc of radius about the
    leaf width, centred on the hinge jamb, from the closed position (along the
    wall towards the other jamb) to fully open (perpendicular to the wall).
    For each sampled angle the arc counts as present when ink lies anywhere in
    the radial band ``_SWING_ARC_RADIUS_FRACTIONS``. ``ink`` is a binary raster
    of dark ink (non-zero = ink), dilated by the caller to tolerate thin
    antialiased strokes; light hatch must be excluded by the caller's
    threshold. No arc on any of the four hinge/side combinations means the
    gap has no swing-door evidence.
    """
    import numpy as np

    h_img, w_img = ink.shape[:2]
    half = 0.5 * span_px
    if horizontal:
        hinges = (((cx_px - half, cy_px), (1.0, 0.0)), ((cx_px + half, cy_px), (-1.0, 0.0)))
        normals = ((0.0, 1.0), (0.0, -1.0))
    else:
        hinges = (((cx_px, cy_px - half), (0.0, 1.0)), ((cx_px, cy_px + half), (0.0, -1.0)))
        normals = ((1.0, 0.0), (-1.0, 0.0))
    angles = np.radians(np.asarray(_SWING_ARC_ANGLES_DEG, dtype=float))
    radii = span_px * np.asarray(_SWING_ARC_RADIUS_FRACTIONS, dtype=float)
    cos_a, sin_a = np.cos(angles)[:, None], np.sin(angles)[:, None]
    for (hx, hy), (ax, ay) in hinges:
        for nx, ny in normals:
            xs = np.rint(hx + radii[None, :] * (cos_a * ax + sin_a * nx)).astype(int)
            ys = np.rint(hy + radii[None, :] * (cos_a * ay + sin_a * ny)).astype(int)
            if xs.min() < 0 or ys.min() < 0 or xs.max() >= w_img or ys.max() >= h_img:
                continue
            per_angle = (ink[ys, xs] > 0).any(axis=1)
            if float(np.mean(per_angle)) >= _SWING_ARC_MIN_HIT:
                return True
    return False


_SWING_ARC_RING_FRACTIONS = tuple(round(0.84 + 0.02 * i, 2) for i in range(16))
_SWING_ARC_RING_WIDTH_BINS = 3
# Inside the sweep a door needs clear floor: at most this fraction of samples
# in the sector (radius 25-80 % of the leaf, 10-80 degrees) may be dark ink.
_SWING_SECTOR_MAX_INK = 0.5
_SWING_SECTOR_RADIUS_FRACTIONS = tuple(round(0.25 + 0.05 * i, 2) for i in range(12))
_SWING_SECTOR_ANGLES_DEG = tuple(range(10, 81, 5))


def _raster_exterior_swing_arc_evidence(ink: Any, cx_px: float, cy_px: float, span_px: float, *, horizontal: bool) -> bool:
    """Stricter swing evidence for a gap in the exterior wall.

    An exterior gap is otherwise typed a window, so a hinged door needs more
    than ink somewhere in the radial band: the same hinge/side must also show
    a *concentric* sweep, with the hits at one radius (within
    ``_SWING_ARC_RING_WIDTH_BINS`` adjacent 2 % bins) for at least
    ``_SWING_ARC_MIN_HIT`` of the sampled angles. Straight hatch or stripe
    edges crossing the band hit at a different radius at every angle and fail.
    The swept sector inside the arc must also be mostly clear floor
    (``_SWING_SECTOR_MAX_INK``), which rejects dense hatching whose lines run
    tangent to the ring. The internal-door test (``_raster_swing_arc_evidence``) is unchanged.
    """
    import numpy as np

    h_img, w_img = ink.shape[:2]
    half = 0.5 * span_px
    if horizontal:
        hinges = (((cx_px - half, cy_px), (1.0, 0.0)), ((cx_px + half, cy_px), (-1.0, 0.0)))
        normals = ((0.0, 1.0), (0.0, -1.0))
    else:
        hinges = (((cx_px, cy_px - half), (0.0, 1.0)), ((cx_px, cy_px + half), (0.0, -1.0)))
        normals = ((1.0, 0.0), (-1.0, 0.0))
    angles = np.radians(np.asarray(_SWING_ARC_ANGLES_DEG, dtype=float))
    cos_a, sin_a = np.cos(angles)[:, None], np.sin(angles)[:, None]
    band = span_px * np.asarray(_SWING_ARC_RADIUS_FRACTIONS, dtype=float)
    ring = span_px * np.asarray(_SWING_ARC_RING_FRACTIONS, dtype=float)
    k = _SWING_ARC_RING_WIDTH_BINS

    sector = span_px * np.asarray(_SWING_SECTOR_RADIUS_FRACTIONS, dtype=float)
    s_ang = np.radians(np.asarray(_SWING_SECTOR_ANGLES_DEG, dtype=float))
    cos_s, sin_s = np.cos(s_ang)[:, None], np.sin(s_ang)[:, None]

    def _hits(hx: float, hy: float, ax: float, ay: float, nx: float, ny: float, radii: Any, c: Any = cos_a, s: Any = sin_a) -> Any:
        xs = np.rint(hx + radii[None, :] * (c * ax + s * nx)).astype(int)
        ys = np.rint(hy + radii[None, :] * (c * ay + s * ny)).astype(int)
        if xs.min() < 0 or ys.min() < 0 or xs.max() >= w_img or ys.max() >= h_img:
            return None
        return ink[ys, xs] > 0

    for (hx, hy), (ax, ay) in hinges:
        for nx, ny in normals:
            base = _hits(hx, hy, ax, ay, nx, ny, band)
            if base is None or float(np.mean(base.any(axis=1))) < _SWING_ARC_MIN_HIT:
                continue
            fine = _hits(hx, hy, ax, ay, nx, ny, ring)
            inner = _hits(hx, hy, ax, ay, nx, ny, sector, cos_s, sin_s)
            if fine is None or inner is None or float(np.mean(inner)) > _SWING_SECTOR_MAX_INK:
                continue
            for i in range(fine.shape[1] - k + 1):
                if float(np.mean(fine[:, i : i + k].any(axis=1))) >= _SWING_ARC_MIN_HIT:
                    return True
    return False


def _enclosed_without_light(edge: Any, light: Any, k: int, axis: int) -> Any:
    """True where an edge pixel lies on BOTH sides along ``axis`` within ``k`` px, with no light pixel between."""
    import numpy as np

    def _side(step: int) -> Any:
        found = np.zeros(edge.shape, dtype=bool)
        alive = np.ones(edge.shape, dtype=bool)
        for d in range(1, k + 1):
            e = np.zeros(edge.shape, dtype=bool)
            li = np.ones(edge.shape, dtype=bool)
            src = [slice(None)] * 2
            dst = [slice(None)] * 2
            if step > 0:
                src[axis], dst[axis] = slice(d, None), slice(None, -d)
            else:
                src[axis], dst[axis] = slice(None, -d), slice(d, None)
            e[tuple(dst)] = edge[tuple(src)]
            li[tuple(dst)] = light[tuple(src)]
            found |= alive & e
            alive &= ~li & ~e
            if not alive.any():
                break
        return found

    return _side(-1) & _side(1)


def _poche_wall_band_masks(img: Any, max_band_px: int) -> tuple[Any, Any]:
    """Wall-ink masks for horizontal and vertical walls of a greyscale raster plan.

    Dark pixels always count. A mid-tone pixel counts for a horizontal wall
    only when edge ink (darker than ``_POCHE_EDGE_MAX``) lies both above and
    below it within ``max_band_px`` with no light pixel in between: a solid
    poché band between its edge strokes (and the mirror for vertical walls).
    Hollow walls, glazing sashes with white between rails, light room fills
    and isolated mid-tone areas never count.
    """
    import cv2
    import numpy as np

    dark = (img < _POCHE_DARK_MAX).astype(np.uint8) * 255
    mid = (img >= _POCHE_DARK_MAX) & (img < _POCHE_MID_MAX)
    if not mid.any():
        return dark, dark.copy()
    edge = img < _POCHE_EDGE_MAX
    light = img >= _POCHE_MID_MAX
    k = max(3, int(max_band_px))
    # Poché fill is a solid area; drop 1-2 px antialias fringes beside dark strokes.
    solid = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    fill_h = (mid & _enclosed_without_light(edge, light, k, axis=0)).astype(np.uint8) * 255
    fill_v = (mid & _enclosed_without_light(edge, light, k, axis=1)).astype(np.uint8) * 255
    fill_h = cv2.morphologyEx(fill_h, cv2.MORPH_OPEN, solid)
    fill_v = cv2.morphologyEx(fill_v, cv2.MORPH_OPEN, solid)
    return cv2.bitwise_or(dark, fill_h), cv2.bitwise_or(dark, fill_v)


def _extract_raster_underlay_walls_and_rooms(
    page: fitz.Page,
    raw_words: Sequence[Sequence[Any]],
    *,
    m_per_pt: float,
    dpi: int = 200,
) -> tuple[
    tuple[float, float],
    tuple[float, float],
    list[SourceWallSegment],
    list[SourceOpeningCandidate],
    list[SourceRoomPolygon],
    list[RejectedRoomDiagnostic],
]:
    """General thick-dark-wall & ink-verified room extractor for raster-underlay floor plans."""
    import cv2
    import numpy as np

    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    pt_per_px = 72.0 / float(dpi)
    m_per_px = pt_per_px * m_per_pt

    # Extract thick solid architectural walls (>= 55 mm thick, >= 200 mm long): dark poché, or a
    # mid-tone poché band enclosed by dark edge strokes across a wall-thick span.
    t_px = max(4, round(0.055 / m_per_px))
    l_px = max(14, round(0.20 / m_per_px))
    max_band_px = max(t_px + 2, round(_MAX_POCHE_BAND_THICKNESS_M / m_per_px))
    band_h, band_v = _poche_wall_band_masks(img, max_band_px)
    walls_h = cv2.morphologyEx(band_h, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (l_px, t_px)))
    walls_v = cv2.morphologyEx(band_v, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (t_px, l_px)))
    return _extract_walls_openings_rooms_from_masks(
        img, walls_h, walls_v, raw_words, pt_per_px=pt_per_px, m_per_pt=m_per_pt
    )


def _extract_hollow_stroke_walls_and_rooms(
    page: fitz.Page,
    drawings: Sequence[Mapping[str, Any]],
    raw_words: Sequence[Sequence[Any]],
    *,
    m_per_pt: float,
    dpi: int = 200,
) -> tuple[
    tuple[float, float],
    tuple[float, float],
    list[SourceWallSegment],
    list[SourceOpeningCandidate],
    list[SourceRoomPolygon],
    list[RejectedRoomDiagnostic],
]:
    """General hollow double-stroke wall-pair extractor for unlayered vector floor plans."""
    import cv2
    import numpy as np

    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    h_img, w_img = img.shape
    pt_per_px = 72.0 / float(dpi)
    pw, ph = float(page.rect.width), float(page.rect.height)

    h_lines: list[tuple[float, float, float]] = []
    v_lines: list[tuple[float, float, float]] = []
    min_len_pt = 0.20 / m_per_pt
    for d in drawings:
        col = d.get("color")
        if col is None or max(col) > 0.35:
            continue
        lw = float(d.get("width") or 0.0)
        if lw < 0.25:
            continue
        for it in d.get("items") or ():
            if it[0] == "l":
                p0, p1 = it[1], it[2]
                if abs(p0.y - p1.y) < 0.5 and min_len_pt <= abs(p1.x - p0.x) <= 0.68 * pw:
                    h_lines.append((0.5 * (p0.y + p1.y), min(p0.x, p1.x), max(p0.x, p1.x)))
                elif abs(p0.x - p1.x) < 0.5 and min_len_pt <= abs(p1.y - p0.y) <= 0.68 * ph:
                    v_lines.append((0.5 * (p0.x + p1.x), min(p0.y, p1.y), max(p0.y, p1.y)))
            elif it[0] == "re":
                r = it[1]
                if r.width <= 0.68 * pw and r.height <= 0.68 * ph:
                    if r.width >= min_len_pt:
                        h_lines.extend(((r.y0, r.x0, r.x1), (r.y1, r.x0, r.x1)))
                    if r.height >= min_len_pt:
                        v_lines.extend(((r.x0, r.y0, r.y1), (r.x1, r.y0, r.y1)))

    min_t_pt, max_t_pt = 0.065 / m_per_pt, 0.36 / m_per_pt
    walls_h = np.zeros((h_img, w_img), dtype=np.uint8)
    walls_v = np.zeros((h_img, w_img), dtype=np.uint8)
    for i in range(len(h_lines)):
        ya, x0a, x1a = h_lines[i]
        for j in range(i + 1, len(h_lines)):
            yb, x0b, x1b = h_lines[j]
            if min_t_pt <= abs(yb - ya) <= max_t_pt:
                ox0, ox1 = max(x0a, x0b), min(x1a, x1b)
                if (ox1 - ox0) * m_per_pt >= 0.22:
                    cv2.rectangle(
                        walls_h,
                        (round(ox0 / pt_per_px), round(min(ya, yb) / pt_per_px)),
                        (round(ox1 / pt_per_px), round(max(ya, yb) / pt_per_px)),
                        255,
                        -1,
                    )
    for i in range(len(v_lines)):
        xa, y0a, y1a = v_lines[i]
        for j in range(i + 1, len(v_lines)):
            xb, y0b, y1b = v_lines[j]
            if min_t_pt <= abs(xb - xa) <= max_t_pt:
                oy0, oy1 = max(y0a, y0b), min(y1a, y1b)
                if (oy1 - oy0) * m_per_pt >= 0.22:
                    cv2.rectangle(
                        walls_v,
                        (round(min(xa, xb) / pt_per_px), round(oy0 / pt_per_px)),
                        (round(max(xa, xb) / pt_per_px), round(oy1 / pt_per_px)),
                        255,
                        -1,
                    )
    return _extract_walls_openings_rooms_from_masks(
        img, walls_h, walls_v, raw_words, pt_per_px=pt_per_px, m_per_pt=m_per_pt
    )


# Wall-like ink closer than this joins one sub-cluster when separating the building from sheet annotation.
_ANNOTATION_SPLIT_JOIN_M = 2.0
# A run of at least this many dimension figures between two pieces of ink is a dimension chain.
_DIMENSION_CHAIN_MIN_FIGURES = 3
_DIMENSION_FIGURE_RE = re.compile(r"\d{2,5}")


def _drop_unanchored_wall_clusters(
    walls: Any,
    raw_words: Sequence[Sequence[Any]],
    *,
    pt_per_px: float,
    m_per_px: float,
) -> Any:
    """Remove wall-like ink (title-block logos, legends, details) drawn outside the plan's dimension chains.

    The 5.5 m building cluster can still absorb heavy graphics a few metres from the plan. Split it with a
    tighter join. Sub-clusters holding a room-name word anchor the building; the rest are added
    transitively. A piece outside the kept bounds is dropped only when a dimension chain (several
    dimension figures) lies in the corridor between it and the building: by drafting convention the
    overall dimensions bound the plan and sheet annotation sits beyond them. No room-name word, a single
    sub-cluster, or no separating chain leaves the mask unchanged.
    """
    import cv2
    import numpy as np

    h_img, w_img = walls.shape
    small = cv2.resize(walls, (max(1, w_img // 4), max(1, h_img // 4)), interpolation=cv2.INTER_AREA)
    small_bin = small > 0
    d_px = max(3, round(_ANNOTATION_SPLIT_JOIN_M / (m_per_px * 4.0)))
    dil = cv2.dilate(small_bin.astype(np.uint8) * 255, cv2.getStructuringElement(cv2.MORPH_RECT, (d_px, d_px)))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(dil, connectivity=8)
    if n <= 2:
        return walls
    grown: dict[int, tuple[int, int, int, int]] = {}
    ink: dict[int, tuple[int, int, int, int]] = {}
    for k in range(1, n):
        x0, y0 = int(stats[k, cv2.CC_STAT_LEFT]), int(stats[k, cv2.CC_STAT_TOP])
        grown[k] = (x0, y0, x0 + int(stats[k, cv2.CC_STAT_WIDTH]), y0 + int(stats[k, cv2.CC_STAT_HEIGHT]))
        ys, xs = np.nonzero(small_bin & (labels == k))
        ink[k] = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1) if xs.size else grown[k]

    scale = 1.0 / (pt_per_px * 4.0)
    anchored: set[int] = set()
    figures: list[tuple[float, float]] = []
    for wd in raw_words:
        if len(wd) < 5:
            continue
        cx = 0.5 * (float(wd[0]) + float(wd[2])) * scale
        cy = 0.5 * (float(wd[1]) + float(wd[3])) * scale
        text = str(wd[4]).strip()
        if _DIMENSION_FIGURE_RE.fullmatch(text):
            figures.append((cx, cy))
        if re.sub(r"[^A-Z]", "", text.upper()) in _FLOOR_PLAN_ROOM_TOKENS:
            for k, (x0, y0, x1, y1) in grown.items():
                if x0 <= cx <= x1 and y0 <= cy <= y1:
                    anchored.add(k)
    if not anchored:
        return walls

    def _union(keys: set[int], boxes: Mapping[int, tuple[int, int, int, int]]) -> tuple[int, int, int, int]:
        return (
            min(boxes[k][0] for k in keys), min(boxes[k][1] for k in keys),
            max(boxes[k][2] for k in keys), max(boxes[k][3] for k in keys),
        )

    def _crosses_dimension_chain(bx: tuple[int, int, int, int], cx: tuple[int, int, int, int]) -> bool:
        # The candidate's shadow toward the building: the gap between them, across the candidate's own span.
        if cx[1] >= bx[3] or cx[3] <= bx[1]:
            lo_y, hi_y = (bx[3], cx[1]) if cx[1] >= bx[3] else (cx[3], bx[1])
            lo_x, hi_x = cx[0], cx[2]
        else:
            lo_x, hi_x = (bx[2], cx[0]) if cx[0] >= bx[2] else (cx[2], bx[0])
            lo_y, hi_y = cx[1], cx[3]
        count = sum(1 for fx, fy in figures if lo_x <= fx <= hi_x and lo_y <= fy <= hi_y)
        return count >= _DIMENSION_CHAIN_MIN_FIGURES

    kept = set(anchored)
    changed = True
    while changed:
        changed = False
        kb = _union(kept, ink)
        for k in range(1, n):
            if k in kept:
                continue
            ib = ink[k]
            overlaps = ib[0] < kb[2] and ib[2] > kb[0] and ib[1] < kb[3] and ib[3] > kb[1]
            if overlaps or not _crosses_dimension_chain(kb, ib):
                kept.add(k)
                changed = True
    if len(kept) == n - 1:
        return walls
    keep_small = np.isin(labels, sorted(kept)).astype(np.uint8) * 255
    keep_mask = cv2.resize(keep_small, (w_img, h_img), interpolation=cv2.INTER_NEAREST)
    return cv2.bitwise_and(walls, keep_mask)


def _extract_walls_openings_rooms_from_masks(
    img: Any,
    walls_h: Any,
    walls_v: Any,
    raw_words: Sequence[Sequence[Any]],
    *,
    pt_per_px: float,
    m_per_pt: float,
) -> tuple[
    tuple[float, float],
    tuple[float, float],
    list[SourceWallSegment],
    list[SourceOpeningCandidate],
    list[SourceRoomPolygon],
    list[RejectedRoomDiagnostic],
]:
    """Shared mask-to-walls/openings/rooms geometry builder (raster-underlay & hollow-stroke plans)."""
    import cv2
    import numpy as np

    h_img, w_img = img.shape
    m_per_px = pt_per_px * m_per_pt
    # Real dark architectural glazing/door/window tracks (< 175) vs light-grey ceiling/hatch notes (~195-215).
    ink_track = (img < 175).astype(np.uint8) * 255
    ink_any = (img < 215).astype(np.uint8) * 255
    raw_walls = cv2.bitwise_or(walls_h, walls_v)

    n_lbl, lbls, stats, _ = cv2.connectedComponentsWithStats(raw_walls, connectivity=8)
    clean_walls = np.zeros_like(raw_walls)
    for i in range(1, n_lbl):
        _x, _y, w, h, area = stats[i]
        if w > 0.72 * w_img or h > 0.72 * h_img:
            continue
        if area * (m_per_px ** 2) < 0.015:
            continue
        if w * m_per_px > 0.55 and h * m_per_px > 0.55 and area / float(w * h) > 0.45:
            continue
        clean_walls[lbls == i] = 255

    if not np.any(clean_walls):
        return (0.0, 0.0), (0.0, 0.0), [], [], [], []

    # Keep only the primary building cluster (walls within 5.5 m of each other).
    small = cv2.resize(clean_walls, (max(1, w_img // 4), max(1, h_img // 4)), interpolation=cv2.INTER_AREA)
    small_bin = (small > 0).astype(np.uint8) * 255
    d_px = max(3, round(5.5 / (m_per_px * 4.0)))
    dil = cv2.dilate(small_bin, cv2.getStructuringElement(cv2.MORPH_RECT, (d_px, d_px)))
    gn, gl, _gstats, _ = cv2.connectedComponentsWithStats(dil, connectivity=8)
    if gn <= 1:
        return (0.0, 0.0), (0.0, 0.0), [], [], [], []
    best_g = max(range(1, gn), key=lambda k: int(np.count_nonzero((gl == k) & (small_bin > 0))))
    bldg_mask = cv2.resize((gl == best_g).astype(np.uint8) * 255, (w_img, h_img), interpolation=cv2.INTER_NEAREST)
    clean_walls = cv2.bitwise_and(clean_walls, bldg_mask)
    clean_walls = _drop_unanchored_wall_clusters(clean_walls, raw_words, pt_per_px=pt_per_px, m_per_px=m_per_px)
    clean_h = cv2.bitwise_and(walls_h, clean_walls)
    clean_v = cv2.bitwise_and(walls_v, clean_walls)

    ys_nz, xs_nz = np.nonzero(clean_walls)
    min_x_px, max_x_px = int(xs_nz.min()), int(xs_nz.max())
    min_y_px, max_y_px = int(ys_nz.min()), int(ys_nz.max())
    origin_pdf_pts = (min_x_px * pt_per_px, min_y_px * pt_per_px)
    extent_m = (round((max_x_px - min_x_px) * m_per_px, 4), round((max_y_px - min_y_px) * m_per_px, 4))

    def _px_to_m(x_px: float, y_px: float) -> tuple[float, float]:
        return (round((x_px - min_x_px) * m_per_px, 4), round((y_px - min_y_px) * m_per_px, 4))

    # Extract wall segments from H & V thick-wall connected components.
    nh, _lh, sh, _ = cv2.connectedComponentsWithStats(clean_h, connectivity=8)
    nv, _lv, sv, _ = cv2.connectedComponentsWithStats(clean_v, connectivity=8)
    h_segs = sorted(
        (
            int(sh[i, cv2.CC_STAT_TOP]),
            int(sh[i, cv2.CC_STAT_TOP] + sh[i, cv2.CC_STAT_HEIGHT]),
            int(sh[i, cv2.CC_STAT_LEFT]),
            int(sh[i, cv2.CC_STAT_LEFT] + sh[i, cv2.CC_STAT_WIDTH]),
        )
        for i in range(1, nh)
    )
    v_segs = sorted(
        (
            int(sv[i, cv2.CC_STAT_LEFT]),
            int(sv[i, cv2.CC_STAT_LEFT] + sv[i, cv2.CC_STAT_WIDTH]),
            int(sv[i, cv2.CC_STAT_TOP]),
            int(sv[i, cv2.CC_STAT_TOP] + sv[i, cv2.CC_STAT_HEIGHT]),
        )
        for i in range(1, nv)
    )

    wall_segs: list[SourceWallSegment] = []
    for idx, (y0, y1, x0, x1) in enumerate(h_segs, start=1):
        length_m = (x1 - x0) * m_per_px
        thick_m = min(_MAX_WALL_THICKNESS_M, max(_MIN_WALL_THICKNESS_M, (y1 - y0) * m_per_px))
        if length_m < _MIN_WALL_LENGTH_M:
            continue
        cy = 0.5 * (y0 + y1)
        is_ext = (y0 <= min_y_px + 20) or (y1 >= max_y_px - 20)
        wall_segs.append(
            SourceWallSegment(
                wall_id=f"raster-h-{idx:04d}",
                role="exterior" if is_ext else "internal",
                start_m=_px_to_m(x0, cy),
                end_m=_px_to_m(x1, cy),
                thickness_m=round(thick_m, 4),
            )
        )
    for idx, (x0, x1, y0, y1) in enumerate(v_segs, start=1):
        length_m = (y1 - y0) * m_per_px
        thick_m = min(_MAX_WALL_THICKNESS_M, max(_MIN_WALL_THICKNESS_M, (x1 - x0) * m_per_px))
        if length_m < _MIN_WALL_LENGTH_M:
            continue
        cx = 0.5 * (x0 + x1)
        is_ext = (x0 <= min_x_px + 20) or (x1 >= max_x_px - 20)
        wall_segs.append(
            SourceWallSegment(
                wall_id=f"raster-v-{idx:04d}",
                role="exterior" if is_ext else "internal",
                start_m=_px_to_m(cx, y0),
                end_m=_px_to_m(cx, y1),
                thickness_m=round(thick_m, 4),
            )
        )

    # Ink-verified collinear, T-junction, and L-corner gap closure (doors/windows/garage/stackers only).
    closed_barrier = clean_walls.copy()
    max_gap_px = round(6.2 / m_per_px)
    wide_gap_px = round(1.30 / m_per_px)
    raw_op_candidates: list[tuple[float, float, float, bool, bool]] = []
    raster_openings: list[SourceOpeningCandidate] = []

    def _h_line_score(strip: Any) -> float:
        if strip.size == 0:
            return 0.0
        d = cv2.dilate(strip, np.ones((3, 1), np.uint8))
        return float(np.max(np.mean(d > 0, axis=1)))

    def _v_line_score(strip: Any) -> float:
        if strip.size == 0:
            return 0.0
        d = cv2.dilate(strip, np.ones((1, 3), np.uint8))
        return float(np.max(np.mean(d > 0, axis=0)))

    def _gap_ink_ok(strip_track: Any, strip_any: Any, *, horizontal: bool, gap_px: int) -> bool:
        if gap_px > wide_gap_px:
            if strip_track.size == 0:
                return False
            return (_h_line_score(strip_track) if horizontal else _v_line_score(strip_track)) >= 0.72
        if strip_any.size == 0:
            return False
        axis = 0 if horizontal else 1
        return float(np.mean(np.any(strip_any > 0, axis=axis))) >= 0.35

    word_centers_m: list[tuple[float, float, str]] = []
    for wd in raw_words:
        txt = str(wd[4]).strip().upper()
        if txt:
            wx, wy = _px_to_m(
                0.5 * (float(wd[0]) + float(wd[2])) / pt_per_px,
                0.5 * (float(wd[1]) + float(wd[3])) / pt_per_px,
            )
            word_centers_m.append((wx, wy, txt))

    def _record_raster_opening(
        cx_px: float,
        cy_px: float,
        span_px: float,
        *,
        horizontal: bool,
        on_perimeter: bool,
    ) -> None:
        span_m = span_px * m_per_px
        if span_m < 0.55 or span_m > 6.5:
            return
        # A span that solid wall already fills along its centreline is wall, not an opening.
        half = 0.5 * span_px
        if horizontal:
            line = round(cy_px)
            strip = clean_walls[max(0, line - 1):min(h_img, line + 2), max(0, round(cx_px - half)):min(w_img, round(cx_px + half))]
            covered = np.any(strip > 0, axis=0) if strip.size else np.zeros(0, bool)
        else:
            line = round(cx_px)
            strip = clean_walls[max(0, round(cy_px - half)):min(h_img, round(cy_px + half)), max(0, line - 1):min(w_img, line + 2)]
            covered = np.any(strip > 0, axis=1) if strip.size else np.zeros(0, bool)
        if covered.size and float(np.mean(covered)) >= _WALLED_GAP_COVERAGE:
            return
        raw_op_candidates.append((cx_px, cy_px, span_px, horizontal, on_perimeter))

    for i in range(len(h_segs)):
        y0a, y1a, x0a, x1a = h_segs[i]
        cya = 0.5 * (y0a + y1a)
        for j in range(i + 1, len(h_segs)):
            y0b, y1b, x0b, x1b = h_segs[j]
            cyb = 0.5 * (y0b + y1b)
            # Align by centerline OR inside/outside plaster face (brick veneer <-> internal stud).
            if min(abs(cya - cyb), abs(y0a - y0b), abs(y1a - y1b)) > 12:
                continue
            gap_lo, gap_hi = (x1a, x0b) if x1a < x0b else (x1b, x0a)
            if 1 <= (gap_hi - gap_lo) <= max_gap_px:
                y_sl = slice(max(0, min(y0a, y0b) - 4), min(h_img, max(y1a, y1b) + 4))
                if _gap_ink_ok(ink_track[y_sl, gap_lo:gap_hi], ink_any[y_sl, gap_lo:gap_hi], horizontal=True, gap_px=gap_hi - gap_lo):
                    cy_i = round(0.5 * (cya + cyb))
                    cv2.rectangle(closed_barrier, (gap_lo - 2, cy_i - 2), (gap_hi + 2, cy_i + 2), 255, -1)
                    on_perim = (min(y0a, y0b) <= min_y_px + 25) or (max(y1a, y1b) >= max_y_px - 25)
                    _record_raster_opening(0.5 * (gap_lo + gap_hi), cy_i, gap_hi - gap_lo, horizontal=True, on_perimeter=on_perim)
    for i in range(len(v_segs)):
        x0a, x1a, y0a, y1a = v_segs[i]
        cxa = 0.5 * (x0a + x1a)
        for j in range(i + 1, len(v_segs)):
            x0b, x1b, y0b, y1b = v_segs[j]
            cxb = 0.5 * (x0b + x1b)
            if min(abs(cxa - cxb), abs(x0a - x0b), abs(x1a - x1b)) > 12:
                continue
            gap_lo, gap_hi = (y1a, y0b) if y1a < y0b else (y1b, y0a)
            if 1 <= (gap_hi - gap_lo) <= max_gap_px:
                x_sl = slice(max(0, min(x0a, x0b) - 4), min(w_img, max(x1a, x1b) + 4))
                if _gap_ink_ok(ink_track[gap_lo:gap_hi, x_sl], ink_any[gap_lo:gap_hi, x_sl], horizontal=False, gap_px=gap_hi - gap_lo):
                    cx_i = round(0.5 * (cxa + cxb))
                    cv2.rectangle(closed_barrier, (cx_i - 2, gap_lo - 2), (cx_i + 2, gap_hi + 2), 255, -1)
                    on_perim = (min(x0a, x0b) <= min_x_px + 25) or (max(x1a, x1b) >= max_x_px - 25)
                    _record_raster_opening(cx_i, 0.5 * (gap_lo + gap_hi), gap_hi - gap_lo, horizontal=False, on_perimeter=on_perim)
    for y0a, y1a, x0a, x1a in h_segs:
        cya = round(0.5 * (y0a + y1a))
        for is_right in (True, False):
            best = None
            for x0v, x1v, y0v, y1v in v_segs:
                if not (y0v - 14 <= cya <= y1v + 14):
                    continue
                if is_right and x0v > x1a and (x0v - x1a) <= max_gap_px:
                    if best is None or x0v < best[0]:
                        best = (x0v, x1v)
                elif not is_right and x1v < x0a and (x0a - x1v) <= max_gap_px and (best is None or x1v > best[1]):
                    best = (x0v, x1v)
            if best is not None:
                lo_x, hi_x = (x1a, best[0]) if is_right else (best[1], x0a)
                y_sl = slice(max(0, y0a - 5), min(h_img, y1a + 5))
                if _gap_ink_ok(ink_track[y_sl, lo_x:hi_x], ink_any[y_sl, lo_x:hi_x], horizontal=True, gap_px=hi_x - lo_x):
                    cv2.rectangle(closed_barrier, (min(lo_x, best[0]) - 2, cya - 2), (max(hi_x, best[1]) + 2, cya + 2), 255, -1)
                    on_perim = (y0a <= min_y_px + 25) or (y1a >= max_y_px - 25)
                    _record_raster_opening(0.5 * (lo_x + hi_x), cya, hi_x - lo_x, horizontal=True, on_perimeter=on_perim)
    for x0a, x1a, y0a, y1a in v_segs:
        cxa = round(0.5 * (x0a + x1a))
        for is_down in (True, False):
            best = None
            for y0h, y1h, x0h, x1h in h_segs:
                if not (x0h - 14 <= cxa <= x1h + 14):
                    continue
                if is_down and y0h > y1a and (y0h - y1a) <= max_gap_px:
                    if best is None or y0h < best[0]:
                        best = (y0h, y1h)
                elif not is_down and y1h < y0a and (y0a - y1h) <= max_gap_px and (best is None or y1h > best[1]):
                    best = (y0h, y1h)
            if best is not None:
                lo_y, hi_y = (y1a, best[0]) if is_down else (best[1], y0a)
                x_sl = slice(max(0, x0a - 5), min(w_img, x1a + 5))
                if _gap_ink_ok(ink_track[lo_y:hi_y, x_sl], ink_any[lo_y:hi_y, x_sl], horizontal=False, gap_px=hi_y - lo_y):
                    cv2.rectangle(closed_barrier, (cxa - 2, min(lo_y, best[0]) - 2), (cxa + 2, max(hi_y, best[1]) + 2), 255, -1)
                    on_perim = (x0a <= min_x_px + 25) or (x1a >= max_x_px - 25)
                    _record_raster_opening(cxa, 0.5 * (lo_y + hi_y), hi_y - lo_y, horizontal=False, on_perimeter=on_perim)

    # L-corner ink-verified aperture closure (pillarless corner stackers, bifolds, corner windows):
    # Project perpendicular open wall ends to their corner (cxv, cyh) and close ONLY when BOTH legs
    # show a continuous dark straight architectural line (>= 0.80) without crossing intermediate solid walls.
    for y0h, y1h, x0h, x1h in h_segs:
        cyh = round(0.5 * (y0h + y1h))
        for x0v, x1v, y0v, y1v in v_segs:
            cxv = round(0.5 * (x0v + x1v))
            if cxv > x1h and (cxv - x1h) <= max_gap_px:
                lo_x, hi_x = x1h, cxv
            elif cxv < x0h and (x0h - cxv) <= max_gap_px:
                lo_x, hi_x = cxv, x0h
            else:
                continue
            if cyh > y1v and (cyh - y1v) <= max_gap_px:
                lo_y, hi_y = y1v, cyh
            elif cyh < y0v and (y0v - cyh) <= max_gap_px:
                lo_y, hi_y = cyh, y0v
            else:
                continue
            if (hi_x - lo_x) < 12 or (hi_y - lo_y) < 12:
                continue
            corner_patch = ink_track[max(0, cyh - 8):min(h_img, cyh + 9), max(0, cxv - 8):min(w_img, cxv + 9)]
            if corner_patch.size == 0 or not np.any(corner_patch > 0):
                continue
            h_wall_strip = clean_walls[max(0, cyh - 3):min(h_img, cyh + 4), lo_x + 6:max(lo_x + 7, hi_x - 6)]
            v_wall_strip = clean_walls[lo_y + 6:max(lo_y + 7, hi_y - 6), max(0, cxv - 3):min(w_img, cxv + 4)]
            if (h_wall_strip.size > 0 and float(np.mean(h_wall_strip > 0)) > 0.15) or (
                v_wall_strip.size > 0 and float(np.mean(v_wall_strip > 0)) > 0.15
            ):
                continue
            h_ink = ink_track[max(0, y0h - 6):min(h_img, y1h + 6), lo_x:hi_x]
            v_ink = ink_track[lo_y:hi_y, max(0, x0v - 6):min(w_img, x1v + 6)]
            if _h_line_score(h_ink) >= 0.80 and _v_line_score(v_ink) >= 0.80:
                cv2.rectangle(closed_barrier, (lo_x - 2, cyh - 2), (hi_x + 2, cyh + 2), 255, -1)
                cv2.rectangle(closed_barrier, (cxv - 2, lo_y - 2), (cxv + 2, hi_y + 2), 255, -1)
                _record_raster_opening(0.5 * (lo_x + hi_x), cyh, hi_x - lo_x, horizontal=True, on_perimeter=True)
                _record_raster_opening(cxv, 0.5 * (lo_y + hi_y), hi_y - lo_y, horizontal=False, on_perimeter=True)
                # Also add corner aperture host wall segments so VR models the corner stacker/window header.
                wall_segs.append(
                    SourceWallSegment(
                        wall_id=f"raster-lcorner-h-{len(wall_segs) + 1:04d}",
                        role="exterior",
                        start_m=_px_to_m(lo_x, cyh),
                        end_m=_px_to_m(hi_x, cyh),
                        thickness_m=round(min(_MAX_WALL_THICKNESS_M, max(_MIN_WALL_THICKNESS_M, (y1h - y0h) * m_per_px)), 4),
                    )
                )
                wall_segs.append(
                    SourceWallSegment(
                        wall_id=f"raster-lcorner-v-{len(wall_segs) + 1:04d}",
                        role="exterior",
                        start_m=_px_to_m(cxv, lo_y),
                        end_m=_px_to_m(cxv, hi_y),
                        thickness_m=round(min(_MAX_WALL_THICKNESS_M, max(_MIN_WALL_THICKNESS_M, (x1v - x0v) * m_per_px)), 4),
                    )
                )

    inv = cv2.bitwise_not(closed_barrier)
    ff = inv.copy()
    cv2.floodFill(ff, np.zeros((h_img + 2, w_img + 2), np.uint8), (0, 0), 0)
    # Exterior air mask (captures both outer perimeter and recessed open courtyards).
    ext_air = (ff == 0) & (closed_barrier == 0)

    # Deduplicate and classify opening candidates using actual exterior-air adjacency + nearby callouts.
    # Sort shorter/tighter spans first so exact doorway/window gaps win over wide composite spans.
    raw_op_candidates.sort(key=lambda item: item[2])
    probe_px = max(12, round(0.28 / m_per_px))
    # Dark ink only: light floor hatch (~195-215) would otherwise fake an arc in every radial band.
    arc_ink = cv2.dilate(ink_track, np.ones((3, 3), np.uint8))
    for cx_px, cy_px, span_px, horizontal, on_perim_bbox in raw_op_candidates:
        span_m = span_px * m_per_px
        center_m = _px_to_m(cx_px, cy_px)
        op_c = center_m[0] if horizontal else center_m[1]
        op_line = center_m[1] if horizontal else center_m[0]
        # Reject overlapping same-orientation candidates along the same wall line.
        dup = False
        for existing in raster_openings:
            if existing.horizontal != horizontal:
                continue
            ex_c = existing.center_m[0] if horizontal else existing.center_m[1]
            ex_line = existing.center_m[1] if horizontal else existing.center_m[0]
            if abs(ex_line - op_line) > 0.30:
                continue
            ov = min(op_c + 0.5 * span_m, ex_c + 0.5 * existing.width_m) - max(
                op_c - 0.5 * span_m, ex_c - 0.5 * existing.width_m
            )
            if ov > 0.05:
                dup = True
                break
        if dup:
            continue

        cxi, cyi = round(cx_px), round(cy_px)
        touches_ext = on_perim_bbox
        if not touches_ext:
            if horizontal:
                y_up = max(0, cyi - probe_px)
                y_dn = min(h_img - 1, cyi + probe_px)
                touches_ext = bool(ext_air[y_up, min(w_img - 1, max(0, cxi))] or ext_air[y_dn, min(w_img - 1, max(0, cxi))])
            else:
                x_lt = max(0, cxi - probe_px)
                x_rt = min(w_img - 1, cxi + probe_px)
                touches_ext = bool(ext_air[min(h_img - 1, max(0, cyi)), x_lt] or ext_air[min(h_img - 1, max(0, cyi)), x_rt])

        nearby = _callout_words(
            txt
            for wx, wy, txt in word_centers_m
            if math.hypot(wx - center_m[0], wy - center_m[1]) <= max(0.95, 0.55 * span_m)
        )
        if _callout_hit(nearby, stems=("PANEL", "LIFT", "GARAGE")) and span_m >= 2.2:
            op_kind, fam, mech = "door", "garage", "garage"
        elif _callout_hit(nearby, codes=("SGD", "SLD"), stems=("STACK", "BIFOLD", "SLID")):
            # Robe slider only with storage evidence beside an interior gap; exterior air or no storage
            # word keeps the existing sliding-door family.
            if not touches_ext and _callout_hit(nearby, codes=("WIR", "CPD"), stems=_STORAGE_STEMS):
                op_kind, fam, mech = "door", "robe_slider", "sliding"
            else:
                op_kind, fam, mech = "door", "external_sliding", "sliding"
        elif _callout_hit(nearby, codes=("SGW", "AW", "FG", "DH", "OBS", "WIN"), stems=("WINDOW",)):
            op_kind, fam, mech = "window", "window", None
        elif _callout_hit(nearby, codes=("CSD",), stems=("CAVITY",)):
            op_kind, fam, mech = "door", "cavity_slider", "cavity"
        elif touches_ext and span_m >= 2.2:
            op_kind, fam, mech = "door", "external_sliding", "sliding"
        elif touches_ext and _raster_exterior_swing_arc_evidence(arc_ink, cx_px, cy_px, span_px, horizontal=horizontal):
            # A drawn leaf sweep on an exterior gap is a hinged door, never a window.
            op_kind, fam, mech = "door", "external_swing", "swing"
        elif touches_ext and span_m >= 0.65:
            op_kind, fam, mech = "window", "window", None
        elif touches_ext:
            op_kind, fam, mech = "door", "external_swing", "swing"
        elif _raster_swing_arc_evidence(arc_ink, cx_px, cy_px, span_px, horizontal=horizontal):
            op_kind, fam, mech = "door", "internal_swing", "swing"
        else:
            # No callout, no exterior air and no swing arc: keep the gap as an open passage, never a door.
            op_kind, fam, mech = "passage", "internal_passage", None
        raster_openings.append(
            SourceOpeningCandidate(
                opening_id=f"op-raster-{fam}-{len(raster_openings) + 1:03d}",
                opening_kind=op_kind,
                family=fam,
                center_m=center_m,
                width_m=round(span_m, 4),
                horizontal=horizontal,
                topology_only=True,
                physical_opening_authenticated=False,
                door_mechanism=mech,
            )
        )

    r_num, r_labels, r_stats, _ = cv2.connectedComponentsWithStats(ff, connectivity=4)
    rooms: list[SourceRoomPolygon] = []
    rejected: list[RejectedRoomDiagnostic] = []
    for i in range(1, r_num):
        area_m2 = float(r_stats[i, cv2.CC_STAT_AREA]) * (m_per_px ** 2)
        if area_m2 < _MIN_ROOM_AREA_M2:
            rejected.append(RejectedRoomDiagnostic(i, f"raster-room-{i}", area_m2, "below_min_room_area", f"area_m2={area_m2:.4f}"))
            continue
        comp_mask = (r_labels == i).astype(np.uint8) * 255
        contours, hierarchy = cv2.findContours(comp_mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            rejected.append(RejectedRoomDiagnostic(i, f"raster-room-{i}", area_m2, "contour_extraction_failed"))
            continue
        # Outer contour is largest; any child contours are interior holes.
        outer_idx = max(range(len(contours)), key=lambda c_idx: cv2.contourArea(contours[c_idx]))
        approx = cv2.approxPolyDP(contours[outer_idx], epsilon=max(1.0, 0.015 / m_per_px), closed=True)
        raw_outer_m = [_px_to_m(float(pt[0][0]), float(pt[0][1])) for pt in approx]
        # Correct OpenCV's inward 0.5-pixel contour-center bias (+0.45 px < 0.5 px so
        # adjacent rooms across a 1-px barrier never overlap) before final simplification.
        if len(raw_outer_m) >= 3:
            sp_raw = ShapelyPolygon(raw_outer_m).buffer(0)
            if not sp_raw.is_empty and sp_raw.area > 0:
                sp_aligned = sp_raw.buffer(0.45 * m_per_px, join_style=2, mitre_limit=2.0)
                if getattr(sp_aligned, "geom_type", "") == "MultiPolygon":
                    sp_aligned = max(sp_aligned.geoms, key=lambda g: g.area)
                if not sp_aligned.is_empty and hasattr(sp_aligned, "exterior"):
                    raw_outer_m = [(round(float(x), 4), round(float(y), 4)) for x, y in list(sp_aligned.exterior.coords)[:-1]]
        outer_pts = simplify_polygon_ring(raw_outer_m)
        if len(outer_pts) < 3:
            rejected.append(RejectedRoomDiagnostic(i, f"raster-room-{i}", area_m2, "degenerate_after_simplification"))
            continue
        holes_m: list[tuple[tuple[float, float], ...]] = []
        if hierarchy is not None:
            for h_idx, h_cnt in enumerate(contours):
                if (
                    h_idx != outer_idx
                    and hierarchy[0][h_idx][3] == outer_idx
                    and cv2.contourArea(h_cnt) * (m_per_px ** 2) >= 0.15
                ):
                    h_app = cv2.approxPolyDP(h_cnt, epsilon=max(1.5, 0.03 / m_per_px), closed=True)
                    hp = simplify_polygon_ring([_px_to_m(float(pt[0][0]), float(pt[0][1])) for pt in h_app])
                    if len(hp) >= 3:
                        holes_m.append(hp)
        tris = triangulate_polygon_2d(outer_pts, holes=tuple(holes_m))
        if not tris:
            rejected.append(RejectedRoomDiagnostic(i, f"raster-room-{i}", area_m2, "triangulation_failed"))
            continue
        canonical_poly = ShapelyPolygon(outer_pts, [list(h) for h in holes_m if len(h) >= 3]).buffer(0)
        canonical_area_m2 = float(canonical_poly.area) if (not canonical_poly.is_empty and canonical_poly.area > 0) else area_m2
        xs = [p[0] for p in outer_pts]
        ys = [p[1] for p in outer_pts]
        bbox_m = (min(xs), min(ys), max(xs), max(ys))
        hits = []
        for wd in raw_words:
            cx_px = round(0.5 * (float(wd[0]) + float(wd[2])) / pt_per_px)
            cy_px = round(0.5 * (float(wd[1]) + float(wd[3])) / pt_per_px)
            if 0 <= cx_px < w_img and 0 <= cy_px < h_img and comp_mask[cy_px, cx_px] > 0:
                txt = str(wd[4]).strip()
                if txt and any(ch.isalpha() for ch in txt):
                    hits.append(txt)
        upper_tokens = {re.sub(r"[^A-Z]", "", w.upper()) for w in hits}
        finish_hint = next(
            (w.upper() for w in hits if re.sub(r"[^A-Z]", "", w.upper()) in _FLOOR_FINISH_TOKENS),
            "",
        )
        is_ext_covered = bool(upper_tokens & _EXTERIOR_COVERED_TOKENS) and not bool(
            upper_tokens & (_FLOOR_PLAN_ROOM_TOKENS - {"PORCH", "ALFRESCO"})
        )
        ceil_profile = "raked" if bool(upper_tokens & {"RAKED", "VAULTED", "CATHEDRAL"}) else "flat"
        rooms.append(
            SourceRoomPolygon(
                room_id=f"room-{len(rooms) + 1:03d}",
                polygon_m=outer_pts,
                area_m2=round(canonical_area_m2, 4),
                traced_area_m2=round(area_m2, 4),
                bbox_m=bbox_m,
                triangles_m=tris,
                label=" ".join(hits[:5]),
                floor_finish_hint=finish_hint,
                space_class="exterior_covered" if is_ext_covered else "internal",
                ceiling_profile=ceil_profile,
                interior_holes_m=tuple(holes_m),
            )
        )
    return origin_pdf_pts, extent_m, wall_segs, raster_openings, rooms, rejected


def _classify_uncovered_courtyards_from_roof_plan(
    pdf_bytes: bytes,
    *,
    floor_page_index: int,
    scale_ratio: float,
    origin_pdf_pts: tuple[float, float],
    m_per_pt: float,
    rooms: Sequence[SourceRoomPolygon],
    doc: fitz.Document | None = None,
    page_texts: Mapping[int, str] | None = None,
) -> tuple[SourceRoomPolygon, ...]:
    """Reclassify open-sky / pergola-awning courtyards using an explicit same-scale Roof Plan sheet.

    Zero job-specific rules: compares orthogonal roof-sheeting hatch densities on the same-scale
    Roof Plan page over each closed room polygon. Rooms with zero roof sheeting or an orthogonal
    dense pergola/louvre awning cutout (opposite the dominant roof sheeting axis) are marked
    ``space_class="exterior_uncovered"`` so no internal flat ceiling is ever emitted over open sky.
    """
    internal_rooms = [r for r in rooms if r.space_class == "internal"]
    if len(internal_rooms) < 3:
        return tuple(rooms)

    from shapely.geometry import LineString as _LineString

    ox, oy = origin_pdf_pts
    roof_h: list[Any] = []
    roof_v: list[Any] = []
    own_doc = doc is None
    active_doc = fitz.open(stream=pdf_bytes, filetype="pdf") if own_doc else doc
    try:
        fp_rect = active_doc[floor_page_index].rect
        roof_page = None
        for idx, p in enumerate(active_doc):
            if idx == floor_page_index:
                continue
            if abs(p.rect.width - fp_rect.width) > 5.0 or abs(p.rect.height - fp_rect.height) > 5.0:
                continue
            txt = page_texts[idx] if (page_texts is not None and idx in page_texts) else p.get_text("text")
            if not re.search(r"\bROOF\s+PLAN\b", txt, re.IGNORECASE):
                continue
            try:
                r_scale = _detect_printed_scale_ratio(p)
            except ValueError:
                continue
            if abs(r_scale - scale_ratio) <= 1.0:
                roof_page = p
                break
        if roof_page is None:
            return tuple(rooms)
        for d in roof_page.get_drawings():
            for it in d.get("items") or ():
                if it[0] == "l":
                    a, b = it[1], it[2]
                    if abs(a.y - b.y) < 0.5 and abs(b.x - a.x) * m_per_pt >= 0.5:
                        roof_h.append(_LineString([((a.x - ox) * m_per_pt, (a.y - oy) * m_per_pt), ((b.x - ox) * m_per_pt, (b.y - oy) * m_per_pt)]))
                    elif abs(a.x - b.x) < 0.5 and abs(b.y - a.y) * m_per_pt >= 0.5:
                        roof_v.append(_LineString([((a.x - ox) * m_per_pt, (a.y - oy) * m_per_pt), ((b.x - ox) * m_per_pt, (b.y - oy) * m_per_pt)]))
    finally:
        if own_doc:
            active_doc.close()

    if len(roof_h) + len(roof_v) < 30:
        return tuple(rooms)

    densities: dict[str, tuple[float, float]] = {}
    for r in internal_rooms:
        if len(r.polygon_m) < 3 or r.area_m2 < 1.0:
            continue
        poly = ShapelyPolygon(r.polygon_m).buffer(-0.15)
        if poly.is_empty or poly.area < 0.5:
            continue
        hd = sum(ls.intersection(poly).length for ls in roof_h if ls.intersects(poly)) / r.area_m2
        vd = sum(ls.intersection(poly).length for ls in roof_v if ls.intersects(poly)) / r.area_m2
        densities[r.room_id] = (hd, vd)

    if len(densities) < 3:
        return tuple(rooms)
    v_dom_rooms = sum(1 for hd, vd in densities.values() if vd >= 2.0 and hd < 1.0)
    h_dom_rooms = sum(1 for hd, vd in densities.values() if hd >= 2.0 and vd < 1.0)
    if max(v_dom_rooms, h_dom_rooms) < max(3, int(0.5 * len(densities))):
        return tuple(rooms)
    v_is_dom = v_dom_rooms >= h_dom_rooms

    updated: list[SourceRoomPolygon] = []
    for r in rooms:
        if r.space_class == "internal" and r.area_m2 >= 4.0 and r.room_id in densities:
            hd, vd = densities[r.room_id]
            dom, opp = (vd, hd) if v_is_dom else (hd, vd)
            is_uncovered = (dom < 0.10 and opp < 0.10) or (opp >= 6.0 and opp >= 3.0 * max(dom, 0.1))
            if is_uncovered:
                updated.append(
                    SourceRoomPolygon(
                        room_id=r.room_id,
                        polygon_m=r.polygon_m,
                        area_m2=r.area_m2,
                        bbox_m=r.bbox_m,
                        triangles_m=r.triangles_m,
                        label=r.label or "OPEN_COURTYARD",
                        floor_finish_hint=r.floor_finish_hint,
                        space_class="exterior_uncovered",
                        ceiling_profile="none",
                        wall_path_ids=r.wall_path_ids,
                        closure_ids=r.closure_ids,
                        interior_holes_m=r.interior_holes_m,
                        traced_area_m2=r.traced_area_m2,
                    )
                )
                continue
        updated.append(r)
    return tuple(updated)


def _point_in_polygon(pt: tuple[float, float], poly: Sequence[tuple[float, float]]) -> bool:
    x, y = pt
    inside = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if ((y0 > y) != (y1 > y)) and (x < (x1 - x0) * (y - y0) / (y1 - y0 + 1e-18) + x0):
            inside = not inside
    return inside


def _parse_datum_metres(token: str) -> float:
    val = float(token.replace(",", ""))
    return val / 1000.0 if val >= 500.0 else val


def extract_documented_vertical_evidence(
    pdf_bytes: bytes,
    *,
    doc: fitz.Document | None = None,
    page_texts: Mapping[int, str] | None = None,
) -> DocumentedVerticalEvidence:
    """Extract documented ceiling height, top plate, door head, roof pitch, and slab thickness.

    Scans all pages of the original PDF for:
    - Inline elevation datum pairs (``FCL/CLG - FSL/FFL``, ``TP - FSL/FFL``, ``JL/HEAD - FSL/FFL``),
    - Spatial vertical elevation datum-chain dimensions (e.g. ``FFL`` below ``FCL``/``TP``/``JOINERY``
      with a vertical mm dimension between them),
    - Explicit ceiling-height and joinery-AFL callouts,
    - Documented roof pitch degrees and slab thickness notes.

    Keeps ceiling height (``FCL``/``CLG``) strictly distinct from top plate (``TP``)
    and fails closed to ``None`` / ``"unknown_height"`` when evidence is absent or conflicting.
    """
    ceiling_h_candidates: list[tuple[float, str, str]] = []
    top_plate_candidates: list[tuple[float, str]] = []
    door_h_candidates: list[tuple[float, str]] = []
    pitch_candidates: list[tuple[float, str]] = []
    elev_degree_candidates: list[tuple[float, str]] = []
    slab_candidates: list[tuple[int, str]] = []

    own_doc = doc is None
    active_doc = fitz.open(stream=pdf_bytes, filetype="pdf") if own_doc else doc
    try:
        for pi, page in enumerate(active_doc):
            text = page_texts[pi] if (page_texts is not None and pi in page_texts) else page.get_text("text")
            if not text:
                continue

            # 1a. Inline elevation datum pairs on the same page (e.g. FSL 10000, TP 12590 -> 2.590 m).
            fsls: set[float] = set()
            fcls: set[float] = set()
            tps: set[float] = set()
            jls: set[float] = set()
            for kind_raw, num_raw in _ELEV_DATUM_RE.findall(text):
                kind = kind_raw.upper()
                val_m = _parse_datum_metres(num_raw)
                if kind in ("FSL", "FFL"):
                    fsls.add(val_m)
                elif kind in ("FCL", "CLG", "CEILING"):
                    fcls.add(val_m)
                elif kind == "TP":
                    tps.add(val_m)
                elif kind in ("JL", "HEAD"):
                    jls.add(val_m)
            if len(fsls) == 1:
                fsl = next(iter(fsls))
                if len(fcls) == 1:
                    cdiff = round(next(iter(fcls)) - fsl, 4)
                    if 2.0 <= cdiff <= 5.5:
                        ceiling_h_candidates.append((cdiff, "section_derived", f"p{pi + 1}:FCL-FSL={cdiff:.3f}m"))
                if len(tps) == 1:
                    diff = round(next(iter(tps)) - fsl, 4)
                    if 2.0 <= diff <= 5.5:
                        top_plate_candidates.append((diff, f"p{pi + 1}:TP-FSL={diff:.3f}m"))
                if len(jls) == 1:
                    jdiff = round(next(iter(jls)) - fsl, 4)
                    if 1.8 <= jdiff <= 3.0:
                        door_h_candidates.append((jdiff, f"p{pi + 1}:JL-FSL={jdiff:.3f}m"))

            # 1b. Spatial vertical elevation datum-chain dimensions (only on pages without inline RL
            #     datum numbers, e.g. bare FFL below FCL / TP / JOINERY with rotated vertical mm
            #     figures such as 2,700 / 2,740 / 2,100 sitting directly beside each datum label).
            words = page.get_text("words")
            ffl_pts: list[tuple[float, float]] = []
            upper_lbls: list[tuple[str, float, float, float]] = []
            dim_nums: list[tuple[float, float, float]] = []
            if not (fsls and (fcls or tps or jls)):
                for w in words:
                    tok = str(w[4]).strip()
                    tu = tok.upper().lstrip("-")
                    x0w, y0w, x1w, y1w = float(w[0]), float(w[1]), float(w[2]), float(w[3])
                    cx, cy = 0.5 * (x0w + x1w), 0.5 * (y0w + y1w)
                    if tu in ("FFL", "FSL"):
                        ffl_pts.append((cx, cy))
                    elif tu in ("FCL", "CLG", "TP", "JOINERY", "JL"):
                        upper_lbls.append((tu, x0w, x1w, cy))
                    else:
                        clean_num = tok.replace(",", "")
                        # Require vertically oriented dimension text (bbox height > bbox width).
                        if clean_num.isdigit() and len(clean_num) == 4 and (y1w - y0w) > (x1w - x0w):
                            mm_v = int(clean_num)
                            if 1800 <= mm_v <= 5500:
                                dim_nums.append((mm_v / 1000.0, cx, cy))
            if ffl_pts and upper_lbls and dim_nums:
                for kind, lx0, lx1, ly in upper_lbls:
                    lx = 0.5 * (lx0 + lx1)
                    # Find nearest FFL/FSL strictly below this upper datum label in the same elevation column.
                    below = [
                        (fx, fy)
                        for fx, fy in ffl_pts
                        if 15.0 <= (fy - ly) <= 260.0 and abs(fx - lx) <= 65.0
                    ]
                    if not below:
                        continue
                    _fx, fy = min(below, key=lambda p: math.hypot(p[0] - lx, p[1] - ly))
                    mid_y = 0.5 * (ly + fy)
                    # Prefer rotated vertical dim immediately to the left of the datum label's left edge
                    # (standard left-side elevation dimension chain); fall back to right side if none left.
                    left_dims = [
                        (val_m, (lx0 - dx) + 0.15 * abs(dy - mid_y))
                        for val_m, dx, dy in dim_nums
                        if (ly - 4.0) <= dy <= (fy + 4.0) and -2.0 <= (lx0 - dx) <= 18.0
                    ]
                    col_dims = left_dims or [
                        (val_m, (dx - lx1) + 0.15 * abs(dy - mid_y))
                        for val_m, dx, dy in dim_nums
                        if (ly - 4.0) <= dy <= (fy + 4.0) and -2.0 <= (dx - lx1) <= 18.0
                    ]
                    if not col_dims:
                        continue
                    best_val = min(col_dims, key=lambda item: item[1])[0]
                    if kind in ("FCL", "CLG") and 2.0 <= best_val <= 5.5:
                        ceiling_h_candidates.append(
                            (round(best_val, 4), "elevation_datum_chain", f"p{pi + 1}:FCL-FFL={best_val:.3f}m")
                        )
                    elif kind == "TP" and 2.0 <= best_val <= 5.5:
                        top_plate_candidates.append((round(best_val, 4), f"p{pi + 1}:TP-FFL={best_val:.3f}m"))
                    elif kind in ("JOINERY", "JL") and 1.8 <= best_val <= 2.6:
                        door_h_candidates.append((round(best_val, 4), f"p{pi + 1}:JOINERY-FFL={best_val:.3f}m"))

            # 2. Explicit ceiling height & joinery AFL callouts.
            for g1, g2 in _EXPLICIT_CEIL_H_RE.findall(text):
                raw = g1 or g2
                val_m = _parse_datum_metres(raw)
                if 2.0 <= val_m <= 5.5:
                    ceiling_h_candidates.append(
                        (round(val_m, 4), "documented_ceiling_height", f"p{pi + 1}:explicit={val_m:.3f}m")
                    )
            for j_raw in _JOINERY_AFL_RE.findall(text):
                j_m = _parse_datum_metres(j_raw)
                if 1.8 <= j_m <= 2.6:
                    door_h_candidates.append((round(j_m, 4), f"p{pi + 1}:JOINERY_AFL={j_m:.3f}m"))

            # 3. Documented roof pitch degrees (e.g. 22° PITCH, PITCH 25°, or corroborated elevation °).
            for g1, g2 in _ROOF_PITCH_RE.findall(text):
                pitch = float(g1 or g2)
                if 5.0 <= pitch <= 60.0:
                    pitch_candidates.append((pitch, f"p{pi + 1}:pitch={pitch:g}deg"))
            if ffl_pts or "PITCH" in text.upper():
                for d_raw in _DEGREE_PITCH_RE.findall(text):
                    deg = float(d_raw)
                    if 5.0 <= deg <= 55.0:
                        elev_degree_candidates.append((deg, f"p{pi + 1}:elev={deg:g}deg"))

            # 4. Documented slab thickness (e.g. 100MM SLAB).
            for g1, g2 in _SLAB_THICK_RE.findall(text):
                mm = int(g1 or g2)
                if 50 <= mm <= 600:
                    slab_candidates.append((mm, f"p{pi + 1}:slab={mm}mm"))
    finally:
        if own_doc:
            active_doc.close()

    ceil_h: float | None = None
    ceil_auth = "unknown_height"
    ceil_wit = ""
    if ceiling_h_candidates:
        vals = [c[0] for c in ceiling_h_candidates]
        if max(vals) - min(vals) <= 0.05:
            ceil_h = round(sum(vals) / len(vals), 4)
            ceil_auth = (
                "elevation_datum_chain"
                if any(c[1] == "elevation_datum_chain" for c in ceiling_h_candidates)
                else "section_derived"
                if any(c[1] == "section_derived" for c in ceiling_h_candidates)
                else "documented_ceiling_height"
            )
            ceil_wit = "; ".join(dict.fromkeys(c[2] for c in ceiling_h_candidates))[:200]

    tp_h: float | None = None
    tp_wit = ""
    if top_plate_candidates:
        tp_vals = [c[0] for c in top_plate_candidates]
        if max(tp_vals) - min(tp_vals) <= 0.05:
            tp_h = round(sum(tp_vals) / len(tp_vals), 4)
            tp_wit = "; ".join(dict.fromkeys(c[1] for c in top_plate_candidates))[:200]

    # Precedence: explicit FCL/CLG clear ceiling height takes precedence;
    # when absent, TP-FSL establishes documented nominal standard wall/flat ceiling height
    # ("tp_fsl_nominal") strictly distinct from exact clear ceiling height (no blind 10mm deduction).
    nom_ceil_h: float | None = None
    nom_ceil_auth = "unknown_height"
    nom_ceil_wit = ""
    if ceil_h is not None:
        wall_h, wall_auth, wall_wit = ceil_h, ceil_auth, ceil_wit
    elif tp_h is not None:
        wall_h, wall_auth, wall_wit = tp_h, "tp_fsl_nominal", tp_wit
        nom_ceil_h, nom_ceil_auth, nom_ceil_wit = tp_h, "tp_fsl_nominal", tp_wit
    else:
        wall_h, wall_auth, wall_wit = None, "unknown_height", ""

    door_h: float | None = None
    door_wit = ""
    if door_h_candidates:
        dvals = [c[0] for c in door_h_candidates]
        if max(dvals) - min(dvals) <= 0.05:
            door_h = round(sum(dvals) / len(dvals), 4)
            door_wit = "; ".join(dict.fromkeys(c[1] for c in door_h_candidates))[:200]

    roof_pitch: float | None = None
    roof_wit = ""
    effective_pitch = pitch_candidates if pitch_candidates else (
        elev_degree_candidates if len(elev_degree_candidates) >= 2 else []
    )
    if effective_pitch:
        pvals = [c[0] for c in effective_pitch]
        if max(pvals) - min(pvals) <= 1.0:
            roof_pitch = round(sum(pvals) / len(pvals), 2)
            roof_wit = "; ".join(dict.fromkeys(c[1] for c in effective_pitch))[:200]

    slab_mm: int | None = None
    slab_wit = ""
    if slab_candidates:
        svals = {c[0] for c in slab_candidates}
        if len(svals) == 1:
            slab_mm = next(iter(svals))
            slab_wit = "; ".join(dict.fromkeys(c[1] for c in slab_candidates))[:200]

    return DocumentedVerticalEvidence(
        wall_height_m=wall_h,
        wall_height_authority=wall_auth,
        wall_height_witness=wall_wit,
        ceiling_height_m=ceil_h,
        ceiling_height_authority=ceil_auth,
        ceiling_height_witness=ceil_wit,
        nominal_ceiling_height_m=nom_ceil_h,
        nominal_ceiling_authority=nom_ceil_auth,
        nominal_ceiling_witness=nom_ceil_wit,
        top_plate_height_m=tp_h,
        top_plate_witness=tp_wit,
        door_head_height_m=door_h,
        door_head_witness=door_wit,
        roof_pitch_deg=roof_pitch,
        roof_pitch_witness=roof_wit,
        slab_thickness_mm=slab_mm,
        slab_witness=slab_wit,
    )


_STOREY_TITLE_RE = re.compile(
    r"\b(BASEMENT|LOWER\s+GROUND|GROUND\s+FLOOR|MAIN\s+FLOOR|LOWER\s+FLOOR|FIRST\s+FLOOR|"
    r"SECOND\s+FLOOR|THIRD\s+FLOOR|UPPER\s+FLOOR|MEZZANINE|LEVEL\s*\d+|FLOOR\s+PLAN)\b",
    re.IGNORECASE,
)
_STAIR_VOID_TOKEN_RE = re.compile(r"\b(?:STAIR(?:S|WELL)?|VOID|OPEN\s+BELOW|OPEN\s+TO\s+BELOW)\b", re.IGNORECASE)


def _extract_wall_cluster_signature(page: fitz.Page) -> tuple[float, float, Any | None]:
    """Compute a 72-DPI thick-dark-wall balance score and normalized 64x64 building silhouette.

    Excludes sheet titleblocks and full-height sidebar dividers (e.g. electrical legends)
    so duplicate electrical/slab overlay sheets sharing an identical building wall layout
    match their architectural floor plan with high IoU (> 0.72), while distinct upper
    storeys stay cleanly separated.
    """
    import cv2
    import numpy as np

    pix = page.get_pixmap(dpi=72, colorspace=fitz.csGRAY)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
    body = img[int(pix.height * 0.05) : int(pix.height * 0.82), int(pix.width * 0.05) : int(pix.width * 0.88)]
    if body.size == 0:
        return 0.0, 0.0, None
    dark = (body < 90).astype(np.uint8) * 255
    h_mask = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (18, 2)))
    v_mask = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (2, 18)))
    thick_h = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (18, 14)))
    thick_v = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (14, 18)))
    h_wall = cv2.subtract(h_mask, thick_h)
    v_wall = cv2.subtract(v_mask, thick_v)
    hp = int(np.count_nonzero(h_wall))
    vp = int(np.count_nonzero(v_wall))
    if hp < 400 or vp < 400:
        return 0.0, 0.0, None
    balance = min(hp, vp) / max(1.0, float(max(hp, vp)))
    geom_score = (hp + vp) * balance

    wm = cv2.bitwise_or(h_wall, v_wall)
    n_cc, lbl, stats, _ = cv2.connectedComponentsWithStats(wm, connectivity=8)
    clean_wm = np.zeros_like(wm)
    for k in range(1, n_cc):
        if stats[k, cv2.CC_STAT_HEIGHT] > body.shape[0] * 0.65 or stats[k, cv2.CC_STAT_WIDTH] > body.shape[1] * 0.80:
            continue
        clean_wm[lbl == k] = 255
    dil = cv2.dilate(clean_wm, np.ones((25, 25), np.uint8))
    n2, l2, _s2, _ = cv2.connectedComponentsWithStats(dil, connectivity=8)
    if n2 > 1:
        best = max(range(1, n2), key=lambda k: int(np.count_nonzero(clean_wm[l2 == k])))
        clean_wm = np.where(l2 == best, clean_wm, 0).astype(np.uint8)
    ys, xs = np.nonzero(clean_wm)
    if ys.size == 0 or xs.size == 0:
        return geom_score, 0.0, None
    crop = clean_wm[int(ys.min()) : int(ys.max()) + 1, int(xs.min()) : int(xs.max()) + 1]
    aspect = float(crop.shape[1]) / max(1.0, float(crop.shape[0]))
    norm = cv2.dilate(cv2.resize(crop, (64, 64), interpolation=cv2.INTER_AREA), np.ones((3, 3), np.uint8)) > 20
    return geom_score, aspect, norm


def _silhouette_is_duplicate(
    aspect: float,
    norm: Any | None,
    accepted: Sequence[tuple[float, Any]],
    *,
    iou_threshold: float = 0.72,
    max_aspect_diff: float = 0.15,
) -> bool:
    if norm is None or not accepted:
        return False
    import numpy as np

    for prev_ar, prev_norm in accepted:
        if prev_norm is None:
            continue
        if abs(aspect - prev_ar) > max_aspect_diff:
            continue
        inter = int(np.count_nonzero(norm & prev_norm))
        union = int(np.count_nonzero(norm | prev_norm))
        if union > 0 and (inter / union) >= iou_threshold:
            return True
    return False


def classify_pdf_sheets(
    pdf_path: str | Path,
    *,
    doc: fitz.Document | None = None,
    page_texts: Mapping[int, str] | None = None,
) -> tuple[ClassifiedSheetInfo, ...]:
    """Classify every page of an architectural PDF (floor/roof/elevation/section/RCP/structural/electrical)."""
    from pb_source_vector_outlined_text_ocr_shadow import (
        detect_outlined_text_drawing_body,
    )

    out: list[ClassifiedSheetInfo] = []
    own_doc = doc is None
    active_doc = fitz.open(pdf_path) if own_doc else doc
    try:
        for i, page in enumerate(active_doc):
            text = page_texts[i] if (page_texts is not None and i in page_texts) else page.get_text("text")
            upper_text = text.upper()
            scales = [float(m) for m in _SCALE_RATIO_RE.findall(text)]
            has_plan_scale = any(50.0 <= s <= 125.0 for s in scales)
            upper_words = set(re.findall(r"[A-Z]+", upper_text))
            room_hits = len(upper_words & _FLOOR_PLAN_ROOM_TOKENS)
            has_fp_title = bool(_FLOOR_PLAN_TITLE_RE.search(text)) and not bool(
                _NON_FLOOR_PLAN_TITLE_RE.search(text)
            )
            storey_lbl = _page_storey_label(text)

            if re.search(r"\b(?:REFLECTED\s+CEILING|RCP)\b", upper_text):
                kind = "rcp"
            elif re.search(r"\bELECTRICAL\b", upper_text):
                kind = "electrical"
            elif re.search(r"\bROOF\s+PLAN\b", upper_text):
                kind = "roof_plan"
            elif re.search(r"\b(?:SLAB|FOOTING|FRAMING|BRACING|STRUCTURAL|ENGINEERING)\s+PLAN\b", upper_text):
                kind = "structural"
            elif re.search(r"\bSITE\s+PLAN\b", upper_text):
                kind = "site_plan"
            elif has_fp_title or room_hits >= 3:
                kind = "floor_plan"
            elif re.search(r"\bSECTION\b", upper_text) and re.search(r"\bELEVATION\b", upper_text):
                kind = "section"
            elif re.search(r"\bELEVATION(?:S)?\b", upper_text):
                kind = "elevation"
            elif re.search(r"\bSECTION(?:S)?\b", upper_text):
                kind = "section"
            elif re.search(r"\b(?:SCHEDULE|SPECIFICATION|GENERAL\s+NOTES|LEGEND)\b", upper_text):
                kind = "schedule_or_notes"
            else:
                kind = "other"

            assessment = detect_outlined_text_drawing_body(page, page_index=i)
            wall_score = 0.0
            if assessment.outlined_text_suspected:
                wall_score, _ar, _norm = _extract_wall_cluster_signature(page)
                if wall_score >= 1000.0 and kind == "other":
                    kind = "floor_plan"

            out.append(
                ClassifiedSheetInfo(
                    page_index=i,
                    sheet_kind=kind,
                    storey_label=storey_lbl,
                    is_outlined_text=assessment.outlined_text_suspected,
                    has_floor_plan_scale=has_plan_scale,
                    wall_plan_score=round(wall_score, 1),
                )
            )
    finally:
        if own_doc:
            active_doc.close()
    return tuple(out)


def discover_all_floor_plan_pages(
    pdf_path: str | Path,
    *,
    doc: fitz.Document | None = None,
    page_texts: Mapping[int, str] | None = None,
) -> tuple[DiscoveredFloorPlanPage, ...]:
    """Discover EVERY distinct architectural building-level floor plan in a PDF (zero hardcoded pages).

    - Pass 1 discovers native-text floor-plan sheets (Ground, First, Second, Lower, Upper, etc.)
      and deduplicates duplicate electrical/slab overlays via title exclusion + silhouette check.
    - Pass 2 (only when Pass 1 finds no native-text floor plans) discovers outlined-text CAD
      floor-plan storeys via 72-DPI orthogonal dark-wall morphology and deduplicates identical
      wall-footprint electrical/slab overlays (building-cluster IoU >= 0.72).
    """
    from pb_source_vector_outlined_text_ocr_shadow import (
        detect_outlined_text_drawing_body,
    )

    native_candidates: list[tuple[float, int, str]] = []
    outlined_candidates: list[tuple[float, int, float, Any]] = []

    own_doc = doc is None
    active_doc = fitz.open(pdf_path) if own_doc else doc
    try:
        for i, page in enumerate(active_doc):
            text = page_texts[i] if (page_texts is not None and i in page_texts) else page.get_text("text")
            upper_words = set(re.findall(r"[A-Z]+", text.upper()))
            room_hits = len(upper_words & _FLOOR_PLAN_ROOM_TOKENS)
            is_non_fp = bool(_NON_FLOOR_PLAN_TITLE_RE.search(text))
            has_fp_title = bool(_FLOOR_PLAN_TITLE_RE.search(text)) and not is_non_fp
            scales = [float(m) for m in _SCALE_RATIO_RE.findall(text)]
            has_plan_scale = any(50.0 <= s <= 125.0 for s in scales)
            drawing_count = _page_drawing_item_count(page)
            has_raster = len(page.get_images()) > 0
            # Same qualification as the primary rule: a floor plan that merely cross-references a
            # slab/electrical plan in its notes is still a floor plan.
            if (room_hits >= 3 or has_fp_title) and (drawing_count >= 20 or has_raster):
                score = (
                    room_hits * 10.0
                    + (35.0 if has_fp_title else 0.0)
                    + (20.0 if has_plan_scale else 0.0)
                    + min(drawing_count, 20000) / 1000.0
                )
                # A further storey needs its own short plan title line (e.g. "FIRST FLOOR PLAN").
                # Room words, numbered notes ("REFER TO FLOOR PLAN"), schedules' group headings and
                # title-block addresses ("LEVEL 1, 12 SOME RD") never create a level.
                explicit, lbl = _page_storey_title(text)
                native_candidates.append((score, i, lbl, explicit))
                continue

            assessment = detect_outlined_text_drawing_body(page, page_index=i)
            if assessment.outlined_text_suspected:
                geom_score, ar, norm = _extract_wall_cluster_signature(page)
                if geom_score > 0.0:
                    outlined_candidates.append((geom_score, i, ar, norm))

        if native_candidates:
            max_s = max(c[0] for c in native_candidates)
            # The primary level is always the unchanged single-storey choice (highest score).
            best = max(native_candidates, key=lambda c: (c[0], -c[1]))
            selected_native: list[tuple[int, str, float]] = [(best[1], best[2] or "FLOOR PLAN", best[0])]
            seen_labels: set[str] = {best[2]} if best[2] else set()
            # Further storeys: strong (>= 55% of best), explicitly titled, one page per distinct label.
            for score, p_idx, lbl, explicit in sorted(native_candidates, key=lambda c: (-c[0], c[1])):
                if p_idx == best[1] or not explicit or not lbl or score < max(45.0, 0.55 * max_s):
                    continue
                if lbl in seen_labels:
                    continue
                seen_labels.add(lbl)
                selected_native.append((p_idx, lbl, score))
            selected_native.sort(key=lambda item: item[0])
            return tuple(
                DiscoveredFloorPlanPage(
                    page_index=p_idx,
                    storey_index=s_idx,
                    level_id=f"level-{s_idx + 1}",
                    storey_label=lbl,
                    is_outlined_text=False,
                    wall_plan_score=round(sc, 1),
                )
                for s_idx, (p_idx, lbl, sc) in enumerate(selected_native)
            )

        if outlined_candidates:
            max_score = max(c[0] for c in outlined_candidates)
            top_tier = [c for c in outlined_candidates if c[0] >= 0.55 * max_score]
            top_tier.sort(key=lambda c: c[1])  # chronological sheet order (Ground -> First -> ...)
            accepted_sigs: list[tuple[float, Any]] = []
            distinct: list[DiscoveredFloorPlanPage] = []
            for score, p_idx, ar, norm in top_tier:
                if _silhouette_is_duplicate(ar, norm, accepted_sigs):
                    continue
                accepted_sigs.append((ar, norm))
                s_idx = len(distinct)
                distinct.append(
                    DiscoveredFloorPlanPage(
                        page_index=p_idx,
                        storey_index=s_idx,
                        level_id=f"level-{s_idx + 1}",
                        storey_label=f"STOREY {s_idx + 1}",
                        is_outlined_text=True,
                        wall_plan_score=round(score, 1),
                    )
                )
            if distinct:
                return tuple(distinct)
    finally:
        if own_doc:
            active_doc.close()

    raise ValueError("source_plan_no_floor_plan_page_discovered")


def _primary_floor_plan_page_index(
    pdf_path: str | Path,
    *,
    doc: fitz.Document | None = None,
    page_texts: Mapping[int, str] | None = None,
) -> int:
    """Primary floor-plan page: the unchanged single-storey selection rule (highest-scoring native sheet,
    else the earliest top-tier outlined-text sheet). Kept identical so single-level imports do not move.

    Auto-select the primary architectural floor-plan page (zero hardcoded page numbers).

    Pass 1 scores pages with native embedded room labels / floor-plan titles.
    Pass 2 (only when Pass 1 finds no native-text floor plan) scores
    outlined-text CAD sheets (detected via ``detect_outlined_text_drawing_body``)
    by orthogonal dark-filled architectural wall-band geometry.
    """
    best_idx = -1
    best_score = -1.0
    outlined_candidates: list[tuple[float, int]] = []
    from pb_source_vector_outlined_text_ocr_shadow import (
        detect_outlined_text_drawing_body,
    )

    own_doc = doc is None
    active_doc = fitz.open(pdf_path) if own_doc else doc
    try:
        for i, page in enumerate(active_doc):
            text = page_texts[i] if (page_texts is not None and i in page_texts) else page.get_text("text")
            upper_words = set(re.findall(r"[A-Z]+", text.upper()))
            room_hits = len(upper_words & _FLOOR_PLAN_ROOM_TOKENS)
            has_fp_title = bool(_FLOOR_PLAN_TITLE_RE.search(text)) and not bool(
                _NON_FLOOR_PLAN_TITLE_RE.search(text)
            )
            scales = [float(m) for m in _SCALE_RATIO_RE.findall(text)]
            has_plan_scale = any(50.0 <= s <= 125.0 for s in scales)
            drawing_count = _page_drawing_item_count(page)
            has_raster = len(page.get_images()) > 0
            if (room_hits >= 3 or has_fp_title) and (drawing_count >= 20 or has_raster):
                score = (
                    room_hits * 10.0
                    + (35.0 if has_fp_title else 0.0)
                    + (20.0 if has_plan_scale else 0.0)
                    + min(drawing_count, 20000) / 1000.0
                )
                if score > best_score:
                    best_score = score
                    best_idx = i
                continue

            # Track outlined-text CAD candidates in case the entire PDF has outlined text.
            assessment = detect_outlined_text_drawing_body(page, page_index=i)
            if assessment.outlined_text_suspected:
                import cv2
                import numpy as np

                pix = page.get_pixmap(dpi=72, colorspace=fitz.csGRAY)
                img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
                body = img[: int(pix.height * 0.82), : int(pix.width * 0.88)]
                dark = (body < 90).astype(np.uint8) * 255
                h_mask = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (18, 2)))
                v_mask = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (2, 18)))
                thick_h = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (18, 14)))
                thick_v = cv2.morphologyEx(dark, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (14, 18)))
                hp = int(np.count_nonzero(cv2.subtract(h_mask, thick_h)))
                vp = int(np.count_nonzero(cv2.subtract(v_mask, thick_v)))
                if hp >= 400 and vp >= 400:
                    balance = min(hp, vp) / max(1.0, float(max(hp, vp)))
                    geom_score = (hp + vp) * balance
                    outlined_candidates.append((geom_score, i))
    finally:
        if own_doc:
            active_doc.close()
    if best_idx >= 0:
        return best_idx
    if outlined_candidates:
        max_score = max(s for s, _ in outlined_candidates)
        # Among top-tier architectural floor plans (e.g. Ground vs First vs Electrical
        # sharing the same structural wall layout), prefer the earliest sheet (Ground Floor).
        top_tier = [idx for s, idx in outlined_candidates if s >= 0.65 * max_score]
        return min(top_tier)
    raise ValueError("source_plan_no_floor_plan_page_discovered")


def discover_floor_plan_page_index(
    pdf_path: str | Path,
    *,
    doc: fitz.Document | None = None,
    page_texts: Mapping[int, str] | None = None,
) -> int:
    """Auto-select the primary architectural floor-plan page (zero hardcoded page numbers)."""
    return _primary_floor_plan_page_index(pdf_path, doc=doc, page_texts=page_texts)


_TITLE_LINE_MAX_CHARS = 48
_NUMBERED_NOTE_RE = re.compile(r"^\s*(?:\d+|[A-Z])[.)]\s")
# Services/discipline overlays reuse the architectural outline but are not building levels.
_DISCIPLINE_TITLE_RE = re.compile(
    r"\b(?:ELECTRICAL|LIGHTING|POWER|DATA|COMMUNICATIONS|MECHANICAL|HYDRAULIC|PLUMBING|DRAINAGE|"
    r"FIRE|SLAB|FOOTING|STRUCTURAL|FRAMING|BRACING|SETOUT|SET-OUT|DEMOLITION|FURNITURE|LANDSCAPE)\b",
    re.IGNORECASE,
)


def _plan_title_lines(text: str) -> list[str]:
    """Short drawing-title lines that name a plan; never numbered notes, addresses or long prose."""
    out: list[str] = []
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if not line or len(line) > _TITLE_LINE_MAX_CHARS or _NUMBERED_NOTE_RE.match(line) or "," in line:
            continue
        if (
            re.search(r"\bPLAN\b", line, re.IGNORECASE)
            and not _NON_FLOOR_PLAN_TITLE_RE.search(line)
            and not _DISCIPLINE_TITLE_RE.search(line)
        ):
            out.append(line)
    return out


def _page_drawing_item_count(page: fitz.Page) -> int:
    """Total vector path items on a page, for sheet scoring only.

    Uses PyMuPDF's raw drawing list: the same items as ``get_drawings()`` without building a Python
    Point/Rect object per coordinate, which made scoring every sheet of a set dominate page discovery.
    """
    return sum(len(d.get("items") or ()) for d in page.get_cdrawings())


def _page_storey_title(text: str) -> tuple[bool, str]:
    """``(has_floor_plan_title_line, storey_label)`` from drawing-title lines only."""
    for line in _plan_title_lines(text):
        sm = _STOREY_TITLE_RE.search(line)
        if sm:
            return True, re.sub(r"\s+", " ", sm.group(1).upper()).strip()
    return False, ""


def _page_storey_label(text: str) -> str:
    return _page_storey_title(text)[1]


def _detect_stair_void_zones(
    raw_words: Sequence[Sequence[Any]],
    rooms: Sequence[SourceRoomPolygon],
    *,
    origin_pdf_pts: tuple[float, float],
    m_per_pt: float,
) -> tuple[dict[str, Any], ...]:
    """Identify documented stair/void annotations on a floor plan without fabricating geometry."""
    ox, oy = origin_pdf_pts
    zones: list[dict[str, Any]] = []
    seen_rooms: set[str] = set()
    for r in rooms:
        if r.space_class == "internal" and _STAIR_VOID_TOKEN_RE.search(r.label or ""):
            seen_rooms.add(r.room_id)
            zones.append(
                {
                    "kind": "void" if "VOID" in (r.label or "").upper() else "stair",
                    "roomId": r.room_id,
                    "label": r.label,
                    "areaM2": r.area_m2,
                    "bboxM": [round(v, 3) for v in r.bbox_m],
                }
            )
    for w in raw_words:
        txt = str(w[4]).strip()
        if not _STAIR_VOID_TOKEN_RE.search(txt):
            continue
        cx = round((0.5 * (float(w[0]) + float(w[2])) - ox) * m_per_pt, 3)
        cy = round((0.5 * (float(w[1]) + float(w[3])) - oy) * m_per_pt, 3)
        if any(
            abs(float(z["bboxM"][0]) - cx) <= 2.5 and abs(float(z["bboxM"][1]) - cy) <= 2.5
            for z in zones
        ):
            continue
        zones.append(
            {
                "kind": "void" if "VOID" in txt.upper() else "stair",
                "roomId": None,
                "label": txt.upper(),
                "areaM2": None,
                "bboxM": [cx, cy, cx, cy],
            }
        )
    return tuple(zones)


_FILL_WALL_MIN_ELONGATION = 3.0
_FILL_WALL_MIN_UNCOVERED = 0.5


def _internal_walls_from_recorded_wall_fills(
    fills: Mapping[Any, Any],
    drawings: Sequence[Any],
    existing: Sequence[SourceWallSegment],
    to_m: Any,
    m_per_pt: float,
    *,
    footprint_bbox_pt: tuple[float, float, float, float],
    excluded_path_ids: set[int],
) -> list[SourceWallSegment]:
    """Internal wall pieces for solid wall-layer fills the room tracer kept as barrier fills.

    A recorded fill qualifies only when its source row is on an explicit wall
    layer, its bounds are an elongated wall-thick band, and at least half of
    it is not already covered by an existing wall piece. VR geometry; no
    thickness authority label, like the strip-derived internal walls.
    """
    if m_per_pt <= 0 or not fills:
        return []
    from shapely.geometry import LineString as _LineString
    from shapely.ops import unary_union as _unary_union

    from pb_layered_wall_doorway_room_ring_shadow import (
        is_explicit_wall_layer_name, _orthogonal_wall_fill_strips,
    )

    covered = _unary_union([
        _LineString([w.start_m, w.end_m]).buffer(0.5 * w.thickness_m, cap_style=2)
        for w in existing
        if math.dist(w.start_m, w.end_m) > 1e-9
    ]) if existing else ShapelyPolygon()
    fx0, fy0, fx1, fy1 = footprint_bbox_pt
    out: list[SourceWallSegment] = []
    # A polygon bounding box is not a wall body. Use the already established
    # canonical orthogonal-fill decomposition for notches/pockets. Do not fill
    # their missing quadrants or holes. Unresolved curved/mitered shapes stay
    # in the canonical candidate model, rather than inventing a rectangle.
    pieces = []
    for key, poly in sorted(fills.items(), key=lambda kv: (int(kv[0][0]), tuple(kv[1].bounds))):
        if not poly.is_valid or poly.is_empty:
            continue
        bbox_area = (poly.bounds[2]-poly.bounds[0])*(poly.bounds[3]-poly.bounds[1])
        if bbox_area <= 0:
            continue
        if not poly.interiors and poly.area >= .85*bbox_area:
            pieces.append((key,poly,0))
        elif not poly.interiors and len(poly.exterior.coords) <= 128:
            for i,bar in enumerate(_orthogonal_wall_fill_strips(int(key[0]),poly)):
                # The producer has a noise buffer. Require the actual cell to
                # be inside the unbuffered source polygon for VR wall bodies.
                if bar.polygon.difference(poly).area <= 1e-6*bar.polygon.area:
                    pieces.append((key,bar.polygon,i+1))
    for key, poly, part in pieces:
        path_idx = int(key[0])
        if path_idx in excluded_path_ids or not 0 <= path_idx < len(drawings):
            continue
        layer_name = str(drawings[path_idx].get("layer") or "")
        if not is_explicit_wall_layer_name(layer_name):
            continue
        bx0, by0, bx1, by1 = (float(v) for v in poly.bounds)
        if bx1 < fx0 or bx0 > fx1 or by1 < fy0 or by0 > fy1:
            continue
        w_pt, h_pt = bx1 - bx0, by1 - by0
        long_pt, thick_pt = max(w_pt, h_pt), min(w_pt, h_pt)
        if thick_pt <= 0 or long_pt < _FILL_WALL_MIN_ELONGATION * thick_pt:
            continue
        thick_m = thick_pt * m_per_pt
        if long_pt * m_per_pt < _MIN_WALL_LENGTH_M or not _MIN_WALL_THICKNESS_M <= thick_m <= _MAX_WALL_THICKNESS_M:
            continue
        if w_pt >= h_pt:
            cy = 0.5 * (by0 + by1)
            p0, p1 = to_m(bx0, cy), to_m(bx1, cy)
        else:
            cx = 0.5 * (bx0 + bx1)
            p0, p1 = to_m(cx, by0), to_m(cx, by1)
        piece = _LineString([p0, p1]).buffer(0.5 * thick_m, cap_style=2)
        if piece.area <= 0 or piece.difference(covered).area < _FILL_WALL_MIN_UNCOVERED * piece.area:
            continue
        out.append(
            SourceWallSegment(
                wall_id=f"raw-int-fill-{path_idx:05d}" + (f"-part-{part}" if part else ""),
                role="internal",
                start_m=p0,
                end_m=p1,
                thickness_m=round(thick_m, 4),
                native_path_ids=(path_idx,),
                layer_name=layer_name,
            )
        )
    return out


_PARTY_LEAF_MIN_ELONGATION = 3.0
_PARTY_LEAF_MIN_ALONG_OVERLAP = 0.5


def _party_wall_leaf_envelope_pt(
    divider: Mapping[str, Any],
    drawings: Sequence[Any],
    m_per_pt: float,
) -> tuple[float, float, float, float] | None:
    """Face-to-face envelope of a party-wall divider drawn as separate filled leaves.

    Returns the union rect of the divider's own native paths only when every
    listed path is a dark filled strip running along the divider, the strips
    sit at two or more distinct cross positions (separate leaves), every leaf
    overlaps the others along the divider, and the union's cross width is a
    plausible wall thickness. Anything else returns ``None`` and the caller
    keeps the producer's bounds. Thickness evidence only: the divider's wall
    role stays unauthenticated.
    """
    vertical = divider.get("orientation") == "vertical"
    rects = []
    for pid in divider.get("wall_native_path_ids") or ():
        if type(pid) is not int or not 0 <= pid < len(drawings):
            return None
        r = dark_fill_rect(drawings[pid])
        if r is None:
            return None
        x0, y0, x1, y1 = r
        cross, along = ((x0, x1), (y0, y1)) if vertical else ((y0, y1), (x0, x1))
        if along[1] - along[0] < _PARTY_LEAF_MIN_ELONGATION * (cross[1] - cross[0]):
            return None
        rects.append((cross, along))
    if len(rects) < 2 or m_per_pt <= 0:
        return None
    # Group strips into leaves by overlapping cross ranges.
    leaves: list[list[float]] = []  # [cross0, cross1, along0, along1]
    for (c0, c1), (a0, a1) in sorted(rects):
        if leaves and c0 <= leaves[-1][1]:
            leaf = leaves[-1]
            leaf[1] = max(leaf[1], c1)
            leaf[2] = min(leaf[2], a0)
            leaf[3] = max(leaf[3], a1)
        else:
            leaves.append([c0, c1, a0, a1])
    if len(leaves) < 2:
        return None
    for i, la in enumerate(leaves):
        for lb in leaves[i + 1:]:
            overlap = min(la[3], lb[3]) - max(la[2], lb[2])
            shorter = min(la[3] - la[2], lb[3] - lb[2])
            if overlap < _PARTY_LEAF_MIN_ALONG_OVERLAP * shorter:
                return None
    c0 = min(leaf[0] for leaf in leaves)
    c1 = max(leaf[1] for leaf in leaves)
    if not _MIN_WALL_THICKNESS_M <= (c1 - c0) * m_per_pt <= _MAX_WALL_THICKNESS_M:
        return None
    a0 = min(leaf[2] for leaf in leaves)
    a1 = max(leaf[3] for leaf in leaves)
    return (c0, a0, c1, a1) if vertical else (a0, c0, a1, c1)


def _exterior_wall_centrelines_m(
    ext_pts: Sequence[Sequence[float]],
    drawings: Sequence[Any],
    trace: Mapping[str, Any],
    to_m: Any,
    m_per_pt: float,
    room_rings_pt: Sequence[Sequence[tuple[float, float]]] = (),
) -> list[tuple[Any, Any, float, str]]:
    """One ``(start_m, end_m, thickness_m, thickness_authority)`` per traced edge ``i -> i+1``.

    The traced outer face is preserved; centrelines sit half a thickness inside it.
    Source wall bands (and aperture spans between them) are never overridden. An
    edge without source thickness may take a consistent clearance to the adjacent
    traced room edge (``room_clearance_vr_only``, VR geometry only), else the
    provisional default.
    """
    pts = [(float(p[0]), float(p[1])) for p in ext_pts]
    n_edges = len(pts) - 1
    default_m = _DEFAULT_EXTERNAL_THICKNESS_MM / 1000.0
    fallback = [(to_m(*pts[i]), to_m(*pts[i + 1]), default_m, THICKNESS_PROVISIONAL_DEFAULT) for i in range(max(0, n_edges))]
    ring = pts[:-1] if len(pts) > 1 and math.dist(pts[0], pts[-1]) <= 1e-6 else list(pts)
    if n_edges < 2 or len(ring) < 3 or abs(signed_ring_area(ring)) <= 1e-9 or m_per_pt <= 0:
        return fallback
    band_rects = []
    for pid in trace.get("external_wall_native_source_paths") or ():
        if type(pid) is int and 0 <= pid < len(drawings):
            r = dark_fill_rect(drawings[pid])
            if r is not None:
                band_rects.append(r)
    orientation = signed_ring_area(ring)
    min_len_pt = _MIN_WALL_LENGTH_M / m_per_pt
    thick_pt: list[float | None] = []
    authority: list[str] = []
    for i in range(len(ring)):
        a, b = ring[i], ring[(i + 1) % len(ring)]
        t_pt = None
        if math.dist(a, b) >= min_len_pt:
            normal = inward_normal(a, b, orientation)
            if normal is not None:
                t_pt = authenticated_edge_thickness_pt(a, b, normal, band_rects)
        if t_pt is not None and not (_MIN_WALL_THICKNESS_M <= t_pt * m_per_pt <= _MAX_WALL_THICKNESS_M):
            t_pt = None
        thick_pt.append(t_pt)
        authority.append(THICKNESS_SOURCE_WALL_BAND if t_pt is not None else THICKNESS_PROVISIONAL_DEFAULT)
    for i, (t_pt, auth) in enumerate(inherit_aperture_span_thickness(ring, list(thick_pt), min_len_pt)):
        if t_pt is not None and auth is not None:
            thick_pt[i] = t_pt
            authority[i] = auth
    if room_rings_pt:
        min_clear_pt = _ROOM_CLEARANCE_MIN_M / m_per_pt
        max_clear_pt = _DEFAULT_EXTERNAL_THICKNESS_MM / 1000.0 / m_per_pt
        for i in range(len(ring)):
            if thick_pt[i] is not None:
                continue
            a, b = ring[i], ring[(i + 1) % len(ring)]
            if math.dist(a, b) < min_len_pt:
                continue
            normal = inward_normal(a, b, orientation)
            if normal is None:
                continue
            c_pt = room_clearance_edge_thickness_pt(
                a, b, normal, room_rings_pt, min_pt=min_clear_pt, max_pt=max_clear_pt, m_per_pt=m_per_pt
            )
            if c_pt is not None:
                thick_pt[i] = c_pt
                authority[i] = THICKNESS_ROOM_CLEARANCE
    default_pt = default_m / m_per_pt
    # Sub-wall jogs carry the thickness of the nearest preceding full edge.
    resolved = [t if t is not None else default_pt for t in thick_pt]
    for i in range(len(ring)):
        if math.dist(ring[i], ring[(i + 1) % len(ring)]) < min_len_pt:
            for k in range(1, len(ring)):
                j = (i - k) % len(ring)
                if math.dist(ring[j], ring[(j + 1) % len(ring)]) >= min_len_pt:
                    resolved[i] = resolved[j]
                    break
    edges = inward_offset_ring_edges(ring, [0.5 * t for t in resolved])
    out: list[tuple[Any, Any, float, str]] = []
    for i in range(n_edges):
        e = edges[i] if i < len(edges) else None
        if e is None:
            out.append((None, None, default_m, THICKNESS_PROVISIONAL_DEFAULT))
            continue
        out.append((to_m(*e[0]), to_m(*e[1]), round(resolved[i] * m_per_pt, 4), authority[i]))
    return out


def bridge_opening_wall_gaps(
    walls: Sequence[SourceWallSegment],
    openings: Sequence[SourceOpeningCandidate],
    *,
    lateral_tol_m: float = 0.28,
    max_gap_extra_m: float = 0.60,
) -> tuple[SourceWallSegment, ...]:
    """Bridge collinear, corner-adjacent, or alcove wall stubs across traced openings so openings have hosts.

    Only bridges where an actual traced opening sits inside a doorway/window gap
    bounded by existing walls (two collinear stubs, one collinear stub + a
    perpendicular jamb wall, or two perpendicular jamb walls for alcove/robe
    openings); never fabricates walls across untraced open spaces.
    """
    current = list(walls)

    def _has_perp_jamb(pos_along: float, op_line: float, horiz: bool, tol: float = 0.38) -> float | None:
        best_pos: float | None = None
        best_d = tol
        for w in current:
            dx = w.end_m[0] - w.start_m[0]
            dy = w.end_m[1] - w.start_m[1]
            if math.hypot(dx, dy) < _MIN_WALL_LENGTH_M:
                continue
            w_horiz = abs(dx) >= abs(dy)
            if w_horiz == horiz:
                continue
            if horiz:
                w_x = 0.5 * (w.start_m[0] + w.end_m[0])
                wy0, wy1 = sorted((w.start_m[1], w.end_m[1]))
                if wy0 - tol <= op_line <= wy1 + tol:
                    d = abs(w_x - pos_along)
                    if d <= best_d:
                        best_d = d
                        best_pos = w_x
            else:
                w_y = 0.5 * (w.start_m[1] + w.end_m[1])
                wx0, wx1 = sorted((w.start_m[0], w.end_m[0]))
                if wx0 - tol <= op_line <= wx1 + tol:
                    d = abs(w_y - pos_along)
                    if d <= best_d:
                        best_d = d
                        best_pos = w_y
        return best_pos

    for op in openings:
        # Collect collinear stubs aligned with the opening orientation and lateral line.
        candidates: list[tuple[int, float, float, float, float]] = []
        already_hosted = False
        op_c = op.center_m[0] if op.horizontal else op.center_m[1]
        op_line = op.center_m[1] if op.horizontal else op.center_m[0]
        op_lo = op_c - 0.5 * op.width_m
        op_hi = op_c + 0.5 * op.width_m
        for idx, w in enumerate(current):
            dx = w.end_m[0] - w.start_m[0]
            dy = w.end_m[1] - w.start_m[1]
            length = math.hypot(dx, dy)
            if length < _MIN_WALL_LENGTH_M:
                continue
            w_horiz = abs(dx) >= abs(dy)
            if w_horiz != op.horizontal:
                continue
            if op.horizontal:
                w_line = 0.5 * (w.start_m[1] + w.end_m[1])
                s0, s1 = sorted((w.start_m[0], w.end_m[0]))
            else:
                w_line = 0.5 * (w.start_m[0] + w.end_m[0])
                s0, s1 = sorted((w.start_m[1], w.end_m[1]))
            perp = abs(w_line - op_line)
            if perp > lateral_tol_m:
                continue
            # If the opening already lies comfortably inside this wall, no bridging needed!
            if s0 + 0.05 <= op_c - 0.45 * op.width_m and op_c + 0.45 * op.width_m <= s1 - 0.05:
                already_hosted = True
                break
            candidates.append((idx, s0, s1, w_line, perp))
        if already_hosted:
            continue

        left_stubs = [c for c in candidates if c[2] <= op_c + 0.35 * op.width_m]
        right_stubs = [c for c in candidates if c[1] >= op_c - 0.35 * op.width_m]

        # Case 1: collinear stubs on both sides of the opening (prefer closest same-role pair).
        if left_stubs and right_stubs:
            best_pair: tuple[tuple[float, float], tuple[int, float, float, float, float], tuple[int, float, float, float, float]] | None = None
            for l_cand in left_stubs:
                w_l = current[l_cand[0]]
                for r_cand in right_stubs:
                    if l_cand[0] == r_cand[0]:
                        continue
                    w_r = current[r_cand[0]]
                    if w_l.role != w_r.role:
                        continue
                    gap = r_cand[1] - l_cand[2]
                    if -0.10 <= gap <= op.width_m + max_gap_extra_m:
                        perp_sum = l_cand[4] + r_cand[4]
                        key = (round(perp_sum, 3), abs(gap - op.width_m))
                        if best_pair is None or key < best_pair[0]:
                            best_pair = (key, l_cand, r_cand)
            if best_pair is not None:
                _, left, right = best_pair
                w_left, w_right = current[left[0]], current[right[0]]
                new_line = round(0.5 * (left[3] + right[3]), 4)
                new_s0 = round(min(left[1], right[1]), 4)
                new_s1 = round(max(left[2], right[2]), 4)
                p0 = (new_s0, new_line) if op.horizontal else (new_line, new_s0)
                p1 = (new_s1, new_line) if op.horizontal else (new_line, new_s1)
                bridged = SourceWallSegment(
                    wall_id=w_left.wall_id,
                    role=w_left.role,
                    start_m=p0,
                    end_m=p1,
                    thickness_m=round(0.5 * (w_left.thickness_m + w_right.thickness_m), 4),
                    native_path_ids=tuple(sorted(set(w_left.native_path_ids) | set(w_right.native_path_ids))),
                    layer_name=w_left.layer_name or w_right.layer_name,
                    height_m=w_left.height_m if w_left.height_m is not None else w_right.height_m,
                    thickness_authority=merged_thickness_authority(
                        (w_left.thickness_authority, w_right.thickness_authority)
                    ),
                    height_authority=(
                        w_left.height_authority
                        if w_left.height_authority != "unknown_height"
                        else w_right.height_authority
                    ),
                )
                hi, lo = max(left[0], right[0]), min(left[0], right[0])
                current.pop(hi)
                current[lo] = bridged
                continue

        # Case 2: corner-adjacent doorway (one collinear stub + perpendicular jamb wall on the far side).
        if left_stubs and not right_stubs:
            left = max(left_stubs, key=lambda c: c[2])
            if op_lo - left[2] <= max_gap_extra_m:
                far_jamb = _has_perp_jamb(op_hi, left[3], op.horizontal)
                if far_jamb is not None and far_jamb > left[2]:
                    w_left = current[left[0]]
                    new_line = round(left[3], 4)
                    new_s0 = round(left[1], 4)
                    new_s1 = round(max(op_hi + 0.06, far_jamb), 4)
                    p0 = (new_s0, new_line) if op.horizontal else (new_line, new_s0)
                    p1 = (new_s1, new_line) if op.horizontal else (new_line, new_s1)
                    current[left[0]] = SourceWallSegment(
                        wall_id=w_left.wall_id,
                        role=w_left.role,
                        start_m=p0,
                        end_m=p1,
                        thickness_m=w_left.thickness_m,
                        native_path_ids=tuple(sorted(set(w_left.native_path_ids) | set(op.native_path_ids))),
                        layer_name=w_left.layer_name,
                        height_m=w_left.height_m,
                        height_authority=w_left.height_authority,
                        thickness_authority=w_left.thickness_authority,
                    )
                    continue
        if right_stubs and not left_stubs:
            right = min(right_stubs, key=lambda c: c[1])
            if right[1] - op_hi <= max_gap_extra_m:
                far_jamb = _has_perp_jamb(op_lo, right[3], op.horizontal)
                if far_jamb is not None and far_jamb < right[1]:
                    w_right = current[right[0]]
                    new_line = round(right[3], 4)
                    new_s0 = round(min(op_lo - 0.06, far_jamb), 4)
                    new_s1 = round(right[2], 4)
                    p0 = (new_s0, new_line) if op.horizontal else (new_line, new_s0)
                    p1 = (new_s1, new_line) if op.horizontal else (new_line, new_s1)
                    current[right[0]] = SourceWallSegment(
                        wall_id=w_right.wall_id,
                        role=w_right.role,
                        start_m=p0,
                        end_m=p1,
                        thickness_m=w_right.thickness_m,
                        native_path_ids=tuple(sorted(set(w_right.native_path_ids) | set(op.native_path_ids))),
                        layer_name=w_right.layer_name,
                        height_m=w_right.height_m,
                        height_authority=w_right.height_authority,
                        thickness_authority=w_right.thickness_authority,
                    )
                    continue

        # Case 3: alcove/portal doorway framed directly by perpendicular walls on BOTH jambs
        # (e.g. robe/linen sliders, narrow WIR/WC doorways spanning wall-to-wall).
        if not left_stubs and not right_stubs:
            j_lo = _has_perp_jamb(op_lo, op_line, op.horizontal)
            j_hi = _has_perp_jamb(op_hi, op_line, op.horizontal)
            if j_lo is not None and j_hi is not None and (j_hi - j_lo) >= max(0.45, op.width_m - 0.15):
                new_line = round(op_line, 4)
                new_s0 = round(min(op_lo - 0.06, j_lo), 4)
                new_s1 = round(max(op_hi + 0.06, j_hi), 4)
                p0 = (new_s0, new_line) if op.horizontal else (new_line, new_s0)
                p1 = (new_s1, new_line) if op.horizontal else (new_line, new_s1)
                current.append(
                    SourceWallSegment(
                        wall_id=f"portal-header-{op.opening_id}",
                        role="internal",
                        start_m=p0,
                        end_m=p1,
                        thickness_m=_DEFAULT_INTERNAL_THICKNESS_MM / 1000.0,
                        native_path_ids=op.native_path_ids,
                    )
                )
                continue

        # Case 3b: jamb-authenticated internal closure opening (swing door, cavity slider, or
        # robe slider whose jamb-to-jamb threshold was directly proven by wall-ring closure)
        # where neither Case 1/2/3 bridged a collinear host yet — emit its exact jamb header wall.
        if op.family in ("internal_swing", "internal_passage", "cavity_slider", "robe_slider") and not already_hosted:
            new_line = round(op_line, 4)
            new_s0 = round(op_lo - 0.06, 4)
            new_s1 = round(op_hi + 0.06, 4)
            p0 = (new_s0, new_line) if op.horizontal else (new_line, new_s0)
            p1 = (new_s1, new_line) if op.horizontal else (new_line, new_s1)
            current.append(
                SourceWallSegment(
                    wall_id=f"closure-header-{op.opening_id}",
                    role="internal",
                    start_m=p0,
                    end_m=p1,
                    thickness_m=_DEFAULT_INTERNAL_THICKNESS_MM / 1000.0,
                    native_path_ids=op.native_path_ids,
                )
            )
    return tuple(current)


# A printed cavity-slider callout ("870 cs") names one leaf width. A wall gap
# whose span differs from that width by more than a frame/jamb allowance is a
# different opening (often a doorless passage beside the slider) and must not
# borrow the callout's type.
_CAVITY_CALLOUT_WIDTH_TOL_M = 0.25
UNCONFIRMED_DOORWAY_GAP_KIND = "unconfirmed_doorway_gap"


def _cavity_callout_width_matches_gap(mark: Mapping[str, Any], span_m: float) -> bool:
    try:
        width_mm = float(mark.get("label_width_mm") or 0.0)
    except (TypeError, ValueError):
        width_mm = 0.0
    if width_mm <= 0.0:
        return True  # no printed width: geometry gates alone decide
    return abs(span_m - width_mm / 1000.0) <= _CAVITY_CALLOUT_WIDTH_TOL_M


def _corroborate_unresolved_gaps_with_door_marks(
    unresolved_gaps: Sequence[Any],
    idc_marks: Sequence[Mapping[str, Any]],
    *,
    m_per_pt: float,
) -> tuple[list[tuple[str, Any]], list[tuple[tuple[float, float, float, float], str]]]:
    """Match unresolved wall gaps strictly corroborated by authenticated internal door marks.

    Requires strict geometric alignment along the wall band so open-plan spaces
    and un-doored archways are never spuriously closed:
    - ``native_swing_arc_leaf``: >= 65% parallel overlap along the gap and <= 3.5 pt perpendicular distance.
    - ``native_cavity_slider_callout``: parallel overlap within 4.0 pt and <= 6.0 pt perpendicular distance,
      A gap that passes the geometry gate but whose span differs from the
      callout's printed leaf width by more than ``_CAVITY_CALLOUT_WIDTH_TOL_M``
      is returned as ``UNCONFIRMED_DOORWAY_GAP_KIND`` (an open passage): a
      callout never types a gap of another size.
    """
    extra_rects: list[tuple[str, Any]] = []
    matched_openings: list[tuple[tuple[float, float, float, float], str]] = []
    for gi, g in enumerate(unresolved_gaps):
        span_pt = float(g.hi) - float(g.lo)
        span_m = span_pt * m_per_pt
        if not (0.50 <= span_m <= 1.60):
            continue
        b0, b1 = float(g.band[0]), float(g.band[1])
        for mark in idc_marks:
            bounds = mark.get("bounds_pdf_pts")
            if not bounds or len(bounds) < 4:
                continue
            mx0, my0, mx1, my1 = (float(v) for v in bounds[:4])
            kind = str(mark.get("kind") or "")
            if kind == "native_swing_arc_leaf":
                if g.horizontal:
                    ov = min(float(g.hi), mx1) - max(float(g.lo), mx0)
                    perp = min(abs(my0 - b1), abs(b0 - my1))
                    ok = ov >= 0.65 * min(span_pt, max(1e-6, mx1 - mx0)) and perp <= 3.5
                else:
                    ov = min(float(g.hi), my1) - max(float(g.lo), my0)
                    perp = min(abs(mx0 - b1), abs(b0 - mx1))
                    ok = ov >= 0.65 * min(span_pt, max(1e-6, my1 - my0)) and perp <= 3.5
            elif kind == "native_cavity_slider_callout":
                if g.horizontal:
                    ov = min(float(g.hi) + 4.0, mx1) - max(float(g.lo) - 4.0, mx0)
                    perp = min(abs(my0 - b1), abs(b0 - my1))
                    ok = ov > 0.0 and perp <= 6.0
                else:
                    ov = min(float(g.hi) + 4.0, my1) - max(float(g.lo) - 4.0, my0)
                    perp = min(abs(mx0 - b1), abs(b0 - mx1))
                    ok = ov > 0.0 and perp <= 6.0
                if ok and not _cavity_callout_width_matches_gap(mark, span_m):
                    # The wall gap is real, but the callout names a leaf of
                    # another size: keep the gap closed for room topology and
                    # type it as an open passage, never as this callout's door.
                    kind = UNCONFIRMED_DOORWAY_GAP_KIND
            else:
                ok = False
            if ok:
                if g.horizontal:
                    rect = shapely_box(float(g.lo) - 1.5, b0 - 0.5, float(g.hi) + 1.5, b1 + 0.5)
                    bbox_pts = (float(g.lo), b0, float(g.hi), b1)
                else:
                    rect = shapely_box(b0 - 0.5, float(g.lo) - 1.5, b1 + 0.5, float(g.hi) + 1.5)
                    bbox_pts = (b0, float(g.lo), b1, float(g.hi))
                extra_rects.append((f"idc_corroborated_gap_{gi}", rect))
                matched_openings.append((bbox_pts, kind))
                break
    return extra_rects, matched_openings


def extract_source_plan_geometry(
    pdf_path: str | Path,
    *,
    page_index: int | None = None,
    scale_ratio: float | None = None,
    ocr_callable: Any = None,
    level_id: str = "level-1",
    storey_label: str = "",
    _shared_doc: fitz.Document | None = None,
    _shared_pdf_bytes: bytes | None = None,
    _shared_sha256: str | None = None,
    _shared_page_texts: Mapping[int, str] | None = None,
    _shared_vertical: DocumentedVerticalEvidence | None = None,
) -> ExtractedSourcePlanGeometry:
    """Extract consolidated exterior/party/internal walls, openings, and closed room polygons."""
    path = Path(pdf_path)
    pdf_bytes = _shared_pdf_bytes if _shared_pdf_bytes is not None else path.read_bytes()
    sha256 = _shared_sha256 if _shared_sha256 is not None else hashlib.sha256(pdf_bytes).hexdigest()
    if _shared_doc is not None:
        return _extract_source_plan_geometry_with_doc(
            path,
            doc=_shared_doc,
            pdf_bytes=pdf_bytes,
            sha256=sha256,
            page_index=page_index,
            scale_ratio=scale_ratio,
            ocr_callable=ocr_callable,
            level_id=level_id,
            storey_label=storey_label,
            shared_page_texts=_shared_page_texts,
            shared_vertical=_shared_vertical,
        )
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        return _extract_source_plan_geometry_with_doc(
            path,
            doc=doc,
            pdf_bytes=pdf_bytes,
            sha256=sha256,
            page_index=page_index,
            scale_ratio=scale_ratio,
            ocr_callable=ocr_callable,
            level_id=level_id,
            storey_label=storey_label,
            shared_page_texts=_shared_page_texts,
            shared_vertical=_shared_vertical,
        )


# A drawn fixture (tap, bucket trap, data rack, basin) can reach the wall
# producers as a compact or very short band. Shape and isolation only make a
# group a CANDIDATE: it is dropped only when the source itself names a fixture
# beside it, and nothing structural is named there.
_FIXTURE_BLOB_MAX_ELONGATION = 1.5
_FIXTURE_BLOB_MAX_LENGTH_M = 0.6
_FIXTURE_BLOB_CONTACT_M = 0.02
_FIXTURE_BLOB_MAX_EXTENT_M = 0.8
_FIXTURE_WITNESS_REACH_M = 0.6
FIXTURE_TERMS = (
    "TAP", "TAPS", "TRAP", "BASIN", "SINK", "TUB", "WASTE", "FLOOR WASTE", "GULLY", "DRAIN", "OUTLET",
    "RACK", "METER", "VALVE", "HOSE", "HEATER", "TANK", "PUMP", "BIN", "BINS", "FOUNTAIN", "HYDRANT",
)


# The door mark convention the source door-schedule authority reads (D1, D01, D13 ...).
_FIXTURE_VETO_DOOR_MARK = re.compile(r"D(?:0[1-9]|[1-9][0-9]*)")


def fixture_symbol_witness(words, origin_pdf_pts, m_per_pt, *, reach_m=_FIXTURE_WITNESS_REACH_M):
    """Return a callable(group geometry in plan metres) -> bool: the source names a fixture beside it.

    Yes only when a printed token within ``reach_m`` of the group is a fixture
    term, or a code that the same page's legend defines with a fixture term,
    and no token within reach (or its legend definition) is a structural
    term or a door mark. A door mark beside the group means a doorway is
    there, so a short piece is a jamb nib of a real wall, never a fixture. A
    legend's own entries never label anything. The vocabulary is generic
    drafting language; no job name, code list or coordinate.
    """
    from shapely.geometry import box

    from pb_source_site_element_witness import (
        STRUCTURAL_TERMS,
        _CODE,
        _has,
        _legend_block_ids,
        _rows,
        legend_definitions,
    )

    words = tuple(words or ())
    if not words or not m_per_pt or m_per_pt <= 0:
        return lambda _geometry: False
    definitions = legend_definitions(words)
    legend_blocks = _legend_block_ids(words)
    ox, oy = (float(v) for v in origin_pdf_pts)
    tokens = []
    for x0, y0, x1, y1, text, key in _rows(words):
        if not text or (key[0] is not None and key[0] in legend_blocks):
            continue
        meanings = [text, *definitions.get(text, ())] if _CODE.match(text) else [text]
        tokens.append((box((x0 - ox) * m_per_pt, (y0 - oy) * m_per_pt, (x1 - ox) * m_per_pt, (y1 - oy) * m_per_pt),
                       any(_has(m, STRUCTURAL_TERMS) for m in meanings)
                       or _FIXTURE_VETO_DOOR_MARK.fullmatch(text.strip().upper()) is not None,
                       any(_has(m, FIXTURE_TERMS) for m in meanings)))

    def witnessed(geometry) -> bool:
        zone = geometry.buffer(reach_m)
        near = [(veto, fixture) for shape, veto, fixture in tokens if zone.intersects(shape)]
        return any(fixture for _v, fixture in near) and not any(veto for veto, _f in near)

    return witnessed


def _drop_isolated_fixture_blobs(walls, openings=(), fixture_witness=None):
    """Remove detached fixture symbols that reached the wall producers.

    Walls are grouped by contact. A group is a candidate only when every
    member is compact (length <= 1.5 x thickness) or short (< 0.6 m), the
    whole group fits within ``_FIXTURE_BLOB_MAX_EXTENT_M``, no member is a
    party wall and no opening lies within reach (a jamb nib). A candidate is
    dropped only when ``fixture_witness`` (see ``fixture_symbol_witness``)
    finds the source naming a fixture beside it; without a witness nothing is
    dropped. Size alone never deletes a wall. Everything kept is returned
    unchanged and in order.
    """
    from shapely.geometry import LineString, Point
    from shapely.ops import unary_union
    from shapely.strtree import STRtree

    walls = tuple(walls)
    if len(walls) < 2 or fixture_witness is None:
        return walls

    def body(w):
        a, b = w.start_m, w.end_m
        half = max(0.5 * float(w.thickness_m), 0.005)
        if math.dist(a, b) < 1e-9:
            return Point(a).buffer(half, cap_style=3)
        return LineString([a, b]).buffer(half, cap_style=2)

    bodies = [body(w) for w in walls]
    parent = list(range(len(walls)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    # Contact only (bounded reach), through a spatial index rather than all pairs.
    tree = STRtree(bodies)
    for i, shape in enumerate(bodies):
        for j in tree.query(shape.buffer(_FIXTURE_BLOB_CONTACT_M), predicate="intersects"):
            a, b = find(i), find(int(j))
            if a != b:
                parent[max(a, b)] = min(a, b)
    groups: dict[int, list[int]] = {}
    for i in range(len(walls)):
        groups.setdefault(find(i), []).append(i)
    centres = []
    for op in openings:
        c = getattr(op, "center_m", None)
        if c is not None:
            centres.append((Point(c), 0.5 * float(getattr(op, "width_m", 0.0) or 0.0)))
    drop: set[int] = set()
    for members in groups.values():
        if any(walls[i].role == "party_wall" for i in members):
            continue
        if not all(
            walls[i].length_m <= _FIXTURE_BLOB_MAX_ELONGATION * max(float(walls[i].thickness_m), 1e-6)
            or walls[i].length_m < _FIXTURE_BLOB_MAX_LENGTH_M
            for i in members
        ):
            continue
        xs0, ys0, xs1, ys1 = zip(*(bodies[i].bounds for i in members))
        if math.hypot(max(xs1) - min(xs0), max(ys1) - min(ys0)) > _FIXTURE_BLOB_MAX_EXTENT_M:
            continue
        if any(
            bodies[i].distance(pt) <= half + float(walls[i].thickness_m)
            for i in members for pt, half in centres
        ):
            continue
        if not fixture_witness(unary_union([bodies[i] for i in members])):
            continue
        drop.update(members)
    return tuple(w for i, w in enumerate(walls) if i not in drop)


def _unique_safe_floor_plan_viewport(page: Any, page_index: int):
    """The page's floor-plan viewport when segmentation resolves exactly one.

    Scoping the exterior trace to it keeps legends, schedules, title blocks and
    sheet borders out of wall closure. Zero or several candidates (or any
    segmentation failure) leave the trace unscoped, exactly as before.
    """
    try:
        from pb_wall_topology_diagnostics import list_page_viewports

        rows = [
            row for row in list_page_viewports(page, page_number=page_index + 1)
            if row.get("safe_floor_plan") and row.get("bounding_box")
        ]
    except Exception:
        return None
    if len(rows) != 1:
        return None
    bbox = tuple(float(v) for v in rows[0]["bounding_box"])
    return bbox if len(bbox) == 4 and bbox[2] > bbox[0] and bbox[3] > bbox[1] else None


def _extract_source_plan_geometry_with_doc(
    path: Path,
    *,
    doc: fitz.Document,
    pdf_bytes: bytes,
    sha256: str,
    page_index: int | None,
    scale_ratio: float | None,
    ocr_callable: Any,
    level_id: str,
    storey_label: str,
    shared_page_texts: Mapping[int, str] | None,
    shared_vertical: DocumentedVerticalEvidence | None,
) -> ExtractedSourcePlanGeometry:
    page_texts = (
        shared_page_texts
        if shared_page_texts is not None
        else {idx: p.get_text("text") for idx, p in enumerate(doc)}
    )
    if page_index is None:
        resolved_page_index = _primary_floor_plan_page_index(path, doc=doc, page_texts=page_texts)
        if not storey_label:
            storey_label = _page_storey_label(page_texts.get(resolved_page_index, ""))
    else:
        resolved_page_index = int(page_index)
    vertical = (
        shared_vertical
        if shared_vertical is not None
        else extract_documented_vertical_evidence(pdf_bytes, doc=doc, page_texts=page_texts)
    )

    if resolved_page_index < 0 or resolved_page_index >= len(doc):
        raise ValueError(f"invalid_page_index:{resolved_page_index}")
    page = doc[resolved_page_index]
    if scale_ratio is not None:
        resolved_ratio = float(scale_ratio)
        scale_authority = "user_confirmed_override"
    else:
        resolved_ratio, scale_authority = _detect_printed_scale_ratio_with_authority(
            page,
            source_sha256=sha256,
            page_index=resolved_page_index,
            ocr_callable=ocr_callable,
        )
    m_per_pt = (25.4 / 72.0) * resolved_ratio / 1000.0
    drawings = page.get_drawings()
    raw_words = page.get_text("words")
    has_raster_images = len(page.get_images()) > 0

    # 1. Consume the same canonical trace model as Plan Mapper and production
    # replay. VR must not run a second layered tracer with divergent options.
    canonical_trace = trace_canonical_source_page(
        path,
        page_index=resolved_page_index,
        viewport_pdf_pts=_unique_safe_floor_plan_viewport(page, resolved_page_index),
        expected_source_sha256=sha256,
        include_preview_png=False,
    )
    trace = canonical_trace.summary
    trace_model = canonical_trace.model
    traced_walls = tuple(trace_model["walls"])
    traced_openings = tuple(trace_model["openings"])
    traced_rooms = tuple(trace_model["rooms"])

    # 1b. If the floor plan is a raster-underlay or scanned-image PDF (no native CAD vector walls),
    #     run the general thick-dark-wall & ink-verified room extractor directly on the page raster.
    modality = trace.get("source_modality") or {}
    modality_route = str(modality.get("route") or "").lower() if isinstance(modality, Mapping) else ""
    is_raster_plan = ("raster" in modality_route) or (
        has_raster_images and not (trace.get("external_wall_path_points") or []) and len(drawings) < 20
    )
    if is_raster_plan:
        origin_pts, extent_m, raster_walls, raster_openings, raster_rooms, raster_rejected = (
            _extract_raster_underlay_walls_and_rooms(
                page, raw_words, m_per_pt=m_per_pt
            )
        )
        if raster_walls:
            consolidated_raster = bridge_opening_wall_gaps(
                consolidate_wall_segments(raster_walls), raster_openings
            )
            if vertical.wall_height_m is not None and vertical.wall_height_authority != "unknown_height":
                consolidated_raster = tuple(
                    SourceWallSegment(
                        wall_id=w.wall_id,
                        role=w.role,
                        start_m=w.start_m,
                        end_m=w.end_m,
                        thickness_m=w.thickness_m,
                        native_path_ids=w.native_path_ids,
                        layer_name=w.layer_name,
                        height_m=vertical.wall_height_m,
                        height_authority=vertical.wall_height_authority,
                        thickness_authority=w.thickness_authority,
                    )
                    for w in consolidated_raster
                )
            classified_raster_rooms = _classify_uncovered_courtyards_from_roof_plan(
                pdf_bytes,
                floor_page_index=resolved_page_index,
                scale_ratio=resolved_ratio,
                origin_pdf_pts=origin_pts,
                m_per_pt=m_per_pt,
                rooms=raster_rooms,
                doc=doc,
                page_texts=page_texts,
            )
            stair_voids = _detect_stair_void_zones(
                raw_words, classified_raster_rooms, origin_pdf_pts=origin_pts, m_per_pt=m_per_pt
            )
            return ExtractedSourcePlanGeometry(
                source_sha256=sha256,
                file_name=path.name,
                page_index=resolved_page_index,
                scale_ratio=resolved_ratio,
                m_per_pt=m_per_pt,
                origin_pdf_pts=origin_pts,
                footprint_extent_m=extent_m,
                walls=_drop_isolated_fixture_blobs(consolidated_raster, raster_openings,
                                                  fixture_symbol_witness(raw_words, origin_pts, m_per_pt)),
                openings=tuple(raster_openings),
                rooms=classified_raster_rooms,
                rejected_rooms=tuple(raster_rejected),
                vertical_evidence=vertical,
                trace_summary=trace,
                scale_authority=scale_authority,
                level_id=level_id,
                storey_label=storey_label,
                stair_voids=stair_voids,
            )

    # The canonical producer already applied source-owned internal opening and
    # doorway closure rules. Extra VR-only gap closures would fork topology.
    corroborated_gap_openings: list[tuple[tuple[float, float, float, float], str]] = []

    # Determine coordinate origin (min X, min Y of traced building footprint in PDF pts).
    ext_pts = trace.get("external_wall_path_points") or []
    origin_xs: list[float] = [float(p[0]) for p in ext_pts]
    origin_ys: list[float] = [float(p[1]) for p in ext_pts]
    if not origin_xs:
        for wall in traced_walls:
            x0, y0, x1, y1 = (
                float(value) for value in wall["bounds_pdf_pts"]
            )
            origin_xs.extend((x0, x1))
            origin_ys.extend((y0, y1))
    if not origin_xs:
        # Fallback for unlayered hollow double-stroke CAD vector plans (e.g. paired dark wall outlines).
        origin_pts, extent_m, stroke_walls, stroke_openings, stroke_rooms, stroke_rejected = (
            _extract_hollow_stroke_walls_and_rooms(
                page, drawings, raw_words, m_per_pt=m_per_pt
            )
        )
        if stroke_walls:
            consolidated_stroke = bridge_opening_wall_gaps(
                consolidate_wall_segments(stroke_walls), stroke_openings
            )
            if vertical.wall_height_m is not None and vertical.wall_height_authority != "unknown_height":
                consolidated_stroke = tuple(
                    SourceWallSegment(
                        wall_id=w.wall_id,
                        role=w.role,
                        start_m=w.start_m,
                        end_m=w.end_m,
                        thickness_m=w.thickness_m,
                        native_path_ids=w.native_path_ids,
                        layer_name=w.layer_name,
                        height_m=vertical.wall_height_m,
                        height_authority=vertical.wall_height_authority,
                        thickness_authority=w.thickness_authority,
                    )
                    for w in consolidated_stroke
                )
            classified_stroke_rooms = _classify_uncovered_courtyards_from_roof_plan(
                pdf_bytes,
                floor_page_index=resolved_page_index,
                scale_ratio=resolved_ratio,
                origin_pdf_pts=origin_pts,
                m_per_pt=m_per_pt,
                rooms=stroke_rooms,
                doc=doc,
                page_texts=page_texts,
            )
            stair_voids = _detect_stair_void_zones(
                raw_words, classified_stroke_rooms, origin_pdf_pts=origin_pts, m_per_pt=m_per_pt
            )
            return ExtractedSourcePlanGeometry(
                source_sha256=sha256,
                file_name=path.name,
                page_index=resolved_page_index,
                scale_ratio=resolved_ratio,
                m_per_pt=m_per_pt,
                origin_pdf_pts=origin_pts,
                footprint_extent_m=extent_m,
                walls=_drop_isolated_fixture_blobs(consolidated_stroke, stroke_openings,
                                                  fixture_symbol_witness(raw_words, origin_pts, m_per_pt)),
                openings=tuple(stroke_openings),
                rooms=classified_stroke_rooms,
                rejected_rooms=tuple(stroke_rejected),
                vertical_evidence=vertical,
                trace_summary=trace,
                scale_authority=scale_authority,
                level_id=level_id,
                storey_label=storey_label,
                stair_voids=stair_voids,
            )
        raise ValueError("source_plan_no_traced_wall_geometry")

    min_x, max_x = min(origin_xs), max(origin_xs)
    min_y, max_y = min(origin_ys), max(origin_ys)

    def _to_m(x_pt: float, y_pt: float) -> tuple[float, float]:
        return (round((x_pt - min_x) * m_per_pt, 4), round((y_pt - min_y) * m_per_pt, 4))

    raw_walls: list[SourceWallSegment] = []

    # 3a. Exterior wall perimeter from traced closed outer wall loop.
    #     The trace is the OUTER face: keep it fixed and place each centreline
    #     inward by half the wall thickness (source band when authenticated,
    #     otherwise a provisional VR-only default).
    for i, (p0, p1, thick_m, thick_authority) in enumerate(
        _exterior_wall_centrelines_m(
            ext_pts,
            drawings,
            trace,
            _to_m,
            m_per_pt,
            room_rings_pt=[
                [
                    (float(x), float(y))
                    for x, y in room["polygon_pdf_pts"]
                ]
                for room in traced_rooms
                if float(room["area_pt2"]) * (m_per_pt ** 2)
                >= _MIN_ROOM_AREA_M2
            ],
        )
    ):
        if p0 is None or math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < _MIN_WALL_LENGTH_M:
            continue
        raw_walls.append(
            SourceWallSegment(
                wall_id=f"raw-ext-{i:04d}",
                role="exterior",
                start_m=p0,
                end_m=p1,
                thickness_m=thick_m,
                thickness_authority=thick_authority,
            )
        )

    # 3b. Inter-dwelling shared party wall divider(s).
    party_path_ids: set[int] = set()
    for idx, div in enumerate(trace.get("source_shared_dwelling_divider_candidates") or [], start=1):
        x0, y0, x1, y1 = (float(v) for v in div["wall_bounds_pdf_pts"])
        pids = tuple(int(p) for p in (div.get("wall_native_path_ids") or ()))
        party_path_ids.update(pids)
        envelope = _party_wall_leaf_envelope_pt(div, drawings, m_per_pt)
        if envelope is not None:
            # Face to face across the divider's own filled leaves: source thickness, VR geometry.
            x0, y0, x1, y1 = envelope
            party_authority = THICKNESS_SOURCE_WALL_BAND
        else:
            party_authority = THICKNESS_PROVISIONAL_DEFAULT
        if div.get("orientation") == "vertical":
            cx = 0.5 * (x0 + x1)
            source_m = (x1 - x0) * m_per_pt
            p0, p1 = _to_m(cx, y0), _to_m(cx, y1)
        else:
            cy = 0.5 * (y0 + y1)
            source_m = (y1 - y0) * m_per_pt
            p0, p1 = _to_m(x0, cy), _to_m(x1, cy)
        if envelope is not None:
            thick_m = source_m
        else:
            thick_m = max(_DEFAULT_PARTY_THICKNESS_MM / 1000.0, source_m)
        raw_walls.append(
            SourceWallSegment(
                wall_id=f"raw-party-{idx:02d}",
                role="party_wall",
                start_m=p0,
                end_m=p1,
                thickness_m=round(min(_MAX_WALL_THICKNESS_M, thick_m), 4),
                native_path_ids=pids,
                layer_name=str(div.get("wall_layer") or ""),
                thickness_authority=party_authority,
            )
        )

    # 3c. Complete internal wall network from the canonical trace model.
    #     Exclude strips that belong to the party wall or lie outside the building footprint bbox.
    pad_pt = 2.0 / m_per_pt  # 2 m outer tolerance around footprint
    for trace_wall in traced_walls:
        if trace_wall.get("source_kind") != "wall_strip":
            continue
        path_ids = tuple(
            int(value) for value in trace_wall["native_path_indices"]
        )
        if not path_ids or any(path_id in party_path_ids for path_id in path_ids):
            continue
        path_idx = path_ids[0]
        bx0, by0, bx1, by1 = (
            float(value) for value in trace_wall["bounds_pdf_pts"]
        )
        if bx1 < min_x - pad_pt or bx0 > max_x + pad_pt or by1 < min_y - pad_pt or by0 > max_y + pad_pt:
            continue
        layer_name = str(drawings[int(path_idx)].get("layer") or "") if 0 <= int(path_idx) < len(drawings) else ""
        layer_role = source_wall_layer_role(layer_name)
        # If the strip is explicitly an external wall layer AND we already have the outer loop,
        # keep it only if it is an internal partition; otherwise classify cleanly.
        if layer_role == WALL_ROLE_EXTERNAL and ext_pts:
            # Skip strips that hug the outer perimeter (already represented by outer loop);
            # keep interior structural walls on external layers!
            cx_m, cy_m = _to_m(0.5 * (bx0 + bx1), 0.5 * (by0 + by1))
            near_outer = False
            for ext_seg in raw_walls:
                if ext_seg.role != "exterior":
                    continue
                ax, ay = ext_seg.start_m
                ex, ey = ext_seg.end_m
                dx, dy = ex - ax, ey - ay
                l2 = dx * dx + dy * dy
                if l2 < 1e-9:
                    continue
                t = max(0.0, min(1.0, ((cx_m - ax) * dx + (cy_m - ay) * dy) / l2))
                if math.hypot(cx_m - (ax + t * dx), cy_m - (ay + t * dy)) <= 0.30:
                    near_outer = True
                    break
            if near_outer:
                continue
            wall_role = "internal"
        elif layer_role == WALL_ROLE_INTERNAL:
            wall_role = "internal"
        else:
            wall_role = "internal"

        w_m = (bx1 - bx0) * m_per_pt
        h_m = (by1 - by0) * m_per_pt
        if max(w_m, h_m) < _MIN_WALL_LENGTH_M:
            continue
        if w_m >= h_m:
            cy = 0.5 * (by0 + by1)
            p0, p1 = _to_m(bx0, cy), _to_m(bx1, cy)
            thick_m = h_m
        else:
            cx = 0.5 * (bx0 + bx1)
            p0, p1 = _to_m(cx, by0), _to_m(cx, by1)
            thick_m = w_m

        thick_m = min(_MAX_WALL_THICKNESS_M, max(_MIN_WALL_THICKNESS_M, thick_m))
        raw_walls.append(
            SourceWallSegment(
                wall_id=str(trace_wall["trace_wall_id"]),
                role=wall_role,
                start_m=p0,
                end_m=p1,
                thickness_m=round(thick_m, 4),
                native_path_ids=path_ids,
                layer_name=layer_name,
            )
        )

    # 3d. Wall bands the room tracer recorded as solid fills, not strips (e.g. cavity-slider
    #     pocket walls): admit those on explicit wall layers that no strip-derived wall covers.
    traced_wall_fills = {
        (
            int(wall["native_path_indices"][0]),
            *tuple(float(value) for value in wall["bounds_pdf_pts"]),
        ): ShapelyPolygon(
            [
                (float(x), float(y))
                for x, y in wall["polygon_pdf_pts"]
            ]
        )
        for wall in traced_walls
        if wall.get("source_kind") == "wall_fill"
        and wall.get("native_path_indices")
        and len(wall.get("polygon_pdf_pts") or ()) >= 3
    }
    raw_walls.extend(
        _internal_walls_from_recorded_wall_fills(
            traced_wall_fills, drawings, raw_walls, _to_m, m_per_pt,
            footprint_bbox_pt=(min_x - pad_pt, min_y - pad_pt, max_x + pad_pt, max_y + pad_pt),
            excluded_path_ids=party_path_ids,
        )
    )

    # Slab outlines and services can support enclosure context in a canonical
    # room trace, but their native ink must never extrude as a physical wall.
    # Exclude before consolidation, so their path identities cannot contaminate
    # a legitimate wall band. Keep source-owned/unknown paths and perimeter.
    from pb_source_structural_cleanup import explicitly_nonwall_layer
    physical_raw_walls = tuple(
        wall for wall in raw_walls
        if wall.role != "internal" or not wall.native_path_ids
        or not all(
            0 <= pid < len(drawings)
            and explicitly_nonwall_layer(drawings[pid].get("layer"))
            for pid in wall.native_path_ids
        )
    )
    consolidated_walls = consolidate_wall_segments(physical_raw_walls)

    # 4. Extract traced openings (external doors, internal swings, cavity/robe sliders, windows).
    openings: list[SourceOpeningCandidate] = []
    op_counter = 0

    def _add_bbox_opening(
        bbox_pts: Sequence[float],
        *,
        opening_kind: str,
        family: str,
        topology_only: bool = True,
        door_mechanism: str | None = None,
        native_path_ids: Sequence[int] = (),
        host_wall_path_ids: Sequence[int] = (),
    ) -> None:
        nonlocal op_counter
        x0, y0, x1, y1 = (float(v) for v in bbox_pts[:4])
        w_m = abs(x1 - x0) * m_per_pt
        h_m = abs(y1 - y0) * m_per_pt
        span_m = max(w_m, h_m)
        if span_m < 0.35 or span_m > 8.0:
            return
        op_counter += 1
        openings.append(
            SourceOpeningCandidate(
                opening_id=f"op-{family}-{op_counter:03d}",
                opening_kind=opening_kind,
                family=family,
                center_m=_to_m(0.5 * (x0 + x1), 0.5 * (y0 + y1)),
                width_m=round(span_m, 4),
                horizontal=w_m >= h_m,
                topology_only=topology_only,
                physical_opening_authenticated=False,
                native_path_ids=tuple(int(p) for p in native_path_ids),
                door_mechanism=door_mechanism,
                host_wall_path_ids=tuple(sorted(set(int(p) for p in host_wall_path_ids))),
            )
        )

    for bridge in trace.get("source_window_footprint_continuity") or ():
        if isinstance(bridge, Mapping) and bridge.get("bounds_pdf_pts"):
            _add_bbox_opening(
                bridge["bounds_pdf_pts"],
                opening_kind="window",
                family="window",
                native_path_ids=bridge.get("native_path_ids") or (),
            )
    for bridge in trace.get("source_swing_door_footprint_continuity") or ():
        if isinstance(bridge, Mapping) and bridge.get("bounds_pdf_pts"):
            _add_bbox_opening(
                bridge["bounds_pdf_pts"],
                opening_kind="door",
                family="external_swing",
                door_mechanism="swing",
                native_path_ids=bridge.get("native_path_ids") or (),
            )
    for bridge in trace.get("source_sliding_door_footprint_continuity") or ():
        if isinstance(bridge, Mapping) and bridge.get("bounds_pdf_pts"):
            _add_bbox_opening(
                bridge["bounds_pdf_pts"],
                opening_kind="door",
                family="external_sliding",
                door_mechanism="sliding",
                native_path_ids=bridge.get("native_path_ids") or (),
            )
    for bridge in trace.get("source_garage_door_footprint_continuity") or ():
        if isinstance(bridge, Mapping) and bridge.get("bounds_pdf_pts"):
            _add_bbox_opening(
                bridge["bounds_pdf_pts"],
                opening_kind="door",
                family="garage",
                door_mechanism="garage",
                native_path_ids=bridge.get("native_path_ids") or (),
            )

    # Internal doors consume exact threshold chords from the canonical trace
    # model, preserving the same source path and opening identities as replay.
    closure_internal_count = 0
    for closure in traced_openings:
        bbox_pts = tuple(float(value) for value in closure["bounds_pdf_pts"])
        cx_m, cy_m = _to_m(0.5 * (bbox_pts[0] + bbox_pts[2]), 0.5 * (bbox_pts[1] + bbox_pts[3]))
        # Do not duplicate an already-emitted exterior opening at the same doorway threshold.
        if any(math.hypot(op.center_m[0] - cx_m, op.center_m[1] - cy_m) <= 0.35 for op in openings):
            continue
        if closure["kind"] == "swing_doorway" or (closure["kind"] == "source_owned_doorway_chord_closure" and closure.get("native_path_indices") and closure.get("wall_path_indices")):
            closure_internal_count += 1
            _add_bbox_opening(
                bbox_pts,
                opening_kind="door",
                family="internal_swing",
                door_mechanism="swing",
                native_path_ids=closure["native_path_indices"],
                host_wall_path_ids=closure.get("wall_path_indices", ()),
            )
        elif closure["kind"] == "cavity_slider_cs_closure":
            closure_internal_count += 1
            _add_bbox_opening(
                bbox_pts,
                opening_kind="door",
                family="cavity_slider",
                topology_only=True,
                door_mechanism="cavity",
                native_path_ids=closure["native_path_indices"],
                host_wall_path_ids=closure.get("wall_path_indices", ()),
            )
        elif closure["kind"] == KIND_SLIDING_LEAF:
            _add_bbox_opening(
                bbox_pts,
                opening_kind="door",
                family="robe_slider",
                topology_only=True,
                door_mechanism="sliding",
                native_path_ids=closure["native_path_indices"],
                host_wall_path_ids=closure.get("wall_path_indices", ()),
            )

    # Emit internal doorways recovered via strict door-mark-to-gap corroboration (deduplicated).
    for bbox_pts, mark_kind in corroborated_gap_openings:
        cx_m, cy_m = _to_m(0.5 * (bbox_pts[0] + bbox_pts[2]), 0.5 * (bbox_pts[1] + bbox_pts[3]))
        if any(math.hypot(op.center_m[0] - cx_m, op.center_m[1] - cy_m) <= 0.35 for op in openings):
            continue
        if mark_kind == "native_swing_arc_leaf":
            closure_internal_count += 1
            _add_bbox_opening(
                bbox_pts,
                opening_kind="door",
                family="internal_swing",
                door_mechanism="swing",
            )
        elif mark_kind == "native_cavity_slider_callout":
            closure_internal_count += 1
            _add_bbox_opening(
                bbox_pts,
                opening_kind="door",
                family="cavity_slider",
                topology_only=True,
                door_mechanism="cavity",
            )
        elif mark_kind == UNCONFIRMED_DOORWAY_GAP_KIND:
            closure_internal_count += 1
            _add_bbox_opening(
                bbox_pts,
                opening_kind="passage",
                family="internal_passage",
                topology_only=True,
            )

    if closure_internal_count == 0:
        idc = trace.get("source_internal_door_completeness") or {}
        for mark in idc.get("marks") or ():
            if not isinstance(mark, Mapping) or not mark.get("bounds_pdf_pts"):
                continue
            kind = str(mark.get("kind") or "")
            if kind == "native_swing_arc_leaf":
                _add_bbox_opening(
                    mark["bounds_pdf_pts"],
                    opening_kind="door",
                    family="internal_swing",
                    door_mechanism="swing",
                )
            elif kind == "native_cavity_slider_callout":
                _add_bbox_opening(
                    mark["bounds_pdf_pts"],
                    opening_kind="door",
                    family="cavity_slider",
                    topology_only=True,
                    door_mechanism="cavity",
                )

    # Bridge collinear wall stubs across traced doorway/window gaps so openings have continuous hosts.
    bridged_walls = bridge_opening_wall_gaps(consolidated_walls, openings)
    from pb_vr_native_partition_returns import recover_native_partition_returns, recover_native_wall_end_contacts
    bridged_walls = recover_native_partition_returns(
        bridged_walls, drawings, _to_m, m_per_pt, openings,
        bounds_pt=(min_x-pad_pt,min_y-pad_pt,max_x+pad_pt,max_y+pad_pt),
        canonical_path_ids={pid for row in traced_walls for pid in row.get("native_path_indices", ())},
    )
    bridged_walls = recover_native_wall_end_contacts(bridged_walls, drawings, traced_walls, _to_m, openings)

    # Apply source-documented wall height when corroborated across elevation/section sheets.
    if vertical.wall_height_m is not None and vertical.wall_height_authority != "unknown_height":
        bridged_walls = tuple(
            SourceWallSegment(
                wall_id=w.wall_id,
                role=w.role,
                start_m=w.start_m,
                end_m=w.end_m,
                thickness_m=w.thickness_m,
                native_path_ids=w.native_path_ids,
                layer_name=w.layer_name,
                height_m=vertical.wall_height_m,
                height_authority=vertical.wall_height_authority,
                thickness_authority=w.thickness_authority,
            )
            for w in bridged_walls
        )

    # 5. Extract actual closed room polygons + triangulated floor/ceiling meshes.
    words_m: list[tuple[tuple[float, float], str]] = []
    for w in raw_words:
        txt = str(w[4]).strip()
        if txt and any(ch.isalpha() for ch in txt):
            cx, cy = _to_m(0.5 * (float(w[0]) + float(w[2])), 0.5 * (float(w[1]) + float(w[3])))
            words_m.append(((cx, cy), txt))

    rooms: list[SourceRoomPolygon] = []
    rejected_rooms: list[RejectedRoomDiagnostic] = []
    for r_idx, ring in enumerate(traced_rooms, start=1):
        rec_id = str(ring.get("trace_room_id") or f"ring-{r_idx}")
        area_m2 = float(ring["area_pt2"]) * (m_per_pt ** 2)
        if area_m2 < _MIN_ROOM_AREA_M2:
            rejected_rooms.append(
                RejectedRoomDiagnostic(
                    ring_index=r_idx,
                    record_id=rec_id,
                    area_m2=area_m2,
                    reason_code="below_min_room_area",
                    detail=f"area_m2={area_m2:.4f} < {_MIN_ROOM_AREA_M2}",
                )
            )
            continue

        poly_m = simplify_polygon_ring([
            _to_m(float(x), float(y))
            for x, y in ring["polygon_pdf_pts"]
        ])
        if len(poly_m) < 3:
            rejected_rooms.append(
                RejectedRoomDiagnostic(
                    ring_index=r_idx,
                    record_id=rec_id,
                    area_m2=area_m2,
                    reason_code="degenerate_after_simplification",
                    detail=f"vertices={len(poly_m)}",
                )
            )
            continue

        # Collect and simplify interior holes BEFORE triangulation so excluded
        # structural islands/holes are never covered by floor or ceiling meshes.
        holes_m = tuple(
            h
            for h in (
                simplify_polygon_ring([_to_m(float(x), float(y)) for x, y in hole])
                for hole in (ring.get("interior_hole_rings_pdf_pts") or ())
            )
            if len(h) >= 3
        )
        tris = triangulate_polygon_2d(poly_m, holes=holes_m)
        if not tris:
            rejected_rooms.append(
                RejectedRoomDiagnostic(
                    ring_index=r_idx,
                    record_id=rec_id,
                    area_m2=area_m2,
                    reason_code="triangulation_failed",
                    detail=f"vertices={len(poly_m)}, holes={len(holes_m)}",
                )
            )
            continue

        canonical_poly = ShapelyPolygon(poly_m, [list(h) for h in holes_m if len(h) >= 3]).buffer(0)
        canonical_area_m2 = (
            float(canonical_poly.area)
            if (not canonical_poly.is_empty and canonical_poly.area > 0)
            else area_m2
        )
        xs = [p[0] for p in poly_m]
        ys = [p[1] for p in poly_m]
        bbox_m = (min(xs), min(ys), max(xs), max(ys))
        inside_words = [
            txt for pt, txt in words_m
            if bbox_m[0] <= pt[0] <= bbox_m[2] and bbox_m[1] <= pt[1] <= bbox_m[3]
            and _point_in_polygon(pt, poly_m)
        ]
        upper_tokens = {re.sub(r"[^A-Z]", "", w.upper()) for w in inside_words}
        finish_hint = next(
            (w.upper() for w in inside_words if re.sub(r"[^A-Z]", "", w.upper()) in _FLOOR_FINISH_TOKENS),
            "",
        )
        # Classify covered outdoor areas (alfresco/porch/patio) separately from internal rooms.
        is_ext_covered = bool(upper_tokens & _EXTERIOR_COVERED_TOKENS) and not bool(
            upper_tokens & (_FLOOR_PLAN_ROOM_TOKENS - {"PORCH", "ALFRESCO"})
        )
        space_class = "exterior_covered" if is_ext_covered else "internal"
        ceil_profile = "raked" if bool(upper_tokens & {"RAKED", "VAULTED", "CATHEDRAL"}) else "flat"
        rooms.append(
            SourceRoomPolygon(
                room_id=f"room-{r_idx:03d}",
                polygon_m=poly_m,
                area_m2=round(canonical_area_m2, 4),
                traced_area_m2=round(area_m2, 4),
                bbox_m=bbox_m,
                triangles_m=tris,
                label=" ".join(inside_words[:5]),
                floor_finish_hint=finish_hint,
                space_class=space_class,
                ceiling_profile=ceil_profile,
                wall_path_ids=tuple(
                    int(p) for p in ring["bounding_wall_path_indices"]
                ),
                closure_ids=tuple(
                    str(c) for c in ring["bounding_closure_ids"]
                ),
                interior_holes_m=holes_m,
            )
        )

    classified_rooms = _classify_uncovered_courtyards_from_roof_plan(
        pdf_bytes,
        floor_page_index=resolved_page_index,
        scale_ratio=resolved_ratio,
        origin_pdf_pts=(min_x, min_y),
        m_per_pt=m_per_pt,
        rooms=rooms,
        doc=doc,
        page_texts=page_texts,
    )
    stair_voids = _detect_stair_void_zones(
        raw_words, classified_rooms, origin_pdf_pts=(min_x, min_y), m_per_pt=m_per_pt
    )
    from pb_vr_native_door_swing import native_quarter_arcs
    return ExtractedSourcePlanGeometry(
        source_sha256=sha256,
        file_name=path.name,
        page_index=resolved_page_index,
        scale_ratio=resolved_ratio,
        m_per_pt=m_per_pt,
        origin_pdf_pts=(min_x, min_y),
        footprint_extent_m=(round((max_x - min_x) * m_per_pt, 4), round((max_y - min_y) * m_per_pt, 4)),
        walls=_drop_isolated_fixture_blobs(bridged_walls, openings,
                                          fixture_symbol_witness(raw_words, (min_x, min_y), m_per_pt)),
        openings=tuple(openings),
        rooms=classified_rooms,
        rejected_rooms=tuple(rejected_rooms),
        vertical_evidence=vertical,
        trace_summary=trace,
        scale_authority=scale_authority,
        level_id=level_id,
        storey_label=storey_label,
        stair_voids=stair_voids,
        native_swing_arcs=native_quarter_arcs(drawings, (min_x,min_y), m_per_pt),
    )


def export_source_plan_review_scene(
    extracted: ExtractedSourcePlanGeometry,
    *,
    workspace_id: int = 1,
    document_id: int = 1,
    project_id: str = "SOURCE-PLAN-REVIEW",
    level_id: str = "level-1",
    original_pdf_bytes: bytes | None = None,
) -> dict[str, Any]:
    """Export an immutable, read-only VR review ``SceneManifest`` (no fabricated heights)."""
    canonical_source = _canonical_scene_source_contract(extracted)
    objects: list[EditableGeometryObject] = []
    for wall in extracted.walls:
        path_ref = ",".join(str(p) for p in wall.native_path_ids[:16])
        orig_ref = f"source-native-plan:p{extracted.page_index + 1}:{wall.role}:{wall.wall_id}"
        if path_ref:
            orig_ref += f":paths[{path_ref}]"
        coords: dict[str, Any] = {
            "start_pt": [wall.start_m[0], wall.start_m[1]],
            "end_pt": [wall.end_m[0], wall.end_m[1]],
            "length": round(wall.length_m, 4),
            "thickness": wall.thickness_m,
            "height": wall.height_m,
            "height_authority": wall.height_authority,
        }
        objects.append(
            EditableGeometryObject(
                object_id=wall.wall_id,
                object_type="wall",
                level_id=level_id,
                source_page=extracted.page_index + 1,
                source_sheet=f"page-{extracted.page_index + 1}",
                geometry_ref=wall.wall_id,
                original_geometry_ref=orig_ref,
                revision_hash=extracted.source_sha256[:16],
                authority_status="review",
                coordinates_or_measurements=coords,
            )
        )

    scene = export_workspace_review_scene(
        workspace={"id": workspace_id, "job_no": project_id},
        document={
            "id": document_id,
            "workspace_id": workspace_id,
            "sha256": extracted.source_sha256,
            "mime_type": "application/pdf",
            "file_name": extracted.file_name,
        },
        objects=objects,
        correction_count=0,
        original_pdf_bytes=original_pdf_bytes,
    )
    if canonical_source is not None:
        scene["canonicalSourceTrace"] = canonical_source
    return scene


def _canonical_scene_source_contract(
    extracted: ExtractedSourcePlanGeometry,
) -> dict[str, Any] | None:
    """Return validated canonical identity/frame metadata for a VR scene.

    Synthetic and historical review-only fixtures may have no canonical trace.
    Once a canonical model is present, however, its identity and native PDF
    frame must validate against the extracted source/page and travel together.
    This receipt grants no physical, metric, quantity or publication authority.
    """
    summary = extracted.trace_summary
    if not isinstance(summary, Mapping):
        raise ValueError("canonical_scene_trace_summary_invalid")
    raw_model = summary.get("canonical_source_trace_model")
    declared_id = summary.get("canonical_trace_model_id")
    if raw_model is None:
        if declared_id is not None:
            raise ValueError("canonical_scene_source_model_missing")
        return None
    model = validate_canonical_source_trace_model(
        raw_model,
        source_sha256=extracted.source_sha256,
        page_index=extracted.page_index,
    )
    trace_model_id = str(model["trace_model_id"])
    if declared_id is not None and declared_id != trace_model_id:
        raise ValueError("canonical_scene_source_model_identity_mismatch")
    return {
        "schemaVersion": "1.0.0",
        "traceModelId": trace_model_id,
        "sourceSha256": extracted.source_sha256,
        "pageIndex": extracted.page_index,
        "nativePageFrame": dict(model["native_page_frame"]),
        "physicalGeometryAuthenticated": False,
        "measurementAuthorized": False,
        "commercialPublicationAllowed": False,
    }


def _wall_assembly_for_source_wall(wall: SourceWallSegment) -> dict[str, Any]:
    thickness_mm = round(wall.thickness_m * 1000.0)
    thickness_mm = max(50, min(600, thickness_mm))
    if wall.role == "party_wall":
        profile = "blockwork"
    elif wall.role == "exterior":
        profile = "brick-veneer-timber" if thickness_mm >= 220 else "external-timber"
    else:
        profile = "internal-timber"
    return {
        "profile": profile,
        "thicknessMm": thickness_mm,
        "exteriorSide": "left",
        "sourceRole": wall.role,
    }


def _project_openings_onto_walls(
    walls: Sequence[SourceWallSegment],
    openings: Sequence[SourceOpeningCandidate],
    *,
    wall_height_m: float,
    max_perp_dist_m: float = 0.45,
    unhosted_out: list[dict[str, Any]] | None = None,
    host_diagnostics_out: list[dict[str, Any]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Attach traced openings cleanly onto their nearest host wall without overlap."""
    hosted: dict[str, list[dict[str, Any]]] = {w.wall_id: [] for w in walls}
    for op in openings:
        if (not math.isfinite(op.width_m) or op.width_m <= 0
                or not all(math.isfinite(v) for v in op.center_m)):
            if unhosted_out is not None:
                unhosted_out.append({"openingId": op.opening_id, "family": op.family,
                                     "widthM": op.width_m if math.isfinite(op.width_m) else None,
                                     "reasonCode": "invalid_source_opening_geometry"})
            continue
        candidates: list[tuple[float, SourceWallSegment, float]] = []
        best_wall: SourceWallSegment | None = None
        best_offset = 0.0
        saw_short_aligned = False
        lineage_hosts = []
        witnesses = set(op.host_wall_path_ids)
        for w in walls:
            length = w.length_m
            dx = w.end_m[0] - w.start_m[0]
            dy = w.end_m[1] - w.start_m[1]
            if length < 1e-6:
                continue
            ux, uy = dx / length, dy / length
            # Match orientation broadly.
            w_horiz = abs(dx) >= abs(dy)
            if w_horiz != op.horizontal:
                continue
            rx = op.center_m[0] - w.start_m[0]
            ry = op.center_m[1] - w.start_m[1]
            along = rx * ux + ry * uy
            perp = abs(-uy * rx + ux * ry)
            if perp > max_perp_dist_m:
                continue
            if along < 0.05 or along > length - 0.05:
                continue
            if length < max(0.50, op.width_m - 0.25):
                saw_short_aligned = True
                continue
            offset = along - .5 * op.width_m
            candidates.append((perp, w, offset))
            # Source wall witnesses can disambiguate two nearby parallel walls,
            # but only if the whole original aperture fits inside that host and
            # its centre lies within the physical wall band. No forced shifts.
            if (witnesses and witnesses.intersection(w.native_path_ids)
                    and perp <= w.thickness_m/2 + .015
                    and offset >= .05-1e-6 and offset+op.width_m <= length-.05+1e-6):
                lineage_hosts.append((perp, w, offset))
        tied_wall_ids: set[str] = set()
        if candidates:
            candidates.sort(key=lambda row: row[0])
            best_dist, best_wall, best_offset = candidates[0]
            tied_wall_ids = {
                row[1].wall_id for row in candidates
                if row[0] <= best_dist + 1e-6
            }
        # Multiple source-owned candidates are not resolved by an arbitrary
        # nearest-path tie. A unique canonical wall witness may disambiguate
        # the preview host; otherwise equal-distance walls remain unresolved.
        lineage_status = "provisional_geometry_only"
        lineage_by_wall = {row[1].wall_id: row for row in lineage_hosts}
        if len(lineage_by_wall) == 1:
            _lineage_dist, best_wall, best_offset = next(iter(lineage_by_wall.values()))
            lineage_status = "unique_canonical_wall_witness"
        elif witnesses:
            lineage_status = (
                "ambiguous_canonical_wall_witness"
                if lineage_by_wall else "canonical_wall_witness_unresolved"
            )
        if len(tied_wall_ids) > 1 and lineage_status != "unique_canonical_wall_witness":
            if unhosted_out is not None:
                unhosted_out.append({"openingId": op.opening_id, "family": op.family,
                                     "widthM": op.width_m,
                                     "reasonCode": "ambiguous_host_wall"})
            continue
        if best_wall is None:
            if unhosted_out is not None:
                unhosted_out.append(
                    {
                        "openingId": op.opening_id,
                        "family": op.family,
                        "widthM": op.width_m,
                        "reasonCode": "wall_too_short" if saw_short_aligned else "no_matching_host_wall",
                    }
                )
            continue

        length = best_wall.length_m
        if op.physical_opening_authenticated and (
            best_offset < 0.05 - 1e-6
            or best_offset + op.width_m > length - 0.05 + 1e-6
        ):
            if unhosted_out is not None:
                unhosted_out.append({"openingId": op.opening_id, "family": op.family,
                                     "widthM": op.width_m,
                                     "reasonCode": "authenticated_opening_outside_host"})
            continue
        width_m = op.width_m if op.physical_opening_authenticated else min(op.width_m, length - 0.10)
        if width_m < 0.40:
            if unhosted_out is not None:
                unhosted_out.append(
                    {
                        "openingId": op.opening_id,
                        "family": op.family,
                        "widthM": op.width_m,
                        "reasonCode": "width_below_min",
                    }
                )
            continue
        offset_m = max(0.05, min(length - width_m - 0.05, best_offset))

        # Reject touching/overlapping openings on the same host wall (matches vrDraftSave.ts 1e-6 check).
        # If adjacent openings (e.g. a mullion-separated window bank) only graze by <= 60 mm due
        # to raster/contour quantization, trim the grazing edge to maintain a 10 mm mullion gap;
        # genuine duplicate or nested overlaps (> 60 mm) remain rejected as overlapping_neighbor.
        existing = hosted[best_wall.wall_id]
        lo_m = offset_m
        hi_m = offset_m + width_m
        hard_overlap = False
        for e in existing:
            e_lo = float(e["offsetM"])
            e_hi = e_lo + float(e["widthM"])
            ov = min(hi_m, e_hi) - max(lo_m, e_lo)
            if ov <= -0.005:
                continue
            if op.physical_opening_authenticated or ov > 0.06:
                hard_overlap = True
                break
            if lo_m < e_lo and hi_m > e_lo - 0.005:
                hi_m = e_lo - 0.010
            elif hi_m > e_hi and lo_m < e_hi + 0.005:
                lo_m = e_hi + 0.010
            else:
                hard_overlap = True
                break
        if (
            not hard_overlap
            and (hi_m - lo_m) >= 0.45
            and lo_m >= 0.05
            and hi_m <= length - 0.05
            and not any(
                min(hi_m, float(e["offsetM"]) + float(e["widthM"])) - max(lo_m, float(e["offsetM"])) > -0.005
                for e in existing
            )
        ):
            offset_m = lo_m
            width_m = hi_m - lo_m
        else:
            if unhosted_out is not None:
                unhosted_out.append(
                    {
                        "openingId": op.opening_id,
                        "family": op.family,
                        "widthM": op.width_m,
                        "reasonCode": "overlapping_neighbor",
                    }
                )
            continue

        if op.opening_kind == "window":
            sill_m = min(0.9, max(0.3, wall_height_m - 1.5))
            op_h = min(1.2, max(0.5, wall_height_m - sill_m - 0.25))
            row: dict[str, Any] = {
                "openingId": op.opening_id,
                "openingKind": "window",
                "offsetM": round(offset_m, 4),
                "widthM": round(width_m, 4),
                "heightM": round(op_h, 4),
                "sillHeightM": round(sill_m, 4),
            }
        else:
            op_h = min(2.04, max(1.80, wall_height_m - 0.20))
            row = {
                "openingId": op.opening_id,
                "openingKind": "passage" if op.opening_kind == "passage" else "door",
                "offsetM": round(offset_m, 4),
                "widthM": round(width_m, 4),
                "heightM": round(op_h, 4),
                "sillHeightM": 0.0,
            }
            if op.door_mechanism == "swing":
                row["doorMechanism"] = "swing"
            elif op.door_mechanism == "garage" and op_h >= 1.9:
                row["doorMechanism"] = "garage"
            elif op.door_mechanism in ("sliding", "cavity"):
                # Sliding/cavity doors require a clear full-width adjacent track on their host wall.
                has_right_track = (offset_m + 2.0 * width_m) <= length + 1e-6 and not any(
                    e["offsetM"] < (offset_m + 2.0 * width_m - 1e-6)
                    and (e["offsetM"] + e["widthM"]) > (offset_m + width_m + 1e-6)
                    for e in existing
                )
                has_left_track = (offset_m - width_m) >= -1e-6 and not any(
                    e["offsetM"] < (offset_m - 1e-6)
                    and (e["offsetM"] + e["widthM"]) > (offset_m - width_m + 1e-6)
                    for e in existing
                )
                if has_right_track or has_left_track:
                    row["doorMechanism"] = op.door_mechanism
                elif width_m >= 1.5:
                    row["doorMechanism"] = "stacker"
        existing.append(row)
        if host_diagnostics_out is not None:
            changed = abs(width_m-op.width_m) > .001 or abs(offset_m-best_offset) > .001
            host_diagnostics_out.append({"openingId":op.opening_id,"wallId":best_wall.wall_id,
                "status":lineage_status,"sourceWallPathIds":list(op.host_wall_path_ids),
                "previewApertureAdjusted":changed,"sourceWidthM":op.width_m,
                "previewWidthM":round(width_m,4),"measurementAuthorized":False})

    wall_len_by_id = {w.wall_id: w.length_m for w in walls}
    for wid, openings_list in hosted.items():
        openings_list.sort(key=lambda r: r["offsetM"])
        w_len = wall_len_by_id.get(wid, 0.0)
        # Re-verify every sliding/cavity door still has a clear adjacent pocket after all openings are placed.
        for idx, row in enumerate(openings_list):
            if row.get("doorMechanism") not in ("sliding", "cavity"):
                continue
            off = float(row["offsetM"])
            wid_m = float(row["widthM"])
            others = [e for j, e in enumerate(openings_list) if j != idx]
            has_right = (off + 2.0 * wid_m) <= w_len + 1e-6 and not any(
                e["offsetM"] < (off + 2.0 * wid_m - 1e-6) and (e["offsetM"] + e["widthM"]) > (off + wid_m + 1e-6)
                for e in others
            )
            has_left = (off - wid_m) >= -1e-6 and not any(
                e["offsetM"] < (off - 1e-6) and (e["offsetM"] + e["widthM"]) > (off - wid_m + 1e-6)
                for e in others
            )
            if not (has_right or has_left):
                if wid_m >= 1.5:
                    row["doorMechanism"] = "stacker"
                else:
                    row.pop("doorMechanism",None)
                    row["doorSwingUnverified"] = True
    return hosted


def build_editable_vr_design_copy(
    review_scene: Mapping[str, Any],
    extracted: ExtractedSourcePlanGeometry,
    *,
    user_confirmed_nominal_wall_height_m: float | None = None,
    user_confirmed_nominal_ceiling_height_m: float | None = None,
    level_id: str = "level-1",
    include_footprint_slab: bool = True,
) -> dict[str, Any]:
    """Create an explicit, user-confirmed local editable VR draft (``planreader-local-vr-review`` v1).

    The immutable ``review_scene`` is never modified. When source-documented
    heights exist on ``extracted.vertical_evidence``, they are used directly;
    otherwise an explicit ``user_confirmed_nominal_wall_height_m`` is required
    and strictly labelled as a non-authoritative local design assumption
    (``previewOnly: True``, ``commercialPublicationAllowed: False``).
    """
    ve = extracted.vertical_evidence
    source_height_authenticated = (
        ve.wall_height_m is not None and ve.wall_height_authority != "unknown_height"
    )
    if user_confirmed_nominal_wall_height_m is None:
        if not source_height_authenticated or ve.wall_height_m is None:
            raise ValueError("explicit_user_confirmed_nominal_wall_height_required")
        wall_h = round(float(ve.wall_height_m), 4)
    else:
        if (
            type(user_confirmed_nominal_wall_height_m) not in (int, float)
            or not math.isfinite(user_confirmed_nominal_wall_height_m)
            or not (1.8 <= float(user_confirmed_nominal_wall_height_m) <= 6.0)
        ):
            raise ValueError("explicit_user_confirmed_nominal_wall_height_required")
        wall_h = round(float(user_confirmed_nominal_wall_height_m), 4)
    ceil_h = (
        round(float(user_confirmed_nominal_ceiling_height_m), 4)
        if user_confirmed_nominal_ceiling_height_m is not None
        else wall_h
    )
    if not (1.8 <= ceil_h <= 6.0):
        raise ValueError("explicit_user_confirmed_nominal_ceiling_height_invalid")

    scope = dict(review_scene["scope"])
    canonical_source = _canonical_scene_source_contract(extracted)
    review_canonical_source = review_scene.get("canonicalSourceTrace")
    if canonical_source is None:
        if review_canonical_source is not None:
            raise ValueError("canonical_scene_source_contract_unexpected")
    elif review_canonical_source != canonical_source:
        raise ValueError("canonical_scene_source_contract_mismatch")
    design_source = dict(scope)
    if canonical_source is not None:
        design_source["canonicalSourceTrace"] = canonical_source
    source_key = json.dumps(
        [
            scope["workspaceId"],
            scope["projectId"],
            scope["documentId"],
            scope["revisionId"],
            scope["snapshotId"],
            scope["sourceSha256"],
            scope["modelRevision"],
            canonical_source,
        ],
        separators=(",", ":"),
    )

    unhosted_openings: list[dict[str, Any]] = []
    host_diagnostics: list[dict[str, Any]] = []
    hosted_openings = _project_openings_onto_walls(
        extracted.walls,
        extracted.openings,
        wall_height_m=wall_h,
        unhosted_out=unhosted_openings,
        host_diagnostics_out=host_diagnostics,
    )
    # Apply documented door head height when present and valid inside wall height.
    if ve.door_head_height_m is not None and 1.8 <= ve.door_head_height_m <= wall_h - 0.05:
        doc_door_h = round(float(ve.door_head_height_m), 4)
        for op_list in hosted_openings.values():
            for op_row in op_list:
                if op_row["openingKind"] == "door":
                    op_row["heightM"] = doc_door_h

    draft_walls: list[dict[str, Any]] = []
    for w in extracted.walls:
        h_m = w.height_m if (w.height_m is not None and w.height_authority != "unknown_height") else wall_h
        draft_walls.append(
            {
                "scopeKey": source_key,
                "proposalId": f"design-{w.wall_id}",
                "levelId": level_id,
                "start": [w.start_m[0], w.start_m[1]],
                "end": [w.end_m[0], w.end_m[1]],
                "heightM": h_m,
                "assembly": _wall_assembly_for_source_wall(w),
                "openings": hosted_openings.get(w.wall_id, []),
            }
        )

    from pb_vr_native_door_swing import apply_source_door_swings
    apply_source_door_swings(draft_walls, extracted.native_swing_arcs)

    draft_ceilings: list[dict[str, Any]] = []
    exterior_covered_rooms: list[SourceRoomPolygon] = []
    exterior_uncovered_rooms: list[SourceRoomPolygon] = []
    for room in extracted.rooms:
        if room.space_class == "exterior_covered":
            exterior_covered_rooms.append(room)
            continue
        if room.space_class == "exterior_uncovered":
            exterior_uncovered_rooms.append(room)
            continue
        x0, y0, x1, y1 = room.bbox_m
        if (x1 - x0) < 0.30 or (y1 - y0) < 0.30:
            continue
        draft_ceilings.append(
            {
                "scopeKey": source_key,
                "proposalId": f"design-ceiling-{room.room_id}",
                "levelId": level_id,
                "start": [round(x0, 4), round(y0, 4)],
                "end": [round(x1, 4), round(y1, 4)],
                "heightM": ceil_h,
                "polygon": [[p[0], p[1]] for p in room.polygon_m],
                **({"previewFloorFinish": {"VINYL":"vinyl","TIMBER":"timber","TILES":"tile","TILE":"tile","CONCRETE":"concrete","CARPET":"carpet"}[room.floor_finish_hint.strip().upper()]} if room.floor_finish_hint.strip().upper() in {"VINYL","TIMBER","TILES","TILE","CONCRETE","CARPET"} else {}),
            }
        )

    slab_mm = ve.slab_thickness_mm if ve.slab_thickness_mm is not None else 100
    slabs: list[dict[str, Any]] = []
    if include_footprint_slab and extracted.footprint_extent_m[0] >= 0.5 and extracted.footprint_extent_m[1] >= 0.5:
        slabs.append(
            {
                "id": "design-footprint-slab-1",
                "kind": "house",
                "levelId": level_id,
                "x": 0.0,
                "z": 0.0,
                "widthM": round(min(100.0, extracted.footprint_extent_m[0]), 4),
                "depthM": round(min(100.0, extracted.footprint_extent_m[1]), 4),
                "topM": 0.0,
                "thicknessMm": slab_mm,
                "finish": "plain",
            }
        )

    roof_mode = "gable" if ve.roof_pitch_deg is not None else "off"
    roof_pitch = ve.roof_pitch_deg if ve.roof_pitch_deg is not None else 22

    unhosted_by_reason: dict[str, int] = {}
    for row in unhosted_openings:
        rc = str(row["reasonCode"])
        unhosted_by_reason[rc] = unhosted_by_reason.get(rc, 0) + 1
    hosted_count = sum(len(v) for v in hosted_openings.values())

    return {
        "format": "planreader-local-vr-review",
        "schema": 1,
        "previewOnly": True,
        "commercialPublicationAllowed": False,
        "designCopyNotice": "USER_CONFIRMED_LOCAL_DESIGN_COPY_NOT_SOURCE_AUTHORITY",
        "nominalAssumptions": {
            "wallHeightM": wall_h,
            "ceilingHeightM": ceil_h,
            "exactCeilingHeightM": ve.ceiling_height_m,
            "nominalCeilingHeightM": ve.nominal_ceiling_height_m,
            "nominalCeilingAuthority": ve.nominal_ceiling_authority,
            "topPlateHeightM": ve.top_plate_height_m,
            "sourceHeightAuthenticated": source_height_authenticated,
            "scaleAuthority": extracted.scale_authority,
            "sourceScaleAuthenticated": extracted.scale_authority in ("printed_text", "outlined_ocr_agreed"),
            "verticalEvidence": ve.to_dict(),
            "exteriorCoveredRoomCount": len(exterior_covered_rooms),
            "exteriorCoveredAreaM2": round(sum(r.area_m2 for r in exterior_covered_rooms), 3),
            "exteriorUncoveredRoomCount": len(exterior_uncovered_rooms),
            "exteriorUncoveredAreaM2": round(sum(r.area_m2 for r in exterior_uncovered_rooms), 3),
            "stairVoidCount": len(extracted.stair_voids),
            "stairVoids": list(extracted.stair_voids),
            "openingHostingSummary": {
                "tracedCount": len(extracted.openings),
                "hostedCount": hosted_count,
                "unhostedCount": len(unhosted_openings),
                "unhostedByReason": unhosted_by_reason,
                "unhosted": unhosted_openings,
                "hostDiagnostics": host_diagnostics,
            },
        },
        "source": design_source,
        "sourceKey": source_key,
        "geometry": {
            "walls": draft_walls,
            "ceilings": draft_ceilings,
        },
        "services": [],
        "slabs": slabs,
        "shell": {
            "roof": roof_mode,
            "pitchDeg": roof_pitch,
            "slabMm": slab_mm,
            "slabEnabled": True,
        },
        "history": [],
        "future": [],
        "catalogue": {
            "items": [],
            "history": [],
            "future": [],
        },
    }


def render_source_plan_overlay_png(
    pdf_path: str | Path,
    extracted: ExtractedSourcePlanGeometry,
    out_path: str | Path,
    *,
    dpi: int = 150,
    git_head: str = "",
    hosted_opening_ids: set[str] | None = None,
) -> Path:
    """Render an actual-plan diagnostic overlay PNG showing recovered rooms, holes, walls, and openings."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    ox, oy = extracted.origin_pdf_pts
    inv_m_per_pt = 1.0 / extracted.m_per_pt

    def _to_pt(p: tuple[float, float]) -> fitz.Point:
        return fitz.Point(ox + p[0] * inv_m_per_pt, oy + p[1] * inv_m_per_pt)

    palette = (
        (0.15, 0.70, 0.35),
        (0.20, 0.55, 0.85),
        (0.85, 0.55, 0.15),
        (0.65, 0.30, 0.80),
        (0.15, 0.72, 0.72),
        (0.82, 0.35, 0.55),
    )
    with fitz.open(pdf_path) as doc:
        page = doc[extracted.page_index]
        shape = page.new_shape()
        room_annotations: list[tuple[fitz.Point, str]] = []
        for idx, room in enumerate(extracted.rooms):
            pts = [_to_pt(p) for p in room.polygon_m]
            if len(pts) < 3:
                continue
            if room.space_class == "exterior_uncovered":
                shape.draw_polyline(pts + [pts[0]])
                shape.finish(color=(0.15, 0.45, 0.90), fill=(0.80, 0.92, 1.0), fill_opacity=0.18, width=1.6, dashes="[4 3]")
            elif room.space_class == "exterior_covered":
                shape.draw_polyline(pts + [pts[0]])
                shape.finish(color=(0.55, 0.55, 0.55), fill=(0.55, 0.55, 0.55), fill_opacity=0.20, width=1.2)
            else:
                col = palette[idx % len(palette)]
                shape.draw_polyline(pts + [pts[0]])
                shape.finish(color=col, fill=col, fill_opacity=0.26, width=1.2)
            for hole in room.interior_holes_m:
                hpts = [_to_pt(p) for p in hole]
                if len(hpts) >= 3:
                    shape.draw_polyline(hpts + [hpts[0]])
                    shape.finish(color=(0.95, 0.1, 0.1), fill=(1.0, 1.0, 1.0), fill_opacity=0.75, width=1.4)
            if room.area_m2 >= 2.0:
                sp = ShapelyPolygon(room.polygon_m, [list(h) for h in room.interior_holes_m if len(h) >= 3]).buffer(0)
                if not sp.is_empty:
                    rp = sp.representative_point()
                    short_lbl = " ".join(room.label.split()[:2]) if room.label else room.room_id
                    tag = ""
                    if room.space_class == "exterior_uncovered":
                        tag = " [OPEN]"
                    elif room.space_class == "exterior_covered":
                        tag = " [EXT]"
                    elif room.ceiling_profile == "raked":
                        tag = " [RAKED]"
                    room_annotations.append((_to_pt((float(rp.x), float(rp.y))), f"{short_lbl} ({room.area_m2:.1f}m2){tag}"))
        for wall in extracted.walls:
            wcol = (0.90, 0.10, 0.10) if wall.role == "exterior" else (0.10, 0.10, 0.90) if wall.role == "party_wall" else (0.15, 0.15, 0.15)
            shape.draw_line(_to_pt(wall.start_m), _to_pt(wall.end_m))
            shape.finish(color=wcol, width=1.0)
        for op in extracted.openings:
            half = 0.5 * op.width_m
            p0 = (op.center_m[0] - half, op.center_m[1]) if op.horizontal else (op.center_m[0], op.center_m[1] - half)
            p1 = (op.center_m[0] + half, op.center_m[1]) if op.horizontal else (op.center_m[0], op.center_m[1] + half)
            is_unhosted = hosted_opening_ids is not None and op.opening_id not in hosted_opening_ids
            if is_unhosted:
                ocol = (0.90, 0.0, 0.85)
            elif op.opening_kind == "window":
                ocol = (0.0, 0.65, 0.85)
            else:
                ocol = (0.95, 0.45, 0.0)
            shape.draw_line(_to_pt(p0), _to_pt(p1))
            shape.finish(color=ocol, width=2.4 if is_unhosted else 2.2)
        shape.commit()

        # Render concise room m2 labels and top-left summary banner for visual QA.
        for pt, text in room_annotations:
            page.insert_text(fitz.Point(pt.x - 18, pt.y), text, fontsize=5.5, color=(0.05, 0.05, 0.05))
        internal_rooms = [r for r in extracted.rooms if r.space_class == "internal"]
        ext_cov_rooms = [r for r in extracted.rooms if r.space_class == "exterior_covered"]
        ext_uncov_rooms = [r for r in extracted.rooms if r.space_class == "exterior_uncovered"]
        head_prefix = f"HEAD {git_head[:9]} | " if git_head else ""
        host_txt = (
            f"{len(hosted_opening_ids)}/{len(extracted.openings)} hosted"
            if hosted_opening_ids is not None
            else f"{len(extracted.openings)}"
        )
        banner = (
            f"{head_prefix}SHA {extracted.source_sha256[:12]} | "
            f"Internal: {sum(r.area_m2 for r in internal_rooms):.2f} m2 ({len(internal_rooms)} rooms) | "
            f"ExtCov: {sum(r.area_m2 for r in ext_cov_rooms):.2f} m2 | "
            f"Open: {sum(r.area_m2 for r in ext_uncov_rooms):.2f} m2 | "
            f"Walls: {len(extracted.walls)} | Openings: {host_txt} | "
            f"Rej: {len(extracted.rejected_rooms)} | 1:{extracted.scale_ratio:g}"
        )
        page.draw_rect(fitz.Rect(12, 8, 720, 24), color=(0.1, 0.1, 0.1), fill=(1.0, 1.0, 1.0), fill_opacity=0.88, width=0.6)
        page.insert_text(fitz.Point(16, 19), banner, fontsize=7.0, color=(0.05, 0.05, 0.05))
        pix = page.get_pixmap(dpi=dpi)
        pix.save(str(out))
    return out


@dataclass(frozen=True)
class ExtractedBuildingSourcePlan:
    """Complete multi-storey building extracted from an architectural PDF (all discovered levels)."""

    source_sha256: str
    file_name: str
    storeys: tuple[ExtractedSourcePlanGeometry, ...]
    sheet_classifications: tuple[ClassifiedSheetInfo, ...] = ()

    def inventory_summary(self) -> dict[str, Any]:
        per_level = [s.inventory_summary() for s in self.storeys]
        return {
            "source_sha256": self.source_sha256,
            "file_name": self.file_name,
            "storey_count": len(self.storeys),
            "total_internal_room_count": sum(lv["internal_room_count"] for lv in per_level),
            "total_internal_room_area_m2": round(sum(lv["internal_room_area_m2"] for lv in per_level), 3),
            "total_wall_count": sum(lv["wall_count"] for lv in per_level),
            "total_opening_count": sum(lv["opening_count"] for lv in per_level),
            "total_exterior_covered_area_m2": round(sum(lv["exterior_covered_area_m2"] for lv in per_level), 3),
            "total_exterior_uncovered_area_m2": round(sum(lv["exterior_uncovered_area_m2"] for lv in per_level), 3),
            "levels": per_level,
            "sheet_classifications": [
                {
                    "pageIndex": sc.page_index,
                    "sheetKind": sc.sheet_kind,
                    "storeyLabel": sc.storey_label,
                    "isOutlinedText": sc.is_outlined_text,
                    "hasFloorPlanScale": sc.has_floor_plan_scale,
                    "wallPlanScore": sc.wall_plan_score,
                }
                for sc in self.sheet_classifications
            ],
        }


def extract_building_source_plan(
    pdf_path: str | Path,
    *,
    scale_ratio: float | None = None,
    ocr_callable: Any = None,
) -> ExtractedBuildingSourcePlan:
    """Extract every distinct architectural building storey in one shared-document pass."""
    path = Path(pdf_path)
    pdf_bytes = path.read_bytes()
    sha256 = hashlib.sha256(pdf_bytes).hexdigest()
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        page_texts = {idx: p.get_text("text") for idx, p in enumerate(doc)}
        sheets = classify_pdf_sheets(path, doc=doc, page_texts=page_texts)
        discovered = discover_all_floor_plan_pages(path, doc=doc, page_texts=page_texts)
        vertical = extract_documented_vertical_evidence(pdf_bytes, doc=doc, page_texts=page_texts)
        storeys: list[ExtractedSourcePlanGeometry] = []
        for fp in discovered:
            storeys.append(
                extract_source_plan_geometry(
                    path,
                    page_index=fp.page_index,
                    scale_ratio=scale_ratio,
                    ocr_callable=ocr_callable,
                    level_id=fp.level_id,
                    storey_label=fp.storey_label,
                    _shared_doc=doc,
                    _shared_pdf_bytes=pdf_bytes,
                    _shared_sha256=sha256,
                    _shared_page_texts=page_texts,
                    _shared_vertical=vertical,
                )
            )
    return ExtractedBuildingSourcePlan(
        source_sha256=sha256,
        file_name=path.name,
        storeys=tuple(storeys),
        sheet_classifications=sheets,
    )


def export_building_review_scene(
    building: ExtractedBuildingSourcePlan,
    *,
    workspace_id: int = 1,
    document_id: int = 1,
    project_id: str = "SOURCE-PLAN-REVIEW",
    original_pdf_bytes: bytes | None = None,
) -> dict[str, Any]:
    """Export one unified immutable read-only VR ``SceneManifest`` covering all storeys."""
    objects: list[EditableGeometryObject] = []
    canonical_sources: list[dict[str, Any]] = []
    for storey in building.storeys:
        lvl = storey.level_id
        canonical_source = _canonical_scene_source_contract(storey)
        if canonical_source is not None:
            canonical_sources.append({"levelId": lvl, "contract": canonical_source})
        for wall in storey.walls:
            scoped_id = f"{lvl}-{wall.wall_id}"
            path_ref = ",".join(str(p) for p in wall.native_path_ids[:16])
            orig_ref = f"source-native-plan:p{storey.page_index + 1}:{lvl}:{wall.role}:{wall.wall_id}"
            if path_ref:
                orig_ref += f":paths[{path_ref}]"
            coords: dict[str, Any] = {
                "start_pt": [wall.start_m[0], wall.start_m[1]],
                "end_pt": [wall.end_m[0], wall.end_m[1]],
                "length": round(wall.length_m, 4),
                "thickness": wall.thickness_m,
                "height": wall.height_m,
                "height_authority": wall.height_authority,
            }
            objects.append(
                EditableGeometryObject(
                    object_id=scoped_id,
                    object_type="wall",
                    level_id=lvl,
                    source_page=storey.page_index + 1,
                    source_sheet=f"page-{storey.page_index + 1}",
                    geometry_ref=scoped_id,
                    original_geometry_ref=orig_ref,
                    revision_hash=building.source_sha256[:16],
                    authority_status="review",
                    coordinates_or_measurements=coords,
                )
            )
    scene = export_workspace_review_scene(
        workspace={"id": workspace_id, "job_no": project_id},
        document={
            "id": document_id,
            "workspace_id": workspace_id,
            "sha256": building.source_sha256,
            "mime_type": "application/pdf",
            "file_name": building.file_name,
        },
        objects=objects,
        correction_count=0,
        original_pdf_bytes=original_pdf_bytes,
    )
    if canonical_sources:
        scene["canonicalSourceTraces"] = sorted(
            canonical_sources,
            key=lambda row: (row["contract"]["pageIndex"], row["levelId"]),
        )
    return scene


def build_building_editable_vr_design_copy(
    review_scene: Mapping[str, Any],
    building: ExtractedBuildingSourcePlan,
    *,
    user_confirmed_nominal_wall_height_m: float | None = None,
    user_confirmed_nominal_ceiling_height_m: float | None = None,
    inter_storey_floor_thickness_m: float = 0.30,
) -> dict[str, Any]:
    """Build one unified multi-storey local editable VR design copy across all discovered levels."""
    if not building.storeys:
        raise ValueError("building_has_no_storeys")
    all_walls: list[dict[str, Any]] = []
    all_ceilings: list[dict[str, Any]] = []
    all_slabs: list[dict[str, Any]] = []
    level_meta: list[dict[str, Any]] = []
    per_level_hosting: dict[str, Any] = {}
    base_design: dict[str, Any] | None = None
    review_contracts = review_scene.get("canonicalSourceTraces")
    if review_contracts is not None and not isinstance(review_contracts, list):
        raise ValueError("canonical_building_source_contracts_invalid")
    # Authenticate the complete roster before constructing any editable geometry.
    expected_by_level: dict[str, dict[str, Any] | None] = {}
    for storey in building.storeys:
        if storey.level_id in expected_by_level:
            raise ValueError("canonical_building_source_contract_mismatch")
        expected_by_level[storey.level_id] = _canonical_scene_source_contract(storey)
    expected_roster = {level: contract for level, contract in expected_by_level.items()
                       if contract is not None}
    seen: set[str] = set()
    for row in review_contracts or []:
        if not isinstance(row, Mapping) or set(row) != {"levelId", "contract"}:
            raise ValueError("canonical_building_source_contract_mismatch")
        level = row["levelId"]
        if (not isinstance(level, str) or level in seen or level not in expected_roster
                or row["contract"] != expected_roster[level]):
            raise ValueError("canonical_building_source_contract_mismatch")
        seen.add(level)
    if seen != set(expected_roster):
        raise ValueError("canonical_building_source_contract_mismatch")
    elev_m = 0.0
    for s_idx, storey in enumerate(building.storeys):
        expected_contract = expected_by_level[storey.level_id]
        level_review = dict(review_scene)
        level_review.pop("canonicalSourceTraces", None)
        if expected_contract is not None:
            level_review["canonicalSourceTrace"] = expected_contract
        lvl_design = build_editable_vr_design_copy(
            level_review,
            storey,
            user_confirmed_nominal_wall_height_m=user_confirmed_nominal_wall_height_m,
            user_confirmed_nominal_ceiling_height_m=user_confirmed_nominal_ceiling_height_m,
            level_id=storey.level_id,
        )
        if base_design is None:
            base_design = lvl_design
        for w in lvl_design["geometry"]["walls"]:
            w_copy = dict(w)
            w_copy["proposalId"] = f"{storey.level_id}-{w['proposalId']}"
            all_walls.append(w_copy)
        for c in lvl_design["geometry"]["ceilings"]:
            c_copy = dict(c)
            c_copy["proposalId"] = f"{storey.level_id}-{c['proposalId']}"
            all_ceilings.append(c_copy)
        for sl in lvl_design["slabs"]:
            sl_copy = dict(sl)
            sl_copy["id"] = f"{storey.level_id}-{sl['id']}"
            # Walls, ceilings and slabs of a level share that level's own floor datum (the editor
            # draws each level from its own floor). The stacked elevation is carried as level
            # metadata only, so an upper slab never floats above its own walls.
            all_slabs.append(sl_copy)
        na = lvl_design["nominalAssumptions"]
        per_level_hosting[storey.level_id] = na["openingHostingSummary"]
        level_meta.append(
            {
                "levelId": storey.level_id,
                "storeyIndex": s_idx,
                "storeyLabel": storey.storey_label,
                "pageIndex": storey.page_index,
                "elevationM": round(elev_m, 4),
                # Stacked from nominal wall height + an assumed inter-storey floor depth; not source evidence.
                "elevationAuthority": "ground_datum" if s_idx == 0 else "provisional_nominal_stack",
                "wallHeightM": na["wallHeightM"],
                "ceilingHeightM": na["ceilingHeightM"],
                "scaleRatio": storey.scale_ratio,
                "scaleAuthority": storey.scale_authority,
                "stairVoidCount": len(storey.stair_voids),
            }
        )
        elev_m += float(na["wallHeightM"]) + float(inter_storey_floor_thickness_m)

    assert base_design is not None
    out = dict(base_design)
    out["geometry"] = {"walls": all_walls, "ceilings": all_ceilings}
    out["slabs"] = all_slabs
    out["levels"] = level_meta
    out["nominalAssumptions"] = dict(base_design["nominalAssumptions"])
    out["nominalAssumptions"]["storeyCount"] = len(building.storeys)
    out["nominalAssumptions"]["openingHostingByLevel"] = per_level_hosting
    out["nominalAssumptions"]["interStoreyFloorThicknessM"] = float(inter_storey_floor_thickness_m)
    out["nominalAssumptions"]["interStoreyFloorThicknessAuthority"] = "provisional_nominal_assumption"
    if review_contracts:
        building_contracts = deepcopy(review_contracts)
        building_source = dict(out["source"])
        building_source.pop("canonicalSourceTrace", None)
        building_source["canonicalSourceTraces"] = building_contracts
        out["source"] = building_source
        out["sourceKey"] = json.dumps(
            [review_scene["scope"], building_contracts],
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    return out
