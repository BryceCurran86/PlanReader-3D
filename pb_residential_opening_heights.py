"""Opening heights read from the drawings that show them: the elevations and the window and door schedule (CL14, CL19).

Many plans print only a window's width. Its height is drawn on an elevation and, in some sets, dimensioned on a schedule.
Both are read here from the frames as drawn:

* An elevation frame belongs to a plan opening when the openings along that outside wall and the frames on the elevation
  line up as one pattern: same widths and same spacing, seen from outside. One frame alone never sets the match.
* A schedule frame belongs to the openings carrying its printed tag. Its size is the printed dimension beside it.

Nothing is assumed from a typical height. An opening that cannot be matched keeps no height and stays on the checklist.
"""
from __future__ import annotations

import math
import re
from bisect import bisect_left, bisect_right
from functools import lru_cache
from statistics import median
from typing import Any, Iterable, Mapping, Optional, Sequence

from shapely.geometry import Point, Polygon, box as shapely_box

from pb_residential_opening_rules import DOOR_LEAF_MM

Box = tuple[float, float, float, float]
Token = tuple[str, Box]

OWN_TAG_OVER_MM = 130.0       # an opening carrying the tag itself may be drawn with its frame or corner joint, as it was when it was placed
METRES_AGREE_MM = 50.0           # printed to the nearest tenth
ONLY_TAG_UNDER = 0.15         # the one window with a tag, on a plan whose other tags agree with the schedule, may be drawn this much short
OWN_TAG_UNDER = 0.03          # a wide stack of glass doors is drawn a little short of the size it is ordered at
WIDTH_AGREES_MM = 45.0        # drawn frame against plan opening, at plan scale
PLACE_AGREES_MM = 60.0        # position along the wall
SASHES, SASH_GAP_MM = 4, 80.0  # sashes making one window, and the stile between two of them
SILL_MM = 200.0                # the strip drawn under a window
DRIFT_MM = 200.0              # an opening an already matched wall draws slightly off its plan position
CODE_AGREES_MM = 80.0         # a frame against the hundreds printed in its size code
CODE_WIDTH_AGREES_MM = 60.0   # a drawn opening against the hundreds in the code beside it
TRIM_MM, TRIM_VARIES_MM = 100.0, 30.0   # an opening against the frame drawn inside its trim, the same all along a wall
PRINTED_AGREES = 0.012        # a drawn size against the figure printed beside it

SCHEDULE_MIN_NATIVE_WORDS = 200   # fewer than this and the sheet is read with OCR

_SIZE_CODE_RE = re.compile(r"^[A-Z$]{1,4}(\d{2})(\d{2})(?!\d)")
_OVERTURNED_TAG_RE = re.compile(r"^([01689]{1,2})M$")
_BOTH_SIZES_RE = re.compile(r"^(\d,?\d{3}|\d{3})\s*[X\u00d7]\s*(\d,?\d{3}|\d{3})$")
_CODE_BESIDE_RE = re.compile(r"^(?:[A-Z]{1,4}-?(\d{2})(\d{2})[A-Z]{0,2}|(\d{2})-(\d{2})[A-Z]{2,3})$")
_BARE_CODE_RE = re.compile(r"^(\d{2})(\d{2})$")       # "1215": 1200 high by 1500 wide, with no maker's letters
SIZE_CODE = "size_code_beside_the_opening"
NO_MARK = "#"
_SIZE_PAIR_RE = re.compile(r"^(\d,?\d{3}|\d{3})\s*[-X\u00d7\u2013]\s*(\d,?\d{3}|\d{3})$")
SIZE_BESIDE_OPENING_PT = 30.0
STACKED_SIZE_BESIDE_PT = 45.0     # past the opening's tag, which is printed first
STACKED_LINE_GAP_PT = 4.0
LOWEST_DOOR_MM = 1900.0
FRAME_ROUND_LEAF_MM = (30.0, 80.0)
TAG_BESIDE_OPENING_PT = 45.0
BARE_CODE_BESIDE_PT = 20.0        # a bare figure could be a dimension: it must sit against the opening
CARRIED_ON_PT = 10.0
WIDTH_UNDER_PT = 20.0
SMALLEST_DRAWN_PT = 14.0         # a 500 mm window drawn at 1:100
_SWINGING = ("door", "hinged_door", "cavity_slider", "robe_slider", "open_passage")
_GLAZED = ("window", "sliding_door", "stacker")
_TAG_RE = re.compile(r"^(W|D|SD|SW|WD|DG|GD|FD|RD|ID|WT|DT|GW|FW|UW)[- ]?(\d{1,2}[A-Z]?)$")          # GW and FW: a ground or first floor window
_WINDOW_TAG_RE = re.compile(r"^(?:W(?!D)|[GFU]W)")
_LEAVES_RE = re.compile(r"^([2-6])[/X](\d{3,4})$")                    # "2/820": two leaves of 820


def _joined_end_to_end(lines) -> set[tuple[float, float, float]]:
    """Each run of level lines that meet end to end, as one line."""
    rows: dict[float, list[tuple[float, float]]] = {}
    for lo, hi, at in lines:
        rows.setdefault(round(at, 1), []).append((lo, hi))
    out: set[tuple[float, float, float]] = set()
    for at, row in rows.items():
        row.sort()
        first, last, n = row[0][0], row[0][1], 1
        for lo, hi in row[1:]:
            if lo <= last + 0.1:
                last, n = max(last, hi), n + 1
            else:
                if n > 1:
                    out.add((round(first, 1), round(last, 1), at))
                first, last, n = lo, hi, 1
        if n > 1:
            out.add((round(first, 1), round(last, 1), at))
    return out


def drawn_frames(drawings: Sequence[Mapping[str, Any]], mm_per_pt: float, *, min_mm: float = 330.0,
                 max_w_mm: float = 6500.0, max_h_mm: float = 3200.0, turn: Any = None, in_pieces: bool = True,
                 joined: bool = False, tol: float = 0.4) -> list[Box]:
    """Upright rectangles the size of a window or door, closed by four drawn lines. ``turn`` stands a sheet stored on its side upright.

    ``in_pieces`` also takes a window whose outline is cut up by cladding or drawn one pane at a time, as elevations draw them;
    ``joined`` only the cut-up outline. ``tol`` is how far short of a corner a side may stop.
    """
    flat: set[tuple[float, float, float]] = set()
    tall: set[tuple[float, float, float]] = set()
    pieces: tuple[set[tuple[float, float, float]], ...] = (set(), set())
    for d in drawings:
        if d.get("type") == "f":
            continue
        for it in d.get("items") or ():
            if it[0] == "l":
                sides = [(it[1], it[2])]
            elif it[0] == "re":
                r = it[1]
                sides = [(r.tl, r.tr), (r.bl, r.br), (r.tl, r.bl), (r.tr, r.br)]
            elif it[0] == "qu":                                    # a closed four-corner outline, also when turned or mirrored
                q = it[1]
                sides = [(q.ul, q.ur), (q.ll, q.lr), (q.ul, q.ll), (q.ur, q.lr)]
            else:
                continue
            if turn is not None:
                sides = [(a * turn, b * turn) for a, b in sides]
            for a, b in sides:
                w, h = abs(a.x - b.x), abs(a.y - b.y)
                if h < 0.15 and w * mm_per_pt <= max_w_mm and w > h:
                    pieces[0].add((min(a.x, b.x), max(a.x, b.x), a.y))
                    if w * mm_per_pt >= min_mm:
                        flat.add((round(min(a.x, b.x), 1), round(max(a.x, b.x), 1), round(a.y, 1)))
                elif w < 0.15 and h * mm_per_pt <= max_h_mm:
                    pieces[1].add((min(a.y, b.y), max(a.y, b.y), a.x))
                    if h * mm_per_pt >= min_mm:
                        tall.add((round(min(a.y, b.y), 1), round(max(a.y, b.y), 1), round(a.x, 1)))
    # cladding drawn up to a window cuts its outline into pieces: the pieces in line, end to end, are the one side
    for lines, parts, most in ((flat, pieces[0], max_w_mm), (tall, pieces[1], max_h_mm)) if in_pieces or joined else ():
        lines.update(r for r in _joined_end_to_end(parts) if min_mm <= (r[1] - r[0]) * mm_per_pt <= most)
    by_x: dict[int, list[tuple[float, float, float]]] = {}
    for t in tall:
        by_x.setdefault(int(t[2]), []).append(t)
    by_left: dict[int, list[tuple[float, float, float]]] = {}
    for f in flat:
        by_left.setdefault(int(f[0]), []).append(f)

    def upright(x: float, y0: float, y1: float) -> bool:
        return any(abs(t[2] - x) < tol and abs(t[0] - y0) < tol and abs(t[1] - y1) < tol
                   for k in (int(x) - 1, int(x), int(x) + 1) for t in by_x.get(k, ()))

    out: set[Box] = set()
    for x0, x1, y0 in flat:
        for k in (int(x0) - 1, int(x0), int(x0) + 1):
            for a0, a1, y1 in by_left.get(k, ()):
                if (abs(a0 - x0) < tol and abs(a1 - x1) < tol and min_mm <= (y1 - y0) * mm_per_pt <= max_h_mm
                        and upright(x0, y0, y1) and upright(x1, y0, y1)):
                    out.add((x0, y0, x1, y1))
    if not in_pieces:
        return sorted(out)
    # sashes side by side, or a light over another, with nothing drawn round them all are one window
    for across, limit in ((0, max_w_mm), (1, max_h_mm)):
        rows: dict[tuple[float, float], list[Box]] = {}
        for f in out:
            rows.setdefault((f[1 - across], f[3 - across]), []).append(f)
        for row in rows.values():
            if not 2 <= len(row) <= 60:
                continue
            row.sort(key=lambda f: f[across])
            for f in row:
                end, n = f[across + 2], 1
                while n < SASHES and (nxt := [g for g in row if 0 <= g[across] - end <= SASH_GAP_MM / mm_per_pt]):
                    end, n = max(g[across + 2] for g in nxt if g[across] == nxt[0][across]), n + 1
                    if (end - f[across]) * mm_per_pt > limit:
                        break
                    out.add((f[0], f[1], end, f[3]) if across == 0 else (f[0], f[1], f[2], end))
    # a thin strip closed under a window is its sill, not part of the opening
    sills = {f for f in out for g in out if g is not f and g[:3] == f[:3] and 0 < (f[3] - g[3]) * mm_per_pt <= SILL_MM}
    return sorted(out - sills)


def _outward_side(box: Box, ring: Polygon, mm_per_pt: float) -> Optional[str]:
    """Which way the opening faces out of the building, or None when it is not in the outer wall."""
    cx, cy, reach = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0, 450.0 / mm_per_pt
    if box[2] - box[0] >= box[3] - box[1]:
        ends = (("top", Point(cx, cy - reach)), ("bottom", Point(cx, cy + reach)))
    else:
        ends = (("left", Point(cx - reach, cy)), ("right", Point(cx + reach, cy)))
    outside = [name for name, pt in ends if not ring.contains(pt)]
    return outside[0] if len(outside) == 1 else None


def _along(box: Box, side: str) -> tuple[float, float]:
    """Start and end of the opening as seen from outside, left to right."""
    return {"bottom": (box[0], box[2]), "top": (-box[2], -box[0]),
            "right": (-box[3], -box[1]), "left": (box[1], box[3])}[side]


def _size_code_height(frame: Box, tokens: Sequence[Token]) -> Optional[float]:
    """Height printed in the size code beside a frame (``DS1415`` is 1400 high by 1500 wide), in mm."""
    best = None
    for text, b in tokens:
        hit = _SIZE_CODE_RE.match(text.replace(" ", "").upper())
        cx, cy = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
        if not hit or not frame[0] - 4 <= cx <= frame[2] + 4:
            continue
        away = max(frame[1] - cy, cy - frame[3], 0.0)
        if away <= 14.0 and (best is None or away < best[0]):
            best = (away, float(hit.group(1)) * 100.0)
    return best[1] if best else None


def heights_from_elevations(storeys: Sequence[Mapping[str, Any]], sheets: Sequence[Mapping[str, Any]]) -> dict[tuple[int, str], dict[str, Any]]:
    """Match each outside wall's openings to the elevation that draws them.

    ``storeys`` run from the lowest up, each ``page_index, mm_per_pt, openings, ring, shift`` with ``shift`` moving its points
    onto the lowest storey's. ``sheets`` hold ``page_index, frames, tokens`` at the plan's scale.
    """
    walls: dict[str, list[dict[str, Any]]] = {}
    glazed = {(int(st["page_index"]), str(op.get("opening_id"))) for st in storeys for op in st["openings"] if op.get("opening_category") in _GLAZED}
    for level, st in enumerate(storeys):
        mm = float(st["mm_per_pt"])
        for op in st["openings"]:
            b = op.get("bounds_pdf_pts")
            if not b or len(b) != 4:
                continue
            side = _outward_side(tuple(b), st["ring"], mm)
            if side:
                dx, dy = st.get("shift") or (0.0, 0.0)
                a, z = _along((b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy), side)
                walls.setdefault(side, []).append({"key": (int(st["page_index"]), str(op.get("opening_id"))),
                                                   "a": a, "z": z, "level": level, "mm": mm})
    out: dict[tuple[int, str], dict[str, Any]] = {}
    for side, ops in walls.items():
        mm = ops[0]["mm"]
        if any(abs(o["mm"] - mm) > 0.02 * mm for o in ops):
            continue

        def same(o, f, move) -> bool:
            return (abs((f[2] - f[0]) - (o["z"] - o["a"])) * mm <= WIDTH_AGREES_MM
                    and abs((f[0] + f[2]) / 2.0 - (o["a"] + o["z"]) / 2.0 - move) * mm <= PLACE_AGREES_MM)

        fits = []
        for s, sheet in enumerate(sheets):
            frames = [f for f in sheet["frames"]]
            for o in ops:
                for f in frames:
                    move = (f[0] + f[2]) / 2.0 - (o["a"] + o["z"]) / 2.0
                    if not same(o, f, move):
                        continue
                    hit = [(p, g) for p in ops for g in frames if same(p, g, move)]
                    places = {round((p["a"] + p["z"]) / 2.0 * mm / 150.0) for p, _g in hit}
                    if len(places) >= 2:
                        fits.append((len(places), len({p["key"] for p, _g in hit}), s, move, hit))
        if not fits:
            continue
        fits.sort(key=lambda t: (-t[0], -t[1]))
        best = fits[0]
        rivals = [t for t in fits if (t[2] != best[2] or abs(t[3] - best[3]) * mm > 2 * PLACE_AGREES_MM)
                  and (t[0], t[1]) >= (best[0], best[1])]
        if rivals:
            continue
        sheet = sheets[best[2]]
        if best[0] < 3 and not sheet.get("named", True):
            continue                                              # an untitled sheet has to agree in three places
        # every frame standing at an opening's place, one per storey drawn there
        found: dict[tuple[int, str], list[Box]] = {}
        for p, g in best[4]:
            found.setdefault(p["key"], []).append(g)
        taken = [g for gs in found.values() for g in gs]
        spare = [g for g in sheet["frames"] if not any(min(g[2], k[2]) > max(g[0], k[0]) and min(g[3], k[3]) > max(g[1], k[1]) for k in taken)]
        adrift: dict[tuple[int, str], list[Box]] = {}
        for p in ops:
            if p["key"] not in found:
                place = (p["a"] + p["z"]) / 2.0 + best[3]
                near = [g for g in spare if abs((g[2] - g[0]) - (p["z"] - p["a"])) * mm <= WIDTH_AGREES_MM
                        and abs((g[0] + g[2]) / 2.0 - place) * mm <= DRIFT_MM]
                if near:
                    adrift[p["key"]] = near
        for key, near in adrift.items():
            if not any(g in other for k, other in adrift.items() if k != key for g in near):
                found[key] = near
        if best[0] < 3:
            # two places are only a match when nothing on that wall between them goes unexplained
            mid = [(p["a"] + p["z"]) / 2.0 for p, _g in best[4]]
            if any(p["key"] not in found and min(mid) < (p["a"] + p["z"]) / 2.0 < max(mid) for p in ops):
                continue
        placed: dict[tuple[int, str], Box] = {}
        crowded: list[tuple[dict[str, Any], list[Box]]] = []
        for p in ops:
            stack: list[Box] = []
            for g in sorted(found.get(p["key"], ()), key=lambda g: -(g[2] - g[0]) * (g[3] - g[1])):
                if not any(min(g[3], k[3]) - max(g[1], k[1]) > 0 for k in stack):
                    stack.append(g)
            here = sorted({q["level"] for q in ops if any(g in found.get(q["key"], ()) for g in stack)})
            if stack and len(stack) == len(here):
                stack.sort(key=lambda g: -g[1])                   # lowest on the sheet first
                placed[p["key"]] = stack[here.index(p["level"])]
            elif len(stack) > len(here):
                crowded.append((p, stack))
        # a section or another view on the sheet can draw a window at the same place: keep to the row the storey stands in
        rows: dict[int, list[Box]] = {}
        for p in ops:
            if p["key"] in placed:
                rows.setdefault(p["level"], []).append(placed[p["key"]])
        for p, stack in crowded:
            row = rows.get(p["level"]) or ()
            inside = [g for g in stack if row and all(min(g[3], k[3]) > max(g[1], k[1]) for k in row)]
            if len(inside) == 1:
                placed[p["key"]] = inside[0]
        levels = {p["key"]: p["level"] for p in ops}
        mids: dict[int, list[float]] = {}
        for key, g in placed.items():
            mids.setdefault(levels[key], []).append((g[1] + g[3]) / 2.0)
        order = sorted(mids)
        if any(min(mids[lo]) <= max(mids[hi]) for lo, hi in zip(order, order[1:])):
            continue                                              # storeys out of order: the match is not safe
        tokens = sheet.get("tokens") or ()
        tokens = tokens() if callable(tokens) else tokens
        for key, g in placed.items():
            code = _size_code_height(g, tokens)
            if key in glazed:
                g = _with_panes(g, sheet.get("panes") or (), mm)
            height = (g[3] - g[1]) * mm
            if code is not None and abs(code - height) > CODE_AGREES_MM:
                continue
            out[key] = {"height_mm": round(height, 1), "height_source": "elevation_frame", "height_page_index": sheet["page_index"],
                        "height_frame_pdf_pts": [round(v, 1) for v in g], "size_code_height_mm": code,
                        "openings_matched_on_wall": best[1]}
    return out


def _another_home(one, other) -> bool:
    return bool(one and other and one != other)


PANE_LINES_UP_MM, PANE_GAP_MM = 90.0, (15.0, 120.0)      # a pane over or under the frame, past the bar between them; a panel touches
SAME_DRAWING_MM = 15.0           # one elevation put on two sheets draws each window alike
LEAST_PANE_MM = 250.0            # lower than this is a strip of trim; taller than the window itself is a panel of the wall


def drawn_panes(drawings: Sequence[Mapping[str, Any]], mm_per_pt: float, *, turn: Any = None, max_mm: float = 3200.0) -> list[Box]:
    """Glass shown by two equal upright sides and one level line joining them. The other level line may be the slab's or the wall's."""
    flat: set[tuple[float, float, float]] = set()
    tall: dict[tuple[float, float], set[float]] = {}                 # (x, one end) -> the other ends
    for d in drawings:
        if d.get("type") == "f":
            continue
        for it in d.get("items") or ():
            if it[0] == "l":
                sides = [(it[1], it[2])]
            elif it[0] in ("re", "qu"):
                q = it[1].quad if it[0] == "re" else it[1]
                sides = [(q.ul, q.ur), (q.ll, q.lr), (q.ul, q.ll), (q.ur, q.lr)]
            else:
                continue
            for a, b in sides:
                if turn is not None:
                    a, b = a * turn, b * turn
                w, h = abs(a.x - b.x), abs(a.y - b.y)
                if h < 0.15 and 330.0 <= w * mm_per_pt <= 2 * max_mm:
                    flat.add((round(min(a.x, b.x), 1), round(max(a.x, b.x), 1), round(a.y, 1)))
                elif w < 0.15 and LEAST_PANE_MM <= h * mm_per_pt <= max_mm:
                    for p, q in ((a, b), (b, a)):
                        tall.setdefault((round(p.x, 1), round(p.y, 1)), set()).add(round(q.y, 1))
    return sorted({(x0, min(y, e), x1, max(y, e)) for x0, x1, y in flat for e in tall.get((x0, y), set()) & tall.get((x1, y), set())})


def _with_panes(frame: Box, panes: Sequence[Box], mm: float) -> Box:
    """The frame with the low panes drawn straight over or under it, too low to be read as windows themselves."""
    x0, y0, x1, y1 = frame
    most = y1 - y0
    grown = True
    while grown:
        grown = False
        for p in panes:
            if abs(p[0] - x0) * mm > PANE_LINES_UP_MM or abs(p[2] - x1) * mm > PANE_LINES_UP_MM or not LEAST_PANE_MM <= (p[3] - p[1]) * mm <= most * mm:
                continue
            if PANE_GAP_MM[0] <= (p[1] - y1) * mm <= PANE_GAP_MM[1]:
                y1, grown = p[3], True
            elif PANE_GAP_MM[0] <= (y0 - p[3]) * mm <= PANE_GAP_MM[1]:
                y0, grown = p[1], True
    return x0, y0, x1, y1


def heights_storey_by_storey(storeys: Sequence[Mapping[str, Any]], sheets: Sequence[Mapping[str, Any]]) -> dict[tuple[int, str], dict[str, Any]]:
    """The same match made one storey at a time, for storeys that cannot be shown to stand over each other.

    A wall belongs to the one row of frames, side by side on one sheet, that repeats its widths and spacing better than any
    other row does: in three places, or in two when that is every opening in the wall. A frame taken by one storey is no
    other storey's, so a row two storeys fit equally is settled once the better fit has its own, and left alone if neither has.
    Last, a wall whose windows are drawn some with their trim and some without is matched, for windows only, on a titled
    elevation drawn in lines: a shaded picture shows a window behind a balustrade as a shorter one.
    """
    walls: list[dict[str, Any]] = []
    for st in storeys:
        mm, sides = float(st["mm_per_pt"]), {}
        for op in st["openings"]:
            b = op.get("bounds_pdf_pts")
            side = _outward_side(tuple(b), st["ring"], mm) if b and len(b) == 4 else None
            if side:
                a, z = _along(tuple(b), side)
                sides.setdefault(side, []).append({"key": (int(st["page_index"]), str(op.get("opening_id"))), "a": a, "z": z,
                                                  "glazed": op.get("opening_category") in _GLAZED})
        walls += [{"page": int(st["page_index"]), "home": st.get("home"), "mm": mm, "ops": ops, "side": side} for side, ops in sides.items() if len(ops) >= 2]
    used: set[tuple[int, Box]] = set()
    out: dict[tuple[int, str], dict[str, Any]] = {}

    kept: dict[tuple, tuple[int, list[tuple]]] = {}               # what a wall found on a sheet, good until another frame there is taken

    def on_sheet(wall, s: int, sheet, trimmed: bool, mixed: bool) -> list[tuple]:
        taken = sum(1 for k, _f in used if k == s)
        held = kept.get((id(wall), s, trimmed, mixed))
        if held is not None and held[0] == taken:
            return held[1]
        mm, ops, found = wall["mm"], wall["ops"], {}
        frames = [f for f in sheet["frames"] if (s, f) not in used]
        wide = []                                                   # (wall opening, frame, how much narrower, how far along)
        for o in ops:
            for f in frames:
                less = (o["z"] - o["a"] - f[2] + f[0]) * mm
                if (-WIDTH_AGREES_MM <= less <= TRIM_MM if mixed else WIDTH_AGREES_MM < less <= TRIM_MM if trimmed else abs(less) <= WIDTH_AGREES_MM):
                    wide.append((o["key"], f, less, (f[0] + f[2] - o["a"] - o["z"]) / 2.0))
        order = sorted(range(len(wide)), key=lambda i: wide[i][3])
        moves, reach = [wide[i][3] for i in order], PLACE_AGREES_MM / mm + 1e-6
        for _key, f, short, move in wide:
            close = sorted(order[bisect_left(moves, move - reach):bisect_right(moves, move + reach)])
            hit = [(k, g) for k, g, less, at in (wide[i] for i in close) if min(g[3], f[3]) > max(g[1], f[1])
                   and abs(at - move) * mm <= PLACE_AGREES_MM and (not trimmed or abs(less - short) <= TRIM_VARIES_MM)]
            keys = {k for k, _g in hit}
            if len(keys) >= 3 or (not trimmed and not mixed and len(keys) == 2 == len(ops) and sheet.get("named", True)):
                row = frozenset(hit)
                found[row] = (len(keys), s, row, move)
        kept[(id(wall), s, trimmed, mixed)] = (taken, list(found.values()))
        return kept[(id(wall), s, trimmed, mixed)][1]

    def fits(wall, trimmed: bool = False, mixed: bool = False) -> list[tuple]:
        found = [v for s, sheet in enumerate(sheets)
                 if not (_another_home(wall["home"], sheet.get("home")) or mixed and (sheet.get("shaded") or not sheet.get("named", True)))
                 for v in on_sheet(wall, s, sheet, trimmed, mixed)]
        return sorted(((*v, trimmed or mixed) for v in found), key=lambda t: (-t[0], -len(t[2]), t[1], t[3]))

    def drawn_again(one, two, mm) -> bool:
        """The same elevation on another sheet: every opening of the wall the same size on both."""
        sizes = [{k: max((g[3] - g[1], g[2] - g[0]) for q, g in t[2] if q == k) for k, _g in t[2]} for t in (one, two)]
        return one[1] != two[1] and sizes[0].keys() == sizes[1].keys() and all(
            abs(a - b) * mm <= SAME_DRAWING_MM for k in sizes[0] for a, b in zip(sizes[0][k], sizes[1][k]))

    waiting, mixed = list(walls), False
    while waiting:
        claims = []
        for wall in waiting:
            got = fits(wall, mixed=True) if mixed else fits(wall) or fits(wall, trimmed=True)
            if not got:
                continue
            n, s, hit, move, trimmed = got[0]
            mine = {g for _k, g in hit}
            other = [t for t in got[1:] if t[0] >= n and (t[1] != s or not {g for _k, g in t[2]} & mine) and not drawn_again(t, got[0], wall["mm"])]
            if not other:
                claims.append((wall, n, s, hit, trimmed))
        claims = [c for c in claims if not any(d is not c and d[2] == c[2] and d[1] >= c[1]
                                               and {g for _k, g in d[3]} & {g for _k, g in c[3]} for d in claims)]
        if not claims:
            if mixed:
                break
            mixed = True                                          # every wall that fits plainly has its own row by now
            continue
        for wall, n, s, hit, trimmed in claims:
            waiting.remove(wall)
            sheet, mm = sheets[s], wall["mm"]
            tokens = sheet.get("tokens") or ()
            tokens = tokens() if callable(tokens) else tokens
            for key in {k for k, _g in hit}:
                g = max((g for k, g in hit if k == key), key=lambda g: (g[3] - g[1], g[2] - g[0]))
                op = next(o for o in wall["ops"] if o["key"] == key)
                if mixed and not op["glazed"]:
                    continue
                code, less = _size_code_height(g, tokens), (op["z"] - op["a"] - g[2] + g[0]) * mm
                if op["glazed"]:
                    g = _with_panes(g, sheet.get("panes") or (), mm)
                height = (g[3] - g[1]) * mm
                if trimmed and less > WIDTH_AGREES_MM:            # the frame is drawn as much short in height as it is in width
                    height += less
                if code is None or abs(code - height) <= CODE_AGREES_MM:
                    out[key] = {"height_mm": round(height, 1), "height_source": "elevation_frame", "height_page_index": sheet["page_index"],
                                "height_frame_pdf_pts": [round(v, 1) for v in g], "size_code_height_mm": code, "openings_matched_on_wall": n, "wall_side": wall["side"]}
            used |= {(s, g) for _k, g in hit}
    return out


def add_walls_read_alone(read: dict[tuple[int, str], dict[str, Any]], alone: Mapping[tuple[int, str], dict[str, Any]]) -> None:
    """Fill in walls no other match could place, from the match made one wall at a time.

    That second match allows for trim drawn round every window of a wall. A wall it reads differently from an opening already
    read, or on a frame already another opening's, is left out whole.
    """
    taken = {(r["height_page_index"], tuple(r["height_frame_pdf_pts"])): key for key, r in read.items()}
    walls: dict[Any, list[tuple[int, str]]] = {}
    for key, row in alone.items():
        walls.setdefault((key[0], row["wall_side"]), []).append(key)
    for keys in walls.values():
        rows = {key: {k: v for k, v in alone[key].items() if k != "wall_side"} for key in keys}
        if any(key in read and abs(read[key]["height_mm"] - row["height_mm"]) > CODE_AGREES_MM
               or taken.get((row["height_page_index"], tuple(row["height_frame_pdf_pts"])), key) != key for key, row in rows.items()):
            continue
        for key, row in rows.items():
            read.setdefault(key, row)


WALL_LINE_MM = 250.0             # openings this near one line stand in one wall
FEWEST_ALONG_A_LINE = 3
BAND_MM = 500.0                  # a row of frames all lower than this is a band across the wall, not its windows


def heights_along_a_wall_line(storeys: Sequence[Mapping[str, Any]], sheets: Sequence[Mapping[str, Any]],
                              settled: Iterable[tuple[int, str]] = ()) -> dict[tuple[int, str], dict[str, Any]]:
    """Windows whose outer wall was not traced, so the way they face is not known.

    The openings in one straight wall are looked for on the elevations facing either way. Only one row of frames, on one sheet and
    read one way, may repeat their widths and their spacing, in at least three places; a second row as good settles nothing
    unless it gives every opening the same height. A window drawn once is on one floor: a row two plans fit is neither's.
    """
    done, out = set(settled), {}
    owners: dict[tuple[int, Box], set[int]] = {}
    for st in storeys:
        mm = float(st["mm_per_pt"])
        lines: list[tuple[int, list[tuple[str, Box]]]] = []
        for op in st["openings"]:
            b = op.get("bounds_pdf_pts")
            if not b or len(b) != 4 or op.get("opening_category") not in _GLAZED + ("door", "garage_door"):
                continue
            box = tuple(float(v) for v in b)
            along = 0 if box[2] - box[0] >= box[3] - box[1] else 1
            middle = (box[1 - along] + box[3 - along]) / 2.0
            row = next((r for way, r in lines if way == along and abs((r[0][1][1 - along] + r[0][1][3 - along]) / 2.0 - middle) * mm <= WALL_LINE_MM), None)
            if row is None:
                lines.append((along, row := []))
            row.append((str(op.get("opening_id")), box, op.get("opening_category")))
        for along, row in lines:
            page = int(st["page_index"])
            wanted = {k for k, _b, kind in row if kind in _GLAZED and (page, k) not in done}
            if len(row) < FEWEST_ALONG_A_LINE or not wanted:
                continue
            found: dict[tuple[int, int, frozenset], tuple[int, dict[str, Box]]] = {}
            for facing, side in enumerate(("bottom", "top") if along == 0 else ("right", "left")):
                ops = [(k, *_along(b, side)) for k, b, _kind in row]
                for s, sheet in enumerate(sheets):
                    if _another_home(st.get("home"), sheet.get("home")):
                        continue
                    wide = [(k, a, z, f) for k, a, z in ops for f in sheet["frames"] if abs((z - a) - (f[2] - f[0])) * mm <= WIDTH_AGREES_MM]
                    for _k, a, z, f in wide:
                        move = (f[0] + f[2] - a - z) / 2.0
                        hit: dict[str, Box] = {}
                        for k, c, d, g in wide:
                            if min(g[3], f[3]) > max(g[1], f[1]) and abs((g[0] + g[2] - c - d) / 2.0 - move) * mm <= PLACE_AGREES_MM:
                                if k not in hit or (g[3] - g[1], g[2] - g[0]) > (hit[k][3] - hit[k][1], hit[k][2] - hit[k][0]):
                                    hit[k] = g
                        places = {round((g[0] + g[2]) * mm / 300.0) for g in hit.values()}
                        leaves = [hit[k] for k, _b, kind in row if k in hit and kind in ("door", "garage_door")]
                        if max((g[3] - g[1]) * mm for g in hit.values()) < BAND_MM or any((g[3] - g[1]) * mm < LOWEST_DOOR_MM for g in leaves):
                            continue
                        if min(len(hit), len(places)) >= FEWEST_ALONG_A_LINE:
                            found[(facing, s, frozenset(hit.items()))] = (len(places), hit)
            if not found:
                continue
            (_facing, s, _hit), (most, best) = max(found.items(), key=lambda t: t[1][0])
            rivals = [hit for n, hit in found.values() if n >= most]
            for (_way, sheet_no, _frames), (_n, hit) in found.items():
                for g in hit.values():
                    owners.setdefault((sheet_no, g), set()).add(page)
            for key in wanted & set(best):
                heights = [(hit[key][3] - hit[key][1]) * mm if key in hit else None for hit in rivals]
                if None in heights or max(heights) - min(heights) > CODE_AGREES_MM / 2.0:
                    continue
                out[(page, key)] = {"height_mm": round((best[key][3] - best[key][1]) * mm, 1), "height_source": "elevation_frame",
                                    "height_page_index": sheets[s]["page_index"], "height_frame_pdf_pts": [round(v, 1) for v in best[key]],
                                    "openings_matched_on_wall": most, "matched_by": "one_straight_wall_either_way", "_frame": (s, best[key])}
    return {key: {k: v for k, v in row.items() if k != "_frame"} for key, row in out.items() if len(owners[row["_frame"]]) == 1}


def heights_by_tag(storeys: Sequence[Mapping[str, Any]], sheets: Sequence[Mapping[str, Any]]) -> dict[tuple[int, str], dict[str, Any]]:
    """An opening tagged on the plan and drawn on an elevation under the same tag, as wide there as on the plan.

    Only a tag the plans give to one opening is used, and every frame drawn under it has to be the same height.
    """
    tagged: dict[str, list[tuple[Mapping[str, Any], Mapping[str, Any]]]] = {}
    for st in storeys:
        ops = [o for o in st["openings"] if o.get("bounds_pdf_pts") and len(o["bounds_pdf_pts"]) == 4]

        def off(o, at) -> float:
            b = o["bounds_pdf_pts"]
            return math.hypot(max(b[0] - at[0], at[0] - b[2], 0.0), max(b[1] - at[1], at[1] - b[3], 0.0))

        marks = [(m.group(1) + m.group(2).lstrip("0"), ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)) for t, b in st.get("tokens") or ()
                 if (m := _TAG_RE.match(t.strip().upper()))]
        for tag, at in marks:
            near = min(ops, key=lambda o: off(o, at), default=None)
            own = near is not None and off(near, at) <= TAG_BESIDE_OPENING_PT + CARRIED_ON_PT and min(marks, key=lambda m: off(near, m[1]))[0] == tag
            tagged.setdefault(tag, []).append((st, near if own else {}))
    out: dict[tuple[int, str], dict[str, Any]] = {}
    drawn: dict[str, list[tuple[Box, int, Any]]] = {}
    for sheet in sheets:
        tokens = sheet.get("tokens") or ()
        for t, b in tokens() if callable(tokens) else tokens:
            if (m := _TAG_RE.match(t.strip().upper())) and (tag := m.group(1) + m.group(2).lstrip("0")) in tagged:
                x, y = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
                drawn.setdefault(tag, []).extend((f, sheet["page_index"], sheet.get("home")) for f in sheet["frames"] if f[0] <= x <= f[2] and f[1] <= y <= f[3])
    for tag, places in tagged.items():
        for st, op in places:
            # a home drawn on its own sheets keeps its own tags
            alike = [(q, o) for q, o in places if not _another_home(st.get("home"), q.get("home"))]
            frames = drawn.get(tag, ())
            if op and (all(q is st and o is op for q, o in alike)
                       or all(o for _q, o in alike) and _outermost_places(frames) >= len({(id(q), id(o)) for q, o in alike})):
                out.update(_height_under_tag(st, op, tag, frames))      # a type's tag stands for each one drawn
    for key, row in _heights_by_type_tag(storeys, drawn).items():
        out.setdefault(key, row)
    return out


def _heights_by_type_tag(storeys: Sequence[Mapping[str, Any]], drawn: Mapping[str, Sequence[tuple[Box, int, Any]]]) -> dict[tuple[int, str], dict[str, Any]]:
    """A tag repeated over the set names a type of window, so one height serves every one of them.

    Every opening the plans give the tag has to be as wide as the others, and every frame drawn round it on the elevations,
    two or more, has to be one size: the opening's own, or that less an even trim.
    """
    types: dict[str, list[tuple[Mapping[str, Any], Mapping[str, Any], float]]] = {}
    for st in storeys:
        for op in st["openings"]:
            m, b = _TAG_RE.match(str(op.get("label") or "").strip().upper()), op.get("bounds_pdf_pts")
            if m and b and len(b) == 4 and op.get("opening_category") in _GLAZED:
                types.setdefault(m.group(1) + m.group(2).lstrip("0"), []).append((st, op, max(b[2] - b[0], b[3] - b[1]) * float(st["mm_per_pt"])))
    # a box of one size round several different tags is the label they are printed in
    boxes: dict[tuple[int, int, int], set[str]] = {}
    size = lambda f, i: (i, *sorted((round((f[2] - f[0]) * 2.0), round((f[3] - f[1]) * 2.0))))
    for tag, frames in drawn.items():
        for f, i, _home in frames:
            boxes.setdefault(size(f, i), set()).add(tag)
    drawn = {tag: [t for t in frames if len(boxes[size(t[0], t[1])]) < 3] for tag, frames in drawn.items()}
    out: dict[tuple[int, str], dict[str, Any]] = {}
    for tag, ops in types.items():
        widths = [w for _st, _op, w in ops]
        if max(widths) - min(widths) > WIDTH_AGREES_MM or len({tuple(sorted(st.get("home") or ())) for st, _op, _w in ops}) != 1:
            continue
        mm, home = float(ops[0][0]["mm_per_pt"]), ops[0][0].get("home")
        fits = [(f, i, h) for f, i, h in drawn.get(tag, ()) if not _another_home(home, h)
                and -WIDTH_AGREES_MM <= min(widths) - (f[2] - f[0]) * mm <= TRIM_MM]
        whole = [t for t in fits if not any(g is not t and g[1] == t[1] and g[0] != t[0] and g[0][0] <= t[0][0] and g[0][1] <= t[0][1]
                                            and g[0][2] >= t[0][2] and g[0][3] >= t[0][3] for g in fits)]
        heights = [(f[3] - f[1]) * mm for f, _i, _h in whole]
        if len(whole) < 2 or max(heights) - min(heights) > WIDTH_AGREES_MM or _outermost_places(drawn[tag]) != len(whole):
            continue                                              # a frame of another size under the same tag: not one type
        trim = min(widths) - max((f[2] - f[0]) * mm for f, _i, _h in whole)      # drawn inside its trim: the opening is that much more each way
        for st, op, _w in ops:
            out[(int(st["page_index"]), str(op.get("opening_id")))] = {
                "height_mm": round(max(heights) + (trim if trim > WIDTH_AGREES_MM else 0.0), 1), "height_source": "elevation_frame", "height_page_index": whole[0][1],
                "height_frame_pdf_pts": [round(v, 1) for v in whole[0][0]], "size_code_height_mm": None,
                "openings_matched_on_wall": len(whole), "elevation_tag": tag, "matched_by": "every_window_of_this_type"}
    return out


def _outermost_places(drawn: Sequence[tuple[Box, int, Any]]) -> int:
    """How many separate openings the frames holding one tag stand for."""
    kept: list[tuple[Box, int]] = []
    for f, i, _home in sorted(drawn, key=lambda t: -(t[0][2] - t[0][0]) * (t[0][3] - t[0][1])):
        if not any(j == i and g[0] <= f[2] and g[2] >= f[0] and g[1] <= f[3] and g[3] >= f[1] for g, j in kept):
            kept.append((f, i))
    return len(kept)


def _height_under_tag(st: Mapping[str, Any], op: Mapping[str, Any], tag: str, drawn: Sequence[tuple[Box, int, Any]]) -> dict[tuple[int, str], dict[str, Any]]:
    b, mm = op["bounds_pdf_pts"], float(st["mm_per_pt"])
    wide = max(b[2] - b[0], b[3] - b[1])
    hits = [(f, i) for f, i, home in drawn if not _another_home(st.get("home"), home) and abs((f[2] - f[0]) - wide) * mm <= WIDTH_AGREES_MM]
    hits = [(f, i) for f, i in hits if not any(j == i and g != f and g[1] <= f[1] and g[3] >= f[3] and g[0] <= f[2] and g[2] >= f[0]
                                               for g, j in hits)]
    heights = [(f[3] - f[1]) * mm for f, _i in hits]
    if not heights or max(heights) - min(heights) > WIDTH_AGREES_MM:
        return {}
    f, i = hits[0]
    return {(int(st["page_index"]), str(op.get("opening_id"))): {
        "height_mm": round(heights[0], 1), "height_source": "elevation_frame", "height_page_index": i,
        "height_frame_pdf_pts": [round(v, 1) for v in f], "size_code_height_mm": None, "openings_matched_on_wall": 1, "elevation_tag": tag}}


def _number(text: str) -> Optional[float]:
    t = text.replace(",", "").strip()
    return float(t) if re.fullmatch(r"\d{3,4}", t) else None


def read_schedule(drawings: Sequence[Mapping[str, Any]], tokens: Sequence[Token]) -> tuple[dict[str, dict[str, Any]], list[tuple[float, float]]]:
    """A drawn schedule read with its frames closed at the corners, or, where that reads more tags, with corners left a hair open."""
    marked = lambda rows: sum(1 for t in rows if not t.startswith(NO_MARK))
    closed = _read_schedule(drawings, tokens, 0.4)
    printed = {t.strip().upper() for t, _b in tokens if _TAG_RE.match(t.strip().upper())}
    if len(printed) < 3 or marked(closed[0]) >= len(printed):
        return closed
    loose = _read_schedule(drawings, tokens, 0.7)
    return loose if marked(loose[0]) > marked(closed[0]) else closed


def _read_schedule(drawings: Sequence[Mapping[str, Any]], tokens: Sequence[Token], tol: float) -> tuple[dict[str, dict[str, Any]], list[tuple[float, float]]]:
    """Tag to size for a schedule that draws each window and door with its dimensions, and the size of each frame not read."""
    tags = []
    for text, b in tokens:
        if any(0.0 <= b[0] - c[2] <= 6.0 and abs(b[1] + b[3] - c[1] - c[3]) <= 3.0 and re.fullmatch(r"(?:REFER|REFERS|REF|SEE|AS|TO)\.?", t.strip().upper()) for t, c in tokens):
            continue                                               # "ref DT11" in a note is about another entry
        clean = re.sub(r"\(.*?\)", "", text).strip().upper()
        for part in re.split(r"\s*[/&,]\s*", clean):
            hit = _TAG_RE.match(part)
            if hit:
                tags.append((hit.group(1) + hit.group(2), b))
    # a mark read upside down: 8M is W8 and 6M is W9
    read = {t for t, _b in tags}
    for text, b in tokens:
        if (over := _OVERTURNED_TAG_RE.match(text.strip().upper())):
            tag = "W" + over.group(1)[::-1].translate(str.maketrans("69", "96"))
            if tag not in read:
                tags.append((tag, b))
    if len({t for t, _b in tags}) < 3:
        return {}, []
    numbers = [(n, b) for t, b in tokens if (n := _number(t)) is not None]
    frames = drawn_frames(drawings, 1.0, min_mm=SMALLEST_DRAWN_PT, max_w_mm=400.0, max_h_mm=400.0, in_pieces=False, joined=True, tol=tol)
    # an outline drawn twice, a hair apart, is one frame
    frames = [f for n, f in enumerate(frames) if not any(max(abs(u - v) for u, v in zip(f, g)) <= 0.5 for g in frames[:n])]
    frames = [f for f in frames if not any(g != f and g[0] - 0.5 <= f[0] and g[1] - 0.5 <= f[1] and g[2] + 0.5 >= f[2]
                                           and g[3] + 0.5 >= f[3] for g in frames)]
    # the sheet's own scale: the overall width printed centrally above each frame
    ratios = []
    for f in frames:
        for n, b in numbers:
            if abs((b[0] + b[2]) / 2.0 - (f[0] + f[2]) / 2.0) <= 4.0 and (0.0 <= f[1] - b[3] <= 45.0 or 0.0 <= b[1] - f[3] <= WIDTH_UNDER_PT):
                ratios.append(n / (f[2] - f[0]))
    best: list[float] = []
    for r in ratios:
        near = [q for q in ratios if abs(q / r - 1.0) <= PRINTED_AGREES]
        if len(near) > len(best):
            best = near
    if len(best) < 3:
        return {}, []
    scale = median(best)
    floor_notes = [b for t, b in tokens if re.search(r"F\.?F\.?L|FLOOR", t.upper())]
    out: dict[str, dict[str, Any]] = {}
    clash: set[str] = set()

    def printed(size: float, figures) -> Optional[float]:
        near = [n for n in figures if abs(n - size) <= max(8.0, PRINTED_AGREES * size)]
        return min(near, key=lambda n: abs(n - size)) if near else None

    def width_over(f: Box, w: float) -> Optional[float]:
        """The overall width printed above or just under a frame, or its parts printed in a row that add up to it."""
        above = [(n, c) for n, c in numbers if f[0] - 4 <= (c[0] + c[2]) / 2.0 <= f[2] + 4 and (0 <= f[1] - c[3] <= 45 or 0 <= c[1] - f[3] <= WIDTH_UNDER_PT)]
        whole = printed(w, [n for n, _c in above])
        if whole is not None:
            return whole
        for _n, c in above:
            row: list[tuple[float, float]] = []
            for n, d in sorted(above, key=lambda v: v[1][0]):
                at = (d[0] + d[2]) / 2.0
                if abs(d[1] + d[3] - c[1] - c[3]) <= 5.0 and not (row and at - row[-1][1] <= 5.0):      # the same figure is often read twice
                    row.append((n, at))
            if len(row) >= 2 and (whole := printed(w, [sum(n for n, _x in row)])) is not None:
                return whole
        return None

    def beside(f: Box) -> list[tuple[float, Box]]:
        return [(n, c) for n, c in numbers if f[0] - 45 <= (c[0] + c[2]) / 2.0 <= f[2] + 20 and f[1] - 4 <= (c[1] + c[3]) / 2.0 <= f[3] + 4]

    def height_in_parts(f: Box, h: float, figures: Sequence[tuple[float, Box]]) -> Optional[float]:
        """A height printed as a door and the light over it: figures in one column, end to end, that add up to the frame."""
        for _n, c in figures:
            column: list[tuple[float, float]] = []
            for n, d in sorted(figures, key=lambda v: v[1][1]):
                at = (d[1] + d[3]) / 2.0
                if abs(d[0] + d[2] - c[0] - c[2]) <= 5.0 and not (column and at - column[-1][1] <= 5.0):
                    column.append((n, at))
            # each figure stands at the middle of the part it measures
            top, placed = f[1], len(column) >= 2
            for n, at in column:
                placed = placed and abs(top + n / scale / 2.0 - at) <= 6.0
                top += n / scale
            if placed and (whole := printed(h, [sum(n for n, _y in column)])) is not None:
                return whole
        return None

    def entry(f: Box) -> Optional[dict[str, Any]]:
        w, h = (f[2] - f[0]) * scale, (f[3] - f[1]) * scale
        figures = beside(f)
        width, height = width_over(f, w), printed(h, [n for n, _c in figures]) or height_in_parts(f, h, figures)
        if width is None or height is None:
            return None
        row = {"width_mm": width, "height_mm": height, "frame_pdf_pts": [round(v, 1) for v in f]}
        # a frame let into the floor is measured from the floor when that figure is printed too
        clear = [n for n, _c in figures if 0 < height - n <= 60]
        if clear and any(f[1] < c[1] + 6 and abs((c[1] + c[3]) / 2.0 - f[3]) <= 12 for c in floor_notes):
            row.update(frame_height_mm=height, height_mm=max(clear))
        return row

    for tag, b in tags:
        under = [f for f in frames if f[0] - 12 <= (b[0] + min(b[2], b[0] + 20)) / 2.0 <= f[2] and 0 <= b[1] - f[3] <= 90]
        if not under:
            continue
        f = min(under, key=lambda g: b[1] - g[3])
        row = entry(f)
        if row is None:
            continue
        if tag in out and (out[tag]["width_mm"], out[tag]["height_mm"]) != (row["width_mm"], row["height_mm"]):
            clash.add(tag)
        out[tag] = row
    frames_of: dict[tuple, int] = {}
    for tag in clash:
        out.pop(tag)
    for row in out.values():
        key = tuple(row["frame_pdf_pts"])
        frames_of[key] = frames_of.get(key, 0) + 1
    for row in out.values():
        row["tags_on_frame"] = frames_of[tuple(row["frame_pdf_pts"])]
    unread = []
    for f in frames:
        if tuple(round(v, 1) for v in f) in frames_of:
            continue
        # sizes printed but the mark not read: still one of the sizes a width can stand for
        row = entry(f)
        if row is None:
            unread.append(((f[2] - f[0]) * scale, (f[3] - f[1]) * scale))
        elif out:
            out[f"{NO_MARK}{len(out) + 1}"] = dict(row, tags_on_frame=1)
    return out, unread


@lru_cache(maxsize=4)
def scheduled_widths(path: str, _stamp: float) -> dict[str, float]:
    """The width each tag has on the set's own window and door schedules, drawn or in a table; a tag given two widths has none."""
    import fitz

    from pb_shared_native_vector_inventory import page_text, shared_native_drawings, shared_native_words

    found: dict[str, set[float]] = {}
    with fitz.open(path) as doc:
        for page in doc:
            words = shared_native_words(page)
            if len({str(w[4]).upper() for w in words if _TAG_RE.match(str(w[4]).strip().upper())}) < 3:
                continue
            if not _SCHEDULE_HEADING_RE.search(" ".join((page_text(page, "text") or "").upper().split())):
                continue
            tokens = [(str(w[4]), tuple(float(v) for v in w[:4])) for w in words]
            for row in read_schedule_table(_upright(page, tokens)):
                if row.get("tag") and row.get("width_mm") and row.get("height_mm"):
                    found.setdefault(str(row["tag"]), set()).add(float(row["width_mm"]))
            if page.rotation:
                continue
            rows, _unread = read_schedule(shared_native_drawings(page), tokens)
            for tag, row in rows.items():
                if not tag.startswith(NO_MARK):
                    found.setdefault(tag, set()).add(float(row["width_mm"]))
    return {tag: next(iter(widths)) for tag, widths in found.items() if len(widths) == 1}


def heights_from_schedule(openings: Sequence[Mapping[str, Any]], schedule: Mapping[str, Mapping[str, Any]], *, page_index: int,
                          schedule_page_index: int, words: Sequence[Sequence[Any]] = (),
                          unread: Sequence[tuple[float, float]] = ()) -> dict[tuple[int, str], dict[str, Any]]:
    """Heights for openings by printed tag; without a tag, only where every unused entry of that width has one height.

    ``unread`` are the sizes of frames on the sheet whose tag or figures were not read; one of that width rules the width out.
    """
    if not schedule:
        return {}

    def fits(op, row, tag="", *, marked=False) -> bool:
        w = op.get("geometric_width_mm") or op.get("width_mm") or op.get("takeoff_width_mm")
        leaf = op.get("printed_width_mm")
        if marked and isinstance(leaf, (int, float)) and abs(leaf - row["width_mm"]) <= WIDTH_AGREES_MM:
            w = leaf                                               # the plan may print the leaf and draw the frame round it
        kind = str(op.get("opening_category") or "")
        if kind in _SWINGING and tag.startswith("W") and not tag.startswith("WD") or kind == "window" and re.match(r"D\d", tag):
            return False                                           # a door never takes a window's size, nor a window a door's
        return isinstance(w, (int, float)) and abs(w - row["width_mm"]) <= WIDTH_AGREES_MM

    def answer(tag, row, basis):
        return {"height_mm": row["height_mm"], "height_source": basis, "schedule_tag": tag, "height_page_index": schedule_page_index,
                "height_frame_pdf_pts": row["frame_pdf_pts"]}

    out: dict[tuple[int, str], dict[str, Any]] = {}
    used: set[str] = set()
    rest = []
    for op in openings:
        tag = re.sub(r"[- ]", "", str(op.get("label") or "").upper())
        wide = op.get("geometric_width_mm") or op.get("width_mm") or op.get("takeoff_width_mm")
        with_frame = tag in schedule and isinstance(wide, (int, float)) and 0.0 <= wide - schedule[tag]["width_mm"] <= OWN_TAG_OVER_MM
        if tag in schedule and (with_frame or fits(op, schedule[tag])):
            out[(page_index, str(op.get("opening_id")))] = answer(tag, schedule[tag], "schedule_tag")
            used.add(tag)
        elif tag not in schedule and not _TAG_RE.match(tag):
            rest.append(op)
    # a tag read from outlined text with a letter for a digit still names one entry: WS is W5 where W5 is scheduled
    still = []
    for op in rest:
        b = op.get("bounds_pdf_pts") or ()
        near = set()
        for w in words if len(b) == 4 else ():
            text = str(w[4]).strip().upper()
            if 2 <= len(text) <= 4 and not text.isdigit():
                lead = 2 if text[:2] in ("SD", "SW", "WD") else 1
                tag = text[:lead] + text[lead:].translate(str.maketrans("SOILZB", "501128"))
                gap = max(b[0] - float(w[2]), float(w[0]) - b[2], b[1] - float(w[3]), float(w[1]) - b[3])
                if gap <= 12.0 and tag in schedule and tag not in used and fits(op, schedule[tag]):
                    near.add(tag)
        if len(near) == 1:
            tag = near.pop()
            out[(page_index, str(op.get("opening_id")))] = answer(tag, schedule[tag], "schedule_tag")
            used.add(tag)
        else:
            still.append(op)
    rest, printed_tags, by_key = [], [(key, w) for w in words or () if (key := _tag_key(w[4]))], {_tag_key(t): t for t in schedule if _tag_key(t)}
    for op in still:
        key = _tag_beside(op, printed_tags, {k for k, t in by_key.items() if fits(op, schedule[t], t, marked=True)})
        if key and not (by_key[key] in used and sum(k == key for k, _w in printed_tags) <= 1):
            out[(page_index, str(op.get("opening_id")))] = answer(by_key[key], schedule[by_key[key]], "schedule_tag")
            used.add(by_key[key])
        else:
            rest.append(op)
    # tags listed several to a frame name single openings, so one already placed is not available again
    one_each = any(row.get("tags_on_frame", 1) >= 2 for row in schedule.values())
    # types are printed at every opening of them: one without its type printed is not on the schedule, whatever its width
    for op in rest if not any(re.match(r"[WD]T\d", t) for t in schedule) else ():
        left = {t: r for t, r in schedule.items() if fits(op, r, t) and not (one_each and t in used)}
        if any(fits(op, {"width_mm": w}) for w, _h in unread):
            continue
        if left and len({r["height_mm"] for r in left.values()}) == 1 and (one_each or len(left) == 1):
            out[(page_index, str(op.get("opening_id")))] = answer(None, next(iter(left.values())), "schedule_only_size_of_this_width")
    return out


def _tag_key(text: Any) -> str:
    """D-05, D05 and D5 name one entry."""
    m = re.match(r"^([A-Z]{1,2})[- ]?0*(\d{1,2}[A-Z]?)$", str(text or "").strip().upper())
    return m.group(1) + m.group(2) if m else ""


def _upright(page, tokens: Sequence[Token]) -> list[Token]:
    """Words of a sheet stored on its side, placed as the reader sees them."""
    if not page.rotation:
        return list(tokens)
    import fitz

    return [(t, tuple(fitz.Rect(b) * page.rotation_matrix)) for t, b in tokens]


def read_schedule_table(tokens: Sequence[Token]) -> list[dict[str, Any]]:
    """Rows of a printed window or door table: one entry to a line under WIDTH and HEIGHT, or one to a column beside them.

    A figure belongs to the heading nearest it. An entry needs both a width and a height; a bare number in the mark column
    takes its letter from the table's own title. An entry printed twice with different sizes is left out.
    """
    toks = [(t.strip().upper(), b, (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0) for t, b in tokens if t.strip()]

    def level(y: float, x0: float, x1: float):
        return sorted((t for t in toks if abs(t[3] - y) <= 2.5 and x0 <= t[2] <= x1), key=lambda t: t[2])

    def heading(tok, line) -> Optional[str]:
        """width, height, head or sill, for a WIDTH or HEIGHT word with whatever stands just before it."""
        if tok[0] not in ("WIDTH", "HEIGHT"):
            return None
        before = [t[0] for t in line if 0 <= tok[1][0] - t[1][2] <= 12.0]
        word = before[-1] if before else ""
        if word in ("HEAD", "SILL"):
            return word.lower() if tok[0] == "HEIGHT" else None
        return tok[0].lower() if word in ("", "WINDOW", "DOOR", "FRAME", "OPENING", "MARK", "ROOM", "TYPE", "HEIGHT", "WIDTH", "CODE", "ORIENTATION", "GLASS", "GLAZING",
                                           "LOCATION", "NUMBER", "ID", "TAG", "QTY", "COUNT", "SIZE", "DESCRIPTION") else None

    rows: list[dict[str, Any]] = []
    spacing: list[tuple[float, float, float]] = []                 # tag to width, tag to height, and the line, for each tagged entry
    # one entry to a line
    for w in (t for t in toks if t[0] == "WIDTH"):
        line = level(w[3], w[2] - 320.0, w[2] + 260.0)
        if heading(w, line) != "width":
            continue
        cols = [(kind, t[2]) for t in line if (kind := heading(t, line)) in ("width", "height")]
        for t in line:
            if heading(t, line) in ("head", "sill"):               # a two-word heading stands over its figures as a whole
                first = max((q for q in line if q[1][2] <= t[1][0]), key=lambda q: q[1][2])
                cols.append((heading(t, line), (first[1][0] + t[1][2]) / 2.0))
        tall = [x for k, x in cols if k == "height"]
        if not tall:
            continue
        hx = min(tall, key=lambda x: abs(x - w[2]))
        if abs(hx - w[2]) > 90.0:
            continue
        marks = [t for t in line if t[0] in ("MARK", "ID", "TAG", "NO", "NO.", "NUMBER", "REF", "CODE") and t[2] < min(w[2], hx)]
        mx = max((t[2] for t in marks if t[0] != "CODE"), default=None)
        left = mx - 35.0 if mx is not None else min([t[2] for t in marks] or [min(w[2], hx) - 100.0]) - 100.0
        title = [t for t in toks if 0.0 < w[3] - t[3] <= 60.0 and left - 60.0 <= t[2] <= w[2] + 120.0 and t[0] in ("DOOR", "WINDOW", "DOORS", "WINDOWS")]
        nearest = [t[0][0] for t in title if t[3] == max(q[3] for q in title)]
        letter = nearest[0] if len(set(nearest)) == 1 else None
        right = max(x for _k, x in cols if abs(x - w[2]) <= 200.0) + 25.0
        y = w[3]
        for yy in sorted({round(t[3], 1) for t in toks if t[3] > w[3] + 3.0 and left <= t[2] <= right}):
            if yy - y > 45.0:
                break
            cells = level(yy, left, right)
            got: dict[str, float] = {}
            for t in cells:
                n = _number(t[0])
                if n is None:
                    continue
                kind, x = min(cols, key=lambda c: abs(c[1] - t[2]))
                if abs(x - t[2]) <= 25.0 and (kind != "height" or x == hx) and (kind != "width" or x == w[2]):
                    got.setdefault(kind, n)
            if "width" not in got:
                continue
            if "height" not in got:
                torn = any(abs(t[2] - hx) <= 25.0 and re.search(r"\d", t[0]) for t in cells)
                if torn:                                          # the height is there but not legible
                    rows.append({"tag": "", "width": got["width"], "height": None})
                    y = yy
                continue
            y = yy
            first = cells[0][0]
            tag = next((_tag_key(t[0]) for t in cells if _TAG_RE.match(t[0])), "")
            if not tag and mx is not None and letter and re.fullmatch(r"\d{1,2}[A-Z]?", first):
                tag = _tag_key(letter + first)
            marked = next((t for t in cells if tag and _tag_key(t[0]) == tag), None)
            if marked:
                spacing.append((w[2] - marked[2], hx - marked[2], yy))
            rows.append(dict(got, tag=tag))
    # the table carried on beside itself without its headings: tagged entries with the same spacing
    if len(spacing) >= 3:
        to_width, to_height = (median(v[k] for v in spacing) for k in (0, 1))
        seen = {r["tag"] for r in rows}
        for t in toks:
            if not _TAG_RE.match(t[0]) or not _tag_key(t[0]) or _tag_key(t[0]) in seen:
                continue
            line = level(t[3], t[2], t[2] + max(to_width, to_height) + 20.0)
            at = [[n for c in line if abs(c[2] - t[2] - off) <= CARRIED_ON_PT and (n := _number(c[0])) is not None] for off in (to_width, to_height)]
            if all(len(v) == 1 for v in at):
                rows.append({"width": at[0][0], "height": at[1][0], "tag": _tag_key(t[0])})
    # one entry to a column
    for key in (t for t in toks if t[0] in ("ID", "MARK", "TAG")):
        tags = [t for t in level(key[3], key[2], key[2] + 1200.0) if _TAG_RE.match(t[0])]
        if not tags:
            continue
        entries: list[dict[str, Any]] = [{} for _ in tags]
        blocks = [t[3] for t in toks if t[0] == key[0] and abs(t[1][0] - key[1][0]) <= 2.0 and t[3] > key[3] + 5.0]
        end = min(blocks, default=key[3] + 120.0)
        for t in toks:
            if t[0] not in ("WIDTH", "HEIGHT") or not key[3] < t[3] < min(end, key[3] + 120.0) or not key[1][0] - 3.0 <= t[1][0] <= tags[0][1][0]:
                continue
            kind = heading(t, level(t[3], key[1][0] - 3.0, tags[0][1][0] - 5.0))
            for n in level(t[3], t[1][2], tags[-1][2] + 40.0):
                leaves = _LEAVES_RE.match(n[0].replace(",", "")) if kind == "width" else None
                value = 0.0 if n[0] == "0" else float(leaves[1]) * float(leaves[2]) if leaves else _number(n[0])
                at = min(range(len(tags)), key=lambda i: abs(tags[i][2] - n[2]))
                if kind and value is not None and abs(tags[at][2] - n[2]) <= 15.0:
                    entries[at].setdefault(kind, value)
        # both figures in one cell under the mark: "1,800×600", width first unless its heading says "H x W"
        for t in toks:
            both = _BOTH_SIZES_RE.match(t[0])
            if not both or not key[3] < t[3] < min(end, key[3] + 120.0):
                continue
            at = min(range(len(tags)), key=lambda i: abs(tags[i][2] - t[2]))
            if abs(tags[at][2] - t[2]) > 25.0:
                continue
            said = [w[0] for w in level(t[3], key[1][0] - 80.0, tags[0][1][0]) if w[0] in ("W", "H")]
            first, second = (_number(v) for v in both.groups())
            wide, high = (second, first) if said[:1] == ["H"] else (first, second)
            if wide and high:
                entries[at].setdefault("width", wide)
                entries[at].setdefault("height", high)
        rows += [dict(e, tag=_tag_key(t[0])) for e, t in zip(entries, tags) if "width" in e and "height" in e]

    out: list[dict[str, Any]] = []
    for row in rows:
        if row["height"] is None:
            out.append({"tag": "", "width_mm": row["width"], "height_mm": None})
            continue
        if not (300 <= row["width"] <= 9000 and 300 <= row["height"] <= 3600):
            continue
        entry = {"tag": row["tag"], "width_mm": row["width"], "height_mm": row["height"]}
        head, sill = row.get("head"), row.get("sill")
        if head is not None and (sill is None or abs(head - sill - row["height"]) <= 10.0) and head >= row["height"] - 10.0:
            entry["head_height_mm"], entry["sill_height_mm"] = head, sill if sill is not None else max(0.0, head - row["height"])
        if entry not in out:
            out.append(entry)
    clash = {e["tag"] for i, e in enumerate(out) for f in out[:i] if e["tag"] and e["tag"] == f["tag"]}
    return [e for e in out if e["tag"] not in clash or not e["tag"]]


_GARAGE_DOOR_WORD_RE = re.compile(r"^(?:PANEL(?:-?LIFT)?|SECTIONAL|ROLLER|TILT|GARAGE|PLD|G\.?D\.?)$")
GARAGE_NAME_BESIDE_PT = 15.0
GARAGE_LABEL_BESIDE_PT = 60.0


def _tag_beside(op: Mapping[str, Any], printed_tags: Sequence[tuple[str, Sequence[Any]]], allowed: set[str]) -> str:
    """The one tag, of those allowed, printed beside an opening: plainly nearer than any other."""
    b = [float(v) for v in op.get("bounds_pdf_pts") or ()]
    if len(b) != 4:
        return ""
    near = sorted((math.hypot(max(b[0] - float(w[2]), float(w[0]) - b[2], 0.0), max(b[1] - float(w[3]), float(w[1]) - b[3], 0.0)), key)
                  for key, w in printed_tags if key in allowed)
    near = [n for n in near if n[0] <= TAG_BESIDE_OPENING_PT]
    return near[0][1] if near and all(key == near[0][1] or away > 1.5 * near[0][0] + 5.0 for away, key in near) else ""


def _glass_tagged_as_a_door(openings: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]]) -> set[str]:
    """Glazed openings whose nearest printed tag is a door's (D03), plainly nearer than any other."""
    tags = [(str(w[4]).strip().upper(), w) for w in words or () if re.fullmatch(r"(?:D|SD|GD|W|GW)-?\d{1,3}[A-Z]?", str(w[4]).strip().upper())]
    return {str(o.get("opening_id")) for o in openings
            if re.match(r"(?:D|SD|GD)-?\d", _tag_beside(o, tags, {key for key, _w in tags}))}


def is_a_framed_leaf(op: Mapping[str, Any]) -> bool:
    """A gap read as an open passage with a door leaf's width printed in it, drawn a frame wider: the door was drawn standing open."""
    leaf, gap = op.get("printed_width_mm"), op.get("geometric_width_mm")
    return (op.get("opening_category") == "open_passage" and isinstance(leaf, (int, float)) and isinstance(gap, (int, float))
            and round(leaf) in DOOR_LEAF_MM and FRAME_ROUND_LEAF_MM[0] <= gap - leaf <= FRAME_ROUND_LEAF_MM[1])


def _stacked_sizes(words: Sequence[Sequence[Any]]) -> list[tuple[list[float], tuple[float, float, float, float]]]:
    """Two figures printed one under the other as one size ("820" over "2,040"), upright or turned, in the order they read."""
    figures = [(tuple(float(v) for v in w[:4]), value, len(str(w[4]).strip())) for w in words or ()
               if re.fullmatch(r"\d,?\d{3}|\d{3}", str(w[4]).strip()) and (value := _number(str(w[4]).strip())) and 300.0 <= value <= 9000.0]
    found: dict[int, list[tuple[int, int]]] = {}
    for i, (a, _va, na) in enumerate(figures):
        for j, (b, _vb, nb) in enumerate(figures):
            if i == j:
                continue
            long = a if na >= nb else b
            for across in (0, 1):                                  # turned text stacks across the sheet, upright text down it
                along = 1 - across
                turned = (long[3] - long[1]) > (long[2] - long[0])
                if max(na, nb) > 3 and turned != (across == 0):
                    continue
                centres = abs((a[along] + a[along + 2]) - (b[along] + b[along + 2])) / 2.0
                if -1.5 <= b[across] - a[across + 2] <= STACKED_LINE_GAP_PT and centres <= 4.0:
                    found.setdefault(i, []).append((i, j))
                    found.setdefault(j, []).append((i, j))
    pairs = {p for held in found.values() for p in held if len(found[p[0]]) == len(found[p[1]]) == 1}
    return [([figures[i][1], figures[j][1]], (min(figures[i][0][0], figures[j][0][0]), min(figures[i][0][1], figures[j][0][1]),
                                              max(figures[i][0][2], figures[j][0][2]), max(figures[i][0][3], figures[j][0][3]))) for i, j in sorted(pairs)]


def _spaced_sizes(words: Sequence[Sequence[Any]], between: Sequence[str] = ("x", "X", "\u00d7")) -> list[tuple[list[float], tuple[float, float, float, float]]]:
    """A size printed with spaces ("900 x 2100"), which the sheet holds as three words, upright or turned to read up the sheet."""
    rows = [(tuple(float(v) for v in w[:4]), str(w[4]).strip()) for w in words or ()]
    figures = [(b, _number(t)) for b, t in rows if re.fullmatch(r"\d,?\d{3}|\d{3}", t)]
    found = []
    for x, text in rows:
        if text not in between:
            continue
        for along in (0, 1):
            across, sides = 1 - along, ([], [])
            tall = x[across + 2] - x[across]
            for b, value in figures:
                if (b[across + 2] - b[across] >= b[along + 2] - b[along]) or abs(b[across] + b[across + 2] - x[across] - x[across + 2]) > 0.6 * tall:
                    continue
                if -1.0 <= x[along] - b[along + 2] <= 0.8 * tall:
                    sides[0].append((b, value))
                elif -1.0 <= b[along] - x[along + 2] <= 0.8 * tall:
                    sides[1].append((b, value))
            if len(sides[0]) == len(sides[1]) == 1:
                (one, first), (two, second) = sides[0][0], sides[1][0]
                box = (min(one[0], two[0]), min(one[1], two[1]), max(one[2], two[2]), max(one[3], two[3]))
                found.append(([first, second] if along == 0 else [second, first], box))
                break
    return found


def _codes_typed_with_a_space(words: Sequence[Sequence[Any]]) -> list[Sequence[Any]]:
    """The words with "09-18 AW" put back together as the one code it is."""
    words = list(words or ())
    kinds = [w for w in words if re.fullmatch(r"AW|SD|FG|SW|FW|DH|LW", str(w[4]).strip().upper())]
    out = []
    for w in words:
        if kinds and re.fullmatch(r"\d{2}-\d{2}", str(w[4]).strip()):
            x0, y0, x1, y1 = (float(v) for v in w[:4])
            if x1 - x0 >= y1 - y0:
                after = [k for k in kinds if -1.0 <= float(k[0]) - x1 <= 0.8 * (y1 - y0) and abs(float(k[1]) - y0) <= 0.3 * (y1 - y0)]
            else:                                                 # typed up the sheet
                after = [k for k in kinds if -2.0 <= y0 - float(k[3]) <= 0.8 * (x1 - x0) and abs(float(k[0]) - x0) <= 0.3 * (x1 - x0)]
            if len(after) == 1:
                k = after[0]
                w = (min(x0, float(k[0])), min(y0, float(k[1])), max(x1, float(k[2])), max(y1, float(k[3])), str(w[4]).strip() + str(k[4]).strip())
        out.append(w)
    return out


_METRES_RE = re.compile(r"\d\.\d{1,2}")
_KIND_WORD_RE = re.compile(r"AW|ASW|SW|FW|FG|DH|LW|CW|FD|SD|SLD|BF")


def _sizes_in_metres(words: Sequence[Sequence[Any]]) -> list[tuple[list[float], tuple[float, float, float, float]]]:
    """A size printed in metres with the kind of window or door after it ("1.8 x 1.8 AW"). A room's size has no such word."""
    rows = [(tuple(float(v) for v in w[:4]), str(w[4]).strip().upper()) for w in words or ()]
    figures = [(b, float(t) * 1000.0) for b, t in rows if _METRES_RE.fullmatch(t)]
    kinds = [b for b, t in rows if _KIND_WORD_RE.fullmatch(t)]
    found = []
    for x, text in rows if figures and kinds else ():
        if text not in ("X", "\u00d7"):
            continue
        for along, way in ((0, 1), (1, 1), (1, -1)):              # across the sheet, down it or up it
            k = 1 - along

            def beside(b, there, tall) -> bool:
                gap = there[along] - b[along + 2] if way > 0 else b[along] - there[along + 2]
                return -1.0 <= gap <= tall and abs(b[k] + b[k + 2] - there[k] - there[k + 2]) <= 0.8 * tall

            for one, first in figures:
                tall = one[k + 2] - one[k]
                if tall >= one[along + 2] - one[along] or not beside(one, x, tall):
                    continue
                for two, second in figures:
                    if beside(x, two, tall) and any(beside(two, b, tall) for b in kinds):
                        found.append(([first, second], (min(one[0], two[0]), min(one[1], two[1]), max(one[2], two[2]), max(one[3], two[3]))))
    return found


def _under_its_own_tag(op: Mapping[str, Any], sizes, words: Sequence[Sequence[Any]], across: int) -> Optional[float]:
    """The height in the one size printed against the opening's own tag, for one drawn a little short of the width that size gives."""
    tag, wide = _tag_key(op.get("label")), op.get("geometric_width_mm") or op.get("gap_width_mm")
    at = [w for w in words or () if tag and _tag_key(w[4]) == tag]
    if len({(round(float(w[0])), round(float(w[1]))) for w in at}) != 1 or not isinstance(wide, (int, float)):
        return None
    t = [float(v) for v in at[0][:4]]
    tall = min(t[2] - t[0], t[3] - t[1])
    near = {tuple(s) for s, b in sizes if max(b[0] - t[2], t[0] - b[2], 0.0) <= tall and max(b[1] - t[3], t[1] - b[3], 0.0) <= tall}
    if len(near) != 1:
        return None
    size = near.pop()
    return size[1 - across] if 0.0 <= size[across] - wide <= ONLY_TAG_UNDER * size[across] else None


_DOTTED_SIZE_RE = re.compile(r"(\d,\d{3}|\d{3})\.(\d,\d{3}|\d{3})\.(?:[A-Z.]*)$")      # "1,200.910.XO.DG": a level has no second full stop


def _dotted_over_two_lines(words: Sequence[Sequence[Any]]) -> list[tuple[list[float], tuple[float, float, float, float]]]:
    """"2,340" with ".870." on the line under it is one dotted size."""
    out = []
    for one, two in zip(words, words[1:]):
        first, second = str(one[4]).strip(), str(two[4]).strip()
        if len(one) > 5 and one[5] == two[5] and re.fullmatch(r"\d,\d{3}|\d{3}", first) and second.startswith(".") and (both := _DOTTED_SIZE_RE.match((first + second).upper())):
            box = (min(one[0], two[0]), min(one[1], two[1]), max(one[2], two[2]), max(one[3], two[3]))
            out.append(([_number(v) for v in both.groups()], tuple(float(v) for v in box)))
    return out


def heights_printed_beside(openings: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]], *, page_index: int) -> dict[str, dict[str, Any]]:
    """The height in a size or a size code printed beside an opening ("1,800-900", "AF0918"), where one of its figures is the opening's own width.

    A bench or a shower has a size printed in it too. So the sheet must size at least three openings this way, all in the same order.
    """
    pairs = []
    for w in _codes_typed_with_a_space(words):
        both = _SIZE_PAIR_RE.match(str(w[4]).strip().upper()) or _DOTTED_SIZE_RE.match(str(w[4]).strip().upper())
        if both:
            pairs.append(([_number(v) for v in both.groups()], w, SIZE_BESIDE_OPENING_PT, WIDTH_AGREES_MM))
        elif (code := _CODE_BESIDE_RE.match(str(w[4]).strip().upper())):
            # a maker's size code: AF0918 or 18-21AW, in hundreds
            pairs.append(([float(v) * 100.0 for v in code.groups() if v], w, TAG_BESIDE_OPENING_PT, CODE_WIDTH_AGREES_MM))
        elif (code := _BARE_CODE_RE.match(str(w[4]).strip())):
            pairs.append(([float(v) * 100.0 for v in code.groups()], w, BARE_CODE_BESIDE_PT, CODE_WIDTH_AGREES_MM))
    pairs += [(sizes, box, STACKED_SIZE_BESIDE_PT, WIDTH_AGREES_MM) for sizes, box in _stacked_sizes(words)]
    pairs += [(sizes, box, SIZE_BESIDE_OPENING_PT, WIDTH_AGREES_MM) for sizes, box in _spaced_sizes(words, ("x", "X", "\u00d7", "-", "\u2013"))]
    pairs += [(sizes, box, SIZE_BESIDE_OPENING_PT, WIDTH_AGREES_MM) for sizes, box in _dotted_over_two_lines(words)]
    metres = _sizes_in_metres(words)
    pairs += [(sizes, box, SIZE_BESIDE_OPENING_PT, METRES_AGREE_MM) for sizes, box in metres]
    ways: list[dict[str, dict[str, Any]]] = []
    for across in (0, 1):                                          # width first, or height first
        found: dict[str, dict[str, Any]] = {}
        for op in openings:
            b = [float(v) for v in op.get("bounds_pdf_pts") or ()]
            widths = [op.get(k) for k in ("printed_width_mm", "geometric_width_mm", "width_mm", "gap_width_mm") if isinstance(op.get(k), (int, float))]
            if len(b) != 4 or not widths:
                continue
            near = []
            for sizes, w, reach, give in pairs:
                away = math.hypot(max(b[0] - float(w[2]), float(w[0]) - b[2], 0.0), max(b[1] - float(w[3]), float(w[1]) - b[3], 0.0))
                if None in sizes or away > reach or not any(abs(sizes[across] - v) <= give for v in widths):
                    continue
                if (LOWEST_DOOR_MM if op.get("opening_category") in _SWINGING else 300.0) <= sizes[1 - across] <= 3600.0:
                    near.append((away, sizes[1 - across], give))
            if near and all(high == min(near)[1] or away > 1.5 * min(near)[0] + 5.0 for away, high, _give in near):
                found[str(op.get("opening_id"))] = {"height_mm": min(near)[1], "height_source": SIZE_CODE if min(near)[2] == CODE_WIDTH_AGREES_MM else "size_printed_beside_the_opening",
                                                        "height_page_index": page_index}
        if len(found) >= 3:
            for op in openings if metres else ():
                if str(op.get("opening_id")) not in found and op.get("opening_category") == "window" and (high := _under_its_own_tag(op, metres, words, across)):
                    found[str(op.get("opening_id"))] = {"height_mm": high, "height_source": "size_printed_beside_the_opening", "height_page_index": page_index}
        ways.append(found)
    best, other = sorted(ways, key=len, reverse=True)
    return best if len(best) >= 3 and len(best) > len(other) else {}


def garage_door_heights_printed_beside(openings: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]], *, page_index: int) -> dict[str, dict[str, Any]]:
    """The height in a garage door's own label: "2,100 - 4,800 Panel Lift Door", or the code "2148 SECTIONAL".

    One figure must be the opening's width and the size must sit beside the words that name the door, so one label is enough.
    """
    rows = [(tuple(float(v) for v in w[:4]), str(w[4]).strip().upper()) for w in words or ()]
    names = [b for b, t in rows if _GARAGE_DOOR_WORD_RE.match(t)]
    away = lambda a, b: math.hypot(max(a[0] - b[2], b[0] - a[2], 0.0), max(a[1] - b[3], b[1] - a[3], 0.0))
    sizes = [(pair, box, WIDTH_AGREES_MM) for pair, box in _spaced_sizes(words, ("x", "X", "\u00d7", "-", "\u2013"))]
    for b, t in rows:
        if (pair := _SIZE_PAIR_RE.match(t)):
            sizes.append(([_number(v) for v in pair.groups()], b, WIDTH_AGREES_MM))
        elif (code := re.fullmatch(r"(\d{2})(\d{2})", t)):
            sizes.append(([float(v) * 100.0 for v in code.groups()], b, 100.0))
    sizes = [s for s in sizes if None not in s[0] and any(away(s[1], n) <= GARAGE_NAME_BESIDE_PT for n in names)]
    found: dict[str, dict[str, Any]] = {}
    for op in openings:
        box = [float(v) for v in op.get("bounds_pdf_pts") or ()]
        widths = [op[k] for k in ("printed_width_mm", "geometric_width_mm", "width_mm") if isinstance(op.get(k), (int, float))]
        if "garage" not in str(op.get("opening_category")) or len(box) != 4:
            continue
        heights = {pair[1 - i] for pair, b, give in sizes for i in (0, 1)
                   if away(box, b) <= GARAGE_LABEL_BESIDE_PT and any(abs(pair[i] - w) <= give for w in widths) and LOWEST_DOOR_MM <= pair[1 - i] <= 3600.0}
        if len(heights) == 1:
            found[str(op.get("opening_id"))] = {"height_mm": heights.pop(), "height_source": "garage_door_label_on_the_plan", "height_page_index": page_index}
    return found


def heights_from_table(openings: Sequence[Mapping[str, Any]], rows: Sequence[Mapping[str, Any]], *, schedule_page_index: int,
                       words: Sequence[Sequence[Any]] = ()) -> dict[str, dict[str, Any]]:
    """Heights by printed tag, or where every entry of that kind and width has one height."""
    printed_tags = [(key, w) for w in words or () if (key := _tag_key(w[4]))]
    found = {}
    sizes: dict[str, set] = {}
    for r in rows:
        sizes.setdefault(r["tag"], set()).add((r["width_mm"], r["height_mm"]))
    rows = [r for r in rows if not r["tag"] or len(sizes[r["tag"]]) == 1]   # two sheets that disagree on a tag settle nothing
    listed = {r["tag"]: r["width_mm"] for r in rows if r["tag"]}
    agreeing = sum(1 for o in openings if (t := _tag_key(o.get("label"))) in listed and isinstance(o.get("gap_width_mm") or o.get("geometric_width_mm"), (int, float))
                   and abs((o.get("gap_width_mm") or o.get("geometric_width_mm")) - listed[t]) <= WIDTH_AGREES_MM)
    for op in openings:
        # a table lists the size the plan prints (often the leaf); the drawn gap is used where nothing is printed
        wide = op.get("printed_width_mm") or op.get("takeoff_width_mm") or op.get("geometric_width_mm") or op.get("width_mm")
        if not isinstance(wide, (int, float)):
            continue
        window = op.get("opening_category") == "window"
        torn = any(r["height_mm"] is None and abs(wide - r["width_mm"]) <= WIDTH_AGREES_MM for r in rows)
        fits = [r for r in rows if abs(wide - r["width_mm"]) <= WIDTH_AGREES_MM and r["height_mm"] is not None and bool(_WINDOW_TAG_RE.match(r["tag"])) == window]
        tag = _tag_key(op.get("label"))
        if not tag and len({r["height_mm"] for r in fits}) > 1 and len(op.get("bounds_pdf_pts") or ()) == 4:
            # several heights at this width: the tag printed beside the opening says which
            tag = _tag_beside(op, printed_tags, {r["tag"] for r in fits})
        if not tag and not fits and not window and op.get("opening_category") != "open_passage":
            # the table gives the leaf and the plan draws the frame round it: the tag printed beside the door still says which it is.
            # a gap with no door drawn in it is not given one by a tag that stands near it
            gap = next((op[k] for k in ("geometric_width_mm", "gap_width_mm") if isinstance(op.get(k), (int, float))), wide)
            framed = [r for r in rows if r["tag"] and r["height_mm"] is not None and not _WINDOW_TAG_RE.match(r["tag"]) and 0.0 <= gap - r["width_mm"] <= OWN_TAG_OVER_MM]
            tag = _tag_beside(op, printed_tags, {r["tag"] for r in framed})
            fits = [r for r in framed if r["tag"] == tag]
        elif tag:
            fits = [r for r in fits if r["tag"] == tag] or [        # a tag whose width disagrees names something else
                r for r in rows if r["tag"] == tag and _tag_key(op.get("label")) == tag and r["height_mm"] is not None
                and -OWN_TAG_UNDER * r["width_mm"] <= wide - r["width_mm"] <= OWN_TAG_OVER_MM] or [
                r for r in rows if window and agreeing >= 5 and r["tag"] == tag == _tag_key(op.get("label")) and r["height_mm"] is not None
                and sum(1 for t, _w in printed_tags if t == tag) <= 1 and 0.0 <= r["width_mm"] - wide <= ONLY_TAG_UNDER * r["width_mm"]]
        if not fits or (torn and not tag) or len({r["height_mm"] for r in fits}) != 1:
            continue
        row = {"height_mm": fits[0]["height_mm"], "height_source": "schedule_tag" if tag else "schedule_every_entry_of_this_width",
               "schedule_tag": fits[0]["tag"] if tag else None, "height_page_index": schedule_page_index}
        if window and len({r.get("head_height_mm") for r in fits}) == 1 and fits[0].get("head_height_mm") is not None:
            row.update(head_height_mm=fits[0]["head_height_mm"], sill_height_mm=fits[0]["sill_height_mm"])
        found[str(op.get("opening_id"))] = row
    return found


_INTERNAL_DOOR_NOTE_RE = re.compile(r"\bINTERNAL\s+DOORS\b[^.\d]{0,45}?\b(\d,?\d{3})\s*(?:MM\s*)?HIGH\b")


_EVERY_DOOR_NOTE_RE = re.compile(r"\bALL\s+(?:\w+\s+FLOOR\s+)?INTERNAL\s+DOORS\b")
_OWN_HEIGHT_RE = re.compile(r"\b(?:ROBE|LINEN|STORE|CUPBOARD)\s+DOORS?\b[^.]{0,45}?\b\d,?\d{3}\b")


def heights_from_door_note(openings: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]], *, page_index: int) -> dict[str, dict[str, Any]]:
    """The plan's own note for its internal doors ("ALL INTERNAL DOORS TO BE 2340 HIGH"), where the sheet gives one height.

    Store and robe doors are left out where a note gives them a height of their own, or does not say it is for all the doors.
    """
    text = " ".join(str(w[4]) for w in words).upper()
    said = {int(m.group(1).replace(",", "")) for m in _INTERNAL_DOOR_NOTE_RE.finditer(text)}
    if len(said) != 1 or not 1900 <= next(iter(said)) <= 3000:
        return {}
    height = float(said.pop())
    every_door = _EVERY_DOOR_NOTE_RE.search(text) is not None and not _OWN_HEIGHT_RE.search(text)
    return {str(o.get("opening_id")): {"height_mm": height, "height_source": "internal_door_note_on_the_plan", "height_page_index": page_index}
            for o in openings
            if o.get("wall_location") == "internal" and o.get("opening_category") in ("door", "hinged_door", "cavity_slider")
            and (every_door or not re.search(r"\b(W\.?I\.?R|W\.?I\.?L|WIP|ROBE|LINEN|LIN|STORE|CUPBOARD)\b", str(o.get("physical_location_key") or "").upper()))}


def is_schedule_sheet(sheet: Mapping[str, Any]) -> bool:
    return (sheet.get("classification") != "floor_plan"
            and re.search(r"\b(WINDOWS?|DOORS?|GLAZING|OPENINGS?)\b", str(sheet.get("title") or "").upper()) is not None)


_HOME_TITLE_RE = re.compile(r"\b(UNIT|DWELLING|TOWNHOUSE|VILLA|LOT|TYPE) ?(\d{1,3}[A-Z]?|[A-H])\b")


_SCHEDULE_HEADING_RE = re.compile(r"\b(?:WINDOW|DOOR|GLAZING)S?\b.{0,20}\bSCHEDULE\b")


def _headed_as_a_schedule(page) -> bool:
    """A sheet with no title read that heads its drawings as a window or door schedule and marks at least three of them."""
    from pb_shared_native_vector_inventory import page_text, shared_native_words

    if not any(len(ln) <= 50 and _SCHEDULE_HEADING_RE.search(ln.upper()) for ln in (page_text(page, "text") or "").splitlines()):
        return False
    return len({str(w[4]).upper() for w in shared_native_words(page) if _TAG_RE.match(str(w[4]).strip().upper())}) >= 3


def _home_of_the_sheet(page, title: str, says: str = "SCHEDULE") -> set[str]:
    """The home a sheet is drawn for, from its title, else from the one line that says so. Empty when none is named."""
    from pb_shared_native_vector_inventory import page_text

    lines = [title.upper()] if title else [ln.upper() for ln in (page_text(page, "text") or "").splitlines() if says in ln.upper()]
    found = {" ".join(m.groups()) for ln in lines for m in _HOME_TITLE_RE.finditer(ln)}
    return found if len(found) == 1 else set()


_PRINTED_SCALE_RE = re.compile(r"\b1\s?:\s?(20|25|50|75|100|125|150|200|250|500)\b(?!\s?:)")
PT_MM = 25.4 / 72.0


def elevation_to_plan_scale(words: Sequence[Sequence[Any]], plan_mm_per_pt: float) -> float:
    """How many times larger the elevation would be drawn at the plan's scale: 1 unless the sheet prints one scale only, and another than the plan's."""
    printed = {int(n) for n in _PRINTED_SCALE_RE.findall(" ".join(str(w[4]) for w in words))}
    plan = plan_mm_per_pt / PT_MM
    if len(printed) != 1 or not any(abs(plan / n - 1.0) <= 0.01 for n in (20, 25, 50, 75, 100, 125, 150, 200, 250, 500)):
        return 1.0                                                  # a plan printed off its scale: its elevations are taken as printed with it
    ratio = printed.pop() / plan
    return ratio if abs(ratio - 1.0) > 0.01 else 1.0


class OpeningHeightReader:
    """Reads the height sheets once for the whole set, and only when some opening has no printed height."""

    def __init__(self, source, reports: Sequence[Mapping[str, Any]], storeys: Mapping[int, Mapping[str, Any]], registration: Mapping[str, Any]):
        self.source, self.storeys = source, storeys
        self.reports = [r for r in reports if r.get("status") == "CANDIDATE" and r.get("openings") and r.get("mm_per_pt")]
        self.sheets = list((registration or {}).get("sheets") or ())
        self._elevations: Optional[dict[tuple[int, str], dict[str, Any]]] = None
        self._drawn: tuple[list[dict[str, Any]], list[dict[str, Any]]] = ([], [])     # the plans and elevation sheets the match was made on
        self._stacked: Optional[dict[tuple[int, str], list[dict[str, Any]]]] = None
        self._tables: list[tuple[int, list[dict[str, Any]]]] = []
        self._homes: dict[int, set[str]] = {}                       # the home each plan or schedule sheet is titled for
        self._schedules: Optional[list[tuple[int, dict[str, dict[str, Any]], list[tuple[float, float]]]]] = None
        self._types: list[tuple[int, dict[str, dict[str, Any]]]] = []
        self._by_type: Optional[dict[tuple[int, str], dict[str, Any]]] = None

    def _tokens(self, doc, index: int, *, only_if_read: bool = False) -> list[Token]:
        """Words on a sheet. ``only_if_read`` takes outlined text only when the plate heights already needed that sheet read."""
        from pathlib import Path

        from pb_residential_candidate_review import _height_ocr_engine
        from pb_residential_heights_ceilings import _cached_ocr_page_tokens, ocr_page_already_read
        from pb_shared_native_vector_inventory import shared_native_words

        words = shared_native_words(doc[index])
        if len(words) >= SCHEDULE_MIN_NATIVE_WORDS:
            return [(str(w[4]), tuple(float(v) for v in w[:4])) for w in words]
        engine = _height_ocr_engine()
        if engine is None or (only_if_read and not ocr_page_already_read(Path(self.source), doc[index], engine)):
            return []
        k = 72.0 / 170.0                                           # the reader's pixel size
        out = []
        for t, b, turn in _cached_ocr_page_tokens(Path(self.source), doc[index], engine):
            x0, y0, x1, y1 = (v * k for v in b)
            if turn == 90:                                         # sideways text was read on the page turned a quarter
                x0, y0, x1, y1 = y0, doc[index].rect.height - x1, y1, doc[index].rect.height - x0
            out.append((t, (x0, y0, x1, y1)))
        return out

    def _upright_tokens(self, doc, i: int) -> list[Token]:
        """An elevation sheet's words as the reader sees them. A sheet read with OCR was read that way already."""
        from pb_shared_native_vector_inventory import shared_native_words

        tokens = self._tokens(doc, i, only_if_read=True)
        return _upright(doc[i], tokens) if len(shared_native_words(doc[i])) >= SCHEDULE_MIN_NATIVE_WORDS else tokens

    def _plans(self) -> tuple[list[dict[str, Any]], bool]:
        """The storeys with an outer wall traced, lowest first, and whether how they stand over each other is known."""
        rows, stacked = [], True
        for r in self.reports:
            env = r.get("exterior_wall_envelope") or {}
            ring = env.get("outer_ring_pdf_pts")
            stack = self.storeys.get(int(r["page_index"])) or {}
            if env.get("status") != "CANDIDATE" or not ring or len(ring) < 4:
                stacked = False
                continue
            if stack.get("building") != (self.storeys.get(int(self.reports[0]["page_index"])) or {}).get("building"):
                stacked = False                                   # two dwellings, each on its own ground
            if len(self.reports) > 1 and (stack.get("stacking_unproven") or stack.get("shift_to_lowest_pts") is None):
                stacked = False
            # a sheet that draws two floors or two buildings beside each other has an outline round each
            rings = [Polygon(q).buffer(0) for q in (ring, *(env.get("other_outer_rings_pdf_pts") or ())) if len(q) >= 4]
            owned: list[list[Mapping[str, Any]]] = [[] for _ in rings]
            for op in r["openings"]:
                b = op.get("bounds_pdf_pts")
                if b and len(b) == 4:
                    owned[min(range(len(rings)), key=lambda k: rings[k].distance(shapely_box(*b)))].append(op)
            stacked = stacked and len(rings) == 1
            for one, ops in zip(rings, owned):
                rows.append({"page_index": int(r["page_index"]), "mm_per_pt": float(r["mm_per_pt"]), "openings": ops if len(rings) > 1 else r["openings"],
                             "ring": one, "level": stack.get("level") or 0, "shift": stack.get("shift_to_lowest_pts")})
        return sorted(rows, key=lambda s: s["level"]), stacked

    def elevations(self) -> dict[tuple[int, str], dict[str, Any]]:
        if self._elevations is None:
            import fitz

            from pb_residential_pictured_elevations import is_pictured, pictured_frames
            from pb_residential_scan_redraw import read_from_a_scan
            from pb_shared_native_vector_inventory import shared_native_drawings, shared_native_words

            self._elevations = {}
            plans, stacked = self._plans()
            if self.reports:
                with fitz.open(self.source) as doc:
                    sheets = []
                    for s in self.sheets:
                        role, i = s.get("sheet_role"), int(s["page_index"])
                        inside = s.get("is_internal_elevation") or "INTERNAL" in str(s.get("title") or "").upper()
                        if inside or s.get("classification") == "floor_plan":
                            continue
                        if role not in ("elevation", "unproven") and sum(
                                "ELEVATION" in str(w[4]).upper() for w in shared_native_words(doc[i])) < 2:
                            continue                              # a sheet titled as something else can still draw the elevations
                        plan_mm = float(self.reports[0]["mm_per_pt"])
                        k = elevation_to_plan_scale(shared_native_words(doc[i]), plan_mm)      # an elevation drawn smaller or larger than the plan
                        frames = drawn_frames(shared_native_drawings(doc[i]), plan_mm * k, turn=doc[i].rotation_matrix if doc[i].rotation else None)
                        if is_pictured(doc[i]) and not read_from_a_scan(i):
                            upright = [(*b, t) for t, b in self._upright_tokens(doc, i)]
                            frames = [*frames, *pictured_frames(doc[i], plan_mm * k, upright, frames)]
                        panes = drawn_panes(shared_native_drawings(doc[i]), plan_mm * k, turn=doc[i].rotation_matrix if doc[i].rotation else None)
                        sheets.append({"page_index": i, "named": role == "elevation", "shaded": is_pictured(doc[i]) and not read_from_a_scan(i), "panes": [tuple(v * k for v in f) for f in panes],
                                       "tokens": lambda i=i, k=k: [(t, tuple(v * k for v in b)) for t, b in self._upright_tokens(doc, i)],
                                       "home": _home_of_the_sheet(doc[i], "", "ELEVATION"), "frames_scale": k,
                                       "frames": [tuple(v * k for v in f) for f in frames]})
                    homes = {int(r["page_index"]): _home_of_the_sheet(doc[int(r["page_index"])], "", "FLOOR PLAN") for r in self.reports}
                    for st in plans:
                        st["home"] = homes[st["page_index"]]
                    self._drawn = (plans, [dict(s, pictured=is_pictured(doc[s["page_index"]]) and not read_from_a_scan(s["page_index"]), k=s["frames_scale"]) for s in sheets])
                    alone = heights_storey_by_storey(plans, sheets)
                    self._elevations = heights_from_elevations(plans, sheets) if stacked else {}
                    if not stacked:
                        add_walls_read_alone(self._elevations, alone)
                    # a home drawn more than once repeats its tags, so every plan counts towards a tag being one opening's
                    words = {int(r["page_index"]): [(str(w[4]), tuple(float(v) for v in w[:4])) for w in shared_native_words(doc[int(r["page_index"])])]
                             for r in self.reports}
                    tagged = heights_by_tag([{"page_index": int(r["page_index"]), "mm_per_pt": r["mm_per_pt"], "openings": r["openings"],
                                              "home": homes[int(r["page_index"])], "tokens": words[int(r["page_index"])]} for r in self.reports], sheets)
                    for key, row in tagged.items():
                        self._elevations.setdefault(key, row)
                    every = [{"page_index": int(r["page_index"]), "mm_per_pt": r["mm_per_pt"], "openings": r["openings"],
                              "home": homes[int(r["page_index"])]} for r in self.reports]
                    for key, row in heights_along_a_wall_line(every, sheets, self._elevations).items():
                        self._elevations.setdefault(key, row)
                    if stacked:
                        add_walls_read_alone(self._elevations, alone)
        return self._elevations

    def stacked(self, page_index: int, heights: Mapping[str, float]) -> dict[str, list[dict[str, Any]]]:
        """Windows drawn over or under one the plan shows: ``{opening_id: [each further window]}``. ``heights`` are those read so far."""
        import fitz

        from pb_residential_pictured_elevations import pictured_outlines
        from pb_residential_stacked_windows import stacked_windows

        self.elevations()
        plans, sheets = self._drawn
        if not plans or not sheets:
            return {}
        if self._stacked is None:
            self._stacked = {}
            with fitz.open(self.source) as doc:
                for s in sheets:
                    if s["pictured"] and s["named"]:
                        mm = float(self.reports[0]["mm_per_pt"]) * s["k"]
                        s["frames"] = [*s["frames"], *(tuple(v * s["k"] for v in f) for f in pictured_outlines(doc[s["page_index"]], mm))]
        found = stacked_windows(plans, sheets, {(page_index, k): float(v) for k, v in heights.items() if v})
        return {oid: rows for (page, oid), rows in found.items() if page == page_index}

    def schedules(self) -> list[tuple[int, dict[str, dict[str, Any]], list[tuple[float, float]]]]:
        if self._schedules is None:
            import fitz

            from pb_residential_opening_schedule import drawn_types
            from pb_shared_native_vector_inventory import shared_native_drawings, shared_native_words

            self._schedules, self._tables = [], []
            with fitz.open(self.source) as doc:
                for s in self.sheets:
                    i = int(s["page_index"])
                    self._homes[i] = _home_of_the_sheet(doc[i], str(s.get("title") or ""))
                    titled = is_schedule_sheet(s) or (s.get("classification") != "floor_plan" and _headed_as_a_schedule(doc[i]))
                    if not titled:
                        # an untitled sheet is a schedule only when it prints a table of tagged widths and heights
                        words = shared_native_words(doc[i])
                        if not {"WIDTH", "HEIGHT"} <= {str(w[4]).strip().upper() for w in words} and sum(
                                1 for w in words if _BOTH_SIZES_RE.match(str(w[4]).strip().upper())) < 3:
                            continue
                        table = read_schedule_table(_upright(doc[i], [(str(w[4]), tuple(float(v) for v in w[:4])) for w in words]))
                        if sum(1 for e in table if e["tag"]) >= 3:
                            self._tables.append((i, table))
                        continue
                    tokens = self._tokens(doc, i)
                    table = read_schedule_table(_upright(doc[i], tokens) if len(shared_native_words(doc[i])) >= SCHEDULE_MIN_NATIVE_WORDS else tokens)
                    if len(table) >= 3:
                        self._tables.append((i, table))
                    rows, unread = read_schedule(shared_native_drawings(doc[i]), tokens)
                    if rows:
                        self._schedules.append((i, rows, unread))
                        self._types.append((i, drawn_types(rows, tokens)))
        return self._schedules

    def by_type(self) -> dict[tuple[int, str], dict[str, Any]]:
        """Heights off a schedule of types, storey by storey, for a set whose plans print no mark beside the glass."""
        if self._by_type is None:
            import fitz

            from pb_residential_type_schedule import heights_from_type_schedules

            with fitz.open(self.source) as doc:
                self._by_type = heights_from_type_schedules(doc, self.sheets, self.reports) if self.reports else {}
        return self._by_type

    def types_drawn(self, page_index: int) -> dict[str, dict[str, Any]]:
        """{tag: how it opens, schedule_page} for one plan, off the schedules that draw each window and door."""
        self.schedules()
        home = self._homes.get(page_index)
        out: dict[str, dict[str, Any]] = {}
        unsure: set[str] = set()
        for i, types in self._types:
            if home and self._homes.get(i) and home != self._homes[i]:
                continue
            for tag, said in types.items():
                held = out.setdefault(tag, {**said, "schedule_page": i + 1})
                if {k: v for k, v in held.items() if k != "schedule_page"} != said:
                    unsure.add(tag)
        return {t: v for t, v in out.items() if t not in unsure}

    def __call__(self, page_index: int, openings: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]] = ()) -> dict[str, dict[str, Any]]:
        # with no outer wall traced the side is not known, but a window is in an outside wall
        outer = [o for o in openings if o.get("wall_location") == "external" or (not o.get("wall_location") and o.get("opening_category") in _GLAZED)]
        bare = {str(o.get("opening_id")) for o in openings if not o.get("opening_height_mm")}
        if not bare:
            return {}
        self.schedules()
        tabled: dict[str, dict[str, Any]] = heights_printed_beside([o for o in openings if str(o.get("opening_id")) in bare], words, page_index=page_index)
        # a code is the size to the nearest hundred: the opening's own entry on a schedule is closer
        codes = {oid: tabled.pop(oid) for oid in list(tabled) if tabled[oid]["height_source"] == SIZE_CODE}
        # doors and windows may be listed on separate sheets: one set of entries, each keeping its own sheet
        # A schedule printed on a plan is that plan's. One titled for a home ("Unit 1 - Window Schedule") is for that home's plans only.
        plans = {int(s["page_index"]) for s in self.sheets if s.get("classification") == "floor_plan"}
        home = self._homes.get(page_index) or set()
        tables = [(i, rows) for i, rows in self._tables if (i not in plans or i == page_index)
                  and not (home and self._homes.get(i) and home != self._homes[i])]
        if any(i == page_index for i, _rows in tables):
            tables = [(i, rows) for i, rows in tables if i == page_index]
        everything = [dict(r) for _sheet, rows in tables for r in rows]
        for sheet, rows in tables:
            for oid, row in heights_from_table(openings, everything, schedule_page_index=sheet, words=words).items():
                if any(r["height_mm"] == row["height_mm"] and (not row["schedule_tag"] or r["tag"] == row["schedule_tag"]) for r in rows):
                    tabled.setdefault(oid, row)
        for oid, row in heights_from_door_note(openings, words, page_index=page_index).items():
            tabled.setdefault(oid, row)
        drawn = [(i, rows, unread) for i, rows, unread in self.schedules() if not (home and self._homes.get(i) and home != self._homes[i])]
        # an opening inside the house is settled by its own tag only
        for sheet, rows, unread in drawn:
            for (_page, oid), row in heights_from_schedule([o for o in openings if o not in outer], rows, page_index=page_index, schedule_page_index=sheet,
                                                              words=words, unread=unread).items():
                if row["height_source"] == "schedule_tag":
                    tabled.setdefault(oid, row)
        for (_page, oid), row in ((k, v) for sheet, rows, unread in drawn for k, v in heights_from_schedule(
                [o for o in openings if str(o.get("opening_id")) in codes], rows, page_index=page_index, schedule_page_index=sheet,
                words=words, unread=unread).items()):
            if row["height_source"] == "schedule_tag":
                tabled.setdefault(oid, row)
        for oid, row in codes.items():
            if not str(tabled.get(oid, {}).get("height_source") or "").endswith("_tag"):
                tabled[oid] = row
        for (page, oid), row in self.by_type().items():
            if page == page_index:
                tabled.setdefault(oid, row)
        outer_bare = {str(o.get("opening_id")) for o in outer} & bare - set(tabled)
        if not outer_bare:
            return self._named(openings, words, {oid: row for oid, row in tabled.items() if oid in bare})
        found: dict[str, dict[str, Any]] = {}
        for (page, oid), row in self.elevations().items():
            if page == page_index:
                found[oid] = row
        for sheet, rows, unread in drawn:
            for (_page, oid), row in heights_from_schedule(outer, rows, page_index=page_index, schedule_page_index=sheet,
                                                              words=words, unread=unread).items():
                if row["height_source"] == "schedule_tag" or oid not in found or abs(found[oid]["height_mm"] - row["height_mm"]) <= CODE_AGREES_MM:
                    found[oid] = row                               # a printed size beats one measured off an elevation
        return self._named(openings, words, {oid: row for oid, row in {**{k: v for k, v in found.items() if k in outer_bare}, **tabled}.items() if oid in bare})

    @staticmethod
    def _named(openings: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]], got: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """An opening read as a bare gap that carries the tag of a scheduled door is that door, and so is glass as high as a door with a door's tag."""
        glazed_doors = _glass_tagged_as_a_door([o for o in openings if o.get("opening_category") == "window"
                                                and (got.get(str(o.get("opening_id"))) or {}).get("height_mm", 0.0) >= LOWEST_DOOR_MM], words)
        got = {oid: dict(row, opening_category="sliding_door") if oid in glazed_doors else row for oid, row in got.items()}
        gaps = {str(o.get("opening_id")) for o in openings if o.get("opening_category") == "open_passage"}
        doors = {str(o.get("opening_id")) for o in openings if o.get("opening_category") in _SWINGING}
        got = {oid: row for oid, row in got.items() if oid not in doors or row["height_mm"] >= LOWEST_DOOR_MM}     # no door is that low
        return {oid: dict(row, opening_category="door") if oid in gaps and re.match(r"(?:D|ID|FD)-?\d", str(row.get("schedule_tag") or "")) else row
                for oid, row in got.items()}
