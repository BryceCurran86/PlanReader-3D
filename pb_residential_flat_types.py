"""Room names for flats whose floor plan names only the flat and its type.

An apartment set prints "APT 101, TYP 4B_01" on the floor plan and names the rooms once, on the sheet titled 4B_01. That sheet's walls are
laid over the floor plan's, turned and mirrored as drawn there, and its room names are carried across only where the walls agree."""
from __future__ import annotations

import os
import re
from typing import Any
from pb_page_lettering import page_lettering

_TYPE_RE = re.compile(r"^(?:TYP|TYPE)\.?\s+([A-Z0-9][A-Z0-9_-]{0,7})$", re.IGNORECASE)
_CODE_RE = re.compile(r"^([A-Z0-9][A-Z0-9_-]{0,7})\+*$", re.IGNORECASE)
_SCALE_RE = re.compile(r"\b1\s*:\s*(\d{2,3})\b")
CELL_MM = 50.0
REACH_MM = 14000.0                  # from the flat's label to the far side of the flat
JOINS_MM = 1300.0                   # walls this close belong to one plan: a doorway is narrower
AGREE = 0.85
CLEAR_BY = 0.04
AS_GOOD = 0.10                      # sheets that agree this nearly alike: the one that names more rooms is the plan, the other a detail of it
ROUGHLY = 0.55
FEWEST_ROOMS = 3
_PLANS: dict[Any, list] = {}


def _plain(code: str) -> str:
    return code.upper().replace("-", "_")


def _spans(page) -> list[tuple[str, float, float, float]]:
    """(text, size, x, y) of each printed piece, the pieces of one line that touch joined: "TYP" and "S_01" may be two."""
    out: list[list[Any]] = []
    rows = sorted(((s["origin"][1], s["bbox"], float(s["size"]), " ".join(s["text"].split())) for b in page_lettering(page)["blocks"]
                   for ln in b.get("lines", ()) for s in ln["spans"] if s["text"].strip()), key=lambda r: (round(r[0]), r[1][0]))
    for base, box, size, text in rows:
        last = out[-1] if out else None
        if last and abs(last[0] - base) <= 0.2 * size and abs(last[2] - size) <= 0.1 * size and -0.2 * size <= box[0] - last[1][2] <= 0.8 * size:
            last[1], last[3] = (last[1][0], min(last[1][1], box[1]), box[2], max(last[1][3], box[3])), f"{last[3]} {text}"
        else:
            out.append([base, tuple(box), size, text])
    return [(t, size, (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0) for _base, b, size, t in out]


def _shape(code: str) -> str:
    return re.sub(r"[A-Z]", "A", re.sub(r"\d", "9", code))


def flat_type_labels(page) -> list[tuple[str, tuple[float, float]]]:
    """("4B_01", where) for each flat's type on a floor plan. A type needs a figure in it: "TYPE AND" is a sentence."""
    return [(_plain(m[1]), (x, y)) for t, _size, x, y in _spans(page) if (m := _TYPE_RE.match(t)) and any(c.isdigit() for c in m[1])]


def sheets_titled(doc, codes, room_names) -> dict[int, str]:
    """The pages that carry one flat type as their largest printed type and name at least three rooms: {page: type}."""
    shapes = {_shape(c) for c in codes}
    out: dict[int, str] = {}
    for i in range(len(doc)):
        if doc[i].rotation:
            continue
        found = [(_plain(m[1]), size) for t, size, _x, _y in _spans(doc[i]) if (m := _CODE_RE.match(t)) and _shape(_plain(m[1])) in shapes]
        titles = {c for c, size in found if size >= max(z for _c, z in found) - 0.1}
        if len(titles) == 1 and len(room_names(doc[i])) >= FEWEST_ROOMS:
            out[i] = titles.pop()
    return out


def _raster(walls, mm_per_pt: float, frame):
    import cv2
    import numpy as np

    k = mm_per_pt / CELL_MM
    x0, y0, x1, y1 = frame
    img = np.zeros((max(1, int((y1 - y0) * k)), max(1, int((x1 - x0) * k))), np.uint8)
    for w in walls:
        for g in getattr(w, "geoms", [w]):
            for ring, ink in ((g.exterior, 1), *((h, 0) for h in g.interiors)):
                cv2.fillPoly(img, [np.round([((x - x0) * k, (y - y0) * k) for x, y in ring.coords]).astype(np.int32)], ink)
    return img


def plans_on_a_sheet(walls, names, mm_per_pt: float) -> list[tuple[Any, list[tuple[str, float, float]]]]:
    """Each plan drawn on the sheet: its walls as an image, and its rooms' names at their places in it."""
    import cv2
    import numpy as np

    if not walls or not names:
        return []
    xs, ys = [n[1] for n in names], [n[2] for n in names]
    pad = 3000.0 / mm_per_pt
    frame = (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)
    img, k = _raster(walls, mm_per_pt, frame), mm_per_pt / CELL_MM
    size = int(JOINS_MM / CELL_MM) | 1
    _n, parts = cv2.connectedComponents(cv2.morphologyEx(img, cv2.MORPH_CLOSE, np.ones((size, size), np.uint8), borderValue=0))
    out = []
    for part in range(1, _n):
        yy, xx = np.nonzero((parts == part) & (img > 0))
        if not len(xx):
            continue
        a, b, c, d = xx.min(), yy.min(), xx.max() + 1, yy.max() + 1
        inside = [(t, (x - frame[0]) * k - a, (y - frame[1]) * k - b) for t, x, y in names if a <= (x - frame[0]) * k <= c and b <= (y - frame[1]) * k <= d]
        if len(inside) < FEWEST_ROOMS:
            continue
        # only the walls round the rooms: a party wall runs on past the flat
        px, py, edge = [n[1] for n in inside], [n[2] for n in inside], 2500.0 / CELL_MM
        u, v = int(max(0, min(px) - edge)), int(max(0, min(py) - edge))
        own = (img * (parts == part))[b:d, a:c][v:int(max(py) + edge), u:int(max(px) + edge)]
        out.append((own, [(t, x - u, y - v) for t, x, y in inside]))
    return out


def lay_over(plan, names, floor, at) -> tuple[float, float, list[tuple[str, float, float]]]:
    """The plan turned and mirrored eight ways over the floor: how well the best way agrees, the next best, and the names where it puts them."""
    import cv2
    import numpy as np

    near = cv2.dilate(floor, np.ones((3, 3), np.uint8)).astype(np.float32)
    coarse = (cv2.resize(near, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA) > 0).astype(np.float32) if min(plan.shape) >= 40 else None
    results = []
    for mirrored in (False, True):
        for turns in range(4):
            img, pts = plan, [(x, y) for _t, x, y in names]
            if mirrored:
                pts, img = [(img.shape[1] - x, y) for x, y in pts], img[:, ::-1]
            for _ in range(turns):
                pts, img = [(y, img.shape[1] - x) for x, y in pts], np.rot90(img)
            h, w = img.shape
            if h > floor.shape[0] or w > floor.shape[1] or not img.any():
                continue
            if coarse is not None:                                   # a quick look at a quarter of the detail rules most ways out
                small = cv2.resize(np.ascontiguousarray(img), None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
                if cv2.minMaxLoc(cv2.matchTemplate(coarse, small.astype(np.float32), cv2.TM_CCORR))[1] < ROUGHLY * small.sum():
                    continue
            hit = cv2.matchTemplate(near, np.ascontiguousarray(img).astype(np.float32), cv2.TM_CCORR)
            _lo, best, _l, (x, y) = cv2.minMaxLoc(hit)
            if not (x <= at[0] <= x + w and y <= at[1] <= y + h):
                continue
            under = floor[y:y + h, x:x + w]
            fat = cv2.dilate(np.ascontiguousarray(img), np.ones((3, 3), np.uint8))
            results.append((min(best / img.sum(), (under * fat).sum() / max(1, under.sum())), [(n[0], px + x, py + y) for n, (px, py) in zip(names, pts)]))
    results.sort(key=lambda r: -r[0])
    if not results:
        return 0.0, 0.0, []
    return results[0][0], results[1][0] if len(results) > 1 else 0.0, results[0][1]


def names_from_flat_types(page, walls, *, mm_per_pt: float, walls_of, room_names, log=None) -> list[tuple[str, float, float]]:
    """Room names for this floor plan, as (name, x, y) on it, from the sheets that draw its flats.

    The type printed at a flat may be another one that could go there, so every titled flat is tried and the walls decide."""
    labels = [] if page.rotation else flat_type_labels(page)
    if not labels or not walls or not mm_per_pt or mm_per_pt <= 0:
        return []
    doc = page.parent
    file = os.path.abspath(doc.name) if doc.name and os.path.isfile(doc.name) else None
    key = (file, os.stat(file).st_mtime_ns, os.stat(file).st_size, frozenset(_shape(c) for c, _at in labels)) if file else None
    if key is None or key not in _PLANS:                          # a set read from memory has no name to know it by
        _PLANS.clear()                                            # one set at a time: its floors are read one after another
        _PLANS[key] = [(code, i, *plan) for i, code in sheets_titled(doc, {c for c, _at in labels}, room_names).items()
                       for scale in sorted({int(v) for v in _SCALE_RE.findall(doc[i].get_text())})
                       for plan in plans_on_a_sheet(walls_of(doc[i], scale * 25.4 / 72.0), room_names(doc[i]), scale * 25.4 / 72.0)]
    plans = [p for p in _PLANS[key] if p[1] != page.number]
    out: list[tuple[str, float, float]] = []
    k, reach = mm_per_pt / CELL_MM, REACH_MM / mm_per_pt
    for code, (x, y) in labels:
        frame = (x - reach, y - reach, x + reach, y + reach)
        floor = _raster(walls, mm_per_pt, frame)
        found = sorted(((*lay_over(plan, names, floor, (reach * k, reach * k)), sheet, i) for sheet, i, plan, names in plans), key=lambda r: -r[0])
        if log is not None:
            log.append((code, (round(x), round(y)), [(round(float(a), 3), round(float(b), 3), len(n), c, i) for a, b, n, c, i in found[:5]]))
        fits = [f for f in found if f[0] >= AGREE and f[0] - f[1] >= CLEAR_BY and f[0] >= found[0][0] - AS_GOOD]
        if fits:
            out += [(t, frame[0] + px / k, frame[1] + py / k) for t, px, py in max(fits, key=lambda f: (len(f[2]), f[0]))[2]]
    return out
