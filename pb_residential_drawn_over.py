"""The lines a sheet still shows after white shapes are painted over them.

Some offices draw a wall whole and lay a white patch over it where a window or a door goes. The wall lines under the patch are still in the
PDF, and a reader that sees them finds no gap. Here each straight line loses the parts that a white shape painted after it covers.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

from pb_shared_native_vector_inventory import picture_info

WHITE = 0.98
EDGE_PT = 0.35                  # a line along the edge of a patch is half under it, and the patch draws its own edge again
LEAST_LEFT_PT = 0.2
MOST_PATCHES = 2000
LENGTH_MM, DEPTH_MM, TAG_REACH_MM = (450.0, 7000.0), (40.0, 450.0), 1300.0


def _two_triangles(drawing: Mapping[str, Any]):
    """A filled four-sided shape as some drawing programs paint it: two triangles sharing a side, in one path."""
    from shapely.geometry import Polygon

    items = drawing.get("items") or ()
    if len(items) != 6 or any(i[0] != "l" for i in items):
        return None
    halves = [Polygon([(float(i[1][0]), float(i[1][1])) for i in part]) for part in (items[:3], items[3:])]
    if any(not h.is_valid or h.area < 0.2 for h in halves) or halves[0].intersection(halves[1]).area > 0.02 * halves[0].area:
        return None
    whole = halves[0].union(halves[1])
    return whole if whole.geom_type == "Polygon" and whole.area >= 0.97 * whole.minimum_rotated_rectangle.area else None


def _patch(drawing: Mapping[str, Any]):
    """The white shape this path paints, or None."""
    from shapely.geometry import Polygon

    fill = drawing.get("fill")
    if fill is None or min(float(c) for c in fill) < WHITE or (drawing.get("fill_opacity") or 1.0) < WHITE:
        return None
    if (whole := _two_triangles(drawing)) is not None:
        return whole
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
    reach = LENGTH_MM[1] / mm_per_pt

    def close(r) -> bool:
        return any(r[0] <= x + reach and r[2] >= x - reach and r[1] <= y + reach and r[3] >= y - reach for x, y in near)

    patches = []
    for i, d in enumerate(drawings):
        if d.get("fill") is not None and d.get("rect") is not None and close(d["rect"]) and (shape := _patch(d)) is not None and _is_opening_sized(shape, near, mm_per_pt):
            patches.append((i, shape.buffer(EDGE_PT, join_style=2)))
    return _without_covered_lines(drawings, patches, close)


def _without_covered_lines(drawings, patches, close) -> list[Mapping[str, Any]] | None:
    """The paths with each line cut where one of ``patches`` (path number, shape), painted later, lies over it."""
    import fitz
    from shapely.geometry import LineString, box
    from shapely.strtree import STRtree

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


FEWEST_HUNG = 3                 # swings hung at the end of a patch: this office lays patches where its openings go


def _walls_under(shape, before) -> bool:
    """Two level lines run right through under the patch along its length: a wall drawn whole."""
    x0, y0, x1, y1 = shape.bounds
    axis = 0 if x1 - x0 >= y1 - y0 else 1
    lo, hi, b0, b1 = (x0, x1, y0, y1) if axis == 0 else (y0, y1, x0, x1)
    through = {round(at, 1) for ax, at, a, b in before if ax == axis and b0 - 0.1 <= at <= b1 + 0.1 and a <= lo + 0.5 and b >= hi - 0.5}
    return len(through) >= 2 and max(through) - min(through) >= 0.4 * (b1 - b0)


OPAQUE_SHARE = 0.8               # a picture's edge fades out over a dot or two


def white_pictures(page: Any, *, mm_per_pt: float) -> list[tuple[int, Any]]:
    """Pictures of nothing but white, as deep as a wall and as long as an opening, each with its place in the order the sheet is painted.

    Some programs paint their patches as pictures."""
    import fitz
    from shapely.geometry import box

    out, plain = [], {}
    painted = [(k, what[1]) for k, what in enumerate(page.get_bboxlog()) if "image" in what[0]]
    for info in picture_info(page):
        x0, y0, x1, y1 = info["bbox"]
        long, deep = max(x1 - x0, y1 - y0) * mm_per_pt, min(x1 - x0, y1 - y0) * mm_per_pt
        xref = int(info.get("xref") or 0)
        if not xref or not (LENGTH_MM[0] <= long <= LENGTH_MM[1] and DEPTH_MM[0] <= deep <= DEPTH_MM[1]):
            continue
        if xref not in plain:
            pix = fitz.Pixmap(page.parent, xref)
            mask = page.parent.extract_image(xref).get("smask") or 0
            seen = fitz.Pixmap(page.parent, mask).samples if mask else b"\xff"
            solid = sum(v >= 250 for v in seen) >= OPAQUE_SHARE * len(seen)
            pix = fitz.Pixmap(fitz.csRGB, pix) if pix.colorspace is None or pix.colorspace.n != 3 else pix
            plain[xref] = solid and pix.alpha == 0 and min(pix.samples, default=0) >= 250
        at = next((k for k, b in painted if max(abs(u - v) for u, v in zip(b, info["bbox"])) <= 0.5), None)
        if plain[xref] and at is not None:
            out.append((at, box(x0, y0, x1, y1) if page.rotation == 0 else box(*(fitz.Rect(x0, y0, x1, y1) * page.derotation_matrix).normalize())))
    return out


def whole_plan_as_seen(drawings: Sequence[Mapping[str, Any]], swings: Sequence[Any], words: Sequence[Sequence[Any]], *, mm_per_pt: float,
                       pictures: Sequence[Any] = ()) -> list[Mapping[str, Any]] | None:
    """The paths as the sheet shows them, where the office draws walls whole and lays a white patch at every opening; None on any other sheet.

    Such an office gives itself away: door swings hinge at the end of patches that cover both faces of a wall. A patch behind lettering is
    a background for the words, not an opening, and stays out, unless the words are the width of the door itself.
    """
    found: list[tuple[int, Any]] = []
    for i, d in enumerate(drawings):
        if d.get("fill") is None or (shape := _patch(d)) is None:
            continue
        x0, y0, x1, y1 = shape.bounds
        long, deep = max(x1 - x0, y1 - y0) * mm_per_pt, min(x1 - x0, y1 - y0) * mm_per_pt
        on_it = [str(w[4]) for w in words if x0 <= (float(w[0]) + float(w[2])) / 2 <= x1 and y0 <= (float(w[1]) + float(w[3])) / 2 <= y1] if (
            LENGTH_MM[0] <= long <= LENGTH_MM[1] and DEPTH_MM[0] <= deep <= DEPTH_MM[1]) else None
        # "870" on a patch a little longer than that is the door's own width, not words the patch was laid for
        if on_it is not None and all(re.fullmatch(r"\d{3,4}", t) and -30.0 <= long - int(t) <= 200.0 for t in on_it):
            found.append((i, shape))
    found += [(next((k for k, d in enumerate(drawings) if int(d.get("seqno") or 0) > at), len(drawings)), shape) for at, shape in pictures]
    if len(found) < FEWEST_HUNG:
        return None
    level: list[tuple[int, int, float, float, float]] = []
    for i, d in enumerate(drawings):
        if d.get("color") is None or min(float(c) for c in d["color"]) >= WHITE:
            continue
        for item in d.get("items") or ():
            if item[0] == "l":
                a, b = item[1], item[2]
                for ax in (0, 1):
                    if abs(a[1 - ax] - b[1 - ax]) <= 0.1 and abs(a[ax] - b[ax]) * mm_per_pt >= LENGTH_MM[0]:
                        level.append((i, ax, float(a[1 - ax]), min(a[ax], b[ax]), max(a[ax], b[ax])))
    over = [(i, shape) for i, shape in found if _walls_under(shape, [row[1:] for row in level if row[0] < i])]
    reach = 80.0 / mm_per_pt

    def hung(shape) -> bool:
        x0, y0, x1, y1 = shape.bounds
        for a in swings:
            (cx, cy), r = a.centre, a.radius_pt
            if x0 - reach <= cx <= x1 + reach and y0 - reach <= cy <= y1 + reach:
                across = x1 - x0 >= y1 - y0
                at, lo, hi = (cx, x0, x1) if across else (cy, y0, y1)
                if min(abs(at - lo), abs(at - hi)) <= reach and 0.8 * r <= hi - lo <= 2.3 * r:
                    return True
        return False

    if sum(hung(shape) for _i, shape in over) < FEWEST_HUNG:
        return None
    return _without_covered_lines(drawings, [(i, shape.buffer(EDGE_PT, join_style=2)) for i, shape in over], lambda r: True)


def doors_named_on_their_patch(drawings: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]], taken: Sequence[Sequence[float]], *, mm_per_pt: float) -> list[dict[str, Any]]:
    """Each white patch laid across a wall with a door's width printed on it, "870", where no opening was read.

    A leaf drawn as a thin box in the wall beside the patch slides into it. For a sheet known to paint its openings out."""
    from shapely.geometry import box

    level, thin, found = [], [], []
    for i, d in enumerate(drawings):
        if d.get("color") is not None and min(float(c) for c in d["color"]) < WHITE:
            for item in d.get("items") or ():
                if item[0] == "l":
                    a, b = item[1], item[2]
                    for ax in (0, 1):
                        if abs(a[1 - ax] - b[1 - ax]) <= 0.1 and abs(a[ax] - b[ax]) * mm_per_pt >= LENGTH_MM[0]:
                            level.append((i, ax, float(a[1 - ax]), min(a[ax], b[ax]), max(a[ax], b[ax])))
                elif item[0] in ("re", "qu"):
                    r = item[1] if item[0] == "re" else item[1].rect
                    if 15.0 <= min(r.width, r.height) * mm_per_pt <= 60.0 and max(r.width, r.height) * mm_per_pt >= 500.0:
                        thin.append((r.x0, r.y0, r.x1, r.y1))
        if d.get("fill") is not None and (shape := _patch(d)) is not None:
            found.append((i, shape))
    out: list[dict[str, Any]] = []
    for i, shape in found:
        x0, y0, x1, y1 = shape.bounds
        ax = 0 if x1 - x0 >= y1 - y0 else 1
        long, deep = max(x1 - x0, y1 - y0) * mm_per_pt, min(x1 - x0, y1 - y0) * mm_per_pt
        on_it = [str(w[4]) for w in words if x0 <= (float(w[0]) + float(w[2])) / 2 <= x1 and y0 <= (float(w[1]) + float(w[3])) / 2 <= y1]
        if len(on_it) != 1 or not re.fullmatch(r"\d{3,4}", on_it[0]) or not DOOR_WIDE_MM[0] <= int(on_it[0]) <= DOOR_WIDE_MM[1] or not (
                -30.0 <= long - int(on_it[0]) <= 200.0 and DEPTH_MM[0] <= deep <= DEPTH_MM[1]):
            continue
        whole = shape.buffer(EDGE_PT)
        if not _walls_under(shape, [row[1:] for row in level if row[0] < i]) or any(
                box(*b).intersection(whole).area > 0.1 * min(box(*b).area, shape.area) for b in [*taken, *(o["bounds_pdf_pts"] for o in out)]):
            continue
        lo, hi, b0, b1 = (x0, x1, y0, y1) if ax == 0 else (y0, y1, x0, x1)
        slides = any((t[2] - t[0] >= t[3] - t[1]) == (ax == 0) and b0 - 0.3 <= t[1 - ax] and t[3 - ax] <= b1 + 0.3
                     and (t[ax] < lo - 1.0 and t[ax + 2] <= hi - 0.5 * (hi - lo) or t[ax + 2] > hi + 1.0 and t[ax] >= lo + 0.5 * (hi - lo)) and t[ax + 2] >= lo - 2.0 and t[ax] <= hi + 2.0
                     for t in thin)
        out.append({"axis": "horizontal" if ax == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in shape.bounds], "gap_width_mm": float(on_it[0]), "printed_width_mm": float(on_it[0]),
                    "measured_opening_width_mm": round(long, 1), "wall_thickness_mm": round(deep, 1), "glazing_line_count": 0, "inner_line_intervals_pdf_pts": [], "gap_kind": "between_drawn_jambs",
                    "kind": "wall_gap_named_by_width", "opening_category": "cavity_slider" if slides else "door", "detector": "white_patch_with_a_door_width", "label": None, "tag_bound": False,
                    "physical_opening_authenticated": False, "evidence_basis": "patch_over_a_wall_with_the_doors_width_printed_on_it"})
    return out


DOOR_WIDE_MM = (520, 1300)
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


__all__ = ["as_seen", "doors_named_on_their_patch", "frames_with_glass", "whole_plan_as_seen"]
