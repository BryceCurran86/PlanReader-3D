"""Room floor areas from figured dimensions that span facing wall faces (shadow, evidence only).

Detail plans (wet-area layouts, enlarged room plans) dimension each room as wall | clear | wall.
This module accepts a figured clear dimension only when geometry corroborates it:

* the sheet states exactly one drawing scale (``1:N``); several different scales abstain;
* a horizontal figured value is a clear width when two facing wall bodies (dark filled, running
  vertically) stand that far apart at the stated scale (within 2 %) with the text between them, and
  likewise for a vertical value with horizontal walls;
* a horizontal and a vertical clear dimension form a room when the rectangle they span is bounded by
  wall faces: every side is covered by a wall face for at least 25 % of its length or stands between
  wall pieces at both of its corners (a doorway), and at least three sides are covered;
* a wall line crossing the interior over half its span divides it: that rectangle is not one room;
* candidates that fall inside a larger candidate sharing one of its dimensions (a linen cupboard in a
  laundry) yield to it, and overlapping rooms with different values abstain;
* a floor is TILES when a regular orthogonal grid of fine lines fills the room.

The area is the product of the two figured values: geometry chooses, the figured text supplies the
value. No room names, coordinates, pages or expected values. Evidence only, never a customer row.
"""
from __future__ import annotations

import bisect
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
import math
import re
from typing import Any, Iterable, Mapping, Optional, Sequence

MM_TO_PT_AT_FULL_SIZE = 72.0 / 25.4
_SPAN_TOL = 0.02
_MIN_ROOM_MM = 800.0
_FACE_TOL_PT = 1.0
_FACE_MIN_SHARE = 0.25
_DIVIDER_SHARE = 0.5
_FIGURE = re.compile(r"\d{1,2},\d{3}|\d{3,4}")
_SCALE = re.compile(r"1:(\d{1,4})")

STATUS_RESOLVED = "RESOLVED"
STATUS_ABSTAINED = "ABSTAINED"

Rect = tuple[float, float, float, float]


@dataclass(frozen=True)
class WallBoundedRoom:
    status: str
    reason: str
    room_rect_pdf_pts: Rect
    width_mm: Optional[float] = None
    depth_mm: Optional[float] = None
    area_m2: Optional[Decimal] = None
    floor_finish: Optional[str] = None
    width_text_bbox: Optional[Rect] = None
    depth_text_bbox: Optional[Rect] = None
    sheet_scale: Optional[int] = None  # a consumer prefers the larger-scale view of the same room


@dataclass(frozen=True)
class _Span:
    value_mm: float
    lo: float
    hi: float
    text_bbox: Rect


def sheet_scale(words: Iterable[Sequence[Any]]) -> Optional[int]:
    ratios = {int(m.group(1)) for w in words for m in [_SCALE.fullmatch(str(w[4]))] if m}
    ratios.discard(0)
    return next(iter(ratios)) if len(ratios) == 1 else None


def _rect(row: Mapping[str, Any]) -> Optional[Rect]:
    rect = row.get("rect")
    if rect is None:
        return None
    if hasattr(rect, "x0"):
        values = (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1))
    else:
        values = tuple(float(v) for v in rect)
    if len(values) != 4 or not all(math.isfinite(v) for v in values):
        return None
    if values[2] <= values[0] or values[3] <= values[1]:
        return None
    return values


def _wall_bodies(drawings: Sequence[Mapping[str, Any]]) -> list[Rect]:
    out = []
    for row in drawings:
        if not isinstance(row, Mapping):
            continue
        fill = row.get("fill")
        if not fill or len(fill) < 3 or max(float(v) for v in fill[:3]) >= 0.3:
            continue
        rect = _rect(row)
        if rect is not None:
            out.append(rect)
    return sorted(out)


def _spans(words, scale: int, runs_vertical: Sequence[Rect], runs_horizontal: Sequence[Rect]):
    widths, depths = [], []
    for word in words:
        text = str(word[4])
        if not _FIGURE.fullmatch(text):
            continue
        mm = float(text.replace(",", ""))
        if mm < _MIN_ROOM_MM:
            continue
        length = mm * MM_TO_PT_AT_FULL_SIZE / scale
        bbox = tuple(float(v) for v in word[:4])
        vertical_text = (bbox[3] - bbox[1]) > (bbox[2] - bbox[0])
        centre = ((bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2)
        bodies = runs_horizontal if vertical_text else runs_vertical
        out = depths if vertical_text else widths
        for a in bodies:
            for b in bodies:
                if vertical_text:
                    f0, f1, c = a[3], b[1], centre[1]
                    overlap = min(a[2], b[2]) - max(a[0], b[0])
                else:
                    f0, f1, c = a[2], b[0], centre[0]
                    overlap = min(a[3], b[3]) - max(a[1], b[1])
                if overlap > 0 and abs((f1 - f0) - length) <= _SPAN_TOL * length and f0 <= c <= f1:
                    out.append(_Span(mm, f0, f1, bbox))
    return widths, depths


_FACE_INDEX: dict[tuple[int, bool], tuple[Sequence[Rect], int, list[float], list[int]]] = {}


def _face_candidates(bodies: Sequence[Rect], face: float, along_x: bool) -> list[Rect]:
    """Bodies with either face near ``face``, in their original order.

    A coordinate index over both faces only narrows the search: every
    candidate is still checked by the exact face test in ``_coverage``.
    """
    key = (id(bodies), along_x)
    entry = _FACE_INDEX.get(key)
    if entry is None or entry[0] is not bodies or entry[1] != len(bodies):
        pairs = sorted(
            (v, i)
            for i, (x0, y0, x1, y1) in enumerate(bodies)
            for v in ((y0, y1) if along_x else (x0, x1))
        )
        if len(_FACE_INDEX) > 16:
            _FACE_INDEX.clear()
        entry = (bodies, len(bodies), [v for v, _ in pairs], [i for _, i in pairs])
        _FACE_INDEX[key] = entry
    _, _, values, owners = entry
    margin = _FACE_TOL_PT + 1e-6
    start = bisect.bisect_left(values, face - margin)
    stop = bisect.bisect_right(values, face + margin)
    return [bodies[i] for i in sorted(set(owners[start:stop]))]


def _coverage(bodies: Sequence[Rect], face: float, lo: float, hi: float, along_x: bool) -> tuple[float, bool, bool]:
    pieces = []
    at_lo = at_hi = False
    for x0, y0, x1, y1 in _face_candidates(bodies, face, along_x):
        faces, a, b = ((y0, y1), x0, x1) if along_x else ((x0, x1), y0, y1)
        if min(abs(f - face) for f in faces) > _FACE_TOL_PT:
            continue
        a2, b2 = max(a, lo), min(b, hi)
        if b2 > a2:
            pieces.append((a2, b2))
            at_lo = at_lo or a2 <= lo + _FACE_TOL_PT
            at_hi = at_hi or b2 >= hi - _FACE_TOL_PT
    total, end = 0.0, -math.inf
    for a, b in sorted(pieces):
        if b > end:
            total += b - max(a, end)
            end = b
    return total / (hi - lo), at_lo, at_hi


def _is_room(rect: Rect, horizontal_bodies: Sequence[Rect], vertical_bodies: Sequence[Rect]) -> bool:
    x0, y0, x1, y1 = rect
    sides = (
        _coverage(horizontal_bodies, y0, x0, x1, True),
        _coverage(horizontal_bodies, y1, x0, x1, True),
        _coverage(vertical_bodies, x0, y0, y1, False),
        _coverage(vertical_bodies, x1, y0, y1, False),
    )
    covered = sum(share >= _FACE_MIN_SHARE for share, _lo, _hi in sides)
    bounded = all(share >= _FACE_MIN_SHARE or (lo and hi) for share, lo, hi in sides)
    return covered >= 3 and bounded and not _divided(rect, horizontal_bodies, vertical_bodies)


def _divided(rect: Rect, horizontal_bodies: Sequence[Rect], vertical_bodies: Sequence[Rect]) -> bool:
    """A wall line across the interior covering half the span splits the rectangle into two rooms."""
    x0, y0, x1, y1 = rect
    margin = 3.0
    for body in horizontal_bodies:
        line = (body[1] + body[3]) / 2
        if y0 + margin < line < y1 - margin and _coverage(horizontal_bodies, body[1], x0, x1, True)[0] >= _DIVIDER_SHARE:
            return True
    for body in vertical_bodies:
        line = (body[0] + body[2]) / 2
        if x0 + margin < line < x1 - margin and _coverage(vertical_bodies, body[0], y0, y1, False)[0] >= _DIVIDER_SHARE:
            return True
    return False


def _contains(outer: Rect, inner: Rect) -> bool:
    t = _FACE_TOL_PT
    return (outer[0] - t <= inner[0] and outer[1] - t <= inner[1]
            and inner[2] <= outer[2] + t and inner[3] <= outer[3] + t)


def _overlap_ratio(a: Rect, b: Rect) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    small = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return w * h / small


def _tile_grid(drawings: Sequence[Mapping[str, Any]], rect: Rect) -> bool:
    """A regular orthogonal grid of unfilled fine lines spanning the room in both directions."""
    x0, y0, x1, y1 = rect
    rows, cols = set(), set()
    for row in drawings:
        if not isinstance(row, Mapping) or row.get("fill") is not None:
            continue
        for item in row.get("items", ()):
            if not item or item[0] != "l":
                continue
            a, b = item[1], item[2]
            ax, ay, bx, by = float(a.x), float(a.y), float(b.x), float(b.y)
            if not (x0 - 1 <= min(ax, bx) and max(ax, bx) <= x1 + 1 and y0 - 1 <= min(ay, by) and max(ay, by) <= y1 + 1):
                continue
            if abs(ay - by) < 0.2 and abs(ax - bx) > 0.5 * (x1 - x0):
                rows.add(round(ay, 1))
            elif abs(ax - bx) < 0.2 and abs(ay - by) > 0.5 * (y1 - y0):
                cols.add(round(ax, 1))

    def regular(values: set[float]) -> Optional[float]:
        ordered = sorted(values)
        gaps = Counter(round(b - a, 1) for a, b in zip(ordered, ordered[1:]) if b - a > 2.0)
        if not gaps:
            return None
        pitch, count = gaps.most_common(1)[0]
        return pitch if count >= 3 else None

    pitch_r, pitch_c = regular(rows), regular(cols)
    return pitch_r is not None and pitch_c is not None and abs(pitch_r - pitch_c) <= 0.5


def resolve_wall_bounded_rooms(
    words: Sequence[Sequence[Any]],
    drawings: Sequence[Mapping[str, Any]],
) -> tuple[WallBoundedRoom, ...]:
    scale = sheet_scale(words)
    if scale is None:
        return ()
    bodies = _wall_bodies(drawings)
    runs_vertical = [b for b in bodies if (b[3] - b[1]) > (b[2] - b[0])]
    runs_horizontal = [b for b in bodies if (b[2] - b[0]) > (b[3] - b[1])]
    widths, depths = _spans(words, scale, runs_vertical, runs_horizontal)

    by_rect: dict[Rect, dict[tuple[float, float], tuple[_Span, _Span]]] = {}
    for w in widths:
        for d in depths:
            rect = (w.lo, d.lo, w.hi, d.hi)
            if _is_room(rect, runs_horizontal, runs_vertical):
                pair = (w.value_mm, d.value_mm)
                # Keep one deterministic witness per value pair (lowest text position).
                best = by_rect.setdefault(rect, {}).get(pair)
                if best is None or (w.text_bbox, d.text_bbox) < (best[0].text_bbox, best[1].text_bbox):
                    by_rect[rect][pair] = (w, d)
    ambiguous_rects = {rect for rect, pairs in by_rect.items() if len(pairs) > 1}
    candidates = {rect: next(iter(pairs.values())) for rect, pairs in by_rect.items() if len(pairs) == 1}

    # One room per distinct value pair and location: near-identical face choices are the same room.
    rooms: list[tuple[Rect, _Span, _Span]] = []
    for rect, (w, d) in sorted(candidates.items()):
        if any(
            (w.value_mm, d.value_mm) == (w2.value_mm, d2.value_mm) and _overlap_ratio(rect, r2) > 0.9
            for r2, w2, d2 in rooms
        ):
            continue
        rooms.append((rect, w, d))

    # A candidate inside a larger room that shares one of its dimensions is a cupboard or recess.
    kept = [
        (rect, w, d) for rect, w, d in rooms
        if not any(
            r2 != rect and _contains(r2, rect) and (w2.value_mm == w.value_mm or d2.value_mm == d.value_mm)
            and (w2.value_mm, d2.value_mm) != (w.value_mm, d.value_mm)
            for r2, w2, d2 in rooms
        )
    ]
    out = [
        WallBoundedRoom(STATUS_ABSTAINED, "several_figured_values_fit_the_same_wall_faces", rect, sheet_scale=scale)
        for rect in sorted(ambiguous_rects)
    ]
    for rect, w, d in kept:
        rivals = [
            r2 for r2, w2, d2 in kept
            if r2 != rect and _overlap_ratio(rect, r2) > 0.5 and (w2.value_mm, d2.value_mm) != (w.value_mm, d.value_mm)
        ]
        if rivals:
            out.append(WallBoundedRoom(STATUS_ABSTAINED, "overlapping_rooms_with_different_dimensions", rect,
                                       sheet_scale=scale))
            continue
        area = (Decimal(str(w.value_mm)) * Decimal(str(d.value_mm)) / Decimal(1_000_000)).normalize()
        out.append(WallBoundedRoom(
            STATUS_RESOLVED, "figured_dimensions_span_wall_faces", rect, w.value_mm, d.value_mm, area,
            "TILES" if _tile_grid(drawings, rect) else None, w.text_bbox, d.text_bbox, scale,
        ))
    return tuple(sorted(out, key=lambda r: (r.room_rect_pdf_pts[1], r.room_rect_pdf_pts[0])))
