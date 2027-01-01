"""Pick a measured room, ceiling, wall or opening and see exactly where it was measured on the drawing.

Shows what the reading already holds: no shape is traced, moved or tidied here, so what is lit up is what was measured.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import fitz

from pb_residential_heights_ceilings import window_height_is_assumed

KINDS = ("Floors", "Ceilings", "Walls inside rooms", "Outside wall", "Doors and windows", "Take-off lines")
_COLOURS = {"Floors": (0.05, 0.55, 0.40), "Ceilings": (0.45, 0.25, 0.80), "Walls inside rooms": (0.10, 0.35, 0.90),
            "Outside wall": (0.85, 0.15, 0.15), "Doors and windows": (0.95, 0.50, 0.05), "Take-off lines": (0.85, 0.10, 0.55)}
STRAIGHT_DEG, SHORTEST_SIDE_MM = 2.0, 300.0
AROUND_PT, PICTURE_PX = 90.0, 1800.0


def _sides(ring: Sequence[Sequence[float]], mm: float) -> list[list[Sequence[float]]]:
    """The straight sides of a closed outline, each as its points in order."""
    pts = [p for i, p in enumerate(ring) if i == 0 or math.dist(p, ring[i - 1]) > 0.01]
    if len(pts) > 1 and math.dist(pts[0], pts[-1]) <= 0.01:
        pts.pop()
    if len(pts) < 3:
        return []

    def turns(i: int) -> bool:
        (ax, ay), (bx, by), (cx, cy) = pts[i - 1], pts[i], pts[(i + 1) % len(pts)]
        off = math.degrees(math.atan2(cy - by, cx - bx) - math.atan2(by - ay, bx - ax))
        return abs((off + 180.0) % 360.0 - 180.0) > STRAIGHT_DEG

    corners = [i for i in range(len(pts)) if turns(i)]
    sides = []
    for n, at in enumerate(corners):
        end = corners[(n + 1) % len(corners)]
        run = [pts[k % len(pts)] for k in range(at, (end if end > at else end + len(pts)) + 1)]
        if math.dist(run[0], run[-1]) * mm >= SHORTEST_SIDE_MM:
            sides.append(run)
    return sides


def audit_items(page: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Everything measured on this page that has a place on the drawing, with the figure the take-off uses."""
    take = (page.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}
    m = take.get("measurements") or {}
    walls = m.get("wall_measurements") or {}
    mm = float(page.get("mm_per_pt") or 0.0)
    rooms = {str(r.get("region_id")): r for r in page.get("regions") or ()}
    items: list[dict[str, Any]] = []

    def add(kind: str, ident: Any, name: Any, measured: str, rings: list[Any], *, filled: bool, note: str = "") -> None:
        rings = [r for r in rings if len(r) >= 2]
        if rings:
            items.append({"id": f"{kind}:{ident}", "kind": kind, "name": str(name or "No name on plan"), "measured": measured,
                          "note": note, "rings": rings, "filled": filled})

    def of(room: Mapping[str, Any]) -> list[Any]:
        return [room.get("polygon_pdf_pts") or [], *(room.get("interior_hole_rings_pdf_pts") or ())]

    def figure(value: Any, unit: str) -> str:
        return f"{float(value):,.2f} {unit}" if isinstance(value, (int, float)) and not isinstance(value, bool) else "Not measured"

    for kind, rows, field in (("Floors", m.get("floor_measurements"), "finished_installation_area_m2"),
                              ("Ceilings", m.get("ceiling_measurements"), "measured_ceiling_area_m2"),
                              ("Walls inside rooms", walls.get("rooms"), "net_wall_area_m2")):
        for row in rows or ():
            room = rooms.get(str(row.get("region_id")))
            if room is None:
                continue
            if kind == "Walls inside rooms":
                left_out = len(row.get("deducted_opening_ids") or ())
                note = f"{figure(row.get('wall_perimeter_m'), 'm')} round, {figure(row.get('wall_height_m'), 'm')} high, {left_out} openings taken out"
            else:
                note = f"{figure(room.get('area_m2'), 'm²')} drawn" if kind == "Floors" else str(row.get("ceiling_profile") or "").capitalize()
            add(kind, row["region_id"], row.get("display_name"), figure(row.get(field), "m²"), of(room), filled=kind != "Walls inside rooms", note=note)
    outer = page.get("exterior_wall_envelope") or {}
    loops = [r for r in [outer.get("outer_ring_pdf_pts") or [], *(outer.get("other_outer_rings_pdf_pts") or ())] if len(r) >= 3]
    if loops:
        add("Outside wall", "all", "Whole outside wall", figure(outer.get("perimeter_m"), "m"), [[*r, r[0]] for r in loops], filled=False,
            note=f"{figure(walls.get('external_wall_net_area_m2'), 'm²')}, openings taken out")
        for n, side in enumerate((s for r in loops for s in _sides(r, mm)), start=1):
            add("Outside wall", n, f"Side {n}", figure(math.dist(side[0], side[-1]) * mm / 1000.0, "m"), [side], filled=False)
    for o in take.get("openings") or ():
        box = o.get("bounds_pdf_pts")
        if not (isinstance(box, (list, tuple)) and len(box) == 4):
            continue
        x0, y0, x1, y1 = box
        wide, high = o.get("takeoff_width_mm"), o.get("opening_height_mm")
        size = f"{wide:,.0f} wide" if isinstance(wide, (int, float)) else "Width not read"
        size += f" x {high:,.0f} high" if isinstance(high, (int, float)) else ", height not read"
        if window_height_is_assumed(o):
            size += " (standard height, not on the plans)"
        what = str(o.get("opening_category") or "opening").replace("_", " ").capitalize()
        add("Doors and windows", o.get("opening_id"), f"{what} {o['label']}" if o.get("label") else what, size,
            [[(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]], filled=True, note=" / ".join(str(n) for n in o.get("adjacent_room_names") or ()))
    return items


def draw_item(page: Any, item: Mapping[str, Any], *, close_up: bool = True) -> bytes:
    """The drawing with this one item lit up, as a PNG: close up round it, or the whole sheet."""
    colour, turn = _COLOURS[item["kind"]], page.rotation_matrix
    rings = [[fitz.Point(*p) * turn for p in ring] for ring in item["rings"]]
    with fitz.open() as out:
        sheet = out.new_page(width=page.rect.width, height=page.rect.height)
        sheet.show_pdf_page(sheet.rect, page.parent, page.number)
        shape = sheet.new_shape()
        for ring in rings:
            shape.draw_polyline(ring)
        if item["filled"]:
            shape.finish(color=colour, fill=colour, fill_opacity=0.30, width=1.4, even_odd=True, closePath=True)
        else:
            shape.finish(color=colour, width=3.0, stroke_opacity=0.75, closePath=False)
        shape.commit()
        view = sheet.rect
        if close_up:
            xs, ys = [p.x for r in rings for p in r], [p.y for r in rings for p in r]
            view = fitz.Rect(min(xs) - AROUND_PT, min(ys) - AROUND_PT, max(xs) + AROUND_PT, max(ys) + AROUND_PT) & sheet.rect
        zoom = min(4.0, PICTURE_PX / max(view.width, view.height, 1.0))
        return sheet.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=view, alpha=False).tobytes("png")


def render_audit_view(st: Any, page: Mapping[str, Any], picture: Any, *, key: str) -> None:
    """The list to pick from and the drawing beside it. ``picture(item, close_up)`` gives the PNG."""
    from pb_residential_line_places import line_places

    items = [*audit_items(page), *(i for i in line_places(page) if i["rings"])]
    if not items or not hasattr(st, "columns") or not hasattr(st, "radio"):
        return
    st.subheader("Check a measurement on the drawing")
    kinds = [k for k in KINDS if any(i["kind"] == k for i in items)]
    kind = st.radio("Show", kinds, horizontal=True, key=f"audit_kind_{key}")
    shown = [i for i in items if i["kind"] == kind]
    left, right = st.columns([2, 3])
    with left:
        st.caption("Click a row to light it up on the drawing.")
        event = st.dataframe([{"Item": i["name"], "Measured": i["measured"], "Details": i["note"]} for i in shown], hide_index=True,
                             use_container_width=True, on_select="rerun", selection_mode="single-row", key=f"audit_rows_{key}_{kind}")
        rows = list(getattr(getattr(event, "selection", None), "rows", None) or ())
        close_up = st.toggle("Zoom in on it", value=True, key=f"audit_zoom_{key}")
    item = shown[rows[0] if rows and rows[0] < len(shown) else 0]
    with right:
        st.image(picture(item, close_up), caption=f"{item['name']}: {item['measured']}", use_container_width=True)
