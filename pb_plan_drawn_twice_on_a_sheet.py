"""An American sheet often draws one floor plan twice, side by side: one with the sizes on it, one with the room names.

Read as they stand, the house is measured twice, once with no names and once with no sizes. Here the names are put on the plan with the
sizes, at the same spot in each room, and the second drawing is taken off the temporary copy. Nothing happens unless the linework of the
two is the same: the walls of one, moved across the sheet, fall on the walls of the other.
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
ROUND_IT_PT = 30.0                     # door swings and steps outside the walls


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


def names_onto_the_plan_with_sizes(page: Any, lines: Sequence[dict[str, Any]], is_room: Callable[[str], bool],
                                   write: Callable[[Any, dict[str, Any], str], None]) -> Optional[dict[str, Any]]:
    """Put the named plan's lettering on the plan with sizes and take the named plan off ``page``. None, and nothing touched, if there are not two."""
    import fitz

    said = [(" ".join(line["text"].upper().split()), line) for line in lines]
    sized = [line["bbox"] for text, line in said if _WITH_SIZES_RE.fullmatch(text)]
    named = [line["bbox"] for text, line in said if _WITH_NAMES_RE.fullmatch(text)]
    if len(sized) != 1 or len(named) != 1:
        return None
    rooms = [line["bbox"] for text, line in said if is_room(text)]
    if len(rooms) < 3:
        return None
    strokes = _strokes(page.get_drawings())
    # the named plan is the linework round the room names, wherever its title stands
    reach = _round(rooms)
    wide, high = max(reach[2] - reach[0], reach[3] - reach[1]), max(reach[2] - reach[0], reach[3] - reach[1])
    here = (reach[0] - wide, reach[1] - high, reach[2] + wide, reach[3] + high)
    near = [s for s in strokes if here[0] <= s[0] and here[1] <= s[1] and s[2] <= here[2] and s[3] <= here[3]]
    found = _the_move(near, strokes, (reach[2] - reach[0], reach[3] - reach[1]))
    if found is None:
        return None
    dx, dy, same = found
    plan = _round(same)
    inside = [s for s in near if _middle_in(s, plan)]
    other = (plan[0] + dx, plan[1] + dy, plan[2] + dx, plan[3] + dy)
    apart = other[2] <= plan[0] or other[0] >= plan[2] or other[3] <= plan[1] or other[1] >= plan[3]
    if (not apart or len(same) < SAME_SHARE * len(inside) or not all(_middle_in(r, plan) for r in rooms)
            or any(is_room(text) and _middle_in(line["bbox"], other) for text, line in said)):
        return None
    there = {(text, round((b[0] + b[2]) / 2), round((b[1] + b[3]) / 2)) for text, line in said for b in (line["bbox"],) if _middle_in(b, other)}

    def already(text: str, b: Sequence[float]) -> bool:
        x, y = (b[0] + b[2]) / 2 + dx, (b[1] + b[3]) / 2 + dy
        return any(text == t and abs(x - u) <= ROUND_IT_PT and abs(y - v) <= ROUND_IT_PT for t, u, v in there)

    moved = [line for text, line in said if _middle_in(line["bbox"], plan) and re.search(r"[A-Z]{2}", text) and not already(text, line["bbox"])]
    off = fitz.Rect(plan[0] - ROUND_IT_PT, plan[1] - ROUND_IT_PT, plan[2] + ROUND_IT_PT, plan[3] + ROUND_IT_PT)
    if off.intersects(fitz.Rect(*other)):
        off = fitz.Rect(*plan)
    page.add_redact_annot(off, fill=False, cross_out=False)
    page.add_redact_annot(fitz.Rect(*named[0]), fill=False, cross_out=False)          # its title names nothing now
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED)
    for line in moved:
        x0, y0, x1, y1 = line["bbox"]
        write(page, {**line, "bbox": (x0 + dx, y0 + dy, x1 + dx, y1 + dy)}, line["text"].strip())
    return {"moved_by_pt": (dx, dy), "strokes_the_same": len(same), "words_moved": len(moved)}


__all__ = ["names_onto_the_plan_with_sizes"]
