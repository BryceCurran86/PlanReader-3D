"""Doorways known by their frames: a small block drawn at the hinge and its twin at the latch, a leaf apart.

Where the walls beside a door are missing, uneven or end at a corner, the frame still says where the doorway is and how wide.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

BLOCK_ALONG_MM = (18.0, 95.0)
BLOCK_ACROSS_MM = (60.0, 330.0)
MEETS_MM = 15.0                  # the swing starts and ends on the blocks' own corners
REBATE_MM = 25.0                 # a leaf shuts into the rebate of a frame drawn with one, a little past its face
SAME_SIZE_MM = 12.0
WIDTH_AGREES_MM = 45.0           # the leaf as drawn against the width printed in its doorway
PAST_THE_LATCH_MM = (40.0, 80.0, 160.0, 260.0)
BEHIND_THE_HINGE_MM = (220.0, 330.0)     # further than any wall is thick: the wall runs on, it is not only crossed
LEAST_BESIDE_MM = 300.0          # less than this left of a wider gap is packing, not glass


def _blocks(drawings: Sequence[Mapping[str, Any]], mm: float) -> list[tuple[float, float, float, float]]:
    out = []
    loose: tuple[list, list] = ([], [])                      # lines drawn one by one: (level, from, to), across the page and down it
    for d in drawings:
        ink = d.get("color")
        if ink is None or min(ink) > 0.45:
            continue
        items = d.get("items") or ()
        if len(items) == 1 and items[0][0] == "l":
            (ax, ay), (bx, by) = items[0][1], items[0][2]
            if max(abs(ax - bx), abs(ay - by)) * mm <= BLOCK_ACROSS_MM[1] and min(abs(ax - bx), abs(ay - by)) <= 0.05:
                k = 0 if abs(ax - bx) >= abs(ay - by) else 1
                loose[k].append((float(ay), *sorted((float(ax), float(bx)))) if k == 0 else (float(ax), *sorted((float(ay), float(by)))))
        if not (len(items) == 1 and items[0][0] in ("re", "qu") or len(items) == 4 and all(i[0] == "l" for i in items)):
            continue
        x0, y0, x1, y1 = d["rect"]
        thin, long = sorted(((x1 - x0) * mm, (y1 - y0) * mm))
        if not (BLOCK_ALONG_MM[0] <= thin <= BLOCK_ALONG_MM[1] and BLOCK_ACROSS_MM[0] <= long <= BLOCK_ACROSS_MM[1]):
            continue
        if len(items) == 4:                                  # four lines have to close up, not cross
            ends = [(round(q[0], 1), round(q[1], 1)) for i in items for q in (i[1], i[2])]
            if len(set(ends)) != 4 or any(ends.count(e) != 2 for e in set(ends)):
                continue
        out.append((float(x0), float(y0), float(x1), float(y1)))
    return out + _of_four_lines(*loose, mm)


def _rebated(drawings: Sequence[Mapping[str, Any]], mm: float) -> list[tuple[float, float, float, float]]:
    """Frame blocks drawn with the step the leaf shuts against: one closed outline of five to eight square lines."""
    out = []
    for d in drawings:
        ink, items = d.get("color"), d.get("items") or ()
        if ink is None or min(ink) > 0.45 or not 5 <= len(items) <= 8 or any(i[0] != "l" for i in items):
            continue
        x0, y0, x1, y1 = d["rect"]
        thin, long = sorted(((x1 - x0) * mm, (y1 - y0) * mm))
        if not (BLOCK_ALONG_MM[0] <= thin <= BLOCK_ALONG_MM[1] and BLOCK_ACROSS_MM[0] <= long <= BLOCK_ACROSS_MM[1]):
            continue
        if any(min(abs(i[1][0] - i[2][0]), abs(i[1][1] - i[2][1])) > 0.05 for i in items):
            continue
        ends = [(round(q[0], 1), round(q[1], 1)) for i in items for q in (i[1], i[2])]
        if sum(ends.count(e) == 1 for e in set(ends)) in (0, 2):      # closed, or left open where it started
            out.append((float(x0), float(y0), float(x1), float(y1)))
    return out


def _of_four_lines(across: list, down: list, mm: float) -> list[tuple[float, float, float, float]]:
    """Blocks drawn as four lines, each on its own: every side runs from corner to corner, no further."""
    key = lambda level, lo, hi: (round(level, 1), round(lo, 1), round(hi, 1))
    sides, ends = {key(*s) for s in down}, {}
    for level, lo, hi in across:
        ends.setdefault((round(lo, 1), round(hi, 1)), {})[round(level, 1)] = (level, lo, hi)
    out = []
    for levels in ends.values():
        rows = sorted(levels.values())
        for i, (m, lo, hi) in enumerate(rows):
            for n, _lo, _hi in rows[i + 1:]:
                if (n - m) * mm > BLOCK_ACROSS_MM[1]:
                    break
                thin, long = sorted(((hi - lo) * mm, (n - m) * mm))
                if (BLOCK_ALONG_MM[0] <= thin <= BLOCK_ALONG_MM[1] and BLOCK_ACROSS_MM[0] <= long <= BLOCK_ACROSS_MM[1]
                        and key(lo, m, n) in sides and key(hi, m, n) in sides):
                    out.append((lo, m, hi, n))
    return out


def _at(blocks, point, axis: int, way: float, mm: float, rebated: frozenset = frozenset()):
    """The blocks whose face stands at ``point`` with the block behind it, looking along ``axis`` towards ``way``."""
    for b in blocks:
        near = (REBATE_MM if b in rebated else MEETS_MM) / mm
        along, across = (b[axis], b[axis + 2]), (b[1 - axis], b[3 - axis])
        face = along[0] if way > 0 else along[1]
        if (abs(face - point[axis]) <= near and across[0] - near <= point[1 - axis] <= across[1] + near
                and BLOCK_ALONG_MM[0] <= (along[1] - along[0]) * mm <= BLOCK_ALONG_MM[1]):
            yield b


def _twins(a, b, axis: int, mm: float) -> bool:
    return all(abs(a[k] - b[k]) * mm <= SAME_SIZE_MM for k in (1 - axis, 3 - axis)) and abs((a[axis + 2] - a[axis]) - (b[axis + 2] - b[axis])) * mm <= SAME_SIZE_MM


def _shown_as_wall(drawings: Sequence[Mapping[str, Any]], axis: int, lo: float, hi: float, m: float, n: float, frame: Sequence[Sequence[float]] = ()) -> bool:
    """Whether the uppermost fill at the middle of the place is a dark one: a wall drawn through and then whited out is a doorway.

    So is a wall drawn through first with the door's ``frame`` drawn on top of it; only a wall painted over the frame took the door out."""
    from shapely.geometry import Point, Polygon

    drawn = [k for k, d in enumerate(drawings) if d.get("color") is not None and (r := d.get("rect")) is not None
             and any(b[0] - 0.1 <= r[0] and r[2] <= b[2] + 0.1 and b[1] - 0.1 <= r[1] and r[3] <= b[3] + 0.1 for b in frame)]
    since = max(drawn, default=-1)
    for share in (0.25, 0.5, 0.75):
        spot = (lo + (hi - lo) * share, (m + n) / 2)
        x, y = spot if axis == 0 else spot[::-1]
        top = None
        for k, d in enumerate(drawings):
            fill, r = d.get("fill"), d.get("rect")
            if k < since or fill is None or r is None or not (r[0] <= x <= r[2] and r[1] <= y <= r[3]):
                continue
            items = d.get("items") or ()
            ring = [tuple(q) for i in items if i[0] == "l" for q in (i[1], i[2])]
            if any(i[0] in ("re", "qu") for i in items) or len(ring) >= 3 and Polygon(ring).buffer(0).covers(Point(x, y)):
                top = max(fill)
        if top is not None and top <= 0.75:
            return True
    return False


def doorways_in_their_frames(drawings: Sequence[Mapping[str, Any]], arcs: Sequence[Any], *, mm_per_pt: float, taken: Sequence[Sequence[float]] = ()) -> list[dict[str, Any]]:
    """A gap for each swing that starts on one frame block and ends on its twin, or for two that meet between twins."""
    if not arcs or not mm_per_pt or mm_per_pt <= 0:
        return []
    mm, blocks, rebated = mm_per_pt, _blocks(drawings, mm_per_pt), frozenset(_rebated(drawings, mm_per_pt))
    blocks += sorted(rebated)
    found: list[tuple[int, Any, Any]] = []

    def add(axis, a, b):
        if not any(axis == x and max(abs(p - q) for p, q in zip((*a, *b), (*c, *d))) * mm <= MEETS_MM for x, c, d in found):
            found.append((axis, *sorted((a, b), key=lambda k: k[axis])))

    hung: list[tuple[Any, int, float, Any, Any]] = []
    for arc in arcs:
        fits = []
        for end in (arc.start, arc.end):
            axis = 0 if abs(end[0] - arc.centre[0]) >= abs(end[1] - arc.centre[1]) else 1
            way = math.copysign(1.0, end[axis] - arc.centre[axis])
            behind = list(_at(blocks, arc.centre, axis, -way, mm, rebated))
            hung += [(arc, axis, way, end, b) for b in behind]
            fits += [(axis, a, b) for a in behind for b in _at(blocks, end, axis, way, mm, rebated) if _twins(a, b, axis, mm)]
        if len({f[0] for f in fits}) == 1:                   # a swing that fits both ways says nothing
            add(*fits[0])
    for i, (a, axis, way, end, block) in enumerate(hung):
        for b, axis_b, way_b, end_b, twin in hung[i + 1:]:
            if (b is not a and axis == axis_b and way == -way_b and abs(a.radius_pt - b.radius_pt) <= 0.05 * a.radius_pt
                    and math.dist(end, end_b) * mm <= 2 * MEETS_MM and _twins(block, twin, axis, mm)):
                add(axis, block, twin)
    out = []
    for axis, a, b in found:
        lo, hi, m, n = a[axis + 2], b[axis], min(a[1 - axis], b[1 - axis]), max(a[3 - axis], b[3 - axis])
        box = (lo, m, hi, n) if axis == 0 else (m, lo, n, hi)
        if any(min(box[2], t[2]) - max(box[0], t[0]) > 0.5 and min(box[3], t[3]) - max(box[1], t[1]) > 0.5 for t in taken):
            continue
        if _shown_as_wall(drawings, axis, lo, hi, m, n, (a, b)):      # a wall painted over a door that was taken out
            continue
        out.append({"axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
                    "gap_width_mm": round((hi - lo) * mm, 1), "wall_thickness_mm": round((n - m) * mm, 1), "glazing_line_count": 0,
                    "inner_line_intervals_pdf_pts": [], "gap_kind": "between_drawn_jambs"})
    return out


def doorways_with_their_width_printed(drawings: Sequence[Mapping[str, Any]], arcs: Sequence[Any], words: Sequence[Sequence[Any]], *, mm_per_pt: float,
                                      wall_mm: float, solid_walls: Sequence[Any] = (), taken: Sequence[Sequence[float]] = (),
                                      wall_stroke_pt: float = 0.0) -> list[dict[str, Any]]:
    """A gap for each swing that has its own leaf's width printed across the doorway, "870", with a painted wall in line with it.

    A wall drawn as two heavy lines carried straight through the doorway serves as well: the width is printed between them.

    The width may stand along the open leaf too, so the doorway is the side a wall carries on from, past the latch or behind the hinge,
    and only one side may.
    """
    import re

    if not arcs or not mm_per_pt or mm_per_pt <= 0:
        return []
    widths = [(float(t), (float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2) for w in words or ()
              if re.fullmatch(r"\d{3,4}", t := str(w[4]).strip()) and 400.0 <= float(t) <= 1300.0]
    if not widths:
        return []
    from shapely.geometry import Point

    from pb_residential_wall_gap_openings import walls_as_painted

    mm, painted = mm_per_pt, [*(solid_walls or ()), *walls_as_painted(drawings, mm_per_pt=mm_per_pt)]
    faces: dict[int, list] = {0: [], 1: []}
    if wall_stroke_pt > 0:
        from pb_residential_wall_gap_openings import _axis_segments

        for s in _axis_segments(drawings, set()):
            if s[0] >= 0.97 * wall_stroke_pt:
                faces[s[1]].append((s[2], s[3], s[4]))

    def carried_through(axis: int, lo: float, hi: float, level: float, across: float):
        """The wall's two faces when both run the whole doorway and one of them on past an end of it, with the figure at ``across`` between or on them.

        The other face stops at the room's own corner when the door is hung beside one."""
        run = 200.0 / mm
        there = {round(v, 2): (a, b) for v, a, b in faces[axis] if a <= lo + 0.5 and b >= hi - 0.5}
        on = {v for v, (a, b) in there.items() if a <= lo - run or b >= hi + run}
        fits = [(m, n) for m in there for n in there if (m in on or n in on) and 60.0 <= (n - m) * mm <= 160.0 and min(abs(level - m), abs(level - n)) * mm <= 40.0
                and m - 100.0 / mm <= across <= n + 100.0 / mm]
        return min(fits, key=lambda f: f[1] - f[0]) if fits else None        # the frame it hangs in, not the bricks past the cavity as well

    out = []
    for arc in arcs:
        fits = []
        for end in (arc.start, arc.end):
            axis = 0 if abs(end[0] - arc.centre[0]) >= abs(end[1] - arc.centre[1]) else 1
            way = math.copysign(1.0, end[axis] - arc.centre[axis])
            if abs(end[1 - axis] - arc.centre[1 - axis]) * mm > 60.0:
                continue
            level = arc.centre[1 - axis]
            for wide, x, y in widths:
                along, across = ((x, y) if axis == 0 else (y, x))
                share = (along - arc.centre[axis]) * way / arc.radius_pt
                if abs(wide - arc.radius_pt * mm) > WIDTH_AGREES_MM or not 0.25 <= share <= 0.75:
                    continue
                if abs(across - level) * mm > wall_mm + 60.0:
                    if through := carried_through(axis, *sorted((arc.centre[axis], end[axis])), level, across):       # over the bricks of a cavity wall
                        fits.append((axis, way, end[axis], *through))
                    continue
                for side in ((1.0, -1.0) if across >= level else (-1.0, 1.0)):
                    ends = [end[axis] + way * k / mm for k in PAST_THE_LATCH_MM] + [arc.centre[axis] - way * k / mm for k in BEHIND_THE_HINGE_MM]
                    spots = [[k, level + side * off / mm] for k in ends for off in (40.0, wall_mm / 2)]
                    if any(w.contains(Point(*(q if axis == 0 else q[::-1]))) for q in spots for w in painted):
                        fits.append((axis, way, end[axis], *sorted((level, level + side * wall_mm / mm))))
                        break
                else:
                    if through := carried_through(axis, *sorted((arc.centre[axis], end[axis])), level, across):
                        fits.append((axis, way, end[axis], *through))
        if len({f[:2] for f in fits}) != 1:
            continue
        axis, way, stop, m, n = fits[0]
        lo, hi = sorted((arc.centre[axis], stop))
        box = (lo, m, hi, n) if axis == 0 else (m, lo, n, hi)
        if any(min(box[2], t[2]) - max(box[0], t[0]) > 0.5 and min(box[3], t[3]) - max(box[1], t[1]) > 0.5 for t in taken):         # a wall filled through it is masked there
            continue
        out.append({"axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
                    "gap_width_mm": round((hi - lo) * mm, 1), "wall_thickness_mm": round((n - m) * mm, 1), "glazing_line_count": 0,
                    "inner_line_intervals_pdf_pts": [], "gap_kind": "between_drawn_jambs"})
    return out


LEAST_OF_A_PAIR_MM, LEAVES_MEET_MM = 550.0, 45.0      # narrower pairs are cupboards


def doorways_of_leaves_that_meet(arcs: Sequence[Any], *, mm_per_pt: float, wall_mm: float, taken: Sequence[Sequence[float]] = ()) -> list[dict[str, Any]]:
    """A gap for each pair of leaves of one width, opening the same way, that shut against each other: French doors hung between posts.

    Where the two swings touch, on the line between their hinges, is where the doors shut, so the doorway runs from hinge to hinge
    whatever is drawn beside it.
    """
    if not mm_per_pt or mm_per_pt <= 0:
        return []
    mm, pairs = mm_per_pt, []
    for i, a in enumerate(arcs):
        for j in range(i + 1, len(arcs)):
            b = arcs[j]
            if min(a.radius_pt, b.radius_pt) * mm < LEAST_OF_A_PAIR_MM or abs(a.radius_pt - b.radius_pt) * mm > WIDTH_AGREES_MM:
                continue
            axis = 0 if abs(a.centre[0] - b.centre[0]) >= abs(a.centre[1] - b.centre[1]) else 1
            if abs(a.centre[1 - axis] - b.centre[1 - axis]) * mm > LEAVES_MEET_MM or abs(math.dist(a.centre, b.centre) - a.radius_pt - b.radius_pt) * mm > LEAVES_MEET_MM:
                continue
            (sa, oa), (sb, ob) = (sorted((q.start, q.end), key=lambda e, q=q: abs(e[1 - axis] - q.centre[1 - axis])) for q in (a, b))
            level = (a.centre[1 - axis] + b.centre[1 - axis]) / 2.0
            if math.dist(sa, sb) * mm > 2 * LEAVES_MEET_MM or abs(sa[1 - axis] - level) * mm > LEAVES_MEET_MM or (oa[1 - axis] - level) * (ob[1 - axis] - level) <= 0:
                continue
            side = -math.copysign(1.0, oa[1 - axis] - level)      # the wall is behind the leaves as they open
            lo, hi = sorted((a.centre[axis], b.centre[axis]))
            m, n = sorted((level, level + side * wall_mm / mm))
            pairs.append((i, j, axis, (lo, m, hi, n) if axis == 0 else (m, lo, n, hi)))
    out = []
    for i, j, axis, box in pairs:
        if any((i in p[:2] or j in p[:2]) and p[:2] != (i, j) for p in pairs):
            continue                                              # one leaf shuts against two others: neither is sure
        if any(min(box[2], t[2]) - max(box[0], t[0]) > 0.5 and min(box[3], t[3]) - max(box[1], t[1]) > 0.5 for t in taken):
            continue
        out.append({"axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
                    "gap_width_mm": round((box[axis + 2] - box[axis]) * mm, 1), "wall_thickness_mm": round(wall_mm, 1), "glazing_line_count": 0,
                    "inner_line_intervals_pdf_pts": [], "gap_kind": "between_drawn_jambs"})
    return out


def rest_of_the_gap(gap: Mapping[str, Any], frame: Mapping[str, Any], mm_per_pt: float) -> list[dict[str, Any]]:
    """What a wider gap has left beside the framed door in it: the glass next to an entry door."""
    k = 0 if gap["axis"] == "horizontal" else 1
    g, f = gap["bounds_pdf_pts"], frame["bounds_pdf_pts"]
    out = []
    for lo, hi in ((g[k], f[k] - BLOCK_ALONG_MM[0] / mm_per_pt), (f[k + 2] + BLOCK_ALONG_MM[0] / mm_per_pt, g[k + 2])):
        if (hi - lo) * mm_per_pt < LEAST_BESIDE_MM:
            continue
        box = list(g)
        box[k], box[k + 2] = round(lo, 3), round(hi, 3)
        inner = [(max(a, lo), min(b, hi)) for a, b in gap.get("inner_line_intervals_pdf_pts") or () if min(b, hi) > max(a, lo)]
        # nobody walks past a door in its own opening: what is beside it is glass
        out.append(dict(gap, bounds_pdf_pts=box, gap_width_mm=round((hi - lo) * mm_per_pt, 1), inner_line_intervals_pdf_pts=inner, gap_kind="glazed"))
    return out


def in_front_of_a_doorway(gap: Sequence[float], doorways: Sequence[Sequence[float]], mm_per_pt: float) -> bool:
    """Lines along the wall's face, right across a doorway in it: the edge of tiles or a mat, for no opening stands in front of a door."""
    lies = lambda b: 0 if b[2] - b[0] >= b[3] - b[1] else 1
    for d in doorways:
        k = lies(d)
        if (lies(gap) == k and min(gap[k + 2], d[k + 2]) - max(gap[k], d[k]) >= 0.8 * (d[k + 2] - d[k])
                and min(abs(gap[1 - k] - d[3 - k]), abs(gap[3 - k] - d[1 - k])) * mm_per_pt <= MEETS_MM):
            return True
    return False


PANE_SHARE = 0.75


def _pane_drawn_in(gap: Mapping[str, Any], drawings: Sequence[Mapping[str, Any]]) -> bool:
    """Whether a line of glass runs from end to end of a gap, inside the wall and no further: tile and ceiling lines run on past it."""
    k = 0 if gap["axis"] == "horizontal" else 1
    b = gap["bounds_pdf_pts"]
    long, inset = b[k + 2] - b[k], 0.15 * (b[3 - k] - b[1 - k])
    for d in drawings:
        for it in d.get("items") or ():
            if it[0] != "l":
                continue
            p, q = it[1], it[2]
            lo, hi = sorted((p[k], q[k]))
            if (abs(p[1 - k] - q[1 - k]) < 0.2 and b[1 - k] + inset <= p[1 - k] <= b[3 - k] - inset
                    and hi - lo >= PANE_SHARE * long and lo >= b[k] - 0.1 * long and hi <= b[k + 2] + 0.1 * long):
                return True
    return False


def less_the_doorways(gaps, doorways, mm_per_pt: float, drawings: Sequence[Mapping[str, Any]] = ()) -> list[dict[str, Any]]:
    """The gaps with the doorways found in them taken out, keeping what a wider one has left beside its door."""
    from pb_residential_wall_gap_openings import _overlap

    kept = []
    for g in gaps:
        if in_front_of_a_doorway(g["bounds_pdf_pts"], [f["bounds_pdf_pts"] for f in doorways], mm_per_pt):
            continue
        inside = [f for f in doorways if _overlap(g["bounds_pdf_pts"], f["bounds_pdf_pts"])]
        same = [f for f in inside if f["axis"] == g["axis"]]
        rest = rest_of_the_gap(g, same[0], mm_per_pt) if len(same) == 1 else []
        if g["gap_kind"] == "beside_cross_wall":            # that kind only says where a swing may hang: the glass beside it has to be drawn
            rest = [r for r in rest if _pane_drawn_in(r, drawings)]
        # what is left beside the door may be a window read already
        kept += [g] if not inside else [r for r in rest if not any(o is not g and _overlap(r["bounds_pdf_pts"], o["bounds_pdf_pts"]) for o in gaps)]
    return kept


__all__ = ["doorways_of_leaves_that_meet", "in_front_of_a_doorway", "less_the_doorways", "doorways_in_their_frames", "doorways_with_their_width_printed", "rest_of_the_gap"]
