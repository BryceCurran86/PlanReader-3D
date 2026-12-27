"""The lines a sheet still shows after white shapes are painted over them.

Some offices draw a wall whole and lay a white patch over it where a window or a door goes. The wall lines under the patch are still in the
PDF, and a reader that sees them finds no gap. Here each straight line loses the parts that a white shape painted after it covers.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

WHITE = 0.98
EDGE_PT = 0.35                  # a line along the edge of a patch is half under it, and the patch draws its own edge again
LEAST_LEFT_PT = 0.2
MOST_PATCHES = 2000
LENGTH_MM, DEPTH_MM, TAG_REACH_MM = (450.0, 7000.0), (40.0, 450.0), 1300.0


def _patch(drawing: Mapping[str, Any]):
    """The white shape this path paints, or None."""
    from shapely.geometry import Polygon

    fill = drawing.get("fill")
    if fill is None or min(float(c) for c in fill) < WHITE or (drawing.get("fill_opacity") or 1.0) < WHITE:
        return None
    ring: list[tuple[float, float]] = []
    for item in drawing.get("items") or ():
        if item[0] == "re" and len(drawing["items"]) == 1:
            r = item[1]
            return Polygon([(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)])
        if item[0] != "l":
            return None
        a, b = (float(item[1][0]), float(item[1][1])), (float(item[2][0]), float(item[2][1]))
        if ring and max(abs(ring[-1][0] - a[0]), abs(ring[-1][1] - a[1])) > 0.05:
            return None                                     # several shapes in one path: which parts are holes is not plain
        ring += [b] if ring else [a, b]
    if len(ring) < 4:
        return None
    shape = Polygon(ring)
    return shape if shape.is_valid and shape.area > 0.5 else None


def _is_opening_sized(shape, near, mm_per_pt: float) -> bool:
    """A patch as deep as a wall and as long as a window or a door, or two round a corner, standing beside one of the tags."""
    from shapely.geometry import Point

    x0, y0, x1, y1 = shape.bounds
    long, deep = max(x1 - x0, y1 - y0) * mm_per_pt, 2.0 * shape.area / shape.length * mm_per_pt
    if not (LENGTH_MM[0] <= long <= LENGTH_MM[1] and DEPTH_MM[0] <= deep <= DEPTH_MM[1]):
        return False
    return any(shape.distance(Point(x, y)) * mm_per_pt <= TAG_REACH_MM and (x0 <= x <= x1 or y0 <= y <= y1) for x, y in near)


def as_seen(drawings: Sequence[Mapping[str, Any]], near: Sequence[tuple[float, float]], *, mm_per_pt: float) -> list[Mapping[str, Any]] | None:
    """The same paths, one for one, without the line parts under a patch beside one of the tags at ``near``; None when no patch covers a line."""
    import fitz
    from shapely.geometry import LineString, box
    from shapely.strtree import STRtree

    reach = LENGTH_MM[1] / mm_per_pt

    def close(r) -> bool:
        return any(r[0] <= x + reach and r[2] >= x - reach and r[1] <= y + reach and r[3] >= y - reach for x, y in near)

    patches = []
    for i, d in enumerate(drawings):
        if d.get("fill") is not None and d.get("rect") is not None and close(d["rect"]) and (shape := _patch(d)) is not None and _is_opening_sized(shape, near, mm_per_pt):
            patches.append((i, shape.buffer(EDGE_PT, join_style=2)))
    if not patches or len(patches) > MOST_PATCHES:
        return None
    tree = STRtree([p for _, p in patches])
    out: list[Mapping[str, Any]] = []
    changed = False
    for i, d in enumerate(drawings):
        if d.get("color") is None or d.get("rect") is None or not close(d["rect"]) or not any(it[0] == "l" for it in d.get("items") or ()):
            out.append(d)
            continue
        items, cut = [], False
        for item in d["items"]:
            if item[0] != "l":
                items.append(item)
                continue
            line = LineString([(item[1][0], item[1][1]), (item[2][0], item[2][1])])
            over = [patches[int(k)][1] for k in tree.query(box(*line.bounds).buffer(0.1)) if patches[int(k)][0] > i]
            left = line
            for shape in over:
                left = left.difference(shape)
            if not over or abs(left.length - line.length) < 0.05:
                items.append(item)
                continue
            cut = True
            for part in getattr(left, "geoms", [left]):
                if part.length >= LEAST_LEFT_PT:
                    a, b = part.coords[0], part.coords[-1]
                    items.append(("l", fitz.Point(*a), fitz.Point(*b)))
        changed = changed or cut
        out.append({**d, "items": items} if cut else d)
    return out if changed else None


GLASS_SHARE, SASH_SHARE = 0.9, 0.6     # a sash drawn as a thin rectangle stops short of the frame; it counts where the schedule gives the width


def frames_with_glass(drawings: Sequence[Mapping[str, Any]], tags: Mapping[str, tuple[float, float]], *, mm_per_pt: float,
                      widths: Mapping[str, float] | None = None) -> list[dict[str, Any]]:
    """The white frame beside a tag with glass drawn along it from end to end: a window that has no wall end at a corner.

    A tag takes the frame nearest to it, and only one that no other tag stands nearer to. Where the schedule gives the tag its width in
    ``widths``, the frame has to be that wide: an older window may still lie in the file under the one that was drawn over it.
    """
    from shapely.geometry import Point

    pt = 1.0 / mm_per_pt
    frames: dict[tuple, dict[str, Any]] = {}
    for i, d in enumerate(drawings):
        if d.get("fill") is None or (shape := _patch(d)) is None or not _is_opening_sized(shape, list(tags.values()), mm_per_pt):
            continue
        x0, y0, x1, y1 = shape.bounds
        axis = 0 if x1 - x0 >= y1 - y0 else 1
        lo, hi, b0, b1 = (x0, x1, y0, y1) if axis == 0 else (y0, y1, x0, x1)
        if (b1 - b0) * mm_per_pt > DEPTH_MM[1]:
            continue
        glass = sash = False
        for later in drawings[i + 1:]:
            if later.get("color") is None or not (r := later.get("rect")) or r[0] > x1 or r[2] < x0 or r[1] > y1 or r[3] < y0:
                continue
            for item in later.get("items") or ():
                if item[0] == "re":
                    r = item[1]
                    p, q = (r.x0, r.x1) if axis == 0 else (r.y0, r.y1)
                    inner = any(b0 + 0.3 < v < b1 - 0.3 for v in ((r.y0, r.y1) if axis == 0 else (r.x0, r.x1)))
                    sash = sash or (inner and SASH_SHARE * (hi - lo) <= q - p <= hi - lo + 0.3 and p >= lo - 0.3)
                if item[0] != "l":
                    continue
                a, b = item[1], item[2]
                if abs(a[1 - axis] - b[1 - axis]) <= 0.1 and b0 + 0.3 < a[1 - axis] < b1 - 0.3:
                    p, q = sorted((a[axis], b[axis]))
                    glass = glass or min(q, hi) - max(p, lo) >= GLASS_SHARE * (hi - lo)
        if glass or sash:
            frames[tuple(round(v, 1) for v in shape.bounds)] = {"shape": shape, "axis": axis, "span": (lo, hi), "band": (b0, b1), "glass": glass}
    near = {}
    for tag, (x, y) in tags.items():
        wide = float((widths or {}).get(tag) or 0.0)
        beside = [(f["shape"].distance(Point(x, y)), k) for k, f in frames.items() if f["span"][0] <= (x, y)[f["axis"]] <= f["span"][1]
                  and (f["glass"] if not wide else abs((f["span"][1] - f["span"][0]) * mm_per_pt - wide) <= max(60.0, 0.06 * wide))]
        if beside and min(beside)[0] <= TAG_REACH_MM * pt:
            near[tag] = min(beside)
    out = []
    for tag, (away, key) in sorted(near.items()):
        if any(k == key and (d, t) < (away, tag) for t, (d, k) in near.items() if t != tag):
            continue
        f = frames[key]
        out.append({
            "axis": "horizontal" if f["axis"] == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in f["shape"].bounds],
            "gap_width_mm": round((f["span"][1] - f["span"][0]) * mm_per_pt, 1), "wall_thickness_mm": round((f["band"][1] - f["band"][0]) * mm_per_pt, 1),
            "glazing_line_count": 1, "inner_line_intervals_pdf_pts": [], "gap_kind": "glazed", "label": tag, "tag_bound": True,
            "opening_category": "window", "evidence_basis": "white_frame_with_glass_beside_its_tag",
        })
    return out


__all__ = ["as_seen", "frames_with_glass"]
