"""Doorway closures from source-drawn door swings: a quarter-circle swing arc plus its drawn door leaf.

Why this exists. A plan draws a hinged door as a gap in the wall, a straight door leaf in the OPEN position and a
quarter-circle arc swept from the open leaf back to the CLOSED position. The room-region shadow
(``pb_structural_room_region_shadow``) closes a room only across a gap that the structural reader typed as two facing ends
of one wall face. A doorway whose jamb is a T-junction (a short wall stub on one side and the face of a crossing wall on the
other) is not two facing ends of one face, so it stays open and the room leaks into its neighbour. The swing itself is the
source's own statement of where the doorway is: hinge at the arc centre, closed leaf from the hinge to the arc end that has
no leaf drawn along it.

What it does. From native drawings it reads every dark cubic Bezier piece whose control polygon is a circular arc (the centre
is where the normals at both ends meet, both ends are the same distance from it and the curve midpoint is on that circle),
joins pieces of one path that continue the same circle, and keeps arcs that sweep a quarter turn. For each it looks for the
drawn leaf: a straight native segment along the hinge-to-end ray, at least most of the radius long. When exactly one end has
a leaf, the other end is the closed position and the closure is the chord hinge -> closed end. No leaf, or a leaf on both
ends, abstains with a reason: nothing is guessed.

What it does not do. It reads no tag, schedule, layer name, colour list, project name or expected size, and it uses no
drawing scale: every tolerance is relative to the arc's own radius. It does not decide door type, width, frame or host, and
it publishes no opening or room authority. A closure is evidence that one named doorway exists, for topology only.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pb_migration_contracts import stable_contract_id

DOOR_SWING_CLOSURE_SCHEMA_VERSION = "1.0.0"

MAX_DARK_CHANNEL = 0.65                 # stroke darker than this on every channel (unknown colour counts as dark)
CIRCLE_RADIUS_REL_TOL = 0.03            # the two end radii and the midpoint radius agree to 3 %
CENTRE_JOIN_REL_TOL = 0.03              # two pieces continue one circle when their centres agree to 3 % of the radius
QUARTER_SWEEP_MIN_DEG = 84.0
QUARTER_SWEEP_MAX_DEG = 96.0
MIN_RADIUS_PT = 4.0                     # below this an arc is lettering or a fillet, never a swing at any plan scale
MAX_RADIUS_PT = 400.0
LEAF_ANGLE_TOL_DEG = 3.0
LEAF_OFFSET_REL = 0.08                  # leaf lines lie within 8 % of the radius of the hinge -> end ray (double-line leaves)
LEAF_MIN_COVER_REL = 0.7                # and cover at least 70 % of it
LEAF_OVERRUN_REL = 0.12
MAX_ARC_PIECES = 200_000
MAX_INPUT_PRIMITIVES = 2_000_000        # drawing items + native segments read in one call; above it the whole call abstains
LEAF_HEAVIER_WIDTH_RATIO = 1.5          # when both ends carry a radial line, the leaf is the clearly heavier one
LEAF_DARKER_STEP = 0.25

REASON_NO_LEAF = "door_swing_without_drawn_leaf"
REASON_LEAF_BOTH_ENDS = "door_swing_leaf_on_both_ends"
REASON_INPUT_TOO_LARGE = "door_swing_input_exceeds_primitive_budget"


@dataclass(frozen=True)
class DoorSwingClosure:
    closure_id: str
    hinge: tuple[float, float]
    closed_end: tuple[float, float]
    open_end: tuple[float, float]
    radius_pt: float
    sweep_deg: float
    arc_path_index: int
    leaf_primitive_ids: tuple[str, ...]


@dataclass(frozen=True)
class DoorSwingAbstention:
    hinge: tuple[float, float]
    radius_pt: float
    arc_path_index: int
    reason: str


@dataclass(frozen=True)
class DoorSwingClosureReport:
    closures: tuple[DoorSwingClosure, ...]
    abstentions: tuple[DoorSwingAbstention, ...]
    arc_piece_count: int
    reason_codes: tuple[str, ...] = ()
    conflicting_primitive_ids: tuple[str, ...] = ()   # one id carried by segments with different geometry or paint: never a leaf
    schema_version: str = DOOR_SWING_CLOSURE_SCHEMA_VERSION
    topology_only: bool = True
    opening_authority_granted: bool = False


def _xy(point: Any) -> tuple[float, float] | None:
    try:
        x, y = float(point.x), float(point.y)
    except AttributeError:
        try:
            x, y = float(point[0]), float(point[1])
        except (TypeError, IndexError, ValueError):
            return None
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    return x, y


def _channels(value: Any) -> tuple[float, ...] | None:
    """Colour channels as finite floats in [0, 1]; None for anything malformed (text, NaN, out of range, empty)."""
    if isinstance(value, (str, bytes)):
        return None
    try:
        raw = list(value) if not isinstance(value, (int, float)) else [value]
    except TypeError:
        return None
    out = []
    for channel in raw:
        if isinstance(channel, bool):
            return None
        try:
            number = float(channel)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(number) or not 0.0 <= number <= 1.0:
            return None
        out.append(number)
    return tuple(out) if out else None


def _dark(color: Any) -> bool:
    """Unknown colour (None) counts as dark; a malformed colour is never dark."""
    if color is None:
        return True
    values = _channels(color)
    return values is not None and max(values) <= MAX_DARK_CHANNEL


def _bezier(p: Sequence[tuple[float, float]], t: float) -> tuple[float, float]:
    u = 1.0 - t
    a, b, c, d = u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t
    return (a * p[0][0] + b * p[1][0] + c * p[2][0] + d * p[3][0], a * p[0][1] + b * p[1][1] + c * p[2][1] + d * p[3][1])


def _circular_piece(p: Sequence[tuple[float, float]]) -> tuple[tuple[float, float], float] | None:
    """Centre and radius of a cubic piece that is a circular arc, else None."""
    p0, p1, p2, p3 = p
    t0 = (p1[0] - p0[0], p1[1] - p0[1])
    t3 = (p3[0] - p2[0], p3[1] - p2[1])
    if math.hypot(*t0) < 1e-9 or math.hypot(*t3) < 1e-9:
        return None
    # Normals: p0 + s * n0 and p3 + u * n3 with n = perpendicular of the tangent.
    n0 = (-t0[1], t0[0])
    n3 = (-t3[1], t3[0])
    det = n0[0] * (-n3[1]) - n0[1] * (-n3[0])
    if abs(det) < 1e-12:
        return None
    rx, ry = p3[0] - p0[0], p3[1] - p0[1]
    s = (rx * (-n3[1]) - ry * (-n3[0])) / det
    centre = (p0[0] + s * n0[0], p0[1] + s * n0[1])
    r0 = math.dist(centre, p0)
    r3 = math.dist(centre, p3)
    rm = math.dist(centre, _bezier(p, 0.5))
    radius = (r0 + r3) / 2.0
    if radius <= 0.0:
        return None
    if max(abs(r0 - radius), abs(r3 - radius), abs(rm - radius)) > CIRCLE_RADIUS_REL_TOL * radius:
        return None
    return centre, radius


def _angle(centre: tuple[float, float], p: tuple[float, float]) -> float:
    return math.atan2(p[1] - centre[1], p[0] - centre[0])


def _sweep_deg(centre: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    d = abs(_angle(centre, b) - _angle(centre, a)) % (2 * math.pi)
    return math.degrees(min(d, 2 * math.pi - d))


def _arcs_from_drawings(drawings: Sequence[Any]) -> tuple[list[tuple[int, tuple[float, float], float, tuple[float, float], tuple[float, float]]], int]:
    """(path index, centre, radius, start, end) for each run of circular pieces of one path that continue one circle."""
    arcs = []
    pieces_seen = 0
    for index, row in enumerate(drawings):
        if not isinstance(row, Mapping) or not _dark(row.get("color")):
            continue
        run: list[Any] | None = None                # [centre, radius, start, end]
        for item in row.get("items") or ():
            if not item or item[0] != "c" or len(item) < 5:
                if run is not None:
                    arcs.append((index, run[0], run[1], run[2], run[3]))
                    run = None
                continue
            pieces_seen += 1
            if pieces_seen > MAX_ARC_PIECES:
                return [], pieces_seen                  # over budget: no partial result (the caller abstains)
            pts = [_xy(q) for q in item[1:5]]
            if any(q is None for q in pts):
                continue
            circ = _circular_piece(pts)                 # type: ignore[arg-type]
            if circ is None:
                if run is not None:
                    arcs.append((index, run[0], run[1], run[2], run[3]))
                    run = None
                continue
            centre, radius = circ
            if (run is not None and math.dist(run[3], pts[0]) <= CENTRE_JOIN_REL_TOL * radius
                    and math.dist(run[0], centre) <= CENTRE_JOIN_REL_TOL * radius
                    and abs(run[1] - radius) <= CENTRE_JOIN_REL_TOL * radius):
                run[3] = pts[3]
                continue
            if run is not None:
                arcs.append((index, run[0], run[1], run[2], run[3]))
            run = [centre, radius, pts[0], pts[3]]
        if run is not None:
            arcs.append((index, run[0], run[1], run[2], run[3]))
    return arcs, pieces_seen


def _circle_through(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> tuple[tuple[float, float], float] | None:
    d = 2.0 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-9:
        return None
    a2, b2, c2 = a[0] ** 2 + a[1] ** 2, b[0] ** 2 + b[1] ** 2, c[0] ** 2 + c[1] ** 2
    ux = (a2 * (b[1] - c[1]) + b2 * (c[1] - a[1]) + c2 * (a[1] - b[1])) / d
    uy = (a2 * (c[0] - b[0]) + b2 * (a[0] - c[0]) + c2 * (b[0] - a[0])) / d
    return (ux, uy), math.dist((ux, uy), a)


def _polyline_arc(points: Sequence[tuple[float, float]]) -> tuple[tuple[float, float], float] | None:
    """Centre and radius when every vertex of a chord chain lies on one circle and the chain turns one way."""
    if len(points) < 4:
        return None
    circ = _circle_through(points[0], points[len(points) // 2], points[-1])
    if circ is None:
        return None
    centre, radius = circ
    if radius <= 0.0 or any(abs(math.dist(centre, p) - radius) > CIRCLE_RADIUS_REL_TOL * radius for p in points):
        return None
    angles = [_angle(centre, p) for p in points]
    steps = [((b - a + math.pi) % (2 * math.pi)) - math.pi for a, b in zip(angles, angles[1:])]
    if not (all(s > 0 for s in steps) or all(s < 0 for s in steps)):
        return None
    if any(abs(s) > math.radians(30.0) for s in steps):          # a chord of more than 30 degrees is not an arc drawing
        return None
    return centre, radius


def _single_line(row: Any) -> tuple[tuple[float, float], tuple[float, float]] | None:
    if not isinstance(row, Mapping) or row.get("fill") is not None or not _dark(row.get("color")):
        return None
    items = row.get("items") or ()
    if len(items) != 1 or not items[0] or items[0][0] != "l" or len(items[0]) < 3:
        return None
    a, b = _xy(items[0][1]), _xy(items[0][2])
    if a is None or b is None or math.dist(a, b) <= 0.0:
        return None
    return a, b


def _segmented_arcs(drawings: Sequence[Any]) -> list[tuple[int, tuple[float, float], float, tuple[float, float], tuple[float, float]]]:
    """Arcs drawn as consecutive single-line paths (or one path of line items) whose ends meet and whose vertices lie on one
    circle. The chain is read in source order only: lines are never re-ordered to fit a circle."""
    chains: list[tuple[int, list[tuple[float, float]]]] = []
    current: list[tuple[float, float]] = []
    start_index = -1
    last_index = -2
    join = 0.25
    for index, row in enumerate(drawings):
        line = _single_line(row)
        if line is not None and current and index == last_index + 1 and math.dist(current[-1], line[0]) <= join:
            current.append(line[1])
            last_index = index
            continue
        if len(current) >= 5:
            chains.append((start_index, current))
        current, start_index, last_index = ([line[0], line[1]], index, index) if line is not None else ([], -1, -2)
        if line is None and isinstance(row, Mapping) and _dark(row.get("color")) and row.get("fill") is None:
            items = row.get("items") or ()
            pts: list[tuple[float, float]] = []
            ok = len(items) >= 4
            for item in items:
                if not ok:
                    break
                if not item or item[0] != "l" or len(item) < 3:
                    ok = False
                    break
                a, b = _xy(item[1]), _xy(item[2])
                if a is None or b is None or (pts and math.dist(pts[-1], a) > join):
                    ok = False
                    break
                if not pts:
                    pts.append(a)
                pts.append(b)
            if ok and len(pts) >= 5:
                chains.append((index, pts))
    if len(current) >= 5:
        chains.append((start_index, current))
    arcs = []
    for index, pts in chains:
        fitted = _polyline_arc(pts)
        if fitted is not None:
            arcs.append((index, fitted[0], fitted[1], pts[0], pts[-1]))
    return arcs


def _segment_paint(segment: Mapping[str, Any]) -> tuple[float, float] | None:
    """(darkness, width) of a visibly stroked segment; None for an unpainted edge (a fill-only mask or box edge) and for
    malformed paint (a non-numeric, non-finite or out-of-range colour or width): unreadable paint is never a door leaf.

    Segments that carry no paint fields at all (callers that pass bare geometry) count as visible with unknown weight."""
    if "stroke" not in segment and "width" not in segment:
        return (1.0, 0.0)
    stroke = segment.get("stroke")
    if stroke is None:
        return None
    values = _channels(stroke)
    if values is None or max(values) > MAX_DARK_CHANNEL:
        return None
    width_raw = segment.get("width")
    if width_raw is None:
        width = 0.0
    else:
        if isinstance(width_raw, bool):
            return None
        try:
            width = float(width_raw)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(width) or width < 0.0:
            return None
    return (1.0 - max(values), width)


def _heavier(a: tuple[float, float], b: tuple[float, float]) -> bool:
    """Paint ``a`` is unambiguously heavier than ``b``: at least as dark and clearly wider, or clearly darker and as wide."""
    return (a[0] >= b[0] and a[1] >= LEAF_HEAVIER_WIDTH_RATIO * b[1] and a[1] > b[1]) or (
        a[0] >= b[0] + LEAF_DARKER_STEP and a[1] >= b[1])


def _segment_points(segment: Mapping[str, Any]) -> tuple[float, float, float, float] | None:
    try:
        vals = tuple(float(segment[k]) for k in ("x1", "y1", "x2", "y2"))
    except (KeyError, TypeError, ValueError):
        return None
    return vals if all(math.isfinite(v) for v in vals) else None


def _leaf_ids(hinge: tuple[float, float], end: tuple[float, float], radius: float,
              lines: Sequence[tuple[str, tuple[float, float, float, float]]]) -> tuple[str, ...]:
    ux, uy = (end[0] - hinge[0]) / radius, (end[1] - hinge[1]) / radius
    offset_tol = max(0.5, LEAF_OFFSET_REL * radius)
    out = []
    for ident, (x1, y1, x2, y2) in lines:
        length = math.hypot(x2 - x1, y2 - y1)
        if length < LEAF_MIN_COVER_REL * radius:
            continue
        cross = abs(((x2 - x1) * uy - (y2 - y1) * ux) / length)
        if cross > math.sin(math.radians(LEAF_ANGLE_TOL_DEG)):
            continue
        d1 = abs((x1 - hinge[0]) * uy - (y1 - hinge[1]) * ux)
        d2 = abs((x2 - hinge[0]) * uy - (y2 - hinge[1]) * ux)
        if max(d1, d2) > offset_tol:
            continue
        a = (x1 - hinge[0]) * ux + (y1 - hinge[1]) * uy
        b = (x2 - hinge[0]) * ux + (y2 - hinge[1]) * uy
        lo, hi = min(a, b), max(a, b)
        if lo < -LEAF_OVERRUN_REL * radius or hi > (1.0 + LEAF_OVERRUN_REL) * radius:
            continue
        if min(hi, radius) - max(lo, 0.0) < LEAF_MIN_COVER_REL * radius:
            continue
        out.append(ident)
    return tuple(sorted(out))


def door_swing_closures(drawings: Sequence[Any], segments: Sequence[Mapping[str, Any]]) -> DoorSwingClosureReport:
    """See the module docstring. ``segments`` are the page's native straight segments (``id``, ``x1``..``y2``) in the same
    frame as ``drawings``. Deterministic and independent of input order."""
    total = len(segments)
    for row in drawings:
        items = row.get("items") if isinstance(row, Mapping) else None
        total += len(items) if isinstance(items, (list, tuple)) else 1
        if total > MAX_INPUT_PRIMITIVES:
            break
    if total > MAX_INPUT_PRIMITIVES:
        return DoorSwingClosureReport((), (), 0, (REASON_INPUT_TOO_LARGE,))
    arcs, pieces = _arcs_from_drawings(drawings)
    if pieces > MAX_ARC_PIECES:
        return DoorSwingClosureReport((), (), pieces, (REASON_INPUT_TOO_LARGE,))
    arcs = arcs + _segmented_arcs(drawings)
    readings: dict[str, set] = {}
    for position, segment in enumerate(segments):
        if not isinstance(segment, Mapping):
            continue
        pts = _segment_points(segment)
        weight = _segment_paint(segment)
        ident = segment.get("id")
        key = str(ident) if ident not in (None, "") else f"anon:{position}"
        readings.setdefault(key, set()).add((pts, weight))
    # One id read twice the same way is one primitive; one id carrying different geometry or paint is a conflict, and neither
    # reading can be a leaf (choosing one would depend on input order).
    conflicting = tuple(sorted(k for k, seen in readings.items() if len(seen) > 1))
    lines: list[tuple[str, tuple[float, float, float, float]]] = []
    paint: dict[str, tuple[float, float]] = {}
    for key, seen in readings.items():
        if len(seen) != 1:
            continue
        pts, weight = next(iter(seen))
        if pts is None or weight is None:
            continue
        lines.append((key, pts))
        paint[key] = weight
    lines.sort()
    # Bucket lines on a coarse grid so each arc only examines nearby lines.
    cell = 64.0
    grid: dict[tuple[int, int], list[int]] = {}
    for k, (_, (x1, y1, x2, y2)) in enumerate(lines):
        for gx in range(int(min(x1, x2) // cell), int(max(x1, x2) // cell) + 1):
            for gy in range(int(min(y1, y2) // cell), int(max(y1, y2) // cell) + 1):
                grid.setdefault((gx, gy), []).append(k)

    closures: dict[str, DoorSwingClosure] = {}
    abstentions: list[DoorSwingAbstention] = []
    for index, centre, radius, start, end in arcs:
        if not (MIN_RADIUS_PT <= radius <= MAX_RADIUS_PT):
            continue
        sweep = _sweep_deg(centre, start, end)
        if not (QUARTER_SWEEP_MIN_DEG <= sweep <= QUARTER_SWEEP_MAX_DEG):
            continue
        reach = radius * (1.0 + LEAF_OVERRUN_REL)
        near: set = set()
        for gx in range(int((centre[0] - reach) // cell), int((centre[0] + reach) // cell) + 1):
            for gy in range(int((centre[1] - reach) // cell), int((centre[1] + reach) // cell) + 1):
                near.update(grid.get((gx, gy), ()))
        local = [lines[k] for k in sorted(near)]
        leaf_start = _leaf_ids(centre, start, radius, local)
        leaf_end = _leaf_ids(centre, end, radius, local)
        hinge = (round(centre[0], 3), round(centre[1], 3))
        if leaf_start and leaf_end:
            # A lighter radial line on the closed side (a closed-position or frame line) does not make two leaves.
            w_start = max(paint[i] for i in leaf_start)
            w_end = max(paint[i] for i in leaf_end)
            if _heavier(w_start, w_end):
                leaf_end = ()
            elif _heavier(w_end, w_start):
                leaf_start = ()
        if bool(leaf_start) == bool(leaf_end):
            abstentions.append(DoorSwingAbstention(hinge, round(radius, 3), index,
                                                   REASON_LEAF_BOTH_ENDS if leaf_start else REASON_NO_LEAF))
            continue
        open_end, closed_end, leaf = (start, end, leaf_start) if leaf_start else (end, start, leaf_end)
        closed = (round(closed_end[0], 3), round(closed_end[1], 3))
        opened = (round(open_end[0], 3), round(open_end[1], 3))
        closure_id = stable_contract_id("door_swing_closure", {"hinge": list(hinge), "closed": list(closed)})
        found = DoorSwingClosure(closure_id, hinge, closed, opened, round(radius, 3), round(sweep, 2), index, leaf)
        held = closures.get(closure_id)
        # The same swing read twice (a cubic and a segmented copy): keep one by content, never by which came first.
        if held is None or (found.leaf_primitive_ids, found.radius_pt, found.sweep_deg, found.open_end) < (
                held.leaf_primitive_ids, held.radius_pt, held.sweep_deg, held.open_end):
            closures[closure_id] = found
    abstentions.sort(key=lambda a: (a.hinge, a.radius_pt, a.reason))
    return DoorSwingClosureReport(tuple(closures[k] for k in sorted(closures)), tuple(abstentions), pieces,
                                  conflicting_primitive_ids=conflicting)
