"""Doorways known by their frames: a small block drawn at the hinge and its twin at the latch, a leaf apart.

Where the walls beside a door are missing, uneven or end at a corner, the frame still says where the doorway is and how wide.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

BLOCK_ALONG_MM = (18.0, 95.0)
BLOCK_ACROSS_MM = (60.0, 330.0)
MEETS_MM = 15.0                  # the swing starts and ends on the blocks' own corners
SAME_SIZE_MM = 12.0
LEAST_BESIDE_MM = 300.0          # less than this left of a wider gap is packing, not glass


def _blocks(drawings: Sequence[Mapping[str, Any]], mm: float) -> list[tuple[float, float, float, float]]:
    out = []
    for d in drawings:
        ink = d.get("color")
        if ink is None or min(ink) > 0.45:
            continue
        items = d.get("items") or ()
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
    return out


def _at(blocks, point, axis: int, way: float, mm: float):
    """The blocks whose face stands at ``point`` with the block behind it, looking along ``axis`` towards ``way``."""
    near = MEETS_MM / mm
    for b in blocks:
        along, across = (b[axis], b[axis + 2]), (b[1 - axis], b[3 - axis])
        face = along[0] if way > 0 else along[1]
        if (abs(face - point[axis]) <= near and across[0] - near <= point[1 - axis] <= across[1] + near
                and BLOCK_ALONG_MM[0] <= (along[1] - along[0]) * mm <= BLOCK_ALONG_MM[1]):
            yield b


def _twins(a, b, axis: int, mm: float) -> bool:
    return all(abs(a[k] - b[k]) * mm <= SAME_SIZE_MM for k in (1 - axis, 3 - axis)) and abs((a[axis + 2] - a[axis]) - (b[axis + 2] - b[axis])) * mm <= SAME_SIZE_MM


def doorways_in_their_frames(drawings: Sequence[Mapping[str, Any]], arcs: Sequence[Any], *, mm_per_pt: float, taken: Sequence[Sequence[float]] = ()) -> list[dict[str, Any]]:
    """A gap for each swing that starts on one frame block and ends on its twin, or for two that meet between twins."""
    if not arcs or not mm_per_pt or mm_per_pt <= 0:
        return []
    from pb_residential_wall_gap_openings import _in_solid_fill

    mm, blocks = mm_per_pt, _blocks(drawings, mm_per_pt)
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
            behind = list(_at(blocks, arc.centre, axis, -way, mm))
            hung += [(arc, axis, way, end, b) for b in behind]
            fits += [(axis, a, b) for a in behind for b in _at(blocks, end, axis, way, mm) if _twins(a, b, axis, mm)]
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
        if _in_solid_fill(drawings, axis, lo, hi, m, n):      # a wall painted over a door that was taken out
            continue
        out.append({"axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
                    "gap_width_mm": round((hi - lo) * mm, 1), "wall_thickness_mm": round((n - m) * mm, 1), "glazing_line_count": 0,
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
        out.append(dict(gap, bounds_pdf_pts=box, gap_width_mm=round((hi - lo) * mm_per_pt, 1), inner_line_intervals_pdf_pts=inner))
    return out


__all__ = ["doorways_in_their_frames", "rest_of_the_gap"]
