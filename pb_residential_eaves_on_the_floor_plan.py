"""The eaves width where a floor plan draws the roof's edge as a broken line round the house and no sheet prints the width.

The same width has to stand off most of the outside wall, both ways across the sheet; anything less is a porch beam, a floor above or a setback."""
from __future__ import annotations

from typing import Any, Optional

EAVE_MM = (200.0, 1200.0)
SAME_WIDTH_MM = 15.0
SHORTEST_WALL_MM = 1500.0
WALL_SHARE = 0.6
FEWEST_WALLS = 4


def _broken_lines(page: Any) -> list[tuple[int, float, float, float]]:
    """Broken lines on the sheet as it is shown: drawn stroke by stroke, or as one line in a broken pen."""
    from pb_residential_roof_plan_faces import _dashed_lines, _segments, _straight

    m, out = page.rotation_matrix, _dashed_lines(_straight(_segments(page)[:, :4]))
    for d in page.get_drawings():
        if not d.get("dashes") or d["dashes"].startswith("[]") or not d.get("color") or min(d["color"]) > 0.95:
            continue
        for it in d["items"]:
            if it[0] == "l":
                a, b = it[1] * m, it[2] * m
                if abs(a.x - b.x) < 0.3:
                    out.append((1, a.x, *sorted((a.y, b.y))))
                elif abs(a.y - b.y) < 0.3:
                    out.append((0, a.y, *sorted((a.x, b.x))))
            elif it[0] == "re":
                r = it[1] * m
                out += [(1, r.x0, r.y0, r.y1), (1, r.x1, r.y0, r.y1), (0, r.y0, r.x0, r.x1), (0, r.y1, r.x0, r.x1)]
    return out


def eave_width_drawn(page: Any, outline: Any, *, mm_per_pt: float) -> Optional[int]:
    """``outline`` is the storey's outline in the page's own points, before the sheet is turned."""
    import fitz
    from shapely.geometry import Point, Polygon

    if getattr(outline, "geom_type", "") != "Polygon" or not mm_per_pt:
        return None
    shape = Polygon([tuple(fitz.Point(q) * page.rotation_matrix) for q in outline.exterior.coords]).simplify(80.0 / mm_per_pt)
    ring = list(shape.exterior.coords)
    walls = []
    for a, b in zip(ring, ring[1:]):
        way = 1 if abs(a[0] - b[0]) <= 0.6 else 0 if abs(a[1] - b[1]) <= 0.6 else None
        if way is None or max(abs(a[0] - b[0]), abs(a[1] - b[1])) * mm_per_pt < SHORTEST_WALL_MM:
            continue
        at, (lo, hi) = (a[1 - way] + b[1 - way]) / 2, sorted((a[way], b[way]))
        mid = (lo + hi) / 2
        walls.append((way, at, lo, hi, -1.0 if shape.contains(Point((at + 1.0, mid) if way else (mid, at + 1.0))) else 1.0))
    if len(walls) < FEWEST_WALLS:
        return None
    lines = _broken_lines(page)
    found = [{round((line[1] - at) * out * mm_per_pt, 1) for line in lines if line[0] == way and EAVE_MM[0] <= (line[1] - at) * out * mm_per_pt <= EAVE_MM[1]
              and min(line[3], hi) - max(line[2], lo) >= 0.6 * (hi - lo)} for way, at, lo, hi, out in walls]
    whole, best = sum(hi - lo for _w, _a, lo, hi, _o in walls), None
    for width in sorted({v for f in found for v in f}):
        agree = [(w, v) for w, f in zip(walls, found) for v in sorted(f, key=lambda v: abs(v - width))[:1] if abs(v - width) <= SAME_WIDTH_MM]
        length = sum(w[3] - w[2] for w, _v in agree)
        if len(agree) >= FEWEST_WALLS and {w[0] for w, _v in agree} == {0, 1} and length >= WALL_SHARE * whole and (best is None or length > best[0]):
            best = (length, sorted(v for _w, v in agree)[len(agree) // 2])
    return int(round(best[1] / 5.0) * 5) if best else None
