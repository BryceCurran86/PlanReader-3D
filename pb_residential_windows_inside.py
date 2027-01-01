"""A home's windows are in its outside walls.

Owner's rule: only offices, hospitals, schools and the like have windows between rooms. So on a home a gap read as glass,
with no window's number, that has a room known to be indoors on each side is something else: a square-set opening or a
sliding door where the plan says or draws one, and otherwise wall, floor or fitting lines that are no opening at all.
A side that only might be indoors settles nothing: a lower roof or a court can be traced like a cupboard.
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Optional

from shapely.geometry import Point, Polygon

# a room of a building that is no home; a single "office" is a study
_NOT_A_HOME_RE = re.compile(r"\b(CLASS\s?ROOMS?|WARDS?|CONSULT(?:ING|ATION)?|TREATMENT|RECEPTION|WAITING|MEETING|BOARD\s?ROOM|STAFF\s?ROOM|OPEN\s+(?:PLAN\s+)?OFFICE|"
                            r"NURSES?|THEATRE\s+\d|PRINCIPAL|LABORATORY|SHOWROOM|TENANCY)\b", re.IGNORECASE)
_HOME_RE = re.compile(r"\b(BED(?:ROOM)?S?|MASTER|ENS(?:UITE)?|LIVING|FAMILY|LOUNGE|MEALS)\b", re.IGNORECASE)
MANY_OFFICES = 3
_MAYBE_OUTSIDE_RE = re.compile(r"\b(VOID|GARDEN|COURT\w*|LAWN|ROOF|LIGHT\s?WELL|UNLABELLED|CUPBOARD \(NO NAME ON PLAN\))\b|CUPBOARD \(NO NAME", re.IGNORECASE)
_NO_NAME_RE = re.compile(r"\(NO NAME ON PLAN\)", re.IGNORECASE)
SIDE_MM, WELL_INSIDE_MM = 450.0, 400.0
LEAF_MM = (560.0, 1100.0)
SQUARE_SET_NEAR_MM, LEAVES_NEAR_MM, LEAVES_FIT_MM = 700.0, 500.0, 60.0
_LEAVES_RE = re.compile(r"^([2-4])/(\d{3,4})$")                       # "2/770": two sliding leaves of 770


def is_a_home(room_names: Iterable[str]) -> bool:
    """False for offices, hospitals, schools and the like, which do have windows between rooms."""
    names = [str(n) for n in room_names]
    if any(_HOME_RE.search(n) for n in names):
        return True
    return not any(_NOT_A_HOME_RE.search(n) for n in names) and sum(1 for n in names if re.search(r"\bOFFICE\b", n, re.IGNORECASE)) < MANY_OFFICES


def _off(bounds, word) -> float:
    return math.hypot(max(bounds[0] - word[2], word[0] - bounds[2], 0.0), max(bounds[1] - word[3], word[1] - bounds[3], 0.0))


def _square_set_said(bounds, words, mm: float) -> bool:
    near = [(str(w[4]).strip().upper().strip("."), tuple(map(float, w[:4]))) for w in words]
    near = [(t, w) for t, w in near if re.fullmatch(r"SQ|SQUARE|SET|SQ\.?\s?SET|SQUARE\s?SET|S/S", t) and _off(bounds, w) * mm <= SQUARE_SET_NEAR_MM]
    said = {t for t, _w in near}
    return bool(said & {"S/S"}) or any("SET" in t and t != "SET" for t in said) or "SET" in said and bool(said & {"SQ", "SQUARE"})


def windows_between_rooms_settled(openings: Sequence[Mapping[str, Any]], regions: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]], *,
                                  mm_per_pt: Optional[float], outline: Any = None) -> tuple[list[Mapping[str, Any]], list[dict[str, Any]]]:
    """(the openings, each inside "window" named for what it is, those that are no opening left out; what was left out and why)."""
    from pb_residential_plan_corrections import DRAWN_BY
    from pb_residential_planted_ground import NO_NAME_LOBBY
    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE

    rows = list(openings or ())
    if not mm_per_pt or mm_per_pt <= 0 or not rows or not is_a_home(str(r.get("display_name") or "") for r in regions or ()):
        return rows, []
    rooms = []
    for r in regions or ():
        ring, name = r.get("polygon_pdf_pts") or (), str(r.get("display_name") or "")
        if len(ring) >= 3 and name:
            rooms.append((name, Polygon(ring).buffer(0)))

    def indoors(name: Optional[str]) -> bool:
        return bool(name) and not OUTDOOR_SPACE_RE.search(name) and not _MAYBE_OUTSIDE_RE.search(name)

    kept, left_out = [], []
    for o in rows:
        b = o.get("bounds_pdf_pts")
        if o.get("opening_category") != "window" or o.get("label") or o.get("schedule_tag") or not b or o.get("evidence_basis") == DRAWN_BY:
            kept.append(o)
            continue
        b = tuple(float(v) for v in b)
        k, step = 0 if b[2] - b[0] >= b[3] - b[1] else 1, SIDE_MM / mm_per_pt
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        ends = ((cx, b[1] - step), (cx, b[3] + step)) if k == 0 else ((b[0] - step, cy), (b[2] + step, cy))
        sides = [next((name for name, g in rooms if g.contains(Point(p))), None) for p in ends]
        which = [next((i for i, (_n, g) in enumerate(rooms) if g.contains(Point(p))), None) for p in ends]
        wide = float(o.get("gap_width_mm") or (b[k + 2] - b[k]) * mm_per_pt)
        deep = None if outline is None else outline.boundary.distance(Point(cx, cy)) * mm_per_pt if outline.contains(Point(cx, cy)) else 0.0
        leaves = next((m for w in words if (m := _LEAVES_RE.match(str(w[4]).strip())) and _off(b, tuple(map(float, w[:4]))) * mm_per_pt <= LEAVES_NEAR_MM
                       and abs(int(m.group(1)) * float(m.group(2)) - wide) <= LEAVES_FIT_MM), None)
        if leaves and any(indoors(s) for s in sides) and (deep is None or deep >= WELL_INSIDE_MM):
            kept.append(dict(o, opening_category="robe_slider", named_by=leaves.group(0), printed_width_mm=int(leaves.group(1)) * float(leaves.group(2))))
            continue
        if NO_NAME_LOBBY in sides and sides[0] != sides[1]:        # the glass beside a flat's front door looks into the lobby the flats share
            kept.append(o)
            continue
        nameless = any(_NO_NAME_RE.search(s or "") for s in sides)
        if not all(indoors(s) for s in sides) or (deep is None and (which[0] == which[1] or nameless)) or (deep is not None and deep < WELL_INSIDE_MM):
            kept.append(o)
            continue
        between = " and ".join(dict.fromkeys(str(s) for s in sides))
        if which[0] != which[1] and _square_set_said(b, words, mm_per_pt):
            kept.append(dict(o, opening_category="open_passage", named_by="square_set_printed_beside_it", gap_kind="open"))
        elif which[0] != which[1] and int(o.get("glazing_line_count") or 0) == 1 and LEAF_MM[0] <= wide <= LEAF_MM[1]:
            kept.append(dict(o, opening_category="sliding_door", named_by="a_leaf_between_two_rooms", gap_kind="leaf"))
        else:
            left_out.append({"opening_id": o.get("opening_id"), "bounds_pdf_pts": list(b), "width_mm": round(wide, 1), "between": between,
                             "reason": "a_home_has_no_window_between_rooms"})
    return kept, left_out


__all__ = ["is_a_home", "windows_between_rooms_settled"]
