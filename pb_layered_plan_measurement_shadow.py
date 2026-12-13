"""Shadow: measure a layered CAD floor plan from its own wall layers and printed sizes.

When a drawing names its wall layers, the architect has already said which ink is wall. The topology path ignores
that and treats every line pair (floor tiles, joinery, symbols) as a possible wall. This module reads only:

* wall bodies: solid dark fills on a layer whose name states a wall (``pb_source_layer_roles``);
* wall ends: a short edge of the merged wall outline with a convex corner at both ends. The strip from a wall end to
  the next wall body is an interruption of that wall;
* printed opening sizes beside an interruption. The scale is the one ratio at which several different printed sizes
  equal their interruptions (the same proof ``pb_opening_label_aperture_reconciliation`` uses). A size is accepted only
  when it fits one interruption and that interruption fits no other size;
* rooms: the regions closed by wall bodies and accepted openings. Unproven interruptions stay open, so spaces joined
  by one are reported as ONE region that names all of them. A region that reaches the outside is not a room;
* ceiling height: the printed figure whose dimension line runs from the floor level mark to the ceiling level mark,
  and only when every such figure in the document agrees.

Every length runs to the wall bodies as drawn (often the stud frame); linings are not deducted.

Nothing is assumed: no default height, no nearest label, no title-block scale. Everything returned is CANDIDATE
evidence for review (``commercial_projection_allowed`` is False) and no live path imports it.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
import math
import re
from statistics import median
from typing import Any, Callable, Optional, Sequence

from pb_native_balanced_area_table import BALANCED, read_balanced_area_table
from pb_opening_label_aperture_reconciliation import FRAME_ALLOWANCE_MM, OpeningGap, SheetScale, _scale
from pb_source_layer_roles import WALL_ROLE_AMBIGUOUS, source_wall_layer_role

SCHEMA_VERSION = "1.0.0"
_JOIN_PT = 0.15                 # representation noise between abutting wall bodies
_DARK = 0.15
_FLOOR_MARKS = frozenset({"FFL", "SSL", "FLOOR"})
# a floor finish as printed on its own line under a room name
_FLOOR_FINISHES = frozenset({"TILES", "TILE", "VINYL", "CARPET", "CONCRETE", "TIMBER", "LAMINATE", "HYBRID", "EPOXY"})
_CEILING_MARKS = frozenset({"FCL", "CEILING", "CL"})

PointRing = tuple[tuple[float, float], ...]
PolygonRings = tuple[PointRing, ...]


@dataclass(frozen=True)
class CeilingHeightWitness:
    page_no: int
    height_mm: float
    figure_word: tuple
    dimension_line: tuple[float, float, float, float]
    ceiling_words: tuple[tuple, ...]
    floor_words: tuple[tuple, ...]


@dataclass(frozen=True)
class PlanOpening:
    label_text: str
    kind: Optional[str]
    box: tuple[float, float, float, float]
    gap_mm: float
    width_mm: float
    height_mm: Optional[float]
    wall_role: str


@dataclass(frozen=True)
class PlanWall:
    """One straight run of wall, through its own openings, as the named layers draw it."""

    wall_id: str
    role: str
    thickness_mm: float
    length_m: float                                  # end to end, openings included
    openings: tuple[str, ...]                        # printed sizes of the openings in it
    opening_only: bool                               # an opening between two crossing walls: only its head is wall
    box: tuple[float, float, float, float]
    gross_face_m2: Optional[float] = None            # one side; length x printed ceiling height
    net_face_m2: Optional[float] = None              # less its openings, when every one of them has a height


@dataclass(frozen=True)
class PlanRoom:
    names: tuple[str, ...]
    area_m2: float
    perimeter_m: float
    opening_width_m: float
    sides_mm: Optional[tuple[float, float]]          # a plain rectangle only
    sides_printed: bool                              # both sides also appear as printed figures on the sheet
    box: tuple[float, float, float, float] = ()      # page points
    floor_finishes: tuple[str, ...] = ()             # finish words printed inside the region
    floor_finish_drawn: Optional[str] = None         # no word inside, but the floor pattern of every room that says so
    opens_to: tuple[str, ...] = ()                   # names of the rooms on the other side of its openings
    wall_face_gross_m2: Optional[float] = None       # perimeter x printed ceiling height
    wall_face_openings_m2: Optional[float] = None
    wall_face_net_m2: Optional[float] = None

    @property
    def floor_finish(self) -> Optional[str]:
        return self.floor_finishes[0] if len(self.floor_finishes) == 1 else None if self.floor_finishes else self.floor_finish_drawn

    @property
    def where(self) -> str:
        return " / ".join(self.names) or ("Unnamed space off " + ", ".join(self.opens_to) if self.opens_to else "Unnamed space")


@dataclass(frozen=True)
class LayeredPlanMeasurement:
    status: str                                      # measured | abstained
    reason: str
    page_no: int
    scale: Optional[SheetScale] = None
    wall_plan_area_m2: dict = field(default_factory=dict)
    wall_run_m: dict = field(default_factory=dict)   # role -> {frame thickness in mm: metres of wall, openings excluded}
    enclosed_m2: tuple[float, ...] = ()              # outside face to outside face, per building outline
    outside_face_m: tuple[float, ...] = ()           # per outline, without the stretch facing another outline
    ceiling_height_mm: Optional[float] = None
    ceiling_height_pages: tuple[int, ...] = ()
    printed_area_checks: tuple[dict, ...] = ()       # outlines compared with the sheet's own area table
    openings: tuple[PlanOpening, ...] = ()
    unmatched_labels: tuple[str, ...] = ()
    open_interruptions: int = 0
    rooms: tuple[PlanRoom, ...] = ()
    walls: tuple[PlanWall, ...] = ()
    commercial_projection_allowed: bool = False
    schema_version: str = SCHEMA_VERSION
    # per room, the index in ``enclosed_m2`` of the one closed building outline it lies in, or -1. Not in to_dict(),
    # so the review output stays as it was; only the opt-in building ceiling totals read it.
    room_buildings: tuple[int, ...] = ()
    # Retain actual producer-owned boundaries and the vertical source witness
    # for the ceiling issuer. These are not a second room graph or public
    # measurement schema; the legacy shadow review shape stays unchanged.
    room_rings_pdf_pts: tuple[PolygonRings, ...] = ()
    building_rings_pdf_pts: tuple[PolygonRings, ...] = ()
    ceiling_height_witnesses: tuple[CeilingHeightWitness, ...] = ()

    def totals(self) -> dict:
        """Sums of what was measured, each with how many members could not be."""
        kinds = {}
        for o in self.openings:
            row = kinds.setdefault(o.kind or "size_without_a_kind", {"count": 0, "width_m": 0.0, "area_m2": 0.0, "without_height": 0})
            row["count"] += 1
            row["width_m"] = round(row["width_m"] + o.width_mm / 1000.0, 3)
            if o.height_mm is None:
                row["without_height"] += 1
            else:
                row["area_m2"] = round(row["area_m2"] + o.width_mm * o.height_mm / 1e6, 3)
        finishes = {}
        for room in self.rooms:
            key = (room.floor_finish if room.floor_finish
                   else "two_finishes_in_one_region" if room.floor_finishes else "no_finish_printed")
            finishes[key] = round(finishes.get(key, 0.0) + room.area_m2, 3)
        net = [r.wall_face_net_m2 for r in self.rooms if r.wall_face_net_m2 is not None]
        return {
            "openings": dict(sorted(kinds.items())),
            # each printed size of the sheet found at exactly one interruption: the count covers every PRINTED size
            "every_printed_size_placed": bool(self.openings) and not self.unmatched_labels,
            "walls": sum(not w.opening_only for w in self.walls),
            "openings_filling_the_space_between_two_walls": sum(w.opening_only for w in self.walls),
            "walls_gross_one_side_m2": (round(sum(w.gross_face_m2 for w in self.walls), 3)
                                        if self.ceiling_height_mm else None),
            "walls_net_one_side_m2": (round(sum(w.net_face_m2 for w in self.walls if w.net_face_m2 is not None), 3)
                                      if self.ceiling_height_mm else None),
            "walls_without_net": sum(w.net_face_m2 is None for w in self.walls),
            "rooms": len(self.rooms),
            "room_floor_m2": round(sum(r.area_m2 for r in self.rooms), 3),
            "floor_by_printed_finish_m2": dict(sorted(finishes.items())),
            # every floor-to-ceiling figure of the set agrees, so each room has one flat ceiling over its floor
            "flat_ceiling_m2": round(sum(r.area_m2 for r in self.rooms), 3) if self.ceiling_height_mm else None,
            "room_wall_face_net_m2": round(sum(net), 3) if net else None,
            "rooms_without_net_wall_face": len(self.rooms) - len(net),
        }

    def to_dict(self) -> dict:
        own = asdict(self)
        own.pop("room_buildings")
        own.pop("room_rings_pdf_pts")
        own.pop("building_rings_pdf_pts")
        own.pop("ceiling_height_witnesses")
        return {**own, "totals": self.totals()}


def _dark(color) -> bool:
    return color is not None and len(color) > 0 and max(color) <= _DARK


def wall_bodies(drawings: Sequence[dict]) -> dict[str, list]:
    """Solid dark fills per stated wall role. A layer naming both external and internal states neither."""
    from shapely.geometry import Polygon, box

    out: dict[str, list] = {}
    for row in drawings:
        role = source_wall_layer_role(row.get("layer"))
        if role is None or role == WALL_ROLE_AMBIGUOUS or "f" not in str(row.get("type") or "") or not _dark(row.get("fill")):
            continue
        points = []
        for item in row["items"]:
            if item[0] == "re":
                r = item[1]
                out.setdefault(role, []).append(box(r.x0, r.y0, r.x1, r.y1))
            elif item[0] == "qu":
                q = item[1]
                out.setdefault(role, []).append(Polygon([q.ul, q.ur, q.lr, q.ll]))
            elif item[0] == "l":
                if not points or math.dist(points[-1], tuple(item[1])) > 1e-3:
                    points.append(tuple(item[1]))
                points.append(tuple(item[2]))
        if len(points) >= 4:
            shape = Polygon(points)
            out.setdefault(role, []).append(shape if shape.is_valid else shape.buffer(0))
    return {role: [s for s in shapes if s.area > 0] for role, shapes in out.items() if shapes}


def _printed_area_check(measured_m2: float, table) -> dict:
    """The one printed row, or pair of rows, within 0.5 percent of a measured outline. A check only, never a value."""
    from itertools import combinations

    rows = [(row.label, float(row.amount_m2)) for row in table.rows]
    hits = [group for n in (1, 2) for group in combinations(rows, n)
            if abs(sum(v for _l, v in group) - measured_m2) <= 0.005 * measured_m2]
    agreed = hits[0] if len(hits) == 1 else ()
    return {"measured_m2": measured_m2, "printed_rows": [label for label, _v in agreed],
            "printed_m2": round(sum(v for _l, v in agreed), 3) if agreed else None, "agrees": bool(agreed)}


def _runs_by_thickness(shapes, mm: float) -> dict[str, float]:
    """Metres of wall per frame thickness (to 10 mm): the plan area drawn in that thickness over the thickness."""
    from shapely.ops import unary_union

    groups: dict[int, list] = {}
    for shape in shapes:
        groups.setdefault(int(round(_thickness(shape) * mm / 10.0)) * 10, []).append(shape)
    whole = sum(s.area for s in shapes)
    runs = {}
    for size, group in sorted(groups.items()):
        area = unary_union(group).area
        if size > 0 and area >= 0.02 * whole:
            runs[str(size)] = round(area * mm / size * mm / 1000.0, 2)
    return runs


def _swings(drawings) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """End points of every drawn arc that could be a door swing."""
    out = []
    for row in drawings:
        curves = [item for item in row["items"] if item[0] == "c"]
        if curves and row.get("type") in {"s", "fs"}:
            a, b = curves[0][1], curves[-1][4]
            out.append(((a.x, a.y), (b.x, b.y)))
    return out


def _door_swings_across(gap_box, width_pt: float, thickness: float, swings) -> bool:
    """An arc of exactly the printed width, hinged at one end of the interruption and closing at the other.

    Doors are drawn open at 90 degrees or part way, so any sweep from 30 to 95 degrees counts; the arc's two ends must
    both lie one door width from the same hinge."""
    k = 0 if gap_box[2] - gap_box[0] >= gap_box[3] - gap_box[1] else 1
    for a, b in swings:
        chord = math.dist(a, b)
        if not 0.5 * width_pt <= chord <= 1.5 * width_pt:     # 2 r sin(half sweep), 30 to 95 degrees
            continue
        mid, rise = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), math.sqrt(max(width_pt ** 2 - (chord / 2) ** 2, 0.0))
        across = (-(b[1] - a[1]) / chord * rise, (b[0] - a[0]) / chord * rise)
        for hinge in ((mid[0] + across[0], mid[1] + across[1]), (mid[0] - across[0], mid[1] - across[1])):
            for closed in (a, b):
                ends = sorted((hinge, closed), key=lambda p: p[k])
                if (abs(ends[0][k] - gap_box[k]) <= 2 * thickness and abs(ends[1][k] - gap_box[k + 2]) <= 2 * thickness
                        and all(gap_box[1 - k] - thickness <= p[1 - k] <= gap_box[3 - k] + thickness for p in ends)):
                    return True
    return False


def _paired_passage_head(gap_box, drawings) -> bool:
    """Two matching broken wall-face lines spanning the host gap, not a leaf.

    Require native internal-wall ink, matched dash endpoints on both faces,
    clear gaps, and no continuous interior longitudinal stroke. A lone dashed
    annotation, floor hatch, or solid door/window track cannot qualify.
    """
    axis = 0 if gap_box[2] - gap_box[0] >= gap_box[3] - gap_box[1] else 1
    cross = 1 - axis
    lo, hi = gap_box[axis], gap_box[axis + 2]
    low, high = gap_box[cross], gap_box[cross + 2]
    span, depth = hi - lo, high - low
    if span <= 0 or depth <= 0:
        return False
    tol = min(_JOIN_PT, depth * 0.12)
    groups = {}
    for row in drawings:
        if source_wall_layer_role(row.get("layer")) != "internal" or row.get("type") != "s":
            continue
        for item in row["items"]:
            if item[0] != "l":
                continue
            a, b = tuple(item[1]), tuple(item[2])
            if abs(a[cross] - b[cross]) > tol:
                continue
            face = (a[cross] + b[cross]) / 2
            if not low - tol <= face <= high + tol:
                continue
            start, end = sorted((a[axis], b[axis]))
            if start < lo - tol * 3 or end > hi + tol * 3:
                # A continuous track across the gap is competing evidence.
                if start < lo + tol and end > hi - tol:
                    return False
                continue
            start, end = max(lo, start), min(hi, end)
            if end - start <= tol:
                continue
            if end - start >= span * 0.85:
                return False
            groups.setdefault(round(face, 2), set()).add((round(start, 2), round(end, 2)))
    candidates = []
    for face, segments in sorted(groups.items()):
        runs = sorted(segments)
        if len(runs) < 4 or runs[0][0] - lo > tol or hi - runs[-1][1] > tol:
            continue
        if any(b[0] - a[1] <= tol for a, b in zip(runs, runs[1:])):
            continue
        coverage = sum(b - a for a, b in runs) / span
        if 0.25 <= coverage <= 0.75:
            candidates.append((face, runs))
    for i, (a, left) in enumerate(candidates):
        for b, right in candidates[i + 1:]:
            if b - a < depth * 0.6 or len(left) != len(right):
                continue
            if all(abs(x - y) <= tol for l, r in zip(left, right) for x, y in zip(l, r)):
                return True
    return False


def _merged(shapes):
    from shapely.ops import unary_union

    return unary_union([s.buffer(_JOIN_PT, join_style=2) for s in shapes]).buffer(-_JOIN_PT, join_style=2)


def _thickness(shape) -> float:
    rect = shape.minimum_rotated_rectangle
    if rect.geom_type != "Polygon":
        return 0.0
    c = list(rect.exterior.coords)
    return min(math.dist(c[0], c[1]), math.dist(c[1], c[2]))


def wall_interruptions(walls, thickness: float) -> list[tuple[tuple[float, float, float, float], float]]:
    """(strip box, length) from every wall end to the next wall body straight ahead. Axis-aligned walls only."""
    from shapely.geometry import box
    from shapely.geometry.polygon import orient
    from shapely.strtree import STRtree

    parts = list(getattr(walls, "geoms", [walls]))
    tree = STRtree(parts)
    reach = max(walls.bounds[2] - walls.bounds[0], walls.bounds[3] - walls.bounds[1])
    found: dict[tuple, tuple] = {}
    for part in parts:
        for ring in (orient(part).exterior, *orient(part).interiors):
            c = list(ring.coords)[:-1]
            n = len(c)
            for i in range(n):
                p, a, b, q = c[i - 1], c[i], c[(i + 1) % n], c[(i + 2) % n]
                d = (b[0] - a[0], b[1] - a[1])
                length = math.hypot(*d)
                if not 0.4 * thickness <= length <= 2.5 * thickness or min(abs(d[0]), abs(d[1])) > 0.02 * length:
                    continue
                turn_in = (a[0] - p[0]) * d[1] - (a[1] - p[1]) * d[0]
                turn_out = d[0] * (q[1] - b[1]) - d[1] * (q[0] - b[0])
                if turn_in <= 0 or turn_out <= 0:        # exterior rings run counter-clockwise: both corners convex
                    continue
                normal = (d[1] / length, -d[0] / length)   # outward
                inset = 0.05 * length
                low = [min(a[k], b[k]) + (inset if abs(d[k]) > 0.5 * length else 0) for k in (0, 1)]
                high = [max(a[k], b[k]) - (inset if abs(d[k]) > 0.5 * length else 0) for k in (0, 1)]
                far = [(low[k] + normal[k] * reach, high[k] + normal[k] * reach) for k in (0, 1)]
                strip = box(min(low[0], far[0][0]), min(low[1], far[1][0]), max(high[0], far[0][1]), max(high[1], far[1][1]))
                k = 0 if abs(normal[0]) > 0.5 else 1
                sign = 1 if normal[k] > 0 else -1
                start = a[k]
                stops = []
                for j in tree.query(strip):
                    hit = parts[int(j)].intersection(strip)
                    for piece in getattr(hit, "geoms", [hit]):
                        if piece.is_empty or piece.area <= 1e-6:
                            continue
                        near = piece.bounds[k] if sign > 0 else piece.bounds[k + 2]
                        if (near - start) * sign > 2 * _JOIN_PT:
                            stops.append(near)
                if not stops:
                    continue
                stop = min(stops) if sign > 0 else max(stops)
                span = abs(stop - start)
                across = sorted((a[1 - k], b[1 - k]))
                along = sorted((start, stop))
                found_box = (along[0], across[0], along[1], across[1]) if k == 0 else (across[0], along[0], across[1], along[1])
                found.setdefault(tuple(round(v, 1) for v in found_box), (found_box, span))
    # the same opening seen from both of its wall ends is one interruption
    out = []
    for item in sorted(found.values()):
        if not any(_mostly_same(item[0], other[0]) for other in out):
            out.append(item)
    return out


def _lengthened(gap_box):
    from shapely.geometry import box

    more = 2 * _JOIN_PT
    if gap_box[2] - gap_box[0] >= gap_box[3] - gap_box[1]:
        return box(gap_box[0] - more, gap_box[1], gap_box[2] + more, gap_box[3])
    return box(gap_box[0], gap_box[1] - more, gap_box[2], gap_box[3] + more)


def straight_walls(bodies: dict, openings: Sequence[PlanOpening], mm: float, height_mm: Optional[float]) -> tuple[PlanWall, ...]:
    """Straight runs of one role and one thickness. A run ends where wall ink and accepted openings both stop.

    CAD exports cut a wall into slivers at every junction, so bodies are joined through any named-wall ink on their
    line, but a run only reaches from its own first body or opening to its own last one. Slivers, corners and end caps
    (hardly longer than thick, or under half the usual thickness) stay in the plan area and are not called walls."""
    from pb_migration_contracts import stable_contract_id
    from shapely.geometry import box as rectangle
    from shapely.ops import unary_union

    every = [shape for group in bodies.values() for shape in group]
    usual = median(t for t in map(_thickness, every) if t > 0)
    ink = unary_union([_merged(every), *(_lengthened(o.box) for o in openings)])
    lines: dict[tuple, list] = {}
    for role, shapes in sorted(bodies.items()):
        for shape in sorted(shapes, key=lambda s: s.bounds):
            b = shape.bounds
            k = 0 if b[2] - b[0] >= b[3] - b[1] else 1
            length, thick = b[k + 2] - b[k], b[3 - k] - b[1 - k]
            if length <= 1.5 * max(thick, usual) or thick < 0.5 * usual or shape.area < 0.9 * length * thick:
                continue
            middle = (b[1 - k] + b[3 - k]) / 2
            groups = lines.setdefault((role, k, round(thick * mm / 10) * 10), [])
            group = next((g for g in groups if abs(g[0] - middle) <= 4 * _JOIN_PT), None)
            if group is None:
                groups.append(group := [middle, []])
            group[1].append((b[k], b[k + 2]))
    walls = []

    def add(role, k, a, b, middle, thick_mm, held, only):
        half = thick_mm / mm / 2
        box = (a, middle - half, b, middle + half) if k == 0 else (middle - half, a, middle + half, b)
        box = tuple(round(v, 2) for v in box)
        gross = None if height_mm is None else (b - a) * mm * height_mm / 1e6
        net = (None if gross is None or any(o.height_mm is None for o in held)
               else gross - sum(o.width_mm * o.height_mm for o in held) / 1e6)
        walls.append(PlanWall(
            stable_contract_id("layered_plan_wall", {"role": role, "box": box}, digest_chars=20), role,
            float(thick_mm), round((b - a) * mm / 1000.0, 3), tuple(o.label_text for o in held), only, box,
            None if gross is None else round(gross, 3), None if net is None else round(net, 3)))

    placed = set()
    for (role, k, thick_mm), groups in sorted(lines.items()):
        half = thick_mm / mm / 2
        for middle, spans in sorted(groups):
            own = [(o.box[k], o.box[k + 2], o) for o in openings
                   if (0 if o.box[2] - o.box[0] >= o.box[3] - o.box[1] else 1) == k
                   and o.wall_role in (role, "between_external_and_internal")
                   and abs((o.box[1 - k] + o.box[3 - k]) / 2 - middle) <= half]
            ends = [v for row in (*spans, *own) for v in row[:2]]
            low, high = min(ends), max(ends)
            inner = half - 2 * _JOIN_PT
            strip = (rectangle(low, middle - inner, high, middle + inner) if k == 0
                     else rectangle(middle - inner, low, middle + inner, high))
            bare = strip.difference(ink)
            breaks = sorted((p.bounds[k], p.bounds[k + 2]) for p in getattr(bare, "geoms", [bare])
                            if not p.is_empty and p.bounds[k + 2] - p.bounds[k] > 2 * _JOIN_PT)
            runs: dict[int, list] = {}
            for a, b, *opening in sorted([*spans, *own], key=lambda row: row[:2]):
                part = sum(end <= (a + b) / 2 for _start, end in breaks)
                row = runs.setdefault(part, [a, b, [], False])
                row[0], row[1] = min(row[0], a), max(row[1], b)
                if opening:
                    row[2].append(opening[0])
                else:
                    row[3] = True
            for a, b, held, drawn in runs.values():
                held = [o for o in held if id(o) not in placed]
                if drawn:
                    placed.update(map(id, held))
                    add(role, k, a, b, middle, thick_mm, held, False)
    for o in openings:
        if id(o) not in placed:
            k = 0 if o.box[2] - o.box[0] >= o.box[3] - o.box[1] else 1
            add(o.wall_role, k, o.box[k], o.box[k + 2], (o.box[1 - k] + o.box[3 - k]) / 2,
                round((o.box[3 - k] - o.box[1 - k]) * mm / 10) * 10, [o], True)
    return tuple(sorted(walls, key=lambda w: (w.role, w.box)))


def _mostly_same(a, b) -> bool:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return False
    return w * h >= 0.6 * max((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))


def _lines(page) -> list[tuple[str, tuple[float, float, float, float], float, tuple[float, float]]]:
    rows = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", ()):
            spans = [s for s in line["spans"] if s["text"].strip()]
            if spans:
                rows.append((" ".join("".join(s["text"] for s in line["spans"]).split()), tuple(line["bbox"]),
                             max(float(s["size"]) for s in spans), tuple(line["dir"])))
    return rows


def printed_sizes(page) -> list[tuple[str, tuple[float, ...], Optional[str], tuple, float]]:
    """(text, figures in mm in printed order, kind, box, text height) for every printed opening size."""
    from pb_opening_label_dimension_authority import (
        _dimension_token_mm, _semantic_kind, parse_opening_label_dimensions,
    )

    out, rows, skip = [], _lines(page), set()
    for index, (text, bbox, size, direction) in enumerate(rows):
        if index in skip:
            continue
        if index + 1 < len(rows) and rows[index + 1][3] == direction:
            following, next_box, next_size, _d = rows[index + 1]
            apart = max(next_box[0] - bbox[2], bbox[0] - next_box[2], next_box[1] - bbox[3], bbox[1] - next_box[3])
            joined = f"{text} {following}"
            # one size wrapped over two lines: the first line ends at its separator, or the second has no figure at all
            if (apart <= 0.5 * size and abs(next_size - size) < 0.1 and parse_opening_label_dimensions(joined) is not None
                    and (text.rstrip()[-1:] in "xX-" or not re.search(r"\d", following))):
                skip.add(index + 1)
                text = joined
                bbox = (min(bbox[0], next_box[0]), min(bbox[1], next_box[1]), max(bbox[2], next_box[2]), max(bbox[3], next_box[3]))
        parsed = parse_opening_label_dimensions(text)
        if parsed is None:
            continue
        values = [_dimension_token_mm(t, compact_allowed=True) for t in parsed.dimension_tokens]
        kind = _semantic_kind(text)
        if any(v is None for v in values) or (parsed.compact_hundreds_present and kind is None):
            continue
        out.append((text, tuple(v[0] for v in values), kind, bbox, size))
    return out


def _beside(label_box, text_height, gap_box) -> bool:
    """The label sits within two text heights of the interruption and its middle lies along it."""
    reach = 2 * text_height
    horizontal = gap_box[2] - gap_box[0] >= gap_box[3] - gap_box[1]
    k = 0 if horizontal else 1
    middle = (label_box[k] + label_box[k + 2]) / 2
    if not gap_box[k] - text_height <= middle <= gap_box[k + 2] + text_height:
        return False
    away = max(gap_box[1 - k] - label_box[3 - k], label_box[1 - k] - gap_box[3 - k], 0)
    return away <= reach


def pair_labels(fits: Sequence[tuple[int, int]], figures: Sequence[tuple[float, ...]]) -> dict[int, int]:
    """label -> interruption, only where the drawing leaves one answer.

    A label that fits a single interruption takes it, which can settle its neighbours. What is left is settled only
    when equally many labels of the very same size fit equally many interruptions: whichever label is whose, every
    interruption gets that size. Two labels that both need one interruption are both refused."""
    options: dict[int, set] = {}
    for label, gap in fits:
        options.setdefault(label, set()).add(gap)
    paired: dict[int, int] = {}
    while True:
        single: dict[int, list[int]] = {}
        for label, gaps in options.items():
            if len(gaps) == 1:
                single.setdefault(next(iter(gaps)), []).append(label)
        if not single:
            break
        for gap, labels in single.items():
            if len(labels) == 1:
                paired[labels[0]] = gap
            for label in labels:
                options.pop(label, None)
        options = {label: gaps - set(single) for label, gaps in options.items()}
        options = {label: gaps for label, gaps in options.items() if gaps}
    while options:
        group, reach, size = set(), set(), None
        grow = {min(options)}
        while grow:
            group |= grow
            reach = set().union(*(options[label] for label in group))
            grow = {label for label, gaps in options.items() if gaps & reach} - group
        same = len({tuple(sorted(figures[label])) for label in group}) == 1
        if same and len(group) == len(reach) and all(options[label] == reach for label in group):
            paired.update(zip(sorted(group), sorted(reach)))
        for label in group:
            options.pop(label)
    return paired


def printed_ceiling_height_witnesses(doc) -> tuple[CeilingHeightWitness, ...]:
    """The original figure, upright line and both owned datum marks."""
    witnesses = set()
    for number, page in enumerate(doc, 1):
        words = page.get_text("words")
        ceilings = [w for w in words if w[4].strip(".:").upper() in _CEILING_MARKS]
        floors = [w for w in words if w[4].strip(".:").upper() in _FLOOR_MARKS]
        if not ceilings or not floors:
            continue
        uprights = []
        for row in page.get_drawings():
            for item in row["items"]:
                if item[0] == "l" and abs(item[1].x - item[2].x) < 0.1 and abs(item[1].y - item[2].y) > 20:
                    uprights.append((item[1].x, min(item[1].y, item[2].y), max(item[1].y, item[2].y)))
        for word in words:
            token = word[4].replace(",", "")
            if not re.fullmatch(r"\d{4}", token) or word[3] - word[1] <= word[2] - word[0]:
                continue                                 # an upright figure beside an upright dimension line
            middle = (word[1] + word[3]) / 2
            for x, top, bottom in uprights:
                size = word[2] - word[0]
                if min(abs(x - word[2]), abs(x - word[0])) > 0.5 * size or abs((top + bottom) / 2 - middle) > 0.5 * size:
                    continue
                # the ceiling mark belongs to this line only when it is printed directly against it, at its top end
                top_marks = tuple(sorted(tuple(c) for c in ceilings if abs(c[0] - x) <= size
                                         and abs((c[1] + c[3]) / 2 - top) <= 2 * size))
                bottom_marks = tuple(sorted(tuple(f) for f in floors if abs((f[1] + f[3]) / 2 - bottom) <= 2 * size
                                            and abs(f[0] - x) <= 4 * size))
                if top_marks and bottom_marks:
                    value = float(token)
                    if value <= 0:
                        return ()
                    witnesses.add(CeilingHeightWitness(number, value, tuple(word), (x, top, x, bottom),
                                                       top_marks, bottom_marks))
    if len({w.height_mm for w in witnesses}) != 1:
        return ()
    return tuple(sorted(witnesses, key=lambda w: (w.page_no, w.figure_word, w.dimension_line,
                                                 w.ceiling_words, w.floor_words)))


def printed_ceiling_height(doc) -> tuple[Optional[float], tuple[int, ...]]:
    """Compatibility numeric view of the unanimously witnessed height."""
    witnesses = printed_ceiling_height_witnesses(doc)
    return (witnesses[0].height_mm, tuple(sorted({w.page_no for w in witnesses}))) if witnesses else (None, ())


def _polygon_rings(shape) -> PolygonRings:
    """Canonical order of the original polygon's exterior and real holes."""
    normalized = shape.normalize()
    return tuple(tuple((float(x), float(y)) for x, y in ring.coords)
                 for ring in (normalized.exterior, *normalized.interiors))


def _unique_building_membership(region, outlines) -> int:
    """The full room must be covered by one outline, with no second owner."""
    covered = [i for i, outline in enumerate(outlines) if outline.covers(region)]
    intersected = [i for i, outline in enumerate(outlines) if outline.intersection(region).area > 0]
    return covered[0] if len(covered) == 1 and covered == intersected else -1


def dispose_wall_candidates(pdf_bytes: bytes, page_no: int, candidates: Sequence[dict],
                            plan_walls: Sequence[PlanWall] = ()) -> dict:
    """Say, for every wall candidate of one page, whether it lies on a wall the drawing itself names.

    ``candidates`` are ``{"id", "line": ((x, y), (x, y), ...), "primitives": ("d12i3", ...)}`` in page points. The
    answer is evidence about the candidate, not a deletion: nothing is removed and no candidate gains an identity.
    ``lies_on_a_named_wall`` / ``partly_on_a_named_wall`` / ``lies_on_no_named_wall`` (with the layers it was drawn on)
    / ``not_locatable``. With ``plan_walls`` each candidate also names every measured wall it runs along for at least
    half of its own length; a short piece across a corner names none, and more than one claim is listed, not chosen."""
    from collections import Counter

    import fitz
    from shapely.geometry import LineString, box as rectangle

    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        drawings = doc[page_no - 1].get_drawings()
    bodies = wall_bodies(drawings)
    if not bodies:
        return {"status": "abstained", "reason": "no_solid_walls_on_a_named_wall_layer", "page_no": page_no, "rows": []}
    shapes = [shape for group in bodies.values() for shape in group]
    thickness = median(t for t in map(_thickness, shapes) if t > 0)
    # a candidate may be the wall's middle or one of its drawn faces
    walls = _merged(shapes).buffer(0.15 * thickness, join_style=2)
    strips = [(w.wall_id, rectangle(*w.box).buffer(0.15 * thickness, join_style=2)) for w in plan_walls]
    rows = []
    for item in sorted(candidates, key=lambda c: str(c["id"])):
        line = [tuple(map(float, p)) for p in item.get("line") or ()]
        layers = set()
        for primitive in item.get("primitives") or ():
            match = re.fullmatch(r"d(\d+)i\d+", str(primitive))
            if match and int(match.group(1)) < len(drawings):
                layers.add(str(drawings[int(match.group(1))].get("layer") or "(no layer)"))
        share, along = None, []
        if len(line) >= 2 and math.dist(line[0], line[-1]) > 0:
            shape = LineString(line)
            share = shape.intersection(walls).length / shape.length
            if share > 0.15:
                along = sorted(wall_id for wall_id, strip in strips if shape.intersection(strip).length >= 0.5 * shape.length)
        answer = ("not_locatable" if share is None else "lies_on_a_named_wall" if share >= 0.85
                  else "partly_on_a_named_wall" if share > 0.15 else "lies_on_no_named_wall")
        rows.append({"id": str(item["id"]), "answer": answer,
                     "share_on_wall": None if share is None else round(share, 3), "layers": sorted(layers), "wall_ids": along})
    return {"status": "measured", "reason": "named_wall_layers", "page_no": page_no, "rows": rows,
            "measured_walls": len(strips),
            "measured_walls_with_a_candidate": len({w for row in rows for w in row["wall_ids"]}),
            "candidates_by_number_of_walls": dict(sorted(Counter(
                str(len(row["wall_ids"])) for row in rows if (row["share_on_wall"] or 0) > 0.15).items())),
            "counts": dict(sorted(Counter(row["answer"] for row in rows).items())),
            "layers_of_candidates_on_no_named_wall": dict(Counter(
                " + ".join(row["layers"]) or "(unknown)" for row in rows if row["answer"] == "lies_on_no_named_wall").most_common())}


def _floor_strokes(drawings):
    """Level and upright strokes on a layer named for the floor finish, as (along x?, line)."""
    from shapely.geometry import LineString

    out = []
    for row in drawings:
        tokens = set(re.split(r"[^A-Z]+", str(row.get("layer") or "").upper()))
        if not {"FLOOR", "FINISH"} <= tokens or row.get("color") is None:
            continue
        for item in row["items"]:
            if item[0] == "l" and item[1] != item[2]:
                (x0, y0), (x1, y1) = item[1], item[2]
                if abs(y0 - y1) < 0.05 or abs(x0 - x1) < 0.05:
                    out.append((abs(y0 - y1) < 0.05, LineString([(x0, y0), (x1, y1)])))
    return out


def floor_pattern(region, strokes, mm_per_point: float) -> Optional[tuple[str, float]]:
    """("lines" | "grid", spacing in mm) of the floor drawn in one region; None when it is bare or irregular."""
    inner = region.buffer(-1.0)                          # not the region's own edges
    spacing, length = {}, {}
    for level in (True, False):
        parts = [line.intersection(inner) for along, line in strokes if along is level and line.intersects(inner)]
        length[level] = sum(part.length for part in parts)
        places: list[float] = []
        for at in sorted(part.bounds[1 if level else 0] for part in parts if part.length > 3.0):
            if not places or at - places[-1] > 0.5:
                places.append(at)
        steps = [(b - a) * mm_per_point for a, b in zip(places, places[1:])]
        if steps and sum(abs(step - median(steps)) <= 0.1 * median(steps) for step in steps) >= 0.6 * len(steps):
            spacing[level] = median(steps)
    major = max(length, key=lambda level: length[level])
    if not length[major] or major not in spacing:
        return None
    ratio = length[not major] / length[major]
    if ratio <= 0.05:
        return "lines", round(spacing[major], 1)
    if ratio < 0.3 or (not major) not in spacing or abs(spacing[True] / spacing[False] - 1) > 0.1:
        return None
    return "grid", round(spacing[major], 1)


def finish_by_pattern(pattern, known) -> Optional[str]:
    """The one finish of every labelled room drawn with this pattern. Two finishes, or no labelled room, is no answer."""
    if pattern is None:
        return None
    finishes = {finish for other, finish in known
                if other is not None and other[0] == pattern[0] and abs(other[1] / pattern[1] - 1) <= 0.05}
    return next(iter(finishes)) if len(finishes) == 1 else None


def measure_layered_plan(
    pdf_bytes: bytes, page_no: int, *, door_head_mm: Optional[float] = None,
) -> LayeredPlanMeasurement:
    """Measure one page. ``door_head_mm`` is a height the caller already owns from the document's joinery note."""
    import fitz

    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        return _measure_layered_plan_document(doc, page_no, door_head_mm=door_head_mm)


def _measure_layered_plan_document(
    doc: Any,
    page_no: int,
    *,
    door_head_mm: Optional[float] = None,
    document_height_witnesses: Optional[Callable[[], tuple[CeilingHeightWitness, ...]]] = None,
) -> LayeredPlanMeasurement:
    from shapely.geometry import Point, Polygon, box
    from shapely.ops import unary_union

    page = doc[page_no - 1]
    drawings = page.get_drawings()
    bodies = wall_bodies(drawings)
    swings = _swings(drawings)
    floor_strokes = _floor_strokes(drawings)
    if not bodies:
        return LayeredPlanMeasurement("abstained", "no_solid_walls_on_a_named_wall_layer", page_no)
    labels = printed_sizes(page)
    lines = _lines(page)
    height_witnesses = (
        printed_ceiling_height_witnesses(doc)
        if document_height_witnesses is None
        else document_height_witnesses()
    )
    height = height_witnesses[0].height_mm if height_witnesses else None
    height_pages = tuple(sorted({w.page_no for w in height_witnesses}))
    table = read_balanced_area_table(page, page_no)
    shapes = [s for group in bodies.values() for s in group]
    thickness = median(t for t in map(_thickness, shapes) if t > 0)
    walls = _merged(shapes)
    gaps = [g for g in wall_interruptions(walls, thickness) if g[1] > 2 * thickness]
    near = [(i, j) for i, (_t, _f, _k, b, size) in enumerate(labels) for j, (gap, _s) in enumerate(gaps) if _beside(b, size, gap)]
    scope = f"page:{page_no}"
    scale = _scale(scope, [
        OpeningGap(f"{i}:{j}", scope, (0.0, gaps[j][1]), gaps[j][0], (str(i),), labels[i][1], labels[i][0]) for i, j in near])
    if scale.mm_per_point is None:
        return LayeredPlanMeasurement("abstained", scale.reason, page_no, scale)
    mm = scale.mm_per_point
    m2 = (mm / 1000.0) ** 2
    fits = [(i, j) for i, j in near if any(abs(gaps[j][1] * mm - f) <= FRAME_ALLOWANCE_MM for f in labels[i][1])]
    paired = pair_labels(fits, [label[1] for label in labels])

    def matching(i, j):
        return [p for p, f in enumerate(labels[i][1]) if abs(gaps[j][1] * mm - f) <= FRAME_ALLOWANCE_MM]

    # position of the width figure: the sheet's own order, from labels where only one figure fits
    votes = {matching(i, j)[0] for i, j in paired.items() if len(labels[i][1]) == 2 and len(matching(i, j)) == 1}
    openings, used = [], set()
    role_shapes = {role: _merged(group) for role, group in bodies.items()}
    role_runs = {role: _runs_by_thickness(group, mm) for role, group in bodies.items()}
    for i, j in sorted(paired.items()):
        text, figures, kind, _box, _size = labels[i]
        places = matching(i, j)
        if len(places) > 1:
            places = [next(iter(votes))] if len(votes) == 1 else []
        if not places:
            continue
        if kind is None and _door_swings_across(gaps[j][0], figures[places[0]] / mm, thickness, swings):
            kind = "door"
        strip = box(*gaps[j][0]).buffer(2 * _JOIN_PT, join_style=2)
        touching = {role for role, shape in role_shapes.items() if shape.intersects(strip)}
        if kind is None and len(figures) == 2 and touching == {"internal"} and _paired_passage_head(gaps[j][0], drawings):
            kind = "passage"
        openings.append(PlanOpening(
            text, kind, gaps[j][0], round(gaps[j][1] * mm, 1), figures[places[0]],
            figures[1 - places[0]] if len(figures) == 2 else (door_head_mm if kind == "door" else None),
            next(iter(touching)) if len(touching) == 1 else "external" if "external" in touching and "internal" not in touching
            else "between_external_and_internal"))
        used.add(j)
    closures = [_lengthened(o.box) for o in openings]       # flush with the wall faces, so no false steps in a room
    barrier = unary_union([walls, *closures])
    frame = box(*barrier.bounds).buffer(10 * thickness, join_style=2)
    free = frame.difference(barrier)
    regions = [r for r in getattr(free, "geoms", [free]) if not r.exterior.intersects(frame.exterior)]
    least = (6 * thickness) ** 2                        # smaller than a wall-thickness nook is not a room
    figures_printed = {float(v) for text, *_ in lines for v in re.findall(r"\b\d{1,2},\d{3}\b|\b\d{3,4}\b", text)
                       for v in (v.replace(",", ""),)}
    outline = unary_union([barrier, *(Polygon(r.exterior) for r in regions)])
    sizes = [size for text, b, size, _d in lines if re.search(r"[A-Z]{3}", text)
             and outline.contains(Point((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))]
    title = max(set(sizes), key=lambda s: (round(s, 1), s), default=0.0)
    rooms, patterns, owned, room_regions = [], [], [], []
    for region in sorted(regions, key=lambda r: (-r.area, r.bounds)):
        if region.area < least:
            continue
        room_regions.append(region)
        b = region.bounds
        names = tuple(sorted(text for text, tb, size, _d in lines if size >= title - 0.6 and re.search(r"[A-Z]{2}", text)
                             and region.contains(Point((tb[0] + tb[2]) / 2, (tb[1] + tb[3]) / 2))))
        sides = ((b[2] - b[0]) * mm, (b[3] - b[1]) * mm)
        plain = region.area >= 0.985 * (b[2] - b[0]) * (b[3] - b[1])
        # openings in this room's walls: the ones whose closure touches it
        own = [o for o, c in zip(openings, closures) if c.buffer(_JOIN_PT).intersects(region)]
        patterns.append(floor_pattern(region, floor_strokes, mm))
        owned.append({i for i, c in enumerate(closures) if c.buffer(_JOIN_PT).intersects(region)})
        length = region.length * mm / 1000.0
        face = {}
        if height is not None:
            gross = length * height / 1000.0
            if all(o.height_mm is not None for o in own):
                holes = sum(o.width_mm * o.height_mm for o in own) / 1e6
                face = dict(wall_face_gross_m2=round(gross, 3), wall_face_openings_m2=round(holes, 3),
                            wall_face_net_m2=round(gross - holes, 3))
            else:
                face = dict(wall_face_gross_m2=round(gross, 3))
        rooms.append(PlanRoom(
            names, round(region.area * m2, 3), round(length, 3), round(sum(o.width_mm for o in own) / 1000.0, 3),
            tuple(round(s, 1) for s in sides) if plain else None,
            plain and all(any(abs(s - f) <= 10 for f in figures_printed) for s in sides),
            tuple(round(v, 2) for v in b), tuple(sorted({text.upper() for text, tb, _size, _d in lines if text.upper() in _FLOOR_FINISHES
                          and region.contains(Point((tb[0] + tb[2]) / 2, (tb[1] + tb[3]) / 2))})), **face))
    known = [(pattern, room.floor_finishes[0]) for pattern, room in zip(patterns, rooms) if len(room.floor_finishes) == 1]
    rooms = [replace(room, floor_finish_drawn=None if room.floor_finishes else finish_by_pattern(pattern, known),
                     opens_to=tuple(sorted(" / ".join(other.names) for other, theirs in zip(rooms, owned)
                                           if other is not room and other.names and mine & theirs)))
             for room, pattern, mine in zip(rooms, patterns, owned)]
    # closed buildings only: a free-standing pier encloses no room
    outlines = sorted((Polygon(p.exterior) for p in getattr(outline, "geoms", [outline])
                       if any(p.intersects(region) for region in regions if region.area >= least)),
                      key=lambda p: (-p.area, p.bounds))

    buildings = tuple(_unique_building_membership(region, outlines) for region in room_regions)

    def _own_face(shape, every):
        near_by = unary_union([q.buffer(2 * thickness) for q in every if q is not shape] or [Point(0, 0).buffer(0)])
        return shape.exterior.difference(near_by).length
    return LayeredPlanMeasurement(
        "measured", "named_wall_layers_and_printed_sizes", page_no, scale,
        wall_plan_area_m2={role: round(shape.area * m2, 3) for role, shape in sorted(role_shapes.items())},
        wall_run_m=role_runs,
        enclosed_m2=tuple(round(p.area * m2, 3) for p in outlines),
        outside_face_m=tuple(round(_own_face(p, outlines) * mm / 1000.0, 3) for p in outlines),
        ceiling_height_mm=height, ceiling_height_pages=height_pages,
        printed_area_checks=tuple(_printed_area_check(round(p.area * m2, 3), table) for p in outlines)
        if table.status == BALANCED else (), openings=tuple(openings),
        unmatched_labels=tuple(sorted(label[0] for i, label in enumerate(labels)
                                      if i not in paired and (label[2] is not None or any(i == k for k, _j in fits)))),
        open_interruptions=len(gaps) - len(used), rooms=tuple(rooms),
        walls=straight_walls(bodies, openings, mm, height),
        room_buildings=buildings,
        room_rings_pdf_pts=tuple(_polygon_rings(region) for region in room_regions),
        building_rings_pdf_pts=tuple(_polygon_rings(outline) for outline in outlines),
        ceiling_height_witnesses=height_witnesses)


__all__ = ["LayeredPlanMeasurement", "PlanOpening", "PlanRoom", "dispose_wall_candidates", "measure_layered_plan", "PlanWall", "pair_labels", "printed_ceiling_height",
           "printed_sizes", "straight_walls", "wall_bodies", "wall_interruptions"]
