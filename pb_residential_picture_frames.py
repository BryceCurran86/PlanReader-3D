"""Windows and glass doors on a plan that was a picture, known by the frame that is drawn and not by a printed tag.

The glass of a window is drawn as fine lines running the length of an opening, one on each side of it and at least one between them, and the opening
ends against the heavy lines of the wall: the wall's own cut end, a wall that crosses it at a corner, or the next opening in the same wall. Only used
on a sheet redrawn from a picture, where every figure is held for checking anyway.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Sequence

LEAST_MM, MOST_MM = 450.0, 7000.0
THIN_MM, THICK_MM = 70.0, 330.0
ONE_PEN = 1.7                                    # one line read in two pieces can come out this much thicker in one of them
HEAVIER = 1.45                                   # a wall's line against the glass beside it
END_MM = 130.0                                   # from the end of the glass to the wall it stops at
TAG_MM = 700.0
FACE_SHARE = 0.85
GLASS_PEN_PT = 0.75


def _joined(lines: Iterable[tuple[float, float, float, float]], slip: float, gap: float) -> list[list[float]]:
    """[level, from, to, width] of lines that carry on one from another."""
    out: list[list[float]] = []
    for level, lo, hi, width in sorted(lines, key=lambda r: (r[1], r[0])):
        near = [r for r in out if abs(r[0] - level) <= slip and -gap <= lo - r[2] <= gap and max(width, r[3]) <= ONE_PEN * min(width, r[3])]
        last = min(near, key=lambda r: (abs(r[0] - level), abs(lo - r[2])), default=None)
        if last:
            last[3] = (last[3] * (last[2] - last[1]) + width * (hi - lo)) / max(last[2] - last[1] + hi - lo, 1e-6)
            last[2] = max(last[2], hi)
        else:
            out.append([level, lo, hi, width])
    return out


def _meet(m: Sequence[float], n: Sequence[float]) -> bool:
    return all(min(m[2 + k], n[2 + k]) - max(m[k], n[k]) > 0.3 * min(m[2 + k] - m[k], n[2 + k] - n[k]) for k in (0, 1))


def frames_in_redrawn_walls(segments: Sequence[tuple], *, mm_per_pt: float, words: Sequence[Any], tags: Sequence[tuple[Any, str]],
                            region_of_interest=None, taken: Sequence[Sequence[float]] = ()) -> list[dict[str, Any]]:
    """``segments`` are (width, axis, level, lo, hi, ...) as the gap reading gives them; ``tags`` pairs a pattern with what it names."""
    pt = 1.0 / mm_per_pt
    segments = [s for s in segments if s[0] > 0.0]                # the edge of a fill is not a pen stroke
    found: list[tuple[float, int, tuple[float, float, float, float], int, bool]] = []
    for axis in (0, 1):
        along = _joined(((s[2], s[3], s[4], s[0]) for s in segments if s[1] == axis), 20.0 * pt, 40.0 * pt)
        across = [s for s in segments if s[1] != axis]
        heavy_along = [s for s in segments if s[1] == axis]
        fine = [r for r in along if r[3] <= GLASS_PEN_PT]
        panes_of = [q for q in fine if not any(
            t[1 - axis] - 20 * pt <= q[0] <= t[3 - axis] + 20 * pt and min(q[2], t[2 + axis]) - max(q[1], t[axis]) > 0.5 * (q[2] - q[1]) for t in taken)]
        runs: set[tuple[float, float, float, float, float, int]] = set()
        for a in along:
            for b in along:
                if not THIN_MM <= (b[0] - a[0]) * mm_per_pt <= THICK_MM or min(a[3], b[3]) > GLASS_PEN_PT:
                    continue
                pen = min(a[3], b[3])
                inside = sorted((r for r in panes_of if a[0] + 12.0 * pt < r[0] < b[0] - 12.0 * pt and r[3] <= HEAVIER * pen), key=lambda r: r[1])
                span: list[float] = []
                for r in [*inside, None]:                         # the panes, one after another or beside each other, make one opening
                    if r is not None and span and r[1] - span[1] <= 90.0 * pt:
                        span[1], span[2] = max(span[1], r[2]), span[2] + 1
                        continue
                    if span and LEAST_MM <= (span[1] - span[0]) * mm_per_pt <= MOST_MM:
                        runs.add((a[0], b[0], span[0], span[1], pen, int(span[2])))
                    span = [r[1], r[2], 1] if r is not None else []
        for a0, b0, lo, hi, pen, panes in sorted(runs):
            a, b = (a0,), (b0,)
            solid = sorted(r[0] for r in along if r[3] >= HEAVIER * pen and a0 - 200.0 * pt <= r[0] <= b0 + 200.0 * pt and min(r[2], hi) - max(r[1], lo) >= 0.6 * (hi - lo))
            if solid and solid[-1] - solid[0] >= 40.0 * pt:    # the wall carries on past it on both faces: a door in its pocket, or a leaf, shelf or shower beside it
                continue
            faces = [sum(max(0.0, min(r[2], hi) - max(r[1], lo)) for r in along if abs(r[0] - face) <= 20.0 * pt) for face in (a0, b0)]
            glass = [sum(max(0.0, min(r[2], hi) - max(r[1], lo)) for r in fine if abs(r[0] - face) <= 20.0 * pt) for face in (a0, b0)]
            if min(faces) < FACE_SHARE * (hi - lo) or max(glass) < FACE_SHARE * (hi - lo):
                continue

            def wall_at(end: float, way: int) -> float | None:
                """Where the wall stands that the glass stops at."""
                ends = [s[2] for s in across                  # the cut end of the wall, or the wall that crosses at a corner
                        if s[0] >= HEAVIER * pen and -30.0 * pt <= way * (s[2] - end) <= END_MM * pt and min(s[4], b[0]) - max(s[3], a[0]) >= 0.5 * (b[0] - a[0])]
                if ends:
                    return min(ends, key=lambda v: abs(v - end))
                beyond = sum(any(s[0] >= HEAVIER * pen and abs(s[2] - face) <= 40.0 * pt and s[3] - 30 * pt <= end + way * END_MM * pt <= s[4] + 30 * pt
                               for s in heavy_along) for face in (a[0], b[0])) == 2
                return end if beyond else None

            def opening_at(end: float) -> bool:
                edge = end
                for t in taken:
                    t0, t1, s0, s1 = t[axis], t[2 + axis], t[1 - axis], t[3 - axis]
                    if min(abs(t0 - edge), abs(t1 - edge)) <= END_MM * pt and min(s1, b[0]) - max(s0, a[0]) >= 0.4 * (b[0] - a[0]):
                        return True
                return False

            def in_line(end: float, way: int) -> bool:
                """The wall the opening stands in, going on past this end with both its faces."""
                near, far = sorted((end + way * 20.0 * pt, end + way * (END_MM + 80.0) * pt))
                return all(any(s[0] >= HEAVIER * pen and abs(s[2] - face) <= 60.0 * pt and min(s[4], far) - max(s[3], near) >= 70.0 * pt for s in heavy_along)
                           for face in (a[0], b[0]))

            walls = (wall_at(lo, -1), wall_at(hi, 1))
            if walls == (None, None) or not all(w is not None or opening_at(e) for w, e in zip(walls, (lo, hi))):
                continue
            lo, hi = (e if w is None else w for w, e in zip(walls, (lo, hi)))
            box = (lo, a[0], hi, b[0]) if axis == 0 else (a[0], lo, b[0], hi)
            found.append((hi - lo, axis, box, panes, in_line(lo, -1) or in_line(hi, 1)))
    out: list[dict[str, Any]] = []
    for size, axis, box, panes, in_a_wall in sorted(found, key=lambda r: (-r[0], r[2])):
        if any(_meet(box, t) for t in [*taken, *(r["bounds_pdf_pts"] for r in out)]):
            continue
        if region_of_interest is not None:
            x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            if not (region_of_interest[0] <= x <= region_of_interest[2] and region_of_interest[1] <= y <= region_of_interest[3]):
                continue
        label, kind = _tag_beside(box, axis, words, tags, TAG_MM * pt)
        if label is None and not in_a_wall:
            continue                                              # fine lines between two walls that cross them: a shelf, a bath, a bench
        out.append({
            "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
            "gap_width_mm": round(size * mm_per_pt, 1), "wall_thickness_mm": round((box[3 - axis] - box[1 - axis]) * mm_per_pt, 1),
            "glazing_line_count": 2 + panes, "inner_line_intervals_pdf_pts": [], "gap_kind": "glazed", "label": label, "tag_bound": label is not None,
            "opening_category": kind or "window", "evidence_basis": "frame_drawn_in_the_wall_of_a_picture",
        })
    return out


def _tag_beside(box: Sequence[float], axis: int, words: Sequence[Any], tags: Sequence[tuple[Any, str]], reach: float) -> tuple[Any, Any]:
    """The nearest printed tag that stands beside the opening, between its ends."""
    best = None
    for word in words or ():
        text = re.sub(r"[\s-]", "", str(word[4]).upper())
        kind = next((k for rule, k in tags if rule.fullmatch(text)), None)
        at = ((float(word[0]) + float(word[2])) / 2, (float(word[1]) + float(word[3])) / 2)
        if kind is None or not box[axis] - 0.1 * reach <= at[axis] <= box[2 + axis] + 0.1 * reach:
            continue
        off = max(box[1 - axis] - at[1 - axis], at[1 - axis] - box[3 - axis], 0.0)
        if off <= reach and (best is None or off < best[0]):
            best = (off, text, kind)
    return (best[1], best[2]) if best else (None, None)


PENS_PT = (0.7, 0.5, 0.35, 0.25, 0.15)
GAPS_MM = (0.0, 120.0, 250.0)
NEARLY_ALL, MOST_OF_THEM = 0.9, 0.8
FEWEST_OPENINGS = 5


def _share_held(envelope: Any, openings: Sequence[Any], mm_per_pt: float) -> float:
    """How many of the doors and windows stand in or on the traced outline."""
    from shapely.geometry import box

    from pb_residential_wall_envelope import outline_shape

    shape = outline_shape(envelope)
    boxes = [o["bounds_pdf_pts"] for o in openings if len(o.get("bounds_pdf_pts") or ()) == 4]
    if shape is None or not boxes:
        return 0.0
    near = shape.buffer(300.0 / mm_per_pt)
    return sum(near.contains(box(*b).centroid) for b in boxes) / len(boxes)


def outline_round_the_openings(traced: Any, drawings: Sequence[Any], openings: Sequence[Any], regions: Sequence[Any], *, mm_per_pt: float,
                               region_of_interest=None, room_names: Sequence[tuple[float, float]] = ()) -> Any:
    """On a picture, the outer wall that takes in the doors and windows read: a line that runs round one cupboard is not the house.

    A picture thins some lines and breaks others, so each pen is tried and small gaps are bridged. Of the lines that take them in, the tightest is the
    wall: a looser one has gone out round a deck or a roof."""
    from pb_residential_wall_envelope import trace_exterior_wall_envelope

    if len(openings) < FEWEST_OPENINGS or _share_held(traced, openings, mm_per_pt) >= MOST_OF_THEM:
        return traced
    held: list[tuple[bool, float, int, Any]] = []
    for pen in PENS_PT:
        for gap in GAPS_MM:
            other = trace_exterior_wall_envelope(
                drawings, mm_per_pt=mm_per_pt, openings=openings, regions=regions, region_of_interest=region_of_interest, heavy_wall_stroke_pt=pen,
                without_attachments=True, room_names=room_names, gap_reach_mm=gap)
            share = _share_held(other, openings, mm_per_pt) if other.get("status") == "CANDIDATE" else 0.0
            if share >= MOST_OF_THEM:
                held.append((share < NEARLY_ALL, float(other["footprint_area_m2"]), len(held), dict(other, wall_stroke_pt=pen)))
    if held:
        return min(held, key=lambda h: h[:3])[3]
    if traced.get("status") != "CANDIDATE" or _share_held(traced, openings, mm_per_pt) >= 0.5:
        return traced
    return {k: v for k, v in dict(traced, status="ABSTAINED", reason="doors_and_windows_outside_traced_envelope").items()
            if k not in ("outer_ring_pdf_pts", "other_outer_rings_pdf_pts", "perimeter_m", "footprint_area_m2", "bbox_m")}


BESIDE_A_ROOM_MM = 380.0
ACROSS_A_BREAK_MM = 450.0
WALL_PEN_PT = 0.45
LEAST_HOUSE_M2 = 20.0


def outline_round_the_rooms(traced: Any, drawings: Sequence[Any], openings: Sequence[Any], regions: Sequence[Any], solid_walls: Sequence[Any] = (), *,
                            mm_per_pt: float) -> Any:
    """On a picture whose outer wall is too broken to follow: the rooms read, the wall ink beside them and their openings, taken as one shape.

    Only when nothing else gave an outline. It follows the outer face wherever that is drawn, and the room's own edge where it is not."""
    import math

    from shapely.geometry import LineString, Polygon, box
    from shapely.ops import unary_union

    from pb_residential_wall_envelope import _indoor_space

    if traced.get("status") == "CANDIDATE":
        return traced
    pt = 1.0 / mm_per_pt
    rooms = _indoor_space(regions, openings, mm_per_pt)
    if rooms.is_empty or rooms.area * (mm_per_pt / 1000.0) ** 2 < LEAST_HOUSE_M2:
        return traced
    beside = rooms.buffer(BESIDE_A_ROOM_MM * pt, join_style=2)
    ink = [w.intersection(beside) for w in solid_walls if w.intersects(beside)]
    for d in drawings:
        if d.get("color") is None or float(d.get("width") or 0.0) < WALL_PEN_PT:
            continue
        for it in d.get("items") or ():
            if it[0] == "l" and math.hypot(it[2].x - it[1].x, it[2].y - it[1].y) >= 200.0 * pt:
                line = LineString([(it[1].x, it[1].y), (it[2].x, it[2].y)])
                if line.intersects(beside):
                    ink.append(line.intersection(beside).buffer(0.2))
    ink += [b for o in openings if len(o.get("bounds_pdf_pts") or ()) == 4 and (b := box(*o["bounds_pdf_pts"])).intersects(beside)]
    half = ACROSS_A_BREAK_MM / 2.0 * pt
    whole = unary_union([rooms, *ink]).buffer(half, join_style=2).buffer(-2.0 * half, join_style=2).buffer(half, join_style=2)
    parts = [Polygon(g.exterior).simplify(40.0 * pt) for g in getattr(whole, "geoms", [whole]) if not g.is_empty]
    parts = sorted((g for g in parts if g.area * (mm_per_pt / 1000.0) ** 2 >= LEAST_HOUSE_M2 / 2.0), key=lambda g: -g.area)
    if not parts or parts[0].area * (mm_per_pt / 1000.0) ** 2 < LEAST_HOUSE_M2:
        return traced
    m = mm_per_pt / 1000.0
    rings = [[[round(x, 3), round(y, 3)] for x, y in g.exterior.coords] for g in parts]
    x0, y0, x1, y1 = parts[0].bounds
    out = dict(traced, status="CANDIDATE", reason=None, basis="rooms_and_the_wall_ink_beside_them_on_a_picture", outer_ring_pdf_pts=rings[0],
               perimeter_m=round(sum(g.length for g in parts) * m, 3), footprint_area_m2=round(sum(g.area for g in parts) * m * m, 3),
               bbox_m=[round((x1 - x0) * m, 3), round((y1 - y0) * m, 3)])
    if len(rings) > 1:
        out["other_outer_rings_pdf_pts"] = rings[1:]
    return out


def openings_by_the_rooms(openings: Sequence[Any], regions: Sequence[Any], *, mm_per_pt: float) -> list[Any]:
    """The openings, less any frame without a tag that stands clear of every space traced: part of a dimension line, a gate or a title block."""
    from shapely.geometry import Polygon, box

    spaces = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions if len(r.get("polygon_pdf_pts") or ()) >= 3]
    if not spaces:
        return list(openings)
    return [o for o in openings if o.get("evidence_basis") != "frame_drawn_in_the_wall_of_a_picture" or o.get("label")
            or min(s.distance(box(*o["bounds_pdf_pts"])) for s in spaces) * mm_per_pt <= BESIDE_A_ROOM_MM]


__all__ = ["frames_in_redrawn_walls", "openings_by_the_rooms", "outline_round_the_openings", "outline_round_the_rooms"]
