"""Default-off experiment (MAX 7241647457): wall bodies drawn as stacked filled bands with stroked faces.

Some walls are drawn as one or more thin filled rectangles (often white: lining, core, panel) with the visible black
face lines as separate strokes. The paired-stroke collectors reject them because a middle lining line gives a face two
partners, and white fills are otherwise treated as blank. This module composes contiguous filled bands (no gap
between them) into one body and accepts it only when:

- both outer edges of the stack are drawn by visible black strokes over at least 90% of the body, from different
  source paths (the stack's inner strokes are lining, never faces). A stack is split into the stretches where both
  outer faces are drawn, so a window or opening ends a body without hiding the rest of the wall. Edges of white
  fill-only shapes lying on a face belong to that face;
- the stacked thickness stays within the existing painted-wall bound (14 pt) and at least the stroke-pair minimum;
- the body is at least the stroke-pair minimum span long;
- each end is closed by a black stroke across it, meets a perpendicular body, or the paint continues in line, and the
  body joins the wall network somewhere: a junction or continuation at an end, or a perpendicular body meeting its
  side (a box closed at both ends alone is not enough);
- it is not a door leaf of a detected swing arc.

Bands separated by a gap stay separate bodies (nothing picks the widest pair). The result is the same
``SourceWallBody`` the bounded equivalence experiment consumes; it names ownership evidence only, never publishes,
measures or deletes anything. See docs/engineering/claude_stacked_band_wall_body_note_20261129.md.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from pb_bounded_wall_equivalence_shadow import SourceWallBody
from pb_layered_wall_doorway_room_ring_shadow import (
    _DARK_FILL_THICK_MAX,
    _STROKE_PAIR_CLUSTER_PT,
    _STROKE_PAIR_FACE_PT,
    _STROKE_PAIR_MIN_SPAN,
    _STROKE_PAIR_THICK_MIN,
    _is_wall_stroke_color,
    _rect_of_closed_line_path,
    _rect_of_item,
    _swing_arcs,
    _visible_source_stroke_paint,
    _xy,
)

STACKED_BAND_WALL_BODY_VERSION = "stacked-band-wall-body-1.0.0"
_BAND_THICK_MIN = 0.2
_FACE_COVER = 0.9
_CONTINUATION_SHARE = 0.5
_AXIS_TOL = 1e-3
_WHITE_MIN = 0.98
_MAX_CELL = 64.0


@dataclass(frozen=True)
class _Band:
    horizontal: bool
    along: tuple[float, float]
    across: tuple[float, float]
    path: int


@dataclass(frozen=True)
class _Run:
    horizontal: bool
    along: tuple[float, float]
    across: tuple[float, float]
    fills: frozenset[int]


def _opaque_fill(row: Mapping[str, Any]) -> bool:
    opacity = row.get("fill_opacity", 1.0)
    return row.get("fill") is not None and type(opacity) in (int, float) and opacity >= 0.995


def _fill_bands(drawings: Sequence[Any]) -> list[_Band]:
    bands = []
    for index, row in enumerate(drawings):
        if not isinstance(row, Mapping) or not _opaque_fill(row):
            continue
        items = list(row.get("items", ()))
        rects = [_rect_of_item(item) for item in items if item[0] in ("re", "qu")]
        if not rects:
            closed = _rect_of_closed_line_path(items)
            rects = [closed] if closed is not None else []
        for rect in rects:
            if rect is None:
                continue
            x0, y0, x1, y1 = rect
            x0, x1 = sorted((x0, x1))
            y0, y1 = sorted((y0, y1))
            width, height = x1 - x0, y1 - y0
            horizontal = width >= height
            thickness, length = (height, width) if horizontal else (width, height)
            if not (_BAND_THICK_MIN <= thickness <= _DARK_FILL_THICK_MAX) or length <= thickness:
                continue
            along, across = ((x0, x1), (y0, y1)) if horizontal else ((y0, y1), (x0, x1))
            bands.append(_Band(horizontal, along, across, index))
    return bands


def _black_strokes(drawings: Sequence[Any]) -> dict[bool, dict[int, list[tuple[float, float, float, int]]]]:
    """Visible black axis strokes, bucketed by rounded position: horizontal -> bucket -> (position, lo, hi, path)."""
    found: dict[bool, dict[int, list]] = {True: {}, False: {}}
    for index, row in enumerate(drawings):
        if not isinstance(row, Mapping) or row.get("fill") is not None:
            continue
        if not _is_wall_stroke_color(row.get("color")) or not _visible_source_stroke_paint(row):
            continue
        for item in row.get("items", ()):
            if item[0] == "l":
                segments = [(_xy(item[1]), _xy(item[2]))]
            elif item[0] == "re":
                r = item[1]
                segments = [((r.x0, r.y0), (r.x1, r.y0)), ((r.x0, r.y1), (r.x1, r.y1)),
                            ((r.x0, r.y0), (r.x0, r.y1)), ((r.x1, r.y0), (r.x1, r.y1))]
            else:
                continue
            for (ax, ay), (bx, by) in segments:
                if abs(ay - by) <= _AXIS_TOL and abs(bx - ax) > _AXIS_TOL:
                    horizontal, position, lo, hi = True, (ay + by) / 2.0, min(ax, bx), max(ax, bx)
                elif abs(ax - bx) <= _AXIS_TOL and abs(by - ay) > _AXIS_TOL:
                    horizontal, position, lo, hi = False, (ax + bx) / 2.0, min(ay, by), max(ay, by)
                else:
                    continue
                found[horizontal].setdefault(math.floor(position), []).append((position, lo, hi, index))
    return found


def _invisible_fill_edges(drawings: Sequence[Any]) -> dict[bool, dict[int, list[tuple[float, float, float, int]]]]:
    """Axis edges of white fill-only shapes: on a white page they draw no line of their own."""
    found: dict[bool, dict[int, list]] = {True: {}, False: {}}
    for index, row in enumerate(drawings):
        if not isinstance(row, Mapping) or not _opaque_fill(row) or row.get("color") is not None:
            continue
        if min(row["fill"][:3]) < _WHITE_MIN:
            continue
        for item in row.get("items", ()):
            if item[0] != "re":
                continue
            r = item[1]
            for horizontal, position, lo, hi in ((True, r.y0, r.x0, r.x1), (True, r.y1, r.x0, r.x1),
                                                 (False, r.x0, r.y0, r.y1), (False, r.x1, r.y0, r.y1)):
                lo, hi = sorted((float(lo), float(hi)))
                found[horizontal].setdefault(math.floor(position), []).append((float(position), lo, hi, index))
    return found


def _strokes_at(strokes, horizontal: bool, position: float, lo: float, hi: float, tolerance: float) -> tuple[float, set[int]]:
    """(covered share of [lo, hi], paths) of strokes within ``tolerance`` of ``position``."""
    pieces, paths = _stroke_pieces(strokes, horizontal, position, lo, hi, tolerance)
    covered = sum(end - start for start, end in _union(pieces, 0.0))
    return (covered / (hi - lo) if hi > lo else 0.0), paths


def _stroke_pieces(strokes, horizontal: bool, position: float, lo: float, hi: float, tolerance: float):
    pieces, paths = [], set()
    for bucket in range(math.floor(position - tolerance), math.floor(position + tolerance) + 1):
        for at, start, end, path in strokes[horizontal].get(bucket, ()):
            if abs(at - position) <= tolerance and min(end, hi) - max(start, lo) > _STROKE_PAIR_FACE_PT:
                pieces.append((max(start, lo), min(end, hi)))
                paths.add(path)
    return pieces, paths


def _union(pieces, joint: float) -> list[tuple[float, float]]:
    merged: list[list[float]] = []
    for start, end in sorted(pieces):
        if merged and start <= merged[-1][1] + joint:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(start, end) for start, end in merged]


def _faced_stretches(strokes, run: _Run) -> list[_Run]:
    """The parts of a stack where both outer faces are drawn (coherent overlap); windows and gaps split it."""
    low, _paths = _stroke_pieces(strokes, run.horizontal, run.across[0], *run.along, _STROKE_PAIR_FACE_PT)
    high, _paths = _stroke_pieces(strokes, run.horizontal, run.across[1], *run.along, _STROKE_PAIR_FACE_PT)
    low = _union(low, _STROKE_PAIR_CLUSTER_PT)
    high = _union(high, _STROKE_PAIR_CLUSTER_PT)
    stretches = []
    for a0, a1 in low:
        for b0, b1 in high:
            start, end = max(a0, b0), min(a1, b1)
            if end - start >= _STROKE_PAIR_MIN_SPAN:
                stretches.append(_Run(run.horizontal, (start, end), run.across, run.fills))
    return stretches


def _stacked_runs(bands: Sequence[_Band], horizontal: bool) -> list[_Run]:
    """Contiguous (gap-free) filled stacks over elementary stretches, merged while the stacked range is unchanged."""
    members = sorted((b for b in bands if b.horizontal == horizontal), key=lambda b: (b.along, b.across, b.path))
    cuts = sorted({round(v, 2) for b in members for v in b.along})
    pieces: list[_Run] = []
    active: list[_Band] = []
    pointer = 0
    for start, end in pairwise(cuts):
        while pointer < len(members) and members[pointer].along[0] <= start + 0.01:
            active.append(members[pointer])
            pointer += 1
        active = [b for b in active if b.along[1] >= end - 0.01]
        if end - start <= _AXIS_TOL or not active:
            continue
        stacks: list[list] = []
        for band in sorted(active, key=lambda b: (b.across, b.path)):
            if stacks and band.across[0] <= stacks[-1][1] + _STROKE_PAIR_FACE_PT:
                stacks[-1][1] = max(stacks[-1][1], band.across[1])
                stacks[-1][2].add(band.path)
            else:
                stacks.append([band.across[0], band.across[1], {band.path}])
        pieces.extend(_Run(horizontal, (start, end), (low, high), frozenset(paths)) for low, high, paths in stacks)
    merged: list[_Run] = []
    for piece in sorted(pieces, key=lambda r: (round(r.across[0], 1), round(r.across[1], 1), r.along)):
        last = merged[-1] if merged else None
        if (last and abs(last.across[0] - piece.across[0]) <= _STROKE_PAIR_FACE_PT
                and abs(last.across[1] - piece.across[1]) <= _STROKE_PAIR_FACE_PT
                and piece.along[0] <= last.along[1] + _STROKE_PAIR_FACE_PT):
            merged[-1] = _Run(horizontal, (last.along[0], max(last.along[1], piece.along[1])), last.across,
                              last.fills | piece.fills)
        else:
            merged.append(piece)
    return merged


class _Grid:
    """Cell index of runs for end lookups."""

    def __init__(self, runs: Sequence[_Run]):
        self.cells: dict[tuple[int, int], list[_Run]] = {}
        for run in runs:
            xs, ys = (run.along, run.across) if run.horizontal else (run.across, run.along)
            for i in range(math.floor(xs[0] / _MAX_CELL), math.floor(xs[1] / _MAX_CELL) + 1):
                for j in range(math.floor(ys[0] / _MAX_CELL), math.floor(ys[1] / _MAX_CELL) + 1):
                    self.cells.setdefault((i, j), []).append(run)

    def near(self, x0: float, y0: float, x1: float, y1: float):
        seen = set()
        for i in range(math.floor(x0 / _MAX_CELL), math.floor(x1 / _MAX_CELL) + 1):
            for j in range(math.floor(y0 / _MAX_CELL), math.floor(y1 / _MAX_CELL) + 1):
                for run in self.cells.get((i, j), ()):
                    if id(run) not in seen:
                        seen.add(id(run))
                        yield run


def _box(run: _Run, along: tuple[float, float], across: tuple[float, float]) -> tuple[float, float, float, float]:
    return (along[0], across[0], along[1], across[1]) if run.horizontal else (across[0], along[0], across[1], along[1])


def _abuts_side(run: _Run, other: _Run) -> bool:
    """``other`` (perpendicular) ends on one of ``run``'s faces: a T or L meeting from the side."""
    pad = _STROKE_PAIR_CLUSTER_PT
    low, high = run.across
    if other.horizontal == run.horizontal:
        return False
    if not (run.along[0] - pad <= other.across[0] and other.across[1] <= run.along[1] + pad):
        return False
    return abs(other.along[0] - high) <= pad or abs(other.along[1] - low) <= pad


def _end_evidence(run: _Run, end: float, strokes, faced: _Grid, painted: _Grid) -> str | None:
    """What is drawn at one end: junction, continuation, painted continuation, cap or nothing."""
    low, high = run.across
    thickness = high - low
    pad = _STROKE_PAIR_CLUSTER_PT
    box = _box(run, (end - pad, end + pad), (low - pad, high + pad))
    for other in faced.near(*box):
        if other is run:
            continue
        if other.horizontal != run.horizontal:
            reaches_end = other.across[0] - pad <= end <= other.across[1] + pad
            if reaches_end and (
                    min(other.along[1], high + pad) - max(other.along[0], low - pad) >= _FACE_COVER * thickness
                    or abs(other.along[0] - high) <= pad or abs(other.along[1] - low) <= pad):
                return "junction"
        elif _continues(run, end, other, min(thickness, other.across[1] - other.across[0])):
            return "continuation"
    for other in painted.near(*box):
        if other.horizontal != run.horizontal:
            continue
        shared = min(high, other.across[1]) - max(low, other.across[0])
        beyond = other.along[0] < end - pad if end == run.along[0] else other.along[1] > end + pad
        if beyond and other.along[0] - pad <= end <= other.along[1] + pad and shared >= _CONTINUATION_SHARE * thickness:
            return "paint"
    share, _paths = _strokes_at(strokes, not run.horizontal, end, low, high, pad)
    return "cap" if share >= _FACE_COVER else None


def _continues(run: _Run, end: float, other: _Run, against: float) -> bool:
    """A collinear run touching ``end``, extending beyond it and sharing enough of the thickness."""
    pad = _STROKE_PAIR_CLUSTER_PT
    touches = abs(other.along[0] - end) <= pad or abs(other.along[1] - end) <= pad
    shared = min(run.across[1], other.across[1]) - max(run.across[0], other.across[0])
    beyond = other.along[1] > run.along[1] + pad or other.along[0] < run.along[0] - pad
    return touches and beyond and shared >= _CONTINUATION_SHARE * against


def stacked_band_wall_bodies(drawings: Sequence[Any]) -> tuple[SourceWallBody, ...]:
    """Wall bodies painted as stacked filled bands with stroked faces (see the module rule)."""
    bands = _fill_bands(drawings)
    strokes = _black_strokes(drawings)
    invisible = _invisible_fill_edges(drawings)
    faced: list[tuple[_Run, set[int], set[int]]] = []
    stacks = [run for horizontal in (True, False) for run in _stacked_runs(bands, horizontal)]
    for stack in stacks:
        thickness = stack.across[1] - stack.across[0]
        if not (_STROKE_PAIR_THICK_MIN <= thickness <= _DARK_FILL_THICK_MAX):
            continue
        for run in _faced_stretches(strokes, stack):
            low_share, low_paths = _strokes_at(strokes, run.horizontal, run.across[0], *run.along, _STROKE_PAIR_FACE_PT)
            high_share, high_paths = _strokes_at(strokes, run.horizontal, run.across[1], *run.along, _STROKE_PAIR_FACE_PT)
            if low_share < _FACE_COVER or high_share < _FACE_COVER or low_paths & high_paths:
                continue
            faced.append((run, low_paths, high_paths))
    grid = _Grid([run for run, _low, _high in faced])
    painted = _Grid(stacks)
    leaves = {arc["leaf"] for arc in _swing_arcs(drawings, unlabelled_source_ink=True)[0]}
    bodies = []
    for run, low_paths, high_paths in faced:
        ends = [_end_evidence(run, end, strokes, grid, painted) for end in run.along]
        if None in ends:
            continue
        # A box closed or merely painted past both ends is not enough: it must join the wall network somewhere.
        if not {"junction", "continuation"} & set(ends) and not any(
                _abuts_side(run, other) for other in grid.near(*_box(run, run.along, (run.across[0] - 1, run.across[1] + 1)))):
            continue
        if leaves & (low_paths | high_paths):
            continue
        inner = set()
        position = run.across[0] + _STROKE_PAIR_FACE_PT * 2
        while position < run.across[1] - _STROKE_PAIR_FACE_PT:
            inner |= _strokes_at(strokes, run.horizontal, position, *run.along, _STROKE_PAIR_FACE_PT)[1]
            position += _STROKE_PAIR_FACE_PT * 2
        aliases = set()
        for face in run.across:
            aliases |= _stroke_pieces(invisible, run.horizontal, face, *run.along, _STROKE_PAIR_CLUSTER_PT)[1]
        paths = run.fills | low_paths | high_paths | inner | aliases
        bodies.append(SourceWallBody(run.horizontal, run.along, run.across, frozenset(paths), painted=True))
    return tuple(sorted(bodies, key=lambda b: (b.horizontal, b.across, b.along, sorted(b.path_indices))))


def authenticated_two_line_bodies(drawings: Sequence[Any], bodies: Sequence[SourceWallBody]
                                  ) -> tuple[SourceWallBody, ...]:
    """Unpainted (two-line) bodies with their own wall evidence (MAX 7243667456), without paint:

    - two faces that cannot be one line drawn twice: each face may itself be several lines within the stroke-cluster
      distance, so the faces must be more than twice that apart, with clear space beyond it between the strokes;
    - faces from at least two source paths;
    - both ends capped, junctioned or continued, joining the wall network (as for stacked bodies);
    - not one of three or more equally spaced parallel bodies (fixtures, stairs, shelving, grids);
    - not a door leaf of a detected swing arc.
    """
    candidates = []
    for body in bodies:
        if body.painted or len(body.path_indices) < 2:
            continue
        widths = [float(drawings[i].get("width") or 0.0) for i in body.path_indices if i < len(drawings)]
        if (body.thickness > 2.0 * _STROKE_PAIR_CLUSTER_PT
                and body.thickness - max(widths, default=0.0) > _STROKE_PAIR_CLUSTER_PT):
            candidates.append(body)
    strokes = _black_strokes(drawings)
    runs = [_Run(b.horizontal, b.along, b.across, frozenset()) for b in candidates]
    painted = [_Run(b.horizontal, b.along, b.across, frozenset()) for b in bodies if b.painted]
    network, paint = _Grid(runs + painted), _Grid(painted)
    leaves = {arc["leaf"] for arc in _swing_arcs(drawings, unlabelled_source_ink=True)[0]}
    accepted = []
    for body, run in zip(candidates, runs, strict=True):
        if leaves & body.path_indices or _repeats_evenly(run, runs):
            continue
        ends = [_end_evidence(run, end, strokes, network, paint) for end in run.along]
        if None in ends:
            continue
        if not {"junction", "continuation"} & set(ends) and not any(
                _abuts_side(run, other) for other in network.near(*_box(run, run.along, (run.across[0] - 1, run.across[1] + 1)))):
            continue
        accepted.append(body)
    return tuple(accepted)


def _repeats_evenly(run: _Run, runs: Sequence[_Run]) -> bool:
    """Whether the body is one of three or more like bodies at an even pitch (side by side over a shared stretch)."""
    thickness = run.across[1] - run.across[0]
    centre = (run.across[0] + run.across[1]) / 2.0
    offsets = []
    for other in runs:
        if other is run or other.horizontal != run.horizontal:
            continue
        if abs((other.across[1] - other.across[0]) - thickness) > _STROKE_PAIR_CLUSTER_PT:
            continue
        shared = min(run.along[1], other.along[1]) - max(run.along[0], other.along[0])
        if shared < 0.5 * min(run.along[1] - run.along[0], other.along[1] - other.along[0]):
            continue
        offset = (other.across[0] + other.across[1]) / 2.0 - centre
        if abs(offset) > thickness:
            offsets.append(offset)
    for offset in offsets:
        for other in offsets:
            if abs(other - 2.0 * offset) <= _STROKE_PAIR_CLUSTER_PT or abs(other + offset) <= _STROKE_PAIR_CLUSTER_PT:
                return True
    return False


def combine_wall_bodies(base: Sequence[SourceWallBody], stacked: Sequence[SourceWallBody]) -> tuple[SourceWallBody, ...]:
    """One body per wall: a base (paired-stroke or filled) body lying inside a stacked body's thickness over a shared
    stretch is part of that composite wall, so it is merged into it instead of competing as a second owner. Face lines
    within the existing stroke-cluster distance are the same face (double-drawn faces)."""
    pad = _STROKE_PAIR_CLUSTER_PT
    members: list[list[SourceWallBody]] = [[] for _ in stacked]
    kept = []
    for body in base:
        # Hosts are judged against the stacked bodies as found, so the order of the base bodies cannot matter.
        hosts = [i for i, s in enumerate(stacked)
                 if s.horizontal == body.horizontal and s.across[0] - pad <= body.across[0]
                 and body.across[1] <= s.across[1] + pad
                 and min(body.along[1], s.along[1]) - max(body.along[0], s.along[0]) > _STROKE_PAIR_MIN_SPAN]
        if len(hosts) == 1:
            members[hosts[0]].append(body)
        else:
            kept.append(body)
    composites = [SourceWallBody(
        host.horizontal, (min([host.along[0], *(b.along[0] for b in group)]), max([host.along[1], *(b.along[1] for b in group)])),
        host.across, host.path_indices.union(*(b.path_indices for b in group)), host.painted)
        for host, group in zip(stacked, members, strict=True)]
    return tuple(sorted(kept + composites, key=lambda b: (b.horizontal, b.across, b.along, sorted(b.path_indices))))
