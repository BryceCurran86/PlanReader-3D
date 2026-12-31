"""Where on the drawing each take-off line comes from.

Every line of the schedule is followed back to the rooms, openings or outside wall it was measured on. Where the
figures of those places add up to the line, the line says so. Where a line is worked out from them (studs, sills,
soffit), it says that instead, and a line with no one place on the drawing (a count of printed symbols, say) says that.
Nothing is measured here.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Optional

ADDS_UP = "These places add up to this figure"
WORKED_OUT = "Worked out from these places"
READ_ON = "Read on PDF page "
NO_PLACE = "No single place: read from the whole sheet or its notes"
_NEAR = 0.02
_GLAZED = {"window", "sliding_door", "stacker", "glazed_door", "bifold_door"}
_INSIDE_WALLS = ("inner_wall", "paint.walls")
_OUTSIDE = ("outer_", "frame.outer", "slab", "soffit_bead")
_ROOF = ("roof", "ridge", "fascia", "gutter", "soffit", "barge", "gables", "downpipes", "hip", "valley")
_WET = ("membrane", "waterstop", "shower_screens", "splashback")
_WHOLE_FRAME = ("frame", "plates", "studs", "noggings")
_FROM_WINDOWS = ("sills", "flyscreens")
_FROM_GLAZED = ("glass", "reveals", "opening_flashing", "walls_of_glass")
_FROM_DOORS = ("hinges", "handle_sets", "door_seals", "paint.doors")


def _number(value: Any) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _source(key: str, take: Mapping[str, Any]) -> Optional[tuple[str, dict[str, Optional[float]]]]:
    """The kind of place a line is measured on, and what each such place gives it (None where that is not kept)."""
    m = take.get("measurements") or {}
    walls = (m.get("wall_measurements") or {}).get("rooms") or ()
    openings = [o for o in take.get("openings") or () if o.get("opening_id")]
    head, _, part = key.partition(".")

    def rooms(rows: Iterable[Mapping[str, Any]], field: str) -> dict[str, Optional[float]]:
        return {str(r.get("region_id")): _number(r.get(field)) for r in rows if _number(r.get(field)) != 0.0}

    def some(kinds: Optional[set[str]], value: Any = lambda o: None) -> dict[str, Optional[float]]:
        return {str(o["opening_id"]): value(o) for o in openings if kinds is None or o.get("opening_category") in kinds}

    if head in ("outdoor_floor_read", "ceiling_outdoor"):
        what, field = ("floor", "finished_installation_area_m2") if head == "outdoor_floor_read" else ("ceiling", "measured_ceiling_area_m2")
        rows = [r for r in m.get(f"{what}_measurements") or () if r.get("outdoors") and (not part or r.get("flooring_finish") == part)]
        return what.capitalize() + "s", rooms(rows, field)
    if head == "floor":
        rows = [r for r in m.get("floor_measurements") or () if not r.get("outdoors") if not part or str(r.get("flooring_finish") or "unspecified") == part]
        return "Floors", rooms(rows, "finished_installation_area_m2")
    if head == "ceiling":
        rows = [r for r in m.get("ceiling_measurements") or () if not r.get("outdoors") if not part or r.get("ceiling_profile") == part]
        return "Ceilings", rooms(rows, "measured_ceiling_area_m2")
    if head in ("skirting", "tile_skirting"):
        field = "net_skirting_lm" if head == "skirting" else "wet_area_tile_skirting_lm"
        return "Walls inside rooms", rooms((take.get("skirting") or {}).get("rooms") or (), field)
    if head == "architrave":
        items = (take.get("architraves") or {}).get("items") or ()
        return "Doors and windows", {str(i.get("opening_id")): _number(i.get("architrave_lm")) for i in items if _number(i.get("architrave_lm"))}
    if head == "openings":
        return "Doors and windows", some({part} if part else None, lambda o: 1.0)
    if head == "lintels" or head in _FROM_GLAZED:
        return "Doors and windows", some(None if head == "lintels" else _GLAZED)
    if head in _FROM_WINDOWS:
        return "Doors and windows", some({"window"})
    if key in _FROM_DOORS or head in _FROM_DOORS:
        return "Doors and windows", some({"door", "cavity_slider", "sliding_door"} if head != "hinges" else {"door"})
    if head == "cornice":
        return "Ceilings", rooms(m.get("ceiling_measurements") or (), "")
    if key.startswith(_INSIDE_WALLS) or key == "frame.inner":
        return "Walls inside rooms", rooms(walls, "net_wall_area_m2")
    if key.startswith(_OUTSIDE):
        return "Outside wall", {"all": None}
    trades = take.get("complete_trades") or {}
    if head in _WET:
        field = {"membrane.floor": "floor_membrane_m2", "membrane.shower": "shower_wall_membrane_m2", "membrane.upturn": ""}.get(key, "")
        return "Floors", rooms((trades.get("waterproofing") or {}).get("rooms") or (), field)
    if head == "cabinetry":
        fitted = [a for a in (take.get("cabinetry") or {}).get("assemblies") or () if not part or a.get("cabinetry_type") == part]
        each: dict[str, Optional[float]] = {}
        for a in fitted:
            each[str(a.get("region_id"))] = (each.get(str(a.get("region_id"))) or 0.0) + 1.0
        return "Floors", each
    if head in ("cabinetry_run", "benchtop", "bench_cut_outs") and not part:
        return "Floors", rooms((take.get("cabinetry") or {}).get("assemblies") or (), "")
    if head in ("shelving", "hanging_rail"):
        return "Floors", rooms(trades.get("robe_shelving") or (), "")
    if head == "cavity_kits":
        return "Doors and windows", some({"cavity_slider"}, lambda o: 1.0)
    return None


def _sheets(key: str, take: Mapping[str, Any]) -> list[int]:
    """The PDF pages other than the floor plan that a line was read from."""
    head = key.partition(".")[0]
    found = (take.get("complete_trades") or {}).get("electrical_and_plumbing") or {}
    drainage = (take.get("roof_and_exterior") or {}).get("roof_and_drainage") or {}
    if head == "electrical":
        return [int(n) for n in (found.get("electrical") or {}).get("source_pages") or ()]
    if head in ("plumbing", "fixture"):
        n = (found.get("plumbing") or {}).get("source_page")
        return [int(n)] if n else []
    if head == "downpipes" and drainage.get("downpipe_source_page"):
        return [int(drainage["downpipe_source_page"])]
    if head in _ROOF and head != "soffit_bead":
        at = (drainage.get("roof_plan_reading") or {}).get("page_index")
        return [int(at) + 1] if isinstance(at, int) else []
    return []


def line_places(page: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Each take-off line of this page with the places on the drawing it was measured on, ready to light up."""
    from pb_residential_audit_view import audit_items

    take = (page.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}
    drawn = {i["id"]: i for i in audit_items(page)}
    out = []
    for row in (take.get("schedule") or {}).get("rows") or ():
        found = _source(str(row.get("key") or ""), take)
        kind, gives = found if found else ("", {})
        at = [(drawn[f"{kind}:{i}"], v) for i, v in gives.items() if f"{kind}:{i}" in drawn]
        if row.get("key") in _WHOLE_FRAME:       # outside wall and the walls between rooms together
            at = [(i, None) for i in drawn.values() if i["id"] == "Outside wall:all" or i["kind"] == "Walls inside rooms"]
        sheets = _sheets(str(row.get("key") or ""), take)
        total = _number(row.get("quantity"))
        whole = bool(at) and len(at) == len(gives) and all(v is not None for _, v in at) and total is not None
        adds_up = whole and abs(sum(v for _, v in at) - total) <= _NEAR
        out.append({
            "id": f"Take-off lines:{row.get('key')}", "kind": "Take-off lines", "key": row.get("key"),
            "name": f"{row.get('section')}: {row.get('item')}",
            "measured": "Not measured" if total is None else f"{total:,.2f} {row.get('unit') or ''}".strip(),
            "status": row.get("status"), "note": ADDS_UP if adds_up else WORKED_OUT if at else READ_ON + ", ".join(map(str, sheets)) if sheets else NO_PLACE,
            "how": str(row.get("note") or ""), "adds_up": adds_up, "quantity": total, "unit": row.get("unit"),
            "places": [i["name"] for i, _ in at], "rings": [r for i, _ in at for r in i["rings"]],
            "sheets": sheets, "place_kind": kind, "filled": kind in ("Floors", "Ceilings", "Doors and windows"),
        })
    return out


def places_table(page: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The same, as rows for a spreadsheet: the sheet, the line, how it was reached and where on the page it sits."""
    rows = []
    for line in line_places(page):
        xs, ys = [p[0] for r in line["rings"] for p in r], [p[1] for r in line["rings"] for p in r]
        rows.append({"PDF page": int(page.get("page_index") or 0) + 1, "Line": line["name"], "Quantity": line["quantity"], "Unit": line["unit"],
                     "Status": line["status"], "Where from": line["note"], "Places": "; ".join(line["places"]), "How": line["how"],
                     "Box on page (points)": ", ".join(f"{v:.1f}" for v in (min(xs), min(ys), max(xs), max(ys))) if xs else ""})
    return rows


__all__ = ["line_places", "places_table", "ADDS_UP", "WORKED_OUT", "READ_ON", "NO_PLACE"]
