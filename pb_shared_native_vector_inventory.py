"""Shared ordinary native drawing extraction for read-only source consumers.

Only real PDF page objects are eligible. Cache lifetime follows the
page, never a process-global document key. Independent verification and
extended clip enumeration remain separate. Consumers must not mutate rows.
"""
from __future__ import annotations

import fitz
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
import pickle

from pb_page_source_digest import page_source_digest

_ATTR = "_pb_shared_ordinary_vector_inventory"
_MAX_PATHS = 20000
_MAX_ITEMS = 100000
_ORIGINAL_GET_DRAWINGS = fitz.Page.get_drawings
_ORIGINAL_GET_TEXT = fitz.Page.get_text
_ORIGINAL_GET_PIXMAP = fitz.Page.get_pixmap
_RUN_INVENTORY = ContextVar("source_run_native_inventory", default=None)
_MAX_RUN_BYTES = 32 * 1024 * 1024
_MAX_RUN_ENTRIES = 12


@contextmanager
def shared_native_inventory_scope():
    """Bounded private raw input cache, shared only during one source run.

    Cache only exact source-derived ordinary drawings, words and RGB render
    bytes. Extended clip enumeration, independent source coverage, OCR
    inference/model verification and all downstream authority remain separate.
    """
    if _RUN_INVENTORY.get() is not None:
        yield
        return
    token = _RUN_INVENTORY.set(OrderedDict())
    try:
        yield
    finally:
        _RUN_INVENTORY.reset(token)


def _run_key(page, kind, *options):
    if _RUN_INVENTORY.get() is None or not isinstance(page, fitz.Page):
        return None
    digest = page_source_digest(page)
    return None if digest is None else (digest, kind, *options)


def _run_read(key):
    if key is None:
        return None
    entries = _RUN_INVENTORY.get()
    if key not in entries:
        return None
    entries.move_to_end(key)
    # In-memory bytes are only produced here; no external pickle is accepted.
    # Reconstruct fresh objects so no downstream mutation leaks into another
    # source reader. Retained memory is bounded by serialized byte length.
    return pickle.loads(entries[key])


def _run_write(key, value):
    if key is None:
        return
    try:
        payload = pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)
    except Exception:
        return
    if len(payload) > _MAX_RUN_BYTES:
        return
    entries = _RUN_INVENTORY.get()
    entries[key] = payload
    entries.move_to_end(key)
    while len(entries) > _MAX_RUN_ENTRIES or sum(map(len, entries.values())) > _MAX_RUN_BYTES:
        entries.popitem(last=False)


def shared_native_words(page):
    """Exact default native word extraction; never substitute OCR words."""
    if not isinstance(page, fitz.Page) or fitz.Page.get_text is not _ORIGINAL_GET_TEXT:
        return tuple(page.get_text("words") or ())
    key = _run_key(page, "native-words")
    cached = _run_read(key)
    if cached is not None:
        return cached
    words = tuple(page.get_text("words") or ())
    _run_write(key, words)
    return words


def shared_native_ocr_image(page, dpi):
    """Reuse an exact full-page render, not an OCR decision or text receipt.

    The caller must still invoke its normal OCR backend for each independent
    DPI; its existing pixel/model/config cache and trust checks remain active.
    Return None for unsupported/oversized inputs so the original reader runs.
    """
    if (not isinstance(page, fitz.Page) or fitz.Page.get_pixmap is not _ORIGINAL_GET_PIXMAP
            or type(dpi) is not int or dpi <= 0):
        return None
    if _RUN_INVENTORY.get() is None:
        return None
    # Avoid retaining a huge raster while a dense CAD geometry pass is live.
    if (float(page.rect.width) * dpi / 72 + 2) * (float(page.rect.height) * dpi / 72 + 2) * 3 > _MAX_RUN_BYTES // 2:
        return None
    key = _run_key(page, "full-page-default-rgb-render", dpi)
    if key is None:
        return None
    from PIL import Image
    raw = _run_read(key)
    if raw is None:
        pix = page.get_pixmap(dpi=dpi)
        mode = "RGB" if pix.n == 3 else ("RGBA" if pix.n == 4 else "L")
        raw = (mode, (pix.width, pix.height), pix.samples)
        _run_write(key, raw)
    return Image.frombytes(*raw)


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
    # Same complete source-page digest also permits bounded reuse across
    # separately opened immutable originals within the current source run.
    run_key = _run_key(page, "ordinary-drawings")
    drawings = _run_read(run_key)
    if drawings is None:
        drawings = tuple(page.get_drawings() or ())
        # Avoid huge transient serializations on the densest pages.
        if len(drawings) <= 120000 and sum(len(row.get("items") or ()) for row in drawings) <= 300000:
            _run_write(run_key, drawings)
    if ((not clean or not doc.is_dirty) and len(drawings) <= _MAX_PATHS
            and sum(len(row.get("items") or ()) for row in drawings) <= _MAX_ITEMS):
        setattr(page, _ATTR, (identity, drawings))
    return drawings
