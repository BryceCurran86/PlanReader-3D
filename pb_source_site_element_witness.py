"""Positive native witness that an outside wall-style band is a site element.

A kerb, wheel stop, bollard or line-marking run is often drafted with the same
strokes as a building wall. Size or detachment is never enough to discard it.
This module only says *yes* when the source itself names the element:

* a printed site term beside the band (``KERB``, ``WHEEL STOP`` ...), or
* a printed code beside the band (``WS``, ``KY`` ...) whose definition on the
  same page's legend line contains a site term.

A structural or room term beside the band (``COLUMN``, ``WALL``, a room
name...) makes it ambiguous and the witness is refused. The vocabulary is
generic drafting language, never a job name, code list or coordinate.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

SITE_TERMS = (
    "WHEEL STOP", "WHEELSTOP", "KERB", "CURB", "BOLLARD", "LINEMARKING",
    "LINE MARKING", "PARKING BAY", "CAR PARK", "PAVEMENT", "FOOTPATH",
    # external services and site furniture a legend defines by name
    "VEHICLE BARRIER", "ARMCO", "VENT PIPE", "VENT PIPES", "SWITCHBOARD",
    "DISTRIBUTION BOARD", "BUCKET TRAP", "PIT", "GRATE",
)
STRUCTURAL_TERMS = (
    "COLUMN", "WALL", "BLOCKWORK", "MASONRY", "STUD", "PIER", "PARTITION",
    "BUILDING", "ROOM", "STORE", "OFFICE", "TOILET", "WC", "SHED", "ENCLOSURE",
)
WITNESS_REACH_PT = 40.0
_CODE = re.compile(r"^[A-Z]{1,4}(?:-?\d{1,2})?$")


def _norm(text: str) -> str:
    return " " + re.sub(r"[^A-Z0-9 ]+", " ", str(text).upper()) + " "


def _has(text: str, terms: Sequence[str]) -> bool:
    padded = _norm(text)
    return any(f" {t} " in padded for t in terms)


def _rows(words: Sequence[Mapping[str, Any] | Sequence[Any]]):
    out = []
    for w in words:
        try:
            if isinstance(w, Mapping):
                x0, y0, x1, y1 = (float(w[k]) for k in ("x0", "y0", "x1", "y1"))
                text = str(w.get("text") or "")
                key = (w.get("block_no"), w.get("line_no"))
            else:
                x0, y0, x1, y1 = (float(v) for v in w[:4])
                text = str(w[4])
                key = (w[5], w[6]) if len(w) >= 7 else (None, None)
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        out.append((x0, y0, x1, y1, text.strip(), key))
    return out


def _legend_block_ids(words: Sequence[Mapping[str, Any] | Sequence[Any]]) -> set[Any]:
    """Text blocks that are legend entries (a code with its definition)."""
    rows = _rows(words)
    blocks: dict[Any, dict[Any, list[str]]] = {}
    for _x0, _y0, _x1, _y1, text, (block, line) in rows:
        if block is None or not text:
            continue
        blocks.setdefault(block, {}).setdefault(line, []).append(text)
    out = set()
    for block, lines in blocks.items():
        ordered = [lines[k] for k in sorted(lines)]
        first = ordered[0]
        if len(first) == 1 and _CODE.match(first[0]) and len(ordered) > 1:
            rest = " ".join(t for ln in ordered[1:] for t in ln)
        elif len(first) > 1 and _CODE.match(first[0]):
            rest = " ".join(first[1:])
        else:
            continue
        # A definition is prose (a word of five or more letters), not more tags.
        if any(len(re.sub(r"[^A-Z]", "", t.upper())) >= 5 for t in rest.split()):
            out.add(block)
    return out


def legend_definitions(words: Sequence[Mapping[str, Any] | Sequence[Any]]) -> dict[str, list[str]]:
    """Code -> definitions printed with it in one legend text block.

    Two common layouts: the code leads its own text line (``WS CONCRETE
    WHEEL STOP``), or the code is alone on the block's first line and the
    definition follows on the next lines of the same block.
    """
    rows = _rows(words)
    blocks: dict[Any, dict[Any, list[str]]] = {}
    for _x0, _y0, _x1, _y1, text, (block, line) in rows:
        if block is None or not text:
            continue
        blocks.setdefault(block, {}).setdefault(line, []).append(text)
    out: dict[str, list[str]] = {}
    for lines in blocks.values():
        ordered = [lines[k] for k in sorted(lines)]
        first = ordered[0]
        if len(first) == 1 and _CODE.match(first[0]) and len(ordered) > 1:
            code, rest = first[0], " ".join(t for ln in ordered[1:] for t in ln)
        elif len(first) > 1 and _CODE.match(first[0]):
            code, rest = first[0], " ".join(first[1:])
        else:
            continue
        if any(ch.isalpha() for ch in rest):
            out.setdefault(code, []).append(rest)
    return out


def site_element_witness(
    geometry: Any,
    words: Sequence[Mapping[str, Any] | Sequence[Any]],
    definitions: Mapping[str, Sequence[str]] | None = None,
    *,
    reach_pt: float = WITNESS_REACH_PT,
) -> tuple[bool, str]:
    """Return (witnessed, reason) for one outside geometry (shapely)."""
    from shapely.geometry import box

    defs = legend_definitions(words) if definitions is None else definitions
    legend_blocks = _legend_block_ids(words)
    zone = geometry.buffer(reach_pt)
    site, structural = [], []
    for x0, y0, x1, y1, text, key in _rows(words):
        if not text or not zone.intersects(box(x0, y0, x1, y1)):
            continue
        meanings = [text, *defs.get(text, ())] if _CODE.match(text) else [text]
        if any(_has(m, STRUCTURAL_TERMS) for m in meanings):
            structural.append(text)  # any structural word, legend or not, keeps the ambiguity
        elif key[0] is not None and key[0] in legend_blocks:
            # The legend's own entries define codes; they never label a band
            # drawn beside the legend table.
            continue
        elif any(_has(m, SITE_TERMS) for m in meanings):
            site.append(text)
    if structural:
        return False, "structural_or_room_term_beside_band_ambiguous"
    if site:
        return True, "source_site_element_term_or_legend_code_beside_band"
    return False, "no_native_site_element_witness"
