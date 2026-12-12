"""Exact canonical candidate payloads must survive transport unchanged."""
from copy import deepcopy
import json

import pytest
from pb_canonical_source_trace_runtime import (
    CanonicalSourceTraceRouteError,
    trace_canonical_source_page,
    validate_canonical_source_trace_model,
)
from pb_migration_contracts import stable_contract_id
from pb_new_source_trace_preview import canonical_trace_content_receipts
from tests.test_canonical_source_trace_runtime import _plan


@pytest.fixture
def candidate(tmp_path):
    trace = trace_canonical_source_page(_plan(tmp_path / "plan.pdf"), 0, include_preview_png=False)
    model = deepcopy(trace.model)
    # Add nonauthoritative opening and room records for the transport contract
    # test when the small fixture has no closure. These are not source proof.
    if not model["walls"]:
        payload = dict(source_sha256=trace.source_sha256, page_index=0,
                       native_path_indices=[1], bounds_pdf_pts=[0.,0.,10.,2.])
        model["walls"].append(dict(
            **payload, trace_wall_id=stable_contract_id("source_trace_wall", payload, digest_chars=32),
            source_kind="wall_strip", polygon_pdf_pts=[[0.,0.],[10.,0.],[10.,2.],[0.,2.]],
            physical_wall_authenticated=False, measurement_authorized=False,
            commercial_publishable=False))
    if not model["openings"]:
        opening_payload = dict(
            source_sha256=trace.source_sha256, page_index=0,
            kind="source_owned_doorway_chord", horizontal=True,
            band=[2., 4.], gap=[1., 3.], native=[1])
        model["openings"].append(dict(
            trace_opening_id=stable_contract_id(
                "layered_doorway_closure", opening_payload, digest_chars=24),
            source_sha256=trace.source_sha256, page_index=0,
            kind="source_owned_doorway_chord", horizontal=True,
            bounds_pdf_pts=[1., 2., 3., 4.], native_word_refs=[],
            native_path_indices=[1], wall_path_indices=[2, 3],
            physical_opening_authenticated=False, measurement_authorized=False,
            commercial_publishable=False))
    if not model["rooms"]:
        from pb_layered_wall_doorway_room_ring_shadow import REASON_RING_CLOSED
        room = dict(
            source_sha256=trace.source_sha256,
            page_index=0, polygon_pdf_pts=[[0.,0.],[10.,0.],[10.,10.],[0.,10.]],
            interior_hole_rings_pdf_pts=[], bounding_closure_ids=[],
            bounding_wall_path_indices=[1], status="candidate",
            reason_codes=[REASON_RING_CLOSED],
            edge_owner_ids=[["layered_wall_strip:1"]] * 4,
            physical_room_authenticated=False, metric_area_issued=False,
            measurement_authorized=False, commercial_publishable=False)
        room["trace_room_id"] = stable_contract_id(
            "layered_wall_doorway_room_ring",
            dict(
                source_sha256=room["source_sha256"],
                page_index=room["page_index"],
                polygon=room["polygon_pdf_pts"],
                closures=sorted(room["bounding_closure_ids"]),
                reasons=room["reason_codes"],
                owners=room["edge_owner_ids"],
            ),
            digest_chars=32,
        )
        model["rooms"].append(room)
    exterior = {k:model["exterior"][k] for k in (
        "source_sha256", "page_index", "native_path_indices", "polygon_pdf_pts")}
    model["trace_model_id"] = stable_contract_id("canonical_source_trace", dict(
        source_sha256=trace.source_sha256, page_index=0, producer=model["producer"],
        native_page_frame=model["native_page_frame"],
        exterior=exterior, wall_ids=[w["trace_wall_id"] for w in model["walls"]],
        opening_ids=[o["trace_opening_id"] for o in model["openings"]],
        room_ids=[r["trace_room_id"] for r in model["rooms"]]), digest_chars=32)
    model["content_receipts"] = canonical_trace_content_receipts(model)
    return model


def validate(model):
    return validate_canonical_source_trace_model(
        model, source_sha256=model["source_sha256"], page_index=model["page_index"])


def test_native_producer_emits_valid_receipts_and_json_transport_preserves_them(tmp_path):
    trace = trace_canonical_source_page(_plan(tmp_path / "plan.pdf"), 0, include_preview_png=False)
    model = json.loads(json.dumps(trace.model))
    assert validate(model)["content_receipts"] == trace.model["content_receipts"]
    assert not model["quantity_authorized"]


@pytest.mark.parametrize("kind,field,value", [
    ("walls", "polygon_pdf_pts", [[0.,0.],[9.,0.],[9.,9.]]),
    ("openings", "wall_path_indices", [999]),
    ("openings", "bounds_pdf_pts", [0.,0.,100.,100.]),
    ("rooms", "interior_hole_rings_pdf_pts", [[[1.,1.],[2.,1.],[2.,2.],[1.,2.]]]),
    ("rooms", "polygon_pdf_pts", [[0.,0.],[100.,0.],[100.,100.],[0.,100.]]),
    ("rooms", "area_pt2", 999999.),
])
def test_unchanged_candidate_id_cannot_hide_changed_geometry(candidate, kind, field, value):
    validate(candidate)
    model = deepcopy(candidate)
    assert model[kind]
    model[kind][0][field] = value
    expected = (
        "opening_identity_mismatch"
        if kind == "openings" and field == "bounds_pdf_pts"
        else f"{kind}_content_mismatch"
    )
    with pytest.raises(CanonicalSourceTraceRouteError, match=expected):
        validate(model)


def test_opening_identity_is_reproved_even_with_recomputed_content_receipt(candidate):
    model = deepcopy(candidate)
    model["openings"][0]["native_path_indices"] = [999]
    model["content_receipts"] = canonical_trace_content_receipts(model)
    with pytest.raises(CanonicalSourceTraceRouteError, match="opening_identity_mismatch"):
        validate(model)


def test_word_owned_opening_identity_requires_retained_native_word_refs(candidate):
    model = deepcopy(candidate)
    opening = model["openings"][0]
    opening.update(
        kind="panel_lift_door_topology_closure",
        native_path_indices=[],
        native_word_refs=["word:panel-lift"],
    )
    payload = dict(
        source_sha256=opening["source_sha256"], page_index=opening["page_index"],
        kind=opening["kind"], horizontal=opening["horizontal"],
        band=[2.0, 4.0], gap=[1.0, 3.0], native=[],
        native_word_refs=["word:panel-lift"],
    )
    opening["trace_opening_id"] = stable_contract_id(
        "layered_doorway_closure", payload, digest_chars=24,
    )
    exterior = {key: model["exterior"][key] for key in (
        "source_sha256", "page_index", "native_path_indices", "polygon_pdf_pts"
    )}
    model["trace_model_id"] = stable_contract_id(
        "canonical_source_trace",
        dict(
            source_sha256=model["source_sha256"], page_index=model["page_index"],
            producer=model["producer"],
            native_page_frame=model["native_page_frame"], exterior=exterior,
            wall_ids=[row["trace_wall_id"] for row in model["walls"]],
            opening_ids=[row["trace_opening_id"] for row in model["openings"]],
            room_ids=[row["trace_room_id"] for row in model["rooms"]],
        ),
        digest_chars=32,
    )
    model["content_receipts"] = canonical_trace_content_receipts(model)
    validate(model)

    opening.pop("native_word_refs")
    model["content_receipts"] = canonical_trace_content_receipts(model)
    with pytest.raises(
        CanonicalSourceTraceRouteError,
        match="opening_identity_inputs_invalid",
    ):
        validate(model)


def test_exterior_status_cannot_be_changed_without_invalidating_receipt(candidate):
    model = deepcopy(candidate)
    model["exterior"]["reason"] = "modified"
    with pytest.raises(CanonicalSourceTraceRouteError, match="exterior_content_mismatch"):
        validate(model)


def test_missing_receipt_is_not_a_valid_new_schema_candidate(candidate):
    candidate.pop("content_receipts")
    with pytest.raises(CanonicalSourceTraceRouteError, match="content_receipts_missing"):
        validate(candidate)


def test_forged_room_id_fails_even_with_recomputed_model_and_content_receipts(candidate):
    from pb_migration_contracts import stable_contract_id

    model = deepcopy(candidate)
    model["rooms"][0]["trace_room_id"] = "foreign-room"
    exterior = {key: model["exterior"][key] for key in (
        "source_sha256", "page_index", "native_path_indices", "polygon_pdf_pts"
    )}
    model["trace_model_id"] = stable_contract_id(
        "canonical_source_trace",
        dict(
            source_sha256=model["source_sha256"],
            page_index=model["page_index"],
            producer=model["producer"],
            native_page_frame=model["native_page_frame"],
            exterior=exterior,
            wall_ids=[row["trace_wall_id"] for row in model["walls"]],
            opening_ids=[row["trace_opening_id"] for row in model["openings"]],
            room_ids=[row["trace_room_id"] for row in model["rooms"]],
        ),
        digest_chars=32,
    )
    model["content_receipts"] = canonical_trace_content_receipts(model)
    with pytest.raises(CanonicalSourceTraceRouteError, match="room_identity_mismatch"):
        validate(model)


@pytest.mark.parametrize("kind,field,value", [
    ("openings", "physical_wall_authenticated", True),
    ("openings", "metric_area_issued", True),
    ("openings", "deduction_authorized", True),
    ("walls", "takeoff_eligible", True),
    ("rooms", "customer_release_authorized", True),
    ("rooms", "quantity_authority", "FIRM"),
])
def test_candidate_cannot_claim_added_authority_with_recomputed_receipts(
    candidate, kind, field, value,
):
    model = deepcopy(candidate)
    model[kind][0][field] = value
    model["content_receipts"] = canonical_trace_content_receipts(model)
    with pytest.raises(CanonicalSourceTraceRouteError, match=f"{kind}_authority_leak"):
        validate(model)
