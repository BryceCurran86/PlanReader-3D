"""Blank explicitly named annotation/dimension CAD layers from NEW wall tracing.

A CAD export that names its layers can draw dimension chains, callout
leaders and setout lines in the same black hairline as walls. Those strokes
are drafting annotation, not construction: when admitted as wall ink, the
external boundary trace detours along a dimension line and encloses a
pocket of empty paper outside the building.

Only rows whose layer name *explicitly* says annotation/dimension are
blanked. Anonymous ink, wall-named layers and every other row are untouched,
so a plan without named layers is byte-identical. Blanked rows keep their
index (an inert empty row), so source-native path numbers never shift.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

from pb_layered_wall_doorway_room_ring_shadow import is_explicit_wall_layer_name

_ANNOTATION_LAYER_TOKENS = frozenset({
    "annotation", "annotations", "anno",
    "dimension", "dimensions", "dim", "dims",
})
_BLANK: Mapping[str, Any] = {"layer": "", "fill": None, "color": None, "items": ()}


def is_explicit_annotation_layer_name(layer: Any) -> bool:
    if not isinstance(layer, str) or not layer:
        return False
    if is_explicit_wall_layer_name(layer):
        return False
    return bool(set(re.findall(r"[a-z]+", layer.lower())) & _ANNOTATION_LAYER_TOKENS)


def blank_explicit_annotation_layers(
    original: Sequence[Mapping[str, Any]],
    candidates: Sequence[Mapping[str, Any]],
) -> tuple[tuple[Mapping[str, Any], ...], int]:
    """Return ``candidates`` with rows on named annotation layers blanked.

    The layer is read from ``original`` (the unscoped source row at the same
    index) so an earlier selector that already blanked a row cannot hide it.
    """
    if len(original) != len(candidates):
        raise ValueError("source_native_path_identity_length_mismatch")
    out: list[Mapping[str, Any]] = []
    blanked = 0
    for row, cand in zip(original, candidates):
        layer = row.get("layer") if isinstance(row, Mapping) else None
        if is_explicit_annotation_layer_name(layer) and isinstance(cand, Mapping) and cand.get("items"):
            out.append(_BLANK)
            blanked += 1
        else:
            out.append(cand)
    return tuple(out), blanked


# --- Text frames ----------------------------------------------------------
# A drafted tag (window size, room code, note) is often boxed by hairline
# strokes that hug its text. CAD exports may put that box on a wall layer,
# so the layer name cannot decide. Geometry can: every segment of a frame
# edge sits within a few points of the label box and never runs past it,
# whereas walls and dimension lines are longer than any label they pass.
_FRAME_MARGIN_PT = 3.0
_FRAME_MAX_STROKE_PT = 0.6
_FRAME_MIN_SIDE_COVER = 0.7
_FRAME_MIN_SIDES = 3
_AXIS_TOL_PT = 0.05


def _label_boxes(words: Sequence[Sequence[Any]]) -> list[tuple[float, float, float, float]]:
    """Union box of each source text line (``block_no``, ``line_no``).

    Words without line numbers are their own label.
    """
    groups: dict[Any, list[float]] = {}
    for n, w in enumerate(words):
        try:
            x0, y0, x1, y1 = (float(v) for v in w[:4])
        except (TypeError, ValueError):
            continue
        if not (x1 > x0 and y1 > y0) or not str(w[4] if len(w) > 4 else "").strip():
            continue
        key: Any = (int(w[5]), int(w[6])) if len(w) >= 7 else ("word", n)
        g = groups.get(key)
        if g is None:
            groups[key] = [x0, y0, x1, y1]
        else:
            g[0], g[1], g[2], g[3] = min(g[0], x0), min(g[1], y0), max(g[2], x1), max(g[3], y1)
    return [tuple(g) for g in groups.values()]  # type: ignore[misc]


def _row_segments(row: Mapping[str, Any]) -> list[tuple[float, float, float, float]] | None:
    """Axis-parallel hairline segments of a stroke-only row, else ``None``."""
    if row.get("fill") is not None:
        return None
    width = row.get("width")
    try:
        if width is not None and float(width) > _FRAME_MAX_STROKE_PT:
            return None
    except (TypeError, ValueError):
        return None
    segs = []
    for item in row.get("items") or ():
        if not item or item[0] != "l" or len(item) < 3:
            return None
        try:
            (ax, ay), (bx, by) = (float(item[1][0]), float(item[1][1])), (float(item[2][0]), float(item[2][1]))
        except (TypeError, ValueError, IndexError):
            return None
        if abs(ax - bx) > _AXIS_TOL_PT and abs(ay - by) > _AXIS_TOL_PT:
            return None
        segs.append((ax, ay, bx, by))
    return segs or None


def _frame_side(seg: tuple[float, float, float, float], box: tuple[float, float, float, float]) -> str | None:
    ax, ay, bx, by = seg
    x0, y0, x1, y1 = box
    m = _FRAME_MARGIN_PT
    if abs(ax - bx) <= _AXIS_TOL_PT:  # vertical
        lo, hi = min(ay, by), max(ay, by)
        if lo < y0 - m or hi > y1 + m:
            return None
        if (min(hi, y1) - max(lo, y0)) < _FRAME_MIN_SIDE_COVER * (y1 - y0):
            return None
        if abs(ax - x0) <= m and ax <= x0 + _AXIS_TOL_PT:
            return "left"
        if abs(ax - x1) <= m and ax >= x1 - _AXIS_TOL_PT:
            return "right"
        return None
    lo, hi = min(ax, bx), max(ax, bx)
    if lo < x0 - m or hi > x1 + m:
        return None
    if (min(hi, x1) - max(lo, x0)) < _FRAME_MIN_SIDE_COVER * (x1 - x0):
        return None
    if abs(ay - y0) <= m and ay <= y0 + _AXIS_TOL_PT:
        return "top"
    if abs(ay - y1) <= m and ay >= y1 - _AXIS_TOL_PT:
        return "bottom"
    return None


_AXIS = {"left": "v", "right": "v", "top": "h", "bottom": "h"}
_PERPENDICULAR = {"left": "h", "right": "h", "top": "v", "bottom": "v"}
_CORNER_TOL_PT = 0.5


def _share_endpoint(a: Sequence[tuple[float, float, float, float]], b: Sequence[tuple[float, float, float, float]]) -> bool:
    pa = [(s[0], s[1]) for s in a] + [(s[2], s[3]) for s in a]
    pb = [(s[0], s[1]) for s in b] + [(s[2], s[3]) for s in b]
    return any(abs(x - u) <= _CORNER_TOL_PT and abs(y - v) <= _CORNER_TOL_PT for x, y in pa for u, v in pb)


def blank_text_frame_strokes(
    original: Sequence[Mapping[str, Any]],
    candidates: Sequence[Mapping[str, Any]],
    words: Sequence[Sequence[Any]],
) -> tuple[tuple[Mapping[str, Any], ...], int]:
    """Return ``candidates`` with hairline frames around text labels blanked.

    A stroke-only hairline row is a frame edge of a label when each of its
    segments is axis-parallel, lies on (within ``_FRAME_MARGIN_PT`` outside)
    one side of the label box, covers most of that side and never runs past
    the label's extent. Rows are blanked only for labels framed on at least
    ``_FRAME_MIN_SIDES`` sides. Geometry is read from ``original`` and row
    indices are preserved.
    """
    if len(original) != len(candidates):
        raise ValueError("source_native_path_identity_length_mismatch")
    labels = _label_boxes(words)
    if not labels:
        return tuple(candidates), 0
    edges: list[tuple[int, list[tuple[float, float, float, float]], tuple[float, float, float, float]]] = []
    for idx, (row, cand) in enumerate(zip(original, candidates)):
        if not isinstance(row, Mapping) or not isinstance(cand, Mapping) or not cand.get("items"):
            continue
        segs = _row_segments(row)
        if segs is None:
            continue
        xs = [v for s in segs for v in (s[0], s[2])]
        ys = [v for s in segs for v in (s[1], s[3])]
        edges.append((idx, segs, (min(xs), min(ys), max(xs), max(ys))))
    if not edges:
        return tuple(candidates), 0
    blank_idx: set[int] = set()
    m = _FRAME_MARGIN_PT
    from shapely.geometry import box as bounds_box
    from shapely.strtree import STRtree
    index = STRtree([bounds_box(*ext) for _,_,ext in edges])
    for box in labels:
        found: list[tuple[int, str, list[tuple[float, float, float, float]]]] = []
        for j in sorted(index.query(bounds_box(box[0]-m,box[1]-m,box[2]+m,box[3]+m))):
            idx, segs, ext = edges[int(j)]
            if ext[2] < box[0] - m or ext[0] > box[2] + m or ext[3] < box[1] - m or ext[1] > box[3] + m:
                continue
            row_sides = {_frame_side(s, box) for s in segs}
            if None in row_sides:
                continue
            found.extend((idx, side, segs) for side in row_sides)
        # A frame is a connected outline: keep only edges that meet an edge
        # of a perpendicular side at a shared endpoint (a corner).
        connected = [
            (idx, side) for idx, side, segs in found
            if any(
                _PERPENDICULAR[side] == _AXIS[other] and _share_endpoint(segs, osegs)
                for _oidx, other, osegs in found
            )
        ]
        if len({side for _idx, side in connected}) >= _FRAME_MIN_SIDES:
            blank_idx.update(idx for idx, _side in connected)
    if not blank_idx:
        return tuple(candidates), 0
    out = tuple(_BLANK if i in blank_idx else c for i, c in enumerate(candidates))
    return out, len(blank_idx)
