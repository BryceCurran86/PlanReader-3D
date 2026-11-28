"""Focused tests for generic room quantity ownership manifest (MAX #7241647457, Claude #7236624030)."""
from __future__ import annotations

from pb_migration_contracts import EvidenceResolutionStatus
from pb_source_floor_surface_wall_support_veto import FLOOR_SURFACE_ZERO_PHYSICAL_WALL_SUPPORT
from pb_source_physical_room_ring_provenance_binder import (
    NO_QUALIFYING_PHYSICAL_ROOM_RING_FOR_LABEL,
    OPEN_PLAN_FINISH_ZONE_WITNESS_ONLY_NO_PHYSICAL_RING,
    ORIGINAL_SURFACE_WALL_SUPPORTED_RETAINED,
    PHYSICAL_ROOM_RING_PROVENANCE_REBOUND,
    PhysicalRoomRingProvenanceBinding,
)
from pb_source_room_quantity_ownership_manifest import (
    CEILING_LINING_ABSTAINED_NO_PHYSICAL_RING,
    CEILING_LINING_ABSTAINED_NO_RCP,
    CEILING_LINING_RCP_CORROBORATED,
    FLOOR_FINISH_OPEN_PLAN_WITNESS_ONLY,
    FLOOR_FINISH_PHYSICAL_RING_BOUND,
    PRINTED_AREA_RETAINED_INDEPENDENTLY,
    PRINTED_AREA_WITHHELD_UNBOUND_SURFACE,
    RING_OWNERSHIP_ORIGINAL_WALL_SUPPORTED,
    RING_OWNERSHIP_REBOUND_PRODUCER,
    RING_OWNERSHIP_WITHHELD_NO_RING,
    RING_OWNERSHIP_WITHHELD_OPEN_PLAN_FINISH_ZONE,
    WALL_EDGE_AUTHORITY_ABSTAINED_NO_PHYSICAL_RING,
    WALL_EDGE_AUTHORITY_ABSTAINED_UNPUBLISHED,
    resolve_room_quantity_ownership_manifest_shadow,
)


def test_ownership_manifest_separates_printed_area_physical_ring_wall_authority_and_open_plan_witness() -> None:
    # 1. Enclosed room rebound to producer ring with independent printed area + RCP,
    #    but 0% published wall-edge authority (per Claude #7236624030).
    b_rebound_unpub_walls = PhysicalRoomRingProvenanceBinding(
        original_surface_entity_id="surf_false_cell_1",
        quantity_id="q_office_like",
        status=EvidenceResolutionStatus.CORROBORATED,
        withheld=False,
        bound_surface_entity_id="ring_producer_1",
        bound_ring_record_id="ring_producer_1",
        bound_ring_area_pt2=28197.7,
        bound_ring_closure_ids=("cl_1",),
        wall_support_fraction=0.996,
        explicit_area_m2=9.05352,
        explicit_area_authority="documented_dimension",
        explicit_area_evidence_ids=("dim_x", "dim_y"),
        floor_finish_code="FT1",
        floor_finish_evidence_ids=("ev_ft1",),
        rcp_ceiling_material="PLASTERBOARD",
        rcp_ceiling_height_mm=2700,
        rcp_ceiling_evidence_ids=("ev_rcp1",),
        reason_codes=(PHYSICAL_ROOM_RING_PROVENANCE_REBOUND,),
        explicit_area_preserved_independently=True,
        ring_ownership_verified=True,
    )
    # 2. Retained partial-wall room (no RCP correspondence -> ceiling must abstain, never floor-copy)
    b_retained_no_rcp = PhysicalRoomRingProvenanceBinding(
        original_surface_entity_id="surf_partial_2",
        quantity_id="q_cold_like",
        status=EvidenceResolutionStatus.CORROBORATED,
        withheld=False,
        bound_surface_entity_id="surf_partial_2",
        bound_ring_record_id=None,
        bound_ring_area_pt2=None,
        bound_ring_closure_ids=(),
        wall_support_fraction=0.28,
        explicit_area_m2=25.37875,
        explicit_area_authority="documented_dimension",
        explicit_area_evidence_ids=("dim_a", "dim_b"),
        floor_finish_code=None,
        floor_finish_evidence_ids=(),
        rcp_ceiling_material=None,
        rcp_ceiling_height_mm=None,
        rcp_ceiling_evidence_ids=(),
        reason_codes=(ORIGINAL_SURFACE_WALL_SUPPORTED_RETAINED,),
        explicit_area_preserved_independently=True,
        ring_ownership_verified=False,
    )
    # 3. Open-plan zone with source-proven finish-zone witness only (zero invented walls)
    b_open_plan_fz = PhysicalRoomRingProvenanceBinding(
        original_surface_entity_id="surf_open_3",
        quantity_id="q_open_plan",
        status=EvidenceResolutionStatus.ABSTAINED,
        withheld=True,
        bound_surface_entity_id=None,
        bound_ring_record_id=None,
        bound_ring_area_pt2=None,
        bound_ring_closure_ids=(),
        wall_support_fraction=0.0,
        explicit_area_m2=None,
        explicit_area_authority=None,
        explicit_area_evidence_ids=(),
        floor_finish_code="FT2",
        floor_finish_evidence_ids=("ev_ft2_sched", "ev_ft2_plan"),
        rcp_ceiling_material=None,
        rcp_ceiling_height_mm=None,
        rcp_ceiling_evidence_ids=(),
        reason_codes=(
            FLOOR_SURFACE_ZERO_PHYSICAL_WALL_SUPPORT,
            NO_QUALIFYING_PHYSICAL_ROOM_RING_FOR_LABEL,
            OPEN_PLAN_FINISH_ZONE_WITNESS_ONLY_NO_PHYSICAL_RING,
        ),
        bound_finish_zone_witness_id="fz_open_ft2",
    )
    # 4. Completely unenclosed false cell with no finish witness
    b_false_cell = PhysicalRoomRingProvenanceBinding(
        original_surface_entity_id="surf_false_4",
        quantity_id="q_false_only",
        status=EvidenceResolutionStatus.ABSTAINED,
        withheld=True,
        bound_surface_entity_id=None,
        bound_ring_record_id=None,
        bound_ring_area_pt2=None,
        bound_ring_closure_ids=(),
        wall_support_fraction=0.0,
        explicit_area_m2=None,
        explicit_area_authority=None,
        explicit_area_evidence_ids=(),
        floor_finish_code=None,
        floor_finish_evidence_ids=(),
        rcp_ceiling_material=None,
        rcp_ceiling_height_mm=None,
        rcp_ceiling_evidence_ids=(),
        reason_codes=(
            FLOOR_SURFACE_ZERO_PHYSICAL_WALL_SUPPORT,
            NO_QUALIFYING_PHYSICAL_ROOM_RING_FOR_LABEL,
        ),
    )

    manifest = resolve_room_quantity_ownership_manifest_shadow(
        ring_bindings=(b_rebound_unpub_walls, b_retained_no_rcp, b_open_plan_fz, b_false_cell),
        published_wall_edge_fraction_by_surface_id={
            "ring_producer_1": 0.0,
            "surf_partial_2": 0.0,
        },
    )
    assert manifest.shadow_only is True
    assert manifest.firm_authority_granted is False
    assert manifest.commercial_authority_granted is False
    assert manifest.physical_ring_bound_count == 2
    assert manifest.withheld_open_plan_finish_zone_count == 1
    assert manifest.withheld_no_ring_count == 1
    assert manifest.wall_edge_abstained_count == 4
    assert manifest.rcp_corroborated_ceiling_count == 1

    by_qid = {e.quantity_id: e for e in manifest.entries}

    # Entry 1: printed area retained & ring rebound, RCP corroborated, BUT wall finish abstains (0% published walls)
    e1 = by_qid["q_office_like"]
    assert e1.physical_ring_ownership_status == RING_OWNERSHIP_REBOUND_PRODUCER
    assert e1.printed_area_retention_status == PRINTED_AREA_RETAINED_INDEPENDENTLY
    assert e1.printed_area_m2 == 9.05352
    assert e1.wall_edge_authority_status == WALL_EDGE_AUTHORITY_ABSTAINED_UNPUBLISHED
    assert e1.wall_finish_first_gate == "wall_edge_published_authority_unavailable"
    assert e1.floor_finish_ownership_status == FLOOR_FINISH_PHYSICAL_RING_BOUND
    assert e1.floor_finish_first_gate == "floor_finish_bounding_wall_authority_incomplete"
    assert e1.ceiling_lining_ownership_status == CEILING_LINING_RCP_CORROBORATED
    assert e1.ceiling_lining_first_gate is None

    # Entry 2: Cold-room-like retained room without RCP -> ceiling abstains (never floor-copy)
    e2 = by_qid["q_cold_like"]
    assert e2.physical_ring_ownership_status == RING_OWNERSHIP_ORIGINAL_WALL_SUPPORTED
    assert e2.printed_area_retention_status == PRINTED_AREA_RETAINED_INDEPENDENTLY
    assert e2.ceiling_lining_ownership_status == CEILING_LINING_ABSTAINED_NO_RCP
    assert e2.ceiling_lining_first_gate == "rcp_correspondence_unavailable"

    # Entry 3: Open-plan finish-zone witness only -> zero invented walls, physical ring & ceiling withheld
    e3 = by_qid["q_open_plan"]
    assert e3.physical_ring_ownership_status == RING_OWNERSHIP_WITHHELD_OPEN_PLAN_FINISH_ZONE
    assert e3.printed_area_retention_status == PRINTED_AREA_WITHHELD_UNBOUND_SURFACE
    assert e3.floor_finish_ownership_status == FLOOR_FINISH_OPEN_PLAN_WITNESS_ONLY
    assert e3.bound_finish_zone_witness_id == "fz_open_ft2"
    assert e3.wall_edge_authority_status == WALL_EDGE_AUTHORITY_ABSTAINED_NO_PHYSICAL_RING
    assert e3.ceiling_lining_ownership_status == CEILING_LINING_ABSTAINED_NO_PHYSICAL_RING
    assert e3.invented_wall_count == 0

    # Entry 4: False cell -> completely withheld
    e4 = by_qid["q_false_only"]
    assert e4.physical_ring_ownership_status == RING_OWNERSHIP_WITHHELD_NO_RING
    assert e4.printed_area_m2 is None
