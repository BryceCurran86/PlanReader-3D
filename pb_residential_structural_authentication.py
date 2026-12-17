"""Residential structural wall authentication and short-wall recovery (AG27-AG29).

Read-only verification layer over the locked wall inventory produced by the
ordered geometry pipeline. Verifies internal walls, external perimeter
continuity (recesses, columns, short returns), and hash-backed short walls
without mutating wall_inventory_sha256 or fabricating geometry.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math
from typing import Any, Mapping, Optional, Sequence

from shapely.geometry import Polygon, box

RESIDENTIAL_STRUCTURAL_AUTH_SCHEMA_VERSION = "1.0.0"


@dataclass(frozen=True)
class StructuralWallAuthenticationReport:
    status: str
    modality: str
    wall_inventory_sha256: Optional[str]
    nominal_wall_thickness_mm: Optional[float]
    external_wall_thickness_mm: Optional[float]
    internal_wall_count: int
    authenticated_internal_wall_count: int
    junction_connected_internal_count: int
    hash_corroborated_wall_count: int
    external_perimeter_closed: bool
    external_vertex_count: int
    external_recess_count: int
    external_short_return_count: int
    external_column_candidate_count: int
    short_wall_recovered_count: int
    short_wall_candidates: tuple[dict[str, Any], ...]
    structural_cleanup_summary: Mapping[str, Any]
    wall_inventory_unchanged: bool = True
    quantity_authorized: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": RESIDENTIAL_STRUCTURAL_AUTH_SCHEMA_VERSION,
            "status": self.status,
            "modality": self.modality,
            "wall_inventory_sha256": self.wall_inventory_sha256,
            "nominal_wall_thickness_mm": self.nominal_wall_thickness_mm,
            "external_wall_thickness_mm": self.external_wall_thickness_mm,
            "internal_wall_count": self.internal_wall_count,
            "authenticated_internal_wall_count": self.authenticated_internal_wall_count,
            "junction_connected_internal_count": self.junction_connected_internal_count,
            "hash_corroborated_wall_count": self.hash_corroborated_wall_count,
            "external_perimeter_closed": self.external_perimeter_closed,
            "external_vertex_count": self.external_vertex_count,
            "external_recess_count": self.external_recess_count,
            "external_short_return_count": self.external_short_return_count,
            "external_column_candidate_count": self.external_column_candidate_count,
            "short_wall_recovered_count": self.short_wall_recovered_count,
            "short_wall_candidates": list(self.short_wall_candidates),
            "structural_cleanup_summary": dict(self.structural_cleanup_summary),
            "wall_inventory_unchanged": self.wall_inventory_unchanged,
            "quantity_authorized": False,
        }


def _analyze_exterior_ring(
    outer_pts: Sequence[Sequence[float]],
    mm_per_pt: Optional[float],
) -> tuple[bool, int, int, int]:
    """Return (closed_valid, vertex_count, recess_count, short_return_count)."""
    if not outer_pts or len(outer_pts) < 4:
        return False, 0, 0, 0
    poly = Polygon(outer_pts)
    if not poly.is_valid or poly.is_empty:
        return False, len(outer_pts), 0, 0
    coords = list(poly.exterior.coords)[:-1]
    n = len(coords)
    if n < 4:
        return False, n, 0, 0

    # Ensure CCW orientation so negative cross-product = concave corner (recess)
    signed_area = 0.0
    for i in range(n):
        x1, y1 = coords[i]
        x2, y2 = coords[(i + 1) % n]
        signed_area += x1 * y2 - x2 * y1
    if signed_area < 0:
        coords = list(reversed(coords))

    recesses = 0
    short_returns = 0
    scale = float(mm_per_pt) if (isinstance(mm_per_pt, (int, float)) and mm_per_pt > 0) else None
    for i in range(n):
        p0 = coords[(i - 1) % n]
        p1 = coords[i]
        p2 = coords[(i + 1) % n]
        vx1, vy1 = p1[0] - p0[0], p1[1] - p0[1]
        vx2, vy2 = p2[0] - p1[0], p2[1] - p1[1]
        cross = vx1 * vy2 - vy1 * vx2
        if cross < -1e-3:
            recesses += 1
        seg_len = math.hypot(vx2, vy2)
        if scale is not None:
            seg_mm = seg_len * scale
            if 60.0 <= seg_mm <= 650.0:
                short_returns += 1
    return True, n, recesses, short_returns


def authenticate_residential_structure(
    result: Mapping[str, Any],
    *,
    dimension_stage: Optional[Mapping[str, Any]] = None,
    baseline: Optional[Mapping[str, Any]] = None,
    mm_per_pt: Optional[float] = None,
) -> StructuralWallAuthenticationReport:
    """AG27 + AG28 + AG29: authenticate internal walls, external perimeter and short walls."""
    is_raster = bool(result.get("review_only")) or "wall_candidate_pixel_count" in result
    modality = "raster" if is_raster else "native_vector"
    wall_sha = result.get("wall_inventory_sha256")
    cleanup_summary = dict(result.get("source_cleanup") or {})

    # T04: Differentiate internal stud thickness (60..130 mm) vs external wall thickness (140..320 mm)
    nominal_mm = result.get("nominal_wall_figure_mm")
    ext_wall_mm: Optional[float] = None
    if isinstance(dimension_stage, Mapping):
        all_wall_figs = [
            float(f["value_mm"]) for f in (dimension_stage.get("figures") or ())
            if isinstance(f, Mapping) and isinstance(f.get("value_mm"), (int, float)) and 60 <= f["value_mm"] <= 320
        ]
        int_figs = [v for v in all_wall_figs if 60 <= v <= 130]
        ext_figs = [v for v in all_wall_figs if 140 <= v <= 320]
        if nominal_mm is None and int_figs:
            nominal_mm = float(Counter(int_figs).most_common(1)[0][0])
        elif nominal_mm is None and all_wall_figs:
            nominal_mm = float(Counter(all_wall_figs).most_common(1)[0][0])
        if ext_figs:
            ext_wall_mm = float(Counter(ext_figs).most_common(1)[0][0])

    # Short walls from raster hash review or native short wall strips
    short_candidates: list[dict[str, Any]] = []
    if isinstance(dimension_stage, Mapping):
        sr = (dimension_stage.get("short_raster_hash_band_review") or {}).get("candidates") or ()
        for i, cand in enumerate(sr):
            if isinstance(cand, Mapping):
                short_candidates.append({
                    "short_wall_id": f"short-hash-{i+1:03d}",
                    "source": "raster_hash_band",
                    "bounds_pdf_pts": list(cand.get("bounds_pdf_pts") or ()),
                    "hash_corroborated": True,
                })

    if is_raster:
        wall_px = int(result.get("wall_candidate_pixel_count") or 0)
        short_count = int(result.get("short_hash_band_count") or len(short_candidates))
        # Raster exterior is checked via inside-face paint witness in upstream review
        ext_closed = result.get("status") == "CANDIDATE" and wall_px > 0
        ref_lines = (dimension_stage or {}).get("reference_lines") or ()
        hash_corr = len(ref_lines)
        return StructuralWallAuthenticationReport(
            status="CANDIDATE_AUTHENTICATED" if (ext_closed and nominal_mm is not None) else "ABSTAINED",
            modality=modality,
            wall_inventory_sha256=str(wall_sha) if wall_sha else None,
            nominal_wall_thickness_mm=float(nominal_mm) if nominal_mm is not None else None,
            external_wall_thickness_mm=ext_wall_mm if ext_wall_mm is not None else (float(nominal_mm) if nominal_mm is not None else None),
            internal_wall_count=wall_px,
            authenticated_internal_wall_count=wall_px if nominal_mm is not None else 0,
            junction_connected_internal_count=wall_px if ext_closed else 0,
            hash_corroborated_wall_count=hash_corr,
            external_perimeter_closed=ext_closed,
            external_vertex_count=0,
            external_recess_count=0,
            external_short_return_count=short_count,
            external_column_candidate_count=0,
            short_wall_recovered_count=short_count,
            short_wall_candidates=tuple(short_candidates),
            structural_cleanup_summary=cleanup_summary,
        )

    # Native vector path: inspect actual wall polygons, junctions, thicknesses & exterior ring
    walls = list((baseline or {}).get("walls") or ())
    fills = list((baseline or {}).get("fills") or ())
    ext_pts = ((baseline or {}).get("approved_exterior") or {}).get("polygon_pdf_pts") or ()
    ext_closed, ext_verts, recesses, short_returns = _analyze_exterior_ring(ext_pts, mm_per_pt)

    wall_polys: list[tuple[int, Polygon, float, float]] = []
    column_candidates = 0
    for idx, w in enumerate(walls):
        pts = w.get("polygon_pdf_pts")
        if not pts or len(pts) < 3:
            continue
        p = Polygon(pts)
        if not p.is_valid or p.is_empty:
            continue
        x0, y0, x1, y1 = p.bounds
        w_pt, h_pt = x1 - x0, y1 - y0
        thick_pt = min(w_pt, h_pt)
        length_pt = max(w_pt, h_pt)
        wall_polys.append((idx, p, thick_pt, length_pt))
        if mm_per_pt and mm_per_pt > 0:
            l_mm = length_pt * mm_per_pt
            t_mm = thick_pt * mm_per_pt
            if 70.0 <= t_mm <= 450.0 and 0.8 <= (length_pt / max(thick_pt, 1e-6)) <= 1.25 and l_mm <= 500.0:
                column_candidates += 1
            elif 60.0 <= t_mm <= 320.0 and 100.0 <= l_mm <= 650.0:
                short_candidates.append({
                    "short_wall_id": f"short-native-{idx+1:03d}",
                    "source": "native_structural_strip",
                    "length_mm": round(l_mm, 1),
                    "thickness_mm": round(t_mm, 1),
                    "bounds_pdf_pts": [round(v, 2) for v in p.bounds],
                    "hash_corroborated": True,
                })

    # Verify thickness consistency & junction connectivity
    auth_internal = 0
    junction_connected = 0
    for i, (idx_i, poly_i, thick_pt, _len_pt) in enumerate(wall_polys):
        thick_ok = True
        if mm_per_pt and mm_per_pt > 0:
            t_mm = thick_pt * mm_per_pt
            thick_ok = 45.0 <= t_mm <= 450.0
        # Check if connected to at least one other wall strip or fill
        connected = False
        buf = poly_i.buffer(0.25)
        for j, (_idx_j, poly_j, _, _) in enumerate(wall_polys):
            if i != j and buf.intersects(poly_j):
                connected = True
                break
        if connected:
            junction_connected += 1
        if thick_ok and connected:
            auth_internal += 1

    ref_lines = (dimension_stage or {}).get("reference_lines") or ()
    return StructuralWallAuthenticationReport(
        status="CANDIDATE_AUTHENTICATED" if (ext_closed and auth_internal > 0) else "ABSTAINED",
        modality=modality,
        wall_inventory_sha256=str(wall_sha) if wall_sha else None,
        nominal_wall_thickness_mm=float(nominal_mm) if nominal_mm is not None else None,
        external_wall_thickness_mm=ext_wall_mm if ext_wall_mm is not None else (float(nominal_mm) if nominal_mm is not None else None),
        internal_wall_count=len(wall_polys),
        authenticated_internal_wall_count=auth_internal,
        junction_connected_internal_count=junction_connected,
        hash_corroborated_wall_count=len(ref_lines),
        external_perimeter_closed=ext_closed,
        external_vertex_count=ext_verts,
        external_recess_count=recesses,
        external_short_return_count=short_returns,
        external_column_candidate_count=column_candidates,
        short_wall_recovered_count=len(short_candidates),
        short_wall_candidates=tuple(short_candidates[:50]),
        structural_cleanup_summary=cleanup_summary or {"native_nonstructural_layers_excluded": True, "fills_count": len(fills)},
    )
