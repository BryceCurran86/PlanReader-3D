"""Opening heights read from the drawings that show them: the elevations and the window and door schedule (CL14, CL19).

Many plans print only a window's width. Its height is drawn on an elevation and, in some sets, dimensioned on a schedule.
Both are read here from the frames as drawn:

* An elevation frame belongs to a plan opening when the openings along that outside wall and the frames on the elevation
  line up as one pattern: same widths and same spacing, seen from outside. One frame alone never sets the match.
* A schedule frame belongs to the openings carrying its printed tag. Its size is the printed dimension beside it.

Nothing is assumed from a typical height. An opening that cannot be matched keeps no height and stays on the checklist.
"""
from __future__ import annotations

import re
from statistics import median
from typing import Any, Mapping, Optional, Sequence

from shapely.geometry import Point, Polygon

Box = tuple[float, float, float, float]
Token = tuple[str, Box]

WIDTH_AGREES_MM = 45.0        # drawn frame against plan opening, at plan scale
PLACE_AGREES_MM = 60.0        # position along the wall
DRIFT_MM = 200.0              # an opening an already matched wall draws slightly off its plan position
CODE_AGREES_MM = 80.0         # a frame against the hundreds printed in its size code
PRINTED_AGREES = 0.012        # a drawn size against the figure printed beside it

SCHEDULE_MIN_NATIVE_WORDS = 200   # fewer than this and the sheet is read with OCR

_SIZE_CODE_RE = re.compile(r"^[A-Z$]{1,4}(\d{2})(\d{2})(?!\d)")
_TAG_RE = re.compile(r"^(W|D|SD|SW|WD|DG|GD|FD)[- ]?(\d{1,2}[A-Z]?)$")


def drawn_frames(drawings: Sequence[Mapping[str, Any]], mm_per_pt: float, *, min_mm: float = 330.0,
                 max_w_mm: float = 6500.0, max_h_mm: float = 3200.0) -> list[Box]:
    """Upright rectangles the size of a window or door, closed by four drawn lines."""
    tol = 0.4
    flat: set[tuple[float, float, float]] = set()
    tall: set[tuple[float, float, float]] = set()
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
            for a, b in sides:
                w, h = abs(a.x - b.x), abs(a.y - b.y)
                if h < 0.15 and min_mm <= w * mm_per_pt <= max_w_mm:
                    flat.add((round(min(a.x, b.x), 1), round(max(a.x, b.x), 1), round(a.y, 1)))
                elif w < 0.15 and min_mm <= h * mm_per_pt <= max_h_mm:
                    tall.add((round(min(a.y, b.y), 1), round(max(a.y, b.y), 1), round(a.x, 1)))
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
    return sorted(out)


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
            height = (g[3] - g[1]) * mm
            code = _size_code_height(g, tokens)
            if code is not None and abs(code - height) > CODE_AGREES_MM:
                continue
            out[key] = {"height_mm": round(height, 1), "height_source": "elevation_frame", "height_page_index": sheet["page_index"],
                        "height_frame_pdf_pts": [round(v, 1) for v in g], "size_code_height_mm": code,
                        "openings_matched_on_wall": best[1]}
    return out


def _number(text: str) -> Optional[float]:
    t = text.replace(",", "").strip()
    return float(t) if re.fullmatch(r"\d{3,4}", t) else None


def read_schedule(drawings: Sequence[Mapping[str, Any]], tokens: Sequence[Token]) -> tuple[dict[str, dict[str, Any]], list[tuple[float, float]]]:
    """Tag to size for a schedule that draws each window and door with its dimensions, and the size of each frame not read."""
    tags = []
    for text, b in tokens:
        clean = re.sub(r"\(.*?\)", "", text).strip().upper()
        for part in re.split(r"\s*[/&,]\s*", clean):
            hit = _TAG_RE.match(part)
            if hit:
                tags.append((hit.group(1) + hit.group(2), b))
    if len({t for t, _b in tags}) < 3:
        return {}, []
    numbers = [(n, b) for t, b in tokens if (n := _number(t)) is not None]
    frames = drawn_frames(drawings, 1.0, min_mm=18.0, max_w_mm=400.0, max_h_mm=400.0)
    frames = [f for f in frames if not any(g != f and g[0] - 0.5 <= f[0] and g[1] - 0.5 <= f[1] and g[2] + 0.5 >= f[2]
                                           and g[3] + 0.5 >= f[3] for g in frames)]
    # the sheet's own scale: the overall width printed centrally above each frame
    ratios = []
    for f in frames:
        for n, b in numbers:
            if abs((b[0] + b[2]) / 2.0 - (f[0] + f[2]) / 2.0) <= 4.0 and 0.0 <= f[1] - b[3] <= 45.0:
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
    for tag, b in tags:
        under = [f for f in frames if f[0] - 12 <= (b[0] + min(b[2], b[0] + 20)) / 2.0 <= f[2] and 0 <= b[1] - f[3] <= 90]
        if not under:
            continue
        f = min(under, key=lambda g: b[1] - g[3])
        w, h = (f[2] - f[0]) * scale, (f[3] - f[1]) * scale

        def printed(size: float, boxes) -> Optional[float]:
            near = [n for n, _b in boxes if abs(n - size) <= max(8.0, PRINTED_AGREES * size)]
            return min(near, key=lambda n: abs(n - size)) if near else None

        beside = [(n, c) for n, c in numbers if f[0] - 45 <= (c[0] + c[2]) / 2.0 <= f[2] + 12 and f[1] - 4 <= (c[1] + c[3]) / 2.0 <= f[3] + 4]
        above = [(n, c) for n, c in numbers if f[0] - 4 <= (c[0] + c[2]) / 2.0 <= f[2] + 4 and 0 <= f[1] - c[3] <= 45]
        width, height = printed(w, above), printed(h, beside)
        if width is None or height is None:
            continue
        # a frame let into the floor is measured from the floor when that figure is printed too
        row = {"width_mm": width, "height_mm": height, "frame_pdf_pts": [round(v, 1) for v in f]}
        clear = [n for n, _c in beside if 0 < height - n <= 60]
        if clear and any(f[1] < c[1] + 6 and abs((c[1] + c[3]) / 2.0 - f[3]) <= 12 for c in floor_notes):
            row.update(frame_height_mm=height, height_mm=max(clear))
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
    unread = [((f[2] - f[0]) * scale, (f[3] - f[1]) * scale) for f in frames if tuple(round(v, 1) for v in f) not in frames_of]
    return out, unread


def heights_from_schedule(openings: Sequence[Mapping[str, Any]], schedule: Mapping[str, Mapping[str, Any]], *, page_index: int,
                          schedule_page_index: int, words: Sequence[Sequence[Any]] = (),
                          unread: Sequence[tuple[float, float]] = ()) -> dict[tuple[int, str], dict[str, Any]]:
    """Heights for openings by printed tag; without a tag, only where every unused entry of that width has one height.

    ``unread`` are the sizes of frames on the sheet whose tag or figures were not read; one of that width rules the width out.
    """
    if not schedule:
        return {}

    def fits(op, row) -> bool:
        w = op.get("geometric_width_mm") or op.get("width_mm") or op.get("takeoff_width_mm")
        return isinstance(w, (int, float)) and abs(w - row["width_mm"]) <= WIDTH_AGREES_MM

    def answer(tag, row, basis):
        return {"height_mm": row["height_mm"], "height_source": basis, "schedule_tag": tag, "height_page_index": schedule_page_index,
                "height_frame_pdf_pts": row["frame_pdf_pts"]}

    out: dict[tuple[int, str], dict[str, Any]] = {}
    used: set[str] = set()
    rest = []
    for op in openings:
        tag = re.sub(r"[- ]", "", str(op.get("label") or "").upper())
        if tag in schedule and fits(op, schedule[tag]):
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
    rest = still
    # tags listed several to a frame name single openings, so one already placed is not available again
    one_each = any(row.get("tags_on_frame", 1) >= 2 for row in schedule.values())
    for op in rest:
        left = {t: r for t, r in schedule.items() if fits(op, r) and not (one_each and t in used)}
        if any(fits(op, {"width_mm": w}) for w, _h in unread):
            continue
        if left and len({r["height_mm"] for r in left.values()}) == 1 and (one_each or len(left) == 1):
            out[(page_index, str(op.get("opening_id")))] = answer(None, next(iter(left.values())), "schedule_only_size_of_this_width")
    return out


def is_schedule_sheet(sheet: Mapping[str, Any]) -> bool:
    return (sheet.get("classification") != "floor_plan"
            and re.search(r"\b(WINDOWS?|DOORS?|GLAZING|OPENINGS?)\b", str(sheet.get("title") or "").upper()) is not None)


class OpeningHeightReader:
    """Reads the height sheets once for the whole set, and only when some opening has no printed height."""

    def __init__(self, source, reports: Sequence[Mapping[str, Any]], storeys: Mapping[int, Mapping[str, Any]], registration: Mapping[str, Any]):
        self.source, self.storeys = source, storeys
        self.reports = [r for r in reports if r.get("status") == "CANDIDATE" and r.get("openings") and r.get("mm_per_pt")]
        self.sheets = list((registration or {}).get("sheets") or ())
        self._elevations: Optional[dict[tuple[int, str], dict[str, Any]]] = None
        self._schedules: Optional[list[tuple[int, dict[str, dict[str, Any]], list[tuple[float, float]]]]] = None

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

    def _plans(self) -> list[dict[str, Any]]:
        rows = []
        for r in self.reports:
            env = r.get("exterior_wall_envelope") or {}
            ring = env.get("outer_ring_pdf_pts")
            stack = self.storeys.get(int(r["page_index"])) or {}
            if env.get("status") != "CANDIDATE" or not ring or len(ring) < 4:
                return []
            if len(self.reports) > 1 and (stack.get("stacking_unproven") or stack.get("shift_to_lowest_pts") is None):
                return []                                          # which storey a frame belongs to cannot be told
            rows.append({"page_index": int(r["page_index"]), "mm_per_pt": float(r["mm_per_pt"]), "openings": r["openings"],
                         "ring": Polygon(ring).buffer(0), "level": stack.get("level", 0), "shift": stack.get("shift_to_lowest_pts")})
        return sorted(rows, key=lambda s: s["level"])

    def elevations(self) -> dict[tuple[int, str], dict[str, Any]]:
        if self._elevations is None:
            import fitz

            from pb_shared_native_vector_inventory import shared_native_drawings

            self._elevations = {}
            plans = self._plans()
            if plans:
                with fitz.open(self.source) as doc:
                    sheets = []
                    for s in self.sheets:
                        role, i = s.get("sheet_role"), int(s["page_index"])
                        inside = s.get("is_internal_elevation") or "INTERNAL" in str(s.get("title") or "").upper()
                        if inside or role not in ("elevation", "unproven"):
                            continue
                        sheets.append({"page_index": i, "named": role == "elevation", "tokens": lambda i=i: self._tokens(doc, i, only_if_read=True),
                                       "frames": drawn_frames(shared_native_drawings(doc[i]), plans[0]["mm_per_pt"])})
                    self._elevations = heights_from_elevations(plans, sheets)
        return self._elevations

    def schedules(self) -> list[tuple[int, dict[str, dict[str, Any]], list[tuple[float, float]]]]:
        if self._schedules is None:
            import fitz

            from pb_shared_native_vector_inventory import shared_native_drawings

            self._schedules = []
            with fitz.open(self.source) as doc:
                for s in self.sheets:
                    if not is_schedule_sheet(s):
                        continue
                    i = int(s["page_index"])
                    rows, unread = read_schedule(shared_native_drawings(doc[i]), self._tokens(doc, i))
                    if rows:
                        self._schedules.append((i, rows, unread))
        return self._schedules

    def __call__(self, page_index: int, openings: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]] = ()) -> dict[str, dict[str, Any]]:
        outer = [o for o in openings if o.get("wall_location") == "external"]
        bare = {str(o.get("opening_id")) for o in outer if not o.get("opening_height_mm")}
        if not bare:
            return {}
        found: dict[str, dict[str, Any]] = {}
        for (page, oid), row in self.elevations().items():
            if page == page_index:
                found[oid] = row
        for sheet, rows, unread in self.schedules():
            for (_page, oid), row in heights_from_schedule(outer, rows, page_index=page_index, schedule_page_index=sheet,
                                                              words=words, unread=unread).items():
                if row["height_source"] == "schedule_tag" or oid not in found:
                    found[oid] = row                               # a printed size beats one measured off an elevation
        return {oid: row for oid, row in found.items() if oid in bare}
