"""The floor plan's own part of a sheet that also draws the building's elevations, as a shed's or a pool house's sheet does.

Each drawing has its title. The sheet is parted along its widest blank strips, one after another, until no other drawing's title is left with
the plan, and only where there is one plan and every room name stays with it. Anything less and the sheet stays unread."""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any, Optional

# a small building's own plan, titled by what the building is
SMALL_BUILDING_PLAN_RE = re.compile(r"(?:(?:PROPOSED|NEW|EXISTING) )?(?:SHED|GARAGE|CARPORT|POOL ?HOUSE|CABANA|WORKSHOP|STUDIO|GRANNY FLAT|OUTBUILDING|STABLES?)(?: FLOOR)? PLAN")
_PLAN_RE = re.compile(r"\bFLOOR\s*PLAN$|^PLAN$|^" + SMALL_BUILDING_PLAN_RE.pattern + "$")
_OTHER_RE = re.compile(r"\b(?:ELEVATIONS?|SECTIONS?|DETAILS?|PERSPECTIVE|SITE\s*PLAN|ROOF\s*PLAN)(?:\s+[A-Z0-9-]{1,3})?$")
# a building's own name, or a note on a material ("Aluminium Powder Coated")
_NO_ROOM_RE = re.compile(r"HOUSE|ALUMIN|COATED|\bCLAD|SHEET|STEEL|TIMBER")
LONGEST_TITLE = 34
LEAST_STRIP_PT = 14.0                # 5 mm of paper
LEAST_DRAWING_PT = 40.0
TITLE_BLOCK_FROM = 0.88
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
            plans.append((text, box))
        elif room_name_re.search(text) and len(text) <= 24 and not _NO_ROOM_RE.search(text):
            rooms.append(box)
    # the title block says the plan's title again
    block = [(t, b) for t, b in plans if b[1] >= TITLE_BLOCK_FROM * high or b[0] >= TITLE_BLOCK_FROM * wide]
    under = [(t, b) for t, b in plans if (t, b) not in block]
    plans = [b for _t, b in under + [(t, b) for t, b in block if t not in {u for u, _b in under}]]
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
    drawn = list(inked)
    # a line of a note runs over the gap between two drawings; a title, tag or size stands with its own
    inked += [_on_sheet(t["bbox"], turn) for t in tokens if len(" ".join(str(t["text"]).split())) <= LONGEST_TITLE]
    kept = [0.0, 0.0, wide, high]
    while others:
        cut = _widest_cut(kept, plans, rooms, others, inked, drawn)
        if cut is None:
            return None
        kept = cut
        others = [o for o in others if _inside(o, kept)]
    return _on_sheet(kept, back)


def _inside(box, part) -> bool:
    return part[0] <= (box[0] + box[2]) / 2 <= part[2] and part[1] <= (box[1] + box[3]) / 2 <= part[3]


def _widest_cut(kept, plans, rooms, others, inked, drawn):
    """What is left after the widest blank strip that takes off another drawing with its title, and nothing of the plan's."""
    here, best = [b for b in inked if _inside(b, kept)], None
    for k in (0, 1):
        ours_lo, ours_hi = min(b[k] for b in (*plans, *rooms)), max(b[k + 2] for b in (*plans, *rooms))
        at, strips = kept[k], []
        for a, b in sorted((b[k], b[k + 2]) for b in here):
            if a - at >= LEAST_STRIP_PT:
                strips.append((a - at, (a + at) / 2))
            at = max(at, b)
        for width, cut in strips:
            rest, off = list(kept), list(kept)
            if cut >= ours_hi:
                rest[k + 2] = off[k] = cut
            elif cut <= ours_lo:
                rest[k] = off[k + 2] = cut
            else:
                continue
            ink = [b for b in drawn if _inside(b, off)]
            # a title is never parted from what it names: its drawing goes with it
            if not any(_inside(o, off) for o in others) or not ink or min(max(b[n + 2] for b in ink) - min(b[n] for b in ink) for n in (0, 1)) < LEAST_DRAWING_PT:
                continue
            if best is None or width > best[0]:
                best = (width, rest)
    return best and best[1]


def lettering_kept_as_text(page: Any) -> list[dict[str, Any]]:
    """Each line of lettering the file holds as text. A reader of pictures may miss a title; the file does not."""
    from pb_page_lettering import page_lettering
    lines = [(" ".join("".join(str(s.get("text") or "") for s in line.get("spans") or ()).split()), line["bbox"])
             for block in page_lettering(page).get("blocks") or () for line in block.get("lines") or ()]
    return [{"text": text, "bbox": tuple(box)} for text, box in lines if text]


def small_building_beside_its_elevations(tokens: Sequence[Mapping[str, Any]]) -> bool:
    """Whether a sheet titled only "Shed Plan" also draws the shed's elevations."""
    said = [" ".join(str(t["text"]).upper().split()) for t in tokens]
    return any(SMALL_BUILDING_PLAN_RE.fullmatch(t) for t in said) and any(len(t) <= LONGEST_TITLE and _OTHER_RE.search(t) for t in said)


def within(box: Sequence[float], part: Sequence[float]) -> bool:
    return part[0] <= (float(box[0]) + float(box[2])) / 2 <= part[2] and part[1] <= (float(box[1]) + float(box[3])) / 2 <= part[3]


__all__ = ["SMALL_BUILDING_PLAN_RE", "plan_part_of_sheet", "small_building_beside_its_elevations", "within"]
