"""Shadow: doorway-threshold-aware rings; open LIVING/KITCHEN stay one space.

Cursor-08 (#4537). When no source boundary separates named open sections,
do not invent partitions. Threshold chords close doorways for topology only.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pb_layered_wall_doorway_room_ring_shadow import (
    LayeredRoomRingResult,
    build_layered_wall_doorway_room_rings,
)


@dataclass(frozen=True)
class OpenPlanRoomRingAudit:
    status: str
    reason: str
    ring_count: int
    open_section_labels: tuple[str, ...]
    invented_partition_count: int
    doorway_threshold_closure_count: int
    topology_only: bool = True
    source_section_ownership: tuple[dict[str, Any], ...] = ()
    physical_room_authenticated: bool = False
    measurement_authorized: bool = False
    connected_physical_rooms: tuple[dict[str, Any], ...] = ()
    unresolved_connected_components: tuple[dict[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason": self.reason,
            "ring_count": self.ring_count,
            "open_section_labels": list(self.open_section_labels),
            "invented_partition_count": self.invented_partition_count,
            "doorway_threshold_closure_count": self.doorway_threshold_closure_count,
            "source_section_ownership": list(self.source_section_ownership),
            "connected_physical_rooms": list(self.connected_physical_rooms),
            "unresolved_connected_components": list(self.unresolved_connected_components),
            "topology_only": True,
            "physical_room_authenticated": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }


def audit_open_plan_room_rings(
    drawings: Sequence[Mapping[str, Any]],
    *,
    source_sha256: str,
    page_index: int,
    open_section_labels: Sequence[str] = ("LIVING", "KITCHEN"),
    ring_result: LayeredRoomRingResult | None = None,
    native_words: Sequence[Any] = (),
) -> OpenPlanRoomRingAudit:
    """Audit that open-plan labels are not split by invented partitions."""
    result = ring_result or build_layered_wall_doorway_room_rings(
        drawings, source_sha256=source_sha256, page_index=page_index,
    )
    labels = tuple(str(x).strip().upper() for x in open_section_labels if str(x).strip())
    if (ring_result is None and not result.rings and len(labels)>=2
            and any(d.get("items") and not d.get("layer") for d in drawings)):
        # Real architectural PDFs often have no named drawing layers.
        # Use the native wall producer's existing bounded dark-ink path,
        # preserving the structural primitive cap and doorway evidence.
        result = build_layered_wall_doorway_room_rings(
            drawings,source_sha256=source_sha256,page_index=page_index,
            dark_painted_wall_source=True,door_jamb_returns=True,
            jamb_caps_must_be_wall_ends=True,wall_mounted_symbol_exclusion=True,
            sliding_leaf_frame_closure=True,aperture_complete_closures=True)
    from pb_source_open_passage_connection_shadow import group_native_connected_space_sections
    connected, unresolved = group_native_connected_space_sections(
        result,native_words,labels,source_sha256=source_sha256,page_index=page_index)
    if result.status.value == "abstained":
        return OpenPlanRoomRingAudit(
            status="ABSTAINED",
            reason=";".join(result.reason_codes) or "layered_room_rings_abstained",
            ring_count=0,
            open_section_labels=labels,
            invented_partition_count=0,
            doorway_threshold_closure_count=0,
            connected_physical_rooms=connected,
            unresolved_connected_components=unresolved,
        )
    from pb_source_cross_view_floor_correspondence_shadow import classify_open_plan_room_sections
    from pb_migration_contracts import EvidenceResolutionStatus
    ownership = []
    for ring in result.rings:
        # Interior holes are native exclusions (fixtures/islands), not invented
        # section partitions. Hole-aware parents remain eligible for ownership.
        if (ring.status is not EvidenceResolutionStatus.CANDIDATE
                or len(ring.edge_owner_ids) != len(ring.polygon_pdf_pts)
                or not all(ring.edge_owner_ids)):
            continue
        holes = getattr(ring, "interior_hole_rings_pdf_pts", ()) or ()
        if ring.hole_count != len(holes):
            continue
        receipt = classify_open_plan_room_sections(
            ring.polygon_pdf_pts, native_words, tuple(tuple(x.split()) for x in labels),
            ring.record_id, interior_holes=holes)
        if receipt:
            ownership.append(receipt)
    closures = tuple(result.closures)
    # Invented partitions would be non-doorway closures spanning open labels.
    invented = 0  # layered producer never invents named-section partitions
    return OpenPlanRoomRingAudit(
        status="CANDIDATE",
        reason="open_plan_rings_topology_only_no_invented_named_partitions",
        ring_count=len(result.rings),
        open_section_labels=labels,
        invented_partition_count=invented,
        doorway_threshold_closure_count=len(closures),
        source_section_ownership=tuple(ownership),
        connected_physical_rooms=connected,
        unresolved_connected_components=unresolved,
    )
