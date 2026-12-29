"""Source OCR glyph fastpath for architectural plans with outlined vector lettering.

When an architectural PDF has CAD-outlined fonts or rasterized labels, native
``page.get_text("words")`` returns only title blocks or margin disclaimers.
This module extracts candidate printed words using the existing RapidOCRBackend
and normalizes them into the standard ``page.get_text("words")`` format:
``(x0, y0, x1, y1, text, block_no, line_no, word_no)``.

It never creates physical walls or authorizes takeoff quantities.
"""

from __future__ import annotations

import io
import math
import re
from typing import Any

from PIL import Image

from pb_portable_raster_ocr_authority import RapidOCRBackend
from pb_shared_native_vector_inventory import shared_native_words, shared_native_ocr_image

_ARCH_KEYWORD = re.compile(
    r"^(?:bed|bedroom|living|bath|bathroom|ens|ensuite|kitchen|meals|dining|family|lounge|"
    r"garage|entry|porch|patio|alfresco|balcony|terrace|wip|wir|robe|l'dry|laundry|wc|pwd|study|"
    r"w[- ]?\d+[a-z]*|sd[- ]?\d+|d[- ]?\d+|asw|aw|sgd|stacker)$",
    re.IGNORECASE,
)


def get_source_words_with_glyph_fastpath(
    page: Any,
    *,
    page_index: int = -1,
    dpi: int = 150,
) -> tuple[tuple[float, float, float, float, str, int, int, int], ...]:
    """Return native source words or RapidOCR-extracted glyph lines when native text lacks plan callouts.

    If the page already contains native architectural keywords (e.g. 3Laurel),
    native words are returned directly with zero OCR overhead.
    If native words lack room/window callouts and RapidOCR is available, OCR words
    are extracted and appended.
    """
    try:
        raw_words = shared_native_words(page)
        native_words: list[tuple[float, float, float, float, str, int, int, int]] = [
            (
                float(w[0]),
                float(w[1]),
                float(w[2]),
                float(w[3]),
                str(w[4]),
                int(w[5]),
                int(w[6]),
                int(w[7]),
            )
            for w in raw_words
            if len(w) >= 8 and all(map(math.isfinite, (w[0], w[1], w[2], w[3])))
        ]
    except (AttributeError, KeyError, IndexError, TypeError, ValueError, OSError):
        native_words = []

    has_arch_words = any(
        _ARCH_KEYWORD.match(w[4].strip()) for w in native_words
    )
    if has_arch_words:
        return tuple(native_words)

    backend = RapidOCRBackend()
    if not backend.is_available():
        return tuple(native_words)

    # Use the shared OCR backend and its model/cache safeguards. A second
    # independently rendered resolution must agree before a line can influence
    # preview geometry. Keep the entire observed line; do not invent token boxes.
    from pb_source_vector_outlined_text_ocr_shadow import normalize_outlined_token

    def rendered(render_dpi):
        img = shared_native_ocr_image(page, render_dpi)
        if img is None:
            pix = page.get_pixmap(dpi=render_dpi)
            try:
                if all(hasattr(pix, name) for name in ("samples", "n", "width", "height")):
                    mode = "RGB" if pix.n == 3 else ("RGBA" if pix.n == 4 else "L")
                    img = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
                else:
                    img = Image.open(io.BytesIO(pix.tobytes("png")))
            finally:
                del pix
        return img

    def read_side_by_side(scales):
        """Both renders at once where the host can; ``read_lines`` finds each under its own pixels and still judges it."""
        images = []
        try:
            images += [rendered(scale) for scale in scales]
            backend.preread_lines(images, dpi=list(scales))
        except Exception:  # noqa: BLE001 - speed only: each render is read in turn below
            pass
        finally:
            for img in images:
                img.close()

    def read_lines(render_dpi):
        with rendered(render_dpi) as img:
            lines = backend.extract_lines(img, dpi=render_dpi)
        valid = []
        for line in lines:
            text = normalize_outlined_token(line.text)
            bb = line.bbox_pt
            if (not text or line.confidence is None or line.confidence < .65
                    or bb is None or len(bb) != 4 or not all(map(math.isfinite, bb))
                    or bb[2] <= bb[0] or bb[3] <= bb[1]):
                continue
            # Raster coordinates follow the displayed page, native text uses
            # unrotated coordinates. Convert before comparing to source ink.
            if getattr(page, "rotation", 0):
                import fitz
                r = fitz.Rect(*bb) * page.derotation_matrix
                bb = tuple(r)
            valid.append((text, tuple(bb)))
        return valid

    def overlaps(a, b):
        intersection = max(0., min(a[2], b[2])-max(a[0], b[0])) * max(0., min(a[3], b[3])-max(a[1], b[1]))
        return intersection / min((a[2]-a[0])*(a[3]-a[1]), (b[2]-b[0])*(b[3]-b[1])) >= .65

    try:
        closer = max(dpi + 72, int(dpi * 1.5))
        if hasattr(backend, "preread_lines"):
            read_side_by_side((dpi, closer))
        first = read_lines(dpi)
        if not first:
            return tuple(native_words)
        second = read_lines(closer)
    except (AttributeError, RuntimeError, OSError, ValueError, TypeError, ImportError):
        return tuple(native_words)
    ocr_words = []
    for text, bb in first:
        matches = [(t, b) for t, b in second if overlaps(bb, b)]
        # Reject competing reads and ambiguous spatial matches in either render.
        if len(matches) != 1 or matches[0][0] != text:
            continue
        if sum(overlaps(b, matches[0][1]) for _, b in first) != 1:
            continue
        if any(overlaps(bb, w[:4]) for w in native_words if w[2] > w[0] and w[3] > w[1]):
            continue
        idx = len(native_words) + len(ocr_words)
        ocr_words.append((*bb, text, 0, idx, idx))
    return tuple(native_words + ocr_words)
