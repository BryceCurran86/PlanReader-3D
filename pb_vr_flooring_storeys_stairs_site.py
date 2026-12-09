"""VR immersive polygon flooring triangulation, multi-finish batching,
multi-storey stacking, inter-storey stair & void generation, and site
driveway/fence layout solver.

Implements AG51-AG55 with zero project-specific rules.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple


Point2D = Tuple[float, float]
Triangle = Tuple[Point2D, Point2D, Point2D]


def _signed_area(ring: Sequence[Point2D]) -> float:
    n = len(ring)
    if n < 3:
        return 0.0
    total = 0.0
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        total += x1 * y2 - x2 * y1
    return 0.5 * total


def _tri_area(a: Point2D, b: Point2D, c: Point2D) -> float:
    return 0.5 * abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))


def _point_in_triangle(p: Point2D, a: Point2D, b: Point2D, c: Point2D) -> bool:
    def _sign(p1: Point2D, p2: Point2D, p3: Point2D) -> float:
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])

    d1 = _sign(p, a, b)
    d2 = _sign(p, b, c)
    d3 = _sign(p, c, a)
    has_neg = (d1 < -1e-9) or (d2 < -1e-9) or (d3 < -1e-9)
    has_pos = (d1 > 1e-9) or (d2 > 1e-9) or (d3 > 1e-9)
    return not (has_neg and has_pos)


def _ear_clip_simple_ccw(ring: Sequence[Point2D]) -> List[Triangle]:
    pts = list(ring)
    if _signed_area(pts) < 0.0:
        pts.reverse()
    triangles: List[Triangle] = []
    guard = 0
    max_iters = max(16, len(pts) * len(pts) * 2)

    while len(pts) > 3 and guard < max_iters:
        guard += 1
        ear_found = False
        n = len(pts)
        for i in range(n):
            a = pts[(i - 1) % n]
            b = pts[i]
            c = pts[(i + 1) % n]
            cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
            if cross <= 1e-9:
                continue
            contains_other = False
            for j in range(n):
                if j in ((i - 1) % n, i, (i + 1) % n):
                    continue
                pj = pts[j]
                if pj in (a, b, c):
                    continue
                if _point_in_triangle(pj, a, b, c):
                    contains_other = True
                    break
            if not contains_other:
                triangles.append((a, b, c))
                pts.pop(i)
                ear_found = True
                break
        if not ear_found:
            break

    if len(pts) == 3:
        triangles.append((pts[0], pts[1], pts[2]))
    return triangles


def _bridge_hole_into_outer(outer: List[Point2D], hole: Sequence[Point2D]) -> List[Point2D]:
    h = list(hole)
    if _signed_area(h) > 0.0:
        h.reverse()  # Holes must be CW when outer is CCW.
    # Find rightmost hole vertex and nearest outer vertex to form a clean bridge.
    h_idx = max(range(len(h)), key=lambda i: (h[i][0], h[i][1]))
    hx, hy = h[h_idx]
    o_idx = min(
        range(len(outer)),
        key=lambda i: (
            (outer[i][0] - hx) ** 2 + (outer[i][1] - hy) ** 2,
            0 if outer[i][0] >= hx else 1,
        ),
    )
    rotated_hole = h[h_idx:] + h[:h_idx]
    return outer[: o_idx + 1] + rotated_hole + [rotated_hole[0], outer[o_idx]] + outer[o_idx + 1 :]


# ---------------------------------------------------------------------------
# AG51: Immersive polygon flooring triangulator
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FloorMeshResult:
    triangles: Tuple[Triangle, ...]
    expected_net_area_m2: float
    triangulated_area_m2: float
    area_conserved: bool
    hole_count: int


def triangulate_immersive_floor_polygon(
    outer_ring: Sequence[Point2D],
    holes: Sequence[Sequence[Point2D]] = (),
    *,
    area_tol_m2: float = 0.02,
) -> FloorMeshResult:
    """Triangulate an arbitrary floor polygon with optional interior holes (e.g. stair voids)."""
    outer = [(float(p[0]), float(p[1])) for p in outer_ring]
    if _signed_area(outer) < 0.0:
        outer.reverse()
    outer_area = abs(_signed_area(outer))

    hole_rings = [[(float(p[0]), float(p[1])) for p in h] for h in holes if len(h) >= 3]
    holes_area = sum(abs(_signed_area(h)) for h in hole_rings)
    expected_net = max(0.0, outer_area - holes_area)

    merged = list(outer)
    # Bridge holes from rightmost to leftmost to avoid crossing previous bridges.
    sorted_holes = sorted(
        hole_rings,
        key=lambda h: max(p[0] for p in h),
        reverse=True,
    )
    for h in sorted_holes:
        merged = _bridge_hole_into_outer(merged, h)

    tris = _ear_clip_simple_ccw(merged)
    tri_area = sum(_tri_area(a, b, c) for a, b, c in tris)
    return FloorMeshResult(
        triangles=tuple(tris),
        expected_net_area_m2=round(expected_net, 4),
        triangulated_area_m2=round(tri_area, 4),
        area_conserved=(abs(tri_area - expected_net) <= area_tol_m2),
        hole_count=len(hole_rings),
    )


# ---------------------------------------------------------------------------
# AG52: Multiple floor finishes batcher
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FloorFinishBatch:
    finish_code: str
    region_ids: Tuple[str, ...]
    total_area_m2: float


@dataclass(frozen=True)
class FloorFinishBatchReport:
    batches: Tuple[FloorFinishBatch, ...]
    overlapping_region_pairs: Tuple[Tuple[str, str], ...]
    total_batched_area_m2: float
    disjoint_ok: bool


def _bbox_of_ring(ring: Sequence[Point2D]) -> Tuple[float, float, float, float]:
    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    return (min(xs), min(ys), max(xs), max(ys))


def _bboxes_strictly_overlap(
    a: Tuple[float, float, float, float],
    b: Tuple[float, float, float, float],
    tol: float = 0.01,
) -> bool:
    return (min(a[2], b[2]) - max(a[0], b[0]) > tol) and (min(a[3], b[3]) - max(a[1], b[1]) > tol)


def batch_floor_finish_regions(
    regions: Sequence[Dict[str, Any]],
) -> FloorFinishBatchReport:
    """Group disjoint room/section floor finish regions into per-finish batches."""
    accepted: List[Dict[str, Any]] = []
    overlaps: List[Tuple[str, str]] = []
    accepted_boxes: List[Tuple[str, Tuple[float, float, float, float]]] = []

    for region in regions:
        rid = str(region.get("id", "region"))
        poly = [(float(p[0]), float(p[1])) for p in region.get("polygon", ())]
        if len(poly) < 3:
            continue
        box = _bbox_of_ring(poly)
        conflict_with: Optional[str] = None
        for prev_id, prev_box in accepted_boxes:
            if _bboxes_strictly_overlap(box, prev_box):
                conflict_with = prev_id
                break
        if conflict_with is not None:
            overlaps.append((conflict_with, rid))
            continue
        accepted_boxes.append((rid, box))
        accepted.append(
            {
                "id": rid,
                "finish_code": str(region.get("finish_code", "UNSPECIFIED")).strip().upper(),
                "area_m2": abs(_signed_area(poly)),
            }
        )

    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for item in accepted:
        grouped.setdefault(item["finish_code"], []).append(item)

    batches = tuple(
        FloorFinishBatch(
            finish_code=code,
            region_ids=tuple(x["id"] for x in items),
            total_area_m2=round(sum(x["area_m2"] for x in items), 4),
        )
        for code, items in sorted(grouped.items())
    )
    total_area = round(sum(b.total_area_m2 for b in batches), 4)
    return FloorFinishBatchReport(
        batches=batches,
        overlapping_region_pairs=tuple(overlaps),
        total_batched_area_m2=total_area,
        disjoint_ok=(len(overlaps) == 0),
    )


# ---------------------------------------------------------------------------
# AG53: Additional storeys stacker
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StoreyElevationLevel:
    storey_index: int
    name: str
    finished_floor_z_m: float
    ceiling_z_m: float
    slab_thickness_m: float
    floor_to_floor_m: float


def stack_building_storeys(
    storeys: Sequence[Dict[str, Any]],
    *,
    base_datum_z_m: float = 0.0,
) -> Tuple[StoreyElevationLevel, ...]:
    """Compute continuous multi-storey elevation datums and inter-storey slabs."""
    levels: List[StoreyElevationLevel] = []
    current_ffl = float(base_datum_z_m)
    for idx, st in enumerate(storeys):
        name = str(st.get("name", f"Level {idx}"))
        clear_h = max(2.1, float(st.get("clear_ceiling_height_m", 2.4)))
        slab_t = max(0.15, float(st.get("inter_storey_slab_m", 0.30)))
        ceil_z = current_ffl + clear_h
        f2f = clear_h + slab_t
        levels.append(
            StoreyElevationLevel(
                storey_index=idx,
                name=name,
                finished_floor_z_m=round(current_ffl, 4),
                ceiling_z_m=round(ceil_z, 4),
                slab_thickness_m=round(slab_t, 4),
                floor_to_floor_m=round(f2f, 4),
            )
        )
        current_ffl += f2f
    return tuple(levels)


# ---------------------------------------------------------------------------
# AG54: Stairs & inter-storey connection generator
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class InterStoreyStairSpec:
    riser_count: int
    riser_height_m: float
    going_depth_m: float
    total_run_m: float
    flight_width_m: float
    ncc_compliant: bool
    upper_slab_void_polygon: Tuple[Point2D, ...]


def build_inter_storey_stair_connection(
    floor_to_floor_m: float,
    *,
    origin_xy: Point2D = (0.0, 0.0),
    flight_width_m: float = 1.0,
    target_riser_m: float = 0.18,
    going_depth_m: float = 0.25,
    landing_clearance_m: float = 0.90,
) -> InterStoreyStairSpec:
    """Generate NCC-compliant stair flight geometry and upper-slab stairwell void cutout."""
    f2f = max(1.0, float(floor_to_floor_m))
    riser_count = max(2, int(round(f2f / target_riser_m)))
    riser_h = f2f / riser_count
    # NCC residential bounds: riser 115-190mm, going 240-355mm, 2R+G in [550, 700]mm
    ncc_2r_g = (2.0 * riser_h + going_depth_m) * 1000.0
    ncc_ok = (
        0.115 <= riser_h <= 0.190
        and 0.240 <= going_depth_m <= 0.355
        and 550.0 <= ncc_2r_g <= 700.0
        and flight_width_m >= 0.85
    )
    total_run = (riser_count - 1) * going_depth_m
    ox, oy = float(origin_xy[0]), float(origin_xy[1])
    void_len = total_run + landing_clearance_m
    void_poly = (
        (round(ox, 4), round(oy, 4)),
        (round(ox + void_len, 4), round(oy, 4)),
        (round(ox + void_len, 4), round(oy + flight_width_m, 4)),
        (round(ox, 4), round(oy + flight_width_m, 4)),
    )
    return InterStoreyStairSpec(
        riser_count=riser_count,
        riser_height_m=round(riser_h, 4),
        going_depth_m=round(going_depth_m, 4),
        total_run_m=round(total_run, 4),
        flight_width_m=round(flight_width_m, 4),
        ncc_compliant=ncc_ok,
        upper_slab_void_polygon=void_poly,
    )


# ---------------------------------------------------------------------------
# AG55: Driveway & fence positioning solver
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SiteDrivewayFenceLayout:
    driveway_polygon: Tuple[Point2D, ...]
    driveway_area_m2: float
    fence_segments: Tuple[Tuple[Point2D, Point2D], ...]
    total_fence_length_m: float
    setbacks_compliant: bool


def solve_driveway_and_fence_layout(
    site_width_m: float,
    site_depth_m: float,
    *,
    driveway_x_start_m: float,
    driveway_width_m: float,
    front_setback_m: float,
    min_side_clearance_m: float = 0.5,
) -> SiteDrivewayFenceLayout:
    """Compute site driveway apron polygon and perimeter fence excluding driveway crossing."""
    sw = max(1.0, float(site_width_m))
    sd = max(1.0, float(site_depth_m))
    dx0 = float(driveway_x_start_m)
    dx1 = dx0 + float(driveway_width_m)
    fs = max(1.0, float(front_setback_m))

    setbacks_ok = (
        dx0 >= min_side_clearance_m
        and dx1 <= sw - min_side_clearance_m
        and fs <= sd
    )

    driveway_poly = (
        (round(dx0, 4), 0.0),
        (round(dx1, 4), 0.0),
        (round(dx1, 4), round(fs, 4)),
        (round(dx0, 4), round(fs, 4)),
    )
    driveway_area = abs(_signed_area(driveway_poly))

    # Perimeter fence on left, rear, right, plus front segments on either side of driveway.
    fence: List[Tuple[Point2D, Point2D]] = [
        ((0.0, 0.0), (0.0, sd)),
        ((0.0, sd), (sw, sd)),
        ((sw, sd), (sw, 0.0)),
    ]
    if dx0 > 0.05:
        fence.append(((0.0, 0.0), (round(dx0, 4), 0.0)))
    if sw - dx1 > 0.05:
        fence.append(((round(dx1, 4), 0.0), (sw, 0.0)))

    total_fence = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in fence)
    return SiteDrivewayFenceLayout(
        driveway_polygon=driveway_poly,
        driveway_area_m2=round(driveway_area, 4),
        fence_segments=tuple(fence),
        total_fence_length_m=round(total_fence, 4),
        setbacks_compliant=setbacks_ok,
    )
