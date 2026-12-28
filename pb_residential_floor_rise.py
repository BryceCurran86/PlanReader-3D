"""How far it is from one floor up to the next, from the levels printed on the floor plans ("RL 16.60", "FFL 28.700").

It is no ceiling height. But a floor is never thinner than a hand's breadth, so floors less than 3,100 mm apart cannot have a ceiling of 3,000 mm
between them, and that is all the owner's rule for a door with no printed height has to know.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Mapping, Optional, Sequence

_LEVEL_RE = re.compile(r"\b(F\.?F\.?L|S\.?S\.?L|R\.?L)\.?\s*[:+]?\s*\+?(\d{1,3}(?:\.\d{1,3})|\d{4,6})\b", re.IGNORECASE)
THINNEST_FLOOR_MM = 100.0
RISE_MM = (2300.0, 6000.0)
SAME_FLOOR_M = 0.12                 # a wet room or a balcony is set down this much


def level_of_the_floor(words: Sequence[Sequence[Any]], regions: Sequence[Mapping[str, Any]]) -> Optional[float]:
    """The level, in metres, most of the rooms stand at; None when it is not printed in them or no one level leads."""
    from shapely.geometry import Point, Polygon

    rooms = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if len(r.get("polygon_pdf_pts") or ()) >= 3]
    lines: dict[tuple, list] = defaultdict(list)
    for w in words or ():
        if len(w) >= 8:
            lines[(w[5], w[6])].append(w)
    found = []
    for ws in lines.values():
        ws = sorted(ws, key=lambda w: w[7])
        for m in _LEVEL_RE.finditer(" ".join(str(w[4]) for w in ws)):
            at = Point(sum((w[0] + w[2]) / 2.0 for w in ws) / len(ws), sum((w[1] + w[3]) / 2.0 for w in ws) / len(ws))
            if any(r.contains(at) for r in rooms):
                value = float(m.group(2))
                found.append(value if "." in m.group(2) else value / 1000.0)
    groups: list[list[float]] = []
    for v in sorted(found):
        if groups and v - groups[-1][0] <= SAME_FLOOR_M:
            groups[-1].append(v)
        else:
            groups.append([v])
    if not groups:
        return None
    groups.sort(key=len, reverse=True)
    if len(groups[0]) * 2 <= len(found):
        return None
    top = groups[0]
    return max(top, key=lambda v: (top.count(v), v))


def rises_to_the_next_floor(plans: Mapping[int, tuple[Optional[tuple[float, float]], Optional[float]]]) -> dict[int, float]:
    """``{page: (storeys it is drawn for, its level)}`` to ``{page: mm up to the next floor}``, for a plan of one storey under a plan of the next."""
    known = sorted((span, level, page) for page, (span, level) in plans.items() if span is not None and level is not None and span[0] == span[1])
    spans = [span for span, _l, _p in known]
    out = {}
    for (span, level, page), (over, higher, _p) in zip(known, known[1:]):
        rise = (higher - level) * 1000.0
        if spans.count(span) == 1 and spans.count(over) == 1 and over[0] - span[0] == 1.0 and RISE_MM[0] <= rise <= RISE_MM[1]:
            out[page] = round(rise, 1)
    return out


def rises_on_elevations(sheets: Sequence[Mapping[int, float]], spans: Mapping[int, Optional[tuple[float, float]]]) -> dict[int, float]:
    """The same from the storeys the elevations and sections name with their levels ("LEVEL 1  RL 33.900"): ``sheets`` are {storey: level in mm}.

    A plan drawn for several storeys takes the greatest of their rises, and only when each is known."""
    levels: dict[int, set[int]] = defaultdict(set)
    for sheet in sheets:
        for storey, level in sheet.items():
            levels[storey].add(round(level))
    level = {s: min(v) for s, v in levels.items() if max(v) - min(v) <= 5}
    rise = {s: level[s + 1] - level[s] for s in level if s + 1 in level and RISE_MM[0] <= level[s + 1] - level[s] <= RISE_MM[1]}
    out = {}
    for page, span in spans.items():
        if span is not None and span[0] == int(span[0]) and span[1] == int(span[1]) and span[1] < 50:
            own = [rise.get(s) for s in range(int(span[0]), int(span[1]) + 1)]
            if None not in own:
                out[page] = float(max(own))
    return out


def ceiling_is_under(rise_mm: Any, limit_mm: float) -> bool:
    return rise_mm is not None and RISE_MM[0] <= float(rise_mm) < limit_mm + THINNEST_FLOOR_MM


__all__ = ["ceiling_is_under", "level_of_the_floor", "rises_on_elevations", "rises_to_the_next_floor"]
