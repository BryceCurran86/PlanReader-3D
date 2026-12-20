from dataclasses import replace

from pb_live_floor_area_quantity_publication import publish_live_floor_area_quantities
from pb_live_recovered_measurement_gate_audit import audit_live_recovered_measurement_gates
from tests.test_live_floor_area_quantity_publication_integrity import _source_area, _claim_with
from tests.test_gpt1_source_closed_external_per_wall_surface_m2 import _produced


def test_measurement_audit_is_same_claim_read_only_and_source_owned():
    source = _source_area()
    claim = replace(_claim_with(source), publication=_produced(),
                    physical_scale_first_failure_codes=(("room-without-scale", ("scale-not-found",)),))
    before = publish_live_floor_area_quantities(claim)
    audit = audit_live_recovered_measurement_gates(claim)
    assert audit["diagnostic_only"] is True
    assert audit["floor_area_publication"][0]["published_floor_quantity_id"] == before[0].quantity_id
    assert audit["physical_scale_first_failure_codes"] == claim.physical_scale_first_failure_codes
    assert len(audit["per_wall_net_area_evidence"]) == 1
    assert audit["external_net_wall_status"] == "corroborated"
    assert publish_live_floor_area_quantities(claim) == before


def test_measurement_audit_exposes_real_floor_blocker():
    source = _source_area()
    claim = _claim_with(replace(source, value=100.0))
    audit = audit_live_recovered_measurement_gates(claim)
    assert audit["floor_area_publication"][0]["first_gate"] == "metric_area_disagrees_with_room"
    assert not publish_live_floor_area_quantities(claim)
