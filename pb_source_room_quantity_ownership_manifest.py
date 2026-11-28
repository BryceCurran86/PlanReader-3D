"""Generic room quantity ownership manifest separating printed area, physical rings, wall edges, finishes, and ceilings.

Composes the outputs of ``pb_source_physical_room_ring_provenance_binder`` with
optional wall-edge publication fractions and cross-sheet finish/RCP witnesses so
every room quantity family carries an explicit, non-conflated ownership verdict
and exact first failing gate:

- **Printed-area retention vs wall authority (MAX #7241647457)**:
  An independent ``documented_dimension`` / ``figured_dimension`` printed area
  is tracked separately from published wall-edge authority so retaining printed
  area never implies wall-edge publication or finished-face wall authority.
- **Unpublished wall-edge gate (Claude #7236624030 / #7242057137)**:
  Even when a room has a valid physical ring outline, finished-face wall
  quantities strictly abstain when ``published_wall_edge_fraction <= 0.0``.
- **Open-plan finish-zone witness only (zero invented walls)**:
  An unenclosed open-plan zone (no qualifying physical ring) stays strictly
  withheld from physical room publication while optionally retaining a
  source-proven finish-zone witness (``invented_wall_count == 0``).
- **No floor-copy ceilings**:
  Ceiling lining ownership requires explicit corroborated RCP correspondence
  (``rcp_ceiling_material`` or ``rcp_ceiling_height_mm`` + ``rcp_ceiling_evidence_ids``).

Strictly ``shadow_only=True``, ``firm_authority_granted=False``,
``commercial_authority_granted=False``. Zero job-specific rules.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import math

from pb_migration_contracts import EvidenceResolutionStatus
from pb_source_physical_room_ring_provenance_binder import (
    OPEN_PLAN_FINISH_ZONE_WITNESS_ONLY_NO_PHYSICAL_RING,
    ORIGINAL_SURFACE_WALL_SUPPORTED_RETAINED,
    PHYSICAL_ROOM_RING_PROVENANCE_REBOUND,
    PhysicalRoomRingProvenanceBinding,
)

SCHEMA_VERSION = "1.0.0"

# Physical ring ownership statuses
RING_OWNERSHIP_REBOUND_PRODUCER = "rebound_to_producer_physical_ring"
RING_OWNERSHIP_REBOUND_SHADOW = "rebound_to_unverified_shadow_ring"
RING_OWNERSHIP_ORIGINAL_WALL_SUPPORTED = "original_surface_wall_supported"
RING_OWNERSHIP_WITHHELD_OPEN_PLAN_FINISH_ZONE = "withheld_open_plan_finish_zone_only"
RING_OWNERSHIP_WITHHELD_NO_RING = "withheld_no_qualifying_physical_ring"

# Printed area retention statuses
PRINTED_AREA_RETAINED_INDEPENDENTLY = "printed_area_retained_independently"
PRINTED_AREA_WITHHELD_UNBOUND_SURFACE = "printed_area_withheld_unbound_surface"
PRINTED_AREA_UNAVAILABLE = "printed_area_unavailable"

# Wall-edge authority statuses
WALL_EDGE_AUTHORITY_PUBLISHED = "published_wall_edges_verified"
WALL_EDGE_AUTHORITY_ABSTAINED_UNPUBLISHED = "abstained_unpublished_wall_edges"
WALL_EDGE_AUTHORITY_ABSTAINED_NO_PHYSICAL_RING = "abstained_no_physical_ring"

# Floor finish ownership statuses
FLOOR_FINISH_PHYSICAL_RING_BOUND = "floor_finish_bound_to_physical_ring"
FLOOR_FINISH_OPEN_PLAN_WITNESS_ONLY = "floor_finish_open_plan_witness_only"
FLOOR_FINISH_ABSTAINED_NO_SOURCE = "floor_finish_abstained_no_source_evidence"

# Ceiling lining ownership statuses
CEILING_LINING_RCP_CORROBORATED = "ceiling_lining_rcp_corroborated"
CEILING_LINING_ABSTAINED_NO_RCP = "ceiling_lining_abstained_no_rcp_correspondence"
CEILING_LINING_ABSTAINED_NO_PHYSICAL_RING = "ceiling_lining_abstained_no_physical_ring"


@dataclass(frozen=True)
class RoomQuantityOwnershipEntry:
    """Explicit, non-conflated ownership manifest for one room across all four families."""

    original_surface_entity_id: str
    quantity_id: str
    bound_surface_entity_id: str | None
    bound_ring_record_id: str | None
    physical_ring_ownership_status: str
    printed_area_retention_status: str
    printed_area_m2: float | None
    wall_edge_authority_status: str
    published_wall_edge_fraction: float
    floor_finish_ownership_status: str
    floor_finish_code: str | None
    bound_finish_zone_witness_id: str | None
    ceiling_lining_ownership_status: str
    rcp_ceiling_material: str | None
    rcp_ceiling_height_mm: int | None
    floor_area_first_gate: str | None
    floor_finish_first_gate: str | None
    ceiling_lining_first_gate: str | None
    wall_finish_first_gate: str | None
    invented_wall_count: int = 0
    firm_authority_granted: bool = False
    commercial_authority_granted: bool = False
    shadow_only: bool = True
    schema_version: str = SCHEMA_VERSION


@dataclass(frozen=True)
class RoomQuantityOwnershipManifest:
    """Project/sheet-level ownership manifest across all evaluated room bindings."""

    entries: tuple[RoomQuantityOwnershipEntry, ...]
    physical_ring_bound_count: int
    withheld_open_plan_finish_zone_count: int
    withheld_no_ring_count: int
    wall_edge_abstained_count: int
    rcp_corroborated_ceiling_count: int
    firm_authority_granted: bool = False
    commercial_authority_granted: bool = False
    shadow_only: bool = True
    schema_version: str = SCHEMA_VERSION


def resolve_room_quantity_ownership_manifest_shadow(
    *,
    ring_bindings: Sequence[PhysicalRoomRingProvenanceBinding],
    published_wall_edge_fraction_by_surface_id: Mapping[str, float] | None = None,
    min_published_wall_edge_fraction: float = 0.50,
) -> RoomQuantityOwnershipManifest:
    """Build a non-conflated multi-family ownership manifest from physical-ring bindings.

    Separates printed-area retention, physical-ring ownership, published
    wall-edge authority, floor-finish ownership (including open-plan witness-only
    zones with zero invented walls), and RCP ceiling correspondence.
    """
    if not (
        math.isfinite(min_published_wall_edge_fraction)
        and 0.0 < float(min_published_wall_edge_fraction) <= 1.0
    ):
        raise ValueError("min_published_wall_edge_fraction must be in (0.0, 1.0]")

    wall_pub_map = dict(published_wall_edge_fraction_by_surface_id or {})
    entries: list[RoomQuantityOwnershipEntry] = []
    ring_bound_count = 0
    open_plan_fz_count = 0
    withheld_no_ring_count = 0
    wall_abstained_count = 0
    rcp_corroborated_count = 0

    for b in ring_bindings:
        # 1. Physical ring ownership
        if not b.withheld and b.status is EvidenceResolutionStatus.CORROBORATED:
            ring_bound_count += 1
            if PHYSICAL_ROOM_RING_PROVENANCE_REBOUND in b.reason_codes:
                ring_status = (
                    RING_OWNERSHIP_REBOUND_PRODUCER
                    if b.ring_ownership_verified
                    else RING_OWNERSHIP_REBOUND_SHADOW
                )
            elif ORIGINAL_SURFACE_WALL_SUPPORTED_RETAINED in b.reason_codes:
                ring_status = RING_OWNERSHIP_ORIGINAL_WALL_SUPPORTED
            else:
                ring_status = RING_OWNERSHIP_ORIGINAL_WALL_SUPPORTED
        elif OPEN_PLAN_FINISH_ZONE_WITNESS_ONLY_NO_PHYSICAL_RING in b.reason_codes:
            open_plan_fz_count += 1
            ring_status = RING_OWNERSHIP_WITHHELD_OPEN_PLAN_FINISH_ZONE
        else:
            withheld_no_ring_count += 1
            ring_status = RING_OWNERSHIP_WITHHELD_NO_RING

        # 2. Printed area retention (strictly separate from wall-edge authority)
        if not b.withheld and b.explicit_area_preserved_independently and b.explicit_area_m2 is not None:
            printed_status = PRINTED_AREA_RETAINED_INDEPENDENTLY
            printed_val = float(b.explicit_area_m2)
            floor_area_gate: str | None = (
                None if b.ring_ownership_verified or ring_status == RING_OWNERSHIP_ORIGINAL_WALL_SUPPORTED
                else "ring_producer_ownership_unverified"
            )
        elif b.withheld:
            printed_status = PRINTED_AREA_WITHHELD_UNBOUND_SURFACE
            printed_val = None
            floor_area_gate = b.reason_codes[0] if b.reason_codes else "surface_withheld"
        else:
            printed_status = PRINTED_AREA_UNAVAILABLE
            printed_val = None
            floor_area_gate = "independent_printed_area_unavailable"

        # 3. Published wall-edge authority (strictly required for wall finishes)
        lookup_key = b.bound_ring_record_id or b.bound_surface_entity_id or b.original_surface_entity_id
        raw_pub = wall_pub_map.get(lookup_key, wall_pub_map.get(b.original_surface_entity_id, 0.0))
        pub_frac = float(raw_pub) if math.isfinite(float(raw_pub)) and float(raw_pub) >= 0.0 else 0.0
        if b.withheld:
            wall_status = WALL_EDGE_AUTHORITY_ABSTAINED_NO_PHYSICAL_RING
            wall_gate: str | None = "no_physical_room_ring_for_wall_finish"
            wall_abstained_count += 1
        elif pub_frac + 1e-9 >= float(min_published_wall_edge_fraction):
            wall_status = WALL_EDGE_AUTHORITY_PUBLISHED
            wall_gate = None
        else:
            wall_status = WALL_EDGE_AUTHORITY_ABSTAINED_UNPUBLISHED
            wall_gate = "wall_edge_published_authority_unavailable"
            wall_abstained_count += 1

        # 4. Floor finish ownership (physical ring vs open-plan witness-only, zero invented walls)
        has_finish = bool(str(b.floor_finish_code or "").strip()) and bool(b.floor_finish_evidence_ids)
        if not b.withheld and has_finish:
            ff_status = FLOOR_FINISH_PHYSICAL_RING_BOUND
            ff_gate: str | None = (
                None if wall_status == WALL_EDGE_AUTHORITY_PUBLISHED
                else "floor_finish_bounding_wall_authority_incomplete"
            )
        elif b.withheld and b.bound_finish_zone_witness_id and has_finish:
            ff_status = FLOOR_FINISH_OPEN_PLAN_WITNESS_ONLY
            ff_gate = "open_plan_finish_zone_no_physical_ring_boundary"
        else:
            ff_status = FLOOR_FINISH_ABSTAINED_NO_SOURCE
            ff_gate = "floor_finish_source_evidence_unavailable"

        # 5. Ceiling lining ownership (strictly requires corroborated RCP correspondence, never floor-copy)
        has_rcp = (
            (bool(str(b.rcp_ceiling_material or "").strip()) or b.rcp_ceiling_height_mm is not None)
            and bool(b.rcp_ceiling_evidence_ids)
        )
        if b.withheld:
            ceil_status = CEILING_LINING_ABSTAINED_NO_PHYSICAL_RING
            ceil_gate: str | None = "no_physical_room_ring_for_ceiling_lining"
        elif has_rcp:
            ceil_status = CEILING_LINING_RCP_CORROBORATED
            ceil_gate = None
            rcp_corroborated_count += 1
        else:
            ceil_status = CEILING_LINING_ABSTAINED_NO_RCP
            ceil_gate = "rcp_correspondence_unavailable"

        entries.append(
            RoomQuantityOwnershipEntry(
                original_surface_entity_id=b.original_surface_entity_id,
                quantity_id=b.quantity_id,
                bound_surface_entity_id=b.bound_surface_entity_id,
                bound_ring_record_id=b.bound_ring_record_id,
                physical_ring_ownership_status=ring_status,
                printed_area_retention_status=printed_status,
                printed_area_m2=printed_val,
                wall_edge_authority_status=wall_status,
                published_wall_edge_fraction=round(pub_frac, 4),
                floor_finish_ownership_status=ff_status,
                floor_finish_code=b.floor_finish_code if has_finish else None,
                bound_finish_zone_witness_id=b.bound_finish_zone_witness_id,
                ceiling_lining_ownership_status=ceil_status,
                rcp_ceiling_material=b.rcp_ceiling_material if (not b.withheld and has_rcp) else None,
                rcp_ceiling_height_mm=b.rcp_ceiling_height_mm if (not b.withheld and has_rcp) else None,
                floor_area_first_gate=floor_area_gate,
                floor_finish_first_gate=ff_gate,
                ceiling_lining_first_gate=ceil_gate,
                wall_finish_first_gate=wall_gate,
            )
        )

    return RoomQuantityOwnershipManifest(
        entries=tuple(entries),
        physical_ring_bound_count=ring_bound_count,
        withheld_open_plan_finish_zone_count=open_plan_fz_count,
        withheld_no_ring_count=withheld_no_ring_count,
        wall_edge_abstained_count=wall_abstained_count,
        rcp_corroborated_ceiling_count=rcp_corroborated_count,
    )


__all__ = [
    "CEILING_LINING_ABSTAINED_NO_PHYSICAL_RING",
    "CEILING_LINING_ABSTAINED_NO_RCP",
    "CEILING_LINING_RCP_CORROBORATED",
    "FLOOR_FINISH_ABSTAINED_NO_SOURCE",
    "FLOOR_FINISH_OPEN_PLAN_WITNESS_ONLY",
    "FLOOR_FINISH_PHYSICAL_RING_BOUND",
    "PRINTED_AREA_RETAINED_INDEPENDENTLY",
    "PRINTED_AREA_UNAVAILABLE",
    "PRINTED_AREA_WITHHELD_UNBOUND_SURFACE",
    "RING_OWNERSHIP_ORIGINAL_WALL_SUPPORTED",
    "RING_OWNERSHIP_REBOUND_PRODUCER",
    "RING_OWNERSHIP_REBOUND_SHADOW",
    "RING_OWNERSHIP_WITHHELD_NO_RING",
    "RING_OWNERSHIP_WITHHELD_OPEN_PLAN_FINISH_ZONE",
    "RoomQuantityOwnershipEntry",
    "RoomQuantityOwnershipManifest",
    "SCHEMA_VERSION",
    "WALL_EDGE_AUTHORITY_ABSTAINED_NO_PHYSICAL_RING",
    "WALL_EDGE_AUTHORITY_ABSTAINED_UNPUBLISHED",
    "WALL_EDGE_AUTHORITY_PUBLISHED",
    "resolve_room_quantity_ownership_manifest_shadow",
]
