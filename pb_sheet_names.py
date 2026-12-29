"""The name each sheet prints in its title block, and what kind of sheet that name says it is.

A title block is the same drawing on every sheet of a set, so the sheet's name is the text that stands in the same place on every sheet and says
something else on each. No label ("Title:") is needed. A set too short to compare gives the one line in its title strip that is a sheet name.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from typing import Any, Sequence

SAME_PLACE = 0.006            # of the sheet's width or height
ON_MOST_SHEETS = 0.55
MOSTLY_SHEET_NAMES = 0.5
LONGEST_NAME = 80

_SHEET_NAME_RE = re.compile(
    r"\b(?:PLANS?|LAYOUTS?|SET[\s-]?OUTS?|ELEVATIONS?|SECTIONS?|SCHEDULES?|DETAILS?|NOTES?|COVER|TITLE\s+(?:SHEET|PAGE)|PERSPECTIVES?|RENDERS?|3D|VIEWS?|"
    r"SPECIFICATIONS?|REGISTER|INDEX|LEGEND|DIAGRAMS?|CALCULATIONS?|SURVEY|ELECTRICAL|LIGHTING|DRAINAGE|BRACING|TIE[\s-]?DOWNS?|FRAMING|FOOTINGS?|SLAB|"
    r"LANDSCAPE|LANDSCAPING|JOINERY|KITCHEN|WET\s+AREAS?|BATHROOMS?|FINISHES|BASIX|SHADOWS?|ANALYSIS|RCP)\b", re.I)
_NOT_A_NAME_RE = re.compile(r"(?:^|\b)(?:PROJECT|CLIENT|ISSUE|REVISIONS?|REV|DATE|DRAWN|CHECKED|SCALE|SHEET\s+SIZE|COPYRIGHT|DO\s+NOT|DRAWINGS?\s+NO|PTY|"
                            r"ALL\s+DIMENSIONS|PRELIMINARY|FOR\s+CONSTRUCTION|NOT\s+FOR|DESCRIPTION|WORKING\s+DRAWINGS?|PHONE|EMAIL|LOT)\b|@|\d{1,2}[./]\d{1,2}[./]\d{2,4}|:\s*$", re.I)

_A_NOTE_RE = re.compile(r"^(?:LEGEND|NOTES?|DETAILS?)$|\b(?:REFER|SHALL|MUST|WILL|ACCORDANCE|WITH|WHICH|THESE|REQ.?D|PROVIDE|SCHEDULE\s+\d+|PLANS?\s+REFERENCE)\b|[,;.]$", re.I)

# The first rule that fits names the sheet: the trade a plan is drawn for comes before the word "floor plan" in its name.
_TYPES = (
    ("Reflected Ceiling Plan", r"REFLECTED\s+CEILING|\bRCP\b|CEILING\s+(?:PLAN|LAYOUT)"),
    ("Electrical Layout", r"ELECTRIC(?:AL)?\b|LIGHTING|\bPOWER\b|DATA\s+(?:PLAN|LAYOUT)|SMART\s+WIRING"),
    ("Plumbing / Drainage Layout", r"PLUMBING|DRAINAGE|HYDRAULIC|STORM\s*WATER|SEWER|DOWNPIPES?"),
    ("Services", r"MECHANICAL|AIR\s*CON|\bHVAC\b|FIRE\s+SERVICES|SERVICES"),
    ("Door / Window Schedule", r"(?:DOOR|WINDOW|GLAZING|OPENING)S?\b.*\b(?:SCHEDULES?|TYPES|ELEVATIONS?)|SCHEDULES?.*\b(?:DOOR|WINDOW)S?"),
    ("Finishes Schedule", r"(?:FINISH(?:ES)?|MATERIALS?|COLOU?RS?|PAINT)\b.*\b(?:SCHEDULES?|BOARD|SELECTIONS?)|SCHEDULE\s+OF\s+(?:EXTERNAL\s+)?(?:FINISHES|MATERIALS|COLOU?RS)"),
    ("Floor Finishes Plan", r"(?:FLOOR\s+(?:FINISH(?:ES)?|COVERINGS?|TILES?|TILING)|FINISHES)\b.*\b(?:PLAN|LAYOUT)|FLOOR\s+COVERINGS?|TILING\s+(?:PLAN|LAYOUT)"),
    ("Demolition Plan", r"DEMOLITION|DEMOLISHED|\bDEMO\b"),
    ("Wet Area Details", r"WET\s+AREAS?|BATHROOM|ENSUITE|\bWATERPROOFING"),
    ("Joinery / Cabinetry", r"JOINERY|CABINET|KITCHEN|WARDROBE"),
    ("Slab / Footing Layout", r"\bSLABS?\b|FOOTINGS?|FOUNDATIONS?|\bPIERS?\b|PILING|CONCRETE\s+(?:PLAN|LAYOUT)"),
    ("Framing / Bracing Layout", r"FRAMING|BRACING|TIE[\s-]?DOWNS?|TRUSS(?:ES)?|STEEL|\bBEAMS?\b|LINTELS?"),
    ("Structural", r"STRUCTUR"),
    ("Site Plan", r"\b(?:SITE|SITING|BLOCK|SUBDIVISION|LOCATION|LOCALITY)\b.*\b(?:PLAN|ANALYSIS|LAYOUT)|\bSITING\b|SITE\s+(?:ANALYSIS|LAYOUT|SURVEY)|\bSURVEY\b"),
    ("Landscape / Civil", r"LANDSCAP|SOIL\s*(?:&|AND)\s*WATER|EXCAVATION|\bCUT\s*(?:&|AND)\s*FILL|TURNING|PLANTING|\bCIVIL\b|EROSION|SEDIMENT|DRIVEWAY|PAVEMENT|EARTHWORKS"),
    ("Shadow Diagram", r"SHADOW|SOLAR\s+ACCESS|SUN\s+(?:STUDY|EYE)"),
    ("Roof Plan", r"\bROOF\b.*\b(?:PLAN|LAYOUT|SET[\s-]?OUT)|\bROOF$"),
    ("Render / Artist's Impression", r"PERSPECTIVES?|RENDERS?|ARTIST|\b3D\b|VISUALI[SZ]ATION|PHOTOMONTAGE|STREETSCAPE"),
    ("Elevation", r"ELEVATIONS?"),
    ("Floor Plan", r"(?:GROUND|FIRST|SECOND|THIRD|UPPER|LOWER|BASEMENT|LEVEL|TYPICAL|UNIT|APARTMENT)\b.*\bPLANS?\b|\bPLANS?\b.*\b(?:GROUND|FIRST|SECOND|UPPER|LOWER|BASEMENT|LEVEL)\b|\bGA\s+PLANS?\b|^\s*(?:GROUND|FIRST|SECOND|UPPER|LOWER)\s+FLOOR\s*$|^\s*PLANS?\s*$|FLOOR\s+PLANS?|GENERAL\s+ARRANGEMENT|"
                   r"\bLEVEL\s+[\dB]+\b|(?:DIMENSIONS?|DIMENSIONED|SET[\s-]?OUT)\s+PLAN"),
    ("Section", r"SECTIONS?"),
    ("Title / Drawing Register", r"COVER|TITLE\s+(?:SHEET|PAGE)|REGISTER|INDEX|DRAWING\s+(?:LIST|SCHEDULE)"),
    ("Specification", r"SPECIFICATIONS?|\bBASIX\b|NATHERS|COMPLIANCE|GENERAL\s+NOTES|^\s*NOTES\s*$"),
    ("Details", r"DETAILS?"),
)
_TYPES = tuple((name, re.compile(pattern, re.I)) for name, pattern in _TYPES)
SHEET_TYPES = tuple(name for name, _p in _TYPES)


def sheet_type(name: Any) -> str:
    """What kind of sheet a printed name says it is; "" when it does not say."""
    text = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(name or ""))).strip()
    return next((kind for kind, pattern in _TYPES if pattern.search(text)), "")


def _is_name(text: str) -> bool:
    return bool(3 <= len(text) <= LONGEST_NAME and len(text.split()) <= 9 and not _A_NOTE_RE.search(text) and _SHEET_NAME_RE.search(text) and not _NOT_A_NAME_RE.search(text))


def _lines(page: Any) -> list[tuple[str, float, float, float, float, float]]:
    """(text, left, middle, right, line, letter height) as shares of the sheet turned the way it is read."""
    import fitz

    W, H = float(page.rect.width) or 1.0, float(page.rect.height) or 1.0
    out = []
    for block in page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES).get("blocks") or ():
        for line in block.get("lines") or ():
            text = re.sub(r"\s+", " ", " ".join(str(s.get("text") or "") for s in line.get("spans") or ())).strip()
            if not text:
                continue
            r = fitz.Rect(line["bbox"]) * page.rotation_matrix
            r.normalize()
            upright = r.width >= r.height or len(text) < 3
            size = max((float(s.get("size") or 0.0) for s in line["spans"]), default=0.0) / H
            out.append((text, r.x0 / W if upright else r.y0 / H, ((r.x0 + r.x1) / 2) / W if upright else ((r.y0 + r.y1) / 2) / H,
                        r.x1 / W if upright else r.y1 / H, r.y1 / H if upright else r.x1 / W, size))
            out[-1] = (*out[-1], upright)
    return out


def _with_the_next_line(lines, at) -> str:
    """A name set over two or three lines, in the same letters, one under the other."""
    text, left, middle, right, base, size, upright = at
    out, last = [text], base
    for _ in range(2):
        below = [q for q in lines if q[6] == upright and abs(q[5] - size) <= 0.12 * size and 0.0 < abs(q[4] - last) <= 1.9 * size
                 and (q[4] > last) and min(abs(q[1] - left), abs(q[2] - middle), abs(q[3] - right)) <= SAME_PLACE
                 and not _NOT_A_NAME_RE.search(q[0]) and re.search(r"[A-Za-z]{2}", q[0])]
        if not below:
            break
        nearest = min(below, key=lambda q: q[4])
        out.append(nearest[0])
        last = nearest[4]
    return " ".join(out)[:LONGEST_NAME]


def sheet_names(pages: Sequence[Any]) -> dict[int, str]:
    """The printed name of each sheet, by its place in ``pages``. A sheet that prints none is left out."""
    from pb_residential_page_titles import register_page_titles

    return {r["page_index"]: r["title"] for r in register_page_titles(pages) if r["title"]}


def names_in_the_strip(pages: Sequence[Any], alone: set[int] | None = None) -> dict[int, str]:
    """What stands in one place on most sheets, or alone in a sheet's title strip. One of the readings ``sheet_names`` is settled from.

    ``alone`` is given the sheets read the second way, which nothing on another sheet backs up."""
    read = [_lines(p) for p in pages]
    sizes = [(round(float(p.rect.width)), round(float(p.rect.height))) for p in pages]
    out: dict[int, str] = {}
    for size in dict.fromkeys(sizes):
        sheets = [i for i, s in enumerate(sizes) if s == size]
        if len(sheets) < 3:
            continue
        places: dict[tuple, dict[int, tuple]] = defaultdict(dict)
        for i in sheets:
            for line in read[i]:
                for side in (1, 2, 3):
                    places[(side, line[6], round(line[side] / SAME_PLACE), round(line[4] / SAME_PLACE))].setdefault(i, line)
        best = None
        for key, found in places.items():
            texts = [q[0] for q in found.values()]
            named = sum(_is_name(t) for t in texts)
            if len(found) < max(3, ON_MOST_SHEETS * len(sheets)) or len(set(texts)) < 2 or named < MOSTLY_SHEET_NAMES * len(texts):
                continue
            score = (named / len(sheets), sum(q[5] for q in found.values()) / len(found), len(set(texts)))
            if best is None or score > best[0]:
                best = (score, key, found)
        if best:
            for i, line in best[2].items():
                if re.search(r"[A-Za-z]{3}", line[0]) and not _NOT_A_NAME_RE.search(line[0]):
                    out[i] = _with_the_next_line(read[i], line)
    for i, lines in enumerate(read):
        if i in out:
            continue
        strip = [q for q in lines if _is_name(q[0]) and (q[2] >= 0.70 or q[4] >= 0.86 if q[6] else True)]
        if strip:
            tallest = max(q[5] for q in strip)
            top = Counter(q[0].upper() for q in strip if q[5] >= 0.97 * tallest)
            if len(top) == 1:
                out[i] = _with_the_next_line(lines, next(q for q in strip if q[5] >= 0.97 * tallest))
                if alone is not None:
                    alone.add(i)
    return out


__all__ = ["SHEET_TYPES", "names_in_the_strip", "sheet_names", "sheet_type"]
