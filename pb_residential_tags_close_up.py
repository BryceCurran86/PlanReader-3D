"""Window and door tags the whole sheet's reading missed, read again close up.

Only for sheets whose lettering is drawn as lines, where a small tag is easily missed when the whole plan is read at once. Only
glazed openings left without a tag are looked at, on a sheet that tags its others, and a tag is used only when it is read surely,
whole, and nowhere else on the plan.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

import fitz
import numpy as np

_TAG_RE = re.compile(r"(?:W|WD|SD|SGD|D)\d{1,2}[A-Z]?")
TAGGED_AT_LEAST, LOOK_AT_MOST = 3, 14
AROUND_MM, CUT_OFF_PT, SURE = 1200.0, 2.0, 0.9


def tags_read_close_up(page: Any, openings: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]], engine: Any, *, mm_per_pt: float,
                       dpis: Sequence[int] = (300, 400)) -> list[tuple[Any, ...]]:
    """The tags found, as words in the page's points."""
    bare = [o for o in openings if o.get("opening_category") == "window" and not o.get("label")]
    if engine is None or not bare or len(bare) > LOOK_AT_MOST or sum(bool(o.get("label")) for o in openings) < TAGGED_AT_LEAST:
        return []
    have = {str(w[4]).strip().upper().replace(" ", "") for w in words}
    found: dict[str, list[tuple[float, float, float, float]]] = {}
    reach = AROUND_MM / mm_per_pt
    for o in bare:
        view = fitz.Rect(*o["bounds_pdf_pts"]) + (-reach, -reach, reach, reach)
        for dpi in dpis:
            seen = page.get_pixmap(dpi=dpi, clip=view, alpha=False)
            if not seen.width or not seen.height:               # the place is off the sheet, and there is nothing to read
                break
            read = engine(np.frombuffer(seen.samples, dtype=np.uint8).reshape(seen.height, seen.width, seen.n))
            boxes = getattr(read, "boxes", None)
            got = False
            for text, corners, sure in zip(getattr(read, "txts", None) or (), boxes if boxes is not None else (), getattr(read, "scores", None) or (), strict=False):
                tag = str(text).strip().upper().replace(" ", "")
                if float(sure) < SURE or not _TAG_RE.fullmatch(tag) or tag in have:
                    continue
                xs = [seen.x * 72.0 / dpi + float(p[0]) * 72.0 / dpi for p in corners]
                ys = [seen.y * 72.0 / dpi + float(p[1]) * 72.0 / dpi for p in corners]
                box = (min(xs), min(ys), max(xs), max(ys))
                if box[0] < view.x0 + CUT_OFF_PT or box[1] < view.y0 + CUT_OFF_PT or box[2] > view.x1 - CUT_OFF_PT or box[3] > view.y1 - CUT_OFF_PT:
                    continue                                    # part of a longer tag cut by the edge of the view
                got = True
                if not any(abs(box[0] - b[0]) + abs(box[1] - b[1]) < 8.0 for b in found.setdefault(tag, [])):
                    found[tag].append(box)
            if got:
                break
    return [(*(round(v, 2) for v in boxes[0]), tag, 0, 0, 0) for tag, boxes in sorted(found.items()) if len(boxes) == 1]


SIZED_AT_MOST, BESIDE_MM = 24, 700.0
POST_MM = 130.0                 # the gap is measured with or without the post it shares with the next window


PANELS_OFF_SHARE = 0.03         # panels are measured inside the frame the size is printed for


def sizes_read_close_up(page: Any, openings: Sequence[Mapping[str, Any]], engine: Any, *, mm_per_pt: float, dpi: int = 400, panels: Sequence[Mapping[str, Any]] = ()) -> list[tuple[Any, ...]]:
    """The size codes ("A24-361") at glass found in a solid wall, which are too small to be read with the whole sheet.

    Unlike a tag, one size may be printed at many windows; each is read at its own, and only where its width is that window's.
    ``panels``: sliding panels found with nothing printed beside them, looked at the same way."""
    from pb_residential_sized_openings import GLASS_IN_SOLID_WALL, size_codes

    bare = [*(o for o in openings if o.get("evidence_basis") == GLASS_IN_SOLID_WALL and not o.get("label")), *panels]
    if engine is None or not bare or len(bare) > SIZED_AT_MOST:
        return []
    found, beside = [], BESIDE_MM / mm_per_pt
    for o in bare:
        raw = fitz.Rect(*o["bounds_pdf_pts"])
        view = (raw + ((0, -beside, 0, beside) if raw.width >= raw.height else (-beside, 0, beside, 0))) * page.rotation_matrix & page.rect
        if view.is_empty:
            continue
        seen = page.get_pixmap(dpi=dpi, clip=view, alpha=False)
        img = np.frombuffer(seen.samples, dtype=np.uint8).reshape(seen.height, seen.width, seen.n)
        for turns in (0, 1, 3) if view.height > view.width else (0,):           # lettering up a side wall is read turned upright
            read = engine(np.ascontiguousarray(np.rot90(img, turns)))
            sizes = [c for t, sure in zip(getattr(read, "txts", None) or (), getattr(read, "scores", None) or (), strict=False) if float(sure) >= SURE
                     for c in size_codes([(*raw, str(t).strip().replace(" ", ""))]) if abs(c["width_mm"] - float(o.get("gap_width_mm") or 0.0)) <= max(POST_MM, PANELS_OFF_SHARE * c["width_mm"] if o.get("panel_count") else 0.0)]
            if len({c["label"] for c in sizes}) == 1:
                found.append((*(round(float(v), 2) for v in raw), sizes[0]["label"], 0, 0, 0))
                break
    return found
