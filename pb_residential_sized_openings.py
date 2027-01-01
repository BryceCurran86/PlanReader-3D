"""Openings found by what is drawn and printed at them, where the wall lines do not stop at them.

Some offices draw a window in the wall's own pen, so the wall shows no gap, and print its size beside it: "A36-181" is an awning window
3,600 high and 1,810 wide, "SD36-361" a sliding door. The size proves the opening only where two lines across the wall stand that far apart
with the frame drawn between them. A garage door is drawn open: two dashed lines run into the garage from the ends of its doorway."""
from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from typing import Any

# the three figures of the width keep a sheet's number ("A02-01") from being read as a size
_CODE_RE = re.compile(r"(SD|DH|SA|[AFSLC])(\d{2})-(\d{3})")
WIDTH_OFF_MM = 45.0
FRAME_MM = 170.0
WALL_MM = (60.0, 400.0)
BESIDE_MM = 900.0
GARAGE_DOOR_MM = (2100.0, 6500.0)
LEAST_DASHES_MM, DASH_MM, INTO_THE_GARAGE_MM = 1200.0, 700.0, 8000.0


def size_codes(words: Iterable[Sequence[Any]]) -> list[dict[str, Any]]:
    """Each printed size: what it is, how high and wide, where, and which way it reads."""
    words, out = list(words), []
    for w in words:
        text = str(w[4]).strip().upper()
        # read off the picture, S and O and 0 look alike
        hit = _CODE_RE.fullmatch(text) or _CODE_RE.fullmatch(re.sub(r"^(?:S0|SO|50|5D)(?=\d\d-)", "SD", text))
        if not hit or "ABOVE" in text:
            continue
        x0, y0, x1, y1 = (float(v) for v in w[:4])
        high = min(x1 - x0, y1 - y0)
        # a light over a door is in the wall above, not at the floor plan's level
        if any("ABOVE" in str(o[4]).upper() and max(float(o[0]) - x1, x0 - float(o[2]), 0.0) <= 2 * high and max(float(o[1]) - y1, y0 - float(o[3]), 0.0) <= 2 * high for o in words):
            continue
        tall, wide = int(hit.group(2)) * 100.0, int(hit.group(3)) * 10.0
        if tall < 300.0 or wide < 400.0:
            continue
        out.append({"label": hit.group(0), "category": "sliding_door" if hit.group(1) == "SD" else "window", "height_mm": tall, "width_mm": wide,
                    "axis": 0 if x1 - x0 >= y1 - y0 else 1, "at": ((x0 + x1) / 2, (y0 + y1) / 2)})
    # 5, 6 and 8 look alike when read off the picture: of heights that differ by no more than that, most of them are right
    alike: dict[str, list[float]] = {}
    for c in out:
        alike.setdefault(re.sub("[58]", "6", f"{c['height_mm']:.0f}"), []).append(c["height_mm"])
    for c in out:
        same = alike[re.sub("[58]", "6", f"{c['height_mm']:.0f}")]
        most = max(set(same), key=lambda v: (same.count(v), v == c["height_mm"]))
        if 2 * same.count(most) > len(same) and most != c["height_mm"]:
            c.update(height_mm=most, label=f"{re.match('[A-Z]+', c['label']).group(0)}{most / 100:02.0f}-{c['label'][-3:]}")
    return out


def _lines(segs) -> tuple[dict[int, list], dict[int, list]]:
    """Per axis: (the lines that run along it, the lines that stand across it), each (level, lo, hi)."""
    along = {k: sorted({(round(float(s[2]), 2), float(s[3]), float(s[4])) for s in segs if s[1] == k}) for k in (0, 1)}
    return along, {k: along[1 - k] for k in (0, 1)}


def _doorways(along, across, pt: float, widths: tuple[float, float], near=None, wall_runs_over: bool = False):
    """(p, q, lo, hi, frame lines) for two lines across a wall that far apart, with the frame drawn from one to the other.

    ``wall_runs_over`` also takes the wall's own faces drawn on past both."""
    jambs = [(at, lo, hi) for at, lo, hi in across if WALL_MM[0] * pt <= hi - lo <= WALL_MM[1] * pt and (near is None or near(at, lo, hi))]
    for i, (p, a0, a1) in enumerate(jambs):
        for q, b0, b1 in jambs[i + 1:]:
            if q - p > widths[1]:
                break
            lo, hi = max(a0, b0), min(a1, b1)
            if q - p < widths[0] or hi - lo < WALL_MM[0] * pt:
                continue
            frame = {round(k, 1) for k, s, e in along if lo - 0.5 <= k <= hi + 0.5 and abs(s - p) <= FRAME_MM * pt / 2 and abs(e - q) <= FRAME_MM * pt / 2}
            if wall_runs_over:
                frame |= {round(k, 1) for k, s, e in along if lo - 0.5 <= k <= hi + 0.5 and s <= p + 0.5 and e >= q - 0.5}
            # where the wall runs over the doorway both its faces are there; one line is the edge of something beside it
            if frame and (not wall_runs_over or max(frame) - min(frame) >= WALL_MM[0] * pt):
                yield p, q, min(a0, b0), max(a1, b1), len(frame)


def _overlaps(box, others) -> bool:
    return any(min(box[2], o[2]) - max(box[0], o[0]) > 0.1 and min(box[3], o[3]) - max(box[1], o[1]) > 0.1 for o in others)


def _row(axis, p, q, lo, hi, *, mm_per_pt, **more) -> dict[str, Any]:
    box = (p, lo, q, hi) if axis == 0 else (lo, p, hi, q)
    return {"axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box], "gap_width_mm": round((q - p) * mm_per_pt, 1),
            "wall_thickness_mm": round((hi - lo) * mm_per_pt, 1), "inner_line_intervals_pdf_pts": [], **more}


def openings_by_their_size_code(segs, words, *, mm_per_pt: float) -> list[dict[str, Any]]:
    pt, out = 1.0 / mm_per_pt, []
    along, across = _lines(segs)
    for code in size_codes(words):
        k, (x, y) = code["axis"], code["at"]
        here, off = (x, y) if k == 0 else (y, x)
        want, slack, reach = code["width_mm"] * pt, WIDTH_OFF_MM * pt, BESIDE_MM * pt
        best = None
        for p, q, lo, hi, n in _doorways(along[k], across[k], pt, (want - slack, want + slack),
                                         lambda at, a, b, o=off, h=here, w=want: abs(at - h) <= w + slack and a - reach <= o <= b + reach):
            if p <= here <= q:
                fit = (round(max(lo - off, off - hi, 0.0) * mm_per_pt / 100.0), round(abs(q - p - want) * mm_per_pt), -n, -(hi - lo), p, q, lo, hi)
                best = fit if best is None or fit < best else best
        if best is None:
            continue
        p, q, lo, hi = best[4:]
        row = _row(k, p, q, lo, hi, mm_per_pt=mm_per_pt, glazing_line_count=-best[2], gap_kind="glazed", label=code["label"], tag_bound=True, named_by=code["label"],
                   opening_category=code["category"], height_mm=code["height_mm"], width_mm=code["width_mm"], printed_width_mm=code["width_mm"],
                   evidence_basis="printed_size_between_lines_across_the_wall")
        if not _overlaps(row["bounds_pdf_pts"], [o["bounds_pdf_pts"] for o in out]):
            out.append(row)
    return out


def garage_doors_drawn_open(segs, words, *, mm_per_pt: float) -> list[dict[str, Any]]:
    pt, out = 1.0 / mm_per_pt, []
    garages = [((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2) for w in words if re.fullmatch(r"(?:DOUBLE |TRIPLE )?GARAGE", str(w[4]).strip().upper())]
    if not garages:
        return []
    along, across = _lines(segs)

    def dashed_from(k, at, start, way) -> bool:
        """A row of dashes, and no whole line, runs in from here."""
        s0, s1 = (start, start + INTO_THE_GARAGE_MM * pt) if way > 0 else (start - INTO_THE_GARAGE_MM * pt, start)
        row = [(lo, hi) for level, lo, hi in across[k] if abs(level - at) <= 60.0 * pt and lo >= s0 - 1.0 and hi <= s1 + 1.0]
        near = [(lo, hi) for lo, hi in row if (lo - start if way > 0 else start - hi) <= (LEAST_DASHES_MM + DASH_MM) * pt and hi - lo >= 100.0 * pt]
        return len(near) >= 3 and all((hi - lo) <= DASH_MM * pt for lo, hi in near) and max(h for _l, h in near) - min(lo for lo, _h in near) >= LEAST_DASHES_MM * pt

    for k in (0, 1):
        found = []
        for p, q, lo, hi, n in _doorways(along[k], across[k], pt, (GARAGE_DOOR_MM[0] * pt, GARAGE_DOOR_MM[1] * pt), wall_runs_over=True):
            for way, start in ((1, hi), (-1, lo)):
                named = any(p <= (g[k]) <= q and 0.0 <= way * (g[1 - k] - start) <= INTO_THE_GARAGE_MM * pt for g in garages)
                if named and dashed_from(k, p, start, way) and dashed_from(k, q, start, way):
                    found.append((-round((hi - lo) * mm_per_pt / 50.0), p - q, -n, p, q, lo, hi))
        for _thick, _wide, _n, p, q, lo, hi in sorted(found):
            row = _row(k, p, q, lo, hi, mm_per_pt=mm_per_pt, glazing_line_count=0, gap_kind="wide_doorway", label=None, tag_bound=False, named_by="GARAGE",
                       opening_category="garage_door", evidence_basis="dashed_open_door_from_both_ends_of_the_doorway")
            if not _overlaps(row["bounds_pdf_pts"], [o["bounds_pdf_pts"] for o in out]):
                out.append(row)
    return out


def without_what_is_read(found: Iterable[dict[str, Any]], read: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """What was not read before. A window read without its size takes the size printed at it."""
    new = []
    for g in found:
        same = [o for o in read if len(o.get("bounds_pdf_pts") or ()) == 4 and _overlaps(g["bounds_pdf_pts"], [o["bounds_pdf_pts"]])]
        if not same:
            new.append(g)
        elif len(same) == 1 and g.get("label") and not same[0].get("label") and same[0].get("opening_category") == g["opening_category"] \
                and abs(float(same[0].get("gap_width_mm") or 0.0) - g["width_mm"]) <= 60.0:
            same[0].update({k: g[k] for k in ("label", "tag_bound", "named_by", "height_mm", "width_mm", "printed_width_mm", "evidence_basis")})
    return new


__all__ = ["garage_doors_drawn_open", "openings_by_their_size_code", "size_codes", "without_what_is_read"]
