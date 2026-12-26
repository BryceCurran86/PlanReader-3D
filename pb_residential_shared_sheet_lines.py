"""How two floors of one building line up, from the lines both sheets draw.

Offices draw the site boundary, the grid lines and the outline of the floor below on every floor plan. Where two sheets draw the same long
lines at one offset, that offset puts one floor on the other, whether or not any outside wall of the two is the same.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from typing import Any

Line = tuple[float, float, float, float]

SHORTEST_MM = 3000.0
ROUND_THE_FLOOR_MM = 10000.0
FEWEST_LINES, LEAST_LENGTH_MM, FEWEST_DIRECTIONS = 8, 30000.0, 2
NEXT_BEST = 0.5                 # a grid lines up with itself one bay along too, but over far less length
SAME_PLACE_PTS = 2.5
MOST_LINES = 4000


def sheet_lines(page: Any) -> set[Line]:
    """Every straight line on the sheet, each once, in the page's own unrotated points, which the traced walls use too."""
    from pb_shared_native_vector_inventory import shared_native_drawings

    out: set[Line] = set()
    for drawing in shared_native_drawings(page):
        for item in drawing.get("items") or ():
            if item[0] == "l":
                pairs = [(item[1], item[2])]
            elif item[0] == "re":
                r = item[1]
                pairs = [(r.tl, r.tr), (r.tr, r.br), (r.bl, r.br), (r.tl, r.bl)]
            else:
                continue
            for a, b in pairs:
                p, q = sorted((v.x, v.y) for v in (a, b))
                out.add((round(p[0], 1), round(p[1], 1), round(q[0], 1), round(q[1], 1)))
    return out


def sheet_frame(sheets: Iterable[set[Line]]) -> set[Line]:
    """Lines at one place on two or more of the other sheets: the border and the title block."""
    seen: Counter = Counter()
    for lines in sheets:
        seen.update(lines)
    return {line for line, n in seen.items() if n >= 2}


def _long_lines_round(lines: Iterable[Line], outline: Any, mm_per_pt: float, frame: set[Line]) -> list[tuple[Line, float]]:
    x0, y0, x1, y1 = outline.bounds
    reach = ROUND_THE_FLOOR_MM / mm_per_pt
    x0, y0, x1, y1 = x0 - reach, y0 - reach, x1 + reach, y1 + reach
    out = []
    for s in lines:
        length = math.hypot(s[2] - s[0], s[3] - s[1])
        if length * mm_per_pt >= SHORTEST_MM and s not in frame and all(x0 <= x <= x1 for x in (s[0], s[2])) and all(y0 <= y <= y1 for y in (s[1], s[3])):
            out.append((s, length))
    return sorted(out)


def offset_by_shared_lines(lower: Any, upper: Any, mm_per_pt: float, lower_lines: Iterable[Line], upper_lines: Iterable[Line],
                           frame: Sequence[Line] | set[Line] = frozenset()) -> tuple[float, float] | None:
    """How far to slide the upper sheet, in points, so that its lines fall on the lower one's, or None unless one offset is clearly the one."""
    a = _long_lines_round(lower_lines, lower, mm_per_pt, set(frame))
    b = _long_lines_round(upper_lines, upper, mm_per_pt, set(frame))
    if min(len(a), len(b)) < FEWEST_LINES or max(len(a), len(b)) > MOST_LINES:
        return None
    alike: dict[tuple[int, int], list[Line]] = defaultdict(list)
    for t, _length in b:
        alike[round(t[2] - t[0]), round(t[3] - t[1])].append(t)
    votes: dict[tuple[float, float], dict[Line, float]] = defaultdict(dict)
    for s, length in a:
        w, h = s[2] - s[0], s[3] - s[1]
        for i in (-1, 0, 1):
            for k in (-1, 0, 1):
                for t in alike.get((round(w) + i, round(h) + k), ()):
                    if abs(w - (t[2] - t[0])) <= 0.35 and abs(h - (t[3] - t[1])) <= 0.35:
                        votes[round((s[0] - t[0]) * 2) / 2, round((s[1] - t[1]) * 2) / 2][s] = length
    if not votes:
        return None
    total = {place: sum(found.values()) for place, found in votes.items()}
    best = max(total, key=lambda place: (total[place], -abs(place[0]) - abs(place[1])))
    lines = votes[best]
    directions = {round(math.degrees(math.atan2(s[3] - s[1], s[2] - s[0])) / 5.0) % 36 for s in lines}
    if len(lines) < FEWEST_LINES or total[best] * mm_per_pt < LEAST_LENGTH_MM or len(directions) < FEWEST_DIRECTIONS:
        return None
    other = max((v for place, v in total.items() if math.hypot(place[0] - best[0], place[1] - best[1]) > SAME_PLACE_PTS), default=0.0)
    return best if other <= NEXT_BEST * total[best] else None


__all__ = ["offset_by_shared_lines", "sheet_frame", "sheet_lines"]
