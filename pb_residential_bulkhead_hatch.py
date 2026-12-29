"""CL28: bulkheads a plan shows by a keyed hatch ("DENOTES 300mm DEEP BULKHEAD" beside a hatched swatch).

The depth is the printed one. The hatch (angle, pen weight, colour, spacing) is learnt from the swatch on the same
page, and every matching patch on the plan is measured. No key, no swatch or no match means no bulkhead is reported.
Review evidence only: which faces of a bulkhead are exposed is not assumed, so no lining total is given.
"""
from __future__ import annotations

import math
import re
from statistics import median
from typing import Any, Callable, Sequence

KEY_RE = re.compile(r"\bDENOTES?\s+(\d{2,4})\s*MM\s+DEEP\s+BULKHEADS?\b", re.IGNORECASE)
ANGLE_TOL_DEG = 3.0
PEN_TOL_PT = 0.05
SPACING_TOL = 0.25
MIN_STROKES = 4
MIN_LENGTH_MM = 300.0
WIDTH_MM = (40.0, 1200.0)
MAX_REREADS = 3


def _strokes(drawings: Any) -> list[dict[str, Any]]:
    """Single diagonal line strokes, the way CAD hatching is exported."""
    out = []
    for n, d in enumerate(drawings):
        items = d.get("items") or ()
        if len(items) != 1 or items[0][0] != "l" or d.get("color") is None:
            continue
        a, b = items[0][1], items[0][2]
        dx, dy = float(b.x - a.x), float(b.y - a.y)
        angle = math.degrees(math.atan2(dy, dx)) % 180.0
        if math.hypot(dx, dy) < 0.5 or min(angle % 90.0, 90.0 - angle % 90.0) < 10.0:
            continue
        out.append({"n": n, "angle": angle, "pen": float(d.get("width") or 0.0), "color": tuple(d["color"]),
                    "box": (min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y)),
                    "mid": (0.5 * (a.x + b.x), 0.5 * (a.y + b.y)), "length": math.hypot(dx, dy)})
    return out


def _spacing(strokes: Sequence[dict[str, Any]], angle: float) -> float | None:
    """Usual distance between neighbouring hatch lines, or None when they are not evenly spaced."""
    nx, ny = -math.sin(math.radians(angle)), math.cos(math.radians(angle))
    levels = sorted(s["mid"][0] * nx + s["mid"][1] * ny for s in strokes)
    gaps = [b - a for a, b in zip(levels, levels[1:]) if b - a > 0.05]
    if len(gaps) < MIN_STROKES - 1:
        return None
    mid = median(gaps)
    return mid if sum(abs(g - mid) <= SPACING_TOL * mid for g in gaps) >= 0.8 * len(gaps) else None


def _patches(strokes: Sequence[dict[str, Any]], reach: float) -> list[list[dict[str, Any]]]:
    """Groups of strokes whose boxes touch (within ``reach``)."""
    left, groups = list(strokes), []
    while left:
        group, queue = [], [left.pop()]
        while queue:
            s = queue.pop()
            group.append(s)
            x0, y0, x1, y1 = s["box"]
            near = [t for t in left if t["box"][0] <= x1 + reach and t["box"][2] >= x0 - reach
                    and t["box"][1] <= y1 + reach and t["box"][3] >= y0 - reach]
            left = [t for t in left if t not in near]
            queue += near
        groups.append(group)
    return groups


def _join_collinear(groups: list[list[dict[str, Any]]], gap: float) -> list[list[dict[str, Any]]]:
    """Join patches in one straight strip that are only a missing hatch line apart."""
    groups = [list(g) for g in groups]
    joined = True
    while joined:
        joined = False
        for i, a in enumerate(groups):
            for j in range(i + 1, len(groups)):
                p, q = _bounds(a), _bounds(groups[j])
                for lo, hi, c0, c1 in ((0, 2, 1, 3), (1, 3, 0, 2)):
                    if (abs(p[c0] - q[c0]) <= 0.3 and abs(p[c1] - q[c1]) <= 0.3
                            and 0 <= max(p[lo], q[lo]) - min(p[hi], q[hi]) <= gap):
                        a.extend(groups.pop(j))
                        joined = True
                        break
                if joined:
                    break
            if joined:
                break
    return groups


def _bounds(group: Sequence[dict[str, Any]]) -> tuple[float, float, float, float]:
    return (min(s["box"][0] for s in group), min(s["box"][1] for s in group),
            max(s["box"][2] for s in group), max(s["box"][3] for s in group))


def _reread_keys(strokes: Sequence[dict[str, Any]], words: Sequence[Sequence[Any]],
                 reread: Callable[[tuple[float, float, float, float]], str]) -> list[tuple[re.Match[str], Sequence[Any]]]:
    """Read again the line of text level with, and just right of, a hatched swatch when no key was legible."""
    tried = set()
    for w in words:
        x0, y0, x1, y1 = (float(v) for v in w[:4])
        h = max(1.0, y1 - y0)
        beside = [s for s in strokes if x0 - 6 * h <= s["box"][2] <= x0 and s["box"][3] >= y0 and s["box"][1] <= y1]
        if len(beside) < 2 or len(tried) >= MAX_REREADS or (round(x0), round(y0)) in tried:
            continue
        if _hatch_beside(strokes, x0, y0, y1) is None:
            continue
        tried.add((round(x0), round(y0)))
        match = KEY_RE.search(reread((x0 - 0.5 * h, y0 - 0.4 * h, x1 + 2 * h, y1 + 0.4 * h)))
        if match:
            return [(match, (x0, y0, x1, y1, match.group(0)))]
    return []


def _hatch_beside(strokes: Sequence[dict[str, Any]], x0: float, y0: float, y1: float):
    """The evenly spaced hatch just left of, and level with, a line of key text: ``(strokes, angle, spacing)``."""
    height = max(1.0, y1 - y0)
    beside = [s for s in strokes if x0 - 12 * height <= s["box"][0] and s["box"][2] <= x0
              and s["box"][3] >= y0 - 2 * height and s["box"][1] <= y1 + 3 * height]
    swatch: list[dict[str, Any]] = []
    tried: set[tuple[Any, ...]] = set()
    for s in beside:
        look = (s["angle"], s["pen"], tuple(s["color"]))
        if look in tried:                 # drawn just like one already tried: it gathers the same strokes
            continue
        tried.add(look)
        same = [t for t in beside if _same_hatch(t, s["angle"], s["pen"], s["color"])]
        swatch = max(swatch, same, key=len)
    if len(swatch) < MIN_STROKES:
        return None
    angle = median(s["angle"] for s in swatch)
    spacing = _spacing(swatch, angle)
    return None if spacing is None else (swatch, angle, spacing)


def find_keyed_bulkheads(drawings: Any, words: Sequence[Sequence[Any]], mm_per_pt: float | None,
                         reread: Callable[[tuple[float, float, float, float]], str] | None = None) -> dict[str, Any]:
    """Measure every plan patch drawn with the page's own bulkhead hatch."""
    if not mm_per_pt or not math.isfinite(mm_per_pt) or mm_per_pt <= 0:
        return {"status": "NO_SCALE", "bulkheads": []}
    keys = [(m, w) for w in words for m in [KEY_RE.search(str(w[4]))] if m]
    strokes = _strokes(drawings) if keys or reread else []
    if not keys and reread:
        keys = _reread_keys(strokes, words, reread)
    if not keys:
        return {"status": "NO_KEY", "bulkheads": []}
    if len({int(m.group(1)) for m, _ in keys}) != 1:
        return {"status": "CONFLICTING_KEYS", "bulkheads": []}
    match, word = keys[0]
    hatch = _hatch_beside(strokes, float(word[0]), float(word[1]), float(word[3]))
    if hatch is None:
        return {"status": "KEY_WITHOUT_SWATCH", "printed_depth_mm": int(match.group(1)), "bulkheads": []}
    swatch, angle, spacing = hatch
    pen, color, used = median(s["pen"] for s in swatch), swatch[0]["color"], {s["n"] for s in swatch}
    # Distance between hatch lines measured along a wall: a clipped strip can look this much shorter than it is.
    pitch = spacing / min(abs(math.sin(math.radians(angle))), abs(math.cos(math.radians(angle))))
    patches = _patches([s for s in strokes if s["n"] not in used and _same_hatch(s, angle, pen, color)], 0.3)
    found = []
    for group in _join_collinear([g for g in patches if len(g) >= MIN_STROKES], 1.1 * pitch):
        gap = _spacing(group, angle) if len(group) >= MIN_STROKES else None
        bx0, by0, bx1, by1 = _bounds(group)
        length, width = (max(bx1 - bx0, by1 - by0) * mm_per_pt, min(bx1 - bx0, by1 - by0) * mm_per_pt)
        if gap is None or abs(gap - spacing) > SPACING_TOL * spacing:
            continue
        if length < MIN_LENGTH_MM or not WIDTH_MM[0] <= width <= WIDTH_MM[1]:
            continue
        found.append({"bbox_pdf_pts": [round(v, 2) for v in (bx0, by0, bx1, by1)], "length_mm": round(length),
                      "width_mm": round(width), "length_tolerance_mm": round(pitch * mm_per_pt),
                      "printed_depth_mm": int(match.group(1)),
                      "underside_area_m2": round(length * width / 1e6, 3),
                      "one_face_area_m2": round(length * int(match.group(1)) / 1e6, 3), "hatch_strokes": len(group)})
    found.sort(key=lambda b: (b["bbox_pdf_pts"][1], b["bbox_pdf_pts"][0]))
    return {"status": "CANDIDATE" if found else "KEY_WITHOUT_PLAN_HATCH", "key_text": str(word[4]),
            "key_bbox_pdf_pts": [round(float(v), 2) for v in word[:4]], "printed_depth_mm": int(match.group(1)),
            "bulkhead_count": len(found), "total_length_lm": round(sum(b["length_mm"] for b in found) / 1000.0, 3),
            "bulkheads": found, "quantity_authorized": False}


def page_text_reader(page: Any, ocr_engine: Any, *, dpi: int = 300) -> Callable[[tuple[float, float, float, float]], str]:
    """Read one small area of a page with the caller's OCR engine."""
    def read(box: tuple[float, float, float, float]) -> str:
        import fitz
        import numpy as np

        pix = page.get_pixmap(dpi=dpi, clip=fitz.Rect(box), alpha=False)
        if pix.width < 8 or pix.height < 8:
            return ""
        result = ocr_engine(np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n))
        return " ".join(str(t) for t in (getattr(result, "txts", None) or ()))
    return read


def _same_hatch(s: dict[str, Any], angle: float, pen: float, color: tuple) -> bool:
    off = abs(s["angle"] - angle) % 180.0
    return (min(off, 180.0 - off) <= ANGLE_TOL_DEG and abs(s["pen"] - pen) <= PEN_TOL_PT
            and len(s["color"]) == len(color) and max(abs(a - b) for a, b in zip(s["color"], color)) <= 0.05)
