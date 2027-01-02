"""What a room is, where the plan prints no name in it, told from what the plan does draw there.

* A small room with a toilet in it, or a shower and a basin, is a bathroom, with only a toilet a WC; a room with a cooktop is a kitchen.
  A sink alone says nothing: it may be a basin, a laundry tub or a kitchen's.
* Where a sheet numbers its storage cages ("ST-01", "ST-02", "ST-03"), each in a space of its own, each is a store.
* Once the sheet's toilets have been read, a room too big for a laundry with no fitting in it is no wet room. That is a reading of what is not there, so what
  turns on it stays an estimate.
Names keep "(no name on plan)", so the list says plainly that they were not printed.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

UNNAMED_BASIS = "a_door_opens_into_it"
BY_FITTINGS, NO_FITTINGS, STORE_NUMBER = "fittings_drawn_in_it", "no_fittings_drawn_in_it", "store_number_printed_in_it"
DRY_ROOM = "ROOM WITH NO FITTINGS (no name on plan)"
_STORE_NUMBER_RE = re.compile(r"^ST[-. ]?(\d{1,3})$", re.IGNORECASE)
FEWEST_STORES, BIGGEST_CAGE_M2, A_FEW_ROOMS = 3, 40.0, 6
BIGGEST_WC_M2, BIGGEST_BATHROOM_M2, SMALLEST_DRY_ROOM_M2, BIGGEST_DRY_ROOM_M2 = 2.5, 14.0, 9.0, 150.0


def _shape(region: Mapping[str, Any]):
    from shapely.geometry import Polygon

    ring = region.get("polygon_pdf_pts") or ()
    return Polygon(ring, [h for h in region.get("interior_hole_rings_pdf_pts") or () if len(h) >= 3]).buffer(0) if len(ring) >= 3 else Polygon()


def stores_by_their_numbers(regions: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]]) -> list[dict[str, Any]]:
    """Storage cages told by the numbers a sheet gives them: three or more numbers, each in a space of its own."""
    from shapely.geometry import Point

    at: dict[str, list[Any]] = {}
    for w in words or ():
        if m := _STORE_NUMBER_RE.match(str(w[4]).strip()):
            at.setdefault(f"ST-{m.group(1)}", []).append(Point((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0))
    rows = [dict(r) for r in regions]
    found: dict[int, str] = {}
    for k, r in enumerate(rows):
        if r.get("name_basis") == UNNAMED_BASIS and float(r.get("area_m2") or 0.0) <= BIGGEST_CAGE_M2:
            shape = _shape(r)
            inside = [n for n, places in at.items() if any(shape.contains(p) for p in places)]
            if len(inside) == 1:
                found[k] = inside[0]
    if len(set(found.values())) >= FEWEST_STORES:
        for k, number in found.items():
            rows[k].update(labels=[f"STORE {number}"], display_name=f"STORE {number}", name_basis=STORE_NUMBER)
    return rows


def rooms_by_their_fittings(regions: Sequence[Mapping[str, Any]], fixtures: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    from shapely.geometry import Point

    drawn = [(str(f.get("kind")), Point((f["bounds_pt"][0] + f["bounds_pt"][2]) / 2.0, (f["bounds_pt"][1] + f["bounds_pt"][3]) / 2.0))
             for f in fixtures or () if f.get("source") == "drawn" and len(f.get("bounds_pt") or ()) == 4]
    toilets_read = any(kind == "toilet" for kind, _p in drawn)
    rows = [dict(r) for r in regions]
    for r in rows:
        if r.get("name_basis") != UNNAMED_BASIS:
            continue
        shape, area = _shape(r), float(r.get("area_m2") or 0.0)
        here = {kind for kind, p in drawn if shape.buffer(1.0).contains(p)}
        name = None
        if area <= BIGGEST_BATHROOM_M2 and "cooktop" not in here and ("toilet" in here or "shower" in here and here & {"vanity", "bath"}):
            name = "WC" if area <= BIGGEST_WC_M2 and not here & {"shower", "bath"} else "BATHROOM"
        elif "cooktop" in here and not here & {"toilet", "shower", "bath"}:
            name = "KITCHEN"
        if name:
            r.update(labels=[name], display_name=f"{name} (no name on plan)", name_basis=BY_FITTINGS)
        elif not here and toilets_read and SMALLEST_DRY_ROOM_M2 <= area <= BIGGEST_DRY_ROOM_M2:
            r.update(labels=["ROOM WITH NO FITTINGS"], display_name=DRY_ROOM, name_basis=NO_FITTINGS)
    return rows


def named_by_what_is_drawn(regions: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]], fixtures_of) -> list[dict[str, Any]]:
    """``fixtures_of(regions)`` reads the fittings in the rooms it is given; asked only where a room still has no name.

    A busy sheet takes minutes to read whole, so a few unnamed rooms are read one by one, with a bathroom or two that the plan does name to
    show whether its toilets can be read at all."""
    if not any(r.get("name_basis") == UNNAMED_BASIS for r in regions):
        return [dict(r) for r in regions]
    rows = stores_by_their_numbers(regions, words)
    unnamed = [r for r in rows if r.get("name_basis") == UNNAMED_BASIS]
    # a small one is read as a bathroom would be, to see whether the fittings of one are there
    as_read = [{**r, "display_name": "BATHROOM"} if r.get("name_basis") == UNNAMED_BASIS and float(r.get("area_m2") or 0.0) <= BIGGEST_BATHROOM_M2 else r for r in rows]
    if not unnamed:
        return rows
    if len(unnamed) > A_FEW_ROOMS:
        return rooms_by_their_fittings(rows, fixtures_of(as_read))
    from pb_residential_drawn_fixtures import WET_RE

    drawn = [f for r in as_read if r.get("name_basis") == UNNAMED_BASIS for f in fixtures_of([r]) or ()]
    for r in sorted((r for r in rows if WET_RE.search(str(r.get("display_name") or ""))), key=lambda r: float(r.get("area_m2") or 0.0))[:3]:
        if any(f.get("kind") == "toilet" for f in drawn):
            break
        drawn += fixtures_of([r]) or ()
    return rooms_by_their_fittings(rows, drawn)
