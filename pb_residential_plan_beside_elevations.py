"""The floor plan's own part of a sheet that also draws the building's elevations, as a shed's or a pool house's sheet does.

Each drawing has its title. The sheet is parted along the widest blank strip between the plan and the nearest other drawing, and only where
there is one plan, every room name falls on its side and every other title on the far side. Anything less and the sheet stays unread."""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any, Optional

_PLAN_RE = re.compile(r"\bFLOOR\s*PLAN$|^PLAN$")
_OTHER_RE = re.compile(r"\b(?:ELEVATIONS?|SECTIONS?|DETAILS?|PERSPECTIVE|SITE\s*PLAN|ROOF\s*PLAN)(?:\s+[A-Z0-9-]{1,3})?$")
LONGEST_TITLE = 34
LEAST_STRIP_PT = 14.0                # 5 mm of paper
FRAME_SHARE = 0.8
A_LINE_APART = 2.5


def _on_sheet(box, matrix) -> tuple[float, float, float, float]:
    import fitz

    r = fitz.Rect(*box) * matrix
    return float(r.x0), float(r.y0), float(r.x1), float(r.y1)


def _one_plan(titles) -> bool:
    """Whether the plan titles are one title, perhaps read twice or over two lines."""
    a = titles[0]
    return all(abs((t[1] + t[3]) - (a[1] + a[3])) / 2 <= A_LINE_APART * (a[3] - a[1]) and abs(t[0] - a[0]) <= 8.0 * (a[3] - a[1]) for t in titles)


def plan_part_of_sheet(page: Any, tokens: Sequence[Mapping[str, Any]], drawings: Sequence[Mapping[str, Any]], room_name_re) -> Optional[tuple[float, float, float, float]]:
    """(x0, y0, x1, y1) of the plan's part, in the drawing's own coordinates, or None."""
    turn, back = page.rotation_matrix, page.derotation_matrix
    wide, high = float(page.rect.width), float(page.rect.height)
    plans, others, rooms = [], [], []
    for t in tokens:
        text, box = " ".join(str(t["text"]).upper().split()), _on_sheet(t["bbox"], turn)
        is_plan, is_other = bool(_PLAN_RE.search(text)), bool(_OTHER_RE.search(text))
        if len(text) > LONGEST_TITLE or is_plan and is_other or "&" in text or " AND " in text:
            continue                              # the title block names all of them at once
        if is_other:
            others.append(box)
        elif is_plan:
            plans.append(box)
        elif room_name_re.search(text) and len(text) <= 24 and "HOUSE" not in text:
            rooms.append(box)
    if not plans or not others or not rooms or not _one_plan(plans):
        return None
    inked = []
    for d in drawings:
        r = d.get("rect")
        if r is None:
            continue
        b = _on_sheet(r, turn)
        if b[2] - b[0] < FRAME_SHARE * wide and b[3] - b[1] < FRAME_SHARE * high:       # the sheet's own border and title block rules
            inked.append(b)
    inked += [_on_sheet(t["bbox"], turn) for t in tokens]
    plan, parts = plans[0], []
    for k in (1, 0):                              # parted across the sheet, or down it
        for after in (True, False):
            far = [o for o in others if (o[k] > plan[k + 2] if after else o[k + 2] < plan[k])]
            if len(far) != len(others):
                continue
            lo, hi = (plan[k + 2], min(o[k] for o in far)) if after else (max(o[k + 2] for o in far), plan[k])
            at, strips = lo, []
            for a, b in sorted((b[k], b[k + 2]) for b in inked if b[k + 2] > lo and b[k] < hi):
                if a > at:
                    strips.append((a - at, at, a))
                at = max(at, b)
            if not strips or max(strips)[0] < LEAST_STRIP_PT:
                continue
            _n, a, b = max(strips)
            cut = (a + b) / 2
            if any((r[k] > cut) if after else (r[k + 2] < cut) for r in rooms):
                continue
            whole = [0.0, 0.0, wide, high]
            whole[k + 2 if after else k] = cut
            parts.append((max(strips)[0], tuple(whole)))
    if not parts:
        return None
    return _on_sheet(max(parts)[1], back)


def within(box: Sequence[float], part: Sequence[float]) -> bool:
    return part[0] <= (float(box[0]) + float(box[2])) / 2 <= part[2] and part[1] <= (float(box[1]) + float(box[3])) / 2 <= part[3]


__all__ = ["plan_part_of_sheet", "within"]
