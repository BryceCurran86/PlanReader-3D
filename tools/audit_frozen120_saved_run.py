"""Read-only item-level audit of a completed, checkpointed Frozen120 replay.

This is a development diagnostic, not an official scorer, source extractor,
identity-map writer or customer quantity producer.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

import importlib
import importlib.util
import math
import sys

# Use the same isolated package-loading pattern as the official evidence
# reporter: pytest's tests/benchmarks package can shadow the frozen package.
FROZEN_ROOT = Path(__file__).resolve().parents[1] / "benchmarks/frozen_holdout/full_plan_v2"
_PACKAGE = "_accuracy1_saved_frozen_v2"
if _PACKAGE not in sys.modules:
    spec = importlib.util.spec_from_file_location(
        _PACKAGE, FROZEN_ROOT / "__init__.py",
        submodule_search_locations=[str(FROZEN_ROOT)],
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("frozen V2 package unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[_PACKAGE] = module
    spec.loader.exec_module(module)
_evaluator = importlib.import_module(f"{_PACKAGE}.evaluator")
_development = importlib.import_module(f"{_PACKAGE}.development_scoreboard")
_manifest_io = importlib.import_module(f"{_PACKAGE}.manifest_io")
_reconciliation = importlib.import_module(f"{_PACKAGE}.sealed_reconciliation")

COUNT_FIELDS = (
    "denominator", "matched_within_tolerance", "matched_outside_tolerance",
    "missed", "partial", "unresolved", "unsupported_extra",
)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"saved evidence missing or symbolic link: {path.name}")
    data = path.read_bytes()
    return json.loads(data, object_pairs_hook=_unique_object), sha256(data).hexdigest()


def _normalized_rows(rows):
    return {
        row["quantity_id"]: json.loads(json.dumps(row, allow_nan=False))
        for row in rows
    }


def audit_project(manifest, run, maps, expected_app, entry):
    project = manifest.project_id
    checkpoint, _ = _read(run / "checkpoints" / f"{project}.json")
    context = checkpoint["context"]
    if (checkpoint["project_id"] != project
            or context["app_identity"] != expected_app
            or checkpoint["outcome"]["project_id"] != project
            or checkpoint["outcome"]["status"] not in (
                "ALL_ROLES_SEALED_CUSTOMER_VERIFIED_V2_PENDING",
                "ALL_ROLES_CLOSED_WITH_SOURCE_ABSTENTION_CUSTOMER_VERIFIED_V2_PENDING",
            )):
        raise ValueError(f"{project}: checkpoint identity or status mismatch")
    sealed, sealed_digest = _read(run / "sealed" / f"{project}.json")
    _, customer_digest = _read(run / "customer" / f"{project}.customer_rows.json")
    raw_map, map_digest = _read(maps / f"{project}.identity_map.json")
    if checkpoint["sha256"] != [sealed_digest, customer_digest]:
        raise ValueError(f"{project}: saved receipt digest mismatch")
    if context["identity_maps"][project] != map_digest:
        raise ValueError(f"{project}: identity map differs from replay checkpoint")
    if not all(entry.get(flag) is True for flag in (
        "source_sha_verified", "customer_bijection_verified", "reconciliation_complete",
    )):
        raise ValueError(f"{project}: saved report lacks verified reconciliation")
    report = entry["exact_project_report"]
    if (entry["project_id"] != project or report["project_id"] != project
            or report["sealed_run_fingerprint"] != sealed["fingerprint"]
            or report["source_sha_verified"] is not True
            or report["reconciliation_complete"] is not True):
        raise ValueError(f"{project}: report does not match sealed evidence")
    mapping = _reconciliation.identity_map_from_dict(raw_map)
    expected_hashes = {doc.sha256 for doc in manifest.source_documents}
    if (set(mapping.source_sha256s) != expected_hashes
            or set(sealed["source_sha256s"]) != expected_hashes
            or set(report["source_sha256s"]) != expected_hashes):
        raise ValueError(f"{project}: source document envelope mismatch")
    produced = _reconciliation.reconcile_sealed_run_v2(manifest, sealed, mapping)
    actual_rows = _normalized_rows(asdict(row) for row in produced)
    saved_rows = report["produced_items"]
    if len(saved_rows) != len(actual_rows) or _normalized_rows(saved_rows) != actual_rows:
        raise ValueError(f"{project}: reconciled rows differ from saved score")
    scorable = _development._scorable_manifest(manifest)
    if scorable is None:
        raise ValueError(f"{project}: no independently verified development truth")
    result = _evaluator.evaluate_project_v2(scorable, produced)
    counts = {name: getattr(result, name) for name in COUNT_FIELDS}
    if any(report.get(name) != value for name, value in counts.items()):
        raise ValueError(f"{project}: frozen evaluator counts differ from saved score")
    items = {item.item_id: item for item in manifest.verified_items if item.denominator_eligible}
    bindings = {binding.benchmark_item_id: binding for binding in mapping.bindings}
    ledger = []
    for row in result.item_results:
        item = items[row.item_id]
        binding = bindings.get(row.item_id)
        actual = actual_rows.get(row.produced_quantity_id)
        exact_candidates = [
            candidate for candidate in actual_rows.values()
            if candidate["trade_category"] == item.trade_category
            and candidate["unit"] == item.unit
            and set(candidate["object_refs"]) == set(item.expected_object_refs)
        ]
        ledger.append({
            **asdict(row),
            # A nonzero result for zero truth has infinite fractional error.
            # Keep the state, but serialize the non-finite diagnostic explicitly.
            "error_fraction": (
                "infinite" if row.error_fraction is not None
                and math.isinf(row.error_fraction) else row.error_fraction
            ),
            "description": item.description,
            "trade_category": item.trade_category,
            "unit": item.unit,
            "expected_quantity": item.expected_quantity,
            "tolerance_fraction": item.tolerance_fraction,
            "expected_object_refs": item.expected_object_refs,
            "binding": None if binding is None else asdict(binding),
            "actual_quantity": None if actual is None else actual["value"],
            "exact_candidates": exact_candidates,
        })
    return {
        "project_id": project,
        "recorded_publication_status": entry["publication_status"],
        "manifest_status": manifest.status,
        "manifest_reason_codes": manifest.reason_codes,
        "sealed_run_fingerprint": sealed["fingerprint"],
        "counts": counts,
        "bound_items": len(bindings),
        "unbound_items": sorted(set(items) - set(bindings)),
        "items": ledger,
        "unsupported_outputs": [actual_rows[key] for key in result.unsupported_quantity_ids],
        "abstained_outputs": [row for row in actual_rows.values() if row["abstained"]],
        "lineage_rejected_outputs": [row for row in actual_rows.values() if not row["lineage_ok"]],
    }


def audit_saved_run(run, maps, expected_app):
    identity, _ = _read(run / "app_identity.json")
    if identity["app_identity"] != expected_app:
        raise ValueError("saved run belongs to a different app commit")
    score, score_digest = _read(run / "frozen120_score.json")
    manifests = _manifest_io.load_suite_manifests(FROZEN_ROOT)
    entries = {entry["project_id"]: entry for entry in score["projects"]}
    if (len(manifests) != 4 or len(score["projects"]) != 4
            or set(entries) != {manifest.project_id for manifest in manifests}
            or score["independently_verified_execution_count"] != 4
            or score["frozen_denominator"] != 120):
        raise ValueError("saved score does not cover four reconciled Frozen120 projects")
    projects = [
        audit_project(manifest, run, maps, expected_app, entries[manifest.project_id])
        for manifest in manifests
    ]
    totals = {name: sum(p["counts"][name] for p in projects) for name in COUNT_FIELDS}
    if totals["denominator"] != 120:
        raise ValueError("Frozen120 denominator mismatch")
    return {
        "schema": "frozen120-saved-run-development-audit-v1",
        "app_identity": expected_app,
        "saved_score_sha256": score_digest,
        "recorded_publication_status": score["publication_status"],
        "recorded_reason_codes": score["reason_codes"],
        "diagnostic_only": True,
        "counts": totals,
        "bound_items": sum(p["bound_items"] for p in projects),
        "unbound_items": sum(len(p["unbound_items"]) for p in projects),
        "projects": projects,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--identity-map-dir", type=Path, required=True)
    parser.add_argument("--expected-app", required=True)
    args = parser.parse_args()
    result = audit_saved_run(args.run_dir, args.identity_map_dir, args.expected_app)
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
