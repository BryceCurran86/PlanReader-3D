"""Shadow-only rejection of unsupported rectangular boundary detours.

Owner defect #4443: morphological / approximated exterior contours sometimes
insert two box-shaped excursions where one continuous source wall face exists.
Antenna-spike pruning alone cannot remove a wider rectangular U-detour.

This module collapses an axis-aligned rectangular detour only when the three
outer sides lack continuous source wall-ink coverage. Genuine alcoves whose
paired faces are painted in the original remain. Candidate/ABSTAIN only —
never FIRM, never customer area, never a second scale resolver.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Mapping, Sequence, Tuple

Point = Tuple[float, float]
Segment = Tuple[float, float, float, float]


@dataclass(frozen=True)
class RectangularDetourCollapseReceipt:
    original_vertex_count: int
    repaired_vertex_count: int
    collapsed_detour_count: int
    polygon_pdf_pts: Tuple[Point, ...]
    reason_codes: Tuple[str, ...]
    commercial_publishable: bool = False
    measurement_authorized: bool = False

    def to_dict(self) -> Mapping[str, object]:
        return {
            "original_vertex_count": self.original_vertex_count,
            "repaired_vertex_count": self.repaired_vertex_count,
            "collapsed_detour_count": self.collapsed_detour_count,
            "polygon_pdf_pts": [list(p) for p in self.polygon_pdf_pts],
            "reason_codes": list(self.reason_codes),
            "commercial_publishable": False,
            "measurement_authorized": False,
        }


# Consecutive vertices this close are float noise (a repeated closing vertex, or a sub-millipoint step in native
# ink); anything farther apart is a real edge.
_CLOSING_DUPLICATE_PT = 1e-3


def _dist(a: Point, b: Point) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _drop_near_duplicate_vertices(pts: Sequence[Point]) -> list[Point]:
    """Merge every cyclic run of consecutive near-duplicate vertices into one vertex.

    The kept vertex is the lexicographically smallest of its run, so the result does not depend on which vertex
    the caller's ring starts at or on its direction. Dropping only a duplicate that straddles the ring start (the
    old rule) removed a real sub-millipoint ink step for some starts and kept it for others.
    """
    n = len(pts)
    if n < 2:
        return list(pts)
    starts = [i for i in range(n) if _dist(pts[i - 1], pts[i]) > _CLOSING_DUPLICATE_PT]
    if not starts:
        return [min(pts)]
    out: list[Point] = []
    for start in starts:
        run = [pts[start]]
        j = (start + 1) % n
        while j != start and _dist(pts[j - 1], pts[j]) <= _CLOSING_DUPLICATE_PT:
            run.append(pts[j])
            j = (j + 1) % n
        out.append(min(run))
    return out


def _axis_aligned(a: Point, b: Point, tol: float) -> bool:
    return abs(a[0] - b[0]) <= tol or abs(a[1] - b[1]) <= tol


def _segment_covered_by_wall_ink(
    a: Point,
    b: Point,
    members: Sequence[Segment],
    *,
    alignment_tolerance_pt: float,
    gap_merge_pt: float | None = None,
    end_slack_pt: float | None = None,
) -> bool:
    """True when original wall strokes continuously occupy the full segment face.

    ``gap_merge_pt`` tolerates CAD dash fragmentation along an otherwise painted
    face; ``end_slack_pt`` tolerates short unpainted run-in/run-out at the
    sample ends (dashed faces often start a few pt inside the sample window).
    Both default to the alignment window so callers keep prior behaviour.
    """
    ax, ay = a
    bx, by = b
    vx, vy = bx - ax, by - ay
    length = math.hypot(vx, vy)
    if not math.isfinite(length) or length <= 0.0:
        return False
    ux, uy = vx / length, vy / length
    merge_pt = (
        float(gap_merge_pt)
        if gap_merge_pt is not None
        else float(alignment_tolerance_pt)
    )
    slack_pt = (
        float(end_slack_pt)
        if end_slack_pt is not None
        else float(alignment_tolerance_pt)
    )
    intervals: list[tuple[float, float]] = []
    for x1, y1, x2, y2 in members:
        offsets = (
            abs((x1 - ax) * uy - (y1 - ay) * ux),
            abs((x2 - ax) * uy - (y2 - ay) * ux),
        )
        if max(offsets) > alignment_tolerance_pt:
            continue
        p, q = sorted(
            (
                (x1 - ax) * ux + (y1 - ay) * uy,
                (x2 - ax) * ux + (y2 - ay) * uy,
            )
        )
        lo, hi = max(0.0, p), min(length, q)
        if hi > lo:
            intervals.append((lo, hi))
    if not intervals:
        return False
    intervals.sort()
    start, stop = intervals[0]
    for lo, hi in intervals[1:]:
        if lo > stop + merge_pt:
            if start <= slack_pt and stop >= length - slack_pt:
                return True
            start, stop = lo, hi
        else:
            stop = max(stop, hi)
    return start <= slack_pt and stop >= length - slack_pt


def _is_axis_aligned_u_detour(
    a: Point,
    b: Point,
    c: Point,
    d: Point,
    *,
    snap_pt: float,
    min_depth_pt: float,
    min_width_pt: float,
) -> bool:
    """Detect A-B-C-D as an axis-aligned rectangular U (out, across, back)."""
    if not (
        _axis_aligned(a, b, snap_pt)
        and _axis_aligned(b, c, snap_pt)
        and _axis_aligned(c, d, snap_pt)
    ):
        return False
    # Sides a-b and c-d must be parallel and opposite the across edge b-c.
    ab_vert = abs(a[0] - b[0]) <= snap_pt
    cd_vert = abs(c[0] - d[0]) <= snap_pt
    bc_horiz = abs(b[1] - c[1]) <= snap_pt
    if ab_vert and cd_vert and bc_horiz:
        # Vertical returns + horizontal far face; base a-d lies on one horizontal face.
        if abs(a[1] - d[1]) > snap_pt * 2:
            return False
        if abs(a[0] - b[0]) > snap_pt or abs(d[0] - c[0]) > snap_pt:
            return False
        depth = abs(((b[1] + c[1]) * 0.5) - ((a[1] + d[1]) * 0.5))
        width = abs(a[0] - d[0])
        return depth >= min_depth_pt and width >= min_width_pt
    ab_horiz = abs(a[1] - b[1]) <= snap_pt
    cd_horiz = abs(c[1] - d[1]) <= snap_pt
    bc_vert = abs(b[0] - c[0]) <= snap_pt
    if ab_horiz and cd_horiz and bc_vert:
        # Horizontal returns + vertical far face; base a-d lies on one vertical face.
        if abs(a[0] - d[0]) > snap_pt * 2:
            return False
        if abs(a[1] - b[1]) > snap_pt or abs(d[1] - c[1]) > snap_pt:
            return False
        depth = abs(((b[0] + c[0]) * 0.5) - ((a[0] + d[0]) * 0.5))
        width = abs(a[1] - d[1])
        return depth >= min_depth_pt and width >= min_width_pt
    return False


def _detour_supported_by_wall_ink(
    a: Point,
    b: Point,
    c: Point,
    d: Point,
    members: Sequence[Segment],
    *,
    alignment_tolerance_pt: float,
) -> bool:
    """Genuine alcove: at least the two side faces (or far face + one side) painted."""
    sides = (
        _segment_covered_by_wall_ink(a, b, members, alignment_tolerance_pt=alignment_tolerance_pt),
        _segment_covered_by_wall_ink(b, c, members, alignment_tolerance_pt=alignment_tolerance_pt),
        _segment_covered_by_wall_ink(c, d, members, alignment_tolerance_pt=alignment_tolerance_pt),
    )
    # Paired wall faces for a real recess: both returns, or far face with either return.
    return (sides[0] and sides[2]) or (sides[1] and (sides[0] or sides[2]))


def wall_ink_segments_from_drawings(
    drawings: Sequence[Mapping[str, object]],
) -> Tuple[Segment, ...]:
    """Extract axis-ish dark/wall-layer line endpoints for face-coverage proofs."""
    from pb_layered_wall_doorway_room_ring_shadow import (
        _source_wall_ink_candidate_drawings,
    )

    filtered, _count, _green = _source_wall_ink_candidate_drawings(drawings)
    out: list[Segment] = []
    for row in filtered:
        for item in row.get("items", ()) or ():
            if not item or item[0] != "l":
                continue
            p, q = item[1], item[2]
            try:
                x1, y1 = float(p.x), float(p.y)
                x2, y2 = float(q.x), float(q.y)
            except (AttributeError, TypeError, ValueError):
                continue
            if not all(math.isfinite(v) for v in (x1, y1, x2, y2)):
                continue
            if math.hypot(x2 - x1, y2 - y1) < 1e-6:
                continue
            out.append((x1, y1, x2, y2))
    return tuple(out)


def _collinear_through(prev_p: Point, curr_p: Point, next_p: Point, *, tol: float) -> bool:
    """True when ``curr_p`` only splits one straight axis-aligned run ``prev_p -> next_p``.

    The point must lie on the shared horizontal or vertical line (within ``tol``) and between its neighbours along
    that line, so a backtracking spike or a jog wider than ``tol`` is never treated as a split.
    """
    if abs(prev_p[0] - curr_p[0]) <= tol and abs(curr_p[0] - next_p[0]) <= tol:
        low, high = sorted((prev_p[1], next_p[1]))
        return low - tol <= curr_p[1] <= high + tol and high - low > tol
    if abs(prev_p[1] - curr_p[1]) <= tol and abs(curr_p[1] - next_p[1]) <= tol:
        low, high = sorted((prev_p[0], next_p[0]))
        return low - tol <= curr_p[0] <= high + tol and high - low > tol
    return False


def _corner_vertex_indices(pts: Sequence[Point], *, tol: float) -> list[int]:
    """Indices of vertices that change direction; collinear splits of one straight run are skipped."""
    n = len(pts)
    return [
        i for i in range(n)
        if not _collinear_through(pts[(i - 1) % n], pts[i], pts[(i + 1) % n], tol=tol)
    ]


def _polygon_bbox(pts: Sequence[Point]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _orthogonal_corner(a: Point, b: Point, c: Point, d: Point, *, snap_pt: float) -> Point | None:
    """Intersection of axis-aligned AB and CD when they are perpendicular faces.

    A face's axis is its DOMINANT direction: within ``snap_pt`` across and longer along. A piece shorter than the
    snap in both axes (for example a collinear split of a recess return) is not also read as the perpendicular face,
    which used to fabricate an orthogonal corner and cut a painted recess's far corner into a diagonal.
    """
    def horizontal(p: Point, q: Point) -> bool:
        return abs(p[1] - q[1]) <= snap_pt and abs(p[0] - q[0]) > abs(p[1] - q[1])

    def vertical(p: Point, q: Point) -> bool:
        return abs(p[0] - q[0]) <= snap_pt and abs(p[1] - q[1]) > abs(p[0] - q[0])

    ab_horiz = horizontal(a, b)
    ab_vert = vertical(a, b)
    cd_horiz = horizontal(c, d)
    cd_vert = vertical(c, d)
    if ab_horiz and cd_vert:
        return (c[0], a[1])
    if ab_vert and cd_horiz:
        return (a[0], c[1])
    return None


def _near_corner_face_supported(
    far: Point,
    near: Point,
    members: Sequence[Segment],
    *,
    alignment_tolerance_pt: float,
    sample_pt: float = 24.0,
) -> bool:
    """True when painted wall ink covers a short run of the face ending at ``near``.

    CAD exterior faces are often dashed; merge gaps up to 4 pt so a painted
    west/north meeting is not rejected solely for stroke fragmentation.
    """
    length = _dist(far, near)
    if not math.isfinite(length) or length <= 0.0:
        return False
    span = min(sample_pt, length)
    t = span / length
    start = (
        near[0] - t * (near[0] - far[0]),
        near[1] - t * (near[1] - far[1]),
    )
    face_slack = max(alignment_tolerance_pt, 4.0)
    return _segment_covered_by_wall_ink(
        start,
        near,
        members,
        alignment_tolerance_pt=alignment_tolerance_pt,
        gap_merge_pt=face_slack,
        end_slack_pt=face_slack,
    )


def collapse_unsupported_rectangular_detours(
    vertices: Sequence[Point],
    wall_segments: Sequence[Segment],
    *,
    snap_tolerance_pt: float = 2.5,
    alignment_tolerance_pt: float = 0.5,
    min_depth_pt: float = 8.0,
    min_width_pt: float = 8.0,
    max_depth_fraction: float = 0.28,
    max_width_fraction: float = 0.35,
    max_unmatched_stub_pt: float = 8.0,
    max_tip_excursion_pt: float = 24.0,
) -> RectangularDetourCollapseReceipt:
    """Replace unsupported A-B-C-D rectangular boxes with the base chord A-D.

    Also collapses zero-width antenna spikes (A -> tip -> A') already within snap,
    short morphological corner stubs with no wall-ink owner (Acacia p2 NE), and
    short outward tip excursions past a painted orthogonal corner even when a tip
    stroke exists (Acacia p2 NW path 6044 beyond west/north meeting).
    Does not invent walls; does not authorize measurement.
    """
    pts = [(float(x), float(y)) for x, y in vertices]
    # Only float-noise duplicates (a repeated closing vertex, a sub-millipoint ink step) are merged, wherever they
    # sit in the ring. A genuine short face within the snap of the ring start used to be dropped too, so the
    # result depended on which vertex the caller's ring started at.
    pts = _drop_near_duplicate_vertices(pts)
    original = len(pts)
    if original < 4:
        return RectangularDetourCollapseReceipt(
            original_vertex_count=original,
            repaired_vertex_count=original,
            collapsed_detour_count=0,
            polygon_pdf_pts=tuple(pts),
            reason_codes=("contour_too_small_for_detour_audit",),
        )

    reasons: list[str] = []
    collapsed = 0
    changed = True
    minx, miny, maxx, maxy = _polygon_bbox(pts)
    bbox_w = max(maxx - minx, 1.0)
    bbox_h = max(maxy - miny, 1.0)
    # Iterate until stable: collapsing one box can expose another.
    while changed and len(pts) >= 4:
        changed = False
        n = len(pts)
        # Pass 1: antenna spikes (prev ≈ next).
        for i in range(n):
            prev_p = pts[(i - 1) % n]
            curr_p = pts[i]
            next_p = pts[(i + 1) % n]
            if _dist(prev_p, next_p) <= snap_tolerance_pt and _dist(prev_p, curr_p) > snap_tolerance_pt:
                pts.pop(i)
                collapsed += 1
                reasons.append("collapsed_antenna_spike_without_base_separation")
                changed = True
                break
        if changed:
            continue
        # Pass 1b: short morphological corner stub / outward tip between two
        # perpendicular wall-ink faces. Replace B-C with their orthogonal corner.
        n = len(pts)
        for i in range(n):
            a = pts[i]
            b = pts[(i + 1) % n]
            c = pts[(i + 2) % n]
            d = pts[(i + 3) % n]
            stub_len = _dist(b, c)
            if stub_len <= 0.0 or stub_len >= max_tip_excursion_pt:
                continue
            # B-C lying on the same straight run as A-B or C-D is a split piece of that face, not a stub between
            # two faces. Reading it as a stub made the result depend on the ring's direction: one traversal saw the
            # split and cut a corner, the reverse traversal did not.
            if _collinear_through(a, b, c, tol=alignment_tolerance_pt) or _collinear_through(
                b, c, d, tol=alignment_tolerance_pt
            ):
                continue
            corner = _orthogonal_corner(a, b, c, d, snap_pt=snap_tolerance_pt)
            if corner is None:
                continue
            stub_covered = _segment_covered_by_wall_ink(
                b, c, wall_segments,
                alignment_tolerance_pt=alignment_tolerance_pt,
            )
            tip = b if _dist(b, corner) >= _dist(c, corner) else c
            inner = c if tip is b else b
            tip_excursion = _dist(tip, corner)
            inner_near_corner = (
                _dist(inner, corner) <= max(snap_tolerance_pt * 2.0, 4.0)
            )
            # Cases:
            # - unmatched short stub (<8pt): morphological NE corner cut
            # - tip excursion: one vertex near the painted orthogonal meeting,
            #   the other past it (Acacia NW). Tip stroke may paint the tip
            #   without covering the diagonal B-C stub continuously; a short
            #   painted chamfer (both ends near corner) must be preserved.
            if stub_covered:
                if tip_excursion < max_unmatched_stub_pt or not inner_near_corner:
                    continue
            elif stub_len < max_unmatched_stub_pt:
                pass  # unmatched short morphological stub
            elif tip_excursion >= max_unmatched_stub_pt and inner_near_corner:
                pass  # uncovered tip stroke past painted corner
            else:
                continue
            # Morphological contour y/x can sit ~1-2 pt off painted faces; use the
            # established 2.5 pt association window only for near-corner face proof.
            face_align = max(alignment_tolerance_pt, snap_tolerance_pt)
            if not _near_corner_face_supported(
                a, corner, wall_segments, alignment_tolerance_pt=face_align,
            ):
                continue
            if not _near_corner_face_supported(
                d, corner, wall_segments, alignment_tolerance_pt=face_align,
            ):
                continue
            # Corner must lie on both face lines within snap (no invented offset).
            if (
                abs(corner[0] - b[0]) > snap_tolerance_pt
                and abs(corner[1] - b[1]) > snap_tolerance_pt
            ):
                continue
            if (
                abs(corner[0] - c[0]) > snap_tolerance_pt
                and abs(corner[1] - c[1]) > snap_tolerance_pt
            ):
                continue
            skip = {(i + 1) % n, (i + 2) % n}
            rebuilt: list[Point] = []
            for index, point in enumerate(pts):
                if index in skip:
                    if index == (i + 1) % n:
                        rebuilt.append((round(corner[0], 3), round(corner[1], 3)))
                    continue
                rebuilt.append(point)
            pts = rebuilt
            collapsed += 1
            tip_excursion_collapse = (
                tip_excursion >= max_unmatched_stub_pt and inner_near_corner
            )
            reasons.append(
                "collapsed_outward_corner_tip_excursion"
                if tip_excursion_collapse
                else "collapsed_unmatched_morphological_corner_stub"
            )
            changed = True
            break
        if changed:
            continue
        # Pass 2: rectangular U-detours lacking wall-ink support.
        n = len(pts)
        for i in range(n):
            a = pts[i]
            b = pts[(i + 1) % n]
            c = pts[(i + 2) % n]
            d = pts[(i + 3) % n]
            if not _is_axis_aligned_u_detour(
                a, b, c, d,
                snap_pt=snap_tolerance_pt,
                min_depth_pt=min_depth_pt,
                min_width_pt=min_width_pt,
            ):
                continue
            # Local excursions only — never collapse a whole envelope face-triple.
            depth = max(
                abs(((b[0] + c[0]) * 0.5) - ((a[0] + d[0]) * 0.5)),
                abs(((b[1] + c[1]) * 0.5) - ((a[1] + d[1]) * 0.5)),
            )
            width = max(abs(a[0] - d[0]), abs(a[1] - d[1]))
            if depth > max_depth_fraction * max(bbox_w, bbox_h):
                continue
            if width > max_width_fraction * max(bbox_w, bbox_h):
                continue
            # It is unsafe to substitute a straight wall simply because a
            # rectangular excursion lacks wall ink. The replacement base must
            # itself be continuously supported by painted source wall strokes;
            # otherwise preserve the geometry as an unresolved candidate.
            if not _segment_covered_by_wall_ink(
                a, d, wall_segments,
                alignment_tolerance_pt=alignment_tolerance_pt,
            ):
                continue
            if _detour_supported_by_wall_ink(
                a, b, c, d, wall_segments,
                alignment_tolerance_pt=alignment_tolerance_pt,
            ):
                continue
            # Drop b and c; keep a and d as the continuous base face.
            # Delete higher index first when they wrap.
            idxs = sorted({(i + 1) % n, (i + 2) % n}, reverse=True)
            for idx in idxs:
                pts.pop(idx)
            collapsed += 1
            reasons.append("collapsed_unsupported_rectangular_detour")
            changed = True
            break
        if changed:
            continue
        # Pass 2b: the same unsupported U-detour whose returns or far face are
        # split by collinear vertices (a contour chained from wall pieces keeps
        # a vertex at every piece joint). Pass 2 only sees four consecutive
        # vertices, so such a box survived. Corners are found on a collinear-
        # reduced view; every gate above is applied unchanged to the corner
        # quadruple, and only the box's own vertices strictly between its two
        # base corners are removed. Runs only when pass 2 found nothing, so any
        # polygon pass 2 already handled is repaired exactly as before.
        corner_indices = _corner_vertex_indices(pts, tol=alignment_tolerance_pt)
        m = len(corner_indices)
        n = len(pts)
        if m >= 6 and m < n:
            for j in range(m):
                ia, ib, ic, i_d = (corner_indices[(j + k) % m] for k in range(4))
                span = (i_d - ia) % n
                if span <= 3:
                    continue                   # an unsplit box is pass 2's case
                a, b, c, d = pts[ia], pts[ib], pts[ic], pts[i_d]
                if not _is_axis_aligned_u_detour(
                    a, b, c, d,
                    snap_pt=snap_tolerance_pt,
                    min_depth_pt=min_depth_pt,
                    min_width_pt=min_width_pt,
                ):
                    continue
                depth = max(
                    abs(((b[0] + c[0]) * 0.5) - ((a[0] + d[0]) * 0.5)),
                    abs(((b[1] + c[1]) * 0.5) - ((a[1] + d[1]) * 0.5)),
                )
                width = max(abs(a[0] - d[0]), abs(a[1] - d[1]))
                if depth > max_depth_fraction * max(bbox_w, bbox_h):
                    continue
                if width > max_width_fraction * max(bbox_w, bbox_h):
                    continue
                if not _segment_covered_by_wall_ink(
                    a, d, wall_segments,
                    alignment_tolerance_pt=alignment_tolerance_pt,
                ):
                    continue
                if _detour_supported_by_wall_ink(
                    a, b, c, d, wall_segments,
                    alignment_tolerance_pt=alignment_tolerance_pt,
                ):
                    continue
                removed = {(ia + k) % n for k in range(1, span)}
                pts = [point for index, point in enumerate(pts) if index not in removed]
                collapsed += 1
                reasons.append("collapsed_unsupported_rectangular_detour_with_split_faces")
                changed = True
                break

    if collapsed and "exterior_contour_candidate_only" not in reasons:
        reasons.append("exterior_contour_candidate_only")
    if not reasons:
        reasons.append("no_unsupported_rectangular_detour")
    return RectangularDetourCollapseReceipt(
        original_vertex_count=original,
        repaired_vertex_count=len(pts),
        collapsed_detour_count=collapsed,
        polygon_pdf_pts=tuple(
            (round(x, 3), round(y, 3)) for x, y in pts
        ),
        reason_codes=tuple(dict.fromkeys(reasons)),
    )
