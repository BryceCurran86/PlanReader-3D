"""Floor finishes printed as codes under the room names, and where one open room changes from one to another.

A plan may print [T] under BATH and explain it in a key beside the plan: [T] TILES. The key is a column of codes, each with its finish on the
same row. Only a code the sheet's own key explains is read."""
from __future__ import annotations

import math
import re
from typing import Any, Mapping, Optional, Sequence

_CODE_RE = re.compile(r"[\[(][A-Z]{1,3}-?\d{0,2}[\])]")
_FINISH_RE = re.compile(r"^(?:[A-Z]+\s+){0,2}?(CARPET|TILES?|TIMBER|VINYL|HYBRID|LAMINATE|CONCRETE|EPOXY)\b", re.IGNORECASE)
_SAID = {"TILE": "TILES"}
FEWEST_KEY_ROWS = 2
KEY_REACH = 6.0                    # letter heights between a code and its finish
MOUTH_MM = (700.0, 6500.0)
BESIDE_THE_CUT_MM, DASH_GAP_MM = 160.0, 700.0
DRAWN_ALONG = 0.85


def key_of_finish_codes(words: Sequence[Sequence[Any]]) -> dict[str, tuple[str, tuple[float, ...]]]:
    """{code as printed: (finish, where the key prints it)}"""
    rows: dict[Any, list[Any]] = {}
    for w in words or ():
        if len(w) >= 8 and not _CODE_RE.fullmatch(str(w[4])):
            rows.setdefault((w[5], w[6]), []).append(w)
    lines = []
    for ws in rows.values():
        ws = sorted(ws, key=lambda w: w[7])
        m = _FINISH_RE.match(" ".join(str(w[4]) for w in ws))
        if m and len(ws) <= 5:
            lines.append((m.group(1).upper(), min(w[0] for w in ws), min(w[1] for w in ws), max(w[2] for w in ws), max(w[3] for w in ws)))
    found = []
    for w in words or ():
        if not _CODE_RE.fullmatch(str(w[4])):
            continue
        high, mid = float(w[3]) - float(w[1]), (float(w[1]) + float(w[3])) / 2.0
        beside = sorted((x0 - w[2], f) for f, x0, y0, x1, y1 in lines if 0 <= x0 - w[2] <= KEY_REACH * high and abs((y0 + y1) / 2.0 - mid) <= 0.5 * high)
        if beside:
            found.append((str(w[4]), _SAID.get(beside[0][1], beside[0][1]), tuple(float(v) for v in w[:4])))
    # a key's codes stand under one another
    column = [a for a in found if sum(abs((a[2][0] + a[2][2]) - (b[2][0] + b[2][2])) / 2.0 <= a[2][3] - a[2][1] for b in found) >= FEWEST_KEY_ROWS]
    said: dict[str, set[str]] = {}
    for code, finish, _at in column:
        said.setdefault(code, set()).add(finish)
    return {code: (finish, at) for code, finish, at in column if len(said[code]) == 1}


def finishes_by_code(words: Sequence[Sequence[Any]]) -> list[tuple[str, float, float]]:
    """(finish, x, y) wherever a code of the key stands on the plan."""
    key = key_of_finish_codes(words)
    return [(key[str(w[4])][0], (float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0) for w in words or ()
            if str(w[4]) in key and tuple(float(v) for v in w[:4]) != key[str(w[4])][1]] if key else []


def words_with_codes_spelled(words: Sequence[Sequence[Any]]) -> list[Any]:
    """The sheet's words with each finish code written as the finish its key gives it."""
    key = key_of_finish_codes(words)
    return [(*w[:4], key[str(w[4])][0], *w[5:]) if str(w[4]) in key else w for w in words or ()] if key else list(words or ())


def finish_shares(polygon: Any, finishes: Sequence[tuple[str, float, float]], drawings: Sequence[Mapping[str, Any]], mm_per_pt: float) -> Optional[dict[str, float]]:
    """Each finish's share of one open room, parted at a mouth between two wall corners where a line is drawn across. None when the plan does not say."""
    from shapely.geometry import LineString, Point
    from shapely.ops import split

    inside = [(f, Point(x, y)) for f, x, y in finishes if polygon.contains(Point(x, y))]
    if len({f for f, _p in inside}) != 2:
        return None
    pt = 1.0 / mm_per_pt
    ring = polygon.simplify(60.0 * pt).exterior
    c = list(ring.coords)[:-1]
    turn = 1.0 if ring.is_ccw else -1.0
    corners = []
    for i, b in enumerate(c):
        a, d = c[i - 1], c[(i + 1) % len(c)]
        cross = turn * ((b[0] - a[0]) * (d[1] - b[1]) - (b[1] - a[1]) * (d[0] - b[0]))
        if cross < -0.3 * math.dist(a, b) * math.dist(b, d):
            corners.append(b)                                 # the room goes round the end of a wall here
    pieces = []
    for d in drawings or ():
        if d.get("color"):
            pieces += [LineString((tuple(it[1])[:2], tuple(it[2])[:2])) for it in d.get("items") or () if it[0] == "l" and math.dist(tuple(it[1])[:2], tuple(it[2])[:2]) > 0]
    best = None
    for i, a in enumerate(corners):
        for b in corners[:i]:
            n = math.dist(a, b)
            if not MOUTH_MM[0] <= n * mm_per_pt <= MOUTH_MM[1] or LineString((a, b)).intersection(polygon.buffer(20.0 * pt)).length < 0.97 * n:
                continue
            ux, uy = (b[0] - a[0]) / n, (b[1] - a[1]) / n
            reach = 40.0 * pt
            cut = LineString(((a[0] - reach * ux, a[1] - reach * uy), (b[0] + reach * ux, b[1] + reach * uy)))
            parts = [g for g in split(polygon, cut).geoms if g.area * mm_per_pt * mm_per_pt / 1e6 >= 0.5]
            sides = [{f for f, p in inside if g.contains(p)} for g in parts]
            if len(parts) != 2 or any(len(s) != 1 for s in sides) or sides[0] == sides[1] or not _drawn_along(a, ux, uy, n, pieces, pt):
                continue
            if best is None or n < best[0]:
                total = sum(g.area for g in parts)
                best = (n, {next(iter(s)): g.area / total for s, g in zip(sides, parts)})
    return best[1] if best else None


def _drawn_along(a, ux: float, uy: float, n: float, pieces, pt: float) -> bool:
    spans = []
    for g in pieces:
        (s0, t0), (s1, t1) = (((x - a[0]) * ux + (y - a[1]) * uy, (y - a[1]) * ux - (x - a[0]) * uy) for x, y in g.coords)
        if max(abs(t0), abs(t1)) <= BESIDE_THE_CUT_MM * pt and abs(t1 - t0) <= 0.05 * abs(s1 - s0) and max(s0, s1) > 0 and min(s0, s1) < n:
            spans.append((max(0.0, min(s0, s1)), min(n, max(s0, s1))))
    ink, covered = _covered(spans, n, 0.0), _covered(spans, n, DASH_GAP_MM * pt / 2.0)
    return covered >= DRAWN_ALONG * n and ink >= 0.3 * n


def _covered(spans, n: float, more: float) -> float:
    total, done = 0.0, 0.0
    for s, e in sorted(spans):
        s, e = max(done, s - more), min(n, e + more)
        if e > s:
            total, done = total + e - s, e
    return total


__all__ = ["finish_shares", "finishes_by_code", "key_of_finish_codes", "words_with_codes_spelled"]
