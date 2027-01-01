"""A British planning drawing puts the whole job on one A1 sheet: floor plans, elevations, maps, details and a page of notes.

Each drawing is titled with its own scale, "AS PROPOSED GROUND FLOOR PLAN - 1:50". On a temporary copy the floor plans stay where they
are and everything round them is cleared; the sheet without its plans is added at the end, so the elevations can still be read. The plans
of the house as it stands today are not the job, and a sheet of those alone is left as it is.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any, Optional

Box = tuple[float, float, float, float]

_TITLE_RE = re.compile(r"(?:AS )?(PROPOSED |EXISTING |)((?:[A-Z0-9&/'-]+ ){0,5}?)(FLOOR |LOFT |BASEMENT |ROOF |SITE |BLOCK |LOCATION |)(PLANS?|ELEVATIONS?|SECTIONS?)((?: [A-Z0-9'-]+){0,3}?) ?[-\u2013:(]? ?(?:SCALE:? ?)?(1 ?: ?\d{2,4})\)?(?: ?@ ?A\d)?")
GAP_SHARES = (0.005, 0.0034)           # of the sheet's long side: 12 pt on A1, or 8 where two floors stand side by side
OVERLAP_SHARE = 0.02                   # the notes of one plan may reach past the other's
TITLE_REACH_SHARE = 0.08
FRAME_SHARE = 0.6
LONGEST_LABEL = 34                     # longer lines are the building notes
FEWEST_ROOMS, FEWEST_INK = 2, 40
ROUND_IT_PT = 4.0


def titled_drawings(lines: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The drawings of the sheet by their titles: what each is, its scale, and whether it is of the house as it stands."""
    out = []
    for line in lines:
        m = _TITLE_RE.fullmatch(" ".join(str(line["text"]).upper().split()))
        if m:
            storey = m.group(4).startswith("PLAN") and m.group(3).strip() in ("FLOOR", "LOFT", "BASEMENT")
            out.append({"line": line, "floor_plan": storey, "existing": m.group(1) == "EXISTING ", "scale": m.group(6).replace(" ", ""),
                        "title": " ".join("".join(m.group(1, 2, 3, 4, 5)).split())})
    return out


def _gap(a: Sequence[float], b: Sequence[float]) -> float:
    return max(a[0] - b[2], b[0] - a[2], a[1] - b[3], b[1] - a[3], 0.0)


def _plan_areas(page: Any, lines: Sequence[Mapping[str, Any]], drawings: Sequence[Mapping[str, Any]], is_room: Callable[[str], bool]) -> Optional[list[Box]]:
    """Each proposed floor plan with its title; None unless every one is found clear of the others."""
    from pb_sheet_drawing_isolation import ink_blocks

    sheet = page.rect * page.derotation_matrix
    sheet.normalize()
    long = max(sheet.width, sheet.height)
    plans = [d for d in drawings if d["floor_plan"] and not d["existing"]]
    boxes = [tuple(d["rect"]) for d in page.get_drawings() if d.get("rect") is not None]
    boxes = [b for b in boxes if b[2] - b[0] <= FRAME_SHARE * sheet.width and b[3] - b[1] <= FRAME_SHARE * sheet.height]
    titles = {id(d["line"]) for d in drawings}
    boxes += [tuple(line["bbox"]) for line in lines if len(line["text"].strip()) <= LONGEST_LABEL and id(line) not in titles]
    rooms = [((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for line in lines if is_room(" ".join(line["text"].upper().split())) for b in (line["bbox"],)]

    def rooms_in(b: Box) -> int:
        return sum(b[0] <= x <= b[2] and b[1] <= y <= b[3] for x, y in rooms)

    others = [d["line"]["bbox"] for d in drawings if d not in plans]
    for share in GAP_SHARES:
        blocks, areas = ink_blocks(boxes, share * long), []
        for plan in plans:
            title = tuple(plan["line"]["bbox"])
            own = [b for b, n in blocks if n >= FEWEST_INK and rooms_in(b) >= FEWEST_ROOMS and _gap(b, title) <= TITLE_REACH_SHARE * long
                   and min(drawings, key=lambda d: _gap(b, d["line"]["bbox"])) is plan]
            if len(own) != 1:
                break
            areas.append([min(own[0][0], title[0]) - ROUND_IT_PT, min(own[0][1], title[1]) - ROUND_IT_PT,
                          max(own[0][2], title[2]) + ROUND_IT_PT, max(own[0][3], title[3]) + ROUND_IT_PT + 14.0])
        if len(areas) == len(plans) and _cut_apart(areas, OVERLAP_SHARE * long) and not any(_gap(a, o) <= 0 for a in areas for o in others):
            return [tuple(a) for a in areas]
    return None


def _cut_apart(areas: list[list[float]], most: float) -> bool:
    """Areas that reach a little past each other, each cut back to half way. False if two of them truly overlap."""
    for i, a in enumerate(areas):
        for b in areas[i + 1:]:
            over = [min(a[k + 2], b[k + 2]) - max(a[k], b[k]) for k in (0, 1)]
            if min(over) <= 0:
                continue
            k = over.index(min(over))
            if over[k] > most:
                return False
            first, second = (a, b) if a[k] < b[k] else (b, a)
            first[k + 2] = second[k] = (first[k + 2] + second[k]) / 2
    return True


def all_but(sheet: Box, areas: Sequence[Box]) -> list[Box]:
    """Boxes that cover the sheet except for ``areas``."""
    ys = sorted({sheet[1], sheet[3], *(min(max(v, sheet[1]), sheet[3]) for a in areas for v in (a[1], a[3]))})
    out = []
    for y0, y1 in zip(ys, ys[1:]):
        at = sheet[0]
        for a in sorted(a for a in areas if a[1] <= y0 and a[3] >= y1):
            if a[0] > at:
                out.append((at, y0, a[0], y1))
            at = max(at, a[2])
        if at < sheet[2]:
            out.append((at, y0, sheet[2], y1))
    return out


def floor_plans_set_apart(doc: Any, number: int, lines: Sequence[dict[str, Any]], is_room: Callable[[str], bool]) -> Optional[list[tuple[int, Optional[str]]]]:
    """Each proposed floor plan of sheet ``number`` on a page of its own, titled the usual way: the first on its own page number, the others at the
    end of ``doc``, and after them the sheet without its plans. Those pages and the plan on each; None, and nothing touched, if they cannot be told apart.
    """
    import fitz

    drawings = titled_drawings(lines)
    plans = [d for d in drawings if d["floor_plan"] and not d["existing"]]
    if not plans or len({d["title"] for d in plans}) != len(plans):
        return None
    page = doc[number]
    areas = _plan_areas(page, lines, drawings, is_room)
    if areas is None:
        return None
    sheet = page.rect * page.derotation_matrix
    sheet.normalize()
    pages: list[tuple[int, Optional[str]]] = [(number, plans[0]["title"])]
    for title in [*(p["title"] for p in plans[1:]), None]:
        doc.fullcopy_page(number)
        pages.append((len(doc) - 1, title))
    for (at, title), plan, area in zip(pages, plans, areas):
        page = doc[at]
        for box in all_but(tuple(sheet), [area]):
            page.add_redact_annot(fitz.Rect(*box), fill=False, cross_out=False)
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_REMOVE, graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED)
        x0, y0, x1, y1 = plan["line"]["bbox"]
        size = plan["line"]["size"]
        page.add_redact_annot(fitz.Rect(x0, y0, x1, y1), fill=False, cross_out=False)
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE)
        page.insert_text((x0, y1 - 0.25 * size), str(title), fontname="helv", fontsize=size)
        page.insert_text((x0, y1 + 9.0), "SCALE " + plan["scale"], fontname="helv", fontsize=8)
    rest = doc[pages[-1][0]]
    for box in areas:
        rest.add_redact_annot(fitz.Rect(*box), fill=False, cross_out=False)
    rest.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED)
    return pages


def british_sheets_taken_apart(payload: bytes) -> tuple[bytes, dict[int, tuple[int, int]], list[int]]:
    """The set with the floor plans of its full sheets on pages of their own: which original sheet and plan each page holds, and the pages with no plan."""
    import fitz

    from pb_imperial_sheets import _is_a_room, _lines

    holds: dict[int, tuple[int, int]] = {}
    without: list[int] = []
    with fitz.open(stream=payload, filetype="pdf") as doc:
        for number in range(len(doc)):
            for k, (at, title) in enumerate(floor_plans_set_apart(doc, number, _lines(doc[number]), _is_a_room) or ()):
                holds[at] = (number, k)
                if title is None:
                    without.append(at)
        return (doc.tobytes(garbage=3, deflate=True), holds, without) if holds else (payload, {}, [])


__all__ = ["all_but", "british_sheets_taken_apart", "floor_plans_set_apart", "titled_drawings"]
