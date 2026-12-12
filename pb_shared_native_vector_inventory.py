"""Shared ordinary native drawing extraction for read-only source consumers.

Only real PDF page objects are eligible. Cache lifetime follows the
page, never a process-global document key. Independent verification and
extended clip enumeration remain separate. Consumers must not mutate rows.
"""
from __future__ import annotations

import fitz

from pb_page_source_digest import page_source_digest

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
        and fitz.Page.get_drawings is _ORIGINAL_GET_DRAWINGS
    )
    clean = eligible and not doc.is_dirty and page.rotation == 0
    if clean:
        identity = (page.number, page.xref, page.rotation, tuple(page.rect))
    else:
        # PyMuPDF 1.28 temporarily rewrites /Rotate during drawing decode, so
        # a rotated page's document is dirty without having been edited. The
        # page's own source then says whether a genuine edit came between.
        identity = page_source_digest(page) if eligible else None
    if identity is None:
        if isinstance(page, fitz.Page):
            page.__dict__.pop(_ATTR, None)
        return tuple(page.get_drawings() or ())
    cached = getattr(page, _ATTR, None)
    if cached is not None and cached[0] == identity:
        return cached[1]
    drawings = tuple(page.get_drawings() or ())
    if ((not clean or not doc.is_dirty) and len(drawings) <= _MAX_PATHS
            and sum(len(row.get("items") or ()) for row in drawings) <= _MAX_ITEMS):
        setattr(page, _ATTR, (identity, drawings))
    return drawings
