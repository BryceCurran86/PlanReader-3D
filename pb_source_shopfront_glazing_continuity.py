"""Exterior shopfront / curtain-wall glazing runs as footprint continuity only.

A commercial shopfront is drawn as a narrow band of thin parallel strokes
(glass and frame lines) running along the building line, broken into panels
by mullions, with a printed window code beside it. Unlike a punched window it
has no wall fill on either side of each pane, so the paired-chevron window
detector cannot host it and the exterior shell stays open.

This producer recognises such a run from source geometry alone:

* two or more thin, dark, solid, axis-aligned stroke tracks, parallel and no
  more than ``MAX_BAND_WIDTH_PT`` apart (a frame, not a wall band);
* panel breaks (mullions) at matching positions on at least two tracks;
* a printed window code beside the run;
* a native wall band within reach at BOTH ends of the run;
* the tag is claimed by this band alone: a tag reachable from two different
  parallel bands is ambiguous and nothing is emitted for it.

Gaps inside the run (posts, columns, an opening whose glazing line continues
on another track) are joined only up to ``2 * band width``. The output is the
existing :class:`WindowFootprintBridge` so every downstream filter (host
membership, viewport scoping, endpoint review) applies unchanged. It is
topology only: never a physical wall, never a measurement.
"""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Mapping, Sequence

from pb_source_window_footprint_continuity import (
    WindowFootprintBridge,
    _WINDOW_CODE,
    _DOOR_CODE,
    _words,
)

MAX_STROKE_WIDTH_PT = 0.6
MAX_DARK_CHANNEL = 0.3
MIN_SEGMENT_PT = 2.0
TRACK_KEY_PT = 0.05
MULLION_GAP_PT = 4.0
MIN_BAND_WIDTH_PT = 1.5
MAX_BAND_WIDTH_PT = 12.0
MIN_RUN_PT = 60.0
MIN_SHARED_BREAKS = 2
BREAK_MATCH_PT = 0.6
LABEL_REACH_PT = 40.0
MIN_TWO_TRACK_FRACTION = 0.5


def _pt(value: Any) -> tuple[float, float] | None:
    try:
        if hasattr(value, "x") and hasattr(value, "y"):
            x, y = float(value.x), float(value.y)
        else:
            x, y = float(value[0]), float(value[1])
    except (OverflowError, TypeError, ValueError, IndexError):
        return None
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    return x, y


def _is_thin_dark_solid(row: Mapping[str, Any]) -> bool:
    color = row.get("color")
    if not isinstance(color, (tuple, list)) or len(color) < 3:
        return False
    try:
        channels = tuple(float(c) for c in color[:3])
        if not all(math.isfinite(c) and 0.0 <= c <= MAX_DARK_CHANNEL for c in channels):
            return False
        width = float(row.get("width"))
    except (OverflowError, TypeError, ValueError):
        return False
    if not math.isfinite(width) or not 0.0 <= width <= MAX_STROKE_WIDTH_PT:
        return False
    dashes = str(row.get("dashes") or "").strip()
    if dashes and not dashes.startswith("[]"):
        return False
    return True


def _segments(drawings: Sequence[Mapping[str, Any] | object]):
    """Yield (axis, track coordinate, lo, hi, path id) for thin dark strokes."""
    for idx, row in enumerate(drawings):
        if not isinstance(row, Mapping) or not _is_thin_dark_solid(row):
            continue
        items = row.get("items", ())
        if not isinstance(items, (list, tuple)):
            continue
        for item in items:
            if not isinstance(item, (list, tuple)) or len(item) < 3 or item[0] != "l":
                continue
            a, b = _pt(item[1]), _pt(item[2])
            if a is None or b is None:
                continue
            if abs(a[0] - b[0]) < 0.1 and abs(a[1] - b[1]) >= MIN_SEGMENT_PT:
                yield "v", a[0], min(a[1], b[1]), max(a[1], b[1]), idx
            elif abs(a[1] - b[1]) < 0.1 and abs(a[0] - b[0]) >= MIN_SEGMENT_PT:
                yield "h", a[1], min(a[0], b[0]), max(a[0], b[0]), idx


def _merge(intervals: Sequence[tuple[float, float]], tol: float) -> list[list[float]]:
    out: list[list[float]] = []
    for lo, hi in sorted(intervals):
        if out and lo <= out[-1][1] + tol:
            out[-1][1] = max(out[-1][1], hi)
        else:
            out.append([lo, hi])
    return out


def _breaks(intervals: Sequence[tuple[float, float]], lo: float, hi: float) -> list[float]:
    """Mid-points of short panel breaks (mullions) inside [lo, hi]."""
    raw = _merge(intervals, 0.2)
    out = []
    for (a0, a1), (b0, b1) in zip(raw, raw[1:]):
        gap = b0 - a1
        if 0.2 < gap <= MULLION_GAP_PT and lo < a1 and b0 < hi:
            out.append(0.5 * (a1 + b0))
    return out


def _valid_host_path_ids(bar: Any) -> frozenset[int]:
    path_reader = getattr(bar, "native_path_indices", None)
    if callable(path_reader):
        try:
            path_ids = path_reader()
        except (OverflowError, TypeError, ValueError):
            return frozenset()
    else:
        path_ids = getattr(bar, "path_indices", None) or (
            getattr(bar, "path_index", None),
        )
    if not isinstance(path_ids, (tuple, list, set, frozenset)) or not path_ids:
        return frozenset()
    if any(
        type(path_id) is not int or path_id < 0
        for path_id in path_ids
    ):
        return frozenset()
    return frozenset(path_ids)


def _covered_length(merged: Sequence[Sequence[float]], lo: float, hi: float) -> float:
    return sum(max(0.0, min(b, hi) - max(a, lo)) for a, b in merged)


def _runs_outside_bars(axis, mid, width, intervals, bar_hit, step=1.0):
    """Maximal glazed runs along a band, cut wherever the band is wall.

    A sample counts as glazed when any track is present there and the band
    centre is not inside a native wall band. Gaps without a track (posts,
    columns) are joined up to ``2 * width``; a wall band always cuts.
    """
    if not intervals:
        return []
    lo_all = min(a for a, _ in intervals)
    hi_all = max(b for _, b in intervals)
    runs: list[list[float]] = []
    cur: list[float] | None = None
    s = lo_all
    while s <= hi_all + 1e-9:
        x, y = (s, mid) if axis == "h" else (mid, s)
        if bar_hit(x, y):
            if cur is not None:
                runs.append(cur)
            cur = None
        elif any(a <= s <= b for a, b in intervals):
            if cur is not None and s - cur[1] <= 2.0 * width + step:
                cur[1] = s
            else:
                if cur is not None:
                    runs.append(cur)
                cur = [s, s]
        s += step
    if cur is not None:
        runs.append(cur)
    return [(a, b) for a, b in runs]


def detect_exterior_shopfront_glazing_bridges(
    drawings: Sequence[Mapping[str, Any] | object],
    source_words: Sequence[Mapping[str, Any] | Sequence[Any]],
    *,
    page_index: int = -1,
    wall_bars: Sequence[Any] | None = None,
) -> tuple[WindowFootprintBridge, ...]:
    labels = _words(source_words, pattern=_WINDOW_CODE)
    door_labels = _words(source_words, pattern=_DOOR_CODE)
    if not labels or not wall_bars:
        return ()
    bars = [
        bar for bar in wall_bars
        if getattr(bar, "polygon", None) is not None
        and not bar.polygon.is_empty and bar.polygon.is_valid
    ]
    if not bars:
        return ()

    tracks: dict[tuple[str, float], list[tuple[float, float, int]]] = defaultdict(list)
    for axis, coord, lo, hi, idx in _segments(drawings):
        key = (axis, round(coord / TRACK_KEY_PT) * TRACK_KEY_PT)
        tracks[key].append((lo, hi, idx))

    from shapely.geometry import box

    # Only PANELLED tracks (glass/frame lines broken by mullions) can form a
    # shopfront band. Continuous wall faces, slab edges and kerbs are not.
    panelled = {
        key for key, segs in tracks.items()
        if len(_breaks([(s[0], s[1]) for s in segs], -math.inf, math.inf)) >= MIN_SHARED_BREAKS
    }

    from shapely.geometry import Point
    from shapely.strtree import STRtree

    bar_polys = [bar.polygon for bar in bars]
    bar_tree = STRtree(bar_polys)

    def is_pane(i: int, axis: str, glass) -> bool:
        """A "wall band" that is really one glazed pane: two glass lines run along it from end to end, at least one
        of them strictly inside, and both stop with it at a panel break at each end. A solid wall has no such line inside."""
        bx0, by0, bx1, by1 = bar_polys[i].bounds
        lo, hi, c0, c1 = (bx0, bx1, by0, by1) if axis == "h" else (by0, by1, bx0, bx1)
        matched = inside = 0
        for c, raw in glass:
            if not c0 - BREAK_MATCH_PT <= c <= c1 + BREAK_MATCH_PT:
                continue
            for k, (a, b) in enumerate(raw):
                if abs(a - lo) <= BREAK_MATCH_PT and abs(b - hi) <= BREAK_MATCH_PT:
                    before = k > 0 and a - raw[k - 1][1] <= MULLION_GAP_PT
                    after = k + 1 < len(raw) and raw[k + 1][0] - b <= MULLION_GAP_PT
                    if before and after:
                        matched += 1
                        inside += c0 + 2 * TRACK_KEY_PT < c < c1 - 2 * TRACK_KEY_PT
        return matched >= 2 and inside >= 1

    def bar_hit(x: float, y: float, axis: str, glass, panes: dict) -> bool:
        pt = Point(x, y)
        for i in bar_tree.query(pt):
            i = int(i)
            if bar_polys[i].covers(pt):
                if i not in panes:
                    panes[i] = is_pane(i, axis, glass)
                if not panes[i]:
                    return True
        return False

    candidates: list[tuple[tuple[str, float, float], WindowFootprintBridge]] = []
    claims: dict[tuple[str, float, float], set[tuple[str, int]]] = defaultdict(set)
    seen: set[tuple[str, int, int, int]] = set()
    for axis in ("h", "v"):
        coords = sorted(c for a, c in panelled if a == axis)
        # Cluster parallel tracks into narrow bands.
        clusters: list[list[float]] = []
        for c in coords:
            if clusters and c - clusters[-1][0] <= MAX_BAND_WIDTH_PT:
                clusters[-1].append(c)
            else:
                clusters.append([c])
        for cluster in clusters:
            if len(cluster) < 2:
                continue
            lo_c, hi_c = cluster[0], cluster[-1]
            width = hi_c - lo_c
            if not MIN_BAND_WIDTH_PT <= width <= MAX_BAND_WIDTH_PT:
                continue
            per_track = {
                c: _merge([(s[0], s[1]) for s in tracks[(axis, c)]], MULLION_GAP_PT)
                for c in cluster
            }
            glass = [(c, _merge([(s[0], s[1]) for s in tracks[(axis, c)]], 0.2)) for c in cluster]
            panes: dict[int, bool] = {}
            for run_lo, run_hi in _runs_outside_bars(
                axis, 0.5 * (lo_c + hi_c), width,
                [tuple(iv) for c in cluster for iv in per_track[c]],
                lambda x, y: bar_hit(x, y, axis, glass, panes),
            ):
                length = run_hi - run_lo
                if length < MIN_RUN_PT:
                    continue
                # Most of the run carries two or more tracks: a frame band,
                # not a single kerb or slab edge line.
                step = max(1.0, length / 200.0)
                n = two = 0
                s = run_lo + 0.5 * step
                while s < run_hi:
                    n += 1
                    if sum(
                        any(a <= s <= b for a, b in per_track[c]) for c in cluster
                    ) >= 2:
                        two += 1
                    s += step
                if n == 0 or two / n < MIN_TWO_TRACK_FRACTION:
                    continue
                # Mullions: panel breaks at matching positions on >= 2 tracks.
                brk = {
                    c: _breaks([(x[0], x[1]) for x in tracks[(axis, c)]], run_lo, run_hi)
                    for c in cluster
                }
                shared = 0
                pool = sorted({b for c in cluster for b in brk[c]})
                last = -math.inf
                for b in pool:
                    if b - last <= 2 * BREAK_MATCH_PT:
                        continue
                    if sum(any(abs(b - x) <= BREAK_MATCH_PT for x in brk[c]) for c in cluster) >= 2:
                        shared += 1
                        last = b
                if shared < MIN_SHARED_BREAKS:
                    continue
                # A matching printed tag names one source-owned glazed
                # assembly, not an entire façade containing distinct windows
                # or an entrance. Never choose the first tag in PDF order.
                # Splitting a run at tag positions would invent jambs;
                # separately bounded native runs remain eligible.
                mid_c = 0.5 * (lo_c + hi_c)

                def in_run(bounds):
                    x0, y0, x1, y1 = bounds
                    along = 0.5 * (x0 + x1) if axis == "h" else 0.5 * (y0 + y1)
                    across = 0.5 * (y0 + y1) if axis == "h" else 0.5 * (x0 + x1)
                    return run_lo <= along <= run_hi and abs(across - mid_c) <= LABEL_REACH_PT

                matching = {
                    (text.upper(), bounds)
                    for text, bounds in labels if in_run(bounds)
                }
                if len(matching) != 1 or any(
                    in_run(bounds) for _, bounds in door_labels
                ):
                    continue
                key_text, label_box = next(iter(matching))
                label_text = next(text for text, bounds in labels
                                  if text.upper() == key_text and bounds == label_box)
                label_key = key_text, round(label_box[0], 1), round(label_box[1], 1)
                # Native wall bands within reach at both ends.
                reach = max(2.0 * width, MULLION_GAP_PT)

                def _end_box(end: float, outward: float):
                    a, b = sorted((end, end + outward * reach))
                    if axis == "h":
                        return box(a, lo_c, b, hi_c)
                    return box(lo_c, a, hi_c, b)

                def _host(end: float, outward: float):
                    probe = _end_box(end, outward)
                    matches = []
                    for bar in bars:
                        if bar.polygon.intersects(probe):
                            d = bar.polygon.distance(
                                _end_box(end, 0.0001 * outward)
                            )
                            matches.append((d, bar))
                    if not matches:
                        return None
                    matches.sort(key=lambda match: match[0])
                    if len(matches) > 1 and math.isclose(matches[0][0], matches[1][0], abs_tol=TRACK_KEY_PT):
                        return None
                    return matches[0]

                first = _host(run_lo, -1.0)
                second = _host(run_hi, 1.0)
                if first is None or second is None or first[1] is second[1]:
                    continue
                first_id = getattr(first[1], "path_index", -1)
                second_id = getattr(second[1], "path_index", -1)
                first_paths = _valid_host_path_ids(first[1])
                second_paths = _valid_host_path_ids(second[1])
                if (
                    type(first_id) is not int
                    or type(second_id) is not int
                    or first_id not in first_paths
                    or second_id not in second_paths
                    or first_paths.intersection(second_paths)
                ):
                    continue
                lo_ext = run_lo - first[0] - 0.5
                hi_ext = run_hi + second[0] + 0.5
                if axis == "h":
                    bounds = (lo_ext, lo_c, hi_ext, hi_c)
                else:
                    bounds = (lo_c, lo_ext, hi_c, hi_ext)
                outer_ids = sorted({x[2] for c in (lo_c, hi_c) for x in tracks[(axis, c)]
                                    if x[0] < run_hi and x[1] > run_lo})
                markers = (outer_ids[0], outer_ids[-1]) if outer_ids else (-1, -1)
                key = (axis, int(round(mid_c * 10)), int(round(run_lo)), int(round(run_hi)))
                if key in seen:
                    continue
                seen.add(key)
                claims[label_key].add((axis, int(round(mid_c * 10))))
                candidates.append((label_key, WindowFootprintBridge(
                    left_host_path_id=int(getattr(first[1], "path_index", -1)),
                    right_host_path_id=int(getattr(second[1], "path_index", -1)),
                    marker_path_ids=markers,
                    label_text=label_text,
                    bounds_pdf_pts=tuple(float(v) for v in bounds),
                    axis=axis,
                    page_index=page_index,
                )))
    # Ambiguity: one printed tag claimed by two different parallel bands
    # (e.g. a glazing line and a bench or sill line) names neither; abstain.
    return tuple(
        bridge for label_key, bridge in candidates if len(claims[label_key]) == 1
    )
