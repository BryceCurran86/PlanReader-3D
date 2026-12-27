"""Wall tiles where the plan says how high each wet room is tiled: "ENSUITE WALL TILES TO 1200 HIGH", "FLOOR TO CEILING TILES TO SHOWER"."""
from __future__ import annotations

import re
from typing import Any, Mapping, Optional, Sequence

_ROOMS = {"ENSUITE": r"ENS(?:UITE)?\.?", "BATHROOM": r"BATH(?:ROOM)?", "WC": r"W\.?C\.?|TOILET|PWD|POWDER(?:\s+ROOM)?", "LAUNDRY": r"LAUNDRY|L['\u2019]?DRY"}
_NAMED = "|".join(f"(?P<{k}>{v})" for k, v in _ROOMS.items())
_TO_A_HEIGHT_RE = re.compile(rf"\b(?:{_NAMED})\s+WALL\s+TILES?\s+TO\s+(?P<mm>\d{{1,2}},?\d{{3}}|[5-9]\d\d)\s*(?:MM)?\s*HIGH\b", re.IGNORECASE)
_TO_THE_CEILING_RE = re.compile(r"\b(?:FLOOR\s+TO\s+CEILING|FULL\s+HEIGHT)\s+TILES?\b|\bTILES?\s+TO\s+(?:THE\s+)?CEILING\b", re.IGNORECASE)
_SIZE_RE = re.compile(r"^(\d{3,4})\s*[xX\u00d7]\s*(\d{3,4})$")
HEAD_MM = 2100.0


def _kind(name: str) -> Optional[str]:
    return next((k for k, rx in _ROOMS.items() if re.search(rf"\b(?:{rx})(?![A-Z])", name, re.IGNORECASE)), None)


def _centre(o: Mapping[str, Any]) -> Optional[tuple[float, float]]:
    b = o.get("bounds_pdf_pts") or o.get("bbox_pdf_pts") or o.get("bbox")
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) if b and len(b) == 4 else None


def _shower_run_mm(size: tuple[float, float], bounds: Sequence[float], mm: float) -> float:
    """The wall round a shower: three sides where it fits between two walls of its room, two where it stands in a corner."""
    across = ((bounds[2] - bounds[0]) * mm, (bounds[3] - bounds[1]) * mm)
    for long, other in (size, size[::-1]):
        if any(abs(long - side) <= 100.0 for side in across):
            return long + 2 * other
    return sum(size)


def noted_wall_tiles(page: Any, wall_rooms: Sequence[Mapping[str, Any]], regions: Sequence[Mapping[str, Any]], openings: Sequence[Mapping[str, Any]],
                     *, mm_per_pt: Optional[float], wall_height_mm: Optional[float]) -> Optional[dict[str, Any]]:
    """The tiled wall in each room the plan gives a height for, openings taken out. None when it gives none, or names a room that was not read."""
    if not mm_per_pt or not wall_height_mm:
        return None
    said = [" ".join(str(b[4]).split()) for b in page.get_text("blocks")]
    heights: dict[str, set[float]] = {}
    for text in said:
        for m in _TO_A_HEIGHT_RE.finditer(text):
            heights.setdefault(next(k for k in _ROOMS if m.group(k)), set()).add(float(m.group("mm").replace(",", "")))
    if not heights or any(len(v) > 1 for v in heights.values()):
        return None
    rooms = [(r, _kind(str(r.get("display_name") or ""))) for r in wall_rooms]
    if any(k not in {kind for _r, kind in rooms} for k in heights):
        return None
    by_opening = {str(o.get("opening_id")): o for o in openings}
    shapes = {str(r.get("region_id")): r.get("polygon_pdf_pts") or () for r in regions}
    sizes = [((float(m.group(1)), float(m.group(2))), ((w[0] + w[2]) / 2, (w[1] + w[3]) / 2))
             for w in page.get_text("words") if (m := _SIZE_RE.match(w[4])) and all(700 <= float(v) <= 2400 for v in m.groups())]
    to_ceiling = sum(len(_TO_THE_CEILING_RE.findall(t)) for t in said)
    showers, out = 0, []
    for room, kind in rooms:
        if kind not in heights:
            continue
        high = min(next(iter(heights[kind])), float(wall_height_mm))
        area = float(room["wall_perimeter_m"]) * high / 1000.0
        cuts = []
        for oid in room.get("deducted_opening_ids") or ():
            o = by_opening.get(str(oid)) or {}
            width, tall = float(o.get("takeoff_width_mm") or 0.0), o.get("opening_height_mm")
            if not width:
                return None
            window = "window" in str(o.get("opening_category") or "")
            if window and not tall:
                return None
            sill = max(0.0, float(o.get("head_height_mm") or HEAD_MM) - float(tall)) if window else 0.0
            top = sill + float(tall) if window else float(o.get("head_height_mm") or HEAD_MM)
            cuts.append((o, width, sill, top))
            area -= width * max(0.0, min(high, top) - sill) / 1e6
        pts = shapes.get(str(room.get("region_id"))) or ()
        shower = 0.0
        if to_ceiling and pts:
            from shapely.geometry import Point, Polygon
            poly = Polygon(pts)
            for size, at in sizes:
                if poly.is_valid and poly.contains(Point(at)):
                    showers += 1
                    shower = _shower_run_mm(size, poly.bounds, float(mm_per_pt)) * (float(wall_height_mm) - high) / 1e6
                    for o, width, sill, top in cuts:       # a window over the shower
                        c = _centre(o)
                        if c and "window" in str(o.get("opening_category") or "") and ((c[0] - at[0]) ** 2 + (c[1] - at[1]) ** 2) ** 0.5 * float(mm_per_pt) <= max(size):
                            shower -= width * max(0.0, top - max(sill, high)) / 1e6
                    break
        out.append({"region_id": room.get("region_id"), "room": room.get("display_name"), "height_mm": high, "to_the_height_m2": round(max(0.0, area), 3),
                    "shower_above_m2": round(max(0.0, shower), 3)})
    return {"rooms": out, "total_m2": round(sum(r["to_the_height_m2"] + r["shower_above_m2"] for r in out), 4),
            "ceiling_notes_without_a_size": max(0, to_ceiling - showers)}


__all__ = ["noted_wall_tiles"]
