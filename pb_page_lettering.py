"""The lettering on a page, without a copy of every picture on it.

PyMuPDF's own "dict" reading also copies each embedded picture. A sheet drawn as many thousands of small pictures then takes minutes to read
for exactly the same words."""
from __future__ import annotations

from typing import Any

import fitz

WITHOUT_PICTURES = fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES


def page_lettering(page: Any) -> dict[str, Any]:
    """The same blocks, lines and spans as ``page.get_text("dict")``, less the picture blocks (so blocks are numbered without them)."""
    if not isinstance(page, fitz.Page):         # a stand-in for a page takes no reading options
        return page.get_text("dict") or {}
    from pb_shared_native_vector_inventory import lettering_once

    return lettering_once(page, lambda: page.get_text("dict", flags=WITHOUT_PICTURES) or {})
