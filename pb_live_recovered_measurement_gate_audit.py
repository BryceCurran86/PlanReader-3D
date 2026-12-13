"""Source-only audit of the actual live metric and quantity gates.

No source files are reread, no geometry is invented and no quantity is promoted.
The caller may use the report to select the first failed production gate; it
must never use the report itself as a measurement or benchmark binding.
"""
from pb_live_floor_area_quantity_publication import publish_live_floor_area_quantities
from pb_live_external_physical_net_wall_publication import LiveExternalPhysicalNetWallPublication
from pb_live_external_wall_surface_area_quantity_publication import publish_live_per_wall_surface_area_quantities
from pb_live_physical_net_wall_integration import LivePhysicalNetWallClaim


def _state(value):
    return getattr(value, "value", str(value))


def _quantity_gate_rows(quantities):
    return tuple({
        "quantity_id": q.quantity_id,
        "family": q.family,
        "owner_ids": tuple(q.input_entity_ids),
        "status": _state(q.status),
        "abstained": q.abstained,
        "blocking_reasons": tuple(q.blocking_reasons),
        "reason_codes": tuple(q.reason_codes),
    } for q in quantities)


def audit_live_recovered_measurement_gates(claim):
    if type(claim) is not LivePhysicalNetWallClaim:
        raise TypeError("original live physical claim required")
    floors = []
    publish_live_floor_area_quantities(claim, diagnostics=floors)
    publication = claim.publication
    wall_rows = ()
    wall_status = "unavailable"
    wall_reasons = ()
    if type(publication) is LiveExternalPhysicalNetWallPublication:
        wall_status = _state(publication.status)
        wall_reasons = tuple(publication.reason_codes)
        wall_rows = _quantity_gate_rows(publish_live_per_wall_surface_area_quantities(publication))
    return {
        "diagnostic_only": True,
        "canonical_room_status": _state(claim.canonical_room_status),
        "canonical_room_reason_codes": tuple(claim.canonical_room_reason_codes),
        "same_view_room_area_first_failure_codes": claim.same_view_room_area_first_failure_codes,
        "cross_view_room_area_first_failure_codes": claim.cross_view_room_area_first_failure_codes,
        "physical_scale_first_failure_codes": claim.physical_scale_first_failure_codes,
        "floor_area_publication": tuple(floors),
        "floor_finish_evidence": _quantity_gate_rows(claim.floor_finish_quantity_evidence),
        "ceiling_lining_evidence": _quantity_gate_rows(claim.ceiling_lining_quantity_evidence),
        "external_net_wall_status": wall_status,
        "external_net_wall_reason_codes": wall_reasons,
        "per_wall_net_area_evidence": wall_rows,
    }
