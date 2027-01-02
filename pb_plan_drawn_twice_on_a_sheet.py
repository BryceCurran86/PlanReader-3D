"""An American sheet often draws one floor plan twice, side by side: one with the sizes on it, one with the room names.

Read as they stand, the house is measured twice, once with no names and once with no sizes. Here the door and window sizes are put on the
named plan, each at its own opening, and the plan they came from is taken off the temporary copy: its dimension lines run through the
rooms. Nothing happens unless the linework of the two is the same (the walls of one, moved across the sheet, fall on the walls of the
other) and the dimensions about to go have shown that the scale printed on the sheet is right.
"""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Optional

Box = tuple[float, float, float, float]

_WITH_SIZES_RE = re.compile(r"(?:\w+ ){0,3}?DIMENSION(?:ED|S|AL)?(?: \w+){0,2} PLAN|(?:\w+ ){0,3}?FLOOR PLAN ?[-:]? ?DIMENSIONS?")
_WITH_NAMES_RE = re.compile(r"(?:(?:PROPOSED|NEW|GROUND|MAIN|FIRST|SECOND|UPPER|LOWER|\d(?:ST|ND)|LEVEL \d) )*FLOOR PLAN")
SHORTEST_PT, GRID_PT = 12.0, 0.5
FEWEST_THE_SAME = 25                   # strokes that fall on each other
SAME_SHARE = 0.55                      # of the strokes of the named plan, which has furniture besides its walls
ROUND_IT_PT = 40.0                     # sizes, door swings and steps outside the walls
A_GAP_PT, FURTHEST_PT = 20.0, 240.0    # dimension lines stand in rows round the plan
LINE_ENDS_PT = 24.0                    # clearing goes by whole lines, and counts their pointed ends as well; the other plan is 40 off
_AN_OPENING_RE = re.compile(r"(?:\d{3,4}x\d{3,4}(?: [A-Z/.]{1,8})? ?){1,3}|[WD]-?\d{1,3}[A-Z]?")
_ANOTHER_DRAWING_RE = re.compile(r"(?:[A-Z/]+ ){0,2}?(?:ROOF|ELECTRICAL|LIGHTING|CEILING|FRAMING|FOUNDATION|MECHANICAL|PLUMBING|SITE|POWER) PLAN")
RULE_SHARE, RULE_PT = 0.3, 3.0         # the lines between the panels of a sheet run most of the way across it
_PRINTED_SCALE_RE = re.compile(r"\b1:(\d{2,3})\b")


def _strokes(drawings: Sequence[Mapping[str, Any]]) -> list[Box]:
    """The straight level and upright strokes, and the sides of boxes."""
    out: set[Box] = set()
    for path in drawings:
        for item in path.get("items") or ():
            if item[0] == "l":
                ends = [(item[1].x, item[1].y, item[2].x, item[2].y)]
            elif item[0] == "re":
                r = item[1]
                ends = [(r.x0, r.y0, r.x1, r.y0), (r.x0, r.y1, r.x1, r.y1), (r.x0, r.y0, r.x0, r.y1), (r.x1, r.y0, r.x1, r.y1)]
            else:
                continue
            for x0, y0, x1, y1 in ends:
                if min(abs(x1 - x0), abs(y1 - y0)) <= 0.1 and max(abs(x1 - x0), abs(y1 - y0)) >= SHORTEST_PT:
                    out.add((round(min(x0, x1), 1), round(min(y0, y1), 1), round(max(x0, x1), 1), round(max(y0, y1), 1)))
    return sorted(out)


def _the_move(named: Sequence[Box], sized: Sequence[Box], least: tuple[float, float]) -> Optional[tuple[float, float, list[Box]]]:
    """How far the named plan stands from the one with sizes, and its strokes that fall on the other's; None unless most of them do."""
    by_size: dict[tuple[int, int], list[Box]] = {}
    for s in sized:
        by_size.setdefault((round((s[2] - s[0]) / GRID_PT), round((s[3] - s[1]) / GRID_PT)), []).append(s)
    votes: Counter = Counter()
    for s in named:
        for t in by_size.get((round((s[2] - s[0]) / GRID_PT), round((s[3] - s[1]) / GRID_PT)), ()):
            if abs(t[0] - s[0]) >= least[0] or abs(t[1] - s[1]) >= least[1]:             # clear of itself
                votes[(round((t[0] - s[0]) / GRID_PT), round((t[1] - s[1]) / GRID_PT))] += 1
    if not votes:
        return None
    (gx, gy), _n = votes.most_common(1)[0]
    dx, dy = gx * GRID_PT, gy * GRID_PT
    same = [s for s in named if any(abs(s[0] + dx - t[0]) <= 2 * GRID_PT and abs(s[1] + dy - t[1]) <= 2 * GRID_PT and abs(s[2] + dx - t[2]) <= 2 * GRID_PT
                                    and abs(s[3] + dy - t[3]) <= 2 * GRID_PT for t in sized)]
    return (dx, dy, same) if len(same) >= FEWEST_THE_SAME else None


def _round(boxes: Sequence[Box]) -> Box:
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def _middle_in(box: Sequence[float], part: Box) -> bool:
    return part[0] <= (box[0] + box[2]) / 2 <= part[2] and part[1] <= (box[1] + box[3]) / 2 <= part[3]


def _with_its_dimensions(plan: Box, inked: Sequence[Sequence[float]], keep: Box) -> Box:
    """The plan's box grown over the rows of dimensions round it, never on to the plan that stays."""
    most = (plan[0] - FURTHEST_PT, plan[1] - FURTHEST_PT, plan[2] + FURTHEST_PT, plan[3] + FURTHEST_PT)
    meets = lambda a, b, g=0.0: a[0] - g < b[2] and a[2] + g > b[0] and a[1] - g < b[3] and a[3] + g > b[1]
    box, left = plan, [b for b in inked if most[0] <= b[0] and most[1] <= b[1] and b[2] <= most[2] and b[3] <= most[3]]
    while True:
        new, rest = box, []
        for b in left:
            grown = (min(new[0], b[0]), min(new[1], b[1]), max(new[2], b[2]), max(new[3], b[3]))
            if meets(new, b, A_GAP_PT) and not meets(grown, keep):
                new = grown
            else:
                rest.append(b)
        if new == box:
            return box
        box, left = new, rest


def other_panels(strokes: Sequence[Box], titles: Sequence[Box], plan: Box, sheet: Box) -> list[Box]:
    """The panels of a sheet ruled into panels that hold another titled drawing, where the plan has one to itself; none if it has not."""
    wide, high = sheet[2] - sheet[0], sheet[3] - sheet[1]
    across = [s for s in strokes if s[3] - s[1] <= 0.2 and s[2] - s[0] >= RULE_SHARE * wide]
    down = [s for s in strokes if s[2] - s[0] <= 0.2 and s[3] - s[1] >= RULE_SHARE * high]

    def panel(box: Sequence[float]) -> Optional[Box]:
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        left = [s[0] for s in down if s[1] <= y <= s[3] and s[0] <= x]
        right = [s[0] for s in down if s[1] <= y <= s[3] and s[0] > x]
        above = [s[1] for s in across if s[0] <= x <= s[2] and s[1] <= y]
        below = [s[1] for s in across if s[0] <= x <= s[2] and s[1] > y]
        return (max(left), max(above), min(right), min(below)) if left and right and above and below else None

    own = panel(plan)
    if own is None or not (own[0] <= plan[0] and own[1] <= plan[1] and plan[2] <= own[2] and plan[3] <= own[3]):
        return []
    found = {p for t in titles if (p := panel(t)) is not None and p != own}
    clear = all(min(p[2], own[2]) - max(p[0], own[0]) <= 0.5 or min(p[3], own[3]) - max(p[1], own[1]) <= 0.5 for p in found)
    return sorted(found) if clear else []


def sizes_onto_the_named_plan(page: Any, lines: Sequence[dict[str, Any]], is_room: Callable[[str], bool],
                              write: Callable[[Any, dict[str, Any], str], None]) -> Optional[dict[str, Any]]:
    """Put the door and window sizes of the dimensioned plan on the named one and take the dimensioned plan off ``page``.

    None, and nothing touched, if there are not two of the same plan, or the scale is not both printed and borne out by the dimensions."""
    import fitz

    from pb_imperial_sheets import set_drawn_in_feet
    from pb_residential_scale_chains import TOLERANCE, scale_from_chains

    said = [(" ".join(line["text"].split()), line) for line in lines]
    sized = [line["bbox"] for text, line in said if _WITH_SIZES_RE.fullmatch(text.upper())]
    named = [line["bbox"] for text, line in said if _WITH_NAMES_RE.fullmatch(text.upper())]
    if len(sized) != 1 or len(named) != 1:
        return None
    rooms = [line["bbox"] for text, line in said if is_room(text.upper())]
    if len(rooms) < 3:
        return None
    drawings = page.get_drawings()
    strokes = _strokes(drawings)
    # the named plan is the linework round the room names, wherever its title stands
    reach = _round(rooms)
    far = max(reach[2] - reach[0], reach[3] - reach[1])
    near = [s for s in strokes if reach[0] - far <= s[0] and reach[1] - far <= s[1] and s[2] <= reach[2] + far and s[3] <= reach[3] + far]
    found = _the_move(near, strokes, (reach[2] - reach[0], reach[3] - reach[1]))
    if found is None:
        return None
    dx, dy, same = found
    plan = _round(same)
    other = (plan[0] + dx, plan[1] + dy, plan[2] + dx, plan[3] + dy)
    apart = other[2] <= plan[0] or other[0] >= plan[2] or other[3] <= plan[1] or other[1] >= plan[3]
    if (not apart or len(same) < SAME_SHARE * len([s for s in near if _middle_in(s, plan)]) or not all(_middle_in(r, plan) for r in rooms)):
        return None
    with set_drawn_in_feet():
        scale = scale_from_chains([(str(w[4]), tuple(w[:4])) for w in page.get_text("words")], drawings)
    printed = {int(m.group(1)) for text, _line in said for m in _PRINTED_SCALE_RE.finditer(text)}
    if scale is None or not any(abs(scale["mm_per_pt"] / (25.4 / 72.0 * n) - 1.0) <= TOLERANCE for n in printed):
        return None

    round_it = (other[0] - ROUND_IT_PT, other[1] - ROUND_IT_PT, other[2] + ROUND_IT_PT, other[3] + ROUND_IT_PT)
    there = [(text, (b[0] + b[2]) / 2 + dx, (b[1] + b[3]) / 2 + dy) for text, line in said for b in (line["bbox"],)]

    def already(text: str, b: Sequence[float]) -> bool:
        x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        return any(text == t and abs(x - u) <= ROUND_IT_PT and abs(y - v) <= ROUND_IT_PT for t, u, v in there)

    moved = [(text, line) for text, line in said if _AN_OPENING_RE.fullmatch(text) and _middle_in(line["bbox"], round_it) and not already(text, line["bbox"])]
    inked = [tuple(d["rect"]) for d in drawings if d.get("rect") is not None] + [line["bbox"] for _text, line in said]
    off = _with_its_dimensions(other, inked, (plan[0] - ROUND_IT_PT, plan[1] - ROUND_IT_PT, plan[2] + ROUND_IT_PT, plan[3] + ROUND_IT_PT))
    sheet = page.rect * page.derotation_matrix
    sheet.normalize()
    others = other_panels(strokes, [line["bbox"] for text, line in said if _ANOTHER_DRAWING_RE.fullmatch(text.upper())], plan, tuple(sheet))
    page.add_redact_annot(fitz.Rect(*off) + (-LINE_ENDS_PT, -LINE_ENDS_PT, LINE_ENDS_PT, LINE_ENDS_PT), fill=False, cross_out=False)
    page.add_redact_annot(fitz.Rect(*sized[0]), fill=False, cross_out=False)          # its title names nothing now
    for panel in others:                            # a roof or electrical plan in a panel of its own is not part of the floor plan
        page.add_redact_annot(fitz.Rect(*panel) + (RULE_PT, RULE_PT, -RULE_PT, -RULE_PT), fill=False, cross_out=False)
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED)
    for text, line in moved:
        x0, y0, x1, y1 = line["bbox"]
        write(page, {**line, "bbox": (x0 - dx, y0 - dy, x1 - dx, y1 - dy)}, text)
    return {"moved_by_pt": (-dx, -dy), "strokes_the_same": len(same), "sizes_moved": len(moved), "scale_by_its_dimensions": round(scale["mm_per_pt"], 5),
            "other_panels_cleared": len(others)}


__all__ = ["other_panels", "sizes_onto_the_named_plan"]
