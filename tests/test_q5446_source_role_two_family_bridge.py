"""Source-neutral two-family role adapter tests; no benchmark/source gold inputs.

A synthesized source can test rejection and customer-body retention, but cannot
grant original PDF geometry or the Q5446 frozen development accuracy score.
"""
from __future__ import annotations

import json
from dataclasses import replace
from hashlib import sha256

import pytest

from pb_combine_source_closed_runs import load_verified_sealed_run
from pb_customer_output_verification import verify_sealed_customer_output
from pb_gptmax_q5446_original_family_customer_append import Q5446TwoFamilyCustomerResult
from pb_gptmax_q5446_original_tiled_floor_customer import (
    OriginalQ5446TiledFloorCustomerResult,
)
from pb_quantity_takeoff_adapter import (
    CommercialMeasurementAuthority,
    quantity_evidence_to_takeoff_output_row,
)
from pb_source_closed_run_export import (
    combine_source_closed_runs,
    seal_source_closed_run,
)
from tests.test_q5446_source_role_customer_runtime import _setup
from tests.test_source_closed_project_handoff import _quantity
from tools import q5446_source_role_customer_runtime as runtime


def _original_fixture(tmp_path, monkeypatch):
    plan, source_sha, project, prior = _setup(tmp_path, monkeypatch)
    inclusions = plan.parent / "independent-inclusions.pdf"
    sales = plan.parent / "independent-sales.pdf"
    inclusions.write_bytes(b"synthetic separate inclusions source; no real finish authority")
    sales.write_bytes(b"synthetic separate sales source; no real finish authority")
    monkeypatch.setattr(runtime, "SOURCE_IDS", {
        "standard_inclusions": sha256(inclusions.read_bytes()).hexdigest(),
        "scope_and_allowance_reference": sha256(sales.read_bytes()).hexdigest(),
    })

    tile = replace(
        _quantity("synthetic-independent-tile-floor", "floor_finish_area"),
        input_entity_ids=("independent-finished-floor-face",),
        semantic_key="floor_finish_area:independent-finished-floor-face:tile",
        metadata={"source_sha256": source_sha,
                  "tiled_floor_finish_authorized": True,
                  "net_internal_finished_face_authorized": True,
                  "commercial_projection_allowed": True,
                  "finished_floor_face_source_id": "independent-finished-floor-face",
                  "semantic_finish": "tile", "finish_code": "tile", "finish_system": "tile"},
    )
    trace = replace(prior.trace, evidence_ids=tile.evidence_ids,
                    canonical_entity_ids=tile.input_entity_ids)
    tile_seal = seal_source_closed_run(
        (tile,), project_id=project,
        traces_by_quantity_id={tile.quantity_id: trace},
    )
    row = quantity_evidence_to_takeoff_output_row(
        tile, trace=trace,
        authority=CommercialMeasurementAuthority(
            method="figured_dimension",
            figured_dimension_ids=("synthetic-x-witness", "synthetic-y-witness"),
        ),
    )
    combined = combine_source_closed_runs(
        (prior.sealed_run, tile_seal), project_id=project,
    )
    rows = (*prior.customer_rows, row)
    assert verify_sealed_customer_output(combined, rows).customer_row_count == 2
    tiled = OriginalQ5446TiledFloorCustomerResult(
        "FIRM_SOURCE_CUSTOMER_TO_REVIEW", ("synthetic-test-only",),
        tile, trace, tile_seal, (row,),
    )
    result = Q5446TwoFamilyCustomerResult(
        status="TWO_INDEPENDENT_SOURCE_FAMILIES_CUSTOMER_VERIFIED",
        reason_codes=("source-neutral-test-only",),
        source_role_coverage_verified=False,
        original_alfresco=prior,
        original_tiled_room=tiled,
        combined_sealed_run=combined,
        customer_rows=rows,
    )
    return plan, source_sha, project, prior, result, inclusions, sales


def _produce(tmp_path, plan, project):
    output = tmp_path / "sealed-output"
    output.mkdir()
    return runtime.produce_q5446_source_role(
        pdf_path=plan, project_id=project, output_dir=output,
    ), output


def test_authenticated_companions_append_floors_without_reissuing_alfresco(
    tmp_path, monkeypatch,
):
    plan, source_sha, project, prior, two, inclusions, sales = _original_fixture(
        tmp_path, monkeypatch,
    )
    alfresco_issuer = runtime.issue_original_q5446_alfresco_customer_area
    alfresco_calls = []

    def count_alfresco(*args, **kwargs):
        alfresco_calls.append(args[0])
        return alfresco_issuer(*args, **kwargs)

    monkeypatch.setattr(runtime, "issue_original_q5446_alfresco_customer_area",
                        count_alfresco)
    issuer_calls = []
    independent_issuers = (
        "issue_original_q5446_ground_ensuite_tiled_floor",
        "issue_original_q5446_ground_laundry_tiled_floor",
        "issue_original_q5446_first_ensuite_tiled_floor",
        "issue_original_q5446_first_bathroom_tiled_floor",
        "issue_original_q5446_ground_living_porcelain_floor",
    )
    for name in independent_issuers:
        candidate = two.original_tiled_room if name == independent_issuers[0] else None

        def issue_independent(*_paths, _name=name, _candidate=candidate, **_kwargs):
            issuer_calls.append(_name)
            if _candidate is not None:
                return _candidate
            return OriginalQ5446TiledFloorCustomerResult(
                "ABSTAIN", ("synthetic-no-independent-evidence",),
            )

        monkeypatch.setattr(runtime, name, issue_independent)

    assert runtime._authenticated_companion_roles(plan) == (inclusions, sales)
    result, output = _produce(tmp_path, plan, project)
    assert alfresco_calls == [str(plan)]
    assert issuer_calls == list(independent_issuers)
    assert result["status"] == "sealed"
    assert result["verified_customer_row_count"] == 2
    assert result["family_counts"] == {"floor_area": 1, "floor_finish_area": 1}
    assert result["source_role_coverage_verified"] is False
    assert result["benchmark_score_granted"] is False
    signed = load_verified_sealed_run(output / (project + ".json"))
    rows = json.loads((output / "verified_customer_rows.json").read_text())
    assert len(signed.quantities) == len(rows) == 2
    assert {q.family for q in signed.quantities} == {"floor_area", "floor_finish_area"}
    assert set(signed.source_sha256s) == {source_sha}
    assert any(q.to_dict() == prior.sealed_run.quantities[0].to_dict()
               for q in signed.quantities)
    assert rows[0] == prior.customer_rows[0]
    assert verify_sealed_customer_output(signed, rows).customer_row_count == 2


@pytest.mark.parametrize(
    "companion_failure",
    ("missing", "tampered", "duplicate", "individual_issuers_abstain"),
)
def test_unavailable_or_abstaining_companions_retain_alfresco(
    tmp_path, monkeypatch, companion_failure,
):
    plan, _sha, project, prior, _two, inclusions, sales = _original_fixture(
        tmp_path, monkeypatch,
    )
    if companion_failure == "missing":
        inclusions.unlink()
    if companion_failure == "tampered":
        sales.write_bytes(sales.read_bytes() + b"tampered")
    if companion_failure == "duplicate":
        (sales.parent / "same-sha-copy.PDF").write_bytes(sales.read_bytes())
    issuer_calls = []
    for name in (
        "issue_original_q5446_ground_ensuite_tiled_floor",
        "issue_original_q5446_ground_laundry_tiled_floor",
        "issue_original_q5446_first_ensuite_tiled_floor",
        "issue_original_q5446_first_bathroom_tiled_floor",
        "issue_original_q5446_ground_living_porcelain_floor",
    ):
        def abstain(*_args, _name=name, **_kwargs):
            issuer_calls.append(_name)
            return OriginalQ5446TiledFloorCustomerResult(
                "ABSTAIN", ("source-unavailable",),
            )

        monkeypatch.setattr(runtime, name, abstain)

    result, output = _produce(tmp_path, plan, project)
    expected_calls = (
        list() if companion_failure in ("missing", "tampered", "duplicate")
        else [
            "issue_original_q5446_ground_ensuite_tiled_floor",
            "issue_original_q5446_ground_laundry_tiled_floor",
            "issue_original_q5446_first_ensuite_tiled_floor",
            "issue_original_q5446_first_bathroom_tiled_floor",
            "issue_original_q5446_ground_living_porcelain_floor",
        ]
    )
    assert issuer_calls == expected_calls
    assert result["status"] == "sealed"
    assert result["verified_customer_row_count"] == 1
    assert result["family_counts"] == {"floor_area": 1}
    assert result["benchmark_score_granted"] is False
    signed = load_verified_sealed_run(output / (project + ".json"))
    rows = json.loads((output / "verified_customer_rows.json").read_text())
    assert len(signed.quantities) == len(rows) == 1
    assert signed.quantities[0].to_dict() == prior.sealed_run.quantities[0].to_dict()
    assert rows[0] == prior.customer_rows[0]
