"""Outside works from the site plan, outside walls by side, scaffold, and finishes room by room."""
from __future__ import annotations

import itertools
import math
import re
from collections import Counter
from typing import Any, Mapping, Optional, Sequence

import fitz
from shapely.geometry import Point, Polygon

from pb_residential_sheet_keys import in_a_key
from pb_residential_site_lengths import lengths_on_site, scale_of_sheet
from pb_shared_native_vector_inventory import page_text, shared_native_drawings
from pb_imperial_sheets import ScalePattern

SHEET_M2 = 2.4 * 1.2
_WHAT = {"driveway": r"DRIVE(?:WAY)?", "path": r"(?:FOOT)?PATHS?", "paving": r"PAVING|PAVED\s+AREA|PAVERS", "crossover": r"CROSS\s?OVER", "lawn": r"LAWN|TURF|GRASS(?:ED\s+AREA)?"}
_BEFORE = r"(?:(?:CONC(?:RETE)?|PROPOSED|NEW|COLOURED|EXPOSED|AGGREGATE|FRONT|REAR|SEEDED|SELECTED)\W+)*"
_AREA_RE = re.compile(r"(\d{1,4}(?:\.\d{1,2})?)\s*(?:M\s?2|M²|SQ\.?\s?M)\b", re.IGNORECASE)

_SCALE_RE = ScalePattern(r"\b1\s*:\s*", "100|125|150|200|250|300|400|500", r"\b")
_BEARING_RE = re.compile(r"(\d{1,3})\s*°\s*(?:(\d{1,2})\s*['’′])?\s*(?:(\d{1,2}(?:\.\d+)?)\s*(?:[\"”″]|''))?")
_LENGTH_RE = re.compile(r"(?<![\d.])(\d{1,3}\.\d{1,3})\s*M?(?![\d.])", re.IGNORECASE)
_RETAINING_RE = re.compile(r"^(?!.*\bEXIST)(?:[A-Z0-9 .'-]*\s)?RETAINING\s+WALLS?(?:\s*\(.*\))?$", re.IGNORECASE)
_GATE_RE = re.compile(r"^(?!.*\bEXIST)(?:[\w .&-]*\s)?GATE$", re.IGNORECASE)
_RATED_RE = re.compile(r"\bFRL\s*:?\s*(?:\d{2,3}|-)\s*/\s*(?:\d{2,3}|-)\s*/\s*(?:\d{2,3}|-)|\b(?:\d{2,3}|-)/(?:\d{2,3}|-)/(?:\d{2,3}|-)\s*FRL\b|\bRw\s*(?:\+\s*Ctr\s*)?\d{2}\b|\bFYRCHEK\b|\bSOUNDCHEK\b|\bFIRE[- ]RATED\s+(?:WALLS?|CEILINGS?|PLASTERBOARD)", re.IGNORECASE)


def _lines(page: Any) -> list[tuple[str, tuple[float, float, float, float], float]]:
    out = []
    for b in page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES).get("blocks", ()):
        for ln in b.get("lines", ()):
            t = " ".join(" ".join(s["text"] for s in ln["spans"]).split())
            if t:
                out.append((t, tuple(ln["bbox"]), math.degrees(math.atan2(ln["dir"][1], ln["dir"][0])) % 180.0))
    return out


def _shape(drawing: Mapping[str, Any]) -> Optional[Polygon]:
    pts: list[tuple[float, float]] = []
    for it in drawing["items"]:
        if it[0] == "l":
            pts += [(it[1].x, it[1].y), (it[2].x, it[2].y)]
        elif it[0] == "c":
            pts += [(it[1].x, it[1].y), (it[4].x, it[4].y)]
        elif it[0] == "re":
            pts += [(it[1].x0, it[1].y0), (it[1].x1, it[1].y0), (it[1].x1, it[1].y1), (it[1].x0, it[1].y1)]
        elif it[0] == "qu":
            pts += [(q.x, q.y) for q in (it[1].ul, it[1].ur, it[1].lr, it[1].ll)]
    if len(pts) < 4:
        return None
    shape = Polygon(pts)
    return shape if shape.is_valid else None


def ground_areas(page: Any) -> dict[str, dict[str, Any]]:
    """The area of each driveway, path, paving and lawn: as printed, or the coloured shape its label sits in when the sheet has one scale."""
    lines = _lines(page)
    scales = set(_SCALE_RE.findall(" ".join(t for t, _b, _a in lines)))
    m2 = (0.352778 * int(next(iter(scales))) / 1000.0) ** 2 if len(scales) == 1 else None
    shapes = None
    out: dict[str, dict[str, Any]] = {}
    for kind, words in _WHAT.items():
        printed, traced = [], []
        for t, b, _a in lines:
            if len(t) > 44 or not (m := re.match(rf"^{_BEFORE}(?:{words})\b(.*)$", t, re.IGNORECASE)):
                continue
            if area := _AREA_RE.search(m.group(1)):
                printed.append(float(area.group(1)))
                continue
            if m2 is None or re.search(r"\w", re.sub(r"\(.*\)", "", m.group(1))):
                continue
            if shapes is None:
                shapes = [(s, d.get("fill")) for d in shared_native_drawings(page) if d.get("fill") and 0.03 < sum(d["fill"][:3]) / 3.0 < 0.98 and len(d["items"]) <= 400 and (s := _shape(d))]
            at, wide, high = Point((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0), b[2] - b[0], b[3] - b[1]
            fits = [s for s, f in shapes if (kind == "lawn" or f[1] <= max(f[0], f[2]) + 0.04) and 8.0 <= s.area * m2 <= 400.0 and s.contains(at) and s.bounds[2] - s.bounds[0] > wide * 1.2 and s.bounds[3] - s.bounds[1] > high * 1.2]
            # shapes one inside another leave it open which of them is meant
            if fits and max(s.area for s in fits) <= 1.05 * min(s.area for s in fits) and not any(fits[0].equals(s) for s in traced):
                traced.append(fits[0])
        if printed:
            out[kind] = {"area_m2": round(sum(dict.fromkeys(printed)), 2), "basis": "printed"}
        elif traced:
            out[kind] = {"area_m2": round(sum(s.area for s in traced) * m2, 1), "basis": "traced"}
    return out


def site_boundary(page: Any) -> Optional[dict[str, Any]]:
    """The lot from the bearing and length printed on each side. It counts only when the sides close back on themselves."""
    lines = _lines(page)
    sides: list[tuple[float, float]] = []
    lengths = [(float(m.group(1)), b, a) for t, b, a in lines if len(t) <= 34 and "°" not in t and (m := _LENGTH_RE.search(t)) and 3.0 <= float(m.group(1)) <= 200.0 and "RL" not in t.upper()]
    drawn: list[tuple[str, float, float]] = []
    for t, b, a in lines:
        m = _BEARING_RE.search(t) if len(t) <= 44 else None
        if not m or int(m.group(1)) > 360 or any(q == t and math.hypot(px - b[0], py - b[1]) < 3.0 for q, px, py in drawn):       # printed twice on the one spot
            continue
        drawn.append((t, b[0], b[1]))
        bearing = int(m.group(1)) + int(m.group(2) or 0) / 60.0 + float(m.group(3) or 0) / 3600.0
        own = _LENGTH_RE.search(t.replace(m.group(0), " "))
        if own:
            sides.append((bearing, float(own.group(1))))
            continue
        x, y = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
        near = [(math.hypot((c[0] + c[2]) / 2.0 - x, (c[1] + c[3]) / 2.0 - y), v) for v, c, d in lengths if min(abs(d - a), 180.0 - abs(d - a)) <= 3.0]
        near = [n for n in near if n[0] <= 90.0]
        if near:
            sides.append((bearing, min(near)[1]))
    if not 3 <= len(sides) <= 9:
        return None
    total = sum(n for _b, n in sides)
    go = [(n * math.sin(math.radians(b)), n * math.cos(math.radians(b))) for b, n in sides]
    for turn in itertools.product((1, -1), repeat=len(go) - 1):          # a side may be printed with the bearing of either direction
        turn = (1, *turn)
        if math.hypot(sum(s * g[0] for s, g in zip(turn, go)), sum(s * g[1] for s, g in zip(turn, go))) <= 0.01 * total:
            legs = sorted(((s * g[0], s * g[1]) for s, g in zip(turn, go)), key=lambda v: math.atan2(v[1], v[0]))
            x = y = 0.0
            ring = [(x := x + dx, y := y + dy) for dx, dy in legs]
            if Polygon(ring).area < 50.0:
                return None                                              # sides of several lots, cancelling each other out
            return {"perimeter_m": round(total, 2), "sides_m": [n for _b, n in sides], "area_m2_if_no_corner_turns_in": round(Polygon(ring).area, 1)}
    return None


def lettered_on_site(page: Any) -> dict[str, int]:
    key = in_a_key(page)          # what a legend lists is not a place on the site
    names = [t.strip(" .:") for t, b, _a in _lines(page) if len(t) <= 44 and not key(b)]
    out = {"gates": sum(bool(_GATE_RE.match(t)) for t in names)}
    for t in names:
        if _RETAINING_RE.match(t):
            name = " ".join(t.upper().split())
            out[f"retaining:{name}"] = out.get(f"retaining:{name}", 0) + 1
    return {k: n for k, n in out.items() if n}


_SIDES = {"left": "Left side", "right": "Right side", "top": "Top side", "bottom": "Bottom side"}


def walls_by_side(ring: Sequence[Sequence[float]], openings: Sequence[Mapping[str, Any]], mm_per_pt: float, height_mm: float) -> list[dict[str, Any]]:
    """The outside wall of each side of the house as drawn on the sheet, openings taken out. An opening belongs to the wall it stands in."""
    pts = [tuple(p) for p in ring]
    if pts and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 4:
        return []
    house = Polygon(pts)
    walls = []
    for a, b in zip(pts, pts[1:] + pts[:1]):
        n = math.hypot(b[0] - a[0], b[1] - a[1])
        if n < 1e-6:
            continue
        out = (-(b[1] - a[1]) / n, (b[0] - a[0]) / n)
        if house.contains(Point((a[0] + b[0]) / 2.0 + out[0] * 0.5, (a[1] + b[1]) / 2.0 + out[1] * 0.5)):
            out = (-out[0], -out[1])
        side = ("right" if out[0] > 0 else "left") if abs(out[0]) > abs(out[1]) else ("bottom" if out[1] > 0 else "top")
        walls.append((a, b, n, side))
    run, less = Counter(), Counter()
    for _a, _b, n, side in walls:
        run[side] += n * mm_per_pt / 1000.0
    from shapely.geometry import LineString
    for o in openings or ():
        if o.get("wall_location") != "external" or not o.get("opening_area_m2") or not o.get("centroid_pdf_pts"):
            continue
        at = Point(o["centroid_pdf_pts"])
        d, side = min((LineString((a, b)).distance(at), s) for a, b, _n, s in walls)
        if d * mm_per_pt <= 600.0:
            less[side] += float(o["opening_area_m2"])
    return [{"side": _SIDES[s], "run_lm": round(run[s], 2), "area_m2": round(max(0.0, run[s] * height_mm / 1000.0 - less[s]), 2)} for s in ("top", "right", "bottom", "left") if run[s]]


def scaffold(ring_lm: Optional[float], corners: int, storey_height_mm: Optional[float], storeys_below_mm: float = 0.0) -> Optional[dict[str, float]]:
    """Scaffold standing 1 m off the wall and 1 m above the eaves, where the eaves are more than 3 m up."""
    top = float(storey_height_mm or 0.0) + storeys_below_mm
    if not ring_lm or top <= 3000.0:
        return None
    run = ring_lm + 8.0
    return {"run_lm": round(run, 1), "area_m2": round(run * (top + 1000.0) / 1000.0, 1)}


def finishes_by_room(measurements: Mapping[str, Any]) -> list[dict[str, Any]]:
    """What each room takes: floor and its finish, ceiling, wall and plasterboard sheets."""
    walls = {str(r.get("region_id")): r for r in (measurements.get("wall_measurements") or {}).get("rooms") or ()}
    ceilings = {str(r.get("region_id")): r for r in measurements.get("ceiling_measurements") or ()}
    out = []
    for f in measurements.get("floor_measurements") or ():
        rid = str(f.get("region_id"))
        wall, ceiling = walls.get(rid, {}).get("net_wall_area_m2"), ceilings.get(rid, {}).get("measured_ceiling_area_m2")
        out.append({"room": f.get("display_name"), "floor_finish": f.get("flooring_finish"), "floor_m2": f.get("finished_installation_area_m2"), "ceiling_m2": ceiling, "wall_m2": wall,
                    "wall_sheets": math.ceil(wall * 1.1 / SHEET_M2 - 1e-9) if wall else None, "ceiling_sheets": math.ceil(ceiling * 1.1 / SHEET_M2 - 1e-9) if ceiling else None})
    return out


def rated_parts(doc: Any) -> list[dict[str, Any]]:
    seen: dict[str, set[int]] = {}
    for page in doc:
        text = page_text(page, "text") or ""
        if _RATED_RE.search(text):
            for t in text.splitlines():
                t = " ".join(t.split())
                if len(t) <= 60 and _RATED_RE.search(t):
                    seen.setdefault(t.upper(), set()).add(page.number + 1)
    return [{"says": t, "pages": sorted(p)} for t, p in seen.items()][:12]


_ELEVATION_RE = re.compile(r"^(?:(?:PROPOSED|EXTERNAL)\s+)?((?:NORTH|SOUTH|EAST|WEST|FRONT|REAR|LEFT|RIGHT|SIDE|STREET)[A-Z /-]{0,18}\s+ELEVATION|ELEVATION\s*[-:]?\s*[A-Z0-9]{1,8})\b", re.IGNORECASE)
_MATERIAL_RE = re.compile(r"\b(BRICK(?:WORK|\s+VENEER)?|RENDER(?:ED)?|WEATHERBOARDS?|AXON|LINEA|STRIA|MATRIX|NEWPORT|HEBEL|BLOCKWORK|STONE|CLADDING|COLORBOND\s+WALL)\b", re.IGNORECASE)


def materials_by_elevation(doc: Any, pages: Sequence[int]) -> list[dict[str, Any]]:
    """The wall materials lettered on each elevation. A label belongs to the elevation whose title is nearest under or beside it."""
    out = []
    for i in dict.fromkeys(pages):
        if not 0 <= i < len(doc):
            continue
        lines = _lines(doc[i])
        titles = [(" ".join(m.group(1).upper().split()), b) for t, b, _a in lines if len(t) <= 44 and (m := _ELEVATION_RE.match(t))]
        found: dict[int, Counter] = {}
        for t, b, _a in lines:
            if len(t) > 60 or not _MATERIAL_RE.search(t) or _ELEVATION_RE.match(t) or not titles:
                continue
            x, y = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
            k = min(range(len(titles)), key=lambda n: math.hypot((titles[n][1][0] + titles[n][1][2]) / 2.0 - x, 2.0 * ((titles[n][1][1] + titles[n][1][3]) / 2.0 - y)))
            found.setdefault(k, Counter())[t.capitalize()] += 1
        out += [{"elevation": titles[k][0].capitalize(), "page": i + 1, "materials": [t for t, _n in c.most_common(6)]} for k, c in sorted(found.items())]
    return out


_SURER = {"printed": 0, "layer": 1, "legend": 2, "name": 3}


def built_lengths(doc: Any, site_pages: Sequence[int]) -> dict[str, dict[str, Any]]:
    """Metres of retaining wall and of fence, each from the one sheet that says it most plainly. Sheets may draw the same wall again, so none are added up."""
    out: dict[str, dict[str, Any]] = {}
    for i in site_pages:
        if not 0 <= i < len(doc):
            continue
        lines = _lines(doc[i])
        scale = scale_of_sheet(doc[i], lines)
        if scale is None:                        # which scale the wall is drawn at is not known
            continue
        for kind, got in lengths_on_site(doc[i], lines, scale * 25.4 / 72.0, in_a_key(doc[i])).items():
            if got["length_lm"] and (kind not in out or _SURER[got["basis"]] < _SURER[out[kind]["basis"]]):
                out[kind] = {**got, "page": i + 1}
    return out


def outside_works_said(doc: Any, site_pages: Sequence[int], elevation_pages: Sequence[int] = ()) -> dict[str, Any]:
    out: dict[str, Any] = {"site_page": None, "areas": {}, "boundary": None, "lettered": {}, "rated": rated_parts(doc), "elevations": materials_by_elevation(doc, elevation_pages), "lengths": built_lengths(doc, site_pages)}
    for i in site_pages:
        if not 0 <= i < len(doc):
            continue
        areas, boundary, said = ground_areas(doc[i]), site_boundary(doc[i]), lettered_on_site(doc[i])
        if areas or boundary or said:
            return {**out, "site_page": i + 1, "areas": areas, "boundary": boundary, "lettered": said}
    return out


def add_outside_rows(add: Any, rows: Sequence[Mapping[str, Any]], takeoff: Mapping[str, Any], trades: Mapping[str, Any], *, openings: Sequence[Mapping[str, Any]],
                     outer_wall: Mapping[str, Any], estimate: str, measured: str, review: str, stands_on_a_storey: bool, once: bool = True, under_ground: bool = False) -> None:
    said = trades.get("outside_works") or {}
    page = said.get("site_page")
    by = {r["key"]: r for r in rows}
    if once and page:
        for kind, a in (said.get("areas") or {}).items():
            trade = "Landscaping" if kind == "lawn" else "Concreting"
            add(f"site.{kind}", "Outside works", {"driveway": "Driveway", "path": "Paths", "paving": "Paving", "crossover": "Crossover", "lawn": "Lawn"}[kind], a["area_m2"], "m²", (trade,),
                status=measured if a["basis"] == "printed" else estimate, note=f"{'As printed' if a['basis'] == 'printed' else 'The coloured shape round its label, at the scale printed'} on PDF page {page}")
        if b := said.get("boundary"):
            add("site.boundary", "Outside works", "Boundary of the site", b["perimeter_m"], "lm", ("Fencing",), status=measured,
                note=f"The {len(b['sides_m'])} sides printed on PDF page {page} close on each other: {', '.join(f'{n:g}' for n in b['sides_m'])} m. Take off the street front, and fences already there")
        for key, n in (said.get("lettered") or {}).items():
            if key == "gates":
                add("site.gates", "Outside works", "Gates", n, "No.", ("Fencing",), status=estimate, note=f"One for each gate named on PDF page {page}")
            else:
                add("site." + re.sub(r"\W+", "_", key.lower()), "Outside works", key.split(":", 1)[1].capitalize() + ", places named", n, "No.", ("Landscaping",), status=estimate,
                    note=f"On PDF page {page}. " + ("The length of all of them is on its own line" if "retaining" in (said.get("lengths") or {}) else "Measure its length there: the app could not tell which lines are the wall"))
    for kind, got in ((said.get("lengths") or {}) if once else {}).items():
        how = {"printed": f"The {got['runs']} {'length' if got['runs'] == 1 else 'lengths'} printed for it", "layer": "Traced along the lines the drawing file itself names as this",
               "legend": "Traced where it is drawn the way the legend shows it", "name": "Traced along the line its name is written beside. Check none is missing:"}[got["basis"]]
        left = f". Another {got['existing_lm']:g} m is there already and is left out" if got["existing_lm"] else ""
        add(f"site.{kind}_length", "Outside works", {"retaining": "Retaining walls, length", "fence": "Fences, length"}[kind], got["length_lm"], "lm", ({"retaining": "Landscaping", "fence": "Fencing"}[kind],),
            status=measured if got["basis"] == "printed" else estimate, note=f"{how} on PDF page {got['page']}{left}")
    whole, height = by.get("outer_wall"), (trades.get("structure") or {}).get("wall_height_mm")
    height = height or ((takeoff.get("measurements") or {}).get("wall_measurements") or {}).get("external_wall_floor_to_floor_mm")
    mm = (takeoff.get("measurements") or {}).get("mm_per_pt")
    if whole and whole["quantity"] and whole["status"] != review and height and mm and (outer_wall or {}).get("status") == "CANDIDATE":
        sides = walls_by_side(outer_wall.get("outer_ring_pdf_pts") or (), openings, float(mm), float(height))
        got = sum(s["area_m2"] for s in sides)
        if sides and abs(got - whole["quantity"]) <= 0.03 * whole["quantity"]:        # said only where the sides make up the total
            for s in sides:
                add("outer_wall." + s["side"].split()[0].lower(), "External walls", f"{s['side']} of the plan", s["area_m2"] * whole["quantity"] / got, "m²", (), kind="part", of="outer_wall",
                    status=whole["status"], note=f"{s['run_lm']:g} m of wall")
    run = by.get("outer_run")
    if run and run["quantity"] and run["status"] != review and height and not under_ground:      # nobody scaffolds a wall with earth behind it
        if s := scaffold(run["quantity"], 4, height, 2700.0 if stands_on_a_storey else 0.0):
            add("scaffold", "Outside works", "Scaffold, face area", s["area_m2"], "m²", ("Scaffolding",), status=estimate,
                note=f"{s['run_lm']:g} m round, 1 m off the wall and to 1 m above the eaves" + (", with 2.7 m allowed for the storey below" if stands_on_a_storey else ""))
    skirts = sum((by[k]["quantity"] or 0.0) * w for k, w in (("skirting", 0.09), ("architrave", 0.067)) if k in by and by[k]["status"] != review)
    if skirts:
        add("paint.trims", "Paint by surface", "Skirting and architraves, painted face", skirts, "m²", ("Painting",), status=estimate, note="Skirting 90 mm high and architraves 67 mm wide")
    faces = sum(2.0 * float(o["opening_area_m2"]) for o in openings or () if o.get("opening_area_m2") and str(o.get("opening_category")) in ("door", "hinged_door", "cavity_slider") and "glaz" not in str(o.get("glazing_type") or "").lower())
    if faces:
        add("paint.doors", "Paint by surface", "Doors, both faces", faces, "m²", ("Painting",), status=estimate, note="The opening size of each solid hinged and cavity door, twice. Robe doors are left out")



def site_work_listed_once(reports: Sequence[Mapping[str, Any]]) -> None:
    """The site belongs to the building, not to a storey: its lines stay with the first floor plan listed and come off the rest."""
    from pb_residential_services import SITE_LINES

    kept: set[str] = set()
    for report in reports:
        takeoff = (report.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}
        schedule = takeoff.get("schedule") or {}
        mine = [r for r in schedule.get("rows") or () if r["key"].startswith("site.") or r["key"] in SITE_LINES]
        again = {r["key"]: r["item"] for r in mine if r["key"] in kept}
        kept |= {r["key"] for r in mine}
        if not again:
            continue
        schedule["rows"] = [r for r in schedule["rows"] if r["key"] not in again]
        for check in schedule.get("checks") or ():
            if check["check"] == "No quantity is listed twice":
                check["total"], check["sum_of_parts"] = check["total"] - len(again), check["sum_of_parts"] - len(again)
        if isinstance(takeoff.get("canonical_provisional_rows"), list):
            takeoff["canonical_provisional_rows"] = [r for r in takeoff["canonical_provisional_rows"] if r.get("element") not in again.values()]


__all__ = ["site_work_listed_once", "ground_areas", "site_boundary", "lettered_on_site", "walls_by_side", "scaffold", "finishes_by_room", "rated_parts", "outside_works_said", "add_outside_rows"]
