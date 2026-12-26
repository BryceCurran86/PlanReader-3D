"""The room numbers of a sheet with a room key, read from their own drawn shapes.

A lone figure is easily missed when a sheet is read as a picture. The numbers that were read show how the sheet draws them: one colour, one
height. Every other shape drawn that way is a figure too, and is read on its own.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

FEWEST_KNOWN = 3
MOST_SHAPES = 80              # a colour used for more than the room numbers says nothing
SAME_HEIGHT = 0.08
SURE = 0.95
ROUND_IT_PT = 2.0
IN_THE_KEY_PT, FEWEST_IN_THE_KEY = 3.0, 5


def _shapes(drawings) -> list[tuple[tuple[int, ...], tuple[float, float, float, float]]]:
    """(colour, box) of each small filled shape."""
    out = []
    for d in drawings:
        fill, r = d.get("fill"), d.get("rect")
        if fill is None or r is None:
            continue
        x0, y0, x1, y1 = (float(v) for v in tuple(r))
        if 2.5 <= y1 - y0 <= 40.0 and x1 - x0 <= 1.3 * (y1 - y0):
            out.append((tuple(round(float(c) * 20) for c in fill), (x0, y0, x1, y1)))
    return out


def numbers_from_their_shapes(page: Any, drawings: Sequence[Mapping[str, Any]], known: Sequence[tuple[str, float, float]], key: Mapping[str, str],
                              ocr_engine: Any) -> list[tuple[str, float, float]]:
    """(name, x, y) for the key's numbers on the plan that ``known`` (name, x, y) does not hold, each figure read surely on its own."""
    # the key itself is a column of numbers: what stands in it is not on the plan
    column = [x for _n, x, _y in known if sum(abs(x - q) <= IN_THE_KEY_PT for _m, q, _z in known) >= FEWEST_IN_THE_KEY]
    known = [(n, x, y) for n, x, y in known if x not in column]
    found = {str(n).upper() for n, _x, _y in known}
    missing = {k: n for k, n in key.items() if str(n).upper() not in found}
    if not missing or ocr_engine is None or page.rotation:
        return []
    shapes = _shapes(drawings)
    at_known = Counter()
    for _n, x, y in known:
        here = {(c, round(b[3] - b[1], 1)) for c, b in shapes if b[0] - 6.0 <= x <= b[2] + 6.0 and b[1] - 1.0 <= y <= b[3] + 1.0}
        at_known.update({c for c, _h in here})
    if not at_known or at_known.most_common(1)[0][1] < FEWEST_KNOWN:
        return []
    colour = at_known.most_common(1)[0][0]
    boxes = [b for c, b in shapes if c == colour]
    heights = sorted(b[3] - b[1] for b in boxes)
    if len(boxes) > MOST_SHAPES:
        return []
    usual = heights[len(heights) // 2]
    boxes = sorted((b for b in boxes if abs(b[3] - b[1] - usual) <= SAME_HEIGHT * usual), key=lambda b: (b[0], b[1]))
    groups: list[list[tuple[float, float, float, float]]] = []
    for b in boxes:
        near = next((g for g in groups if abs(g[-1][1] - b[1]) <= 0.15 * usual and 0 <= b[0] - g[-1][2] <= 0.7 * usual), None)
        near.append(b) if near else groups.append([b])
    out = []
    for g in groups:
        if any(g[0][0] - 6.0 <= x <= g[-1][2] + 6.0 and g[0][1] - 1.0 <= y <= g[0][3] + 1.0 for _n, x, y in known):
            continue                                              # this one is read already
        digits = [_figure(page, b, ocr_engine) for b in g]
        name = missing.get("".join(digits)) if all(digits) else None
        if name and not any(abs((g[0][0] + g[-1][2]) / 2.0 - x) <= 2 * IN_THE_KEY_PT for x in column):
            out.append((name, (g[0][0] + g[-1][2]) / 2.0, (g[0][1] + g[0][3]) / 2.0))
    return out


def without_misread_twins(page: Any, drawings: Sequence[Mapping[str, Any]], read: Sequence[tuple[str, float, float]], key: Mapping[str, str],
                         ocr_engine: Any) -> list[tuple[str, float, float]]:
    """The numbers read on the plan, less those read as a number that stands elsewhere: a room's number stands once.

    Of two places read as one number, the one whose own figures say another number goes, and only when the other's own figures agree."""
    number = {str(n).upper(): k for k, n in key.items()}
    column = [x for _n, x, _y in read if sum(abs(x - q) <= IN_THE_KEY_PT for _m, q, _z in read) >= FEWEST_IN_THE_KEY]
    places: dict[str, list[int]] = {}
    for i, (n, x, _y) in enumerate(read):
        if x not in column:
            places.setdefault(str(n).upper(), []).append(i)
    twins = {n: at for n, at in places.items() if len(at) > 1 and n in number}
    if not twins or ocr_engine is None or page.rotation:
        return list(read)
    shapes = _shapes(drawings)
    gone = set()
    for name, at in twins.items():
        said = {}
        for i in at:
            _n, x, y = read[i]
            boxes = sorted({b for _c, b in shapes if b[0] - 6.0 <= x <= b[2] + 6.0 and b[1] - 1.0 <= y <= b[3] + 1.0})
            digits = [_figure(page, b, ocr_engine) for b in boxes]
            said[i] = "".join(digits) if digits and all(digits) else ""
        if sum(s == number[name] for s in said.values()) == 1:
            gone |= {i for i, s in said.items() if s and s != number[name]}
    return [r for i, r in enumerate(read) if i not in gone]


def _figure(page: Any, box, ocr_engine) -> str:
    import fitz
    import numpy as np

    from pb_parallel_ocr_reads import read_without_looking_for_text

    clip = fitz.Rect(box[0] - ROUND_IT_PT, box[1] - ROUND_IT_PT, box[2] + ROUND_IT_PT, box[3] + ROUND_IT_PT)
    said = set()
    for dpi in (200, 300):
        pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)
        read = read_without_looking_for_text(ocr_engine, np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n))
        text, sure = (getattr(read, "txts", None) or ("",))[0], (getattr(read, "scores", None) or (0.0,))[0]
        said.add(str(text).strip() if float(sure) >= SURE else "")
    figure = said.pop() if len(said) == 1 else ""
    return figure if len(figure) == 1 and figure.isdigit() else ""
