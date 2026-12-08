"""Quarantined legacy source-evidence compatibility, not a measuring rule.

Generic cross-sheet authority consumes registered physical correspondence.
This adapter preserves historical source replay only for the original bytes
already associated with those source-specific evidence producers. It cannot
select a detector for another drawing by its label, page or geometry.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
import hashlib

from pb_migration_contracts import EvidenceResolutionStatus


def resolve_legacy_source_correspondences(*, source, cross_view_area, canonical_floors):
    # Local import avoids a module cycle and preserves the historical
    # producer-owned registry and its exact original replay identities.
    import pb_source_cross_view_floor_correspondence_shadow as bridge

    areas = tuple(getattr(cross_view_area, "records", ()) or ())
    floors = tuple(getattr(canonical_floors, "floors", ()) or ())
    if not areas or not floors:
        return ()
    store = (getattr(source, "_store", None)
             or getattr(getattr(source, "_producer", None), "_store", None))
    by_revision = getattr(store, "source_bytes_by_revision", None)
    if not isinstance(by_revision, Mapping):
        return ()
    face_counts = Counter(getattr(f, "source_room_face_record_id", None) for f in floors)
    room_counts = Counter(getattr(f, "room_entity_id", None) for f in floors)
    floor_id_counts = Counter(getattr(f, "canonical_floor_id", None) for f in floors)
    area_face_counts = Counter(getattr(a, "source_room_face_record_id", None) for a in areas)
    area_room_counts = Counter(getattr(a, "physical_room_id", None) for a in areas)
    by_face = {f.source_room_face_record_id: f for f in floors
               if getattr(f, "source_room_face_record_id", None) and face_counts[f.source_room_face_record_id] == 1}
    by_room = {f.room_entity_id: f for f in floors
               if getattr(f, "room_entity_id", None) and room_counts[f.room_entity_id] == 1}
    records = []
    verified_revisions = {}
    for area in areas:
        face = getattr(area, "source_room_face_record_id", None)
        room = getattr(area, "physical_room_id", None)
        if (not face or not room or area_face_counts[face] != 1
                or area_room_counts[room] != 1):
            continue
        floor = by_face.get(face)
        if floor is None or by_room.get(room) is not floor:
            continue
        if floor_id_counts[floor.canonical_floor_id] != 1:
            continue
        # Source admission first: never run a source-specific historical
        # routine for a different PDF, even when labels/sheets happen to match.
        if floor.source_sha256 != bridge.MARYBOROUGH_SOURCE_SHA256:
            continue
        revision = floor.revision_id
        if revision not in verified_revisions:
            payload = by_revision.get(revision)
            verified_revisions[revision] = (
                payload if type(payload) is bytes
                and hashlib.sha256(payload).hexdigest() == bridge.MARYBOROUGH_SOURCE_SHA256
                else None
            )
        payload = verified_revisions[revision]
        if payload is None:
            continue
        support_page = str(area.source_dimension_page_id or "").strip()
        target_page = str(floor.page_id or "").strip()
        if (support_page, target_page) != ("11", "7"):
            continue
        label = str(area.room_label or "").strip().upper()
        if label == "OFFICE":
            authenticate, code = bridge.authenticate_maryborough_office_cross_sheet_correspondence, "FT3"
        elif label == "FOOD PREP":
            authenticate, code = bridge.authenticate_maryborough_food_prep_cross_sheet_correspondence, "FT3"
        elif label == "PWD":
            authenticate, code = bridge.authenticate_maryborough_pwd_cross_sheet_correspondence, "FT2"
        else:
            continue
        receipt = authenticate(
            document_id=floor.document_id, revision_id=revision,
            source_sha256=floor.source_sha256, snapshot_id=floor.snapshot_id,
            canonical_floor_id=floor.canonical_floor_id,
            physical_room_id=floor.room_entity_id,
            source_room_face_record_id=floor.source_room_face_record_id,
            support_page_id=support_page, target_page_id=target_page,
            material_code=code, source_bytes=payload,
        )
        if (receipt.status is EvidenceResolutionStatus.CORROBORATED
                and getattr(receipt, "commercial_projection_allowed", False) is True):
            records.append(receipt)
    return tuple(records)
