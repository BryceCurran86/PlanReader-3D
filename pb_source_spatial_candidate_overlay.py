"""Read-only coloured review overlay for unverified original PDF enclosures.

Displays source-backed *candidate* polygons only. Does not modify original PDF,
create physical room authority, or produce wall/floor/customer quantities.
"""
from __future__ import annotations

from collections.abc import Mapping
from io import BytesIO
import math
from typing import Any

import fitz
from PIL import Image, ImageDraw

_CANDIDATES = {"unverified_enclosed_candidate", "interior_enclosed_room"}
_UNRESOLVED = "unresolved_space_candidate"
_UNRESOLVED_COLOR = (171, 112, 0)
_PALETTE = (
    (211, 56, 67), (18, 126, 157), (168, 99, 29),
    (113, 78, 177), (25, 139, 78), (220, 104, 30),
)


def render_unverified_enclosures(
    page: fitz.Page, report: Mapping[str, Any],
) -> bytes | None:
    """Render plan + distinct coloured *unverified* polygons, never billable."""
    if page.rotation != 0:
        return None  # Rotated pages require a separately proven transform.
    rows = tuple(
        rec for rec in (report.get("regions") or ())
        if isinstance(rec, Mapping)
        and not rec.get("measurement_authorized", False)
        and not rec.get("commercial_publishable", False)
        and not rec.get("physical_space_authenticated", False)
        and (
            (rec.get("kind") in _CANDIDATES
             and rec.get("status") in ("candidate", "abstained")
             and rec.get("bounding_native_path_ids"))
            or (rec.get("kind") == _UNRESOLVED
                and rec.get("status") == "abstained"
                and report.get("canonical_trace_model_id")
                and rec.get("region_id")
                and rec.get("measurement_authorized") is False
                and rec.get("commercial_publishable") is False)
        )
    )
    if not rows:
        return None
    rect = page.rect
    if rect.width <= 0 or rect.height <= 0:
        return None
    scale = min(1.5, 1800.0 / max(float(rect.width), float(rect.height)))
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("RGBA")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    drawn = 0

    def points(ring):
        if not isinstance(ring, (list, tuple)):
            return None
        pts = []
        for pair in ring:
            if not isinstance(pair, (tuple, list)) or len(pair) != 2:
                return None
            try:
                x, y = float(pair[0]), float(pair[1])
            except (TypeError, ValueError, OverflowError):
                return None
            if not (math.isfinite(x) and math.isfinite(y)):
                return None
            pixel = ((x - rect.x0) * scale, (y - rect.y0) * scale)
            if not all(math.isfinite(value) for value in pixel):
                return None
            pts.append(pixel)
        return pts if len(set(pts)) >= 3 else None

    for rec in rows:
        pts = points(rec.get("polygon_pdf_pts") or ())
        raw_holes = rec.get("interior_hole_rings_pdf_pts", ())
        if not pts or not isinstance(raw_holes, (list, tuple)):
            continue
        holes = [points(hole) if isinstance(hole, (list, tuple)) else None
                 for hole in raw_holes]
        if any(hole is None for hole in holes):
            # Never fall back to painting the gross shell if a hole is invalid.
            continue
        unresolved = rec.get("kind") == _UNRESOLVED
        color = _UNRESOLVED_COLOR if unresolved else _PALETTE[drawn % len(_PALETTE)]
        # Composite one bounded region at a time: removing a hole from a
        # parent's fill must not erase an independently retained region inside
        # it. Bound the temporary canvas to the page and region, not a second
        # full-page RGBA buffer for every candidate.
        width = max(2, round(2 * scale))
        x0 = max(0, math.floor(min(x for x, _ in pts)) - width)
        y0 = max(0, math.floor(min(y for _, y in pts)) - width)
        x1 = min(image.width, math.ceil(max(x for x, _ in pts)) + width + 1)
        y1 = min(image.height, math.ceil(max(y for _, y in pts)) + width + 1)
        if x0 >= x1 or y0 >= y1:
            continue
        def local(ring):
            return [(x - x0, y - y0) for x, y in ring]
        local_shell = local(pts)
        local_holes = [local(hole) for hole in holes]
        layer = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
        drawer = ImageDraw.Draw(layer)
        if not unresolved:
            drawer.polygon(local_shell, fill=(*color, 48))
            for hole in local_holes:
                drawer.polygon(hole, fill=(0, 0, 0, 0))
        drawer.line(local_shell + [local_shell[0]], fill=(*color, 245), width=width)
        for hole in local_holes:
            drawer.line(hole + [hole[0]], fill=(*color, 245), width=width)
        overlay.alpha_composite(layer, dest=(x0, y0))
        drawn += 1
    if not drawn:
        return None
    result = Image.alpha_composite(image, overlay).convert("RGB")
    buffer = BytesIO()
    result.save(buffer, format="PNG")
    return buffer.getvalue()
