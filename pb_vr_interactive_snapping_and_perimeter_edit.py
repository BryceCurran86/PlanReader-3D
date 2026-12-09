"""VR interactive magnetic snapping, closed-shell wall/floor/ceiling junction gap
closure, diamond marker selection priority, live resize dimension formatting,
and perimeter corner add/remove editing.

Implements AG46-AG50 with zero project-specific rules.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple


Point2D = Tuple[float, float]


def _dist(a: Point2D, b: Point2D) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _project_point_to_segment(pt: Point2D, a: Point2D, b: Point2D) -> Tuple[Point2D, float]:
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 <= 1e-12:
        return a, _dist(pt, a)
    t = max(0.0, min(1.0, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / l2))
    proj = (a[0] + t * dx, a[1] + t * dy)
    return proj, _dist(pt, proj)


def _segments_properly_intersect(a1: Point2D, a2: Point2D, b1: Point2D, b2: Point2D) -> bool:
    def _orient(p: Point2D, q: Point2D, r: Point2D) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    # Shared endpoints do not count as self-intersection for polygon edges.
    if min(_dist(a1, b1), _dist(a1, b2), _dist(a2, b1), _dist(a2, b2)) <= 1e-6:
        return False

    o1 = _orient(a1, a2, b1)
    o2 = _orient(a1, a2, b2)
    o3 = _orient(b1, b2, a1)
    o4 = _orient(b1, b2, a2)
    return (o1 * o2 < -1e-9) and (o3 * o4 < -1e-9)


def _polygon_has_self_intersection(verts: Sequence[Point2D]) -> bool:
    n = len(verts)
    if n < 4:
        return False
    edges = [(verts[i], verts[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if _segments_properly_intersect(edges[i][0], edges[i][1], edges[j][0], edges[j][1]):
                return True
    return False


# ---------------------------------------------------------------------------
# AG46: Deterministic magnetic snapping solver
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MagneticSnapResult:
    snapped_point: Point2D
    snap_mode: str  # endpoint | wall_face | axis_align | grid | none
    target_id: Optional[str]
    distance_m: float


def solve_magnetic_snap(
    cursor: Point2D,
    *,
    anchor: Optional[Point2D] = None,
    endpoints: Sequence[Dict[str, Any]] = (),
    wall_segments: Sequence[Dict[str, Any]] = (),
    endpoint_radius_m: float = 0.15,
    wall_face_radius_m: float = 0.12,
    axis_tol_m: float = 0.10,
    grid_step_m: float = 0.05,
) -> MagneticSnapResult:
    """Resolve magnetic snap with strict priority: endpoint > wall_face > axis_align > grid."""
    # 1. Endpoint snap (highest priority)
    best_ep: Optional[Tuple[float, Point2D, str]] = None
    for ep in endpoints:
        pt = (float(ep["point"][0]), float(ep["point"][1]))
        d = _dist(cursor, pt)
        if d <= endpoint_radius_m and (best_ep is None or d < best_ep[0]):
            best_ep = (d, pt, str(ep.get("id", "ep")))
    if best_ep is not None:
        return MagneticSnapResult(
            snapped_point=(round(best_ep[1][0], 4), round(best_ep[1][1], 4)),
            snap_mode="endpoint",
            target_id=best_ep[2],
            distance_m=round(best_ep[0], 4),
        )

    # 2. Wall-face perpendicular projection snap
    best_seg: Optional[Tuple[float, Point2D, str]] = None
    for seg in wall_segments:
        a = (float(seg["start"][0]), float(seg["start"][1]))
        b = (float(seg["end"][0]), float(seg["end"][1]))
        proj, d = _project_point_to_segment(cursor, a, b)
        if d <= wall_face_radius_m and (best_seg is None or d < best_seg[0]):
            best_seg = (d, proj, str(seg.get("id", "wall")))
    if best_seg is not None:
        return MagneticSnapResult(
            snapped_point=(round(best_seg[1][0], 4), round(best_seg[1][1], 4)),
            snap_mode="wall_face",
            target_id=best_seg[2],
            distance_m=round(best_seg[0], 4),
        )

    # 3. Axis-align snap relative to anchor
    if anchor is not None:
        dx = abs(cursor[0] - anchor[0])
        dy = abs(cursor[1] - anchor[1])
        if dx <= axis_tol_m and dx <= dy:
            snapped = (round(anchor[0], 4), round(cursor[1], 4))
            return MagneticSnapResult(
                snapped_point=snapped,
                snap_mode="axis_align",
                target_id="axis_y",
                distance_m=round(dx, 4),
            )
        if dy <= axis_tol_m and dy < dx:
            snapped = (round(cursor[0], 4), round(anchor[1], 4))
            return MagneticSnapResult(
                snapped_point=snapped,
                snap_mode="axis_align",
                target_id="axis_x",
                distance_m=round(dy, 4),
            )

    # 4. Grid snap
    if grid_step_m > 0.0:
        gx = round(cursor[0] / grid_step_m) * grid_step_m
        gy = round(cursor[1] / grid_step_m) * grid_step_m
        snapped = (round(gx, 4), round(gy, 4))
        return MagneticSnapResult(
            snapped_point=snapped,
            snap_mode="grid",
            target_id=f"grid_{int(round(grid_step_m * 1000))}mm",
            distance_m=round(_dist(cursor, snapped), 4),
        )

    return MagneticSnapResult(
        snapped_point=(round(cursor[0], 4), round(cursor[1], 4)),
        snap_mode="none",
        target_id=None,
        distance_m=0.0,
    )


# ---------------------------------------------------------------------------
# AG47: Wall / floor / ceiling closed-shell junction gap detector & closer
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class JunctionClosureReport:
    closed_walls: Tuple[Dict[str, Any], ...]
    corner_gaps_closed: int
    floor_gaps_closed: int
    ceiling_gaps_closed: int
    max_residual_gap_m: float
    watertight: bool


def close_wall_floor_ceiling_junction_gaps(
    walls: Sequence[Dict[str, Any]],
    *,
    floor_elevation_m: float = 0.0,
    ceiling_elevation_m: float = 2.4,
    corner_snap_tol_m: float = 0.05,
    vertical_tol_m: float = 0.002,
) -> JunctionClosureReport:
    """Close hairline corner, floor-base, and ceiling-top gaps across wall assemblies."""
    mutable = [
        {
            **w,
            "start": [float(w["start"][0]), float(w["start"][1])],
            "end": [float(w["end"][0]), float(w["end"][1])],
            "base_z_m": float(w.get("base_z_m", floor_elevation_m)),
            "top_z_m": float(w.get("top_z_m", ceiling_elevation_m)),
        }
        for w in walls
    ]

    # Snap near-coincident endpoints into shared corner nodes.
    corner_gaps_closed = 0
    nodes: List[List[float]] = []
    for w in mutable:
        for key in ("start", "end"):
            pt = (w[key][0], w[key][1])
            matched_idx: Optional[int] = None
            for idx, node in enumerate(nodes):
                if _dist(pt, (node[0], node[1])) <= corner_snap_tol_m:
                    matched_idx = idx
                    break
            if matched_idx is None:
                nodes.append([pt[0], pt[1]])
            else:
                target = nodes[matched_idx]
                if _dist(pt, (target[0], target[1])) > 1e-6:
                    w[key] = [round(target[0], 4), round(target[1], 4)]
                    corner_gaps_closed += 1

    # Snap T-junction endpoints onto nearby wall segments.
    for i, w in enumerate(mutable):
        for key in ("start", "end"):
            pt = (w[key][0], w[key][1])
            for j, other in enumerate(mutable):
                if i == j:
                    continue
                proj, d = _project_point_to_segment(
                    pt,
                    (other["start"][0], other["start"][1]),
                    (other["end"][0], other["end"][1]),
                )
                if 1e-6 < d <= corner_snap_tol_m:
                    w[key] = [round(proj[0], 4), round(proj[1], 4)]
                    corner_gaps_closed += 1
                    break

    # Close vertical floor-base and ceiling-top gaps.
    floor_gaps_closed = 0
    ceiling_gaps_closed = 0
    max_residual = 0.0
    for w in mutable:
        if abs(w["base_z_m"] - floor_elevation_m) > vertical_tol_m:
            w["base_z_m"] = floor_elevation_m
            floor_gaps_closed += 1
        if abs(w["top_z_m"] - ceiling_elevation_m) > vertical_tol_m:
            w["top_z_m"] = ceiling_elevation_m
            ceiling_gaps_closed += 1
        max_residual = max(
            max_residual,
            abs(w["base_z_m"] - floor_elevation_m),
            abs(w["top_z_m"] - ceiling_elevation_m),
        )

    final_walls = tuple(
        {
            **w,
            "start": (round(w["start"][0], 4), round(w["start"][1], 4)),
            "end": (round(w["end"][0], 4), round(w["end"][1], 4)),
        }
        for w in mutable
    )
    return JunctionClosureReport(
        closed_walls=final_walls,
        corner_gaps_closed=corner_gaps_closed,
        floor_gaps_closed=floor_gaps_closed,
        ceiling_gaps_closed=ceiling_gaps_closed,
        max_residual_gap_m=round(max_residual, 6),
        watertight=(max_residual <= vertical_tol_m),
    )


# ---------------------------------------------------------------------------
# AG48: Diamond marker selection priority resolver
# ---------------------------------------------------------------------------


_ENTITY_PRIORITY = {
    "diamond_marker": 0,
    "corner_handle": 1,
    "opening": 2,
    "wall": 3,
    "furniture": 4,
    "floor": 5,
    "ceiling": 6,
}


@dataclass(frozen=True)
class PickSelectionResult:
    selected_id: Optional[str]
    entity_type: Optional[str]
    ray_distance_m: Optional[float]
    prioritized_over: Tuple[str, ...]


def resolve_diamond_marker_selection(
    hits: Sequence[Dict[str, Any]],
    *,
    marker_pick_radius_m: float = 0.18,
) -> PickSelectionResult:
    """Resolve raycast pick hits, prioritizing diamond edit markers over scene geometry."""
    eligible: List[Dict[str, Any]] = []
    for hit in hits:
        etype = str(hit.get("entity_type", "wall")).strip().lower()
        screen_offset = float(hit.get("radial_offset_m", 0.0))
        if etype == "diamond_marker" and screen_offset > marker_pick_radius_m:
            continue
        eligible.append(hit)

    if not eligible:
        return PickSelectionResult(
            selected_id=None,
            entity_type=None,
            ray_distance_m=None,
            prioritized_over=(),
        )

    ranked = sorted(
        eligible,
        key=lambda h: (
            _ENTITY_PRIORITY.get(str(h.get("entity_type", "wall")).strip().lower(), 99),
            float(h.get("ray_distance_m", float("inf"))),
            str(h.get("id", "")),
        ),
    )
    winner = ranked[0]
    beaten = tuple(str(h.get("id", "")) for h in ranked[1:])
    return PickSelectionResult(
        selected_id=str(winner.get("id", "")),
        entity_type=str(winner.get("entity_type", "")).strip().lower(),
        ray_distance_m=round(float(winner.get("ray_distance_m", 0.0)), 4),
        prioritized_over=beaten,
    )


# ---------------------------------------------------------------------------
# AG49: Live resize dimension formatter & incremental delta calculator
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LiveResizeReadout:
    width_m: float
    length_m: float
    area_m2: float
    delta_width_mm: int
    delta_length_mm: int
    delta_area_m2: float
    label: str


def format_live_resize_dimensions(
    original_width_m: float,
    original_length_m: float,
    current_width_m: float,
    current_length_m: float,
) -> LiveResizeReadout:
    """Compute lightweight live metric readout and delta for VR drag resizing."""
    w0 = max(0.0, float(original_width_m))
    l0 = max(0.0, float(original_length_m))
    w1 = max(0.0, float(current_width_m))
    l1 = max(0.0, float(current_length_m))
    a0 = w0 * l0
    a1 = w1 * l1
    dw_mm = int(round((w1 - w0) * 1000.0))
    dl_mm = int(round((l1 - l0) * 1000.0))
    da = round(a1 - a0, 3)
    label = f"{int(round(w1 * 1000))}mm x {int(round(l1 * 1000))}mm ({a1:.2f} m2, {da:+.2f} m2)"
    return LiveResizeReadout(
        width_m=round(w1, 4),
        length_m=round(l1, 4),
        area_m2=round(a1, 3),
        delta_width_mm=dw_mm,
        delta_length_mm=dl_mm,
        delta_area_m2=da,
        label=label,
    )


# ---------------------------------------------------------------------------
# AG50: Perimeter corner add / remove with self-intersection guard
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PerimeterEditResult:
    accepted: bool
    vertices: Tuple[Point2D, ...]
    wall_segments: Tuple[Tuple[Point2D, Point2D], ...]
    reason: str


def _perimeter_segments(verts: Sequence[Point2D]) -> Tuple[Tuple[Point2D, Point2D], ...]:
    n = len(verts)
    return tuple((verts[i], verts[(i + 1) % n]) for i in range(n))


def insert_perimeter_corner(
    vertices: Sequence[Point2D],
    edge_index: int,
    new_point: Point2D,
    *,
    min_edge_length_m: float = 0.10,
) -> PerimeterEditResult:
    """Insert a new corner vertex along ``edge_index`` if it preserves a simple polygon."""
    pts = [(float(p[0]), float(p[1])) for p in vertices]
    n = len(pts)
    if n < 3 or not (0 <= edge_index < n):
        return PerimeterEditResult(
            accepted=False,
            vertices=tuple(pts),
            wall_segments=_perimeter_segments(pts) if n >= 3 else (),
            reason="invalid_edge_index",
        )
    a = pts[edge_index]
    b = pts[(edge_index + 1) % n]
    cand = (round(float(new_point[0]), 4), round(float(new_point[1]), 4))
    if _dist(a, cand) < min_edge_length_m or _dist(cand, b) < min_edge_length_m:
        return PerimeterEditResult(
            accepted=False,
            vertices=tuple(pts),
            wall_segments=_perimeter_segments(pts),
            reason="edge_too_short",
        )
    updated = pts[: edge_index + 1] + [cand] + pts[edge_index + 1 :]
    if _polygon_has_self_intersection(updated):
        return PerimeterEditResult(
            accepted=False,
            vertices=tuple(pts),
            wall_segments=_perimeter_segments(pts),
            reason="self_intersection_rejected",
        )
    return PerimeterEditResult(
        accepted=True,
        vertices=tuple(updated),
        wall_segments=_perimeter_segments(updated),
        reason="corner_inserted",
    )


def remove_perimeter_corner(
    vertices: Sequence[Point2D],
    vertex_index: int,
) -> PerimeterEditResult:
    """Remove a corner vertex if at least 3 vertices remain and no self-intersection occurs."""
    pts = [(float(p[0]), float(p[1])) for p in vertices]
    n = len(pts)
    if n <= 3:
        return PerimeterEditResult(
            accepted=False,
            vertices=tuple(pts),
            wall_segments=_perimeter_segments(pts) if n >= 3 else (),
            reason="minimum_polygon_vertices_reached",
        )
    if not (0 <= vertex_index < n):
        return PerimeterEditResult(
            accepted=False,
            vertices=tuple(pts),
            wall_segments=_perimeter_segments(pts),
            reason="invalid_vertex_index",
        )
    updated = pts[:vertex_index] + pts[vertex_index + 1 :]
    if _polygon_has_self_intersection(updated):
        return PerimeterEditResult(
            accepted=False,
            vertices=tuple(pts),
            wall_segments=_perimeter_segments(pts),
            reason="self_intersection_rejected",
        )
    return PerimeterEditResult(
        accepted=True,
        vertices=tuple(updated),
        wall_segments=_perimeter_segments(updated),
        reason="corner_removed",
    )
