"""A North American sheet named "FOUNDATION, FLOOR AND ROOF PLANS" holds all three, each titled in lettering drawn as lines.

Nothing that can be read as text then says which drawing is the floor plan. The drawn titles are read off a picture of the sheet, the drawings
that stand by another title are cleared from the temporary copy, and the floor plan's title is written in real lettering. The sheet is
left as it is unless exactly one floor plan title is found and the plan stands clear of the others.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any

Box = tuple[float, float, float, float]

_SHEET_OF_PLANS_RE = re.compile(r"\bFLOOR\b.*\bPLANS\b")
_TITLE_RE = re.compile(r"(?:[A-Z./]+ ){0,4}(?:PLAN|ELEVATION|SECTION|DETAIL)")
_FLOOR_RE = re.compile(r"(?:(?:PROPOSED|MAIN|GROUND|FIRST) )?FLOOR PLAN")
GUTTER_SHARE, FRAME_SHARE, REACH_SHARE = 0.012, 0.6, 0.1
FEWEST_INK = 100                       # of the floor plan; its walls, doors and lettering are many more
ROUND_IT_PT = 2.0
LONGEST_NAME = 40


def read_off_the_picture(page: Any) -> list[tuple[str, Box]]:
    import numpy as np
    from pb_parallel_ocr_reads import shared_reader

    dpi = 200
    pix = page.get_pixmap(dpi=dpi)
    seen = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width * pix.n].reshape(pix.height, pix.width, pix.n)[:, :, :3]
    got = shared_reader()(seen)
    if getattr(got, "boxes", None) is None:
        return []
    k = 72.0 / dpi
    return [(str(t), (min(p[0] for p in b) * k, min(p[1] for p in b) * k, max(p[0] for p in b) * k, max(p[1] for p in b) * k)) for b, t in zip(got.boxes, got.txts)]


def other_drawings_on_the_sheet(inked: Sequence[Box], titles: Sequence[tuple[str, Box]], sheet: Box) -> list[Box] | None:
    """The boxes of the drawings by other titles than the floor plan's; None if the floor plan cannot be told from them."""
    from pb_sheet_drawing_isolation import _gap, ink_blocks

    floor = [box for text, box in titles if _FLOOR_RE.fullmatch(text)]
    others = [box for text, box in titles if not _FLOOR_RE.fullmatch(text)]
    if len(floor) != 1 or not others:
        return None
    long = max(sheet[2] - sheet[0], sheet[3] - sheet[1])
    small = [b for b in inked if b[2] - b[0] <= FRAME_SHARE * (sheet[2] - sheet[0]) and b[3] - b[1] <= FRAME_SHARE * (sheet[3] - sheet[1])]
    own, away = [], []
    blocks = ink_blocks(small, GUTTER_SHARE * long)
    for box, ink in blocks:
        # two drawings' boxes may reach past each other where their ink does not: go by the ink that is surely this one's
        beside = [b for b, _n in blocks if b != box and _gap(b, box) <= 0]
        mine = [b for b in small if _holds(box, b) and not any(_holds(other, b) for other in beside)] or [box]
        gap, title = min(((min(_gap(b, t) for b in mine), t) for t in (floor[0], *others)), key=lambda x: x[0])
        if gap <= REACH_SHARE * long:                    # else the title block, a stamp
            (own if title is floor[0] else away).append((box, ink))
    if sum(ink for _b, ink in own) < FEWEST_INK or not away:
        return None
    kept = [b for b, _ink in own]
    return [part for box, _ink in away for part in _without(box, kept)]


def _holds(box: Box, part: Box) -> bool:
    return box[0] <= part[0] and box[1] <= part[1] and part[2] <= box[2] and part[3] <= box[3]


def _without(box: Box, kept: Sequence[Box]) -> list[Box]:
    """``box`` in pieces that keep off ``kept``."""
    parts = [box]
    for k in kept:
        cut = []
        for a in parts:
            x0, y0, x1, y1 = max(a[0], k[0]), max(a[1], k[1]), min(a[2], k[2]), min(a[3], k[3])
            if x0 >= x1 or y0 >= y1:
                cut.append(a)
                continue
            # wide pieces above and below, and the sides the full height: a line is cleared only where it lies whole in a piece
            cut += [b for b in ((a[0], a[1], x0, a[3]), (x1, a[1], a[2], a[3]), (a[0], a[1], a[2], y0), (a[0], y1, a[2], a[3])) if b[0] < b[2] and b[1] < b[3]]
        parts = cut
    return parts


def floor_plan_by_its_drawn_title(page: Any, lines: Sequence[Mapping[str, Any]], is_room: Callable[[str], bool],
                                  rename: Callable[[Any, Any, Any], None], read: Callable[[Any], list[tuple[str, Box]]] = read_off_the_picture) -> bool:
    """Clear the other drawings off ``page`` and title its floor plan in real lettering. False, and nothing touched, if that cannot be done."""
    import fitz

    said = [" ".join(str(line["text"]).upper().split()) for line in lines]
    if page.rotation or not _SHEET_OF_PLANS_RE.search(" ".join(said)) or any(_FLOOR_RE.fullmatch(t) or is_room(t) for t in said):
        return False
    seen = [(" ".join(text.upper().split()), box) for text, box in read(page)]
    if not any(is_room(part.strip()) for text, _box in seen for part in text.split("/")):
        return False
    titles = [(text, box) for text, box in seen if _TITLE_RE.fullmatch(text)]
    inked = [tuple(d["rect"]) for d in page.get_drawings() if d.get("rect") is not None] + [tuple(line["bbox"]) for line in lines]
    away = other_drawings_on_the_sheet(inked, titles, tuple(page.rect))
    if away is None:
        return False
    for box in away:
        page.add_redact_annot(fitz.Rect(*box) + (-ROUND_IT_PT, -ROUND_IT_PT, ROUND_IT_PT, ROUND_IT_PT), fill=False, cross_out=False)
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED)
    text, (x0, _y0, _x1, y1) = next(t for t in titles if _FLOOR_RE.fullmatch(t[0]))
    page.insert_text((x0, y1 + 12.0), text, fontname="helv", fontsize=12)
    # the sheet's name says three plans, and one is left on it
    name = [line for line, said_here in zip(lines, said) if re.search(r"\bPLANS\b|\bFLOOR\b", said_here) and len(said_here) <= LONGEST_NAME]
    if name:
        rename(page, lines, [(line, text if k == 0 else "") for k, line in enumerate(name)])
    return True


__all__ = ["floor_plan_by_its_drawn_title", "other_drawings_on_the_sheet"]
