"""CL02: one sheet, several drawings. The floor plan is traced on its own.

A roof plan, detail, section or elevation on the plan's sheet has another scale and its own lines, so none of it may be
measured with the plan. Drawings on a sheet are kept apart by blank paper. Each block of ink belongs to the drawing title
nearest to it; blocks that belong to another drawing are cleared from a temporary copy, and everything else stays where it
was. When the plan and another drawing touch, or a block cannot be given to one title, the sheet stays blocked.
"""
from __future__ import annotations

import re
from hashlib import sha256
from typing import Any, Iterable, Mapping, Sequence

import fitz
from pb_page_lettering import page_lettering

OTHER_DRAWINGS = frozenset({"roof_plan", "detail", "section", "elevation", "site_plan", "reflected_ceiling_plan", "floor_finish_plan"})
NOT_DRAWINGS = frozenset({"legend", "schedule"})      # tables beside the plan are read with it
GUTTER_SHARE = 0.015       # blank paper between two drawings, as a share of the sheet's long side (18 pt on A3)
TITLE_REACH_SHARE = 0.06   # a title stands close to its own drawing
FRAME_SHARE = 0.6          # ink this wide and this high is the sheet's border
MIN_PLAN_ROOMS = 2
MOST_WORDS_IN_A_ROOM_NAME = 5
KEY_INK_SHARE = 0.2
LEAST_DRAWING_INK = 40              # less is a corner of the title block
EDGE_PT = 3.0              # half a heavy line's thickness stands outside its own box; this much paper was proved blank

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


def _sheet_ink(page: Any):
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
    # a room is named on a short line of its own; "ALL BATHROOM AND LAUNDRY FLOORS SHALL ..." is a note about them
    on_line: dict[tuple, int] = {}
    for w in words:
        on_line[tuple(w[5:7])] = on_line.get(tuple(w[5:7]), 0) + 1
    rooms = [((w[0] + w[2]) / 2, (w[1] + w[3]) / 2) for w in words if _OUTLINED_ROOM_RE.search(str(w[4])) and on_line[tuple(w[5:7])] <= MOST_WORDS_IN_A_ROOM_NAME]
    return boxes, titles, rooms, sheet


def floor_plan_areas(blocks: Sequence[tuple[Box, int]], titles: Sequence[tuple[str, str, Box]], rooms: Sequence[tuple[float, float]],
                     sheet: float) -> list[dict[str, Any]] | None:
    """The area of each floor plan on the sheet, or None unless there are two or more and every room belongs to one.

    ``titles`` are (kind, text, box). A title with no plan beside it (the sheet's own name) is passed over.
    """
    def rooms_in(box: Box) -> int:
        return sum(box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y in rooms)

    named = [t for t in titles if t[0] == "floor_plan"]
    plans = [b for b, _n in blocks if rooms_in(b) >= MIN_PLAN_ROOMS]
    if len(named) < 2 or len(plans) < 2:
        return None
    reach = 2 * TITLE_REACH_SHARE * sheet
    titled = [n for b, n in blocks if rooms_in(b) >= MIN_PLAN_ROOMS and min(_gap(b, t[2]) for t in named) <= reach]
    owner: dict[int, list[Box]] = {}
    beside: list[Box] = []                     # a roof plan or a detail with its own title on the same sheet
    for box, n in blocks:
        near = sorted((_gap(box, t[2]), k) for k, t in enumerate(titles))
        gap, k = near[0]
        is_plan = rooms_in(box) >= MIN_PLAN_ROOMS
        if titles[k][0] != "floor_plan" or gap > (2 * TITLE_REACH_SHARE if is_plan else TITLE_REACH_SHARE if n >= 3 else GUTTER_SHARE) * sheet:
            # a key of abbreviations names rooms too, but holds a scrap of a plan's ink and stands by no floor plan's title
            if titles[k][0] in OTHER_DRAWINGS and gap <= reach and n >= LEAST_DRAWING_INK and rooms_in(box) == 0:
                beside.append(box)
            if is_plan and not (len(titled) >= 2 and n < KEY_INK_SHARE * min(titled)):
                return None
            continue
        owner.setdefault(k, []).append(box)
    areas = []
    for k, boxes in owner.items():
        if not any(rooms_in(b) >= MIN_PLAN_ROOMS for b in boxes):
            continue
        every = [titles[k][2], *boxes]
        areas.append({"view_type": "floor_plan", "title": titles[k][1], "area_pdf_pts": [
            round(v, 2) for v in (min(b[0] for b in every), min(b[1] for b in every), max(b[2] for b in every), max(b[3] for b in every))]})
    boxes = [a["area_pdf_pts"] for a in areas]
    if len(areas) < 2 or any(_gap(a, b) <= 0 for i, a in enumerate(boxes) for b in boxes[i + 1:]):
        return None
    clear = [[round(v, 2) for v in b] for b in beside if all(_gap(b, tuple(a)) > 0 for a in boxes)]
    if clear:
        areas = [dict(a, other_drawings_pdf_pts=clear) for a in areas]
    return sorted(areas, key=lambda a: (_storey_rank(a["title"]), a["area_pdf_pts"][1], a["area_pdf_pts"][0]))


def _storey_rank(title: str) -> int:
    text = title.upper()
    for rank, pattern in enumerate((r"BASEMENT|SUB\s*FLOOR|LOWER", r"GROUND", r"FIRST|UPPER|LEVEL\s*1\b", r"SECOND|LEVEL\s*2\b", r"THIRD|LEVEL\s*3\b")):
        if re.search(pattern, text):
            return rank
    return 9


_PLAN_TITLE_RE = re.compile(r"^(?:PROPOSED\s+)?(?:(LOWER\s+GROUND|UPPER\s+GROUND|GROUND|FIRST|SECOND|THIRD|FOURTH|LOWER|UPPER|BASEMENT|LEVEL\s+\w+)(?:\s+(?:FLOOR|LEVEL))?|(ROOF))"
                            r"\s+PLAN(?:\s*[-:]?\s*\(?\s*(?:UNIT|DWELLING|TOWNHOUSE|VILLA|LOT|TYPE)S?\b[^()]{0,24}\)?)?$", re.IGNORECASE)


def _storey_titles(page: Any) -> list[tuple[str, str, Box]]:
    """Lines that are wholly a storey plan's title, "First Floor Plan (Units 1-4)", at the largest size such lines are printed in."""
    found = []
    for block in page_lettering(page).get("blocks") or ():
        for line in block.get("lines") or ():
            text = " ".join("".join(s["text"] for s in line["spans"]).split())
            if len(text) <= 60 and (m := _PLAN_TITLE_RE.match(text)):
                found.append((max(float(s["size"]) for s in line["spans"]), "roof_plan" if m.group(2) else "floor_plan", text, tuple(float(v) for v in line["bbox"])))
    top = max((f[0] for f in found if f[1] == "floor_plan"), default=0.0)
    return [f[1:] for f in found if f[0] >= 0.9 * top]


def find_floor_plans(page: Any) -> list[dict[str, Any]] | None:
    """Each floor plan's own area where one sheet carries several, kept apart by blank paper."""
    from pb_viewport_segmentation import extract_view_title_anchors

    anchors = [a for a in extract_view_title_anchors(page) if a.view_type not in NOT_DRAWINGS]
    titles = [(a.view_type, a.text, tuple(a.bbox)) for a in anchors]
    if sum(a.view_type == "floor_plan" for a in anchors) < 2:
        more = _storey_titles(page)
        named = [" ".join(t[1].upper().split()) for t in more if t[0] == "floor_plan"]
        if len(named) < 2 or len(set(named)) != len(named):         # the same title again is the sheet's own name for its one plan
            return None
        titles = [t for t in titles if t[0] != "floor_plan" and all(_gap(t[2], m[2]) > 0 for m in more)] + more
    boxes, _titles, rooms, sheet = _sheet_ink(page)
    areas = floor_plan_areas(ink_blocks(boxes, GUTTER_SHARE * sheet), titles, rooms, sheet)
    if areas and all(blank_all_round(page, a["area_pdf_pts"], GUTTER_SHARE * sheet / 2) for a in areas):
        clear = [b for b in areas[0].get("other_drawings_pdf_pts") or () if blank_all_round(page, b, GUTTER_SHARE * sheet / 4)]
        return [dict({k: v for k, v in a.items() if k != "other_drawings_pdf_pts"}, **({"other_drawings_pdf_pts": clear} if clear else {})) for a in areas]
    return None


def one_plan_per_page(payload: bytes, plans: Mapping[int, Sequence[Mapping[str, Any]]]) -> tuple[bytes, dict[int, tuple[int, int]]]:
    """A copy in which every floor plan has a page to itself, and which original page and plan each of those pages holds.

    The first plan stays on its own page number and the others go after the last sheet, so no other page is renumbered.
    Nothing is moved or scaled: a point on the copy is the same point on the original sheet.
    """
    holds: dict[int, tuple[int, int]] = {}
    with fitz.open(stream=payload, filetype="pdf") as doc:
        for number in sorted(plans):
            holds[number] = (number, 0)
            for k in range(1, len(plans[number])):
                doc.fullcopy_page(number)
                holds[len(doc) - 1] = (number, k)
        for at, (number, keep) in holds.items():
            page = doc[at]
            away = [area["area_pdf_pts"] for k, area in enumerate(plans[number]) if k != keep]
            for area in [*away, *(plans[number][keep].get("other_drawings_pdf_pts") or ())]:
                page.add_redact_annot(fitz.Rect(area) + (-EDGE_PT, -EDGE_PT, EDGE_PT, EDGE_PT), fill=False, cross_out=False)
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED)
        return doc.tobytes(no_new_id=True), holds


def on_original_pages(value: Any, holds: Mapping[int, tuple[int, int]]) -> Any:
    """Name the original sheet wherever a report names one of the added pages."""
    moved = {at: n for at, (n, _k) in holds.items() if at != n}

    def walk(v: Any, key: str = "") -> Any:
        if isinstance(v, dict):
            return {walk(k, "page_index") if isinstance(k, int) and key.endswith("by_page_index") else k: walk(x, str(k)) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return type(v)(walk(x, key) for x in v)
        if isinstance(v, int) and not isinstance(v, bool):
            if key.endswith(("page_index", "page_indices")):
                return moved.get(v, v)
            if key in ("source_page", "page_number", "pdf_page", "page"):
                return moved[v - 1] + 1 if v - 1 in moved else v
        if isinstance(v, str) and "PDF page " in v:
            return re.sub(r"PDF page (\d+)", lambda m: f"PDF page {moved.get(int(m[1]) - 1, int(m[1]) - 1) + 1}", v)
        return v

    return walk(value)


def find_other_drawings(page: Any) -> list[dict[str, Any]] | None:
    boxes, titles, rooms, sheet = _sheet_ink(page)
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
                page.add_redact_annot(fitz.Rect(area["area_pdf_pts"]) + (-EDGE_PT, -EDGE_PT, EDGE_PT, EDGE_PT), fill=False, cross_out=False)
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED)
        return doc.tobytes(no_new_id=True)


def isolation_record(isolated: bytes, areas: Mapping[int, Sequence[Mapping[str, Any]]]) -> dict[str, Any]:
    return {"basis": "blank_paper_between_named_drawings", "isolated_copy_sha256": sha256(isolated).hexdigest(),
            "pages": [{"page_index": n, "drawings_left_out": [dict(a) for a in areas[n]]} for n in sorted(areas)]}
