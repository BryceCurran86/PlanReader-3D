"""Plans given as pictures: a phone photo, a screenshot or a scan saved as PNG, JPG, TIFF, WEBP, BMP, GIF or HEIC.

A picture becomes a one-sheet PDF (a TIFF may hold several) that goes through the same reading as any scanned sheet. Nothing is measured here:
a photo is turned upright, cut to the paper and laid flat, and its shadows are evened out. The picture itself is never changed.
"""
from __future__ import annotations

import io
from hashlib import sha256
from pathlib import Path
from typing import Any, Optional

LEAST_PX = 900
PICTURE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".heic", ".heif")
A3_LONG_PT, ISO_RATIO = 1190.55, 2.0 ** 0.5
ISO_LONG_PT = (841.89, 1190.55, 1683.78, 2383.94, 3370.39)      # A4 to A0
MOST_PIXELS, MOST_SHEETS = 60_000_000, 60
PAPER_SHARE = (0.25, 0.97)        # of the photo: less is a label on a table, more is a picture with no table round it


def is_picture(path: str | Path) -> bool:
    return Path(path).suffix.lower() in PICTURE_SUFFIXES


def _frames(data: bytes) -> list[Any]:
    from PIL import Image, ImageOps, ImageSequence

    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except ImportError:
        pass
    try:
        picture = Image.open(io.BytesIO(data))
        many = picture.format == "TIFF"
        out = []
        for frame in ImageSequence.Iterator(picture):
            if frame.width * frame.height > MOST_PIXELS:
                raise ValueError("This picture is too large to read. Save it at a smaller size, or as a PDF.")
            dpi = frame.info.get("dpi")
            upright = ImageOps.exif_transpose(frame)
            if upright.mode in ("RGBA", "LA", "PA") or "transparency" in upright.info:
                clear = upright.convert("RGBA")
                paper = Image.new("RGBA", clear.size, "white")
                paper.alpha_composite(clear)
                upright = paper
            out.append((upright.convert("RGB"), dpi))
            if not many:
                break
            if len(out) > MOST_SHEETS:
                raise ValueError("This picture file has too many pages. Save it as a PDF.")
        return out
    except (OSError, SyntaxError) as exc:
        raise ValueError("This picture could not be opened. If it came from an iPhone, save it as a JPG or a PDF and add it again.") from exc


def _paper(rgb: Any) -> Optional[Any]:
    """The four corners of the sheet of paper in a photo, clockwise from the top left, or None when the picture is the sheet itself."""
    import cv2
    import numpy as np

    high, wide = rgb.shape[:2]
    k = 900.0 / max(high, wide)
    small = cv2.resize(rgb, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    grey = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_RGB2GRAY), (7, 7), 0)
    edge = np.concatenate([grey[:6].ravel(), grey[-6:].ravel(), grey[:, :6].ravel(), grey[:, -6:].ravel()])
    level, mask = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if float((edge > level).mean()) > 0.5:                 # paper runs to the edges: a scan or a screenshot
        return None
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
    shapes, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not shapes:
        return None
    best = cv2.convexHull(max(shapes, key=cv2.contourArea))
    share = cv2.contourArea(best) / float(small.shape[0] * small.shape[1])
    if not PAPER_SHARE[0] <= share <= PAPER_SHARE[1]:
        return None
    for give in (0.01, 0.02, 0.03, 0.05):
        four = cv2.approxPolyDP(best, give * cv2.arcLength(best, True), True)
        if len(four) == 4 and cv2.contourArea(four) >= 0.93 * cv2.contourArea(best):
            p = four.reshape(4, 2).astype(np.float32) / k
            total, apart = p.sum(axis=1), p[:, 0] - p[:, 1]
            return np.array([p[total.argmin()], p[apart.argmax()], p[total.argmax()], p[apart.argmin()]], np.float32)
    return None


def _laid_flat(rgb: Any, corners: Any) -> Any:
    import cv2
    import numpy as np

    a, b, c, d = corners
    side = lambda p, q: float(np.hypot(*(p - q)))
    wide, high = max(side(a, b), side(d, c)), max(side(b, c), side(a, d))
    ratio = max(wide, high) / min(wide, high)
    if abs(ratio / ISO_RATIO - 1.0) <= 0.12:               # seen at a slant a sheet looks shorter than it is: A-size paper has one shape
        if wide >= high:
            high = wide / ISO_RATIO
        else:
            wide = high / ISO_RATIO
    w, h = int(round(wide)), int(round(high))
    to = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], np.float32)
    return cv2.warpPerspective(rgb, cv2.getPerspectiveTransform(corners, to), (w, h), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))


def _evenly_lit(rgb: Any) -> Any:
    """Shadow and tint taken out, so paper is white all over. A picture that is white already is left as it is."""
    import cv2
    import numpy as np

    k = 600.0 / max(rgb.shape[:2])
    small = cv2.resize(rgb, None, fx=min(1.0, k), fy=min(1.0, k), interpolation=cv2.INTER_AREA)
    paper = cv2.medianBlur(cv2.dilate(small, np.ones((9, 9), np.uint8)), 31)
    if float(np.percentile(paper, 5)) >= 243.0:
        return rgb
    light = cv2.resize(paper, (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_LINEAR).astype(np.float32)
    return np.clip(rgb.astype(np.float32) * 250.0 / np.maximum(light, 40.0), 0, 255).astype(np.uint8)


def _sheet_size(wide: int, high: int, dpi: Any) -> tuple[float, float]:
    """Points the sheet measures. The picture's own resolution is believed only when it gives a real paper size; otherwise the sheet is taken as A3
    and its scale has to come from the sizes printed on the plan."""
    long, short = max(wide, high), min(wide, high)
    size = A3_LONG_PT
    try:
        own = long / float(dpi[0]) * 72.0
        size = next((s for s in ISO_LONG_PT if abs(own / s - 1.0) <= 0.01 and abs(long / short / ISO_RATIO - 1.0) <= 0.02), A3_LONG_PT)
    except (TypeError, ValueError, ZeroDivisionError, IndexError):
        pass
    return (size, size * short / long) if wide >= high else (size * short / long, size)


def picture_as_pdf(data: bytes) -> bytes:
    """The picture as a PDF, the same bytes every time for the same picture."""
    import fitz
    import numpy as np
    from PIL import Image

    out = fitz.open()
    for frame, dpi in _frames(data):
        rgb = np.asarray(frame)
        if max(rgb.shape[:2]) < LEAST_PX:
            raise ValueError("This picture is too small to read a plan from. Use one at least 1,500 pixels wide.")
        corners = _paper(rgb)
        if corners is not None:
            rgb, dpi = _laid_flat(rgb, corners), None
        rgb = _evenly_lit(rgb)
        high, wide = rgb.shape[:2]
        if max(high, wide) < LEAST_PX:
            raise ValueError("This picture is too small to read a plan from. Use one at least 1,500 pixels wide.")
        packed = io.BytesIO()
        Image.fromarray(rgb).save(packed, "PNG", optimize=False)
        page = out.new_page(width=_sheet_size(wide, high, dpi)[0], height=_sheet_size(wide, high, dpi)[1])
        page.insert_image(page.rect, stream=packed.getvalue())
    out.set_metadata({})
    return out.tobytes(garbage=3, deflate=True, no_new_id=True)


def pdf_of_picture(path: str | Path) -> Path:
    """The PDF made from a picture, kept beside it and named by the picture's own content."""
    path = Path(path)
    data = path.read_bytes()
    made = path.parent / "from_pictures" / f"{sha256(data).hexdigest()}.pdf"
    if not made.is_file():
        pdf = picture_as_pdf(data)
        made.parent.mkdir(exist_ok=True)
        part = made.with_suffix(".part")
        part.write_bytes(pdf)
        part.replace(made)
    return made


__all__ = ["PICTURE_SUFFIXES", "is_picture", "pdf_of_picture", "picture_as_pdf"]
