"""Source-bound wall-owner map from one W4 wall scope, and the W4 producer chain region -> handoff -> edge receipts (pure).

``pb_structural_room_boundary_handoff.room_boundary_handoff`` needs, from the consumer's own wall authority, a map
``source primitive id -> wall ids owning it`` and the source scope that map was produced under. The W4 producer already
holds both: each ``PhysicalWallCandidateRecord`` of a ``PhysicalWallCandidateScopeResult`` names its wall
(``wall_candidate_id``) and, through ``physical_identity.source_primitive_ids``, the native primitives it was assembled
from (the same ``extract_native_page`` ids the structural regions are traced on). This module turns that into the map.

What the map means, and what it refuses:

* A wall split over many primitives owns each of them (one wall, many primitives).
* A primitive claimed by two walls (merged or shared geometry) keeps both owners, so the handoff refuses any edge on it;
  no owner is ever elected by iteration order or geometry.
* Ownership is by source identity, never by coordinates or direction: a reversed centreline maps identically, and a wall
  that lies on the same coordinates in another document, revision, source file, page or scope owns nothing here, because
  the map carries the W4 scope's own binding and the handoff compares it with the consumer's requested binding.
* A wall whose identity is not corroborated, names another wall, or sits in another viewport owns nothing; a primitive it
  shares with a good wall stays ambiguous.
* A scope that is not corroborated, has no records, repeats a wall id, or lacks any lineage id gives no map at all.

``w4_room_face_edges`` runs the whole chain at the producer call: the W4 scope's map and binding go into the existing
``room_boundary_handoff``, and only a READY handoff reaches ``w4_boundary_wall_edges``. Nothing here seals a record,
grants room authority, or measures; MAX seals.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Dict, List, Mapping, Optional, Sequence, Set, Tuple

from pb_migration_contracts import EvidenceResolutionStatus
from pb_physical_wall_candidate_authority import PhysicalWallCandidateRecord, PhysicalWallCandidateScopeResult
from pb_structural_room_boundary_handoff import RoomBoundaryHandoff, SourceBinding, room_boundary_handoff
from pb_w4_room_face_edge_receipts import STATUS_REFUSED as RECEIPTS_REFUSED
from pb_w4_room_face_edge_receipts import W4BoundaryWallEdges, w4_boundary_wall_edges

W4_OWNER_MAP_SCHEMA_VERSION = "1.0.0"

STATUS_OWNER_MAP = "w4_source_owner_map_candidate"
STATUS_REFUSED = "refused"

REASON_NOT_A_SCOPE = "input_is_not_a_w4_wall_scope"
REASON_SCOPE_NOT_CORROBORATED = "w4_scope_not_corroborated"
REASON_SCOPE_EMPTY = "w4_scope_has_no_wall_records"
REASON_SCOPE_LINEAGE_INCOMPLETE = "w4_scope_lineage_incomplete"
REASON_RECORD_NOT_PRODUCER_OWNED = "w4_record_not_producer_owned"
REASON_WALL_ID_REPEATED = "w4_wall_id_repeated"
REASON_NO_OWNED_PRIMITIVE = "w4_scope_owns_no_source_primitive"
REASON_OWNER_MAP_REFUSED = "w4_owner_map_refused"

# Per-wall notes: these walls own nothing, but the map is still issued for the rest.
WALL_IDENTITY_NOT_CORROBORATED = "identity_not_corroborated"
WALL_IDENTITY_NAMES_OTHER_WALL = "identity_names_another_wall"
WALL_IDENTITY_OTHER_VIEWPORT = "identity_in_another_viewport"
WALL_WITHOUT_PRIMITIVES = "identity_without_source_primitives"


@dataclass(frozen=True)
class W4ScopeOwnerMap:
    status: str
    reason_codes: Tuple[str, ...]
    owner_binding: Optional[SourceBinding]
    wall_owner_of: Mapping[str, Tuple[str, ...]]             # primitive id -> sorted owning wall ids (read-only)
    owning_wall_ids: Tuple[str, ...]                          # walls that own at least one primitive
    shared_primitive_ids: Tuple[str, ...]                     # primitives with more than one owner (always refused downstream)
    non_owning_walls: Tuple[Tuple[str, str], ...]             # (wall id, why it owns nothing)
    schema_version: str = W4_OWNER_MAP_SCHEMA_VERSION
    sealed: bool = False
    room_authority_granted: bool = False
    measurement_authorized: bool = False
    _source_scope: Optional[PhysicalWallCandidateScopeResult] = field(default=None, repr=False, compare=False)
    _records_by_wall: Optional[Mapping[str, PhysicalWallCandidateRecord]] = field(default=None, repr=False, compare=False)


def _clean(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _refused(reasons: Sequence[str]) -> W4ScopeOwnerMap:
    return W4ScopeOwnerMap(STATUS_REFUSED, tuple(sorted(set(reasons))), None, MappingProxyType({}), (), (), ())


def w4_scope_binding(scope: PhysicalWallCandidateScopeResult, *, scale_status: str = "unresolved") -> SourceBinding:
    """The handoff binding of one W4 scope: its document, revision, source digest, page and decision scope.

    A structural region traced for this scope must be bound (and requested) with exactly this value to be owned."""
    return SourceBinding(_clean(scope.document_id), _clean(scope.revision_id), _clean(scope.source_sha256),
                         _clean(scope.page_id), _clean(scope.decision_scope_id), scale_status)


def w4_scope_owner_map(scope: PhysicalWallCandidateScopeResult) -> W4ScopeOwnerMap:
    """``wall_owner_of`` and ``owner_binding`` for ``room_boundary_handoff`` from one producer-owned W4 scope."""
    if type(scope) is not PhysicalWallCandidateScopeResult:
        return _refused([REASON_NOT_A_SCOPE])
    reasons: List[str] = []
    if scope.status is not EvidenceResolutionStatus.CORROBORATED:
        reasons.append(REASON_SCOPE_NOT_CORROBORATED)
    records = tuple(scope.records or ())
    if not records:
        reasons.append(REASON_SCOPE_EMPTY)
    binding = w4_scope_binding(scope)
    if not binding.complete():
        reasons.append(REASON_SCOPE_LINEAGE_INCOMPLETE)
    if any(type(r) is not PhysicalWallCandidateRecord for r in records):
        reasons.append(REASON_RECORD_NOT_PRODUCER_OWNED)
    wall_ids = [_clean(getattr(r, "wall_candidate_id", "")) for r in records]
    if len(set(wall_ids)) != len(wall_ids) or not all(wall_ids):
        reasons.append(REASON_WALL_ID_REPEATED)
    if reasons:
        return _refused(reasons)

    scope_viewport = _clean(scope.decision_scope_id) or None
    owners: Dict[str, Set[str]] = {}
    tainted: Dict[str, Set[str]] = {}                          # primitive -> walls that touch it but may not own
    non_owning: List[Tuple[str, str]] = []
    for record, wall_id in zip(records, wall_ids):
        identity = record.physical_identity
        primitives = {_clean(p) for p in (identity.source_primitive_ids or ())} - {""}
        why = None
        if not identity.usable:
            why = WALL_IDENTITY_NOT_CORROBORATED
        elif _clean(identity.wall_candidate_id) != wall_id:
            why = WALL_IDENTITY_NAMES_OTHER_WALL
        elif scope_viewport is not None and _clean(identity.viewport_id) != scope_viewport:
            why = WALL_IDENTITY_OTHER_VIEWPORT
        elif not primitives:
            why = WALL_WITHOUT_PRIMITIVES
        if why is not None:
            non_owning.append((wall_id, why))
            for primitive in primitives:
                tainted.setdefault(primitive, set()).add(wall_id)
            continue
        for primitive in primitives:
            owners.setdefault(primitive, set()).add(wall_id)

    # A primitive also claimed by a wall that may not own it is not singly owned: keep it visibly ambiguous.
    final: Dict[str, Tuple[str, ...]] = {}
    for primitive, walls in owners.items():
        final[primitive] = tuple(sorted(set(walls) | tainted.get(primitive, set())))
    if not final:
        return _refused([REASON_NO_OWNED_PRIMITIVE])
    shared = tuple(sorted(p for p, walls in final.items() if len(walls) > 1))
    owning = tuple(sorted({w for p, walls in final.items() if len(walls) == 1 for w in walls}))
    return W4ScopeOwnerMap(STATUS_OWNER_MAP, (), binding, MappingProxyType(dict(sorted(final.items()))), owning, shared,
                           tuple(sorted(non_owning)), _source_scope=scope,
                           _records_by_wall=MappingProxyType({r.wall_candidate_id: r for r in records}))


def w4_room_face_edges(
    region,
    *,
    scope: PhysicalWallCandidateScopeResult,
    segments: Sequence[Mapping[str, object]],
    binding: SourceBinding,
    requested: SourceBinding,
    gaps: Sequence[object] = (),
    swings: Sequence[object] = (),
    expected_room_text: Optional[str] = None,
) -> Tuple[W4ScopeOwnerMap, Optional[RoomBoundaryHandoff], W4BoundaryWallEdges]:
    """W4 producer chain for one structural region: scope owner map -> existing handoff -> ``boundary_wall_edges``.

    ``binding`` is the scope the region was traced under and ``requested`` the consumer's; both must equal the W4 scope's
    own binding for any edge to be owned. Returns the map, the handoff (None when no map could be issued) and the receipts,
    which are refused unless the handoff is READY and every physical edge has exactly one W4 owner."""
    owner_map = w4_scope_owner_map(scope)
    if owner_map.status != STATUS_OWNER_MAP:
        refused = W4BoundaryWallEdges("", str(getattr(region, "region_id", "")), RECEIPTS_REFUSED,
                                      tuple(sorted({REASON_OWNER_MAP_REFUSED, *owner_map.reason_codes})), (), (), ())
        return owner_map, None, refused
    handoff = room_boundary_handoff(region, segments=segments, gaps=gaps, swings=swings, binding=binding,
                                    requested=requested, wall_owner_of=owner_map.wall_owner_of,
                                    owner_binding=owner_map.owner_binding, expected_room_text=expected_room_text)
    return owner_map, handoff, w4_boundary_wall_edges(handoff)


def issue_exact_w4_face_edges(*, scope, owner_map, polygon, boundary_wall_ids,
                              boundary_wall_edges, face_id, area_page_pts2):
    """Reissue already-proved planar face edges through the W4 receipt contract.

    The planar face producer, not this adapter, proves the actual geometry and
    containment. This adapter never invents a region, room label, or doorway.
    Source aliases/competing primitive owners stay in the existing authority
    path; they cannot acquire a singly-owned W4 receipt here.
    """
    from pb_structural_room_boundary_handoff import BoundarySegment, KIND_PHYSICAL, STATUS_READY
    from pb_w4_room_face_edge_receipts import STATUS_RECEIPTS
    import math

    if owner_map.status != STATUS_OWNER_MAP or owner_map.owner_binding != w4_scope_binding(scope):
        return None
    # Reuse only the exact producer scope's immutable record index. A map
    # originating from another scope cannot supply cached wall records.
    records = (owner_map._records_by_wall
               if owner_map._source_scope is scope and owner_map._records_by_wall is not None
               else {r.wall_candidate_id: r for r in scope.records})
    by_edge = {}
    for wall_id, edge in boundary_wall_edges:
        key = tuple(sorted(edge))
        if key in by_edge:
            return None  # no arbitrary representative of a source alias
        by_edge[key] = wall_id
    segments = []
    for index, first in enumerate(polygon):
        second = polygon[(index + 1) % len(polygon)]
        wall_id = by_edge.get(tuple(sorted((first, second))))
        record = records.get(wall_id)
        if record is None or not record.physical_identity.usable:
            return None
        primitives = record.physical_identity.source_primitive_ids
        if not primitives or any(owner_map.wall_owner_of.get(p) != (wall_id,) for p in primitives):
            return None
        segments.append(BoundarySegment(first, second, KIND_PHYSICAL, tuple(primitives), wall_id,
                                        math.dist(first, second)))
    if len(by_edge) != len(segments):
        return None
    handoff = RoomBoundaryHandoff(
        handoff_id=face_id, region_id=face_id, binding=owner_map.owner_binding,
        room_label_texts=(), segments=tuple(segments), bounding_wall_ids=tuple(boundary_wall_ids),
        virtual_edge_ids=(), area_page_pts2=area_page_pts2, status=STATUS_READY, reason_codes=(),
    )
    receipt = w4_boundary_wall_edges(handoff)
    return receipt if receipt.status == STATUS_RECEIPTS else None


__all__ = [
    "W4ScopeOwnerMap",
    "w4_scope_binding",
    "w4_scope_owner_map",
    "w4_room_face_edges",
    "STATUS_OWNER_MAP",
    "STATUS_REFUSED",
]
