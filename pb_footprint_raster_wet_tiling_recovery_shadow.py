"""Shadow-mode external footprint raster closure and wet-area tiling quantity recovery.

Covers Batch D shadow contracts:
- Task 13: External footprint closure using corroborated raster edge bridges across vector gaps
- Task 16: Wet-area tiling boundaries (floor + wall runs, splashbacks, shower walls) and exact
  opening-deducted tiling quantities

Strict shadow-only contract:
- ``diagnostic_only=True`` and ``commercial_projection_allowed=False`` on every output.
- Never mutates inputs, never uses project names/filenames/expected BOQ values, and
  fails closed (``ABSTAINED`` or ``CONFLICT``) on unanchored/weak raster bridges,
  branching/unclosed footprints, invalid polygons, or over-deducted wall tiling runs.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "planreader.footprint_raster_wet_tiling_recovery_shadow.v1"
_EPS = 1e-4

Point = tuple[float, float]


@dataclass(frozen=True)
class FootprintViewScope:
    """Immutable document/revision/page/viewport provenance scope."""

    document_id: str
    revision_id: str
    source_sha256: str
    page_id: str
    viewport_id: str

    def __post_init__(self) -> None:
        for name in ("document_id", "revision_id", "page_id", "viewport_id"):
            val = getattr(self, name)
            if not isinstance(val, str) or not val.strip():
                raise ValueError(f"{name} must be a non-empty string")
        sha = self.source_sha256
        if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha.lower()):
            raise ValueError("source_sha256 must be a 64-character lowercase hex digest")


def _valid_point(pt: Point) -> Point | None:
    if not isinstance(pt, (tuple, list)) or len(pt) != 2:
        return None
    x, y = pt[0], pt[1]
    if isinstance(x, bool) or isinstance(y, bool) or not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
        return None
    fx, fy = float(x), float(y)
    if not (math.isfinite(fx) and math.isfinite(fy)):
        return None
    return (fx, fy)


def _pos_float(val: object) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    f = float(val)
    return f if math.isfinite(f) and f > 1e-9 else None


def _has_provenance(ids: Sequence[str]) -> bool:
    return bool(ids) and all(isinstance(s, str) and bool(s.strip()) for s in ids)


def _valid_sha256(val: object) -> bool:
    return isinstance(val, str) and len(val) == 64 and all(c in "0123456789abcdef" for c in val.lower())


def _snap(p: Point) -> tuple[int, int]:
    return (round(p[0] / _EPS), round(p[1] / _EPS))


def _dist(a: Point, b: Point) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _signed_area(poly: Sequence[Point]) -> float:
    n = len(poly)
    if n < 3:
        return 0.0
    total = 0.0
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        total += x1 * y2 - x2 * y1
    return 0.5 * total


def _perimeter(poly: Sequence[Point]) -> float:
    n = len(poly)
    return sum(_dist(poly[i], poly[(i + 1) % n]) for i in range(n))


def _segments_intersect_or_overlap(a: Point, b: Point, c: Point, d: Point) -> bool:
    rx, ry = b[0] - a[0], b[1] - a[1]
    sx, sy = d[0] - c[0], d[1] - c[1]
    denom = rx * sy - ry * sx
    cax, cay = c[0] - a[0], c[1] - a[1]
    if abs(denom) <= _EPS:
        if abs(cax * ry - cay * rx) > _EPS:
            return False
        rr = rx * rx + ry * ry
        if rr <= _EPS * _EPS:
            return False
        t0 = (cax * rx + cay * ry) / rr
        t1 = ((d[0] - a[0]) * rx + (d[1] - a[1]) * ry) / rr
        lo, hi = (t0, t1) if t0 <= t1 else (t1, t0)
        return min(hi, 1.0) - max(lo, 0.0) > _EPS
    t = (cax * sy - cay * sx) / denom
    u = (cax * ry - cay * rx) / denom
    return (_EPS < t < 1.0 - _EPS) and (_EPS < u < 1.0 - _EPS)


def _is_simple_polygon(poly: Sequence[Point]) -> bool:
    n = len(poly)
    if n < 3:
        return False
    for i in range(n):
        if _dist(poly[i], poly[(i + 1) % n]) <= _EPS:
            return False
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue
            if _segments_intersect_or_overlap(poly[i], poly[(i + 1) % n], poly[j], poly[(j + 1) % n]):
                return False
    return abs(_signed_area(poly)) > _EPS


def _canonicalize_ccw_ring(poly: Sequence[Point]) -> tuple[Point, ...]:
    """Simplify collinear vertices and rotate CCW ring to lexicographically smallest vertex."""
    pts = list(poly)
    changed = True
    while changed and len(pts) >= 3:
        changed = False
        out: list[Point] = []
        n = len(pts)
        for i in range(n):
            prev_p = pts[(i - 1) % n]
            curr_p = pts[i]
            next_p = pts[(i + 1) % n]
            v1x, v1y = curr_p[0] - prev_p[0], curr_p[1] - prev_p[1]
            v2x, v2y = next_p[0] - curr_p[0], next_p[1] - curr_p[1]
            l1, l2 = math.hypot(v1x, v1y), math.hypot(v2x, v2y)
            if l1 <= _EPS or l2 <= _EPS:
                changed = True
                continue
            cross_n = abs(v1x * v2y - v1y * v2x) / (l1 * l2)
            dot_n = (v1x * v2x + v1y * v2y) / (l1 * l2)
            if cross_n <= 1e-6 and dot_n > 0.0:
                changed = True
                continue
            out.append(curr_p)
        pts = out
    if len(pts) < 3:
        return ()
    if _signed_area(pts) < 0.0:
        pts.reverse()
    min_idx = min(range(len(pts)), key=lambda idx: (_snap(pts[idx]), idx))
    rotated = pts[min_idx:] + pts[:min_idx]
    return tuple((round(p[0], 6), round(p[1], 6)) for p in rotated)


# ---------------------------------------------------------------------------
# Task 13: External footprint closure using raster evidence
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ExternalWallVectorSegment:
    """One vector external wall segment on the floor plan."""

    segment_id: str
    start_pt: Point
    end_pt: Point
    source_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class RasterEdgeBridgeEvidence:
    """One raster-detected wall edge bridge closing a vector gap in the external envelope."""

    bridge_id: str
    start_pt: Point
    end_pt: Point
    render_dpi: int
    render_sha256: str
    edge_support_ratio: float
    mean_contrast: float
    source_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class ExternalFootprintClosureShadow:
    """Shadow result for Task 13 external footprint closure using raster evidence."""

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    scope: FootprintViewScope
    candidate_id: str | None = None
    footprint_polygon_pdf_pts: tuple[Point, ...] = ()
    perimeter_pt: float | None = None
    area_pt2: float | None = None
    perimeter_m: float | None = None
    area_m2: float | None = None
    vector_segment_ids: tuple[str, ...] = ()
    raster_bridge_ids: tuple[str, ...] = ()
    render_sha256s: tuple[str, ...] = ()
    diagnostic_only: bool = True
    commercial_projection_allowed: bool = False
    schema_version: str = SCHEMA_VERSION


def close_external_footprint_with_raster_evidence_shadow(
    *,
    scope: FootprintViewScope,
    vector_segments: Sequence[ExternalWallVectorSegment],
    raster_bridges: Sequence[RasterEdgeBridgeEvidence] = (),
    min_render_dpi: int = 150,
    min_edge_support_ratio: float = 0.80,
    min_contrast: float = 0.35,
    firm_scale_pt_per_m: float | None = None,
) -> ExternalFootprintClosureShadow:
    """Close an external building footprint by bridging vector gaps with corroborated raster edges (Task 13)."""
    scale: float | None = None
    if firm_scale_pt_per_m is not None:
        scale = _pos_float(firm_scale_pt_per_m)
        if scale is None:
            return ExternalFootprintClosureShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("invalid_firm_scale",),
                scope=scope,
            )

    if not vector_segments:
        return ExternalFootprintClosureShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("missing_external_vector_segments",),
            scope=scope,
        )

    # Validate vector segments and count endpoint degrees.
    nodes: dict[tuple[int, int], Point] = {}
    vec_degree: dict[tuple[int, int], int] = {}
    edges: list[tuple[tuple[int, int], tuple[int, int], str]] = []
    seen_ids: set[str] = set()
    vec_ids: list[str] = []

    for seg in sorted(vector_segments, key=lambda s: s.segment_id):
        sid = seg.segment_id.strip()
        p0, p1 = _valid_point(seg.start_pt), _valid_point(seg.end_pt)
        if not sid or sid in seen_ids or p0 is None or p1 is None or _dist(p0, p1) <= _EPS or not _has_provenance(seg.source_evidence_ids):
            return ExternalFootprintClosureShadow(
                status=EvidenceResolutionStatus.CONFLICT if sid in seen_ids else EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("duplicate_or_invalid_external_vector_segment",),
                scope=scope,
            )
        seen_ids.add(sid)
        k0, k1 = _snap(p0), _snap(p1)
        if k0 == k1:
            return ExternalFootprintClosureShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("degenerate_external_vector_segment",),
                scope=scope,
            )
        nodes.setdefault(k0, p0)
        nodes.setdefault(k1, p1)
        vec_degree[k0] = vec_degree.get(k0, 0) + 1
        vec_degree[k1] = vec_degree.get(k1, 0) + 1
        edges.append((k0, k1, sid))
        vec_ids.append(sid)

    # Validate raster bridges and require anchoring to open (degree-1) vector endpoints.
    bridge_ids: list[str] = []
    render_shas: set[str] = set()
    seen_bridge_ids: set[str] = set()
    for br in sorted(raster_bridges, key=lambda b: b.bridge_id):
        bid = br.bridge_id.strip()
        p0, p1 = _valid_point(br.start_pt), _valid_point(br.end_pt)
        if (
            not bid
            or bid in seen_bridge_ids
            or p0 is None
            or p1 is None
            or _dist(p0, p1) <= _EPS
            or not _valid_sha256(br.render_sha256)
            or not _has_provenance(br.source_evidence_ids)
        ):
            return ExternalFootprintClosureShadow(
                status=EvidenceResolutionStatus.CONFLICT if bid in seen_bridge_ids else EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("duplicate_or_invalid_raster_bridge",),
                scope=scope,
            )
        seen_bridge_ids.add(bid)
        if (
            isinstance(br.render_dpi, bool)
            or not isinstance(br.render_dpi, int)
            or br.render_dpi < min_render_dpi
            or not math.isfinite(br.edge_support_ratio)
            or br.edge_support_ratio < min_edge_support_ratio
            or br.edge_support_ratio > 1.0
            or not math.isfinite(br.mean_contrast)
            or br.mean_contrast < min_contrast
            or br.mean_contrast > 1.0
        ):
            return ExternalFootprintClosureShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("insufficient_raster_bridge_evidence",),
                scope=scope,
            )
        k0, k1 = _snap(p0), _snap(p1)
        if vec_degree.get(k0, 0) != 1 or vec_degree.get(k1, 0) != 1:
            return ExternalFootprintClosureShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("raster_bridge_not_anchored_to_vector_gap",),
                scope=scope,
            )
        edges.append((k0, k1, bid))
        bridge_ids.append(bid)
        render_shas.add(br.render_sha256.lower())

    # Build adjacency and verify single closed 2-regular cycle.
    adj: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for k0, k1, _eid in edges:
        adj.setdefault(k0, []).append(k1)
        adj.setdefault(k1, []).append(k0)

    if any(len(nbrs) < 2 for nbrs in adj.values()):
        return ExternalFootprintClosureShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("external_footprint_unclosed_gap",),
            scope=scope,
        )
    if any(len(nbrs) > 2 for nbrs in adj.values()):
        return ExternalFootprintClosureShadow(
            status=EvidenceResolutionStatus.CONFLICT,
            reason_codes=("ambiguous_or_branching_external_footprint",),
            scope=scope,
        )

    # Walk the single cycle starting at lexicographically smallest node.
    start_key = min(adj.keys())
    ring_keys: list[tuple[int, int]] = [start_key]
    prev_key = start_key
    curr_key = min(adj[start_key])
    while curr_key != start_key:
        ring_keys.append(curr_key)
        nbrs = adj[curr_key]
        nxt = nbrs[0] if nbrs[0] != prev_key else nbrs[1]
        prev_key, curr_key = curr_key, nxt
        if len(ring_keys) > len(adj) + 1:
            return ExternalFootprintClosureShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("ambiguous_or_branching_external_footprint",),
                scope=scope,
            )

    if len(ring_keys) != len(adj):
        return ExternalFootprintClosureShadow(
            status=EvidenceResolutionStatus.CONFLICT,
            reason_codes=("disconnected_multiple_external_footprint_loops",),
            scope=scope,
        )

    raw_poly = [nodes[k] for k in ring_keys]
    canon = _canonicalize_ccw_ring(raw_poly)
    if not canon or not _is_simple_polygon(canon):
        return ExternalFootprintClosureShadow(
            status=EvidenceResolutionStatus.CONFLICT,
            reason_codes=("self_intersecting_external_footprint",),
            scope=scope,
        )

    perim_pt = round(_perimeter(canon), 6)
    area_pt2 = round(abs(_signed_area(canon)), 6)
    perim_m = round(perim_pt / scale, 6) if scale is not None else None
    area_m2 = round(area_pt2 / (scale * scale), 6) if scale is not None else None

    cid = stable_contract_id(
        "ext_footprint_closure_shadow",
        {
            "document_id": scope.document_id,
            "revision_id": scope.revision_id,
            "page_id": scope.page_id,
            "vector_segment_ids": vec_ids,
            "raster_bridge_ids": bridge_ids,
            "area_pt2": f"{area_pt2:.4f}",
        },
    )
    return ExternalFootprintClosureShadow(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=(),
        scope=scope,
        candidate_id=cid,
        footprint_polygon_pdf_pts=canon,
        perimeter_pt=perim_pt,
        area_pt2=area_pt2,
        perimeter_m=perim_m,
        area_m2=area_m2,
        vector_segment_ids=tuple(vec_ids),
        raster_bridge_ids=tuple(bridge_ids),
        render_sha256s=tuple(sorted(render_shas)),
    )


# ---------------------------------------------------------------------------
# Task 16: Wet-area tiling boundaries and quantities
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WetWallTilingRunEvidence:
    """One tiled wall run inside a wet area (shower wall, splashback, full-height, skirting)."""

    run_id: str
    wall_face_id: str
    run_length_m: float
    tiling_height_m: float
    tile_zone_role: str  # "full_height" | "shower_enclosure" | "splashback" | "skirting"
    source_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class WetWallOpeningDeductionEvidence:
    """Opening deduction (door/window/niche) within a tiled wet-area wall run."""

    deduction_id: str
    run_id: str
    opening_width_m: float
    opening_height_m: float
    source_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class WetRoomTilingSpec:
    """Source-backed floor polygon and wall tiling runs for one wet room."""

    room_id: str
    room_label: str
    floor_tile_polygon_pdf_pts: tuple[Point, ...]
    wall_tiling_runs: tuple[WetWallTilingRunEvidence, ...]
    opening_deductions: tuple[WetWallOpeningDeductionEvidence, ...]
    source_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class WetRoomTilingQuantityShadow:
    """Recovered floor and wall tiling quantities for one wet room."""

    room_record_id: str
    room_id: str
    room_label: str
    floor_tiling_area_m2: float
    floor_perimeter_m: float
    gross_wall_tiling_m2: float
    wall_opening_deduction_m2: float
    net_wall_tiling_m2: float
    wall_run_ids: tuple[str, ...]


@dataclass(frozen=True)
class WetAreaTilingRecoveryShadow:
    """Shadow result for Task 16 wet-area tiling boundaries and quantities."""

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    scope: FootprintViewScope
    candidate_id: str | None = None
    rooms: tuple[WetRoomTilingQuantityShadow, ...] = ()
    total_floor_tiling_m2: float | None = None
    total_gross_wall_tiling_m2: float | None = None
    total_wall_deduction_m2: float | None = None
    total_net_wall_tiling_m2: float | None = None
    diagnostic_only: bool = True
    commercial_projection_allowed: bool = False
    schema_version: str = SCHEMA_VERSION


_VALID_TILE_ROLES = frozenset({"full_height", "shower_enclosure", "splashback", "skirting"})


def recover_wet_area_tiling_quantities_shadow(
    *,
    scope: FootprintViewScope,
    wet_rooms: Sequence[WetRoomTilingSpec],
    firm_scale_pt_per_m: float,
) -> WetAreaTilingRecoveryShadow:
    """Recover wet-area floor and net wall tiling quantities with exact conservation (Task 16)."""
    scale = _pos_float(firm_scale_pt_per_m)
    if scale is None:
        return WetAreaTilingRecoveryShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("invalid_firm_scale",),
            scope=scope,
        )
    if not wet_rooms:
        return WetAreaTilingRecoveryShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("missing_wet_room_tiling_specs",),
            scope=scope,
        )

    room_records: list[WetRoomTilingQuantityShadow] = []
    seen_rooms: set[str] = set()

    for room in sorted(wet_rooms, key=lambda r: r.room_id):
        rid = room.room_id.strip()
        if not rid or rid in seen_rooms or not _has_provenance(room.source_evidence_ids):
            return WetAreaTilingRecoveryShadow(
                status=EvidenceResolutionStatus.CONFLICT if rid in seen_rooms else EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("duplicate_or_invalid_wet_room_spec",),
                scope=scope,
            )
        seen_rooms.add(rid)

        raw_pts = [_valid_point(p) for p in room.floor_tile_polygon_pdf_pts]
        if any(p is None for p in raw_pts):
            return WetAreaTilingRecoveryShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("invalid_wet_floor_polygon_point",),
                scope=scope,
            )
        canon = _canonicalize_ccw_ring(raw_pts)  # type: ignore[arg-type]
        if not canon or not _is_simple_polygon(canon):
            return WetAreaTilingRecoveryShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("non_simple_wet_floor_tiling_polygon",),
                scope=scope,
            )

        floor_area_m2 = round(abs(_signed_area(canon)) / (scale * scale), 6)
        floor_perim_m = round(_perimeter(canon) / scale, 6)

        run_map: dict[str, tuple[WetWallTilingRunEvidence, float]] = {}
        for run in sorted(room.wall_tiling_runs, key=lambda r: r.run_id):
            run_id = run.run_id.strip()
            rlen = _pos_float(run.run_length_m)
            rht = _pos_float(run.tiling_height_m)
            if (
                not run_id
                or run_id in run_map
                or not run.wall_face_id.strip()
                or rlen is None
                or rht is None
                or run.tile_zone_role not in _VALID_TILE_ROLES
                or not _has_provenance(run.source_evidence_ids)
            ):
                return WetAreaTilingRecoveryShadow(
                    status=EvidenceResolutionStatus.CONFLICT if run_id in run_map else EvidenceResolutionStatus.ABSTAINED,
                    reason_codes=("duplicate_or_invalid_wet_wall_tiling_run",),
                    scope=scope,
                )
            run_map[run_id] = (run, round(rlen * rht, 6))

        ded_by_run: dict[str, float] = {k: 0.0 for k in run_map}
        seen_deds: set[str] = set()
        for ded in sorted(room.opening_deductions, key=lambda d: d.deduction_id):
            did = ded.deduction_id.strip()
            ow = _pos_float(ded.opening_width_m)
            oh = _pos_float(ded.opening_height_m)
            if not did or did in seen_deds or ow is None or oh is None or not _has_provenance(ded.source_evidence_ids):
                return WetAreaTilingRecoveryShadow(
                    status=EvidenceResolutionStatus.CONFLICT if did in seen_deds else EvidenceResolutionStatus.ABSTAINED,
                    reason_codes=("duplicate_or_invalid_wet_wall_deduction",),
                    scope=scope,
                )
            seen_deds.add(did)
            if ded.run_id.strip() not in run_map:
                return WetAreaTilingRecoveryShadow(
                    status=EvidenceResolutionStatus.ABSTAINED,
                    reason_codes=("wet_wall_deduction_unknown_run_id",),
                    scope=scope,
                )
            target_run, target_gross = run_map[ded.run_id.strip()]
            if ow > target_run.run_length_m + 1e-6 or oh > target_run.tiling_height_m + 1e-6:
                return WetAreaTilingRecoveryShadow(
                    status=EvidenceResolutionStatus.CONFLICT,
                    reason_codes=("wet_wall_deduction_exceeds_run_bounds",),
                    scope=scope,
                )
            ded_area = round(ow * oh, 6)
            ded_by_run[ded.run_id.strip()] = round(ded_by_run[ded.run_id.strip()] + ded_area, 6)
            if ded_by_run[ded.run_id.strip()] > target_gross + 1e-6:
                return WetAreaTilingRecoveryShadow(
                    status=EvidenceResolutionStatus.CONFLICT,
                    reason_codes=("wet_wall_deductions_exceed_gross_tiling_area",),
                    scope=scope,
                )

        gross_wall = round(sum(g for _r, g in run_map.values()), 6)
        ded_wall = round(sum(ded_by_run.values()), 6)
        net_wall = round(max(0.0, gross_wall - ded_wall), 6)
        rec_id = stable_contract_id(
            "wet_room_tiling_shadow",
            {
                "document_id": scope.document_id,
                "page_id": scope.page_id,
                "room_id": rid,
                "floor_area_m2": f"{floor_area_m2:.4f}",
                "net_wall_m2": f"{net_wall:.4f}",
            },
        )
        room_records.append(
            WetRoomTilingQuantityShadow(
                room_record_id=rec_id,
                room_id=rid,
                room_label=room.room_label.strip(),
                floor_tiling_area_m2=floor_area_m2,
                floor_perimeter_m=floor_perim_m,
                gross_wall_tiling_m2=gross_wall,
                wall_opening_deduction_m2=ded_wall,
                net_wall_tiling_m2=net_wall,
                wall_run_ids=tuple(sorted(run_map.keys())),
            )
        )

    tot_floor = round(sum(r.floor_tiling_area_m2 for r in room_records), 6)
    tot_gross = round(sum(r.gross_wall_tiling_m2 for r in room_records), 6)
    tot_ded = round(sum(r.wall_opening_deduction_m2 for r in room_records), 6)
    tot_net = round(sum(r.net_wall_tiling_m2 for r in room_records), 6)
    cid = stable_contract_id(
        "wet_area_tiling_recovery_shadow",
        {
            "document_id": scope.document_id,
            "revision_id": scope.revision_id,
            "room_record_ids": [r.room_record_id for r in room_records],
        },
    )
    return WetAreaTilingRecoveryShadow(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=(),
        scope=scope,
        candidate_id=cid,
        rooms=tuple(room_records),
        total_floor_tiling_m2=tot_floor,
        total_gross_wall_tiling_m2=tot_gross,
        total_wall_deduction_m2=tot_ded,
        total_net_wall_tiling_m2=tot_net,
    )
