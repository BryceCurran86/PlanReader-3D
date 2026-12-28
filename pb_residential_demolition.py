"""Walls to be taken out, measured from the sheets that draw them in red.

Demolition plans are drawn as lines, fills or pictures, so the rendered sheet is read. Walls coming out are filled red bands of wall thickness.
Beds, benches and baths are wider, and door swings and dashes are thinner, so neither is counted. A sheet that marks its demolition in any other
way is named and left to be measured by hand.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping, Optional, Sequence

MM_PER_PIXEL = 20.0
LEAST_WALL_MM, LEAST_THICK_MM, MOST_THICK_MM = 500.0, 70.0, 340.0
SAME_BUILDING_MM = 6000.0                 # red further off than this is a legend, a logo or a note
_TITLE_RE = re.compile(r"\bDEMOLITION\b.*\bPLANS?\b|\bPLANS?\b.*\bDEMOLITION\b", re.IGNORECASE)
_ELSEWHERE_RE = re.compile(r"\b(?:MANAGEMENT|ELEVATIONS?|WASTE)\b", re.IGNORECASE)
WHOLE_SITE_SCALE = 150                    # drawn smaller than this, a sheet shows buildings and trees to clear, not walls
_SCALE_RE = re.compile(r"\b1\s*:\s*(\d{2,4})\b(?:\s*@\s*A([0-4])\b)?", re.IGNORECASE)
_PAPER_LONG_MM = {0: 1189.0, 1: 841.0, 2: 594.0, 3: 420.0, 4: 297.0}


def is_demolition_plan(name: str, lines: Sequence[str]) -> bool:
    """The sheet's own title names it a demolition plan. A drawing list or a note that mentions one does not."""
    if len(name) <= 60 and _TITLE_RE.search(name):
        return not _ELSEWHERE_RE.search(name)
    return name.strip().upper() in ("", "PLAN") and any(
        (a.upper(), b.upper()) == ("DEMOLITION", "PLAN") for a, b in zip(lines, lines[1:]))          # a title printed on two lines


def _printed(page: Any, read_image: Callable[[Any], Any] | None) -> str:
    """What the sheet prints, with a picture's own print read when the sheet gives no scale."""
    text = page.get_text()
    if read_image is None or _SCALE_RE.search(text) or not page.get_images():
        return text
    import numpy as np

    pix = page.get_pixmap(dpi=150, alpha=False)
    got = read_image(np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3))
    return "\n".join([text, *(str(t) for t in getattr(got, "txts", None) or ())])


def _mm_per_pt(page: Any, text: str) -> Optional[float]:
    said = {(int(m.group(1)), m.group(2)) for m in _SCALE_RE.finditer(text)}
    if len({n for n, _a in said}) != 1:
        return None
    sheets = {int(a) for _n, a in said if a}
    long_mm = max(page.rect.width, page.rect.height) * 25.4 / 72.0
    if sheets and not any(abs(_PAPER_LONG_MM[a] - long_mm) <= 6.0 for a in sheets):
        return None                                           # printed for another paper size
    return next(iter(said))[0] * 25.4 / 72.0


def red_walls(image: Any, mm_per_pixel: float) -> list[tuple[int, int, int, int, float]]:
    """(x0, y0, x1, y1, length in mm) of each straight wall filled in red on an RGB picture."""
    import cv2
    import numpy as np

    f = image.astype(int)
    red, others = f[:, :, 0], np.maximum(f[:, :, 1], f[:, :, 2])
    mask = ((red - others > 45) & (red > 90) & (abs(f[:, :, 1] - f[:, :, 2]) < 40)).astype(np.uint8)
    if not mask.any():
        return []
    px = lambda mm: max(1, int(round(mm / mm_per_pixel)))
    small = np.ones((3, 3), np.uint8)
    solid = cv2.morphologyEx(cv2.morphologyEx(mask, cv2.MORPH_CLOSE, small), cv2.MORPH_OPEN, small)
    wide = cv2.morphologyEx(solid, cv2.MORPH_OPEN, np.ones((px(MOST_THICK_MM + 60.0),) * 2, np.uint8))
    solid = cv2.subtract(solid, cv2.dilate(wide, small))
    walls = []
    for across in (True, False):
        n = px(LEAST_WALL_MM)
        kept = cv2.morphologyEx(solid, cv2.MORPH_OPEN, np.ones((1, n) if across else (n, 1), np.uint8))
        for x, y, w, h, area in cv2.connectedComponentsWithStats(kept)[2][1:]:
            run = w if across else h
            if LEAST_THICK_MM <= area / run * mm_per_pixel <= MOST_THICK_MM:
                walls.append((int(x), int(y), int(x + w), int(y + h), run * mm_per_pixel))
    return _of_the_building(walls, SAME_BUILDING_MM / mm_per_pixel)


def _of_the_building(walls: list[tuple[int, int, int, int, float]], reach: float) -> list[tuple[int, int, int, int, float]]:
    """The group of walls standing near one another with the most length."""
    groups: list[list[Any]] = []
    for w in walls:
        near = [g for g in groups if any(max(w[0] - o[2], o[0] - w[2], 0) ** 2 + max(w[1] - o[3], o[1] - w[3], 0) ** 2 <= reach * reach for o in g)]
        groups = [g for g in groups if g not in near] + [[w, *(o for g in near for o in g)]]
    return max(groups, key=lambda g: sum(o[4] for o in g), default=[])


def demolition_of_the_set(document: Any, read_image: Callable[[Any], Any] | None = None) -> list[dict[str, Any]]:
    """Each demolition plan of the set with the length of wall it takes out; None when the sheet does not show walls in a way that can be read."""
    import fitz
    import numpy as np

    pages = [document[i] for i in range(len(document))]
    if not any("DEMOLITION" in p.get_text().upper() for p in pages):
        return []
    from pb_sheet_names import sheet_names

    names, found = sheet_names(pages), []
    for i, page in enumerate(pages):
        lines = [" ".join(ln.split()) for ln in page.get_text().splitlines() if ln.strip()]
        if not is_demolition_plan(str(names.get(i) or ""), lines):
            continue
        mm = _mm_per_pt(page, _printed(page, read_image))
        walls: list[Any] = []
        if mm and mm <= WHOLE_SITE_SCALE * 25.4 / 72.0 and max(page.rect.width, page.rect.height) * mm / MM_PER_PIXEL <= 9000:
            zoom = mm / MM_PER_PIXEL
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            walls = red_walls(np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3), MM_PER_PIXEL)
        found.append({"page_index": i, "walls_lm": round(float(sum(w[4] for w in walls)) / 1000.0, 1) or None, "pieces": len(walls)})
    return found


def add_demolition(schedule: dict[str, Any], sheets: Sequence[Mapping[str, Any]]) -> None:
    """The walls to come out, listed once for the building on its first floor plan."""
    if not sheets or any(r["key"] == "demolition_walls" for r in schedule["rows"]):
        return
    from pb_residential_takeoff_schedule import ESTIMATE, REVIEW, SECTIONS

    pages = ", ".join(str(int(s["page_index"]) + 1) for s in sheets)
    on = f"PDF page{'s' if len(sheets) > 1 else ''} {pages}"
    unread = [s for s in sheets if not s["walls_lm"]]
    total = None if unread else round(sum(s["walls_lm"] for s in sheets), 1)
    note = (f"For the whole building, from the walls filled in red on {on}. Doors, windows, cabinets and fixtures to come out are not in this length; "
            "count them on the sheet. Not in the price.") if total else (
            f"{on} show{'' if len(sheets) > 1 else 's'} demolition, but not as walls filled in red that can be measured. Take it off by hand. Not in the price.")
    schedule["rows"].append({"key": "demolition_walls", "section": "Demolition", "item": "Walls to take out", "quantity": total, "unit": "lm", "kind": "total",
                             "of": None, "status": ESTIMATE if total else REVIEW, "trades": ["Demolition"], "note": note})
    schedule["rows"].sort(key=lambda r: SECTIONS.index(r["section"]))
    schedule["rows_needing_review"] = sum(r["status"] == "Needs review" for r in schedule["rows"])


__all__ = ["add_demolition", "demolition_of_the_set", "is_demolition_plan", "red_walls"]
