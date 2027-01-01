"""Scanned sheets redrawn as lines, fills, arcs and words, so the ordinary plan reading can measure them.

A plan scanned to a picture has no lines and often no text. Nothing here measures a room or a wall: it only puts the ink
back as a drawing, in the place and at the thickness it has in the picture. The one ordered reading then runs on that copy, and every
result says it came from a scan.
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterable, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

import numpy as np

from pb_shared_native_vector_inventory import picture_info

MOSTLY_PICTURE = 0.8
FEW_DRAWINGS = 60
FEW_WORDS = 25
WORK_DPI = 200                       # every sheet is looked at this closely; the pixel sizes below go with it
LONG_LINE_PX, SHORT_LINE_PX = 40, 8
EVEN_TONE = 22.0                      # a fill is one tone right through; lines drawn close together are not
MOST_LINE_PX = 6                     # ink this thick is a filled wall
HEAVIEST_PEN_PX = 11.0               # the heaviest pen a wall is outlined with, on a plan that fills its sheet
SPECK_PX = 9
ARC_RADII_PX = (22.0, 260.0)
UNEVEN_SHARE = 0.12
FIT_PX = 1.3
_TAG_RE = re.compile(r"[A-Za-z]{1,3}[-.]?\d{1,3}[A-Za-z]?")
RING_PX, MOST_RINGS = (20, 90), 160
FAINT = 14                             # a thin pale stroke is at least this much darker than the paper beside it
FACE_PT = 0.8
TICK_PX = 12
FEWEST_RULED = 40                    # rows, and columns, of the picture that hold a long line


def is_scan(page: Any) -> bool:
    """A sheet that is one picture with next to nothing drawn over it."""
    area = abs(page.rect.width * page.rect.height)
    whole = 0.0
    for info in page.get_image_info():
        x0, y0, x1, y1 = info["bbox"]
        whole = max(whole, max(0.0, min(x1, page.rect.x1) - max(x0, page.rect.x0)) * max(0.0, min(y1, page.rect.y1) - max(y0, page.rect.y0)) / area)
    return whole >= MOSTLY_PICTURE and len(page.get_drawings()) < FEW_DRAWINGS


def _picture(page: Any) -> tuple[Any, float]:
    """The sheet in grey and its pixels to a point."""
    import fitz

    pix = page.get_pixmap(dpi=WORK_DPI, colorspace=fitz.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, :pix.width].copy(), pix.width / page.rect.width


def _tiles_alone(page: Any) -> Any:
    """A sheet with only the picture on it: the lettering and dimension lines laid over the tiles are not the building."""
    import fitz

    out = fitz.open()
    new = out.new_page(width=page.rect.width, height=page.rect.height)
    for info in picture_info(page):
        if info.get("xref"):
            new.insert_image(fitz.Rect(info["bbox"]), stream=page.parent.extract_image(info["xref"])["image"], keep_proportion=False)
    return out


def ink_of(grey: Any) -> Any:
    """Black where there is ink: darker than the paper by a clear margin, thin pale strokes included."""
    paper = float(np.percentile(grey, 90))
    return (grey < max(90.0, 0.72 * paper)).astype(np.uint8)


def _runs(ink: Any, length: int, flat: bool) -> Any:
    import cv2

    return cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, length) if flat else (length, 1), np.uint8))


def pen_changes(profile: Any) -> list[int]:
    """Where along a line its thickness changes for good, as from a wall's outline to the window drawn on in the same line."""
    import cv2

    n, look = len(profile), 9
    if n < 4 * look:
        return []
    calm = cv2.medianBlur(profile.astype(np.float32).reshape(1, -1), 5).ravel()
    total = np.concatenate([[0.0], np.cumsum(calm)])
    at = np.arange(look, n - look)
    before, after = (total[at] - total[at - look]) / look, (total[at + look] - total[at]) / look
    step = np.abs(after - before)
    big = (step >= 0.45) & (np.maximum(before, after) >= 1.45 * np.maximum(np.minimum(before, after), 0.1))
    cuts: list[int] = []
    k = 0
    while k < len(at):
        if big[k]:
            end = k
            while end + 1 < len(at) and big[end + 1]:
                end += 1
            best = k + int(np.argmax(step[k:end + 1]))
            if not cuts or at[best] - cuts[-1] >= look:
                cuts.append(int(at[best]))
            k = end + 1
        else:
            k += 1
    return cuts


def _two_strokes(across: Any) -> list[tuple[float, float]]:
    """(place, thickness) of the two thin lines a stroke is when the shade across it dips between two dark edges, as the glass of a window; else none."""
    n = len(across)
    if n < 4:
        return []
    k = min(range(1, n - 1), key=lambda i: across[i] if across[:i].max() > across[i] < across[i + 1:].max() else 9.0)
    if across[k] >= 0.8 * min(across[:k].max(), across[k + 1:].max()):
        return []
    at = np.arange(n) + 0.5
    halves = [np.where(at < k + 0.5, across, 0.0), np.where(at > k + 0.5, across, 0.0)]
    return [(float((at * h).sum() / h.sum()), float(h.sum())) for h in halves]


def straight_lines(ink: Any, grey: Any, length: int, flat: bool) -> list[tuple[float, float, float, float, float]]:
    """(x0, y0, x1, y1, thickness) in pixels of the level (or upright) strokes at least ``length`` long."""
    import cv2

    count, labels, stats, _c = cv2.connectedComponentsWithStats(_runs(ink, length, flat), connectivity=8)
    paper = float(np.percentile(grey, 90)) or 255.0
    out = []
    for n in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[n])
        long, deep = (w, h) if flat else (h, w)
        if deep > max(3 * MOST_LINE_PX if long >= LONG_LINE_PX else 0.6 * long, 0.12 * long):
            continue
        piece = labels[y:y + h, x:x + w] == n
        away = piece.sum(axis=1 if flat else 0)
        # strokes that touch along the way, as two wall faces meeting a cap, are told apart by the empty or thin row between them
        strong = away >= 0.35 * away.max()
        start = None
        for k in range(len(away) + 1):
            on = k < len(away) and strong[k]
            if on and start is None:
                start = k
            elif not on and start is not None:
                part = piece[start:k] if flat else piece[:, start:k]
                along = np.flatnonzero(part.any(axis=0 if flat else 1))
                a, b = float(along[0]), float(along[-1] + 1)
                if b - a >= length:
                    # the shade of its edge pixels says where between them the stroke really runs, and how wide it is
                    base = y if flat else x
                    first, last = max(0, base + start - 1), base + k + 1
                    strip = (grey[first:last, x:x + w] if flat else grey[y:y + h, first:last].T).astype(float)
                    shade = np.clip((paper - strip) / paper, 0.0, 1.0)
                    shade[shade < 0.08] = 0.0
                    typical = np.median(shade[:, int(a):int(b)], axis=1)
                    at = float(((np.arange(len(typical)) + 0.5) * typical).sum() / max(float(typical.sum()), 1e-6)) + first - base
                    dark = shade.sum(axis=0)
                    pair = _two_strokes(typical)
                    if pair:
                        for place, thick in pair:
                            c = place + first - base
                            out.append((x + a, y + c, x + b, y + c, thick) if flat else (x + c, y + a, x + c, y + b, thick))
                        start = None
                        continue
                    ends = [int(a), *(int(a) + c for c in pen_changes(dark[int(a):int(b)])), int(b)]
                    for p, q in zip(ends, ends[1:]):
                        thick = min(float(np.median(dark[p:q])), float(k - start) + 1.0)
                        out.append((x + p, y + at, x + q, y + at, thick) if flat else (x + at, y + p, x + at, y + q, thick))
                start = None
    return out


def _circle(points: Any) -> tuple[float, float, float, float] | None:
    x, y = points[:, 0], points[:, 1]
    a = np.c_[2 * x, 2 * y, np.ones(len(x))]
    try:
        cx, cy, c = np.linalg.lstsq(a, x * x + y * y, rcond=None)[0]
    except np.linalg.LinAlgError:
        return None
    r2 = c + cx * cx + cy * cy
    if r2 <= 0:
        return None
    r = math.sqrt(r2)
    return cx, cy, r, float(np.sqrt(np.mean((np.hypot(x - cx, y - cy) - r) ** 2)))


def _circle_in(points: Any) -> tuple[tuple[float, float, float, float] | None, Any]:
    """The circle most of ``points`` lie on, where an arc still has part of its leaf joined to it, and the points on it."""
    best = None
    rng = np.random.default_rng(0)
    for _ in range(60):
        trio = points[rng.choice(len(points), 3, replace=False)]
        fit = _circle(trio)
        if fit is None or not ARC_RADII_PX[0] <= fit[2] <= ARC_RADII_PX[1]:
            continue
        on = np.abs(np.hypot(points[:, 0] - fit[0], points[:, 1] - fit[1]) - fit[2]) <= FIT_PX
        if best is None or on.sum() > best.sum():
            best = on
    if best is None or best.sum() < max(20, 0.5 * len(points)):
        return None, points
    fit = _circle(points[best])
    return (fit if fit is not None and fit[3] <= FIT_PX else None), points[best]


def door_arcs(left: Any, ink: Any) -> list[tuple[float, float, float, float, float]]:
    """(cx, cy, radius, from, to) in pixels and degrees of the quarter circles in ``left``, carried on along the ink to their ends."""
    import cv2

    count, labels, stats, _c = cv2.connectedComponentsWithStats(left, connectivity=8)
    out = []
    lo, hi = ARC_RADII_PX
    for n in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[n])
        if max(w, h) < 0.5 * lo or max(w, h) > 1.2 * hi or min(w, h) < 5 or area > MOST_LINE_PX * (w + h):
            continue
        ys, xs = np.nonzero(labels[y:y + h, x:x + w] == n)
        pts = np.c_[xs + x + 0.5, ys + y + 0.5].astype(float)
        fit = _circle(pts)
        if fit is None or not lo <= fit[2] <= hi or fit[3] > FIT_PX:
            fit, pts = _circle_in(pts)
            if fit is None or not lo <= fit[2] <= hi:
                continue
        cx, cy, r, _rms = fit
        turn = np.degrees(np.arctan2(pts[:, 1] - cy, pts[:, 0] - cx))
        mid = math.degrees(math.atan2(np.sin(np.radians(turn)).mean(), np.cos(np.radians(turn)).mean()))
        off = (turn - mid + 180.0) % 360.0 - 180.0
        first, last = float(off.min()), float(off.max())
        if last - first < 35.0:
            continue

        def inked(deg: float) -> bool:
            t = math.radians(mid + deg)
            for d in (0.0, -1.0, 1.0, -2.0, 2.0):
                px, py = int(cx + (r + d) * math.cos(t)), int(cy + (r + d) * math.sin(t))
                if 0 <= py < ink.shape[0] and 0 <= px < ink.shape[1] and ink[py, px]:
                    return True
            return False

        step = 60.0 / r
        while last - first < 92.0 and sum(inked(last + k * step) for k in range(1, 7)) >= 3:       # a pale sweep breaks up in places
            last += step
        while last - first < 92.0 and sum(inked(first - k * step) for k in range(1, 7)) >= 3:
            first -= step
        if 40.0 <= last - first <= 100.0:
            # an arc drawn from a wall ends square to it: within a few degrees of level or upright is level or upright
            square = lambda t: 90.0 * round(t / 90.0) if abs(t - 90.0 * round(t / 90.0)) <= 9.0 else t
            out.append((cx, cy, r, square(mid + first), square(mid + last)))
    return out


DASH_PX = (4, 34)


def dashed_arcs(left: Any, faint: Any) -> list[tuple[float, float, float, float, float]]:
    """(cx, cy, radius, from, to) of quarter circles drawn in dashes, as many offices draw a door's swing.

    Each dash is too short to show its curve. Three in a row that stand on one circle give it, and it is a swing only when dashes and gaps
    go round a quarter of that circle evenly and nothing goes on past its ends.
    """
    import cv2

    count, labels, stats, mids = cv2.connectedComponentsWithStats(left, connectivity=8)
    bits = []
    for n in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[n])
        if DASH_PX[0] <= max(w, h) <= DASH_PX[1] and area <= 3.2 * math.hypot(w, h) + 3:
            ys, xs = np.nonzero(labels[y:y + h, x:x + w] == n)
            pts = np.c_[xs + x + 0.5, ys + y + 0.5].astype(float)
            off = pts - pts.mean(axis=0)
            values, ways = np.linalg.eigh(off.T @ off / len(off))
            if values[0] <= 1.2 and values[1] >= 2.0 * max(values[0], 0.3):
                bits.append((pts.mean(axis=0), ways[:, 1], pts))
    if len(bits) < 4:
        return []
    at = np.array([b[0] for b in bits])
    way = np.array([b[1] for b in bits])
    out: list[tuple[float, float, float, float, float]] = []
    used: set[int] = set()
    lo, hi = ARC_RADII_PX
    for i in range(len(bits)):
        if i in used:
            continue
        gap = np.hypot(*(at - at[i]).T)
        near = [int(j) for j in np.argsort(gap)[1:14] if gap[j] <= 70.0 and int(j) not in used]
        best = None
        for j in near:
            # two dashes of one circle: the square to each points at the centre
            a, b = way[i], way[j]
            turn = a[0] * b[1] - a[1] * b[0]
            if abs(turn) < 0.03:
                continue
            na, nb = np.array([-a[1], a[0]]), np.array([-b[1], b[0]])
            try:
                t = np.linalg.solve(np.c_[na, -nb], at[j] - at[i])
            except np.linalg.LinAlgError:
                continue
            if not lo * 0.7 <= abs(t[0]) <= hi * 1.4 or abs(abs(t[0]) - abs(t[1])) > 0.25 * abs(t[0]):
                continue
            guess, r = at[i] + na * t[0], abs(t[0])
            for _again in range(3):
                from_c = at - guess
                away = np.hypot(from_c[:, 0], from_c[:, 1])
                square = np.abs((from_c * way).sum(axis=1)) / np.maximum(away, 1e-6)
                on = [int(k) for k in np.flatnonzero((np.abs(away - r) <= 0.06 * r + 2.0) & (square <= 0.3)) if int(k) not in used]
                if len(on) < 4:
                    break
                fit = _circle(np.concatenate([bits[k][2] for k in on]))
                if fit is None:
                    on = []
                    break
                guess, r = np.array(fit[:2]), fit[2]
            else:
                on = [k for k in on if abs(math.hypot(*(at[k] - guess)) - r) <= 2.0]
                if len(on) >= 4 and lo <= r <= hi and (best is None or len(on) > len(best[2])):
                    best = (guess, r, on)
        if best is None:
            continue
        centre, r, on = best
        fit = _circle(np.concatenate([bits[k][2] for k in on]))
        if fit is None or fit[3] > FIT_PX:
            continue
        cx, cy, r, _rms = fit
        turns = np.sort(np.concatenate([np.degrees(np.arctan2(bits[k][2][:, 1] - cy, bits[k][2][:, 0] - cx)) for k in on]) % 360.0)
        gaps = np.diff(np.r_[turns, turns[0] + 360.0])
        widest = int(np.argmax(gaps))
        first, last = float(turns[(widest + 1) % len(turns)]), float(turns[widest])
        sweep = (last - first) % 360.0
        inner = np.delete(gaps, widest)
        if not 62.0 <= sweep <= 97.0 or float(inner.max()) > max(14.0, 1500.0 / r):
            continue
        spokes = np.linspace(first, first + sweep, max(24, int(r * math.radians(sweep) / 1.5)))
        inked = [any(0 <= int(cy + (r + d) * math.sin(math.radians(t))) < faint.shape[0] and 0 <= int(cx + (r + d) * math.cos(math.radians(t))) < faint.shape[1]
                     and faint[int(cy + (r + d) * math.sin(math.radians(t))), int(cx + (r + d) * math.cos(math.radians(t)))] for d in (-1.0, 0.0, 1.0)) for t in spokes]
        if sum(inked) < 0.4 * len(inked):
            continue
        used.update(on)
        ends = [90.0 * round(t / 90.0) if abs(t - 90.0 * round(t / 90.0)) <= 14.0 else t for t in (first, first + sweep)]
        out.append((cx, cy, r, ends[0], ends[1]))
    return out


def slanted_lines(left: Any) -> list[tuple[float, float, float, float]]:
    import cv2

    count, labels, stats, _c = cv2.connectedComponentsWithStats(left, connectivity=8)
    out = []
    for n in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[n])
        if math.hypot(w, h) < 14 or area > 5 * math.hypot(w, h):
            continue
        ys, xs = np.nonzero(labels[y:y + h, x:x + w] == n)
        pts = np.c_[xs + x + 0.5, ys + y + 0.5].astype(float)
        mean = pts.mean(axis=0)
        _u, s, vt = np.linalg.svd(pts - mean, full_matrices=False)
        if s[1] / math.sqrt(len(pts)) > FIT_PX:
            continue
        t = (pts - mean) @ vt[0]
        a, b = mean + vt[0] * t.min(), mean + vt[0] * t.max()
        out.append((float(a[0]), float(a[1]), float(b[0]), float(b[1])))
    return out


def _edges(piece: Any, x: int, y: int) -> list[Any]:
    """The outlines of the ones in ``piece``, whose corner stands at (x, y), along the pixels' own edges."""
    import cv2

    twice = np.kron(np.pad(piece, 1), np.ones((2, 2), np.uint8))
    rings, _h = cv2.findContours(twice, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for ring in rings:
        points = cv2.approxPolyDP(ring, 1.0, True).reshape(-1, 2).astype(float)
        if len(points) < 3:
            continue
        # a corner found on the low side of a doubled pixel is its edge; one on the high side is half a pixel short of it
        points = np.where(points % 2 == 0, points / 2.0, (points + 1.0) / 2.0) - 1.0 + (x, y)
        out.append(points)
    return out


def _holes(piece: Any) -> list[tuple[int, int, int, int, int, float]]:
    """Each bare place shut in by the ink of ``piece``: its box, its area and how wide it is at its widest."""
    import cv2

    count, labels, stats, _c = cv2.connectedComponentsWithStats((1 - np.pad(piece, 1)).astype(np.uint8), connectivity=4)
    outside = labels[0, 0]
    out = []
    for n in range(1, count):
        if n == outside:
            continue
        x, y, w, h, area = (int(v) for v in stats[n])
        bare = np.pad((labels[y:y + h, x:x + w] == n).astype(np.uint8), 1)
        out.append((x - 1, y - 1, w, h, area, 2.0 * float(cv2.distanceTransform(bare, cv2.DIST_L2, 3).max())))
    return out


def _hollow_wall(piece: Any, holes: Sequence[tuple[int, int, int, int, int, float]]) -> bool:
    """Ink that is the heavy outline of a wall left white inside: a pen's thickness of ink round long, narrow bare strips."""
    import cv2

    pen = 2.0 * float(cv2.distanceTransform(np.pad(piece, 1), cv2.DIST_L2, 3).max())
    strips = [h for h in holes if h[5] >= 3.0 and max(h[2], h[3]) >= 2.0 * h[5] and h[5] <= 4.0 * pen]
    return pen <= HEAVIEST_PEN_PX and bool(strips) and sum(h[4] for h in strips) >= 0.25 * float(piece.sum())


def _without_holes(piece: Any, x: int, y: int, deep: int = 0) -> list[tuple[Any, int, int]]:
    """``piece`` cut through every hole, so that no part goes right round one: a room ringed by solid walls is not part of them."""
    import cv2

    holes = [h for h in _holes(piece) if h[4] > SPECK_PX]
    if not holes or deep > 40:
        filled = piece.copy()
        for hx, hy, w, h, area, _wide in _holes(piece):
            if area <= SPECK_PX:
                filled[hy:hy + h, hx:hx + w] = 1
        return [(filled, x, y)]
    hx, hy, w, h, _area, _wide = max(holes, key=lambda q: q[4])
    at, across = (hx + w // 2, True) if piece[:, hx + w // 2].sum() <= piece[hy + h // 2].sum() else (hy + h // 2, False)
    out = []
    for part, dx, dy in ((piece[:, :at], 0, 0), (piece[:, at:], at, 0)) if across else ((piece[:at], 0, 0), (piece[at:], 0, at)):
        count, labels, stats, _c = cv2.connectedComponentsWithStats(part.copy(), connectivity=4)
        for n in range(1, count):
            px, py, pw, ph, area = (int(v) for v in stats[n])
            if area > SPECK_PX:
                out += _without_holes((labels[py:py + ph, px:px + pw] == n).astype(np.uint8), x + dx + px, y + dy + py, deep + 1)
    return out


def filled_walls(ink: Any, grey: Any) -> tuple[list[tuple[Any, float, str]], Any, Any]:
    """The outlines of ink too thick to be a line with the tone of each, that ink, and thick ink that is really lines drawn close together."""
    import cv2

    solid = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((MOST_LINE_PX - 1, MOST_LINE_PX - 1), np.uint8))
    count, labels, stats, _c = cv2.connectedComponentsWithStats(solid, connectivity=4)
    keep, close = np.zeros_like(solid), np.zeros_like(solid)
    out = []
    for n in range(1, count):
        x, y, w, h = (int(v) for v in stats[n][:4])
        if max(w, h) < 2 * MOST_LINE_PX:
            continue
        piece = (labels[y:y + h, x:x + w] == n).astype(np.uint8)
        if _hollow_wall(piece, _holes(piece)):
            continue                                                # two heavy lines and the ends between them: left to be drawn as lines
        inside, core = (cv2.erode(np.pad(piece, 2), np.ones((k, k), np.uint8))[2:-2, 2:-2] > 0 for k in (3, 5))
        if core.sum() >= 0.2 * inside.sum():
            inside = core                                           # a scanner's soft edge runs a pixel or two into the wall
        tones = grey[y:y + h, x:x + w][inside]
        if tones.size and float((np.abs(tones.astype(float) - float(np.median(tones))) > 1.5 * EVEN_TONE).mean()) > UNEVEN_SHARE:
            close[y:y + h, x:x + w] |= piece
            continue
        keep[y:y + h, x:x + w] |= piece
        tone = float(np.median(tones)) / 255.0 if tones.size else 0.0
        parts, faces = _without_holes(piece, x, y), _edges(piece, x, y)
        if len(parts) == 1:
            out += [(r, tone, "both") for r in _edges(*parts[0])]
        else:                                                       # the faces run on past where the tone was cut to go round a room
            out += [(r, tone, "fill") for part in parts for r in _edges(*part)] + [(r, tone, "face") for r in faces]
    return out, keep, close


def pale_walls(grey: Any, ink: Any) -> list[tuple[Any, float]]:
    """Strips of one even pale tone at least two pixels across, as walls filled grey between their two lines, with the tone of each."""
    import cv2

    paper = float(np.percentile(grey, 90))
    tint = ((grey < 0.94 * paper) & (grey >= 0.35 * paper)).astype(np.uint8)
    even = np.abs(grey.astype(np.int16) - cv2.medianBlur(grey, 3).astype(np.int16)) <= 6
    toned = tint & even.astype(np.uint8)
    solid = cv2.morphologyEx(toned, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    for shape in ((2, 2 * MOST_LINE_PX), (2 * MOST_LINE_PX, 2)):    # a thin wall's fill is two clean pixels wide between its lines
        solid |= cv2.morphologyEx(toned, cv2.MORPH_OPEN, np.ones(shape, np.uint8))
    count, labels, stats, _c = cv2.connectedComponentsWithStats(solid, connectivity=4)
    out = []
    for n in range(1, count):
        x, y, w, h, area = (int(v) for v in stats[n])
        if max(w, h) < 2 * MOST_LINE_PX or area < 40:
            continue
        piece = (labels[y:y + h, x:x + w] == n).astype(np.uint8)
        tones = grey[y:y + h, x:x + w][piece > 0]
        if float(tones.std()) > 0.5 * EVEN_TONE:
            continue
        # a wall's tone is held between the lines of its faces; a pale floorboard, tile joint or shadow is not
        room = ink[max(0, y - 3):y + h + 3, max(0, x - 3):x + w + 3]
        apart = np.pad(piece, ((min(3, y), 3), (min(3, x), 3)))[:room.shape[0], :room.shape[1]]
        rim = cv2.dilate(apart, np.ones((7, 7), np.uint8)) - cv2.dilate(apart, np.ones((3, 3), np.uint8))
        if (room[rim > 0] > 0).mean() < 0.55:
            continue
        # out to the middle of the lines either side: the edge pixels are a mix of the line and the tone
        grown = cv2.dilate(np.pad(piece, 2), np.ones((3, 3), np.uint8))
        out += [(r, float(np.median(tones)) / 255.0) for r in _edges(grown, x - 2, y - 2)]
    return out


def _out_past_lettering(lines: Sequence[tuple[float, ...]], words: Sequence[Any]) -> list[tuple[float, ...]]:
    """The strokes that start in a word and run out of it: a witness line under a small number, not part of a letter."""
    out = []
    for ln in lines:
        for word in words:
            x0, y0, x1, y1 = word[1] - 1, word[2] - 1, word[3] + 1, word[4] + 1
            if ln[0] < x1 and ln[2] > x0 and ln[1] < y1 and ln[3] > y0:
                if max(x0 - ln[0], ln[2] - x1, y0 - ln[1], ln[3] - y1) >= 4:
                    out.append(ln)
                break
    return out


def carried_past_words(lines: list[tuple[float, float, float, float, float]], words: Sequence[Any]) -> list[tuple[float, float, float, float, float]]:
    """Lines broken where a number is written in them, drawn through: a dimension line runs from tick to tick."""
    out = list(lines)
    for flat in (True, False):
        at, lo, hi = (1, 0, 2) if flat else (0, 1, 3)
        ways = [ln for ln in lines if (ln[1] == ln[3]) == flat]
        for word in words:
            a, b, c, d = (word[1], word[3], word[2], word[4]) if flat else (word[2], word[4], word[1], word[3])
            if (word[3] - word[1] >= word[4] - word[2]) != flat:
                continue
            level = [ln for ln in ways if c - 1 <= ln[at] <= d + 1]
            before = [ln for ln in level if a - 14 <= ln[hi] <= a + 6]
            after = [ln for ln in level if b - 6 <= ln[lo] <= b + 14]
            for p in before:
                q = min((q for q in after if abs(q[at] - p[at]) <= 1.2), key=lambda q: q[lo], default=None)
                if q is not None:
                    out.append((p[hi], p[at], q[lo], p[at], p[4]) if flat else (p[at], p[hi], p[at], q[lo], p[4]))
    return out


def _read_words(grey: Any, ocr_engine: Any) -> list[tuple[str, float, float, float, float, bool]]:
    """(text, x0, y0, x1, y1, upright?) in pixels, both ways up the sheet."""
    out: list[tuple[str, float, float, float, float, bool]] = []
    high, wide = grey.shape
    for turned in (False, True):
        look = np.rot90(grey, k=-1) if turned else grey                    # turned: lettering that reads up the sheet
        read = ocr_engine(np.stack([look] * 3, axis=-1).copy())
        boxes = getattr(read, "boxes", None)
        for text, quad, sure in zip(getattr(read, "txts", None) or (), () if boxes is None else boxes, getattr(read, "scores", None) or ()):
            xs, ys = [float(q[0]) for q in quad], [float(q[1]) for q in quad]
            x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
            text = str(text).strip()
            if not text or float(sure) < 0.6 or (x1 - x0) < 0.8 * (y1 - y0) and len(text) > 1 or turned and not re.search(r"\w", text):
                continue
            if turned:
                x0, y0, x1, y1 = y0, high - x1, y1, high - x0
            if any(min(x1, b[3]) - max(x0, b[1]) > 0.5 * min(x1 - x0, b[3] - b[1]) and min(y1, b[4]) - max(y0, b[2]) > 0.5 * min(y1 - y0, b[4] - b[2]) for b in out):
                continue
            out.append((text, x0, y0, x1, y1, turned))
    return out


def _ringed(ink: Any) -> list[tuple[int, int, int, int]]:
    """Boxes inside the round or six-sided balloons that carry a tag: hollow shapes about as wide as high, joined to little else."""
    import cv2

    out = []
    shapes, _tree = cv2.findContours(1 - ink, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    for shape in shapes:
        x, y, w, h = cv2.boundingRect(shape)
        area = cv2.contourArea(shape)
        share = area / (w * h)
        pill = w <= 2.0 * h and (1.0 + 0.2732 * (1.0 - h / w)) * 0.7 <= share <= 0.94 if w > 1.2 * h else False     # a tag with round ends
        if RING_PX[0] <= min(w, h) and max(w, h) <= RING_PX[1] and (pill or max(w, h) <= 1.2 * min(w, h) and 0.7 <= share <= 0.88):
            held = ink[y + 2:y + h - 2, x + 2:x + w - 2]
            if 0.04 <= held.mean() <= 0.5:
                out.append((x, y, w, h))
    return out[:MOST_RINGS]


def _right_way_up(tag: str) -> str:
    """A window's tag read upside down: 8M is W8, 6M is W9."""
    return "W" + tag[:-1][::-1].translate(str.maketrans("69", "96")) if re.fullmatch(r"[01689]{1,2}M", tag) else tag


def _ringed_words(grey: Any, ink: Any, words: Sequence[Any], ocr_engine: Any) -> list[tuple[str, float, float, float, float, bool]]:
    """What is printed in each balloon nothing was read in, looked at close up."""
    import cv2

    rings = [b for b in _ringed(ink) if not any(b[0] <= (x0 + x1) / 2 <= b[0] + b[2] and b[1] <= (y0 + y1) / 2 <= b[1] + b[3] for _t, x0, y0, x1, y1, _u in words)]
    if not rings:
        return []
    cell, across = 200, 8
    sheet = np.full((cell * -(-len(rings) // across), cell * across), 255, np.uint8)
    for n, (x, y, w, h) in enumerate(rings):
        patch = grey[y:y + h, x:x + w].copy()
        rows, cols = np.ogrid[:h, :w]
        reach = h / 2.0 - 2
        off = np.maximum(np.abs(cols - w / 2) - max(0.0, (w - h) / 2.0), 0.0) if w > 1.2 * h else (cols - w / 2) * (reach / (w / 2 - 2))
        patch[off ** 2 + (rows - h / 2) ** 2 > reach ** 2] = 255                                            # its own outline is not lettering
        patch = cv2.resize(patch, (150, 150 if w <= 1.2 * h else max(60, int(150 * h / w))), interpolation=cv2.INTER_CUBIC)
        r, c = divmod(n, across)
        sheet[r * cell + 25:r * cell + 25 + patch.shape[0], c * cell + 25:c * cell + 175] = patch
    found = ocr_engine(cv2.cvtColor(sheet, cv2.COLOR_GRAY2BGR))
    out = []
    for box, text, score in zip(*(getattr(found, k, None) if getattr(found, k, None) is not None else () for k in ("boxes", "txts", "scores"))):
        if float(score) < 0.6:
            continue
        cx, cy = sum(p[0] for p in box) / 4.0, sum(p[1] for p in box) / 4.0
        n = int(cy // cell) * across + int(cx // cell)
        if n >= len(rings) or max(p[0] for p in box) - min(p[0] for p in box) > cell:
            continue
        x, y, w, h = rings[n]
        tall = 150.0 if w <= 1.2 * h else max(60, int(150 * h / w))
        px, py = [x + (p[0] % cell - 25) * w / 150.0 for p in box], [y + (p[1] % cell - 25) * h / tall for p in box]
        tag = _right_way_up(str(text).strip().replace(" ", ""))
        if _TAG_RE.fullmatch(tag) and not any(tag == o[0] and abs(o[1] - x) < RING_PX[1] and abs(o[2] - y) < RING_PX[1] for o in out):
            out.append((tag, float(max(x, min(px))), float(max(y, min(py))), float(min(x + w, max(px))), float(min(y + h, max(py))), False))
    return out


LONE_PX, MOST_LONE = (9, 40), 320
GRID_PX = (14.0, 90.0)                 # floor tiles are drawn this far apart
GRID_TONE, GRID_PT = 0.5, 0.37         # as the pale pen that floor tiles are drawn with


def _lone_signs(ink: Any, words: Sequence[Any]) -> list[tuple[int, int, int, int]]:
    """Boxes round one or two letter-sized marks that stand in the clear and were not read: a room's number, a fixture's letters."""
    import cv2

    count, _labels, stats, _c = cv2.connectedComponentsWithStats(ink, connectivity=8)
    small = [(int(x), int(y), int(w), int(h)) for x, y, w, h, area in stats[1:count]
             if LONE_PX[0] <= h <= LONE_PX[1] and 2 <= w <= 1.3 * h and 0.08 * w * h <= area]
    out: list[tuple[int, int, int, int]] = []
    used: set[int] = set()
    for i, (x, y, w, h) in enumerate(small):
        if i in used:
            continue
        mates = [j for j, (a, b, c, d) in enumerate(small) if j != i and j not in used and abs(d - h) <= 0.25 * h and abs(b - y) <= 0.25 * h and 0 <= a - (x + w) <= 0.5 * h]
        if len(mates) > 1:
            continue
        x1 = x + w
        if mates:
            used.add(mates[0])
            x1 = small[mates[0]][0] + small[mates[0]][2]
        give = max(3, int(0.45 * h))
        near = max(2, give // 2)                                             # the line of a note may follow close under it
        top, left = max(0, y - near), max(0, x - give)
        around = ink[top:y + h + near, left:x1 + give]
        if int(around.sum()) > int(ink[y:y + h, x:x1].sum()) + 2:             # something is drawn or written beside it
            continue
        if any(min(x1, b[3]) > max(x, b[1]) and min(y + h, b[4]) > max(y, b[2]) for b in words):
            continue
        out.append((x, y, x1 - x, h))
    return out[:MOST_LONE]


def _lone_words(grey: Any, ink: Any, words: Sequence[Any], ocr_engine: Any) -> list[tuple[str, float, float, float, float, bool]]:
    """Each lone sign looked at close up, and kept only when it is read twice alike, beside different neighbours."""
    import cv2

    signs = _lone_signs(ink, words)
    if not signs:
        return []
    cell, across, high = 160, 10, 64
    said: list[dict[int, str]] = []
    for twice in (False, True):
        order = list(reversed(range(len(signs)))) if twice else list(range(len(signs)))
        sheet = np.full((cell * -(-len(signs) // across), cell * across), 255, np.uint8)
        for place, n in enumerate(order):
            x, y, w, h = signs[n]
            patch = grey[max(0, y - 2):y + h + 2, max(0, x - 2):x + w + 2]
            tall = high + (8 if twice else 0)
            patch = cv2.resize(patch, (max(8, min(cell - 30, int(patch.shape[1] * tall / patch.shape[0]))), tall), interpolation=cv2.INTER_CUBIC)
            r, c = divmod(place, across)
            sheet[r * cell + 40:r * cell + 40 + patch.shape[0], c * cell + 15:c * cell + 15 + patch.shape[1]] = patch
        found, got = ocr_engine(cv2.cvtColor(sheet, cv2.COLOR_GRAY2BGR)), {}
        for box, text, score in zip(*(getattr(found, k, None) if getattr(found, k, None) is not None else () for k in ("boxes", "txts", "scores"))):
            place = int(sum(p[1] for p in box) / 4.0 // cell) * across + int(sum(p[0] for p in box) / 4.0 // cell)
            if float(score) >= 0.7 and place < len(order) and max(p[0] for p in box) - min(p[0] for p in box) <= cell:
                got[order[place]] = str(text).strip()
        said.append(got)
    return [(text, float(signs[n][0]), float(signs[n][1]), float(signs[n][0] + signs[n][2]), float(signs[n][1] + signs[n][3]), False)
            for n, text in sorted(said[0].items()) if said[1].get(n) == text and re.fullmatch(r"\d{1,2}|[A-Z]{1,2}", text)]


def without_label_boxes(ink: Any, words: Sequence[Any]) -> Any:
    """The ink less the small box drawn round a note, as round a ceiling height: a frame on its own with the words filling it."""
    import cv2

    count, labels, stats, _c = cv2.connectedComponentsWithStats(ink, connectivity=8)
    out = ink.copy()
    for _t, x0, y0, x1, y1, up in words:
        wide, high = x1 - x0, y1 - y0
        line = min(wide, high)
        a, b = max(0, int(x0 - 1.2 * line)), max(0, int(y0 - 1.2 * line))
        near = labels[b:int(y1 + 1.2 * line) + 1, a:int(x1 + 1.2 * line) + 1]
        for n in np.unique(near):
            if n == 0:
                continue
            x, y, w, h, area = (int(v) for v in stats[n])
            if x <= x0 + 2 and y <= y0 + 2 and x + w >= x1 - 2 and y + h >= y1 - 2 and w <= wide + 2.4 * line and h <= high + 2.4 * line:
                piece = labels[y:y + h, x:x + w] == n
                edge = [piece[:4].any(axis=0).mean(), piece[-4:].any(axis=0).mean(), piece[:, :4].any(axis=1).mean(), piece[:, -4:].any(axis=1).mean()]
                if min(edge) >= 0.9 and not piece[int(0.3 * h):int(0.7 * h), int(0.2 * w):int(0.8 * w)].mean() > 0.35:
                    out[y:y + h, x:x + w][piece] = 0
    return out


def floor_grid(lines: Sequence[tuple[float, float, float, float, float]]) -> set[int]:
    """Which lines are floor tiles: thin, evenly spaced, and crossed by others spaced the same."""
    flat = {True: [], False: []}
    for n, (x0, y0, x1, y1, thick) in enumerate(lines):
        level = y0 == y1
        if max(x1 - x0, y1 - y0) >= LONG_LINE_PX:
            flat[level].append((y0, x0, x1, thick, n) if level else (x0, y0, y1, thick, n))
    if not flat[True] or not flat[False]:
        return set()
    pens = sorted(t for side in flat.values() for _a, _lo, _hi, t, _n in side)
    thin = pens[len(pens) // 4] * 1.35                                       # the finest quarter of the sheet's pens
    steps: dict[bool, dict[int, float]] = {}
    for level, side in flat.items():
        side = [ln for ln in side if ln[3] <= thin]
        got: dict[int, float] = {}
        for at, lo, hi, _t, n in side:
            above = sorted({round(b - at, 1) for b, p, q, _u, _m in side if GRID_PX[0] <= b - at <= GRID_PX[1] and min(hi, q) - max(lo, p) > 0.3 * min(hi - lo, q - p)})
            below = sorted({round(at - b, 1) for b, p, q, _u, _m in side if GRID_PX[0] <= at - b <= GRID_PX[1] and min(hi, q) - max(lo, p) > 0.3 * min(hi - lo, q - p)})
            pitch = next((u for u in above for v in below if abs(u - v) <= 1.0), None)
            if pitch is not None:
                got[n] = pitch
        steps[level] = got
    out: set[int] = set()
    for level in (True, False):
        for at, lo, hi, _t, n in flat[level]:
            pitch = steps[level].get(n)
            if pitch is None:
                continue
            across = sorted(b for b, p, q, _u, m in flat[not level] if m in steps[not level] and abs(steps[not level][m] - pitch) <= 1.0 and lo - 3 <= b <= hi + 3 and p - 3 <= at <= q + 3)
            if len(across) >= 2:
                out.add(n)
    return out


SAME_LEVEL_PX, CORNER_PX = 0.8, 3.6


def squared_up(lines: Sequence[tuple[float, float, float, float, float]]) -> list[tuple[float, float, float, float, float]]:
    """The level and upright lines as they were drawn before they were a picture: pieces of one line on one level, and ends on the middle
    of the line they meet.

    A stroke in a picture is as long as its ink, so at a corner it runs half the other line's thickness too far, and where its pen changes the
    place is known only to a pixel or two.
    """
    rows = [list(ln) for ln in lines]
    for level in (True, False):
        at, lo, hi = (1, 0, 2) if level else (0, 1, 3)
        mine = sorted((r for r in rows if (r[1] == r[3]) == level), key=lambda r: r[at])
        k = 0
        while k < len(mine):
            j = k
            while j + 1 < len(mine) and mine[j + 1][at] - mine[k][at] <= SAME_LEVEL_PX:
                j += 1
            group = sorted(mine[k:j + 1], key=lambda r: r[lo])
            run: list[list[float]] = []
            reach = -1e9
            for r in [*group, None]:
                if r is not None and run and r[lo] <= reach + 12 and r[lo] >= reach - 12:       # end to end, not side by side
                    run.append(r)
                    reach = max(reach, r[hi])
                    continue
                if len(run) > 1:
                    weight = [(q[hi] - q[lo]) * max(q[4], 0.3) for q in run]
                    middle = sum(q[at] * w for q, w in zip(run, weight)) / sum(weight)
                    for q in run:
                        q[at] = q[at + 2] = middle
                if r is not None:
                    run, reach = [r], r[hi]
            k = j + 1
    for level in (True, False):
        at, lo, hi = (1, 0, 2) if level else (0, 1, 3)
        over, c_lo, c_hi = (0, 1, 3) if level else (1, 0, 2)
        cross = sorted((r for r in rows if (r[1] == r[3]) != level), key=lambda r: r[over])
        places = np.array([r[over] for r in cross])
        if not len(places):
            continue

        def corner(r: Any, end: int) -> float | None:
            """The middle of the line this end meets; a wall's end is at a line drawn as heavy, before any finer one beside it."""
            best = None
            for c in cross[int(np.searchsorted(places, r[end] - 6.0)):int(np.searchsorted(places, r[end] + 6.0))]:
                gap = abs(c[over] - r[end])
                if gap > max(CORNER_PX, c[4] / 2.0 + 1.0) or not c[c_lo] - 3.0 <= r[at] <= c[c_hi] + 3.0:
                    continue
                rank = (c[4] < 0.6 * r[4], gap)
                if best is None or rank < best[0]:
                    best = (rank, c[over])
            return None if best is None else best[1]

        mine = sorted((r for r in rows if (r[1] == r[3]) == level and r[hi] - r[lo] >= SHORT_LINE_PX), key=lambda r: (r[at], r[lo]))
        joined = {}                                                            # where the pen changes, the heavier piece says where
        for a, b in zip(mine, mine[1:]):
            if a[at] == b[at] and abs(a[hi] - b[lo]) <= 1.0:
                joined[id(a), hi] = joined[id(b), lo] = (a, hi) if a[4] >= b[4] else (b, lo)
        moves = []
        for r in mine:
            for end in (lo, hi):
                other, its = joined.get((id(r), end), (r, end))
                to = corner(other, its)
                if to is not None:
                    moves.append((r, end, to))
        for r, end, to in moves:
            if abs((r[hi] if end == lo else r[lo]) - to) >= 4.0:
                r[end] = to
    return [tuple(r) for r in rows]


def redraw_page(out: Any, page: Any, ocr_engine: Any, *, tiles: bool = False) -> dict[str, int]:
    """Add to ``out`` a page the size of ``page`` with its ink as drawing. Returns what was drawn.

    ``tiles``: the building is in the picture and the lettering lies over it, so only the picture is redrawn and no ink is lost under a word.
    """
    import cv2
    import fitz

    if tiles:
        with _tiles_alone(page) as only:
            grey, per = _picture(only[0])
    else:
        grey, per = _picture(page)
    ink = ink_of(grey)
    have = [w for w in page.get_text("words") if str(w[4]).strip()]
    if len(have) >= FEW_WORDS:
        words = [(str(w[4]), w[0] * per, w[1] * per, w[2] * per, w[3] * per, (w[3] - w[1]) > 1.6 * (w[2] - w[0]) and len(str(w[4])) > 1) for w in have]
    else:
        words = _read_words(grey, ocr_engine) if ocr_engine is not None else []
    if ocr_engine is not None:
        words = [*words, *_ringed_words(grey, ink, words, ocr_engine)]
        if not tiles:
            words = [*words, *_lone_words(grey, ink, words, ocr_engine)]
    if not tiles:
        ink = without_label_boxes(ink, words)
    bare = ink.copy()
    for _t, x0, y0, x1, y1, _up in () if tiles else words:
        bare[max(0, int(y0)):int(y1) + 1, max(0, int(x0)):int(x1) + 1] = 0
    rings, solid, close = filled_walls(bare, grey)
    ridges = (grey.astype(np.int16) < cv2.blur(grey, (5, 5)).astype(np.int16) - 6).astype(np.uint8)
    ridges = np.where(cv2.dilate(close, np.ones((3, 3), np.uint8)) > 0, ridges, 1).astype(np.uint8)
    clear = (1 - solid) & ridges
    strokes, whole = bare & clear, ink & clear                      # a long line is followed through lettering that touches it
    lines, left, long = [], strokes.copy(), {}
    for flat in (True, False):
        lines += straight_lines(whole, grey, LONG_LINE_PX, flat)
        long[flat] = cv2.dilate(_runs(whole, LONG_LINE_PX, flat), np.ones((3, 1) if flat else (1, 3), np.uint8))
        left &= ~long[flat]
    lines = lines if tiles else carried_past_words(lines, words)
    faint = (grey.astype(np.int16) < cv2.blur(grey, (25, 25)).astype(np.int16) - FAINT).astype(np.uint8)
    arcs = door_arcs(left, faint | strokes)
    for cx, cy, r, a, b in arcs:
        cv2.ellipse(left, (int(cx), int(cy)), (int(round(r)), int(round(r))), 0.0, a - 2, b + 2, 0, 5)
    if not tiles:
        swung = dashed_arcs(left, faint | strokes)
        for cx, cy, r, a, b in swung:
            cv2.ellipse(left, (int(cx), int(cy)), (int(round(r)), int(round(r))), 0.0, a - 2, b + 2, 0, 5)
        arcs = [*arcs, *swung]
    for flat in (True, False):
        rest = strokes & ~long[flat]                                # a short tick keeps the part that crosses the line it stands on
        lines += straight_lines(rest, grey, SHORT_LINE_PX, flat)
        lines += _out_past_lettering(straight_lines(whole & ~long[flat], grey, TICK_PX, flat), words)
        left &= ~cv2.dilate(_runs(rest, SHORT_LINE_PX, flat), np.ones((3, 1) if flat else (1, 3), np.uint8))
    slants = slanted_lines(left)
    rings = [(r, tone, "both") for r, tone in pale_walls(grey, ink)] + rings

    to = 1.0 / per
    new = out.new_page(width=page.rect.width, height=page.rect.height)
    shape = new.new_shape()
    lines = lines if tiles else squared_up(lines)
    tiled_floor = set() if tiles else floor_grid(lines)
    for n, (x0, y0, x1, y1, thick) in enumerate(lines):
        shape.draw_line(fitz.Point(x0 * to, y0 * to), fitz.Point(x1 * to, y1 * to))
        if n in tiled_floor:
            shape.finish(color=(GRID_TONE,) * 3, width=GRID_PT, closePath=False)
        else:
            shape.finish(color=(0, 0, 0), width=max(0.1, round(thick * to, 1)), closePath=False)
    for x0, y0, x1, y1 in slants:
        shape.draw_line(fitz.Point(x0 * to, y0 * to), fitz.Point(x1 * to, y1 * to))
        shape.finish(color=(0, 0, 0), width=0.3, closePath=False)
    for cx, cy, r, a, b in arcs:
        t0, t1 = math.radians(a), math.radians(b)
        k = 4.0 / 3.0 * math.tan((t1 - t0) / 4.0) * r
        p0, p3 = (cx + r * math.cos(t0), cy + r * math.sin(t0)), (cx + r * math.cos(t1), cy + r * math.sin(t1))
        p1, p2 = (p0[0] - k * math.sin(t0), p0[1] + k * math.cos(t0)), (p3[0] + k * math.sin(t1), p3[1] - k * math.cos(t1))
        shape.draw_bezier(*(fitz.Point(x * to, y * to) for x, y in (p0, p1, p2, p3)))
        shape.finish(color=(0, 0, 0), width=0.5, closePath=False)
    if rings:
        for ring, tone, part in rings:
            if part != "face":
                shape.draw_polyline([fitz.Point(x * to, y * to) for x, y in ring])
                shape.finish(fill=(tone, tone, tone), color=None, closePath=True)
            if tone < 0.5 and part != "fill":                                          # a solid wall's edges are its faces
                for p, q in zip(ring, np.roll(ring, -1, axis=0)):
                    size = math.hypot(*(q - p))
                    if size >= SHORT_LINE_PX:
                        side = np.array([p[1] - q[1], q[0] - p[0]]) / size        # drawn within the wall, not over the room beside it
                        mx, my = (p + q) / 2.0 + side
                        inside = 0 <= int(my) < solid.shape[0] and 0 <= int(mx) < solid.shape[1] and solid[int(my), int(mx)]
                        p, q = (e + side * (0.5 if inside else -0.5) * FACE_PT * per for e in (p, q))
                        shape.draw_line(fitz.Point(p[0] * to, p[1] * to), fitz.Point(q[0] * to, q[1] * to))
                        shape.finish(color=(0, 0, 0), width=FACE_PT, closePath=False)
    shape.commit()
    for text, x0, y0, x1, y1, up in words:
        high, long = ((x1 - x0), (y1 - y0)) if up else ((y1 - y0), (x1 - x0))
        safe = text.encode("latin-1", "ignore").decode("latin-1")
        if not safe:
            continue
        size = min(0.95 * high * to, long * to / max(fitz.get_text_length(safe, fontsize=1.0), 0.1))
        at = fitz.Point((x1 - 0.2 * high) * to, y1 * to) if up else fitz.Point(x0 * to, (y1 - 0.2 * high) * to)
        new.insert_text(at, safe, fontsize=max(size, 1.0), rotate=90 if up else 0, render_mode=3)
    return {"lines": len(lines), "slanted": len(slants), "arcs": len(arcs), "fills": len(rings), "words": len(words), "floor_grid": len(tiled_floor)}


def _is_a_drawing(page: Any) -> bool:
    """A picture of a drawing, not of a letter, a certificate or a photo: mostly paper, with many ruled lines both ways."""
    wide, high = page.rect.width, page.rect.height
    if min(wide, high) < 560 or (high > wide and min(wide, high) < 700):
        return False
    grey, _per = _picture(page)
    ink = ink_of(grey)
    if float(ink.mean()) > 0.3:
        return False
    return all(int((_runs(ink, LONG_LINE_PX, flat).sum(axis=1 if flat else 0) > 0).sum()) >= FEWEST_RULED for flat in (True, False))


def _in_tiles(page: Any) -> bool:
    """The drawing itself is a picture laid down in tiles, with real lettering and dimension lines over it."""
    from pb_new_source_modality_router import classify_source_page_modality

    return page.rotation == 0 and classify_source_page_modality(page).route == "tiled_raster_underlay"


def _walls_not_painted(page: Any) -> bool:
    """The reading made for tiled pictures follows painted walls; this plan draws its walls as two bare lines, so it finds none."""
    from pb_new_source_modality_router import classify_source_page_modality
    from pb_raster_perimeter_candidate import trace_source_raster_inside_face_candidate

    ring, _why = trace_source_raster_inside_face_candidate(page, source_raster_xrefs=classify_source_page_modality(page).raster_unique_xrefs)
    return not ring


def tiled_drawings(doc: Any, payload: bytes) -> list[int]:
    """Sheets drawn as a tiled picture, in a set where a floor plan drawn that way has no painted walls to follow."""
    tiled = [i for i in range(len(doc)) if len(doc[i].get_images()) >= 4 and _in_tiles(doc[i])]
    if not tiled:
        return []
    from pb_source_floor_plan_page_scope import FLOOR_PLAN, _classify_owned_pdf_scope

    plans = {d.page_index for d in _classify_owned_pdf_scope(payload).decisions if d.classification == FLOOR_PLAN}
    if not any(i in plans and _walls_not_painted(doc[i]) for i in tiled):
        return []
    return [i for i in tiled if _is_a_drawing(doc[i])]


def scans_redrawn(payload: bytes, ocr_engine: Any, *, progress=lambda stage: None) -> tuple[bytes, dict[int, dict[str, int]]]:
    """The document with each scanned drawing replaced by its redrawing, and what was drawn on each. Other sheets are untouched.

    ``ocr_engine`` gives the reader when a sheet has no lettering of its own; it is not called otherwise.
    """
    import fitz

    drawn: dict[int, dict[str, int]] = {}
    with fitz.open(stream=payload, filetype="pdf") as doc:
        scans = [i for i in range(len(doc)) if is_scan(doc[i]) and _is_a_drawing(doc[i])]
        tiled = set(tiled_drawings(doc, payload))
        scans = sorted({*scans, *tiled})
        if not scans:
            return payload, drawn
        for i in scans:
            progress(f"Page {i + 1}: redraw the scanned sheet as lines")
            page = doc[i]
            lettered = len(page.get_text("words")) >= FEW_WORDS
            sheet = fitz.open()
            drawn[i] = redraw_page(sheet, page, None if lettered else ocr_engine(), tiles=i in tiled and lettered)
            turn, box = page.rotation, fitz.Rect(0, 0, page.mediabox.width, page.mediabox.height)
            doc.delete_page(i)
            if turn:                                               # laid down as the scanner filed it, so places stay the original's
                new = doc.new_page(i, width=box.width, height=box.height)
                new.show_pdf_page(new.rect, sheet, 0, rotate=turn)
                new.set_rotation(turn)
            else:
                doc.insert_pdf(sheet, start_at=i)
            sheet.close()
        data = doc.tobytes(garbage=3, deflate=True)
    return data, drawn


_FROM_SCANS: ContextVar[frozenset[int]] = ContextVar("pages_read_from_scans", default=frozenset())


_PICTURES: ContextVar[bytes] = ContextVar("document_before_it_was_redrawn", default=b"")


@contextmanager
def pages_from_scans(indices: Iterable[int], original: bytes = b""):
    """While a document with redrawn sheets is read: the sheets that were scans, and the document as it was."""
    token, before = _FROM_SCANS.set(frozenset(indices)), _PICTURES.set(original)
    try:
        yield
    finally:
        _FROM_SCANS.reset(token)
        _PICTURES.reset(before)


@contextmanager
def picture_of(page: Any):
    """The sheet with the plan's picture on it: the one scanned, for a sheet redrawn as lines; the tiles alone, for a plan laid down in tiles; else None."""
    import fitz

    from pb_residential_plan_corrections import sheet_of

    if read_from_a_scan(page.number) and _PICTURES.get():
        with fitz.open(stream=_PICTURES.get(), filetype="pdf") as doc:
            yield doc[sheet_of(page.number)]
    elif len(page.get_images()) >= 4 and _in_tiles(page):
        with _tiles_alone(page) as only:
            yield only[0]
    else:
        yield None


def read_from_a_scan(page_index: int) -> bool:
    from pb_residential_plan_corrections import sheet_of

    return sheet_of(page_index) in _FROM_SCANS.get()


SCAN_NOTE = "Read from a scanned sheet, so check it against the plan"


def as_read_from_a_scan(schedule: dict[str, Any]) -> None:
    """Nothing read from a picture is called measured: a soft line can hide a door or join two rooms, so each figure is to be checked."""
    for row in schedule.get("rows") or ():
        if row.get("quantity") is not None:
            row["status"] = "Needs review"
            row["note"] = f"{SCAN_NOTE}. {row.get('note') or ''}".strip()
    schedule["read_from_scan"] = True
    schedule["rows_needing_review"] = sum(r.get("status") == "Needs review" for r in schedule.get("rows") or ())


__all__: Sequence[str] = ["as_read_from_a_scan", "is_scan", "pages_from_scans", "picture_of", "read_from_a_scan", "redraw_page", "scans_redrawn", "tiled_drawings"]
