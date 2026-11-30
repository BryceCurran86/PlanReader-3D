"""Hosted residential exterior sliding-door footprint continuity (source-only).

A printed native ASD/SGD label PLUS two wall ends, two independent jamb caps
and paired source-painted track runs authenticate a boundary aperture.
It cannot authenticate a physical wall, commercial area, door-frame quantity,
opening dimension, or room-finish ownership.
"""

from __future__ import annotations

import math
import re
from bisect import bisect_left, bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pb_source_window_footprint_continuity import (
    _EXTERIOR_WALL_LAYER,
    _line,
    _rect,
    _words,
)

# ASSD is the schedule code used on some original sheets for an aluminium
# sliding / stacker door; treat it like ASD for footprint continuity only.
_SLIDING_LABEL = re.compile(
    r"^(?:assd[- ]?\d*|asd[- ]?\d*|sgd[- ]?\d*|[s5]d[- ]?\d*|stacker)$",
    re.IGNORECASE,
)
_NON_WALL_LAYER = re.compile(r"(?:dim|anno|text|grid|title|border|note)", re.IGNORECASE)
# Window competing-identity for a slider. The shared window code also
# matches bare 1-2 digit strings; those are figured dimensions on this
# detector, not ASW/SGW. A unique printed ASD is not a window.
_COMPETING_WINDOW_LABEL = re.compile(
    r"^(?:asw|aw|window|win|fgw|sgw|w[- ]?\d+[a-z]*)$", re.IGNORECASE
)


@dataclass(frozen=True)
class ExteriorSlidingDoorFootprintBridge:
    first_host_path_id: int
    second_host_path_id: int
    jamb_cap_path_ids: tuple[int, int]
    sliding_track_path_ids: tuple[int, ...]
    label_text: str
    bounds_pdf_pts: tuple[float, float, float, float]
    axis: str
    page_index: int = -1
    physical_wall_authenticated: bool = False
    measurement_authorized: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": "source_hosted_sliding_door_footprint_continuity_only",
            "first_host_path_id": self.first_host_path_id,
            "second_host_path_id": self.second_host_path_id,
            "jamb_cap_path_ids": list(self.jamb_cap_path_ids),
            "sliding_track_path_ids": list(self.sliding_track_path_ids),
            "label_text": self.label_text,
            "bounds_pdf_pts": list(self.bounds_pdf_pts),
            "axis": self.axis,
            "page_index": self.page_index,
            "physical_wall_authenticated": False,
            "measurement_authorized": False,
        }


# Float slack for turning the gap gate ``far - near >= 8`` into a range on ``far``.
_RANGE_SLACK = 1e-6

# Positions into the wall list ordered by one wall edge, with those edge values for bisection.
_EdgeIndex = tuple[tuple[float, ...], tuple[int, ...]]


def _edge_index(walls: Sequence[tuple[int, str, Sequence[float]]], positions, edge: int) -> _EdgeIndex:
    ordered = tuple(sorted(positions, key=lambda p: walls[p][2][edge]))
    return tuple(walls[p][2][edge] for p in ordered), ordered


def _between(index: _EdgeIndex, low: float, high: float) -> tuple[int, ...]:
    keys, ordered = index
    return ordered[bisect_left(keys, low - _RANGE_SLACK):bisect_right(keys, high + _RANGE_SLACK)]


@dataclass(frozen=True)
class _LabelWindow:
    """Wall edge indexes for one printed label, used only to skip pairs the gate below can never accept."""

    lx: float
    ly: float
    count: int
    by_left: _EdgeIndex
    by_top: _EdgeIndex
    level_y: frozenset[int]
    level_x: frozenset[int]
    level_by_left: _EdgeIndex
    level_by_top: _EdgeIndex


def _label_window(walls, label_rect, by_left: _EdgeIndex, by_top: _EdgeIndex) -> _LabelWindow:
    lx = (label_rect[0] + label_rect[2]) / 2
    ly = (label_rect[1] + label_rect[3]) / 2
    reach_x = 35.0 + abs(label_rect[2] - label_rect[0]) / 2 + _RANGE_SLACK
    reach_y = 35.0 + abs(label_rect[3] - label_rect[1]) / 2 + _RANGE_SLACK
    level_y = frozenset(
        p for p, (_, _, w) in enumerate(walls) if w[1] <= ly + reach_y and w[3] >= ly - reach_y
    )
    level_x = frozenset(
        p for p, (_, _, w) in enumerate(walls) if w[0] <= lx + reach_x and w[2] >= lx - reach_x
    )
    return _LabelWindow(
        lx, ly, len(walls), by_left, by_top, level_y, level_x,
        _edge_index(walls, level_y, 0), _edge_index(walls, level_x, 1),
    )


def _far_walls(
    window: _LabelWindow, position: int, a: Sequence[float], h_first: bool, v_first: bool
) -> Sequence[int]:
    """Wall list positions that could close an aperture behind wall ``a``, in list order.

    Exact pre-filter of the pair gate, with the same results as trying every wall: the far wall's near edge must
    lie 8 to 450 pt past ``a`` and inside the label reach, and the aperture, always inside the two walls' union,
    must come within 35 pt plus half the label of the label's cross axis, so one of the two walls reaches it.
    """
    lx, ly = window.lx, window.ly
    found: set[int] = set()
    if h_first:
        index = window.by_left if position in window.level_y else window.level_by_left
        found.update(_between(index, max(lx - 1.0, a[2] + 8.0), min(lx + 451.0, a[2] + 450.0)))
    if v_first:
        index = window.by_top if position in window.level_x else window.level_by_top
        found.update(_between(index, max(ly - 1.0, a[3] + 8.0), min(ly + 451.0, a[3] + 450.0)))
    return sorted(found)


def _viewport_compatible(
    rows: Sequence[Mapping[str, Any] | object], ids: tuple[int, ...]
) -> bool:
    viewports = {
        str(
            rows[i].get("viewport_id") or rows[i].get("source_viewport_id") or ""
        ).strip()
        for i in ids
        if isinstance(rows[i], Mapping)
    }
    viewports.discard("")
    return len(viewports) <= 1


def _unique_track_evidence(
    tracks: Sequence[tuple[int, float, float]],
) -> tuple[tuple[int, float, float], ...]:
    """Count one native path once; reject conflicting representations.

    One path may be collected as both fill and line. Repeated collection
    must not manufacture independent track support or inflate coverage.
    """
    by_path: dict[int, tuple[float, float]] = {}
    conflicting: set[int] = set()
    for path, center, length in tracks:
        if (type(path) is not int or path < 0
                or not math.isfinite(center) or not math.isfinite(length)
                or length <= 0):
            continue
        prior = by_path.get(path)
        if prior is None:
            by_path[path] = (center, length)
        elif abs(prior[0] - center) > 0.1 or abs(prior[1] - length) > 0.1:
            conflicting.add(path)
    return tuple(
        (path, center, length)
        for path, (center, length) in sorted(by_path.items())
        if path not in conflicting
    )


def detect_exterior_sliding_door_footprint_bridges(
    drawings: Sequence[Mapping[str, Any] | object],
    source_words: Sequence[Mapping[str, Any] | Sequence[Any]],
    *,
    page_index: int = -1,
    wall_bars: Sequence[Any] | None = None,
) -> tuple[ExteriorSlidingDoorFootprintBridge, ...]:
    labels = _words(source_words, pattern=_SLIDING_LABEL)
    if not labels:
        return ()
    has_any_layers = any(
        bool(str(r.get("layer") or "").strip())
        for r in drawings
        if isinstance(r, Mapping)
    )
    has_wall_layers = any(
        _EXTERIOR_WALL_LAYER.search(str(r.get("layer") or ""))
        for r in drawings
        if isinstance(r, Mapping)
    )
    if has_any_layers and not has_wall_layers:
        return ()
    competing_windows = _words(source_words, pattern=_COMPETING_WINDOW_LABEL)
    walls = []
    caps = []
    rails = []

    if wall_bars:
        for bar in wall_bars:
            poly = getattr(bar, "polygon", None)
            if poly is None or poly.is_empty or not poly.is_valid:
                continue
            bb = tuple(float(v) for v in poly.bounds)
            dx, dy = bb[2] - bb[0], bb[3] - bb[1]
            if min(dx, dy) <= 16 and max(dx, dy) >= 0.7:
                pid = int(getattr(bar, "path_index", -1))
                layer = str(getattr(bar, "layer", "") or "")
                walls.append((pid, layer, bb))

    for idx, row in enumerate(drawings):
        if not isinstance(row, Mapping):
            continue
        layer = str(row.get("layer") or "")
        if has_wall_layers:
            if not _EXTERIOR_WALL_LAYER.search(layer):
                continue
        elif _NON_WALL_LAYER.search(layer):
            continue
        bounds = _rect(row)
        fill = row.get("fill")
        if bounds and isinstance(fill, (tuple, list)) and len(fill) >= 3:
            tone = tuple(float(v) for v in fill[:3])
            if all(math.isfinite(t) for t in tone):
                dx, dy = bounds[2] - bounds[0], bounds[3] - bounds[1]
                if min(dx, dy) >= 0.15:
                    if max(tone) < 0.3:
                        if min(dx, dy) <= 16 and max(dx, dy) >= 0.7:
                            walls.append((idx, layer, bounds))
                    elif min(tone) > 0.9:
                        if max(dx, dy) >= 5 and min(dx, dy) <= 2.0:
                            rails.append((idx, layer, bounds))
                        elif max(dx, dy) <= 16 and min(dx, dy) > 0.2:
                            caps.append((idx, layer, bounds))
        ln = _line(row)
        if ln:
            d = math.dist(*ln)
            p0, p1 = ln
            dx, dy = abs(p0[0] - p1[0]), abs(p0[1] - p1[1])
            ln_bb = (min(p0[0], p1[0]), min(p0[1], p1[1]), max(p0[0], p1[0]), max(p0[1], p1[1]))
            if 5.0 <= d <= 450.0 and (dx < 0.2 or dy < 0.2):
                rails.append((idx, layer, (ln_bb[0], ln_bb[1] - 0.2, ln_bb[2], ln_bb[3] + 0.2)))
            elif 0.2 <= d <= 16.0 and (dx < 0.2 or dy < 0.2):
                caps.append((idx, layer, (ln_bb[0], ln_bb[1] - 0.2, ln_bb[2], ln_bb[3] + 0.2)))
    result = []
    by_left = _edge_index(walls, range(len(walls)), 0)
    by_top = _edge_index(walls, range(len(walls)), 1)
    for label, label_rect in labels:
        window = _label_window(walls, label_rect, by_left, by_top)
        lx, ly = window.lx, window.ly
        matches = []
        # Existing source rule: gap <=450pt and printed label within 1pt
        # of the aperture ends. Any more distant wall host is impossible;
        # retain all exact native host/cap/track/source competitor proofs.
        for position, (i, layer, a) in enumerate(walls):
            h_first = lx - 451.0 <= a[2] <= lx + 1.0
            v_first = ly - 451.0 <= a[3] <= ly + 1.0
            if not (h_first or v_first):
                continue
            for other in _far_walls(window, position, a, h_first, v_first):
                j, otherlayer, b = walls[other]
                if i == j or (has_wall_layers and otherlayer != layer):
                    continue
                h_possible = h_first and lx - 1.0 <= b[0] <= lx + 451.0
                v_possible = v_first and ly - 1.0 <= b[1] <= ly + 451.0
                if not (h_possible or v_possible):
                    continue
                for axis in ("h", "v"):
                    if axis == "h":
                        if not h_possible:
                            continue
                        if a[2] >= b[0]:
                            continue
                        gap = b[0] - a[2]
                        a_ortho = (a[3] - a[1]) > 1.2 * (a[2] - a[0])
                        b_ortho = (b[3] - b[1]) > 1.2 * (b[2] - b[0])
                        if not (a_ortho or b_ortho):
                            thick1, thick2 = a[3] - a[1], b[3] - b[1]
                            alignment = abs((a[1] + a[3]) - (b[1] + b[3])) / 2
                            bounds = (a[2], max(a[1], b[1]), b[0], min(a[3], b[3]))
                            max_thick_diff = 0.4
                            max_align = 0.4
                        elif b_ortho and not a_ortho:
                            thick1 = a[3] - a[1]
                            thick2 = b[2] - b[0]
                            spans_y = (b[1] <= a[3] + 1.0 and b[3] >= a[1] - 1.0)
                            alignment = 0.0 if spans_y else 999.0
                            bounds = (a[2], a[1], b[0], a[3])
                            max_thick_diff = 8.0
                            max_align = 0.5
                        elif a_ortho and not b_ortho:
                            thick1 = a[2] - a[0]
                            thick2 = b[3] - b[1]
                            spans_y = (a[1] <= b[3] + 1.0 and a[3] >= b[1] - 1.0)
                            alignment = 0.0 if spans_y else 999.0
                            bounds = (a[2], b[1], b[0], b[3])
                            max_thick_diff = 8.0
                            max_align = 0.5
                        else:
                            thick1 = a[2] - a[0]
                            thick2 = b[2] - b[0]
                            overlap_y = min(a[3], b[3]) - max(a[1], b[1])
                            alignment = 0.0 if overlap_y > 0 else 999.0
                            bounds = (a[2], min(a[1], b[1]), b[0], max(a[3], b[3]))
                            max_thick_diff = 8.0
                            max_align = 0.5
                        thick = min(thick1, thick2)
                        label_ok = (
                            bounds[0] - 1.0 <= lx <= bounds[2] + 1.0
                            and min(abs(label_rect[1] - bounds[3]), abs(label_rect[3] - bounds[1]), abs(ly - (bounds[1] + bounds[3]) / 2)) < 35
                        )
                    else:
                        if not v_possible:
                            continue
                        if a[3] >= b[1]:
                            continue
                        gap = b[1] - a[3]
                        a_ortho = (a[2] - a[0]) > 1.2 * (a[3] - a[1])
                        b_ortho = (b[2] - b[0]) > 1.2 * (b[3] - b[1])
                        if not (a_ortho or b_ortho):
                            thick1, thick2 = a[2] - a[0], b[2] - b[0]
                            alignment = abs((a[0] + a[2]) - (b[0] + b[2])) / 2
                            bounds = (max(a[0], b[0]), a[3], min(a[2], b[2]), b[1])
                            max_thick_diff = 0.4
                            max_align = 0.4
                        elif b_ortho and not a_ortho:
                            thick1 = a[2] - a[0]
                            thick2 = b[3] - b[1]
                            spans_x = (b[0] <= a[2] + 1.0 and b[2] >= a[0] - 1.0)
                            alignment = 0.0 if spans_x else 999.0
                            bounds = (a[0], a[3], a[2], b[1])
                            max_thick_diff = 8.0
                            max_align = 0.5
                        elif a_ortho and not b_ortho:
                            thick1 = a[3] - a[1]
                            thick2 = b[2] - b[0]
                            spans_x = (a[0] <= b[2] + 1.0 and a[2] >= b[0] - 1.0)
                            alignment = 0.0 if spans_x else 999.0
                            bounds = (b[0], a[3], b[2], b[1])
                            max_thick_diff = 8.0
                            max_align = 0.5
                        else:
                            thick1 = a[3] - a[1]
                            thick2 = b[3] - b[1]
                            overlap_x = min(a[2], b[2]) - max(a[0], b[0])
                            alignment = 0.0 if overlap_x > 0 else 999.0
                            bounds = (min(a[0], b[0]), a[3], max(a[2], b[2]), b[1])
                            max_thick_diff = 8.0
                            max_align = 0.5
                        thick = min(thick1, thick2)
                        label_ok = (
                            bounds[1] - 1.0 <= ly <= bounds[3] + 1.0
                            and min(abs(label_rect[0] - bounds[2]), abs(label_rect[2] - bounds[0]), abs(lx - (bounds[0] + bounds[2]) / 2)) < 35
                        )
                    if not (
                        8 <= gap <= 450
                        and 0.7 <= thick <= 16.0
                        and abs(thick1 - thick2) <= max_thick_diff
                        and alignment <= max_align
                        and label_ok
                        and bounds[0] < bounds[2]
                        and bounds[1] < bounds[3]
                    ):
                        continue
                    # A native ASW/SGW label inside this SAME aperture
                    # contradicts ASD/SGD identity; never first-match.
                    if any(
                        (
                            bounds[0] <= (w[0] + w[2]) / 2 <= bounds[2]
                            and min(abs(w[1] - b[1]), abs(w[3] - b[3])) < 30
                        )
                        if axis == "h"
                        else (
                            bounds[1] <= (w[1] + w[3]) / 2 <= bounds[3]
                            and min(abs(w[0] - b[0]), abs(w[2] - b[2])) < 30
                        )
                        for _, w in competing_windows
                    ):
                        continue
                    ends = []
                    for end in (0, 1):
                        edge = (
                            (a[2] if end == 0 else b[0])
                            if axis == "h"
                            else (a[3] if end == 0 else b[1])
                        )
                        is_ortho = (a_ortho if end == 0 else b_ortho)
                        owners = []
                        for k, caplayer, c in caps:
                            if has_wall_layers and caplayer != layer:
                                continue
                            if axis == "h":
                                bound_ok = (
                                    abs(c[0] - edge) < 1.5
                                    if end == 0
                                    else abs(c[2] - edge) < 1.5
                                )
                                cross = c[3] - c[1]
                                along = c[2] - c[0]
                                offset = (
                                    abs(ly - (c[1] + c[3]) / 2)
                                    if is_ortho
                                    else abs((c[1] + c[3]) - (a[1] + a[3])) / 2
                                )
                            else:
                                bound_ok = (
                                    abs(c[1] - edge) < 1.5
                                    if end == 0
                                    else abs(c[3] - edge) < 1.5
                                )
                                cross = c[2] - c[0]
                                along = c[3] - c[1]
                                offset = (
                                    abs(lx - (c[0] + c[2]) / 2)
                                    if is_ortho
                                    else abs((c[0] + c[2]) - (a[0] + a[2])) / 2
                                )
                            max_offset = 35.0 if is_ortho else 0.6
                            max_cross_diff = 4.0 if is_ortho else 0.65
                            if (
                                bound_ok
                                and abs(cross - thick) <= max_cross_diff
                                and offset <= max_offset
                                and along <= 2.5
                                and cross >= 1.5
                            ):
                                owners.append(k)
                        ends.append(tuple(sorted(set(owners))))
                    for end_idx in (0, 1):
                        if len(ends[end_idx]) > 1:
                            cap_objs = [c for k, _, c in caps if k in ends[end_idx]]
                            c_first = cap_objs[0]
                            if all(
                                all(abs(c[x] - c_first[x]) < 0.1 for x in range(4))
                                for c in cap_objs
                            ):
                                ends[end_idx] = (ends[end_idx][0],)
                            else:
                                best_k = min(
                                    ends[end_idx],
                                    key=lambda k: abs(
                                        (
                                            (
                                                [c for _k, _, c in caps if _k == k][0][3]
                                                - [c for _k, _, c in caps if _k == k][0][1]
                                            )
                                            if axis == "h"
                                            else (
                                                [c for _k, _, c in caps if _k == k][0][2]
                                                - [c for _k, _, c in caps if _k == k][0][0]
                                            )
                                        )
                                        - thick
                                    ),
                                )
                                ends[end_idx] = (best_k,)
                    if len(ends[0]) != 1 or len(ends[1]) != 1:
                        continue
                    capids = (ends[0][0], ends[1][0])
                    if capids[0] == capids[1]:
                        continue
                    cap_a_geom = [c for k, _, c in caps if k == capids[0]][0]
                    cap_b_geom = [c for k, _, c in caps if k == capids[1]][0]
                    if a_ortho and b_ortho:
                        if axis == "h":
                            bounds = (bounds[0], min(cap_a_geom[1], cap_b_geom[1]), bounds[2], max(cap_a_geom[3], cap_b_geom[3]))
                        else:
                            bounds = (min(cap_a_geom[0], cap_b_geom[0]), bounds[1], max(cap_a_geom[2], cap_b_geom[2]), bounds[3])
                    tracks = []
                    for k, tracklayer, c in rails:
                        if has_wall_layers and tracklayer != layer:
                            continue
                        if axis == "h":
                            length = c[2] - c[0]
                            thin = c[3] - c[1]
                            center = (c[0] + c[2]) / 2
                            contained = c[0] >= bounds[0] - 1.0 and c[2] <= bounds[2] + 1.0
                            lane = c[1] >= bounds[1] - 1.0 and c[3] <= bounds[3] + 1.0
                        else:
                            length = c[3] - c[1]
                            thin = c[2] - c[0]
                            center = (c[1] + c[3]) / 2
                            contained = c[1] >= bounds[1] - 1.0 and c[3] <= bounds[3] + 1.0
                            lane = c[0] >= bounds[0] - 1.0 and c[2] <= bounds[2] + 1.0
                        if (
                            contained
                            and lane
                            and 0.15 <= thin <= max(0.8 * thick, 4.0)
                            and length >= 5.0
                        ):
                            tracks.append((k, center, length))
                    tracks = _unique_track_evidence(tracks)
                    if len(tracks) < 2:
                        continue
                    total_rail_len = math.fsum(length for _, _, length in tracks)
                    midpoint = (
                        (bounds[0] + bounds[2]) / 2
                        if axis == "h"
                        else (bounds[1] + bounds[3]) / 2
                    )
                    has_spanned_tracks = (
                        any(center < midpoint for _, center, _ in tracks)
                        and any(center > midpoint for _, center, _ in tracks)
                    )
                    if not (has_spanned_tracks or total_rail_len >= 0.7 * gap):
                        continue
                    trackids = tuple(sorted({k for k, _, _ in tracks}))
                    ids = (i, j, *capids, *trackids)
                    if not _viewport_compatible(drawings, ids):
                        continue
                    # Exclude a third same-lane full-thickness wall between
                    # the two native door hosts.
                    occluded = False
                    for k, otherlayer, c in walls:
                        if k in (i, j) or otherlayer != layer:
                            continue
                        if axis == "h":
                            overlap = min(bounds[2], c[2]) - max(bounds[0], c[0])
                            aligned = abs((c[1] + c[3]) - (a[1] + a[3])) / 2 < 0.4
                            full = c[3] - c[1] >= 0.8 * thick
                        else:
                            overlap = min(bounds[3], c[3]) - max(bounds[1], c[1])
                            aligned = abs((c[0] + c[2]) - (a[0] + a[2])) / 2 < 0.4
                            full = c[2] - c[0] >= 0.8 * thick
                        if overlap > 0.4 and aligned and full:
                            occluded = True
                            break
                    if occluded:
                        continue
                    matches.append(
                        ExteriorSlidingDoorFootprintBridge(
                            first_host_path_id=i,
                            second_host_path_id=j,
                            jamb_cap_path_ids=capids,
                            sliding_track_path_ids=trackids,
                            label_text=label,
                            bounds_pdf_pts=bounds,
                            axis=axis,
                            page_index=page_index,
                        )
                    )
        unique = {
            (m.first_host_path_id, m.second_host_path_id, m.bounds_pdf_pts): m
            for m in matches
        }
        # If multiple wall hosts explain the same printed sliding door,
        # ownership is not unique. Never pick a plan-specific nearest pair.
        if len(unique) == 1:
            result.extend(unique.values())
        elif len(unique) > 1:
            host_pairs = {(m.first_host_path_id, m.second_host_path_id) for m in unique.values()}
            if len(host_pairs) == 1:
                result.append(next(iter(unique.values())))
    opening_groups = {}
    for b in result:
        key = (b.first_host_path_id, b.second_host_path_id, b.bounds_pdf_pts)
        opening_groups.setdefault(key, []).append(b)

    deduped_result = {}
    for key, bridges in opening_groups.items():
        if len(bridges) == 1:
            deduped_result[key] = bridges[0]
        else:
            prefixes = {
                re.sub(r"[\d\s_-]+", "", b.label_text).upper().replace("5D", "SD")
                for b in bridges
            }
            if len(prefixes) == 1:
                deduped_result[key] = bridges[0]

    owner_pairs = {}
    for b in deduped_result.values():
        key = (b.first_host_path_id, b.second_host_path_id)
        owner_pairs[key] = owner_pairs.get(key, 0) + 1
    return tuple(
        sorted(
            (
                b
                for b in deduped_result.values()
                if owner_pairs[(b.first_host_path_id, b.second_host_path_id)] == 1
            ),
            key=lambda b: (b.first_host_path_id, b.second_host_path_id),
        )
    )
