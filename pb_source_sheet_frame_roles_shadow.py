"""Source-native sheet-frame/title-grid exclusion, strictly noncommercial.

Four unlayered unfilled thin native lines must close ONE broad source sheet
border with exact corner contact, and original printed DRAWING, REVISION and
SCALE text must be just beyond its bottom edge. No page-coordinate crop, layer
guess, project ID, threshold snap, wall synthesis, FIRM or quantity promotion.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import math
from typing import Any

_NOISE_PT = 0.05
_MIN_COVERAGE = 0.65


def _point(value: Any) -> tuple[float, float]:
    if hasattr(value, "x") and hasattr(value, "y"):
        return float(value.x), float(value.y)
    return float(value[0]), float(value[1])


def _native_unlayered_rule(
    index: int, row: Mapping[str, Any] | object,
) -> tuple[int, str, float, float, float, float] | None:
    if not isinstance(row, Mapping):
        return None
    if str(row.get("layer") or "").strip() or row.get("fill") is not None:
        return None
    if row.get("type") not in ("s", None):
        return None
    items = row.get("items") or ()
    if len(items) != 1 or items[0][0] != "l":
        return None
    try:
        x0, y0 = _point(items[0][1])
        x1, y1 = _point(items[0][2])
        width = float(row.get("width"))
        color = row.get("color")
        if not all(math.isfinite(v) for v in (x0, y0, x1, y1, width)):
            return None
        if not (0 < width <= 1.0):
            return None
        if color is not None and (
            len(color) != 3 or any(
                type(v) not in (int, float) or not math.isfinite(v)
                or abs(v) > 0.08 for v in color
            )
        ):
            return None
        dashes = "".join(str(row.get("dashes") or "").split())
        if dashes not in ("", "[]0"):
            return None
        if abs(y0 - y1) <= _NOISE_PT and abs(x0 - x1) > _NOISE_PT:
            return index, "h", min(x0, x1), y0, max(x0, x1), y0
        if abs(x0 - x1) <= _NOISE_PT and abs(y0 - y1) > _NOISE_PT:
            return index, "v", x0, min(y0, y1), x0, max(y0, y1)
    except (ValueError, TypeError, IndexError, OverflowError):
        return None
    return None


def _title_words(words: Sequence[Mapping[str, Any] | Sequence[Any]]):
    rows = []
    for word in words:
        try:
            if isinstance(word, Mapping):
                raw = word.get("text")
                r = word.get("bbox_pdf_pts") or word.get("bbox")
            else:
                raw, r = word[4], word[:4]
            x0, y0, x1, y1 = (float(v) for v in r)
            if not all(map(math.isfinite, (x0, y0, x1, y1))):
                continue
            token = "".join(c for c in str(raw).upper() if c.isalpha())
            if token in {"DRAWING", "REVISION", "SCALE"}:
                rows.append((token, x0, y0, x1, y1))
        except (ValueError, TypeError, IndexError, KeyError):
            continue
    return tuple(rows)


def source_sheet_frame_nonwall_path_ids(
    drawings: Sequence[Mapping[str, Any] | object],
    source_words: Sequence[Mapping[str, Any] | Sequence[Any]],
) -> frozenset[int]:
    """Return only original native rule IDs supporting a unique title-bearing sheet.

    Empty on missing labels, ambiguous frames, nonexact corners or absent
    original path geometry. Proof is negative wall-role evidence, never
    geometry or authentication of the building.
    """
    if not drawings or not source_words:
        return frozenset()
    lines = [
        row for idx, raw in enumerate(drawings)
        if (row := _native_unlayered_rule(idx, raw)) is not None
    ]
    if not 4 <= len(lines) <= 20_000:
        return frozenset()
    xs = [q for _, _, x0, _, x1, _ in lines for q in (x0, x1)]
    ys = [q for _, _, _, y0, _, y1 in lines for q in (y0, y1)]
    dx, dy = max(xs) - min(xs), max(ys) - min(ys)
    if dx <= 0 or dy <= 0:
        return frozenset()
    h = sorted(
        (r for r in lines if r[1] == "h" and r[4] - r[2] >= _MIN_COVERAGE * dx),
        key=lambda r: (-(r[4] - r[2]), r[0]),
    )[:32]
    v = sorted(
        (r for r in lines if r[1] == "v" and r[5] - r[3] >= _MIN_COVERAGE * dy),
        key=lambda r: (-(r[5] - r[3]), r[0]),
    )[:32]
    titles = _title_words(source_words)
    if not h or len(v) < 2 or len(titles) < 3:
        return frozenset()
    discovered: dict[tuple[float, ...], tuple[set[int], tuple[float, ...]]] = {}
    for i, left in enumerate(v):
        for right in v[i + 1:]:
            lx, rx = sorted((left[2], right[2]))
            top, bottom = left[3], left[5]
            if rx - lx < _MIN_COVERAGE * dx or bottom - top < _MIN_COVERAGE * dy:
                continue
            if abs(left[3] - right[3]) > _NOISE_PT or abs(left[5] - right[5]) > _NOISE_PT:
                continue
            horizontal = [
                r for r in h
                if abs(r[2] - lx) <= _NOISE_PT and abs(r[4] - rx) <= _NOISE_PT
                and (abs(r[3] - top) <= _NOISE_PT or abs(r[3] - bottom) <= _NOISE_PT)
            ]
            upper = [r for r in horizontal if abs(r[3] - top) <= _NOISE_PT]
            lower = [r for r in horizontal if abs(r[3] - bottom) <= _NOISE_PT]
            if len(upper) != 1 or len(lower) != 1:
                continue
            footer_limit = bottom + 0.16 * (bottom - top)
            title_hits = {
                token for token, x0, y0, x1, y1 in titles
                if lx - _NOISE_PT <= x0 <= x1 <= rx + _NOISE_PT
                and bottom - _NOISE_PT <= y0 <= y1 <= footer_limit
            }
            if not {"DRAWING", "REVISION", "SCALE"} <= title_hits:
                continue
            key = tuple(round(k, 4) for k in (lx, top, rx, bottom))
            ids = {left[0], right[0], upper[0][0], lower[0][0]}
            # Two distinct source-native frame candidates at identical
            # geometry are still competing original owners; do not let
            # a dict overwrite silently elect either one.
            if key in discovered:
                return frozenset()
            discovered[key] = (ids, (lx, top, rx, bottom, footer_limit))
    if not discovered:
        return _source_margin_frame(lines, titles, dx, dy)
    if len(discovered) != 1:
        return frozenset()
    ids, (lx, top, rx, bottom, footer_limit) = next(iter(discovered.values()))
    # Native title grid underneath the verified main drawing frame. Each
    # grid rule is source-only line ink, never a wall. A title word by itself
    # does NOT prove an unrelated off-page path belongs to this grid.
    for idx, axis, x0, y0, x1, y1 in lines:
        if (
            lx - _NOISE_PT <= x0 <= x1 <= rx + _NOISE_PT
            and bottom - _NOISE_PT <= y0 <= y1 <= footer_limit
        ):
            ids.add(idx)
    return frozenset(ids)


def _source_margin_frame(lines, titles, dx, dy):
    """Recognise a sheet with symmetric corner interruptions and a ruled side title block.

    Require four unique outer rules, matching corner gaps, and a title strip
    bounded by two long parallel rules with multiple transverse grid rules.
    No wall is removed merely because it is outside a candidate building.
    """
    tol = _NOISE_PT
    xmin = min(r[2] for r in lines)
    ymin = min(r[3] for r in lines)
    xmax = max(r[4] for r in lines)
    ymax = max(r[5] for r in lines)
    sides = [
        [r for r in lines if r[1]=="h" and abs(r[3]-ymin)<=tol and r[4]-r[2]>=.9*dx],
        [r for r in lines if r[1]=="h" and abs(r[3]-ymax)<=tol and r[4]-r[2]>=.9*dx],
        [r for r in lines if r[1]=="v" and abs(r[2]-xmin)<=tol and r[5]-r[3]>=.9*dy],
        [r for r in lines if r[1]=="v" and abs(r[2]-xmax)<=tol and r[5]-r[3]>=.9*dy],
    ]
    if any(len(side)!=1 for side in sides):
        return frozenset()
    top,bottom,left,right = (side[0] for side in sides)
    gaps = [r[2]-xmin for r in (top,bottom)] + [xmax-r[4] for r in (top,bottom)]
    gaps += [r[3]-ymin for r in (left,right)] + [ymax-r[5] for r in (left,right)]
    if min(gaps)<=tol or max(gaps)-min(gaps)>tol or max(gaps)>.05*min(dx,dy):
        return frozenset()
    # Check both axes and sides in the native coordinate frame.
    strips=[]
    for axis,lo,hi,span,along_lo,along_hi in (
        ("v",xmin,xmax,dx,ymin,ymax),("h",ymin,ymax,dy,xmin,xmax)):
        cross = 2 if axis=="v" else 3
        start = 3 if axis=="v" else 2
        end = 5 if axis=="v" else 4
        long = [r for r in lines if r[1]==axis and r[end]-r[start]>=.8*(along_hi-along_lo)]
        for i,a in enumerate(long):
            for b in long[i+1:]:
                u,v=sorted((a[cross],b[cross]))
                if not tol<v-u<=.16*span:
                    continue
                if min(u-lo,hi-v)>.03*span:
                    continue
                if min(u-lo,hi-v)<=tol:
                    continue
                if abs(a[start]-b[start])>tol or abs(a[end]-b[end])>tol:
                    continue
                l,h=a[start],a[end]
                hits={t[0] for t in titles if
                    (u<=t[1]<=t[3]<=v and l<=t[2]<=t[4]<=h if axis=="v"
                     else u<=t[2]<=t[4]<=v and l<=t[1]<=t[3]<=h)}
                if hits!={"DRAWING","REVISION","SCALE"}:
                    continue
                rules=[r for r in lines if r[1]!=axis and
                    abs(r[cross]-u)<=tol and abs(r[cross+2]-v)<=tol and l<=r[start]<=h]
                if len({round(r[start],2) for r in rules})<3:
                    continue
                ids={a[0],b[0]}
                ids.update(r[0] for r in lines if
                    (u-tol<=r[2]<=r[4]<=v+tol and l-tol<=r[3]<=r[5]<=h+tol if axis=="v"
                     else u-tol<=r[3]<=r[5]<=v+tol and l-tol<=r[2]<=r[4]<=h+tol))
                strips.append(ids)
    if len(strips)!=1:
        return frozenset()
    return frozenset(strips[0] | {r[0] for r in (top,bottom,left,right)})


def blank_source_sheet_rules(original, candidates, source_words):
    """Keep original path offsets and never mutate source evidence."""
    if len(original)!=len(candidates):
        raise ValueError("source_native_path_identity_length_mismatch")
    ids=source_sheet_frame_nonwall_path_ids(original,source_words)
    blank={"layer":"","fill":None,"color":None,"items":()}
    return tuple(blank if i in ids else row for i,row in enumerate(candidates)), sum(
        bool(candidates[i].get("items")) for i in ids)
