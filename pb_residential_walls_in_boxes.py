"""A length of wall drawn as one closed box, given as the four lines it is made of.

The page reader hands a box back as one four-cornered shape, not as lines, so a wall drawn that way showed no face and no end
to whatever looks for the gaps between walls. A box filled solid is already read as solid wall, and a box with a line running
down the middle of it is a window in its frame, which stays a box.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

WALL_LINE_PT = 0.5
THICK_MM = (60.0, 330.0)
SHORTEST_MM = 200.0
SQUARE_PT = 0.1
INSIDE_MM, RUNS_SHARE = 15.0, 0.8


def _corners(item) -> list[tuple[float, float]] | None:
    if item[0] == "qu":
        q = item[1]
        ring = [(float(c[0]), float(c[1])) for c in (q[0], q[1], q[3], q[2])]
    elif item[0] == "re":
        x0, y0, x1, y1 = (float(v) for v in tuple(item[1])[:4])
        ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    else:
        return None
    # level and upright sides only: a turned box is read with the angled walls
    return ring if all(min(abs(a[0] - b[0]), abs(a[1] - b[1])) <= SQUARE_PT for a, b in zip(ring, ring[1:] + ring[:1])) else None


def _lines_inside(box, long_way: int, lines, mm_per_pt: float) -> bool:
    """Whether a line, or a frame drawn round one, runs most of the box's length between its two faces."""
    lo, hi = box[long_way], box[long_way + 2]
    a, b = box[1 - long_way] + INSIDE_MM / mm_per_pt, box[3 - long_way] - INSIDE_MM / mm_per_pt
    return any(way == long_way and a < level < b and min(hi, q) - max(lo, p) >= RUNS_SHARE * (hi - lo) for way, level, p, q in lines)


def _level_lines(drawings) -> list[tuple[int, float, float, float]]:
    out = []
    for d in drawings:
        if not d.get("color") or d.get("type") == "f":
            continue
        for item in d.get("items") or ():
            if item[0] == "l":
                sides = [((float(item[1][0]), float(item[1][1])), (float(item[2][0]), float(item[2][1])))]
            else:
                ring = _corners(item)
                sides = list(zip(ring, ring[1:] + ring[:1])) if ring else []
            for (ax, ay), (bx, by) in sides:
                if abs(ay - by) <= SQUARE_PT < abs(ax - bx):
                    out.append((0, (ay + by) / 2, min(ax, bx), max(ax, bx)))
                elif abs(ax - bx) <= SQUARE_PT < abs(ay - by):
                    out.append((1, (ax + bx) / 2, min(ay, by), max(ay, by)))
    return out


def boxed_walls_as_lines(drawings: Sequence[Mapping[str, Any]], mm_per_pt: float | None) -> Sequence[Mapping[str, Any]]:
    """The same drawings in the same order, with every box of a wall's thickness and weight opened out into its sides."""
    import fitz

    if not mm_per_pt or mm_per_pt <= 0:
        return drawings
    out, changed, level = list(drawings), False, None
    for n, d in enumerate(drawings):
        colour = d.get("color")
        if not colour or d.get("type") == "f" or d.get("fill") and min(d["fill"]) < 0.95 or float(d.get("width") or 0.0) < WALL_LINE_PT or sum(colour) / len(colour) > 0.45:
            continue
        items, opened = [], False
        for item in d.get("items") or ():
            ring = _corners(item)
            if ring:
                xs, ys = [p[0] for p in ring], [p[1] for p in ring]
                thick, long = sorted(((max(xs) - min(xs)) * mm_per_pt, (max(ys) - min(ys)) * mm_per_pt))
                wall = THICK_MM[0] <= thick <= THICK_MM[1] and long >= SHORTEST_MM
                if wall:
                    level = _level_lines(drawings) if level is None else level
                    box = (min(xs), min(ys), max(xs), max(ys))
                    wall = not _lines_inside(box, 0 if box[2] - box[0] >= box[3] - box[1] else 1, level, mm_per_pt)
                    if not wall and item[0] == "qu":              # a plain box, whichever way its corners were drawn round
                        items.append(("re", fitz.Rect(*box), 1))
                        opened = True
                        continue
                if wall:
                    items += [("l", fitz.Point(a), fitz.Point(b)) for a, b in zip(ring, ring[1:] + ring[:1])]
                    opened = True
                    continue
            items.append(item)
        if opened:
            out[n], changed = dict(d, items=items), True
    return out if changed else drawings


# fine enough that the three close lines of a window frame stay three lines and not one dark band
LEAF_OF_WALL_MM, PIXELS_IN_A_LEAF = 60.0, 24
WALL_TONE = 200


def less_the_piers(found: Mapping[str, Any], page: Any, mm_per_pt: float | None) -> dict[str, Any]:
    """The openings without any "window" that is a pier between two windows: wall shows solid from one end of it to the other.

    Looked at as the sheet shows it, since a wall can be filled under a window and covered or clipped there."""
    import fitz
    import numpy as np

    rows = found.get("openings") or []
    glazed = [o for o in rows if o.get("gap_kind") == "glazed" and len(o.get("bounds_pdf_pts") or ()) == 4]      # only asked of a sheet whose boxed walls were opened
    if not glazed or not mm_per_pt or mm_per_pt <= 0:
        return dict(found)
    zoom = PIXELS_IN_A_LEAF * mm_per_pt / LEAF_OF_WALL_MM

    def pier(o) -> bool:
        box = (fitz.Rect(*o["bounds_pdf_pts"]) * page.rotation_matrix).normalize()
        picture = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=box, alpha=False)
        ink = np.frombuffer(picture.samples, np.uint8).reshape(picture.height, picture.stride)[:, :picture.width * 3].reshape(picture.height, picture.width, 3)
        if not ink.size:
            return False
        solid = (ink.max(axis=2) <= WALL_TONE) & (ink.max(axis=2).astype(int) - ink.min(axis=2) <= 12)
        solid = solid if picture.width >= picture.height else solid.T
        for share in (0.1, 0.3, 0.5, 0.7, 0.9):
            run = best = 0
            for dark in solid[:, int(share * solid.shape[1])]:
                run = run + 1 if dark else 0
                best = max(best, run)
            if best < 0.9 * PIXELS_IN_A_LEAF:
                return False
        return True

    gone = {id(o) for o in glazed if pier(o)}
    return dict(found, openings=[o for o in rows if id(o) not in gone]) if gone else dict(found)


__all__ = ["boxed_walls_as_lines", "less_the_piers"]
