"""Shadow authority for finished-floor boundaries, wet-area separation, door thresholds, and wall-face authentication.

Covers six source-neutral geometric and evidential shadow capabilities:
1. Enclosed wet-room (e.g., bathroom) finished-floor boundary recovery.
2. Multi-wall / non-rectangular (L-shaped, U-shaped, multi-wing) finished-floor geometry recovery.
3. Adjacent / nested wet-room (e.g., ensuite vs parent room) boundary separation without merging.
4. Wet-area tiling vs general flooring partition with exact area conservation.
5. Door-threshold floor-boundary closure and transition clipping across authenticated door apertures.
6. Finished-wall face authentication against original drawing vector segments and finish callouts.

SHADOW ONLY:
- ``diagnostic_only = True`` and ``commercial_projection_allowed = False`` on all outputs.
- Never uses filenames, project names, benchmark IDs, or expected BOQ values.
- Never breaks ties by nearest, first, or smallest; ambiguous or conflicting evidence abstains.
- Never mutates caller inputs or commercial outputs.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "planreader.floor_wall_boundary_recovery_shadow.v1"
_EPS_PT = 1e-4
_SCALE_EPS = 1e-9

Point = tuple[float, float]


@dataclass(frozen=True)
class DrawingEvidenceScope:
    """Immutable provenance scope for a drawing viewport."""

    document_id: str
    revision_id: str
    source_sha256: str
    page_id: str
    viewport_id: str

    def __post_init__(self) -> None:
        for field_name in (
            "document_id",
            "revision_id",
            "source_sha256",
            "page_id",
            "viewport_id",
        ):
            if not str(getattr(self, field_name) or "").strip():
                raise ValueError(f"{field_name} must be a non-empty string")

    @property
    def key(self) -> tuple[str, ...]:
        return (
            self.document_id,
            self.revision_id,
            self.source_sha256,
            self.page_id,
            self.viewport_id,
        )


@dataclass(frozen=True)
class BoundarySegmentEvidence:
    """One authenticated source segment participating in a floor or wall boundary."""

    segment_id: str
    start_pt: Point
    end_pt: Point
    kind: str  # "wall_face" | "door_threshold" | "wet_curb"
    source_evidence_ids: tuple[str, ...] = ()
    wall_id: str | None = None
    opening_id: str | None = None


@dataclass(frozen=True)
class DoorThresholdEvidence:
    """An authenticated structural door aperture for floor-boundary closure."""

    opening_id: str
    jamb_a: Point
    jamb_b: Point
    door_kind_corroborated: bool
    host_frame_corroborated: bool
    source_evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class RoomLabelEvidence:
    """An authenticated room label anchor inside a viewport."""

    label_id: str
    label_text: str
    anchor_pt: Point
    room_class: str = "general"  # "general" | "wet_room" | "living"
    source_evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class WallFinishCalloutEvidence:
    """An independently authenticated finish callout targeting a specific wall segment."""

    callout_id: str
    finish_code: str
    target_segment_id: str
    source_evidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class FinishedFloorBoundaryShadow:
    """Shadow result for a recovered finished-floor polygon (Tasks 1, 2, 3, 5)."""

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    scope: DrawingEvidenceScope
    candidate_id: str | None = None
    room_label_id: str | None = None
    room_label_text: str | None = None
    polygon_pdf_pts: tuple[Point, ...] = ()
    area_pt2: float | None = None
    perimeter_pt: float | None = None
    area_m2: float | None = None
    vertex_count: int = 0
    wall_segment_ids: tuple[str, ...] = ()
    threshold_opening_ids: tuple[str, ...] = ()
    diagnostic_only: bool = True
    commercial_projection_allowed: bool = False
    schema_version: str = SCHEMA_VERSION


@dataclass(frozen=True)
class WetAreaTilingPartitionShadow:
    """Shadow partition separating wet-area tiling from general flooring (Task 4)."""

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    scope: DrawingEvidenceScope
    candidate_id: str | None = None
    room_candidate_id: str | None = None
    total_floor_area_pt2: float | None = None
    wet_area_tiling_area_pt2: float | None = None
    general_flooring_area_pt2: float | None = None
    wet_area_tiling_m2: float | None = None
    general_flooring_m2: float | None = None
    wet_zone_ids: tuple[str, ...] = ()
    diagnostic_only: bool = True
    commercial_projection_allowed: bool = False
    schema_version: str = SCHEMA_VERSION


@dataclass(frozen=True)
class AuthenticatedWallFaceRecord:
    """One finished-wall face authenticated against original drawing segments (Task 6)."""

    face_id: str
    start_pt: Point
    end_pt: Point
    length_pt: float
    inward_normal: Point
    matched_drawing_segment_ids: tuple[str, ...]
    finish_code: str | None = None


@dataclass(frozen=True)
class FinishedWallFaceAuthenticationShadow:
    """Shadow result for finished-wall face authentication (Task 6)."""

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    scope: DrawingEvidenceScope
    candidate_id: str | None = None
    room_candidate_id: str | None = None
    authenticated_faces: tuple[AuthenticatedWallFaceRecord, ...] = ()
    uncorroborated_face_indices: tuple[int, ...] = ()
    diagnostic_only: bool = True
    commercial_projection_allowed: bool = False
    schema_version: str = SCHEMA_VERSION


# ---------------------------------------------------------------------------
# Pure geometric primitives (exact float tolerance _EPS_PT, zero mutation)
# ---------------------------------------------------------------------------


def _valid_point(p: object) -> Point | None:
    if not isinstance(p, (tuple, list)) or len(p) != 2:
        return None
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in p):
        return None
    q = (float(p[0]), float(p[1]))
    return q if all(math.isfinite(v) for v in q) else None


def _sub(a: Point, b: Point) -> Point:
    return (a[0] - b[0], a[1] - b[1])


def _dot(a: Point, b: Point) -> float:
    return a[0] * b[0] + a[1] * b[1]


def _cross(a: Point, b: Point) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _snap_key(p: Point) -> tuple[int, int]:
    return (round(p[0] / _EPS_PT), round(p[1] / _EPS_PT))


def _canonical_point(p: Point) -> Point:
    return (round(p[0], 6), round(p[1], 6))


def _signed_area(poly: Sequence[Point]) -> float:
    n = len(poly)
    if n < 3:
        return 0.0
    total = 0.0
    for i in range(n):
        a = poly[i]
        b = poly[(i + 1) % n]
        total += _cross(a, b)
    return total * 0.5


def _polygon_perimeter(poly: Sequence[Point]) -> float:
    n = len(poly)
    return sum(_dist(poly[i], poly[(i + 1) % n]) for i in range(n))


def _segments_strictly_cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    """Return True only if non-collinear segments cross strictly in their interiors."""
    r = _sub(b, a)
    s = _sub(d, c)
    denom = _cross(r, s)
    if abs(denom) <= _EPS_PT:
        return False
    ca = _sub(c, a)
    t = _cross(ca, s) / denom
    u = _cross(ca, r) / denom
    return (_EPS_PT < t < 1.0 - _EPS_PT) and (_EPS_PT < u < 1.0 - _EPS_PT)


def _segments_properly_intersect(a: Point, b: Point, c: Point, d: Point) -> bool:
    r = _sub(b, a)
    s = _sub(d, c)
    denom = _cross(r, s)
    ca = _sub(c, a)
    if abs(denom) <= _EPS_PT:
        if abs(_cross(ca, r)) > _EPS_PT:
            return False
        rr = _dot(r, r)
        if rr <= _EPS_PT * _EPS_PT:
            return False
        t0 = _dot(ca, r) / rr
        t1 = _dot(_sub(d, a), r) / rr
        lo, hi = (t0, t1) if t0 <= t1 else (t1, t0)
        return min(hi, 1.0) - max(lo, 0.0) > _EPS_PT
    t = _cross(ca, s) / denom
    u = _cross(ca, r) / denom
    return (_EPS_PT < t < 1.0 - _EPS_PT) and (_EPS_PT < u < 1.0 - _EPS_PT)


def _is_simple_polygon(poly: Sequence[Point]) -> bool:
    n = len(poly)
    if n < 3:
        return False
    edges = [(poly[i], poly[(i + 1) % n]) for i in range(n)]
    for a, b in edges:
        if _dist(a, b) <= _EPS_PT:
            return False
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue
            if _segments_properly_intersect(edges[i][0], edges[i][1], edges[j][0], edges[j][1]):
                return False
    return abs(_signed_area(poly)) > _EPS_PT


def _simplify_collinear_ring(poly: Sequence[Point]) -> tuple[Point, ...]:
    """Remove redundant collinear vertices on a closed ring (segment-splitting invariance)."""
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
            v1 = _sub(curr_p, prev_p)
            v2 = _sub(next_p, curr_p)
            len1 = math.hypot(v1[0], v1[1])
            len2 = math.hypot(v2[0], v2[1])
            if len1 <= _EPS_PT or len2 <= _EPS_PT:
                changed = True
                continue
            cross_norm = abs(_cross(v1, v2)) / (len1 * len2)
            dot_norm = _dot(v1, v2) / (len1 * len2)
            if cross_norm <= 1e-6 and dot_norm > 0.0:
                changed = True
                continue
            out.append(curr_p)
        pts = out
    return tuple(pts)


def _canonicalize_ring(poly: Sequence[Point]) -> tuple[Point, ...]:
    """Return CCW ring starting at lexicographically smallest vertex (input-order invariant)."""
    pts = list(_simplify_collinear_ring(poly))
    if len(pts) < 3:
        return ()
    if _signed_area(pts) < 0.0:
        pts.reverse()
    min_idx = min(range(len(pts)), key=lambda i: (_snap_key(pts[i]), i))
    rotated = pts[min_idx:] + pts[:min_idx]
    return tuple(_canonical_point(p) for p in rotated)


def _point_on_segment(p: Point, a: Point, b: Point) -> bool:
    ab = _sub(b, a)
    ap = _sub(p, a)
    length = math.hypot(ab[0], ab[1])
    if length <= _EPS_PT:
        return _dist(p, a) <= _EPS_PT
    if abs(_cross(ab, ap)) / length > _EPS_PT:
        return False
    proj = _dot(ap, ab) / (length * length)
    return -_EPS_PT <= proj <= 1.0 + _EPS_PT


def _point_in_polygon(p: Point, poly: Sequence[Point], *, allow_boundary: bool = False) -> bool:
    n = len(poly)
    for i in range(n):
        if _point_on_segment(p, poly[i], poly[(i + 1) % n]):
            return allow_boundary
    inside = False
    x, y = p
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            x_int = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < x_int:
                inside = not inside
    return inside


def _polygon_contains_polygon(outer: Sequence[Point], inner: Sequence[Point]) -> bool:
    """Verify every vertex and edge midpoint of inner lies inside/on outer and no edges cross."""
    n_in = len(inner)
    n_out = len(outer)
    for i in range(n_in):
        a = inner[i]
        b = inner[(i + 1) % n_in]
        if not _point_in_polygon(a, outer, allow_boundary=True):
            return False
        mid = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
        if not _point_in_polygon(mid, outer, allow_boundary=True):
            return False
        for j in range(n_out):
            if _segments_strictly_cross(a, b, outer[j], outer[(j + 1) % n_out]):
                return False
    return True


def _polygons_overlap_interior(poly_a: Sequence[Point], poly_b: Sequence[Point]) -> bool:
    """Return True if two simple polygons share positive interior area."""
    na, nb = len(poly_a), len(poly_b)
    for i in range(na):
        for j in range(nb):
            if _segments_strictly_cross(
                poly_a[i], poly_a[(i + 1) % na], poly_b[j], poly_b[(j + 1) % nb]
            ):
                return True
    # Check interior points (vertices and edge midpoints) of each inside the other.
    for p in poly_a:
        if _point_in_polygon(p, poly_b, allow_boundary=False):
            return True
    for p in poly_b:
        if _point_in_polygon(p, poly_a, allow_boundary=False):
            return True
    # Check centroid of each triangle / average of vertices as fallback for identical polygons.
    ca = (sum(p[0] for p in poly_a) / na, sum(p[1] for p in poly_a) / na)
    cb = (sum(p[0] for p in poly_b) / nb, sum(p[1] for p in poly_b) / nb)
    if _point_in_polygon(ca, poly_a, allow_boundary=False) and _point_in_polygon(ca, poly_b, allow_boundary=False):
        return True
    return _point_in_polygon(cb, poly_b, allow_boundary=False) and _point_in_polygon(cb, poly_a, allow_boundary=False)


def _trace_closed_rings(
    segments: Sequence[BoundarySegmentEvidence],
) -> tuple[list[tuple[tuple[Point, ...], tuple[BoundarySegmentEvidence, ...]]], list[str]]:
    """Trace minimal closed simple polygon cycles from an unordered segment set.

    Uses planar half-edge face tracing (rightmost-turn minimal cycles) so:
    - Adjacent rooms sharing a partition wall (e.g., ensuite + bedroom) trace as
      SEPARATE minimal faces rather than merging into one combined loop.
    - Unrelated disjoint geometry (e.g., furniture or viewport expansion) does not
      corrupt a room's closed ring.
    - Segment order does not affect the output (sorted deterministically).
    """
    errors: list[str] = []
    # 1. Validate & deduplicate identical segments.
    node_coords: dict[tuple[int, int], Point] = {}
    unique_edges: dict[tuple[tuple[int, int], tuple[int, int]], BoundarySegmentEvidence] = {}
    for seg in segments:
        a = _valid_point(seg.start_pt)
        b = _valid_point(seg.end_pt)
        if a is None or b is None or _dist(a, b) <= _EPS_PT:
            errors.append("invalid_or_degenerate_segment")
            continue
        ka, kb = _snap_key(a), _snap_key(b)
        if ka == kb:
            errors.append("invalid_or_degenerate_segment")
            continue
        node_coords.setdefault(ka, a)
        node_coords.setdefault(kb, b)
        edge_key = (ka, kb) if ka < kb else (kb, ka)
        if edge_key not in unique_edges:
            unique_edges[edge_key] = seg

    # 2. Iteratively prune degree-1 dangling spurs (they cannot belong to any closed face).
    adj: dict[tuple[int, int], set[tuple[int, int]]] = {}
    for ka, kb in unique_edges:
        adj.setdefault(ka, set()).add(kb)
        adj.setdefault(kb, set()).add(ka)

    pruned = True
    while pruned:
        pruned = False
        for node in list(adj.keys()):
            if len(adj[node]) <= 1:
                for nbr in list(adj[node]):
                    adj[nbr].discard(node)
                del adj[node]
                pruned = True

    active_edges: dict[tuple[tuple[int, int], tuple[int, int]], BoundarySegmentEvidence] = {}
    for (ka, kb), seg in unique_edges.items():
        if ka in adj and kb in adj and kb in adj[ka]:
            active_edges[(ka, kb)] = seg

    if len(active_edges) < 3:
        return [], errors or ["unclosed_room_boundary_gap"]

    # 3. Build directed half-edges sorted by angle around each vertex for planar face tracing.
    outgoing: dict[tuple[int, int], list[tuple[float, tuple[int, int]]]] = {}
    for ka, kb in active_edges:
        pa, pb = node_coords[ka], node_coords[kb]
        outgoing.setdefault(ka, []).append((math.atan2(pb[1] - pa[1], pb[0] - pa[0]), kb))
        outgoing.setdefault(kb, []).append((math.atan2(pa[1] - pb[1], pa[0] - pb[0]), ka))
    for edges_out in outgoing.values():
        edges_out.sort(key=lambda item: (item[0], item[1]))

    visited_half_edges: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    faces: list[tuple[tuple[Point, ...], tuple[BoundarySegmentEvidence, ...]]] = []
    seen_canonical_rings: set[tuple[Point, ...]] = set()

    all_half_edges = sorted(
        [(ka, kb) for ka, kb in active_edges] + [(kb, ka) for ka, kb in active_edges]
    )
    for start_he in all_half_edges:
        if start_he in visited_half_edges:
            continue
        cycle_nodes: list[tuple[int, int]] = []
        cycle_segs: list[BoundarySegmentEvidence] = []
        curr = start_he
        steps = 0
        max_steps = len(all_half_edges) + 2
        closed = False
        while steps < max_steps:
            if curr in visited_half_edges:
                break
            visited_half_edges.add(curr)
            u, v = curr
            cycle_nodes.append(u)
            ek = (u, v) if u < v else (v, u)
            cycle_segs.append(active_edges[ek])

            # Pick the next half-edge turning most sharply LEFT (CCW interior face).
            nbrs = outgoing[v]
            in_idx = next(i for i, (_, n) in enumerate(nbrs) if n == u)
            next_v = nbrs[(in_idx - 1) % len(nbrs)][1]
            curr = (v, next_v)
            steps += 1
            if curr == start_he:
                closed = True
                break

        if not closed or len(cycle_nodes) < 3:
            continue
        raw_poly = [node_coords[k] for k in cycle_nodes]
        # Keep only positive-area (CCW) interior minimal faces; ignore the CW outer unbounded face.
        if _signed_area(raw_poly) <= _EPS_PT:
            continue
        canon = _canonicalize_ring(raw_poly)
        if not canon or not _is_simple_polygon(canon):
            continue
        if canon in seen_canonical_rings:
            continue
        seen_canonical_rings.add(canon)
        faces.append((canon, tuple(cycle_segs)))

    faces.sort(key=lambda item: (item[0], len(item[0])))
    return faces, errors


def _validate_firm_scale(scale_pt_per_m: float | None) -> float | None:
    if scale_pt_per_m is None:
        return None
    if isinstance(scale_pt_per_m, bool) or not isinstance(scale_pt_per_m, (int, float)):
        raise TypeError("scale_pt_per_m must be a positive finite float or None")
    val = float(scale_pt_per_m)
    if not math.isfinite(val) or val <= _SCALE_EPS:
        raise ValueError("scale_pt_per_m must be a positive finite float or None")
    return val


# ---------------------------------------------------------------------------
# Tasks 1, 2, 3 & 5: Floor boundary recovery & door-threshold closure
# ---------------------------------------------------------------------------


def resolve_door_threshold_floor_boundary_shadow(
    *,
    scope: DrawingEvidenceScope,
    wall_segments: Sequence[BoundarySegmentEvidence],
    door_thresholds: Sequence[DoorThresholdEvidence],
) -> tuple[EvidenceResolutionStatus, tuple[str, ...], tuple[BoundarySegmentEvidence, ...]]:
    """Validate and emit authenticated door-threshold closure segments (Task 5).

    A door threshold may close an aperture ONLY when:
    - Both ``door_kind_corroborated`` and ``host_frame_corroborated`` are True.
    - Both jamb endpoints sit on existing wall-segment endpoints within ``_EPS_PT``.
    - No two conflicting threshold segments target the same opening_id or overlapping span.
    """
    if not door_thresholds:
        return EvidenceResolutionStatus.CANDIDATE, (), ()

    wall_endpoints: set[tuple[int, int]] = set()
    for seg in wall_segments:
        a = _valid_point(seg.start_pt)
        b = _valid_point(seg.end_pt)
        if a is not None and b is not None and _dist(a, b) > _EPS_PT:
            wall_endpoints.add(_snap_key(a))
            wall_endpoints.add(_snap_key(b))

    seen_opening_ids: set[str] = set()
    seen_spans: set[tuple[tuple[int, int], tuple[int, int]]] = set()
    closure_segments: list[BoundarySegmentEvidence] = []

    for door in sorted(door_thresholds, key=lambda d: (d.opening_id, d.jamb_a, d.jamb_b)):
        if not door.opening_id or not str(door.opening_id).strip():
            return EvidenceResolutionStatus.ABSTAINED, ("missing_door_opening_id",), ()
        if door.opening_id in seen_opening_ids:
            return EvidenceResolutionStatus.CONFLICT, ("conflicting_duplicate_door_threshold",), ()
        seen_opening_ids.add(door.opening_id)

        if not door.door_kind_corroborated or not door.host_frame_corroborated:
            return EvidenceResolutionStatus.ABSTAINED, ("uncorroborated_door_threshold_authority",), ()

        ja = _valid_point(door.jamb_a)
        jb = _valid_point(door.jamb_b)
        if ja is None or jb is None or _dist(ja, jb) <= _EPS_PT:
            return EvidenceResolutionStatus.ABSTAINED, ("invalid_door_threshold_geometry",), ()

        ka, kb = _snap_key(ja), _snap_key(jb)
        if ka not in wall_endpoints or kb not in wall_endpoints:
            return EvidenceResolutionStatus.ABSTAINED, ("door_threshold_jamb_not_anchored_to_wall",), ()

        span_key = (ka, kb) if ka < kb else (kb, ka)
        if span_key in seen_spans:
            return EvidenceResolutionStatus.CONFLICT, ("conflicting_overlapping_door_threshold",), ()
        seen_spans.add(span_key)

        closure_segments.append(
            BoundarySegmentEvidence(
                segment_id=stable_contract_id(
                    "threshold",
                    {
                        "document_id": scope.document_id,
                        "page_id": scope.page_id,
                        "viewport_id": scope.viewport_id,
                        "opening_id": door.opening_id,
                    },
                ),
                start_pt=ja,
                end_pt=jb,
                kind="door_threshold",
                source_evidence_ids=tuple(sorted(set(door.source_evidence_ids))),
                opening_id=door.opening_id,
            )
        )

    return EvidenceResolutionStatus.CANDIDATE, (), tuple(closure_segments)


def recover_finished_floor_boundaries_shadow(
    *,
    scope: DrawingEvidenceScope,
    wall_segments: Sequence[BoundarySegmentEvidence],
    room_labels: Sequence[RoomLabelEvidence],
    door_thresholds: Sequence[DoorThresholdEvidence] = (),
    firm_scale_pt_per_m: float | None = None,
) -> tuple[FinishedFloorBoundaryShadow, ...]:
    """Recover finished-floor polygons for bathrooms, ensuites, and multi-wall living areas (Tasks 1, 2, 3, 5).

    - Closes doorway gaps strictly using authenticated ``door_thresholds`` (never hallucinated lines).
    - Keeps adjacent rooms (e.g., ensuite + parent bedroom) strictly separate via minimal planar faces.
    - Supports arbitrary simple concave/multi-wall polygons (L-shaped, U-shaped living rooms).
    - Abstains on unclosed gaps, ambiguous multi-label rooms, or labels outside any closed ring.
    """
    scale = _validate_firm_scale(firm_scale_pt_per_m)

    if not room_labels:
        return (
            FinishedFloorBoundaryShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("missing_room_label_evidence",),
                scope=scope,
            ),
        )

    t_status, t_reasons, threshold_segs = resolve_door_threshold_floor_boundary_shadow(
        scope=scope,
        wall_segments=wall_segments,
        door_thresholds=door_thresholds,
    )
    if t_status is not EvidenceResolutionStatus.CANDIDATE:
        return tuple(
            FinishedFloorBoundaryShadow(
                status=t_status,
                reason_codes=t_reasons,
                scope=scope,
                room_label_id=lbl.label_id,
                room_label_text=lbl.label_text,
            )
            for lbl in sorted(room_labels, key=lambda r: (r.label_id, r.label_text))
        )

    combined_segments = tuple(wall_segments) + threshold_segs
    faces, trace_errors = _trace_closed_rings(combined_segments)

    # Bind room labels strictly by interior containment (never nearest/first).
    face_to_labels: dict[int, list[RoomLabelEvidence]] = {}
    label_to_faces: dict[str, list[int]] = {}
    ordered_labels = sorted(room_labels, key=lambda r: (r.label_id, r.label_text))

    for lbl in ordered_labels:
        anchor = _valid_point(lbl.anchor_pt)
        if anchor is None:
            label_to_faces[lbl.label_id] = []
            continue
        containing = [
            idx
            for idx, (poly, _segs) in enumerate(faces)
            if _point_in_polygon(anchor, poly, allow_boundary=False)
        ]
        label_to_faces[lbl.label_id] = containing
        for idx in containing:
            face_to_labels.setdefault(idx, []).append(lbl)

    results: list[FinishedFloorBoundaryShadow] = []
    for lbl in ordered_labels:
        matches = label_to_faces.get(lbl.label_id, [])
        if not matches:
            reason = trace_errors[0] if trace_errors else "unclosed_room_boundary_gap"
            results.append(
                FinishedFloorBoundaryShadow(
                    status=EvidenceResolutionStatus.ABSTAINED,
                    reason_codes=(reason,),
                    scope=scope,
                    room_label_id=lbl.label_id,
                    room_label_text=lbl.label_text,
                )
            )
            continue
        if len(matches) > 1:
            results.append(
                FinishedFloorBoundaryShadow(
                    status=EvidenceResolutionStatus.ABSTAINED,
                    reason_codes=("ambiguous_multiple_enclosing_rings",),
                    scope=scope,
                    room_label_id=lbl.label_id,
                    room_label_text=lbl.label_text,
                )
            )
            continue

        face_idx = matches[0]
        if len(face_to_labels.get(face_idx, [])) > 1:
            results.append(
                FinishedFloorBoundaryShadow(
                    status=EvidenceResolutionStatus.CONFLICT,
                    reason_codes=("conflicting_multiple_room_labels_in_single_ring",),
                    scope=scope,
                    room_label_id=lbl.label_id,
                    room_label_text=lbl.label_text,
                )
            )
            continue

        poly, segs = faces[face_idx]
        area_pt2 = round(abs(_signed_area(poly)), 6)
        perim_pt = round(_polygon_perimeter(poly), 6)
        area_m2 = round(area_pt2 / (scale * scale), 6) if scale is not None else None
        wall_ids = tuple(sorted({s.wall_id or s.segment_id for s in segs if s.kind == "wall_face"}))
        open_ids = tuple(sorted({s.opening_id for s in segs if s.kind == "door_threshold" and s.opening_id}))

        cid = stable_contract_id(
            "floor_boundary_shadow",
            {
                "document_id": scope.document_id,
                "revision_id": scope.revision_id,
                "page_id": scope.page_id,
                "viewport_id": scope.viewport_id,
                "label_id": lbl.label_id,
                "area_pt2": f"{area_pt2:.4f}",
                "perim_pt": f"{perim_pt:.4f}",
                "vertex_count": len(poly),
            },
        )
        results.append(
            FinishedFloorBoundaryShadow(
                status=EvidenceResolutionStatus.CANDIDATE,
                reason_codes=(),
                scope=scope,
                candidate_id=cid,
                room_label_id=lbl.label_id,
                room_label_text=lbl.label_text,
                polygon_pdf_pts=poly,
                area_pt2=area_pt2,
                perimeter_pt=perim_pt,
                area_m2=area_m2,
                vertex_count=len(poly),
                wall_segment_ids=wall_ids,
                threshold_opening_ids=open_ids,
            )
        )

    return tuple(results)


# ---------------------------------------------------------------------------
# Task 4: Separate wet-area tiling from general flooring
# ---------------------------------------------------------------------------


def partition_wet_area_tiling_shadow(
    *,
    room_floor: FinishedFloorBoundaryShadow,
    wet_area_zones: Mapping[str, Sequence[Point]],
    firm_scale_pt_per_m: float | None = None,
) -> WetAreaTilingPartitionShadow:
    """Partition an authenticated room floor into wet-area tiling and general flooring (Task 4).

    - Requires ``room_floor.status == CANDIDATE`` and a valid simple polygon.
    - Every wet-area zone must be a valid simple polygon strictly contained within ``room_floor``.
    - Overlapping wet-area zones fail closed with ``CONFLICT`` (never double-counted or clipped).
    - Guarantees exact area conservation: ``wet_area_tiling_area_pt2 + general_flooring_area_pt2 == total``.
    """
    scale = _validate_firm_scale(firm_scale_pt_per_m)

    if room_floor.status is not EvidenceResolutionStatus.CANDIDATE or len(room_floor.polygon_pdf_pts) < 3:
        return WetAreaTilingPartitionShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("room_floor_boundary_not_available",),
            scope=room_floor.scope,
            room_candidate_id=room_floor.candidate_id,
        )

    outer = room_floor.polygon_pdf_pts
    total_area = round(abs(_signed_area(outer)), 6)

    canonical_zones: list[tuple[str, tuple[Point, ...], float]] = []
    for zone_id in sorted(wet_area_zones.keys()):
        raw_pts = wet_area_zones[zone_id]
        pts = tuple(_valid_point(p) for p in raw_pts)
        if any(p is None for p in pts):
            return WetAreaTilingPartitionShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("invalid_wet_area_zone_geometry",),
                scope=room_floor.scope,
                room_candidate_id=room_floor.candidate_id,
            )
        canon = _canonicalize_ring(pts)  # type: ignore[arg-type]
        if not canon or not _is_simple_polygon(canon):
            return WetAreaTilingPartitionShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("invalid_wet_area_zone_geometry",),
                scope=room_floor.scope,
                room_candidate_id=room_floor.candidate_id,
            )
        if not _polygon_contains_polygon(outer, canon):
            return WetAreaTilingPartitionShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("wet_area_zone_exceeds_room_floor_boundary",),
                scope=room_floor.scope,
                room_candidate_id=room_floor.candidate_id,
            )
        canonical_zones.append((zone_id, canon, round(abs(_signed_area(canon)), 6)))

    # Reject overlapping wet-area zones (never silently double-count).
    for i in range(len(canonical_zones)):
        for j in range(i + 1, len(canonical_zones)):
            if _polygons_overlap_interior(canonical_zones[i][1], canonical_zones[j][1]):
                return WetAreaTilingPartitionShadow(
                    status=EvidenceResolutionStatus.CONFLICT,
                    reason_codes=("overlapping_wet_area_tiling_zones",),
                    scope=room_floor.scope,
                    room_candidate_id=room_floor.candidate_id,
                )

    wet_area = round(sum(z[2] for z in canonical_zones), 6)
    if wet_area > total_area + _EPS_PT:
        return WetAreaTilingPartitionShadow(
            status=EvidenceResolutionStatus.CONFLICT,
            reason_codes=("wet_area_exceeds_total_room_area",),
            scope=room_floor.scope,
            room_candidate_id=room_floor.candidate_id,
        )
    general_area = round(max(0.0, total_area - wet_area), 6)
    wet_m2 = round(wet_area / (scale * scale), 6) if scale is not None else None
    gen_m2 = round(general_area / (scale * scale), 6) if scale is not None else None

    zone_ids = tuple(z[0] for z in canonical_zones)
    cid = stable_contract_id(
        "wet_area_partition_shadow",
        {
            "document_id": room_floor.scope.document_id,
            "page_id": room_floor.scope.page_id,
            "room_candidate_id": room_floor.candidate_id or "",
            "zone_ids": zone_ids,
            "wet_area_pt2": f"{wet_area:.4f}",
            "general_area_pt2": f"{general_area:.4f}",
        },
    )
    return WetAreaTilingPartitionShadow(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=(),
        scope=room_floor.scope,
        candidate_id=cid,
        room_candidate_id=room_floor.candidate_id,
        total_floor_area_pt2=total_area,
        wet_area_tiling_area_pt2=wet_area,
        general_flooring_area_pt2=general_area,
        wet_area_tiling_m2=wet_m2,
        general_flooring_m2=gen_m2,
        wet_zone_ids=zone_ids,
    )


# ---------------------------------------------------------------------------
# Task 6: Authenticate finished-wall faces against original drawings
# ---------------------------------------------------------------------------


def _collinear_span_covered(
    face_a: Point,
    face_b: Point,
    drawing_segments: Sequence[BoundarySegmentEvidence],
) -> tuple[bool, tuple[str, ...]]:
    """Verify that the entire span [face_a, face_b] is covered by collinear original drawing segments."""
    ab = _sub(face_b, face_a)
    length = math.hypot(ab[0], ab[1])
    if length <= _EPS_PT:
        return False, ()
    ux, uy = ab[0] / length, ab[1] / length

    spans: list[tuple[float, float, str]] = []
    for seg in drawing_segments:
        if seg.kind not in ("wall_face", "door_threshold"):
            continue
        p0 = _valid_point(seg.start_pt)
        p1 = _valid_point(seg.end_pt)
        if p0 is None or p1 is None or _dist(p0, p1) <= _EPS_PT:
            continue
        v0 = _sub(p0, face_a)
        v1 = _sub(p1, face_a)
        # Perpendicular distance of both endpoints from line(face_a -> face_b).
        if abs(ux * v0[1] - uy * v0[0]) > _EPS_PT or abs(ux * v1[1] - uy * v1[0]) > _EPS_PT:
            continue
        t0 = ux * v0[0] + uy * v0[1]
        t1 = ux * v1[0] + uy * v1[1]
        lo, hi = (t0, t1) if t0 <= t1 else (t1, t0)
        if hi < -_EPS_PT or lo > length + _EPS_PT:
            continue
        spans.append((max(0.0, lo), min(length, hi), seg.segment_id))

    if not spans:
        return False, ()
    spans.sort(key=lambda item: (item[0], item[1], item[2]))
    covered_end = 0.0
    matched_ids: list[str] = []
    for lo, hi, seg_id in spans:
        if lo > covered_end + _EPS_PT:
            return False, ()
        covered_end = max(covered_end, hi)
        matched_ids.append(seg_id)
        if covered_end >= length - _EPS_PT:
            return True, tuple(sorted(set(matched_ids)))
    return covered_end >= length - _EPS_PT, tuple(sorted(set(matched_ids)))


def authenticate_finished_wall_faces_shadow(
    *,
    room_floor: FinishedFloorBoundaryShadow,
    original_drawing_segments: Sequence[BoundarySegmentEvidence],
    finish_callouts: Sequence[WallFinishCalloutEvidence] = (),
) -> FinishedWallFaceAuthenticationShadow:
    """Authenticate every finished-wall face of a recovered floor polygon against original drawing vectors (Task 6).

    - Checks exact collinear span coverage (supporting split collinear sub-segments).
    - Computes the inward room-facing unit normal for every CCW polygon edge.
    - Detects and fails closed (`CONFLICT`) if conflicting finish callouts bind to the same wall face.
    - Fails closed (`ABSTAINED`) if any boundary face lacks full corroboration in original drawing vectors.
    """
    if room_floor.status is not EvidenceResolutionStatus.CANDIDATE or len(room_floor.polygon_pdf_pts) < 3:
        return FinishedWallFaceAuthenticationShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("room_floor_boundary_not_available",),
            scope=room_floor.scope,
            room_candidate_id=room_floor.candidate_id,
        )

    callouts_by_seg: dict[str, set[str]] = {}
    for callout in finish_callouts:
        if not callout.target_segment_id or not callout.finish_code:
            continue
        callouts_by_seg.setdefault(callout.target_segment_id, set()).add(callout.finish_code.strip())

    poly = room_floor.polygon_pdf_pts
    n = len(poly)
    authenticated: list[AuthenticatedWallFaceRecord] = []
    uncorroborated: list[int] = []

    for i in range(n):
        a = poly[i]
        b = poly[(i + 1) % n]
        covered, matched_ids = _collinear_span_covered(a, b, original_drawing_segments)
        if not covered:
            uncorroborated.append(i)
            continue

        # Check finish callouts bound to any matched drawing segment for this face.
        finish_codes: set[str] = set()
        for sid in matched_ids:
            finish_codes.update(callouts_by_seg.get(sid, set()))
        if len(finish_codes) > 1:
            return FinishedWallFaceAuthenticationShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("conflicting_wall_face_finish_callout",),
                scope=room_floor.scope,
                room_candidate_id=room_floor.candidate_id,
            )

        ab = _sub(b, a)
        length = _dist(a, b)
        # For a CCW polygon, the inward room-facing unit normal is (-dy/L, dx/L).
        inward_normal = (round(-ab[1] / length, 6), round(ab[0] / length, 6))
        face_id = stable_contract_id(
            "wall_face_shadow",
            {
                "document_id": room_floor.scope.document_id,
                "page_id": room_floor.scope.page_id,
                "room_candidate_id": room_floor.candidate_id or "",
                "edge_index": i,
                "length_pt": f"{length:.4f}",
            },
        )
        authenticated.append(
            AuthenticatedWallFaceRecord(
                face_id=face_id,
                start_pt=a,
                end_pt=b,
                length_pt=round(length, 6),
                inward_normal=inward_normal,
                matched_drawing_segment_ids=matched_ids,
                finish_code=next(iter(finish_codes)) if finish_codes else None,
            )
        )

    if uncorroborated:
        return FinishedWallFaceAuthenticationShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("uncorroborated_wall_face",),
            scope=room_floor.scope,
            room_candidate_id=room_floor.candidate_id,
            authenticated_faces=tuple(authenticated),
            uncorroborated_face_indices=tuple(uncorroborated),
        )

    cid = stable_contract_id(
        "wall_face_auth_shadow",
        {
            "document_id": room_floor.scope.document_id,
            "page_id": room_floor.scope.page_id,
            "room_candidate_id": room_floor.candidate_id or "",
            "face_count": len(authenticated),
        },
    )
    return FinishedWallFaceAuthenticationShadow(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=(),
        scope=room_floor.scope,
        candidate_id=cid,
        room_candidate_id=room_floor.candidate_id,
        authenticated_faces=tuple(authenticated),
        uncorroborated_face_indices=(),
    )
