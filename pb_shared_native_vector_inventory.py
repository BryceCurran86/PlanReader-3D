"""Shared ordinary native drawing extraction for read-only source consumers.

Only real PDF page objects are eligible. Cache lifetime follows the
page, never a process-global document key. In a document with layers the key
also holds which layers show, as that can change without a PDF edit.
Independent verification and extended clip enumeration remain separate.
Consumers must not mutate rows.
"""
from __future__ import annotations

import fitz
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
import os
import pickle
import zlib

from pb_page_source_digest import has_optional_content, layered_source_digest, layers_showing, page_source_digest

_ATTR = "_pb_shared_ordinary_vector_inventory"
_MAX_PATHS = 20000
_MAX_ITEMS = 100000
_ORIGINAL_GET_DRAWINGS = fitz.Page.get_drawings
_ORIGINAL_GET_TEXT = fitz.Page.get_text
_ORIGINAL_GET_PIXMAP = fitz.Page.get_pixmap
_RUN_INVENTORY = ContextVar("source_run_native_inventory", default=None)
_MAX_RUN_BYTES = 32 * 1024 * 1024
_ROOMY_RUN_BYTES = 192 * 1024 * 1024
_ROOMY_FREE_BYTES = 2 * 1024 * 1024 * 1024
_RUN_BYTES = ContextVar("source_run_native_bytes", default=_MAX_RUN_BYTES)
_MAX_RUN_ENTRIES = 64
_RUN_TEXT = ContextVar("source_run_native_text", default=None)
_MAX_TEXT_ENTRIES = 600
_MAX_TEXT_ITEMS = 60000
_RUN_LETTERING = ContextVar("source_run_native_lettering", default=None)
_MAX_LETTERING_BYTES = 48 * 1024 * 1024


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
    # A dense drawing set is larger than the small-server bound; with memory to spare it is decoded once, not per pass.
    from pb_parallel_ocr_reads import usable_memory_bytes

    roomy = usable_memory_bytes() >= _ROOMY_FREE_BYTES
    bytes_token = _RUN_BYTES.set(_ROOMY_RUN_BYTES if roomy else _MAX_RUN_BYTES)
    token = _RUN_INVENTORY.set(OrderedDict())
    text_token = _RUN_TEXT.set({})
    lettering_token = _RUN_LETTERING.set({})
    try:
        yield
    finally:
        _RUN_LETTERING.reset(lettering_token)
        _RUN_TEXT.reset(text_token)
        _RUN_INVENTORY.reset(token)
        _RUN_BYTES.reset(bytes_token)


def _run_key(page, kind, *options):
    if _RUN_INVENTORY.get() is None or not isinstance(page, fitz.Page):
        return None
    digest = _layered_identity(page) if has_optional_content(page) else page_source_digest(page)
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
    if len(payload) > _RUN_BYTES.get():
        return
    entries = _RUN_INVENTORY.get()
    entries[key] = payload
    entries.move_to_end(key)
    while len(entries) > _MAX_RUN_ENTRIES or sum(map(len, entries.values())) > _RUN_BYTES.get():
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


def _unedited_file_page(page):
    """(file, size, modified, page) of a page whose document was opened from disk and not edited since."""
    doc = getattr(page, "parent", None)
    try:
        if doc is None or doc.is_closed or doc.is_dirty or doc.stream is not None or not doc.name:
            return None
        stat = os.stat(doc.name)
        return os.path.abspath(doc.name), stat.st_size, stat.st_mtime_ns, page.number, page.rotation, tuple(page.rect)
    except (AttributeError, OSError, RuntimeError, ValueError):
        return None


def _layered_identity(page):
    """What tells a page of a file with layers from every other, its layers as they show now included; None when unknown."""
    showing = layers_showing(page)
    if showing is None:
        return None
    on_disk = _unedited_file_page(page)
    return (on_disk, showing) if on_disk is not None else layered_source_digest(page)


def _identity(page, *, file_first: bool):
    if has_optional_content(page):
        return _layered_identity(page)
    if file_first:
        return _unedited_file_page(page) or page_source_digest(page)
    return page_source_digest(page) or _unedited_file_page(page)


def lettering_once(page, read):
    """``read()``, a page's detailed lettering, once per page in a source run. Every caller gets a copy of its own."""
    store = _RUN_LETTERING.get()
    if store is None or not isinstance(page, fitz.Page) or fitz.Page.get_text is not _ORIGINAL_GET_TEXT:
        return read()
    identity = _identity(page, file_first=True)
    if identity is None:
        return read()
    payload = store.get(identity)
    if payload is not None:
        return pickle.loads(zlib.decompress(payload))
    value = read()
    payload = zlib.compress(pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL), 1)
    if sum(map(len, store.values())) + len(payload) <= _MAX_LETTERING_BYTES:
        store[identity] = payload
    return value


def once_per_page(page, kind, compute):
    """``compute()`` once per page and ``kind`` in a source run; every caller gets its own independent copy.

    ``kind`` must name everything besides the page that the result depends on. Outside a run, with a replaced page
    reader, or for a page that cannot be identified, ``compute`` simply runs.
    """
    store = _RUN_TEXT.get()
    if (store is None or not isinstance(page, fitz.Page) or fitz.Page.get_text is not _ORIGINAL_GET_TEXT
            or fitz.Page.get_drawings is not _ORIGINAL_GET_DRAWINGS):
        return compute()
    identity = _identity(page, file_first=False)
    if identity is None:
        return compute()
    payload = store.get((identity, kind))
    if payload is not None:
        return pickle.loads(payload)
    value = compute()
    try:
        payload = pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)
    except Exception:
        return value
    kept = sum(len(p) for p in store.values() if isinstance(p, bytes))
    if len(store) < _MAX_TEXT_ENTRIES and kept + len(payload) <= _MAX_RUN_BYTES:
        store[(identity, kind)] = payload
    return value


_ORIGINAL_GET_IMAGE_INFO = fitz.Page.get_image_info


def picture_info(page):
    """``page.get_image_info(xrefs=True)`` once per page in a source run.

    Finding each picture's number means decoding and hashing every picture on the sheet, which is slow on a shaded
    elevation. The numbers belong to one copy of the file, so the page's own list of them is part of the key.
    """
    if not isinstance(page, fitz.Page) or fitz.Page.get_image_info is not _ORIGINAL_GET_IMAGE_INFO:
        return page.get_image_info(xrefs=True)
    listed = tuple(page.get_images(full=True))
    if not listed:
        return page.get_image_info(xrefs=True)       # nothing to hash
    kind = ("picture-info", page.rotation, tuple(page.rect), listed)
    return once_per_page(page, kind, lambda: page.get_image_info(xrefs=True))


def page_text(page, option="text"):
    """``page.get_text(option)`` for "text", "words" or "blocks", read once per page in a source run.

    Keyed by the page's own source digest, so separately opened copies of one original share it and an edited page
    never does. Signed forms have no digest; their unedited file on disk identifies them. Otherwise, and outside a
    run, it is the plain call. Lists are fresh on every call.
    """
    store = _RUN_TEXT.get()
    if (store is None or option not in ("text", "words", "blocks") or not isinstance(page, fitz.Page)
            or fitz.Page.get_text is not _ORIGINAL_GET_TEXT):
        return page.get_text(option)
    identity = _identity(page, file_first=True)
    if identity is None:
        return page.get_text(option)
    found = store.get((identity, option))
    if found is None:
        value = page.get_text(option)
        found = value if isinstance(value, str) else tuple(value)
        if len(store) < _MAX_TEXT_ENTRIES and (isinstance(found, str) or len(found) <= _MAX_TEXT_ITEMS):
            store[(identity, option)] = found
    return found if isinstance(found, str) else list(found)


def shared_native_ocr_image(page, dpi):
    """Reuse an exact full-page render, not an OCR decision or text receipt.

    The caller must still invoke its normal OCR backend for each independent
    DPI; its existing pixel/model/config cache and trust checks remain active.
    Return None for unsupported/oversized inputs so the original reader runs.
    """
    if (not isinstance(page, fitz.Page) or fitz.Page.get_pixmap is not _ORIGINAL_GET_PIXMAP
            or type(dpi) is not int or dpi <= 0):
        return None
    if _RUN_INVENTORY.get() is None or has_optional_content(page):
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
    layered = eligible and has_optional_content(page)
    clean = eligible and not layered and not doc.is_dirty and page.rotation == 0
    if layered:
        identity = _layered_identity(page)
    elif clean:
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
