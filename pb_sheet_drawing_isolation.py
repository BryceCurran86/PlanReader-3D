"""CL02: one sheet, several drawings. The floor plan is traced on its own.

A roof plan, detail, section or elevation on the plan's sheet has another scale and its own lines, so none of it may be
measured with the plan. Drawings on a sheet are kept apart by blank paper. Each block of ink belongs to the drawing title
nearest to it; blocks that belong to another drawing are cleared from a temporary copy, and everything else stays where it
was. When the plan and another drawing touch, or a block cannot be given to one title, the sheet stays blocked.
"""
from __future__ import annotations

from hashlib import sha256
from typing import Any, Iterable, Mapping, Sequence

import fitz

OTHER_DRAWINGS = frozenset({"roof_plan", "detail", "section", "elevation", "site_plan", "reflected_ceiling_plan", "floor_finish_plan"})
NOT_DRAWINGS = frozenset({"legend", "schedule"})      # tables beside the plan are read with it
GUTTER_SHARE = 0.015       # blank paper between two drawings, as a share of the sheet's long side (18 pt on A3)
TITLE_REACH_SHARE = 0.06   # a title stands close to its own drawing
FRAME_SHARE = 0.6          # ink this wide and this high is the sheet's border
MIN_PLAN_ROOMS = 2

Box = tuple[float, float, float, float]


def _gap(a: Box, b: Box) -> float:
    return max(a[0] - b[2], b[0] - a[2], a[1] - b[3], b[1] - a[3], 0.0)


def ink_blocks(boxes: Iterable[Box], gutter: float) -> list[tuple[Box, int]]:
    """Boxes joined wherever less than ``gutter`` of blank paper separates them, with how many each block holds."""
    import cv2
    import numpy as np

    boxes = [tuple(float(v) for v in b) for b in boxes]
    if not boxes:
        return []
    ox, oy = min(b[0] for b in boxes), min(b[1] for b in boxes)
    step = gutter / 6.0
    w = int((max(b[2] for b in boxes) - ox) / step) + 3
    h = int((max(b[3] for b in boxes) - oy) / step) + 3
    ink = np.zeros((h, w), np.uint8)
    for x0, y0, x1, y1 in boxes:
        ink[int((y0 - oy) / step):int((y1 - oy) / step) + 1, int((x0 - ox) / step):int((x1 - ox) / step) + 1] = 1
    joined = cv2.dilate(ink, np.ones((7, 7), np.uint8))     # three steps each way: half a gutter on either side
    _count, labels = cv2.connectedComponents(joined, connectivity=8)
    out: dict[int, list[float]] = {}
    for x0, y0, x1, y1 in boxes:
        k = int(labels[int((y0 - oy) / step), int((x0 - ox) / step)])
        b = out.setdefault(k, [x0, y0, x1, y1, 0])
        b[:] = [min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1), b[4] + 1]
    return [((b[0], b[1], b[2], b[3]), int(b[4])) for b in out.values()]


def other_drawing_areas(blocks: Sequence[tuple[Box, int]], titles: Sequence[tuple[str, Box]], rooms: Sequence[tuple[float, float]],
                        sheet: float) -> list[dict[str, Any]] | None:
    """Areas of the named drawings that are not the floor plan, or None when they cannot be told from it.

    A detail may stand in an empty corner of the plan's own rectangle; that the two do not touch is for
    ``blank_all_round`` to prove on the sheet as seen.
    """
    others = [(view, box) for view, box in titles if view in OTHER_DRAWINGS]
    if not others:
        return None

    def rooms_in(box: Box) -> int:
        return sum(box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y in rooms)

    plan = max(blocks, key=lambda b: rooms_in(b[0]), default=None)
    if plan is None or rooms_in(plan[0]) < MIN_PLAN_ROOMS:
        # lettering drawn as outlines gives no room names: then the plan is the block with most of the sheet's ink
        plan = max(blocks, key=lambda b: b[1], default=None)
        if rooms or plan is None or 2 * plan[1] < sum(n for _b, n in blocks):
            return None
    areas = []
    for view, title in others:
        # a lone mark further off than a gutter (a corner tick, a north point's dot) is not part of it
        near = [(b, n) for b, n in blocks if b != plan[0]
                and _gap(b, title) <= (TITLE_REACH_SHARE if n >= 3 else GUTTER_SHARE) * sheet
                and min(titles, key=lambda t: _gap(b, t[1]))[1] == title]
        if not near or any(rooms_in(b) >= MIN_PLAN_ROOMS for b, _n in near) or sum(n for _b, n in near) < 3:
            return None      # its drawing was not found clear of the plan
        box = (min(title[0], *(b[0] for b, _ in near)), min(title[1], *(b[1] for b, _ in near)),
               max(title[2], *(b[2] for b, _ in near)), max(title[3], *(b[3] for b, _ in near)))
        areas.append({"view_type": view, "area_pdf_pts": [round(v, 2) for v in box]})
    return areas


def find_other_drawings(page: Any) -> list[dict[str, Any]] | None:
    from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE
    from pb_shared_native_vector_inventory import shared_native_drawings, shared_native_words
    from pb_viewport_segmentation import extract_view_title_anchors

    media = page.rect * page.derotation_matrix
    media.normalize()
    words = shared_native_words(page)
    boxes = [tuple(float(v) for v in w[:4]) for w in words]
    boxes += [tuple(d["rect"]) for d in shared_native_drawings(page) if d.get("rect") is not None]
    boxes = [b for b in boxes if not (b[2] - b[0] > FRAME_SHARE * media.width and b[3] - b[1] > FRAME_SHARE * media.height)
             and max((b[2] - b[0]) / media.width, (b[3] - b[1]) / media.height) <= 0.85
             and media.x0 - 1 <= b[0] and media.y0 - 1 <= b[1] and b[2] <= media.x1 + 1 and b[3] <= media.y1 + 1]
    sheet = max(media.width, media.height)
    titles = [(a.view_type, tuple(a.bbox)) for a in extract_view_title_anchors(page) if a.view_type not in NOT_DRAWINGS]
    rooms = [((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) for w in words if _OUTLINED_ROOM_RE.search(str(w[4]))]
    areas = other_drawing_areas(ink_blocks(boxes, GUTTER_SHARE * sheet), titles, rooms, sheet)
    if areas and all(blank_all_round(page, a["area_pdf_pts"], GUTTER_SHARE * sheet / 2) for a in areas):
        return areas
    return None


def blank_all_round(page: Any, area: Sequence[float], margin: float) -> bool:
    """Whether the sheet as seen, pictures included, shows only paper in a band just outside the area."""
    import numpy as np

    inner = fitz.Rect(area) * page.rotation_matrix
    inner.normalize()
    clip = (inner + (-margin, -margin, margin, margin)) & page.rect
    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=clip, colorspace=fitz.csGRAY, alpha=False)
    seen = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width] < 245
    x0, y0 = int((inner.x0 - 1) * 2) - pix.x, int((inner.y0 - 1) * 2) - pix.y
    x1, y1 = int((inner.x1 + 1) * 2) + 1 - pix.x, int((inner.y1 + 1) * 2) + 1 - pix.y
    seen = seen.copy()
    seen[max(y0, 0):max(y1, 0), max(x0, 0):max(x1, 0)] = False
    return not seen.any()


def isolated_pdf(payload: bytes, areas: Mapping[int, Sequence[Mapping[str, Any]]]) -> bytes:
    """The same document with those areas cleared; only ink lying wholly inside an area goes."""
    with fitz.open(stream=payload, filetype="pdf") as doc:
        for number in sorted(areas):
            page = doc[number]
            for area in areas[number]:
                page.add_redact_annot(fitz.Rect(area["area_pdf_pts"]) + (-0.5, -0.5, 0.5, 0.5), fill=False, cross_out=False)
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED)
        return doc.tobytes(no_new_id=True)


def isolation_record(isolated: bytes, areas: Mapping[int, Sequence[Mapping[str, Any]]]) -> dict[str, Any]:
    return {"basis": "blank_paper_between_named_drawings", "isolated_copy_sha256": sha256(isolated).hexdigest(),
            "pages": [{"page_index": n, "drawings_left_out": [dict(a) for a in areas[n]]} for n in sorted(areas)]}
