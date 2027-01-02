"""Sheets from overseas that draw their dimension lines as heavy as another office draws its walls.

A wall is taken to be drawn at 0.7 pt or more. Where the walls are in a pen much heavier than that and the printed sizes stand along lines of a
lighter one, each just as long as its size says, those lines are dimensions: read as walls, they close a grid of rooms round the house. They and
the lines out to what they measure are left out of what the walls and rooms are read from. So are lines
drawn in dashes: a roof over, a floor below. All else stays, and no other sheet is touched.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

READ_AS_WALL_PT = 0.7
HEAVIER_BY = 1.6
FEWEST_DASHES, FEWEST_BESIDE_OTHERS, LONGEST_GAP = 6, 3, 1.2
WALL_FACES_M, FACE_MM, WALL_MM = 60.0, 600.0, (85.0, 450.0)
FEWEST_SIZES, MOST_SIZES_SHARE = 30, 0.6
LENGTH_AGREES_PT, ON_THE_LINE_PT, PAST_IT_PT = 1.5, 0.6, 14.0
SIZE_TO_LINE = 1.6                     # of the lettering's own height
_SIZE_RE = re.compile(r"\d{3,5}")            # the sheet is already written in millimetres


def _as_a_line(item) -> tuple[int, float, float, float] | None:
    (ax, ay), (bx, by) = tuple(item[1])[:2], tuple(item[2])[:2]
    if abs(ay - by) <= 0.05 and abs(ax - bx) > 1:
        return 0, ay, min(ax, bx), max(ax, bx)
    if abs(ax - bx) <= 0.05 and abs(ay - by) > 1:
        return 1, ax, min(ay, by), max(ay, by)
    return None


def _level_lines(drawings) -> dict[float, list[tuple[int, float, float, float]]]:
    """The level and upright dark lines of each pen, as (axis, level, from, to)."""
    out: dict[float, list] = {}
    for d in drawings:
        colour = d.get("color")
        if "s" not in str(d.get("type") or "") or not colour or max(colour) > 0.75:
            continue
        for item in d.get("items") or ():
            line = _as_a_line(item) if item[0] == "l" else None
            if line is None:
                continue
            out.setdefault(round(float(d.get("width") or 0.0), 2), []).append(line)
    return out


def _wall_faces_m(lines, mm_per_pt: float) -> float:
    """How much wall this pen draws as two faces, side by side and a wall apart."""
    total = 0.0
    for axis in (0, 1):
        faces = sorted((level, lo, hi) for a, level, lo, hi in lines if a == axis and (hi - lo) * mm_per_pt >= FACE_MM)
        for n, (level, lo, hi) in enumerate(faces):
            for other, olo, ohi in faces[n + 1:]:
                apart = (other - level) * mm_per_pt
                if apart > WALL_MM[1]:
                    break
                along = min(hi, ohi) - max(lo, olo)
                if apart >= WALL_MM[0] and along >= 0.6 * min(hi - lo, ohi - olo):
                    total += along * mm_per_pt / 1000.0
    return total


def _as_long_as(table, word, mm_per_pt: float):
    """Which lines (axis, level, from, to) stand beside this printed size and are just that long."""
    import numpy as np

    x0, y0, x1, y1 = (float(v) for v in tuple(word)[:4])
    axis, size = (0 if x1 - x0 >= y1 - y0 else 1), float(str(word[4]).strip()) / mm_per_pt
    high, along, across = min(x1 - x0, y1 - y0), ((x0 + x1) / 2, (y0 + y1) / 2)[axis], ((y0 + y1) / 2, (x0 + x1) / 2)[axis]
    return ((table[:, 0] == axis) & (np.abs(table[:, 1] - across) <= SIZE_TO_LINE * high)
            & (np.abs(table[:, 3] - table[:, 2] - size) <= max(LENGTH_AGREES_PT, 0.01 * size))
            & (np.abs((table[:, 2] + table[:, 3]) / 2 - along) <= 0.5 * size + 2 * high))


def _pen_of_the_sizes(pens, words, mm_per_pt: float) -> float | None:
    """The pen that draws, beside most of the printed sizes, a line just that long; None if too few are so proved, or several pens do it."""
    import numpy as np

    sizes = [w for w in words or () if _SIZE_RE.fullmatch(str(w[4]).strip())]
    votes = {}
    for pen, lines in pens.items():
        table = np.array(lines, dtype=float)
        votes[pen] = sum(bool(_as_long_as(table, w, mm_per_pt).any()) for w in sizes)
    pen = max(votes, key=votes.get, default=None)
    return pen if pen is not None and votes[pen] >= FEWEST_SIZES and votes[pen] >= MOST_SIZES_SHARE * sum(votes.values()) else None


def _dimension_lines(lines, words, mm_per_pt: float) -> set[int]:
    """Which of this pen's lines are dimensions: each as long as the size beside it, the rest of its string, and the lines out to what it measures."""
    import numpy as np

    table = np.array(lines, dtype=float)
    proved = np.zeros(len(table), dtype=bool)
    for w in words or ():
        if _SIZE_RE.fullmatch(str(w[4]).strip()):
            proved |= _as_long_as(table, w, mm_per_pt)
    found = proved.copy()
    for axis, level, lo, hi in table[proved]:                       # its string: the same line carried on, end to end
        found |= (table[:, 0] == axis) & (np.abs(table[:, 1] - level) <= ON_THE_LINE_PT) & (table[:, 2] <= hi + 1) & (table[:, 3] >= lo - 1)
    for axis, level, lo, hi in table[found]:
        for end in (lo, hi):                                        # a line out starts at the end of the dimension, a little past it
            reaches = np.minimum(np.abs(table[:, 2] - level), np.abs(table[:, 3] - level)) <= PAST_IT_PT
            proved |= (table[:, 0] != axis) & (np.abs(table[:, 1] - end) <= ON_THE_LINE_PT) & reaches
    return set(np.flatnonzero(found | proved).tolist())


def _dashes(lines) -> set[tuple[int, float, float, float]]:
    """The strokes of a line drawn in dashes, one stroke each: many in a row, all but the ends as long as one another and close together."""
    rows: dict[tuple[int, int], list] = {}
    for line in set(lines):
        rows.setdefault((line[0], round(line[1] * 2)), []).append(line)
    runs = []
    for row in rows.values():
        row.sort(key=lambda line: line[2])
        run = [row[0]]
        for line in [*row[1:], None]:
            if line is not None and 0 < line[2] - run[-1][3] < LONGEST_GAP * (run[-1][3] - run[-1][2]):
                run.append(line)
                continue
            long = sorted(b - a for _x, _l, a, b in run)
            runs.append((run, long, long[len(long) // 2]))
            run = [line] if line is not None else []
    even = lambda long, dash: sum(abs(v - dash) <= 0.1 * dash for v in long) >= 0.7 * len(long)
    sure = [middle for run, long, middle in runs if len(run) >= FEWEST_DASHES and even(long, middle)]
    # a short run is one of these where the sheet's sure ones have dashes of that length
    return {line for run, long, middle in runs for line in run
            if len(run) >= FEWEST_DASHES and even(long, middle) or len(run) >= FEWEST_BESIDE_OTHERS and any(even(long, dash) for dash in sure)}


def without_dimension_lines(drawings: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]], *, mm_per_pt: float) -> list | None:
    """``drawings`` without the dimension lines, or None where the sheet does not prove which pen draws them."""
    from pb_overseas_rooms import _applies

    if not mm_per_pt or not _applies(mm_per_pt):
        return None
    pens = _level_lines(drawings)
    if not any(pen >= READ_AS_WALL_PT * HEAVIER_BY for pen in pens):
        return None
    sizes = _pen_of_the_sizes(pens, words, mm_per_pt)
    if sizes is None or sizes < 0.97 * READ_AS_WALL_PT:
        return None
    if not any(pen >= HEAVIER_BY * sizes and _wall_faces_m(lines, mm_per_pt) >= WALL_FACES_M for pen, lines in pens.items()):
        return None
    lines = pens[sizes]
    goes = {sizes: {lines[n] for n in _dimension_lines(lines, words, mm_per_pt)}}
    for pen, drawn in pens.items():                                 # the roof over, or the floor below, in dashes of the walls' pen
        if pen >= 0.97 * READ_AS_WALL_PT:
            goes.setdefault(pen, set()).update(_dashes(drawn))
    out = []
    for d in drawings:
        away = goes.get(round(float(d.get("width") or 0.0), 2)) if "s" in str(d.get("type") or "") else None
        if away:
            kept = [item for item in d.get("items") or () if item[0] != "l" or _as_a_line(item) not in away]
            if not kept:
                continue
            if len(kept) < len(d["items"]):
                d = dict(d, items=kept)
        out.append(d)
    return out


__all__ = ["without_dimension_lines"]
