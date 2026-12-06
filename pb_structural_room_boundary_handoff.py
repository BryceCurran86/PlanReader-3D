"""Geometry-side handoff of a structural room region to the authenticated room-face consumer (topology only).

Why this exists. ``pb_structural_room_region_shadow`` finds enclosed regions from wall ink, typed opening gaps and door swings,
but its output is a shadow: polygons and primitive ids with no source binding and no wall identity. The authenticated
room-face consumer (``pb_source_room_face_authority.SourceRoomFaceRecord``) needs a source-bound face whose every boundary
edge has one authenticated wall owner. This module is the typed bridge between the two. It does not decide anything the
consumer owns.

What it does. For one region it walks the region's exterior ring in order and types every edge:

* ``physical_wall_face``: the edge runs along a structural/partition primitive of the region's own boundary ancestry; it
  carries that primitive id and, only when the caller supplies it, the authenticated wall id that owns the primitive;
* ``virtual_doorway``: the edge runs along a typed opening-gap chord or a door-swing closed leaf that closed the region; it
  carries the chord/closure id and never a wall id (a doorway is not a wall and is never a deduction here);
* ``unowned``: no barrier of the region's ancestry explains the edge.

Consecutive edges of one kind and one source are joined into one ordered segment. The handoff is
``candidate_ready_for_authority`` only when the source binding is complete and matches the consumer's requested scope
(document, revision, source hash, page, viewport), every physical segment has exactly one authenticated wall owner, no edge
is unowned, the region carries exactly one printed name (the expected one when the caller names it), and the region id is
not handed off twice with different geometry. Otherwise it abstains with every reason that applies.

What it never does. It grants no room or measurement authority, invents no wall id (wall owners come only from the caller's
authenticated mapping), merges or splits no region, and carries no scale: areas stay in square page points and the caller's
scale status is passed through unread.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from pb_migration_contracts import stable_contract_id
from pb_source_door_swing_closure import DoorSwingClosure
from pb_structural_room_region_shadow import RoomRegion, chord_id
from pb_structural_wall_ink_shadow import OpeningGapCandidate

ROOM_BOUNDARY_HANDOFF_SCHEMA_VERSION = "1.0.0"

KIND_PHYSICAL = "physical_wall_face"
KIND_VIRTUAL = "virtual_doorway"
KIND_UNOWNED = "unowned"

STATUS_READY = "candidate_ready_for_authority"
STATUS_ABSTAINED = "abstained"
# One region holding several printed room names with no source partition between them (an open-plan section). Handed to
# the consumer as a parent group, never as any one room: no name is assigned a face of its own, nothing is split, and
# whether an opening is a passage or a door is not decided here.
STATUS_OPEN_SECTION = "open_section_parent_ready_for_authority"

REASON_BINDING_INCOMPLETE = "source_binding_incomplete"
REASON_BINDING_MISMATCH = "source_binding_does_not_match_requested_scope"
REASON_UNOWNED_EDGE = "boundary_edge_without_source_barrier"
REASON_MISSING_WALL_OWNER = "physical_edge_without_authenticated_wall_owner"
REASON_AMBIGUOUS_WALL_OWNER = "physical_edge_with_more_than_one_wall_owner"
REASON_NO_LABEL = "region_without_printed_room_name"
REASON_MULTI_LABEL = "region_with_more_than_one_printed_room_name"
REASON_LABEL_MISMATCH = "region_name_is_not_the_expected_room"
REASON_DUPLICATE_IDENTITY = "region_identity_handed_off_twice_with_different_geometry"
REASON_DEGENERATE = "region_ring_degenerate"
REASON_PARTIAL_WALL_OWNER = "physical_edge_only_partly_owned_by_authenticated_walls"
REASON_OWNER_SCOPE_MISSING = "wall_owner_map_without_source_scope"
REASON_OWNER_SCOPE_MISMATCH = "wall_owner_map_from_another_source_scope"

EDGE_PARALLEL_TOL_DEG = 3.0
EDGE_OFFSET_TOL_PT = 1.0          # an edge of the grown region lies on its barrier line to well within a closure half-width
EDGE_SPAN_TOL_PT = 1.0
MIN_EDGE_PT = 1e-6


@dataclass(frozen=True)
class SourceBinding:
    document_id: str
    revision_id: str
    source_sha256: str
    page_id: str
    viewport_id: str
    scale_status: str = "unresolved"          # passed through unread; this module never resolves scale

    def complete(self) -> bool:
        return all(isinstance(v, str) and v.strip() for v in
                   (self.document_id, self.revision_id, self.source_sha256, self.page_id, self.viewport_id))

    def scope(self) -> Tuple[str, str, str, str, str]:
        return (self.document_id, self.revision_id, self.source_sha256, self.page_id, self.viewport_id)


@dataclass(frozen=True)
class BoundarySegment:
    start: Tuple[float, float]
    end: Tuple[float, float]
    kind: str
    source_ids: Tuple[str, ...]               # primitive ids (physical) or chord / closure ids (virtual)
    wall_id: Optional[str]                    # the caller's authenticated wall owner; never set on a virtual edge
    length_pt: float


@dataclass(frozen=True)
class RoomBoundaryHandoff:
    handoff_id: str
    region_id: str
    binding: SourceBinding
    room_label_texts: Tuple[str, ...]
    segments: Tuple[BoundarySegment, ...]
    bounding_wall_ids: Tuple[str, ...]
    virtual_edge_ids: Tuple[str, ...]
    area_page_pts2: float
    status: str
    reason_codes: Tuple[str, ...]
    schema_version: str = ROOM_BOUNDARY_HANDOFF_SCHEMA_VERSION
    topology_only: bool = True
    room_authority_granted: bool = False
    measurement_authorized: bool = False


Line = Tuple[str, str, Tuple[float, float], Tuple[float, float]]       # (kind, id, a, b)


def _xy4(segment: Mapping[str, object]) -> Optional[Tuple[Tuple[float, float], Tuple[float, float]]]:
    try:
        vals = [float(segment[k]) for k in ("x1", "y1", "x2", "y2")]        # type: ignore[arg-type]
    except (KeyError, TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in vals):
        return None
    return (vals[0], vals[1]), (vals[2], vals[3])


def _explains(edge_a: Tuple[float, float], edge_b: Tuple[float, float], a: Tuple[float, float], b: Tuple[float, float]) -> float:
    """Length of ``edge`` explained by line ``a-b`` (parallel, on the line, inside its span); 0.0 when it does not."""
    ex, ey = edge_b[0] - edge_a[0], edge_b[1] - edge_a[1]
    lx, ly = b[0] - a[0], b[1] - a[1]
    le, ll = math.hypot(ex, ey), math.hypot(lx, ly)
    if le < MIN_EDGE_PT or ll < MIN_EDGE_PT:
        return 0.0
    ux, uy = lx / ll, ly / ll
    if abs(ex * uy - ey * ux) / le > math.sin(math.radians(EDGE_PARALLEL_TOL_DEG)):
        return 0.0
    for p in (edge_a, edge_b):
        if abs((p[0] - a[0]) * uy - (p[1] - a[1]) * ux) > EDGE_OFFSET_TOL_PT:
            return 0.0
    t0 = (edge_a[0] - a[0]) * ux + (edge_a[1] - a[1]) * uy
    t1 = (edge_b[0] - a[0]) * ux + (edge_b[1] - a[1]) * uy
    lo, hi = max(min(t0, t1), 0.0), min(max(t0, t1), ll)
    return max(0.0, hi - lo)


def _region_lines(region: RoomRegion, segments: Sequence[Mapping[str, object]],
                  gaps: Sequence[OpeningGapCandidate], swings: Sequence[DoorSwingClosure]) -> List[Line]:
    wanted = set(region.boundary_primitive_ids)
    lines: List[Line] = []
    for position, segment in enumerate(segments):
        ident = segment.get("id")
        key = str(ident if ident not in (None, "") else f"anon:{position}")
        if key in wanted:
            pts = _xy4(segment)
            if pts is not None:
                lines.append((KIND_PHYSICAL, key, pts[0], pts[1]))
    closing = set(region.closure_chord_ids)
    for gap in gaps:
        cid = chord_id(gap)
        if cid in closing:
            lines.append((KIND_VIRTUAL, cid, tuple(gap.end_a), tuple(gap.end_b)))          # type: ignore[arg-type]
    for swing in swings:
        if swing.closure_id in closing:
            lines.append((KIND_VIRTUAL, swing.closure_id, tuple(swing.hinge), tuple(swing.closed_end)))   # type: ignore[arg-type]
    return sorted(set(lines))


def _status(reasons: Sequence[str]) -> str:
    """Ready as one room only with no reason; an open section only when the one thing short of a room is several names."""
    if not reasons:
        return STATUS_READY
    if set(reasons) == {REASON_MULTI_LABEL}:
        return STATUS_OPEN_SECTION
    return STATUS_ABSTAINED


def _owners_of(wall_owner_of: Mapping[str, object], primitive_id: str) -> set:
    """The non-blank wall ids owning one primitive; a bare string is one owner, never a sequence of characters."""
    value = wall_owner_of.get(primitive_id)
    if value is None:
        return set()
    items = (value,) if isinstance(value, str) else value if isinstance(value, (tuple, list, set, frozenset)) else ()
    return {w.strip() for w in items if isinstance(w, str) and w.strip()}


def room_boundary_handoff(
    region: RoomRegion,
    *,
    segments: Sequence[Mapping[str, object]],
    gaps: Sequence[OpeningGapCandidate] = (),
    swings: Sequence[DoorSwingClosure] = (),
    binding: SourceBinding,
    requested: SourceBinding,
    wall_owner_of: Mapping[str, Sequence[str]],
    owner_binding: Optional[SourceBinding] = None,
    expected_room_text: Optional[str] = None,
) -> RoomBoundaryHandoff:
    """Type and order one region's boundary for the authenticated consumer. Pure and deterministic.

    ``binding`` is the source scope the region was derived under; ``requested`` is the consumer's scope. ``wall_owner_of``
    maps a source primitive id to the authenticated wall ids that own it (from the consumer's own wall authority), and
    ``owner_binding`` is the source scope that map was produced under: a map from another document, revision, page or
    viewport, or one without a scope, owns nothing here. Every primitive on a physical edge must be owned, by one wall."""
    reasons: List[str] = []
    if not binding.complete() or not requested.complete():
        reasons.append(REASON_BINDING_INCOMPLETE)
    elif binding.scope() != requested.scope():
        reasons.append(REASON_BINDING_MISMATCH)
    if owner_binding is None or not owner_binding.complete():
        reasons.append(REASON_OWNER_SCOPE_MISSING)
    elif owner_binding.scope() != requested.scope():
        reasons.append(REASON_OWNER_SCOPE_MISMATCH)
    texts = tuple(sorted({lab.text for lab in region.labels}))
    if not texts:
        reasons.append(REASON_NO_LABEL)
    else:
        if len({lab.label_id for lab in region.labels}) > 1 or region.multi_label:
            reasons.append(REASON_MULTI_LABEL)
        if expected_room_text is not None and expected_room_text not in texts:
            reasons.append(REASON_LABEL_MISMATCH)

    ring = list(region.polygon)
    if len(ring) >= 2 and ring[0] == ring[-1]:
        ring = ring[:-1]
    lines = _region_lines(region, segments, gaps, swings)
    typed: List[Tuple[str, Tuple[str, ...], Tuple[float, float], Tuple[float, float]]] = []
    if len(ring) < 3:
        reasons.append(REASON_DEGENERATE)
    pieces: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    for k in range(len(ring) if len(ring) >= 3 else 0):
        a, b = ring[k], ring[(k + 1) % len(ring)]
        if math.dist(a, b) < MIN_EDGE_PT:
            continue
        # A ring edge may run along several barriers (a wall face, the doorway chord, the next face): split it at the ends of
        # every barrier lying on it so each piece is typed by the one barrier that explains it.
        length = math.dist(a, b)
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        cuts = {0.0, length}
        for _kind, _ident, la, lb in lines:
            if _explains(a, b, la, lb) <= 0.0:
                continue
            for q in (la, lb):
                t = (q[0] - a[0]) * ux + (q[1] - a[1]) * uy
                if EDGE_SPAN_TOL_PT < t < length - EDGE_SPAN_TOL_PT:
                    cuts.add(round(t, 6))
        ts = sorted(cuts)
        for t0, t1 in zip(ts, ts[1:]):
            pieces.append(((a[0] + ux * t0, a[1] + uy * t0), (a[0] + ux * t1, a[1] + uy * t1)))
    for a, b in pieces:
        scored = [(round(_explains(a, b, la, lb), 6), kind, ident) for kind, ident, la, lb in lines]
        best = max((s for s, _k, _i in scored), default=0.0)
        if best <= 0.0 or best < math.dist(a, b) - 2.0 * EDGE_SPAN_TOL_PT:      # a barrier explains a piece only by covering it
            typed.append((KIND_UNOWNED, (), a, b))
            continue
        winners = [(kind, ident) for s, kind, ident in scored if s >= best - 1e-6]
        kinds = {kind for kind, _ in winners}
        # A face and a chord can both lie on the line of a doorway jamb; the larger explained length decides, and a tie
        # keeps the physical reading only when every winner is physical.
        kind = KIND_PHYSICAL if kinds == {KIND_PHYSICAL} else KIND_VIRTUAL if kinds == {KIND_VIRTUAL} else KIND_VIRTUAL
        typed.append((kind, tuple(sorted(i for k2, i in winners if k2 == kind)), a, b))

    # Rotate so the ring starts at a change of kind/source, then join consecutive edges with one kind and source set.
    if typed:
        starts = [i for i in range(len(typed)) if typed[i][:2] != typed[i - 1][:2]]
        if starts:
            first = min(starts, key=lambda i: (typed[i][2], typed[i][0], typed[i][1]))
            typed = typed[first:] + typed[:first]
    joined: List[List[object]] = []
    for kind, ids, a, b in typed:
        if joined and joined[-1][0] == kind and joined[-1][1] == ids:
            joined[-1][3] = b
            joined[-1][4] = float(joined[-1][4]) + math.dist(a, b)            # type: ignore[arg-type]
        else:
            joined.append([kind, ids, a, b, math.dist(a, b)])

    out: List[BoundarySegment] = []
    walls: set = set()
    virtual: set = set()
    missing = ambiguous = unowned = partial = False
    for kind, ids, a, b, length in joined:
        wall: Optional[str] = None
        if kind == KIND_PHYSICAL:
            per_id = [_owners_of(wall_owner_of, i) for i in ids]                    # type: ignore[union-attr]
            owners = sorted(set().union(*per_id)) if per_id else []
            if owners and not all(per_id):
                partial = True                                                    # some primitives of the edge unowned
            if not owners or not all(per_id):
                missing = True
            elif len(owners) > 1:
                ambiguous = True
            else:
                wall = owners[0]
                walls.add(wall)
        elif kind == KIND_VIRTUAL:
            virtual.update(ids)                                                   # type: ignore[arg-type]
        else:
            unowned = True
        out.append(BoundarySegment((round(a[0], 3), round(a[1], 3)), (round(b[0], 3), round(b[1], 3)),   # type: ignore[index]
                                   str(kind), tuple(ids), wall, round(float(length), 3)))          # type: ignore[arg-type]
    if unowned:
        reasons.append(REASON_UNOWNED_EDGE)
    if missing:
        reasons.append(REASON_MISSING_WALL_OWNER)
    if ambiguous:
        reasons.append(REASON_AMBIGUOUS_WALL_OWNER)
    if partial:
        reasons.append(REASON_PARTIAL_WALL_OWNER)

    handoff_id = stable_contract_id("structural_room_boundary_handoff", {
        "region": region.region_id, "scope": list(binding.scope()),
        "segments": [[s.kind, list(s.source_ids), s.wall_id, list(s.start), list(s.end)] for s in out]})
    return RoomBoundaryHandoff(
        handoff_id=handoff_id, region_id=region.region_id, binding=binding, room_label_texts=texts,
        segments=tuple(out), bounding_wall_ids=tuple(sorted(walls)), virtual_edge_ids=tuple(sorted(virtual)),
        area_page_pts2=region.area_pt2, status=_status(reasons),
        reason_codes=tuple(sorted(set(reasons))))


def room_boundary_handoffs(
    regions: Sequence[RoomRegion],
    **kwargs: object,
) -> Tuple[RoomBoundaryHandoff, ...]:
    """Hand off a batch; a region id that appears twice with different geometry abstains in every copy."""
    rings: Dict[str, set] = {}
    for region in regions:
        rings.setdefault(region.region_id, set()).add(region.polygon)
    out = []
    seen: set = set()
    for region in sorted(regions, key=lambda r: (r.region_id, r.polygon)):
        if (region.region_id, region.polygon) in seen:
            continue
        seen.add((region.region_id, region.polygon))
        handoff = room_boundary_handoff(region, **kwargs)                        # type: ignore[arg-type]
        if len(rings[region.region_id]) > 1:
            reasons = tuple(sorted(set(handoff.reason_codes) | {REASON_DUPLICATE_IDENTITY}))
            handoff = RoomBoundaryHandoff(**{**handoff.__dict__, "status": STATUS_ABSTAINED, "reason_codes": reasons})
        out.append(handoff)
    return tuple(out)
