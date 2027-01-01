"""Sliding robe doors and stacker doors drawn as panels that pass one another (CL18).

Plans draw these as two or more thin closed panels of one length, each beside the next and overlapping it a little, running
from one side of the opening to the other. Panels alone do not say what they are: a sliding window is drawn much the same.
The name comes from what is printed beside them: a robe, a door tag, or the word itself. Panels with no such word are
returned apart, for the estimator to settle.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
import math
import re
from typing import Any, Mapping, Optional, Sequence

PANEL_THICK_MM = (15.0, 60.0)
PANEL_LONG_MM = (350.0, 2600.0)
LAP_MM = (8.0, 320.0)                 # how far one panel passes the next
FRAME_BETWEEN_MM = 110.0              # glass drawn inside a frame: the next glass starts past the two frames, one step to the side
SAME_LENGTH = 0.15
SIDE_BY_SIDE_MM = 30.0
END_TO_JAMB_MM = 90.0
JAMB_MM = (55.0, 400.0)
GLASS_LONG_MM = 700.0
ROBE_REACH_MM = 1000.0
TAG_REACH_MM = 900.0
WORD_REACH_MM = 1700.0                # a note on a leader line stands further off

_ROBE_RE = re.compile(r"^(W[./]?)?ROBES?$|^B\.?I\.?R\.?(/S|S)?$|^RSD$|^LINEN$")
_STACKER_RE = re.compile(r"^STACK(ER|ING)?S?$|^SSD$")
_SLIDING_RE = re.compile(r"^SLD$|^SLIDER$|^SLIDING$")
_DOOR_TAG_RE = re.compile(r"^D[RT]?\s*-?\s*\d{1,3}[A-Z]?$")
_BAY_RE = re.compile(r"^([A-Z]{0,2}\d{0,2}[.\-]?)(\d{2,3})$")
BAY_WIDE_MM = (2200.0, 3300.0)
TREAD_MM = (200.0, 360.0)             # from one tread's line to the next
FEWEST_TREADS = 4
_WINDOW_TAG_RE = re.compile(r"^W\s*-?\s*\d{1,3}[A-Z]?$|^SGW$|^SW\d*$")


def _join(spans, gap: float):
    out: list[list[float]] = []
    for lo, hi in sorted(spans):
        if out and lo <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], hi)
        else:
            out.append([lo, hi])
    return out


def _panels(segs, mm: float):
    """Closed thin boxes: (axis, level, level, start, end). ``segs`` are (axis, level, lo, hi)."""
    tol = 0.35
    out = []
    for axis in (0, 1):
        levels: list[list] = []
        for ax, level, lo, hi in sorted(segs, key=lambda s: s[1]):
            if ax != axis:
                continue
            if levels and level - levels[-1][0] <= 0.12:
                levels[-1][1].append((lo, hi))
            else:
                levels.append([level, [(lo, hi)]])
        sides = [(level, [s for s in _join(spans, 0.2) if (s[1] - s[0]) * mm >= PANEL_LONG_MM[0]]) for level, spans in levels]
        sides = [s for s in sides if s[1]]
        caps = sorted((level, lo, hi) for ax, level, lo, hi in segs if ax != axis)
        cap_levels = [c[0] for c in caps]
        for i, (l1, s1) in enumerate(sides):
            for l2, s2 in sides[i + 1:]:
                if (l2 - l1) * mm > PANEL_THICK_MM[1]:
                    break
                if (l2 - l1) * mm < PANEL_THICK_MM[0]:
                    continue
                for a0, a1 in s1:
                    for b0, b1 in s2:
                        lo, hi = max(a0, b0), min(a1, b1)
                        if (hi - lo) * mm < PANEL_LONG_MM[0]:
                            continue
                        ends = sorted({round(k, 2) for k, c0, c1 in caps[bisect_left(cap_levels, lo - tol):bisect_right(cap_levels, hi + tol)]
                                       if c0 <= l1 + tol and c1 >= l2 - tol})
                        # the next panel's own end line can cross this one, so a panel may run over a line or two
                        pairs = [(p, q) for n, p in enumerate(ends) for q in ends[n + 1:n + 4]] if len(ends) <= 12 else zip(ends, ends[1:])
                        for p, q in pairs:
                            if PANEL_LONG_MM[0] <= (q - p) * mm <= PANEL_LONG_MM[1]:
                                out.append((axis, l1, l2, p, q))
    return out


def _runs(panels, mm: float):
    """Longest chains of equal panels, each beside the next and lapping past it."""
    def follows(a, b) -> bool:
        long_a, long_b = a[4] - a[3], b[4] - b[3]
        beside = max(b[1] - a[2], a[1] - b[2])             # between the two, negative when they lie over each other
        return (a[0] == b[0] and abs(long_a - long_b) <= SAME_LENGTH * max(long_a, long_b)
                and (LAP_MM[0] <= (a[4] - b[3]) * mm <= min(LAP_MM[1], 0.4 * long_a * mm)
                     or long_a * mm >= GLASS_LONG_MM and 0.0 <= (b[3] - a[4]) * mm <= FRAME_BETWEEN_MM)
                and -0.3 <= beside and beside * mm <= SIDE_BY_SIDE_MM)

    panels = sorted(set(panels), key=lambda r: (r[0], r[3]))
    chains = []
    best: dict[int, list] = {}
    for i in range(len(panels) - 1, -1, -1):
        tails = [best[j] for j in range(i + 1, len(panels)) if follows(panels[i], panels[j])]
        best[i] = [panels[i], *(max(tails, key=len) if tails else [])]
        chains.append(best[i])
    chains = [c for c in chains if len(c) >= 2]
    out: list = []
    for c in sorted(chains, key=lambda c: (-len(c), c[0][3] - c[-1][4])):
        if not any(set(c) & set(k) or _meet(_box(c), _box(k)) for k in out):
            out.append(c)
    return out


def _box(chain):
    axis = chain[0][0]
    lo, hi = chain[0][3], chain[-1][4]
    b0, b1 = min(p[1] for p in chain), max(p[2] for p in chain)
    return (lo, b0, hi, b1) if axis == 0 else (b0, lo, b1, hi)


def _meet(a, b) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > 0.1 and min(a[3], b[3]) - max(a[1], b[1]) > 0.1


def _beside_a_flight(segs, axis: int, p: float, q: float, b0: float, b1: float, mm: float) -> bool:
    """Whether the treads of a stair run up to these lines: they are the handrail between two flights."""
    for face, out in ((b0, -1.0), (b1, 1.0)):
        at = sorted({round(k, 1) for ax, k, c0, c1 in segs if ax != axis and p - 0.5 <= k <= q + 0.5 and (c1 - c0) * mm >= 600.0
                     and abs((c1 if out < 0 else c0) - face) * mm <= 150.0})
        run = 1
        for a, b in zip(at, at[1:]):
            run = run + 1 if TREAD_MM[0] <= (b - a) * mm <= TREAD_MM[1] else 1
            if run >= FEWEST_TREADS:
                return True
    return False


def _between_parking_bays(words, axis: int, p: float, q: float, off: float, mm: float) -> bool:
    """Whether two bays numbered one after the other lie each side of the line."""
    sides: dict[bool, list] = {True: [], False: []}
    for w in words or ():
        m = _BAY_RE.match(str(w[4]).strip().upper())
        c = ((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)
        if m and p <= c[axis] <= q and abs(c[1 - axis] - off) * mm <= BAY_WIDE_MM[1]:
            sides[c[1 - axis] < off].append((m.group(1), int(m.group(2)), c))
    return any(a[0] == b[0] and abs(a[1] - b[1]) == 1 and abs(a[2][axis] - b[2][axis]) * mm <= 300.0
               and BAY_WIDE_MM[0] <= abs(a[2][1 - axis] - b[2][1 - axis]) * mm <= BAY_WIDE_MM[1] for a in sides[True] for b in sides[False])


def sliding_panel_runs(segs, *, mm_per_pt: float, words: Sequence[Sequence[Any]] = ()) -> dict[str, list[dict[str, Any]]]:
    """``named`` rows ready to be openings, and ``unnamed`` ones with what was drawn but nothing printed to say what it is."""
    from pb_residential_sized_openings import size_codes

    named: list[dict[str, Any]] = []
    unnamed: list[dict[str, Any]] = []
    if not mm_per_pt or mm_per_pt <= 0:
        return {"named": named, "unnamed": unnamed}
    mm = mm_per_pt
    for chain in _runs(_panels(segs, mm), mm):
        axis = chain[0][0]
        lo, hi = chain[0][3], chain[-1][4]
        b0, b1 = min(p[1] for p in chain), max(p[2] for p in chain)
        thick = b1 - b0

        def jamb(at: float, out: float):
            """The line across the wall the last panel closes on: the nearest one reaching beyond the panels' own band."""
            near = [(abs(k - at), k, c0, c1) for ax, k, c0, c1 in segs if ax != axis and -0.3 <= (k - at) * out <= END_TO_JAMB_MM / mm
                    and (c1 - c0) * mm >= JAMB_MM[0] and min(c1, b1) - max(c0, b0) >= 0.7 * thick]
            past = [n for n in near if n[2] < b0 - 0.3 or n[3] > b1 + 0.3]
            return min(past) if past else max(near) if near else None          # the frame's own end line is not the wall

        left, right = jamb(lo, -1.0), jamb(hi, 1.0)
        if left is None or right is None:
            continue
        p, q = left[1], right[1]
        spans = [(j[2], j[3]) for j in (left, right) if (j[3] - j[2]) * mm <= JAMB_MM[1]]
        w0, w1 = (min(spans, key=lambda s: s[1] - s[0]) if spans else (b0, b1))
        w0, w1 = min(w0, b0), max(w1, b1)
        box = (p, w0, q, w1) if axis == 0 else (w0, p, w1, q)

        def printed(pattern, reach: float, inside: bool = False):
            hits = []
            for w in words or ():
                text = str(w[4]).strip().strip(".,()").upper()
                if not pattern.match(text):
                    continue
                c = ((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)
                along, off = c[axis], c[1 - axis]
                side = max(b0 - off, off - b1, 0.0) * mm
                past = max(p - along, along - q, 0.0) * mm
                if side <= reach and past <= (0.0 if inside else reach / 3.0):
                    hits.append((side + past, text, off, past))
            return min(hits) if hits else None

        robe = printed(_ROBE_RE, ROBE_REACH_MM, inside=True)
        tag, window = printed(_DOOR_TAG_RE, TAG_REACH_MM), printed(_WINDOW_TAG_RE, TAG_REACH_MM)
        stacker = printed(_STACKER_RE, WORD_REACH_MM)
        sliding = printed(_SLIDING_RE, TAG_REACH_MM)
        row = {
            "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
            "gap_width_mm": round((q - p) * mm, 1), "wall_thickness_mm": round((w1 - w0) * mm, 1),
            "glazing_line_count": 0, "inner_line_intervals_pdf_pts": [], "gap_kind": "sliding_panels",
            "panel_count": len(chain), "label": tag[1] if tag else None, "tag_bound": tag is not None,
            "evidence_basis": "lapping_panels_between_jambs",
        }
        if robe:
            named.append(dict(row, opening_category="robe_slider", named_by=robe[1]))
        elif window and (tag is None or window[0] < tag[0]):
            continue                                        # a sliding window; the window readers own it
        elif window and window[3] == tag[3] == 0.0 and abs(window[2] - tag[2]) * mm <= 100.0:
            continue                                        # a door and a window named side by side along it: a length of wall, not one slider
        elif stacker or tag or sliding:
            named.append(dict(row, opening_category="stacker" if len(chain) >= 3 or stacker else "sliding_door",
                              named_by=(stacker or tag or sliding)[1]))
        elif size := next(((w, h, n) for w, h, n, a, along, off in slashed_sizes(words) if a == axis and p <= along <= q
                           and max(b0 - off, off - b1, 0.0) * mm <= TAG_REACH_MM and abs(w - (q - p) * mm) <= 0.03 * w), None):
            wide, high, name = size
            slides = _SLASHED_CODE_RE.match(name).group(1)
            named.append(dict(row, label=f"{name} {int(high / 100):02d}/{int(wide / 100):02d}", tag_bound=True, named_by=name,
                              height_mm=high, width_mm=wide, printed_width_mm=wide, evidence_basis="panels_as_wide_as_the_size_printed_beside_them",
                              opening_category="window" if not slides else "stacker" if len(chain) >= 3 else "sliding_door"))
        elif code := next((c for c in size_codes(words or ()) if c["category"] != "garage_door" and c["axis"] == axis and p <= c["at"][axis] <= q
                           and max(b0 - c["at"][1 - axis], c["at"][1 - axis] - b1, 0.0) * mm <= TAG_REACH_MM and abs(c["width_mm"] - (q - p) * mm) <= 0.03 * c["width_mm"]), None):
            # panels that pass one another and stand as high as a door are a door, whatever letter its size starts with
            door = code["category"] == "sliding_door" or code["height_mm"] >= DOOR_HIGH_MM
            named.append(dict(row, label=code["label"], tag_bound=True, named_by=code["label"], height_mm=code["height_mm"], width_mm=code["width_mm"],
                              printed_width_mm=code["width_mm"], evidence_basis="panels_as_wide_as_the_size_printed_beside_them",
                              opening_category="window" if not door else "stacker" if len(chain) >= 3 else "sliding_door"))
        elif _beside_a_flight(segs, axis, p, q, b0, b1, mm) or _between_parking_bays(words, axis, p, q, (b0 + b1) / 2, mm):
            continue
        else:
            unnamed.append(row)
    return {"named": named, "unnamed": unnamed}


DOOR_HIGH_MM = 2000.0
LEAF_STEP_MM = (10.0, 100.0)          # one leaf's line beside the next
LEAF_TO_WALL_MM = 400.0             # the leaves may be drawn standing a little open
LEAF_LAP_SHARE = 0.4


THIN_WALL_MM = 120.0              # an inside wall; an outside window sits in a thicker one
ROBE_BESIDE_MM = 700.0            # a robe's depth: its name stands within it


def robe_beside(bounds, words: Sequence[Sequence[Any]], *, mm_per_pt: float) -> Optional[str]:
    """The robe name printed in the shallow space along a gap in a thin wall, or None."""
    x0, y0, x1, y1 = (float(v) for v in bounds)
    level = x1 - x0 >= y1 - y0
    if min(x1 - x0, y1 - y0) * mm_per_pt > THIN_WALL_MM:
        return None
    for w in words or ():
        x, y = (w[0] + w[2]) / 2.0, (w[1] + w[3]) / 2.0
        along, off = (x0 <= x <= x1, max(y0 - y, y - y1)) if level else (y0 <= y <= y1, max(x0 - x, x - x1))
        if along and 0 < off * mm_per_pt <= ROBE_BESIDE_MM and _ROBE_RE.match(str(w[4]).strip().strip(".,()").upper()):
            return str(w[4])
    return None


def pair_of_leaves_printed(bounds, words: Sequence[Sequence[Any]], *, mm_per_pt: float) -> Optional[float]:
    """The width of both leaves together where "2 x 720" is printed at a gap about that wide: a pair of hung doors."""
    x0, y0, x1, y1 = (float(v) for v in bounds)
    wide, reach = max(x1 - x0, y1 - y0) * mm_per_pt, 400.0 / mm_per_pt
    near = sorted((w for w in words or () if x0 - reach <= (w[0] + w[2]) / 2 <= x1 + reach and y0 - reach <= (w[1] + w[3]) / 2 <= y1 + reach),
                  key=lambda w: (round(float(w[1])), float(w[0])))
    for size in near:
        m = re.fullmatch(r"(?:2[X\u00d7])?(\d{3})", str(size[4]).strip().upper())
        if not m or not -30.0 <= wide - 2 * float(m.group(1)) <= 120.0:
            continue
        tall = min(size[3] - size[1], size[2] - size[0])
        beside = {str(w[4]).strip().upper() for w in near if w is not size and math.hypot((w[0] + w[2] - size[0] - size[2]) / 2, (w[1] + w[3] - size[1] - size[3]) / 2) <= 4.0 * tall}
        if size[4].strip().upper().startswith("2X") or beside & {"2X", "2\u00d7"} or "2" in beside and beside & {"X", "\u00d7"}:
            return 2 * float(m.group(1))
    return None


def leaves_between_solid_walls(segs, walls, *, mm_per_pt: float, words: Sequence[Sequence[Any]] = ()) -> list[dict[str, Any]]:
    """Sliding doors drawn with one line a leaf, each lapping the next, from the end of one solid painted wall to the end of another."""
    from shapely.geometry import box as shapely_box
    from shapely.ops import unary_union

    if not mm_per_pt or mm_per_pt <= 0 or not walls:
        return []
    mm, rows = mm_per_pt, []
    solid = unary_union(list(walls))
    for axis in (0, 1):
        lines = sorted({(round(lo, 2), round(hi, 2), round(level, 2)) for ax, level, lo, hi in segs if ax == axis})
        leaves = [s for s in lines if PANEL_LONG_MM[0] <= (s[1] - s[0]) * mm <= PANEL_LONG_MM[1]]

        def follows(a, b) -> bool:
            long_a, long_b = a[1] - a[0], b[1] - b[0]
            return (abs(long_a - long_b) <= 0.05 * max(long_a, long_b) and LAP_MM[0] <= (a[1] - b[0]) * mm <= LEAF_LAP_SHARE * long_a * mm
                    and LEAF_STEP_MM[0] <= abs(a[2] - b[2]) * mm <= LEAF_STEP_MM[1])

        def wall_end(at: float, out: float, level: float):
            """The span across the wall that stands at a leaf's end, or None."""
            reach, deep = LEAF_TO_WALL_MM / mm, JAMB_MM[1] / mm
            a, b = sorted((at, at + out * reach))
            strip = (a, level - deep, b, level + deep) if axis == 0 else (level - deep, a, level + deep, b)
            for g in getattr(solid.intersection(shapely_box(*strip)), "geoms", None) or [solid.intersection(shapely_box(*strip))]:
                if g.is_empty or g.geom_type != "Polygon":
                    continue
                b0, b1 = (g.bounds[1], g.bounds[3]) if axis == 0 else (g.bounds[0], g.bounds[2])
                if b0 - 0.5 <= level <= b1 + 0.5 and JAMB_MM[0] <= (b1 - b0) * mm <= JAMB_MM[1]:
                    face = (g.bounds[0] if out > 0 else g.bounds[2]) if axis == 0 else (g.bounds[1] if out > 0 else g.bounds[3])
                    return face, b0, b1
            return None

        for first in leaves:
            start = wall_end(first[0], -1.0, first[2])
            if start is None:
                continue
            chain = [first]
            while len(chain) < 7 and (nxt := [s for s in leaves if follows(chain[-1], s)]):
                chain.append(min(nxt, key=lambda s: abs(s[2] - chain[-1][2])))
            while len(chain) >= 2:
                end = wall_end(chain[-1][1], 1.0, chain[-1][2])
                if end is not None and min(start[2], end[2]) - max(start[1], end[1]) >= JAMB_MM[0] / mm:
                    break
                chain.pop()
            else:
                continue
            p, q, w0, w1 = start[0], end[0], max(start[1], end[1]), min(start[2], end[2])
            if any(not w0 - 0.5 <= s[2] <= w1 + 0.5 for s in chain):
                continue
            # glass drawn right across, twice, is a window
            if sum(1 for lo, hi, level in lines if w0 + 0.5 < level < w1 - 0.5 and lo <= p + 1.0 and hi >= q - 1.0) >= 2:
                continue
            box = (p, w0, q, w1) if axis == 0 else (w0, p, w1, q)
            robe = any(_ROBE_RE.match(str(w[4]).strip().strip(".,()").upper()) and p <= (w[axis] + w[axis + 2]) / 2 <= q
                       and max(w0 - (w[1 - axis] + w[3 - axis]) / 2, (w[1 - axis] + w[3 - axis]) / 2 - w1, 0.0) * mm <= ROBE_REACH_MM for w in words or ())
            rows.append({"axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
                         "gap_width_mm": round((q - p) * mm, 1), "wall_thickness_mm": round((w1 - w0) * mm, 1), "glazing_line_count": 0,
                         "inner_line_intervals_pdf_pts": [], "gap_kind": "sliding_panels", "panel_count": len(chain), "label": None, "tag_bound": False,
                         "opening_category": "robe_slider" if robe else "sliding_door", "evidence_basis": "single_line_leaves_lapping_between_solid_walls"})
    out: list[dict[str, Any]] = []
    for r in sorted(rows, key=lambda r: -r["panel_count"]):
        if not any(_meet(r["bounds_pdf_pts"], k["bounds_pdf_pts"]) for k in out):
            out.append(r)
    return out


_SIZE_CODE_RE = re.compile(r"^(\d{2})(\d{2})$")
_SLIDER_CODE_RE = re.compile(r"^(SGD|SSD|ASSD|ASD|STK|STACKER)$")
_SLASHED_SIZE_RE = re.compile(r"^(\d{2})/(\d{2})$")                 # "AW 20/18": 2,000 high, 1,800 wide
_SLASHED_CODE_RE = re.compile(r"^(?:(SGD|SSD|ASSD|ASD|SD|STK|STACKER)|AW|SW|FW|DH|LV|CW)$")
PRINTED_SIZE_SHARE = (0.93, 1.03)     # the frame as drawn against the printed width
MIN_FRAME_LINES = 3
JAMB_DEEP_MM = (40.0, 350.0)
MIN_GLASS_SHARE = 0.25


def slashed_sizes(words):
    """(wide mm, high mm, name, axis, along, off) of each size printed "AW 20/18", the name and the size in one line."""
    for w in words or ():
        m = _SLASHED_SIZE_RE.match(str(w[4]).strip())
        if not m:
            continue
        axis = 1 if float(w[3]) - float(w[1]) > float(w[2]) - float(w[0]) else 0
        tall = float(w[2 + 1 - axis]) - float(w[1 - axis])
        at = ((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)
        names = [str(v[4]).strip().upper() for v in words if _SLASHED_CODE_RE.match(str(v[4]).strip().upper())
                 and abs((float(v[1 - axis]) + float(v[3 - axis])) / 2 - at[1 - axis]) <= 0.5 * tall
                 and abs((float(v[axis]) + float(v[2 + axis])) / 2 - at[axis]) <= 6.0 * tall]
        if names:
            yield int(m.group(2)) * 100.0, int(m.group(1)) * 100.0, names[0], axis, at[axis], at[1 - axis]


def window_of_printed_size_between_jambs(drawings, words, *, mm_per_pt: float, taken=()) -> list[dict[str, Any]]:
    """Windows known by "AW 10/06" beside a wall and a frame of that very width drawn between two lines across the wall.

    A small window is often drawn in lighter ink than the wall, and brickwork runs up to it with no wall line to break,
    so there is no gap to find. The printed width says which pair of lines across the wall is its own.
    """
    if not mm_per_pt or mm_per_pt <= 0:
        return []
    mm, lines = mm_per_pt, []
    named = [s for s in slashed_sizes(words) if not _SLASHED_CODE_RE.match(s[2]).group(1) and s[0] >= 400.0]
    if not named:
        return []
    for d in drawings:
        if d.get("color") is None or min(float(c) for c in d["color"]) > 0.85:
            continue
        for item in d.get("items") or ():
            if item[0] == "l":
                (x0, y0), (x1, y1) = ((float(p[0]), float(p[1])) for p in item[1:3])
                if abs(y1 - y0) <= 0.2:
                    lines.append((0, (y0 + y1) / 2, min(x0, x1), max(x0, x1)))
                elif abs(x1 - x0) <= 0.2:
                    lines.append((1, (x0 + x1) / 2, min(y0, y1), max(y0, y1)))
    out: list[dict[str, Any]] = []
    for wide, high, name, axis, along, off in named:
        near = [s for s in lines if s[0] == axis and abs(s[1] - off) * mm <= TAG_REACH_MM and s[2] <= along + 300.0 / mm and s[3] >= along - 300.0 / mm]
        cross = [s for s in lines if s[0] != axis and abs(s[1] - along) * mm <= wide and s[2] - off <= TAG_REACH_MM / mm and off - s[3] <= TAG_REACH_MM / mm]
        fits = []
        for a in cross:
            for b in cross:
                if not (a[1] < along < b[1] and abs((b[1] - a[1]) * mm - wide) <= 15.0):
                    continue
                m, n = max(a[2], b[2]), min(a[3], b[3])
                if not JAMB_DEEP_MM[0] <= (n - m) * mm <= JAMB_DEEP_MM[1]:
                    continue
                # panes and sills start and stop at its own two ends
                own = {round(s[1], 1) for s in near if m - 40.0 / mm <= s[1] <= n + 40.0 / mm and 0.85 * wide <= (s[3] - s[2]) * mm <= wide + 15.0
                       and s[2] >= a[1] - 0.3 and s[3] <= b[1] + 0.3}
                if len(own) >= MIN_FRAME_LINES:
                    fits.append((len(own), a[1], b[1], min(m, *own), max(n, *own)))
        if not fits:
            continue
        _count, lo, hi, m, n = max(fits)
        box = (lo, m, hi, n) if axis == 0 else (m, lo, n, hi)
        if any(_meet(box, b) for b in [*taken, *(o["bounds_pdf_pts"] for o in out)]):
            continue
        label = f"{round(high / 100):02d}/{round(wide / 100):02d}"
        out.append({
            "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
            "gap_width_mm": round((hi - lo) * mm, 1), "wall_thickness_mm": round((n - m) * mm, 1), "glazing_line_count": _count,
            "inner_line_intervals_pdf_pts": [], "gap_kind": "printed_size_frame", "panel_count": 0, "label": f"{label} {name}", "tag_bound": True,
            "opening_category": "window", "named_by": label, "height_mm": high, "width_mm": wide, "printed_width_mm": wide,
            "evidence_basis": "drawn_frame_as_long_as_its_printed_size",
        })
    return out


def sliders_of_printed_size(drawings, words, *, mm_per_pt: float) -> list[dict[str, Any]]:
    """Sliding doors, and windows, proved by their printed size: "2430 SGD" or "SD 24/30" beside a drawn frame 3000 mm long with glass in it.

    A door that meets another at a corner has no wall at that end, so a gap between two jambs is never found for it. The size printed
    beside it says how long its frame is, and only a frame of that length, holding at least two panels, is taken.
    """
    if not mm_per_pt or mm_per_pt <= 0:
        return []
    mm = mm_per_pt
    lines: list[tuple[int, float, float, float]] = []
    for d in drawings:
        if d.get("color") is None or min(float(c) for c in d["color"]) > 0.6:
            continue
        for item in d.get("items") or ():
            if item[0] != "l":
                continue
            (x0, y0), (x1, y1) = ((float(p[0]), float(p[1])) for p in item[1:3])
            if abs(y1 - y0) <= 0.2:
                lines.append((0, (y0 + y1) / 2, min(x0, x1), max(x0, x1)))
            elif abs(x1 - x0) <= 0.2:
                lines.append((1, (x0 + x1) / 2, min(y0, y1), max(y0, y1)))
    out = []
    for code in words or ():
        text = str(code[4]).strip()
        slashed = _SLASHED_SIZE_RE.match(text)
        size, code_re = (slashed, _SLASHED_CODE_RE) if slashed else (_SIZE_CODE_RE.match(text), _SLIDER_CODE_RE)
        if not size:
            continue
        cx, cy = (float(code[0]) + float(code[2])) / 2, (float(code[1]) + float(code[3])) / 2
        upright = float(code[3]) - float(code[1]) > float(code[2]) - float(code[0])
        axis = 1 if upright else 0                                      # the size is written along the door
        tall = min(float(code[2]) - float(code[0]), float(code[3]) - float(code[1]))
        along, off = ((cy, cx) if axis else (cx, cy))
        names = [w for w in words if code_re.match(str(w[4]).strip().upper())
                 and abs((float(w[1 - axis]) + float(w[3 - axis])) / 2 - off) <= 0.5 * tall
                 and abs((float(w[axis]) + float(w[2 + axis])) / 2 - along) <= 6.0 * tall]
        wide = int(size.group(2)) * 100.0
        name = str(names[0][4]).strip().upper() if names else ""
        window = bool(slashed and names and not _SLASHED_CODE_RE.match(name).group(1))
        if not names or wide < (400.0 if window else 1200.0):
            continue
        full = []
        about = [s for s in lines if s[0] == axis and abs(s[1] - off) <= TAG_REACH_MM / mm + 1.0]      # a level is within 0.05 of its line
        for level in sorted({round(s[1], 1) for s in about if abs(s[1] - off) * mm <= TAG_REACH_MM}):
            drawn = [(s[2], s[3]) for s in about if abs(s[1] - level) <= 0.12]
            for lo, hi in {*drawn, *map(tuple, _join(drawn, 0.5))}:          # alone, or joined: a wall line can carry on from it
                if PRINTED_SIZE_SHARE[0] * wide <= (hi - lo) * mm <= PRINTED_SIZE_SHARE[1] * wide and lo <= along <= hi:
                    full.append((level, lo, hi))
        bands = []
        for f in full:
            band = [g for g in full if 0 <= g[0] - f[0] <= 150.0 / mm and abs(g[1] - f[1]) * mm <= 300.0 and abs(g[2] - f[2]) * mm <= 300.0]
            if len({round(g[0], 1) for g in band}) >= MIN_FRAME_LINES:
                bands.append(band)
        if not bands:
            continue
        band = max(bands, key=len)
        b0, b1, lo, hi = band[0][0], max(g[0] for g in band), min(g[1] for g in band), max(g[2] for g in band)
        glass: list[list[float]] = []
        in_band = [s for s in lines if s[0] == axis and b0 - 0.3 <= s[1] <= b1 + 0.3]
        for s in sorted(in_band, key=lambda s: s[2]):
            long = (s[3] - s[2]) * mm
            if s[0] == axis and b0 - 0.3 <= s[1] <= b1 + 0.3 and MIN_GLASS_SHARE * wide <= long < 0.8 * wide and lo - 0.5 <= s[2] and s[3] <= hi + 0.5:
                if not glass or s[2] >= glass[-1][1] - LAP_MM[1] / mm:
                    glass.append([s[2], s[3]])
        if not window and (len(glass) < 2 or sum(b - a for a, b in glass) * mm < 0.75 * wide):
            continue
        box = (lo, b0, hi, b1) if axis == 0 else (b0, lo, b1, hi)
        side = "horizontal" if axis == 0 else "vertical"
        if any(o["axis"] == side and _meet(box, o["bounds_pdf_pts"]) for o in out):            # two that meet at a corner are two doors
            continue
        out.append({
            "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
            "gap_width_mm": round((hi - lo) * mm, 1), "wall_thickness_mm": round((b1 - b0) * mm, 1), "glazing_line_count": 0,
            "inner_line_intervals_pdf_pts": [], "gap_kind": "printed_size_frame", "panel_count": len(glass),
            "label": f"{size.group(0)} {name}", "tag_bound": True,
            "opening_category": "window" if window else "stacker" if len(glass) >= 3 else "sliding_door", "named_by": size.group(0),
            "height_mm": int(size.group(1)) * 100.0, "width_mm": wide, "printed_width_mm": wide,
            "evidence_basis": "drawn_frame_as_long_as_its_printed_size",
        })
    return out


def name_sliders_by_their_size(openings, words, *, mm_per_pt: float) -> None:
    """An opening read as a bare gap or as glass, with "2421 STK" beside it and that wide, is that sliding door."""
    for code in words or ():
        size = _SIZE_CODE_RE.match(str(code[4]).strip())
        if not size or (wide := int(size.group(2)) * 100.0) < 1200.0:
            continue
        at = ((float(code[0]) + float(code[2])) / 2, (float(code[1]) + float(code[3])) / 2)
        axis = 1 if float(code[3]) - float(code[1]) > float(code[2]) - float(code[0]) else 0
        tall = min(float(code[2]) - float(code[0]), float(code[3]) - float(code[1]))
        names = [str(w[4]).strip().upper() for w in words if _SLIDER_CODE_RE.match(str(w[4]).strip().upper())
                 and abs((float(w[1 - axis]) + float(w[3 - axis])) / 2 - at[1 - axis]) <= 0.5 * tall
                 and abs((float(w[axis]) + float(w[2 + axis])) / 2 - at[axis]) <= 6.0 * tall]
        if not names:
            continue
        near = []
        for o in openings:
            b = o["bounds_pdf_pts"]
            k = 0 if b[2] - b[0] >= b[3] - b[1] else 1
            off = max(b[1 - k] - at[1 - k], at[1 - k] - b[3 - k], 0.0) * mm_per_pt
            if k == axis and b[k] <= at[k] <= b[k + 2] and off <= TAG_REACH_MM and -40.0 <= (b[k + 2] - b[k]) * mm_per_pt - wide <= 120.0:
                near.append((off, id(o), o))
        if not near or (found := min(near)[2]).get("label") or found["opening_category"] not in ("window", "open_passage", "sliding_door"):
            continue
        label = f"{size.group(0)} {names[0]}"
        found.update(opening_category="stacker" if names[0].startswith("STK") or names[0] == "STACKER" else "sliding_door", label=label, tag_bound=True,
                     named_by=label, height_mm=int(size.group(1)) * 100.0, width_mm=wide, printed_width_mm=wide,
                     evidence_basis="gap_as_wide_as_the_slider_size_printed_beside_it")


_WIDTH_RE = re.compile(r"^(\d{3,4})$")
_SQUARE_SET_RE = re.compile(r"^(SET|SQ|S/S|SQUARE)$")
_CAVITY_RE = re.compile(r"^(CSD|CSLD)$")
_WINDOW_CODE_RE = re.compile(r"^(FW|SW|AW|DH|LW)$")
WIDTH_SHARE = (0.96, 1.04)
DASH_GAP_MM = 170.0
LINTEL_FACES_MM = (30.0, 180.0)
LEAF_OUT_MM = 260.0                   # how far a cavity door may stand out of its pocket as drawn


def _black_lines(drawings, darkest: float = 0.45) -> list[tuple[int, float, float, float]]:
    out = []
    for d in drawings:
        if d.get("color") is None or max(float(c) for c in d["color"]) > darkest:
            continue
        for item in d.get("items") or ():
            if item[0] != "l":
                continue
            (x0, y0), (x1, y1) = ((float(p[0]), float(p[1])) for p in item[1:3])
            if abs(y1 - y0) <= 0.2:
                out.append((0, (y0 + y1) / 2, min(x0, x1), max(x0, x1)))
            elif abs(x1 - x0) <= 0.2:
                out.append((1, (x0 + x1) / 2, min(y0, y1), max(y0, y1)))
    return out


def _widths_printed_with(words, name_re, size_re=_WIDTH_RE, unit_mm: float = 1.0):
    """(width mm, axis, along, off, label) for each printed width with that name beside it on the same line of text."""
    for w in words or ():
        size = size_re.match(str(w[4]).strip())
        if not size or not 450.0 <= float(size.groups()[-1]) * unit_mm <= 4000.0:
            continue
        upright = float(w[3]) - float(w[1]) > float(w[2]) - float(w[0])
        axis = 1 if upright else 0
        tall = min(float(w[2]) - float(w[0]), float(w[3]) - float(w[1]))
        middle = ((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)
        along, off = middle[axis], middle[1 - axis]
        near = [v for v in words if name_re.match(str(v[4]).strip().upper())
                and abs((float(v[1 - axis]) + float(v[3 - axis])) / 2 - off) <= 0.5 * tall
                and abs((float(v[axis]) + float(v[2 + axis])) / 2 - along) <= 6.0 * tall]
        if near:
            yield float(size.groups()[-1]) * unit_mm, axis, along, off, f"{size.group(0)} {str(near[0][4]).strip().upper()}"


def openings_of_printed_width(drawings, words, *, mm_per_pt: float) -> list[dict[str, Any]]:
    """Square-set openings and cavity doors that run up to a cross wall, proved by the width printed beside them.

    "820 SQ SET" is taken where the lintel is drawn as two matching faces 820 mm long. "870 CSD" is taken where a leaf 870 mm long is
    drawn part way into its pocket; the opening is the 870 mm in front of the pocket, and must end on a line across the wall.
    """
    if not mm_per_pt or mm_per_pt <= 0:
        return []
    mm = mm_per_pt
    lines = _black_lines(drawings)
    out: list[dict[str, Any]] = []

    def add(axis, lo, hi, b0, b1, label, category, basis, wide, high=None):
        box = (lo, b0, hi, b1) if axis == 0 else (b0, lo, b1, hi)
        if any(_meet(box, o["bounds_pdf_pts"]) for o in out):
            return
        out.append({
            "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
            "gap_width_mm": round((hi - lo) * mm, 1), "wall_thickness_mm": round((b1 - b0) * mm, 1), "glazing_line_count": 0,
            "inner_line_intervals_pdf_pts": [], "gap_kind": "printed_width", "label": label, "tag_bound": True,
            "opening_category": category, "named_by": label, "evidence_basis": basis,
            "width_mm": wide, "printed_width_mm": wide, **({"height_mm": high} if high else {}),
        })

    for wide, axis, along, off, label in _widths_printed_with(words, _SQUARE_SET_RE):
        near = [s for s in lines if s[0] == axis and abs(s[1] - off) * mm <= TAG_REACH_MM]
        faces = set()
        for level in {round(s[1], 1) for s in near}:
            for lo, hi in _join([(s[2], s[3]) for s in near if abs(s[1] - level) <= 0.12 and (s[3] - s[2]) * mm <= 0.5 * wide], DASH_GAP_MM / mm):
                if WIDTH_SHARE[0] * wide <= (hi - lo) * mm <= WIDTH_SHARE[1] * wide and lo - 600.0 / mm <= along <= hi + 600.0 / mm:
                    faces.add((level, lo, hi))
        pairs = [(abs((a[0] + b[0]) / 2 - off), a, b) for a in faces for b in faces
                 if LINTEL_FACES_MM[0] <= (b[0] - a[0]) * mm <= LINTEL_FACES_MM[1] and abs(a[1] - b[1]) <= 0.5 and abs(a[2] - b[2]) <= 0.5]
        if pairs:
            _, a, b = min(pairs)
            add(axis, a[1], a[2], a[0], b[0], label, "open_passage", "drawn_lintel_as_wide_as_its_printed_width", wide)

    for wide, axis, along, off, label in _widths_printed_with(words, _WINDOW_CODE_RE, _SIZE_CODE_RE, 100.0):
        near = [s for s in lines if s[0] == axis and abs(s[1] - off) * mm <= TAG_REACH_MM and s[2] - 600.0 / mm <= along <= s[3] + 600.0 / mm]
        found = []
        for _, level, lo, hi in near:
            if not WIDTH_SHARE[0] * wide <= (hi - lo) * mm <= WIDTH_SHARE[1] * wide:
                continue
            # the sash stands in the frame: its faces are a little shorter, centred, and within the wall's thickness
            sash = [s[1] for s in near if abs(s[1] - level) * mm <= 160.0 and 0.8 * (hi - lo) <= s[3] - s[2] < 0.98 * (hi - lo)
                    and abs((s[2] + s[3]) / 2 - (lo + hi) / 2) * mm <= 30.0]
            b0, b1 = min([level, *sash]), max([level, *sash])
            ends = all(any(s[0] != axis and abs(s[1] - e) * mm <= 30.0 and s[2] <= b0 + 0.5 and s[3] >= b1 - 0.5 for s in lines) for e in (lo, hi))
            if ends and (max(sash, default=0.0) - min(sash, default=0.0)) * mm >= LINTEL_FACES_MM[0]:
                found.append((abs(level - off), lo, hi, b0, b1))
        if found:
            _, lo, hi, b0, b1 = min(found)
            add(axis, lo, hi, b0, b1, label, "window", "drawn_frame_as_long_as_its_printed_size", wide, int(label[:2]) * 100.0)

    for wide, axis, along, off, label in _widths_printed_with(words, _CAVITY_RE):
        near = [s for s in lines if s[0] == axis and abs(s[1] - off) * mm <= TAG_REACH_MM]
        leaf_sides = [s for s in near if WIDTH_SHARE[0] * wide <= (s[3] - s[2]) * mm <= WIDTH_SHARE[1] * wide]
        found = []
        for a in leaf_sides:
            for b in leaf_sides:
                if not PANEL_THICK_MM[0] <= (b[1] - a[1]) * mm <= PANEL_THICK_MM[1] or abs(a[2] - b[2]) > 0.5 or abs(a[3] - b[3]) > 0.5:
                    continue
                for out_end, inward in ((a[2], 1.0), (a[3], -1.0)):
                    starts = [(s[2] if inward > 0 else s[3], s[1]) for s in near if (s[3] - s[2]) * mm >= 0.5 * wide
                              and 0.0 < ((s[2] if inward > 0 else s[3]) - out_end) * inward * mm <= LEAF_OUT_MM]
                    for at, _ in starts:
                        above = [lv for k, lv in starts if abs(k - at) <= 0.3 and 0.0 < (a[1] - lv) * mm <= 90.0]
                        below = [lv for k, lv in starts if abs(k - at) <= 0.3 and 0.0 < (lv - b[1]) * mm <= 90.0]
                        if not above or not below:
                            continue                                  # the pocket is a wall face on each side of the leaf
                        b0, b1 = min(above), max(below)
                        end = at - inward * wide / mm
                        if any(s[0] != axis and abs(s[1] - end) * mm <= 45.0 and s[2] <= b1 and s[3] >= b0 for s in lines):
                            found.append((abs((b0 + b1) / 2 - off) + abs((at + end) / 2 - along), min(at, end), max(at, end), b0, b1))
        if found:
            _, lo, hi, b0, b1 = min(found)
            add(axis, lo, hi, b0, b1, label, "cavity_slider", "drawn_leaf_as_wide_as_its_printed_width", wide)
    return out


def mouths_of_recesses(openings, *, mm_per_pt: float) -> list[int]:
    """Open gaps that are the mouth of a recess in the outside wall, not an opening: a window at each end faces the other across them.

    A window looks outdoors, so the floor between the two is outdoors and the outer wall goes round it.
    """
    near = 900.0 / mm_per_pt if mm_per_pt and mm_per_pt > 0 else 0.0
    out = []
    for i, gap in enumerate(openings):
        if gap.get("opening_category") != "open_passage" or gap.get("tag_bound"):
            continue
        g = gap["bounds_pdf_pts"]
        axis = 0 if g[2] - g[0] >= g[3] - g[1] else 1
        ends = [False, False]
        sides = set()
        for o in openings:
            b = o.get("bounds_pdf_pts")
            if o.get("opening_category") != "window" or not b or b[2 + axis] - b[axis] >= b[3 - axis] - b[1 - axis]:
                continue
            middle, past = (b[axis] + b[2 + axis]) / 2, (b[1 - axis] + b[3 - axis]) / 2 - (g[1 - axis] + g[3 - axis]) / 2
            for k, end in enumerate((g[axis], g[2 + axis])):
                if abs(middle - end) <= 260.0 / mm_per_pt and abs(past) <= near:
                    ends[k] = True
                    sides.add(past > 0)
        if all(ends) and len(sides) == 1:
            out.append(i)
    return out
