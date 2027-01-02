"""Residential heights, opening heads/sills, raked/pitched and feature ceilings (AG14-AG17).

Extracts authenticated floor levels, plate heights, ceiling heights, joinery
head heights, sill heights, roof/ceiling pitches and ceiling features directly
from registered residential elevations, sections, roof plans and floor plans.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

from collections import Counter
from dataclasses import dataclass
import math
import re
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

import fitz
import numpy as np

from pb_gpt1_documented_raked_ceiling_shadow import (
    DocumentedSourceCeilingPitch,
    measure_figured_raked_ceiling_shadow,
)
from pb_gpt1_figured_chain_metric_shadow import FiguredPolygonMetricShadow
from pb_migration_contracts import EvidenceResolutionStatus
from pb_parallel_ocr_reads import ParallelReader
from pb_residential_opening_rules import measure_opening_with_jamb_rule
from pb_shared_native_vector_inventory import page_text
from pb_page_lettering import page_lettering
from pb_imperial_sheets import usual_scales

RESIDENTIAL_HEIGHTS_CEILINGS_SCHEMA_VERSION = "1.0.0"

_DATUM_VALUE_RE = re.compile(
    r"\b(FSL|FFL|FCL|CL|TP|JL)\s*[:=]?\s*(\d{4,6})\b",
    re.IGNORECASE,
)
_DIRECT_JOINERY_HEAD_RE = re.compile(
    r"(?<!SGD\s)\b(?:JOINERY|DOOR|WINDOW)\s+(?:(?:HEAD\s+)?HEIGHTS?\s+(?:TO\s+BE\s+|[:=]\s*)?)?(\d{4})\s*(?:MM|AFL)?\b",
    re.IGNORECASE,
)
_DIRECT_CEILING_HEIGHT_RE = re.compile(
    r"\b(\d{4})\s*(?:MM)?\s*(?:HIGH\s+)?(?:CEILING|PLATE)\s*HEIGHT"
    r"|\b(?:CEILING|PLATE)\s*HEIGHT\s*(?:TO\s+BE\s+|[:=]\s*)?(\d{4})\b"
    r"|\bCEILING\s*@\s*(\d{4})\s*(?:MM)?\b"
    r"|\bCEILING\s+(\d{4})\s*MM\s+HIGH\b",
    re.IGNORECASE,
)
_DIRECT_FRAME_PLATE_RE = re.compile(
    r"\bFRAME\s+(?:HEIGHT\s*[:=]?\s*)?(\d{4})\s*(?:MM)?\b",
    re.IGNORECASE,
)
_RL_STOREY_LEVEL_RE = re.compile(
    r"\b(GROUND\s+(?:FLOOR|LEVEL)|LEVEL\s+\d+)\s+RL\s*[:=]?\s*(\d{1,3}\.\d{2,3})\b",
    re.IGNORECASE,
)
_DOOR_LEAF_HEIGHT_RE = re.compile(
    r"\bDOOR\s+LEAF\s+(\d{4})\b",
    re.IGNORECASE,
)
_EXPLICIT_SILL_RE = re.compile(
    r"\b(\d{3,4})\s*(?:MM)?\s*SILL\s*HEIGHT|\bSILL\s*HEIGHTS?\s*(?:TO\s+BE\s+|[:=]\s*)?(\d{3,4})\b",
    re.IGNORECASE,
)
_PITCH_DEG_RE = re.compile(
    r"(?:@\s*)?(\d{1,2}(?:\.\d{1,2})?)\s*(?:°|º|DEG(?:REES?)?)(?:\s*PITCH)?",
    re.IGNORECASE,
)
_FEATURE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("bulkhead", re.compile(r"\b(?:PLASTER\s+)?BULKHEAD(?:\s+OVER)?\b", re.IGNORECASE)),
    ("dropped_ceiling", re.compile(r"\b(?:DROPPED|LOWERED|STEPPED)\s+CEILING\b", re.IGNORECASE)),
    ("recessed_ceiling", re.compile(r"\b(?:RECESSED|COFFERED)\s+CEILING\b", re.IGNORECASE)),
    ("skylight", re.compile(r"\bSKYLIGHT(?:\s+(?:OVER|SHAFT))?\b", re.IGNORECASE)),
    ("raked_ceiling_zone", re.compile(r"\[?\b(?:RAK|SLOP)(?:ED|ING)\s+CEILING\b\]?", re.IGNORECASE)),
    ("flat_ceiling_zone", re.compile(r"\[?\bFLAT\s+CEILING\b\]?", re.IGNORECASE)),
    ("squareset_ceiling", re.compile(r"\bSQUARE[\s-]?SET\s+CEILING\b", re.IGNORECASE)),
)


@dataclass(frozen=True)
class FloorAndCeilingHeights:
    status: str
    floor_level_mm: Optional[float]
    floor_level_tag: Optional[str]
    ceiling_level_mm: Optional[float]
    plate_level_mm: Optional[float]
    joinery_level_mm: Optional[float]
    plate_height_mm: Optional[float]
    ceiling_height_mm: Optional[float]
    joinery_head_height_mm: Optional[float]
    ceiling_height_basis: str
    evidence_pages: tuple[int, ...]
    evidence_notes: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "floor_level_mm": self.floor_level_mm,
            "floor_level_tag": self.floor_level_tag,
            "ceiling_level_mm": self.ceiling_level_mm,
            "plate_level_mm": self.plate_level_mm,
            "joinery_level_mm": self.joinery_level_mm,
            "plate_height_mm": self.plate_height_mm,
            "ceiling_height_mm": self.ceiling_height_mm,
            "joinery_head_height_mm": self.joinery_head_height_mm,
            "ceiling_height_basis": self.ceiling_height_basis,
            "evidence_pages": list(self.evidence_pages),
            "evidence_notes": list(self.evidence_notes),
        }


_VERTICAL_HEIGHT_NUM_RE = re.compile(r"^([2-4]),?(\d{3})$")


def _extract_vertical_datum_span_heights(words: Sequence[tuple[Any, ...]]) -> tuple[list[int], list[int]]:
    """Recover ceiling (FCL/CL) and plate (TP) heights from vertical elevation/section dimension bars.

    On architectural elevations and sections where FFL/FSL sits below FCL/TP
    without inline RL numbers, a vertical dimension figure (2,000..4,500 mm)
    positioned vertically between the floor datum tag and upper datum tag and
    horizontally aligned with FCL or TP authenticates that vertical span.
    """
    floor_tags: list[tuple[float, float]] = []
    upper_tags: list[tuple[str, float, float]] = []
    height_nums: list[tuple[int, float, float]] = []

    for w in words:
        if len(w) < 5:
            continue
        tok = str(w[4]).strip().upper()
        cx = (float(w[0]) + float(w[2])) / 2.0
        cy = (float(w[1]) + float(w[3])) / 2.0
        if tok in ("FFL", "FSL"):
            floor_tags.append((cx, cy))
        elif tok in ("FCL", "CL", "TP"):
            upper_tags.append((tok, cx, cy))
        else:
            m = _VERTICAL_HEIGHT_NUM_RE.fullmatch(tok)
            if m:
                val = int(m.group(1) + m.group(2))
                if 2300 <= val <= 4500:
                    height_nums.append((val, cx, cy))

    if not floor_tags or not upper_tags or not height_nums:
        return [], []

    ceilings: list[int] = []
    plates: list[int] = []
    for fx, fy in floor_tags:
        # Pair with upper datum tags directly above this floor datum tag on the same elevation view
        paired_uppers = [
            (tag, ux, uy)
            for tag, ux, uy in upper_tags
            if abs(ux - fx) <= 45.0 and 25.0 <= (fy - uy) <= 300.0
        ]
        if not paired_uppers:
            continue
        # Collect all candidate vertical height figures in this elevation's datum column
        min_uy = min(uy for _, _, uy in paired_uppers)
        view_nums = [
            (val, nx, ny)
            for val, nx, ny in height_nums
            if (min_uy - 5.0) <= ny <= (fy + 5.0)
            and any(abs(nx - ux) <= 25.0 for _, ux, _ in paired_uppers)
        ]
        if not view_nums:
            continue
        # 1-to-1 left-to-right monotonic assignment when multiple upper tags (e.g. TP & FCL)
        # sit side by side with their own vertical dimension bars.
        uppers_sorted = sorted(paired_uppers, key=lambda u: u[1])
        nums_sorted = sorted(view_nums, key=lambda n: n[1])
        if len(uppers_sorted) == len(nums_sorted):
            for (tag, _ux, _uy), (val, _nx, _ny) in zip(uppers_sorted, nums_sorted):
                if tag in ("FCL", "CL"):
                    ceilings.append(val)
                elif tag == "TP":
                    plates.append(val)
        else:
            for tag, ux, uy in uppers_sorted:
                cands = sorted((abs(nx - ux), val) for val, nx, ny in nums_sorted if abs(nx - ux) <= 20.0)
                if not cands:
                    continue
                if tag in ("FCL", "CL"):
                    ceilings.append(cands[0][1])
                elif tag == "TP":
                    plates.append(cands[0][1])
    return ceilings, plates



_OCR_HEIGHT_NUM_RE = re.compile(r"^([2-4]),?(\d{3})$")
_OCR_PLATE_LABEL_RE = re.compile(r"\bPLATES?\b", re.IGNORECASE)
OUTLINED_PAGE_MAX_NATIVE_WORDS = 20

_FLOOR_LABEL_RE = re.compile(r"^(?:([GLUF])?F[FS]?L|([GLUF])FSL|([GFLU1])\.?F\.? LEVEL)(?:\s+(\d{2,3}\.\d{2,3}|\d{4,6}))?$", re.IGNORECASE)
_CEILING_LABEL_RE = re.compile(r"^(?:F?CL|CFL|[GFLU1]\.?F\.?C\.? LEVEL)(?:\s+[\d.]+)?$", re.IGNORECASE)
_PLATE_LABEL_RE = re.compile(r"^[LU]?TP(?:\s+[\d.]+)?$", re.IGNORECASE)
# the same levels with their names written out: "U1 GROUND FLOOR FFL", "UPPER FL", "FLOOR"; and "U CL", "CEILING"
_FLOOR_NAMED_RE = re.compile(r"^(?:U(?:NIT\s*)?\d{1,2}\s+)?(?:(GROUND|LOWER|UPPER|FIRST)\s+)?(?:FLOOR(?:\s+(?:PLAN|LEVEL|F[FS]?L))?|F[FS]?L)(?:\s+\d[\d.]*)?$", re.IGNORECASE)
_CEILING_NAMED_RE = re.compile(r"^(?:U(?:NIT\s*)?\d{1,2}\s+)?(?:[UL]|GROUND|LOWER|UPPER|FIRST)?(?:\s*(?:FLOOR\s+)?)(?:CEILING(?:\s+LEVEL)?|CL)(?:\s+\d[\d.]*)?$", re.IGNORECASE)
_PITCHING_HEIGHT_RE = re.compile(r"\bPITCHING\s+HEIGHT(?:\(S\)|S)?\s*[:=]?\s*(\d,?\d{3})\s*(?:MM)?\b", re.IGNORECASE)
_JOINERY_LABEL_RE = re.compile(r"^[LU]?JL(?:\s+[\d.]+)?$", re.IGNORECASE)
_PLAN_OF_STOREY_RE = re.compile(r"\bFLOOR\s+PLAN\s*[-\u2013:]?\s*(GROUND|LOWER|UPPER|FIRST|LEVEL\s+[12])\b", re.IGNORECASE)
_STOREY_PLAN_RE = re.compile(r"\b(GROUND|LOWER|UPPER|FIRST)\s+FLOOR\s+PLAN\b", re.IGNORECASE)


# "U1 - Ground floor FFL 43.20", "FFL +20,900 mm", "Ceiling RL: 29.400", "RL 188.630 - TOP OF WALL": a level named beside its value.
_LEVEL_VALUE_RE = re.compile(r"[+]?(\d{1,3}\.\d{2,3}|\d{1,3},\d{3}|\d{4,6})(?:\s*(?:MM|M|AHD))?(?![\d.,])")
_FLOOR_LEVEL_NAME_RE = re.compile(r"\b(?:FFL|FSL|FL|FLOOR LEVEL|FINISHED FLOOR)\b|\b(?:GROUND|FIRST|SECOND|THIRD|UPPER|LOWER) FLOOR$")
_CEILING_LEVEL_NAME_RE = re.compile(r"\b(?:FCL|CFL|CL|CEILING(?: (?:LEVEL|HEIGHT|LINE|RL))?)$")
_LEVEL_ONLY_RE = re.compile(r"[+]?\d{1,3}\.\d{2,3}")
_PLATE_LEVEL_NAME_RE = re.compile(r"\b(?:TOP OF (?:WALL|PLATE)|TOP PLATE|TP|PLATE LEVEL)$")
_STOREY_NAMES = (("G", r"\bGROUND\b|^GF\b|^G\b"), ("F", r"\bFIRST\b|^FF\b|^F\b"), ("U", r"\bUPPER\b|^UF\b|^U\b"), ("L", r"\bLOWER\b|^LF\b|^L\b"))
_USUAL_SCALES = (20, 25, 50, 75, 100, 125, 150, 200)


def _named_level(text: str) -> Optional[tuple[str, str, Optional[float]]]:
    """("floor", "ceiling" or "plate"; the storey's letter; its level in mm when printed) for a line naming one level."""
    plain = " ".join(re.sub(r"[-\u2010-\u2015\u2212:()@=]", " ", text.upper()).split())
    value = None
    found = list(_LEVEL_VALUE_RE.finditer(plain))
    if len(found) == 1:
        raw = found[0].group(1)
        value = float(raw) * 1000.0 if "." in raw else float(raw.replace(",", ""))
        plain = " ".join((plain[:found[0].start()] + " " + plain[found[0].end():]).split())
    elif found:
        return None
    plain = re.sub(r"^(?:RL\b|(?:UNIT|TH|LOT) ?\w{1,2}\b|[UD]\d{1,2}\b|EX\b\.?|EXISTING\b|PROPOSED\b)\s*|\s*\b(?:RL|AHD)$", "", plain).strip(" .")
    if joined := re.fullmatch(r"([LUGF])F(FL|CL)", plain):          # "LFCL": the lower floor's ceiling level
        plain = {"L": "LOWER", "U": "UPPER", "G": "GROUND", "F": "FIRST"}[joined[1]] + " " + ("FFL" if joined[2] == "FL" else "FCL")
    plain = re.sub(r"^(?:RL\b|EX\b\.?|EXISTING\b|PROPOSED\b)\s*", "", plain)
    if not plain or len(plain) > 34:
        return None
    kind = ("ceiling" if _CEILING_LEVEL_NAME_RE.search(plain) else "plate" if _PLATE_LEVEL_NAME_RE.search(plain)
            else "floor" if _FLOOR_LEVEL_NAME_RE.search(plain) else None)
    if kind is None or re.search(r"\b(?:GARAGE|DECK|PORCH|CARPORT|PATIO|ABOVE|BELOW|FROM|TO|MINIMUM|MIN|SLAB|PAD|RAISED|DROP|DROPPED|RAKED)\b", plain):
        return None
    return kind, next((letter for letter, pattern in _STOREY_NAMES if re.search(pattern, plain)), ""), value


ANY_PAGE = -1        # the key of a height meant for every page whose plans print none
_ENTERED_WALL_HEIGHTS: ContextVar[Mapping[int, float]] = ContextVar("entered_wall_heights", default={})


@contextmanager
def wall_heights_entered(by_page: Optional[Mapping[int, float]]):
    """Wall heights typed in by the estimator, by PDF page index, used only where the plans print none."""
    clean = {int(k): float(v) for k, v in (by_page or {}).items() if 2000.0 <= float(v) <= 6000.0}
    token = _ENTERED_WALL_HEIGHTS.set(clean)
    try:
        yield clean
    finally:
        _ENTERED_WALL_HEIGHTS.reset(token)


def entered_wall_height(page_index: int) -> Optional[float]:
    typed = _ENTERED_WALL_HEIGHTS.get()
    return typed.get(int(page_index), typed.get(ANY_PAGE))


# What the estimator is asked for when the plans print no height, in the words used on screen.
OPENING_HEIGHT_KINDS = {"window": "windows", "door": "doors", "garage_door": "garage doors", "open_passage": "openings without a door"}
_ENTERED_OPENING_HEIGHTS: ContextVar[Mapping[str, float]] = ContextVar("entered_opening_heights", default={})


def opening_height_kind(category: Any) -> str:
    text = str(category or "").lower()
    return "garage_door" if "garage" in text else "open_passage" if "passage" in text else "window" if "window" in text or "glaz" in text else "door"


STANDARD_DOOR_HEIGHT_MM = 2040.0
TALL_DOOR_HEIGHT_MM = 2340.0
TALL_CEILING_MM = 3000.0
STANDARD_DOOR_SOURCE = "standard_door_height_for_the_ceiling"
STANDARD_GARAGE_DOOR_HEIGHT_MM = 2400.0
STANDARD_GARAGE_DOOR_SOURCE = "standard_garage_door_height"
STANDARD_WINDOW_HEIGHT_MM = 1500.0       # the usual size nearest to windows whose height was read: their glass comes out 7% over
STANDARD_WINDOW_SOURCE = "standard_window_height"


def opening_height_is_assumed(opening: Mapping[str, Any]) -> bool:
    evidence = opening.get("height_evidence") or {}
    return evidence.get("height_source") in (STANDARD_DOOR_SOURCE, STANDARD_GARAGE_DOOR_SOURCE, STANDARD_WINDOW_SOURCE)


def window_height_is_assumed(opening: Mapping[str, Any]) -> bool:
    """A window the plans give no height, taken at the standard one. Windows differ far more than doors, so what rests on it is an estimate."""
    return (opening.get("height_evidence") or {}).get("height_source") == STANDARD_WINDOW_SOURCE


def standard_door_height_mm(ceiling_mm: Any) -> Optional[float]:
    """The owner's rule for a door the plans give no height: 2,040 mm under a ceiling lower than 3,000 mm, else 2,340 mm."""
    try:
        ceiling = float(ceiling_mm)
    except (TypeError, ValueError):
        return None
    if not 2000.0 <= ceiling <= 9000.0:
        return None
    return TALL_DOOR_HEIGHT_MM if ceiling >= TALL_CEILING_MM else STANDARD_DOOR_HEIGHT_MM


@contextmanager
def opening_heights_entered(by_kind: Optional[Mapping[str, float]]):
    """One height for each kind of opening, typed in by the estimator, used only for openings the plans give no height."""
    clean = {k: float(v) for k, v in (by_kind or {}).items() if k in OPENING_HEIGHT_KINDS and 300.0 <= float(v) <= 6000.0}
    token = _ENTERED_OPENING_HEIGHTS.set(clean)
    try:
        yield clean
    finally:
        _ENTERED_OPENING_HEIGHTS.reset(token)


def entered_opening_heights() -> Mapping[str, float]:
    return _ENTERED_OPENING_HEIGHTS.get()


_HEIGHT_ON_PLAN_RE = re.compile(r"(?<![A-Z0-9/.])(?:CH|C\.H\.?|FCL|CL)\s*[-:=\u2013]?\s*(\d,?\d{3})(?:\s*MM)?(?![\d.])", re.IGNORECASE)


def ceiling_height_printed_on_the_plan(page: Any) -> Optional[int]:
    """The ceiling height printed in the rooms of this plan ("CH 2400"), when every room that has one has the same."""
    found = {int(m.group(1).replace(",", "")) for m in _HEIGHT_ON_PLAN_RE.finditer(" ".join((page_text(page, "text") or "").split()))}
    found = {h for h in found if 2100 <= h <= 4500}
    return found.pop() if len(found) == 1 else None


def read_named_level_heights(page: Any) -> list[dict[str, Any]]:
    """Floor-to-ceiling heights from named levels: by the two printed levels, or by the size drawn between two bare names.

    The floor and the ceiling stand in one column, and their distance on paper must be the height at a usual drawing scale, or
    be figured beside them: a level of another storey, another unit or another drawing does not fit.
    """
    matrix = page.rotation_matrix
    levels: dict[str, list[tuple[float, float, str, Optional[float]]]] = {"floor": [], "ceiling": [], "plate": []}
    sizes: list[tuple[float, float, int]] = []
    lines = []
    for block in page_lettering(page).get("blocks", ()):
        for line in block.get("lines", ()):
            text = " ".join("".join(s["text"] for s in line["spans"]).split())
            lines.append((text, fitz.Rect(line["bbox"]) * matrix))
    values = [(r, float(t.lstrip("+")) * 1000.0) for t, r in lines if _LEVEL_ONLY_RE.fullmatch(t)]
    for block in page_lettering(page).get("blocks", ()):
        for line in block.get("lines", ()):
            text = " ".join("".join(s["text"] for s in line["spans"]).split())
            if not 2 <= len(text) <= 48:
                continue
            r = fitz.Rect(line["bbox"]) * matrix
            at = ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
            if _VERTICAL_HEIGHT_NUM_RE.fullmatch(text):
                value = int(text.replace(",", ""))
                if r.height > r.width and 2100 <= value <= 4500:
                    sizes.append((*at, value))
                continue
            named = _named_level(text)
            if named:
                value = named[2]
                if value is None:                          # its level printed on the next line down, under the name
                    under = [v for q, v in values if 0 <= q.y0 - r.y0 <= 1.6 * r.height and abs((q.x0 + q.x1) / 2 - at[0]) <= max(r.width, q.width)]
                    value = under[0] if len(under) == 1 else None
                levels[named[0]].append((*at, named[1], value))

    def fits(height: float, paper: float, give: float) -> bool:
        ratio = height / (paper * 25.4 / 72.0)
        return min(abs(ratio / n - 1.0) for n in usual_scales(_USUAL_SCALES)) <= give

    found = []
    for kind in ("ceiling", "plate"):
        for tx, ty, _storey, top in levels[kind]:
            below = [f for f in levels["floor"] if abs(f[0] - tx) <= 90.0 and 20.0 <= f[1] - ty <= 260.0]
            for fx, fy, storey, level in sorted(below, key=lambda f: f[1])[:2]:
                beside = {v for sx, sy, v in sizes if abs(sx - fx) <= 120.0 and abs((fy + ty) / 2 - sy) <= 0.15 * (fy - ty)}
                if top is not None and level is not None:
                    height = top - level
                    # the very same height drawn between them, however far across the drawing its dimension line stands
                    across = any(abs(v - height) <= 1.0 and abs((fy + ty) / 2 - sy) <= 0.15 * (fy - ty) for _sx, sy, v in sizes)
                    if 2100 <= height <= 4500 and (int(round(height)) in beside or across or fits(height, fy - ty, 0.03)):
                        found.append({"value_mm": int(round(height)), "kind": kind, "storey": storey, "level": str(level)})
                        break
                elif top is None and level is None:
                    # a bare name stands beside its line, not on it, so the paper distance is only roughly the height
                    own = {v for v in beside if fits(v, fy - ty, 0.2)}
                    if len(own) == 1:
                        found.append({"value_mm": own.pop(), "kind": kind, "storey": storey, "level": None})
                        break
    return found


def read_labelled_height_spans(page: Any) -> list[dict[str, Any]]:
    """Vertical sizes drawn between a floor-level label and the ceiling or plate label above it.

    The figure stands half way between the two labels' lines and beside them, so the pairing comes from where things
    are drawn. The floor label's own letter (GFL, LFL) and level say which storey the height belongs to.
    """
    matrix = page.rotation_matrix
    floors, tops, sizes = [], [], []
    for block in page_lettering(page).get("blocks", ()):
        for line in block.get("lines", ()):
            text = " ".join("".join(s["text"] for s in line["spans"]).split())
            if not text or len(text) > 22:
                continue
            r = fitz.Rect(line["bbox"]) * matrix
            at = ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
            floor = _FLOOR_LABEL_RE.match(text)
            if floor:
                floors.append((*at, (floor.group(1) or floor.group(2) or floor.group(3) or "").upper(), floor.group(4)))
            elif named := _FLOOR_NAMED_RE.match(text):
                floors.append((*at, (named.group(1) or "")[:1].upper(), None))
            elif _CEILING_LABEL_RE.match(text) or _CEILING_NAMED_RE.match(text):
                tops.append((*at, "ceiling"))
            elif _PLATE_LABEL_RE.match(text):
                tops.append((*at, "plate"))
            elif _JOINERY_LABEL_RE.match(text):
                tops.append((*at, "joinery"))
            elif _VERTICAL_HEIGHT_NUM_RE.fullmatch(text) and r.height > r.width:
                value = int(text.replace(",", ""))
                if 2300 <= value <= 4500:
                    sizes.append((*at, value))
    found = []
    for sx, sy, value in sizes:
        near = []
        for fx, fy, storey, level in floors:
            if abs(fx - sx) > 90.0 or fy <= sy:
                continue
            for tx, ty, kind in tops:
                if abs(tx - sx) > 90.0 or abs(tx - fx) > 45.0 or ty >= sy or fy - ty < 20.0:
                    continue
                off = abs((fy + ty) / 2 - sy) / (fy - ty)
                if off <= 0.15:
                    # a plate and a joinery line can stand 10 pt apart: the right one makes the drawing a usual scale
                    ratio = value / ((fy - ty) * 25.4 / 72.0)
                    near.append((round(min(abs(ratio / n - 1.0) for n in (20, 25, 50, 75, 100, 125, 150, 200)), 2), fy - ty, off, storey, level, kind))
        if near:
            _misfit, _span, _off, storey, level, kind = min(near, key=lambda n: n[:3])
            found.append({"value_mm": value, "kind": kind, "storey": storey, "level": level})
    return found


_SCALE_PRINTED_RE = re.compile(r"(?<![\d:])1\s*:\s*(\d{2,3})(?![\d:])")
_FLOOR_STRUCTURE_MM = (150.0, 450.0)
_LINE_REACH_PT = 14.0


def read_heights_drawn_to_scale(page: Any) -> list[dict[str, Any]]:
    """Ceiling heights on sections and elevations that print no height beside the names of their levels.

    Two ways, both taken from what is drawn: a floor and a ceiling named on their own level lines, measured at the sheet's one
    printed scale; or a size standing on a floor's level line whose top stops a floor's thickness short of the next floor level.
    """
    matrix = page.rotation_matrix
    floors, tops, sizes = [], [], []
    for block in page_lettering(page).get("blocks", ()):
        for line in block.get("lines", ()):
            text = " ".join("".join(s["text"] for s in line["spans"]).split())
            if not 2 <= len(text) <= 48:
                continue
            r = fitz.Rect(line["bbox"]) * matrix
            if _VERTICAL_HEIGHT_NUM_RE.fullmatch(text):
                value = int(text.replace(",", ""))
                if r.height > r.width and 2100 <= value <= 3600:
                    sizes.append((r, value))
                continue
            named = _named_level(text)
            if named and named[0] == "floor":
                floors.append((r, named[1], named[2]))
            elif named and named[0] == "ceiling":
                tops.append((r, named[1], named[2]))
    found: list[dict[str, Any]] = []
    levelled = [f for f in floors if f[2] is not None]
    for low in levelled:
        above = [(low[0].y1 - f[0].y1, f[2] - low[2]) for f in levelled if abs(f[0].x0 - low[0].x0) <= 45.0 and 2300.0 <= f[2] - low[2] <= 4200.0
                 and f[0].y1 < low[0].y1]
        for paper, rise in above[:1] if len({round(a[1]) for a in above}) == 1 else ():
            pt_per_mm = paper / rise
            if min(abs(rise / (paper * 25.4 / 72.0) / n - 1.0) for n in usual_scales(_USUAL_SCALES)) > 0.03:
                continue
            for r, value in sizes:
                foot = (r.y0 + r.y1) / 2 + value * pt_per_mm / 2
                if (abs(r.x0 - low[0].x0) <= 120.0 and low[0].y0 <= foot <= low[0].y1 + low[0].height
                        and _FLOOR_STRUCTURE_MM[0] <= rise - value <= _FLOOR_STRUCTURE_MM[1]):
                    found.append({"value_mm": value, "kind": "ceiling", "storey": low[1], "level": str(low[2])})
    scales = {int(m.group(1)) for m in _SCALE_PRINTED_RE.finditer(page_text(page, "text") or "")} & set(usual_scales(_USUAL_SCALES))
    bare = [(t, min((f for f in floors if f[2] is None and abs(f[0].x0 - t[0].x0) <= 30.0 and 20.0 <= f[0].y1 - t[0].y1 <= 260.0),
                    key=lambda f: f[0].y1, default=None)) for t in tops if t[2] is None]
    bare = [(t, f) for t, f in bare if f is not None]
    if not bare or len(scales) != 1:
        return found
    mm_per_pt = 25.4 / 72.0 * scales.pop()
    lines = []
    for drawing in page.get_drawings():
        for item in drawing["items"]:
            if item[0] == "l":
                a, b = item[1] * matrix, item[2] * matrix
                if abs(a.y - b.y) <= 0.2 and abs(a.x - b.x) >= 1.0:
                    lines.append((a.y, min(a.x, b.x), max(a.x, b.x)))

    def offsets(r: Any) -> list[float]:
        return [y - r.y1 for y, x0, x1 in lines if r.y0 - _LINE_REACH_PT <= y <= r.y1 + _LINE_REACH_PT and x0 <= r.x1 + 60.0 and x1 >= r.x0 - 60.0]

    for t, f in bare:
        # both names must stand the same way on a line of their own, or the paper between the names is not the height
        here, there = offsets(t[0]), offsets(f[0])
        height = (f[0].y1 - t[0].y1) * mm_per_pt
        if 2100.0 <= height <= 3600.0 and abs(height - 10.0 * round(height / 10.0)) <= 1.5 and any(abs(a - b) <= 0.3 for a in here for b in there):
            found.append({"value_mm": int(10 * round(height / 10.0)), "kind": "ceiling", "storey": f[1], "level": None})
    return found


def height_for_storey(spans: Sequence[Mapping[str, Any]], plan_text: str) -> tuple[Optional[float], Optional[str], str]:
    """(height, "ceiling" or "plate", note) for the storey a floor plan is titled; nothing when the sheets disagree."""
    if not spans:
        return None, None, ""
    def settled(rows: Sequence[Mapping[str, Any]]) -> Optional[float]:
        ranked = Counter(int(r["value_mm"]) for r in rows).most_common()
        return float(ranked[0][0]) if ranked and (len(ranked) == 1 or ranked[0][1] >= 2 * ranked[1][1]) else None
    kind = "ceiling" if any(s["kind"] == "ceiling" for s in spans) else "plate"
    rows = [s for s in spans if s["kind"] == kind]
    if not rows:
        return None, None, ""
    if len({s["value_mm"] for s in rows}) == 1:
        return float(rows[0]["value_mm"]), kind, "every_labelled_height_agrees"
    flat = " ".join(plan_text.split())
    on_plan = {round(float(m) * 1000.0) for m in re.findall(r"\bFFL(?:\s*(?:AHD|RL))?\s*[:=]?\s*\+?(\d{1,3}\.\d{2,3})\b", flat)}
    if on_plan:                                      # the floor level this plan prints: the height of the storey that stands on it
        own = [s for s in rows if s["level"] and re.fullmatch(r"\d+(?:\.\d+)?", str(s["level"])) and any(abs(float(s["level"]) - v) <= 30 for v in on_plan)]
        if own and (value := settled(own)) is not None:
            return value, kind, "labelled_height_of_the_storey_at_the_plans_own_floor_level"
    # the drawing's own title carries its scale; a title block may name another sheet's storey
    titles = {m.group(1).upper() for m in _STOREY_PLAN_RE.finditer(flat) if re.match(r"\s*(?:SCALE\s*)?1\s*:\s*\d", flat[m.end():], re.IGNORECASE)}
    titles = titles or {m.group(1).upper() for m in _STOREY_PLAN_RE.finditer(flat)}
    if not titles:
        # "Floor Plan - Upper", "Floor Plan Level 2": the storey may follow the name
        titles = {" ".join(m.group(1).upper().split()) for m in _PLAN_OF_STOREY_RE.finditer(flat)}
    if len(titles) == 1:
        title = titles.pop()
        letter = title[0]
        printed = sorted({float(s["level"]) for s in rows if s["level"] and re.fullmatch(r"\d+(?:\.\d+)?", str(s["level"]))})
        if not any(s["storey"] == letter for s in rows) and len(printed) == 2:
            # two floors that only their levels tell apart: the lower floor is the lower level
            side = str(printed[title in ("UPPER", "FIRST", "LEVEL 2")])
            rows = [dict(s, storey=letter) if str(float(s["level"] or 0)) == side else s for s in rows]
        levels = Counter(s["level"] for s in rows if s["storey"] == letter and s["level"]).most_common(1)
        own = [s for s in rows if s["storey"] == letter or (levels and s["level"] == levels[0][0])]
        value = settled(own)
        if value is not None:
            return value, kind, f"labelled_height_of_the_{title.lower()}_floor"
    ranked = Counter(int(r["value_mm"]) for r in rows).most_common()
    if not titles and ranked[0][1] >= 5 and ranked[0][1] >= 5 * ranked[1][1]:
        # a plan of one floor: one height on nearly every drawing, and a stray reading
        return float(ranked[0][0]), kind, "height_labelled_on_nearly_every_drawing"
    return None, None, "labelled_heights_differ_between_storeys=" + ",".join(str(v) for v in sorted({s["value_mm"] for s in rows}))


def height_sheet_images(page: Any, *, dpi: int = 170, rotations: Sequence[int] = (0, 90)) -> list[Any]:
    import numpy as np  # type: ignore

    images = []
    for rot in rotations:
        pix = page.get_pixmap(matrix=fitz.Matrix(dpi / 72.0, dpi / 72.0).prerotate(rot), alpha=False)
        images.append(np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n))
    return images


def _ocr_page_tokens(page: Any, ocr_engine: Any, *, dpi: int = 170, rotations: Sequence[int] = (0, 90)) -> list[tuple[str, tuple[float, float, float, float], int]]:
    """OCR a page in each rotation; boxes stay in that rotation's pixel frame."""
    out: list[tuple[str, tuple[float, float, float, float], int]] = []
    images = height_sheet_images(page, dpi=dpi, rotations=rotations)
    if isinstance(ocr_engine, ParallelReader):
        results = ocr_engine.read_all(images)
    else:
        results = [ocr_engine(img) for img in images]
    for rot, res in zip(rotations, results):
        txts = list(getattr(res, "txts", None) or ())
        boxes = getattr(res, "boxes", None)
        boxes = list(boxes) if boxes is not None else []
        for k, txt in enumerate(txts):
            if k >= len(boxes):
                break
            bx = boxes[k]
            xs = [float(p[0]) for p in bx]
            ys = [float(p[1]) for p in bx]
            out.append((str(txt).strip(), (min(xs), min(ys), max(xs), max(ys)), rot))
    return out


# One OCR read per (engine, file version, page): a shared elevation sheet is
# registered to every floor plan of the set and would otherwise be read again
# for each one. The engine object itself is part of the key and is kept alive.
_OCR_TOKEN_CACHE: dict[tuple[Any, ...], tuple[Any, list[tuple[str, tuple[float, float, float, float], int]]]] = {}


def _ocr_page_key(source: Path, page: Any, ocr_engine: Any) -> Optional[tuple[Any, ...]]:
    try:
        st = Path(source).stat()
        return (id(ocr_engine), str(Path(source).resolve()), st.st_mtime_ns, st.st_size, int(page.number))
    except (OSError, AttributeError, TypeError, ValueError):
        return None


def ocr_page_already_read(source: Path, page: Any, ocr_engine: Any) -> bool:
    return _ocr_page_key(source, page, ocr_engine) in _OCR_TOKEN_CACHE


def _cached_ocr_page_tokens(source: Path, page: Any, ocr_engine: Any) -> list[tuple[str, tuple[float, float, float, float], int]]:
    key = _ocr_page_key(source, page, ocr_engine)
    if key is not None:
        hit = _OCR_TOKEN_CACHE.get(key)
        if hit is not None and hit[0] is ocr_engine:
            return list(hit[1])
    tokens = _ocr_page_tokens(page, ocr_engine)
    if key is not None:
        if len(_OCR_TOKEN_CACHE) >= 32:
            _OCR_TOKEN_CACHE.clear()
        _OCR_TOKEN_CACHE[key] = (ocr_engine, list(tokens))
    return tokens


def ocr_words_on_the_sheet(source: str | Path, page: Any, ocr_engine: Any) -> list[tuple[str, tuple[float, float]]]:
    """The words the height reader's OCR finds on a sheet, each with its middle in the sheet's own (turned) points."""
    out = []
    for text, (x0, y0, x1, y1), rot in _cached_ocr_page_tokens(Path(source), page, ocr_engine) if ocr_engine is not None else ():
        way = fitz.Matrix(170 / 72.0, 170 / 72.0).prerotate(rot)
        corner = (page.rect * way).irect
        p = fitz.Point((x0 + x1) / 2 + corner.x0, (y0 + y1) / 2 + corner.y0) * ~way
        out.append((text, (p.x, p.y)))
    return out


def fall_read_from(reads: Sequence[Sequence[str]]) -> Optional[float]:
    """The fall in degrees several close-up reads of one note agree on. The raised degree mark is often read as a nought, joined to the
    figure (220 for 22\u00b0) or on its own, so a round ten is taken only when the mark was seen as well as its own nought. A read can drop
    a digit but not make one up, so a part of a longer figure read twice counts for that figure."""
    votes: dict[str, int] = {}
    marks = 0
    for texts in reads:
        for t in (str(x).strip().rstrip("\u00b0\u00ba").replace(",", ".") for x in texts):
            if t == "0":
                marks += 1
            elif m := re.fullmatch(r"(\d{1,2}\.\d)(0?)", t):
                votes[m[1]] = votes.get(m[1], 0) + 1
            elif re.fullmatch(r"\d{1,3}", t):
                v = int(t)
                if v > 45 and v % 10 == 0:
                    v, marks = v // 10, marks + 1
                votes[str(v)] = votes.get(str(v), 0) + 1
    votes = {k: n for k, n in votes.items() if 0.0 < float(k) <= 45.0}
    part = lambda a, b: len(a) < len(b) and b != a + "0" and a in b.replace(".", "")
    total = {k: n + (sum(m for a, m in votes.items() if part(a, k)) if n >= 2 else 0) for k, n in votes.items()}
    ranked = sorted(total.items(), key=lambda q: (-q[1], -len(q[0])))
    if not ranked or ranked[0][1] < 3:
        return None
    best = ranked[0][0]
    if any(2 * n > ranked[0][1] for k, n in ranked[1:] if not part(k, best)):
        return None
    if float(best) % 10 == 0 and (not marks or str(int(float(best)) // 10) in votes):
        return None
    return float(best)


def ocr_words_on_a_roof_sheet(source: str | Path, page: Any, ocr_engine: Any) -> list[tuple[str, tuple[float, float]]]:
    """The words on a roof plan lettered in outline, with the fall beside each FALL read again from close up where it was not read whole."""
    words = ocr_words_on_the_sheet(source, page, ocr_engine)
    places: list[tuple[float, float]] = []
    for text, at in words:
        if text.strip().upper() == "FALL" and all(math.dist(at, p) > 20.0 for p in places):
            places.append(at)
    for x, y in places[:16]:
        if any(re.match(r"\d{1,2}(?:\.\d)?\s*(?:\u00b0|DEG)", t, re.I) and math.dist(at, (x, y)) < 30.0 for t, at in words):
            continue
        near, images = fitz.Rect(x - 30, y - 30, x + 30, y + 30) & page.rect, []
        for dpi in (300, 450, 600):
            for rot in (0, 90, 270):
                pix = page.get_pixmap(matrix=fitz.Matrix(dpi / 72.0, dpi / 72.0).prerotate(rot), clip=near, alpha=False)
                images.append(np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n))
        results = ocr_engine.read_all(images) if isinstance(ocr_engine, ParallelReader) else [ocr_engine(i) for i in images]
        if (fall := fall_read_from([list(getattr(r, "txts", None) or ()) for r in results])) is not None:
            words.append((f"{fall:g}\u00b0", (x, y)))
    return words


def ocr_text_of_outlined_pages(pdf_path: str | Path, page_indices: Sequence[int], ocr_engine: Any) -> dict[int, str]:
    """OCR text (one token per line, both rotations) of sheets with no native text.

    Uses the same per-page cache as the height reader, so sheets it already
    read are not read again.
    """
    out: dict[int, str] = {}
    if ocr_engine is None:
        return out
    with fitz.open(pdf_path) as doc:
        for idx in sorted({int(i) for i in page_indices}):
            if not 0 <= idx < len(doc) or len(page_text(doc[idx], "words")) >= OUTLINED_PAGE_MAX_NATIVE_WORDS:
                continue
            tokens = _cached_ocr_page_tokens(Path(pdf_path), doc[idx], ocr_engine)
            out[idx] = "\n".join(t for t, _, _ in tokens)
    return out


_EAVE_LABEL_RE = re.compile(r"EAVES?\s*[-\u2013:]?", re.IGNORECASE)


def ocr_labelled_eave_widths(tokens: Sequence[tuple[str, tuple[float, float, float, float], int]]) -> list[int]:
    """Eave widths printed as a dimension figure with the word EAVE on the line touching it. Bare figures never count."""
    found: list[int] = []
    labels = [(b, rot) for t, b, rot in tokens if _EAVE_LABEL_RE.fullmatch(t.strip())]
    for txt, (x0, y0, x1, y1), rot in tokens:
        if not re.fullmatch(r"[1-9]\d{2}", txt.strip()) or not 200 <= int(txt) <= 1200:
            continue
        line = min(x1 - x0, y1 - y0)
        for (a0, b0, a1, b1), r2 in labels:
            dx, dy = max(a0, x0) - min(a1, x1), max(b0, y0) - min(b1, y1)
            if r2 == rot and max(dx, dy) <= 0.5 * line and min(dx, dy) <= -0.5 * min(x1 - x0, a1 - a0, y1 - y0, b1 - b0):
                found.append(int(txt))
                break
    return found


def ocr_eave_widths_of_outlined_pages(pdf_path: str | Path, page_indices: Sequence[int], ocr_engine: Any) -> list[int]:
    """Labelled eave widths on the sheets with no native text; reads only what the height reader already read."""
    out: list[int] = []
    if ocr_engine is None:
        return out
    with fitz.open(pdf_path) as doc:
        for idx in sorted({int(i) for i in page_indices}):
            if 0 <= idx < len(doc) and len(page_text(doc[idx], "words")) < OUTLINED_PAGE_MAX_NATIVE_WORDS:
                out.extend(ocr_labelled_eave_widths(_cached_ocr_page_tokens(Path(pdf_path), doc[idx], ocr_engine)))
    return out


def ocr_labelled_plate_heights(tokens: Sequence[tuple[str, tuple[float, float, float, float], int]]) -> list[int]:
    """Plate heights printed as a vertical dimension figure with a PLATE(S) label.

    A 2,000-4,500 figure counts only when its nearest OCR neighbour (same
    rotation frame, within 1.5 text heights) is a line containing PLATE or
    PLATES. Bare figures never count.
    """
    found: list[int] = []
    for txt, (x0, y0, x1, y1), rot in tokens:
        m = _OCR_HEIGHT_NUM_RE.fullmatch(txt.replace(" ", ""))
        if not m:
            continue
        val = int(m.group(1) + m.group(2))
        if not 2000 <= val <= 4500:
            continue
        h = max(1.0, y1 - y0)
        nearest = None
        for t2, (a0, b0, a1, b1), r2 in tokens:
            if r2 != rot or (t2 == txt and (a0, b0) == (x0, y0)):
                continue
            # Gap between boxes (0 when they overlap), not centre distance:
            # a long label line beside a short figure is still adjacent.
            dx = max(0.0, max(a0, x0) - min(a1, x1))
            dy = max(0.0, max(b0, y0) - min(b1, y1))
            d = math.hypot(dx, dy)
            if nearest is None or d < nearest[0]:
                nearest = (d, t2)
        if nearest is not None and nearest[0] <= 1.5 * h and _OCR_PLATE_LABEL_RE.search(nearest[1]):
            found.append(val)
    return found


_OCR_CEILING_LABEL_RE = re.compile(r"\b(?:CEILING|CLG|FCL|FLOOR\s*TO\s*CEILING)\b", re.IGNORECASE)
_OCR_HEAD_LABEL_RE = re.compile(r"\b(?:HEAD|JOINERY|LINTEL|DOOR\s*HEAD|WINDOW\s*HEAD)\b", re.IGNORECASE)
_OCR_SILL_LABEL_RE = re.compile(r"\b(?:SILL|WINDOW\s*SILL)\b", re.IGNORECASE)
_RCP_TITLE_RE = re.compile(r"\b(?:REFLECTED\s+CEILING|CEILING\s+PLAN|RCP)\b", re.IGNORECASE)
_RCP_MATERIAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("plasterboard", re.compile(r"\b(?:PLASTERBOARD|GYPROCK|10\s*MM\s*PB|13\s*MM\s*PB)\b", re.IGNORECASE)),
    ("villaboard", re.compile(r"\b(?:VILLABOARD|FIBRE\s*CEMENT|FC\s*SHEET)\b", re.IGNORECASE)),
    ("acoustic", re.compile(r"\b(?:ACOUSTIC\s+CEILING|PERFORATED\s+PLASTERBOARD)\b", re.IGNORECASE)),
    ("timber_lining", re.compile(r"\b(?:TIMBER\s+LINING|VJ\s+LINING|V-GROOVE|CEDAR\s+LINING)\b", re.IGNORECASE)),
    ("square_set", re.compile(r"\bSQUARE[\s-]*SET\b", re.IGNORECASE)),
    ("shadowline", re.compile(r"\b(?:SHADOW[\s-]*LINE|P50)\b", re.IGNORECASE)),
    ("cornice", re.compile(r"\b(?:CORNICE|COVE\s*90|COVE\s*75|COVE\s*55)\b", re.IGNORECASE)),
)
_RCP_FEATURE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("bulkhead", re.compile(r"\bBULKHEAD\b", re.IGNORECASE)),
    ("raked", re.compile(r"\b(?:RAKED|PITCHED|CATHEDRAL)\s+CEILING\b", re.IGNORECASE)),
    ("coffered", re.compile(r"\b(?:COFFERED|RECESSED)\s+CEILING\b", re.IGNORECASE)),
    ("skylight", re.compile(r"\b(?:SKYLIGHT|VELUX|ROOF\s*WINDOW)\b", re.IGNORECASE)),
)


def ocr_labelled_ceiling_heights(tokens: Sequence[tuple[str, tuple[float, float, float, float], int]]) -> list[int]:
    """CU75: ceiling heights (2100-4500 mm) paired with CEILING/CLG/FCL OCR labels."""
    found: list[int] = []
    for txt, (x0, y0, x1, y1), rot in tokens:
        m = _OCR_HEIGHT_NUM_RE.fullmatch(txt.replace(" ", ""))
        if not m:
            continue
        val = int(m.group(1) + m.group(2))
        if not 2100 <= val <= 4500:
            continue
        h = max(1.0, y1 - y0)
        nearest = None
        for t2, (a0, b0, a1, b1), r2 in tokens:
            if r2 != rot or (t2 == txt and (a0, b0) == (x0, y0)):
                continue
            dx = max(0.0, max(a0, x0) - min(a1, x1))
            dy = max(0.0, max(b0, y0) - min(b1, y1))
            d = math.hypot(dx, dy)
            if nearest is None or d < nearest[0]:
                nearest = (d, t2)
        if nearest is not None and nearest[0] <= 1.5 * h and _OCR_CEILING_LABEL_RE.search(nearest[1]):
            found.append(val)
    return found


_HEIGHT_SHEET_RE = re.compile(r"\b(?:ELEVATION|SECTION)S?\b", re.IGNORECASE)
_UPPER_STOREY_RE = re.compile(r"\b(?:FIRST|SECOND|UPPER) (?:FLOOR|LEVEL|STOREY)\b|\bLEVEL [1-9]\b|\b[UF]F[FC]L\b", re.IGNORECASE)
MOST_HEIGHT_SHEETS = 3


def ceiling_height_lettered_as_lines(pdf_path: str | Path, ocr_engine: Any) -> tuple[Optional[float], tuple[int, ...]]:
    """(height, sheets) where the elevations and sections letter "CEILING HEIGHT 2700" in drawn lines, which no text search sees.

    A last look, for a set that prints no height as text. At least two readings, all the same, on sheets that name no upper storey.
    """
    if ocr_engine is None:
        return None, ()
    found: list[int] = []
    pages: list[int] = []
    with fitz.open(pdf_path) as doc:
        sheets = [i for i in range(len(doc)) if _HEIGHT_SHEET_RE.search(page_text(doc[i], "text") or "")]
        if not sheets or len(sheets) > MOST_HEIGHT_SHEETS:
            return None, ()
        for i in sheets:
            tokens = _cached_ocr_page_tokens(Path(pdf_path), doc[i], ocr_engine)
            if _UPPER_STOREY_RE.search((page_text(doc[i], "text") or "") + "\n" + "\n".join(t for t, _b, _r in tokens)):
                return None, ()
            if got := ocr_labelled_ceiling_heights(tokens):
                found += got
                pages.append(i)
    return (float(found[0]), tuple(pages)) if len(found) >= 2 and len(set(found)) == 1 else (None, ())


def ocr_labelled_opening_head_and_sill_heights(
    tokens: Sequence[tuple[str, tuple[float, float, float, float], int]],
) -> tuple[list[int], list[int]]:
    """CU58: window/door head (1800-3000 mm) & sill (0-1800 mm) heights paired with OCR labels."""
    heads: list[int] = []
    sills: list[int] = []
    for txt, (x0, y0, x1, y1), rot in tokens:
        cleaned = txt.replace(",", "").replace(" ", "")
        if not cleaned.isdigit():
            continue
        val = int(cleaned)
        if not (0 <= val <= 3000):
            continue
        h = max(1.0, y1 - y0)
        nearest = None
        for t2, (a0, b0, a1, b1), r2 in tokens:
            if r2 != rot or (t2 == txt and (a0, b0) == (x0, y0)):
                continue
            dx = max(0.0, max(a0, x0) - min(a1, x1))
            dy = max(0.0, max(b0, y0) - min(b1, y1))
            d = math.hypot(dx, dy)
            if nearest is None or d < nearest[0]:
                nearest = (d, t2)
        if nearest is None or nearest[0] > 1.5 * h:
            continue
        if 1800 <= val <= 3000 and _OCR_HEAD_LABEL_RE.search(nearest[1]):
            heads.append(val)
        elif 0 <= val <= 1800 and _OCR_SILL_LABEL_RE.search(nearest[1]):
            sills.append(val)
    return heads, sills


def extract_rcp_ceiling_evidence(
    pdf_path: str | Path,
    *,
    rcp_page_indices: Optional[Sequence[int]] = None,
    ocr_engine: Any = None,
) -> dict[str, Any]:
    """CU76: recover independent Reflected Ceiling Plan (RCP) material, feature & height evidence."""
    materials: set[str] = set()
    features: set[str] = set()
    heights_mm: Counter[int] = Counter()
    rcp_pages: list[int] = []

    with fitz.open(pdf_path) as doc:
        cand_indices = list(rcp_page_indices) if rcp_page_indices is not None else list(range(len(doc)))
        for idx in cand_indices:
            if not (0 <= idx < len(doc)):
                continue
            text = page_text(doc[idx], "text") or ""
            is_explicit = rcp_page_indices is not None
            if not is_explicit and not _RCP_TITLE_RE.search(text):
                continue
            if ocr_engine is not None and len(page_text(doc[idx], "words")) < OUTLINED_PAGE_MAX_NATIVE_WORDS:
                tokens = _cached_ocr_page_tokens(Path(pdf_path), doc[idx], ocr_engine)
                text = text + "\n" + "\n".join(t for t, _, rot in tokens if rot == 0)
                for ch in ocr_labelled_ceiling_heights(tokens):
                    heights_mm[ch] += 1
            if not is_explicit and not _RCP_TITLE_RE.search(text):
                continue
            rcp_pages.append(idx)
            for name, pat in _RCP_MATERIAL_PATTERNS:
                if pat.search(text):
                    materials.add(name)
            for name, pat in _RCP_FEATURE_PATTERNS:
                if pat.search(text):
                    features.add(name)
            for m in _DIRECT_CEILING_HEIGHT_RE.finditer(text):
                raw = next((g for g in m.groups() if g), None)
                if raw and 2100 <= int(raw) <= 4500:
                    heights_mm[int(raw)] += 1

    return {
        "status": "EVIDENCED" if rcp_pages else "NOT_PRESENT_IN_SET",
        "rcp_page_indices": rcp_pages,
        "materials_evidenced": sorted(materials),
        "features_evidenced": sorted(features),
        "heights_mm": sorted(heights_mm.keys()),
        "authority": "independent_rcp_evidence",
    }


def extract_floor_and_ceiling_heights(
    pdf_path: str | Path,
    *,
    evidence_page_indices: Optional[Sequence[int]] = None,
    ocr_engine: Any = None,
    floor_plan_page_index: Optional[int] = None,
) -> FloorAndCeilingHeights:
    """AG14: recover authenticated floor levels, ceiling heights and plate heights.

    CL26: pages whose text was converted to outlines (fewer than
    ``OUTLINED_PAGE_MAX_NATIVE_WORDS`` native words) are read with
    ``ocr_engine`` when one is supplied; only label-paired plate figures and
    the same printed-text rules are accepted. Without printed evidence the
    result abstains (no default height is ever supplied).
    """
    datum_counts: dict[str, Counter[int]] = {
        tag: Counter() for tag in ("FSL", "FFL", "FCL", "CL", "TP", "JL")
    }
    direct_heads: Counter[int] = Counter()
    direct_ceilings: Counter[int] = Counter()
    vertical_ceilings: Counter[int] = Counter()
    vertical_plates: Counter[int] = Counter()
    ocr_plates: Counter[int] = Counter()
    used_pages: set[int] = set()
    notes: list[str] = []

    with fitz.open(pdf_path) as doc:
        indices = list(evidence_page_indices) if evidence_page_indices is not None else list(range(len(doc)))
        for idx in indices:
            if not (0 <= idx < len(doc)):
                continue
            text = page_text(doc[idx], "text") or ""
            page_hit = False
            for m in _DATUM_VALUE_RE.finditer(text):
                tag = m.group(1).upper()
                val = int(m.group(2))
                if 0 <= val <= 500000:
                    datum_counts[tag][val] += 1
                    page_hit = True
            for m in _DIRECT_JOINERY_HEAD_RE.finditer(text):
                val = int(m.group(1))
                if 1800 <= val <= 3000:
                    direct_heads[val] += 1
                    page_hit = True
            for m in _DIRECT_CEILING_HEIGHT_RE.finditer(text):
                raw = next((g for g in m.groups() if g), None)
                if raw:
                    val = int(raw)
                    if 2100 <= val <= 4500:
                        direct_ceilings[val] += 1
                        page_hit = True
            for m in _DIRECT_FRAME_PLATE_RE.finditer(text):
                val = int(m.group(1))
                if 2100 <= val <= 4500:
                    vertical_plates[val] += 1
                    page_hit = True
            for m in _DOOR_LEAF_HEIGHT_RE.finditer(text):
                val = int(m.group(1))
                if 1800 <= val <= 2700:
                    direct_heads[val] += 1
                    page_hit = True
            rl_levels: dict[str, list[int]] = {}
            for m in _RL_STOREY_LEVEL_RE.finditer(text):
                lvl_key = " ".join(m.group(1).upper().split())
                rl_mm = int(round(float(m.group(2)) * 1000.0))
                rl_levels.setdefault(lvl_key, []).append(rl_mm)
            ground_rls = rl_levels.get("GROUND LEVEL") or rl_levels.get("GROUND FLOOR") or []
            lvl1_rls = rl_levels.get("LEVEL 1") or []
            if ground_rls and lvl1_rls:
                g_mm = Counter(ground_rls).most_common(1)[0][0]
                l1_mm = Counter(lvl1_rls).most_common(1)[0][0]
                span = l1_mm - g_mm
                if 2400 <= span <= 4500:
                    datum_counts["FFL"][g_mm] += 1
                    vertical_plates[span] += 1
                    page_hit = True
            if ocr_engine is not None and len(page_text(doc[idx], "words")) < OUTLINED_PAGE_MAX_NATIVE_WORDS:
                tokens = _cached_ocr_page_tokens(Path(pdf_path), doc[idx], ocr_engine)
                for vp in ocr_labelled_plate_heights(tokens):
                    ocr_plates[vp] += 1
                    page_hit = True
                for ch in ocr_labelled_ceiling_heights(tokens):
                    direct_ceilings[ch] += 1
                    page_hit = True
                ocr_heads, _ocr_sills = ocr_labelled_opening_head_and_sill_heights(tokens)
                for oh in ocr_heads:
                    direct_heads[oh] += 1
                    page_hit = True
                ocr_text = "\n".join(t for t, _, rot in tokens if rot == 0)
                for m in _DIRECT_CEILING_HEIGHT_RE.finditer(ocr_text):
                    raw = next((g for g in m.groups() if g), None)
                    if raw and 2100 <= int(raw) <= 4500:
                        direct_ceilings[int(raw)] += 1
                        page_hit = True
                if tokens:
                    notes.append(f"page_{idx}_read_by_ocr_outlined_text")
            v_ceils, v_plates = _extract_vertical_datum_span_heights(page_text(doc[idx], "words"))
            for vc in v_ceils:
                vertical_ceilings[vc] += 1
                page_hit = True
            for vp in v_plates:
                vertical_plates[vp] += 1
                page_hit = True
            if page_hit:
                used_pages.add(idx)

    def _consensus(counter: Counter[int]) -> Optional[float]:
        if not counter:
            return None
        ranked = counter.most_common()
        if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
            return None
        return float(ranked[0][0])

    fsl = _consensus(datum_counts["FSL"])
    ffl = _consensus(datum_counts["FFL"])
    floor_lvl = fsl if fsl is not None else ffl
    floor_tag = "FSL" if fsl is not None else ("FFL" if ffl is not None else None)

    fcl = _consensus(datum_counts["FCL"])
    cl = _consensus(datum_counts["CL"])
    ceil_lvl = fcl if fcl is not None else cl
    tp_lvl = _consensus(datum_counts["TP"])
    jl_lvl = _consensus(datum_counts["JL"])

    plate_h = round(tp_lvl - floor_lvl, 1) if (tp_lvl is not None and floor_lvl is not None and 2000 <= tp_lvl - floor_lvl <= 5000) else None
    if plate_h is None and _consensus(vertical_plates) is not None:
        plate_h = _consensus(vertical_plates)
    if plate_h is None and _consensus(ocr_plates) is not None:
        plate_h = _consensus(ocr_plates)
        notes.append("plate_height_from_ocr_labelled_vertical_dimension")
        others = sorted(v for v in ocr_plates if v != plate_h)
        if others:
            notes.append("other_labelled_plate_heights_mm=" + ",".join(str(v) for v in others))
    ceil_h: Optional[float] = None
    basis = "unresolved"
    if ceil_lvl is not None and floor_lvl is not None and 2000 <= ceil_lvl - floor_lvl <= 5000:
        ceil_h = round(ceil_lvl - floor_lvl, 1)
        basis = "datum_difference_FCL_minus_floor"
    elif _consensus(vertical_ceilings) is not None:
        ceil_h = _consensus(vertical_ceilings)
        basis = "vertical_datum_span_FFL_to_FCL"
    elif _consensus(direct_ceilings) is not None:
        ceil_h = _consensus(direct_ceilings)
        basis = "direct_printed_ceiling_height"
    elif plate_h is not None:
        ceil_h = plate_h
        basis = "nominal_datum_difference_TP_minus_floor"
        notes.append("ceiling_height_derived_from_TP_minus_floor_nominal_not_universal")

    if floor_plan_page_index is not None and basis in ("datum_difference_FCL_minus_floor", "vertical_datum_span_FFL_to_FCL"):
        # the height printed most often may be another storey's: where the same sheets give each storey its own, this plan takes its own
        with fitz.open(pdf_path) as doc:
            storeys = [s for idx in sorted(used_pages) for s in (read_labelled_height_spans(doc[idx]) or read_named_level_heights(doc[idx]))]
            if len({s["value_mm"] for s in storeys if s["kind"] == "ceiling"}) > 1:
                value, kind, note = height_for_storey(storeys, page_text(doc[floor_plan_page_index], "text") or "")
                if value is not None and kind == "ceiling" and value != ceil_h:
                    ceil_h, basis = value, "size_drawn_between_floor_and_ceiling_levels"
                    notes.append(note)

    spans: list[dict[str, Any]] = []
    if ceil_h is None and plate_h is None:
        # The sheets linked to the plan gave nothing: read the sizes drawn between level labels, then a ceiling plan's notes.
        with fitz.open(pdf_path) as doc:
            plan_text = page_text(doc[floor_plan_page_index], "text") or "" if floor_plan_page_index is not None else ""
            for idx in range(len(doc)):
                got = read_labelled_height_spans(doc[idx]) or read_named_level_heights(doc[idx])
                if got:
                    used_pages.add(idx)
                    spans += got
            value, kind, note = height_for_storey(spans, plan_text)
            if note:
                notes.append(note)
            if value is not None and kind == "ceiling":
                ceil_h, basis = value, "size_drawn_between_floor_and_ceiling_levels"
            elif value is not None:
                ceil_h = plate_h = value
                basis = "nominal_datum_difference_TP_minus_floor"
                notes.append("ceiling_height_derived_from_TP_minus_floor_nominal_not_universal")
            elif floor_plan_page_index is not None and (on_plan := ceiling_height_printed_on_the_plan(doc[floor_plan_page_index])):
                ceil_h, basis = float(on_plan), "ceiling_height_printed_in_the_rooms_of_this_plan"
                used_pages.add(floor_plan_page_index)
            elif not spans:
                printed: Counter[int] = Counter()
                for idx in range(len(doc)):
                    hits = [int(g) for m in _DIRECT_CEILING_HEIGHT_RE.finditer(page_text(doc[idx], "text") or "") for g in m.groups() if g]
                    hits = [h for h in hits if 2100 <= h <= 4500]
                    if hits:
                        printed.update(hits)
                        used_pages.add(idx)
                if _consensus(printed) is not None:
                    ceil_h, basis = _consensus(printed), "direct_printed_ceiling_height"
                else:
                    pitching = {int(m.group(1).replace(",", "")): idx for idx in range(len(doc))
                                for m in _PITCHING_HEIGHT_RE.finditer(" ".join((page_text(doc[idx], "text") or "").split()))}
                    if len(pitching) == 1 and 2100 <= next(iter(pitching)) <= 4500:
                        (height, idx), = pitching.items()
                        ceil_h = plate_h = float(height)
                        used_pages.add(idx)
                        basis = "nominal_datum_difference_TP_minus_floor"
                        notes.append("printed_pitching_height_of_the_frame")
                    elif not pitching and not (floor_plan_page_index is not None and _HEIGHT_ON_PLAN_RE.search(" ".join(plan_text.split()))):
                        drawn: list[dict[str, Any]] = []
                        for idx in range(len(doc)):
                            if got := read_heights_drawn_to_scale(doc[idx]):
                                used_pages.add(idx)
                                drawn += got
                        value, _kind, note = height_for_storey(drawn, plan_text)
                        if note:
                            notes.append(note)
                        if value is not None:
                            ceil_h, basis = value, "floor_and_ceiling_lines_measured_on_the_drawing"
                        elif not drawn and floor_plan_page_index is not None:
                            from pb_residential_numbered_storey_heights import height_of_numbered_storeys, storeys_and_sizes
                            from pb_source_floor_plan_page_scope import drawn_floor_plan_title
                            sheets = {idx: storeys_and_sizes(doc[idx]) for idx in range(len(doc))}
                            value, note = height_of_numbered_storeys(list(sheets.values()), drawn_floor_plan_title(doc[floor_plan_page_index]))
                            if value is not None:
                                ceil_h, basis = value, "size_drawn_between_floor_and_ceiling_levels"
                                used_pages.update(idx for idx, (_levels, sized) in sheets.items() if sized)
                                notes.append(note)

    joinery_h: Optional[float] = None
    if jl_lvl is not None and floor_lvl is not None and 1800 <= jl_lvl - floor_lvl <= 3000:
        joinery_h = round(jl_lvl - floor_lvl, 1)
    elif _consensus(direct_heads) is not None:
        joinery_h = _consensus(direct_heads)
    elif ceil_h is not None:
        heads = {s["value_mm"] for s in spans if s["kind"] == "joinery"}
        if len(heads) == 1:
            joinery_h = float(heads.pop())

    status = "AUTHENTICATED" if (ceil_h is not None or joinery_h is not None or plate_h is not None) else "ABSTAINED"
    return FloorAndCeilingHeights(
        status=status,
        floor_level_mm=floor_lvl,
        floor_level_tag=floor_tag,
        ceiling_level_mm=ceil_lvl,
        plate_level_mm=tp_lvl,
        joinery_level_mm=jl_lvl,
        plate_height_mm=plate_h,
        ceiling_height_mm=ceil_h,
        joinery_head_height_mm=joinery_h,
        ceiling_height_basis=basis,
        evidence_pages=tuple(sorted(used_pages)),
        evidence_notes=tuple(notes),
    )


def bind_opening_heights_and_sills(
    openings: Sequence[Mapping[str, Any]],
    heights: FloorAndCeilingHeights,
    *,
    mm_per_pt: Optional[float] = None,
    explicit_sill_notes_mm: Optional[Sequence[float]] = None,
) -> list[dict[str, Any]]:
    """AG15: bind head and sill heights to openings without overriding explicit dimensions."""
    bound: list[dict[str, Any]] = []
    default_head = heights.joinery_head_height_mm
    wall_h = heights.ceiling_height_mm or heights.plate_height_mm
    fallback_sill = (
        float(explicit_sill_notes_mm[0])
        if explicit_sill_notes_mm and len(set(explicit_sill_notes_mm)) == 1
        else None
    )
    for row in openings:
        enriched = dict(row)
        if enriched.get("sill_height_mm") is None and fallback_sill is not None:
            # Never override a window whose explicit height + head already yields a sill.
            if not (enriched.get("height_mm") and default_head):
                enriched["sill_height_mm"] = fallback_sill
        m = measure_opening_with_jamb_rule(
            enriched,
            mm_per_pt=mm_per_pt,
            default_head_height_mm=default_head,
            wall_height_mm=wall_h,
        )
        bound.append(m.to_dict())
    return bound


def calculate_raked_ceiling_geometry(
    flat_area_m2: float,
    *,
    pitch_degrees: Optional[float] = None,
    rise_mm: Optional[float] = None,
    run_mm: Optional[float] = None,
    base_height_mm: Optional[float] = None,
    source_sha256: str = "residential-source",
    surface_id: str = "ceiling-raked-001",
    evidence_ids: Sequence[str] = ("source-pitch",),
) -> dict[str, Any]:
    """AG16: calculate actual sloped ceiling geometry via documented raked shadow."""
    if not isinstance(flat_area_m2, (int, float)) or not math.isfinite(flat_area_m2) or flat_area_m2 <= 0:
        return {"status": "ABSTAINED", "reason": "invalid_flat_area_m2"}

    footprint = FiguredPolygonMetricShadow(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=("residential_ceiling_footprint",),
        candidate_area_m2=float(flat_area_m2),
        metric_vertices_mm=(),
        source_figure_ids=(),
        closure_inferred_side_ids=(),
        source_sha256=source_sha256,
        revision_id="rev-active",
        page_id="floor-plan",
        physical_room_id=surface_id,
        diagnostic_only=True,
    )
    use_rise_run = rise_mm is not None and run_mm is not None
    pitch = DocumentedSourceCeilingPitch(
        physical_ceiling_surface_id=surface_id,
        source_pitch_evidence_ids=tuple(evidence_ids),
        source_sha256=source_sha256,
        revision_id="rev-active",
        page_id="floor-plan",
        slope_degrees=pitch_degrees,
        documented_rise_mm=rise_mm if use_rise_run else None,
        documented_run_mm=run_mm if use_rise_run else None,
    )
    shadow = measure_figured_raked_ceiling_shadow(footprint, pitch)
    if shadow.status is not EvidenceResolutionStatus.CANDIDATE or shadow.candidate_surface_m2 is None:
        return {
            "status": "ABSTAINED",
            "reason": ",".join(shadow.reason_codes),
            "flat_area_m2": round(float(flat_area_m2), 4),
        }

    angle_deg = float(shadow.resolved_pitch_degrees or 0.0)
    apex_height_mm: Optional[float] = None
    if base_height_mm is not None and run_mm is not None and run_mm > 0:
        apex_height_mm = round(float(base_height_mm) + float(run_mm) * math.tan(math.radians(angle_deg)), 1)
    elif base_height_mm is not None and rise_mm is not None and rise_mm >= 0:
        apex_height_mm = round(float(base_height_mm) + float(rise_mm), 1)

    return {
        "status": "AUTHENTICATED",
        "surface_id": surface_id,
        "flat_area_m2": round(float(flat_area_m2), 4),
        "pitch_degrees": round(angle_deg, 3),
        "sloped_area_m2": round(float(shadow.candidate_surface_m2), 4),
        "slope_factor": round(1.0 / math.cos(math.radians(angle_deg)), 6),
        "base_height_mm": base_height_mm,
        "apex_height_mm": apex_height_mm,
    }


def extract_line_and_wrapped_text_spans(
    words: Sequence[tuple[Any, ...]],
    *,
    max_vertical_gap_pt: float = 10.0,
    max_horizontal_offset_pt: float = 14.0,
) -> tuple[list[tuple[str, list[float]]], list[tuple[str, list[float], int, int]]]:
    """Build single-line text spans plus vertically wrapped 2-line CAD callout pairs.

    In narrow residential rooms (e.g. ensuites, WIRs, laundries), CAD frequently
    wraps annotations such as ``[RAKED CEILING]`` or ``[FLAT CEILING]`` across
    two stacked lines. Returning single-line spans alongside vertically adjacent,
    horizontally aligned 2-line pairs lets callers match wrapped callouts while
    avoiding double-counting whenever a constituent single line already matched.
    """
    lines: dict[tuple[Any, Any], list[tuple[Any, ...]]] = {}
    for w in words:
        if len(w) >= 8:
            lines.setdefault((w[5], w[6]), []).append(w)

    single_spans: list[tuple[str, list[float]]] = []
    for ws in lines.values():
        ws = sorted(ws, key=lambda x: x[7])
        txt = " ".join(str(w[4]) for w in ws).strip()
        if not txt:
            continue
        bbox = [
            round(min(float(w[0]) for w in ws), 2),
            round(min(float(w[1]) for w in ws), 2),
            round(max(float(w[2]) for w in ws), 2),
            round(max(float(w[3]) for w in ws), 2),
        ]
        single_spans.append((txt, bbox))

    single_spans.sort(key=lambda item: (item[1][1], item[1][0]))
    wrapped_pairs: list[tuple[str, list[float], int, int]] = []
    n = len(single_spans)
    for i in range(n):
        t1, b1 = single_spans[i]
        cx1 = 0.5 * (b1[0] + b1[2])
        w1 = max(1.0, b1[2] - b1[0])
        for j in range(i + 1, n):
            t2, b2 = single_spans[j]
            dy = b2[1] - b1[3]
            if dy > max_vertical_gap_pt:
                break
            if dy < -3.0:
                continue
            cx2 = 0.5 * (b2[0] + b2[2])
            w2 = max(1.0, b2[2] - b2[0])
            horiz_overlap = min(b1[2], b2[2]) - max(b1[0], b2[0])
            if horiz_overlap < -max_horizontal_offset_pt and abs(cx1 - cx2) > max(w1, w2) * 0.8 + max_horizontal_offset_pt:
                continue
            merged_bbox = [
                round(min(b1[0], b2[0]), 2),
                round(min(b1[1], b2[1]), 2),
                round(max(b1[2], b2[2]), 2),
                round(max(b1[3], b2[3]), 2),
            ]
            wrapped_pairs.append((f"{t1} {t2}", merged_bbox, i, j))
    return single_spans, wrapped_pairs


_CEILING_PITCH_RE = re.compile(r"\b(?:RAK|SLOP)(?:ED|ING)\b[A-Z ]{0,25}\bCEILING\b[^0-9]{0,6}(\d{1,2}(?:\.\d{1,2})?)\s*(?:°|º|DEG)", re.IGNORECASE)


def ceiling_falls(words: Sequence[Sequence[Any]]) -> list[tuple[float, float, str]]:
    """Which way each ceiling marked "SLOPING CEILING ... DN" falls: (x, y, "top" | "bottom" | "left" | "right"), where the note is printed.

    DN is written at the low end of the arrow, in line with the note."""
    def middle(w) -> tuple[float, float]:
        return (float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0

    starts = [w for w in words or () if re.fullmatch(r"\[?(?:RAK|SLOP)(?:ED|ING)", str(w[4]), re.IGNORECASE)]
    out = []
    for dn in (w for w in words or () if str(w[4]).upper() == "DN"):
        x, y = middle(dn)
        letter = min(float(dn[2]) - float(dn[0]), float(dn[3]) - float(dn[1]))
        for s in starts:
            sx, sy = middle(s)
            across, along = sorted((abs(x - sx), abs(y - sy)))
            if across <= letter and letter * 3 < along <= letter * 16:
                out.append(((x + sx) / 2.0, (y + sy) / 2.0,
                            ("left" if x < sx else "right") if abs(x - sx) > abs(y - sy) else ("top" if y < sy else "bottom")))
    return out


def extract_ceiling_pitches_and_features(
    pdf_path: str | Path,
    *,
    page_indices: Optional[Sequence[int]] = None,
) -> dict[str, Any]:
    """AG16 + AG17: extract documented roof/ceiling pitches and feature ceiling annotations."""
    pitches: list[dict[str, Any]] = []
    features: list[dict[str, Any]] = []
    explicit_sills: list[float] = []
    ceiling_pitches: set[float] = set()

    with fitz.open(pdf_path) as doc:
        indices = list(page_indices) if page_indices is not None else list(range(len(doc)))
        for idx in indices:
            if not (0 <= idx < len(doc)):
                continue
            page = doc[idx]
            words = page_text(page, "words")
            single_spans, wrapped_pairs = extract_line_and_wrapped_text_spans(words)
            matched_line_feats: set[tuple[int, str]] = set()
            for line_idx, (line_text, bbox) in enumerate(single_spans):
                for m in _PITCH_DEG_RE.finditer(line_text):
                    deg = float(m.group(1))
                    if 1.0 <= deg <= 60.0:
                        pitches.append({
                            "page_index": idx,
                            "pitch_degrees": deg,
                            "source_text": line_text,
                            "bbox_pdf_pts": bbox,
                        })
                ceiling_pitches.update(float(m.group(1)) for m in _CEILING_PITCH_RE.finditer(line_text) if 1.0 <= float(m.group(1)) <= 60.0)
                for m in _EXPLICIT_SILL_RE.finditer(line_text):
                    raw = m.group(1) or m.group(2)
                    if raw:
                        val = float(int(raw))
                        if 300.0 <= val <= 2100.0:
                            explicit_sills.append(val)
                for feat_kind, pat in _FEATURE_PATTERNS:
                    if pat.search(line_text):
                        matched_line_feats.add((line_idx, feat_kind))
                        features.append({
                            "page_index": idx,
                            "feature_type": feat_kind,
                            "source_text": line_text,
                            "bbox_pdf_pts": bbox,
                        })
            used_pair_lines: set[tuple[int, str]] = set()
            for pair_text, pair_bbox, i1, i2 in wrapped_pairs:
                for feat_kind, pat in _FEATURE_PATTERNS:
                    if (
                        (i1, feat_kind) in matched_line_feats
                        or (i2, feat_kind) in matched_line_feats
                        or (i1, feat_kind) in used_pair_lines
                        or (i2, feat_kind) in used_pair_lines
                    ):
                        continue
                    if pat.search(pair_text):
                        used_pair_lines.add((i1, feat_kind))
                        used_pair_lines.add((i2, feat_kind))
                        features.append({
                            "page_index": idx,
                            "feature_type": feat_kind,
                            "source_text": pair_text,
                            "bbox_pdf_pts": pair_bbox,
                        })

    pitch_counts = Counter(p["pitch_degrees"] for p in pitches)
    dominant_pitch = pitch_counts.most_common(1)[0][0] if pitch_counts else None
    feature_counts = Counter(f["feature_type"] for f in features)
    has_raked = feature_counts.get("raked_ceiling_zone", 0) > 0
    has_flat = feature_counts.get("flat_ceiling_zone", 0) > 0
    has_transitions = has_raked and has_flat

    return {
        "schema_version": RESIDENTIAL_HEIGHTS_CEILINGS_SCHEMA_VERSION,
        "dominant_pitch_degrees": dominant_pitch,
        "printed_ceiling_pitch_degrees": next(iter(ceiling_pitches)) if len(ceiling_pitches) == 1 else None,
        "pitch_observations": pitches,
        "explicit_sill_heights_mm": sorted(set(explicit_sills)),
        "feature_counts": dict(sorted(feature_counts.items())),
        "has_ceiling_height_transitions": has_transitions,
        "features": features,
    }
