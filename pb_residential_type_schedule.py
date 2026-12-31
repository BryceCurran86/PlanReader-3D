"""Opening heights from a schedule of types: a mark, a storey and a size, with a picture of each type.

The plan prints no mark beside its openings, so the type is known by what both sheets draw: the arrows of the leaves that slide, and
for the rest the width printed for that storey. An opening that could be two types of different heights is left without one.
"""
from __future__ import annotations

import re
from math import hypot
from typing import Any, Mapping, Optional, Sequence

SHAFT_MM = (90.0, 420.0)
HEAD_SHARE = (0.1, 0.7)              # a barb against its shaft
BESIDE_MM = 450.0                    # an arrow stands this near the leaf it speaks for
WIDTH_AGREES_MM = 12.0
FACE_MM = 6.0                        # a line this near the wall's face is drawn on it
_VARIES = re.compile(r"^<?varies>?$", re.IGNORECASE)
_HEADS = {"mark": ("type mark", "type", "mark"), "level": ("level",), "width": ("width",), "height": ("height",), "sill": ("sill height", "sill")}

Point = tuple[float, float]


def arrows(drawings: Sequence[Mapping[str, Any]], mm_per_pt: float) -> list[tuple[Point, Point]]:
    """Each small arrow as (tail, point): a shaft with two short barbs meeting on one end of it."""
    from collections import defaultdict

    lines = [((it[1].x, it[1].y), (it[2].x, it[2].y)) for d in drawings if d.get("color") is not None for it in d.get("items") or () if it[0] == "l"]
    at: dict[tuple[int, int], list[tuple[Point, Point]]] = defaultdict(list)
    cell = lambda p: (round(p[0] * 2), round(p[1] * 2))
    short = [(a, b) for a, b in lines if 0.2 < hypot(b[0] - a[0], b[1] - a[1]) * mm_per_pt / 1.0 <= SHAFT_MM[1] * HEAD_SHARE[1]]
    for a, b in short:
        at[cell(a)].append((a, b))
        at[cell(b)].append((b, a))
    out: dict[tuple[int, ...], tuple[Point, Point]] = {}
    for a, b in lines:
        n = hypot(b[0] - a[0], b[1] - a[1])
        if not SHAFT_MM[0] <= n * mm_per_pt <= SHAFT_MM[1]:
            continue
        for tail, tip in ((a, b), (b, a)):
            u = ((tail[0] - tip[0]) / n, (tail[1] - tip[1]) / n)
            sides = set()
            cx, cy = cell(tip)
            for i in (-1, 0, 1):
                for j in (-1, 0, 1):
                    for p, q in at.get((cx + i, cy + j), ()):
                        m = hypot(q[0] - p[0], q[1] - p[1])
                        if hypot(p[0] - tip[0], p[1] - tip[1]) > 0.15 or not HEAD_SHARE[0] * n <= m <= HEAD_SHARE[1] * n:
                            continue
                        along = ((q[0] - p[0]) * u[0] + (q[1] - p[1]) * u[1]) / m
                        across = ((q[0] - p[0]) * u[1] - (q[1] - p[1]) * u[0]) / m
                        if 0.5 <= along <= 0.95:
                            sides.add(across > 0)
            if len(sides) == 2:
                out[tuple(round(v) for v in (*tail, *tip))] = (tail, tip)
    return list(out.values())


def _slides(found: Sequence[tuple[Point, Point]], axis: Point) -> str:
    """The way each leaf slides, along the wall and the same read from either face: ``>``, ``>>`` or ``<>``."""
    ways = [(t[0] - s[0]) * axis[0] + (t[1] - s[1]) * axis[1] > 0 for s, t in
            sorted(found, key=lambda a: a[0][0] * axis[0] + a[0][1] * axis[1])]
    text = "".join(">" if w else "<" for w in ways)
    back = "".join("<" if c == ">" else ">" for c in reversed(text))
    return min(text, back)


def read_type_table(words: Sequence[Sequence[Any]]) -> list[dict[str, Any]]:
    """Rows of ``{mark, storeys, width_mm, height_mm, sill_mm}``; a size that varies is None."""
    from pb_residential_storey_footprints import storey_span

    rows = sorted(({"t": str(w[4]), "x0": float(w[0]), "x1": float(w[2]), "y": (float(w[1]) + float(w[3])) / 2, "h": float(w[3]) - float(w[1])} for w in words), key=lambda w: (w["y"], w["x0"]))
    out: list[dict[str, Any]] = []
    for head in (w for w in rows if w["t"].lower() == "level"):
        line = [w for w in rows if abs(w["y"] - head["y"]) <= 0.5 * head["h"]]
        cells: list[dict[str, Any]] = []
        for w in sorted(line, key=lambda w: w["x0"]):
            if cells and w["x0"] - cells[-1]["x1"] <= 0.7 * w["h"]:
                cells[-1] = {**cells[-1], "t": cells[-1]["t"] + " " + w["t"], "x1": w["x1"]}
            else:
                cells.append(dict(w))
        k = next(i for i, c in enumerate(cells) if c["x0"] <= head["x0"] <= c["x1"])
        cols = {}
        for i in range(max(0, k - 1), min(len(cells), k + 4)):
            for name, says in _HEADS.items():
                if cells[i]["t"].lower() in says and name not in cols:
                    cols[name] = (cells[i]["x0"] + cells[i]["x1"]) / 2
        if not {"mark", "level", "width", "height"} <= set(cols):
            continue
        pitch = (cols["height"] - cols["width"]) or 1.0
        left, right = cols["mark"] - 0.75 * pitch, max(cols.values()) + 0.6 * pitch
        names, xs = zip(*sorted(cols.items(), key=lambda c: c[1]))
        edges = [left, *((a + b) / 2 for a, b in zip(xs, xs[1:])), right]
        last, below = head["y"], [w for w in rows if w["y"] > head["y"] + 0.6 * head["h"] and left <= (w["x0"] + w["x1"]) / 2 <= right]
        while below:
            y = below[0]["y"]
            if y - last > 6.0 * head["h"]:
                break
            here = [w for w in below if abs(w["y"] - y) <= 0.5 * head["h"]]
            below = [w for w in below if w not in here]
            last = y
            if {"level", "width"} <= {w["t"].lower() for w in here}:
                break
            got = {n: " ".join(w["t"] for w in sorted(here, key=lambda w: w["x0"]) if a <= (w["x0"] + w["x1"]) / 2 < b) for n, a, b in zip(names, edges, edges[1:])}
            span = storey_span(got["level"]) if got.get("level") else None
            size = {n: float(got[n]) if re.fullmatch(r"\d{1,5}", got.get(n, "")) else None for n in ("width", "height", "sill")}
            if got.get("mark") and span and all(size[n] or _VARIES.match(got[n]) for n in ("width", "height")):
                out.append({"mark": got["mark"], "storeys": span, "width_mm": size["width"], "height_mm": size["height"], "sill_mm": size["sill"]})
    return out


def types_pictured(words: Sequence[Sequence[Any]], found: Sequence[tuple[Point, Point]]) -> dict[str, str]:
    """How the leaves of each type slide in its picture, which stands over its name; "" when none does."""
    named: dict[str, tuple[float, float]] = {}
    for v in words:                                        # every picture on the sheet, so one beside another ends where the next begins
        if str(v[4]).upper().rstrip(":") == "TYPE":
            after = [w for w in words if abs(v[1] - w[1]) < 1.0 and 0 <= w[0] - v[2] < 1.5 * (v[3] - v[1])]
            if after:
                named[str(min(after, key=lambda w: w[0])[4])] = (float(v[0]) - 5.0 * (v[3] - v[1]), float(v[1]))
    out = {}
    for mark, (x, y) in named.items():
        right = min((q[0] for m, q in named.items() if m != mark and abs(q[1] - y) < 5.0 and q[0] > x + 1.0), default=float("inf"))
        above = max((q[1] for m, q in named.items() if q[1] < y - 5.0), default=float("-inf"))
        out[mark] = _slides([a for a in found if x <= a[0][0] < right and above < a[0][1] < y and abs(a[0][1] - a[1][1]) < 0.2 * abs(a[0][0] - a[1][0])], (1.0, 0.0))
    return out


def face_pens(openings: Sequence[Mapping[str, Any]], drawings: Sequence[Mapping[str, Any]], mm_per_pt: float) -> dict[str, float]:
    """The lightest pen drawn from jamb to jamb along the faces of the wall each opening stands in; openings with neither face drawn are left out."""
    lines = [(float(d.get("width") or 0.0), it[1], it[2]) for d in drawings if d.get("color") is not None for it in d.get("items") or ()
             if it[0] == "l" and hypot(it[2].x - it[1].x, it[2].y - it[1].y) * mm_per_pt >= 500.0]
    out = {}
    for o in openings:
        if not o.get("bounds_pdf_pts") or not o.get("wall_thickness_mm"):
            continue
        s, e = _ends(o)
        n = hypot(e[0] - s[0], e[1] - s[1])
        if n <= 0:
            continue
        u, half = ((e[0] - s[0]) / n, (e[1] - s[1]) / n), float(o["wall_thickness_mm"]) / 2
        faces: dict[bool, float] = {}
        for pen, a, b in lines:
            if min(hypot(a.x - s[0], a.y - s[1]), hypot(b.x - s[0], b.y - s[1])) > 2 * n:
                continue
            off = [((v.x - s[0]) * u[1] - (v.y - s[1]) * u[0]) * mm_per_pt for v in (a, b)]
            along = sorted((v.x - s[0]) * u[0] + (v.y - s[1]) * u[1] for v in (a, b))
            if abs(off[0] - off[1]) < 6.0 and abs(abs(off[0]) - half) <= FACE_MM and along[0] <= 0.15 * n and along[1] >= 0.85 * n:
                faces[off[0] > 0] = max(faces.get(off[0] > 0, 0.0), pen)
        if faces:
            out[str(o["opening_id"])] = min(faces.values())
    return out


def _the_two_pens(known: Sequence[tuple[float, bool]]) -> Optional[tuple[float, float]]:
    """(heaviest pen over a sill, lightest pen at the floor), only where the openings already known show two that never mix."""
    sill, floor = [pen for pen, down in known if not down], [pen for pen, down in known if down]
    if len(sill) < 2 or len(floor) < 2 or max(sill) * 1.3 > min(floor):
        return None
    return max(sill), min(floor)


def _fits(openings: Sequence[Mapping[str, Any]], storey: Optional[tuple[float, float]], table: Sequence[Mapping[str, Any]], pictured: Mapping[str, str],
          found: Sequence[tuple[Point, Point]], mm_per_pt: float) -> dict[str, tuple[str, list[Mapping[str, Any]]]]:
    """``{opening_id: (how its leaves slide, the rows it could be)}`` for the glass on one storey."""
    if storey is None or not table or not pictured:
        return {}
    rows = [r for r in table if r["storeys"][0] <= storey[0] <= r["storeys"][1]]            # a typical floor is read as the lowest one it stands for
    glass = [o for o in openings if str(o.get("opening_category")) in ("window", "sliding_door", "stacker", "glazed_sliding_door", "sidelight") and o.get("bounds_pdf_pts")]
    near = BESIDE_MM / mm_per_pt
    beside: dict[str, list[tuple[Point, Point]]] = {}
    for a in found:
        mid = ((a[0][0] + a[1][0]) / 2, (a[0][1] + a[1][1]) / 2)
        way = (a[1][0] - a[0][0], a[1][1] - a[0][1])
        best = None
        for o in glass:
            s, e = _ends(o)
            n = hypot(e[0] - s[0], e[1] - s[1]) or 1.0
            u = ((e[0] - s[0]) / n, (e[1] - s[1]) / n)
            t, off = (mid[0] - s[0]) * u[0] + (mid[1] - s[1]) * u[1], abs((mid[0] - s[0]) * u[1] - (mid[1] - s[1]) * u[0])
            if 0 <= t <= n and off <= near and abs(way[0] * u[1] - way[1] * u[0]) <= 0.1 * hypot(*way) and (best is None or off < best[0]):
                best = (off, o)
        if best:
            beside.setdefault(str(best[1]["opening_id"]), []).append(a)
    fits: dict[str, tuple[str, list[Mapping[str, Any]]]] = {}
    for o in glass:
        wide = float(o.get("gap_width_mm") or o.get("measured_opening_width_mm") or 0.0)
        s, e = _ends(o)
        slides = _slides(beside.get(str(o["opening_id"]), []), (e[0] - s[0], e[1] - s[1]))
        same = [r for r in rows if pictured.get(r["mark"]) == slides]
        exact = [r for r in same if r["width_mm"] and abs(r["width_mm"] - wide) <= WIDTH_AGREES_MM]
        # glass that slides can be any type drawn that way; the rest goes by its printed width
        fits[str(o["opening_id"])] = (slides, exact + [r for r in same if r["width_mm"] is None] if slides else exact)
    return fits


def _sure(fits: Mapping[str, tuple[str, Sequence[Mapping[str, Any]]]]) -> dict[str, bool]:
    """The openings whose every possible type stands on a sill (False), or on the floor (True)."""
    sure = {}
    for oid, (_slide, may_be) in fits.items():
        sills = {None if r["sill_mm"] is None else r["sill_mm"] > 0 for r in may_be}
        if len(sills) == 1 and None not in sills:
            sure[oid] = not sills.pop()
    return sure


def heights_by_type(plans: Sequence[Mapping[str, Any]], table: Sequence[Mapping[str, Any]], pictured: Mapping[str, str]) -> dict[tuple[Any, str], dict[str, Any]]:
    """``{(page, opening_id): {height_mm, sill_mm, marks}}`` for the glass whose type can only have one height on its storey.

    Each plan is ``{page_index, openings, storey, drawings, mm_per_pt}``. A draughter who cuts a floor-length opening with a heavy pen and draws a
    sill with a light one does so on every floor, so the two pens are learned from all the plans together."""
    read = []
    for p in plans:
        fits = _fits(p["openings"], p["storey"], table, pictured, arrows(p["drawings"], p["mm_per_pt"]), p["mm_per_pt"])
        if fits:
            read.append((p, fits, face_pens([o for o in p["openings"] if str(o.get("opening_id")) in fits], p["drawings"], p["mm_per_pt"])))
    two = _the_two_pens([(pens[k], down) for _p, fits, pens in read for k, down in _sure(fits).items()
                          if k in pens and (fits[k][0] or not down)])                  # a hinged door's threshold is drawn like a sill
    out = {}
    for p, fits, pens in read:
        for oid, (slides, may_be) in fits.items():
            pen = pens.get(oid)
            if two and pen is not None and (pen <= two[0] + 0.02 or pen >= two[1] - 0.02):      # the pen across it says whether it stands on a sill
                may_be = [r for r in may_be if r["sill_mm"] is None or (r["sill_mm"] == 0) == (pen >= two[1] - 0.02)] or may_be
            heights = {r["height_mm"] for r in may_be}
            if len(heights) != 1 or None in heights:
                continue
            out[(p["page_index"], oid)] = {"height_mm": heights.pop(), "sill_mm": may_be[0]["sill_mm"] if len({r["sill_mm"] for r in may_be}) == 1 else None,
                                           "marks": sorted({r["mark"] for r in may_be}), "slides": slides}
    return out


def heights_from_type_schedules(doc: Any, sheets: Sequence[Mapping[str, Any]], reports: Sequence[Mapping[str, Any]]) -> dict[tuple[int, str], dict[str, Any]]:
    """Every height the set's schedules of types settle, as the height reader records them."""
    from pb_residential_storey_footprints import sheet_storey_title, storey_span
    from pb_shared_native_vector_inventory import shared_native_drawings, shared_native_words

    out: dict[tuple[int, str], dict[str, Any]] = {}
    plans: list[dict[str, Any]] = []
    for s in sheets:
        i = int(s["page_index"])
        words = shared_native_words(doc[i])
        if s.get("classification") == "floor_plan" or doc[i].rotation or not {"level", "width", "height"} <= {str(w[4]).lower() for w in words}:
            continue
        table = read_type_table(words)
        if len(table) < 3:
            continue
        # the pictures are drawn at a scale of their own, near the plans': an arrow is told by its shape
        pictured = types_pictured(words, arrows(shared_native_drawings(doc[i]), min(float(r["mm_per_pt"]) for r in reports)))
        if not any(r["mark"] in pictured for r in table):
            continue
        if not plans:
            for r in reports:
                k = int(r["page_index"])
                title = sheet_storey_title([" ".join(line.split()) for line in (doc[k].get_text() or "").splitlines()])
                plans.append({"page_index": k, "openings": r["openings"], "storey": storey_span(title) if title else None,
                              "drawings": shared_native_drawings(doc[k]), "mm_per_pt": float(r["mm_per_pt"])})
        for key, row in heights_by_type(plans, table, pictured).items():
            out.setdefault(key, {"height_mm": row["height_mm"], "sill_mm": row["sill_mm"], "height_source": "schedule_of_types",
                                 "schedule_tag": " or ".join(row["marks"]), "height_page_index": i})
    return out


def _ends(o: Mapping[str, Any]) -> tuple[Point, Point]:
    line = o.get("centre_line_pdf_pts") or o.get("wall_line_pdf_pts")
    if line and len(line) == 2:
        return tuple(line[0]), tuple(line[1])
    x0, y0, x1, y1 = (float(v) for v in o["bounds_pdf_pts"])
    if o.get("wall_angle_deg") is not None:                # its box is wider than the opening: the wall crosses it corner to corner
        from math import cos, radians, sin

        a, n = radians(float(o["wall_angle_deg"])), hypot(x1 - x0, y1 - y0) / 2
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        return (cx - n * cos(a), cy - n * sin(a)), (cx + n * cos(a), cy + n * sin(a))
    return ((x0, (y0 + y1) / 2), (x1, (y0 + y1) / 2)) if x1 - x0 >= y1 - y0 else (((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1))
