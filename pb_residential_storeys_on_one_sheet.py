"""Two storeys of one house drawn beside each other on one sheet: which outline is the lower floor, and where the upper one stands on it.

The lower floor is told by the titles under the plans, or by the garage where only one of them has one. The upper outline is slid over the lower one
until their walls and stairs agree, keeping the plans level with each other on the sheet as they are drawn. A house and its shed, or two homes side by
side, are not storeys: both plans need the stair, and only one of them may have a kitchen.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Optional, Sequence

from shapely.affinity import translate
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

SHARE_ON_WALLS = 0.45                # of the upper outline, lying along the lower one
WITHIN_A_WALL_MM = 130.0
ON_THE_LOWER = 0.6                   # of the smaller outline
PLACE_KEYS = ("bounds_pdf_pts", "bbox_pdf_pts", "gap_bounds_pdf_pts", "bounds_pt", "polygon_pdf_pts", "centroid_pdf_pts", "center_pdf_pts", "closed_line_pdf_pts", "at_pdf_pts", "point_pdf_pts",
              "line_pdf_pts")


def _rings(page: Mapping[str, Any]) -> list[Polygon]:
    envelope = page.get("exterior_wall_envelope") or {}
    if envelope.get("status") != "CANDIDATE":
        return []
    found = [envelope.get("outer_ring_pdf_pts") or (), *(envelope.get("other_outer_rings_pdf_pts") or ())]
    return [Polygon(r).buffer(0) for r in found if len(r) >= 3]


def _titled_rank(words: Sequence[Sequence[Any]], rings: Sequence[Polygon]) -> dict[int, float]:
    """The storey each plan's own title names: the title stands under, or over, the plan it belongs to."""
    from pb_residential_storey_footprints import storey_rank

    found: dict[int, set[float]] = {}
    for w in words:
        if not re.fullmatch(r"GROUND|LOWER|UPPER|FIRST|LOFT|UPSTAIRS|DOWNSTAIRS", str(w[4]).strip(" .:-").upper()):
            continue
        x0, y0, x1, y1 = (float(v) for v in w[:4])
        tall = y1 - y0
        row = sorted((v for v in words if abs(float(v[1]) - y0) <= 0.6 * tall and -0.5 * tall <= float(v[0]) - x1 <= 14.0 * tall), key=lambda v: float(v[0]))
        said = " ".join([str(w[4]), *(str(v[4]) for v in row[:3])]).upper()
        if not re.search(r"\bPLAN\b", said):
            continue
        rank = {"UPSTAIRS": 1.0, "DOWNSTAIRS": 0.0}.get(str(w[4]).strip(" .:-").upper(), storey_rank(said))
        if rank is None:
            continue
        here = Point((x0 + max([x1, *(float(v[2]) for v in row[:3])])) / 2.0, (y0 + y1) / 2.0)          # the middle of the title
        over = [i for i, r in enumerate(rings) if r.bounds[0] - 0.6 * (r.bounds[2] - r.bounds[0]) <= here.x <= r.bounds[2] + 0.2 * (r.bounds[2] - r.bounds[0])]
        if over:
            found.setdefault(min(over, key=lambda i: rings[i].distance(here)), set()).add(float(rank))
    return {i: next(iter(ranks)) for i, ranks in found.items() if len(ranks) == 1}


def _placed(lower: Polygon, upper: Polygon, stairs: tuple[Sequence[Polygon], Sequence[Polygon]], mm: float) -> Optional[tuple[float, float]]:
    """How far to slide the upper outline so that it stands on the lower one."""
    near = lower.exterior.buffer(WITHIN_A_WALL_MM / mm) if lower.geom_type == "Polygon" else lower.boundary.buffer(WITHIN_A_WALL_MM / mm)
    line = upper.boundary
    xs = {round(a[0] - b[0], 1) for a in near_corners(lower) for b in near_corners(upper)}
    ys = {round(a[1] - b[1], 1) for a in near_corners(lower) for b in near_corners(upper)}
    level = {y for y in ys if abs(y) * mm <= 400.0} | {0.0}              # plans side by side are drawn level with each other; one over the other, upright
    across = {x for x in xs if abs(x) * mm <= 400.0} | {0.0}
    best = None
    for dx, dy in {*((x, y) for x in xs for y in (level if len(level) < 12 else sorted(level, key=abs)[:12])), *((x, y) for y in ys for x in sorted(across, key=abs)[:12])}:
        moved = translate(upper, dx, dy)
        if moved.intersection(lower).area < ON_THE_LOWER * min(moved.area, lower.area):
            continue
        share = translate(line, dx, dy).intersection(near).length / line.length
        meet = any(translate(u, dx, dy).intersection(w).area >= 0.4 * min(u.area, w.area) for w in stairs[0] for u in stairs[1])
        score = share + (0.3 if meet else 0.0)
        if best is None or score > best[0] + 1e-6:
            best = (score, share, meet, (dx, dy))
    if best is None or (best[1] < SHARE_ON_WALLS and not (best[2] and best[1] >= 0.25)):
        return None
    return best[3]


def near_corners(shape: Polygon) -> list[tuple[float, float]]:
    return [p[:2] for g in getattr(shape, "geoms", [shape]) for p in g.simplify(1.0).exterior.coords[:-1]]


def storeys_on_this_sheet(page: Mapping[str, Any], words: Sequence[Sequence[Any]] = ()) -> Optional[dict[str, Any]]:
    """The two storeys drawn beside each other here, lower first, or None when they are not clearly that."""
    rings, mm = _rings(page), float(page.get("mm_per_pt") or 0.0)
    if len(rings) != 2 or not mm:
        return None
    regions = [(str(r.get("display_name") or ""), Polygon(r["polygon_pdf_pts"]).buffer(0)) for r in page.get("regions") or () if len(r.get("polygon_pdf_pts") or ()) >= 3]
    inside = lambda i, p: rings[i].buffer(3.0).contains(p.representative_point())
    names = [" / ".join(n for n, p in regions if inside(i, p)).upper() for i in (0, 1)]
    wells = [[box(*w["bbox_pdf_pts"]) for w in page.get("stair_wells") or () if w.get("bbox_pdf_pts") and rings[i].buffer(300.0 / mm).intersects(box(*w["bbox_pdf_pts"]))] for i in (0, 1)]
    stairs = [bool(wells[i]) or bool(re.search(r"\bSTAIRS?\b", names[i])) for i in (0, 1)]
    ranks = _titled_rank(words or page.get("ocr_words") or (), rings)
    if len(ranks) == 2 and ranks[0] != ranks[1]:
        lower, told = (0 if ranks[0] < ranks[1] else 1), "titles"
    else:
        garage = [bool(re.search(r"\bGARAGE\b", n)) for n in names]
        if garage[0] == garage[1] or not any(stairs) or all(re.search(r"\bKIT", n) for n in names):
            return None
        said = " ".join(str(w[4]) for w in words or page.get("ocr_words") or ()).upper()
        two_named = bool(re.search(r"\bGROUND\b", said) and re.search(r"\b(?:FIRST|UPPER|LOFT)\b", said))
        if not (all(stairs) or two_named):
            return None
        lower, told = (0 if garage[0] else 1), "garage"
    upper = 1 - lower
    shift = _placed(rings[lower], rings[upper], (wells[lower], wells[upper]), mm)
    if told == "garage" and shift is None:          # a shed beside the house does not fit over it
        return None
    return {"lower": lower, "upper": upper, "told_by": told, "shift_upper_to_lower_pts": [round(v, 3) for v in shift] if shift else None}


def standing_over(page: Mapping[str, Any], footprint: Any) -> Optional[tuple[Any, Any]]:
    """The footprint of the lower floor, and the upper one's moved onto it, out of the two drawn beside each other."""
    told = page.get("storeys_on_this_sheet") or {}
    rings = _rings(page)
    if not told.get("shift_upper_to_lower_pts") or footprint is None or len(rings) != 2:
        return None
    pieces: tuple[list[Any], list[Any]] = ([], [])
    for g in getattr(footprint, "geoms", [footprint]):
        at = g.representative_point()
        pieces[rings[told["upper"]].distance(at) < rings[told["lower"]].distance(at)].append(g)
    if not pieces[0] or not pieces[1]:
        return None
    return unary_union(pieces[0]), translate(unary_union(pieces[1]), *told["shift_upper_to_lower_pts"])


def _place_of(item: Any) -> Optional[Point]:
    if isinstance(item, Mapping):
        if item.get("start") and item.get("end"):
            return Point((float(item["start"][0]) + float(item["end"][0])) / 2.0, (float(item["start"][-1]) + float(item["end"][-1])) / 2.0)
        for key in PLACE_KEYS:
            if at := item.get(key):
                return _place_of(at)
        if item.get("cx_pt") is not None and item.get("cy_pt") is not None:
            return Point(float(item["cx_pt"]), float(item["cy_pt"]))
        return None
    if isinstance(item, (list, tuple)) and item:
        if all(isinstance(v, (int, float)) for v in item):
            return Point((item[0] + item[2]) / 2.0, (item[1] + item[3]) / 2.0) if len(item) == 4 else Point(item[0], item[1]) if len(item) == 2 else None
        if all(isinstance(v, (list, tuple)) and len(v) >= 2 and all(isinstance(q, (int, float)) for q in v[:2]) for v in item):
            xs, ys = [v[0] for v in item], [v[1] for v in item]
            return Point((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)
    return None


def one_storey_of(page: Mapping[str, Any], which: str) -> dict[str, Any]:
    """The sheet with only its "lower" or "upper" plan left on it, standing where it belongs in the building."""
    told = page["storeys_on_this_sheet"]
    rings = _rings(page)
    mine, other = rings[told[which]], rings[told["lower" if which == "upper" else "upper"]]
    gone: set[str] = set()

    def away(item: Any) -> bool:
        at = _place_of(item)
        return at is not None and other.distance(at) < mine.distance(at)

    for r in page.get("regions") or ():
        if away(r):
            gone.add(str(r.get("region_id")))
    for o in page.get("openings") or ():
        if away(o):
            gone.add(str(o.get("opening_id")))

    def keep(value: Any, key: str = "") -> Any:
        if isinstance(value, Mapping):
            return {k: keep(v, str(k)) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            if key == "ocr_words":
                return [w for w in value if not away(list(w[:4]))]
            if value and all(isinstance(v, Mapping) for v in value):
                return [keep(v) for v in value if str(v.get("region_id")) not in gone and str(v.get("opening_id")) not in gone and not away(v)]
            if key.endswith("_pdf_pts") and value and all(_place_of(v) is not None and len(v) == 4 or (isinstance(v, (list, tuple)) and v and isinstance(v[0], (list, tuple))) for v in value):
                return [v for v in value if not away(v)]
            return [keep(v) for v in value] if any(isinstance(v, (Mapping, list, tuple)) for v in value) else list(value)
        return value

    part = {k: (v if k in ("storeys_on_this_sheet", "exterior_wall_envelope") else keep(v, k)) for k, v in page.items()}
    mm = float(page["mm_per_pt"])
    envelope = dict(page["exterior_wall_envelope"])
    everything = [envelope.get("outer_ring_pdf_pts"), *(envelope.get("other_outer_rings_pdf_pts") or ())]
    envelope["outer_ring_pdf_pts"] = [r for r in everything if len(r or ()) >= 3][told[which]]
    envelope["other_outer_rings_pdf_pts"] = []
    envelope["footprint_area_m2"] = round(mine.area * mm * mm / 1e6, 3)
    envelope["perimeter_m"] = round(mine.length * mm / 1000.0, 3)
    envelope["bbox_m"] = [round((mine.bounds[2] - mine.bounds[0]) * mm / 1000.0, 3), round((mine.bounds[3] - mine.bounds[1]) * mm / 1000.0, 3)]
    part["exterior_wall_envelope"] = envelope
    part.pop("storeys_on_this_sheet", None)
    part["storey_standing"] = {"level": 0 if which == "lower" else 1, "building": f"sheet-{page.get('page_index')}",
                               "shift_to_lowest_pts": [0.0, 0.0] if which == "lower" else list(told["shift_upper_to_lower_pts"])}
    return part


def each_storey(page: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The sheet as it is, or its two storeys, lowest first, where both the order and the place are known."""
    told = page.get("storeys_on_this_sheet") or {}
    return [one_storey_of(page, "lower"), one_storey_of(page, "upper")] if told.get("shift_upper_to_lower_pts") else [page]


__all__ = ["each_storey", "one_storey_of", "standing_over", "storeys_on_this_sheet"]
