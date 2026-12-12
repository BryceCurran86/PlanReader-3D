"""Topology candidates cannot silently acquire downstream authority."""
from __future__ import annotations

import pytest

from pb_canonical_source_trace_runtime import (
    CanonicalSourceTraceRouteError,
    _require_candidate_only,
)


def _row(kind: str):
    identity_key = {
        "walls": "trace_wall_id",
        "openings": "trace_opening_id",
        "rooms": "trace_room_id",
    }[kind]
    return {
        identity_key: f"{kind}-candidate",
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


@pytest.mark.parametrize("kind", ["walls", "openings", "rooms"])
def test_existing_false_authority_declarations_remain_candidate_only(kind):
    row = _row(kind)
    row.update({
        "physical_wall_authenticated": False,
        "metric_area_issued": False,
        "deduction_authorized": False,
        "takeoff_eligible": None,
    })
    _require_candidate_only([row], kind)


@pytest.mark.parametrize("kind", ["walls", "openings", "rooms"])
@pytest.mark.parametrize("field,value", [
    ("physical_wall_authenticated", True),
    ("physical_wall_authentication", "FIRM"),
    ("metric_area_issued", True),
    ("deduction_authorized", True),
    ("takeoff_eligible", True),
    ("customer_release_authorized", True),
    ("quantity_authority", "FIRM"),
    ("commercial_quantity_issued", 1),
    ("commercial_quantity_issuance", "released"),
])
def test_any_nonfalse_authority_declaration_fails_closed(kind, field, value):
    row = _row(kind)
    row[field] = value
    with pytest.raises(CanonicalSourceTraceRouteError, match="authority_leak"):
        _require_candidate_only([row], kind)
