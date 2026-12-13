"""Shadow bridge from source-authenticated room faces to room-area quantities.

This module does not create a new room, scale, measurement, or quantity
authority. It composes existing producer-owned seams only:

    SourceRoomFaceAuthority
      -> build_owned_source_room_face_index
      -> EntityEvidence for each sealed room face
      -> build_room_area_quantities

The bridge is intentionally shadow/development infrastructure. It never
writes GenericPlanReaderExtractor predictions, benchmark definitions,
commercial rows, or JobHub payloads.

A room entity may be CORROBORATED here only because its geometry came from the
sealed SourceRoomFaceAuthority. Metric area remains governed by the existing
pb_room_area_quantity contract: without a current FIRM ScaleCalibration (or an
owned corroborated explicit area EvidenceAtom supplied by the caller), the
resulting room-area quantity abstains.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping, Optional, Sequence

from pb_ceiling_lining_scope_binder import (
    OwnedTopologyRoomIndex,
    build_owned_source_room_face_index,
)
from pb_geometry_takeoff_model import ScaleCalibration
from pb_migration_contracts import (
    DocumentEvidence,
    EntityEvidence,
    EvidenceAtom,
    EvidenceResolutionStatus,
    QuantityEvidence,
    ViewportEvidence,
)
from pb_migration_provider_envelope import ProviderContext
from pb_room_area_quantity import build_room_area_quantities
from pb_source_room_face_authority import (
    SourceRoomFaceAuthority,
    SourceRoomFaceSelector,
)


SOURCE_ROOM_AREA_BRIDGE_SCHEMA_VERSION = "1.0.0"
SOURCE_ROOM_AREA_BRIDGE_RESOLVED = "source_room_area_bridge_resolved"
SOURCE_ROOM_AREA_BRIDGE_INDEX_UNAVAILABLE = "source_room_area_bridge_index_unavailable"
SOURCE_ROOM_AREA_BRIDGE_CONTEXT_MISMATCH = "source_room_area_bridge_context_mismatch"
SOURCE_ROOM_AREA_ENTITY_BOUND = "source_room_face_entity_bound"


@dataclass(frozen=True)
class SourceRoomAreaBridgeResult:
    """Immutable shadow composition result.

    status reports whether producer-owned room identity was established.
    Individual quantities may still be BLOCKED by the existing room-area
    authority, for example when scale is missing or provisional.
    """

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    room_index: Optional[OwnedTopologyRoomIndex]
    document: DocumentEvidence
    entities: tuple[EntityEvidence, ...]
    quantities: tuple[QuantityEvidence, ...]
    schema_version: str = SOURCE_ROOM_AREA_BRIDGE_SCHEMA_VERSION

    @property
    def entities_by_room_id(self) -> Mapping[str, EntityEvidence]:
        return MappingProxyType(
            {entity.candidate_entity_id: entity for entity in self.entities}
        )


def _derived_document(
    document: DocumentEvidence,
    *,
    room_index: OwnedTopologyRoomIndex,
    explicit_area_evidence_by_room_id: Optional[Mapping[str, EvidenceAtom]] = None,
) -> DocumentEvidence:
    evidence_ids = set(document.evidence_ids)
    for room in room_index.rooms():
        evidence_ids.update(room.evidence)
        explicit = (explicit_area_evidence_by_room_id or {}).get(room.room_ref)
        if (
            type(explicit) is EvidenceAtom
            and explicit.document_id == document.document_id
        ):
            evidence_ids.add(explicit.evidence_id)
    metadata = dict(document.metadata or {})
    metadata.update(
        {
            "source_room_area_bridge": True,
            "source_room_index_id": room_index.index_id,
            "source_room_geometry_source": room_index.geometry_source,
        }
    )
    return DocumentEvidence(
        document_id=document.document_id,
        source_sha256=document.source_sha256,
        page_count=document.page_count,
        page_ids=document.page_ids,
        evidence_ids=tuple(sorted(evidence_ids)),
        producer=document.producer,
        producer_version=document.producer_version,
        metadata=metadata,
    )


def _context_matches(
    *,
    room_index: OwnedTopologyRoomIndex,
    context: ProviderContext,
    document: DocumentEvidence,
    viewport: ViewportEvidence,
    page_no: int,
) -> bool:
    # The exact page and revision scope must be established *before* any
    # canonical room receives CORROBORATED status. int(1.9), bool and a
    # stale context are not independent page/revision evidence.
    if (
        type(page_no) is not int or page_no <= 0
        or type(room_index.page_no) is not int
        or room_index.page_no <= 0
        or not context.revision_id or not context.current_revision_id
        or context.revision_id != context.current_revision_id
        or page_no not in context.trusted_page_numbers()
        or viewport.viewport_id not in context.trusted_viewport_ids()
    ):
        return False
    mapped_page = context.page_for_viewport(viewport.viewport_id)
    if mapped_page is not None and mapped_page != page_no:
        return False
    if document.page_ids and viewport.page_id not in document.page_ids:
        return False
    if room_index.document_id != context.document_id:
        return False
    if document.document_id != context.document_id:
        return False
    if document.source_sha256.lower() != context.source_sha256.lower():
        return False
    if room_index.source_sha256.lower() != context.source_sha256.lower():
        return False
    if room_index.revision_id != str(context.current_revision_id or ""):
        return False
    if room_index.viewport_id != viewport.viewport_id:
        return False
    if room_index.page_id != viewport.page_id:
        return False
    if room_index.page_no != page_no:
        return False
    return True


def build_source_room_area_bridge(
    *,
    room_face_authority: SourceRoomFaceAuthority,
    selector: SourceRoomFaceSelector,
    context: ProviderContext,
    document: DocumentEvidence,
    viewport: ViewportEvidence,
    page_no: int,
    scale_calibration: Optional[ScaleCalibration] = None,
    explicit_area_evidence_by_room_id: Optional[Mapping[str, EvidenceAtom]] = None,
    withheld_room_refs: Sequence[str] = (),
    established_finished_face_ids: Sequence[str] = (),
) -> SourceRoomAreaBridgeResult:
    """Compose sealed room faces into existing room-area QuantityEvidence.

    No caller room polygon, room status, area value, scale factor, or entity
    status is accepted. The only room bodies consumed are those returned by
    build_owned_source_room_face_index from SourceRoomFaceAuthority.

    scale_calibration is passed unchanged to the existing room-area authority,
    which independently enforces freshness, viewport binding, and FIRM
    measurement authority. This bridge never promotes it.

    A face the authenticated scope marks as lacking an established finished
    face (its finished-face token) is withheld here, whatever the caller passes,
    unless ``established_finished_face_ids`` names that face after a lining
    inset has been applied AND the corresponding finished-polygon metric is
    available. withheld_room_refs can only ADD removals to that
    set; omitting it never reactivates a gated face. Neither carries geometry,
    value or authority, and neither adds or changes a room. Documented-area
    evidence for a withheld face is dropped before it can reach the document
    or the quantity issuer.
    """

    if isinstance(withheld_room_refs, (str, bytes)) or not all(
        isinstance(ref, str) for ref in withheld_room_refs
    ):
        raise TypeError("withheld_room_refs must be a sequence of room refs")
    if isinstance(established_finished_face_ids, (str, bytes)) or not all(
        isinstance(ref, str) for ref in established_finished_face_ids
    ):
        raise TypeError("established_finished_face_ids must be a sequence of face ids")
    room_index = build_owned_source_room_face_index(
        room_face_authority=room_face_authority,
        selector=selector,
        context=context,
        viewport=viewport,
    )
    if room_index is None or not room_index.is_producer_owned:
        return SourceRoomAreaBridgeResult(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=(SOURCE_ROOM_AREA_BRIDGE_INDEX_UNAVAILABLE,),
            room_index=None,
            document=document,
            entities=(),
            quantities=(),
        )

    if not _context_matches(
        room_index=room_index,
        context=context,
        document=document,
        viewport=viewport,
        page_no=page_no,
    ):
        return SourceRoomAreaBridgeResult(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=(SOURCE_ROOM_AREA_BRIDGE_CONTEXT_MISMATCH,),
            room_index=room_index,
            document=document,
            entities=(),
            quantities=(),
        )

    rooms = room_index.rooms()
    if not rooms:
        return SourceRoomAreaBridgeResult(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=(SOURCE_ROOM_AREA_BRIDGE_INDEX_UNAVAILABLE,),
            room_index=room_index,
            document=document,
            entities=(),
            quantities=(),
        )

    from pb_layered_wall_doorway_room_face_scope_shadow import RING_FINISHED_FACE_REQUIRED_PREFIX

    gated_scope = room_face_authority.resolve_scope(selector)
    # A lining receipt establishes the geometric face, not a metric by itself.
    # Do not let a resolved face ID unlock the graphic-scale route on the
    # original (unlined) ring, or override a separate explicit withholding.
    established = frozenset(established_finished_face_ids)
    supplied = dict(explicit_area_evidence_by_room_id or {})
    gated = tuple(record for record in gated_scope.records
                  if f"{RING_FINISHED_FACE_REQUIRED_PREFIX}{record.record_id}" in gated_scope.reason_codes)
    def has_finished_metric(record):
        atom = supplied.get(record.face_id)
        if record.face_id not in established or type(atom) is not EvidenceAtom:
            return False
        meta = atom.metadata
        return (atom.status is EvidenceResolutionStatus.CORROBORATED
                and atom.document_id == record.document_id
                and atom.page_id == record.page_id
                and atom.method == "authenticated_same_view_figured_dimensions"
                and meta.get("face_polygon_area") is True
                and meta.get("source_room_face_record_id") == record.record_id
                and meta.get("room_snapshot_id") == record.snapshot_id
                and meta.get("room_revision_id") == record.revision_id
                and meta.get("source_sha256") == record.source_sha256)
    withheld = frozenset(withheld_room_refs) | frozenset(
        record.face_id for record in gated if not has_finished_metric(record)
    )
    explicit_area_evidence = {
        room_ref: evidence
        for room_ref, evidence in dict(explicit_area_evidence_by_room_id or {}).items()
        if room_ref not in withheld
    }
    owned_document = _derived_document(
        document,
        room_index=room_index,
        explicit_area_evidence_by_room_id=explicit_area_evidence,
    )
    entities = tuple(
        EntityEvidence(
            candidate_entity_id=room.room_ref,
            candidate_type="room",
            evidence_ids=tuple(
                dict.fromkeys(
                    (
                        *tuple(room.evidence),
                        *(
                            (
                                explicit_area_evidence[room.room_ref].evidence_id,
                            )
                            if (
                                room.room_ref in explicit_area_evidence
                                and type(explicit_area_evidence[room.room_ref])
                                is EvidenceAtom
                                and explicit_area_evidence[room.room_ref].document_id
                                == document.document_id
                            )
                            else ()
                        ),
                    )
                )
            ),
            status=EvidenceResolutionStatus.CORROBORATED,
            confidence=float(room.geometry_confidence),
            reason_codes=(SOURCE_ROOM_AREA_ENTITY_BOUND,),
            metadata={
                "source_room_index_id": room_index.index_id,
                "source_room_geometry_source": room_index.geometry_source,
                "source_sha256": room_index.source_sha256,
                "revision_id": room_index.revision_id,
                "page_no": room_index.page_no,
                "page_id": room_index.page_id,
                "viewport_id": room_index.viewport_id,
            },
        )
        for room in rooms
    )
    entities_by_room_id = {
        entity.candidate_entity_id: entity for entity in entities
    }

    measured_rooms = tuple(room for room in rooms if room.room_ref not in withheld)
    quantities = (
        build_room_area_quantities(
            rooms=measured_rooms,
            entities_by_room_id=entities_by_room_id,
            context=context,
            document=owned_document,
            viewport=viewport,
            page_no=page_no,
            scale_calibration=scale_calibration,
            explicit_area_evidence_by_room_id=(
                None if not explicit_area_evidence else explicit_area_evidence
            ),
        )
        if measured_rooms else ()
    )

    return SourceRoomAreaBridgeResult(
        status=EvidenceResolutionStatus.CORROBORATED,
        reason_codes=(SOURCE_ROOM_AREA_BRIDGE_RESOLVED,),
        room_index=room_index,
        document=owned_document,
        entities=entities,
        quantities=quantities,
    )


__all__ = [
    "SOURCE_ROOM_AREA_BRIDGE_CONTEXT_MISMATCH",
    "SOURCE_ROOM_AREA_BRIDGE_INDEX_UNAVAILABLE",
    "SOURCE_ROOM_AREA_BRIDGE_RESOLVED",
    "SOURCE_ROOM_AREA_BRIDGE_SCHEMA_VERSION",
    "SOURCE_ROOM_AREA_ENTITY_BOUND",
    "SourceRoomAreaBridgeResult",
    "build_source_room_area_bridge",
]
