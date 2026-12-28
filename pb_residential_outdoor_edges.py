"""Outdoor floors closed by the edges drawn round them.

A deck, porch, carport or court is named on the plan but has no wall on its open sides, so the wall trace never closes it.
Its edge is still drawn: the slab or deck edge, or the roof line over it, solid or dashed. The space is the ground outside
the house round the name, closed by the house and those drawn lines, and nothing is closed by a line that is not there.
"""
from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from typing import Any

from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import polygonize, unary_union

SHORTEST_EDGE_MM = 900.0
DASH_GAP_MM = 420.0            # between two dashes of one line
MEETS_MM = 110.0               # how far an edge may stop short of the next one, or of the house
BOARDS_APART_MM = 460.0        # boards, tiles and battens repeat this closely; an edge does not
BOARDS = 4
TILES_APART_MM, TILES = 620.0, 3      # paving squares are larger, so fewer fit
SMALLEST_M2, LARGEST_M2 = 1.0, 150.0
PRINTED_AGREES = 0.12
A_WALL_MM = 320.0              # an outside wall traced along its inner face stands this far in from the space beside it
NAME_REACH_MM = 8000.0         # a balcony named further off than this is another building's
ON_THE_HOUSE = 0.12            # share of its edge that is the house's own wall


def _straight(drawings: Sequence[Mapping[str, Any]]) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]]:
    """Level and upright strokes as (from, to, at)."""
    level, upright = [], []
    for d in drawings or ():
        if d.get("type") == "f" or d.get("color") is None:
            continue
        for it in d.get("items") or ():
            if it[0] == "l":
                sides = [(it[1], it[2])]
            elif it[0] == "re":
                r = it[1]
                sides = [(r.tl, r.tr), (r.bl, r.br), (r.tl, r.bl), (r.tr, r.br)]
            else:
                continue
            for a, b in sides:
                if abs(a[1] - b[1]) < 0.2 < abs(a[0] - b[0]):
                    level.append((min(a[0], b[0]), max(a[0], b[0]), (a[1] + b[1]) / 2.0))
                elif abs(a[0] - b[0]) < 0.2 < abs(a[1] - b[1]):
                    upright.append((min(a[1], b[1]), max(a[1], b[1]), (a[0] + b[0]) / 2.0))
    return level, upright


def _whole_lines(parts: Sequence[tuple[float, float, float]], gap: float, shortest: float) -> list[tuple[float, float, float]]:
    """Dashes in line joined to one stroke, short ones dropped."""
    rows: dict[int, list[tuple[float, float, float]]] = {}
    for lo, hi, at in parts:
        rows.setdefault(round(at * 2.0), []).append((lo, hi, at))
    out = []
    for row in rows.values():
        row.sort()
        lo, hi, at = row[0]
        for a, b, _at in row[1:]:
            if a - hi <= gap:
                hi = max(hi, b)
            else:
                out.append((lo, hi, at))
                lo, hi = a, b
        out.append((lo, hi, at))
    return sorted({(round(a, 2), round(b, 2), round(c, 2)) for a, b, c in out if b - a >= shortest}, key=lambda r: r[2])


def _without_boards(lines: Sequence[tuple[float, float, float]], per: float) -> tuple[list[tuple[float, float, float]], set[tuple[float, float, float]]]:
    """Lines repeating at one close spacing are boards or tiles. The first and last of a run stay: they can be its edge.

    Also returns those kept that still stand at the paving's spacing on both sides, which may be one more paving line."""
    inner, maybe, apart, tile = set(), set(), BOARDS_APART_MM * per, TILES_APART_MM * per
    for k, (lo, hi, at) in enumerate(lines):
        off = sorted({round(r[2] - at, 2) for r in lines if abs(r[2] - at) <= tile * BOARDS and min(hi, r[1]) - max(lo, r[0]) >= 0.5 * min(hi - lo, r[1] - r[0])})
        for step in {abs(o) for o in off if 1.0 <= abs(o) <= tile}:
            def at_its_spacing(offs, step=step, apart=apart) -> bool:
                on = {n for n in range(-BOARDS, BOARDS + 1) if n and any(abs(o - n * step) <= max(0.3, 0.06 * step) for o in offs)}
                return len(on) >= (BOARDS if step <= apart else TILES) and bool(on & {1, 2}) and bool(on & {-1, -2})

            beside = off if step <= apart else [o for o in off if any(abs(r[2] - at - o) <= 0.01 and min(hi, r[1]) - max(lo, r[0]) >= 0.5 * (hi - lo) for r in lines)]
            if not at_its_spacing(beside):
                continue
            # paving lines stop together where the paving stops; a line one square further on that does not is something else
            if step <= apart or at_its_spacing(sorted({round(r[2] - at, 2) for r in lines if abs(r[0] - lo) <= 1.5 or abs(r[1] - hi) <= 1.5})):
                inner.add(k)
                break
            maybe.add(k)
    return [r for k, r in enumerate(lines) if k not in inner], {r for k, r in enumerate(lines) if k in maybe - inner}


def _spaces_against_the_house(drawings, house: Any, mm_per_pt: float) -> tuple[list[Polygon], list[LineString], Any]:
    """The spaces drawn lines close against the house, the edges among them that may only be paving, and the house's walls."""
    per = 1.0 / mm_per_pt
    walls = unary_union([g.exterior for g in getattr(house, "geoms", [house]) if g.geom_type == "Polygon"])
    reach = box(*house.bounds).buffer(8000.0 * per, join_style=2)
    level, upright = _straight(drawings)
    lines, unsure = [], []
    for parts, lay in ((level, lambda a, b, c: LineString([(a, c), (b, c)])), (upright, lambda a, b, c: LineString([(c, a), (c, b)]))):
        kept, maybe = _without_boards(_whole_lines(parts, DASH_GAP_MM * per, SHORTEST_EDGE_MM * per), per)
        lines += [ln for a, b, c in kept if (ln := lay(a - MEETS_MM * per, b + MEETS_MM * per, c)).intersects(reach)]
        unsure += [lay(a, b, c) for a, b, c in maybe]
    outside = [part for ln in lines for part in _parts(ln.difference(house.buffer(-MEETS_MM * per)))]
    # only edges that lead back to the house close a space against it: a rug, a table or an opening over stands alone
    joined, wait, edge = [], outside, walls.buffer(MEETS_MM * per)
    while True:
        near = [ln for ln in wait if ln.intersects(edge)]
        if not near:
            break
        joined += near
        wait = [ln for ln in wait if not ln.intersects(edge)]
        edge = unary_union(near)
    return [f for f in polygonize(unary_union([*joined, walls])) if not house.contains(f.representative_point())], unsure, walls


VIEW_PT, STEP_PT, MOST_VIEWS = 60.0, 30.0, 60


def numbers_in_small_views(page, spaces, missing: Mapping[str, str], ocr_engine) -> list[tuple[str, float, float]]:
    """(name, x, y) of the key's numbers read surely at one place in ``spaces``, looked at a small piece at a time."""
    import fitz
    import numpy as np

    at: dict[str, list[tuple[float, float]]] = {}
    views = 0
    for face in spaces:
        x0, y0, x1, y1 = face.bounds
        for i in range(math.ceil((x1 - x0) / STEP_PT)):
            for j in range(math.ceil((y1 - y0) / STEP_PT)):
                cx, cy = x0 + (i + 0.5) * STEP_PT, y0 + (j + 0.5) * STEP_PT
                if views >= MOST_VIEWS or not face.intersects(Point(cx, cy).buffer(STEP_PT / 2, cap_style=3)):
                    continue
                views += 1
                clip = fitz.Rect(cx - VIEW_PT / 2, cy - VIEW_PT / 2, cx + VIEW_PT / 2, cy + VIEW_PT / 2) & page.rect
                pix = page.get_pixmap(dpi=300, clip=clip, alpha=False)
                read = ocr_engine(np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n))
                boxes = getattr(read, "boxes", None)
                for text, quad, sure in zip(getattr(read, "txts", None) or (), () if boxes is None else boxes, getattr(read, "scores", None) or ()):
                    name = missing.get(str(text).strip())
                    x, y = (clip[k] + sum(float(q[k]) for q in quad) / len(quad) * 72.0 / 300 for k in (0, 1))
                    whole = min(x - clip.x0, clip.x1 - x, y - clip.y0, clip.y1 - y) > 8.0      # not the end of a longer figure cut by the view
                    if name and float(sure) >= 0.95 and whole and face.contains(Point(x, y)) and not any(abs(x - a) + abs(y - b) < 6.0 for a, b in at.setdefault(name, [])):
                        at[name].append((x, y))
    return [(n, *spots[0]) for n, spots in at.items() if len(spots) == 1]


def outdoor_numbers_read_close_up(page, key: Mapping[str, str], found: Sequence[str], drawings, outer_wall, regions, ocr_engine, *, mm_per_pt: float) -> list[tuple[str, float, float]]:
    """(name, x, y) of outdoor places the sheet's key numbers but nothing read: their numbers, looked for in the spaces drawn against the house.

    A lone figure among deck boards is missed on the whole sheet and read surely in a small view. It counts only when it is read
    surely at one place, and at no other.
    """
    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE, outline_shape

    have = {str(n).upper() for n in found} | {str(n).upper() for r in regions for n in r.get("labels") or ()}
    missing = {k: n for k, n in key.items() if OUTDOOR_SPACE_RE.search(n) and n.upper() not in have}
    house = outline_shape(outer_wall) if missing and ocr_engine is not None else None
    if house is None or house.is_empty:
        return []
    rooms = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions if len(r.get("polygon_pdf_pts") or ()) >= 3]
    free = [f for f in _spaces_against_the_house(drawings, house, mm_per_pt)[0]
            if SMALLEST_M2 <= f.area * mm_per_pt ** 2 / 1e6 <= LARGEST_M2 and all(f.intersection(r).area < 0.5 * min(f.area, r.area) for r in rooms)]
    return numbers_in_small_views(page, free, missing, ocr_engine)


def outdoors_closed_by_drawn_edges(names: Sequence[tuple[str, float, float]], drawings, house: Any, taken: Sequence[Polygon] = (),
                                   *, mm_per_pt: float, printed_m2: Mapping[str, float] = {}, at_inner_face: bool = False) -> list[tuple[str, Polygon]]:
    """(name, shape) for each named place outside the house that drawn lines and the house close in."""
    if house is None or house.is_empty or not names:
        return []
    per = 1.0 / mm_per_pt
    faces, unsure, walls = _spaces_against_the_house(drawings, house, mm_per_pt)
    out = []
    for name, x, y in names:
        at = Point(x, y)
        if house.contains(at) or any(t.contains(at) for t in taken):
            continue
        face = next((f for f in faces if f.contains(at)), None)
        if face is None or any(face is f for _n, f in out):
            continue
        m2 = face.area * mm_per_pt ** 2 / 1e6
        said = printed_m2.get(name)
        if said and abs(m2 - said) > PRINTED_AGREES * said:
            continue                                              # the sheet gives its area, and this is not it
        if not said and any(face.exterior.intersection(ln.buffer(0.5)).length > SHORTEST_EDGE_MM * per / 3.0 for ln in unsure):
            continue                                              # that edge may only be a line in the paving
        touching = face.exterior.intersection(walls.buffer(max(1.0, A_WALL_MM * per if at_inner_face else 0.0))).length / face.exterior.length
        if SMALLEST_M2 <= m2 <= LARGEST_M2 and touching >= ON_THE_HOUSE and sum(face.contains(Point(a, b)) and n != name for n, a, b in names) == 0:
            out.append((name, face))
    return out


_PRINTED_AREA_RE = re.compile(r"(?:AREA\s*[:=]?\s*)?(\d{1,3}(?:\.\d{1,2})?)\s*(?:m²|m2|sq\.?\s?m|m)", re.IGNORECASE)


def outdoors_with_printed_areas(words, regions, outer_wall, *, mm_per_pt: float | None) -> dict[str, Any] | None:
    """Each balcony or deck by the building that no space was read for, with the area printed under its name.

    {names, m2, printed, without}: how many print one and how many do not. A name printed twice in one spot counts once."""
    from pb_residential_room_cells import _lines
    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE, outline_shape

    house = outline_shape(outer_wall) if mm_per_pt else None
    if house is None or house.is_empty:
        return None
    taken = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions if len(r.get("polygon_pdf_pts") or ()) >= 3]
    lines = _lines(words)
    areas = [(float(m.group(1)), x, y) for t, x, y, _h in lines if (m := _PRINTED_AREA_RE.fullmatch(t.strip()))]
    spots: list[tuple[str, float, float, float | None]] = []
    for text, x, y, high in lines:
        name, at = text.strip().upper(), Point(x, y)
        if (not OUTDOOR_SPACE_RE.fullmatch(name) or house.contains(at) or house.distance(at) * mm_per_pt > NAME_REACH_MM or any(t.contains(at) for t in taken)
                or any(abs(x - a) + abs(y - b) < high for _n, a, b, _m in spots)):
            continue
        below = sorted((abs(b - y), m2) for m2, a, b in areas if abs(a - x) <= 2.0 * high and 0.5 * high <= b - y <= 3.5 * high)
        spots.append((name, x, y, below[0][1] if below else None))
    said = [m2 for _n, _x, _y, m2 in spots if m2 and SMALLEST_M2 <= m2 <= LARGEST_M2]
    if not said:
        return None
    return {"names": list(dict.fromkeys(n for n, _x, _y, m2 in spots if m2)), "m2": round(sum(said), 2), "printed": len(said), "without": len(spots) - len(said)}


def _parts(shape) -> list[LineString]:
    return [g for g in getattr(shape, "geoms", [shape]) if g.geom_type == "LineString" and g.length > 0.5]


def with_outdoors_closed_by_drawn_edges(regions: Sequence[Mapping[str, Any]], names, drawings, outer_wall, *, mm_per_pt: float,
                                        printed_m2: Mapping[str, float] = {}) -> list[dict[str, Any]]:
    """The rooms, with each named outdoor place that has none added where drawn edges close it."""
    from pb_residential_wall_envelope import DWELLING_SHADES_BASIS, OUTDOOR_SPACE_RE, outline_shape

    out = [dict(r) for r in regions]
    taken = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in out if len(r.get("polygon_pdf_pts") or ()) >= 3]
    printed = {str(n).upper() for n, v in printed_m2.items() if v}      # an area the sheet prints is used as it stands
    wanted = [(str(t), x, y) for t, x, y in names if OUTDOOR_SPACE_RE.search(str(t)) and str(t).upper() not in printed]
    inner = (outer_wall or {}).get("basis") == DWELLING_SHADES_BASIS          # shading stops at the inner face of the wall
    for name, shape in outdoors_closed_by_drawn_edges(wanted, drawings, outline_shape(outer_wall), taken, mm_per_pt=mm_per_pt, printed_m2=printed_m2, at_inner_face=inner):
        for t in taken:
            if shape.intersects(t):
                shape = shape.difference(t.buffer(0.05))
        shape = max(getattr(shape, "geoms", [shape]), key=lambda g: g.area)
        taken.append(shape)
        out.append({"region_id": f"outlined-outdoor-{len(out) + 1}", "labels": [name], "display_name": name, "role": "named_region",
                    "area_m2": round(shape.area * mm_per_pt ** 2 / 1e6, 3), "polygon_pdf_pts": [[round(a, 3), round(b, 3)] for a, b in shape.exterior.coords],
                    "interior_hole_rings_pdf_pts": [], "holes_pdf_pts": [], "finish_hints": [], "room_basis": "drawn_edges_round_an_open_side"})
    return out
