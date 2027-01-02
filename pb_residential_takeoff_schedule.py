"""The take-off as one organised list: each surface is measured once.

A row is one of three kinds.

* ``total``: a surface, length or count. Only these are measured.
* ``part``: a share of the row named in ``of``. The parts of a row always add up to it.
* ``same``: work by another trade on a surface already counted in ``of``. It is a quantity for that trade, never more surface.

So the totals never count a surface twice, and one trade's list never holds a row together with its own parts. Every sum is checked
and the result of each check is returned with the rows. Nothing is measured here: the figures come from the measurement stages.
"""
from __future__ import annotations

import re
import csv
import io
import math
from typing import Any, Mapping, Optional, Sequence

from pb_region import local_rows, measure
from pb_residential_doors_at_solid_ends import NOT_MISSED

SCHEMA_VERSION = "pb_residential_takeoff_schedule.v1"
SECTIONS = ("Floors", "Ceilings", "Internal walls", "External walls", "Doors and windows", "Skirting, architraves and cornice",
            "Wet areas", "Cabinetry", "Framing", "Structural members", "Masonry", "Stairs", "Roof", "Slab", "Insulation", "Electrical and plumbing", "Paint by surface", "Outside works", "Demolition")
ALL_TRADES = ("Painting", "Plastering", "Flooring", "Tiling", "Waterproofing", "Carpentry", "Cabinetry", "Glazing", "Cladding",
              "Roofing", "Concreting", "Bricklaying", "Insulation", "Electrical", "Plumbing", "Scaffolding", "Fencing", "Landscaping", "Demolition")
MEASURED, ESTIMATE, REVIEW = "Measured", "Estimate", "Needs review"
CONFIRMED = "Confirmed by you"
_TOLERANCE = 0.02


def _num(value: Any) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _words(text: Any) -> str:
    return str(text or "").replace("_", " ").strip()


class _Rows:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def add(self, key: str, section: str, item: str, quantity: Any, unit: str, trades: Sequence[str], *, kind: str = "total",
            of: str | None = None, status: str = MEASURED, note: str = "", always: bool = False) -> None:
        q = _num(quantity)
        if q is None and not always:
            return
        if q == 0.0 and not always:
            return
        self.rows.append({"key": key, "section": section, "item": item, "quantity": None if q is None else round(q, 3), "unit": unit,
                          "kind": kind, "of": of, "status": REVIEW if q is None else status, "trades": list(trades), "note": note})


def _lines_that_need_room_names(t: "_Rows", regions: Sequence[Mapping[str, Any]] | None, mm_per_pt: Any) -> None:
    """A room with no name may be tiled, or a kitchen: the lines that turn on it are kept on the list, for review, and never left out."""
    rooms = [r for r in regions or () if r.get("role") == "named_region" and str(r.get("name_basis") or "") == "a_door_opens_into_it"]
    dry = [r for r in regions or () if r.get("role") == "named_region" and str(r.get("name_basis") or "") == "no_fittings_drawn_in_it"]
    if dry and not rooms:
        taken = (f"{len(dry)} room{'s' if len(dry) > 1 else ''} ({sum(_num(r.get('area_m2')) or 0.0 for r in dry):.1f} m²) with no name on the plan and no toilet, shower, bath or bench "
                 f"drawn in {'them are' if len(dry) > 1 else 'it is'} taken as dry")
        for row in t.rows:
            if row["key"] in ("skirting", "membrane", "tile_skirting", "waterstop") and row["quantity"] is not None and row["status"] == MEASURED:
                row["status"], row["note"] = ESTIMATE, f"{taken}. {row['note']}".strip()
    if not rooms:
        return
    where = f"{len(rooms)} room{'s' if len(rooms) > 1 else ''} ({sum(_num(r.get('area_m2')) or 0.0 for r in rooms):.1f} m²) read here with no name on the plan"
    for key, section, item, unit, trades, why in (
            ("skirting", "Skirting, architraves and cornice", "Timber skirting, doorways taken out", "lm", ("Carpentry", "Painting"), "which have timber skirting and which are tiled is not known"),
            ("membrane", "Wet areas", "Total waterproofing membrane", "m²", ("Waterproofing",), "which are wet rooms is not known"),
            ("cabinetry", "Cabinetry", "Total cabinetry units", "No.", (), "which have a kitchen or a laundry is not known")):
        row = next((r for r in t.rows if r["key"] == key), None)
        if row is None:
            t.add(key, section, item, None, unit, trades, always=True, note=f"Not measured: {where}, so {why}")
        else:
            row["status"] = REVIEW
            row["note"] = f"May be short: {where}, so {why}. {row['note']}".strip()
    for row in t.rows:
        if row["key"] in ("tile_skirting", "waterstop") and row["quantity"] is not None:       # they run round the same wet rooms as the membrane
            row["status"] = REVIEW
            row["note"] = f"May be short: {where}, so which are wet rooms is not known. {row['note']}".strip()


BIGGEST_STORE_M2 = 150.0
_FITTED_OUT = ("skirting", "cornice", "ceiling", "frame", "plates", "noggings", "studs", "lintels", "inner_wall", "insulation", "paint")
_A_STORE_RE = re.compile(r"^ROOM$|^(?:STORES?|STORAGE|STR|SERVICES?|CUPBOARD|CPD|W?ROBES?|LINEN|LIN|BINS?|BIKES?)\b", re.IGNORECASE)


def _stores_as_big_as_a_car_park(t: "_Rows", regions: Sequence[Mapping[str, Any]] | None) -> None:
    """A space the size of a car park named only by the stores along its wall is no room to line and trim: its floor stands, the fit-out waits."""
    big = [r for r in regions or () if r.get("role") == "named_region" and (_num(r.get("area_m2")) or 0.0) > BIGGEST_STORE_M2
           and r.get("labels") and all(_A_STORE_RE.match(str(name).strip()) for name in r["labels"])]
    if not big:
        return
    why = (f"The space named {str(big[0]['labels'][0]).title()} is {_num(big[0].get('area_m2')) or 0.0:,.0f} m², so the name is only one corner of it. "
           "If it is a car park or an open shed, leave this out")
    for row in t.rows:
        if row["key"].split(".")[0] in _FITTED_OUT and row["quantity"] is not None:
            row["status"] = REVIEW
            row["note"] = f"{why}. {row['note']}".strip()


_INDOORS_RE = re.compile(r"\b(?:BED(?:ROOM)?|MASTER|LIVING|KITCHEN|DINING|FAMILY|LOUNGE|MEALS|BATH(?:ROOM)?|ENS(?:UITE)?|W?ROBES?|W\.?I\.?R|ENTRY|HALL|GARAGE|LAUNDRY|L'?DRY|GUEST|STUDY)\b", re.IGNORECASE)


def _indoors_read_with_outdoors(t: "_Rows", regions: Sequence[Mapping[str, Any]] | None) -> None:
    """A living room read as one space with its balcony: how much of it is indoors is not known, so nothing that turns on it is final."""
    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE

    mixed = [r for r in regions or () if r.get("role") == "named_region" and any(OUTDOOR_SPACE_RE.search(str(n)) for n in r.get("labels") or ())
             and any(_INDOORS_RE.search(str(n)) and not OUTDOOR_SPACE_RE.search(str(n)) for n in r.get("labels") or ())]
    if not mixed:
        return
    why = f"Rooms and an outdoor space were read as one ({', '.join(str(r.get('display_name')) for r in mixed[:3])}), so how much is indoors is not known"
    for row in t.rows:
        if row["key"].split(".")[0] in ("floor", "ceiling", "skirting", "cornice", "inner_wall", "insulation") and row["quantity"] is not None:
            row["status"] = REVIEW
            row["note"] = f"{why}. {row['note']}".strip()


def _check(name: str, whole: Any, parts: Sequence[Any], unit: str) -> Optional[dict[str, Any]]:
    total, values = _num(whole), [_num(p) or 0.0 for p in parts]
    if total is None:
        return None
    gap = round(sum(values) - total, 3)
    return {"check": name, "total": round(total, 3), "sum_of_parts": round(sum(values), 3), "difference": gap, "unit": unit,
            "passed": abs(gap) <= _TOLERANCE}


def overlapping_spaces(regions: Sequence[Mapping[str, Any]], counted_ids: Sequence[str], mm_per_pt: float | None) -> list[dict[str, Any]]:
    """Pairs of counted spaces that lie on the same floor, with the floor they share."""
    if not mm_per_pt:
        return []
    from shapely.geometry import Polygon

    m2, wanted = (float(mm_per_pt) / 1000.0) ** 2, set(counted_ids)
    # a room standing in a hole of the one round it shares no floor with it
    shapes = [(str(r.get("region_id")), str(r.get("display_name") or ""),
               Polygon(r["polygon_pdf_pts"], [h for h in r.get("interior_hole_rings_pdf_pts") or r.get("holes_pdf_pts") or () if len(h) >= 3]).buffer(0)) for r in regions or ()
              if str(r.get("region_id")) in wanted and len(r.get("polygon_pdf_pts") or ()) >= 3]
    out = []
    for i, (a, a_name, p) in enumerate(shapes):
        for b, b_name, q in shapes[i + 1:]:
            if p.intersects(q) and (shared := p.intersection(q).area * m2) > 0.05:
                out.append({"spaces": [a, b], "names": [a_name, b_name], "shared_floor_m2": round(shared, 3)})
    return out


UNREAD_WALL_MM = 450.0
THICKEST_OUTER_WALL_MM, LONG_STRIP_M2 = 800.0, 5.0
MIN_UNREAD_M2 = 0.8
LARGEST_LIFT_SHAFT_M2 = 12.0
MOSTLY_A_LIFT = 0.3                                    # the car's crossed box, less the clear space and walls round it


def unread_floor(outer_wall: Mapping[str, Any] | None, regions: Sequence[Mapping[str, Any]], mm_per_pt: float | None,
                 stairs: Sequence[Mapping[str, Any]] = ()) -> list[dict[str, Any]]:
    """Floor inside the outer wall that no room covers: each piece with its size and where it is. Wall thickness is not floor."""
    from pb_residential_wall_envelope import outline_shape

    outline = outline_shape(outer_wall)
    if outline is None or not mm_per_pt:
        return []
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union

    from pb_residential_stair_wells import stair_and_landings

    half, m2 = UNREAD_WALL_MM / 2.0 / float(mm_per_pt), (float(mm_per_pt) / 1000.0) ** 2
    rooms = unary_union([Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if len(r.get("polygon_pdf_pts") or ()) >= 3]
                        + [stair_and_landings(s).buffer(half, join_style=2) for s in stairs or ()])
    left = outline.difference(rooms).buffer(-half, join_style=2).buffer(half, join_style=2)
    lifts = [Polygon(r).buffer(0) for r in (outer_wall or {}).get("lift_shafts_pdf_pts") or ()]
    said = [(kind, Point(x, y)) for kind, x, y in (outer_wall or {}).get("no_floor_names_pdf_pts") or ()]

    def no_floor(g):
        if sum(s.intersection(g).area for s in lifts) >= MOSTLY_A_LIFT * g.area or (
                g.area * m2 <= LARGEST_LIFT_SHAFT_M2 and any(k == "lift_shaft" and g.contains(p) for k, p in said)):
            return {"no_floor": "lift_shaft"}
        return {"no_floor": "void"} if any(k == "void" and g.contains(p) for k, p in said) else {}

    edge, thick, long = outline.boundary.buffer(1.0 / float(mm_per_pt)), THICKEST_OUTER_WALL_MM / 2.0 / float(mm_per_pt), 1000.0 / float(mm_per_pt)

    def outer_wall_itself(g):
        """A basement's wall can be thicker than any cupboard is wide: a strip no wider than one, that runs on and on along the outline."""
        return g.area * m2 >= LONG_STRIP_M2 and g.buffer(-thick, join_style=2).area <= 0.01 * g.area and g.buffer(0.01).intersection(edge).area > 0 and (
            g.intersection(outline.boundary.buffer(0.1)).length / 2.0 >= 8.0 * long)

    left = unary_union([g for g in getattr(left, "geoms", [left]) if not outer_wall_itself(g)])
    return [{"area_m2": round(g.area * m2, 2), "bounds_pdf_pts": [round(v, 1) for v in g.bounds], **no_floor(g)}
            for g in sorted(getattr(left, "geoms", [left]), key=lambda g: -g.area) if g.area * m2 >= MIN_UNREAD_M2]


ANOTHER_PART_MM = 6000.0


def house_outside_the_wall(outer_wall: Mapping[str, Any] | None, regions: Sequence[Mapping[str, Any]], openings: Sequence[Mapping[str, Any]],
                           mm_per_pt: float | None) -> list[str]:
    """Why the traced outer wall holds only part of the building: named rooms, or swinging doors, that stand outside it."""
    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE, _all_outdoors, outline_shape

    outline = outline_shape(outer_wall)
    if outline is None or not mm_per_pt or (outer_wall or {}).get("status") != "CANDIDATE":
        return []
    from shapely.geometry import LineString, Polygon, box

    found = []
    for r in regions or ():
        name = str(r.get("display_name") or "")
        if r.get("role") == "unclassified_enclosed_region" or not r.get("labels") or OUTDOOR_SPACE_RE.search(name) or _all_outdoors(name) or len(r.get("polygon_pdf_pts") or ()) < 3:
            continue
        shape = Polygon(r["polygon_pdf_pts"]).buffer(0)
        if shape.difference(outline.buffer(3)).area > 0.5 * shape.area:
            found.append(name)
    doors = sum(LineString(o["closed_line_pdf_pts"]).interpolate(0.5, normalized=True).distance(outline) * float(mm_per_pt) > 500.0
                for o in openings or () if o.get("detector") == "drawn_swing_arc" and o.get("closed_line_pdf_pts"))
    # other openings can be marked on a dimension line a few metres off the wall, so only one a building's width away tells of another part
    rooms = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if len(r.get("polygon_pdf_pts") or ()) >= 3]
    loose = [o for o in openings or () if o.get("detector") == "swing_between_solid_wall_ends"]
    for o in openings or ():
        if o.get("detector") != "drawn_swing_arc" and len(o.get("bounds_pdf_pts") or ()) == 4 and not (len(loose) == 1 and o is loose[0]):        # one leaf between two wall ends out there is a gate
            here = box(*o["bounds_pdf_pts"])
            doors += (here.distance(outline) * float(mm_per_pt) > ANOTHER_PART_MM and not any(s.distance(here) * float(mm_per_pt) < 500.0 for s in rooms))
    return found + ([f"{doors} opening{'s' if doors > 1 else ''}"] if doors else [])


def walls_above_the_low_side(ceilings: Sequence[Mapping[str, Any]], regions: Sequence[Mapping[str, Any]],
                             mm_per_pt: float | None) -> tuple[list[str], Optional[float]]:
    """Rooms with a sloping ceiling, and the wall they have above its low side: known only when every slope and its direction are printed."""
    import math

    sloping = [r for r in ceilings if r.get("ceiling_profile") == "raked"]
    shapes = {str(r.get("region_id")): r.get("polygon_pdf_pts") or () for r in regions or ()}
    extra: Optional[float] = 0.0 if mm_per_pt else None
    for row in sloping:
        ring, way, pitch = shapes.get(str(row.get("region_id"))) or (), row.get("falls_towards"), _num(row.get("pitch_degrees"))
        if extra is None or len(ring) < 3 or not way or not pitch:
            extra = None
            break
        axis, sign = (1 if way in ("top", "bottom") else 0), (1 if way in ("top", "left") else -1)
        low = min(sign * p[axis] for p in ring)
        for a, b in zip(ring, [*ring[1:], ring[0]]):
            above = (sign * a[axis] + sign * b[axis]) / 2.0 - low
            extra += math.dist(a, b) * above * math.tan(math.radians(pitch)) * (float(mm_per_pt) / 1000.0) ** 2
    return [str(r.get("display_name")) for r in sloping], extra


_PRINTED_FLOOR_AREA_RE = re.compile(r"(TOTAL |MAX\w* |MIN\w* )?FLOOR AREA\b[A-Z ()]{0,24}[=:\-\u2013]?\s*(\d{2,4}(?:\.\d{1,2})?)\s*M\s?[2\u00b2]", re.IGNORECASE)
PRINTED_AREA_TOLERANCE = 0.03


def printed_floor_area(text: str) -> float | None:
    """The floor area the sheet prints for its own plan, when it prints exactly one."""
    found = {float(m.group(2)) for m in _PRINTED_FLOOR_AREA_RE.finditer(" ".join(str(text or "").split())) if not m.group(1)}
    return found.pop() if len(found) == 1 else None


_FLOOR_NAME_RE = re.compile(r"(?:LOWER |UPPER )?(?:BASEMENT|GROUND|FIRST|SECOND|THIRD|FOURTH|FIFTH|LEVEL)\b[A-Z0-9 ]{0,14}", re.IGNORECASE)
_ITS_AREA_RE = re.compile(r"(?:A|AREA)?\s*[:=]?\s*(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{2,5}(?:\.\d+)?)\s*(?:M\s?[2\u00b2]|SQ\.?\s?M\.?)", re.IGNORECASE)


MOST_LEFT_OUT, MOST_LEFT_OUT_SHARE = 2, 0.125


def _swings_not_placed(audit: Mapping[str, Any] | None) -> list[Mapping[str, Any]]:
    return [a for a in (audit or {}).get("abstained_arcs") or () if a.get("reason") not in ("wall_gap_claimed_twice", "cupboard_door", "no_leaf_drawn", "pivot_screen", "small_part_open_leaf", "shower_screen", *NOT_MISSED)]


def rooms_with_a_door_not_placed(audit: Mapping[str, Any] | None, regions: Sequence[Mapping[str, Any]], mm_per_pt: float) -> list[str]:
    """The room, or "" for none, at each door swing or sliding panel the plan draws that no wall opening was found for."""
    from shapely.geometry import Point, Polygon

    rooms = [(Polygon(r["polygon_pdf_pts"]).buffer(0), str(r.get("display_name") or "")) for r in regions or () if len(r.get("polygon_pdf_pts") or ()) >= 3]
    found = []
    for swing in _swings_not_placed(audit):
        ends = [swing.get("centre_pdf_pts"), *(swing.get("swing_ends_pdf_pts") or ())]
        ends = [e for e in ends if e and len(e) == 2]
        at = Point(sum(e[0] for e in ends) / len(ends), sum(e[1] for e in ends) / len(ends)) if ends else None
        away, name = min(((p.distance(at) * mm_per_pt, n) for p, n in rooms), default=(1e9, "")) if at else (1e9, "")
        found.append(name if away <= 500.0 and not re.search(r"no name on plan|unlabelled", name, re.IGNORECASE) else "")
    return found + [""] * len((audit or {}).get("sliding_panels_without_a_name") or ())


def openings_seen_but_not_placed(audit: Mapping[str, Any] | None, placed: int) -> int:
    """Door swings and sliding panels the plan draws that no wall opening was found for, when they are too many to call the count complete; else 0."""
    left = len(_swings_not_placed(audit)) + len((audit or {}).get("sliding_panels_without_a_name") or ())
    return left if left > MOST_LEFT_OUT or (left and left / (left + placed) > MOST_LEFT_OUT_SHARE) else 0


def floor_only_partly_read(words: Sequence[Sequence[Any]], regions: Sequence[Mapping[str, Any]], outline_m2: float | None) -> dict[str, Any] | None:
    """A floor named with its area on the drawing itself, in no space traced and far larger than the outline: only a corner of that floor was read."""
    from shapely.geometry import MultiPoint, Point, Polygon

    rooms = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if len(r.get("polygon_pdf_pts") or ()) >= 3]
    if not rooms:
        return None
    read = max(outline_m2 or 0.0, sum(float(r.get("area_m2") or 0.0) for r in regions))
    lines: dict[tuple, list] = {}
    for w in words or ():
        if len(w) >= 7:
            lines.setdefault((w[5], w[6]), []).append(w)
    said = [(" ".join(str(w[4]) for w in ws), ((min(w[0] for w in ws) + max(w[2] for w in ws)) / 2.0, (min(w[1] for w in ws) + max(w[3] for w in ws)) / 2.0),
             min(max(w[2] for w in ws) - min(w[0] for w in ws), max(w[3] for w in ws) - min(w[1] for w in ws))) for ws in lines.values()]
    drawing = MultiPoint([p for r in rooms for p in r.exterior.coords]).envelope                    # a table of areas stands beside the drawing, not in it
    names = [(t, at, high) for t, at, high in said if _FLOOR_NAME_RE.fullmatch(t.strip())]
    found = []
    for t, at, _high in said:
        m = _ITS_AREA_RE.fullmatch(t.strip())
        if not m or not drawing.contains(Point(at)) or any(r.contains(Point(at)) for r in rooms):
            continue
        area = float(m.group(1).replace(",", ""))
        near = [(math.dist(at, q), n) for n, q, high in names if math.dist(at, q) <= 2.5 * max(high, 4.0)]
        if near and area >= 50.0 and area > 1.35 * read:
            found.append({"name": min(near)[1].strip(), "area_m2": area})
    return max(found, key=lambda f: f["area_m2"]) if found else None


_LEVELS_PLAN_RE = re.compile(
    r"(?:TYPICAL )?LEVELS? (\d{1,2}(?: ?(?:,|&|AND|TO|-|\u2013) ?(?:LEVEL )?\d{1,2})+)(?: \(?TYPICAL\)?)?(?: (?:GA|FLOOR|GENERAL ARRANGEMENT))? PLANS?", re.IGNORECASE)


def levels_on_one_plan(lines: Sequence[str]) -> tuple[int, ...]:
    """The levels one plan stands for when its title names several ("LEVEL 1, 2 & 3 PLAN", "Level 1-3 (Typical) GA Plan")."""
    found = set()
    for line in lines:
        m = _LEVELS_PLAN_RE.fullmatch(" ".join(str(line).split()))
        if not m:
            continue
        levels: list[int] = []
        for joint, number in re.findall(r"(^|,|&|AND|TO|-|\u2013) ?(?:LEVEL )?(\d{1,2})", m.group(1).upper()):
            n = int(number)
            levels += range(levels[-1] + 1, n + 1) if joint in ("TO", "-", "\u2013") and levels and n > levels[-1] else [n]
        found.add(tuple(dict.fromkeys(levels)))
    return found.pop() if len(found) == 1 else ()


A_ROOM_NOT_READ_M2 = 10.0
SMALL_SHARE = 0.02             # what is missing changes a total by no more than this: the total is an estimate, not held


def _hold(row: dict[str, Any], why: str, share: float | None = None) -> None:
    """Say what is wrong with a total. It is held for review, unless the most it can be out by is known and small."""
    small = share is not None and share <= SMALL_SHARE
    if not small:
        row["status"] = REVIEW
    elif row["status"] == MEASURED:
        row["status"] = ESTIMATE
    row["note"] = f"{why}{f' (no more than {max(share * 100, 0.1):.1f}% of it)' if small else ''}. {row['note']}".strip()


_ROOFED_RE = re.compile(r"\b(?:PORCH|PORTICO|ALFRESCO|VERANDAH?|CARPORT|LOGGIA)\b", re.IGNORECASE)      # by their name, under a roof


def _share_still_in_the_walls(key: str, openings: Sequence[Mapping[str, Any]], tags_not_read: Sequence[Mapping[str, Any]], wall_m2: float | None) -> float | None:
    """The most a wall area can be out by for the doors and windows that are not taken out of it."""
    if not wall_m2:
        return None
    faces = 2 if key == "inner_wall" else 1
    m2 = 0.0
    for o in openings:
        if _num(o.get("opening_area_m2")) or (key == "outer_wall" and o.get("wall_location") == "internal"):
            continue
        wide = _num(o.get("takeoff_width_mm")) or _num(o.get("geometric_width_mm"))
        if not wide:
            return None
        m2 += wide / 1000.0 * 2.4 * faces
    for row in tags_not_read:
        if key == "outer_wall" and row.get("kind") != "window":
            continue
        # one the plan tags and nobody read: as big as a wide window, or a wide door
        m2 += max(0, int(row["tags_printed"]) - int(row["openings_read"])) * (4.5 if row.get("kind") == "window" else 2.2) * faces
    return m2 / wall_m2


def _windows_at_the_standard_height(rows: Sequence[dict[str, Any]], openings: Sequence[Mapping[str, Any]]) -> None:
    """Every quantity resting on a window height the plans do not give says so, and is no more than an estimate."""
    from pb_residential_heights_ceilings import STANDARD_WINDOW_HEIGHT_MM, window_height_is_assumed

    assumed = [o for o in openings if window_height_is_assumed(o)]
    outside = [o for o in assumed if o.get("wall_location") != "internal"]
    rests = {"inner_wall": assumed, "glass": assumed, "outer_wall": outside, "reveals": outside, "sills": outside, "architrave": assumed, "paint.trims": assumed}
    for r in rows:
        on = r["of"] if r["key"].startswith("insulation.") or r["of"] in rests else r["key"]
        some = rests.get(on)
        if not some or r["quantity"] is None:
            continue
        if r["status"] == MEASURED:
            r["status"] = ESTIMATE
        if r["key"] in rests:
            many = len(some) > 1
            r["note"] = (f"{len(some)} window{'s' if many else ''} with no height to read {'are' if many else 'is'} taken at the standard {STANDARD_WINDOW_HEIGHT_MM:,.0f} mm high: "
                         f"check {'them' if many else 'it'}. {r['note']}").strip()


def openings_still_in_the_walls(openings: Sequence[Mapping[str, Any]], tags_not_read: Sequence[Mapping[str, Any]] = ()) -> dict[str, str]:
    """Why a wall area still holds some door or window, for the inside and the outside walls. Empty when every one is out."""
    out = {}
    for key, elsewhere in (("inner_wall", None), ("outer_wall", "internal")):
        bare = [o for o in openings if not _num(o.get("opening_area_m2")) and (elsewhere is None or o.get("wall_location") != elsewhere)]
        said = []
        if bare:
            wide = sum(_num(o.get("takeoff_width_mm")) or _num(o.get("geometric_width_mm")) or 0.0 for o in bare) / 1000.0
            said.append(f"{len(bare)} opening{'s' if len(bare) > 1 else ''} {'have' if len(bare) > 1 else 'has'} no height on the plans"
                        + (f" ({wide:,.1f} m wide in total)" if wide else "") + ", so nothing is taken out for "
                        + ("them" if len(bare) > 1 else "it"))
        for row in tags_not_read:
            if key == "outer_wall" and row.get("kind") != "window":
                continue                                           # an unread door may well be an inside one
            said.append(f"The plan tags {row['tags_printed']} {row['kind']}s and {row['openings_read']} were read"
                        + (f" ({', '.join(row['tags_without_an_opening'][:6])} not found)" if row.get("tags_without_an_opening") else ""))
        if said:
            out[key] = ". ".join(said)
    return out


def _covered_floor_under_roof(names: Sequence[str], roof: Mapping[str, Any], regions: Sequence[Mapping[str, Any]], mm_per_pt: Any) -> float:
    """The floor under the roof plan's own patios and porches of these names that no traced space already covers, or 0 unless all are found."""
    from shapely.geometry import Polygon

    if not mm_per_pt:
        return 0.0
    k = float(mm_per_pt) / 1000.0
    traced = [Polygon([(x * k, y * k) for x, y in r["polygon_pdf_pts"]]).buffer(0) for r in regions if len(r.get("polygon_pdf_pts") or ()) >= 3]
    total, left = 0.0, [n.upper() for n in names]
    for c in (roof.get("roof_plan_reading") or {}).get("covered_outside") or ():
        shape = Polygon(c["outline_m"]).buffer(0)
        if c.get("name") in left and all(shape.intersection(t).area < 0.3 * shape.area for t in traced):
            left.remove(c["name"])
            total += shape.area
    return 0.0 if left else round(total, 2)


_NICHE_RE = re.compile(r"(?:(?:SHOWER|TILED?|WALL)\s+)?NICHE(?:\s+TO(?:\s+SHOWER)?)?", re.IGNORECASE)


def niches_on_the_plan(words: Sequence[Sequence[Any]]) -> int:
    """Niches labelled on the floor plan: a line that says only "NICHE", never a note about niches."""
    lines: dict[tuple[Any, Any], list[str]] = {}
    for w in words:
        if len(w) >= 7:
            lines.setdefault((w[5], w[6]), []).append(str(w[4]))
    return sum(1 for line in lines.values() if _NICHE_RE.fullmatch(" ".join(line)))


LARGEST_BEDROOM_M2 = 40.0
_BEDROOM_RE = re.compile(r"\bBED|\bMASTER\b")
_LIVED_IN_RE = re.compile(r"LIV|KIT|DIN|HALL|ENTRY|FAMILY|LOUNGE|STUD|RUMPUS")


def _too_big_for_a_bedroom(region: Mapping[str, Any]) -> bool:
    """A space with a bedroom's name and more floor than any bedroom has is several rooms run together."""
    name = str(region.get("display_name") or "").upper()
    return bool(_BEDROOM_RE.search(name)) and not _LIVED_IN_RE.search(name) and (_num(region.get("area_m2")) or 0.0) > LARGEST_BEDROOM_M2


def _outline_is_broken(region: Mapping[str, Any]) -> bool:
    """The outline crosses itself so that the measuring steps see only part of the room, or none of it."""
    from shapely import make_valid
    from shapely.geometry import Polygon

    from pb_residential_materials_measurements import _polygon_from_region

    points = region.get("polygon_pdf_pts") or ()
    if len(points) < 3 or (drawn := Polygon(points)).is_valid:
        return False
    read = _polygon_from_region({"polygon_pdf_pts": points})
    return read is None or read.area < 0.98 * make_valid(drawn).area


APARTMENT_STOREYS = 3


def _slabs_listed_between(said: Mapping[str, Any], storeys: int) -> bool:
    return storeys >= APARTMENT_STOREYS or bool(storeys > 1 and said.get("concrete_page") and not said.get("timber_page"))


def upper_slab_to_price(slab: Mapping[str, Any], *, stands_on_a_storey: bool, storeys: int) -> float | None:
    """The concrete floor over the storey below, with its balconies: priced unless the plans name timber floors."""
    said, own = slab.get("floors_between_storeys") or {}, slab.get("upper_slab") or {}
    if not own or not stands_on_a_storey or said.get("timber_page") or not _slabs_listed_between(said, storeys):
        return None
    return round(own["net_m2"] + own["balconies_m2"], 3)


def _floor_over_another_storey(t: "_Rows", slab: Mapping[str, Any], *, stands_on_a_storey: bool, storeys: int) -> None:
    """The slab this floor stands on, over the storey below it.

    A house of two storeys may have a timber floor, so it gets a line only where its plans name concrete ones. A taller building always gets the area,
    held until the plans or the estimator say what it is made of."""
    said, own = slab.get("floors_between_storeys") or {}, slab.get("upper_slab") or {}
    concrete, timber = said.get("concrete_page"), said.get("timber_page")
    if not stands_on_a_storey or not _slabs_listed_between(said, storeys):
        return
    net = _num(own.get("net_m2"))
    out = _num(own.get("openings_m2")) or 0.0
    basis = "Measured to the outside of the walls. " + (f"{out:,.1f} m² of openings taken out ({', '.join(own['opening_names'][:6]).lower()})" if out else
                                                        "No stair, lift or shaft opening was found to take out") + (". Not in the priced quote" if timber else "")
    if net is None:
        why = "The outside wall did not close on this floor, so the slab under it is not measured"
    elif concrete and not timber:
        why = f"The plans name concrete floor slabs (PDF page {concrete}). {basis}"
    elif concrete:
        why = f"The plans name both concrete slabs (PDF page {concrete}) and timber floors (PDF page {timber}), so check which this is. {basis}"
    else:
        why = f"The plans do not say whether the floors between storeys are concrete{f'; they name timber floors on PDF page {timber}' if timber else ''}. {basis}"
    status = MEASURED if concrete and not timber else REVIEW
    t.add("slab_between", "Slab", "Floor slab over the storey below", net, "m²", ("Concreting",), status=status, always=True, note=why)
    if net is None:
        return
    balconies = own.get("balconies_m2") or 0.0
    t.add("slab_balcony", "Slab", "Balcony slabs, outside the walls", balconies, "m²", ("Concreting",), status=status,
          note=f"{own.get('balcony_count')} balcon{'y' if own.get('balcony_count') == 1 else 'ies'}, inside their balustrades or edges. Not in the floor slab above")
    t.add("slab_upper_edge", "Slab", "Edge of the upper floor slab", own.get("edge_lm"), "lm", ("Concreting",), status=status if status == REVIEW else ESTIMATE,
          note="Round the outside of the walls and balconies. Edges of the openings are not in it")
    if (thick := _num(own.get("thickness_mm"))):
        whose = f"{thick:,.0f} mm thick, printed on PDF page {own['thickness_page']}" if own.get("thickness_page") else f"{thick:,.0f} mm thick, the thickness you entered"
        t.add("slab_upper_volume", "Slab", "Upper floor concrete", (net + balconies) * thick / 1000.0, "m³", ("Concreting",), status=status if status == REVIEW else ESTIMATE,
              note=f"{whose}, with the balconies. Beams, thickenings and waste are not in it")
        t.add("slab_upper_mesh", "Slab", "Upper floor reinforcement, one layer", net + balconies, "m²", ("Concreting",), status=status if status == REVIEW else ESTIMATE,
              note="The area to cover once. Take the bars, layers and laps from the structural drawings")


_MARKED_EXISTING_RE = re.compile(r"(?:(?:EX|EXIST|EXISTING)(?:\.\s*|\s+)|\(E\)\s*)[A-Z]", re.IGNORECASE)


def marked_existing(name: Any) -> bool:
    """A room an alteration plan names as existing: "EX. BED 2". Two spaces read as one are existing only when both are."""
    return all(_MARKED_EXISTING_RE.match(part.strip()) for part in str(name or "").split(" / "))


def _existing_and_new(t: "_Rows", key: str, section: str, what: str, rooms: Sequence[tuple[Any, float | None]]) -> None:
    """On an alteration plan, how much of a total stands in rooms marked existing and how much in the others."""
    old = sum(area or 0.0 for name, area in rooms if marked_existing(name))
    if not old:
        return
    if all(marked_existing(name) or "NO NAME ON PLAN" in str(name).upper() for name, _area in rooms):
        t.add(f"{key}.existing", section, f"{what} in rooms marked existing", sum(area or 0.0 for _name, area in rooms), "m²", (), kind="same", of=key,
              note="The plan names every room it names as existing, so the halls and cupboards between them are counted with them. Take it off the total if no work is done there")
        return
    t.add(f"{key}.existing", section, f"{what} in rooms marked existing", old, "m²", (), kind="same", of=key,
          note="The plan names these rooms as existing. Take them off the total if no work is done there")
    t.add(f"{key}.new", section, f"{what} in new or altered rooms", sum(area or 0.0 for name, area in rooms if not marked_existing(name)), "m²", (),
          kind="same", of=key, note="Every room the plan does not mark as existing")


def _party_wall(t: "_Rows", found: Mapping[str, Any] | None) -> None:
    if not found or not found.get("party_wall_lm"):
        return
    sizes = " and ".join(f"{a:g}" for a in found["home_areas_m2"])
    t.add("party_wall", "Framing", "Party wall between homes", found["party_wall_lm"], "lm", (), status=ESTIMATE, kind="same", of="frame.inner",
          note=f"{found['homes']} homes on this floor, {sizes} m² of rooms. Measured where one home's rooms face the other's across one wall. "
               "It is already in the inside walls, so do not add it. It needs its own fire and sound rated build")


def _stairs_drawn(t: "_Rows", found: Mapping[str, Any] | None) -> None:
    if not found:
        return
    part_drawn = found["risers"] < 10 and not found["printed"]          # fewer than climb a storey: the rest is drawn elsewhere, or is a few steps
    flights = f"{found['stairs']} stair{'s' if found['stairs'] != 1 else ''}, {found['flights']} flight{'s' if found['flights'] != 1 else ''}"
    basis = "Printed on the plan" if found["printed"] else "Counted from the lines drawn on the plan" + (
        f", with {found['printed_on']} read from the sizes printed on it" if found["printed_on"] else "")
    note = f"{basis}: {flights}" + (". Fewer than climb a storey, so check whether the rest is drawn on another sheet" if part_drawn else "")
    if found.get("drawn_on_two_floors"):
        note += ". This sheet draws two floors, and a stair shown on both is counted once"
    status = MEASURED if found["printed"] else ESTIMATE
    t.add("stair_risers", "Stairs", "Stair risers", found["risers"], "No.", ("Carpentry",), status=status, note=note)
    t.add("stair_treads", "Stairs", "Stair treads", found["treads"], "No.", ("Carpentry",), status=status,
          note=f"{' and '.join(f'{g:,}' for g in found['going_mm'])} mm going. Landings and winders are not in it")
    t.add("stair_rail", "Stairs", "Handrail, one side of the flights", found["rail_lm"], "lm", ("Carpentry",), status=ESTIMATE,
          note=("On the slope, at the printed riser heights" if found["printed"] else "On the slope, taking 180 mm a riser") + ". Rails round landings and openings are not in it")


def build_takeoff_schedule(takeoff: Mapping[str, Any], *, regions: Sequence[Mapping[str, Any]] = (),
                           outer_wall: Mapping[str, Any] | None = None, stairs: Sequence[Mapping[str, Any]] = (),
                           unread_rooms: Sequence[str] = (), entered_wall_height_mm: float | None = None,
                           printed_floor_area_m2: float | None = None, partly_read: Mapping[str, Any] | None = None, openings_left_out: int = 0, doors_not_placed: Sequence[str] = (), windows_short: tuple[int, int] = (0, 0), scale_unconfirmed: bool = False,
                           openings: Sequence[Mapping[str, Any]] = (), storeys_may_overlap: bool = False,
                           tags_not_read: Sequence[Mapping[str, Any]] = (), bulkheads: Mapping[str, Any] | None = None,
                           niches: int = 0, printed_outdoors: Mapping[str, Any] | None = None, stands_on_the_ground: bool = False,
                           floor_above_past_m2: float = 0.0, stands_on_a_storey: bool = False, storeys_in_building: int = 0,
                           basement_past_the_floor_above_m2: float = 0.0, under_ground: bool = False) -> dict[str, Any]:
    """Every quantity of one storey, in order, with each surface counted once and every sum checked."""
    from pb_residential_heights_ceilings import OPENING_HEIGHT_KINDS, opening_height_kind

    m = takeoff.get("measurements") or {}
    w = m.get("wall_measurements") or {}
    roof_ext = takeoff.get("roof_and_exterior") or {}
    roof, junction, outside = (roof_ext.get(k) or {} for k in ("roof_and_drainage", "ceiling_wall_junctions", "external_finishes"))
    trades = takeoff.get("complete_trades") or {}
    split, slab, wet = (trades.get(k) or {} for k in ("wall_tiling_and_painting_split", "slab_and_siteworks", "waterproofing"))
    detail = trades.get("roof_details_and_insulation") or {}
    joinery, steel = trades.get("detailed_cabinetry") or {}, trades.get("bracing_and_steel") or {}
    points = trades.get("electrical_and_plumbing") or {}
    sk, arch, fr, cab = (takeoff.get(k) or {} for k in ("skirting", "architraves", "framing", "cabinetry"))
    t, checks = _Rows(), []
    add = t.add
    # a room whose outline crosses itself cannot be measured: it is said to be missing, never left out in silence
    unread_rooms = [*unread_rooms, *(str(r.get("display_name")) for r in regions if r.get("role") == "named_region" and (_outline_is_broken(r) or _too_big_for_a_bedroom(r)))]

    # Floors. A cupboard measured inside its room is not listed again.
    floors = [r for r in m.get("floor_measurements") or () if not r.get("included_in_parent_figured_region_id")]
    courts = [r for r in floors if r.get("open_to_sky")]
    voids = [r for r in floors if r.get("void_to_below")]
    floors = [r for r in floors if not r.get("open_to_sky") and not r.get("void_to_below")]
    outside_floors = [r for r in floors if r.get("outdoors")]
    floors = [r for r in floors if not r.get("outdoors")]
    by_finish = {k: v for k, v in (m.get("floor_totals_by_finish_m2") or {}).items() if v}
    if floors:
        total = sum(_num(r.get("finished_installation_area_m2")) or 0.0 for r in floors)
        no_area = [str(r.get("display_name") or r.get("region_id") or "unnamed room") for r in floors if _num(r.get("finished_installation_area_m2")) is None]
        from pb_residential_wall_envelope import OUTDOOR_SPACE_RE
        outdoors = [(str(r.get("display_name")), _num(r.get("finished_installation_area_m2"))) for r in floors if OUTDOOR_SPACE_RE.search(str(r.get("display_name") or ""))]
        outdoors = [(name, area) for name, area in outdoors if area]
        said_outdoors = (f"Includes {sum(a for _n, a in outdoors):,.1f} m² outdoors: " + ", ".join(f"{n} {a:,.1f}" for n, a in outdoors[:6]) + ". ") if outdoors else ""
        add("floor", "Floors", "Total floor area", total, "m²", (), status=REVIEW if no_area else MEASURED,
            note=(f"No floor area could be measured in: {', '.join(no_area[:6])}. " if no_area else "") + said_outdoors + "Inside wall faces, with the lap under the plaster and at doorways")
        for finish, area in sorted(by_finish.items(), key=lambda p: -p[1]):
            unknown = finish in ("unspecified", "unknown", "")
            if finish.startswith("mixed:"):
                add(f"floor.{finish}", "Floors", f"{' and '.join(finish[6:].split('+')).capitalize()} in one open room", area, "m²", (), kind="part", of="floor", status=REVIEW,
                    note="The plan prints both finishes in this room and does not draw where one stops. Measure the change on site or ask, then split this area")
                continue
            parted = [str(r.get("display_name")) for r in floors if finish in (r.get("finish_shares") or {})]
            trade = "Tiling" if "til" in finish else "Concreting" if finish in ("concrete", "epoxy") else "Flooring"
            add(f"floor.{finish or 'unspecified'}", "Floors", "Finish not printed on the plan" if unknown else f"{_words(finish).capitalize()} floor",
                area, "m²", (trade,), kind="part", of="floor", **({"status": ESTIMATE} if parted else {}),
                note="The area is measured. Choose the finish before ordering" if unknown
                else f"{', '.join(parted[:3])} has two finishes, parted at the line drawn between its walls. Check where the change falls" if parted else "")
        _existing_and_new(t, "floor", "Floors", "Floor", [(r.get("display_name"), _num(r.get("finished_installation_area_m2"))) for r in floors])
        checks += [_check("Floor finishes add up to the floor total", total, list(by_finish.values()), "m²")]
    elif regions and not (courts or voids or outside_floors):
        for key, section, item, who in (("floor", "Floors", "Total floor area", ()), ("ceiling", "Ceilings", "Total ceiling area", ("Plastering", "Painting"))):
            if key == "floor" or not m.get("ceiling_measurements"):
                add(key, section, item, None, "m²", who, always=True, note="Spaces were found on this plan, but none could be named or measured as a room")
    if outside_floors:
        tiled = _num((m.get("outdoor_floor_totals_by_finish_m2") or {}).get("tiles")) or 0.0
        sizes = [(str(r.get("display_name")), _num(r.get("finished_installation_area_m2"))) for r in outside_floors]
        unsized = [n for n, a in sizes if a is None]
        mixed_ids = {str(r.get("region_id")) for r in regions if r.get("more_than_the_deck")}
        mixed = [f"{r.get('display_name')} {_num(r.get('finished_installation_area_m2')) or 0.0:,.1f} m²" for r in outside_floors if str(r.get("region_id")) in mixed_ids]
        add("outdoor_floor_read", "Floors", "Outdoor floor: decks, porches and balconies", sum(a or 0.0 for _n, a in sizes), "m²", (), status=REVIEW if unsized or mixed else MEASURED,
            note=(f"{', '.join(mixed[:4])} takes in an open lobby or the space beside the deck, and the plan does not draw where one stops: check it. " if mixed else "") + (f"No area could be measured in: {', '.join(unsized[:6])}. " if unsized else "") + ", ".join(f"{n} {a:,.1f}" for n, a in sizes[:6] if a)
                 + ". Not in the floor total" + ("" if tiled else ". Not in the price: choose the decking, paving or tiles"))
        add("outdoor_floor_read.tiles", "Floors", "Tiled outdoor floor", tiled, "m²", ("Tiling",), kind="part", of="outdoor_floor_read")

    add("open_court", "Floors", "Courtyard ground, open to the sky", sum(_num(r.get("raw_polygon_area_m2")) or 0.0 for r in courts), "m²", (),
        note="Left out of the floor and ceiling totals")

    add("void", "Floors", "Void, open to the floor below", sum(_num(r.get("raw_polygon_area_m2")) or 0.0 for r in voids), "m²", (),
        note="Left out of the floor total")

    # Ceilings, measured on their own and never copied from the floor.
    ceilings = [r for r in m.get("ceiling_measurements") or () if not r.get("outdoors")]
    open_above = [str(r.get("display_name")) for r in m.get("ceiling_measurements") or () if r.get("outdoors") and not _ROOFED_RE.search(str(r.get("display_name") or ""))]
    add("ceiling_outdoor", "Ceilings", "Outdoor ceiling: porches, balconies and covered decks", m.get("outdoor_ceiling_area_m2"), "m²", ("Cladding", "Painting"),
        status=REVIEW if open_above else ESTIMATE, note="Not in the ceiling total." + (
            f" Keep it only where there is a roof or a floor above: {', '.join(open_above[:6])}" if open_above else " A porch, alfresco or verandah is taken as lined under its roof"))
    if ceilings:
        unread = [str(r.get("display_name")) for r in ceilings if _num(r.get("measured_ceiling_area_m2")) is None]
        known = sum(_num(r.get("measured_ceiling_area_m2")) or 0.0 for r in ceilings)
        add("ceiling", "Ceilings", "Total ceiling area", None if unread else known, "m²", ("Plastering", "Painting"), always=True,
            note=f"Ceiling shape not settled in: {', '.join(unread)}. Settled so far: {known:.2f} m²" if unread else "Sloped ceilings on the slope")
        shapes: dict[str, float] = {}
        for r in ceilings:
            if (area := _num(r.get("measured_ceiling_area_m2"))):
                shapes[str(r.get("ceiling_profile") or "flat")] = shapes.get(str(r.get("ceiling_profile") or "flat"), 0.0) + area
        if len(shapes) > 1 and not unread:
            for shape, area in sorted(shapes.items(), key=lambda p: -p[1]):
                add(f"ceiling.{shape}", "Ceilings", f"{_words(shape).capitalize()} ceilings", area, "m²", (), kind="part", of="ceiling")
        if not unread:
            _existing_and_new(t, "ceiling", "Ceilings", "Ceiling", [(r.get("display_name"), _num(r.get("measured_ceiling_area_m2"))) for r in ceilings])
        checks.append(_check("Rooms add up to the ceiling total", m.get("known_ceiling_projection_subtotal_m2"),
                             [r.get("measured_ceiling_area_m2") for r in ceilings], "m²"))

    drops = bulkheads or {}
    add("bulkheads", "Ceilings", "Bulkheads", drops.get("total_length_lm"), "lm", ("Plastering",), status=ESTIMATE,
        note=f"{drops.get('bulkhead_count')} drawn, {drops.get('printed_depth_mm')} mm deep. Their faces are not in the ceiling or wall areas")

    # Internal walls: one lining, then who finishes it.
    if w:
        net, gross, cut = (w.get(k) for k in ("total_net_wall_area_m2", "total_gross_wall_area_m2", "total_opening_deduction_m2"))
        why = "" if net is not None else "No wall height is printed on the plan, so wall areas are held"
        high_rooms, extra = walls_above_the_low_side(ceilings, regions, m.get("mm_per_pt") or takeoff.get("mm_per_pt"))
        basis = why or f"{gross:,.2f} m² before openings, less {cut:,.2f} m² of doors and windows"
        if high_rooms and not why:
            basis += (f". Measured to the standard ceiling height: the walls also run up under the sloping ceiling in {', '.join(high_rooms)}"
                      + (f", about {extra:,.1f} m² more if the low side is at the standard height" if extra else ". Check the sections for that height"))
        add("inner_wall", "Internal walls", "Total internal wall area, openings taken out", net, "m²", ("Plastering",), always=True,
            note=basis, **({"status": ESTIMATE} if high_rooms and not why else {}))
        for key, item, field in (("dry", "Dry rooms", "internal_dry_plasterboard_net_m2"), ("wet", "Wet rooms", "internal_wet_area_net_m2"),
                                 ("garage", "Garage", "internal_garage_net_m2")):
            add(f"inner_wall.{key}", "Internal walls", item, w.get(field), "m²", (), kind="part", of="inner_wall")
        tiled, painted = split.get("internal_wall_tiling_m2"), split.get("total_internal_wall_painting_m2")
        said = str(split.get("wall_tiling_status") or "MEASURED")
        tile_status = MEASURED if "MEASURED" in said else ESTIMATE if said.startswith("ESTIMATED") else REVIEW
        named_on = split.get("wall_tiles_named_on_pages") or ()
        named = f"PDF page{'s' if len(named_on) > 1 else ''} {', '.join(str(p) for p in named_on)} name{'' if len(named_on) > 1 else 's'} wall tiles but not how far they run"
        guessed = split.get("wall_tiling_basis") == "full_height_tiles_in_bath_and_ensuite_per_drawings" and tile_status == REVIEW and named_on
        said_nothing = split.get("wall_tiling_status") == "NOT_SHOWN_ON_PLAN" and not _num(tiled) and _num(w.get("internal_wet_area_net_m2"))
        add("inner_wall.tiled", "Internal walls", "Wall tiles", tiled, "m²", ("Tiling",), kind="same", of="inner_wall", status=tile_status,
            note=f"{named}. This takes the bathrooms and ensuites as tiled to the ceiling" if guessed else _words(split.get("wall_tiling_basis")))
        add("inner_wall.painted", "Internal walls", "Painted walls, tiles taken out", painted, "m²", ("Painting",), kind="same", of="inner_wall",
            status=tile_status, note=(f"{named}, so none are taken out" if named_on else "The plan says nothing about wall tiles, so none are taken out") if said_nothing else
            f"{named}. The tiles taken out are for bathrooms and ensuites tiled to the ceiling" if guessed else "")
        checks += [_check("Internal walls less openings give the net area", net, [gross, -(_num(cut) or 0.0)], "m²") if net is not None else None,
                   _check("Dry, wet and garage walls add up to the net area", net,
                          [w.get(k) for k in ("internal_dry_plasterboard_net_m2", "internal_wet_area_net_m2", "internal_garage_net_m2")], "m²"),
                   _check("Tiled and painted walls add up to the net area", net, [tiled, painted], "m²") if split and net is not None else None]
        if w.get("rooms") and gross is not None:
            checks.append(_check("Rooms add up to the internal wall total", net, [r.get("net_wall_area_m2") for r in w["rooms"]], "m²"))

        # External walls: one face, then what goes on and behind it.
        net, gross, cut, run = (w.get(k) for k in ("external_wall_net_area_m2", "external_wall_gross_area_m2",
                                                   "external_wall_opening_deduction_m2", "exterior_perimeter_m"))
        untraced = w.get("exterior_perimeter_basis") == "outer_wall_line_not_traced"
        rise = _num(w.get("external_wall_floor_to_floor_mm"))
        outline = w.get("exterior_perimeter_basis") == "room_union_envelope"
        check_run, check_net = (w.get(k) if untraced else None for k in ("review_outside_wall_run_m", "review_outside_wall_net_area_m2"))
        to_check = "The drawn outer wall line did not close. Taken round the rooms that were read, so check it before use"
        add("outer_run", "External walls", "Outside wall length", check_run if untraced else run, "m", (), always=True,
            status=REVIEW if untraced else ESTIMATE if outline else MEASURED,
            note=to_check if untraced else
                 "From the outline round the rooms" if outline else "From the drawn outer wall")
        add("outer_wall", "External walls", "Total external wall area, openings taken out", check_net if untraced else net, "m²", ("Cladding", "Painting"), always=True,
            status=REVIEW if untraced else ESTIMATE if outline or rise else MEASURED,
            note=f"{to_check}. {_num(w.get('review_outside_wall_opening_deduction_m2')) or 0.0:,.2f} m² of doors and windows taken out" if check_net is not None else (f"No ceiling height is printed, so this runs from this floor's level to the next one's, {rise:,.0f} mm. " if rise and net is not None else "") + (f"{gross:,.2f} m² before openings, less {cut:,.2f} m² of doors and windows. " if gross is not None and cut is not None else "") + "Finish: "
                 f"{_words(outside.get('primary_cladding_system')) or 'not printed'}" if net is not None else
                 "Held until the outside wall length and the wall height are both known")
        if under_ground and net is not None and not _num(cut):          # no door or window in it: earth on the other side
            row = next(r for r in t.rows if r["key"] == "outer_wall")
            row["trades"], row["note"] = ["Concreting", "Waterproofing"], re.sub(r"\. Finish: .*$", "", row["note"]) + ". Below ground: choose how it is built and waterproofed, with no cladding or paint outside"
        if net is not None:
            checks.append(_check("External walls less openings give the net area", net, [gross, -(_num(cut) or 0.0)], "m²"))

    # Doors and windows: one row for each kind, never a count and its parts in the same trade.
    gates = {str(o.get("opening_id")): o["detector"] for o in openings or () if o.get("detector") == "swing_between_solid_wall_ends"}
    openings = [o for o in takeoff.get("openings") or ()]
    if openings:
        kinds: dict[str, int] = {}
        for o in openings:
            kinds[str(o.get("opening_category") or "opening")] = kinds.get(str(o.get("opening_category") or "opening"), 0) + 1
        add("openings", "Doors and windows", "Total openings", len(openings), "No.", ())
        for kind, n in sorted(kinds.items(), key=lambda p: (p[0] != "window", -p[1])):
            glass = any(k in kind for k in ("window", "stacker", "bifold", "sliding_door", "glaz"))
            add(f"openings.{kind}", "Doors and windows", f"{_words(kind).capitalize()}s" if not kind.endswith("s") else _words(kind).capitalize(), n, "No.",
                ("Glazing",) if glass else () if "passage" in kind else ("Carpentry",), kind="part", of="openings")
        ids = [str(o.get("opening_id")) for o in openings]
        checks.append({"check": "No opening is listed twice", "total": len(ids), "sum_of_parts": len(set(ids)), "difference": len(set(ids)) - len(ids),
                       "unit": "No.", "passed": len(ids) == len(set(ids))})
    from pb_residential_opening_takeoff import add_opening_rows, note_the_schedule_check
    checks += add_opening_rows(add, openings, measured=MEASURED, estimate=ESTIMATE, review=REVIEW)
    note_the_schedule_check(t.rows, takeoff.get("opening_schedule_check") or {})
    high = takeoff.get("high_windows") or ()
    if high:
        sizes = " and ".join(sorted({f"{h['width_mm']:g} wide x {h['height_mm']:g} high" for h in high}))
        add("high_windows", "Doors and windows", "High windows over the openings below", len(high), "No.", ("Glazing",),
            status=MEASURED if all(h["count_printed"] for h in high) else REVIEW,
            note=f"{sizes}, {sum(h['area_m2'] for h in high):.2f} m² of glass. Printed as a note, so they are not in the total openings above")

    section = "Skirting, architraves and cornice"
    add("skirting", section, "Timber skirting, doorways taken out", sk.get("total_net_skirting_lm"), "lm", ("Carpentry", "Painting"))
    add("architrave", section, "Architraves", arch.get("total_architrave_lm"), "lm", ("Carpentry", "Painting"),
        status=REVIEW if arch.get("unresolved_opening_count") else MEASURED,
        note=f"{arch['unresolved_opening_count']} openings have no size yet" if arch.get("unresolved_opening_count") else "")
    total = junction.get("total_ceiling_junction_lm")
    if total is None and junction:
        total = sum(_num(junction.get(k)) or 0.0 for k in ("square_set_lm", "shadowline_lm", "cornice_lm"))
    add("cornice", section, "Wall to ceiling joins", total, "lm", ())
    for key, item in (("square_set_lm", "Square set"), ("shadowline_lm", "Shadowline"), ("cornice_lm", "Cornice")):
        guess = key == "cornice_lm" and any(s in str(junction.get("primary_cornice_style")) for s in ("tbc", "not_specified"))
        add(f"cornice.{key[:-3]}", section, item, junction.get(key), "lm", ("Plastering",), kind="part", of="cornice",
            note="The length is measured. The cornice type is not printed on the plan, so choose it before ordering" if guess else "")
    if junction:
        checks.append(_check("Ceiling joins add up", total, [junction.get(k) for k in ("square_set_lm", "shadowline_lm", "cornice_lm")], "lm"))

    allowance = "allowance" in str(wet.get("shower_wall_basis") or "") or "assumed" in str(wet.get("shower_wall_basis") or "").lower()
    whole = _num(wet.get("total_waterproofing_membrane_m2"))
    left_out = [str(r) for k in ("unresolved_wet_rooms", "unclosed_wet_rooms") for r in wet.get(k) or ()]
    if whole is None and left_out:
        whole = _num(wet.get("measured_rooms_waterproofing_membrane_m2"))
    in_garage = [r for r in left_out if re.search(r"\bGARAGE\b", r, re.IGNORECASE) and re.search(r"\b(?:LAUNDRY|L['\u2019]?DRY)\b", r, re.IGNORECASE)
                 and not re.search(r"\b(?:BATH(?:ROOM)?|ENS(?:UITE)?|SHOWER|W\.?C|TOILET|POWDER)\b", r, re.IGNORECASE)]
    left_out = [r for r in left_out if r not in in_garage]
    add("membrane", "Wet areas", "Total waterproofing membrane", whole, "m²", ("Waterproofing",),
        status=REVIEW if left_out else ESTIMATE if allowance or in_garage else MEASURED,
        note=". ".join(n for n in (f"Not in this total, because its floor was not read: {', '.join(dict.fromkeys(left_out))}" if left_out else "",
                                   "The laundry is open to the garage, on its concrete floor, so no membrane is counted under it. Add it if you want one" if in_garage else "",
                                   _words(wet.get("shower_wall_basis"))) if n))
    floor_part, shower_part = _num(wet.get("floor_membrane_m2")), _num(wet.get("shower_wall_membrane_m2"))
    if whole is not None:
        add("membrane.floor", "Wet areas", "Wet room floors", floor_part, "m²", (), kind="part", of="membrane")
        add("membrane.shower", "Wet areas", "Shower walls", shower_part, "m²", (), kind="part", of="membrane", status=ESTIMATE if allowance else MEASURED)
        upturn = round(whole - (floor_part or 0.0) - (shower_part or 0.0), 3)
        add("membrane.upturn", "Wet areas", "Turn-up at the wall base, 150 mm", upturn, "m²", (), kind="part", of="membrane")
        length = _num(wet.get("wall_floor_upturn_150mm_lm"))
        if length is not None:
            checks.append(_check("Membrane floors, showers and turn-ups add up", whole, [floor_part, shower_part, length * 0.15], "m²"))
    add("tile_skirting", "Wet areas", "Tile skirting", sk.get("total_wet_area_tile_skirting_lm"), "lm", ("Tiling",))
    add("niches", "Wet areas", "Wall niches", niches or None, "No.", ("Tiling",), status=ESTIMATE,
        note="Labelled on the floor plan. Their sides are not in the wall tiles, so check the size")
    add("waterstop", "Wet areas", "Doorway waterstop angles", wet.get("doorway_waterstop_angles_lm"), "lm", ("Waterproofing",))

    fitted_out = trades.get("fitted_rooms") or {}
    if cab.get("counts_by_type"):
        units = dict(cab["counts_by_type"])
        bare = len(fitted_out.get("bathrooms_without_a_vanity") or ())
        if fitted_out.get("vanities"):                                 # the vanities drawn, not the rooms that might hold one
            units["bathroom_vanity"] = fitted_out["vanities"] + bare
        said_bare = f"No vanity could be found in {bare} {'bathroom' if bare == 1 else 'bathrooms'}: {', '.join(fitted_out.get('bathrooms_to_check') or ())}. One is allowed for in each, so check them on the plan" if bare else ""
        add("cabinetry", "Cabinetry", "Total cabinetry units", sum(units.values()), "No.", (), status=REVIEW if bare else MEASURED, note=said_bare)
        for kind, n in sorted(units.items()):
            doubt = bare and kind == "bathroom_vanity"
            add(f"cabinetry.{kind}", "Cabinetry", _words(kind).capitalize(), n, "No.", ("Cabinetry",), kind="part", of="cabinetry",
                status=REVIEW if doubt else MEASURED, note=said_bare if doubt else "")
    seen_on_plan = MEASURED if joinery.get("benches_drawn") and not joinery.get("benches_allowed_for") else ESTIMATE
    said_so = "" if not joinery.get("benches_drawn") else "Measured from the benches drawn on the plan" + (", with an allowance where a room draws none" if joinery.get("benches_allowed_for") else "")
    if short := fitted_out.get("kitchens_without_a_bench"):
        seen_on_plan = REVIEW
        said_so = f"{len(short)} {'kitchen draws' if len(short) == 1 else 'kitchens draw'} a sink but its bench could not be read, so this is short. Add what is missing"
    add("cabinetry_run", "Cabinetry", "Cabinetry length", joinery.get("total_joinery_linear_m"), "lm", (), status=seen_on_plan, note=said_so)
    add("benchtop", "Cabinetry", "Benchtops", joinery.get("estimated_benchtop_area_m2"), "m²", ("Cabinetry",), status=seen_on_plan, note=said_so)
    from pb_residential_fitted_rooms import add_fitting_rows
    add_fitting_rows(add, trades, estimate=ESTIMATE, measured=MEASURED)

    outline_status = ESTIMATE if w.get("exterior_perimeter_basis") == "room_union_envelope" else MEASURED
    add("frame", "Framing", "Wall frame length", fr.get("estimated_wall_frame_run_lm"), "lm", (), status=outline_status)
    add("frame.outer", "Framing", "Outside walls", fr.get("exterior_wall_frame_run_lm"), "lm", (), kind="part", of="frame", status=outline_status)
    add("frame.inner", "Framing", "Inside walls", fr.get("internal_wall_frame_run_lm"), "lm", (), kind="part", of="frame", status=outline_status)
    checks.append(_check("Outside and inside frames add up", fr.get("estimated_wall_frame_run_lm"),
                         [fr.get("exterior_wall_frame_run_lm"), fr.get("internal_wall_frame_run_lm")], "lm"))
    _party_wall(t, takeoff.get("homes"))
    add("plates", "Framing", "Wall plates, one bottom and two top", fr.get("total_wall_plates_lm"), "lm", ("Carpentry",), status=outline_status)
    add("lintels", "Framing", "Lintels, with 150 mm bearing each end", fr.get("total_lintel_order_length_lm"), "lm", ("Carpentry",),
        note=f"{fr.get('lintel_count')} openings")
    from pb_residential_structure import add_structure_rows, lintels_by_width
    for b in lintels_by_width(fr.get("lintels") or ()):
        add("lintels." + re.sub(r"\W+", "_", b["width"].replace(",", "")), "Framing", f"Over openings {b['width']} wide", b["length_lm"], "lm", (), kind="part", of="lintels",
            note=f"{b['count']} {'opening' if b['count'] == 1 else 'openings'}")
    at = steel.get("stud_spacing_by_wall_mm") or {}
    add("studs", "Framing", "Studs", steel.get("estimated_stud_count"), "No.", ("Carpentry",), status=ESTIMATE,
        note=f"Outside walls at {at['external']} mm and inside walls at {at['internal']} mm centres, as printed. Extra studs at corners and openings are not in it"
             if at else "")
    add("trusses", "Framing", "Roof trusses", fr.get("estimated_truss_count"), "No.", ("Carpentry",), status=ESTIMATE,
        note=f"At {fr.get('source_truss_spacing_mm')} mm centres" if fr.get("source_truss_spacing_mm") else "")

    roof_status = MEASURED if roof.get("status") == "MEASURED" else ESTIMATE
    drawn = roof.get("roof_plan_reading") or {}
    said = "Measured on the roof plan" + (f", which prints {drawn['printed_roof_area_m2']:g} m²" if drawn.get("printed_roof_area_m2") else "") if drawn else ""
    if not said and roof.get("eave_overhang_basis") == "eave_overhang_not_documented_on_sheets":
        said = "No eaves width is given on the plans, so the roof is measured to the outside wall only: add the eaves if it has them"
    elif not said and roof.get("eave_overhang_basis") == "broken_roof_line_on_the_floor_plan":
        said = f"Eaves {roof.get('eave_overhang_mm')} mm wide, measured to the broken roof line on the floor plan"
    if roof.get("roof_entered"):
        gave = roof["roof_entered"]
        yours = [t for t in (f"{gave['shape']} roof" if gave.get("shape") else "", f"a slope of {gave['pitch_deg']:g}°" if gave.get("pitch_deg") and gave.get("shape") != "flat" else "",
                             (f"eaves {gave['eaves_mm']:,.0f} mm wide" if gave["eaves_mm"] else "no eaves") if gave.get("eaves_mm") is not None else "") if t]
        said = ". ".join(t for t in (said, "Uses your answers: " + ", ".join(yours)) if t)
    main, patio = _num(roof.get("sloped_main_roof_sheeting_area_m2")), _num(roof.get("secondary_patio_roof_sheeting_area_m2"))
    if main is not None:
        if patio:
            add("roof", "Roof", "Total roof area, on the slope", main + patio, "m²", (), status=roof_status, note="" if drawn else said)
            add("roof.main", "Roof", "Main roof", main, "m²", ("Roofing",), kind="part", of="roof", status=roof_status,
                note=". ".join(t for t in (_words(roof.get("roof_material")), said) if t))
            add("roof.patio", "Roof", "Patio, porch and alfresco roof", patio, "m²", ("Roofing",), kind="part", of="roof", status=roof_status)
        else:
            table = roof.get("roof_area_table") or {}
            if table:
                said = {"surface": "Printed on the roof plan", "slopes": "The areas printed on each slope of the roof plan, added up"}.get(
                    table["printed"]) or f"The roof plan prints {table['roof_plan_m2']:g} m² flat"
            add("roof", "Roof", "Total roof area, on the slope", main, "m²", ("Roofing",), status=MEASURED if table else roof_status,
                note=". ".join(t for t in (_words(roof.get("roof_material")), said) if t))
    elif roof.get("roof_outline_basis") != "storey_above_not_traced" and (flat := _num(roof.get("roof_plan_area_incl_eaves_m2")) or 0.0) >= 1.0:
        # a floor open to the sky with no slope to work from keeps its roof line, held, so the roof is not forgotten
        add("roof", "Roof", "Total roof area, on the slope", None, "m²", ("Roofing",), always=True,
            note=f"No roof slope was found for this floor. It covers {flat:,.1f} m² on the flat: allow for the slope, or take it out if another floor stands on it")
    cap = detail.get("roof_capping") or {}
    for key, item, value, who in (("ridge", "Ridge and hip capping", cap.get("total_ridge_and_hip_lm") if drawn.get("ridge_and_hip_lm") is None else drawn["ridge_and_hip_lm"], ("Roofing",)),
                                  ("valley", "Valley gutters", drawn.get("valley_lm"), ("Roofing",)),
                                  ("fascia", "Fascia", roof.get("fascia_lm"), ("Roofing", "Painting")), ("gutter", "Gutters", roof.get("gutter_lm"), ("Roofing",))):
        add(key, "Roof", item, value, "lm", who, status=ESTIMATE if key == "ridge" and drawn.get("ridge_and_hip_lm") is None else roof_status)
    # a house with a roof edge and no eaves width given keeps its eaves line, held, so the lining is not forgotten
    no_width = not drawn and _num(roof.get("fascia_lm")) and not _num(roof.get("eaves_soffit_area_m2")) and roof.get("eave_overhang_basis") == "eave_overhang_not_documented_on_sheets"
    add("soffit", "Roof", "Eaves lining", None if no_width else roof.get("eaves_soffit_area_m2"), "m²", ("Cladding", "Painting"), status=roof_status, always=bool(no_width),
        note=f"No eaves width is given on the plans. Multiply the width by the {_num(roof.get('fascia_lm')):.1f} m of roof edge, or leave it out if the house has no eaves" if no_width else "")
    if drawn.get("covered_lining_m2"):                       # the roof plan's own figure covers the same porches: said once
        t.rows[:] = [r for r in t.rows if r["key"] != "ceiling_outdoor"]
    add("soffit_outdoor", "Roof", "Patio, porch and carport lining", drawn.get("covered_lining_m2"), "m²", ("Cladding", "Painting"), status=roof_status,
        note="Under the roof outside the walls, not part of the eaves lining")
    add("soffit_bead", "Roof", "Eaves beading", roof.get("external_soffit_beading_lm"), "lm", ("Carpentry", "Painting"), status=roof_status)
    add("downpipes", "Roof", "Downpipes", roof.get("downpipe_count"), "No.", ("Roofing",), status=ESTIMATE, note=(f"{roof.get('total_downpipe_drop_lm')} lm of drop. "
        if roof.get("total_downpipe_drop_lm") else "") + "One for each downpipe label" + (f" on PDF page {roof['downpipe_source_page']}" if roof.get("downpipe_source_page") else ""))
    gables = roof.get("gables") or {}
    if (roof.get("roof_entered") or {}).get("shape") == "gable" and not _num(gables.get("gable_wall_area_m2")):
        gables = {**gables, "gable_wall_area_m2": cap.get("gable_wall_area_m2")}
    parts = drawn.get("parts") or {}
    over_plate = (parts.get("gable_wall_m2") or 0.0) + (parts.get("high_wall_m2") or 0.0)
    from_the_plan = over_plate >= 0.5 and not _num(gables.get("gable_wall_area_m2"))
    add("gables", "Roof", "Walls under gables and the high side of a slope" if from_the_plan else "Gable end walls", over_plate if from_the_plan else gables.get("gable_wall_area_m2"),
        "m²", ("Cladding", "Painting"), status=ESTIMATE if from_the_plan else roof_status,
        note="Above the external wall area, not part of it" + (". Worked out from each slope's pitch and length on the roof plan" if from_the_plan else ""))
    from pb_residential_roof_parts import add_roof_part_rows
    add_roof_part_rows(add, roof, estimate=ESTIMATE, measured=MEASURED)

    slab_total = slab.get("total_slab_area_m2")
    slab_status = MEASURED if roof.get("roof_outline_basis") not in ("joined_rooms", None) else ESTIMATE
    slab_held = not _num(slab_total) and stands_on_the_ground and (outer_wall or {}).get("status") == "ABSTAINED"
    add("slab", "Slab", "Total slab area", None if slab_held else slab_total, "m²", ("Concreting",), status=slab_status, always=slab_held,
        note="The outside wall did not close on this floor, so its slab is not measured. Where a floor above reaches past it onto the ground, "
             "that part needs a slab too" if slab_held else
             "The garage only. The plans give it a slab of its own and stand the rest of this floor on stumps" if slab.get("garage_slab_only") else "")
    if slab.get("outdoor_poured_with_main_slab_m2"):
        add("slab.house", "Slab", "Under the house", slab.get("dwelling_slab_area_m2"), "m²", (), kind="part", of="slab", status=slab_status)
        add("slab.outdoor", "Slab", "Outdoor, poured with the main slab", slab.get("outdoor_poured_with_main_slab_m2"), "m²", (), kind="part", of="slab",
            status=slab_status)
        checks.append(_check("Slab areas add up", slab_total, [slab.get("dwelling_slab_area_m2"), slab.get("outdoor_poured_with_main_slab_m2")], "m²"))
    add("slab_edge", "Slab", "Slab edge", slab.get("slab_edge_perimeter_lm"), "lm", ("Concreting",), status=slab_status)
    _stairs_drawn(t, takeoff.get("stairs"))
    _floor_over_another_storey(t, slab, stands_on_a_storey=stands_on_a_storey, storeys=storeys_in_building)
    if basement_past_the_floor_above_m2 >= 1.0:
        add("slab_over_basement", "Slab", "Slab over the basement, outside the floor above", basement_past_the_floor_above_m2, "m²", ("Concreting",), status=REVIEW,
            note="The basement reaches past the walls of the floor above it. That part needs a slab over it, and is not in any floor's slab area. Not in the priced quote")
    add_structure_rows(add, takeoff, trades, wall_height_mm=(trades.get("structure") or {}).get("wall_height_mm"),
                       outer_wall_m2=next((r["quantity"] for r in t.rows if r["key"] == "outer_wall" and r["status"] != REVIEW), None),
                       cladding=tuple(outside.get("all_detected_cladding_systems") or ()), slab_m2=None if slab_held else _num(slab_total),
                       slab_edge_lm=_num(slab.get("slab_edge_perimeter_lm")), on_ground=stands_on_the_ground, above_ground=stands_on_a_storey, floors=t.rows, estimate=ESTIMATE, measured=MEASURED)
    add("slab_volume", "Slab", "Slab concrete", slab.get("slab_topping_concrete_volume_m3"), "m³", ("Concreting",), status=slab_status)

    batts = detail.get("insulation") or {}
    for key, item, value, of in (("ceiling", "Ceiling insulation", batts.get("ceiling_batts_area_m2"), "ceiling"),
                                 ("wall", "Outside wall insulation", batts.get("external_wall_batts_area_m2"), "outer_wall"),
                                 ("roof", "Roof blanket", batts.get("roof_blanket_sarking_area_m2"), "roof")):
        spec = {"ceiling": "ceiling_batts_spec", "wall": "external_wall_batts_spec", "roof": "roof_blanket_sarking_spec"}[key]
        add(f"insulation.{key}", "Insulation", item, value, "m²", ("Insulation",), kind="same", of=of,
            status=roof_status if key == "roof" else MEASURED, note=_words(batts.get(spec)))

    for key, trade in (("electrical", "Electrical"), ("plumbing", "Plumbing")):
        found = points.get(key) or {}
        counts = found.get("counts_by_type") or {}
        printed = found.get("printed_items") or ()
        pages = found.get("source_pages") or ()
        settled = MEASURED if printed and found.get("one_building") else REVIEW
        note = "Counted from labels on the plan. Check against the plan before ordering"
        at_house = found.get("count_basis") == "ONE_TO_EACH_LABEL_AT_THE_HOUSE"
        pans = found.get("drawn_toilets") or {}
        by_symbol = set(found.get("counted_from_symbols") or ())
        partly = found.get("partly_counted_from_symbols") or {}
        symbol_note = ("Counted from the symbols drawn on PDF page " + ", ".join(str(p) for p in found.get("symbol_pages") or ())
                       + ", matched to that sheet's legend")
        if found.get("count_basis") == "SYMBOLS_DRAWN_ON_THE_PLAN":
            note = symbol_note
        if at_house:
            settled, note = ESTIMATE, "One for each label printed at the house. A fixture drawn with no label is not in this count"
        if found.get("count_basis") == "ALL_THAT_IS_DRAWN_OVER_THE_FLOOR_PLAN":
            missing = [w for k, w in (("gpo_power_point", "power points"), ("downlight_led", "lights"), ("switch_control", "switches")) if not counts.get(k)]
            settled, note = ESTIMATE, f"This is all the electrical plan on PDF page {', '.join(str(p) for p in pages)} draws over the floor plan"
            if missing:
                note += f". It shows no {' or '.join(missing) if len(missing) < 3 else 'power points, lights or switches'}, so ask for those before pricing"
        if printed:
            note = f"As listed in the electrical legend on PDF page{'s' if len(pages) > 1 else ''} {', '.join(str(p) for p in pages)}"
            if settled == REVIEW:
                note += ". Those sheets are for more than one house, so take each house's own list"
        unread = key == "electrical" and not counts and found.get("status") == "ABSTAINED_NO_ELECTRICAL_FIXTURES_DETECTED"
        if unread:
            note = f"The electrical plan on PDF page {', '.join(str(p) for p in pages)} has no legend or labels the app can read. Count its points on the plan"
        add(key, "Electrical and plumbing", f"Total {key} points found", found.get("total_fixture_count"), "No.", (), status=settled, note=note, always=unread)
        for kind, n in sorted(counts.items(), key=lambda p: -p[1]):
            items: dict[str, int] = {}
            for r in printed:
                if r["group"] == kind:
                    name = " ".join(str(r["item"]).split()).capitalize()
                    items[name] = items.get(name, 0) + r["count"]
            add(f"{key}.{kind}", "Electrical and plumbing", _words(kind).capitalize(), n, "No.", (trade,), kind="part", of=key,
                status=ESTIMATE if kind in by_symbol else settled if kind != "wc_toilet" else MEASURED if pans.get("settled") else ESTIMATE if pans and not pans["doubtful_rooms"] and not pans.get("crowded_rooms") else REVIEW,
                note=symbol_note if kind in by_symbol else
                     symbol_note + ". Not in this count, as their symbols could not be told apart: " + ", ".join(n.capitalize() for n in partly[kind])
                     if kind in partly else ", ".join(f"{c} {i}" for i, c in items.items()) if kind != "wc_toilet" else
                     "Counted from the pans drawn in the rooms" if pans.get("settled") else
                     "More than one toilet or basin shape is drawn close together in " + ", ".join(dict.fromkeys(pans["crowded_rooms"])) + ". Check these on the plan"
                     if pans.get("crowded_rooms") else
                     "One to each toilet room, and each pan or WC label in a bathroom" if pans and not pans["doubtful_rooms"] else
                     "No toilet could be read in " + ", ".join(pans.get("doubtful_rooms") or ["the bathrooms"]) + ". Check these on the plan")
        whole = next((r for r in t.rows if r["key"] == key), None)
        parts = [r for r in t.rows if r["of"] == key]
        if whole and whole["status"] == REVIEW and parts and all(r["status"] != REVIEW for r in parts):
            whole["status"] = MEASURED if all(r["status"] == MEASURED for r in parts) else ESTIMATE      # nothing in it waits on anybody
            whole["note"] = note if found.get("count_basis") == "ALL_THAT_IS_DRAWN_OVER_THE_FLOOR_PLAN" else "The lines below, added up" if by_symbol else "The lines below, added up. A fixture drawn with no label is not in this count"
        untold = found.get("symbols_not_told_apart") or ()
        if whole and untold:       # some of them have no line of their own to say it on
            whole["status"] = REVIEW
            whole["note"] += ". Not counted, as their symbols could not be told apart: " + ", ".join(" ".join(n.split()).capitalize() for n in untold)
        absent = found.get("in_the_legend_only") or ()
        if whole and absent:
            whole["note"] += ". In the legend but not marked anywhere on the plan: " + ", ".join(_words(g) for g in absent)
        if counts:
            checks.append(_check(f"{trade} points add up", found.get("total_fixture_count"), list(counts.values()), "No."))

    from pb_residential_outside_works import add_outside_rows
    from pb_residential_services import add_service_rows
    add_outside_rows(add, t.rows, takeoff, trades, openings=openings, outer_wall=outer_wall or {}, estimate=ESTIMATE, measured=MEASURED, review=REVIEW, stands_on_a_storey=stands_on_a_storey, under_ground=under_ground)
    add_service_rows(add, t.rows, trades, estimate=ESTIMATE, review=REVIEW)

    shared = overlapping_spaces(regions, [str(r.get("region_id")) for r in [*floors, *courts, *voids]], m.get("mm_per_pt"))
    if regions:
        checks.append({"check": "No two rooms cover the same floor", "total": 0, "sum_of_parts": round(sum(s["shared_floor_m2"] for s in shared), 3),
                       "difference": round(sum(s["shared_floor_m2"] for s in shared), 3), "unit": "m²", "passed": not shared, "spaces": shared})
    from pb_residential_stair_wells import opening_only_part_read
    if stands_on_a_storey and opening_only_part_read(stairs):
        for r in t.rows:
            if r["key"] == "floor" or r["of"] == "floor":
                r["status"] = REVIEW
                r["note"] = f"Only part of the stair could be read, so the opening it comes up through may still be counted here. {r['note']}".strip()
    gaps = unread_floor(outer_wall, [r for r in regions or () if r.get("role") != "unclassified_enclosed_region"], m.get("mm_per_pt"), stairs)     # no name, so in no total
    for kind, what in (("lift_shaft", "Lift shaft"), ("void", "Open void")):
        some = [g for g in gaps if g.get("no_floor") == kind]
        add("lift_space" if kind == "lift_shaft" else "void_space", "Floors", what + ("s" if len(some) > 1 else ""), sum(g["area_m2"] for g in some), "m²", (),
            note="No floor in it, so left out of the floor total")
    gaps = [g for g in gaps if not g.get("no_floor")]
    add("stair_space", "Floors", "Stair", sum((_num(s.get("area_m2")) or 0.0) + (_num(s.get("landing_m2")) or 0.0) for s in stairs or ()), "m²", (),
        note="Left out of the floor total" if all(s.get("floor_is_open") or not s.get("directions") for s in stairs or ()) else "The floor under a stair going up is counted with its room")
    add("pool_space", "Floors", "Indoor pool, water area", sum(_num(r.get("pool_m2")) or 0.0 for r in regions or ()), "m²", (), note="Left out of the floor total")
    if (outer_wall or {}).get("status") == "CANDIDATE" and regions:
        missing = round(sum(g["area_m2"] for g in gaps), 2)
        checks.append({"check": "Rooms fill the space inside the outer wall", "total": 0, "sum_of_parts": missing, "difference": missing, "unit": "m²",
                       "passed": not gaps, "spaces": gaps})
        floor_m2 = next((_num(r["quantity"]) for r in t.rows if r["key"] == "floor"), None)
        share = missing / floor_m2 if floor_m2 else None
        add("floor_left", "Floors", "Inside the house but in no room: cupboards, benches or stairs", missing, "m²", (),
            status=ESTIMATE if share is not None and share <= SMALL_SHARE else REVIEW,
            note="Not in the floor total. Add it where the floor runs under")
        for r in t.rows:
            if gaps and (r["kind"] == "total" and r["key"] in ("floor", "ceiling", "inner_wall", "skirting", "cornice") or r["of"] == "cornice"):
                _hold(r, f"{missing:.1f} m² of floor inside the house is in no room, so this total may be short", share)
            elif missing >= A_ROOM_NOT_READ_M2 and r["key"] in ("frame", "frame.inner", "plates"):
                r["status"] = REVIEW                               # the inside walls round floor nobody read are not in it
                r["note"] = f"{missing:.1f} m² of floor inside the house is in no room, so its inside walls may be missing here. {r['note']}".strip()
    elif regions:
        for r in t.rows:
            if r["kind"] == "total" and r["key"] in ("floor", "ceiling"):
                r["note"] = f"{r['note']}. Outer wall not traced here, so floor missed between rooms could not be checked".lstrip(". ")
                if (outer_wall or {}).get("status") == "ABSTAINED":
                    r["status"] = REVIEW
            elif (outer_wall or {}).get("status") == "ABSTAINED" and r["quantity"] is not None and (
                    r["kind"] == "total" and r["key"] in ("inner_wall", "skirting", "cornice") or r["of"] == "cornice"):
                r["status"] = REVIEW                               # it runs round the same rooms, so it is short wherever the floor is
                r["note"] = f"Outer wall not traced here, so rooms missed could not be checked. {r['note']}".strip()
    if beyond := house_outside_the_wall(
            outer_wall, regions, [{**o, "detector": gates[str(o.get("opening_id"))]} if str(o.get("opening_id")) in gates else o for o in openings], m.get("mm_per_pt")):
        for r in t.rows:
            # a named room out there is in the totals that add the rooms up; only what the outer wall gives is short
            if r["section"] in ("Floors", "Ceilings", "Internal walls", "Skirting, architraves and cornice", "Wet areas") and not beyond[-1].endswith(("opening", "openings")):
                continue
            if r["kind"] == "total" and r["unit"] != "No." and r["quantity"] is not None:
                r["status"] = REVIEW
                r["note"] = f"The outside wall traced leaves out part of the building ({', '.join(beyond[:4])}), so this total may be short. {r['note']}".strip()
    for r in t.rows:
        if r["key"] in ("floor", "ceiling") and r["quantity"] == 0:
            r["status"] = REVIEW
    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE
    outdoor = [n for n in unread_rooms if OUTDOOR_SPACE_RE.search(n)]
    unread_rooms = [n for n in unread_rooms if n not in outdoor]
    zones = {str(n).upper(): _num(v) for n, v in {**(roof.get("outdoor_covered_zones_m2") or {}), **(roof.get("outdoor_areas_on_this_sheet_m2") or {})}.items() if _num(v)}
    if outdoor and all(n.upper() in zones for n in outdoor):
        add("outdoor_floor", "Floors", "Outdoor floor: " + ", ".join(outdoor[:6]), sum(zones[n.upper()] for n in outdoor), "m²", (), always=True,
            note="The area printed on the plan. Not in the floor total")
    elif outdoor and printed_outdoors and {n.upper() for n in outdoor} <= set(printed_outdoors["names"]):
        some, count = printed_outdoors["without"], printed_outdoors["printed"]
        add("outdoor_floor", "Floors", "Outdoor floor: " + ", ".join(outdoor[:6]), printed_outdoors["m2"], "m²", (), status=REVIEW if some else MEASURED, always=True,
            note=f"{count} area{'s' if count != 1 else ''} printed on the plan beside the name{'s' if count != 1 else ''}, added up."
                 + (f" {some} more {'print' if some != 1 else 'prints'} no area and {'are' if some != 1 else 'is'} not in this." if some else "") + " Not in the floor total")
    elif outdoor and (under_roof := _covered_floor_under_roof(outdoor, roof, regions, m.get("mm_per_pt"))):
        add("outdoor_floor", "Floors", "Outdoor floor: " + ", ".join(outdoor[:6]), under_roof, "m²", (), status=ESTIMATE, always=True,
            note="No closed edge is drawn round it, so this is the roof over it less the eaves. Not in the floor total")
    elif outdoor:
        add("outdoor_unread", "Floors", "Outdoor floor not measured: " + ", ".join(outdoor[:6]), None, "m²", (), always=True,
            note="Named on the plan, with no closed edge to measure to. Not in the floor total")
    _lines_that_need_room_names(t, regions, m.get("mm_per_pt"))
    _stores_as_big_as_a_car_park(t, regions)
    _indoors_read_with_outdoors(t, regions)
    from pb_residential_room_geometry import names_the_lists_do_not_know, voids_with_a_hall_in_them, wet_rooms_read_with_a_dry_one
    part_wet = wet_rooms_read_with_a_dry_one(regions)
    unknown, halls = names_the_lists_do_not_know(regions), voids_with_a_hall_in_them(regions, openings, m.get("mm_per_pt"))
    # several closed rooms and not one way into any of them: the doors were not read, so nothing was taken out for them
    doorless = sum(r.get("role") == "named_region" for r in regions) >= 3 and not any(o.get("opening_category") != "window" for o in openings)
    for r in t.rows:
        if doorless and r["key"] in ("skirting", "tile_skirting") and r["quantity"] is not None:
            r["status"] = REVIEW
            r["note"] = f"No doors were read on this floor, so no doorways are taken out of this length. {r['note']}".strip()
        if unknown and r["key"] == "skirting" and r["quantity"] is not None:
            r["status"] = REVIEW
            r["note"] = f"Left out, as the name does not say whether it has timber skirting: {', '.join(unknown[:6])}. {r['note']}".strip()
        if part_wet and r["kind"] == "total" and r["key"] in ("skirting", "tile_skirting", "membrane", "waterstop") and r["quantity"] is not None:
            r["status"] = REVIEW
            r["note"] = f"Read as one room, so its wet part could not be told from the rest: {', '.join(part_wet[:6])}. {r['note']}".strip()
        if halls and r["quantity"] is not None and (r["kind"] == "total" and r["key"] in ("floor", "ceiling", "skirting", "cornice") or r["of"] == "cornice"):
            r["status"] = REVIEW
            r["note"] = (f"{halls[0][0]} ({halls[0][1]} m²) has doors opening into it, so a hall or landing was read with the void and is not in this total. "
                         f"{r['note']}").strip()
    for r in t.rows:
        if unread_rooms and (r["kind"] == "total" and r["key"] in ("floor", "ceiling", "inner_wall", "skirting", "cornice") or r["of"] == "cornice"):
            r["status"] = REVIEW
            r["note"] = f"Named on the plan but not read as a room: {', '.join(unread_rooms[:6])}. {r['note']}".strip()
        if shared and r["quantity"] is not None and (
                r["kind"] == "total" and r["key"] in ("floor", "ceiling", "inner_wall", "skirting", "cornice", "frame", "plates") or r["of"] in ("cornice", "frame")
                and r["key"] != "frame.outer"):
            both = sum(s["shared_floor_m2"] for s in shared)
            floor_m2 = next((_num(x["quantity"]) for x in t.rows if x["key"] == "floor"), None)
            _hold(r, f"{both:.1f} m² of floor is in two rooms", both / floor_m2 if floor_m2 else None)
    outline_m2 = _num((outer_wall or {}).get("footprint_area_m2")) if (outer_wall or {}).get("status") == "CANDIDATE" else None
    # far apart, the printed figure is the area of something else (the whole building, or the lot)
    if printed_floor_area_m2 and outline_m2 and abs(outline_m2 / printed_floor_area_m2 - 1.0) <= 0.35:
        agrees = abs(outline_m2 / printed_floor_area_m2 - 1.0) <= PRINTED_AREA_TOLERANCE
        for r in t.rows:
            if r["key"] in ("floor", "ceiling", "outer_wall", "outer_run") and r["quantity"] is not None:
                if not agrees:
                    r["status"] = REVIEW
                    r["note"] = (f"The plan prints a floor area of {printed_floor_area_m2:,.2f} m² and the outside wall traced holds {outline_m2:,.2f} m², "
                                 f"so check what is counted. {r['note']}").strip()
                elif r["key"] == "floor":
                    r["note"] = f"Agrees with the floor area printed on the plan, {printed_floor_area_m2:,.2f} m² to the outside of the walls. {r['note']}".strip()
        scale_unconfirmed = scale_unconfirmed and not agrees
    if scale_unconfirmed:
        for r in t.rows:
            if r["quantity"] is not None and r["unit"] != "No.":
                r["status"] = REVIEW
                if r["kind"] == "total":
                    r["note"] = f"No size printed on this plan confirms its scale, so give one real length, or check one, before use. {r['note']}".strip()
    if partly_read:
        for r in t.rows:
            if r["quantity"] is not None:
                r["status"] = REVIEW
                if r["kind"] == "total" and r["section"] in ("Floors", "Ceilings", "External walls", "Internal walls", "Roof", "Slab", "Framing", "Doors and windows"):
                    r["note"] = f"Only part of this floor was read: the plan prints {partly_read['area_m2']:,.0f} m² for {partly_read['name']}. {r['note']}".strip()
    if openings_left_out:
        for r in t.rows:                                   # a door left out changes the walls and skirting beside it too
            if (r["key"] in ("openings", "lintels", "glass", "architrave", "skirting", "tile_skirting", "inner_wall", "outer_wall")
                    or r["of"] in ("openings", "lintels", "glass", "skirting")) and r["quantity"] is not None and r["status"] == MEASURED:
                r["status"] = REVIEW
                if r["kind"] == "total":
                    r["note"] = (f"The plan draws {openings_left_out} more doors or sliding panels than could be placed in a wall, so "
                                 f"{'this count is short' if r['key'] == 'openings' else 'check this at the doors'}. {r['note']}").strip()
    listed, short = windows_short
    if short:
        for r in t.rows:
            if r["key"] in ("openings", "openings.window") and r["quantity"] is not None:
                r["status"] = ESTIMATE if r["status"] == MEASURED else r["status"]
                if r["key"] == "openings":
                    r["note"] = f"The window schedule on this plan lists {listed} and {listed - short} {'was' if listed - short == 1 else 'were'} read, so {short} {'is' if short == 1 else 'are'} missing. {r['note']}".strip()
    if doors_not_placed and not openings_left_out:                                 # too few to hold the walls beside them, but the count is known to be short
        many, where = len(doors_not_placed), ", ".join(dict.fromkeys(n for n in doors_not_placed if n))
        for r in t.rows:
            if r["key"] in ("openings", "openings.door") and r["quantity"] is not None and r["status"] != REVIEW:
                r["status"] = ESTIMATE
                if r["key"] == "openings":
                    r["note"] = (f"The plan draws {'one more door or sliding panel' if many == 1 else f'{many} more doors or sliding panels'} that could not be placed in a wall"
                                 f"{f' (near {where})' if where else ''}, so add {'it' if many == 1 else 'them'} if needed. {r['note']}").strip()
    if any(r["key"] == "outer_run" and r["status"] == REVIEW for r in t.rows):
        for r in t.rows:                                   # with the outside wall not settled, the openings are the ones found so far
            if (r["key"] in ("openings", "lintels", "glass", "architrave") or r["of"] in ("openings", "glass")) and r["quantity"] is not None and r["status"] == MEASURED:
                r["status"] = REVIEW
                if r["key"] == "openings":
                    r["note"] = f"The doors and windows found so far. The outside wall is not settled on this plan, so some may be missing. {r['note']}".strip()
    if (outer_wall or {}).get("measured_to") == "inside_face_of_the_outer_walls":
        for r in t.rows:
            if r["key"] in ("outer_wall", "outer_run") and r["quantity"] is not None:
                r["status"] = REVIEW
                r["note"] = ("Measured round the inside face of the units' outer walls, along the shading the plan draws in each unit; the outside "
                             f"face is one wall thickness further out, and stairs, lifts and lobbies are not in it. {r['note']}").strip()
    if floor_above_past_m2 and slab.get("stands_on_stumps"):
        for r in t.rows:
            if r["key"] == "slab" and r["quantity"] is not None:
                r["note"] = ("The floor above reaches past this one and stands on stumps there, so no slab is counted under it"
                             + (". The garage slab the plans name is not in this total" if slab.get("garage_slab_printed") else "") + f". {r['note']}").strip()
    elif floor_above_past_m2:
        for r in t.rows:
            if r["key"] in ("slab", "slab_edge") and r["quantity"] is not None:
                r["status"] = REVIEW
                if r["key"] == "slab":
                    counted = _slabs_listed_between(slab.get("floors_between_storeys") or {}, storeys_in_building)
                    r["note"] = (f"The floor above reaches {floor_above_past_m2:,.1f} m² past this one. "
                                 + ("That part is in the slab listed on the floor above, not here" if counted else
                                    "If that part stands on the ground, it needs a slab that is not counted here") + f". {r['note']}").strip()
    if roof.get("roof_outline_basis") == "storey_above_not_traced":
        if not any(r["key"] == "roof" for r in t.rows):
            add("roof", "Roof", "Total roof area, on the slope", None, "m²", ("Roofing",), always=True,
                note="A floor above reaches over this one, but its outside wall was not traced, so how much roof is left here is not known")
        for r in t.rows:
            if r["section"] == "Roof" and r["quantity"] is not None and r["key"] != "downpipes":
                r["status"] = REVIEW
                if r["kind"] == "total":
                    r["note"] = f"A floor above reaches over this one, but its outside wall was not traced, so how much roof is left here is not known. {r['note']}".strip()
    if storeys_may_overlap:
        for r in t.rows:
            if r["section"] in ("Roof", "Slab") and r["quantity"] is not None:
                r["status"] = REVIEW
                if r["kind"] == "total":
                    r["note"] = ("This set has more than one floor plan and no stair shows how they stand on each other, so the roof and slab "
                                 f"may be counted on more than one floor. {r['note']}").strip()
    for key, why in openings_still_in_the_walls(takeoff.get("openings") or (), tags_not_read).items():
        whole = next((_num(r["quantity"]) for r in t.rows if r["key"] == key), None)
        share = _share_still_in_the_walls(key, takeoff.get("openings") or (), tags_not_read, whole)
        for r in t.rows:
            if (r["key"] == key or r["of"] == key) and r["quantity"] is not None:
                if r["key"] == key:
                    _hold(r, why, share)
                elif share is None or share > SMALL_SHARE:
                    r["status"] = REVIEW
                elif r["status"] == MEASURED:
                    r["status"] = ESTIMATE
    by_key = {r["key"]: r for r in t.rows}
    for r in t.rows:
        over = by_key.get(r["of"]) if r["key"].startswith("insulation.") else None
        if over and over["status"] == REVIEW and r["status"] != REVIEW and r["quantity"] is not None:
            r["status"] = REVIEW                                  # batts cover the same surface, so they are short wherever it is
            r["note"] = f"{r['note']}. It covers the same area as {over['item'].lower()}, which needs review".lstrip(". ")
    typed = sorted({(opening_height_kind(o.get("opening_category")), _num(o.get("opening_height_mm"))) for o in takeoff.get("openings") or ()
                    if (o.get("height_evidence") or {}).get("height_source") == "entered_by_the_estimator"})
    if typed:
        said = ", ".join(f"{OPENING_HEIGHT_KINDS[kind]} {height:,.0f} mm" for kind, height in typed if height)
        for r in t.rows:
            if r["key"] in ("inner_wall", "outer_wall") and r["quantity"] is not None:
                r["note"] = f"Uses the heights you entered: {said}. {r['note']}".strip()
    standard = sorted({_num(o.get("opening_height_mm")) for o in takeoff.get("openings") or ()
                       if (o.get("height_evidence") or {}).get("height_source") == "standard_door_height_for_the_ceiling" and _num(o.get("opening_height_mm"))})
    if standard:
        for r in t.rows:
            if r["key"] in ("inner_wall", "outer_wall") and r["quantity"] is not None:
                r["note"] = (f"Doors the plans give no height are taken at the standard {' and '.join(f'{h:,.0f}' for h in standard)} mm "
                             f"(2,040 mm under a ceiling lower than 3,000 mm or with no height given, 2,340 mm under a higher one). {r['note']}").strip()
    if any((o.get("height_evidence") or {}).get("height_source") == "standard_garage_door_height" for o in takeoff.get("openings") or ()):
        for r in t.rows:
            if r["key"] in ("inner_wall", "outer_wall") and r["quantity"] is not None:
                r["note"] = f"Garage doors the plans give no height are taken at the standard 2,400 mm. {r['note']}".strip()
    _windows_at_the_standard_height(t.rows, takeoff.get("openings") or ())
    if entered_wall_height_mm:
        for r in t.rows:
            if r["key"] in ("inner_wall", "outer_wall") and r["quantity"] is not None:
                r["note"] = f"Uses the wall height you entered, {entered_wall_height_mm:,.0f} mm. {r['note']}".strip()
    settled = {r["key"]: r["status"] for r in t.rows}
    for r in t.rows:
        if r["key"] in ("floor.existing", "floor.new", "ceiling.existing", "ceiling.new") and r["quantity"] is not None:
            r["status"] = MEASURED if settled.get(r["of"]) == MEASURED else ESTIMATE          # the total says what to check; it is asked once
    listed = {r["key"] for r in t.rows}
    for r in t.rows:
        if r["kind"] in ("part", "same") and r["of"] not in listed:
            # the total it belongs to could not be measured, so it stands alone
            r["kind"], r["of"] = "total", ""
    rows = sorted(t.rows, key=lambda r: SECTIONS.index(r["section"]))
    checks = [c for c in checks if c]
    problems = schedule_problems(rows)
    checks.append({"check": "No quantity is listed twice", "total": len(rows), "sum_of_parts": len(rows) - len(problems), "difference": -len(problems),
                   "unit": "No.", "passed": not problems, "problems": problems})
    return {"schema_version": SCHEMA_VERSION, "rows": rows, "checks": checks, "all_checks_passed": all(c["passed"] for c in checks),
            "rows_needing_review": sum(r["status"] == REVIEW for r in rows), "quantity_authorized": False, "commercial_publishable": False,
            **({"storeys_may_overlap": True} if storeys_may_overlap else {})}


def schedule_problems(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """What would make a total count something twice. Empty for a sound list."""
    out, seen, keys = [], set(), {r["key"]: r for r in rows}
    if len(keys) != len(rows):
        out.append("a row key is used twice")
    for r in rows:
        if (name := (r["section"], r["item"])) in seen:
            out.append(f"{r['item']} is listed twice in {r['section']}")
        seen.add(name)
        parent = keys.get(r["of"]) if r["of"] else None
        if r["kind"] == "total":
            continue
        if parent is None:
            out.append(f"{r['item']} belongs to a row that is not listed")
        elif r["kind"] == "part" and (both := set(r["trades"]) & set(parent["trades"])):
            out.append(f"{', '.join(sorted(both))} is given {r['item']} and the total it is part of")
    return out


def trade_rows(schedule: Mapping[str, Any], trade: str | None = None) -> list[dict[str, Any]]:
    """What one trade has to do, each quantity once. Without a trade, every row."""
    return [dict(r) for r in schedule.get("rows") or () if not trade or trade in r["trades"]]


_KIND_TEXT = {"total": "Total", "part": "Part of", "same": "Same surface as"}


def display_rows(schedule: Mapping[str, Any], trade: str | None = None) -> list[dict[str, Any]]:
    names = {r["key"]: r["item"] for r in schedule.get("rows") or ()}
    return [{"Section": r["section"], "Item": ("    " if r["kind"] == "part" and not trade else "") + r["item"], "Quantity": r["quantity"], "Unit": r["unit"],
             "How it counts": _KIND_TEXT[r["kind"]] + (f": {names.get(r['of'], '')}" if r["kind"] != "total" else ""),
             "Status": r["status"], "Trades": ", ".join(r["trades"]), "Notes": r["note"]} for r in trade_rows(schedule, trade)]


def points_listed_on_each_plan(schedules: Sequence[Mapping[str, Any]], sheets: Sequence[Sequence[int]]) -> None:
    """The same electrical sheets counted on more than one floor plan here: nothing says whose the points are, so no plan's count is settled.

    ``sheets`` holds, for each schedule, the electrical sheets its points came from."""
    for i, (s, of) in enumerate(zip(schedules, sheets)):
        shared = [o for k, o in enumerate(sheets) if k != i and set(o or ()) & set(of or ())]
        if not of or not any(len(o) <= len(of) for o in shared):       # a plan with only its own sheet keeps it: the plan that took more is the one in doubt
            continue
        for r in s.get("rows") or ():
            if (r["key"] == "electrical" or r["of"] == "electrical") and r["quantity"] is not None:
                r["status"] = REVIEW
                r["note"] = "This count is for the whole set and is listed again on each floor plan, so order it once. " + r["note"]


def building_totals(schedules: Sequence[Mapping[str, Any]], unread_pages: Sequence[int] = ()) -> list[dict[str, Any]]:
    """The four areas people ask for first, over every storey. One storey without a figure leaves that total open.

    ``unread_pages`` are floor plan sheets that gave no quantities: their floor is in no total, so no total is called measured.
    """
    out = []
    for key, label in (("floor", "Floors"), ("ceiling", "Ceilings"), ("inner_wall", "Internal walls"), ("outer_wall", "External walls")):
        found = [next((r for r in s.get("rows") or () if r["key"] == key), None) for s in schedules]
        levels = [max(1, len(s.get("levels_on_this_plan") or ())) for s in schedules]
        values = [r["quantity"] * n if r and r["quantity"] is not None else None for r, n in zip(found, levels)]
        ready = bool(values) and all(v is not None for v in values)
        status = REVIEW if not ready else next((x for x in (REVIEW, ESTIMATE, CONFIRMED) if any(r["status"] == x for r in found)), MEASURED)
        note = "" if ready else "; ".join(dict.fromkeys(r["note"] for r in found if r and r["quantity"] is None)) or "Not measured on every storey"
        if ready and status != MEASURED:
            note = " ".join(dict.fromkeys(r["note"].split(". ")[0].rstrip(".") + "." for r in found if r["status"] == status and r["note"]))
        repeated = [s["levels_on_this_plan"] for s in schedules if len(s.get("levels_on_this_plan") or ()) > 1]
        if repeated and ready:
            note = (note + " ").lstrip() + " ".join("One plan is drawn for levels " + ", ".join(map(str, x)) + f", so it is counted {len(x)} times." for x in repeated)
        if unread_pages:
            status = REVIEW
            pages = ", ".join(str(int(p) + 1) for p in unread_pages)
            note = f"PDF page{'s' if len(unread_pages) > 1 else ''} {pages}: floor plan found but not measured, so not in this total. {note}".strip()
        out.append({"key": key, "Surface": label, "Total (m²)": round(sum(values), 2) if ready else None, "Status": status, "Notes": note})
    return out


_FOUR_AREAS = ("floor", "ceiling", "inner_wall", "outer_wall")


def building_summary(schedules: Sequence[Mapping[str, Any]], names: Sequence[str], unread_pages: Sequence[int] = ()) -> list[dict[str, Any]]:
    """Every total, storey by storey and for the whole building. A total one storey could not measure stays open for the building too."""
    from collections import Counter

    twice = {n for n, c in Counter(names).items() if c > 1}
    names = [f"{n} ({i})" if n in twice else n for i, n in enumerate(names, 1)]
    rows = [[r for r in s.get("rows") or () if r["kind"] == "total"] for s in schedules]
    first = {r["key"]: r for page in reversed(rows) for r in page}
    four = {r["key"]: r for r in building_totals(schedules, unread_pages)}
    out = []
    for key in sorted(first, key=lambda k: (SECTIONS.index(first[k]["section"]), min(i for page in rows for i, r in enumerate(page) if r["key"] == k))):
        about, line, total, worst = first[key], {}, 0.0, MEASURED
        for name, page, s in zip(names, rows, schedules):
            r = next((r for r in page if r["key"] == key), None)
            line[name] = r["quantity"] if r else None
            if r:
                once = r["section"] in ("Roof", "Slab") and key not in ("slab_between", "slab_balcony", "slab_upper_edge", "slab_upper_volume", "slab_upper_mesh")
                times = 1 if once else max(1, len(s.get("levels_on_this_plan") or ()))
                total = None if total is None or r["quantity"] is None else total + r["quantity"] * times
                worst = max(worst, r["status"], key=(MEASURED, CONFIRMED, ESTIMATE, REVIEW).index)
        if key in four:
            total, worst = four[key]["Total (m²)"], four[key]["Status"]
        out.append({"Section": about["section"], "Item": about["item"], "Unit": about["unit"], **line,
                    "Whole building": round(total, 2) if total is not None else None, "Status": worst if total is not None else REVIEW})
    return out


def summary_csv(summary: Sequence[Mapping[str, Any]]) -> str:
    buf, summary = io.StringIO(), local_rows(summary)
    if summary:
        out = csv.DictWriter(buf, fieldnames=list(summary[0]))
        out.writeheader()
        out.writerows({k: "" if v is None else v for k, v in row.items()} for row in summary)
    return buf.getvalue()


def export_schedule_csv(schedule: Mapping[str, Any]) -> str:
    buf = io.StringIO()
    out = csv.writer(buf)
    out.writerow(["Section", "Item", "Quantity", "Unit", "How it counts", "Status", "Trades", "Notes", "Authorised"])
    for r in local_rows(display_rows(schedule)):
        out.writerow([r["Section"], r["Item"].strip(), "" if r["Quantity"] is None else r["Quantity"], r["Unit"], r["How it counts"], r["Status"], r["Trades"],
                      r["Notes"], "NO (Review Only)"])
    out.writerow([])
    out.writerow(["Checks", "Result", "Total", "Sum of parts", "Difference", "Unit"])
    for c in schedule.get("checks") or ():
        c = {**c, **{k: measure(c[k], c["unit"])[0] for k in ("total", "sum_of_parts", "difference")}, "unit": measure(0, c["unit"])[1]}
        out.writerow([c["check"], "OK" if c["passed"] else "CHECK THIS", c["total"], c["sum_of_parts"], c["difference"], c["unit"]])
    return buf.getvalue()


__all__ = ["ALL_TRADES", "SECTIONS", "build_takeoff_schedule", "building_summary", "building_totals", "summary_csv", "upper_slab_to_price", "points_listed_on_each_plan", "display_rows", "export_schedule_csv", "overlapping_spaces",
           "schedule_problems", "trade_rows", "unread_floor"]
