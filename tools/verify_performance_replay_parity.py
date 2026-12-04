"""Strict, owner-local performance comparison; not a measurement or score issuer.

Use independent receipts from identical original source scope and replay mode.
An additive recovery can pass the retention guard but is not performance parity.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from tools.gpt3_frozen_120_score_delta_guard import compare_signed_customer_retention
from tools.gpt3_signed_v1_physical_drift import (
    _source_witness, _assert_source_witnesses,
)
from tools.gpt3_safe_original_report_output import (
    preflight_new_diagnostic, write_new_diagnostic,
)
from tools.report_gpt3_four_project_evidence import FROZEN_ROOT


def compare_performance_replay(
    baseline_seal: Path, candidate_seal: Path,
    baseline_customer: Path, candidate_customer: Path,
) -> dict:
    """Verify signed/customer bodies, then require identical complete artifacts.

    File equality is deliberately stricter than additive retention. A serialization
    change is reported separately, never treated as a measurement improvement.
    The original source is NOT re-executed or independently authenticated here.
    """
    paths = (baseline_seal, candidate_seal, baseline_customer, candidate_customer)
    witnesses = tuple(_source_witness(path) for path in paths)
    if len({witness[1][:2] for witness in witnesses}) != len(paths):
        raise ValueError("performance comparison requires independent evidence files")
    retention = compare_signed_customer_retention(*paths)
    _assert_source_witnesses(paths, witnesses)
    count_equal = (
        retention["baseline_signed_quantity_count"] == retention["candidate_signed_quantity_count"]
        and retention["baseline_customer_quantity_count"] == retention["candidate_customer_quantity_count"]
    )
    seal_bytes_equal = witnesses[0][0] == witnesses[1][0]
    customer_bytes_equal = witnesses[2][0] == witnesses[3][0]
    nonempty_customer = retention["baseline_customer_quantity_count"] > 0
    strict = count_equal and seal_bytes_equal and customer_bytes_equal and nonempty_customer
    return {
        "schema_version": "planreader_performance_replay_parity.v1",
        "project_id": retention["project_id"],
        "comparison_status": "EXACT_ARTIFACT_PARITY" if strict else "NOT_EXACT_ARTIFACT_PARITY",
        "strict_parity": strict,
        "signed_customer_retention": retention,
        "same_quantity_and_customer_counts": count_equal,
        "nonempty_customer_control": nonempty_customer,
        "sealed_file_bytes_equal": seal_bytes_equal,
        "customer_file_bytes_equal": customer_bytes_equal,
        "artifact_sha256": dict(zip(
            ("baseline_seal", "candidate_seal", "baseline_customer", "candidate_customer"),
            (witness[0] for witness in witnesses), strict=True,
        )),
        "original_source_reexecuted": False,
        "official_score": None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("baseline-seal", "candidate-seal", "baseline-customer", "candidate-customer", "output"):
        parser.add_argument("--" + flag, type=Path, required=True)
    args = parser.parse_args(argv)
    inputs = (args.baseline_seal, args.candidate_seal, args.baseline_customer, args.candidate_customer)
    protected = (FROZEN_ROOT, *inputs)
    preflight_new_diagnostic(args.output, protected_roots=protected)
    witnesses = tuple(_source_witness(path) for path in inputs)
    report = compare_performance_replay(*inputs)
    write_new_diagnostic(
        args.output, json.dumps(report, sort_keys=True, indent=2) + "\n",
        protected_roots=protected,
        verify_inputs=lambda: _assert_source_witnesses(inputs, witnesses),
    )
    return 0 if report["strict_parity"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
