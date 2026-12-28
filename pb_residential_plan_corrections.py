"""What the estimator put right on the plan by clicking: the outside wall, the openings and the rooms, read by the ordered trace itself.

A correction replaces what the reader found on that sheet and every quantity is worked out again from it. Points are PDF points of the sheet as it
is read (upright). A sheet with several floor plans keeps one set of corrections for each plan, numbered from 1; a sheet of one plan uses 0.
"""
from __future__ import annotations

import json
import math
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from statistics import median
from typing import Any, Mapping, Optional, Sequence

from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

OPENING_KINDS = {"window": "Window", "door": "Hinged door", "sliding_door": "Sliding door", "garage_door": "Garage door",
                 "robe_slider": "Robe doors", "open_passage": "Opening with no door"}
OUTLINE_BASIS = "outline_corrected_by_the_estimator"
ROOM_BASIS = "room_outline_corrected_by_the_estimator"
DRAWN_BY = "corrected_on_the_plan"
STRAIGHT_DEG = 4.0            # an edge this close to level or upright is meant to be
WALL_MM = (60.0, 400.0)
USUAL_WALL_MM = 110.0
SAME_PLACE_MM = 120.0
LEAST_OPENING_MM, MOST_OPENING_MM = 250.0, 9000.0
LEAST_OUTLINE_M2, LEAST_ROOM_M2 = 6.0, 0.2
JOIN_ACROSS_MM = 320.0         # the widest wall two joined rooms can have had between them

_CORRECTIONS: ContextVar[Mapping[str, Mapping[str, Any]]] = ContextVar("plan_corrections", default={})
_PLAN_ON_SHEET: ContextVar[Mapping[int, tuple[int, int]]] = ContextVar("plan_on_sheet", default={})


def key_of(page_index: int, plan: int = 0) -> str:
    return f"{int(page_index)}" + (f".{int(plan)}" if plan else "")


@contextmanager
def plan_corrections(by_page: Optional[Mapping[str, Mapping[str, Any]]]):
    token = _CORRECTIONS.set(dict(by_page or {}))
    try:
        yield
    finally:
        _CORRECTIONS.reset(token)


@contextmanager
def plans_set_apart(places: Mapping[int, tuple[int, int]]):
    """While each plan of a shared sheet is read from a page of its own: that page's index and the sheet and plan number it came from."""
    token = _PLAN_ON_SHEET.set(dict(places))
    try:
        yield
    finally:
        _PLAN_ON_SHEET.reset(token)


def sheet_of(page_index: int) -> int:
    """The document's own page a plan came from: itself, unless its sheet carries several plans."""
    return (_PLAN_ON_SHEET.get() or {}).get(page_index, (page_index, 1))[0]


def corrections_for(page_index: int) -> Mapping[str, Any]:
    places = _PLAN_ON_SHEET.get()
    sheet, plan = places.get(int(page_index), (int(page_index), 0))
    return _CORRECTIONS.get().get(key_of(sheet, plan)) or {}


def _numbers(points: Any) -> list[tuple[float, float]]:
    out = []
    for p in points or ():
        x, y = float(p[0]), float(p[1])
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError("A point on the plan is not a number.")
        out.append((x, y))
    return out


def straightened(points: Sequence[Sequence[float]]) -> list[list[float]]:
    """A clicked outline with its nearly level and nearly upright walls made exactly so."""
    pts = [list(p) for p in _numbers(points)]
    if len(pts) > 1 and math.dist(pts[0], pts[-1]) < 0.01:
        pts.pop()
    for _ in range(4):
        for i, a in enumerate(pts):
            b = pts[(i + 1) % len(pts)]
            dx, dy = abs(b[0] - a[0]), abs(b[1] - a[1])
            if dy and dx and dy <= dx * math.tan(math.radians(STRAIGHT_DEG)):
                a[1] = b[1] = (a[1] + b[1]) / 2
            elif dx and dy and dx <= dy * math.tan(math.radians(STRAIGHT_DEG)):
                a[0] = b[0] = (a[0] + b[0]) / 2
    return [[round(x, 3), round(y, 3)] for x, y in pts]


def _outline(points: Any, mm_per_pt: float, least_m2: float) -> Polygon:
    pts = straightened(points)
    shape = Polygon(pts) if len(pts) >= 3 else Polygon()
    if shape.is_empty or not shape.is_valid or shape.area * (mm_per_pt / 1000.0) ** 2 < least_m2:
        raise ValueError("The outline drawn on the plan crosses itself or is too small.")
    return shape


def corrected_outer_wall(envelope: Any, page_index: int, mm_per_pt: Optional[float]) -> Any:
    """The outside wall as the estimator drew it, in place of the traced one."""
    drawn = corrections_for(page_index).get("outline")
    if not drawn or not mm_per_pt:
        return envelope
    m = mm_per_pt / 1000.0
    shapes = [_outline(ring, mm_per_pt, LEAST_OUTLINE_M2) for ring in drawn]
    shapes.sort(key=lambda s: -s.area)
    first = shapes[0]
    x0, y0, x1, y1 = first.bounds
    kept = {k: v for k, v in dict(envelope or {}).items() if k in ("schema_version", "wall_stroke_pt")}
    return {
        **kept, "review_only": True, "quantity_authorized": False, "commercial_publishable": False, "status": "CANDIDATE", "reason": None,
        "basis": OUTLINE_BASIS, "outer_ring_pdf_pts": [list(p) for p in first.exterior.coords],
        "other_outer_rings_pdf_pts": [[list(p) for p in s.exterior.coords] for s in shapes[1:]], "detached_part_count": len(shapes) - 1,
        "perimeter_m": round(sum(s.exterior.length for s in shapes) * m, 3), "footprint_area_m2": round(sum(s.area for s in shapes) * m * m, 3),
        "bbox_m": [round((x1 - x0) * m, 3), round((y1 - y0) * m, 3)], "traced_perimeter_m": (envelope or {}).get("perimeter_m"),
    }


def _wall_level(a: Sequence[float], b: Sequence[float], axis: int, segments: Sequence[Any], mm_per_pt: float, usual_mm: float) -> tuple[float, float]:
    """The two faces of the wall the drawn opening stands in: the pair of drawn lines that stop at its ends."""
    lo, hi = sorted((a[axis], b[axis]))
    level = (a[1 - axis] + b[1 - axis]) / 2
    pt = 1.0 / mm_per_pt
    levels = set()
    for p, q in segments:
        if abs(p[1 - axis] - q[1 - axis]) > 0.3 or abs(p[axis] - q[axis]) < 100.0 * pt:
            continue
        s, e = sorted((p[axis], q[axis]))
        at = (p[1 - axis] + q[1 - axis]) / 2
        if abs(at - level) <= WALL_MM[1] * pt and (abs(e - lo) <= SAME_PLACE_MM * pt or abs(s - hi) <= SAME_PLACE_MM * pt):
            levels.add(round(at, 2))
    pairs = [(abs((u + v) / 2 - level), v - u, u, v) for u in levels for v in levels if WALL_MM[0] * pt <= v - u <= WALL_MM[1] * pt
             and u - 60.0 * pt <= level <= v + 60.0 * pt]
    if pairs:
        _d, _t, u, v = min(pairs)
        return u, v
    half = usual_mm * pt / 2
    return level - half, level + half


def _drawn_opening(n: int, row: Mapping[str, Any], segments: Sequence[Any], mm_per_pt: float, usual_mm: float) -> dict[str, Any]:
    a, b = _numbers((row["a"], row["b"]))
    kind = row.get("kind")
    if kind not in OPENING_KINDS:
        raise ValueError("An opening drawn on the plan has no known kind.")
    width = math.dist(a, b) * mm_per_pt
    if not LEAST_OPENING_MM <= width <= MOST_OPENING_MM:
        raise ValueError(f"An opening drawn on the plan is {width:,.0f} mm wide, which cannot be right.")
    dx, dy = abs(b[0] - a[0]), abs(b[1] - a[1])
    out: dict[str, Any] = {}
    if min(dx, dy) <= max(dx, dy) * math.tan(math.radians(12.0)):
        axis = 0 if dx >= dy else 1
        lo, hi = sorted((a[axis], b[axis]))
        u, v = _wall_level(a, b, axis, segments, mm_per_pt, usual_mm)
        bounds = (lo, u, hi, v) if axis == 0 else (u, lo, v, hi)
        width = (hi - lo) * mm_per_pt
        out["axis"] = "horizontal" if axis == 0 else "vertical"
        thick = (v - u) * mm_per_pt
    else:
        nx, ny = -(b[1] - a[1]) / math.dist(a, b), (b[0] - a[0]) / math.dist(a, b)
        h = usual_mm / mm_per_pt / 2
        corners = [[a[0] + nx * h, a[1] + ny * h], [b[0] + nx * h, b[1] + ny * h], [b[0] - nx * h, b[1] - ny * h], [a[0] - nx * h, a[1] - ny * h]]
        bounds = Polygon(corners).bounds
        out["corners_pdf_pts"] = [[round(c, 3) for c in p] for p in corners]
        out["axis"], thick = "angled", usual_mm
    height = row.get("height_mm")
    return {
        **out, "opening_id": f"corrected-opening-{n:03d}", "kind": "window" if kind == "window" else "door", "opening_category": kind,
        "bounds_pdf_pts": [round(v, 3) for v in bounds], "gap_width_mm": round(width, 1), "measured_opening_width_mm": round(width, 1),
        "wall_thickness_mm": round(thick, 1), "gap_kind": DRAWN_BY, "detector": DRAWN_BY, "evidence_basis": DRAWN_BY, "width_basis": "drawn_on_the_plan",
        "glazing_line_count": 0, "inner_line_intervals_pdf_pts": [], "label": str(row.get("label") or "") or None, "tag_bound": bool(row.get("label")),
        "physical_opening_authenticated": False, **({"height_mm": float(height)} if height and 300.0 <= float(height) <= 6000.0 else {}),
    }


def corrected_openings(openings: Sequence[Mapping[str, Any]], page_index: int, mm_per_pt: Optional[float], segments: Any = ()) -> list[Mapping[str, Any]]:
    """The openings with the estimator's removals, moves and additions. ``segments`` (or a function giving them) are the sheet's drawn lines."""
    change = corrections_for(page_index)
    gone, new = change.get("openings_removed") or (), change.get("openings_added") or ()
    if not mm_per_pt or not (gone or new):
        return list(openings)
    points = [Point(*p) for p in _numbers(gone)]
    reach = SAME_PLACE_MM / mm_per_pt
    kept = []
    for o in openings:
        b = o.get("bounds_pdf_pts")
        if b and any(math.dist(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), (p.x, p.y)) <= reach for p in points):
            continue
        kept.append(o)
    lines = (segments() if callable(segments) else segments) if new else ()
    known = [float(o["wall_thickness_mm"]) for o in kept if o.get("wall_thickness_mm") and WALL_MM[0] <= float(o["wall_thickness_mm"]) <= WALL_MM[1]]
    usual = median(known) if known else USUAL_WALL_MM
    drawn = [_drawn_opening(i, row, lines, mm_per_pt, usual) for i, row in enumerate(new, 1)]
    boxes = [box(*d["bounds_pdf_pts"]) for d in drawn]
    # what the estimator draws over something the reader found takes its place
    def drawn_over(o):
        g = box(*o["bounds_pdf_pts"]) if o.get("bounds_pdf_pts") else None
        return g is not None and g.area > 0 and any(b.intersection(g).area > 0.4 * min(b.area, g.area) for b in boxes)
    return [*(o for o in kept if not drawn_over(o)), *drawn]


def _parts(shape: Any) -> list[Polygon]:
    return [g for g in getattr(shape, "geoms", [shape]) if g.geom_type == "Polygon" and not g.is_empty]


def _with_shape(region: Mapping[str, Any], shape: Polygon, mm_per_pt: float) -> dict[str, Any]:
    out = dict(region, polygon_pdf_pts=[[round(x, 3), round(y, 3)] for x, y in list(shape.exterior.coords)[:-1]],
               interior_hole_rings_pdf_pts=[[[round(x, 3), round(y, 3)] for x, y in list(r.coords)[:-1]] for r in shape.interiors])
    if "holes_pdf_pts" in out:
        out["holes_pdf_pts"] = []
    if "area_m2" in out:
        out["area_m2"] = round(shape.area * (mm_per_pt / 1000.0) ** 2, 3)
    return out


def room_edit(regions: Sequence[Mapping[str, Any]], what: str, ids: Sequence[str], mm_per_pt: float, *, name: str = "", other_name: str = "", across: bool = True, share: float = 0.5) -> list[dict[str, Any]]:
    """Rename one room, join rooms that touch, or split one with a straight wall, as rooms the estimator drew."""
    def shape_of(rid: str) -> Polygon:
        row = next((r for r in regions if str(r.get("region_id")) == rid), None)
        shape = Polygon((row or {}).get("polygon_pdf_pts") or ()).buffer(0) if row and len(row.get("polygon_pdf_pts") or ()) >= 3 else Polygon()
        if shape.is_empty or shape.geom_type != "Polygon":
            raise ValueError("Pick a room that is on the plan.")
        return shape

    def drawn(shape: Polygon, called: str) -> dict[str, Any]:
        return {"points": [[round(x, 3), round(y, 3)] for x, y in list(shape.exterior.coords)[:-1]], "name": " ".join(called.split())[:60]}

    if what == "rename":
        if not name.strip():
            raise ValueError("Type the room's new name.")
        return [drawn(shape_of(ids[0]), name)]
    if what == "join":
        if len(ids) < 2:
            raise ValueError("Pick two or more rooms to join.")
        reach = JOIN_ACROSS_MM / mm_per_pt / 2.0          # the wall that was between them is floor now
        whole = unary_union([shape_of(i).buffer(reach, join_style=2) for i in ids]).buffer(-reach, join_style=2)
        if whole.geom_type != "Polygon":
            raise ValueError("These rooms do not touch, so they cannot be joined.")
        return [drawn(whole.simplify(0.05), name or "ROOM")]
    if what == "split":
        shape = shape_of(ids[0])
        x0, y0, x1, y1 = shape.bounds
        share = min(0.95, max(0.05, float(share)))
        cut = y0 + (y1 - y0) * share if across else x0 + (x1 - x0) * share
        first, second = (box(x0 - 1, y0 - 1, x1 + 1, cut), box(x0 - 1, cut, x1 + 1, y1 + 1)) if across else (box(x0 - 1, y0 - 1, cut, y1 + 1), box(cut, y0 - 1, x1 + 1, y1 + 1))
        halves = [max(_parts(shape.intersection(b)), key=lambda p: p.area, default=Polygon()) for b in (first, second)]
        if any(h.is_empty or h.area * (mm_per_pt / 1000.0) ** 2 < LEAST_ROOM_M2 for h in halves):
            raise ValueError("One side of the split is too small to be a room.")
        return [drawn(halves[0], name or "ROOM 1"), drawn(halves[1], other_name or "ROOM 2")]
    raise ValueError("Choose rename, join or split.")


def corrected_rooms(regions: Sequence[Mapping[str, Any]], page_index: int, mm_per_pt: Optional[float]) -> list[Mapping[str, Any]]:
    """The rooms with those the estimator drew. A drawn room takes its floor from any room it overlaps, so no floor is counted twice."""
    drawn = corrections_for(page_index).get("rooms") or ()
    if not drawn or not mm_per_pt:
        return list(regions)
    least = LEAST_ROOM_M2 / (mm_per_pt / 1000.0) ** 2
    out = list(regions)
    for n, row in enumerate(drawn, 1):
        shape = _outline(row["points"], mm_per_pt, LEAST_ROOM_M2)
        left = []
        for r in out:
            pts = r.get("polygon_pdf_pts") or ()
            old = Polygon(pts, r.get("interior_hole_rings_pdf_pts") or ()) if len(pts) >= 3 else Polygon()
            if old.is_empty or old.intersection(shape).area <= 0.01 * min(old.area, shape.area):
                left.append(r)
                continue
            parts = sorted((p for p in _parts(old.buffer(0).difference(shape)) if p.area >= least), key=lambda p: -p.area)
            # what is left of a room that was nearly all drawn over is its edge, not a room
            if parts and parts[0].area >= 0.1 * old.area:
                left.append(_with_shape(r, parts[0], mm_per_pt))
        name = " ".join(str(row.get("name") or "").upper().split())[:60]
        left.append({"region_id": f"corrected-room-{n}", "labels": [name] if name else [], "display_name": name or "Room (no name on plan)", "role": "named_region",
                     "area_m2": round(shape.area * (mm_per_pt / 1000.0) ** 2, 3), "polygon_pdf_pts": [[round(x, 3), round(y, 3)] for x, y in list(shape.exterior.coords)[:-1]],
                     "interior_hole_rings_pdf_pts": [], "holes_pdf_pts": [], "finish_hints": [], "room_basis": ROOM_BASIS})
        out = left
    return out


def rooms_within_the_drawn_wall(regions: Sequence[Mapping[str, Any]], page_index: int, envelope: Any, mm_per_pt: Optional[float], outdoors: Any) -> list[Mapping[str, Any]]:
    """Indoor rooms stop at an outside wall the estimator drew."""
    if not mm_per_pt or not corrections_for(page_index).get("outline"):
        return list(regions)
    from shapely.ops import unary_union
    house = unary_union([Polygon(ring) for ring in ((envelope or {}).get("outer_ring_pdf_pts"), *((envelope or {}).get("other_outer_rings_pdf_pts") or ())) if ring])
    out = []
    for r in regions:
        pts = r.get("polygon_pdf_pts") or ()
        shape = Polygon(pts, r.get("interior_hole_rings_pdf_pts") or ()).buffer(0) if len(pts) >= 3 else Polygon()
        if shape.is_empty or outdoors(str(r.get("display_name") or "")) or shape.difference(house).area <= 0.02 * shape.area:
            out.append(r)
            continue
        parts = sorted(_parts(shape.intersection(house)), key=lambda p: -p.area)
        if parts and parts[0].area >= 0.1 * shape.area:
            out.append(_with_shape(r, parts[0], mm_per_pt))
    return out


# --- what is kept on this computer --------------------------------------------------------------------------------------------------------------

def _file(folder: Path, digest: str) -> Path:
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("Unknown drawing.")
    return Path(folder) / f"{digest}.json"


def saved_corrections(folder: Path, digest: str) -> dict[str, dict[str, Any]]:
    try:
        read = json.loads(_file(folder, digest).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): v for k, v in read.items() if isinstance(v, dict) and v} if isinstance(read, dict) else {}


def save_corrections(folder: Path, digest: str, by_page: Mapping[str, Mapping[str, Any]]) -> None:
    path = _file(folder, digest)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text(json.dumps({k: v for k, v in by_page.items() if v}, allow_nan=False), encoding="utf-8")
    part.replace(path)


__all__ = ["OPENING_KINDS", "corrected_openings", "corrected_outer_wall", "corrected_rooms", "corrections_for", "key_of", "plan_corrections",
           "plans_set_apart", "rooms_within_the_drawn_wall", "save_corrections", "saved_corrections", "straightened"]
