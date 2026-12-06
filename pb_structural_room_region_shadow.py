"""Shadow-only room-region evidence from structural wall ink, attached partitions and typed opening gaps.

Why this exists. The wall chain publishes bounded room faces only from authenticated physical wall scopes
(``pb_source_room_face_authority``) and has no notion of a doorway: a room whose door is a gap in its wall is not a bounded
face, so a plan can have its walls traced and still yield no room at all. This module answers a narrower, earlier question with
evidence only: given the wall linework that the structural-ink shadow proved (and, optionally, the attached partitions) and the
interruptions it typed as opening gaps, which areas of the page are enclosed, which printed room-name candidates stand in them,
and which wall faces look onto the page exterior?

What it does. It treats every structural candidate and every typed opening-gap chord as a barrier of one closure half-width,
takes the free space around the building, and reports each enclosed region with

* its polygon (page points, native frame), net and gross area in square points and its inscribed radius;
* its ancestry: the structural/partition primitive ids that run along its boundary with their tiers and the kind of ink evidence each is
  (paired face, single heavy stroke, attached partition: a single heavy line cannot be told from a floor-level or zone outline drawn in
  wall-weight ink), and the typed opening-gap chords that close it. A region closed only because of a chord says so; nothing is closed without one;
* the label candidates whose centre stands inside it: caller-supplied printed-name candidates (with the producer text-integrity
  verdict passed through unread) and the source-native outlined-lettering runs (ancestry only, not text). Two or more label
  candidates in one region are reported as an open or merged area; a region is never split to separate them;
* which structural primitives are adjacent to the exterior free space, to enclosed regions only, or to neither (the inside of a wall
  body).

What it deliberately does not do. It is not a room authority: it publishes no ``SourceRoomFaceRecord``, area quantity, scale or
room use, and its areas are in square points of the sheet, with no scale attached. It never infers a wall, closes a gap that was
not typed, snaps, merges or splits geometry beyond the closure half-width, and never chooses between competing labels. The closure
half-width is half the face-gap bound of the structural pairing rule, so every wall that rule can pair (two faces up to that bound
apart) is one barrier and the wall body between its faces is never a room. It is not called by a live path and raises no authority.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import math
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import shapely
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union
from shapely.strtree import STRtree

from pb_migration_contracts import stable_contract_id
from pb_source_door_swing_closure import DoorSwingClosure
from pb_structural_partition_ink_shadow import PARTITION_INK_CANDIDATE, PartitionInkReport
from pb_structural_wall_ink_shadow import (
    MAX_FACE_GAP_PT,
    REASON_HEAVIEST_SINGLE_STROKE_NETWORK,
    WALL_NETWORK_INK_CANDIDATE,
    OpeningGapCandidate,
    StructuralWallInkReport,
    _endpoints,
)

STRUCTURAL_ROOM_REGION_SCHEMA_VERSION = "1.0.0"

CLOSURE_HALF_WIDTH_PT = 0.5 * MAX_FACE_GAP_PT   # two faces the pairing rule can pair merge into one barrier
MIN_REGION_AREA_IN_CLOSURE_SQUARES = 25.0       # smaller free cells are counted, not listed (no silent caps: see the report)
MAX_REGION_INPUT_PRIMITIVES = 50_000
SHARED_BOUNDARY_FRACTION = 0.25                 # a face looks onto a cell when this share of it runs along the cell's boundary
_EPS_PT = 1e-3
MIN_PASSAGE_HALF_WIDTH_PT = 1.0                 # free space narrower than 2 pt is a sliver inside a wall body, not a passage
FIXTURE_SEPARATION_FRACTION = 0.35              # diagnostic: a divider thinner than this share of the page's typical wall
FIXTURE_MIN_CONTACT_FRACTION = 0.10             # ... and it must run along at least this share of the cell's boundary
FIXTURE_MAX_INRADIUS_IN_WALLS = 5.0             # a fixture is shallow: its inscribed radius is at most this many typical walls
FIXTURE_SAMPLE_STEP_PT = 1.0                    # boundary sampling step for the sheet's wall-thickness yardstick
FIXTURE_MAX_SAMPLES_PER_CELL = 4000

REASON_NO_STRUCTURAL_INK = "no_structural_wall_ink"
REASON_SCOPE_TOO_LARGE = "structural_room_region_scope_too_large"

TIER_STRUCTURAL = 0
TIER_PARTITION = 1

# Which kind of ink evidence stands on a region's boundary. A heavy line that is only ONE stroke of its class (no paired face)
# cannot be told from a floor-level or zone outline drawn in wall-weight ink, so it is reported apart from paired faces.
KIND_PAIRED_FACE = "paired_face_network"
KIND_SINGLE_STROKE = "heaviest_single_stroke_network"
KIND_PARTITION = "attached_partition_paired_face"


@dataclass(frozen=True)
class RegionLabelInput:
    """A printed-name candidate offered by the caller. ``trust`` is the producer text-integrity verdict, passed through unread."""

    label_id: str
    text: str
    bbox: Tuple[float, float, float, float]
    trust: str = "not_supplied"
    source_word_ids: Tuple[str, ...] = ()


@dataclass(frozen=True)
class RegionLabelCandidate:
    label_id: str
    text: str
    trust: str
    centre: Tuple[float, float]
    bbox: Tuple[float, float, float, float]
    bbox_crosses_boundary: bool
    source_word_ids: Tuple[str, ...]


@dataclass(frozen=True)
class RegionGlyphRunRef:
    """A source-native outlined-lettering run whose centre stands in the region (ancestry only, not its text)."""

    index: int                              # position in ``StructuralWallInkReport.glyph_runs``
    centre: Tuple[float, float]
    bbox: Tuple[float, float, float, float]
    path_count: int
    touches_wall_network: bool
    bbox_crosses_boundary: bool


@dataclass(frozen=True)
class RoomRegion:
    region_id: str
    polygon: Tuple[Tuple[float, float], ...]          # exterior ring, native frame, rounded to 0.01 pt
    hole_count: int
    area_pt2: float                                   # net of holes
    gross_area_pt2: float
    bbox: Tuple[float, float, float, float]
    inradius_pt: float
    boundary_primitive_ids: Tuple[str, ...]
    boundary_tier_counts: Tuple[int, int]             # (structural, attached partition)
    boundary_evidence_kinds: Tuple[Tuple[str, int], ...]   # (kind, primitive count): paired face / single stroke / partition
    closure_chord_ids: Tuple[str, ...]
    labels: Tuple[RegionLabelCandidate, ...]
    glyph_runs: Tuple[RegionGlyphRunRef, ...]
    multi_label: bool


@dataclass(frozen=True)
class StructuralRoomRegionReport:
    regions: Tuple[RoomRegion, ...]
    closure_half_width_pt: float
    exterior_adjacent_primitive_ids: Tuple[str, ...]
    interior_only_primitive_ids: Tuple[str, ...]
    within_wall_body_primitive_ids: Tuple[str, ...]
    chord_ids: Tuple[str, ...]
    discarded_fragment_count: int
    reason_codes: Tuple[str, ...] = ()
    schema_version: str = STRUCTURAL_ROOM_REGION_SCHEMA_VERSION
    shadow_only: bool = True
    live_effect: bool = False
    room_authority_granted: bool = False
    scale_authority_granted: bool = False
    suppressed_wall_covered_chord_ids: Tuple[str, ...] = ()  # diagnostic: physical wall overrides false opening
    door_swing_closure_ids: Tuple[str, ...] = ()           # source door swings (hinge -> closed leaf) used as closures
    suppressed_jamb_link_chord_ids: Tuple[str, ...] = ()   # typed gaps that only join the hinge jambs of two other doors
    fixture_cell_candidates: Tuple[Tuple[str, str], ...] = ()  # DIAGNOSTIC (cell region id, named neighbour id): thin-divider
                                                               # shallow cell; never removed or merged without a fixture witness
    fixture_removal_authorized: bool = False                  # no native fixture witness is read here, so never True
    fixture_separation_bound_pt: Optional[float] = None    # FIXTURE_SEPARATION_FRACTION x median typed-gap wall thickness
    unsupported_door_swing_ids: Tuple[str, ...] = ()       # swings whose hinge or closed end stands free of wall ink (furniture)
    same_aperture_swing_chords: Tuple[Tuple[str, str], ...] = ()  # (swing id, typed chord id): one doorway, closed once
    ambiguous_aperture_swing_ids: Tuple[str, ...] = ()     # swings whose leaf spans chords of different apertures: kept as own closure


def chord_id(gap: OpeningGapCandidate) -> str:
    ends = sorted([(round(float(gap.end_a[0]), 4), round(float(gap.end_a[1]), 4)),
                   (round(float(gap.end_b[0]), 4), round(float(gap.end_b[1]), 4))])
    return stable_contract_id("structural_gap_chord", [list(ends[0]), list(ends[1])])


def _round_ring(ring: Iterable[Tuple[float, float]]) -> Tuple[Tuple[float, float], ...]:
    return tuple((round(float(x), 2), round(float(y), 2)) for x, y in ring)


def _chords(*gap_sets: Iterable[OpeningGapCandidate]) -> Dict[str, OpeningGapCandidate]:
    out: Dict[str, OpeningGapCandidate] = {}
    for gaps in gap_sets:
        for gap in gaps:
            out.setdefault(chord_id(gap), gap)
    return dict(sorted(out.items()))


def _gap_covered_by_physical_wall(
    gap: OpeningGapCandidate,
    members: Mapping[str, Tuple[float, float, float, float]],
    *,
    alignment_tolerance_pt: float = 0.3,
) -> bool:
    """Do not promote a guessed wall-face interruption through continuous wall ink.

    A source-classified structural/partition member must continuously span the
    full gap *along the same face*, not merely cross it at right angles. A shifted
    parallel line does not prove that the face is uninterrupted. This only
    arbitrates the noncommercial room-region preview: no opening/door is
    authenticated, no walls are constructed, and source wall ids are retained.
    """
    ax, ay = gap.end_a
    bx, by = gap.end_b
    vx, vy = bx - ax, by - ay
    length = math.hypot(vx, vy)
    if not math.isfinite(length) or length <= 0.0:
        return False
    ux, uy = vx / length, vy / length
    intervals: List[Tuple[float, float]] = []
    for sid, (x1, y1, x2, y2) in members.items():
        # The gap producer's nominated host may itself be a continuous wall
        # incorrectly classified as interrupted. Source geometry, not the
        # inferred role, decides whether the full face is still painted.
        # Both ends of the supporting member must lie on this face's line.
        offsets = (abs((x1 - ax) * uy - (y1 - ay) * ux),
                   abs((x2 - ax) * uy - (y2 - ay) * ux))
        if max(offsets) > alignment_tolerance_pt:
            continue
        p, q = sorted(((x1 - ax) * ux + (y1 - ay) * uy,
                       (x2 - ax) * ux + (y2 - ay) * uy))
        lo, hi = max(0.0, p), min(length, q)
        if hi > lo:
            intervals.append((lo, hi))
    if not intervals:
        return False
    # Source-native walls are frequently split into several vector strokes.
    # Union strictly contiguous collinear strokes, but DO NOT close a door-sized
    # missing interval by treating disconnected end pieces as one wall.
    intervals.sort()
    start, stop = intervals[0]
    for lo, hi in intervals[1:]:
        if lo > stop + alignment_tolerance_pt:
            if start <= alignment_tolerance_pt and stop >= length - alignment_tolerance_pt:
                return True
            start, stop = lo, hi
        else:
            stop = max(stop, hi)
    return start <= alignment_tolerance_pt and stop >= length - alignment_tolerance_pt


JAMB_LINK_MIN_ANGLE_DEG = 60.0     # "across" a closed leaf: at least this far from parallel to it


def _links_two_door_hinges(gap: OpeningGapCandidate, swings: Sequence[DoorSwingClosure]) -> bool:
    if not swings:
        return False
    gx, gy = gap.end_b[0] - gap.end_a[0], gap.end_b[1] - gap.end_a[1]
    glen = math.hypot(gx, gy)
    if glen <= 0.0:
        return False
    tol = CLOSURE_HALF_WIDTH_PT
    cos_max = math.cos(math.radians(JAMB_LINK_MIN_ANGLE_DEG))

    def across_hinges(end: Tuple[float, float]) -> set:
        out = set()
        for swing in swings:
            if math.dist(end, swing.hinge) > tol:
                continue
            lx, ly = swing.closed_end[0] - swing.hinge[0], swing.closed_end[1] - swing.hinge[1]
            llen = math.hypot(lx, ly)
            if llen > 0.0 and abs(gx * lx + gy * ly) / (glen * llen) <= cos_max:
                out.add(swing.closure_id)
        return out

    at_a, at_b = across_hinges(gap.end_a), across_hinges(gap.end_b)
    return bool(at_a) and bool(at_b) and any(x != y for x in at_a for y in at_b)


def _cell_id(poly: Polygon) -> str:
    return stable_contract_id("structural_room_region", {
        "ring": _round_ring(poly.exterior.coords), "holes": [list(_round_ring(r.coords)) for r in poly.interiors]})


def _fixture_hosts(
    polys: Sequence[Polygon],
    named: Sequence[bool],
    unknown_thickness_zone: Any,
) -> Tuple[Dict[int, int], Optional[float]]:
    """(unnamed cell index -> the one named region it may be a fixture of, separation bound used). DIAGNOSTIC ONLY: the shape
    test below is not positive fixture evidence and never removes or merges a region.

    A vanity, a shower stall, a cistern box or a built-in robe is drawn with outlines far thinner than the walls of the sheet
    (a glass screen, a bench edge): two cells that face each other across such an outline are one floor. The yardstick is the
    sheet's own wall: every region boundary is sampled and each sample's distance to the nearest other region is the thickness of
    the ink between them; the length-weighted median of those distances is the typical wall of this sheet, whatever its scale or
    drawing style. Samples on doorway chords, door swings and single-stroke walls (whose thickness is not drawn) are not read.
    A cell is a fixture cell of a named region when, along at least ``FIXTURE_MIN_CONTACT_FRACTION`` of its boundary, it lies
    closer than ``FIXTURE_SEPARATION_FRACTION`` of that typical wall to that region, and to no other region, and it is shallow
    (inscribed radius at most ``FIXTURE_MAX_INRADIUS_IN_WALLS`` typical walls: a stall, bench, tub or robe, not a corridor or an
    unnamed kitchen). A named cell is a room by the source's own text and is never absorbed; with two candidate hosts nothing is
    chosen.
    """
    if len(polys) < 2:
        return {}, None
    tree = STRtree(list(polys))
    search = 2.0 * MAX_FACE_GAP_PT
    readings: List[Tuple[int, int, float, float]] = []          # (cell, nearest other region, separation) per boundary sample
    for a, cell in enumerate(polys):
        ring = cell.exterior
        count = max(4, min(FIXTURE_MAX_SAMPLES_PER_CELL, int(ring.length / FIXTURE_SAMPLE_STEP_PT)))
        for i in range(count):
            point = ring.interpolate((i + 0.5) * ring.length / count)
            if unknown_thickness_zone is not None and unknown_thickness_zone.contains(point):
                continue
            best: Optional[Tuple[float, int]] = None
            for k in tree.query(point.buffer(search), predicate="intersects"):
                b = int(k)
                if b != a:
                    d = polys[b].distance(point)
                    if best is None or (d, b) < best:
                        best = (d, b)
            if best is not None and best[0] <= search:
                readings.append((a, best[1], best[0], ring.length / count))
    if not readings:
        return {}, None
    ordered = sorted((r[2], r[3]) for r in readings)
    half_weight, acc, typical = 0.5 * sum(w for _d, w in ordered), 0.0, ordered[-1][0]
    for d, w in ordered:
        acc += w
        if acc >= half_weight:
            typical = d
            break
    bound = round(FIXTURE_SEPARATION_FRACTION * typical, 4)
    if bound <= 0.0:
        return {}, bound
    contact: Dict[Tuple[int, int], float] = defaultdict(float)
    for a, b, d, w in readings:
        if d < bound:
            contact[(a, b)] += w
    out: Dict[int, int] = {}
    for a, cell in enumerate(polys):
        if named[a]:
            continue
        hosts = [b for (c, b), length in contact.items() if c == a and length >= FIXTURE_MIN_CONTACT_FRACTION * cell.exterior.length]
        if len(hosts) != 1 or not named[hosts[0]] or polys[hosts[0]].area <= cell.area:
            continue
        try:
            depth = float(shapely.maximum_inscribed_circle(cell, tolerance=max(typical / 8.0, 0.05)).length)
        except Exception:
            continue
        if depth <= FIXTURE_MAX_INRADIUS_IN_WALLS * typical:
            out[a] = hosts[0]
    return out, bound
SAME_APERTURE_ANGLE_DEG = 5.0
SWING_SUPPORT_DISTANCE_PT = MAX_FACE_GAP_PT     # a hinge or closed end farther than one wall-pairing bound from wall ink is unhung
SAME_APERTURE_MIN_OVERLAP = 0.5


def _same_aperture_chord(swing: DoorSwingClosure, chord_lines: Sequence[Tuple[str, LineString]],
                         half: float) -> Tuple[Optional[str], bool]:
    """The typed chord that closes the same aperture as this swing's closed leaf: parallel, on its line within a closure
    half-width, overlapping at least half of the shorter of the two. Returns (chord id or None, ambiguous).

    Several matching chords are one aperture only when their spans along the leaf overlap one another (a gap typed on each
    face of one wall): then the one overlapping the leaf most (then id) is the twin. Matching chords that do not overlap one
    another are different apertures under one leaf: the pairing is ambiguous, no twin is chosen, and the caller keeps the
    swing's own leaf as the doorway closure."""
    hx, hy = swing.hinge
    cx, cy = swing.closed_end
    length = math.hypot(cx - hx, cy - hy)
    if length <= 0.0:
        return None, False
    ux, uy = (cx - hx) / length, (cy - hy) / length
    matches: List[Tuple[float, str, float, float]] = []             # (-overlap, id, t0, t1)
    for cid, line in chord_lines:
        (ax, ay), (bx, by) = line.coords[0], line.coords[-1]
        chord_len = math.hypot(bx - ax, by - ay)
        if chord_len <= 0.0:
            continue
        if abs((bx - ax) * uy - (by - ay) * ux) / chord_len > math.sin(math.radians(SAME_APERTURE_ANGLE_DEG)):
            continue
        if max(abs((ax - hx) * uy - (ay - hy) * ux), abs((bx - hx) * uy - (by - hy) * ux)) > half:
            continue
        t0, t1 = sorted(((ax - hx) * ux + (ay - hy) * uy, (bx - hx) * ux + (by - hy) * uy))
        overlap = min(t1, length) - max(t0, 0.0)
        if overlap >= SAME_APERTURE_MIN_OVERLAP * min(length, chord_len):
            matches.append((-overlap, cid, t0, t1))
    if not matches:
        return None, False
    for i, (_o1, _c1, a0, a1) in enumerate(matches):
        for _o2, _c2, b0, b1 in matches[i + 1:]:
            shared = min(a1, b1) - max(a0, b0)
            if shared < SAME_APERTURE_MIN_OVERLAP * min(a1 - a0, b1 - b0):
                return None, True
    return min(matches)[1], False


def derive_structural_room_regions(
    segments: Sequence[Mapping[str, Any]],
    report: StructuralWallInkReport,
    partition: Optional[PartitionInkReport] = None,
    *,
    labels: Sequence[RegionLabelInput] = (),
    door_swings: Sequence[DoorSwingClosure] = (),
) -> StructuralRoomRegionReport:
    """See the module docstring. Pure, deterministic, input-order invariant; never mutates its inputs."""
    geometry: Dict[str, Tuple[float, float, float, float]] = {}
    seen: set = set()
    for position, segment in enumerate(segments):
        ident = str(segment.get("id") if segment.get("id") not in (None, "") else f"anon:{position}")
        if ident in seen:
            raise ValueError("source primitive ids must be unique")
        seen.add(ident)
        p = _endpoints(segment)
        if p is not None:
            geometry[ident] = p

    single_stroke = {d.source_primitive_id for d in report.decisions if REASON_HEAVIEST_SINGLE_STROKE_NETWORK in d.reason_codes}
    named = set(report.ids_with(WALL_NETWORK_INK_CANDIDATE)) | (set(partition.ids_with(PARTITION_INK_CANDIDATE)) if partition is not None else set())
    if not named <= seen:
        raise ValueError("the structural reports name primitives that are not in these segments")
    tiers: Dict[str, int] = {i: TIER_STRUCTURAL for i in report.ids_with(WALL_NETWORK_INK_CANDIDATE) if i in geometry}
    if partition is not None:
        for ident in partition.ids_with(PARTITION_INK_CANDIDATE):
            if ident in geometry and ident not in tiers:
                tiers[ident] = TIER_PARTITION
    members = {i: geometry[i] for i in sorted(tiers) if math.hypot(geometry[i][2] - geometry[i][0], geometry[i][3] - geometry[i][1]) > 0.0}
    proposed_chords = _chords(report.opening_gaps, partition.opening_gaps if partition is not None else ())
    # A typed wall-face gap is still only a hypothesis. If its line is actually
    # occupied by continuous authenticated wall-network ink, do not use it to
    # divide a room. Keep the rejected chord IDs visible for the overlay.
    suppressed = tuple(cid for cid, gap in proposed_chords.items()
                       if _gap_covered_by_physical_wall(gap, members))
    chords = {cid: gap for cid, gap in proposed_chords.items() if cid not in suppressed}
    # A typed gap whose two ends are the hinge jambs of two DIFFERENT drawn doors, running across both closed leaves, joins
    # two doorways across a room (a corridor between facing doors); it is not an opening in either wall. The opening of a
    # door runs along its own closed leaf, so a gap collinear with a swing is never touched here.
    jamb_links = tuple(cid for cid, gap in chords.items() if _links_two_door_hinges(gap, door_swings))
    chords = {cid: gap for cid, gap in chords.items() if cid not in jamb_links}
    if not members:
        return StructuralRoomRegionReport((), CLOSURE_HALF_WIDTH_PT, (), (), (), (), 0, (REASON_NO_STRUCTURAL_INK,))
    if len(members) + len(chords) > MAX_REGION_INPUT_PRIMITIVES:
        return StructuralRoomRegionReport((), CLOSURE_HALF_WIDTH_PT, (), (), (), (), 0, (REASON_SCOPE_TOO_LARGE,))

    half = CLOSURE_HALF_WIDTH_PT

    barrier_keys: List[Tuple[str, str]] = []                  # (kind, id)
    lines: List[LineString] = []
    for ident, p in members.items():
        barrier_keys.append(("primitive", ident))
        lines.append(LineString([(p[0], p[1]), (p[2], p[3])]))
    for cid, gap in chords.items():
        if (gap.end_a[0], gap.end_a[1]) == (gap.end_b[0], gap.end_b[1]):
            continue
        barrier_keys.append(("chord", cid))
        lines.append(LineString([gap.end_a, gap.end_b]))
    # A drawn door swing is the source's own statement of a doorway: its closed leaf (hinge -> closed end) closes the gap
    # even where the jambs are not two facing ends of one wall face (a stub against a crossing wall).
    swing_ids: List[str] = []
    unsupported_swings: List[str] = []
    duplicate_swings: List[Tuple[str, str]] = []
    ambiguous_swings: List[str] = []
    member_tree = STRtree([LineString([(p[0], p[1]), (p[2], p[3])]) for p in members.values()]) if members else None
    chord_lines = [(cid, LineString([gap.end_a, gap.end_b])) for cid, gap in chords.items()
                   if (gap.end_a[0], gap.end_a[1]) != (gap.end_b[0], gap.end_b[1])]
    for swing in sorted({s.closure_id: s for s in door_swings}.values(), key=lambda s: s.closure_id):
        if tuple(swing.hinge) == tuple(swing.closed_end):
            continue
        # A door hangs on a wall: its hinge and its closed leaf's far end both stand on wall ink (a jamb, a face end, within one
        # wall-pairing bound, since a drawn frame offsets the hinge from the face). A
        # quarter arc with a leaf that stands free of the wall network is furniture or a fitting, never a doorway closure.
        if member_tree is None or not all(
                len(member_tree.query(Point(q).buffer(SWING_SUPPORT_DISTANCE_PT + _EPS_PT), predicate="intersects")) > 0
                for q in (swing.hinge, swing.closed_end)):
            unsupported_swings.append(swing.closure_id)
            continue
        # One physical aperture, one closure: a typed gap chord along the same leaf line already closes this doorway.
        twin, ambiguous = _same_aperture_chord(swing, chord_lines, half)
        if ambiguous:
            ambiguous_swings.append(swing.closure_id)
        if twin is not None:
            duplicate_swings.append((swing.closure_id, twin))
            continue
        barrier_keys.append(("swing", swing.closure_id))
        lines.append(LineString([swing.hinge, swing.closed_end]))
        swing_ids.append(swing.closure_id)
    buffers = [ln.buffer(half, cap_style="square", join_style="mitre") for ln in lines]
    barrier = unary_union(buffers)
    minx, miny, maxx, maxy = barrier.bounds
    margin = 10.0 * half
    frame = box(minx - margin, miny - margin, maxx + margin, maxy + margin)
    free = frame.difference(barrier)
    if MIN_PASSAGE_HALF_WIDTH_PT > 0.0:
        # A wall drawn thicker than the pairing bound leaves a sliver of free space between its two face barriers; at each
        # wall end the sliver opens into a doorway, so two rooms would join through the inside of a wall. No real passage is
        # this narrow at any plan scale: open the free space by the passage half-width (removes slivers, keeps rooms).
        opened = free.buffer(-MIN_PASSAGE_HALF_WIDTH_PT, join_style="mitre").buffer(MIN_PASSAGE_HALF_WIDTH_PT, join_style="mitre")
        free = opened.intersection(free)
    pieces: List[Polygon] = [g for g in (list(free.geoms) if hasattr(free, "geoms") else [free]) if isinstance(g, Polygon) and not g.is_empty]
    exterior_piece: Optional[Polygon] = None
    enclosed: List[Polygon] = []
    fb = frame.bounds
    for piece in pieces:
        if all(abs(a - b) <= 1e-3 for a, b in zip(piece.bounds, fb)):
            exterior_piece = piece
        else:
            enclosed.append(piece)

    min_area = MIN_REGION_AREA_IN_CLOSURE_SQUARES * half * half
    line_tree = STRtree(lines)
    listed: List[Tuple[Polygon, Polygon]] = []                 # (free cell, region polygon = cell grown back to the faces)
    discarded = 0
    for cell in enclosed:
        grown = cell.buffer(half, join_style="mitre")
        if grown.area < min_area:
            discarded += 1
            continue
        listed.append((cell, grown))

    def touching(cell: Polygon) -> List[int]:
        """Barrier lines that run along the cell's boundary (not lines that merely end near one of its corners)."""
        out = []
        boundary = cell.boundary
        for k in line_tree.query(cell.buffer(half + _EPS_PT), predicate="intersects"):
            line = lines[int(k)]
            shared = boundary.intersection(line.buffer(half + _EPS_PT)).length
            if shared >= SHARED_BOUNDARY_FRACTION * line.length:
                out.append(int(k))
        return sorted(out)

    label_boxes = [(lab, box(*lab.bbox), Point((lab.bbox[0] + lab.bbox[2]) / 2.0, (lab.bbox[1] + lab.bbox[3]) / 2.0))
                   for lab in sorted(labels, key=lambda x: x.label_id)]
    glyph_boxes = [(k, g, box(*g.bbox), Point((g.bbox[0] + g.bbox[2]) / 2.0, (g.bbox[1] + g.bbox[3]) / 2.0))
                   for k, g in enumerate(report.glyph_runs)]

    grown_polys: List[Polygon] = []
    for _cell, grown in listed:
        poly = shapely.normalize(grown) if isinstance(grown, Polygon) else grown
        if not isinstance(poly, Polygon):
            poly = max(list(poly.geoms), key=lambda g: g.area)
        grown_polys.append(poly)

    # Fixture cells (see ``_fixture_hosts``). Without printed room names there is no named host, so nothing is merged.
    fixture_bound: Optional[float] = None
    hosts: Dict[int, int] = {}
    if label_boxes and len(grown_polys) >= 2:
        named = [any(poly.contains(centre) for _lab, _lbox, centre in label_boxes) for poly in grown_polys]
        unknown = [lines[k] for k, key in enumerate(barrier_keys)
                   if key[0] in ("chord", "swing") or (key[0] == "primitive" and key[1] in single_stroke)]
        zone = unary_union([ln.buffer(2.0 * half, cap_style="square") for ln in unknown]) if unknown else None
        hosts, fixture_bound = _fixture_hosts(grown_polys, named, zone)
    # Diagnostic only: a thin divider, an unnamed shallow cell and a named neighbour are not positive fixture evidence. Every cell
    # stays a listed region; removal would need an independently authenticated native fixture witness (term, legend or symbol
    # ownership) and a structural-face veto, neither of which this shadow has.
    candidates: List[Tuple[str, str]] = sorted((_cell_id(grown_polys[a]), _cell_id(grown_polys[b])) for a, b in hosts.items())

    regions: List[RoomRegion] = []
    for index, (cell, grown) in enumerate(listed):
        poly = grown_polys[index]
        touched = touching(cell)
        prim_ids = tuple(sorted(barrier_keys[k][1] for k in touched if barrier_keys[k][0] == "primitive"))
        chord_ids = tuple(sorted(barrier_keys[k][1] for k in touched if barrier_keys[k][0] in ("chord", "swing")))
        tier_counts = (sum(1 for i in prim_ids if tiers[i] == TIER_STRUCTURAL), sum(1 for i in prim_ids if tiers[i] == TIER_PARTITION))
        kinds: Dict[str, int] = defaultdict(int)
        for i in prim_ids:
            kinds[KIND_PARTITION if tiers[i] == TIER_PARTITION else KIND_SINGLE_STROKE if i in single_stroke else KIND_PAIRED_FACE] += 1
        try:
            inradius = float(shapely.maximum_inscribed_circle(poly, tolerance=max(half / 4.0, 0.05)).length)
        except Exception:
            inradius = 0.0
        found: List[RegionLabelCandidate] = []
        for lab, lbox, centre in label_boxes:
            if poly.contains(centre):
                found.append(RegionLabelCandidate(
                    lab.label_id, lab.text, lab.trust, (round(centre.x, 2), round(centre.y, 2)),
                    tuple(round(float(v), 2) for v in lab.bbox), not poly.contains(lbox), tuple(lab.source_word_ids)))
        runs: List[RegionGlyphRunRef] = []
        for k, g, gbox, centre in glyph_boxes:
            if poly.contains(centre):
                runs.append(RegionGlyphRunRef(k, (round(centre.x, 2), round(centre.y, 2)), tuple(round(float(v), 2) for v in g.bbox),
                                              g.path_count, g.touches_wall_network, not poly.contains(gbox)))
        exterior_ring = _round_ring(poly.exterior.coords)
        region_id = stable_contract_id("structural_room_region", {
            "ring": exterior_ring, "holes": [list(_round_ring(r.coords)) for r in poly.interiors]})
        regions.append(RoomRegion(
            region_id=region_id, polygon=exterior_ring, hole_count=len(poly.interiors),
            area_pt2=round(poly.area, 3), gross_area_pt2=round(Polygon(poly.exterior).area, 3),
            bbox=tuple(round(float(v), 2) for v in poly.bounds), inradius_pt=round(inradius, 3),
            boundary_primitive_ids=prim_ids, boundary_tier_counts=tier_counts, boundary_evidence_kinds=tuple(sorted(kinds.items())),
            closure_chord_ids=chord_ids,
            labels=tuple(found), glyph_runs=tuple(runs),
            multi_label=len({f.label_id for f in found}) >= 2))
    regions.sort(key=lambda r: (-r.area_pt2, r.bbox, r.region_id))

    exterior_ids: set = set()
    if exterior_piece is not None:
        exterior_ids = {barrier_keys[k][1] for k in touching(exterior_piece) if barrier_keys[k][0] == "primitive"}
    enclosed_ids: set = set()
    for cell in enclosed:
        enclosed_ids |= {barrier_keys[k][1] for k in touching(cell) if barrier_keys[k][0] == "primitive"}
    interior_only = sorted(enclosed_ids - exterior_ids)
    within = sorted(i for i in members if i not in exterior_ids and i not in enclosed_ids)
    return StructuralRoomRegionReport(
        regions=tuple(regions), closure_half_width_pt=half, exterior_adjacent_primitive_ids=tuple(sorted(exterior_ids)),
        interior_only_primitive_ids=tuple(interior_only), within_wall_body_primitive_ids=tuple(within),
        chord_ids=tuple(chords), discarded_fragment_count=discarded,
        suppressed_wall_covered_chord_ids=suppressed,
        door_swing_closure_ids=tuple(swing_ids),
        suppressed_jamb_link_chord_ids=jamb_links,
        fixture_cell_candidates=tuple(candidates),
        fixture_separation_bound_pt=fixture_bound,
        unsupported_door_swing_ids=tuple(unsupported_swings),
        same_aperture_swing_chords=tuple(duplicate_swings),
        ambiguous_aperture_swing_ids=tuple(ambiguous_swings))
