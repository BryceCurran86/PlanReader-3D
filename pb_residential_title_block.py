"""CL05: title-block revision, sheet number, level and issue status.

Reads the printed title block (native words, or OCR words for outlined-text
sheets) in the page's bottom and right margins. Nothing is inferred beyond
what is printed:

* the latest revision is taken from a revision table (``<rev> <date>
  <amendment>`` rows) when one is printed, else from a ``REV x`` field;
* the issue status comes, in priority order, from the latest revision's own
  amendment text, then an explicit ``Project status/stage`` field, then a
  stand-alone status phrase (``FOR CONSTRUCTION``, ``PRELIMINARY`` ...);
* statuses other than ``construction`` are flagged as non-construction issue
  so commercial publication can be held for estimator sign-off.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

TITLE_BLOCK_SCHEMA_VERSION = "pb_residential_title_block.v1"
TITLE_BLOCK_MARGIN = 0.22  # bottom / right share of the sheet read as title block

_STATUS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("not_for_construction", re.compile(r"\bNOT\s+FOR\s+CONSTRUCTION\b", re.IGNORECASE)),
    ("construction", re.compile(r"\b(?:FOR\s+)?CONSTRUCTION(?:\s+(?:ISSUE|SET|DRAWINGS?|REVISIONS?))?\b", re.IGNORECASE)),
    ("preliminary", re.compile(r"\bPRELIMINARY\b", re.IGNORECASE)),
    ("sales", re.compile(r"\bSALES\b|\bDEVELOPMENT\s+DIVISION\s+PURPOSE\b|\bMARKETING\b", re.IGNORECASE)),
    ("tender", re.compile(r"\bTENDER\b", re.IGNORECASE)),
    ("approval", re.compile(r"\bFOR\s+APPROVAL\b|\bDA\s+(?:ISSUE|SUBMISSION)\b|\bPLANNING\b|\bCOUNCIL\s+SUBMISSION\b", re.IGNORECASE)),
    ("concept", re.compile(r"\bCONCEPT\b|\bSKETCH\s+DESIGN\b", re.IGNORECASE)),
)
_FIELD_STATUS_RE = re.compile(r"\b(?:PROJECT|ISSUE|DRAWING)\s+(?:STATUS|STAGE|PURPOSE)\s*:?\s*([A-Z][A-Z ]{2,30})", re.IGNORECASE)
_REV_ROW_RE = re.compile(r"(?<![A-Z0-9/])([A-Z]|R?\d{1,2})\s+(\d{1,2}/\d{1,2}/\d{2,4})\s+([A-Z][A-Z0-9 &'.,-]{2,60}?)(?=\s+(?:[A-Z]|R?\d{1,2})\s+\d{1,2}/\d{1,2}/\d{2,4}|\s+[A-Z]{2,3}\b(?:\s|$)|$)", re.IGNORECASE)
_REV_FIELD_RE = re.compile(r"\bREV(?:ISION)?\.?\s*[:#]?\s*([A-Z]?\d{0,2}[A-Z]?)\b", re.IGNORECASE)
_SHEET_RE = re.compile(
    r"\b(?:SHEET|DRAWING|DWG)\s*(?:NO\.?|NUMBER|#)\s*:?\s*([A-Z]{0,3}\d{1,3}(?:[.\-/]\d{1,3})?)\b",
    re.IGNORECASE,
)
_LEVEL_RE = re.compile(
    r"\b(GROUND|FIRST|SECOND|THIRD|UPPER|LOWER|BASEMENT|MEZZANINE)\s+(?:FLOOR|LEVEL)\s+PLAN\b|\bLEVEL\s*(\d{1,2})\s+(?:FLOOR\s+)?PLAN\b",
    re.IGNORECASE,
)


def _classify(text: str) -> str | None:
    for name, pat in _STATUS_PATTERNS:
        if pat.search(text):
            return name
    return None


def _rev_rank(rev: str) -> tuple[int, int]:
    r = rev.upper().lstrip("R")
    if r.isdigit():
        return (1, int(r))
    return (0, ord(r[0]) if r else 0)


def title_block_text(words: Sequence[Sequence[Any]], page_width: float, page_height: float) -> str:
    rows = [w for w in words or ()
            if float(w[1]) >= page_height * (1 - TITLE_BLOCK_MARGIN) or float(w[0]) >= page_width * (1 - TITLE_BLOCK_MARGIN)]
    rows.sort(key=lambda w: (round(float(w[1]) / 4.0), float(w[0])))
    return " ".join(str(w[4]) for w in rows)


def extract_title_block_metadata(
    words: Sequence[Sequence[Any]],
    *,
    page_width: float,
    page_height: float,
) -> dict[str, Any]:
    text = title_block_text(words, page_width, page_height)
    out: dict[str, Any] = {"schema_version": TITLE_BLOCK_SCHEMA_VERSION, "words_read": bool(text)}
    rows = [(m.group(1).upper(), m.group(2), m.group(3).strip()) for m in _REV_ROW_RE.finditer(text)]
    latest = max(rows, key=lambda r: _rev_rank(r[0])) if rows else None
    revision = latest[0] if latest else None
    if revision is None:
        fm = [m.group(1).upper() for m in _REV_FIELD_RE.finditer(text) if m.group(1)]
        revision = max(fm, key=_rev_rank) if fm else None
    status, basis = None, None
    if latest is not None:
        status, basis = _classify(latest[2]), "latest_revision_amendment"
    if status is None:
        fm2 = _FIELD_STATUS_RE.search(text)
        if fm2:
            status, basis = _classify(fm2.group(1)), "printed_status_field"
    if status is None:
        status = _classify(text)
        basis = "status_phrase_in_title_block" if status else None
    sheet = _SHEET_RE.search(text)
    level = _LEVEL_RE.search(text)
    level_tag = None
    if level:
        level_tag = (level.group(1) or f"LEVEL {level.group(2)}").upper()
    out.update(
        revision=revision,
        revision_rows=[{"revision": r, "date": d, "amendment": a} for r, d, a in rows],
        latest_revision_date=latest[1] if latest else None,
        issue_status=status,
        issue_status_basis=basis,
        construction_issue=status == "construction",
        non_construction_issue=status is not None and status != "construction",
        sheet_number=sheet.group(1) if sheet else None,
        level_tag=level_tag,
        status="READ" if (status or revision or sheet) else "ABSTAINED",
    )
    return out


__all__ = ["TITLE_BLOCK_SCHEMA_VERSION", "extract_title_block_metadata", "title_block_text"]
