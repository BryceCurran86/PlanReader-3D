"""Put the plan right by clicking on it: the outside wall, windows, doors and rooms. Every quantity is then worked out again."""
from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any, Mapping, Sequence

import fitz

from pb_residential_plan_corrections import (
    OPENING_KINDS, corrected_outer_wall, corrected_rooms, corrections_for, key_of, plan_corrections, save_corrections, saved_corrections)

WALL, ROOM = 1, 2
WALL_COLOUR, ROOM_COLOUR = "#d62728", "#2ca02c"
KIND_COLOURS = {"window": "#1f77b4", "door": "#9467bd", "sliding_door": "#17becf", "garage_door": "#ff7f0e", "robe_slider": "#8c564b", "open_passage": "#7f7f7f"}
KIND_ROWS = {kind: n for n, kind in enumerate(OPENING_KINDS, 3)}
PICTURE_PX = 2600
JOG_PT = 1.2                   # corners closer than this to a straight wall are not offered as corners to drag
MOST_SNAPS = 2000


def corrections_folder() -> Path:
    return Path(os.environ.get("PLANREADER_DATA_DIR", Path.cwd() / "planreader_data")) / "plan_corrections"


def corrections_kept(digest: str) -> dict[str, dict[str, Any]]:
    return saved_corrections(corrections_folder(), digest)


def plan_key(page: Mapping[str, Any]) -> str:
    return key_of(page["page_index"], int((page.get("plan_on_sheet") or {}).get("number") or 0))


def kind_of(category: Any) -> str:
    text = str(category or "").lower()
    if "garage" in text:
        return "garage_door"
    if "robe" in text:
        return "robe_slider"
    if "window" in text or "glaz" in text or "louvre" in text:
        return "window"
    if "passage" in text:
        return "open_passage"
    if any(k in text for k in ("slid", "stacker", "bifold", "cavity")):
        return "sliding_door"
    return "door"


def opening_line(o: Mapping[str, Any]) -> tuple[tuple[float, float], tuple[float, float]] | None:
    """The line across an opening, from one side of it to the other."""
    c = o.get("corners_pdf_pts")
    if c and len(c) == 4:
        sides = sorted(((math.dist(c[i], c[(i + 1) % 4]), i) for i in range(4)))[:2]
        ends = [tuple((c[i][k] + c[(i + 1) % 4][k]) / 2 for k in (0, 1)) for _d, i in sides]
        return ends[0], ends[1]
    b = o.get("bounds_pdf_pts")
    if not b:
        return None
    x0, y0, x1, y1 = b
    level = str(o.get("axis") or ("vertical" if y1 - y0 > x1 - x0 else "horizontal")) != "vertical"
    return ((x0, (y0 + y1) / 2), (x1, (y0 + y1) / 2)) if level else (((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1))


def outside_rings(page: Mapping[str, Any]) -> list[list[tuple[float, float]]]:
    from shapely.geometry import Polygon

    wall = page.get("exterior_wall_envelope") or (page.get("residential_review") or {}).get("outer_wall") or {}
    rings = [r for r in (wall.get("outer_ring_pdf_pts"), *(wall.get("other_outer_rings_pdf_pts") or ())) if r] if wall.get("status") == "CANDIDATE" else []
    if not rings:
        old = (page.get("exterior") or {}).get("polygon_pdf_pts")
        rings = [old] if old else []
    out = []
    for r in rings:
        shape = Polygon(r).simplify(JOG_PT)
        if not shape.is_empty and shape.geom_type == "Polygon":
            out.append([(float(x), float(y)) for x, y in list(shape.exterior.coords)[:-1]])
    return out


def view_of(page: Mapping[str, Any], sheet: fitz.Rect) -> fitz.Rect:
    """The part of the sheet the plan is on, with room round it for what was missed."""
    points = [p for r in page.get("regions") or () for p in r.get("polygon_pdf_pts") or ()] + [p for r in outside_rings(page) for p in r]
    for o in page.get("openings") or ():
        points += list(opening_line(o) or ())
    if not points:
        return sheet
    x0, y0 = min(p[0] for p in points), min(p[1] for p in points)
    x1, y1 = max(p[0] for p in points), max(p[1] for p in points)
    room = 0.12 * max(x1 - x0, y1 - y0)
    return fitz.Rect(x0 - room, y0 - room, x1 + room, y1 + room) & sheet


def plan_picture(pdf: bytes, page: Mapping[str, Any], unread: Sequence[Mapping[str, Any]]) -> tuple[bytes, fitz.Rect]:
    """The plan with the rooms that were read tinted green and floor in no room tinted red."""
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        sheet = doc[page["page_index"]]
        view = view_of(page, sheet.rect)
        turn = sheet.derotation_matrix
        for region in page.get("regions") or ():
            pts = region.get("polygon_pdf_pts") or ()
            if len(pts) >= 3 and region.get("role") == "named_region":
                sheet.draw_polyline([fitz.Point(*p) * turn for p in pts], color=None, fill=(0.2, 0.7, 0.3), fill_opacity=0.13, closePath=True)
        for gap in unread:
            sheet.draw_rect(fitz.Rect(gap["bounds_pdf_pts"]) * turn, color=(0.85, 0.1, 0.1), fill=(0.95, 0.2, 0.2), fill_opacity=0.18, width=0.8)
        zoom = PICTURE_PX / max(view.width, view.height)
        return sheet.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=view, alpha=False).tobytes("png"), view


def shapes_for(page: Mapping[str, Any], view: fitz.Rect, change: Mapping[str, Any]) -> list[dict[str, Any]]:
    def pct(p):
        return [100.0 * (p[0] - view.x0) / view.width, 100.0 * (p[1] - view.y0) / view.height]
    out = [{"id": f"wall:{i}", "takeoff_row_id": WALL, "label": "Outside wall", "unit": "m", "colour": WALL_COLOUR, "kind": "polygon", "points": [pct(p) for p in ring]}
           for i, ring in enumerate(outside_rings(page))]
    for i, r in enumerate(change.get("rooms") or ()):
        out.append({"id": f"room:{i}", "takeoff_row_id": ROOM, "label": r.get("name") or "Room", "unit": "m2", "colour": ROOM_COLOUR, "kind": "polygon",
                    "points": [pct(p) for p in r["points"]]})
    for i, o in enumerate(page.get("openings") or ()):
        ends = opening_line(o)
        if ends is None:
            continue
        kind = kind_of(o.get("opening_category") or o.get("kind"))
        (x1, y1), (x2, y2) = pct(ends[0]), pct(ends[1])
        out.append({"id": f"opening:{i}", "takeoff_row_id": KIND_ROWS[kind], "label": f"{OPENING_KINDS[kind]} {o.get('label') or ''}".strip(), "unit": "m",
                    "colour": KIND_COLOURS[kind], "kind": "line", "x1": x1, "y1": y1, "x2": x2, "y2": y2})
    return out


def snap_places(page: Mapping[str, Any], view: fitz.Rect) -> list[dict[str, float]]:
    """Corners of the rooms and ends of the walls and openings, for a click to catch on."""
    points = [p for r in outside_rings(page) for p in r] + [p for r in page.get("regions") or () for p in r.get("polygon_pdf_pts") or ()]
    for seg in page.get("structural_wall_segments_pdf_pts") or ():
        if isinstance(seg, (list, tuple)) and len(seg) == 2 and all(isinstance(p, (list, tuple)) and len(p) == 2 for p in seg):
            points += list(seg)
    seen = {}
    for x, y in points:
        if view.x0 <= x <= view.x1 and view.y0 <= y <= view.y1:
            seen.setdefault((round(x), round(y)), {"x": 100.0 * (x - view.x0) / view.width, "y": 100.0 * (y - view.y0) / view.height})
    return list(seen.values())[:MOST_SNAPS]


def _moved(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]], view: fitz.Rect) -> bool:
    return len(a) != len(b) or any(abs(p[0] - q[0]) * view.width > 25.0 or abs(p[1] - q[1]) * view.height > 25.0 for p, q in zip(a, b))    # a quarter point


def change_from(shapes: Sequence[Mapping[str, Any]], before: Sequence[Mapping[str, Any]], page: Mapping[str, Any], view: fitz.Rect,
                change: Mapping[str, Any], names: Mapping[str, str] | None = None) -> dict[str, Any]:
    """What has to be kept so that the next reading gives the plan as it now stands on screen."""
    def at(p):
        return [round(view.x0 + p[0] / 100.0 * view.width, 3), round(view.y0 + p[1] / 100.0 * view.height, 3)]
    old = {s["id"]: s for s in before}
    now = {s["id"]: s for s in shapes}
    out: dict[str, Any] = {}

    walls = [s for s in shapes if s.get("kind") == "polygon" and s.get("takeoff_row_id") == WALL]
    were = [s for s in before if s["takeoff_row_id"] == WALL]
    if walls and ([s["id"] for s in walls] != [s["id"] for s in were] or any(_moved(s["points"], old[s["id"]]["points"], view) for s in walls)):
        out["outline"] = [[at(p) for p in s["points"]] for s in walls]
    elif walls and change.get("outline"):
        out["outline"] = change["outline"]

    rooms = [s for s in shapes if s.get("kind") == "polygon" and s.get("takeoff_row_id") == ROOM]
    if rooms:
        out["rooms"] = [{"name": (names or {}).get(s["id"], "" if s["id"] not in old or old[s["id"]]["label"] == "Room" else old[s["id"]]["label"]),
                         "points": [at(p) for p in s["points"]]} for s in rooms]

    openings = page.get("openings") or ()
    gone, new = [list(p) for p in change.get("openings_removed") or ()], []
    rows = {n: kind for kind, n in KIND_ROWS.items()}
    mine = {}
    for i, o in enumerate(openings):
        sid = f"opening:{i}"
        if sid not in old:
            continue
        corrected = str(o.get("gap_kind") or "") == "corrected_on_the_plan"
        s = now.get(sid)
        same = s is not None and not _moved([[s["x1"], s["y1"]], [s["x2"], s["y2"]]], [[old[sid][k] for k in ("x1", "y1")], [old[sid][k] for k in ("x2", "y2")]], view)
        if corrected and s is not None:
            mine[sid] = o
        elif not corrected and not same:
            b = o["bounds_pdf_pts"]
            gone.append([round((b[0] + b[2]) / 2, 3), round((b[1] + b[3]) / 2, 3)])
            if s is not None:
                mine[sid] = o
    for s in shapes:
        kind = rows.get(s.get("takeoff_row_id"))
        if s.get("kind") != "line" or kind is None or (s["id"] in old and s["id"] not in mine):
            continue
        o = mine.get(s["id"]) or {}
        height = o.get("height_mm") or o.get("opening_height_mm")
        new.append({"kind": kind, "a": at([s["x1"], s["y1"]]), "b": at([s["x2"], s["y2"]]),
                    **({"label": str(o["label"])} if o.get("label") else {}), **({"height_mm": float(height)} if height else {})})
    if gone:
        out["openings_removed"] = gone
    if new:
        out["openings_added"] = new
    return out


def check_change(change: Mapping[str, Any], mm_per_pt: float) -> None:
    """Raise ValueError, in words for the screen, where a correction cannot be used."""
    from pb_residential_plan_corrections import corrected_openings

    with plan_corrections({"0": change}):
        assert corrections_for(0) is not None
        corrected_outer_wall({}, 0, mm_per_pt)
        corrected_openings((), 0, mm_per_pt, ())
        corrected_rooms((), 0, mm_per_pt)


def mm_per_pt_of(page: Mapping[str, Any]) -> float | None:
    review = page.get("residential_review") or {}
    for value in (page.get("mm_per_pt"), ((review.get("unified_nine_trade_takeoff") or {}).get("measurements") or {}).get("mm_per_pt"),
                  (review.get("dimension_audit") or {}).get("mm_per_pt")):
        if value:
            return float(value)
    return None


def render_plan_editor(st: Any, source: Any, report: Mapping[str, Any], page: Mapping[str, Any], *, key: str, read_again: Any) -> None:
    """The plan on screen with what was read drawn on it, to be put right by clicking. ``read_again()`` works the quantities out afresh."""
    from pb_sheet_orientation import drawn_upright
    from planreader_line_mapper import plan_line_editor

    scale = mm_per_pt_of(page)
    if not scale:
        st.info("This sheet has no confirmed scale, so it cannot be put right on screen yet.")
        return
    kept = corrections_kept(source.digest)
    where = plan_key(page)
    change = kept.get(where) or {}
    checks = (((page.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}).get("schedule") or {}).get("checks") or ()
    unread = next((c.get("spaces") or () for c in checks if c.get("check") == "Rooms fill the space inside the outer wall"), ())
    picture, view = plan_picture(drawn_upright(source.path.read_bytes(), report), page, unread)
    before = shapes_for(page, view, change)
    rows = [{"id": WALL, "label": "Outside wall", "unit": "outline", "colour": WALL_COLOUR, "shape": "polygon", "group": "Walls and rooms"},
            {"id": ROOM, "label": "Room", "unit": "outline", "colour": ROOM_COLOUR, "shape": "polygon", "group": "Walls and rooms"},
            *({"id": KIND_ROWS[k], "label": name, "unit": "across the opening", "colour": KIND_COLOURS[k], "shape": "line", "group": "Windows and doors"}
              for k, name in OPENING_KINDS.items())]
    st.caption("Red is the outside wall. Green rooms were read. Floor tinted red is in no room yet.")
    px_per_m = PICTURE_PX / max(view.width, view.height) / (scale / 1000.0)
    drawn = plan_line_editor(picture, before, rows, px_per_m=px_per_m, revision=0, key=f"plan_fix_{key}_{abs(hash(str(change))) % 10**9}",
                             active_row_id=KIND_ROWS["window"], review_snap_targets=snap_places(page, view), plan_fix=True)
    shapes = before if drawn is None else drawn
    names = {}
    for n, s in enumerate(s for s in shapes if s.get("takeoff_row_id") == ROOM and s.get("kind") == "polygon"):
        was = next((b["label"] for b in before if b["id"] == s["id"]), "")
        names[s["id"]] = str(st.text_input(f"Name of the room you drew ({n + 1})", value="" if was == "Room" else was, key=f"plan_fix_room_{key}_{s['id']}") or "")
    from pb_whole_building_ui import render_room_edit
    if edited := render_room_edit(st, page, scale=scale, key=f"{key}_{abs(hash(str(change))) % 10**9}"):
        save_corrections(corrections_folder(), source.digest, {**kept, where: {**change, "rooms": [*(change.get("rooms") or ()), *edited]}})
        read_again()
        return
    wanted = change_from(shapes, before, page, view, change, names)
    if wanted != dict(change):
        if st.button("Use these changes and measure again", type="primary", key=f"plan_fix_use_{key}"):
            try:
                check_change(wanted, scale)
            except ValueError as exc:
                st.error(str(exc))
                return
            save_corrections(corrections_folder(), source.digest, {**kept, where: wanted})
            read_again()
    if change and st.button("Go back to the plan as the app read it", key=f"plan_fix_undo_{key}"):
        save_corrections(corrections_folder(), source.digest, {k: v for k, v in kept.items() if k != where})
        read_again()


__all__ = ["change_from", "corrections_kept", "kind_of", "opening_line", "plan_key", "render_plan_editor", "shapes_for"]
