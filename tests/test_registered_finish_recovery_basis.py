from types import SimpleNamespace as NS

import pytest
import pb_cross_view_room_area_authority as area_authority
from pb_registered_floor_finish_scope import _registered_recovery_area, Status


@pytest.fixture
def basis(monkeypatch):
    receipt = NS(physical_room_id="room", source_room_face_record_id="face",
                 snapshot_id="snapshot", canonical_floor_id="floor")
    evidence = NS(evidence_id="area", status=Status.CORROBORATED,
                  kind="explicit_room_area", unit="m2", normalized_value=17.25)
    record = NS(physical_room_id="room", source_room_face_record_id="face",
                area_evidence=evidence)
    floor = NS(metric_area_m2=17.25)
    monkeypatch.setattr(area_authority, "get_authenticated_room_area_record",
                        lambda snap, eid: record if (snap, eid) == ("snapshot", "area") else None)
    return receipt, record, floor


def test_missing_prior_finish_does_not_prevent_independent_area_recovery(basis):
    receipt, record, floor = basis
    assert _registered_recovery_area(receipt, (record,), (), floor) == (17.25, None)


def test_prior_finish_id_is_retained_for_supersession(basis):
    receipt, record, floor = basis
    quantity = NS(abstained=False, blocking_reasons=(), family="floor_finish_area",
                  input_entity_ids=("floor",), value=17.25, status="firm", quantity_id="previous")
    assert _registered_recovery_area(receipt, (record,), (quantity,), floor) == (17.25, "previous")
    assert _registered_recovery_area(receipt, (record,), (quantity, quantity), floor) is None


@pytest.mark.parametrize("field,value", [
    ("abstained", True), ("blocking_reasons", ("conflict",)), ("value", 18.0),
    ("input_entity_ids", ("floor", "other")), ("status", "provisional"),
])
def test_existing_conflicting_finish_cannot_be_treated_as_missing(basis, field, value):
    receipt, record, floor = basis
    quantity = NS(abstained=False, blocking_reasons=(), family="floor_finish_area",
                  input_entity_ids=("floor",), value=17.25, status="firm", quantity_id="previous")
    setattr(quantity, field, value)
    assert _registered_recovery_area(receipt, (record,), (quantity,), floor) is None


def test_area_must_be_unique_authenticated_and_match_floor(basis):
    receipt, record, floor = basis
    assert _registered_recovery_area(receipt, (record, record), (), floor) is None
    copy = NS(**vars(record))
    assert _registered_recovery_area(receipt, (copy,), (), floor) is None
    floor.metric_area_m2 = 20.0
    assert _registered_recovery_area(receipt, (record,), (), floor) is None
