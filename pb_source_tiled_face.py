"""Tiled wall faces of interior elevations, measured from the faces as drawn.

CAD elevations paint every tiled surface as its own light face and then rule the tile joints on it. The face is already
cut round doors, cabinets and windows, so its drawn area is the visible tile area. A face is only taken as tile when the
sheet says so:

* a vertical figure tagged TILES stands beside it, or stands at the floor line, and equals its height;
* a leader from a note that names TILES ends on it;
* a leader from a SPLASHBACK note ends on it and it is ruled both ways, as tiles are and one sheet of glass is not; or
* it has the joint style and layer of a face proven by one of those on the same sheet, and stands over the same floor
  line as a proven face, so it belongs to an elevation that is known to show tiles.

Lengths use the sheet's single stated scale, and only after printed dimensions on the same sheet agree with it. Heights
run to the floor line the printed heights are measured from. A face no thicker than a tile is a tile seen edge on and is
left out, like anything else that is not proven. Evidence only: no rows here.

A face that is the back of a recess (a shower niche) also says how deep it is, when at least two views of the same sheet
cut through a recess of its size and all of them draw one depth.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional, Sequence

from pb_source_elevation_wall_tile_shadow import (
    MM_TO_PT_AT_FULL_SIZE, _floor_strokes, _lines, _tag, _title, _view_titles, sheet_scale,
)

Rect = tuple[float, float, float, float]
_HEIGHT_TOL = 0.02
_FLOOR_GAP_MM = 15.0                                     # floor covering drawn between the face and the floor line
_EDGE_MM = 20.0                                          # a tile and its bed, seen edge on
_RECESS_MM = 200.0                                       # no deeper than a wall
_VIEW_MM = 3000.0                                        # a face stands within a storey of its own floor line
_FLOOR_BREAK_MM = 300.0                                  # a floor line is drawn in pieces with gaps up to this
_REACH_PT = 110.0                                        # a height figure stands this close to the view it measures


@dataclass(frozen=True)
class TiledFace:
    box: Rect                                            # page points
    title: str
    width_mm: float
    height_mm: float                                     # to the floor line when the face stands on the floor
    area_m2: float
    on_floor: bool
    proof: str                                           # tagged_height | note | splashback_note | same_joints
    floor: Rect                                          # the floor line of its elevation
    scale: int                                           # the proven sheet scale, 1:scale
    tag_boxes: tuple[Rect, ...] = ()                     # the printed TILES heights it answers
    recess_mm: Optional[float] = None                    # depth of the recess it is the back of


@dataclass(frozen=True)
class TiledFaceReading:
    reason: str
    scale: Optional[int] = None
    scale_figures_mm: tuple[float, ...] = ()             # printed figures whose drawn length proves the scale
    faces: tuple[TiledFace, ...] = ()


def _polygon(row):
    from shapely.geometry import Polygon, box

    rings, points = [], []
    for item in row["items"]:
        if item[0] == "re":
            rings.append(box(*item[1]))
            continue
        if item[0] != "l":
            return None
        a, b = tuple(item[1]), tuple(item[2])
        if not points or max(abs(points[-1][0] - a[0]), abs(points[-1][1] - a[1])) > 0.05:
            if len(points) >= 3:
                rings.append(Polygon(points).buffer(0))
            points = [a]
        points.append(b)
    if len(points) >= 3:
        rings.append(Polygon(points).buffer(0))
    shape = None
    for ring in rings:                                   # even-odd: an inner ring is a hole
        shape = ring if shape is None else shape.symmetric_difference(ring)
    return shape if shape is not None and shape.area > 0 else None


def _grey(row) -> bool:
    colour = row.get("color") or ()
    return row["type"] == "s" and len(colour) >= 3 and 0.35 < min(colour[:3]) and max(colour[:3]) < 0.95


def _ruled_faces(drawings):
    """(face, style) of every light face followed at once by its own grey joints."""
    from shapely.geometry import LineString

    out = []
    for i, row in enumerate(drawings):
        fill = row.get("fill") or ()
        if row["type"] != "f" or len(fill) < 3 or min(fill[:3]) < 0.95:
            continue
        joints = []
        for later in drawings[i + 1:]:
            if not _grey(later) or later.get("layer") != row.get("layer"):
                break
            joints.append(later)
        if not joints:
            continue
        face = _polygon(row)
        if face is None:
            continue
        around = face.buffer(0.6)
        lines = [item for joint in joints for item in joint["items"] if item[0] == "l" and item[1] != item[2]]
        if lines and all(around.contains(LineString([tuple(a), tuple(b)])) for _l, a, b in lines):
            first = joints[0]
            out.append((face, (row.get("layer"), round(first.get("width") or 0, 2), tuple(round(c, 2) for c in first["color"][:3]))))
    return out


def _floor_lines(drawings, mm) -> list[tuple[float, float, float]]:
    """(x0, x1, y) of each floor: the heavy dark lines of one floor (covering and slab, drawn in pieces) as one, at the
    lowest of them, which is where the printed heights start."""
    out: list[tuple[float, float, float]] = []
    for line in sorted(set(_floor_strokes(drawings))):
        x0, x1, y = line
        same = [f for f in out if abs(f[2] - y) * mm <= _FLOOR_GAP_MM and (max(x0, f[0]) - min(x1, f[1])) * mm <= _FLOOR_BREAK_MM]
        out = [f for f in out if f not in same]
        out.append((min([x0, *(f[0] for f in same)]), max([x1, *(f[1] for f in same)]), max([y, *(f[2] for f in same)])))
    return sorted(out)


def _recess_depth(drawings, width_mm, height_mm, mm) -> Optional[float]:
    """The one depth at which the sheet cuts a recess of this size: a light rectangle with heavy lines round its back and
    both ends, as high as the recess in an elevation or as wide as it on a plan, either way up. Two views must show it, none may differ."""
    heavy = []
    for row in drawings:
        if row["type"] == "s" and (row.get("width") or 0) >= 0.5 and max((row.get("color") or (1,))[:3]) < 0.3:
            heavy += [(min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y))
                      for kind, a, b in (item for item in row["items"] if item[0] == "l")]

    def edge(x0, y0, x1, y1, share):
        """A heavy line runs along this edge for at least ``share`` of it."""
        tall = y1 - y0 > x1 - x0
        return any((abs(h[0] - x0) < 0.3 and abs(h[2] - x0) < 0.3 and min(h[3], y1) - max(h[1], y0) >= share * (y1 - y0)) if tall
                   else (abs(h[1] - y0) < 0.3 and abs(h[3] - y0) < 0.3 and min(h[2], x1) - max(h[0], x0) >= share * (x1 - x0))
                   for h in heavy)

    cuts = {}
    for row in drawings:
        fill = row.get("fill") or ()
        if row["type"] != "f" or len(fill) < 3 or min(fill[:3]) < 0.95:
            continue
        x0, y0, x1, y1 = row["rect"]
        w, h = (x1 - x0) * mm, (y1 - y0) * mm
        for long, deep, size, upright in ((h, w, height_mm, True), (h, w, width_mm, True), (w, h, width_mm, False)):
            if abs(long - size) > _HEIGHT_TOL * size or not _EDGE_MM < deep <= min(_RECESS_MM, size / 2):
                continue
            sides = ((x0, y0, x0, y1), (x1, y0, x1, y1)) if upright else ((x0, y0, x1, y0), (x0, y1, x1, y1))
            ends = ((x0, y0, x1, y0), (x0, y1, x1, y1)) if upright else ((x0, y0, x0, y1), (x1, y0, x1, y1))
            if any(edge(*s, 0.95) for s in sides) and all(edge(*e, 0.75) for e in ends):
                cuts[(round(x0), round(y0), upright)] = deep
    if len(cuts) < 2 or max(cuts.values()) - min(cuts.values()) > 2.0:
        return None
    return round(sum(cuts.values()) / len(cuts), 1)


def _ruled_both_ways(face, drawings) -> bool:
    """Grey joints run across the face in both directions."""
    x0, y0, x1, y1 = face.bounds
    across = along = False
    for row in drawings:
        if _grey(row):
            for item in row["items"]:
                if item[0] == "l" and all(x0 - 0.6 <= p.x <= x1 + 0.6 and y0 - 0.6 <= p.y <= y1 + 0.6 for p in item[1:3]):
                    a, b = item[1], item[2]
                    across |= abs(a.y - b.y) < 0.1 and abs(a.x - b.x) > 3 and y0 + 2 < a.y < y1 - 2
                    along |= abs(a.x - b.x) < 0.1 and abs(a.y - b.y) > 3 and x0 + 2 < a.x < x1 - 2
    return across and along


def _note_targets(lines, drawings, name="TILES") -> list[tuple[float, float]]:
    """Where the leaders of notes that name ``name`` end. A note that says there is NO such thing is not one."""
    segments = [(tuple(item[1]), tuple(item[2])) for row in drawings
                if row["type"] == "s" and max((row.get("color") or (1,))[:3]) < 0.3
                for item in row["items"] if item[0] == "l"]
    out = []
    for text in lines:
        if text.vertical or text.value is not None or name not in text.text.upper().split():
            continue
        if "NO" in text.text.upper().split() or any(
                t.text.upper() == "NO" and 0 <= text.bbox[1] - t.bbox[1] <= 2 * (text.bbox[3] - text.bbox[1])
                and abs(t.bbox[0] - text.bbox[0]) <= 2 for t in lines):
            continue
        x0, y0, x1, y1 = text.bbox
        middle = (y0 + y1) / 2
        starts = [p for seg in segments for p in seg
                  if abs(p[1] - middle) <= (y1 - y0) / 2 and min(abs(p[0] - x0), abs(p[0] - x1)) <= 4.0]
        for start in sorted(set(starts)):
            seen, frontier = {start}, [start]
            while frontier and len(seen) < 8:
                here = frontier.pop()
                for a, b in segments:
                    for near, far in ((a, b), (b, a)):
                        if max(abs(near[0] - here[0]), abs(near[1] - here[1])) <= 0.3 and far not in seen:
                            seen.add(far)
                            frontier.append(far)
            out.append(max(seen, key=lambda p: (abs(p[0] - start[0]) + abs(p[1] - start[1]), p)))
    return out


def _proven_scale(words, observations) -> tuple[Optional[int], tuple[float, ...]]:
    """The sheet's one stated scale, when at least three different printed lengths are drawn to it and most agree."""
    scale = sheet_scale(words)
    if scale is None:
        return None, ()
    agree, differ = set(), 0
    for seen in observations:
        ends = getattr(seen, "endpoints", None)
        if not ends or not seen.value or seen.value < 300:
            continue
        drawn = max(abs(ends[0][0] - ends[1][0]), abs(ends[0][1] - ends[1][1])) * scale / MM_TO_PT_AT_FULL_SIZE
        if abs(drawn - seen.value) <= 0.01 * seen.value:
            agree.add(float(seen.value))
        else:
            differ += 1
    return (scale, tuple(sorted(agree))) if len(agree) >= 3 and differ < len(agree) else (None, ())


def read_tiled_faces(words: Sequence[Any], drawings: Sequence[Any], observations: Sequence[Any]) -> TiledFaceReading:
    from shapely.geometry import Point

    lines = _lines(words)
    tags = [t for t in lines if t.vertical and t.value is not None and _tag(lines, t) == "TILES"]
    targets = [Point(p) for p in _note_targets(lines, drawings)]
    splash = [Point(p) for p in _note_targets(lines, drawings, "SPLASHBACK")]
    if not tags and not targets and not splash:
        return TiledFaceReading("no_tile_height_or_note")
    scale, figures = _proven_scale(words, observations)
    if scale is None:
        return TiledFaceReading("sheet_scale_not_proven_by_its_printed_lengths")
    mm = scale / MM_TO_PT_AT_FULL_SIZE
    titles, floors = _view_titles(lines), _floor_lines(drawings, mm)
    found = []
    for face, style in _ruled_faces(drawings):
        x0, y0, x1, y1 = face.bounds
        if min(x1 - x0, y1 - y0) * mm <= _EDGE_MM:
            continue
        below = [f for f in floors if -0.1 <= (f[2] - y1) * mm <= _FLOOR_GAP_MM and f[0] <= x0 + 1 and f[1] >= x1 - 1]
        floor = max(below, key=lambda f: f[2], default=None)
        bottom = floor[2] if floor else y1
        height = (bottom - y0) * mm
        near = [t for t in tags if min(abs(t.centre[0] - x0), abs(t.centre[0] - x1)) <= _REACH_PT
                and (y0 - 5 <= t.centre[1] <= bottom + 5 or (floor and 0 <= t.centre[1] - bottom <= 25))]
        near = [t for t in near if abs(height - t.value) <= _HEIGHT_TOL * t.value]
        proof = "tagged_height" if near else "note" if any(face.buffer(0.5).contains(p) for p in targets) else ""
        if not proof and any(face.buffer(0.5).contains(p) for p in splash) and _ruled_both_ways(face, drawings):
            proof, floor, bottom, height = "splashback_note", None, y1, (y1 - y0) * mm   # it stands on a bench
        # the strip between the face and the floor line, as wide as the face is at its foot
        foot = face.intersection(_strip(x0, y1 - 0.5, x1, y1)).area / 0.5 if floor else 0.0
        area = (face.area + foot * (bottom - y1)) * mm * mm / 1e6
        found.append((face, style, proof, floor, height, area, tuple(sorted(t.bbox for t in near))))
    proven = {style for _f, style, proof, *_ in found if proof}
    grounds = sorted({floor for _f, _s, proof, floor, *_ in found if proof and floor})
    faces = []
    for face, style, proof, floor, height, area, answered in found:
        if not proof and style not in proven:
            continue
        b = face.bounds
        under = [g for g in grounds if g[0] <= b[0] + 1 and g[1] >= b[2] - 1 and -0.1 <= (g[2] - b[3]) * mm <= _VIEW_MM]
        if not under and proof == "splashback_note":     # its floor is the longest line below
            wide = [g for g in floors if g[0] <= b[0] + 1 and g[1] >= b[2] - 1 and 0 <= (g[2] - b[3]) * mm <= _VIEW_MM]
            under = [max(wide, key=lambda g: (g[1] - g[0], g[2]))] if wide else []
        if not under:
            continue                                     # no elevation that is known to show tiles
        ground = floor if floor in under else min(under, key=lambda g: g[2])
        view = (ground[0], ground[2] - 1.0, ground[1], ground[2])
        faces.append(TiledFace(
            tuple(round(v, 2) for v in b), _title(titles, (b[0], view[1], b[2], view[3])), round((b[2] - b[0]) * mm, 1),
            round(height, 1), round(area, 4), floor in under, proof or "same_joints", tuple(round(v, 2) for v in view),
            scale, answered,
            None if floor in under else _recess_depth(drawings, (b[2] - b[0]) * mm, height, mm)))
    faces.sort(key=lambda f: (f.box[1], f.box[0], f.box))
    return TiledFaceReading("read" if faces else "no_tiled_face_drawn", scale, figures, tuple(faces))


def _strip(x0, y0, x1, y1):
    from shapely.geometry import box

    return box(x0, y0, x1, y1)


__all__ = ["TiledFace", "TiledFaceReading", "read_tiled_faces"]
