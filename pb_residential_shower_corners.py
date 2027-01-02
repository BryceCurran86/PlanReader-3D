"""The end of a bathroom that holds its shower belongs to the bathroom.

A short wall beside a shower can close a bathroom's outline early, and the end with the shower is then read as part of the hall or living room past it.
A shower's crossed box standing in a dry room, right against the edge of a wet one and within its width, shows the mistake: the strip from that edge to the
shower's far side, as wide as the wet room, is the wet room's floor.
"""
from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from typing import Any

WET_RE = re.compile(r"\b(?:BATH(?:ROOM)?|ENS(?:UITE)?|WET\s+ROOM|SHOWER)\b", re.IGNORECASE)
OUTDOORS_RE = re.compile(r"\b(?:DECK|PATIO|ALFRESCO|BALCONY|TERRACE|PORCH|VERANDAH?|COURT(?:YARD)?|GARAGE|CARPORT)\b", re.IGNORECASE)
TRAY_MM, MOST_LINES, OFF_THE_EDGE_MM = (700.0, 1900.0), 8, 260.0
LEAST_IN_THE_DRY_ROOM, MOST_OF_THE_DRY_ROOM = 0.85, 0.35


def _slanting(drawings: Sequence[Mapping[str, Any]], mm: float) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    out = []
    for d in drawings or ():
        for it in d.get("items") or ():
            if it[0] != "l":
                continue
            a, b = ((float(p[0]), float(p[1])) for p in it[1:3])
            wide, high = abs(a[0] - b[0]) * mm, abs(a[1] - b[1]) * mm
            if min(wide, high) >= 200.0 and max(wide, high) <= TRAY_MM[1] and 0.35 <= wide / high <= 2.9:
                out.append((a, b))
    return out


def _tray(lines, near, mm: float):
    """The one crossed box these slanting lines make, or nothing."""
    here = list({tuple(sorted(((round(a[0], 1), round(a[1], 1)), (round(b[0], 1), round(b[1], 1))))) for a, b in lines if near(a) and near(b)})
    if not 2 <= len(here) <= MOST_LINES:
        return None
    up = sum((b[0] - a[0]) * (b[1] - a[1]) > 0 for a, b in here)
    xs, ys = [p[0] for s in here for p in s], [p[1] for s in here for p in s]
    box = (min(xs), min(ys), max(xs), max(ys))
    corners = [(box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3])]
    crossed = all(any(math.dist(c, p) * mm <= 90.0 for s in here for p in s) for c in corners)
    return box if 0 < up < len(here) and crossed and all(TRAY_MM[0] <= v * mm <= TRAY_MM[1] for v in (box[2] - box[0], box[3] - box[1])) else None


def showers_given_back(regions: Sequence[Mapping[str, Any]], drawings: Sequence[Mapping[str, Any]], *, mm_per_pt: float | None) -> list[dict[str, Any]]:
    from shapely.geometry import Polygon, box

    from pb_residential_planted_ground import _with_shape

    rows = [dict(r) for r in regions or ()]
    if not mm_per_pt:
        return rows
    mm, m2 = float(mm_per_pt), (float(mm_per_pt) / 1000.0) ** 2
    name = lambda r: str(r.get("display_name") or "")
    shapes = [Polygon(r["polygon_pdf_pts"], [h for h in r.get("interior_hole_rings_pdf_pts") or r.get("holes_pdf_pts") or () if len(h) >= 3]).buffer(0) if len(r.get("polygon_pdf_pts") or ()) >= 3 else Polygon() for r in rows]
    wet = [k for k, r in enumerate(rows) if WET_RE.search(name(r)) and "/" not in name(r) and not shapes[k].is_empty]
    dry = [k for k, r in enumerate(rows) if not WET_RE.search(name(r)) and not OUTDOORS_RE.search(name(r)) and not shapes[k].is_empty]
    reach, slack = TRAY_MM[1] / mm, 100.0 / mm
    if not any(shapes[w].distance(shapes[d]) * mm <= OFF_THE_EDGE_MM for w in wet for d in dry):
        return rows
    lines = _slanting(drawings, mm)
    for w in wet:
        x0, y0, x1, y1 = shapes[w].bounds
        for side in range(4):
            ends = [(x0 - reach, y0, x0, y1), (x0, y0 - reach, x1, y0), (x1, y0, x1 + reach, y1), (x0, y1, x1, y1 + reach)][side]
            k = side % 2                                                   # the way the strip runs out from the room
            near = lambda p: ends[0] - slack <= p[0] <= ends[2] + slack and ends[1] - slack <= p[1] <= ends[3] + slack
            tray = _tray(lines, near, mm)
            if tray is None:
                continue
            edge, far = (shapes[w].bounds[k], tray[k]) if side < 2 else (shapes[w].bounds[k + 2], tray[k + 2])
            gap = (edge - tray[k + 2] if side < 2 else tray[k] - edge) * mm
            if not -60.0 <= gap <= OFF_THE_EDGE_MM:
                continue
            lo, hi = min(edge, far), max(edge, far)
            strip = box(lo, y0, hi, y1) if k == 0 else box(x0, lo, x1, hi)
            d = next((d for d in dry if shapes[d].intersection(box(*tray)).area >= 0.9 * box(*tray).area), None)
            if d is None:
                continue
            taken, rest = shapes[d].intersection(strip), shapes[d].difference(strip).buffer(0)
            if taken.area < LEAST_IN_THE_DRY_ROOM * strip.area or taken.area > MOST_OF_THE_DRY_ROOM * shapes[d].area:
                continue
            rest = max(getattr(rest, "geoms", [rest]), key=lambda g: g.area)
            whole = shapes[w].union(taken.buffer(2.0 / mm + 0.01)).buffer(0)
            if whole.geom_type != "Polygon" or rest.area < 0.97 * (shapes[d].area - taken.area):
                continue
            shapes[w], shapes[d] = whole, rest
            rows[w] = {**_with_shape(rows[w], whole, m2), "shower_end_given_back_m2": round(taken.area * m2, 3)}
            rows[d] = _with_shape(rows[d], rest, m2)
            break
    return rows


__all__ = ["showers_given_back"]
