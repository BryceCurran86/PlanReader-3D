"""Windows the elevation draws one above another where the plan can only show one (CL14, CL19).

A plan is cut at one height, so two windows in one piece of wall, one over the other, look like a single window and carry a
single size. The elevation shows both. The second is taken only when it is known to be over or under that window:

* the window and another opening of the same outside wall stand on one elevation the same distance apart, and no other place
  on any elevation fits as well; or
* the plan has one window of that printed size, and the elevations draw that size in one place.

* Both frames are as wide as the window on the plan, centred on each other, and one has the height the plan prints.
* Solid wall stands between them. A bar between two panes is one window, and a floor between two storeys is two storeys.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from pb_residential_opening_heights import _GLAZED, _along, _outward_side

WIDTH_MM, PLACE_MM = 45.0, 60.0          # the window itself, as closely as its height is matched
OTHER_WIDTH_MM = 120.0                   # the opening that proves the wall may be drawn inside its trim
LEAST_WALL_MM, MOST_WALL_MM = 100.0, 600.0       # less is a bar, more is the floor of the next storey
WHOLE_MM = 2500.0                        # two windows and the wall between them fit in one storey
HEIGHT_MM = 80.0                         # a drawn frame against the height the plan prints
LEAST_HIGH_MM = 200.0
FLOOR_KINDS = ("door", "garage_door", "sliding_door", "stacker", "corner_stacker", "bifold", "entry_door")

Box = tuple[float, float, float, float]


def _mid(a: float, b: float) -> float:
    return (a + b) / 2.0


def stacked_windows(storeys: Sequence[Mapping[str, Any]], sheets: Sequence[Mapping[str, Any]],
                    heights: Mapping[tuple[int, str], float] | None = None) -> dict[tuple[int, str], list[dict[str, Any]]]:
    """``{(page, opening_id): [each further window over or under it]}``. ``storeys`` and ``sheets`` are those of ``heights_from_elevations``;
    ``heights`` are the ones already read, in mm."""
    heights = dict(heights or {})
    out: dict[tuple[int, str], list[dict[str, Any]]] = {}
    for st in storeys:
        mm, page, walls = float(st["mm_per_pt"]), int(st["page_index"]), {}
        for op in st["openings"]:
            b = op.get("bounds_pdf_pts")
            side = _outward_side(tuple(b), st["ring"], mm) if b and len(b) == 4 else None
            if side:
                a, z = _along(tuple(b), side)
                walls.setdefault(side, []).append((op, a, z))
        for ops in walls.values():
            for op, a, z in ops:
                if op.get("opening_category") not in _GLAZED:
                    continue
                known = _height(op, page, (z - a) * mm, heights)
                places = []
                for s, sheet in enumerate(sheets):
                    if not sheet.get("named", True):
                        continue
                    wide = [f for f in sheet["frames"] if abs((f[2] - f[0]) - (z - a)) * mm <= WIDTH_MM and (f[3] - f[1]) * mm >= LEAST_HIGH_MM]
                    for f in wide:
                        move = _mid(f[0], f[2]) - _mid(a, z)
                        others = {}
                        for q, qa, qz in ops:
                            if q is op or abs(_mid(qa, qz) - _mid(a, z)) * mm < 300.0:
                                continue
                            hit = [g for g in sheet["frames"] if abs((g[2] - g[0]) - (qz - qa)) * mm <= OTHER_WIDTH_MM
                                   and abs(_mid(g[0], g[2]) - _mid(qa, qz) - move) * mm <= PLACE_MM and _one_storey(f, g, mm)]
                            if hit:
                                others[str(q.get("opening_id"))] = (q, max(hit, key=lambda g: g[3]))
                        if others:
                            places.append((len(others), s, f, move, others))
                if not places and known and len(storeys) == 1:
                    places = _only_one_that_size(op, (z - a) * mm, known, st, sheets, heights)
                if not places:
                    continue
                best = max(p[0] for p in places)
                places = [p for p in places if p[0] == best]
                if len({p[1] for p in places}) > 1 or max(p[3] for p in places) - min(p[3] for p in places) > 2 * PLACE_MM / mm:
                    continue                                      # two places fit as well: neither is known to be this wall
                _n, s, _f, _move, others = places[0]
                stack = _stack([p[2] for p in places], mm)
                if len(stack) < 2 or (stack[0][3] - stack[-1][1]) * mm > WHOLE_MM:
                    continue
                if known:
                    named = [f for f in stack if abs((f[3] - f[1]) * mm - float(known)) <= HEIGHT_MM]
                    if not named:
                        continue
                    main = named[-1]                              # the one the plan is cut through or notes: the highest that fits
                else:
                    main = stack[-1]
                floor = [g[3] for q, g in others.values() if q.get("opening_category") in FLOOR_KINDS]
                rows = []
                for f in stack:
                    if f is main:
                        continue
                    height = (f[3] - f[1]) * mm
                    if known and abs(height - float(known)) <= WIDTH_MM:
                        height = float(known)                     # drawn alike: the printed size is the closer figure
                    rows.append({"width_mm": round((z - a) * mm, 1), "height_mm": round(height, 1), "below": f[3] > main[3],
                                 "lower_by_mm": round((f[3] - main[3]) * mm, 1), "sill_height_mm": round((max(floor) - f[3]) * mm, 1) if floor else None,
                                 "height_page_index": sheets[s]["page_index"], "height_frame_pdf_pts": [round(v, 1) for v in f]})
                if all(r["sill_height_mm"] is None or r["sill_height_mm"] >= -50.0 for r in rows):
                    out[(page, str(op.get("opening_id")))] = rows
    return out


def _height(op: Mapping[str, Any], page: int, width_mm: float, heights: Mapping[tuple[int, str], float]) -> float | None:
    return op.get("opening_height_mm") or op.get("height_mm") or heights.get((page, str(op.get("opening_id")))) or _code_height(op, width_mm)


def _only_one_that_size(op, width_mm: float, known: float, st, sheets, heights) -> list[tuple[int, int, Box, float, dict]]:
    """Where the elevations draw this size, when that is one place and no other opening on the plan could be what is drawn there."""
    mm, page = float(st["mm_per_pt"]), int(st["page_index"])
    for q in st["openings"]:
        b = q.get("bounds_pdf_pts")
        if q is op or not b or len(b) != 4:
            continue
        wide = max(b[2] - b[0], b[3] - b[1]) * mm
        high = _height(q, page, wide, heights)
        if abs(wide - width_mm) <= 2 * WIDTH_MM and (high is None or abs(float(high) - known) <= HEIGHT_MM):
            return []
    drawn = [(s, f) for s, sheet in enumerate(sheets) if sheet.get("named", True) for f in sheet["frames"]
             if abs((f[2] - f[0]) * mm - width_mm) <= WIDTH_MM]
    fits = [(s, f) for s, f in drawn if abs((f[3] - f[1]) * mm - known) <= HEIGHT_MM / 2.0]
    if not fits:
        return []
    s0, f0 = fits[0]
    if any(s != s0 or abs(_mid(f[0], f[2]) - _mid(f0[0], f0[2])) * mm > PLACE_MM or not _one_storey(f, f0, mm) for s, f in fits):
        return []
    return [(1, s0, f, 0.0, {}) for s, f in drawn if s == s0 and abs(_mid(f[0], f[2]) - _mid(f0[0], f0[2])) * mm <= PLACE_MM and _one_storey(f, f0, mm)
            and (f[3] - f[1]) * mm >= LEAST_HIGH_MM]


def _one_storey(f: Box, g: Box, mm: float) -> bool:
    """A frame of the same storey starts or ends within one storey's height of the other."""
    return (max(f[3], g[3]) - min(f[1], g[1])) * mm <= 3000.0


def _code_height(op: Mapping[str, Any], width_mm: float) -> float | None:
    """0621 is 600 high and 2100 wide, when it is 2100 wide on the plan too."""
    import re

    for m in re.finditer(r"(?<!\d)(\d{2})(\d{2})(?!\d)", str(op.get("label") or "")):
        high, wide = int(m.group(1)) * 100, int(m.group(2)) * 100
        if high >= 300 and abs(wide - width_mm) <= 60.0:
            return float(high)
    return None


def _stack(frames: Sequence[Box], mm: float) -> list[Box]:
    """The frames standing over each other with wall between, lowest first. Panes inside a frame are part of it."""
    whole: list[Box] = []
    for f in sorted(set(frames), key=lambda f: -(f[2] - f[0]) * (f[3] - f[1])):
        if not any(min(f[3], k[3]) - max(f[1], k[1]) > 0 for k in whole):
            whole.append(f)
    whole.sort(key=lambda f: -f[3])
    if any(not LEAST_WALL_MM <= (lo[1] - hi[3]) * mm <= MOST_WALL_MM for lo, hi in zip(whole, whole[1:])):
        return []
    return whole


HEAD_MM = 2100.0                         # where window heads stand when the plans print no head height


def further_windows(openings: Sequence[Mapping[str, Any]], measured: Mapping[str, Mapping[str, Any]], stacked: Mapping[str, Sequence[Mapping[str, Any]]],
                    *, head_mm: float | None) -> list[dict[str, Any]]:
    """Each further window as an opening of its own, in the same place on the plan at its own height."""
    out = []
    for o in openings:
        oid = str(o.get("opening_id"))
        for n, w in enumerate(stacked.get(oid) or (), 1):
            main = measured.get(oid) or {}
            high = float(main.get("opening_height_mm") or 0.0)
            sill = w.get("sill_height_mm")
            if sill is None and high:
                own = main.get("sill_height_mm")
                own = float(own) if own is not None else max(0.0, float(main.get("head_height_mm") or head_mm or HEAD_MM) - high)
                sill = own - float(w["lower_by_mm"])
            if sill is None or sill < -50.0:
                continue
            sill = round(max(0.0, float(sill)), 1)
            kept = {k: v for k, v in o.items() if k not in ("head_height_mm", "height_mm", "opening_height_mm", "sill_height_mm")}
            out.append({**kept, "opening_id": f"{oid}-{'under' if w['below'] else 'over'}" + (f"-{n}" if len(stacked[oid]) > 1 else ""),
                        "height_mm": w["height_mm"], "sill_height_mm": sill, "head_height_mm": round(sill + float(w["height_mm"]), 1), "stacked_with": oid,
                        "height_evidence": {"height_mm": w["height_mm"], "height_source": "elevation_frame_over_or_under_a_window",
                                            "height_page_index": w["height_page_index"], "height_frame_pdf_pts": w["height_frame_pdf_pts"]}})
    return out
