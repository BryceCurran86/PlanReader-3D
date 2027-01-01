"""Which swings a plan draws are no doorway: a robe's, pantry's or fridge's door, or the curve of a car's bonnet.

A door's curve comes with its leaf, a straight line from the hinge; a bonnet, a tree or a section marker has none. A cupboard's doors shut
along its own front line, with its back a cupboard's depth behind. Everything here only says which of the swings that found no opening were never one; a swing that did is left alone.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

CUPBOARD_DEPTH_MM = (280.0, 800.0)
CUPBOARD_LEAF_MM = 950.0
WALL_MM = (70.0, 270.0)
CARCASS_INK = 0.55
SQUARE = 0.05                    # rise over run, for lines taken as level with the leaf
SIDE_OFF_THE_HINGE_MM = 70.0
SCREEN_GLASS_MM = 15.0           # each way's swing can be drawn from its own side of the glass
SMALL_LEAF_MM = 700.0
SMALL_PART_OPEN_MM = 705.0       # a room's door is 720 or more; drawing rounds a 700 leaf up or down a little
DASHED_LEAF = 0.3                # a dashed leaf is a good part gaps; the cupboard behind it is what proves it
LEAF_MM = 60.0                   # a leaf is drawn on the hinge, or its own thickness off it


def _lines(drawings: Sequence[Mapping[str, Any]], dashed: bool = False):
    import numpy as np

    out = []
    for d in drawings:
        if d.get("color") is None and d.get("fill") is None or not dashed and str(d.get("dashes") or "[] 0") not in ("[] 0", ""):
            continue
        ink = d.get("color") if d.get("color") is not None else d.get("fill")
        if min(ink) > (0.9 if dashed else CARCASS_INK):         # floor tiles are ruled in pale grey
            continue
        for i in d.get("items") or ():
            if i[0] == "l":
                out.append((i[1][0], i[1][1], i[2][0], i[2][1]))
            elif i[0] in ("re", "qu"):
                r = i[1] if i[0] == "re" else i[1].rect
                out += [(r.x0, r.y0, r.x1, r.y0), (r.x0, r.y1, r.x1, r.y1), (r.x0, r.y0, r.x0, r.y1), (r.x1, r.y0, r.x1, r.y1)]
    return np.array(out, dtype=float).reshape(-1, 4)


def _on_axis(lines, at, way, mm: float, reach_mm: float):
    """The lines near ``at`` as (from, to) along ``way`` and (from, to) across it, in millimetres."""
    import numpy as np

    k = mm
    rel = (lines - np.array([*at, *at])) * k
    along = np.stack([rel[:, 0] * way[0] + rel[:, 1] * way[1], rel[:, 2] * way[0] + rel[:, 3] * way[1]], axis=1)
    across = np.stack([-rel[:, 0] * way[1] + rel[:, 1] * way[0], -rel[:, 2] * way[1] + rel[:, 3] * way[0]], axis=1)
    near = (along.min(axis=1) <= reach_mm) & (along.max(axis=1) >= -reach_mm) & (across.min(axis=1) <= reach_mm) & (across.max(axis=1) >= -reach_mm)
    return np.sort(along[near], axis=1), across[near]


def _covered(along, keep, length: float) -> float:
    """The share of 0..length that the kept lines cover between them."""
    done, reach = 0.0, 0.0
    for lo, hi in sorted((max(float(x), 0.0), min(float(y), length)) for x, y in along[keep]):
        if hi > reach:
            done += hi - max(lo, reach)
            reach = hi
    return done / length


def _squared(way):
    """The way itself, or level or upright when it is within a dash or so of it: a dashed curve can start or stop short."""
    if max(abs(way[0]), abs(way[1])) < 0.975:
        return way
    return (math.copysign(1.0, way[0]), 0.0) if abs(way[0]) > abs(way[1]) else (0.0, math.copysign(1.0, way[1]))


def _leaf_drawn(lines, hinge, way, leaf_mm: float, mm: float, share: float = 0.5) -> bool:
    import numpy as np

    along, across = _on_axis(lines, hinge, way, mm, 1.2 * leaf_mm)
    if not len(along):
        return False
    level = np.abs(across[:, 1] - across[:, 0]) <= np.maximum(SQUARE * (along[:, 1] - along[:, 0]), 5.0)
    return _covered(along, level & (np.abs(across.mean(axis=1)) <= LEAF_MM), leaf_mm) >= share


def _cupboard(lines, hinge, way, leaf_mm: float, open_side: float, mm: float) -> bool:
    import numpy as np

    along, across = _on_axis(lines, hinge, way, mm, 1000.0)
    if not len(along):
        return False
    run, rise = along[:, 1] - along[:, 0], np.abs(across[:, 1] - across[:, 0])
    level = rise <= SQUARE * np.maximum(run, 1.0)
    behind = -math.copysign(1.0, open_side) * across.mean(axis=1)
    if _covered(along, level & (np.abs(behind) <= 60.0), leaf_mm) < 0.85:
        return False
    sills = level & (np.abs(behind) >= WALL_MM[0]) & (np.abs(behind) <= WALL_MM[1])      # the wall's other face carried across: a doorway with its sill drawn
    if any(_covered(along, sills & (np.abs(behind - at) <= 15.0), leaf_mm) >= 0.85 for at in behind[sills]):
        return False
    backs = level & (behind >= CUPBOARD_DEPTH_MM[0]) & (behind <= CUPBOARD_DEPTH_MM[1])
    # and a side of it runs back from the hinge; a doorway's jamb is only as deep as its wall
    side = (run <= np.maximum(SQUARE * rise, 5.0)) & (np.abs(along.mean(axis=1)) <= SIDE_OFF_THE_HINGE_MM)
    deep = np.sort(-math.copysign(1.0, open_side) * across, axis=1)
    return any(_covered(along, backs & (np.abs(behind - at) <= 15.0), leaf_mm) >= 0.85 and _covered(deep, side, float(at)) >= 0.8
               for at in np.unique(np.round(behind[backs], 0)))


def told_apart(arcs: Sequence[Any], drawings: Sequence[Mapping[str, Any]], mm_per_pt: float) -> dict[int, str]:
    """By place in ``arcs``: "cupboard_door", "pivot_screen", "small_part_open_leaf" (one or the other), or "no_leaf_drawn" for a curve that is no door at all."""
    if not arcs:
        return {}
    solid, every = _lines(drawings), _lines(drawings, dashed=True)
    out: dict[int, str] = {}
    for k, a in enumerate(arcs):
        leaf = a.radius_pt * mm_per_pt
        ways = [((e[0] - a.centre[0]) / a.radius_pt, (e[1] - a.centre[1]) / a.radius_pt) for e in (a.start, a.end)]
        square, small = [_squared(w) for w in ways], leaf <= SMALL_LEAF_MM
        if not getattr(a, "part_open", False) and not any(_leaf_drawn(every, a.centre, w, leaf, mm_per_pt) for w in (*ways, *(square if small else ()))):
            out[k] = "no_leaf_drawn"
        elif leaf <= CUPBOARD_LEAF_MM and any(                    # a doorway is open where its leaf shuts: the one line there is the leaf itself
                _leaf_drawn(every, a.centre, o, leaf, mm_per_pt, DASHED_LEAF if small else 0.5) and _cupboard(solid, a.centre, way, leaf, -(o[0]) * way[1] + o[1] * way[0], mm_per_pt)
                for pair in (ways, square)[:2 if small else 1] for way, o in (pair, pair[::-1])):
            out[k] = "cupboard_door"
    # a leaf drawn swinging both ways off one pivot is a glass screen's; a doorway's leaf is hung to swing one way
    for k, a in enumerate(arcs):
        if k not in out and any(b is not a and math.dist(a.centre, b.centre) * mm_per_pt <= SCREEN_GLASS_MM and abs(a.radius_pt - b.radius_pt) <= 0.03 * a.radius_pt
                                and math.dist(a.mid, b.mid) > 0.5 * a.radius_pt for b in arcs):
            out[k] = "pivot_screen"
    # the rest of a row of doors along one front: the same leaf, a leaf or two along
    grown = True
    while grown:
        grown = False
        for k, a in enumerate(arcs):
            if k in out:
                continue
            for j in [j for j, why in out.items() if why == "cupboard_door"]:
                b = arcs[j]
                dx, dy = sorted((abs(a.centre[0] - b.centre[0]), abs(a.centre[1] - b.centre[1])))
                if abs(a.radius_pt - b.radius_pt) <= 0.03 * b.radius_pt and dx * mm_per_pt <= 30.0 and dy <= 2.15 * b.radius_pt:
                    out[k], grown = "cupboard_door", True
                    break
    for k, a in enumerate(arcs):
        if k not in out and getattr(a, "part_open", False) and a.radius_pt * mm_per_pt <= SMALL_PART_OPEN_MM:
            out[k] = "small_part_open_leaf"      # too narrow for a room, in no wall, standing ajar: a kitchen cupboard's or a shower's
    return out


LARGEST_BATHROOM_M2 = 15.0
SCREEN_RUNS_ON_MM, PAST_THE_GLASS_MM = 200.0, 300.0


def shower_screens(abstained: Sequence[Mapping[str, Any]], regions: Sequence[Mapping[str, Any]], drawings: Sequence[Mapping[str, Any]], mm_per_pt: float) -> list[dict[str, Any]]:
    """The swings left over, with a shower screen's own door named: it shuts in line with a thin screen, with one bathroom's floor on both sides.

    A bathroom's real door shuts on the edge of the room, in line with a wall that has two faces or is filled."""
    import numpy as np
    from shapely.geometry import Point, Polygon

    from pb_residential_drawn_toilets import WET_ROOM_RE

    left = [x for x in abstained or () if x.get("reason") == "no_unique_wall_gap_for_closed_leaf" and x.get("swing_ends_pdf_pts")]
    baths = [Polygon(r["polygon_pdf_pts"]).buffer(60.0 / mm_per_pt) for r in regions or () if mm_per_pt and len(r.get("polygon_pdf_pts") or ()) >= 3
             and WET_ROOM_RE.search(str(r.get("display_name") or "")) and float(r.get("area_m2") or 0.0) <= LARGEST_BATHROOM_M2]
    if not left or not baths:
        return [dict(x) for x in abstained or ()]
    lines, walls = _lines(drawings, dashed=True), _lines(drawings)          # tiles are ruled in pale grey: they are no wall's face

    def screen(x) -> bool:
        c, ends = x["centre_pdf_pts"], x["swing_ends_pdf_pts"]
        r = math.dist(c, ends[0])
        ways = [((e[0] - c[0]) / r, (e[1] - c[1]) / r) for e in ends]
        for shut, open_ in (ways, ways[::-1]):
            at = lambda along, across: Point(*(c[k] + shut[k] * along * r + open_[k] * across / mm_per_pt for k in (0, 1)))
            if not any(all(b.contains(at(s, d)) for s in (0.35, 0.65) for d in (PAST_THE_GLASS_MM, -PAST_THE_GLASS_MM)) for b in baths):
                continue
            leaf = r * mm_per_pt
            for start, way in ((ends[0] if shut is ways[0] else ends[1], shut), (c, (-shut[0], -shut[1]))):      # past the latch, or behind the hinge
                along, across = _on_axis(lines, start, way, mm_per_pt, 1.2 * leaf)
                if not len(along):
                    continue
                level, off = np.abs(across[:, 1] - across[:, 0]) <= 5.0, np.abs(across.mean(axis=1))
                if _covered(along, level & (off <= LEAF_MM), SCREEN_RUNS_ON_MM) < 0.9:
                    continue
                along, across = _on_axis(walls, start, way, mm_per_pt, 1.2 * leaf)
                level, off = np.abs(across[:, 1] - across[:, 0]) <= 5.0, np.abs(across.mean(axis=1))
                if _covered(along, level & (off > LEAF_MM) & (off <= WALL_MM[1]), SCREEN_RUNS_ON_MM) < 0.5:
                    return True
        return False

    return [dict(x, reason="shower_screen") if any(x is y for y in left) and screen(x) else dict(x) for x in abstained]


__all__ = ["shower_screens", "told_apart"]
