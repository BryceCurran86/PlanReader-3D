"""What a roof plan's slopes come to edge by edge: ridges, hips, valleys, box gutters, barges, flashings and the walls that stand above the ceiling line."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Mapping, Optional, Sequence

from shapely.geometry import Point
from pb_page_lettering import page_lettering

BATTEN_MM = {"sheet": 900, "tile": 330}         # the usual centres; a printed spacing is used before these
STEP_M = 0.25


def _pieces(a, b, nx, ny):
    n = math.dist(a, b)
    steps = max(1, round(n / STEP_M))
    for i in range(steps):
        t = (i + 0.5) / steps
        yield n / steps, (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))


def slope_edges(faces: Sequence[Mapping[str, Any]], roof: Any, house: Any = None) -> dict[str, Any]:
    """Metres of each kind of edge. Every face needs its fall; a length along a slope is given on the slope."""
    from pb_residential_roof_plan_faces import _WAY, _edges

    if not faces or any(not f.get("fall") for f in faces):
        return {}
    got: dict[str, float] = defaultdict(float)
    gable_m2 = high_m2 = 0.0
    whole = roof.buffer(0.03)
    walls = house.buffer(0.05) if house is not None else None
    for f in faces:
        dx, dy = _WAY[f["fall"]]
        tan = math.tan(math.radians(f["pitch_deg"]))
        low = max(x * dx + y * dy for x, y in f["shape"].exterior.coords)
        eave = None
        for a, b, (nx, ny) in _edges(f["shape"]):
            mine, n = nx * dx + ny * dy, math.dist(a, b)
            rise = abs((b[0] - a[0]) * dx + (b[1] - a[1]) * dy) / n * tan
            for part, (x, y) in _pieces(a, b, nx, ny):
                past = Point(x + 0.12 * nx, y + 0.12 * ny)
                on_edge = not whole.contains(past)              # nothing of the roof beyond it
                other = None if on_edge else next((g for g in faces if g is not f and g["shape"].distance(past) < 0.12), None)
                up = (low - (x * dx + y * dy)) * tan          # how far the slope has climbed here
                if other is None:
                    if mine > 0.7 and on_edge:
                        got["low_edge"] += part
                    if mine < -0.7 and on_edge:
                        got["high_edge"] += part
                    elif abs(mine) <= 0.7 and on_edge:
                        got["barge"] += part * math.hypot(1.0, rise)
                    elif not on_edge and mine <= 0.1:
                        got["wall_flashing"] += part * math.hypot(1.0, rise)
                    if on_edge and walls is not None and mine <= 0.7:
                        # the wall below stands in from the roof's edge by the eave, and the slope clears the plate where it crosses the low wall
                        wall_at = next((d for d in (0.0, 0.3, 0.6, 0.9, 1.25) if walls.contains(Point(x - d * nx - 0.06 * nx, y - d * ny - 0.06 * ny))), None)
                        if wall_at is not None:
                            if eave is None:
                                eave = _low_eave(f, walls, dx, dy)
                            clear = up - eave * tan - (wall_at * tan if mine < -0.7 else 0.0)
                            if clear > 0:
                                if mine < -0.7:
                                    high_m2 += part * clear
                                else:
                                    gable_m2 += part * clear
                    continue
                ox, oy = _WAY[other["fall"]]
                theirs = -(nx * ox + ny * oy)
                slope = part * math.hypot(1.0, rise) / 2.0
                if mine < -0.1 and theirs < -0.1:
                    got["ridge" if rise < 0.02 else "hip"] += slope
                elif mine > 0.1 and theirs > 0.1:
                    got["box_gutter" if rise < 0.02 else "valley"] += slope
                elif mine < -0.1 or abs(mine) <= 0.1:
                    if mine < -0.1 or theirs > 0.1:
                        got["wall_flashing"] += part * math.hypot(1.0, rise)
    falls = {f["fall"] for f in faces}
    back_to_back = {"top", "bottom"} <= falls or {"left", "right"} <= falls
    low_sides = got["low_edge"] + 2.0 * got["box_gutter"]
    if got["high_edge"] > 1.05 * low_sides or (back_to_back and not got["ridge"] + got["hip"] + got["box_gutter"] and got["high_edge"] + got["wall_flashing"] > 0.5 * low_sides):
        return {}                                            # slopes that climb towards each other and never meet: the roof was not read whole
    got.pop("low_edge", None)
    return {**{f"{k}_lm": round(v, 2) for k, v in got.items() if v >= (1.0 if k in ("high_edge", "wall_flashing") else 0.3)}, "gable_wall_m2": round(gable_m2, 2), "high_wall_m2": round(high_m2, 2)}


def _low_eave(face: Mapping[str, Any], walls: Any, dx: float, dy: float) -> float:
    """How far the slope runs past the wall at its low side, in plan."""
    pts = list(face["shape"].exterior.coords)
    low = max(x * dx + y * dy for x, y in pts)
    foot = [p for p in pts if low - (p[0] * dx + p[1] * dy) < 0.1]
    if len(foot) < 2:
        return 0.0
    mx, my = sum(p[0] for p in foot) / len(foot), sum(p[1] for p in foot) / len(foot)
    return next((d / 20.0 for d in range(0, 31) if walls.contains(Point(mx - d / 20.0 * dx, my - d / 20.0 * dy))), 0.0)


def eaves_by_side(roof: Any, house: Any, broken: Sequence[tuple[int, float, float, float]] = ()) -> list[dict[str, Any]]:
    """The eave past each side of the roof, as the sheet shows it, from the broken wall line or the wall under it."""
    from pb_residential_roof_plan_faces import MAX_EAVE_M, MIN_EAVE_M, _edges

    seen: dict[tuple[str, int], float] = defaultdict(float)
    for a, b, (nx, ny) in _edges(roof):
        if max(abs(nx), abs(ny)) <= 0.99:
            continue
        side = ("right" if nx > 0 else "left") if abs(nx) > 0.99 else ("bottom" if ny > 0 else "top")
        way, at, sign = (1, a[0], nx) if abs(nx) > 0.99 else (0, a[1], ny)
        lo, hi = sorted((a[1], b[1]) if way else (a[0], b[0]))
        gaps = [((at - line) * sign, min(hi, d) - max(lo, c)) for w, line, c, d in broken if w == way and min(hi, d) - max(lo, c) > 0.5]
        gaps = [g for g in gaps if MIN_EAVE_M <= g[0] <= MAX_EAVE_M]
        if gaps:
            d, run = min(gaps)
            seen[(side, int(round(d * 20)) * 50)] += run
    return [{"side": s, "eave_mm": mm, "length_m": round(n, 2)} for (s, mm), n in sorted(seen.items(), key=lambda q: -q[1])]


_ON_A_ROOF = {
    "skylight": r"SKY\s?LIGHTS?|VELUX|SOLA(?:R|TUBE)\s?TUBES?|TUBULAR\s+SKYLIGHTS?", "roof_vent": r"WHIRLY\s?BIRDS?|ROOF\s+VENTS?|ROOF\s+VENTILATORS?|TURBINE\s+VENTS?",
    "rainhead": r"RAIN\s?(?:WATER\s+)?HEADS?|RWH|R\.W\.H\.?", "spreader": r"SPREADERS?", "flue": r"FLUES?|CHIMNEYS?", "roof_hatch": r"(?:ROOF\s+)?ACCESS\s+HATCH(?:ES)?",
}
_BATTEN_RE = re.compile(r"\bBATTENS?\b[^\n]{0,40}?(?:@|AT)\s*(\d{3,4})\b", re.IGNORECASE)
_RAFTER_RE = re.compile(r"\bRAFTERS?\b[^\n]{0,40}?(?:@|AT)\s*(\d{3,4})\b", re.IGNORECASE)
_NOTE_RE = re.compile(r"\b(?:NOTE|REFER|SHALL|SPECIFICATION|TO\s+BE|LEGEND|DETAIL|IF\s+REQUIRED|WHERE)\b", re.IGNORECASE)


def labels_on_the_roof(page: Any, area: Optional[Sequence[float]] = None) -> dict[str, int]:
    """Skylights, vents, rainheads and flues lettered on the roof drawing itself, one for each label; a sentence of notes is not one."""
    out: dict[str, int] = {}
    for block in page_lettering(page).get("blocks", ()):
        for line in block.get("lines", ()):
            text = " ".join(s["text"] for s in line["spans"]).strip()
            x, y = (line["bbox"][0] + line["bbox"][2]) / 2.0, (line["bbox"][1] + line["bbox"][3]) / 2.0
            if not text or len(text) > 40 or _NOTE_RE.search(text) or (area and not (area[0] <= x <= area[2] and area[1] <= y <= area[3])):
                continue
            for kind, rx in _ON_A_ROOF.items():
                if re.search(rf"(?<![A-Z])(?:{rx})(?![A-Z])", text, re.IGNORECASE):
                    out[kind] = out.get(kind, 0) + 1
    return out


def printed_centres(texts: Sequence[str]) -> dict[str, int]:
    """Batten and rafter centres, where the set prints one figure and not several."""
    out = {}
    for key, rx, lo, hi in (("batten_mm", _BATTEN_RE, 200, 1500), ("rafter_mm", _RAFTER_RE, 300, 1200)):
        found = {int(m.group(1)) for t in texts for m in rx.finditer(" ".join((t or "").split()))}
        found = {v for v in found if lo <= v <= hi}
        if len(found) == 1:
            out[key] = found.pop()
    return out


def add_roof_part_rows(add: Any, roof: Mapping[str, Any], *, estimate: str, measured: str) -> None:
    """Lines under Roof for the parts above, from the roof plan's own slopes."""
    reading = roof.get("roof_plan_reading") or {}
    parts = reading.get("parts") or {}
    total = reading.get("sloped_m2")
    for key, item in (("ridge", "Ridges"), ("hip", "Hips")):
        if parts.get("ridge_lm") and parts.get("hip_lm"):
            add(f"ridge.{key}", "Roof", item, parts.get(f"{key}_lm"), "lm", (), kind="part", of="ridge", status=measured)
    if parts.get("box_gutter_lm"):
        add("box_gutter", "Roof", "Box gutters between slopes", parts["box_gutter_lm"], "lm", ("Roofing",), status=measured, note="Where two slopes fall to one level line. Part of the valley length above")
    add("barge", "Roof", "Barge boards and cappings, on the slope", parts.get("barge_lm"), "lm", ("Roofing", "Carpentry"), status=measured, note="Part of the fascia length above, measured along the slope")
    add("high_edge", "Roof", "Capping at the high edge of a single slope", parts.get("high_edge_lm"), "lm", ("Roofing",), status=measured)
    under_a_storey = [p for p in roof.get("roof_pieces") or () if p.get("against_storey_above")]
    add("wall_flashing", "Roof", "Flashing where a roof meets a wall or a step", parts.get("wall_flashing_lm") or sum(float(p["run_m"]) for p in under_a_storey), "lm", ("Roofing",), status=estimate,
        note="" if parts.get("wall_flashing_lm") else "Along the wall of the storey above")
    slopes = reading.get("slopes") or ()
    by_pitch: dict[float, float] = defaultdict(float)
    for s in slopes:
        if s.get("pitch_deg") is not None:
            by_pitch[float(s["pitch_deg"])] += float(s["plan_m2"]) / math.cos(math.radians(float(s["pitch_deg"])))
    if len(by_pitch) > 1 and total:
        k = float(total) / sum(by_pitch.values())
        for pitch, area in sorted(by_pitch.items(), key=lambda q: -q[1]):
            add(f"roof.pitch_{pitch:g}", "Roof", f"Roof at {pitch:g}°", area * k, "m²", (), kind="part", of="roof", status=measured)
    sheet = next((k for k in ("tile", "sheet") if k in str(roof.get("roof_material") or "")), None)
    centres = roof.get("printed_centres") or {}
    area = roof.get("sloped_main_roof_sheeting_area_m2")
    spacing = centres.get("batten_mm") or BATTEN_MM.get(sheet or "")
    if area and spacing:
        add("roof_battens", "Roof", "Roof battens", float(area) / (spacing / 1000.0), "lm", ("Carpentry",), status=estimate,
            note=f"At {spacing} mm centres" + ("" if centres.get("batten_mm") else ", the usual spacing for this roofing. The plans do not print one"))
    if centres.get("rafter_mm") and slopes and all(s.get("falls_to") for s in slopes):
        count = 0
        for s in slopes:
            xs, ys = [p[0] for p in s["outline_m"]], [p[1] for p in s["outline_m"]]
            across = max(xs) - min(xs) if s["falls_to"] in ("top", "bottom") else max(ys) - min(ys)
            count += math.floor(across * 1000.0 / centres["rafter_mm"]) + 1
        add("rafters", "Roof", "Rafters", count, "No.", ("Carpentry",), status=estimate, note=f"At {centres['rafter_mm']} mm centres, as printed, counted slope by slope")
    names = {"skylight": ("Skylights on the roof plan", ("Roofing",)), "roof_vent": ("Roof vents", ("Roofing",)), "rainhead": ("Rainheads", ("Roofing",)),
             "spreader": ("Downpipe spreaders", ("Roofing",)), "flue": ("Flues and chimneys", ("Roofing",)), "roof_hatch": ("Roof access hatches", ("Roofing",))}
    for kind, n in sorted((roof.get("roof_labels") or {}).items()):
        add(f"roof_item.{kind}", "Roof", names[kind][0], n, "No.", names[kind][1], status=estimate, note="One for each label on the roof plan")


__all__ = ["slope_edges", "eaves_by_side", "labels_on_the_roof", "printed_centres", "add_roof_part_rows"]
