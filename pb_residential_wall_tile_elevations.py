"""Wall tile areas measured from the tiled shapes on the internal elevations.

A drafter shows wall tiles as one closed shape filled with the tile's own grid, on an elevation
that has a title and a printed scale. The area of that shape, less anything cut out of it, is the
tiled area of that wall. Nothing is taken from a note such as "full height tiles to shower": that
says how high one tile runs, not which walls carry it.

A shape counts only when its tile lines run to its own top edge right across it. The wall behind
it also has those lines inside it, but they stop at the top of the tiles.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

import fitz
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

_SCALE = re.compile(r"(?:^|\s)1\s*:\s*(\d{2,3})\s*$")
_TILE_HEIGHT = re.compile(r"^\s*(\d{1,2},\d{3}|\d{3,4})\s*(?:MM)?\s*(?:HIGH\s+)?TILES?\s*$", re.I)
_TILES = re.compile(r"\bTIL(?:E|ES|ED|ING)\b", re.I)
_NOT_WALL = re.compile(r"\b(?:PLAN|SECTION|DETAIL|ROOF)\b", re.I)
_MIN_GRID_MM, _MAX_GRID_MM = 60.0, 1300.0
_FLOOR_FINISH_MM = 25.0


def _lines(page: fitz.Page) -> list[tuple[str, list[float]]]:
    out = []
    for block in page.get_text("dict").get("blocks", ()):
        for line in block.get("lines", ()):
            text = "".join(s["text"] for s in line["spans"]).strip()
            if text:
                out.append((text, list(line["bbox"])))
    return out


def elevation_titles(lines: Iterable[tuple[str, list[float]]]) -> list[dict[str, Any]]:
    """Drawing titles that carry their own printed scale right underneath."""
    rows = list(lines)
    titles = []
    for text, b in rows:
        scale = _SCALE.search(text)
        if not scale:
            continue
        above = [(t, q) for t, q in rows if not _SCALE.search(t) and re.search(r"[A-Za-z]{2}", t)
                 and -4.0 <= b[1] - q[3] <= 12.0 and q[0] - 25.0 <= b[0] <= q[2] and q[3] - q[1] >= 0.95 * (b[3] - b[1])]
        if above:
            name, box = min(above, key=lambda x: (abs(b[1] - x[1][3]), abs(b[0] - x[1][0])))
            titles.append({"title": name, "scale": int(scale.group(1)), "bbox": box})
    return titles


def room_of_title(title: str) -> str:
    """BATHROOM C, LAUNDRY ELEVATION 2 -> BATHROOM, LAUNDRY."""
    text = re.sub(r"\bELEV(?:ATION)?S?\b.*$", "", title, flags=re.I).strip()
    return (re.sub(r"\s+(?:[A-Z]|\d{1,2})$", "", text).strip(" -:") or title).upper()


def _outline(items) -> Any:
    """The filled area of one drawn path: its outer ring less the rings cut out of it (a window)."""
    rings: list[list[Any]] = []
    for _, a, b in (i[:3] for i in items):
        if rings and abs(rings[-1][-1] - a) < 0.05:
            rings[-1].append(b)
        else:
            rings.append([a, b])
    faces = [f for f in (Polygon(r).buffer(0) for r in rings if len(r) >= 4) if f.area > 0.5]
    if not faces:
        return None
    area = faces[0]
    for face in faces[1:]:
        area = area.symmetric_difference(face)
    return area


def _grid_and_shapes(page: fitz.Page):
    upright: list[tuple[float, float, float]] = []
    shapes: list[Polygon] = []
    for g in page.get_drawings():
        colour, fill = g.get("color"), g.get("fill")
        if colour and max(colour) - min(colour) < 0.04 and 0.3 <= colour[0] <= 0.92:
            for item in g["items"]:
                if item[0] == "l" and abs(item[1].x - item[2].x) < 0.1 and abs(item[1].y - item[2].y) > 2.0:
                    upright.append((item[1].x, min(item[1].y, item[2].y), max(item[1].y, item[2].y)))
        r = g["rect"]
        if fill and min(fill) >= 0.75 and r.width > 8.0 and r.height > 4.0:
            if any(i[0] == "re" for i in g["items"]):
                shapes.extend(Polygon([i[1].tl, i[1].tr, i[1].br, i[1].bl]) for i in g["items"] if i[0] == "re")
            elif all(i[0] == "l" for i in g["items"]) and 4 <= len(g["items"]) <= 400:
                shape = _outline(g["items"])
                if shape is not None:
                    shapes.append(shape)
    return upright, shapes


def _is_tiled(shape, upright, mm_per_pt: float, printed: Iterable[int] = ()) -> bool:
    x0, y0, x1, y1 = shape.bounds
    by_x: dict[float, list[tuple[float, float]]] = {}
    for x, a, b in upright:
        if x0 + 0.6 < x < x1 - 0.6 and b > y0 - 0.6 and a < y1 + 0.6:
            by_x.setdefault(round(x, 1), []).append((a, b))
    inside = {}
    for x, runs in by_x.items():
        chord = shape.intersection(LineString([(x, y0 - 1), (x, y1 + 1)]))
        if chord.is_empty or chord.length < 2.0:
            continue
        on = [(max(a, chord.bounds[1]), min(b, chord.bounds[3])) for a, b in runs if min(b, chord.bounds[3]) - max(a, chord.bounds[1]) > 1.0]
        if on:
            inside[x] = (abs(min(a for a, _ in on) - chord.bounds[1]) < 0.8, chord)
    if not inside or not all(full for full, _ in inside.values()):
        return False
    if len(inside) == 1:  # a short strip: one joint is enough only at a printed tile height
        tall = (y1 - y0) * mm_per_pt
        return any(-5 <= p - tall <= _FLOOR_FINISH_MM for p in printed) and (x1 - x0) * mm_per_pt <= 2 * _MAX_GRID_MM
    xs = sorted(inside)
    gaps = [(b - a) * mm_per_pt for a, b in zip(xs, xs[1:]) if b - a > 0.5]
    if not gaps or not all(g >= _MIN_GRID_MM for g in gaps):
        return False
    tile = sorted(gaps)[len(gaps) // 2]
    return tile <= _MAX_GRID_MM and max(gaps) <= 2.2 * tile and (xs[0] - x0) * mm_per_pt <= 1.3 * tile and (x1 - xs[-1]) * mm_per_pt <= 1.3 * tile


SHOWER_MEMBRANE_MM = 1800.0


def _shower_width_mm(shapes, mm_per_pt: float) -> float:
    """Width of tile standing at 1.8 m above the floor the tiles start from, windows included: the shower's walls."""
    floor = max(s.bounds[3] for s in shapes)
    level = floor - (SHOWER_MEMBRANE_MM - _FLOOR_FINISH_MM) / mm_per_pt
    whole = [Polygon(p.exterior) for s in shapes for p in getattr(s, "geoms", [s])]
    spans = unary_union(whole).intersection(LineString([(-1e5, level), (1e5, level)]))
    return round(spans.length * mm_per_pt)


def measure_tiled_elevations(doc: fitz.Document) -> dict[str, Any]:
    walls: list[dict[str, Any]] = []
    for page in doc:
        if page.rotation:
            continue
        lines = _lines(page)
        if not any(_TILES.search(t) for t, _ in lines):
            continue
        titles = elevation_titles(lines)
        if not any(not _NOT_WALL.search(t["title"]) for t in titles):
            continue
        printed = sorted({int(m.group(1).replace(",", "")) for t, _ in lines if (m := _TILE_HEIGHT.match(t))})
        upright, shapes = _grid_and_shapes(page)
        per_title: dict[int, list] = {}
        for shape in shapes:
            if shape.is_empty or not shape.area:
                continue
            x0, _, x1, y1 = shape.bounds
            middle = (x0 + x1) / 2
            # titles stand under their drawing and start at its left: the first row below, the last title begun by then
            below = [(i, t) for i, t in enumerate(titles) if -1.0 < t["bbox"][1] - y1 < 170.0 and 0.0 <= middle - t["bbox"][0] <= 0.27 * page.rect.width]
            if not below:
                continue
            row = min(t["bbox"][1] for _, t in below)
            i, t = max((q for q in below if q[1]["bbox"][1] < row + 15.0), key=lambda q: q[1]["bbox"][0])
            if _NOT_WALL.search(t["title"]):
                continue
            mm = t["scale"] * 25.4 / 72.0
            if _is_tiled(shape, upright, mm, printed):
                per_title.setdefault(i, []).append(shape)
        for i, found in sorted(per_title.items()):
            t = titles[i]
            mm = t["scale"] * 25.4 / 72.0
            tiled = unary_union([s.buffer(0) for s in found])
            heights = sorted({round((s.bounds[3] - s.bounds[1]) * mm) for s in found})
            agree = [h for h in heights if any(-5 <= p - h <= _FLOOR_FINISH_MM for p in printed)]
            walls.append({"page_index": page.number, "title": t["title"], "room": room_of_title(t["title"]), "scale": f"1:{t['scale']}",
                          "tiled_area_m2": round(tiled.area * (mm / 1000.0) ** 2, 4), "drawn_heights_mm": heights,
                          "shower_wall_width_mm": _shower_width_mm(found, mm),
                          "heights_matching_printed_mm": agree, "bbox_pdf_pts": [round(v, 2) for v in tiled.bounds]})
    checked = {w["page_index"] for w in walls if w["heights_matching_printed_mm"]}
    rooms: dict[str, float] = {}
    for w in walls:
        w["scale_confirmed_by_printed_tile_height"] = w["page_index"] in checked
        rooms[w["room"]] = round(rooms.get(w["room"], 0.0) + w["tiled_area_m2"], 4)
    return {"walls": walls, "by_room_m2": rooms, "total_m2": round(sum(rooms.values()), 4)}


def wet_area_total(result: Mapping[str, Any]) -> float:
    """Tiles on every drawn wall except a kitchen's splashback, which stands on a dry wall."""
    return round(sum(v for k, v in (result.get("by_room_m2") or {}).items() if not re.search(r"\bKIT|PANTRY|BUTLER", k)), 4)
