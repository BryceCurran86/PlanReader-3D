"""Source-free checks for the read-only saved-run census."""
from dataclasses import asdict
from hashlib import sha256
import json

import pytest

from tools import audit_frozen120_saved_run as audit


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, sort_keys=True).encode("utf-8")
    path.write_bytes(data)
    return sha256(data).hexdigest()


def _fingerprinted(value):
    data = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")
    return {**value, "fingerprint": sha256(data).hexdigest()}


@pytest.fixture
def evidence(tmp_path):
    project = "synthetic_project"
    app = "a" * 40
    source = "b" * 64
    evaluator = audit._evaluator
    doc = evaluator.SourceDocumentV2("plan.pdf", "plan", source, 1)
    reference = evaluator.SourceDocumentV2("reference.pdf", "reference", "c" * 64, 1)

    def item(name):
        return evaluator.VerifiedTakeoffItemV2(
            item_id=name, project_id=project, description=name,
            trade_category="flooring", unit="m2", expected_quantity=10.0,
            tolerance_policy_id="synthetic", tolerance_fraction=0.01,
            expected_object_refs=(name,), source_document_refs=("reference.pdf",),
            source_location_refs=("page 1",),
        )

    manifest = evaluator.ProjectBenchmarkManifestV2(
        project, "INCOMPLETE", True, (doc,), (reference,),
        tuple(item(name) for name in ("correct", "wrong_value", "missing_binding", "abstain")),
        ("synthetic_incomplete_manifest",),
    )
    raw_map = {
        "schema_version": "1.0.0", "project_id": project, "source_sha256s": [source],
        "bindings": [
            {"benchmark_item_id": name, "production_family": "floor_area",
             "production_object_identity_refs": [name]}
            for name in ("correct", "wrong_value", "abstain")
        ],
    }
    quantities = [
        _fingerprinted({
            "quantity_id": name, "family": "floor_area", "unit": "m2",
            "object_identity_refs": [name], "value": value,
            "abstained": value is None, "lineage_ok": True,
        })
        for name, value in (("correct", 10.0), ("wrong_value", 12.0),
                            ("abstain", None), ("unmapped_extra", 5.0))
    ]
    sealed = _fingerprinted({
        "schema_version": "1.0.0", "project_id": project,
        "source_sha256s": [source], "quantities": quantities,
    })
    run = tmp_path / "run"
    maps = tmp_path / "maps"
    map_digest = _write(maps / f"{project}.identity_map.json", raw_map)
    sealed_digest = _write(run / "sealed" / f"{project}.json", sealed)
    customer_digest = _write(run / "customer" / f"{project}.customer_rows.json", [])
    _write(run / "checkpoints" / f"{project}.json", {
        "context": {"app_identity": app, "identity_maps": {project: map_digest}},
        "project_id": project,
        "outcome": {"project_id": project,
                    "status": "ALL_ROLES_CLOSED_WITH_SOURCE_ABSTENTION_CUSTOMER_VERIFIED_V2_PENDING"},
        "sha256": [sealed_digest, customer_digest],
    })
    produced = audit._reconciliation.reconcile_sealed_run_v2(
        manifest, sealed, audit._reconciliation.identity_map_from_dict(raw_map),
    )
    result = evaluator.evaluate_project_v2(audit._development._scorable_manifest(manifest), produced)
    report = {
        **{name: getattr(result, name) for name in audit.COUNT_FIELDS},
        "project_id": project, "sealed_run_fingerprint": sealed["fingerprint"],
        "source_sha_verified": True, "reconciliation_complete": True,
        "source_sha256s": [source], "produced_items": [asdict(row) for row in produced],
    }
    entry = {
        "project_id": project, "publication_status": "DIAGNOSTIC_UNPUBLISHED",
        "source_sha_verified": True, "customer_bijection_verified": True,
        "reconciliation_complete": True, "exact_project_report": report,
    }
    return manifest, run, maps, app, entry


def test_audit_distinguishes_missing_binding_abstention_and_value_error(evidence):
    result = audit.audit_project(*evidence)
    items = {item["item_id"]: item for item in result["items"]}
    assert result["manifest_status"] == "INCOMPLETE"
    assert result["bound_items"] == 3
    assert result["unbound_items"] == ["missing_binding"]
    assert items["correct"]["state"] == "MATCHED_WITHIN_TOLERANCE"
    assert items["wrong_value"]["state"] == "MATCHED_OUTSIDE_TOLERANCE"
    assert items["wrong_value"]["actual_quantity"] == 12.0
    assert items["missing_binding"]["binding"] is None
    assert items["abstain"]["binding"] is not None
    assert items["abstain"]["exact_candidates"][0]["abstained"] is True
    assert len(result["unsupported_outputs"]) == 1
    assert len(result["abstained_outputs"]) == 1


def test_changed_map_is_rejected(evidence):
    manifest, _, maps, _, _ = evidence
    path = maps / f"{manifest.project_id}.identity_map.json"
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="identity map differs"):
        audit.audit_project(*evidence)


def test_changed_customer_receipt_is_rejected(evidence):
    manifest, run, _, _, _ = evidence
    path = run / "customer" / f"{manifest.project_id}.customer_rows.json"
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="saved receipt digest mismatch"):
        audit.audit_project(*evidence)


def test_wrong_commit_is_rejected(evidence):
    manifest, run, maps, _, entry = evidence
    with pytest.raises(ValueError, match="checkpoint identity"):
        audit.audit_project(manifest, run, maps, "d" * 40, entry)


def test_changed_report_is_rejected(evidence):
    evidence[-1]["exact_project_report"]["matched_within_tolerance"] = 999
    with pytest.raises(ValueError, match="counts differ"):
        audit.audit_project(*evidence)


def test_changed_produced_rows_are_rejected(evidence):
    evidence[-1]["exact_project_report"]["produced_items"][0]["value"] = 99
    with pytest.raises(ValueError, match="rows differ"):
        audit.audit_project(*evidence)
