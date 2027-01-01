"""CL24: stairs read from drawn treads, so an upper floor can leave the stair opening out of its floor area.

A flight is a run of evenly spaced, equally wide tread lines at a stair going; an UP or DN beside it is required, so
tiles, decking and hatching are not stairs. Where the sheet prints neither, the one walking line drawn up the middle of the
treads stands in for it: a tile grid has many lines that way and decking has none. So do two like flights side by side
with a rail between them, up and back again. The well reaches the walls the drawing shows round the flights, never a
guessed size. ``DN`` means the floor is open over the stair; ``UP`` alone means the floor runs under it.
"""
from __future__ import annotations

import re
from math import cos, hypot, radians, sin
from typing import Any, Mapping, Sequence

from shapely.geometry import Polygon, box
from shapely.ops import unary_union

GOING_MM = (215.0, 355.0)
WIDTH_MM = (600.0, 2000.0)
MIN_TREADS = 5
MIN_PAIRED_TREADS = 3
MAX_TREADS = 24
EVEN_TOL = 0.12
EDGE_TOL_MM = 110.0
SIDE_GAP_MM = 250.0
LANDING_MM = 1500.0
LABEL_REACH_MM = 500.0
SAME_STAIR_TOL = 0.05
UNMARKED_GOING_MM = 292.0
WALKING_LINE_SHARE = 0.6
SAME_GOING_MM = 8.0
FLIGHTS_ROUND_A_WELL = 3
FEWEST_TREADS_EACH_WAY = 6
RAIL_GAP_MM = (20.0, 250.0)
FEWEST_TREADS_TO_A_STOREY = 10
PIECES_TOUCH_PT = 0.15
_DIRECTION = re.compile(r"^(UP|DN|DOWN)\b\.?", re.IGNORECASE)

Box = tuple[float, float, float, float]


def _tread_lines(drawings: Any, mm: float) -> dict[str, list[tuple[float, float, float]]]:
    """Axis lines of stair width: ``{"h": [(level, lo, hi)], "v": ...}``, one per level and extent."""
    out: dict[str, set[tuple[float, float, float]]] = {"h": set(), "v": set()}
    pieces: dict[tuple[str, float], set[tuple[float, float]]] = {}
    for drawing in drawings:
        if drawing.get("color") is None:
            continue
        for item in drawing.get("items") or ():
            if item[0] == "re":                            # each tread drawn as a box of its own: its two long edges are the lines
                r = item[1]
                if GOING_MM[0] <= (r.y1 - r.y0) * mm <= GOING_MM[1] and WIDTH_MM[0] <= (r.x1 - r.x0) * mm <= WIDTH_MM[1]:
                    out["h"] |= {(round(y, 1), round(r.x0, 1), round(r.x1, 1)) for y in (r.y0, r.y1)}
                elif GOING_MM[0] <= (r.x1 - r.x0) * mm <= GOING_MM[1] and WIDTH_MM[0] <= (r.y1 - r.y0) * mm <= WIDTH_MM[1]:
                    out["v"] |= {(round(x, 1), round(r.y0, 1), round(r.y1, 1)) for x in (r.x0, r.x1)}
                continue
            if item[0] != "l":
                continue
            a, b = item[1], item[2]
            dx, dy = abs(b.x - a.x), abs(b.y - a.y)
            if min(dx, dy) <= 0.3 < max(dx, dy) and max(dx, dy) * mm < WIDTH_MM[0]:
                axis, at, lo, hi = ("h", 0.5 * (a.y + b.y), min(a.x, b.x), max(a.x, b.x)) if dy <= 0.3 else ("v", 0.5 * (a.x + b.x), min(a.y, b.y), max(a.y, b.y))
                pieces.setdefault((axis, round(at, 1)), set()).add((lo, hi))
            if dy <= 0.3 and WIDTH_MM[0] <= dx * mm <= WIDTH_MM[1]:
                out["h"].add((round(0.5 * (a.y + b.y), 1), round(min(a.x, b.x), 1), round(max(a.x, b.x), 1)))
            elif dx <= 0.3 and WIDTH_MM[0] <= dy * mm <= WIDTH_MM[1]:
                out["v"].add((round(0.5 * (a.x + b.x), 1), round(min(a.y, b.y), 1), round(max(a.y, b.y), 1)))
    for (axis, at), parts in pieces.items():               # a tread the break line cuts is drawn in pieces, end to end
        lo = hi = None
        for p, q in [*sorted(parts), (float("inf"), float("inf"))]:
            if hi is not None and p <= hi + PIECES_TOUCH_PT:
                hi = max(hi, q)
                continue
            if hi is not None and WIDTH_MM[0] <= (hi - lo) * mm <= WIDTH_MM[1]:
                out[axis].add((at, round(lo, 1), round(hi, 1)))
            lo, hi = p, q
    return {axis: sorted(lines) for axis, lines in out.items()}


def _flights(lines: Sequence[tuple[float, float, float]], mm: float) -> list[list[tuple[float, float, float]]]:
    """Longest even runs of lines with the same two ends."""
    edge, runs = EDGE_TOL_MM / mm, []
    for start, first in enumerate(lines):
        for second in lines[start + 1:]:
            step = second[0] - first[0]
            if step * mm > GOING_MM[1]:
                break
            if step * mm < GOING_MM[0] or not _same_ends(first, second, edge):
                continue
            run = [first, second]
            while True:
                # The going is re-measured over the whole run, so a rounded first step does not drift.
                going = (run[-1][0] - run[0][0]) / (len(run) - 1)
                following = [t for t in lines if abs(t[0] - run[-1][0] - going) <= EVEN_TOL * going and _same_ends(first, t, edge)]
                if not following:
                    break
                run.append(min(following, key=lambda t: abs(t[0] - run[-1][0] - going)))
            if len(run) >= MIN_PAIRED_TREADS:
                runs.append(run)
    runs.sort(key=len, reverse=True)
    kept: list[list[tuple[float, float, float]]] = []
    for run in runs:
        if all(_overlap_share(run, other) < 0.2 for other in kept):
            kept.append(run)
    return kept


def _same_ends(a: tuple[float, float, float], b: tuple[float, float, float], tol: float) -> bool:
    return abs(a[1] - b[1]) <= tol and abs(a[2] - b[2]) <= tol


def _extent(run: Sequence[tuple[float, float, float]]) -> Box:
    """(lo, first level, hi, last level) in the run's own axes."""
    return min(t[1] for t in run), run[0][0], max(t[2] for t in run), run[-1][0]


def _overlap_share(a: Sequence[tuple[float, float, float]], b: Sequence[tuple[float, float, float]]) -> float:
    p, q = box(*_extent(a)), box(*_extent(b))
    return p.intersection(q).area / max(1e-9, min(p.area, q.area))


def _beside(a: Box, b: Box, mm: float) -> bool:
    """Two flights of one stair: side by side, close together, over a shared length."""
    gap = max(a[0], b[0]) - min(a[2], b[2])
    return -0.1 * (a[2] - a[0]) <= gap <= SIDE_GAP_MM / mm and min(a[3], b[3]) - max(a[1], b[1]) > 0


def stair_shape(well: Mapping[str, Any]) -> Any:
    """The stair on the page: its own outline where it stands at an angle, else its box."""
    return Polygon(well["shape_pdf_pts"]).buffer(0) if well.get("shape_pdf_pts") else box(*well["bbox_pdf_pts"])


def stair_and_landings(well: Mapping[str, Any]) -> Any:
    return unary_union([stair_shape(well), *(box(*b) for b in well.get("landings_pdf_pts") or ())])


def _turning_flights(flights: Sequence[tuple[str, Sequence[tuple[float, float, float]]]], mm: float,
                     fewest: int = FLIGHTS_ROUND_A_WELL) -> list[list[tuple[str, Any]]]:
    """Flights of one stair that turns round a well: each meets the next at a corner, square to it, with the same going."""
    goings = [(run[-1][0] - run[0][0]) / (len(run) - 1) * mm for _axis, run in flights]
    boxes = [_page_box([run], axis)[1] for axis, run in flights]
    order, reach = sorted(range(len(flights)), key=lambda i: boxes[i][0]), SIDE_GAP_MM / mm
    joined: dict[int, list[int]] = {i: [] for i in order}
    open_now: list[int] = []
    for j in order:                                        # only flights that stand near each other are compared
        q = boxes[j]
        open_now = [i for i in open_now if boxes[i][2] + reach >= q[0]]
        for i in open_now:
            p = boxes[i]
            if flights[i][0] == flights[j][0] or abs(goings[i] - goings[j]) > SAME_GOING_MM or p[3] + reach < q[1] or q[3] + reach < p[1]:
                continue
            across, down = min(p[2], q[2]) - max(p[0], q[0]), min(p[3], q[3]) - max(p[1], q[1])
            shared, least = max(0.0, across) * max(0.0, down), min((r[2] - r[0]) * (r[3] - r[1]) for r in (p, q))
            if hypot(min(0.0, across), min(0.0, down)) <= reach and shared < 0.2 * least:
                joined[i].append(j)
                joined[j].append(i)
        open_now.append(j)

    seen: set[int] = set()
    out = []
    for i in range(len(flights)):
        if i in seen:
            continue
        group = [i]
        seen.add(i)
        for k in group:                                    # grows as neighbours are found
            for n in joined[k]:
                if n not in seen:
                    seen.add(n)
                    group.append(n)
        if len(group) >= fewest and sum(len(flights[k][1]) for k in group) >= FEWEST_TREADS_TO_A_STOREY:
            out.append([flights[k] for k in group])
    return out


def _up_and_back(group: Sequence[Sequence[tuple[float, float, float]]], mm: float) -> list[Any]:
    """The flights that lie side by side with a rail between them, alike in going, width and length: a stair up and back again.

    Tiles and boards run on without a gap, and at 300 mm; so a pair needs the gap and a going closer than that."""
    going = lambda r: (r[-1][0] - r[0][0]) / (len(r) - 1) * mm
    wide = lambda r: (_extent(r)[2] - _extent(r)[0]) * mm
    out: list[Any] = []
    for i, a in enumerate(group):
        for b in group[i + 1:]:
            p, q = _extent(a), _extent(b)
            gap, along = (max(p[0], q[0]) - min(p[2], q[2])) * mm, min(p[3], q[3]) - max(p[1], q[1])
            if (min(len(a), len(b)) >= FEWEST_TREADS_EACH_WAY and max(going(a), going(b)) <= UNMARKED_GOING_MM and abs(going(a) - going(b)) <= SAME_GOING_MM
                    and abs(wide(a) - wide(b)) <= EDGE_TOL_MM and RAIL_GAP_MM[0] <= gap <= RAIL_GAP_MM[1] and along >= 0.6 * min(p[3] - p[1], q[3] - q[1])):
                out += [r for r in (a, b) if not any(r is o for o in out)]
    return out


def _to_wall(page_box: Box, side: int, reach: float, walls: Sequence[Any]) -> float:
    """Move one side (0 left, 1 top, 2 right, 3 bottom) out to the nearest wall face that faces most of it."""
    level, across = page_box[side], 1 - side % 2
    lo, hi = page_box[across], page_box[across + 2]
    best: float | None = None
    for wall in walls:
        b = wall.bounds
        if min(hi, b[across + 2]) - max(lo, b[across]) < 0.5 * (hi - lo):
            continue
        face = b[side + 2] if side < 2 else b[side - 2]
        out = level - face if side < 2 else face - level
        if -1.0 <= out <= reach and (best is None or out < best):
            best = out
    return level if best is None else level - best if side < 2 else level + best


def _page_box(group: Sequence[Any], axis: str) -> tuple[list[Box], Box]:
    parts = [_extent(g) if axis == "h" else (_extent(g)[1], _extent(g)[0], _extent(g)[3], _extent(g)[2]) for g in group]
    return parts, (min(p[0] for p in parts), min(p[1] for p in parts), max(p[2] for p in parts), max(p[3] for p in parts))


def _fill_poly(drawing: Mapping[str, Any]) -> Any:
    """Exact polygon for an opaque rectangular or straight-edged fill (never a bounding box around a curve)."""
    items = drawing.get("items") or ()
    if not items:
        r = drawing.get("rect")
        return box(float(r[0]), float(r[1]), float(r[2]), float(r[3])) if r is not None else None
    if len(items) == 1 and items[0][0] == "re":
        q = items[0][1]
        return box(float(q.x0), float(q.y0), float(q.x1), float(q.y1))
    if len(items) == 1 and items[0][0] == "qu":
        q = items[0][1]
        return Polygon([(q.ul.x, q.ul.y), (q.ur.x, q.ur.y), (q.lr.x, q.lr.y), (q.ll.x, q.ll.y)]).buffer(0)
    if all(it[0] == "l" for it in items):
        pts = [(float(items[0][1].x), float(items[0][1].y))]
        pts.extend((float(it[2].x), float(it[2].y)) for it in items)
        if len(pts) >= 4:
            poly = Polygon(pts).buffer(0)
            return poly if not poly.is_empty else None
    return None


def _visible_treads(run: Sequence[tuple[float, float, float]], axis: str, drawings: Any) -> int:
    """Count tread lines in ``run`` that are not completely painted over by a later opaque fill."""
    _, b = _page_box([run], axis)
    fills: list[tuple[int, Box, Any]] = []
    latest_stroke: list[int] = [-1] * len(run)
    for idx, drawing in enumerate(drawings):
        fill = drawing.get("fill")
        op = drawing.get("fill_opacity")
        if fill is not None and (op is None or float(op) >= 0.9):
            dr = drawing.get("rect")
            if dr is None or not (float(dr[2]) < b[0] or float(dr[0]) > b[2] or float(dr[3]) < b[1] or float(dr[1]) > b[3]):
                poly = _fill_poly(drawing)
                if poly is not None:
                    fr = poly.bounds
                    if fr[2] - fr[0] > 1.0 and fr[3] - fr[1] > 1.0 and not (fr[2] < b[0] or fr[0] > b[2] or fr[3] < b[1] or fr[1] > b[3]):
                        fills.append((idx, fr, poly))
        if drawing.get("color") is None:
            continue
        dr = drawing.get("rect")
        if dr is not None and (float(dr[2]) < b[0] - 1.0 or float(dr[0]) > b[2] + 1.0 or float(dr[3]) < b[1] - 1.0 or float(dr[1]) > b[3] + 1.0):
            continue
        for item in drawing.get("items") or ():
            if item[0] == "l":
                a, c = item[1], item[2]
                if axis == "h" and abs(c.y - a.y) <= 0.3:
                    lvl, lo, hi = 0.5 * (a.y + c.y), min(a.x, c.x), max(a.x, c.x)
                elif axis == "v" and abs(c.x - a.x) <= 0.3:
                    lvl, lo, hi = 0.5 * (a.x + c.x), min(a.y, c.y), max(a.y, c.y)
                else:
                    continue
                for ti, t in enumerate(run):
                    if abs(lvl - t[0]) <= 0.3 and lo <= t[2] + 0.5 and hi >= t[1] - 0.5 and max(lo, t[1]) < min(hi, t[2]):
                        latest_stroke[ti] = idx
            elif item[0] == "re":
                q = item[1]
                levels = (q.y0, q.y1) if axis == "h" else (q.x0, q.x1)
                lo, hi = (q.x0, q.x1) if axis == "h" else (q.y0, q.y1)
                for lvl in levels:
                    for ti, t in enumerate(run):
                        if abs(lvl - t[0]) <= 0.3 and lo <= t[2] + 0.5 and hi >= t[1] - 0.5:
                            latest_stroke[ti] = idx
    if not fills:
        return len(run)
    visible = 0
    for ti, t in enumerate(run):
        s_idx = latest_stroke[ti]
        if s_idx < 0:
            visible += 1
            continue
        mid = 0.5 * (t[1] + t[2])
        mx, my = (mid, t[0]) if axis == "h" else (t[0], mid)
        from shapely.geometry import Point

        pt = Point(mx, my)
        if not any(fi > s_idx and fr[0] <= mx <= fr[2] and fr[1] <= my <= fr[3] and poly.contains(pt) for fi, fr, poly in fills):
            visible += 1
    return visible


def _has_one_walking_line(run: Sequence[tuple[float, float, float]], axis: str, drawings: Any, mm: float) -> bool:
    """One line, and only one, crosses the treads along the flight; 300 mm treads could be tiles, so they need a printed mark."""
    if (run[-1][0] - run[0][0]) / (len(run) - 1) * mm > UNMARKED_GOING_MM:
        return False
    lo, first, hi, last = _extent(run)
    inset, lengths = 0.06 * (hi - lo), {}
    for drawing in drawings:
        for item in drawing.get("items") or ():
            if item[0] != "l":
                continue
            a, b = item[1], item[2]
            p, q = ((a.x, a.y), (b.x, b.y)) if axis == "h" else ((a.y, a.x), (b.y, b.x))
            shared = min(max(p[1], q[1]), last) - max(min(p[1], q[1]), first)
            if abs(p[0] - q[0]) <= 0.3 and lo + inset < p[0] < hi - inset and shared > 0:
                key = round(p[0] * mm / 60.0)
                lengths[key] = lengths.get(key, 0.0) + shared
    return sum(v >= WALKING_LINE_SHARE * (last - first) for v in lengths.values()) == 1


def _angled_stairs(drawings: Any, marks: Sequence[tuple[str, float, float]], mm: float) -> list[dict[str, Any]]:
    """Stairs in a wing that stands at an angle, read with the sheet turned until the wing is square. Only a stair marked UP or DN."""
    from types import SimpleNamespace

    from pb_residential_angled_walls import _turned, wall_directions

    wells: list[dict[str, Any]] = []
    for deg in wall_directions(drawings, mm_per_pt=mm, weight=0.7):
        c, s = cos(radians(deg)), sin(radians(deg))

        def turn(x: float, y: float, c: float = c, s: float = s) -> tuple[float, float]:
            return x * c + y * s, -x * s + y * c

        turned = [{**d, "items": [(i[0], *(SimpleNamespace(x=p[0], y=p[1]) for p in i[1:])) for i in d["items"] if i[0] == "l"]}
                  for d in _turned(drawings, turn)]
        flights = [(axis, run) for axis, lines in _tread_lines(turned, mm).items() for run in _flights(lines, mm)]
        groups = _turning_flights(flights, mm, fewest=2)
        joined = {id(run) for g in groups for _axis, run in g}
        groups += [[f] for f in flights if id(f[1]) not in joined and len(f[1]) >= MIN_TREADS]
        reach, at = LABEL_REACH_MM / mm, [(d, *turn(x, y)) for d, x, y in marks]
        for group in groups:
            if any(len(run) > MAX_TREADS for _axis, run in group):
                continue
            boxes = [(axis, _page_box([run], axis)[1]) for axis, run in group]
            parts = [box(*b) for _axis, b in boxes]
            for i, (axis, b) in enumerate(boxes):          # the landing where two flights meet at a corner lies in line with both of them
                for other, q in boxes[i + 1:]:
                    if axis != other:
                        level, upright = (q, b) if axis == "h" else (b, q)
                        parts.append(box(upright[0], level[1], upright[2], level[3]))
            shape = unary_union(parts).buffer(SIDE_GAP_MM / 2 / mm, join_style=2).buffer(-SIDE_GAP_MM / 2 / mm, join_style=2)
            found = sorted({d for d, x, y in at if box(x, y, x, y).distance(shape) <= reach})
            if shape.geom_type != "Polygon" or not found:
                continue
            run = group[0][1]
            ring = [(x * c - y * s, x * s + y * c) for x, y in shape.exterior.coords]
            x0, y0, x1, y1 = shape.bounds
            wells.append({
                "bbox_pdf_pts": [round(v, 2) for v in Polygon(ring).bounds], "shape_pdf_pts": [[round(x, 3), round(y, 3)] for x, y in ring],
                "width_mm": round((x1 - x0) * mm), "depth_mm": round((y1 - y0) * mm), "area_m2": round(shape.area * mm**2 / 1e6, 3),
                "directions": found, "floor_is_open": "DN" in found, "tread_lines": [len(r) for _axis, r in group],
                "going_mm": round((run[-1][0] - run[0][0]) / (len(run) - 1) * mm), "under_stair_region_ids": [], "wall_angle_deg": round(deg, 2),
                "basis": "drawn_treads_with_up_dn_mark_in_an_angled_wing", "quantity_authorized": False,
            })
    return wells


LANDING_DEEP_MM, LANDING_WIDE_SHARE = (600.0, 1700.0), 0.7


def landings_kept_with_their_stair(regions: Sequence[Mapping[str, Any]], wells: Sequence[Mapping[str, Any]], mm_per_pt: float) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(regions, stairs): floor nothing named across the end of a whole stair, where its flights turn, belongs to the stair.

    It is drawn on the plan of each storey the stair joins, so it is kept out of the floor of both and shown with the stair."""
    regions, wells, m2 = [dict(r) for r in regions], [dict(w) for w in wells], (mm_per_pt / 1000.0) ** 2
    loose = [(r, Polygon(r["polygon_pdf_pts"]).buffer(0)) for r in regions if r.get("role") == "unclassified_enclosed_region" and len(r.get("polygon_pdf_pts") or ()) >= 3]
    gone: list[int] = []
    for w in wells:
        if w.get("shape_pdf_pts") or w.get("directions") or len(w.get("tread_lines") or ()) < 2 or not w.get("depth_mm"):
            continue
        b = [float(v) for v in w["bbox_pdf_pts"]]
        size = [(b[2] - b[0]) * mm_per_pt, (b[3] - b[1]) * mm_per_pt]
        k = min((0, 1), key=lambda i: abs(size[i] - float(w["depth_mm"])))               # the way the flights climb
        near = SIDE_GAP_MM / mm_per_pt
        for end in (0, 1):
            here = []
            for r, s in loose:
                q = s.bounds
                deep, off = (q[k + 2] - q[k]) * mm_per_pt, (b[k] - q[k + 2]) if end == 0 else (q[k] - b[k + 2])
                if LANDING_DEEP_MM[0] <= deep <= LANDING_DEEP_MM[1] and -near / 2.0 <= off <= near and q[1 - k] >= b[1 - k] - near and q[3 - k] <= b[3 - k] + near:
                    here.append((r, s))
            if sum(s.bounds[3 - k] - s.bounds[1 - k] for _r, s in here) < LANDING_WIDE_SHARE * (b[3 - k] - b[1 - k]):
                continue
            q = unary_union([s for _r, s in here]).bounds
            lie = [q[0], q[1], q[2], q[3]]
            lie[1 - k], lie[3 - k] = b[1 - k], b[3 - k]
            lie[k + 2 if end == 0 else k] = b[k] if end == 0 else b[k + 2]
            w.setdefault("landings_pdf_pts", []).append([round(v, 2) for v in lie])
            w["landing_m2"] = round(float(w.get("landing_m2") or 0.0) + box(*lie).area * m2, 3)
            gone += [id(r) for r, _s in here]
    return [r for r in regions if id(r) not in gone], wells


def floor_without_the_stairs(regions: Sequence[Mapping[str, Any]], wells: Sequence[Mapping[str, Any]], mm_per_pt: float) -> list[dict[str, Any]]:
    """The rooms with the area of a stair known by its walking line alone left out of their floor; the walls round them stay as they are.

    Where the stair comes up through the floor (DN) the room keeps its whole space and says how much of it is open: the ceiling runs over it."""
    holes = [stair_shape(w) for w in wells if not w.get("directions")]
    opened = unary_union([stair_shape(w) for w in wells if w.get("floor_is_open")])
    out, m2 = [dict(r) for r in regions], (mm_per_pt / 1000.0) ** 2
    for row in out if not opened.is_empty else ():
        if len(row.get("polygon_pdf_pts") or ()) >= 3:
            shared = Polygon(row["polygon_pdf_pts"]).buffer(0).intersection(opened).area * m2
            if 0.05 <= shared < float(row["area_m2"]):
                row["open_stair_m2"] = round(shared, 3)
    if not holes:
        return out
    stairs = unary_union(holes)
    for row in out:
        if len(row.get("polygon_pdf_pts") or ()) < 3:
            continue
        shared = Polygon(row["polygon_pdf_pts"]).buffer(0).intersection(stairs).area * m2
        if shared >= 0.05 and shared < float(row["area_m2"]):
            row.update(area_m2=round(float(row["area_m2"]) - shared, 3), stair_left_out_m2=round(shared, 3))
    return out


def find_stair_wells(drawings: Any, words: Sequence[Sequence[Any]], walls: Sequence[Any], mm_per_pt: float | None,
                     regions: Sequence[Mapping[str, Any]] = ()) -> list[dict[str, Any]]:
    """Every stair on the page that is drawn with treads and marked UP or DN, or has its walking line drawn."""
    if not mm_per_pt or mm_per_pt <= 0:
        return []
    marks = [(m.group(1).upper().replace("DOWN", "DN"), 0.5 * (float(w[0]) + float(w[2])), 0.5 * (float(w[1]) + float(w[3])))
             for w in words for m in [_DIRECTION.match(str(w[4]).strip())] if m and len(str(w[4]).split()) == 1]
    wells = []
    flights = {axis: _flights(lines, mm_per_pt) for axis, lines in _tread_lines(drawings, mm_per_pt).items()}
    turning = []
    for group in _turning_flights([(axis, run) for axis, runs in flights.items() for run in runs], mm_per_pt):
        boxes = [_page_box([run], axis)[1] for axis, run in group]
        b = (min(q[0] for q in boxes), min(q[1] for q in boxes), max(q[2] for q in boxes), max(q[3] for q in boxes))
        near = LABEL_REACH_MM / mm_per_pt
        found = sorted({d for d, x, y in marks if b[0] - near <= x <= b[2] + near and b[1] - near <= y <= b[3] + near})
        if found:
            turning += [run for _axis, run in group]
            run = group[0][1]
            wells.append(_well(b, [SIDE_GAP_MM / mm_per_pt] * 4, walls, mm_per_pt, found, [r for _axis, r in group], (run[-1][0] - run[0][0]) / (len(run) - 1), []))
    turned = {id(run) for run in turning}
    for axis in flights:
        runs = [run for run in flights[axis] if id(run) not in turned]
        while runs:
            group, rest = [runs.pop(0)], []
            for run in runs:
                (group if any(_beside(_extent(run), _extent(g), mm_per_pt) for g in group) else rest).append(run)
            runs = rest
            if len(group[0]) < MIN_TREADS or any(len(g) > MAX_TREADS for g in group):
                continue
            near = LABEL_REACH_MM / mm_per_pt
            parts, b = _page_box(group, axis)
            found = sorted({d for d, x, y in marks if b[0] - near <= x <= b[2] + near and b[1] - near <= y <= b[3] + near})
            if not found:
                # no mark: only the flights with a walking line of their own, never the tiles next door or hidden underlays painted over by a room fill
                group = _up_and_back(group, mm_per_pt) or [g for g in group if _has_one_walking_line(g, axis, drawings, mm_per_pt)]
                group = [g for g in group if _visible_treads(g, axis, drawings) >= min(MIN_TREADS, len(g))]      # the short piece past a break line counts
                if not group or max(map(len, group)) < MIN_TREADS:
                    continue
                parts, b = _page_box(group, axis)
            ends = {1, 3} if axis == "h" else {0, 2}
            reach = [(LANDING_MM if side in ends and len(group) > 1 and found else SIDE_GAP_MM) / mm_per_pt for side in range(4)]
            under = [] if "DN" in found or not found else _under_stair(regions, parts, axis, mm_per_pt)
            wells.append(_well(b, reach, walls, mm_per_pt, found, group, (group[0][-1][0] - group[0][0][0]) / (len(group[0]) - 1), under))
    square = unary_union([box(*w["bbox_pdf_pts"]) for w in wells])
    return wells + [w for w in (_angled_stairs(drawings, marks, mm_per_pt) if marks else ()) if stair_shape(w).intersection(square).area < 0.2 * stair_shape(w).area]


def _well(b: Box, reach: Sequence[float], walls: Sequence[Any], mm: float, found: list[str], runs: Sequence[Any], going: float, under: list[str]) -> dict[str, Any]:
    well: Box = tuple(_to_wall(b, side, reach[side], walls) for side in range(4))  # type: ignore[assignment]
    return {
        "bbox_pdf_pts": [round(v, 2) for v in well],
        "width_mm": round((well[2] - well[0]) * mm), "depth_mm": round((well[3] - well[1]) * mm),
        "area_m2": round((well[2] - well[0]) * (well[3] - well[1]) * mm**2 / 1e6, 3),
        "directions": found, "floor_is_open": "DN" in found,
        "tread_lines": [len(g) for g in runs],
        "going_mm": round(going * mm),
        "under_stair_region_ids": under,
        "basis": "drawn_treads_with_up_dn_mark_bounded_by_drawn_walls" if found else "drawn_treads_with_walking_line_bounded_by_drawn_walls", "quantity_authorized": False,
    }


def _under_stair(regions: Sequence[Mapping[str, Any]], parts: Sequence[Box], axis: str, mm: float) -> list[str]:
    """Enclosed spaces in line with a flight, starting where its drawn treads stop: the store under the stair."""
    out = []
    lo, hi, near, far = (0, 2, 1, 3) if axis == "h" else (1, 3, 0, 2)
    for region in regions:
        pts = region.get("polygon_pdf_pts") or ()
        if len(pts) < 3 or region.get("labels"):
            continue
        r = Polygon(pts).bounds
        for p in parts:
            inline = min(r[hi], p[hi]) - max(r[lo], p[lo]) >= 0.8 * (r[hi] - r[lo]) and r[hi] - r[lo] >= 0.5 * (p[hi] - p[lo])
            gap = max(r[near] - p[far], p[near] - r[far])
            if inline and abs(gap) * mm <= SIDE_GAP_MM and (r[far] - r[near]) * mm <= 3000.0:
                out.append(str(region.get("region_id")))
                break
    return out


def opening_only_part_read(wells: Sequence[Mapping[str, Any]]) -> bool:
    """A stair with no DN mark and too few treads read to climb a storey: the opening it comes up through is larger than what was read."""
    return any("DN" not in (w.get("directions") or ()) and sum(w.get("tread_lines") or ()) < FEWEST_TREADS_TO_A_STOREY for w in wells or ())


def open_floor_overlap_m2(wells: Sequence[Mapping[str, Any]], counted: Sequence[Any], mm_per_pt: float) -> tuple[float, float]:
    """(opening area, the part of it inside ``counted`` page-point polygons), both in square metres."""
    holes = [stair_shape(w) for w in wells if w.get("floor_is_open")]
    if not holes:
        return 0.0, 0.0
    opening, unit = unary_union(holes), mm_per_pt**2 / 1e6
    return opening.area * unit, (opening.intersection(unary_union(list(counted))).area * unit if counted else 0.0)


def shared_stair_corners_m(pages: Sequence[Mapping[str, Any]]) -> list[tuple[float, float]]:
    """The top-left corner (metres) of one stair on every level, or nothing unless it is clearly the same stair."""
    if len(pages) < 2 or any(len(p.get("stair_wells") or ()) != 1 or p["stair_wells"][0].get("shape_pdf_pts") or not p.get("mm_per_pt") for p in pages):
        return []
    wells = [p["stair_wells"][0] for p in pages]
    first = wells[0]
    for well in wells[1:]:
        if abs(well["width_mm"] - first["width_mm"]) > SAME_STAIR_TOL * first["width_mm"] or abs(well["going_mm"] - first["going_mm"]) > 5:
            return []
    return [(w["bbox_pdf_pts"][0] * p["mm_per_pt"] / 1000.0, w["bbox_pdf_pts"][1] * p["mm_per_pt"] / 1000.0)
            for w, p in zip(wells, pages)]
