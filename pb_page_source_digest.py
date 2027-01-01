"""A digest of everything a PDF page is drawn from.

Reading a rotated page makes PyMuPDF rewrite its /Rotate value and put it back, which leaves the open document marked
as edited. "Not edited" is then no longer a usable sign that a page is unchanged, so nothing worked out from a rotated
sheet could be kept. This digest looks at the page instead: its geometry, its content stream and every object reachable
from its resources, read from the open document as it is now. Two pages with one digest are drawn from the same source;
any edit to the content, a font, a form or an image gives another digest. Pages it cannot describe completely have none.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Optional

import fitz

_REFERENCE = re.compile(r"(\d+) \d+ R")
_PAGE_OBJECT = re.compile(r"/Type\s*/Pages?\b")
_MAX_OBJECTS = 4000
_MAX_STREAM_BYTES = 16_000_000


def has_optional_content(page: Any) -> bool:
    """Visibility can change without altering source bytes or marking the PDF dirty."""
    doc = getattr(page, "parent", None)
    try:
        return doc is None or doc.is_closed or doc.xref_get_key(doc.pdf_catalog(), "OCProperties")[0] != "null"
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return True


def layers_showing(page: Any) -> Optional[bytes]:
    """Digest of every layer the document has and whether it shows now; None when that cannot be read.

    A layer is switched either in the reader, which its own list of switches shows, or by editing the file's settings.
    """
    try:
        doc = page.parent
        return hashlib.sha256(repr((doc.get_ocgs(), doc.get_layer(), doc.get_layers(), doc.layer_ui_configs())).encode("utf-8", "surrogatepass")).digest()
    except Exception:  # noqa: BLE001 - whatever the reader cannot tell leaves the page unidentified
        return None


def page_source_digest(page: Any) -> Optional[bytes]:
    """Digest of page source, or None when completeness or live visibility is unknown."""
    if not isinstance(page, fitz.Page) or has_optional_content(page):
        return None
    return _source_digest(page)


def layered_source_digest(page: Any) -> Optional[bytes]:
    """Digest of the source of a page in a file with layers, its layers as they show now included."""
    showing = layers_showing(page) if isinstance(page, fitz.Page) else None
    source = None if showing is None else _source_digest(page)
    return None if source is None else hashlib.sha256(source + showing).digest()


def _source_digest(page: Any) -> Optional[bytes]:
    document = getattr(page, "parent", None)
    try:
        if document is None or document.is_closed or not document.is_pdf or page.xref <= 0:
            return None
        # Annotations and form fields are drawn too, from outside the content and resources read here.
        if page.first_annot is not None or page.first_widget is not None:
            return None
        entries = [document.xref_get_key(page.xref, key) for key in ("Contents", "Resources", "Group")]
        if entries[1][0] not in ("dict", "xref"):
            return None  # inherited or missing resources
        entries.append(document.xref_get_key(document.pdf_catalog(), "OCProperties"))
        digest = hashlib.sha256(repr((
            page.number, page.rotation, tuple(page.rect), tuple(page.mediabox), tuple(page.cropbox), entries,
        )).encode("utf-8"))
        pending = [int(xref) for _kind, text in entries for xref in _REFERENCE.findall(text)]
        seen: set[int] = set()
        stream_bytes = 0
        while pending:
            xref = pending.pop()
            if xref in seen:
                continue
            seen.add(xref)
            text = document.xref_object(xref, compressed=True)
            if len(seen) > _MAX_OBJECTS or _PAGE_OBJECT.search(text):
                return None
            digest.update(f"{xref}:{len(text)}:{text}".encode("utf-8", "surrogatepass"))
            if document.xref_is_stream(xref):
                raw = document.xref_stream_raw(xref) or b""
                stream_bytes += len(raw)
                if stream_bytes > _MAX_STREAM_BYTES:
                    return None
                digest.update(b"%d:" % len(raw))
                digest.update(raw)
            pending.extend(int(item) for item in _REFERENCE.findall(text))
        return digest.digest()
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None


__all__ = ["has_optional_content", "layered_source_digest", "layers_showing", "page_source_digest"]
