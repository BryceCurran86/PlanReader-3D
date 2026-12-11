"""Universal opening swing, slider/passage classification, figured widths,
dimension-chain endpoint validation, and authenticated net wall face calculation.

Implements AG41-AG45 with zero project-specific rules.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


Point2D = Tuple[float, float]


def _dist(a: Point2D, b: Point2D) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _dot(a: Point2D, b: Point2D) -> float:
    return a[0] * b[0] + a[1] * b[1]


def _cross(a: Point2D, b: Point2D) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _unit(dx: float, dy: float) -> Optional[Point2D]:
    mag = math.hypot(dx, dy)
    if mag <= 1e-9:
        return None
    return (dx / mag, dy / mag)


# ---------------------------------------------------------------------------
# AG41: Native swing direction resolver (no invented arcs)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NativeSwingResolution:
    opening_id: str
    hinge_side: Optional[str]
    swing_direction: Optional[str]
    swing_angle_deg: float
    swing_source_verified: bool
    render_swing_arc: bool
    reason: str


def resolve_native_door_swing(
    opening: Dict[str, Any],
    *,
    hinge_tol_m: float = 0.08,
    leaf_width_ratio_bounds: Tuple[float, float] = (0.75, 1.20),
    min_arc_deg: float = 45.0,
    max_arc_deg: float = 135.0,
) -> NativeSwingResolution:
    """Resolve door hinge side and swing direction strictly from source evidence.

    If the opening lacks verified source leaf/arc geometry, ``swing_source_verified``
    is False and ``render_swing_arc`` is forced to False so no arc is invented.
    """
    opening_id = str(opening.get("id", "opening"))
    start = tuple(opening.get("start", (0.0, 0.0)))
    end = tuple(opening.get("end", (0.0, 0.0)))
    width = _dist(start, end)
    wall_dir = _unit(end[0] - start[0], end[1] - start[1])
    if wall_dir is None or width <= 1e-6:
        return NativeSwingResolution(
            opening_id=opening_id,
            hinge_side=None,
            swing_direction=None,
            swing_angle_deg=0.0,
            swing_source_verified=False,
            render_swing_arc=False,
            reason="degenerate_opening_span",
        )

    source_arc = opening.get("source_swing_arc")
    if not isinstance(source_arc, dict):
        return NativeSwingResolution(
            opening_id=opening_id,
            hinge_side=None,
            swing_direction=None,
            swing_angle_deg=0.0,
            swing_source_verified=False,
            render_swing_arc=False,
            reason="missing_source_swing_arc",
        )

    hinge = source_arc.get("hinge")
    leaf_tip = source_arc.get("leaf_tip")
    sweep_deg = float(source_arc.get("sweep_deg", 0.0))
    if not (isinstance(hinge, (list, tuple)) and len(hinge) == 2):
        return NativeSwingResolution(
            opening_id=opening_id,
            hinge_side=None,
            swing_direction=None,
            swing_angle_deg=0.0,
            swing_source_verified=False,
            render_swing_arc=False,
            reason="missing_hinge_point",
        )
    if not (isinstance(leaf_tip, (list, tuple)) and len(leaf_tip) == 2):
        return NativeSwingResolution(
            opening_id=opening_id,
            hinge_side=None,
            swing_direction=None,
            swing_angle_deg=0.0,
            swing_source_verified=False,
            render_swing_arc=False,
            reason="missing_leaf_tip",
        )

    hinge_pt: Point2D = (float(hinge[0]), float(hinge[1]))
    tip_pt: Point2D = (float(leaf_tip[0]), float(leaf_tip[1]))

    d_start = _dist(hinge_pt, start)
    d_end = _dist(hinge_pt, end)
    if min(d_start, d_end) > hinge_tol_m:
        return NativeSwingResolution(
            opening_id=opening_id,
            hinge_side=None,
            swing_direction=None,
            swing_angle_deg=0.0,
            swing_source_verified=False,
            render_swing_arc=False,
            reason="hinge_not_anchored_to_jamb",
        )

    hinge_side = "left" if d_start <= d_end else "right"
    leaf_len = _dist(hinge_pt, tip_pt)
    ratio = leaf_len / width
    if not (leaf_width_ratio_bounds[0] <= ratio <= leaf_width_ratio_bounds[1]):
        return NativeSwingResolution(
            opening_id=opening_id,
            hinge_side=None,
            swing_direction=None,
            swing_angle_deg=0.0,
            swing_source_verified=False,
            render_swing_arc=False,
            reason="leaf_length_mismatch",
        )

    if not (min_arc_deg <= abs(sweep_deg) <= max_arc_deg):
        return NativeSwingResolution(
            opening_id=opening_id,
            hinge_side=None,
            swing_direction=None,
            swing_angle_deg=0.0,
            swing_source_verified=False,
            render_swing_arc=False,
            reason="invalid_arc_sweep_angle",
        )

    # Normal to wall pointing "inward" if room_normal is provided, else left-hand normal.
    wall_normal: Point2D = (-wall_dir[1], wall_dir[0])
    leaf_vec: Point2D = (tip_pt[0] - hinge_pt[0], tip_pt[1] - hinge_pt[1])
    proj = _dot(leaf_vec, wall_normal)
    if abs(proj) <= 1e-6:
        return NativeSwingResolution(
            opening_id=opening_id,
            hinge_side=None,
            swing_direction=None,
            swing_angle_deg=0.0,
            swing_source_verified=False,
            render_swing_arc=False,
            reason="collinear_leaf_no_swing_normal",
        )

    room_normal = opening.get("inward_normal")
    if isinstance(room_normal, (list, tuple)) and len(room_normal) == 2:
        rn = _unit(float(room_normal[0]), float(room_normal[1]))
        if rn is not None:
            swing_direction = "inward" if _dot(leaf_vec, rn) > 0.0 else "outward"
        else:
            swing_direction = "positive_normal" if proj > 0.0 else "negative_normal"
    else:
        swing_direction = "positive_normal" if proj > 0.0 else "negative_normal"

    return NativeSwingResolution(
        opening_id=opening_id,
        hinge_side=hinge_side,
        swing_direction=swing_direction,
        swing_angle_deg=abs(sweep_deg),
        swing_source_verified=True,
        render_swing_arc=True,
        reason="source_verified",
    )


# ---------------------------------------------------------------------------
# AG42: Cavity / robe sliders and open passages
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OpeningMotionClassification:
    opening_id: str
    classification: str  # cavity_slider | robe_slider | surface_slider | open_passage | hinged_door
    has_swing_arc: bool
    has_hinge: bool
    pocket_required: bool
    fabricated_swing_rejected: bool
    reason: str


def classify_slider_or_open_passage(opening: Dict[str, Any]) -> OpeningMotionClassification:
    """Classify sliders and open passages universally without inventing swing arcs."""
    opening_id = str(opening.get("id", "opening"))
    raw_kind = str(opening.get("kind", "")).strip().lower()
    has_pocket_geometry = bool(opening.get("has_cavity_pocket", False))
    has_parallel_tracks = bool(opening.get("has_parallel_tracks", False))
    has_door_leaf = bool(opening.get("has_door_leaf", False))
    source_arc = opening.get("source_swing_arc")
    requested_arc = bool(opening.get("render_swing_arc", False)) or (source_arc is not None)

    if raw_kind in {"cavity_slider", "cavity_sliding_door", "csd"} or has_pocket_geometry:
        return OpeningMotionClassification(
            opening_id=opening_id,
            classification="cavity_slider",
            has_swing_arc=False,
            has_hinge=False,
            pocket_required=True,
            fabricated_swing_rejected=requested_arc,
            reason="cavity_pocket_or_kind",
        )

    if raw_kind in {"robe_slider", "wardrobe_slider", "sliding_robe"} or (
        has_parallel_tracks and raw_kind in {"robe", "wardrobe", "cupboard", "sliding"}
    ):
        return OpeningMotionClassification(
            opening_id=opening_id,
            classification="robe_slider",
            has_swing_arc=False,
            has_hinge=False,
            pocket_required=False,
            fabricated_swing_rejected=requested_arc,
            reason="robe_parallel_track_slider",
        )

    if raw_kind in {"sliding_door", "surface_slider", "slider"} or has_parallel_tracks:
        return OpeningMotionClassification(
            opening_id=opening_id,
            classification="surface_slider",
            has_swing_arc=False,
            has_hinge=False,
            pocket_required=False,
            fabricated_swing_rejected=requested_arc,
            reason="parallel_track_slider",
        )

    if raw_kind in {"open_passage", "cased_opening", "archway", "opening", "void"} or (
        not has_door_leaf and source_arc is None
    ):
        return OpeningMotionClassification(
            opening_id=opening_id,
            classification="open_passage",
            has_swing_arc=False,
            has_hinge=False,
            pocket_required=False,
            fabricated_swing_rejected=requested_arc,
            reason="open_passage_no_leaf",
        )

    swing_res = resolve_native_door_swing(opening)
    return OpeningMotionClassification(
        opening_id=opening_id,
        classification="hinged_door",
        has_swing_arc=swing_res.render_swing_arc,
        has_hinge=swing_res.swing_source_verified,
        pocket_required=False,
        fabricated_swing_rejected=False,
        reason=swing_res.reason,
    )


# ---------------------------------------------------------------------------
# AG43: Local figured opening widths
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FiguredOpeningWidthBinding:
    opening_id: str
    host_wall_id: str
    traced_width_m: float
    bound_width_m: float
    source_callout_id: Optional[str]
    bound_from_figured: bool
    host_wall_preserved: bool
    reason: str


def bind_local_figured_opening_width(
    opening: Dict[str, Any],
    host_wall: Dict[str, Any],
    figured_callouts: Sequence[Dict[str, Any]],
    *,
    max_callout_distance_m: float = 0.65,
    max_width_delta_ratio: float = 0.25,
) -> FiguredOpeningWidthBinding:
    """Bind a local figured opening width callout to an opening without mutating the host wall."""
    opening_id = str(opening.get("id", "opening"))
    host_wall_id = str(host_wall.get("id", "wall"))
    o_start = tuple(opening.get("start", (0.0, 0.0)))
    o_end = tuple(opening.get("end", (0.0, 0.0)))
    traced_width = _dist(o_start, o_end)
    o_mid: Point2D = ((o_start[0] + o_end[0]) * 0.5, (o_start[1] + o_end[1]) * 0.5)

    w_start = tuple(host_wall.get("start", (0.0, 0.0)))
    w_end = tuple(host_wall.get("end", (0.0, 0.0)))
    host_length = float(host_wall.get("length_m", _dist(w_start, w_end)))

    best_callout: Optional[Dict[str, Any]] = None
    best_dist = float("inf")

    for callout in figured_callouts:
        scope = str(callout.get("scope", "opening")).strip().lower()
        if scope in {"overall", "wall_total", "room"}:
            continue
        pos = callout.get("position")
        if not (isinstance(pos, (list, tuple)) and len(pos) == 2):
            continue
        c_pt: Point2D = (float(pos[0]), float(pos[1]))
        d = _dist(c_pt, o_mid)
        if d > max_callout_distance_m:
            continue
        val_mm = callout.get("value_mm")
        if val_mm is None:
            continue
        val_m = float(val_mm) / 1000.0
        if val_m <= 0.0 or val_m >= host_length:
            continue
        if traced_width > 1e-6:
            delta_ratio = abs(val_m - traced_width) / traced_width
            if delta_ratio > max_width_delta_ratio:
                continue
        if d < best_dist:
            best_dist = d
            best_callout = callout

    if best_callout is None:
        return FiguredOpeningWidthBinding(
            opening_id=opening_id,
            host_wall_id=host_wall_id,
            traced_width_m=round(traced_width, 4),
            bound_width_m=round(traced_width, 4),
            source_callout_id=None,
            bound_from_figured=False,
            host_wall_preserved=True,
            reason="no_matching_local_opening_callout",
        )

    bound_m = float(best_callout["value_mm"]) / 1000.0
    return FiguredOpeningWidthBinding(
        opening_id=opening_id,
        host_wall_id=host_wall_id,
        traced_width_m=round(traced_width, 4),
        bound_width_m=round(bound_m, 4),
        source_callout_id=str(best_callout.get("id", "callout")),
        bound_from_figured=True,
        host_wall_preserved=True,
        reason="local_figured_width_bound",
    )


# ---------------------------------------------------------------------------
# AG44: Genuine dimension endpoints / conflicting chains
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DimensionChainAudit:
    status: str  # valid | broken_endpoint | abstain_conflict
    chain_totals_mm: Dict[str, float]
    broken_links: Tuple[str, ...] = ()
    conflicting_pairs: Tuple[Tuple[str, str, float], ...] = ()


def validate_dimension_chain_endpoints(
    chains: Dict[str, Sequence[Dict[str, Any]]],
    *,
    endpoint_tol_m: float = 0.02,
    agreement_tol_mm: float = 15.0,
) -> DimensionChainAudit:
    """Validate endpoint continuity within each chain and detect conflicting parallel chains."""
    broken: List[str] = []
    totals: Dict[str, float] = {}
    spans: Dict[str, Tuple[Point2D, Point2D]] = {}

    for chain_id, segments in chains.items():
        if not segments:
            broken.append(f"{chain_id}:empty")
            continue
        total_mm = 0.0
        for idx, seg in enumerate(segments):
            total_mm += float(seg.get("value_mm", 0.0))
            if idx > 0:
                prev_end = tuple(segments[idx - 1]["end"])
                curr_start = tuple(seg["start"])
                if _dist(prev_end, curr_start) > endpoint_tol_m:
                    broken.append(f"{chain_id}:gap_at_{idx}")
        totals[chain_id] = round(total_mm, 2)
        first_start = (float(segments[0]["start"][0]), float(segments[0]["start"][1]))
        last_end = (float(segments[-1]["end"][0]), float(segments[-1]["end"][1]))
        spans[chain_id] = (first_start, last_end)

    if broken:
        return DimensionChainAudit(
            status="broken_endpoint",
            chain_totals_mm=totals,
            broken_links=tuple(broken),
        )

    # Compare parallel chains spanning matching start/end projection anchors.
    conflicts: List[Tuple[str, str, float]] = []
    chain_ids = sorted(spans.keys())
    for i in range(len(chain_ids)):
        for j in range(i + 1, len(chain_ids)):
            c1, c2 = chain_ids[i], chain_ids[j]
            s1, e1 = spans[c1]
            s2, e2 = spans[c2]
            u1 = _unit(e1[0] - s1[0], e1[1] - s1[1])
            u2 = _unit(e2[0] - s2[0], e2[1] - s2[1])
            if u1 is None or u2 is None:
                continue
            if abs(_cross(u1, u2)) > 0.05:
                continue  # Not parallel
            # Check longitudinal projection alignment of endpoints along u1.
            p1_start = _dot(s1, u1)
            p1_end = _dot(e1, u1)
            p2_start = _dot(s2, u1)
            p2_end = _dot(e2, u1)
            lo1, hi1 = min(p1_start, p1_end), max(p1_start, p1_end)
            lo2, hi2 = min(p2_start, p2_end), max(p2_start, p2_end)
            if abs(lo1 - lo2) <= endpoint_tol_m and abs(hi1 - hi2) <= endpoint_tol_m:
                diff_mm = abs(totals[c1] - totals[c2])
                if diff_mm > agreement_tol_mm:
                    conflicts.append((c1, c2, round(diff_mm, 2)))

    if conflicts:
        return DimensionChainAudit(
            status="abstain_conflict",
            chain_totals_mm=totals,
            conflicting_pairs=tuple(conflicts),
        )

    return DimensionChainAudit(
        status="valid",
        chain_totals_mm=totals,
    )


# ---------------------------------------------------------------------------
# AG45: Authenticated net wall faces (zero double-deduction)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NetWallFaceResult:
    wall_id: str
    wall_length_m: float
    wall_height_m: float
    gross_wall_area_m2: float
    deducted_opening_area_m2: float
    net_wall_area_m2: float
    accepted_opening_ids: Tuple[str, ...]
    rejected_opening_ids: Tuple[str, ...]
    overlap_vetoed_ids: Tuple[str, ...]
    audit_ok: bool


def calculate_authenticated_net_wall_face(
    wall: Dict[str, Any],
    hosted_openings: Sequence[Dict[str, Any]],
    *,
    overlap_tol_m: float = 0.01,
) -> NetWallFaceResult:
    """Compute authenticated single-face net wall area with overlap veto and zero double-deduction."""
    wall_id = str(wall.get("id", "wall"))
    w_start = tuple(wall.get("start", (0.0, 0.0)))
    w_end = tuple(wall.get("end", (0.0, 0.0)))
    length_m = float(wall.get("length_m", _dist(w_start, w_end)))
    height_m = float(wall.get("height_m", 2.4))
    gross_area = max(0.0, length_m * height_m)

    accepted_ids: List[str] = []
    rejected_ids: List[str] = []
    overlap_vetoed_ids: List[str] = []
    accepted_intervals: List[Tuple[float, float, float]] = []  # (offset_start, offset_end, height)

    # Sort deterministically by offset along wall then opening id.
    sorted_openings = sorted(
        hosted_openings,
        key=lambda o: (float(o.get("offset_m", 0.0)), str(o.get("id", ""))),
    )

    for opening in sorted_openings:
        oid = str(opening.get("id", "opening"))
        if str(opening.get("host_wall_id", "")) != wall_id:
            rejected_ids.append(oid)
            continue
        if not bool(opening.get("host_verified", True)):
            rejected_ids.append(oid)
            continue

        offset_m = float(opening.get("offset_m", 0.0))
        width_m = float(opening.get("width_m", 0.0))
        op_height_m = min(height_m, max(0.0, float(opening.get("height_m", 0.0))))
        if width_m <= 0.0 or op_height_m <= 0.0:
            rejected_ids.append(oid)
            continue

        o_lo = max(0.0, offset_m)
        o_hi = min(length_m, offset_m + width_m)
        if o_hi <= o_lo:
            rejected_ids.append(oid)
            continue

        # Check overlap against already accepted hosted openings to prevent double-deduction.
        overlaps = any(
            min(o_hi, prev_hi) - max(o_lo, prev_lo) > overlap_tol_m
            for prev_lo, prev_hi, _ in accepted_intervals
        )
        if overlaps:
            overlap_vetoed_ids.append(oid)
            continue

        accepted_intervals.append((o_lo, o_hi, op_height_m))
        accepted_ids.append(oid)

    deducted = sum((hi - lo) * h for lo, hi, h in accepted_intervals)
    net_area = max(0.0, gross_area - deducted)

    return NetWallFaceResult(
        wall_id=wall_id,
        wall_length_m=round(length_m, 4),
        wall_height_m=round(height_m, 4),
        gross_wall_area_m2=round(gross_area, 4),
        deducted_opening_area_m2=round(deducted, 4),
        net_wall_area_m2=round(net_area, 4),
        accepted_opening_ids=tuple(accepted_ids),
        rejected_opening_ids=tuple(rejected_ids),
        overlap_vetoed_ids=tuple(overlap_vetoed_ids),
        audit_ok=(len(overlap_vetoed_ids) == 0 and net_area >= 0.0),
    )
