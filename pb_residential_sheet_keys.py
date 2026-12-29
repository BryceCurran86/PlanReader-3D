"""The lists on a sheet that explain its letters: a legend, a key, the abbreviations. What they list is not a thing drawn on the plan."""
from __future__ import annotations

import re
from typing import Any, Callable

import fitz

_HEADING_RE = re.compile(r"(?:[A-Z&/]+\s+){0,3}(?:LEGEND|ABBREVIATIONS?|KEY)(?:\s+(?:AND|&)\s+[A-Z]+)?\s*:?", re.IGNORECASE)
_LEFT, _RIGHT, _DOWN = 60.0, 140.0, 0.6          # a list hangs under its heading, and its words are set in from it


def in_a_key(page: Any) -> Callable[[Any], bool]:
    """Whether a box, as the page's own text gives it, is a line of one of the sheet's keys."""
    turn, high = page.rotation_matrix, float(page.rect.height)
    heads = []
    for b in page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES).get("blocks", ()):
        for ln in b.get("lines", ()):
            if _HEADING_RE.fullmatch(" ".join("".join(s["text"] for s in ln["spans"]).split())):
                heads.append(fitz.Rect(ln["bbox"]) * turn)

    def inside(box: Any) -> bool:
        r = fitz.Rect(box) * turn
        return any(0.0 < r.y0 - k.y0 <= _DOWN * high and k.x0 - _LEFT <= r.x0 <= k.x1 + _RIGHT for k in heads)

    return inside


__all__ = ["in_a_key"]
