"""Plumbing fixtures from the drawings, points by room, services lettered on the plans, run allowances and the smoke alarm check."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Mapping, Optional, Sequence

import fitz
from shapely.geometry import Point, Polygon

from pb_shared_native_vector_inventory import page_text

CABLE_M_A_POINT = 8.0            # a usual allowance: loop to the next point, with the drop down the wall
_NOTE_RE = re.compile(r"\b(?:NOTES?|REFER|SHALL|SPECIFICATION|TO\s+BE|LEGEND|DETAIL|REQUIRED|WHERE|COMPLY|ACCORDANCE|PER|SCHEDULE|AS\s+PER)\b", re.IGNORECASE)
_NOT_A_ROOM_RE = re.compile(r"\b(?:OUTLETS?|POWER|MOTOR|DOORS?|BENCH(?:TOP)?|LIGHTS?|SWITCH(?:ES)?|FAN|PLAN|WINDOWS?|CEILING|HEIGHT|TAPS?|CABINETS?)\b", re.IGNORECASE)
_BEDROOM_RE = re.compile(r"\b(?:BED(?:ROOM)?\s*\d*|MASTER(?:\s+BED(?:ROOM)?|\s+SUITE)?)\b", re.IGNORECASE)
_NOT_A_BEDROOM_RE = re.compile(r"\b(?:ENS|ENSUITE|ROBE|WIR|W\.I\.R|BATH)\b", re.IGNORECASE)
# (key, line, trade, pattern for a whole short label, where it is looked for)
_LETTERED = (
    ("stormwater_pit", "Stormwater pits", "Plumbing", r"(?:S\.?W\.?P\.?|STORM\s?WATER\s+PIT|SURFACE\s+(?:WATER\s+)?PIT|GRATED\s+(?:INLET\s+)?PIT|SILT\s+(?:ARRESTOR\s+)?PIT|INSPECTION\s+PIT)(?:\s*\d{1,2})?", "site"),
    ("rainwater_tank", "Rainwater tanks", "Plumbing", r"(?:[\d,. ]+\s*(?:L|LT|LTR|LITRES?|KL)\s+)?(?:R\.?W\.?T\.?|(?:PROPOSED\s+|SLIMLINE\s+)?RAIN\s?WATER\s+TANK)(?:\s*[\d,. ]+\s*(?:L|LT|LTR|LITRES?|KL))?", "site"),
    ("grated_drain", "Grated drains", "Plumbing", r"(?:GRATED|STRIP|CHANNEL|TRENCH)\s+DRAIN|G\.D\.", "site"),
    ("ac_outdoor", "Air conditioning units outside", "Electrical", r"(?:A\.?/?C\.?|AIR\s?CON(?:DITION(?:ER|ING))?)\s+(?:CONDENSERS?|COMPRESSOR|UNITS?|O/?U|OUTDOOR\s+UNIT)|CONDENSER(?:\s+UNIT)?", "plan"),
    ("return_air", "Return air grilles", "Electrical", r"RETURN\s+AIR(?:\s+GRILLE)?|R/?A(?:\s+GRILLE)", "plan"),
    ("fire_hose_reel", "Fire hose reels", "Plumbing", r"F\.?H\.?R\.?|(?:FIRE\s+)?HOSE\s+REEL", "plan"),
    ("fire_hydrant", "Fire hydrants", "Plumbing", r"(?:INTERNAL\s+|FIRE\s+)HYDRANT|F\.?H\.?|HYD\.?", "plan"),
    ("fire_extinguisher", "Fire extinguishers", "Electrical", r"F\.?E\.?|(?:FIRE\s+)?EXTINGUISHER", "plan"),
    ("fire_panel", "Fire indicator panels", "Electrical", r"F\.?I\.?P\.?|FIRE\s+INDICATOR\s+PANEL|FDCIE", "plan"),
    ("sprinkler_valve", "Sprinkler valve sets", "Plumbing", r"SPRINKLER\s+(?:VALVES?|BOOSTER|ROOM|PUMP)[A-Z ]*", "plan"),
)
SITE_LINES = frozenset(f"service.{key}" for key, _item, _trade, _rx, place in _LETTERED if place == "site")          # counted on the site plan, so once for the building


def _short_lines(page: Any) -> list[tuple[str, tuple[float, float]]]:
    out = []
    for b in page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES).get("blocks", ()):
        for ln in b.get("lines", ()):
            t = " ".join(" ".join(s["text"] for s in ln["spans"]).split()).strip(" .:-")
            if t and len(t) <= 42 and not _NOTE_RE.search(t):
                out.append((t, ((ln["bbox"][0] + ln["bbox"][2]) / 2.0, (ln["bbox"][1] + ln["bbox"][3]) / 2.0)))
    return out


def lettered_services(doc: Any, page_index: int, regions: Sequence[Mapping[str, Any]], site_pages: Sequence[int] = (), apartments: bool = False) -> dict[str, dict[str, Any]]:
    """One for each label: stormwater on the site plan, air conditioning and fire services on this floor. Letters that could be anything count only in an apartment block."""
    pts = [p for r in regions or () for p in r.get("polygon_pdf_pts") or ()]
    out: dict[str, dict[str, Any]] = {}
    if pts:
        x0, y0, x1, y1 = min(p[0] for p in pts) - 60, min(p[1] for p in pts) - 60, max(p[0] for p in pts) + 60, max(p[1] for p in pts) + 60
        here = [t for t, (x, y) in _short_lines(doc[page_index]) if x0 <= x <= x1 and y0 <= y <= y1]
    else:
        here = []
    site = next((i for i in site_pages if 0 <= i < len(doc)), None)
    there = []
    if site is not None:
        from pb_residential_sheet_keys import in_a_key

        key_line = in_a_key(doc[site])
        there = [t for t, (x, y) in _short_lines(doc[site]) if not key_line((x, y - 0.1, x + 0.1, y))]
    for key, _item, _trade, rx, place in _LETTERED:
        whole = re.compile(rf"(?:{rx})", re.IGNORECASE)
        hits = [t for t in (there if place == "site" else here) if whole.fullmatch(t)]
        if key.startswith(("fire_", "sprinkler")) and not apartments:
            hits = []
        if hits:
            out[key] = {"count": len(hits), "page_index": site if place == "site" else page_index}
    return out


def points_by_room(drawn_symbols: Sequence[Mapping[str, Any]], doc: Any) -> list[dict[str, Any]]:
    """Each room name on the electrical sheet with the points drawn nearest to it. The sheet names its rooms but does not close them, so the nearest name is taken."""
    from pb_residential_wall_envelope import _ROOM_NAME_RE

    rooms: dict[tuple[int, int], dict[str, Any]] = {}
    names: dict[int, list[tuple[str, tuple[float, float]]]] = {}
    for s in drawn_symbols or ():
        page = s.get("page_index")
        if page is None or not s.get("points_pdf_pts"):
            continue
        if page not in names:
            names[page] = [(t, at) for t, at in _short_lines(doc[page]) if len(t) <= 24 and _ROOM_NAME_RE.search(t) and not _NOT_A_ROOM_RE.search(t)]
        for x, y in s["points_pdf_pts"]:
            near = min(range(len(names[page])), key=lambda k: (names[page][k][1][0] - x) ** 2 + (names[page][k][1][1] - y) ** 2, default=None)
            if near is None or len(names[page]) < 3:        # one or two names cannot say which room a point is in
                continue
            row = rooms.setdefault((page, near), {"room": names[page][near][0], "points": Counter()})
            row["points"][" ".join(str(s["item"]).split()).capitalize()] += 1
    return [{"room": r["room"], "total": sum(r["points"].values()), "points": dict(r["points"].most_common())} for _k, r in sorted(rooms.items())]


def pipe_runs(fitted: Mapping[str, Any], regions: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]], mm_per_pt: Optional[float]) -> dict[str, Any]:
    """Pipe allowances from where the wet rooms are: hot and cold square across the plan to the hot water unit where it is lettered, and waste to the nearest outside edge."""
    mm = float(mm_per_pt or 0.0)
    shapes = {str(r.get("region_id")): Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if len(r.get("polygon_pdf_pts") or ()) >= 3}
    wet = [(r, shapes[r["region_id"]].centroid) for r in (fitted or {}).get("rooms") or () if r["region_id"] in shapes and (r["toilets"] or r["showers"] or r["baths"] or r["benches"] or r["sinks"])]
    if not mm or not wet:
        return {}
    from shapely.ops import unary_union

    house = unary_union([p.buffer(150.0 / mm) for p in shapes.values()])
    hot = next((Point((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0) for w in words or () if re.fullmatch(r"E?HWS|H\.W\.S\.?|HWU|H\.W\.U\.?", str(w[4]).strip(" .,:()"), re.IGNORECASE)), None)
    if hot is not None and house.distance(hot) * mm > 3000.0:
        hot = None
    outlets = sum(r["toilets"] + len(r["showers"]) + len(r["baths"]) + sum(b["kind"] in ("vanity", "laundry_cabinet") for b in r["benches"]) + r["sinks"] for r, _c in wet)
    out = {"wet_rooms": len(wet), "outlets": outlets, "waste_lm": round(sum(house.boundary.distance(c) for _r, c in wet) * mm / 1000.0 + 1.5 * outlets, 1)}
    if hot is not None:
        out["hot_lm"] = out["cold_lm"] = round(sum(abs(c.x - hot.x) + abs(c.y - hot.y) for _r, c in wet) * mm / 1000.0 + 2.0 * outlets, 1)
    return out


def bedrooms(regions: Sequence[Mapping[str, Any]]) -> int:
    return sum(1 for r in regions or () if any(_BEDROOM_RE.search(p) and not _NOT_A_BEDROOM_RE.search(p) for p in str(r.get("display_name") or "").split("/")))


def services_said(doc: Any, page_index: int, regions: Sequence[Mapping[str, Any]], electrical: Mapping[str, Any], fitted: Mapping[str, Any], *, mm_per_pt: Optional[float],
                  site_pages: Sequence[int] = (), words: Sequence[Any] = ()) -> dict[str, Any]:
    apartments = any(re.search(r"\b(?:APARTMENTS?|RESIDENTIAL\s+FLAT\s+BUILDING|CLASS\s+2)\b", page_text(p, "text") or "", re.IGNORECASE) for p in list(doc)[:6])
    return {"lettered": lettered_services(doc, page_index, regions, site_pages, apartments), "points_by_room": points_by_room(electrical.get("drawn_symbols") or (), doc),
            "pipes": pipe_runs(fitted, regions, words, mm_per_pt), "bedrooms": bedrooms(regions)}


def add_service_rows(add: Any, rows: Sequence[Mapping[str, Any]], trades: Mapping[str, Any], *, estimate: str, review: str) -> None:
    said, fitted = trades.get("services") or {}, trades.get("fitted_rooms") or {}
    section = "Electrical and plumbing"
    counted = ((trades.get("electrical_and_plumbing") or {}).get("plumbing") or {}).get("counts_by_type") or {}
    tubs = sum(r["sinks"] for r in fitted.get("rooms") or () if any(b["kind"] == "laundry_cabinet" for b in r["benches"]) and not any(b["kind"].startswith("kitchen") for b in r["benches"]))
    for key, item, n in (("vanity_basin", "Basins", fitted.get("vanities")), ("shower", "Showers", fitted.get("showers")), ("bath_tub", "Baths", fitted.get("baths")),
                         ("kitchen_sink", "Kitchen sinks", (fitted.get("sinks") or 0) - tubs), ("laundry_trough_wm", "Laundry tubs", tubs)):
        if n and n > 0 and not counted.get(key):
            add(f"fixture.{key}", section, f"{item} drawn on the plan", n, "No.", ("Plumbing",), status=estimate, note="Drawn in the rooms with no label to count, so not in the total plumbing points above")
    for key, item, trade, _rx, _place in _LETTERED:
        if key in (said.get("lettered") or {}):
            hit = said["lettered"][key]
            add(f"service.{key}", section, item, hit["count"], "No.", (trade,), status=estimate, note=f"One for each label on PDF page {hit['page_index'] + 1}")
    total = next((r for r in rows if r["key"] == "electrical"), None)
    if total and total["quantity"] and total["quantity"] >= 20:
        add("cable", section, "Power and lighting cable, allowance", total["quantity"] * CABLE_M_A_POINT, "lm", ("Electrical",), status=estimate,
            note=f"An allowance of {CABLE_M_A_POINT:g} m for each point above, not a measured run. Change it to suit how you wire")
    pipes = said.get("pipes") or {}
    if pipes.get("hot_lm"):
        add("pipe.hot_cold", section, "Hot and cold pipe, allowance", pipes["hot_lm"] + pipes["cold_lm"], "lm", ("Plumbing",), status=estimate,
            note="Square across the plan from each wet room to the hot water unit, with 2 m at each outlet, hot and cold together. An allowance, not a drawn run")
    if pipes.get("waste_lm"):
        add("pipe.waste", section, "Waste pipe inside the house, allowance", pipes["waste_lm"], "lm", ("Plumbing",), status=estimate,
            note="From each wet room to the nearest outside wall, with 1.5 m at each fixture. An allowance, not a drawn run")
    alarms, beds = next((r for r in rows if r["key"] == "electrical.smoke_alarm"), None), said.get("bedrooms") or 0
    if alarms and beds and alarms["quantity"] is not None and alarms["quantity"] < beds + 1:
        alarms["note"] = (f"{alarms['note']}. " if alarms.get("note") else "") + (f"Fewer than one for each of the {beds} bedrooms and one in the hall, which Queensland asks for in new homes. Check your state's rule")


__all__ = ["services_said", "lettered_services", "points_by_room", "pipe_runs", "bedrooms", "add_service_rows"]
