"""Ceiling heights of blocks whose sections name each storey by number ("LEVEL 3", "RL. 184.300") and size the rooms between.

A size counts only where it stands on a storey's level line, drawn at the scale the two levels themselves prove, and stops a floor's
thickness short of the next storey or at a line named CEILING. A storey nobody sized takes the height only of storeys with the very
same rise from floor to floor, and only when those all agree.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

import fitz
from pb_page_lettering import page_lettering
from pb_imperial_sheets import usual_scales

_STOREY_RE = re.compile(r"(?:(GROUND)(?: (?:FLOOR|LEVEL))?|(?:LEVEL|FLOOR|L) ?(\d{1,2})|(?:BASEMENT|B)(?: LEVEL)? ?(\d{1,2}))$", re.IGNORECASE)
_LEVEL_RE = re.compile(r"(?:RL\.? ?)?\+?(\d{1,3}\.\d{2,3}|\d{5,6})(?: ?RL\.?)?$", re.IGNORECASE)
_SIZE_RE = re.compile(r"([2-4]),?(\d{3})$")
_USUAL_SCALES = (10, 20, 25, 50, 75, 100, 125, 150, 200, 250)
_FLOOR_THICKNESS_MM = (150.0, 600.0)
_ONE_RISE_MM = 5.0


def _storey(match: Any) -> int:
    return 0 if match[1] else int(match[2]) if match[2] else -int(match[3])


def _standing_together(column: Sequence[tuple[Any, float]]) -> tuple[list[tuple[Any, float]], float]:
    """The most levels of one column drawn as far apart as they are printed, at a usual scale, and that scale in points per mm."""
    best: tuple[list[tuple[Any, float]], float] = ([], 0.0)
    for i, (a, low) in enumerate(column):
        for b, high in column[i + 1:]:
            if low == high or (scale := (a.y0 - b.y0) / (high - low)) <= 0 or min(abs(25.4 * n / 72.0 / (1.0 / scale) - 1.0) for n in usual_scales(_USUAL_SCALES)) > 0.03:
                continue
            fit = [(q, v) for q, v in column if abs((a.y0 - q.y0) - (v - low) * scale) <= 3.0]
            if len(fit) > len(best[0]):
                best = (fit, scale)
    return best


def storeys_and_sizes(page: Any) -> tuple[dict[int, float], dict[int, set[int]]]:
    """({storey: level in mm}, {storey: ceiling heights sized on it}) as one section or elevation prints them."""
    matrix = page.rotation_matrix
    lines = []
    for block in page_lettering(page).get("blocks", ()):
        for line in block.get("lines", ()):
            text = " ".join("".join(s["text"] for s in line["spans"]).split())
            if text and len(text) <= 24:
                lines.append((text, fitz.Rect(line["bbox"]) * matrix))
    values = [(r, float(m[1]) * (1000.0 if "." in m[1] else 1.0)) for t, r in lines if (m := _LEVEL_RE.match(t))]
    names = []
    for text, r in lines:
        if not (m := _STOREY_RE.match(text)):
            continue
        under = {v for q, v in values if v > 0 and 0 < q.y0 - r.y0 <= 1.8 * r.height and min(q.x1, r.x1) - max(q.x0, r.x0) > -2.0}
        if len(under) == 1:
            names.append((r, _storey(m), under.pop()))
    ceilings = [r for t, r in lines if t.upper() == "CEILING"]
    sizes = [(r, int(t.replace(",", ""))) for t, r in lines if _SIZE_RE.match(t) and r.height > r.width and 2100 <= int(t.replace(",", "")) <= 3600]
    levels: dict[int, set[float]] = {}
    sized: dict[int, set[int]] = {}
    for r, storey, level in names:
        column, pt_per_mm = _standing_together([(q, v) for q, _s, v in names if abs(q.x0 - r.x0) <= 25.0])
        if not any(q is r for q, _v in column):
            continue                                        # printed level and drawn place disagree: one of them is a slip
        levels.setdefault(storey, set()).add(level)
        rise = min((v - level for _q, v in column if v > level), default=None)
        for s, height in sizes:
            foot = (s.y0 + s.y1) / 2 + height * pt_per_mm / 2
            if min(abs(s.x0 - r.x0), abs(s.x0 - r.x1), abs(s.x1 - r.x0)) > 120.0 or not 0.5 * r.height <= foot - r.y0 <= 3.5 * r.height:
                continue
            top = foot - height * pt_per_mm
            under_a_floor = rise is not None and _FLOOR_THICKNESS_MM[0] <= rise - height <= _FLOOR_THICKNESS_MM[1]
            at_a_ceiling = rise is None and any(abs(c.x0 - r.x0) <= 60.0 and 0.0 <= top - c.y0 <= 3.5 * c.height for c in ceilings)
            if under_a_floor or at_a_ceiling:
                sized.setdefault(storey, set()).add(height)
    return {k: v.pop() for k, v in levels.items() if len(v) == 1}, sized


def storeys_titled(title: str | None) -> set[int]:
    """The storeys a plan's title names: "LEVEL 1, 2 & 3 PLAN" is three, "Level 5-6 (Typical)" is two."""
    plain = " ".join(str(title or "").upper().replace("\u2013", "-").split())
    found = {0} if re.search(r"\bGROUND\b", plain) and not re.search(r"\b(?:LOWER|UPPER)\s+GROUND\b", plain) else set()
    if m := re.search(r"\bLEVELS?\s+(\d{1,2}(?:\s*(?:,|&|\+|-|\bAND\b|\bTO\b)\s*\d{1,2})*)", plain):
        if re.search(r"\bBASEMENT\s*$", plain[:m.start()]):
            return set()
        numbers = [int(n) for n in re.findall(r"\d+", m[1])]
        found |= set(range(numbers[0], numbers[1] + 1)) if len(numbers) == 2 and re.search(r"-|\bTO\b", m[1]) else set(numbers)
    return found


def height_of_numbered_storeys(sheets: Sequence[tuple[Mapping[int, float], Mapping[int, set[int]]]], title: str | None) -> tuple[float | None, str]:
    """(ceiling height, how) for the storeys the plan is titled, or (None, "")."""
    levels: dict[int, set[float]] = {}
    sized: dict[int, set[int]] = {}
    for on_sheet, sizes in sheets:
        for storey, level in on_sheet.items():
            levels.setdefault(storey, set()).add(round(level))
        for storey, heights in sizes.items():
            sized.setdefault(storey, set()).update(heights)
    level = {s: v.copy().pop() for s, v in levels.items() if max(v) - min(v) <= _ONE_RISE_MM}
    rise = {s: level[s + 1] - level[s] for s in level if s + 1 in level}
    wanted = storeys_titled(title)
    heights: set[int] = set()
    borrowed = False
    for storey in wanted:
        own = sized.get(storey)
        if not own:
            own = {h for s, hs in sized.items() for h in hs if storey in rise and s in rise and abs(rise[s] - rise[storey]) <= _ONE_RISE_MM}
            borrowed = True
        if len(own) != 1:
            return None, ""
        heights |= own
    if len(heights) != 1:
        return None, ""
    return float(heights.pop()), "ceiling_height_sized_on_a_storey_of_the_same_rise" if borrowed else "ceiling_height_sized_on_this_storey"
