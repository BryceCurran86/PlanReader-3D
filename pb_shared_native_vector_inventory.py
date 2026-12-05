"""Shared ordinary native drawing extraction for read-only source consumers.

Only clean real PDF page objects are eligible. Cache lifetime follows the
page, never a process-global document key. Independent verification and
extended clip enumeration remain separate. Consumers must not mutate rows.
"""
from __future__ import annotations

import fitz

_ATTR = "_pb_shared_ordinary_vector_inventory"
_MAX_PATHS = 20000
_MAX_ITEMS = 100000
_ORIGINAL_GET_DRAWINGS = fitz.Page.get_drawings


def shared_native_drawings(page):
    """Return exact ordinary drawing order, with bounded page-local reuse."""
    doc = getattr(page, "parent", None) if isinstance(page, fitz.Page) else None
    eligible = (
        doc is not None
        and not doc.is_closed
        and not doc.is_dirty
        # PyMuPDF 1.28 temporarily rewrites /Rotate during drawing decode.
        # Once dirty, genuine later edits cannot be distinguished safely.
        and page.rotation == 0
        and fitz.Page.get_drawings is _ORIGINAL_GET_DRAWINGS
    )
    if not eligible:
        if isinstance(page, fitz.Page):
            page.__dict__.pop(_ATTR, None)
        return tuple(page.get_drawings() or ())
    identity = (page.number, page.xref, page.rotation, tuple(page.rect))
    cached = getattr(page, _ATTR, None)
    if cached is not None and cached[0] == identity:
        return cached[1]
    drawings = tuple(page.get_drawings() or ())
    if (not doc.is_dirty and len(drawings) <= _MAX_PATHS
            and sum(len(row.get("items") or ()) for row in drawings) <= _MAX_ITEMS):
        setattr(page, _ATTR, (identity, drawings))
    return drawings
