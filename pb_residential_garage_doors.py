"""Garage doors: a wide opening in a wall that the plan itself calls a sectional, panel-lift, tilt or roller door (CL16/CL18)."""
from __future__ import annotations

import re
from typing import Any, Sequence

MIN_WIDE_MM, MAX_WIDE_MM = 1900.0, 6500.0
MOST_GARAGE_TAGS = 4
WALL_MM = (70.0, 400.0)
NAME_REACH_MM = 1800.0               # the note is usually printed inside the garage, over the open door
NOTE_REACH_MM = 2700.0               # and a note, not a tag, may stand as far in as the raised door comes
_ONE_WORD = re.compile(r"^SECTIONAL$|^ROLLER$|^ROLLERDOOR$|^RD\s*-?\s*\d{1,2}$|^GD\s*-?\s*\d{1,2}$")
# drawn lettering is read a line at a time
_WHOLE_NOTE = re.compile(r"^(?:SECTIONAL|ROLLER|PANEL\s?LIFT|TILT|GARAGE)(?:\s(?:OVERHEAD|O/?H|GARAGE|PANEL\s?LIFT|PANEL|LIFT|ROLLER))*\sDOORS?$")
_TWO_WORDS = {"PANEL": "LIFT", "PANELIFT": "DOOR", "TILT": "DOOR", "GARAGE": "DOOR"}


def storey_letter(words: Sequence[Sequence[Any]]) -> str:
    """The letter a plan puts before its tags for the storey: GW01 and GD01 on the ground floor, FW01 and FD01 on the first."""
    found: dict[str, set[str]] = {}
    for w in words or ():
        if m := re.fullmatch(r"([GFUL])W\s*-?\s*(\d{1,2})", str(w[4]).strip().upper()):
            found.setdefault(m.group(1), set()).add(m.group(2))
    return next(iter(found)) if len(found) == 1 and len(next(iter(found.values()))) >= 2 else ""


def without_storey_letter(words: Sequence[Sequence[Any]], letter: str) -> list[tuple]:
    tag = re.compile(letter + r"([WD]\s*-?\s*\d{1,3}[A-Z]?)")
    return [(*tuple(w)[:4], m.group(1) if (m := tag.fullmatch(str(w[4]).strip().upper())) else w[4], *tuple(w)[5:]) for w in words or ()]


def garage_door_names(words: Sequence[Sequence[Any]]) -> list[tuple[str, float, float]]:
    """(text, x, y) wherever the plan names a garage door."""
    rows = [(str(w[4]).strip().strip(".,()").upper(), *(float(v) for v in tuple(w)[:4])) for w in words or ()]
    out = []
    for text, x0, y0, x1, y1 in rows:
        ok = bool(_ONE_WORD.match(text) or _WHOLE_NOTE.match(text))
        if not ok and text in _TWO_WORDS:
            size = min(x1 - x0, y1 - y0)
            ok = any(t.startswith(_TWO_WORDS[text]) and max(a0 - x1, x0 - a1, 0) <= 1.2 * size and max(b0 - y1, y0 - b1, 0) <= 1.2 * size
                     for t, a0, b0, a1, b1 in rows)
        if ok:
            out.append((text, (x0 + x1) / 2, (y0 + y1) / 2))
    # a round tag prints GD over 01; where the windows are GW the G is the ground floor, and GD any door
    if not any(re.match(r"GW\b|GW\s*-?\s*\d", t) for t, *_ in rows):
        for text, x0, y0, x1, y1 in rows:
            if text == "GD":
                high = y1 - y0
                under = [(t, b1) for t, a0, b0, a1, b1 in rows if re.fullmatch(r"\d{1,2}", t) and abs((a0 + a1) - (x0 + x1)) <= high and -0.6 * high <= b0 - y1 <= 1.2 * high]
                if len(under) == 1:
                    out.append((f"GD{under[0][0]}", (x0 + x1) / 2, (y0 + under[0][1]) / 2))
    # a house has a garage door or two, and GD01 to GD18 are its glass doors; a row of townhouses has two at most to each garage it names
    garages = sum(t in ("GARAGE", "GARAGES", "CARPORT") and not any(a.startswith("DOOR") and abs(b0 - y0) <= y1 - y0 and -1 <= a0 - x1 <= 2 * (y1 - y0)
                                                                    for a, a0, b0, a1, b1 in rows) for t, x0, y0, x1, y1 in rows)
    if len({int(n) for t, *_ in out if (n := re.sub(r"\D", "", t)) and t.startswith("GD")}) > max(MOST_GARAGE_TAGS, 2 * garages):
        out = [n for n in out if not re.match(r"GD\s*-?\s*\d", n[0])]
    return out


def _named_on_its_own_line(g, at: tuple[float, float]) -> bool:
    off = 1 if g["axis"] == "horizontal" else 0
    return g["bounds_pdf_pts"][off] - 0.5 <= at[off] <= g["bounds_pdf_pts"][off + 2] + 0.5


def _already_read(box, axis: int, others, *, name_at: tuple[float, float], mm_per_pt: float) -> bool:
    """Whether this is an opening already read, found again in another of its lines or in the dimension line that gives its size."""
    for o in others:
        if abs(o[axis] - box[axis]) * mm_per_pt > 150.0 or abs(o[axis + 2] - box[axis + 2]) * mm_per_pt > 150.0:
            continue
        apart = max(o[1 - axis] - box[3 - axis], box[1 - axis] - o[3 - axis], 0.0) * mm_per_pt
        # "5,060 GARAGE DOOR" stands on its own dimension line, straight out from the door
        beside = 300.0 / mm_per_pt
        if apart <= 100.0 or box[1 - axis] - beside <= name_at[1 - axis] <= box[3 - axis] + beside:
            return True
    return False


def _least_width(name: str) -> float:
    """A roller door can be as narrow as a doorway; the other kinds are for cars."""
    return 800.0 if name.startswith(("R", "GD")) else MIN_WIDE_MM


def _reach(name: str) -> float:
    return NAME_REACH_MM if re.search(r"\d", name) else NOTE_REACH_MM


def _distance(box, x: float, y: float, axis: int) -> float | None:
    """Square off the wall to the name, when it is printed within the opening's own width."""
    at, off = (x, y) if axis == 0 else (y, x)
    if not box[axis] <= at <= box[axis + 2]:
        return None
    return max(box[1 - axis] - off, off - box[3 - axis], 0.0)


def name_garage_doors(openings, names, *, mm_per_pt: float) -> list[tuple[str, float, float]]:
    """Call a wide opening already read a garage door where the plan does. Returns the names left over."""
    left = []
    tagged_windows = [o for o in openings if str(o.get("label") or "").upper().startswith("W")]

    def part_of_a_window(o) -> bool:
        k = 0 if o.get("axis") == "horizontal" else 1
        return any(w is not o and w.get("axis") == o.get("axis") and _already_read(o["bounds_pdf_pts"], k, [w["bounds_pdf_pts"]], name_at=(-1e9, -1e9), mm_per_pt=mm_per_pt)
                   for w in tagged_windows)

    for name in names:
        best = None
        for o in openings:
            if part_of_a_window(o):
                continue
            wide = o.get("gap_width_mm") or 0.0
            if not _least_width(name[0]) <= wide <= MAX_WIDE_MM or str(o.get("label") or "").upper().startswith("W"):
                continue
            d = _distance(o["bounds_pdf_pts"], name[1], name[2], 0 if o.get("axis") == "horizontal" else 1)
            if d is not None and d * mm_per_pt <= _reach(name[0]) and (best is None or d < best[0]):
                best = (d, o)
        if best is None:
            left.append(name)
        elif best[1]["opening_category"] in ("window", "open_passage", "door", "garage_door"):
            best[1].update(opening_category="garage_door", named_by=name[0])
    return left


def garage_doors_between_jambs(segs, names, *, mm_per_pt: float, taken=(), printed_mm=None) -> list[dict[str, Any]]:
    """The doorway beside each name: two wall ends facing each other with the door or sill line drawn from one to the other.

    ``printed_mm`` gives the width printed with a name: the wall ends must then stand that far apart, and the door may sit in a frame."""
    pt = 1.0 / mm_per_pt
    out: list[dict[str, Any]] = []
    places: list[tuple[float, float]] = []
    for name, x, y in names:
        fits = []
        exact = (printed_mm or {}).get(name)
        least = exact - 40.0 if exact else _least_width(name)
        most, frame = (exact + 40.0, 60.0 * pt) if exact else (MAX_WIDE_MM, 0.4)
        for axis in (0, 1):
            at, off = (x, y) if axis == 0 else (y, x)
            reach = _reach(name) * pt + WALL_MM[1] * pt
            ends = [(k, lo, hi) for ax, k, lo, hi in segs if ax != axis and WALL_MM[0] <= (hi - lo) * mm_per_pt <= WALL_MM[1] + 100.0
                    and abs((lo + hi) / 2 - off) <= reach and abs(k - at) <= MAX_WIDE_MM * pt]
            runs = [(k, lo, hi) for ax, k, lo, hi in segs if ax == axis and abs(k - off) <= reach]
            for p, p0, p1 in ends:
                if p > at:
                    continue
                for q, q0, q1 in ends:
                    b0, b1 = max(p0, q0), min(p1, q1)
                    if q < at or not least <= (q - p) * mm_per_pt <= most or (b1 - b0) * mm_per_pt < WALL_MM[0]:
                        continue
                    inside = [(k, lo, hi) for k, lo, hi in runs if b0 - 0.4 <= k <= b1 + 0.4]
                    door = {round(k, 1) for k, lo, hi in inside if abs(lo - p) <= frame and abs(hi - q) <= frame}
                    # wall runs on past both ends, and nothing but the door's own lines crosses between them
                    beyond = [any(lo <= p - 120.0 * pt and hi >= p - 0.4 for _k, lo, hi in inside),
                              any(hi >= q + 120.0 * pt and lo <= q + 0.4 for _k, lo, hi in inside)]
                    through = [k for k, lo, hi in inside if lo < p - 0.5 and hi > q + 0.5]
                    # one line may run across (a lintel or slab edge over); both wall faces running on make it wall
                    if not door or not all(beyond) or through and (max(through) - min(through)) * mm_per_pt >= WALL_MM[0] - 5.0:
                        continue
                    d = max(b0 - off, off - b1, 0.0)
                    if d * mm_per_pt <= _reach(name):
                        fits.append((round(d * mm_per_pt / 100.0), q - p, -(b1 - b0), axis, p, b0, q, b1, len(door)))
        if not fits:
            continue
        _d, _w, _t, axis, p, b0, q, b1, _n = min(fits)
        box = (p, b0, q, b1) if axis == 0 else (b0, p, b1, q)
        if any(min(box[2], o[2]) - max(box[0], o[0]) > 0.1 and min(box[3], o[3]) - max(box[1], o[1]) > 0.1
               for o in [*taken, *(r["bounds_pdf_pts"] for r in out)]):
            continue
        if _already_read(box, axis, taken, name_at=(x, y), mm_per_pt=mm_per_pt):
            continue
        places.append((x, y))
        out.append({
            "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
            "gap_width_mm": round((q - p) * mm_per_pt, 1), "wall_thickness_mm": round((b1 - b0) * mm_per_pt, 1),
            "glazing_line_count": 0, "inner_line_intervals_pdf_pts": [], "gap_kind": "wide_doorway",
            "label": name if re.search(r"\d", name) else None, "tag_bound": bool(re.search(r"\d", name)),
            "opening_category": "garage_door", "named_by": name, "evidence_basis": "printed_garage_door_beside_facing_wall_ends",
        })
    kept: list[dict[str, Any]] = []
    for g, at in sorted(zip(out, places), key=lambda q: _named_on_its_own_line(*q)):      # the door itself goes before its dimension line
        if not _already_read(g["bounds_pdf_pts"], 0 if g["axis"] == "horizontal" else 1, [o["bounds_pdf_pts"] for o in kept], name_at=at, mm_per_pt=mm_per_pt):
            kept.append(g)
    return [g for g in out if any(g is k for k in kept)]
