"""Windows printed as a note over another opening or wall ("0418 FW HI-LITE WINDOWS ABOVE"): the plan is cut below them, so none is drawn.

The note gives the size, the dimensions marked "WDW" beside it give each centre, and an elevation that prints a height against
"HI-LITE JOINERY" gives the head. What the sheets do not print stays empty for review."""
from __future__ import annotations

import re
from typing import Any, Iterable, Mapping, Optional, Sequence

HIGH_RE = re.compile(r"HI(?:GH)?[-\s]?(?:LITE|LIGHT|LEVEL)", re.I)
NOTE_RE = re.compile(r"\b(\d{2})(\d{2})\s+(?:([A-Z]{1,3})\s+)?HI(?:GH)?[-\s]?(?:LITE|LIGHT|LEVEL)\s+(WINDOWS?|WDWS?|GLAZING)\b(?:\s+(ABOVE|OVER))?", re.I)
COUNT_RE = re.compile(r"\b(\d{1,2})\s*(?:x|NO\.?|OFF)\s*$", re.I)
CENTRE_RE = re.compile(r"^(?:WDW|WIN|WINDOW|W)$", re.I)


def _lines(words: Sequence[Sequence[Any]]) -> list[list[Sequence[Any]]]:
    rows: list[list[Sequence[Any]]] = []
    for w in sorted(words, key=lambda w: (round((w[1] + w[3]) / 2), w[0])):
        row = next((r for r in reversed(rows[-60:]) if abs((r[-1][1] + r[-1][3]) / 2 - (w[1] + w[3]) / 2) < 0.4 * (w[3] - w[1])
                    and -1.0 <= w[0] - r[-1][2] < 1.5 * (w[3] - w[1])), None)
        rows.append([w]) if row is None else row.append(w)
    return rows


def high_head_height_mm(sheets: Iterable[Sequence[Sequence[Any]]]) -> Optional[float]:
    """The height printed against the high joinery line on the elevations, when they all print the same one."""
    seen: set[int] = set()
    for words in sheets:
        for mark in (w for w in words if HIGH_RE.search(str(w[4]))):
            size = max(min(mark[2] - mark[0], mark[3] - mark[1]), 1.0)
            apart = lambda w: max(mark[0] - w[2], w[0] - mark[2], mark[1] - w[3], w[1] - mark[3])
            near = [w for w in words if re.fullmatch(r"[2-6]\d{3}", str(w[4])) and apart(w) < 0.7 * size]
            if near and any(re.search(r"JOINERY|HEAD", str(w[4]), re.I) and apart(w) < size for w in words):
                seen.add(int(min(near, key=apart)[4]))
    return float(seen.pop()) if len(seen) == 1 else None


def read_high_windows(words: Sequence[Sequence[Any]], regions: Sequence[Mapping[str, Any]], *, mm_per_pt: float,
                      other_sheets: Iterable[Sequence[Sequence[Any]]] = ()) -> list[dict[str, Any]]:
    """Every window a "hi-lite windows above" note stands for, placed on its wall when the centres are dimensioned."""
    words = [w for w in words if str(w[4]).strip()]
    out: list[dict[str, Any]] = []
    head: Optional[float] = None
    for row in _lines(words):
        text = " ".join(str(w[4]).strip() for w in row)
        for note in NOTE_RE.finditer(text):
            height, width = int(note.group(1)) * 100.0, int(note.group(2)) * 100.0
            if not (200 <= height <= 2700 and 300 <= width <= 6000):
                continue
            x0, x1 = min(w[0] for w in row), max(w[2] for w in row)
            y0, y1 = min(w[1] for w in row), max(w[3] for w in row)
            size, middle = y1 - y0, (y0 + y1) / 2
            marks = [w for w in words if CENTRE_RE.match(str(w[4]).strip()) and abs((w[1] + w[3]) / 2 - middle) < 4 * size and x0 - 60 < w[0] < x1 + 60]
            spans = []
            for m in marks:
                over = [w for w in words if re.fullmatch(r"\d{3,5}", str(w[4]).strip()) and abs((w[0] + w[2]) / 2 - (m[0] + m[2]) / 2) < size
                        and 0 < abs((w[1] + w[3]) / 2 - (m[1] + m[3]) / 2) < 1.6 * size]
                if over:
                    half = float(over[0][4]) / mm_per_pt / 2
                    at = (over[0][0] + over[0][2]) / 2
                    spans.append((at - half, at + half))
            spans.sort()
            joined = bool(spans) and all(abs(a[1] - b[0]) < 4.0 for a, b in zip(spans, spans[1:]))
            edges = [(a, b) for r in regions for a, b in zip(r.get("polygon_pdf_pts") or (), [*(r.get("polygon_pdf_pts") or ())[1:], *(r.get("polygon_pdf_pts") or ())[:1]])]
            sides = [a[0] for a, b in edges if abs(a[0] - b[0]) < 0.5 and abs(a[1] - b[1]) > 5 and min(a[1], b[1]) - 20 < middle < max(a[1], b[1]) + 20]
            centres: list[float] = []
            if joined and sides:
                off = min(sides, key=lambda x: abs(x - spans[0][0])), min(sides, key=lambda x: abs(x - spans[-1][1]))
                if abs(off[0] - spans[0][0]) < 6.0:
                    centres = [s[1] for s in spans]
                elif abs(off[1] - spans[-1][1]) < 6.0:
                    centres = [s[0] for s in spans]
            count = int(m.group(1)) if (m := COUNT_RE.search(text[:note.start()])) else len(centres) or (1 if not note.group(4).upper().endswith("S") else None)
            across = [a[1] for a, b in edges if abs(a[1] - b[1]) < 0.5 and abs(a[0] - b[0]) > 5 and centres
                      and min(a[0], b[0]) - 5 < centres[0] < max(a[0], b[0]) + 5 and abs(a[1] - middle) * mm_per_pt < 1200]
            line = min(across, key=lambda y: abs(y - middle)) if across else None
            other = [y for y in across if line is not None and 0.5 < abs(y - line) * mm_per_pt < 400 and abs(y - line) > 0.5]
            line = (line + other[0]) / 2 if other else line
            head = head if head is not None else high_head_height_mm(other_sheets)
            for i in range(count or 1):
                c = centres[i] if i < len(centres) else None
                half = width / mm_per_pt / 2
                out.append({
                    "opening_id": f"high-window-{len(out) + 1:03d}", "note": note.group(0), "width_mm": width, "height_mm": height,
                    "head_height_mm": head, "sill_height_mm": head - height if head is not None else None, "area_m2": round(width * height / 1e6, 3),
                    "count_printed": count is not None, "wall_line_pdf_pts": [[round(c - half, 2), round(line, 2)], [round(c + half, 2), round(line, 2)]]
                    if c is not None and line is not None else None})
    return out
