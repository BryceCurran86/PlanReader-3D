"""Every page of a drawing set under the title printed on it.

A set prints each page's title at one place in its title block, and only the words change. That place is learnt from the
whole set, so a title is read there whatever it says. A page with no readable title is said to have none; none is guessed.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from difflib import get_close_matches
from typing import Any, Mapping, Optional, Sequence

import fitz

# The first that fits names the page; a title joining two drawings gives both.
_KINDS: tuple[tuple[str, str], ...] = (
    ("register", r"COVER(?:\s+(?:SHEET|PAGE))?|TITLE\s+SHEET|(?:DRAWING|SHEET)\s+(?:LIST|INDEX|REGISTER|SCHEDULE)|TRANSMITTAL"),
    ("title_document", r"EASEMENTS?|COVENANTS?"),
    ("shadow_diagram", r"SHADOWS?|OVERSHADOWING|OVERLOOKING"),
    ("survey", r"SURVEY"),
    ("sediment_plan", r"SEDIMENT|EROSION|SOIL\s*(?:&|AND)\s*WATER"),
    ("demolition_plan", r"DEMO(?:LITION)?"),
    ("landscape_plan", r"LANDSCAP(?:E|ING)|PLANTING"),
    ("site_plan", r"SITE\s*(?:(?:AND|&|/)\s*[\w ]+)?(?:PLANS?|ANALYSIS|LAYOUT|WORKS?)|SITING|EXTERNAL\s+WORKS|SITE\s+PLAN"),
    ("schedule", r"SCHEDULES?"),
    ("internal_elevation", r"INT(?:ERNAL|ERIOR)?\.?\s+ELEV(?:ATION)?S?"),
    ("elevation", r"ELEV(?:ATION)?S?"),
    ("section", r"SECTIONS?"),
    ("structural_plan", r"BRACING|FRAMING|STRUCTURAL|TIE[ -]?DOWN|TRUSS|LINTEL"),
    ("reflected_ceiling_plan", r"CEILING|RCP"),
    ("electrical_plan", r"ELECTRIC(?:AL)?|LIGHTING|POWER"),
    ("plumbing_plan", r"PLUMBING|HYDRAULICS?|DRAINAGE|STORM\s?WATER|SEWER"),
    ("roof_plan", r"ROOF"),
    ("slab_plan", r"SLAB|FOOTINGS?|FOUNDATIONS?"),
    ("floor_finish_plan", r"(?:FLOOR\s+)?FINISHES|FLOOR\s+COVERINGS?|TILING"),
    ("detail", r"DET(?:AIL)?S?|JOINERY|INTERIORS?|STAIRS?"),
    ("setout", r"SET[ -]?OUT"),
    ("wet_area_and_joinery", r"(?:KITCHEN|BATH(?:ROOM)?|ENS(?:UITE)?|LAUNDRY|WC|PANTRY|POWDER|WET\s+AREAS?)\b.*\b(?:PLANS?|LAYOUTS?)"),
    ("perspective", r"PERSPECTIVES?|3\s?D|VIEWS?|PHOTOMONTAGES?|RENDERS?|ARTIST'?S?\s+IMPRESSIONS?"),
    ("notes", r"NOTES|SPECIFICATIONS?|LEGEND"),
    ("area_plan", r"AREAS?\s+(?:PLANS?|CALCULATIONS?|DIAGRAMS?)|GFA"),
    ("floor_plan", r"(?:FLOOR|LEVEL|STOREY|BASEMENT|UNIT|GARAGE|GENERAL\s+ARRANGEMENT)\b.*\bPLANS?|PLANS?\b.*\b(?:FLOOR|LEVEL|BASEMENT|GROUND)|FLOOR\s+LAYOUT"),
)
_KINDS_RE = tuple((k, re.compile(rf"(?<![A-Z])(?:{p})(?![A-Z])", re.IGNORECASE)) for k, p in _KINDS)
_STOREY_ALONE_RE = re.compile(r"(?:(?:PROPOSED|EXISTING|NEW|LOWER|UPPER)\s+)*(?:(?:GROUND|FIRST|SECOND|THIRD|UPPER|LOWER|MAIN)(?:\s+(?:FLOOR|LEVEL|PLAN))?|BASEMENT(?:\s+LEVEL)?|LEVEL\s+\d{1,2})", re.IGNORECASE)
_WORDS = ("ELEVATION", "ELEVATIONS", "LANDSCAPE", "SCHEDULE", "PERSPECTIVE", "ELECTRICAL", "FOUNDATION", "STRUCTURAL")          # long enough that one slip cannot make another word
_LABEL_RE = re.compile(r"^(?:DRAWING|SHEET|DWG\.?)\s*(?:(?:TITLE|NAME|CONTENTS?)\s*:?|:)\s*(?=\S)", re.IGNORECASE)
_NAMES_A_DRAWING_RE = re.compile(r"\b(?:PLANS?|LAYOUTS?|ELEVATIONS?|SECTIONS?|DETAILS?|SCHEDULES?|NOTES|SHEET|PERSPECTIVES?|VIEWS?|DIAGRAMS?|REGISTER|INDEX)(?:\s+[A-Z0-9][A-Z0-9/-]{0,4})?$|^(?:ELEVATION|SECTION)\b", re.IGNORECASE)
_SENTENCE_RE = re.compile(r"\b(?:REFER|SEE|PER|SHALL|MUST|THIS|THESE|FROM|IS|ARE|BE|OF\s+THE|TO\s+THE|COPYRIGHT|ADDED|AMEND\w*|REVIS\w*|ISSUED?|MANUFACTURER\w*|ENGINEER\w*)\b|\.$|:$", re.IGNORECASE)
_TAIL_RE = re.compile(r"[\s,-]*(?:\bSCALE\b.*|\b1\s*:\s*\d+.*|\(?\b\d{1,3}\s+OF\s+(?:[5-9]|\d{2,3})\)?|\b\d{1,2}\s+[A-Z]{3,9}\s+20\d\d|\b\d{1,2}/\d{1,2}/\d{2,4})$", re.IGNORECASE)

Line = tuple[str, float, float, float, float]           # words, left, middle, down (parts of the sheet), and letter size


def kinds_of(title: str) -> list[str]:
    """What sort of drawing a title names, most telling first."""
    text = " ".join(str(title or "").split())
    if _STOREY_ALONE_RE.fullmatch(text):                              # only a sheet's own title is as short as this
        return ["floor_plan"]
    text = " ".join((get_close_matches(w.upper(), _WORDS, 1, 0.88) or [w])[0] if len(w) >= 8 else w for w in text.split())
    got = [(m.start(), k) for k, r in _KINDS_RE for m in [r.search(text)] if m]
    if not got:
        return []
    first = next(k for k, r in _KINDS_RE if r.search(text))
    joined = [k for part in re.split(r"\s*(?:&|/|\+|,|\bAND\b)\s*", text, flags=re.IGNORECASE) for k in [next((k for k, r in _KINDS_RE if r.search(part)), None)] if k]
    return list(dict.fromkeys([first, *(joined if len(joined) > 1 else ())]))


def _title_like(text: str) -> bool:
    return 3 < len(text) <= 60 and len(text.split()) <= 9 and not _SENTENCE_RE.search(text) and bool(kinds_of(text))


def _joined(text: str) -> str:
    """One line of words. Some fonts give the letters "ti" back as one odd sign, set off by a space."""
    return " ".join(re.sub(r"\s?[\u019f\u01a9]\s?", "ti", text).split())


def _lines(page: Any) -> list[Line]:
    wide, high, turn = float(page.rect.width) or 1.0, float(page.rect.height) or 1.0, page.rotation_matrix
    out: list[Line] = []
    for b in page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES).get("blocks", ()):
        for l in b.get("lines", ()):
            text = _LABEL_RE.sub("", _joined("".join(s["text"] for s in l["spans"])))
            if not text:
                continue
            x0, y0, x1, y1 = l["bbox"]
            at = [(x * turn.a + y * turn.c + turn.e, x * turn.b + y * turn.d + turn.f) for x, y in ((x0, y0), (x1, y1))]
            left, right, top, foot = min(p[0] for p in at), max(p[0] for p in at), min(p[1] for p in at), max(p[1] for p in at)
            out.append((text, left / wide, (left + right) / 2.0 / wide, (top + foot) / 2.0 / high, max(s["size"] for s in l["spans"]) / math.hypot(wide, high)))
    return out


def _at(line: Line, slot: tuple[int, float, float, float], *, down: float = 0.006, sizes: float = 0.06) -> bool:
    side, across, y, size = slot
    return abs(line[side] - across) <= 0.006 and abs(line[3] - y) <= down and abs(line[4] / size - 1.0) <= sizes


def _title_place(pages: Sequence[Sequence[Line]], sizes: float = 0.06) -> Optional[tuple[int, float, float, float]]:
    """Where this set prints its titles: the place holding a title on the most pages, with words that change."""
    found: dict[tuple[int, float, float, float], dict[int, str]] = defaultdict(dict)
    for n, lines in enumerate(pages):
        for line in lines:
            if _title_like(line[0]):
                for side in (1, 2):                                   # set from its left edge, or centred
                    slot = next((s for s in found if s[0] == side and _at(line, s, sizes=sizes)), (side, line[side], line[3], line[4]))
                    found[slot].setdefault(n, line[0].upper())
    good = [(len(on), len(set(on.values())), slot[3], slot) for slot, on in found.items() if len(on) >= max(2, min(6, math.ceil(0.3 * len(pages)))) and len(set(on.values())) >= max(2, math.ceil(0.3 * len(on)))
            and sum(bool(_NAMES_A_DRAWING_RE.search(_tidy(t))) for t in on.values()) >= 2]
    return max(good)[3] if good else None


def _read_there(lines: Sequence[Line], slot: tuple[int, float, float, float], sizes: float = 0.06) -> str:
    """The words printed at the title's place, with any line they run on to."""
    side, across, _y, size = slot
    column = sorted((l for l in lines if not re.match(r"[A-Za-z ]{3,16}:", l[0]) and abs(l[side] - across) <= 0.006 and abs(l[4] / size - 1.0) <= sizes), key=lambda l: l[3])
    start = next((i for i, l in enumerate(column) if _at(l, slot, down=0.012, sizes=sizes)), None)
    if start is None:
        return ""
    if sizes > 0.06 and _NAMES_A_DRAWING_RE.search(_tidy(column[start][0])):          # a picture's sizes are too rough to tell its neighbours from it
        return column[start][0]
    first = last = start
    step = 2.4 * size                                                 # lines of one title are set close together
    while first and column[first][3] - column[first - 1][3] <= step:
        first -= 1
    while last + 1 < len(column) and column[last + 1][3] - column[last][3] <= step:
        last += 1
    if last - first >= 4:
        return column[start][0]
    foot = column[last]                                               # a title that began after its label runs on from the margin
    under = [l for l in lines if l not in column and abs(l[4] / size - 1.0) <= sizes and 0.0 < l[3] - foot[3] <= step and abs(l[2] - foot[2]) <= 0.08]
    return " ".join(l[0] for l in (*column[first:last + 1], *(under if len(under) == 1 else ())))


def _tidy(title: str) -> str:
    before = None
    while title != before:
        before, title = title, _TAIL_RE.sub("", title).strip(" -–,&")
    half = title.split()[:len(title.split()) // 2]
    if half and title.split() == half * 2:                            # printed twice, one over the other
        title = " ".join(half)
    return title


MOST_PICTURES_READ, _PICTURE_SIZES = 30, 0.25
_A_DRAWING_BYTES = 20000          # a page with less than this drawn on it is blank or a few lines


def _pictured(page: Any, read: Any, part: tuple[float, float, float, float]) -> list[Line]:
    """The lettering in one part of a sheet, read from a picture of it."""
    import numpy as np

    wide, high = float(page.rect.width), float(page.rect.height)
    clip = fitz.Rect(part[0] * wide, part[1] * high, part[2] * wide, part[3] * high) & page.rect
    pix = page.get_pixmap(clip=clip, dpi=max(72, min(200, int(125 * 1191 / max(wide, high)))), alpha=False, colorspace=fitz.csRGB)
    got = read(np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, 3))
    out: list[Line] = []
    if getattr(got, "boxes", None) is None:
        return out
    per = pix.w / clip.width
    for quad, text, score in zip(got.boxes, got.txts or (), got.scores or ()):
        if float(score) >= 0.8:
            xs, ys = [float(q[0]) / per + clip.x0 for q in quad], [float(q[1]) / per + clip.y0 for q in quad]
            words = re.sub(r"\s*\b[A-Za-z ]{3,16}:$", "", " ".join(str(text).split()))
            if not words:
                continue
            out.append((words, min(xs) / wide, sum(xs) / 4.0 / wide, sum(ys) / 4.0 / high, (max(ys) - min(ys)) / math.hypot(wide, high)))
    return out


def _pictured_titles(doc: Any, silent: Sequence[int]) -> dict[int, str]:
    """Titles of sheets whose lettering is a scan or drawn as lines. The place is learnt from three, and only that patch is read on the rest."""
    from pb_residential_candidate_review import _height_ocr_engine

    read = _height_ocr_engine() if len(silent) >= 2 else None
    if read is None:
        return {}
    for strip in ((0.0, 0.8, 1.0, 1.0), (0.78, 0.0, 1.0, 0.8)):
        tried = {n: _pictured(doc[n], read, strip) for n in silent[:3]}
        slot = _title_place(list(tried.values()), _PICTURE_SIZES)
        if slot:
            side, across, y, _size = slot
            patch = (across - (0.1 if side == 1 else 0.23), y - 0.07, across + (0.36 if side == 1 else 0.23), y + 0.07)          # any closer and the reader breaks a line into words
            for n in silent[3:]:
                tried[n] = _pictured(doc[n], read, patch)
            return {n: _read_there(lines, slot, 0.4) for n, lines in tried.items()}
    return _sideways_titles(doc, silent, read)


def _sideways_titles(doc: Any, silent: Sequence[int], read: Any) -> dict[int, str]:
    """Titles running up the right-hand edge: one column on the sheets, each with its own words."""
    found: dict[int, list[Line]] = {}
    for n in silent:
        if len(found) == 0 and n in silent[3:]:                       # nothing runs up the edge of the first three
            return {}
        up = [l for l in _pictured(doc[n], read, (0.93, 0.3, 1.0, 1.0)) if l[4] >= 0.03 and _title_like(l[0])]          # as tall as this, it is a line on its side
        if up:
            found[n] = up
    best: dict[int, str] = {}
    for l in [l for up in found.values() for l in up]:
        here = {n: next((q[0] for q in up if abs(q[2] - l[2]) <= 0.006), "") for n, up in found.items()}
        here = {n: t for n, t in here.items() if t}
        if len(here) > len(best) and len(set(here.values())) >= 2:
            best = here
    return best if len(best) >= max(2, math.ceil(0.5 * len(silent))) else {}


_A_LABEL_OVER_IT_RE = re.compile(r"^(?:DRAWING|SHEET|DWG\.?)(?:\s+(?:TITLE|NAME|CONTENTS?))?\s*:?\s+(?!(?:LIST|INDEX|REGISTER|SCHEDULE|NOTES?|TITLE|NAME)\b)(?=\D)", re.IGNORECASE)


def _captions(lines: Sequence[Line]) -> tuple[str, float]:
    """The names set large under the drawings of a sheet, and how large."""
    heads = [l for l in lines if _title_like(l[0])]
    top = max((l[4] for l in heads), default=0.0)
    names = list(dict.fromkeys(_tidy(l[0]) for l in heads if l[4] >= 0.95 * top and _NAMES_A_DRAWING_RE.search(_tidy(l[0]))))
    body = sorted(l[4] for l in lines)
    return (" / ".join(names), top) if names and len(names) <= 6 and top >= 1.3 * body[len(body) // 2] else ("", 0.0)


_SAYS_NOTHING_RE = re.compile(r"PLAN|SECTION|DETAIL|ELEVATION|VIEW|SCHEDULE|SITE|LEGEND|NOTES?|DRAWING", re.IGNORECASE)


def _strip_name(text: str) -> str:
    """A name from the title strip, when it reads as a sheet's name and not as a note or a bare word like "Plan"."""
    text = _tidy(_LABEL_RE.sub("", _joined(str(text or ""))))
    words = text.split()
    if not 1 <= len(words) <= 9 or len(text) > 60 or _SENTENCE_RE.search(text) or "(" in text or len(words) == 1 and _SAYS_NOTHING_RE.fullmatch(text):
        return ""
    return text if kinds_of(text) or len(words) <= 5 and text[:1].isupper() else ""


def register_page_titles(doc: Any, read_already: Mapping[int, Optional[str]] | None = None, *, pictures: bool = False) -> list[dict[str, Any]]:
    """One record for each page: its title, what sort of drawing that is, and how it was read.

    ``pictures`` also reads the title block of a scan, or of a sheet whose lettering is drawn as lines, which takes seconds a sheet."""
    from pb_sheet_names import names_in_the_strip

    alone: set[int] = set()
    strip = {n: _strip_name(t) for n, t in names_in_the_strip([p for p in doc], alone).items()}
    pages = [_lines(p) for p in doc]
    slot = _title_place(pages)
    silent = []
    if pictures:
        for n, lines in enumerate(pages):
            words = sum(len(l[0].split()) for l in lines)
            if (read_already or {}).get(n) or words >= 100 or words >= 25 and (strip.get(n) or slot and _read_there(lines, slot) or _captions(lines)[0]):
                continue
            if doc[n].get_images() or len(doc[n].read_contents()) >= _A_DRAWING_BYTES:
                silent.append(n)
    pictured = _pictured_titles(doc, silent[:MOST_PICTURES_READ]) if silent else {}
    out = []
    for n, lines in enumerate(pages):
        title, basis = _A_LABEL_OVER_IT_RE.sub("", _tidy(_read_there(lines, slot))) if slot else "", "title_block"
        drawn, size = _captions(lines)
        beside, known = strip.get(n) or "", _tidy(str((read_already or {}).get(n) or ""))
        if beside and n in alone:                                     # only this sheet says it, so what is drawn there can say otherwise
            its = max((l[4] for l in lines if beside.upper().startswith(_tidy(l[0]).upper()) and _tidy(l[0])), default=0.0)
            said = set(kinds_of(known)) or set(kinds_of(drawn)) if known or drawn and size >= its else set()
            if said and not said & set(kinds_of(beside)):
                beside = ""
        if beside.upper() != title.upper() and (not title or kinds_of(beside) and not kinds_of(title) or beside.upper().startswith(title.upper())) and beside:
            title, basis = beside, "title_strip"                      # the same name read further, or the only name there
        if not title and pictured.get(n):
            title, basis = _tidy(pictured[n]), "title_block_picture"
        if not re.search(r"[A-Z]{3}", title, re.IGNORECASE):
            title, basis = known, "title_read_on_the_page"
        if not title:
            title, basis = drawn, "drawing_captions"
        kinds = kinds_of(title)
        if basis == "drawing_captions" and len(kinds) >= 4:           # a list of the set's drawings
            kinds = ["register"]
        out.append({"page_index": n, "title": title or None, "kinds": kinds, "basis": basis if title else "no_title_found"})
    return out


__all__ = ["kinds_of", "register_page_titles"]
