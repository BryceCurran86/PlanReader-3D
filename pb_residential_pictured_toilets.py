"""Toilet pans on a floor plan that is a picture, where there are no drawn lines to follow.

A pan is a closed pale shape with one end rounded through half a turn and square corners at the other. A basin has four corners alike and a
floor waste or a tap turns the whole way round."""
from __future__ import annotations

import math
from typing import Any, Sequence

PIXEL_MM = 8.0
STEP_MM = 40.0
ACROSS_MM = (280.0, 480.0)
LONG_MM = (330.0, 620.0)
FILLED = 0.82
DARKER_THAN = (110, 170)
GENTLE_DEG = 32.0
CORNER_DEG = 55.0


def _turns(outline, pixel_mm: float) -> list[float]:
    """How far the outline turns at each step of 40 mm round it."""
    import numpy as np

    ring = np.vstack([outline[-2:], outline, outline[:2]])
    smooth = np.stack([np.convolve(ring[:, j], np.ones(5) / 5.0, "valid") for j in (0, 1)], 1)
    closed = np.vstack([smooth, smooth[:1]])
    along = np.r_[0.0, np.cumsum(np.hypot(*np.diff(closed, axis=0).T))]
    count = int(along[-1] * pixel_mm / STEP_MM)
    if count < 12:
        return []
    at = np.linspace(0.0, along[-1], count, endpoint=False)
    pts = np.stack([np.interp(at, along, closed[:, j]) for j in (0, 1)], 1)
    on = np.roll(pts, -1, 0) - pts
    ways = np.arctan2(on[:, 1], on[:, 0])
    return [float(v) for v in np.degrees((np.roll(ways, -1) - ways + np.pi) % (2 * np.pi) - np.pi)]


def is_a_pan(turns: Sequence[float]) -> bool:
    """One end goes round gently through about half a turn, and two square corners close the other."""
    if not turns:
        return False
    if sum(turns) < 0:
        turns = [-t for t in turns]
    start = max(range(len(turns)), key=lambda i: turns[i])                  # begin at a corner, so that no curve is cut in two
    turns = [*turns[start:], *turns[:start]]
    curves, run, steps = [], 0.0, 0
    for t in [*turns, 999.0]:
        if 0.5 <= t <= GENTLE_DEG:
            run, steps = run + t, steps + 1
        else:
            if steps >= 7:
                curves.append(run)
            run, steps = 0.0, 0
    square = sum(1 for a, b in zip(turns, [*turns[1:], turns[0]]) if a >= CORNER_DEG or a < CORNER_DEG and b < CORNER_DEG and a > GENTLE_DEG / 2 and a + b >= 70.0)
    return len(curves) == 1 and 145.0 <= curves[0] <= 235.0 and 2 <= square <= 3 and min(turns) >= -12.0


def pictured_pans(page: Any, room, *, mm_per_pt: float) -> list[tuple[float, float]]:
    """The middle of each pan seen in the picture inside ``room``, a shapely polygon in page points."""
    import cv2
    import fitz
    import numpy as np
    from shapely.geometry import Point

    box = fitz.Rect(*room.bounds)
    zoom = mm_per_pt / PIXEL_MM
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=box * page.rotation_matrix, colorspace=fitz.csGRAY)
    grey = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width]
    back = ~page.rotation_matrix
    out: list[tuple[float, float]] = []
    for dark in DARKER_THAN:
        count, label, stats, _ = cv2.connectedComponentsWithStats((grey >= dark).astype(np.uint8), connectivity=4)
        for i in range(1, count):
            x, y, w, h, area = (int(v) for v in stats[i])
            short, long = sorted((w * PIXEL_MM, h * PIXEL_MM))
            if not (ACROSS_MM[0] <= short <= ACROSS_MM[1] and LONG_MM[0] <= long <= LONG_MM[1] and area >= FILLED * w * h):
                continue
            mask = (label[y:y + h, x:x + w] == i).astype(np.uint8)
            # a tile joint or a centre line that runs a little way into the pan is closed up again
            whole = cv2.morphologyEx(cv2.copyMakeBorder(mask, 6, 6, 6, 6, cv2.BORDER_CONSTANT), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
            found, _ = cv2.findContours(whole, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            if not is_a_pan(_turns(max(found, key=len)[:, 0, :].astype(float), PIXEL_MM)):
                continue
            at = fitz.Point((pix.x + x + w / 2.0) / zoom, (pix.y + y + h / 2.0) / zoom) * back
            if room.contains(Point(at.x, at.y)) and all(math.dist((at.x, at.y), p) * mm_per_pt > 520.0 for p in out):
                out.append((float(at.x), float(at.y)))
    return out


__all__ = ["is_a_pan", "pictured_pans"]
