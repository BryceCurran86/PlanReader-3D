"""Room names a reading of the whole sheet missed, read again close up.

Where the lettering is drawn as shapes, only a picture of it can be read, and tiles, fittings or falls drawn through a name can hide it
at the size a whole sheet is read at. Each space closed by walls with no name in it is looked at by itself."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import fitz
import numpy as np

LEAST_M2, MOST_M2 = 1.5, 80.0
LOOK_AT_MOST, SURE = 16, 0.95
DPI, MOST_PIXELS = 250, 2400.0


def names_read_close_up(page: Any, cells: Sequence[Any], names: Sequence[tuple[str, float, float]], pattern: Any, engine: Any, *, mm_per_pt: float) -> list[tuple[str, float, float]]:
    """(name, x, y) for closed spaces nothing was read in. One name is taken from a space, and only when it stands wholly inside."""
    from shapely.geometry import Point

    from pb_residential_room_cells import printed_room_names

    if engine is None:
        return []
    m2 = (mm_per_pt / 1000.0) ** 2
    empty = [c for c in cells if LEAST_M2 <= c.area * m2 <= MOST_M2 and not any(c.contains(Point(x, y)) for _n, x, y in names)]
    empty = [c for c in empty if not any(o is not c and o.area < c.area and c.contains(o.representative_point()) for o in cells)]
    if len(empty) > LOOK_AT_MOST:
        return []
    found = []
    for c in sorted(empty, key=lambda g: -g.area):
        view = fitz.Rect(*c.bounds) * page.rotation_matrix & page.rect
        if view.is_empty:
            continue
        zoom = min(DPI / 72.0, MOST_PIXELS / max(view.width, view.height))
        seen = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=view, alpha=False)
        if not seen.width or not seen.height:
            continue
        read = engine(np.frombuffer(seen.samples, dtype=np.uint8).reshape(seen.height, seen.width, seen.n))
        boxes = getattr(read, "boxes", None)
        words = []
        for text, corners, sure in zip(getattr(read, "txts", None) or (), boxes if boxes is not None else (), getattr(read, "scores", None) or (), strict=False):
            if float(sure) >= SURE:
                xs, ys = [(seen.x + float(p[0])) / zoom for p in corners], [(seen.y + float(p[1])) / zoom for p in corners]
                words.append((min(xs), min(ys), max(xs), max(ys), str(text)))
        here = []
        for name, x, y in printed_room_names(words, pattern):
            at = fitz.Point(x, y) * page.derotation_matrix
            if c.contains(Point(at.x, at.y)) and pattern.fullmatch(name):
                here.append((name, float(at.x), float(at.y)))
        if len({n for n, _x, _y in here}) == 1:
            found.append(here[0])
    return found


__all__ = ["names_read_close_up"]
