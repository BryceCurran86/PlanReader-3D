"""Sinks, cooktops, pans and benches out of a plan that is a picture.

The redrawing that finds walls and rooms looks for long straight ink; a basin's rim or a burner is too small for it. Here the picture is looked at
again, close up and only in the rooms that hold fittings, and every outline its ink shuts in is given back as lines the fittings reader can use."""
from __future__ import annotations

from typing import Any, Sequence

import numpy as np

MM_PER_PX = 8.0                         # a burner's rim and the gap inside a tap are a pen's width apart
DPI = (150, 420)
LEAST_OUTLINE_MM = 60.0
LARGEST_OUTLINE_MM = 7000.0
FAINT = 16.0                            # any stroke is at least this much darker than the paper beside it
PEN_WEIGHT = 135.0                      # darkness added up across a stroke: the drawing's pen has 190 or more, floorboards 90 and tile joints 55
SYMBOL_MM = 620.0
PEN = (0.0, 0.0, 0.0)


def _squared(points: Any) -> Any:
    """The outline with every edge that is level or upright to within a pixel made exactly so, its corners still shared."""
    q = points.astype(float)
    for k in (0, 1):
        flat = np.abs(np.roll(points, -1, axis=0)[:, k] - points[:, k]) <= 1
        long = np.abs(np.roll(points, -1, axis=0)[:, 1 - k] - points[:, 1 - k]) >= 5
        edge = flat & long
        if edge.all():
            continue
        start = next(i for i in range(len(points)) if not edge[i - 1])
        i = 0
        while i < len(points):
            run = [(start + i) % len(points)]
            while edge[run[-1]] and len(run) < len(points):
                run.append((run[-1] + 1) % len(points))
            if len(run) > 1:
                q[run, k] = points[run, k].mean()
            i += max(1, len(run) - 1) if len(run) > 1 else 1
    return q


def outlines_in_ink(ink: Any, mm_per_px: float) -> list[tuple[Any, str]]:
    """Each patch of paper the ink shuts in, and each symbol standing clear, as the middle of the pen that draws it, in pixels. What it
    is taken for goes with a symbol that is taken whole."""
    import cv2

    out = []
    for field, pen in ((1 - ink, 1), (ink, -1)):
        found, _tree = cv2.findContours(field.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        for n, c in enumerate(found):
            if _tree[0][n][3] >= 0:                                 # the far side of a line already taken from the other
                continue
            x, y, w, h = cv2.boundingRect(c)
            if not LEAST_OUTLINE_MM <= max(w, h) * mm_per_px <= LARGEST_OUTLINE_MM or min(w, h) < 3:
                continue
            p = cv2.approxPolyDP(c, 1.3, True)[:, 0, :]
            if len(p) < 3:
                continue
            q = _squared(p)
            middle = np.array([x + (w - 1) / 2.0, y + (h - 1) / 2.0])      # the edge found is half a pen inside the line, or half a pen out
            out.append(q + np.sign(q - middle) * (np.abs(q - middle) > 1) * 0.5 * pen)
    return [*((q, "") for q in out), *_whole_symbols(ink, mm_per_px)]


def _whole_symbols(ink: Any, mm_per_px: float) -> list[tuple[Any, str]]:
    """The outside of a symbol drawn as many small patches: a basin creased to its waste, two bowls and their taps."""
    import cv2

    ink = cv2.dilate(ink.astype(np.uint8), np.ones((2, 2), np.uint8))           # a pixel missing from the rim does not let the symbol out
    n, label, stats, _mid = cv2.connectedComponentsWithStats((1 - ink).astype(np.uint8), connectivity=4)
    small = [k for k in range(1, n) if max(stats[k][2], stats[k][3]) * mm_per_px <= SYMBOL_MM and stats[k][4] >= 4]
    # a bare cupboard beside a basin is not part of it
    small = [k for k in small if min(stats[k][2], stats[k][3]) * mm_per_px < 90.0
             or ink[stats[k][1] + 2:stats[k][1] + stats[k][3] - 2, stats[k][0] + 2:stats[k][0] + stats[k][2] - 2].any()]
    patch = np.isin(label, small).astype(np.uint8)
    joined = cv2.morphologyEx(patch, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    joined = cv2.morphologyEx(joined, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))        # without the tap that ties it to the wall
    out = []
    for c in cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
        x, y, w, h = cv2.boundingRect(c)
        if min(w, h) * mm_per_px < 240.0 or max(w, h) * mm_per_px > 1300.0:
            continue
        inside = patch[y:y + h, x:x + w] > 0
        drawn = float(inside.sum()) / max(1.0, cv2.contourArea(cv2.convexHull(c)))      # a tap, a waste or a crease inside; a bare cupboard has none
        if len(np.unique(label[y:y + h, x:x + w][inside])) < 3 and drawn > 0.95:
            continue
        p = cv2.approxPolyDP(c, 1.3, True)[:, 0, :]
        if len(p) >= 3:
            burners = _burners(ink[y:y + h, x:x + w], mm_per_px)
            out.append((_squared(p), "cooktop" if burners >= 3 else "bowl"))
    return out


def _burners(ink: Any, mm_per_px: float) -> int:
    """How many corners of a symbol hold a burner's ring, its trivet drawn across it or not."""
    import cv2

    high, wide = ink.shape
    found = cv2.HoughCircles((255 * ink).astype(np.uint8), cv2.HOUGH_GRADIENT, 1, 120.0 / mm_per_px, param1=100, param2=11,
                             minRadius=int(round(45.0 / mm_per_px)), maxRadius=int(round(130.0 / mm_per_px)))
    corners = set()
    for x, y, r in found[0] if found is not None else ():
        turn = np.linspace(0.0, 2.0 * np.pi, 36, endpoint=False)
        px, py = np.round(x + r * np.cos(turn)).astype(int), np.round(y + r * np.sin(turn)).astype(int)
        if px.min() < 1 or py.min() < 1 or px.max() >= wide - 1 or py.max() >= high - 1:
            continue
        near = np.max([ink[py + a, px + b] for a in (-1, 0, 1) for b in (-1, 0, 1)], axis=0)
        if near.mean() >= 0.8:
            corners.add((x > wide / 2.0, y > high / 2.0))
    return len(corners)


def pen_strokes(grey: Any) -> Any:
    """The ink of the drawing's own pen, without the paler ruling of tiles and floorboards. Measured across the stroke, as a thin one is smeared over two pixels."""
    import cv2

    darker = np.clip(cv2.medianBlur(grey, 31).astype(np.float32) - grey, 0.0, None)
    darker[darker < FAINT / 2.0] = 0.0
    heavy = (cv2.blur(darker, (3, 3)) * 3.0 >= PEN_WEIGHT).astype(np.uint8)
    return ((darker > FAINT) & (cv2.dilate(heavy, np.ones((3, 3), np.uint8)) > 0) | (grey < 90)).astype(np.uint8)


def _evenly_ruled(places: Sequence[float], mm_per_px: float) -> set[int]:
    """Those of the rows of ink that stand five or more in a line at one spacing, as tiles do."""
    held: set[int] = set()
    for i, a in enumerate(places):
        for b in places[i + 1:]:
            step = b - a
            if step * mm_per_px < 180.0:
                continue
            if step * mm_per_px > 950.0:
                break
            run, at = [i], a
            while True:
                near = [k for k, p in enumerate(places) if abs(p - at - step) <= 1.6]
                if not near:
                    break
                run.append(min(near, key=lambda k: abs(places[k] - at - step)))
                at = places[run[-1]]
            if len(run) >= 5:
                held.update(run)
    return held


def without_floor_tiles(ink: Any, mm_per_px: float) -> Any:
    """The ink less a grid of tiles ruled in the drawing's own pen: long thin lines at one spacing, both ways."""
    import cv2

    long, across = max(9, int(350.0 / mm_per_px)), 1500.0 / mm_per_px
    grids = []
    for flat in (True, False):
        runs = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, long) if flat else (long, 1), np.uint8))
        thick = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((6, 1) if flat else (1, 6), np.uint8))
        runs = runs & (1 - thick)
        full = runs.sum(axis=1 if flat else 0) >= across
        rows, i = [], 0
        while i < len(full):
            if full[i]:
                j = i
                while j + 1 < len(full) and full[j + 1]:
                    j += 1
                if j - i <= 4:
                    rows.append((i, j))
                i = j + 1
            else:
                i += 1
        held = _evenly_ruled([(a + b) / 2.0 for a, b in rows], mm_per_px)
        if not held:
            return ink
        mask = np.zeros(ink.shape, bool)
        for k in held:
            a, b = max(0, rows[k][0] - 1), rows[k][1] + 2
            if flat:
                mask[a:b] = runs[a:b] > 0
            else:
                mask[:, a:b] = runs[:, a:b] > 0
        grids.append(mask)
    tiles = grids[0] | grids[1]
    rest = (ink > 0) & ~tiles
    tiles &= cv2.dilate(rest.astype(np.uint8), np.ones((3, 3), np.uint8)) == 0      # where a fitting's own line meets a joint it stays whole
    return np.where(tiles, 0, ink).astype(np.uint8)


def _without_lettering(ink: Any, words: Sequence[Sequence[float]]) -> Any:
    """The ink less the letters themselves: a line a word is printed against stays whole."""
    import cv2

    if not words:
        return ink
    n, label, stats, _mid = cv2.connectedComponentsWithStats(ink, connectivity=8)
    left, top, right, foot = stats[:, 0], stats[:, 1], stats[:, 0] + stats[:, 2], stats[:, 1] + stats[:, 3]
    gone = np.zeros(n, bool)
    for x0, y0, x1, y1 in words:
        slack = 2.0 + 0.3 * min(x1 - x0, y1 - y0)
        gone |= (left >= x0 - slack) & (top >= y0 - slack) & (right <= x1 + slack) & (foot <= y1 + slack)
    gone[0] = False
    return np.where(gone[label], 0, ink).astype(np.uint8)


def _apart(areas: Sequence[Sequence[float]]) -> list[tuple[float, float, float, float]]:
    """The areas with those that overlap joined, so that no line is traced twice."""
    from shapely.geometry import box

    left = [box(*a) for a in areas]
    out: list[Any] = []
    while left:
        b = left.pop()
        hit = next((o for o in out if o.intersects(b)), None)
        if hit is None:
            out.append(b)
        else:
            out.remove(hit)
            left.append(box(*hit.union(b).bounds))
    return [o.bounds for o in out]


def drawings_in_the_picture(page: Any, areas: Sequence[Sequence[float]], words: Sequence[Sequence[Any]] = (), *, mm_per_pt: float) -> list[dict[str, Any]]:
    """The ink of the page's picture within ``areas`` (page points), as drawings of straight lines."""
    import cv2
    import fitz

    dpi = int(min(DPI[1], max(DPI[0], 72.0 * mm_per_pt / MM_PER_PX)))
    own = [i["width"] * 72.0 / (i["bbox"][2] - i["bbox"][0]) for i in page.get_image_info() if i["bbox"][2] - i["bbox"][0] > 50.0]
    if own and 0.75 * dpi <= max(own) <= 1.5 * dpi:             # pixel for pixel, so that no stroke is smeared over two
        dpi = int(round(max(own)))
    per = dpi / 72.0
    out: list[dict[str, Any]] = []
    for area in _apart(areas):
        clip = fitz.Rect(*area) & page.rect
        if clip.is_empty:
            continue
        pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY, alpha=False, clip=clip)
        grey = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, :pix.width].copy()
        if min(grey.shape) < 20:
            continue
        ink = pen_strokes(grey)
        ox, oy = pix.x, pix.y
        ink = _without_lettering(ink, [[v * per - o for v, o in zip(w[:4], (ox, oy, ox, oy))] for w in words])
        ink = without_floor_tiles(ink, mm_per_pt / per)
        for q, whole in outlines_in_ink(ink, mm_per_pt / per):
            p = [fitz.Point((x + ox + 0.5) / per, (y + oy + 0.5) / per) for x, y in q]
            xs, ys = [v.x for v in p], [v.y for v in p]
            out.append({"type": "s", "color": PEN, "fill": None, "width": 0.2, "dashes": "[] 0", "symbol": whole, "rect": fitz.Rect(min(xs), min(ys), max(xs), max(ys)),
                        "items": [("l", a, b) for a, b in zip(p, [*p[1:], p[0]])]})
    return out


def drawings_of_fittings(page: Any, regions: Sequence[Any], words: Sequence[Sequence[Any]], *, mm_per_pt: float) -> list[dict[str, Any]]:
    """What a plan that is a picture draws in its kitchens, bathrooms and laundries; nothing for a plan drawn in lines."""
    from shapely.geometry import Polygon

    from pb_residential_drawn_fixtures import KITCHEN_RE, LAUNDRY_RE, WET_RE
    from pb_residential_scan_redraw import picture_of, read_from_a_scan

    reach = 300.0 / mm_per_pt
    areas = []
    for r in regions or ():
        name = str(r.get("display_name") or "")
        if len(r.get("polygon_pdf_pts") or ()) >= 3 and (WET_RE.search(name) or LAUNDRY_RE.search(name) or KITCHEN_RE.search(name)):
            b = Polygon(r["polygon_pdf_pts"]).bounds
            if min(b[2] - b[0], b[3] - b[1]) * mm_per_pt >= 700.0:
                areas.append((b[0] - reach, b[1] - reach, b[2] + reach, b[3] + reach))
    if not areas:
        return []
    with picture_of(page) as picture:
        if picture is None or picture.rotation:
            return []
        return drawings_in_the_picture(picture, areas, words if read_from_a_scan(page.number) else (), mm_per_pt=mm_per_pt)


__all__ = ["drawings_of_fittings", "drawings_in_the_picture", "outlines_in_ink", "pen_strokes"]
