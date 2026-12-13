"""Canonical-floor QuantityEvidence from already-FIRM live room-area authority.

This adapter does not measure floor area. It reissues a room-area quantity only
when the live claim already proves that exact quantity maps one-to-one to one
canonical floor and the floor retains the same value, authority, source lineage
and evidence.
"""
from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping

from pb_geometry_takeoff_model import AuthorityStatus, MeasurementAuthorityType
from pb_live_canonical_floor_surface import LiveCanonicalFloorSurfaceObject
from pb_live_canonical_room_composition import LiveCanonicalRoomObject
from pb_live_floor_area_scale_provenance import (
    LiveFloorScaleSourceReceipt,
    validated_floor_scale_metadata,
)
from pb_live_physical_net_wall_integration import LivePhysicalNetWallClaim
from pb_migration_contracts import QuantityEvidence, stable_contract_id


LIVE_FLOOR_AREA_QUANTITY_SCHEMA_VERSION = "1.0.0"


def _clean(value: object) -> str:
    return str(value or "").strip()


def _exact_original_page_match(raw_page: object, canonical_page: object) -> bool:
    """Match native one-based source integers or canonical decimal page text.

    Both forms are issued by genuine room-area producers. Floats, bools and
    padded/leading-zero aliases are not original page identities.
    """
    if type(canonical_page) is not str or not canonical_page:
        return False
    if not canonical_page.isascii() or not canonical_page.isdecimal():
        return False
    if canonical_page[0] == "0":
        return False
    if type(raw_page) is int:
        return raw_page > 0 and str(raw_page) == canonical_page
    return type(raw_page) is str and raw_page == canonical_page


def _valid_original_source_sha(value: object) -> bool:
    """A copied source label is not a real 64-hex original PDF digest."""
    return (
        type(value) is str
        and len(value) == 64
        and all(char in "0123456789abcdefABCDEF" for char in value)
    )


def _valid_source_room_area_quantity(quantity: QuantityEvidence) -> bool:
    """Reject untyped/replayed source m² before room-to-floor commercial reissue."""
    if (
        quantity.family != "room_area"
        or quantity.abstained
        or type(quantity.value) not in (int, float)
        or _clean(quantity.status).lower() != AuthorityStatus.FIRM.value
        or _clean(quantity.unit).lower() not in {"m2", "m²"}
        or quantity.blocking_reasons
        or _clean(quantity.authority) not in {
            MeasurementAuthorityType.DOCUMENTED_DIMENSION.value,
            MeasurementAuthorityType.PDF_SCALED.value,
        }
        or type(quantity.confidence) not in (int, float)
        or type(quantity.quantity_id) is not str
        or not quantity.quantity_id
        or quantity.quantity_id != quantity.quantity_id.strip()
        or not isinstance(quantity.input_entity_ids, (tuple, list))
        or len(quantity.input_entity_ids) != 1
        or type(quantity.input_entity_ids[0]) is not str
        or not quantity.input_entity_ids[0]
        or quantity.input_entity_ids[0] != quantity.input_entity_ids[0].strip()
        # The FIRM source identity has both a semantic owner and a typed
        # entity owner. A copied quantity ID with a different source room
        # must not be reissued against the originally bound canonical floor.
        # Check the original source pair before any canonical remapping.
        or type(quantity.semantic_key) is not str
        or quantity.semantic_key != f"room_area:{quantity.input_entity_ids[0]}"
        or not isinstance(quantity.evidence_ids, (list, tuple))
        or not quantity.evidence_ids
        or any(type(value) is not str or not value or value != value.strip()
               for value in quantity.evidence_ids)
        or len(set(quantity.evidence_ids)) != len(quantity.evidence_ids)
    ):
        return False
    try:
        return (
            math.isfinite(float(quantity.value))
            and float(quantity.value) > 0.0
            and math.isfinite(float(quantity.confidence))
            and 0.0 <= float(quantity.confidence) <= 1.0
        )
    except (TypeError, ValueError, OverflowError):
        return False


def _canonical_rooms_by_id(
    claim: LivePhysicalNetWallClaim,
) -> dict[str, LiveCanonicalRoomObject]:
    rooms: dict[str, LiveCanonicalRoomObject] = {}
    for room in claim.canonical_rooms:
        if type(room) is not LiveCanonicalRoomObject:
            raise TypeError("canonical_rooms must contain LiveCanonicalRoomObject")
        room_id = _clean(room.canonical_room_id)
        if not room_id:
            continue
        if room_id in rooms:
            raise ValueError(f"duplicate canonical room identity: {room_id}")
        rooms[room_id] = room
    return rooms


def publish_live_floor_area_quantities(
    claim: LivePhysicalNetWallClaim, *, diagnostics: list | None = None,
) -> tuple[QuantityEvidence, ...]:
    if type(claim) is not LivePhysicalNetWallClaim:
        raise TypeError("claim must be LivePhysicalNetWallClaim")

    if getattr(claim, "floor_finish_scope_recoveries", ()):
        from pb_registered_floor_finish_scope import plain_floor_recovery_scope_view
        claim = plain_floor_recovery_scope_view(claim)

    source_quantities: dict[str, QuantityEvidence] = {}
    conflicting_quantity_ids: set[str] = set()
    source_failures: dict[str, str] = {}
    for quantity in claim.room_area_quantity_evidence:
        if not isinstance(quantity, QuantityEvidence):
            raise TypeError("room_area_quantity_evidence must contain QuantityEvidence")
        if not _valid_source_room_area_quantity(quantity):
            source_failures.setdefault(_clean(quantity.quantity_id), "source_room_area_not_firm_or_invalid")
            continue
        qid = _clean(quantity.quantity_id)
        if not qid:
            continue
        # A FIRM geometric measurement can still explicitly forbid
        # commercial projection. Preserve that upstream veto and quarantine
        # contradictory FIRM replays of the same source identity.
        metadata = quantity.metadata
        if isinstance(metadata, Mapping) and metadata.get("commercial_projection_allowed") is False:
            source_quantities.pop(qid, None)
            conflicting_quantity_ids.add(qid)
            source_failures[qid] = "source_room_area_commercial_veto"
            continue
        if qid in conflicting_quantity_ids:
            continue
        previous = source_quantities.get(qid)
        if previous is not None:
            if previous != quantity:
                # The same identity cannot denote two independently different
                # FIRM measurements or provenance records. Quarantine it; a
                # later replay of either claim must not restore publication.
                source_quantities.pop(qid, None)
                conflicting_quantity_ids.add(qid)
                source_failures[qid] = "conflicting_source_room_area_receipts"
            # Exact producer-owned replays are idempotent.
            continue
        source_quantities[qid] = quantity

    floors_by_quantity: dict[str, list[LiveCanonicalFloorSurfaceObject]] = {}
    # Identity uniqueness belongs to the entire producer-owned floor universe,
    # not just the subset already carrying FIRM area source quantity IDs. An
    # unresolved/ABSTAIN replay of the same floor can otherwise be hidden by
    # filtering and allow one conflicting floor owner to publish commercially.
    canonical_ids: Counter[str] = Counter()
    physical_ids: Counter[str] = Counter()
    # Whole-room floor-area quantities cannot be published twice merely by
    # minting two canonical floor IDs or two upstream quantity IDs for one
    # canonical room/source face. Count *every* original floor object, even
    # unmeasured/ABSTAIN rows, before selecting a FIRM published quantity.
    canonical_room_ids: Counter[str] = Counter()
    source_face_ids: Counter[str] = Counter()
    for floor in claim.canonical_floors:
        if type(floor) is not LiveCanonicalFloorSurfaceObject:
            raise TypeError("canonical_floors must contain LiveCanonicalFloorSurfaceObject")
        canonical_id = _clean(floor.canonical_floor_id)
        physical_id = _clean(floor.physical_floor_surface_id)
        if canonical_id:
            canonical_ids[canonical_id] += 1
        if physical_id:
            physical_ids[physical_id] += 1
        room_id = _clean(floor.room_entity_id)
        face_id = _clean(floor.source_room_face_record_id)
        if room_id:
            canonical_room_ids[room_id] += 1
        if face_id:
            source_face_ids[face_id] += 1
        qid = _clean(floor.metric_area_quantity_id)
        if qid:
            floors_by_quantity.setdefault(qid, []).append(floor)

    # A canonical surface cannot carry competing room-area source identities,
    # even when each individual source ID appears on exactly one floor row.
    # Quarantine the complete physical floor rather than selecting a winner.
    physical_floor_claim_ids: dict[str, set[str]] = {}
    for source_id, associated_floors in floors_by_quantity.items():
        for candidate_floor in associated_floors:
            physical_id = _clean(candidate_floor.physical_floor_surface_id)
            if physical_id:
                physical_floor_claim_ids.setdefault(physical_id, set()).add(source_id)

    # A room-area source owner cannot be used to mint two separate whole-
    # room floor areas by changing only the source quantity ID and giving
    # each copy a different canonical floor. Consider only source claims
    # that actually bind one floor; independently measured alternatives
    # without a floor owner must not poison the legitimate physical room.
    mapped_source_owner_counts: Counter[str] = Counter(
        quantity.input_entity_ids[0]
        for source_id, quantity in source_quantities.items()
        if len(floors_by_quantity.get(source_id, ())) == 1
    )

    out: list[QuantityEvidence] = []
    floor_gates: dict[int, str] = {}

    def reject(floors, reason):
        if diagnostics is not None:
            for item in floors:
                floor_gates.setdefault(id(item), reason)

    for source_id, quantity in sorted(source_quantities.items()):
        floors = floors_by_quantity.get(source_id, ())
        if mapped_source_owner_counts[quantity.input_entity_ids[0]] != 1:
            reject(floors, "competing_source_room_area_owners")
            continue
        if len(floors) != 1:
            reject(floors, "nonunique_floor_for_room_area_receipt")
            continue
        floor = floors[0]
        # A numeric match cannot be transferred by coercing or trimming an
        # imported canonical-floor receipt to look like the original physical
        # source room and quantity. Require unchanged typed identities.
        if any(
            type(identity) is not str or not identity
            or identity != identity.strip()
            for identity in (
                floor.canonical_floor_id,
                floor.physical_floor_surface_id,
                floor.room_entity_id,
                floor.source_room_face_record_id,
                floor.metric_area_quantity_id,
            )
        ):
            reject((floor,), "invalid_floor_owner_identity")
            continue
        if not _valid_original_source_sha(floor.source_sha256):
            # Never authorize a copied malformed SHA pair as a source-owning
            # physical floor, even when its nominal area and receipts agree.
            reject((floor,), "invalid_original_source_digest")
            continue
        if getattr(floor, "geometry_complete", True) is not True or not floor.physical_floor_surface_identity_resolved:
            reject((floor,), "incomplete_physical_floor_geometry")
            continue
        if not floor.physical_floor_surface_id or not floor.canonical_floor_id:
            reject((floor,), "missing_floor_identity")
            continue
        if (
            canonical_ids[_clean(floor.canonical_floor_id)] != 1
            or physical_ids[_clean(floor.physical_floor_surface_id)] != 1
            or not _clean(floor.room_entity_id)
            or not _clean(floor.source_room_face_record_id)
            or canonical_room_ids[_clean(floor.room_entity_id)] != 1
            or source_face_ids[_clean(floor.source_room_face_record_id)] != 1
        ):
            reject((floor,), "competing_canonical_physical_room_or_face_owner")
            continue
        if len(physical_floor_claim_ids.get(_clean(floor.physical_floor_surface_id), ())) != 1:
            reject((floor,), "competing_physical_floor_area_receipts")
            continue
        # A source-derived canonical floor may carry PDF-point geometry but
        # cannot borrow an untyped metric from a replayed floor snapshot.
        if (
            type(floor.metric_area_m2) not in (int, float)
            or type(quantity.value) not in (int, float)
            or type(quantity.confidence) not in (int, float)
        ):
            reject((floor,), "untyped_metric_area_or_confidence")
            continue
        try:
            qvalue = float(quantity.value)
            fvalue = float(floor.metric_area_m2)
            confidence = float(quantity.confidence)
        except (TypeError, ValueError, OverflowError):
            reject((floor,), "invalid_metric_numeric_value")
            continue
        if not math.isfinite(confidence) or not 0.0 <= confidence <= 1.0:
            reject((floor,), "invalid_metric_confidence")
            continue
        if (
            not math.isfinite(qvalue)
            or qvalue <= 0.0
            or not math.isfinite(fvalue)
            or abs(qvalue - fvalue) > 1e-9
        ):
            reject((floor,), "metric_area_disagrees_with_room")
            continue
        if _clean(floor.metric_area_authority) != _clean(quantity.authority):
            reject((floor,), "metric_authority_mismatch")
            continue

        metadata = quantity.metadata if isinstance(quantity.metadata, Mapping) else {}
        # Reject malformed source evidence instead of allowing an empty or
        # repeated receipt to pass set-based lineage membership.  A room-area
        # quantity without a positive source-owning entity is not a floor-area
        # measurement, even when its numeric area happens to match.
        if (
            not isinstance(quantity.input_entity_ids, (tuple, list))
            or not quantity.input_entity_ids
            or any(type(value) is not str or not value.strip()
                   for value in quantity.input_entity_ids)
            or len(set(quantity.input_entity_ids)) != len(quantity.input_entity_ids)
            or not isinstance(quantity.evidence_ids, (tuple, list))
            or not quantity.evidence_ids
            or any(type(value) is not str or not value.strip()
                   for value in quantity.evidence_ids)
            or len(set(quantity.evidence_ids)) != len(quantity.evidence_ids)
            or not isinstance(floor.evidence_ids, (tuple, list))
            or any(type(value) is not str or not value.strip()
                   for value in floor.evidence_ids)
            or len(set(floor.evidence_ids)) != len(floor.evidence_ids)
        ):
            reject((floor,), "invalid_source_lineage_receipts")
            continue
        # Some upstream source-area producers retain the original document
        # identity in metadata. When present it cannot be replayed onto a
        # different canonical-floor document.
        source_document_id = metadata.get("document_id")
        if source_document_id is not None and _clean(source_document_id) != floor.document_id:
            reject((floor,), "source_document_mismatch")
            continue
        if _clean(metadata.get("source_sha256")).lower() != floor.source_sha256.lower():
            reject((floor,), "source_digest_mismatch")
            continue
        if _clean(metadata.get("revision_id")) != floor.revision_id:
            reject((floor,), "source_revision_mismatch")
            continue
        # Figured same/cross-view room-area claims carry the identity of the
        # source ROOM snapshot, which must agree with the canonical floor's
        # source room. Dimension-support snapshots can legitimately differ.
        # Do not use a measurement from another room-face snapshot even if
        # its revision, quantity value and viewport happen to match.
        room_snapshot_id = _clean(metadata.get("room_snapshot_id"))
        if room_snapshot_id and room_snapshot_id != floor.snapshot_id:
            reject((floor,), "source_room_snapshot_mismatch")
            continue
        source_room_face_id = _clean(
            metadata.get("source_room_face_record_id")
        )
        if (
            source_room_face_id
            and source_room_face_id != floor.source_room_face_record_id
        ):
            reject((floor,), "source_room_face_mismatch")
            continue
        # The room-area producer's original page is a physical source ID,
        # not a number to cast or trim until it matches the canonical floor.
        # Reject bools/floats/whitespace aliases even if their text happens
        # to look like the floor's page.
        area_page_id = metadata.get("page_no")
        if not _exact_original_page_match(area_page_id, floor.page_id):
            reject((floor,), "source_page_mismatch")
            continue
        q_viewport = metadata.get("viewport_id")
        if type(q_viewport) is not str or not q_viewport or q_viewport != q_viewport.strip():
            reject((floor,), "source_metric_viewport_invalid")
            continue
        if floor.viewport_id is not None and floor.viewport_id != q_viewport:
            reject((floor,), "source_floor_viewport_mismatch")
            continue
        if floor.metric_viewport_id is not None and floor.metric_viewport_id != q_viewport:
            reject((floor,), "source_metric_viewport_mismatch")
            continue
        if floor.viewport_id is None and floor.metric_viewport_id != q_viewport:
            reject((floor,), "missing_matching_metric_viewport")
            continue
        # Empty receipts must not vacuously pass the source lineage subset
        # test and become commercially publishable metric quantities.
        if not quantity.evidence_ids or not floor.evidence_ids:
            reject((floor,), "source_lineage_receipts_missing")
            continue
        if not set(quantity.evidence_ids).issubset(set(floor.evidence_ids)):
            reject((floor,), "source_metric_receipts_not_retained")
            continue

        # A PDF-scaled FIRM room area alone does not carry commercial scale
        # authority. Match the independently producer-owned native scale bar
        # to this exact canonical floor, source face and upstream area claim.
        # Duplicates (including verbatim replays) are ambiguous; never pick
        # the first/nearest scale or trust copied metadata scale fields.
        output_metadata = dict(metadata)
        if quantity.authority == MeasurementAuthorityType.PDF_SCALED.value:
            for key in ("resolved_scale_id", "scale_status", "scale_conflicts", "scale_fingerprint"):
                output_metadata.pop(key, None)
            matching_scale_receipts = tuple(
                receipt
                for receipt in claim.source_owned_floor_scale_receipts
                if type(receipt) is LiveFloorScaleSourceReceipt
                and (
                    receipt.canonical_floor_id == floor.canonical_floor_id
                    or receipt.physical_floor_surface_id == floor.physical_floor_surface_id
                    or receipt.room_entity_id == floor.room_entity_id
                    or receipt.source_room_face_record_id == floor.source_room_face_record_id
                    or receipt.room_area_quantity_id == source_id
                )
            )
            if len(matching_scale_receipts) == 1:
                original_scale_metadata = validated_floor_scale_metadata(
                    matching_scale_receipts[0], floor=floor, source=quantity
                )
                if original_scale_metadata is not None:
                    output_metadata.update(original_scale_metadata)

        payload = {
            "schema_version": LIVE_FLOOR_AREA_QUANTITY_SCHEMA_VERSION,
            "upstream_room_area_quantity_id": source_id,
            "canonical_floor_id": floor.canonical_floor_id,
            "physical_floor_surface_id": floor.physical_floor_surface_id,
            "value_m2": qvalue,
            "authority": quantity.authority,
            "source_sha256": floor.source_sha256,
            "revision_id": floor.revision_id,
        }
        out.append(
            QuantityEvidence(
                quantity_id=stable_contract_id("floor_area_quantity", payload),
                family="floor_area",
                semantic_key=f"floor_area:{floor.physical_floor_surface_id}",
                value=qvalue,
                unit="m2",
                input_entity_ids=(floor.physical_floor_surface_id,),
                formula="reuse exact firm room-area authority for its one-to-one canonical floor",
                formula_version=LIVE_FLOOR_AREA_QUANTITY_SCHEMA_VERSION,
                evidence_ids=tuple(quantity.evidence_ids),
                authority=quantity.authority,
                status=AuthorityStatus.FIRM.value,
                confidence=float(quantity.confidence),
                abstained=False,
                blocking_reasons=(),
                reason_codes=tuple(quantity.reason_codes),
                metadata={
                    **output_metadata,
                    "upstream_room_area_quantity_id": source_id,
                    "canonical_floor_id": floor.canonical_floor_id,
                    "physical_floor_surface_id": floor.physical_floor_surface_id,
                    "room_entity_id": floor.room_entity_id,
                    "source_room_face_record_id": floor.source_room_face_record_id,
                    "commercial_projection_allowed": True,
                    "row_role": "floor_area",
                },
            )
        )
    if diagnostics is not None:
        published = {q.metadata["canonical_floor_id"]: q.quantity_id for q in out}
        for floor in claim.canonical_floors:
            source_id = _clean(floor.metric_area_quantity_id)
            quantity_id = published.get(floor.canonical_floor_id)
            reason = floor_gates.get(id(floor))
            if reason is None and quantity_id is None:
                if not floor.geometry_complete or not floor.physical_floor_surface_identity_resolved:
                    reason = "incomplete_physical_floor_geometry"
                elif not source_id:
                    reason = "no_authenticated_room_area_metric_attached"
                else:
                    reason = source_failures.get(source_id, "original_room_area_receipt_unavailable")
            diagnostics.append({
                "canonical_floor_id": floor.canonical_floor_id,
                "physical_floor_surface_id": floor.physical_floor_surface_id,
                "source_room_face_record_id": floor.source_room_face_record_id,
                "source_page": floor.page_id,
                "upstream_room_area_quantity_id": source_id or None,
                "published_floor_quantity_id": quantity_id,
                "first_gate": reason or "floor_metric_quantity_issued",
            })
    return tuple(sorted(out, key=lambda item: item.quantity_id))


def publish_live_canonical_room_area_quantities(
    claim: LivePhysicalNetWallClaim,
) -> tuple[QuantityEvidence, ...]:
    """Reissue already-FIRM room area onto exact canonical room identity."""
    if type(claim) is not LivePhysicalNetWallClaim:
        raise TypeError("claim must be LivePhysicalNetWallClaim")

    if getattr(claim, "floor_finish_scope_recoveries", ()):
        from pb_registered_floor_finish_scope import plain_floor_recovery_scope_view
        claim = plain_floor_recovery_scope_view(claim)

    rooms = _canonical_rooms_by_id(claim)
    # Full canonical universe identity must be checked *before* filtering to
    # the conveniently measured room. Competing physical/source-face owners
    # cannot be resolved by first/last-writer-wins selection.
    physical_owner_counts: dict[str, int] = {}
    source_face_owner_counts: dict[str, int] = {}
    for candidate in claim.canonical_rooms:
        physical_id = _clean(candidate.physical_room_id)
        source_face_id = _clean(candidate.source_room_face_record_id)
        if physical_id:
            physical_owner_counts[physical_id] = (
                physical_owner_counts.get(physical_id, 0) + 1
            )
        if source_face_id:
            source_face_owner_counts[source_face_id] = (
                source_face_owner_counts.get(source_face_id, 0) + 1
            )
    floor_quantities = publish_live_floor_area_quantities(claim)
    # The source ID is allowed to appear in ABSTAIN/provisional replays,
    # but an untrusted later replay must not override the exact FIRM source
    # that already passed the canonical floor quantity gate. The former
    # last-write-wins dictionary could silently reissue a provisional source
    # evidence set as FIRM canonical room output depending on input order.
    source_by_id: dict[str, QuantityEvidence] = {}
    conflicting_firm_ids: set[str] = set()
    for source in claim.room_area_quantity_evidence:
        if not isinstance(source, QuantityEvidence):
            raise TypeError("room_area_quantity_evidence must contain QuantityEvidence")
        if not _valid_source_room_area_quantity(source):
            continue
        qid = _clean(source.quantity_id)
        if not qid or qid in conflicting_firm_ids:
            continue
        previous = source_by_id.get(qid)
        if previous is not None and previous != source:
            source_by_id.pop(qid, None)
            conflicting_firm_ids.add(qid)
        elif previous is None:
            source_by_id[qid] = source

    out: list[QuantityEvidence] = []
    for floor_quantity in floor_quantities:
        metadata = (
            floor_quantity.metadata
            if isinstance(floor_quantity.metadata, Mapping)
            else {}
        )
        room_id = _clean(metadata.get("room_entity_id"))
        source_id = _clean(metadata.get("upstream_room_area_quantity_id"))
        room = rooms.get(room_id)
        source = source_by_id.get(source_id)
        if room is None or source is None:
            continue
        # Reuse the *same* valid upstream room-area evidence that was promoted
        # to the canonical floor. Never create a different FIRM claim by
        # selecting another source row with the same nominal quantity ID.
        if (
            tuple(source.evidence_ids) != tuple(floor_quantity.evidence_ids)
            or _clean(source.authority) != _clean(floor_quantity.authority)
        ):
            continue
        try:
            same_area = (
                math.isfinite(float(source.value))
                and abs(float(source.value) - float(floor_quantity.value)) <= 1e-9
            )
        except (TypeError, ValueError, OverflowError):
            same_area = False
        if not same_area:
            continue
        if not room.physical_room_id or not room.canonical_room_id:
            continue
        if (
            physical_owner_counts.get(_clean(room.physical_room_id), 0) != 1
            or source_face_owner_counts.get(_clean(room.source_room_face_record_id), 0) != 1
        ):
            continue
        if getattr(room, "geometry_complete", True) is not True:
            continue
        if _clean(room.source_room_face_record_id) != _clean(
            metadata.get("source_room_face_record_id")
        ):
            continue
        source_doc_id = _clean(floor_quantity.metadata.get("document_id"))
        if source_doc_id and _clean(room.document_id) != source_doc_id:
            continue
        source_floor_sha = floor_quantity.metadata.get("source_sha256")
        if (
            not _valid_original_source_sha(room.source_sha256)
            or not _valid_original_source_sha(source_floor_sha)
            or room.source_sha256.lower() != source_floor_sha.lower()
        ):
            continue
        if room.revision_id != _clean(
            floor_quantity.metadata.get("revision_id")
        ):
            continue
        # Room source identity is independent of a cross-view dimension
        # snapshot. An explicitly declared physical room snapshot must not
        # reissue its area onto another canonical room snapshot.
        source_room_snapshot = _clean(metadata.get("room_snapshot_id"))
        if source_room_snapshot and source_room_snapshot != room.snapshot_id:
            continue
        source_viewport = _clean(metadata.get("viewport_id"))
        if room.viewport_id and source_viewport and _clean(room.viewport_id) != source_viewport:
            continue
        raw_page_id = floor_quantity.metadata.get("page_no")
        if not _exact_original_page_match(raw_page_id, room.page_id):
            continue
        # Metric-area evidence is deliberately attached to the canonical floor
        # during enrichment. The canonical room is linked through the exact
        # source-room-face identity above; requiring the room object itself to
        # duplicate cross-view dimension evidence would create a false dropout.
        payload = {
            "schema_version": LIVE_FLOOR_AREA_QUANTITY_SCHEMA_VERSION,
            "upstream_room_area_quantity_id": source_id,
            "canonical_room_id": room.canonical_room_id,
            "physical_room_id": room.physical_room_id,
            "value_m2": float(floor_quantity.value),
            "authority": floor_quantity.authority,
            "source_sha256": room.source_sha256,
            "revision_id": room.revision_id,
        }
        out.append(
            QuantityEvidence(
                quantity_id=stable_contract_id(
                    "canonical_room_area_quantity",
                    payload,
                ),
                family="room_area",
                semantic_key=f"room_area:{room.physical_room_id}",
                value=float(floor_quantity.value),
                unit="m2",
                input_entity_ids=(room.physical_room_id,),
                formula=(
                    "reuse exact firm room-area authority for its one-to-one "
                    "canonical room"
                ),
                formula_version=LIVE_FLOOR_AREA_QUANTITY_SCHEMA_VERSION,
                evidence_ids=tuple(source.evidence_ids),
                authority=source.authority,
                status=AuthorityStatus.FIRM.value,
                confidence=float(source.confidence),
                abstained=False,
                blocking_reasons=(),
                reason_codes=tuple(source.reason_codes),
                metadata={
                    **(
                        dict(floor_quantity.metadata)
                        if isinstance(floor_quantity.metadata, Mapping)
                        else {}
                    ),
                    "upstream_room_area_quantity_id": source_id,
                    "canonical_room_id": room.canonical_room_id,
                    "physical_room_id": room.physical_room_id,
                    "source_room_face_record_id": room.source_room_face_record_id,
                    "commercial_projection_allowed": True,
                    "row_role": "floor_area",
                },
            )
        )
    return tuple(sorted(out, key=lambda item: item.quantity_id))


__all__ = [
    "LIVE_FLOOR_AREA_QUANTITY_SCHEMA_VERSION",
    "publish_live_canonical_room_area_quantities",
    "publish_live_floor_area_quantities",
]
