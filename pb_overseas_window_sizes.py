"""Window sizes lettered beside each window in lines, not text: "24x48" along the wall, width by height in inches.

Only the strip beside the window is read, turned so that it reads level. The size is taken where its width is the window's as drawn;
with none, or two that differ, the window is left without a height.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any

BESIDE_PT, ALONG_PT = 50.0, 12.0
WIDTH_AGREES_MM, HEIGHTS_IN = 30.0, (12, 120)
_SIZE_RE = re.compile(r"(?<![\d.])(\d{2,3})\s*[xX×]\s*(\d{2,3})(?![\d.])")


def _strip(page: Any, bounds: Sequence[float], turned: bool) -> list[str]:
    import fitz
    import numpy as np
    from pb_parallel_ocr_reads import shared_reader

    side = (BESIDE_PT, ALONG_PT) if turned else (ALONG_PT, BESIDE_PT)
    x0, y0, x1, y1 = bounds
    pix = page.get_pixmap(dpi=200, clip=fitz.Rect(x0 - side[0], y0 - side[1], x1 + side[0], y1 + side[1]))
    seen = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width * pix.n].reshape(pix.height, pix.width, pix.n)[:, :, :3]
    got = shared_reader()(np.ascontiguousarray(np.rot90(seen, -1) if turned else seen))       # lettering up a wall reads from the bottom
    return [str(t) for t in (getattr(got, "txts", None) or ())]


def with_printed_sizes(openings: Sequence[Mapping[str, Any]], page: Any, page_index: int, *,
                       read: Callable[[Any, Sequence[float], bool], list[str]] = _strip) -> list:
    """``openings``, each window read by the outside wall's own pen with the height printed beside it. All others are as they were."""
    from pb_overseas_outer_openings import BY_ITS_OWN_PEN

    out = []
    for o in openings or ():
        if o.get("detector") == BY_ITS_OWN_PEN and o.get("opening_category") == "window" and not (o.get("height_mm") or o.get("opening_height_mm")):
            wide = float(o["measured_opening_width_mm"])
            sizes = {(int(w), int(h)) for text in read(page, o["bounds_pdf_pts"], o["axis"] == "vertical") for w, h in _SIZE_RE.findall(text)}
            high = {h for w, h in sizes if abs(w * 25.4 - wide) <= WIDTH_AGREES_MM and HEIGHTS_IN[0] <= h <= HEIGHTS_IN[1]}
            if len(high) == 1:
                mm = round(high.pop() * 25.4, 1)
                o = dict(o, height_mm=mm, height_evidence={"height_mm": mm, "height_source": "size_printed_beside_the_opening", "height_page_index": page_index})
        out.append(o)
    return out


__all__ = ["with_printed_sizes"]
