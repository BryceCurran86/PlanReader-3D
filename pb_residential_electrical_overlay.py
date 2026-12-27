"""Points on an electrical plan that has no legend: whatever that sheet draws over the floor plan, each read by the letters inside it.

The two sheets are laid over one another by the lines they share. What is left over inside the house is what the electrical plan adds.
Nothing is counted unless every mark left over can be read."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Callable, Mapping, Sequence

LONG_LINE_PT = 12.0
FEWEST_SHARED = 60                   # long lines that agree on how the sheets lie
MOST_OF_THE_SHEET = 0.6
NOT_THERE_PT = 0.8
MARK_PT = (3.0, 24.0)                # how wide a mark is drawn
ONE_MARK_PT = 9.0
MOST_MARKS = 60
AROUND_THE_HOUSE_MM = 1500.0
READ_DPIS = (400, 600)
SURE = 0.6

_LETTERS = (("smoke_alarm", re.compile(r"^S[AD]$")), ("switchboard_meter", re.compile(r"^(?:MSB|SMB|MB|DB)$")), ("exhaust_fan", re.compile(r"^EF$")),
            ("gpo_power_point", re.compile(r"^D?GPO$")))


def how_they_lie(sheet, plan) -> tuple[float, float] | None:
    """The move that takes the floor plan's lines onto the other sheet's: the one most of their long lines agree on."""
    def longs(strokes):
        for q in strokes:
            across, down = abs(q[3] - q[2])
            if q[1] and min(across, down) < 0.1 and max(across, down) >= LONG_LINE_PT:
                yield across > down, round(float(max(across, down)), 1), (q[2] + q[3]) / 2.0

    there: dict[Any, list[Any]] = defaultdict(list)
    for level, long, mid in longs(plan):
        there[(level, long)].append(mid)
    votes: Counter[tuple[int, int]] = Counter()
    mine = 0
    for level, long, mid in longs(sheet):
        mine += 1
        votes.update({(round(float(mid[0] - m[0]) * 2), round(float(mid[1] - m[1]) * 2)) for m in there.get((level, long), ())[:60]})
    if not votes:
        return None
    (x, y), agree = votes.most_common(1)[0]
    near = sum(n for (a, b), n in votes.items() if abs(a - x) <= 1 and abs(b - y) <= 1)
    return (x / 2.0, y / 2.0) if agree >= FEWEST_SHARED and near >= 0.5 * mine else None


def marks_added(sheet_drawings, plan_drawings, regions: Sequence[Mapping[str, Any]], *, mm_per_pt: float) -> list[tuple[float, float, float, float]] | None:
    """The box round each thing drawn at the house on this sheet and not on the floor plan; None where the sheets cannot be laid together."""
    import numpy as np
    from scipy.spatial import cKDTree
    from shapely.geometry import Point
    from shapely.ops import unary_union

    from pb_residential_complete_trades import _polygon_from_region
    from pb_residential_electrical_symbols import _joined, _strokes

    sheet, plan = _strokes(sheet_drawings), _strokes(plan_drawings)
    rooms = [p for r in regions or () if (p := _polygon_from_region(r)) is not None]
    if not sheet or not plan or not rooms or (move := how_they_lie(sheet, plan)) is None:
        return None
    tree = cKDTree(np.vstack([q[0] for q in plan]) + np.array(move))
    house = unary_union([p.buffer(AROUND_THE_HOUSE_MM / mm_per_pt) for p in rooms])
    at_house = [q for q in sheet if house.contains(Point(*(q[0].mean(0) - np.array(move))))]
    left = [q for q in at_house if float((tree.query(q[0])[0] > NOT_THERE_PT).mean()) > 0.6]
    if not at_house or len(left) > (1.0 - MOST_OF_THE_SHEET) * len(at_house):
        return None
    boxes = []
    for g in _joined(left):
        p = np.vstack([q[0] for q in g])
        boxes.append([*p.min(0), *p.max(0)])
    whole = lambda a, b: [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
    apart = lambda a, b: max(a[0] - b[2], b[0] - a[2], a[1] - b[3], b[1] - a[3])
    size = lambda a: max(a[2] - a[0], a[3] - a[1])
    i = 0
    while i < len(boxes):          # a ring and the letters in it are one mark, and so are its pieces where the floor plan has ink under the rest
        j = next((j for j in range(len(boxes)) if j != i and (apart(boxes[i], boxes[j]) <= 1.0 or size(whole(boxes[i], boxes[j])) <= ONE_MARK_PT)), None)
        if j is None:
            i += 1
            continue
        boxes[i] = whole(boxes[i], boxes[j])
        boxes.pop(j)
        i = 0
    return [tuple(float(v) for v in b) for b in boxes]


def points_added(boxes: Sequence[Sequence[float]], read: Callable[[Sequence[float]], str]) -> dict[str, list[tuple[float, float]]] | None:
    """The points by kind; None unless every mark is the size of a symbol and holds letters that are known."""
    if not boxes or len(boxes) > MOST_MARKS or any(not MARK_PT[0] <= max(b[2] - b[0], b[3] - b[1]) <= MARK_PT[1] for b in boxes):
        return None
    out: dict[str, list[tuple[float, float]]] = {}
    for b in boxes:
        letters = re.sub(r"[^A-Z]", "", str(read(b)).upper())
        kind = next((k for k, p in _LETTERS if p.match(letters)), None)
        if kind is None:
            return None
        out.setdefault(kind, []).append((round((b[0] + b[2]) / 2.0, 1), round((b[1] + b[3]) / 2.0, 1)))
    return out


def reader_of(page: Any, ocr_engine: Any) -> Callable[[Sequence[float]], str]:
    """Reads the letters inside a mark, close up and without the ring round them."""
    import fitz
    import numpy as np

    from pb_parallel_ocr_reads import read_without_looking_for_text

    def read(b) -> str:
        w, h = b[2] - b[0], b[3] - b[1]
        ring = 0.13 if 0.8 <= w / max(h, 0.1) <= 1.25 else -0.05
        clip = fitz.Rect(b[0] + ring * w, b[1] + 1.6 * ring * h, b[2] - ring * w, b[3] - 1.6 * ring * h)
        said = set()
        for dpi in READ_DPIS:
            pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)
            got = read_without_looking_for_text(ocr_engine, np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n))
            text, sure = (getattr(got, "txts", None) or ("",))[0], (getattr(got, "scores", None) or (0.0,))[0]
            if float(sure) >= SURE:
                said.add(re.sub(r"[^A-Z]", "", str(text).upper()))
        return said.pop() if len(said) == 1 else ""

    return read


__all__ = ["how_they_lie", "marks_added", "points_added", "reader_of"]
