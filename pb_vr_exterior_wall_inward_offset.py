"""Place VR exterior wall centrelines inside the traced outer face.

The source-native trace follows the building's OUTER face. A wall drawn on
that line with its centreline on the face puts half its thickness outside
the building and leaves a thin un-walled strip inside. This module keeps the
traced face fixed and moves each exterior segment inward by half its
thickness.

Thickness comes from the original source only when a native exterior wall
fill runs flush with the traced face on the inside of that edge
(``source_wall_band``). Without it, a consistent clearance between the traced
face and the adjacent traced room edge may set the depth
(``room_clearance_vr_only``); otherwise the caller's default is used and marked
``provisional_default_vr_only``. Neither is source or measurement authority:
both are VR geometry only. No coordinates, names or expected values of any job
are used.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

THICKNESS_SOURCE_WALL_BAND = "source_wall_band"
THICKNESS_SOURCE_APERTURE_SPAN = "source_wall_band_across_aperture"
THICKNESS_PROVISIONAL_DEFAULT = "provisional_default_vr_only"
THICKNESS_MIXED = "mixed_source_and_provisional_vr_only"
THICKNESS_ROOM_CLEARANCE = "room_clearance_vr_only"
SOURCE_THICKNESS_AUTHORITIES = frozenset({THICKNESS_SOURCE_WALL_BAND, THICKNESS_SOURCE_APERTURE_SPAN})
VR_ONLY_THICKNESS_AUTHORITIES = frozenset({THICKNESS_PROVISIONAL_DEFAULT, THICKNESS_ROOM_CLEARANCE, THICKNESS_MIXED})

# A band face must lie on the traced face to within this (pt).
_FACE_TOL_PT = 0.6
# Source bands must cover at least this fraction of the traced edge.
_MIN_COVERAGE = 0.5
# An aperture span must stay on its wall's face line to within this (pt).
_APERTURE_LINE_TOL_PT = 1.0
# Flanking wall bands must agree on depth to within this fraction.
_APERTURE_DEPTH_AGREEMENT = 0.1
# Adjacent edges closer to parallel than this (|sin|) do not mitre.
_PARALLEL_SIN = 0.05
# A mitre point further than this multiple of the offset is discarded.
_MITRE_LIMIT = 3.0
# Room-clearance sampling: edge-end share skipped (corners), samples per edge,
# minimum share of samples that must reach a room, trimmed spread allowed (m).
_CLEARANCE_END_SKIP = 0.15
_CLEARANCE_SAMPLES = 15
_CLEARANCE_MIN_HIT = 0.5
_CLEARANCE_MAX_SPREAD_M = 0.03

Point = tuple[float, float]


def signed_ring_area(points: Sequence[Point]) -> float:
    n = len(points)
    return 0.5 * sum(
        points[i][0] * points[(i + 1) % n][1] - points[(i + 1) % n][0] * points[i][1]
        for i in range(n)
    )


def inward_normal(p0: Point, p1: Point, orientation: float) -> Point | None:
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length = math.hypot(dx, dy)
    if length <= 1e-12:
        return None
    # Positive signed area: the interior lies on the left of each edge.
    nx, ny = -dy / length, dx / length
    return (nx, ny) if orientation > 0 else (-nx, -ny)


def dark_fill_rect(row: Any) -> tuple[float, float, float, float] | None:
    if not isinstance(row, Mapping):
        return None
    fill = row.get("fill")
    if not isinstance(fill, (tuple, list)) or len(fill) < 3:
        return None
    try:
        if max(float(v) for v in fill[:3]) >= 0.3:
            return None
        x0, y0, x1, y1 = (float(v) for v in row["rect"])
    except (KeyError, TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (x0, y0, x1, y1)) or x1 <= x0 or y1 <= y0:
        return None
    return x0, y0, x1, y1


def authenticated_edge_thickness_pt(
    p0: Point,
    p1: Point,
    inward: Point,
    band_rects: Sequence[tuple[float, float, float, float]],
) -> float | None:
    """Length-weighted median depth of source wall fills flush with this edge.

    Only axis-aligned edges are authenticated (source fills are rectangles).
    A fill qualifies when its outer face lies on the traced face and it
    extends inward from it. Coverage below ``_MIN_COVERAGE`` abstains.
    """
    horizontal = abs(p1[1] - p0[1]) <= 1e-6 and abs(p1[0] - p0[0]) > 1e-6
    vertical = abs(p1[0] - p0[0]) <= 1e-6 and abs(p1[1] - p0[1]) > 1e-6
    if not (horizontal or vertical):
        return None
    if horizontal:
        lo, hi = sorted((p0[0], p1[0]))
        face = p0[1]
        sign = 1.0 if inward[1] > 0 else -1.0
    else:
        lo, hi = sorted((p0[1], p1[1]))
        face = p0[0]
        sign = 1.0 if inward[0] > 0 else -1.0
    samples: list[tuple[float, float]] = []
    for x0, y0, x1, y1 in band_rects:
        if horizontal:
            a, b = x0, x1
            near, far = (y0, y1) if sign > 0 else (y1, y0)
        else:
            a, b = y0, y1
            near, far = (x0, x1) if sign > 0 else (x1, x0)
        overlap = min(hi, b) - max(lo, a)
        if overlap <= 0 or abs(near - face) > _FACE_TOL_PT:
            continue
        depth = (far - face) * sign
        if depth <= 0:
            continue
        samples.append((depth, overlap))
    covered = sum(w for _, w in samples)
    if not samples or covered < _MIN_COVERAGE * (hi - lo):
        return None
    samples.sort()
    half, acc = 0.5 * covered, 0.0
    for depth, weight in samples:
        acc += weight
        if acc >= half:
            return depth
    return samples[-1][0]


def _line_intersection(a0: Point, ad: Point, b0: Point, bd: Point) -> Point | None:
    cross = ad[0] * bd[1] - ad[1] * bd[0]
    la, lb = math.hypot(*ad), math.hypot(*bd)
    if la <= 1e-12 or lb <= 1e-12 or abs(cross) / (la * lb) < _PARALLEL_SIN:
        return None
    t = ((b0[0] - a0[0]) * bd[1] - (b0[1] - a0[1]) * bd[0]) / cross
    return a0[0] + t * ad[0], a0[1] + t * ad[1]


def inward_offset_ring_edges(
    points: Sequence[Point],
    offsets: Sequence[float],
) -> list[tuple[Point, Point] | None]:
    """Offset each edge ``i`` (points[i] -> points[i+1], ring closed) inward.

    ``offsets[i]`` is the inward distance of edge ``i``. Each edge end is the
    mitre with its neighbour's offset line, or the plainly offset vertex when
    the two are near-parallel or the mitre runs away. Returns one
    ``(start, end)`` per edge, ``None`` for a degenerate edge.
    """
    n = len(points)
    if n < 3 or len(offsets) != n:
        raise ValueError("ring_needs_three_points_and_one_offset_per_edge")
    orientation = signed_ring_area(points)
    if abs(orientation) <= 1e-12:
        raise ValueError("degenerate_ring")
    normals = [inward_normal(points[i], points[(i + 1) % n], orientation) for i in range(n)]
    lines: list[tuple[Point, Point] | None] = []
    for i in range(n):
        nv = normals[i]
        if nv is None:
            lines.append(None)
            continue
        p0, p1 = points[i], points[(i + 1) % n]
        d = offsets[i]
        lines.append(((p0[0] + nv[0] * d, p0[1] + nv[1] * d), (p1[0] - p0[0], p1[1] - p0[1])))

    def _neighbour(i: int, step: int) -> int | None:
        for k in range(1, n):
            j = (i + step * k) % n
            if lines[j] is not None:
                return j
        return None

    out: list[tuple[Point, Point] | None] = []
    for i in range(n):
        if lines[i] is None:
            out.append(None)
            continue
        base, direction = lines[i]
        nv = normals[i]
        d = offsets[i]
        p0, p1 = points[i], points[(i + 1) % n]
        plain_start = (p0[0] + nv[0] * d, p0[1] + nv[1] * d)
        plain_end = (p1[0] + nv[0] * d, p1[1] + nv[1] * d)
        limit = _MITRE_LIMIT * max(d, 1e-9)
        start, end = plain_start, plain_end
        prev_i, next_i = _neighbour(i, -1), _neighbour(i, 1)
        if prev_i is not None and prev_i != i:
            hit = _line_intersection(lines[prev_i][0], lines[prev_i][1], base, direction)
            if hit is not None and math.dist(hit, plain_start) <= limit:
                start = hit
        if next_i is not None and next_i != i:
            hit = _line_intersection(base, direction, lines[next_i][0], lines[next_i][1])
            if hit is not None and math.dist(hit, plain_end) <= limit:
                end = hit
        out.append((start, end))
    return out


def _axis_line(p0: Point, p1: Point) -> tuple[str, float] | None:
    if abs(p1[1] - p0[1]) <= 1e-6 and abs(p1[0] - p0[0]) > 1e-6:
        return "h", p0[1]
    if abs(p1[0] - p0[0]) <= 1e-6 and abs(p1[1] - p0[1]) > 1e-6:
        return "v", p0[0]
    return None


def inherit_aperture_span_thickness(
    ring: Sequence[Point],
    thickness_pt: Sequence[float | None],
    min_len_pt: float,
) -> list[tuple[float | None, str | None]]:
    """Source depth for an unauthenticated edge that spans an aperture in one wall.

    Walking both ways along the ring over short jogs and other unauthenticated
    edges on the same face line (within ``_APERTURE_LINE_TOL_PT``), the first
    full edge reached must be source-authenticated, on that line, and both
    sides must agree on depth. Anything else (a corner, a different face, a
    disagreement, no authenticated flank) abstains. Returns per edge
    ``(depth, authority)``; ``(None, None)`` where nothing is inherited.
    """
    n = len(ring)
    out: list[tuple[float | None, str | None]] = [(None, None)] * n
    for i in range(n):
        if thickness_pt[i] is not None:
            continue
        a, b = ring[i], ring[(i + 1) % n]
        if math.dist(a, b) < min_len_pt:
            continue
        line = _axis_line(a, b)
        if line is None:
            continue
        flanks: list[float] = []
        for step in (-1, 1):
            found = None
            for k in range(1, n):
                j = (i + step * k) % n
                pa, pb = ring[j], ring[(j + 1) % n]
                if math.dist(pa, pb) < min_len_pt:
                    continue
                other = _axis_line(pa, pb)
                if other is None or other[0] != line[0] or abs(other[1] - line[1]) > _APERTURE_LINE_TOL_PT:
                    break
                if thickness_pt[j] is not None:
                    found = thickness_pt[j]
                    break
            if found is None:
                break
            flanks.append(found)
        if len(flanks) == 2 and abs(flanks[0] - flanks[1]) <= _APERTURE_DEPTH_AGREEMENT * max(flanks):
            out[i] = (0.5 * (flanks[0] + flanks[1]), THICKNESS_SOURCE_APERTURE_SPAN)
    return out


def merged_thickness_authority(values: Sequence[str]) -> str:
    """Authority of a wall merged from pieces; source only if every piece is source."""
    vals = {v for v in values if v}
    if not vals:
        return ""
    if vals <= SOURCE_THICKNESS_AUTHORITIES:
        return THICKNESS_SOURCE_WALL_BAND if THICKNESS_SOURCE_WALL_BAND in vals else THICKNESS_SOURCE_APERTURE_SPAN
    if vals == {THICKNESS_PROVISIONAL_DEFAULT}:
        return THICKNESS_PROVISIONAL_DEFAULT
    if vals == {THICKNESS_ROOM_CLEARANCE}:
        return THICKNESS_ROOM_CLEARANCE
    if vals & SOURCE_THICKNESS_AUTHORITIES and vals & VR_ONLY_THICKNESS_AUTHORITIES:
        return THICKNESS_MIXED
    if THICKNESS_MIXED in vals:
        return THICKNESS_MIXED
    if vals <= {THICKNESS_PROVISIONAL_DEFAULT, THICKNESS_ROOM_CLEARANCE}:
        # No source piece: the conservative VR-only label.
        return THICKNESS_PROVISIONAL_DEFAULT
    return sorted(vals)[0]


def room_clearance_edge_thickness_pt(
    p0: Point,
    p1: Point,
    inward: Point,
    room_rings: Sequence[Sequence[Point]],
    *,
    min_pt: float,
    max_pt: float,
    m_per_pt: float,
) -> float | None:
    """Depth from the traced face to the adjacent room edge, or ``None``.

    Rays are cast inward from ``_CLEARANCE_SAMPLES`` points along the edge,
    skipping ``_CLEARANCE_END_SKIP`` at each end so corners never decide. A
    ray's clearance is its distance to the first room boundary it meets within
    ``max_pt``. Abstains when fewer than ``_CLEARANCE_MIN_HIT`` of the samples
    reach a room (missing room, openings), when the middle of the hits spreads
    more than ``_CLEARANCE_MAX_SPREAD_M`` (ambiguous room edge), or when the
    median clearance falls outside ``[min_pt, max_pt]``. VR geometry only.
    """
    from shapely.geometry import LineString, Polygon
    from shapely.ops import unary_union

    length = math.dist(p0, p1)
    if length <= 1e-9 or not room_rings or m_per_pt <= 0:
        return None
    polys = []
    for ring in room_rings:
        if len(ring) >= 3:
            poly = Polygon(ring).buffer(0)
            if not poly.is_empty:
                polys.append(poly)
    if not polys:
        return None
    boundary = unary_union(polys).boundary
    ux, uy = (p1[0] - p0[0]) / length, (p1[1] - p0[1]) / length
    hits: list[float] = []
    for k in range(_CLEARANCE_SAMPLES):
        t = _CLEARANCE_END_SKIP + (1.0 - 2.0 * _CLEARANCE_END_SKIP) * k / max(1, _CLEARANCE_SAMPLES - 1)
        sx, sy = p0[0] + ux * length * t, p0[1] + uy * length * t
        ray = LineString([(sx, sy), (sx + inward[0] * max_pt * 1.5, sy + inward[1] * max_pt * 1.5)])
        cut = ray.intersection(boundary)
        if cut.is_empty:
            continue
        pts = list(getattr(cut, "geoms", [cut]))
        d = min(math.dist((sx, sy), (q.coords[0][0], q.coords[0][1])) for q in pts)
        hits.append(d)
    if len(hits) < _CLEARANCE_MIN_HIT * _CLEARANCE_SAMPLES:
        return None
    hits.sort()
    trim = len(hits) // 5
    core = hits[trim:len(hits) - trim] if len(hits) - 2 * trim >= 3 else hits
    if (core[-1] - core[0]) * m_per_pt > _CLEARANCE_MAX_SPREAD_M:
        return None
    depth = core[len(core) // 2]
    if not (min_pt <= depth <= max_pt):
        return None
    return depth
