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
from pb_page_lettering import page_lettering

_SCALE = re.compile(r"(?:^|\s)1\s*:\s*(\d{2,3})\s*$")
_TILE_HEIGHT = re.compile(r"^\s*(\d{1,2},\d{3}|\d{3,4})\s*(?:MM)?\s*(?:HIGH\s+)?TILES?\s*$", re.I)
_TILES = re.compile(r"\bTIL(?:E|ES|ED|ING)\b", re.I)
_NOT_WALL = re.compile(r"\b(?:PLAN|SECTION|DETAIL|ROOF)\b", re.I)
_MIN_GRID_MM, _MAX_GRID_MM = 60.0, 1300.0
_FLOOR_FINISH_MM = 25.0


def _lines(page: fitz.Page) -> list[tuple[str, list[float]]]:
    out = []
    for block in page_lettering(page).get("blocks", ()):
        for line in block.get("lines", ()):
            text = "".join(s["text"] for s in line["spans"]).strip()
            if text:
                out.append((text, list(line["bbox"])))
    return out


def _as_shown(page: fitz.Page) -> list[tuple[str, list[float]]]:
    """The lines of text where a sheet stored on its side shows them."""
    return [(t, list((fitz.Rect(b) * page.rotation_matrix).normalize())) for t, b in _lines(page)] if page.rotation else _lines(page)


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


_COURSE_MM = (60.0, 700.0)
_BRIDGED_MM = 500.0              # a pan or a screen's frame stands in front of the tiles; a window or a vanity is wider
_SKIRTING_MM = 250.0
_FOOT_TO_TITLE_PT = 45.0         # an elevation stands on its title; the tiles of a plan further up the sheet do not
_WET_ROOM = re.compile(r"\b(?:BATH(?:ROOM)?|ENS(?:UITE)?|POWDER|PDR|WC|TOILET|SHOWER|LAUNDRY|L['\u2019]?DRY)\b", re.I)


def wet_room_kind(name: str) -> str | None:
    """BATH 1, BATHROOM -> BATH; ENS., ENSUITE -> ENS."""
    m = _WET_ROOM.search(name or "")
    if not m:
        return None
    word = m.group(0).upper()
    return next((k for k, starts in (("BATH", "BATH"), ("ENS", "ENS"), ("LAUNDRY", "L"), ("WC", "WC"), ("WC", "TOILET"), ("POWDER", "P")) if word.startswith(starts)), word)


def _joints(page: fitz.Page) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]]:
    """The grey level and upright lines tiles are drawn with: (where, from, to)."""
    level, upright = [], []
    shown = page.rotation_matrix
    for g in page.get_drawings():
        colour = g.get("color")
        if not colour or max(colour) - min(colour) >= 0.04 or not 0.3 <= colour[0] <= 0.92:
            continue
        for item in g["items"]:
            if item[0] != "l":
                continue
            a, b = (item[1] * shown, item[2] * shown) if page.rotation else (item[1], item[2])
            if abs(a.y - b.y) < 0.1 and abs(a.x - b.x) > 2.0:
                level.append((a.y, min(a.x, b.x), max(a.x, b.x)))
            elif abs(a.x - b.x) < 0.1 and abs(a.y - b.y) > 2.0:
                upright.append((a.x, min(a.y, b.y), max(a.y, b.y)))
    return level, upright


def _joined(spans, gap: float) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def _less(spans, taken) -> list[tuple[float, float]]:
    for a, b in taken:
        spans = [q for c, d in spans for q in ((c, min(d, a)), (max(c, b), d)) if q[1] - q[0] > 0.5]
    return spans


def tiled_by_its_joints(level, upright, mm_per_pt: float) -> list[Polygon]:
    """The tiled part of one elevation where only the joints are drawn: each course lies between two level joints, with upright joints in it.

    One course at the floor is a tile skirting, which is listed on its own."""
    pt = 1.0 / mm_per_pt
    rows: dict[float, list[tuple[float, float]]] = {}
    for y, a, b in level:
        rows.setdefault(next((k for k in rows if abs(k - y) <= 0.3), y), []).append((a, b))
    ys = sorted(rows)
    standing: dict[float, list[tuple[float, float]]] = {}
    for x, u, v in upright:                                    # a joint drawn in two pieces that meet inside a course is one joint
        standing.setdefault(round(x, 1), []).append((u, v))
    upright = [(x, u, v) for x, runs in standing.items() for u, v in _joined(runs, 0.3)]
    boxes = []
    for i, y in enumerate(ys):
        top = _joined(rows[y], _BRIDGED_MM * pt)
        for y2 in ys[i + 1:]:
            if not top or (y2 - y) * mm_per_pt > _COURSE_MM[1]:
                break
            if (y2 - y) * mm_per_pt < _COURSE_MM[0]:
                continue
            foot = _joined(rows[y2], _BRIDGED_MM * pt)
            both = [(max(a, c), min(b, d)) for a, b in top for c, d in foot if min(b, d) - max(a, c) >= 100.0 * pt]
            for a, b in both:
                if any(a - 0.5 <= x <= b + 0.5 and min(v, y2) - max(u, y) >= 0.5 * (y2 - y) for x, u, v in upright):
                    boxes.append(Polygon([(a, y), (b, y), (b, y2), (a, y2)]))
            top = _less(top, both)                          # the next joint down closes the course where it runs, and only there
    whole = unary_union(boxes) if boxes else None
    return [g for g in getattr(whole, "geoms", [whole] if whole is not None else []) if (g.bounds[3] - g.bounds[1]) * mm_per_pt > _SKIRTING_MM]


_INSIDE_WALLS_SHEET = re.compile(r"^\s*INT(?:ERNAL|ERIOR|\.)?\s+ELEVATIONS?\b", re.I)
_ONE_WALL = re.compile(r"^(?P<room>.*\S)\s+[A-H]$")


def _lettered_views(page: fitz.Page, titles) -> list[dict[str, Any]]:
    """The walls of a sheet of internal elevations that names each view by its room and a letter: ENS A, ENS B."""
    views = [t for t in titles if (m := _ONE_WALL.match(t["title"].strip())) and wet_room_kind(m.group("room")) and not _NOT_WALL.search(t["title"])]
    out: list[dict[str, Any]] = []
    if not views:
        return out
    level, upright = _joints(page)
    middle = lambda b: (b[0] + b[2]) / 2.0
    for row in sorted({round(t["bbox"][1] / 15.0) for t in views}):
        of = [t for t in titles if abs(t["bbox"][1] - 15.0 * row) <= 15.0]
        foot, top = min(t["bbox"][1] for t in of), max((t["bbox"][3] for t in titles if t["bbox"][3] < min(q["bbox"][1] for q in of) - 20.0), default=0.0)
        if len({t["scale"] for t in of}) != 1:
            continue
        mm = of[0]["scale"] * 25.4 / 72.0
        found = tiled_by_its_joints([q for q in level if top < q[0] < foot], [q for q in upright if top < q[1] and q[2] < foot], mm)
        if not found or foot - max(f.bounds[3] for f in found) > _FOOT_TO_TITLE_PT:
            continue                                                     # tiles over a bath stop short of the floor the row stands on
        by_view: dict[int, list[Any]] = {}
        for f in found:                                                  # each view stands over its own title
            k = min(range(len(of)), key=lambda k: abs(middle(of[k]["bbox"]) - middle(f.bounds)))
            by_view.setdefault(k, []).append(f)
        for k, shapes in sorted(by_view.items()):
            t = of[k]
            if not any(t is v for v in views):
                continue
            area = unary_union(shapes)
            out.append({"page_index": page.number, "title": t["title"], "room": _ONE_WALL.match(t["title"].strip()).group("room").upper(), "scale": f"1:{t['scale']}",
                        "tiled_area_m2": round(area.area * (mm / 1000.0) ** 2, 4), "bbox_pdf_pts": [round(v, 2) for v in area.bounds]})
    return out


def measure_tile_joints(doc: fitz.Document) -> dict[str, Any]:
    """Wall tiles on elevations that draw the joints and give the tiles no shape of their own."""
    walls: list[dict[str, Any]] = []
    for page in doc:
        lines = _as_shown(page)
        titles = elevation_titles(lines) if any(_TILES.search(t) for t, _ in lines) else []
        if titles and any(_INSIDE_WALLS_SHEET.search(t) for t, _ in lines):
            walls += _lettered_views(page, titles)
        if page.rotation or not any(not _NOT_WALL.search(t["title"]) and re.search(r"\bELEV", t["title"], re.I) for t in titles):
            continue
        level, upright = _joints(page)
        for i, t in enumerate(titles):
            if _NOT_WALL.search(t["title"]) or not re.search(r"\bELEV", t["title"], re.I) or not wet_room_kind(t["title"]):
                continue
            # the drawing over this title: up to the titles above it, and across to the next title's drawing
            top = max([q["bbox"][3] for q in titles if q["bbox"][3] < t["bbox"][1] - 20.0 and abs(q["bbox"][0] - t["bbox"][0]) < 0.2 * page.rect.width], default=0.0)
            beside = [q["bbox"][0] for q in titles if abs(q["bbox"][1] - t["bbox"][1]) < 15.0 and q["bbox"][0] > t["bbox"][0] + 5.0]
            x0, x1 = t["bbox"][0] - 45.0, min([b - 45.0 for b in beside], default=page.rect.width)
            inside = lambda a, b: x0 <= a and b <= x1
            mm = t["scale"] * 25.4 / 72.0
            found = tiled_by_its_joints([q for q in level if top < q[0] < t["bbox"][1] and inside(q[1], q[2])],
                                        [q for q in upright if top < q[1] and q[2] < t["bbox"][1] and inside(q[0], q[0])], mm)
            if found and t["bbox"][1] - max(f.bounds[3] for f in found) <= _FOOT_TO_TITLE_PT:
                area = unary_union(found)
                name = re.sub(r"^.*\bELEV(?:ATION)?S?\b\.?\s*(?:[A-Z]\b|\d+)?\s*[-:]*\s*", "", t["title"], flags=re.I)
                walls.append({"page_index": page.number, "title": t["title"], "room": (name or room_of_title(t["title"])).strip().upper(), "scale": f"1:{t['scale']}",
                              "tiled_area_m2": round(area.area * (mm / 1000.0) ** 2, 4), "bbox_pdf_pts": [round(v, 2) for v in area.bounds]})
    rooms: dict[str, float] = {}
    for w in walls:
        rooms[w["room"]] = round(rooms.get(w["room"], 0.0) + w["tiled_area_m2"], 4)
    return {"walls": walls, "by_room_m2": rooms, "total_m2": round(sum(rooms.values()), 4)}


def tiles_to_each_room(result: Mapping[str, Any], rooms: Iterable[Mapping[str, Any]]) -> tuple[float, list[str]]:
    """(tiles on the walls of the rooms the elevations draw, the bathrooms and ensuites none of them shows)."""
    drawn: dict[str, float] = {}
    for name, area in (result.get("by_room_m2") or {}).items():
        kind = wet_room_kind(name)
        drawn[kind] = drawn.get(kind, 0.0) + area
    total, missing, seen = 0.0, [], {}
    for r in rooms:
        kind = wet_room_kind(str(r.get("display_name") or ""))
        if kind:
            seen.setdefault(kind, []).append(r)
    for kind, of in seen.items():
        if kind in drawn and len(of) == 1:
            total += min(drawn[kind], float(of[0].get("net_wall_area_m2") or 0.0))
        elif kind in ("BATH", "ENS"):                      # not drawn, or drawn once for two rooms of the name
            missing += [str(r.get("display_name")) for r in of]
    return round(total, 4), missing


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
