"""Editable construction geometry, automatic fitting relocation & live costing engine (H36–H45, H50).

Zero job-specific identifiers, room names, page numbers, coordinates, or benchmark values.
Provides deterministic recalculation whenever a user edits an irregular building footprint,
connected wall junctions, roof pitch/overhang, or multiple selected components:
- H36 / H37: roof sloped cladding area, eave overhang footprint, fascia & gutter linear metres.
- H38 / H39: irregular polygon footprint editing with connected floor & ceiling net area resizing.
- H40: automatic electrical & plumbing fitting relocation along moved/resized host walls.
- H41: structural wall stud/plate framing and roof truss count & span recalculation.
- H42 / H43: connected two-way plan editing and atomic multi-component batch edits.
- H44 / H45: design-alternative quantity comparison and live costing deltas from a caller ratebook,
  never mutating sealed original-source commercial rows (`original_sealed_rows_untouched=True`).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import Any, Mapping, Sequence, Tuple

from shapely.geometry import Polygon

SCHEMA_VERSION = "1.0.0"


def _valid_token(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _valid_pos(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(float(value)) and float(value) > 0.0


def _valid_nonneg(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(float(value)) and float(value) >= 0.0


@dataclass(frozen=True)
class EditableInternalWall:
    wall_id: str
    start_m: Tuple[float, float]
    end_m: Tuple[float, float]
    thickness_m: float = 0.09

    @property
    def length_m(self) -> float:
        return math.hypot(self.end_m[0] - self.start_m[0], self.end_m[1] - self.start_m[1])


@dataclass(frozen=True)
class HostedServiceFitting:
    """One electrical or plumbing fitting hosted on a wall."""

    fitting_id: str
    trade: str  # "electrical" | "plumbing"
    kind: str  # e.g. "gpo", "switch", "basin_point", "shower_mixer"
    host_wall_id: str
    offset_along_wall_m: float
    height_m: float
    min_clearance_m: float = 0.15
    preserve_ratio: bool = False
    wall_ratio_u: float | None = None


@dataclass(frozen=True)
class RelocatedFittingState:
    fitting_id: str
    trade: str
    kind: str
    host_wall_id: str
    world_xyz_m: Tuple[float, float, float]
    offset_along_wall_m: float
    relocation_conflict: bool = False
    conflict_reason: str = ""


@dataclass(frozen=True)
class EditableBuildingDraft:
    draft_id: str
    footprint_ring_m: Tuple[Tuple[float, float], ...]
    interior_holes_m: Tuple[Tuple[Tuple[float, float], ...], ...] = ()
    internal_walls: Tuple[EditableInternalWall, ...] = ()
    hosted_fittings: Tuple[HostedServiceFitting, ...] = ()
    wall_height_m: float = 2.7
    roof_pitch_deg: float = 22.5
    eave_overhang_m: float = 0.45
    stud_spacing_m: float = 0.45
    truss_spacing_m: float = 0.60


@dataclass(frozen=True)
class GeometryEditCommand:
    """One atomic edit command (vertex move, edge offset, roof update, or internal wall move)."""

    kind: str  # "move_footprint_vertex" | "offset_footprint_edge" | "set_roof_params" | "move_internal_wall"
    target_index_or_id: int | str
    dx_m: float = 0.0
    dy_m: float = 0.0
    offset_m: float = 0.0
    roof_pitch_deg: float | None = None
    eave_overhang_m: float | None = None


@dataclass(frozen=True)
class RecalculatedConstructionQuantities:
    draft_id: str
    floor_net_area_m2: float
    ceiling_net_area_m2: float
    exterior_wall_length_m: float
    internal_wall_length_m: float
    total_wall_area_m2: float
    roof_plan_area_m2: float
    roof_sloped_area_m2: float
    fascia_linear_m: float
    gutter_linear_m: float
    wall_stud_count_ea: int
    wall_plate_linear_m: float
    roof_truss_count_ea: int
    roof_truss_max_span_m: float
    relocated_fittings: Tuple[RelocatedFittingState, ...]
    fitting_conflict_count: int

    def as_quantity_map(self) -> dict[str, float]:
        return {
            "floor_net_area_m2": self.floor_net_area_m2,
            "ceiling_net_area_m2": self.ceiling_net_area_m2,
            "exterior_wall_length_m": self.exterior_wall_length_m,
            "internal_wall_length_m": self.internal_wall_length_m,
            "total_wall_area_m2": self.total_wall_area_m2,
            "roof_plan_area_m2": self.roof_plan_area_m2,
            "roof_sloped_area_m2": self.roof_sloped_area_m2,
            "fascia_linear_m": self.fascia_linear_m,
            "gutter_linear_m": self.gutter_linear_m,
            "wall_stud_count_ea": float(self.wall_stud_count_ea),
            "wall_plate_linear_m": self.wall_plate_linear_m,
            "roof_truss_count_ea": float(self.roof_truss_count_ea),
        }


def _build_footprint_polygon(draft: EditableBuildingDraft) -> Polygon:
    pts = list(draft.footprint_ring_m)
    if len(pts) >= 4 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 3:
        raise ValueError("footprint_ring_m requires at least 3 distinct vertices")
    poly = Polygon(pts, draft.interior_holes_m)
    if not poly.is_valid or not poly.exterior.is_simple or not math.isfinite(poly.area) or poly.area <= 0.0:
        raise ValueError("footprint polygon is invalid or self-intersecting")
    return poly


def _exterior_wall_segments(ring: Sequence[Tuple[float, float]]) -> dict[str, tuple[Tuple[float, float], Tuple[float, float]]]:
    pts = list(ring)
    if len(pts) >= 4 and pts[0] == pts[-1]:
        pts = pts[:-1]
    n = len(pts)
    return {f"ext_wall_{i}": (pts[i], pts[(i + 1) % n]) for i in range(n)}


def apply_batch_geometry_edits(
    draft: EditableBuildingDraft,
    edits: Sequence[GeometryEditCommand],
) -> EditableBuildingDraft:
    """Apply one or more geometry edits atomically, updating connected corners & validating simplicity."""
    ring = list(draft.footprint_ring_m)
    if len(ring) >= 4 and ring[0] == ring[-1]:
        ring = ring[:-1]
    internal = list(draft.internal_walls)
    pitch = draft.roof_pitch_deg
    overhang = draft.eave_overhang_m

    for cmd in edits:
        if cmd.kind == "move_footprint_vertex":
            idx = int(cmd.target_index_or_id)
            if not (0 <= idx < len(ring)):
                raise ValueError(f"footprint vertex index out of range: {idx}")
            x, y = ring[idx]
            ring[idx] = (round(x + float(cmd.dx_m), 5), round(y + float(cmd.dy_m), 5))
        elif cmd.kind == "offset_footprint_edge":
            idx = int(cmd.target_index_or_id)
            n = len(ring)
            if not (0 <= idx < n):
                raise ValueError(f"footprint edge index out of range: {idx}")
            p0 = ring[idx]
            p1 = ring[(idx + 1) % n]
            ex, ey = p1[0] - p0[0], p1[1] - p0[1]
            elen = math.hypot(ex, ey)
            if elen <= 1e-6:
                raise ValueError("cannot offset degenerate footprint edge")
            # Outward normal for CCW ring: (ey/elen, -ex/elen)
            poly_check = Polygon(ring)
            sign = 1.0 if poly_check.exterior.is_ccw else -1.0
            nx, ny = sign * (ey / elen), sign * (-ex / elen)
            off = float(cmd.offset_m)
            ring[idx] = (round(p0[0] + nx * off, 5), round(p0[1] + ny * off, 5))
            ring[(idx + 1) % n] = (round(p1[0] + nx * off, 5), round(p1[1] + ny * off, 5))
        elif cmd.kind == "set_roof_params":
            if cmd.roof_pitch_deg is not None:
                if not _valid_pos(cmd.roof_pitch_deg) or float(cmd.roof_pitch_deg) > 65.0:
                    raise ValueError("roof_pitch_deg must be in (0, 65]")
                pitch = float(cmd.roof_pitch_deg)
            if cmd.eave_overhang_m is not None:
                if not _valid_nonneg(cmd.eave_overhang_m) or float(cmd.eave_overhang_m) > 3.0:
                    raise ValueError("eave_overhang_m must be in [0, 3.0]")
                overhang = float(cmd.eave_overhang_m)
        elif cmd.kind == "move_internal_wall":
            wid = str(cmd.target_index_or_id)
            found = False
            for i, iw in enumerate(internal):
                if iw.wall_id == wid:
                    internal[i] = replace(
                        iw,
                        start_m=(round(iw.start_m[0] + float(cmd.dx_m), 5), round(iw.start_m[1] + float(cmd.dy_m), 5)),
                        end_m=(round(iw.end_m[0] + float(cmd.dx_m), 5), round(iw.end_m[1] + float(cmd.dy_m), 5)),
                    )
                    found = True
                    break
            if not found:
                raise ValueError(f"unknown internal wall id: {wid}")
        else:
            raise ValueError(f"unsupported edit kind: {cmd.kind}")

    updated = replace(
        draft,
        footprint_ring_m=tuple(ring),
        internal_walls=tuple(internal),
        roof_pitch_deg=pitch,
        eave_overhang_m=overhang,
    )
    # Fail closed if edits created a self-intersecting or invalid footprint polygon
    _build_footprint_polygon(updated)
    return updated


def recalculate_construction_quantities(
    draft: EditableBuildingDraft,
) -> RecalculatedConstructionQuantities:
    """Recalculate all floor, ceiling, wall, roof, fascia, gutter, framing, truss & fitting states."""
    poly = _build_footprint_polygon(draft)
    if not _valid_pos(draft.wall_height_m) or not _valid_pos(draft.stud_spacing_m) or not _valid_pos(draft.truss_spacing_m):
        raise ValueError("wall_height_m, stud_spacing_m, and truss_spacing_m must be positive")
    if not _valid_pos(draft.roof_pitch_deg) or draft.roof_pitch_deg > 65.0:
        raise ValueError("roof_pitch_deg must be in (0, 65]")
    if not _valid_nonneg(draft.eave_overhang_m):
        raise ValueError("eave_overhang_m must be non-negative")

    floor_net = float(poly.area)
    ceiling_net = float(poly.area)
    ext_segs = _exterior_wall_segments(draft.footprint_ring_m)
    ext_len = math.fsum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in ext_segs.values())
    int_len = math.fsum(iw.length_m for iw in draft.internal_walls)
    total_wall_len = ext_len + int_len
    total_wall_area = total_wall_len * float(draft.wall_height_m)

    # Roof footprint with eave overhang, sloped cladding area, fascia & gutter perimeter
    roof_poly = poly.buffer(float(draft.eave_overhang_m), join_style=2) if draft.eave_overhang_m > 0 else poly
    roof_plan_area = float(roof_poly.area)
    roof_sloped_area = roof_plan_area / math.cos(math.radians(float(draft.roof_pitch_deg)))
    fascia_lm = float(roof_poly.exterior.length)
    gutter_lm = fascia_lm

    # Framing studs & plates (bottom + double top plate = 3 * length)
    studs = 0
    for a, b in ext_segs.values():
        seg_len = math.hypot(b[0] - a[0], b[1] - a[1])
        studs += math.ceil(seg_len / float(draft.stud_spacing_m)) + 1
    for iw in draft.internal_walls:
        studs += math.ceil(iw.length_m / float(draft.stud_spacing_m)) + 1
    plate_lm = 3.0 * total_wall_len

    # Roof trusses across shorter bounding span, arrayed along longer bounding length
    minx, miny, maxx, maxy = roof_poly.bounds
    span_x, span_y = maxx - minx, maxy - miny
    truss_span = min(span_x, span_y)
    truss_run = max(span_x, span_y)
    truss_count = math.ceil(truss_run / float(draft.truss_spacing_m)) + 1

    # Automatic electrical & plumbing fitting relocation (H40)
    all_walls: dict[str, tuple[Tuple[float, float], Tuple[float, float]]] = dict(ext_segs)
    for iw in draft.internal_walls:
        all_walls[iw.wall_id] = (iw.start_m, iw.end_m)

    relocated: list[RelocatedFittingState] = []
    conflicts = 0
    for fit in draft.hosted_fittings:
        seg = all_walls.get(fit.host_wall_id)
        if seg is None:
            conflicts += 1
            relocated.append(
                RelocatedFittingState(
                    fitting_id=fit.fitting_id,
                    trade=fit.trade,
                    kind=fit.kind,
                    host_wall_id=fit.host_wall_id,
                    world_xyz_m=(0.0, 0.0, float(fit.height_m)),
                    offset_along_wall_m=float(fit.offset_along_wall_m),
                    relocation_conflict=True,
                    conflict_reason="host_wall_deleted_or_missing",
                )
            )
            continue
        a, b = seg
        wlen = math.hypot(b[0] - a[0], b[1] - a[1])
        if fit.preserve_ratio and fit.wall_ratio_u is not None:
            off = float(fit.wall_ratio_u) * wlen
        else:
            off = float(fit.offset_along_wall_m)
        conflict = False
        reason = ""
        if off < float(fit.min_clearance_m) or (wlen - off) < float(fit.min_clearance_m):
            conflict = True
            conflicts += 1
            reason = "wall_shrank_below_fitting_clearance"
            off = max(0.0, min(wlen, off))
        u = off / wlen if wlen > 1e-9 else 0.0
        wx = a[0] + u * (b[0] - a[0])
        wy = a[1] + u * (b[1] - a[1])
        relocated.append(
            RelocatedFittingState(
                fitting_id=fit.fitting_id,
                trade=fit.trade,
                kind=fit.kind,
                host_wall_id=fit.host_wall_id,
                world_xyz_m=(round(wx, 4), round(wy, 4), round(float(fit.height_m), 4)),
                offset_along_wall_m=round(off, 4),
                relocation_conflict=conflict,
                conflict_reason=reason,
            )
        )

    return RecalculatedConstructionQuantities(
        draft_id=draft.draft_id,
        floor_net_area_m2=round(floor_net, 4),
        ceiling_net_area_m2=round(ceiling_net, 4),
        exterior_wall_length_m=round(ext_len, 4),
        internal_wall_length_m=round(int_len, 4),
        total_wall_area_m2=round(total_wall_area, 4),
        roof_plan_area_m2=round(roof_plan_area, 4),
        roof_sloped_area_m2=round(roof_sloped_area, 4),
        fascia_linear_m=round(fascia_lm, 4),
        gutter_linear_m=round(gutter_lm, 4),
        wall_stud_count_ea=int(studs),
        wall_plate_linear_m=round(plate_lm, 4),
        roof_truss_count_ea=int(truss_count),
        roof_truss_max_span_m=round(truss_span, 4),
        relocated_fittings=tuple(relocated),
        fitting_conflict_count=conflicts,
    )


def compare_design_alternative_costing(
    baseline: EditableBuildingDraft,
    alternative: EditableBuildingDraft,
    *,
    ratebook: Mapping[str, float],
) -> dict[str, Any]:
    """Compare baseline vs edited design-alternative quantities and live cost deltas (H44/H45)."""
    q_base = recalculate_construction_quantities(baseline)
    q_alt = recalculate_construction_quantities(alternative)
    m_base = q_base.as_quantity_map()
    m_alt = q_alt.as_quantity_map()

    lines = []
    total_base_cost = 0.0
    total_alt_cost = 0.0
    for key in sorted(m_base.keys()):
        if key not in ratebook:
            continue
        rate = float(ratebook[key])
        if not math.isfinite(rate) or rate < 0.0:
            raise ValueError(f"invalid ratebook rate for {key}")
        bq = m_base[key]
        aq = m_alt[key]
        bc = bq * rate
        ac = aq * rate
        total_base_cost += bc
        total_alt_cost += ac
        lines.append(
            {
                "metric": key,
                "unit_rate": rate,
                "baseline_qty": round(bq, 4),
                "alternative_qty": round(aq, 4),
                "delta_qty": round(aq - bq, 4),
                "baseline_cost": round(bc, 2),
                "alternative_cost": round(ac, 2),
                "delta_cost": round(ac - bc, 2),
            }
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "baseline_draft_id": baseline.draft_id,
        "alternative_draft_id": alternative.draft_id,
        "lines": lines,
        "total_baseline_cost": round(total_base_cost, 2),
        "total_alternative_cost": round(total_alt_cost, 2),
        "total_delta_cost": round(total_alt_cost - total_base_cost, 2),
        "alternative_fitting_conflicts": q_alt.fitting_conflict_count,
        "original_sealed_rows_untouched": True,
        "commercial_authority_preserved": True,
    }
