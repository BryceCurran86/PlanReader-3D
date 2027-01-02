"""Showers, benches, vanities and robes measured from the fittings the plan draws, room by room, in place of allowances."""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

from shapely.geometry import Point, Polygon

from pb_residential_angled_fittings import turned_box, turner

SHOWER_MEMBRANE_M = 1.8          # NCC 2022 part 10.2: shower walls are waterproofed to 1,800 mm
SPLASHBACK_M = 0.6               # the usual gap from bench to overhead cupboards; the plans seldom give one
PAST_THE_TRAY_MM = 150.0         # a tray may be drawn a little off the wall's face
WALLED_SHARE = 0.6
WAY_IN_MM = 600.0                # left open in a screen, or closed by its door
SHELF_DEPTH_M = 0.45
SINK_CUT_MM = {"kitchen_sink": (760.0, 440.0), "cooktop": (560.0, 490.0)}
BATH_OR_ENSUITE_RE = re.compile(r"\b(?:BATH|BATHROOM|ENS\.?|ENSUITE|SHOWER|WET\s+ROOM)\b", re.IGNORECASE)
ROBE_RE = re.compile(r"\b(?:ROBES?|W\.?I\.?R\.?|WARDROBE|DRESS(?:ING)?)\b", re.IGNORECASE)
LINEN_RE = re.compile(r"\b(?:LINEN|LIN\.?|PANTRY|W\.?I\.?P\.?)\b", re.IGNORECASE)
WALK_IN_MM = 1300.0              # deeper than this and it is walked into, with shelves both sides


def _shapes(regions: Sequence[Mapping[str, Any]]) -> list[tuple[Mapping[str, Any], Polygon]]:
    out = [(r, Polygon(r["polygon_pdf_pts"]).buffer(0)) for r in regions or () if len(r.get("polygon_pdf_pts") or ()) >= 3]
    return [(r, p) for r, p in out if not p.is_empty]


WET_RE = re.compile(r"\b(?:BATH(?:ROOM)?|ENS|ENSUITE|SHOWER|WET|W\.?C|TOILET|POWDER|PDR|PWD)\b", re.IGNORECASE)
OWN_VANITY_RE = re.compile(r"^(?:BATH(?:ROOM)?|ENS(?:UITE)?)\b(?!.*\b(?:WC|W\.C|TOILET)\b)", re.IGNORECASE)
COOKED_IN_RE = re.compile(r"\b(?:KITCHEN|KIT|LIVING|DINING|MEALS|FAMILY)\b", re.IGNORECASE)
LEAST_BATHROOM_M2 = 2.5


def _room_of(b: Sequence[float], shapes, mm: float, wet: bool = False):
    """The room a fitting stands in. A wet room traced only as far as its vanity still owns it, before the bedroom behind the wall does."""
    at = Point((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)
    if wet:
        whole = Polygon([(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])])
        beside = [s for s in shapes if WET_RE.search(str(s[0].get("display_name") or "")) and s[1].distance(whole) * mm <= 60.0]
        inside = [s for s in shapes if s[1].contains(at)]
        if beside and not any(s in beside for s in inside):
            return max(beside, key=lambda s: s[1].intersection(whole.buffer(100.0 / mm)).area)
    near = min(shapes, key=lambda s: s[1].distance(at), default=None)
    return near if near and near[1].distance(at) * mm <= 600.0 else None


def walled_sides(b: Sequence[float], room: Polygon, mm: float) -> list[tuple[str, float, bool]]:
    """(side, its length in mm, whether a wall stands along it) for a tray in its room."""
    x0, y0, x1, y1 = b
    off = PAST_THE_TRAY_MM / mm
    sides = {"north": ((x0, y0 - off), (x1, y0 - off)), "south": ((x0, y1 + off), (x1, y1 + off)), "west": ((x0 - off, y0), (x0 - off, y1)), "east": ((x1 + off, y0), (x1 + off, y1))}
    out = []
    for side, (p, q) in sides.items():
        steps = [Point(p[0] + (q[0] - p[0]) * k / 10.0, p[1] + (q[1] - p[1]) * k / 10.0) for k in range(1, 10)]
        past = sum(not room.contains(s) for s in steps) / len(steps)
        out.append((side, ((x1 - x0) if side in ("north", "south") else (y1 - y0)) * mm, past >= WALLED_SHARE))
    return out


def _windows_behind(o: Mapping[str, Any], openings: Sequence[Mapping[str, Any]], mm: float) -> float:
    """How much of a bench, in metres, stands before glass."""
    b, back = o["bounds_pt"], o.get("wall_side")
    up = back in ("west", "east")
    at = {"west": b[0], "east": b[2], "north": b[1], "south": b[3]}[back]
    lost, deg = 0.0, o.get("angle_deg")
    for w in openings or ():
        g = w.get("bounds_pdf_pts") or w.get("bbox_pdf_pts")
        if g and deg:
            g = turned_box(g, deg, w.get("corners_pdf_pts"))
        if not g or w.get("opening_category") not in ("window", "sliding_door"):
            continue
        i = 0 if up else 1
        if min(abs(g[i] - at), abs(g[i + 2] - at)) * mm <= 350.0:
            lost += max(0.0, min(b[3 - i + 0], g[3 - i]) - max(b[1 - i], g[1 - i])) * mm / 1000.0
    return lost


def fitted_rooms(fixtures: Sequence[Mapping[str, Any]], regions: Sequence[Mapping[str, Any]], openings: Sequence[Mapping[str, Any]], mm_per_pt: float | None) -> dict[str, Any]:
    """What the drawn fittings come to: each room with its shower, bath, basins and benches, and the totals."""
    mm = float(mm_per_pt or 0.0)
    shapes = _shapes(regions)
    drawn = [f for f in fixtures or () if f.get("source") == "drawn" and f.get("bounds_pt")]
    if not mm or not shapes or not drawn:
        return {}
    rooms: dict[str, dict[str, Any]] = {}

    def room(b, kind):
        near = _room_of(b, shapes, mm, kind in ("shower", "bath", "toilet", "vanity"))
        if near is None:
            return None, None
        r, poly = near
        key = str(r.get("region_id"))
        return rooms.setdefault(key, {"region_id": key, "room": str(r.get("display_name") or ""), "showers": [], "baths": [], "benches": [], "toilets": 0, "sinks": 0, "cooktops": 0}), poly

    for f in drawn:
        here, poly = room(f["bounds_pt"], f["kind"])
        if here is None:
            continue
        b, kind = f["bounds_pt"], f["kind"]
        if f.get("angle_deg"):                                  # measured on the sheet turned square to its room
            from shapely.ops import transform

            onto = turner(f["angle_deg"])[0]
            b, poly = f["square_bounds_pt"], transform(lambda xs, ys: tuple(zip(*(onto(x, y) for x, y in zip(xs, ys)))), poly)
            f = {**f, "bounds_pt": b}
        if kind == "shower":
            sides = walled_sides(b, poly, mm)
            walls, open_ = sum(n for _s, n, w in sides if w), sum(n for _s, n, w in sides if not w)
            size = sorted(((b[2] - b[0]) * mm, (b[3] - b[1]) * mm))
            if not walls:
                walls, open_ = sum(size), sum(size)                 # a corner, by far the commonest place
            here["showers"].append({"size_mm": [round(v) for v in size], "walls_mm": round(walls), "screen_mm": round(open_), "membrane_m2": round(walls / 1000.0 * SHOWER_MEMBRANE_M, 3)})
        elif kind == "bath":
            here["baths"].append([round(f["width_m"] * 1000.0), round(f["depth_m"] * 1000.0)])
        elif kind == "toilet":
            here["toilets"] += 1
        elif kind == "cooktop":
            here["cooktops"] += 1
        elif kind == "kitchen_sink":
            here["sinks"] += 1
        elif kind == "overhead_cupboard":
            here["overheads_lm"] = round(here.get("overheads_lm", 0.0) + max(0.0, float(f["width_m"]) - _windows_behind(f, openings, mm)), 3)
        elif kind in ("kitchen_bench", "kitchen_island", "vanity", "laundry_cabinet"):
            long, deep = float(f["width_m"]), float(f["depth_m"])
            bench = {"kind": kind, "length_m": round(long, 3), "depth_m": round(deep, 3), "top_m2": round(long * deep, 3), "against_a_wall": bool(f.get("wall_side"))}
            if f.get("wall_side") and kind != "kitchen_island":
                bench["splashback_m2"] = round(max(0.0, long - _windows_behind(f, openings, mm)) * SPLASHBACK_M, 3)
            here["benches"].append(bench)
    every = [b for r in rooms.values() for b in r["benches"]]
    length = lambda *kinds: round(sum(b["length_m"] for b in every if b["kind"] in kinds), 3)
    splash = lambda *kinds: round(sum(b.get("splashback_m2") or 0.0 for b in every if b["kind"] in kinds), 3)
    cuts = {"kitchen_sink": sum(r["sinks"] for r in rooms.values()), "cooktop": sum(r["cooktops"] for r in rooms.values())}
    showers = [s for r in rooms.values() for s in r["showers"]]
    has = lambda key, *kinds: any(b["kind"] in kinds for b in (rooms.get(key) or {"benches": ()})["benches"])
    bare = [str(r.get("region_id")) for r, poly in shapes if OWN_VANITY_RE.search(str(r.get("display_name") or "").strip())
            and poly.area * (mm / 1000.0) ** 2 >= LEAST_BATHROOM_M2 and not has(str(r.get("region_id")), "vanity")]
    unread_kitchens = [r["room"] for k, r in rooms.items() if r["sinks"] and COOKED_IN_RE.search(r["room"]) and not has(k, "kitchen_bench", "kitchen_island")]
    return {
        "rooms": list(rooms.values()), "bathrooms_without_a_vanity": bare, "bathrooms_to_check": [str(r.get("display_name")) for r, _p in shapes if str(r.get("region_id")) in bare], "kitchens_without_a_bench": unread_kitchens,
        "kitchen_bench_lm": length("kitchen_bench"), "island_lm": length("kitchen_island"), "laundry_bench_lm": length("laundry_cabinet"), "vanity_lm": length("vanity"),
        "overheads_lm": round(sum(r.get("overheads_lm", 0.0) for r in rooms.values()), 3),
        "vanities": sum(b["kind"] == "vanity" for b in every),
        "benchtop_m2": {k: round(sum(b["top_m2"] for b in every if b["kind"] == k), 3) for k in dict.fromkeys(b["kind"] for b in every)},
        "sinks": cuts["kitchen_sink"], "cooktops": cuts["cooktop"],
        "cut_out_m2": round(sum(n * SINK_CUT_MM[k][0] * SINK_CUT_MM[k][1] / 1e6 for k, n in cuts.items()), 3),
        "splashback_m2": {"kitchen": splash("kitchen_bench"), "laundry": splash("laundry_cabinet"), "vanity": splash("vanity")},
        "showers": len(showers), "shower_walls_lm": round(sum(s["walls_mm"] for s in showers) / 1000.0, 3), "shower_screens_lm": round(sum(s["screen_mm"] for s in showers) / 1000.0, 3),
        "toilets": sum(r["toilets"] for r in rooms.values()), "baths": sum(len(r["baths"]) for r in rooms.values()),
    }


def robe_shelving(regions: Sequence[Mapping[str, Any]], mm_per_pt: float | None) -> list[dict[str, Any]]:
    """Each robe with its shelf and rail: along the back of a built-in one, along both long sides of one that is walked into."""
    mm, out = float(mm_per_pt or 0.0), []
    for r, poly in _shapes(regions) if mm else ():
        name = str(r.get("display_name") or "")
        parts = [p.strip() for p in name.split("/")]
        if not all(ROBE_RE.search(p) or LINEN_RE.search(p) for p in parts):
            continue
        x0, y0, x1, y1 = poly.minimum_rotated_rectangle.bounds
        long, short = max(x1 - x0, y1 - y0) * mm / 1000.0, min(x1 - x0, y1 - y0) * mm / 1000.0
        if long < 0.4 or long > 8.0:
            continue
        robe = bool(ROBE_RE.search(name))
        walk_in = short * 1000.0 >= WALK_IN_MM
        run = round(long * (2 if walk_in and short >= 1.8 else 1), 3)
        out.append({"region_id": r.get("region_id"), "room": name, "robe": robe, "walk_in": walk_in, "shelf_lm": run, "rail_lm": run if robe else 0.0})
    return out


__all__ = ["fitted_rooms", "robe_shelving", "walled_sides"]


_TILE_SIZE_RE = re.compile(r"\b(\d{2,4})\s*(?:MM)?\s*[xX\u00d7]\s*(\d{2,4})\s*(?:MM)?\s+(?:\w+\s+){0,2}?(?:WALL\s+|FLOOR\s+)?TILES?\b|\bTILES?\s*[:\-]?\s*(\d{2,4})\s*[xX\u00d7]\s*(\d{2,4})\b", re.IGNORECASE)
TILE_WASTE = 1.10
ADHESIVE_M2_PER_BAG = 5.0
GROUT_KG_PER_M2 = 0.5            # 300 x 600 x 10 mm tiles with a 3 mm joint, rounded up


def printed_tile_size(texts: Sequence[str]) -> tuple[int, int] | None:
    """The one tile size the plans print, or None when they print none or several."""
    found = {tuple(sorted(int(g) for g in m.groups() if g)) for t in texts for m in _TILE_SIZE_RE.finditer(" ".join((t or "").split()))}
    found = {s for s in found if len(s) == 2 and 40 <= s[0] and s[1] <= 1500}
    return found.pop() if len(found) == 1 else None


def tiles_by_room(wet_rooms: Sequence[Mapping[str, Any]], split: Mapping[str, Any], wall_rooms: Sequence[Mapping[str, Any]], floors: Sequence[Mapping[str, Any]],
                  tile_mm: tuple[int, int] | None = None) -> list[dict[str, Any]]:
    """Each wet room's membrane, floor and wall tiles, with the tiles, adhesive and grout they take. A wall figure no source gives for the room stays empty."""
    from pb_residential_wall_tile_elevations import wet_room_kind

    walls = {str(r.get("region_id")): r for r in wall_rooms or ()}
    floor = {str(r.get("region_id")): r for r in floors or ()}
    noted = {str(r["region_id"]): r["to_the_height_m2"] + r["shower_above_m2"] for r in (split.get("wall_tiling_noted") or {}).get("rooms") or ()}
    status = str(split.get("wall_tiling_status") or "")
    net = sum(float(r.get("net_wall_area_m2") or 0.0) for r in walls.values() if r.get("wall_class") == "wet_area") or float(split.get("internal_wall_tiling_m2") or 0.0) + float(split.get("internal_wet_wall_painting_m2") or 0.0)
    drawn = split.get("wall_tiling_joints" if "JOINTS" in status else "wall_tiling_drawn") or {}
    kinds = [wet_room_kind(str(r.get("display_name") or "")) for r in wet_rooms]
    out = []
    for r, kind in zip(wet_rooms, kinds):
        key = str(r["region_id"])
        wall = None
        if "NOTED" in status:
            wall = noted.get(key)
        elif "HEIGHT_ENTERED" in status and net and key in walls:
            wall = float(split["internal_wall_tiling_m2"]) * float(walls[key].get("net_wall_area_m2") or 0.0) / net
        elif ("ELEVATIONS" in status or "JOINTS" in status) and kind and kinds.count(kind) == 1:
            wall = sum(v for k, v in (drawn.get("by_room_m2") or {}).items() if wet_room_kind(k) == kind) or None
        finish = str((floor.get(key) or {}).get("flooring_finish") or "")
        under = float((floor.get(key) or {}).get("finished_installation_area_m2") or 0.0) if "til" in finish.lower() else None
        area = (under or 0.0) + (wall or 0.0)
        line = {"room": r["display_name"], "floor_membrane_m2": r["floor_membrane_m2"], "shower_membrane_m2": r["shower_wall_membrane_m2"],
                "upturn_lm": r["wall_floor_upturn_lm"], "floor_tiles_m2": None if under is None else round(under, 2), "wall_tiles_m2": None if wall is None else round(wall, 2)}
        if area:
            line["adhesive_20kg_bags"] = -int(-round(area * 1.05 / ADHESIVE_M2_PER_BAG, 6) // 1)
            line["grout_kg"] = round(area * GROUT_KG_PER_M2, 1)
            if tile_mm:
                line["tiles_no"] = -int(-round(area * TILE_WASTE / (tile_mm[0] * tile_mm[1] / 1e6), 6) // 1)
        out.append(line)
    return out


_OVERHEADS_RE = re.compile(r"\bOVERHEAD\s+(?:CUPB(?:OAR)?DS?|CABINETS?|CABS?|JOINERY)\b|\bO/?H\.?\s+(?:CUPB(?:OAR)?DS?|CPDS?|CABS?|CABINETS?)\b|\b(?:CUPB(?:OAR)?DS?|CABINETS?)\s+(?:OVER|ABOVE)\b", re.IGNORECASE)
_TALL_UNITS = {"Fridge space": r"FRIDGE|REF|FR|F'?RIDGE\s+SPACE|FRG", "Oven tower": r"W\.?O\.?|WALL\s+OVEN|OVEN\s+TOWER", "Broom cupboard": r"BROOM|BRM"}


def tall_units(words: Sequence[Sequence[Any]], regions: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """Tall units and fridge spaces, by the label printed at each one inside the house."""
    shapes = [p.buffer(20.0) for _r, p in _shapes(regions)]
    seen: dict[str, list[Point]] = {}
    for w in words or ():
        text = str(w[4]).strip(" .:,()").upper()
        for kind, rx in _TALL_UNITS.items():
            if re.fullmatch(rx, text):
                at = Point((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0)
                if any(p.contains(at) for p in shapes) and all(at.distance(q) > 12.0 for q in seen.get(kind, ())):
                    seen.setdefault(kind, []).append(at)
    return {k: len(v) for k, v in seen.items()}


def overheads_said(texts: Sequence[str]) -> bool:
    return any(_OVERHEADS_RE.search(" ".join((t or "").split())) for t in texts)


def add_fitting_rows(add: Any, trades: Mapping[str, Any], *, estimate: str, measured: str) -> None:
    """The take-off lines these measurements give."""
    fitted, robes = trades.get("fitted_rooms") or {}, trades.get("robe_shelving") or ()
    if fitted:
        joinery = trades.get("detailed_cabinetry") or {}
        sure = measured if not joinery.get("benches_allowed_for") and not fitted.get("kitchens_without_a_bench") else estimate
        for key, item, value in (("kitchen", "Kitchen benches", fitted["kitchen_bench_lm"]), ("island", "Island benches", fitted["island_lm"]), ("laundry", "Laundry bench", joinery.get("laundry_cabinetry_run_lm")),
                                 ("vanity", "Vanities", joinery.get("vanity_run_lm")), ("storage", "Robes, linen and pantry", joinery.get("storage_robe_pantry_run_lm"))):
            if key in ("kitchen", "island") and not value and joinery.get("kitchen_cabinetry_run_lm") and not fitted["kitchen_bench_lm"] and not fitted["island_lm"]:
                value = joinery["kitchen_cabinetry_run_lm"] if key == "kitchen" else None
            if value:
                add(f"cabinetry_run.{key}", "Cabinetry", item, value, "lm", ("Cabinetry",), kind="part", of="cabinetry_run", status=sure)
        if (fitted.get("overheads_lm") or 0.0) >= 0.5:
            add("overheads", "Cabinetry", "Overhead cupboards", fitted["overheads_lm"], "lm", ("Cabinetry",), status=measured,
                note="Along the broken line the plan draws over the kitchen and laundry benches, less windows. A rangehood in the run is counted as cupboard")
        elif joinery.get("overheads_named") and fitted["kitchen_bench_lm"]:
            run = max(0.0, fitted["splashback_m2"]["kitchen"] / SPLASHBACK_M - 0.9 * fitted["cooktops"])
            if run:
                add("overheads", "Cabinetry", "Overhead cupboards", run, "lm", ("Cabinetry",), status=estimate,
                    note="Along the kitchen's wall benches, less windows and 900 mm at each cooktop. Check it against the kitchen drawings")
        cuts = fitted["sinks"] + fitted["cooktops"]
        if cuts:
            add("bench_cut_outs", "Cabinetry", "Sink and cooktop cut-outs", cuts, "No.", ("Cabinetry",), status=measured,
                note=f"{fitted['sinks']} {'sink' if fitted['sinks'] == 1 else 'sinks'} and {fitted['cooktops']} {'cooktop' if fitted['cooktops'] == 1 else 'cooktops'} drawn on the plan. The benchtops above are the whole tops: about {fitted['cut_out_m2']:.2f} m² of them is cut out")
        if fitted["splashback_m2"]["kitchen"]:
            add("splashback", "Wet areas", "Kitchen splashback", fitted["splashback_m2"]["kitchen"], "m²", ("Tiling",), status=estimate,
                note="Behind the kitchen's wall benches, less windows, taken as 600 mm high. The painted walls still include it")
        if fitted["showers"]:
            add("shower_screens", "Wet areas", "Shower screens", fitted["showers"], "No.", ("Glazing",), status=measured,
                note=f"{fitted['shower_screens_lm']:.2f} m of screen and door altogether, on the open sides of the showers drawn")
        if fitted["vanities"]:
            add("mirrors", "Wet areas", "Mirrors", fitted["vanities"], "No.", ("Glazing",), status=estimate, note="One over each vanity drawn")
        if fitted["toilets"]:
            add("roll_holders", "Wet areas", "Toilet roll holders", fitted["toilets"], "No.", ("Plumbing",), status=estimate, note="One at each toilet drawn")
        rails = sum(bool(r["showers"] or r["baths"]) for r in fitted["rooms"])
        if rails:
            add("towel_rails", "Wet areas", "Towel rails", rails, "No.", ("Plumbing",), status=estimate, note="One in each room with a shower or bath")
    for kind, count in sorted((trades.get("tall_units") or {}).items()):
        add(f"tall_unit.{kind.split()[0].lower()}", "Cabinetry", f"{kind}s", count, "No.", ("Cabinetry",), status=measured, note="By the label printed at each one")
    named = ", ".join(f"{r['room']} {r['shelf_lm']:.2f}" for r in robes)
    if robes:
        add("shelving", "Cabinetry", "Robe, linen and pantry shelves, one row", sum(r["shelf_lm"] for r in robes), "lm", ("Carpentry",), status=estimate, note=f"By room, in metres: {named}. Multiply by the rows wanted")
        if rail := sum(r["rail_lm"] for r in robes):
            add("hanging_rail", "Cabinetry", "Robe hanging rail", rail, "lm", ("Carpentry",), status=estimate)


__all__ += ["tiles_by_room", "printed_tile_size", "tall_units", "overheads_said", "add_fitting_rows"]
