"""Windows and doors on an elevation supplied as a picture: each pane of glass is an even patch closed in by dark lines, and the frame is the outermost line round it."""
from __future__ import annotations

from typing import Any, Sequence

import numpy as np

LEAST_PICTURE = 0.3                      # of the sheet
PIXEL_MM = 12.0                          # what one pixel stands for on the building
MOST_PIXELS = 9e7
DARK = 80
LINE_CONTRAST = 28                       # a line is this much darker than what lies either side of it, on white walls and dark glass alike
LINE_WIDTHS_MM = (90.0, 170.0)            # lines alone, and lines that run together with a shadow
PAST_MM = 300.0
LEAST_MM, TALLEST_MM = 330.0, 3200.0
PANE_MM = (250.0, 6000.0)
FRAME_MM = 130.0                         # frame and reveal line beside the glass; also the mullion between two panes
Box = tuple[float, float, float, float]


def is_pictured(page: Any) -> bool:
    area = sum(max(0.0, i["bbox"][2] - i["bbox"][0]) * max(0.0, i["bbox"][3] - i["bbox"][1]) for i in page.get_image_info())
    return area >= LEAST_PICTURE * page.rect.width * page.rect.height


def _ink(grey: Any, px: float, wide_mm: float) -> Any:
    """Every line of the picture, by how it stands out from the tones beside it, not by how dark it is."""
    import cv2

    k = max(5, int(wide_mm * px)) | 1
    calm = cv2.morphologyEx(grey, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))          # without the white strokes that stand for reflections
    behind = cv2.morphologyEx(calm, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    return (behind.astype(np.int16) - grey >= LINE_CONTRAST) | (grey < DARK // 2)


def _once(boxes: list[tuple[int, int, int, int]]) -> list[tuple[int, int, int, int]]:
    """The same pane found twice is kept once, at its larger size."""
    kept: list[tuple[int, int, int, int]] = []
    for b in sorted(set(boxes), key=lambda q: -(q[2] - q[0]) * (q[3] - q[1])):
        size = (b[2] - b[0]) * (b[3] - b[1])
        if all(max(0, min(b[2], k[2]) - max(b[0], k[0])) * max(0, min(b[3], k[3]) - max(b[1], k[1])) < 0.5 * size for k in kept):
            kept.append(b)
    return kept


def _panes(grey: Any, ink: Any, px: float) -> list[tuple[int, int, int, int]]:
    """(x0, y0, x1, y1) of each upright rectangle of even tone closed in by dark lines. ``px`` is pixels to a millimetre."""
    import cv2

    clear = 1 - cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))       # corners that miss by a pixel are shut
    count, labels, stats, _c = cv2.connectedComponentsWithStats(clear, connectivity=4)
    out = []
    for n in range(1, count):
        x, y, w, h, _area = (int(v) for v in stats[n])
        if not (PANE_MM[0] * px <= w <= PANE_MM[1] * px and PANE_MM[0] * px <= h <= PANE_MM[1] * px / 2.0):
            continue
        piece = (labels[y:y + h, x:x + w] == n).astype(np.uint8)
        around, _h = cv2.findContours(piece, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if sum(cv2.contourArea(c) for c in around) < 0.93 * (w - 1) * (h - 1):
            continue                                              # not a rectangle
        tone = grey[y:y + h, x:x + w][piece > 0].astype(float)
        if np.mean(np.abs(tone - np.median(tone)) <= 6.0) < 0.75:
            continue                                              # brick, boards and tiles are not even; glass is
        out.append((x, y, x + w, y + h))
    return out


def _side_by_side(boxes: list[tuple[int, int, int, int]], gap: float) -> list[tuple[int, int, int, int]]:
    """Panes of one height (or one width) with no more than a mullion between them are one window."""
    for flat in (True, False):
        a, b, c, d = (0, 1, 2, 3) if flat else (1, 0, 3, 2)
        done: list[tuple[int, int, int, int]] = []
        for box in sorted(boxes, key=lambda q: q[a]):
            for k, other in enumerate(done):
                if abs(other[b] - box[b]) <= gap / 1.5 and abs(other[d] - box[d]) <= gap / 1.5 and -gap <= box[a] - other[c] <= gap:
                    done[k] = (min(other[0], box[0]), min(other[1], box[1]), max(other[2], box[2]), max(other[3], box[3]))
                    break
            else:
                done.append(box)
        boxes = done
    return boxes


def _whole_width(box: tuple[int, int, int, int], panes: list[tuple[int, int, int, int]], gap: float) -> tuple[int, int]:
    """Where the row of sashes this pane is one of starts and ends."""
    x0, x1 = box[0], box[2]
    grown = True
    while grown:
        grown = False
        for p in panes:
            beside = -gap <= p[0] - x1 <= gap or -gap <= x0 - p[2] <= gap
            level = min(p[3], box[3]) - max(p[1], box[1]) >= 0.7 * max(p[3] - p[1], box[3] - box[1])
            if beside and level and (p[0] < x0 or p[2] > x1):
                x0, x1, grown = min(x0, p[0]), max(x1, p[2]), True
    return x0, x1


def _out_to_the_frame(ink: Any, box: tuple[int, int, int, int], reach: int, past: int, row: tuple[int, int]) -> tuple[int, int, int, int] | None:
    """The box carried out on each side to the last line, within ``reach``, that is its own, or its and the sashes' beside it (``row``).

    A line that runs on ``past`` its ends is an eave, a course, a shadow or the rail of a balustrade. Where that is all there is at the
    foot, a rail hides the rest of the door and what shows is not its height; on the other sides the nearest line will do.
    """
    x0, y0, x1, y1 = box

    def out(rows: Any, a: int, b: int, c: int, d: int, foot: bool = False) -> int:      # rows outwards from the glass
        own = nearest = 0
        for k in range(len(rows)):
            if rows[k, a:b].mean() < 0.85:
                continue
            nearest = nearest or k + 1
            near = rows[max(0, k - 1):k + 2].any(axis=0)          # a line a touch out of level is still that line
            left, right = near[max(0, c - past):c], near[d:d + past]
            if (left.size >= past and left.mean() >= 0.9) or (right.size >= past and right.mean() >= 0.9):
                continue
            own = k + 1
        return own if own or foot else nearest

    up = out(ink[max(0, y0 - reach):y0][::-1], x0, x1, *row)
    down = out(ink[y1:y1 + reach], x0, x1, *row, foot=True)
    left = out(ink[:, max(0, x0 - reach):x0].T[::-1], y0, y1, y0, y1)
    right = out(ink[:, x1:x1 + reach].T, y0, y1, y0, y1)
    return (x0 - left, y0 - up, x1 + right, y1 + down) if down else None


def pictured_frames(page: Any, mm_per_pt: float, words: Sequence[Sequence[Any]] = (), known: Sequence[Box] = ()) -> list[Box]:
    """The windows and glass doors of the picture, in the points of the upright sheet: none with lettering in it, and none already ``known`` as drawn lines."""
    import fitz

    dpi = min(600.0, 72.0 * mm_per_pt / PIXEL_MM)
    size = page.rect.width * page.rect.height * (dpi / 72.0) ** 2
    if size > MOST_PIXELS:
        dpi *= (MOST_PIXELS / size) ** 0.5
    pix = page.get_pixmap(dpi=int(dpi), colorspace=fitz.csGRAY, alpha=False)
    grey = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, :pix.width]
    z = pix.width / page.rect.width
    px = z / mm_per_pt
    inks = [_ink(grey, px, w) for w in LINE_WIDTHS_MM] + [grey < DARK]
    ink = np.logical_or.reduce(inks)
    gap = FRAME_MM * px
    panes = _side_by_side(_once([b for one in inks for b in _panes(grey, one, px)]), gap)
    framed = [_out_to_the_frame(ink, b, int(gap), int(PAST_MM * px), _whole_width(b, panes, gap)) for b in panes]
    found = _side_by_side([b for b in framed if b], FRAME_MM * px)               # sashes set at slightly different depths
    inside = [((w[0] + w[2]) / 2.0, (w[1] + w[3]) / 2.0) for w in words]
    out = []
    for b in found:
        x0, y0, x1, y1 = (v / z for v in b)
        if min(x1 - x0, y1 - y0) * mm_per_pt < LEAST_MM or (y1 - y0) * mm_per_pt > TALLEST_MM:
            continue
        if any(x0 < x < x1 and y0 < y < y1 for x, y in inside) or any(k[0] < x1 and k[2] > x0 and k[1] < y1 and k[3] > y0 for k in known):
            continue
        out.append((x0, y0, x1, y1))
    return sorted(out)


OUTLINE_PIXEL_MM = 5.0                    # the lines of a window frame stand 40 mm apart
OUTLINE_DARK = 110                       # thin lines go grey when a sheet is made into a picture
OUTLINE_LEAST_MM = 250.0
OUTLINE_CORNER_MM = 45.0                 # how far a side may stop short of a corner


def pictured_outlines(page: Any, mm_per_pt: float) -> list[Box]:
    """Every window-sized box closed by four dark lines, whatever is behind the lines: glass with a shadow across it is not one even tone.

    Boards and brick courses close boxes too, so these prove nothing alone. They are for a caller that knows the size and place to look for.
    """
    import cv2
    import fitz

    from pb_residential_opening_heights import drawn_frames

    dpi = min(600.0, 72.0 * mm_per_pt / OUTLINE_PIXEL_MM)
    size = page.rect.width * page.rect.height * (dpi / 72.0) ** 2
    if size > MOST_PIXELS:
        dpi *= (MOST_PIXELS / size) ** 0.5
    pix = page.get_pixmap(dpi=int(dpi), colorspace=fitz.csGRAY, alpha=False)
    grey = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, :pix.width]
    z = pix.width / page.rect.width
    least = max(5, int(OUTLINE_LEAST_MM * z / mm_per_pt))
    dark = (grey < OUTLINE_DARK).astype(np.uint8)
    items = []
    for across in (True, False):
        kernel = np.ones((1, least) if across else (least, 1), np.uint8)
        count, _labels, stats, _c = cv2.connectedComponentsWithStats(cv2.morphologyEx(dark, cv2.MORPH_OPEN, kernel), connectivity=8)
        for n in range(1, count):
            x, y, w, h, _area = (int(v) for v in stats[n])
            if (h if across else w) > 0.12 * least + 4:
                continue                                          # a filled patch, not a line
            a, b = ((x, y + h / 2.0), (x + w, y + h / 2.0)) if across else ((x + w / 2.0, y), (x + w / 2.0, y + h))
            items.append(("l", fitz.Point(a[0] / z, a[1] / z), fitz.Point(b[0] / z, b[1] / z)))
    return drawn_frames([{"type": "s", "items": items}], mm_per_pt, in_pieces=False, tol=OUTLINE_CORNER_MM / mm_per_pt)
