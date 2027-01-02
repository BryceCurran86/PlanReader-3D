"""CL16/CL17: source-neutral swing-door recovery from drawn door-swing arcs.

Floor plans draw a hinged door as a ~90 degree arc centred on the hinge,
usually with a straight leaf line from the hinge. CAD exports encode the arc
either as cubic Bezier segments or, once flattened (for example DocuSign /
outlined-font exports), as a chain of short straight segments. Both encodings
are read the same way:

* every stroked dark path becomes connected vertex chains (cubics sampled);
* a chain is a door swing only if its vertices fit one circle tightly, it
  sweeps 75-105 degrees and its radius is a door leaf width (450-1300 mm at
  the authenticated page scale);
* the hinge (circle centre) must sit on wall ink (heavy face lines or traced
  wall polygons), so tree canopies, toilets and stair arrows never qualify;
* two equal arcs whose free ends meet half-way between their hinges are one
  pair of doors;
* a door closes across a wall aperture, so the closed direction is the arc
  end whose hinge-to-end line lies along a drawn wall gap (from
  :mod:`pb_residential_wall_gap_openings`) on the hinge side. If both or
  neither end match a gap, the arc abstains rather than guessing.

The drawn radius is the measured leaf width. A printed width label near the
door is bound only when it agrees with the drawing (CL17: printed nominal
widths, no invented frame allowance). Nothing here authorises a quantity.
"""
from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from pb_once_per_drawing import once_per_drawing

SWING_DOOR_ARCS_SCHEMA_VERSION = "pb_residential_swing_door_arcs.v1"

MIN_LEAF_MM = 450.0
MAX_LEAF_MM = 1300.0
MIN_SWEEP_DEG = 75.0
MAX_SWEEP_DEG = 105.0
MAX_FIT_RESIDUAL_FRACTION = 0.03
MIN_CHAIN_VERTICES = 5
LEAF_LENGTH_TOLERANCE = 0.12
LEAF_ANGLE_TOLERANCE_DEG = 6.0
HINGE_ON_WALL_MM = 120.0
PRINTED_WIDTH_AGREEMENT_MM = 60.0
_JOIN_TOL_PT = 0.35
PALE_SWING_LIGHTEST = 0.8
_WIDTH_LABEL_RE = re.compile(r"^(?:(\d)\s*/\s*)?(\d{3,4})$")


@dataclass(frozen=True)
class SwingArc:
    centre: tuple[float, float]
    radius_pt: float
    start: tuple[float, float]
    end: tuple[float, float]
    sweep_deg: float
    path_index: int
    member_paths: tuple[int, ...] = ()
    part_open: bool = False      # drawn standing part open; ``end`` is where it would stand fully open, and nothing is drawn there

    @property
    def paths(self) -> tuple[int, ...]:
        """Every native path drawing the arc (one per dash when it is drawn dashed)."""
        return self.member_paths or (self.path_index,)

    @property
    def mid(self) -> tuple[float, float]:
        a0 = math.atan2(self.start[1] - self.centre[1], self.start[0] - self.centre[0])
        a1 = math.atan2(self.end[1] - self.centre[1], self.end[0] - self.centre[0])
        d = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
        am = a0 + d / 2
        return (self.centre[0] + self.radius_pt * math.cos(am), self.centre[1] + self.radius_pt * math.sin(am))


@dataclass
class SwingDoor:
    opening_id: str
    kind: str
    hinge_pts: list[tuple[float, float]]
    closed_line_pdf_pts: tuple[tuple[float, float], tuple[float, float]]
    bounds_pdf_pts: tuple[float, float, float, float]
    measured_leaf_width_mm: float
    measured_opening_width_mm: float
    printed_width_mm: float | None
    printed_label: str | None
    width_reconciliation: str
    arc_path_indices: list[int]
    leaf_path_indices: list[int]
    native_path_ids: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "opening_id": self.opening_id,
            "kind": self.kind,
            "opening_category": "door",
            "detector": "drawn_swing_arc",
            "hinge_pdf_pts": [list(h) for h in self.hinge_pts],
            "closed_line_pdf_pts": [list(p) for p in self.closed_line_pdf_pts],
            "bounds_pdf_pts": [round(v, 3) for v in self.bounds_pdf_pts],
            "measured_leaf_width_mm": round(self.measured_leaf_width_mm, 1),
            "measured_opening_width_mm": round(self.measured_opening_width_mm, 1),
            "printed_width_mm": self.printed_width_mm,
            "printed_label": self.printed_label,
            "width_reconciliation_status": self.width_reconciliation,
            "arc_path_indices": list(self.arc_path_indices),
            "leaf_path_indices": list(self.leaf_path_indices),
            "native_path_ids": list(self.native_path_ids),
            "physical_opening_authenticated": False,
        }


def _xy(p: Any) -> tuple[float, float]:
    try:
        return float(p.x), float(p.y)
    except AttributeError:
        return float(p[0]), float(p[1])


def _cubic(p0, p1, p2, p3, n: int = 8) -> list[tuple[float, float]]:
    out = []
    for i in range(1, n + 1):
        t = i / n
        u = 1 - t
        out.append((
            u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
            u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1],
        ))
    return out


def _is_dark(color: Any, lightest: float = 0.45) -> bool:
    if color is None:
        return False
    try:
        return max(float(c) for c in color) <= lightest
    except TypeError:
        return False


def path_chains(drawings: Sequence[Mapping[str, Any]], lightest: float = 0.45) -> list[tuple[int, list[tuple[float, float]]]]:
    """Connected vertex chains per stroked dark path (Bezier cubics sampled)."""
    chains: list[tuple[int, list[tuple[float, float]]]] = []
    for idx, d in enumerate(drawings):
        if not _is_dark(d.get("color"), lightest):
            continue
        cur: list[tuple[float, float]] = []
        for item in d.get("items") or ():
            op = item[0]
            if op == "l":
                a, b = _xy(item[1]), _xy(item[2])
            elif op == "c" and len(item) >= 5:
                a = _xy(item[1])
                b = None
            else:
                if len(cur) >= 2:
                    chains.append((idx, cur))
                cur = []
                continue
            if cur and math.dist(cur[-1], a) > _JOIN_TOL_PT:
                if len(cur) >= 2:
                    chains.append((idx, cur))
                cur = []
            if not cur:
                cur = [a]
            if op == "l":
                cur.append(b)
            else:
                cur.extend(_cubic(a, _xy(item[2]), _xy(item[3]), _xy(item[4])))
        if len(cur) >= 2:
            chains.append((idx, cur))
    return chains


DASH_MAX_MM = 150.0
DASH_GAP_MAX_MM = 110.0
# A solid arc may be drawn as separate chords that touch: a 1300 mm leaf in eight chords has 255 mm ones.
CHORD_MAX_MM = 270.0
DASH_TURN_MAX_DEG = 35.0
MIN_DASHES = 4


def dash_chains(drawings: Sequence[Mapping[str, Any]], mm_per_pt: float) -> list[tuple[list[int], list[tuple[float, float]]]]:
    """Stitch a curve drawn as separate dash paths back into one polyline.

    A dash is a single dark straight stroke no longer than DASH_MAX_MM. Two
    dashes of the same stroke width and colour link end to start when the
    gap is short, both continue the same heading (within DASH_TURN_MAX_DEG)
    and each is the other's nearest such neighbour. Nothing is invented: the
    polyline's vertices are the dashes' own end points.
    """
    if not mm_per_pt or mm_per_pt <= 0:
        return []
    max_len, max_gap = DASH_MAX_MM / mm_per_pt, DASH_GAP_MAX_MM / mm_per_pt
    max_chord = CHORD_MAX_MM / mm_per_pt
    cos_turn = math.cos(math.radians(DASH_TURN_MAX_DEG))
    dashes: list[tuple[int, tuple[float, float], tuple[float, float], tuple[Any, ...]]] = []
    vertices: dict[int, list[tuple[float, float]]] = {}
    chords: set[int] = set()     # longer than a dash: joined only where the two touch
    for idx, d in enumerate(drawings):
        items = d.get("items") or ()
        if not 1 <= len(items) <= 3 or d.get("fill") is not None or not _is_dark(d.get("color")):
            continue
        if any(it[0] != "l" for it in items):
            continue
        pts = [_xy(items[0][1])]
        for it in items:
            if math.dist(pts[-1], _xy(it[1])) > _JOIN_TOL_PT:
                pts = []
                break
            pts.append(_xy(it[2]))
        if not pts:
            continue  # a dash is one connected stroke
        length = sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
        if 0.05 < length <= max_chord and math.dist(pts[0], pts[-1]) > 0.05:
            if length > max_len:
                chords.add(len(dashes))
            style = (round(float(d.get("width") or 0.0), 2), tuple(round(float(c), 2) for c in d.get("color") or ()))
            vertices[len(dashes)] = pts
            dashes.append((idx, pts[0], pts[-1], style))
    if len(dashes) < MIN_DASHES:
        return []
    cell = max(max_gap, max_len, _JOIN_TOL_PT)
    grid: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for k, (_, a, b, _) in enumerate(dashes):
        for e, p in ((0, a), (1, b)):
            grid.setdefault((int(p[0] // cell), int(p[1] // cell)), []).append((k, e))

    def end_pt(k: int, e: int) -> tuple[float, float]:
        return dashes[k][1] if e == 0 else dashes[k][2]

    def outward(k: int, e: int) -> tuple[float, float]:
        p, q = end_pt(k, e), end_pt(k, 1 - e)
        n = math.dist(p, q)
        return ((p[0] - q[0]) / n, (p[1] - q[1]) / n)

    import numpy as np

    styles: dict[tuple[Any, ...], int] = {}
    ends = np.array([(a[0], a[1], b[0], b[1]) for _, a, b, _ in dashes])
    style_of = np.array([styles.setdefault(d[3], len(styles)) for d in dashes])
    run = ends[:, 2:] - ends[:, :2]
    run = run / np.hypot(run[:, 0], run[:, 1])[:, None]
    around: dict[tuple[int, int], Any] = {}

    def near(gx: int, gy: int):
        """The dash ends in a cell and the eight round it, in the order they are looked at."""
        found = around.get((gx, gy))
        if found is None:
            row = np.array([m for dx in (-1, 0, 1) for dy in (-1, 0, 1) for m in grid.get((gx + dx, gy + dy), ())], dtype=int).reshape(-1, 2)
            j, f = row[:, 0], row[:, 1]
            found = around[(gx, gy)] = (row, np.where(f[:, None] == 0, ends[j, :2], ends[j, 2:]), np.where(f[:, None] == 0, -run[j], run[j]), style_of[j])
        return found

    chosen: dict[tuple[int, int], tuple[int, int] | None] = {}

    def best(k: int, e: int) -> tuple[int, int] | None:
        if (k, e) in chosen:
            return chosen[(k, e)]
        p = end_pt(k, e)
        out = outward(k, e)
        row, at, inward, style = near(int(p[0] // cell), int(p[1] // cell))
        # most are ruled out together, a hair generously; what is left is settled one by one
        off = at - np.array(p)
        gaps = np.hypot(off[:, 0], off[:, 1])
        keep = (style == style_of[k]) & (gaps <= max(max_gap, _JOIN_TOL_PT) + 1e-6) & (-(inward @ np.array(out)) >= cos_turn - 1e-6)
        choice, choice_d = None, None
        for j, f in row[keep].tolist():
            if j == k:
                continue
            q = end_pt(j, f)
            gap = math.dist(p, q)
            if gap > (_JOIN_TOL_PT if k in chords or j in chords else max_gap):
                continue
            other_in = outward(j, f)
            if -(out[0] * other_in[0] + out[1] * other_in[1]) < cos_turn:
                continue
            if gap > 1e-6 and (out[0] * (q[0] - p[0]) + out[1] * (q[1] - p[1])) / gap < cos_turn:
                continue
            if choice_d is None or gap < choice_d:
                choice, choice_d = (j, f), gap
        chosen[(k, e)] = choice
        return choice

    link: dict[tuple[int, int], tuple[int, int]] = {}
    for k in range(len(dashes)):
        for e in (0, 1):
            other = best(k, e)
            if other is not None and best(*other) == (k, e):
                link[(k, e)] = other
    seen: set[int] = set()
    chains: list[tuple[list[int], list[tuple[float, float]]]] = []
    for k in range(len(dashes)):
        if k in seen or ((k, 0) in link and (k, 1) in link):
            continue  # start only from a chain end (closed loops are not door swings)
        e = 0 if (k, 0) not in link else 1
        order, pts = [], []
        cur, entry = k, e
        while cur not in seen:
            seen.add(cur)
            order.append(dashes[cur][0])
            own = vertices[cur]
            pts.extend(own if entry == 0 else own[::-1])
            nxt = link.get((cur, 1 - entry))
            if nxt is None:
                break
            cur, entry = nxt
        if len(order) >= MIN_DASHES:
            chains.append((order, pts))
    return chains


def _fit_circle(pts: Sequence[tuple[float, float]]) -> tuple[float, float, float, float] | None:
    """Kasa algebraic fit; returns (cx, cy, r, rms_residual)."""
    n = len(pts)
    if n < 3:
        return None
    mx = sum(p[0] for p in pts) / n
    my = sum(p[1] for p in pts) / n
    suu = suv = svv = suuu = svvv = suvv = svuu = 0.0
    for x, y in pts:
        u, v = x - mx, y - my
        suu += u * u
        svv += v * v
        suv += u * v
        suuu += u**3
        svvv += v**3
        suvv += u * v * v
        svuu += v * u * u
    det = suu * svv - suv * suv
    if abs(det) < 1e-9:
        return None
    b1 = 0.5 * (suuu + suvv)
    b2 = 0.5 * (svvv + svuu)
    uc = (b1 * svv - b2 * suv) / det
    vc = (suu * b2 - suv * b1) / det
    cx, cy = uc + mx, vc + my
    r = math.sqrt(uc * uc + vc * vc + (suu + svv) / n)
    rms = math.sqrt(sum((math.dist((cx, cy), p) - r) ** 2 for p in pts) / n)
    return cx, cy, r, rms


def _sweep_deg(cx: float, cy: float, pts: Sequence[tuple[float, float]]) -> float:
    total = 0.0
    prev = math.atan2(pts[0][1] - cy, pts[0][0] - cx)
    for p in pts[1:]:
        a = math.atan2(p[1] - cy, p[0] - cx)
        d = (a - prev + math.pi) % (2 * math.pi) - math.pi
        total += d
        prev = a
    return abs(math.degrees(total))


@once_per_drawing
def find_swing_arcs(drawings: Sequence[Mapping[str, Any]], mm_per_pt: float) -> list[SwingArc]:
    """Door swings drawn as dark quarter circles; on a sheet that draws none dark, those drawn in pale grey."""
    return (_without_curved_walls(_swing_arcs(drawings, mm_per_pt), mm_per_pt)
            or _without_curved_walls(_swing_arcs(drawings, mm_per_pt, PALE_SWING_LIGHTEST), mm_per_pt))


CURVED_WALL_MM = (70.0, 270.0)


def _without_curved_walls(arcs: Sequence[SwingArc], mm_per_pt: float) -> list[SwingArc]:
    """Two curves round one centre, a wall's thickness apart and turning through the same corner, are the faces of a curved wall."""
    def faces(a, b):
        if not CURVED_WALL_MM[0] <= abs(a.radius_pt - b.radius_pt) * mm_per_pt <= CURVED_WALL_MM[1] or math.dist(a.centre, b.centre) * mm_per_pt > 10.0:
            return False
        way = lambda arc, end: ((end[0] - arc.centre[0]) / arc.radius_pt, (end[1] - arc.centre[1]) / arc.radius_pt)
        sa, ea, sb, eb = way(a, a.start), way(a, a.end), way(b, b.start), way(b, b.end)
        return min(max(math.dist(sa, sb), math.dist(ea, eb)), max(math.dist(sa, eb), math.dist(ea, sb))) <= 0.05
    return [a for a in arcs if not any(b is not a and faces(a, b) for b in arcs)]


PART_OPEN_DEG = 20.0
ON_THE_LINE_SHARE, LEAF_MEETS_SHARE = 0.06, 0.06


def _doors_drawn_part_open(curves: Sequence[tuple], drawings: Sequence[Mapping[str, Any]]) -> list[SwingArc]:
    """Doors drawn standing part open: a short curve from the closed latch to the end of the leaf, and the leaf back to the hinge.

    Each is given as the quarter circle it is part of. The leaf has to be there, as long as the curve is wide, and the other end
    of the curve has to be level with the hinge: a rounded corner has no leaf, and the sides of a marked angle run on past it.
    """
    if not curves:
        return []
    import numpy as np

    segs = _straight_segments(drawings)
    if not segs:
        return []
    table = np.array([(*a, *b) for _i, a, b in segs], dtype=float)
    out = []
    for (cx, cy), r, first, last, idx in curves:
        near = LEAF_MEETS_SHARE * r
        found = []
        for shut, leaf_end in ((first, last), (last, first)):
            dx, dy = shut[0] - cx, shut[1] - cy
            if min(abs(dx), abs(dy)) > ON_THE_LINE_SHARE * r:
                continue
            from_hinge = [np.hypot(table[:, k] - cx, table[:, k + 1] - cy) <= near for k in (0, 2)]
            at_end = [np.hypot(table[:, k] - leaf_end[0], table[:, k + 1] - leaf_end[1]) <= near for k in (0, 2)]
            leaf = np.flatnonzero(from_hinge[0] & at_end[1] | from_hinge[1] & at_end[0])
            if len(leaf):
                found.append((shut, leaf_end, leaf))
        if len(found) != 1:
            continue
        shut, leaf_end, leaf = found[0]
        level = abs(shut[0] - cx) >= abs(shut[1] - cy)
        side = math.copysign(r, leaf_end[1] - cy if level else leaf_end[0] - cx)
        square = (cx, cy + side) if level else (cx + side, cy)
        out.append(SwingArc((cx, cy), r, shut, square, 90.0, idx, tuple(dict.fromkeys((idx, *(segs[n][0] for n in leaf)))), part_open=True))
    return out


PIECE_DEG, PIECES_MEET_PT = 8.0, 0.5


def _drawn_in_pieces(pieces: Sequence[tuple[int, list[tuple[float, float]], float]], lo: float, hi: float) -> list[SwingArc]:
    """Swings whose curve is drawn as two or three strokes, each too short to be one: they meet end to end and lie on one circle."""
    left, out = [([i], list(pts), r) for i, pts, r in pieces], []
    while left:
        ids, pts, r = left.pop(0)
        grown = True
        while grown and len(ids) < 3:
            grown = False
            for other in left:
                if abs(other[2] - r) > 0.05 * r:
                    continue
                q = other[1]
                ways = [(pts, q), (pts, q[::-1]), (pts[::-1], q), (pts[::-1], q[::-1])]
                meet = [(a, b) for a, b in ways if math.dist(a[-1], b[0]) <= PIECES_MEET_PT]
                if len(meet) != 1:
                    continue
                joined = meet[0][0] + meet[0][1][1:]
                fit = _fit_circle(joined)
                if fit is None or fit[3] > 0.5 * MAX_FIT_RESIDUAL_FRACTION * fit[2] or _sweep_deg(fit[0], fit[1], joined) > MAX_SWEEP_DEG:
                    continue
                ids, pts, r = ids + other[0], joined, fit[2]
                left.remove(other)
                grown = True
                break
        if len(ids) < 2:
            continue
        cx, cy, r, _rms = _fit_circle(pts)
        sweep = _sweep_deg(cx, cy, pts)
        if lo <= r <= hi and MIN_SWEEP_DEG <= sweep <= MAX_SWEEP_DEG:
            out.append(SwingArc((cx, cy), r, pts[0], pts[-1], sweep, ids[0], tuple(ids)))
    return out


def _swing_arcs(drawings: Sequence[Mapping[str, Any]], mm_per_pt: float, lightest: float = 0.45) -> list[SwingArc]:
    arcs: list[SwingArc] = []
    part_open: list[tuple] = []
    pieces: list[tuple[int, list[tuple[float, float]], float]] = []
    lo, hi = MIN_LEAF_MM / mm_per_pt, MAX_LEAF_MM / mm_per_pt
    for idx, pts in path_chains(drawings, lightest):
        if len(pts) < MIN_CHAIN_VERTICES and not any(
            (it[0] == "c") for it in (drawings[idx].get("items") or ())
        ):
            continue
        if len(pts) < 3:
            continue
        fit = _fit_circle(pts)
        if fit is None:
            continue
        cx, cy, r, rms = fit
        if not lo <= r <= hi or rms > MAX_FIT_RESIDUAL_FRACTION * r:
            continue
        sweep = _sweep_deg(cx, cy, pts)
        if PIECE_DEG <= sweep < MIN_SWEEP_DEG:
            pieces.append((idx, list(pts), r))
        if PART_OPEN_DEG <= sweep < MIN_SWEEP_DEG:
            part_open.append(((cx, cy), r, pts[0], pts[-1], idx))
        if not MIN_SWEEP_DEG <= sweep <= MAX_SWEEP_DEG:
            continue
        arcs.append(SwingArc((cx, cy), r, pts[0], pts[-1], sweep, idx))
    for members, pts in dash_chains(drawings, mm_per_pt):
        fit = _fit_circle(pts)
        if fit is None:
            continue
        cx, cy, r, rms = fit
        if not lo <= r <= hi or rms > MAX_FIT_RESIDUAL_FRACTION * r:
            continue
        sweep = _sweep_deg(cx, cy, pts)
        if not MIN_SWEEP_DEG <= sweep <= MAX_SWEEP_DEG:
            continue
        arcs.append(SwingArc((cx, cy), r, pts[0], pts[-1], sweep, members[0], tuple(members)))
    whole = _drawn_in_pieces(pieces, lo, hi)
    used = {i for a in whole for i in a.paths}
    return arcs + whole + _doors_drawn_part_open([c for c in part_open if c[4] not in used], drawings)


@once_per_drawing
def _straight_segments(drawings: Sequence[Mapping[str, Any]]) -> list[tuple[int, tuple[float, float], tuple[float, float]]]:
    segs = []
    for idx, d in enumerate(drawings):
        if not _is_dark(d.get("color")):
            continue
        for item in d.get("items") or ():
            if item[0] == "l":
                segs.append((idx, _xy(item[1]), _xy(item[2])))
    return segs


_last_table: list = [None]


def _segment_table(segs):
    """The segments as one array (path, ax, ay, bx, by), kept while the same list is asked about again for the next arc."""
    import numpy as np

    last = _last_table[0]
    if last is None or last[0] is not segs or last[1] != len(segs):
        last = (segs, len(segs), np.array([(i, a[0], a[1], b[0], b[1]) for i, a, b in segs], dtype=float).reshape(-1, 5))
        if len(segs) >= 500:                                # the few lines round one door are not asked about again
            _last_table[0] = last
    return last[2]


def _leaf_lines(arc: SwingArc, segs, tol_pt: float) -> list[int]:
    """Paths drawing a straight leaf of the arc's radius from the hinge."""
    import numpy as np

    table = _segment_table(segs)
    if not len(table):
        return []
    off = np.abs(table[:, 1:] - np.array([*arc.centre, *arc.centre]))
    reach = tol_pt + 1e-6                                   # only lines with an end near the hinge are tried
    touching = np.flatnonzero((off[:, :2] <= reach).all(axis=1) | (off[:, 2:] <= reach).all(axis=1))
    found = []
    for idx, a, b in (segs[i] for i in touching):
        if idx in arc.paths:
            continue
        for p, q in ((a, b), (b, a)):
            if math.dist(p, arc.centre) <= tol_pt and abs(math.dist(p, q) - arc.radius_pt) <= LEAF_LENGTH_TOLERANCE * arc.radius_pt:
                found.append(idx)
                break
    return sorted(set(found))


LEAF_THICKNESS_MAX_MM = 55.0     # a 35 to 50 mm leaf; the thinnest wall is 70 mm


def leaf_box_paths(arc: SwingArc, segs, tol_pt: float, mm_per_pt: float) -> list[int]:
    """Paths drawing nothing but the sides and ends of the arc's leaf, when it is drawn as a thin box.

    The box's end lies on the wall face beside the hinge, so left in it reads as a piece of wall standing in the doorway.
    """
    thick = LEAF_THICKNESS_MAX_MM / mm_per_pt
    reach = 1.2 * arc.radius_pt + thick
    cx, cy = arc.centre
    import numpy as np

    table = _segment_table(segs)
    if not len(table):
        return []
    within = (np.abs(table[:, 1:] - np.array([cx, cy, cx, cy])) <= reach).all(axis=1)
    by_path: dict[int, list] = {}
    for i in np.flatnonzero(within):
        idx, a, b = segs[i]
        by_path.setdefault(idx, []).append((a, b))
    beyond = by_path.keys() & {int(i) for i in table[~within & np.isin(table[:, 0], list(by_path)), 0]}
    local = [(idx, a, b) for idx, lines in by_path.items() for a, b in lines]
    out: set[int] = set()
    for side in _leaf_lines(arc, local, tol_pt) if local else ():
        for a, b in by_path[side]:
            length = math.dist(a, b)
            if min(math.dist(a, arc.centre), math.dist(b, arc.centre)) > tol_pt or abs(length - arc.radius_pt) > LEAF_LENGTH_TOLERANCE * arc.radius_pt:
                continue
            ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length

            def place(p, a=a, ux=ux, uy=uy):
                return (p[0] - a[0]) * ux + (p[1] - a[1]) * uy, (p[0] - a[0]) * -uy + (p[1] - a[1]) * ux

            near = [(idx, [tuple(map(place, line)) for line in lines]) for idx, lines in by_path.items()
                    if idx not in arc.paths and idx not in beyond]
            for sign in (1.0, -1.0):
                depth = {round(sign * v0, 2) for _i, lines in near for (u0, v0), (u1, v1) in lines
                         if abs(v0 - v1) <= 0.1 and 0.2 < sign * v0 <= thick
                         and min(u0, u1) <= 0.12 * length and max(u0, u1) >= 0.88 * length}
                if not depth:
                    continue
                far = min(depth)
                for idx, lines in near:
                    if all(-0.15 <= sign * v <= far + 0.15 and -0.15 <= u <= length + 0.15 for line in lines for u, v in line):
                        out.add(idx)
    return sorted(out)


GAP_ALONG_SHARE = 0.70
DOOR_GAP_TOLERANCE_MM = 150.0
# places a door may close that are no opening unless a drawn swing confirms them
# an arc may run on to the far face of the wall, so its end sits off the hinge line by up to the wall's thickness
FAR_FACE_SHARE = 0.25
SWING_ONLY_GAPS = ("beside_cross_wall", "between_drawn_jambs")
SIDELIGHT_GLAZED_SHARE = 0.8
SMALL_LEAF_SHARE = 0.2          # of a pair's whole width: 300 beside 1,200
HUNG_OFF_THE_WALL_MM = 90.0      # a door symbol drawn with its hinge standing clear of the wall's face


def _remainder_glazed_share(gap, door_line) -> float:
    """Share of the gap outside the door's closed line covered by thin inner lines."""
    horizontal = gap["axis"] == "horizontal"
    x0, y0, x1, y1 = gap["bounds_pdf_pts"]
    g_lo, g_hi = (x0, x1) if horizontal else (y0, y1)
    k = 0 if horizontal else 1
    d_lo, d_hi = sorted((door_line[0][k], door_line[1][k]))
    rest = [(g_lo, max(g_lo, d_lo)), (min(g_hi, d_hi), g_hi)]
    total = sum(max(0.0, b - a) for a, b in rest)
    if total <= 0:
        return 0.0
    covered = 0.0
    for a, b in rest:
        for ia, ib in gap.get("inner_line_intervals_pdf_pts") or ():
            covered += max(0.0, min(b, ib) - max(a, ia))
    return min(1.0, covered / total)


def _square_to_hinge(centre, end):
    """The arc's end moved onto the hinge line, when it is off it by no more than a wall's thickness."""
    dx, dy = end[0] - centre[0], end[1] - centre[1]
    if abs(dy) <= FAR_FACE_SHARE * abs(dx):
        return end[0], centre[1]
    return (centre[0], end[1]) if abs(dx) <= FAR_FACE_SHARE * abs(dy) else end


def _line_in_gap(p, q, gap, tol: float = 1.0) -> bool:
    """True when segment p->q runs along wall gap *gap* (bounds + axis), or within ``tol`` of it."""
    x0, y0, x1, y1 = gap["bounds_pdf_pts"]
    horizontal = gap["axis"] == "horizontal"
    dx, dy = q[0] - p[0], q[1] - p[1]
    length = math.hypot(dx, dy)
    if length <= 0:
        return False
    if horizontal and abs(dy) > 0.15 * length or (not horizontal) and abs(dx) > 0.15 * length:
        return False
    if horizontal:
        if not (y0 - tol <= (p[1] + q[1]) / 2 <= y1 + tol):
            return False
        lo, hi = sorted((p[0], q[0]))
        g_lo, g_hi = x0, x1
    else:
        if not (x0 - tol <= (p[0] + q[0]) / 2 <= x1 + tol):
            return False
        lo, hi = sorted((p[1], q[1]))
        g_lo, g_hi = y0, y1
    inter = min(hi, g_hi) - max(lo, g_lo)
    return inter >= GAP_ALONG_SHARE * min(hi - lo, g_hi - g_lo)


def _word_value(text: str) -> tuple[int, int] | None:
    m = _WIDTH_LABEL_RE.match(text.strip().replace(" ", ""))
    if not m:
        return None
    leaves = int(m.group(1) or 1)
    width = int(m.group(2))
    if not MIN_LEAF_MM <= width <= MAX_LEAF_MM:
        return None
    return leaves, width


def _bind_printed_width(centre, radius_pt, leaves: int, measured_leaf_mm: float, words, used: set) -> tuple[float | None, str | None]:
    best = None
    for wi, w in enumerate(words or ()):
        if wi in used:
            continue
        val = _word_value(str(w[4]))
        if val is None:
            continue
        n_leaves, width = val
        if n_leaves != leaves:
            continue
        wc = ((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)
        dist = math.dist(wc, centre)
        if dist > 1.4 * radius_pt * leaves:
            continue
        if abs(width - measured_leaf_mm) > PRINTED_WIDTH_AGREEMENT_MM:
            continue
        if best is None or dist < best[0]:
            best = (dist, wi, width, str(w[4]))
    if best is None:
        return None, None
    used.add(best[1])
    return float(best[2]), best[3]


DRAWN_AGAIN_MM = 12.0


def each_drawn_once(arcs: Sequence[SwingArc], mm_per_pt: float) -> list[SwingArc]:
    """A swing drawn again on top of itself is one door, not two that claim the same gap."""
    near, out = DRAWN_AGAIN_MM / mm_per_pt, []
    for a in arcs:
        for i, b in enumerate(out):
            if (math.dist(a.centre, b.centre) <= near and abs(a.radius_pt - b.radius_pt) <= near
                    and min(max(math.dist(a.start, s), math.dist(a.end, e)) for s, e in ((b.start, b.end), (b.end, b.start))) <= 2 * near):
                out[i] = replace(b, member_paths=tuple(dict.fromkeys((*b.paths, *a.paths))))
                break
        else:
            out.append(a)
    return out


SAME_HINGE_MM, SAME_LEAF_SHARE = 100.0, 0.15


def _one_symbol_one_door(groups, gaps, mm_per_pt: float):
    """A leaf drawn with its thickness has two curves about one hinge: both edges of one door, so the one that fits the gap speaks for it."""
    singles: dict[int, list[int]] = {}
    for n, (kind, _members, g) in enumerate(groups):
        singles.setdefault(g, []).append(n if kind == "swing" else -1)
    drop: set[int] = set()
    for g, rows in singles.items():
        if len(rows) < 2 or -1 in rows:
            continue
        (a, end), *rest = [groups[n][1][0] for n in rows]
        if all(math.dist(a.centre, b.centre) * mm_per_pt <= SAME_HINGE_MM and math.dist(end, e) * mm_per_pt <= 2 * SAME_HINGE_MM
               and abs(a.radius_pt - b.radius_pt) <= SAME_LEAF_SHARE * a.radius_pt for b, e in rest):
            best = min(rows, key=lambda n: abs(groups[n][1][0][0].radius_pt * mm_per_pt - float(gaps[g]["gap_width_mm"])))
            drop.update(n for n in rows if n != best)
    return [x for n, x in enumerate(groups) if n not in drop]


def detect_swing_doors(
    drawings: Sequence[Mapping[str, Any]],
    *,
    mm_per_pt: float,
    wall_gaps: Sequence[Mapping[str, Any]] = (),
    words: Sequence[Sequence[Any]] = (),
    region_of_interest: tuple[float, float, float, float] | None = None,
    id_prefix: str = "swing-arc",
) -> dict[str, Any]:
    """Return review-only swing-door openings bound to drawn wall gaps."""
    base = {"schema_version": SWING_DOOR_ARCS_SCHEMA_VERSION, "review_only": True,
            "quantity_authorized": False, "commercial_publishable": False}
    if not mm_per_pt or mm_per_pt <= 0:
        return dict(base, status="ABSTAINED", reason="scale_unauthenticated", arc_count=0, openings=[], abstained_arcs=[])
    arcs = each_drawn_once(find_swing_arcs(drawings, mm_per_pt), mm_per_pt)
    if region_of_interest is not None:
        x0, y0, x1, y1 = region_of_interest
        arcs = [a for a in arcs if x0 <= a.centre[0] <= x1 and y0 <= a.centre[1] <= y1]
    arc_paths = {i for a in arcs for i in a.paths}
    segs = [s for s in _straight_segments(drawings) if s[0] not in arc_paths]
    hinge_tol = max(0.6, 25.0 / mm_per_pt)
    gaps = list(wall_gaps or ())
    abstained: list[dict[str, Any]] = []

    def matching(p, q):
        return [k for k, g in enumerate(gaps) if g.get("gap_kind") not in SWING_ONLY_GAPS and _line_in_gap(p, q, g)]

    def beside(p, q, gap_kind="beside_cross_wall"):
        return [k for k, g in enumerate(gaps) if g.get("gap_kind") == gap_kind and _line_in_gap(p, q, g)
                and abs(float(g["gap_width_mm"]) - math.dist(p, q) * mm_per_pt) <= DOOR_GAP_TOLERANCE_MM]

    used_arcs: set[int] = set()
    groups: list[tuple[str, list, int]] = []
    # 1. Pairs: two arcs whose free ends meet between their hinges, hinge line in a gap.
    for i, a in enumerate(arcs):
        if i in used_arcs:
            continue
        for j in range(i + 1, len(arcs)):
            if j in used_arcs:
                continue
            b = arcs[j]
            both, small = a.radius_pt + b.radius_pt, min(a.radius_pt, b.radius_pt)
            if small < SMALL_LEAF_SHARE * both:
                continue
            span = math.dist(a.centre, b.centre)
            if not 0.9 * both <= span <= 1.1 * both:
                continue
            # a wide leaf and a narrow one meet where their widths say, not half-way
            t = a.radius_pt / both
            mid = tuple(a.centre[n] + t * (b.centre[n] - a.centre[n]) for n in (0, 1))
            tol = max(1.0, 0.1 * small)
            ea = min((a.start, a.end), key=lambda e: math.dist(e, mid))
            eb = min((b.start, b.end), key=lambda e: math.dist(e, mid))
            if math.dist(ea, mid) > tol or math.dist(eb, mid) > tol:
                continue
            m = matching(a.centre, b.centre) or beside(a.centre, b.centre, "between_drawn_jambs")
            if len(m) == 1:
                used_arcs.update({i, j})
                groups.append(("double_swing", [(a, ea), (b, eb)], m[0]))
                break
    # 2. Singles: exactly one arc end closes along a drawn wall gap.
    for i, a in enumerate(arcs):
        if i in used_arcs:
            continue
        m_start = matching(a.centre, a.start)
        m_end = matching(a.centre, a.end)
        if not m_start and not m_end:     # the arc's end may stand off the hinge line
            m_start, m_end = (matching(a.centre, _square_to_hinge(a.centre, e)) for e in (a.start, a.end))
        if not m_start and not m_end:     # no gap between two lengths of wall: hung against a cross wall
            m_start, m_end = beside(a.centre, a.start), beside(a.centre, a.end)
        if not m_start and not m_end:     # a threshold or face line runs across the doorway
            m_start, m_end = (beside(a.centre, _square_to_hinge(a.centre, e), "between_drawn_jambs") for e in (a.start, a.end))
        if not m_start and not m_end:     # the symbol stands just off the face it opens from, before a gap of its own width
            def off_the_face(closed, opened, a=a):
                fits = [k for k, g in enumerate(gaps) if g.get("gap_kind") != "glazed" and _line_in_gap(a.centre, _square_to_hinge(a.centre, closed), g, HUNG_OFF_THE_WALL_MM / mm_per_pt)
                        and -25.0 <= float(g["gap_width_mm"]) - a.radius_pt * mm_per_pt <= DOOR_GAP_TOLERANCE_MM]
                side = lambda g, pt: pt[1] - (g["bounds_pdf_pts"][1] + g["bounds_pdf_pts"][3]) / 2 if g["axis"] == "horizontal" else pt[0] - (g["bounds_pdf_pts"][0] + g["bounds_pdf_pts"][2]) / 2
                return [k for k in fits if side(gaps[k], a.centre) * side(gaps[k], opened) > 0]
            m_start, m_end = off_the_face(a.start, a.end), off_the_face(a.end, a.start)
        if len(m_start) == 1 and not m_end:
            groups.append(("swing", [(a, a.start)], m_start[0]))
        elif len(m_end) == 1 and not m_start:
            groups.append(("swing", [(a, a.end)], m_end[0]))
        else:
            abstained.append({"centre_pdf_pts": [round(v, 3) for v in a.centre],
                              "reason": "no_unique_wall_gap_for_closed_leaf" if not (m_start or m_end) else "closed_direction_ambiguous"})
    # One door per gap: a gap claimed twice abstains both claims.
    groups = _one_symbol_one_door(groups, gaps, mm_per_pt)
    claims: dict[int, int] = {}
    for _, _, g in groups:
        claims[g] = claims.get(g, 0) + 1
    doors: list[SwingDoor] = []
    used_words: set = set()
    for kind, members, g in groups:
        if claims[g] > 1:
            for m in members:
                abstained.append({"centre_pdf_pts": [round(v, 3) for v in m[0].centre], "reason": "wall_gap_claimed_twice"})
            continue
        gap = gaps[g]
        a = members[0][0]
        if kind == "double_swing":
            b = members[1][0]
            line = (a.centre, b.centre)
            leaf_mm = (a.radius_pt + b.radius_pt) / 2 * mm_per_pt
            leaves = 2
        else:
            line = (a.centre, members[0][1])
            leaf_mm = a.radius_pt * mm_per_pt
            leaves = 1
        gap_mm = float(gap["gap_width_mm"])
        door_mm = leaf_mm * leaves
        sidelight_mm = None
        if gap_mm < door_mm - DOOR_GAP_TOLERANCE_MM:
            for m in members:
                abstained.append({"centre_pdf_pts": [round(v, 3) for v in m[0].centre], "reason": "wall_gap_narrower_than_leaf"})
            continue
        if gap_mm > door_mm + DOOR_GAP_TOLERANCE_MM:
            # Only a drawn, glazed remainder (a sidelight) may share the gap.
            glazed = _remainder_glazed_share(gap, line)
            if glazed < SIDELIGHT_GLAZED_SHARE:
                for m in members:
                    abstained.append({"centre_pdf_pts": [round(v, 3) for v in m[0].centre], "reason": "wall_gap_wider_than_leaf_without_drawn_sidelight"})
                continue
            sidelight_mm = round(gap_mm - door_mm, 1)
            kind = kind + "_with_sidelight"
        open_mm = gap_mm if sidelight_mm is None else door_mm
        arc_idx = sorted({i for m in members for i in m[0].paths})
        leaf_idx = sorted({i for m in members for i in _leaf_lines(m[0], segs, hinge_tol)})
        centre = ((line[0][0] + line[1][0]) / 2, (line[0][1] + line[1][1]) / 2)
        printed, label = _bind_printed_width(centre, a.radius_pt, leaves, leaf_mm, words, used_words)
        recon = "printed_nominal_agrees_with_drawn_leaf" if printed else "drawn_leaf_only_no_printed_width"
        doors.append(SwingDoor(
            opening_id="", kind=kind,
            hinge_pts=[tuple(round(v, 3) for v in m[0].centre) for m in members],
            closed_line_pdf_pts=(tuple(round(v, 3) for v in line[0]), tuple(round(v, 3) for v in line[1])),
            bounds_pdf_pts=tuple(gap["bounds_pdf_pts"]), measured_leaf_width_mm=leaf_mm,
            measured_opening_width_mm=open_mm, printed_width_mm=printed, printed_label=label,
            width_reconciliation=recon, arc_path_indices=arc_idx, leaf_path_indices=leaf_idx,
            native_path_ids=sorted(set(arc_idx + leaf_idx)),
        ))
        doors[-1].wall_gap_index = g
        doors[-1].open_ends = [[round(v, 3) for v in max((m[0].start, m[0].end), key=lambda e: math.dist(e, m[1]))] for m in members]
        doors[-1].assembly = (gap_mm, sidelight_mm)
    doors.sort(key=lambda d: (round(d.bounds_pdf_pts[1], 1), round(d.bounds_pdf_pts[0], 1)))
    for k, d in enumerate(doors, 1):
        d.opening_id = f"{id_prefix}-{k:03d}"
    rows = []
    for d in doors:
        r = d.to_dict()
        r["wall_gap_index"] = d.wall_gap_index
        r["open_leaf_end_pdf_pts"] = d.open_ends
        r["wall_thickness_mm"] = gaps[d.wall_gap_index].get("wall_thickness_mm")
        gap_mm, sidelight_mm = d.assembly
        r["width_basis"] = "jamb_to_jamb_drawn_gap" if sidelight_mm is None else "drawn_leaf_within_sidelight_assembly"
        if sidelight_mm is not None:
            r["assembly_width_mm"] = gap_mm
            r["sidelight_width_mm"] = sidelight_mm
        rows.append(r)
    return dict(base, status="CANDIDATE" if rows else "ABSTAINED",
                reason=None if rows else "no_resolved_swing_arcs", arc_count=len(arcs),
                openings=rows, abstained_arcs=abstained)


def _polygon_edges(poly):
    from shapely.geometry import LineString
    geoms = getattr(poly, "geoms", [poly])
    out = []
    for g in geoms:
        ext = getattr(g, "exterior", None)
        if ext is None:
            continue
        cs = list(ext.coords)
        out.extend(LineString([cs[i], cs[i + 1]]) for i in range(len(cs) - 1) if math.dist(cs[i], cs[i + 1]) > 0.5)
    return out


__all__ = [
    "SWING_DOOR_ARCS_SCHEMA_VERSION",
    "detect_swing_doors",
    "find_swing_arcs",
    "path_chains",
]
