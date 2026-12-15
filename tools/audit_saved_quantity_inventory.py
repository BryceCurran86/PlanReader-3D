"""Read-only exact-identity diagnostic; never issues or scores quantities."""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path


def reconcile_inventory(run, bindings):
    by_key = defaultdict(list)
    for q in run.quantities:
        if not q.abstained:
            by_key[(q.family, tuple(sorted(q.object_identity_refs)))].append(q)
    matched = set()
    targets = []
    seen = set()
    for b in bindings:
        item = b["benchmark_item_id"]
        key = (b["production_family"], tuple(sorted(b["production_object_identity_refs"])))
        if item in seen:
            raise ValueError("duplicate benchmark identity")
        seen.add(item)
        candidates = by_key.get(key, [])
        if len(candidates) == 1:
            matched.add(candidates[0].quantity_id)
        targets.append({"item": item, "status": "present" if len(candidates) == 1 else
                        "ambiguous" if candidates else "missing",
                        "quantity_ids": [q.quantity_id for q in candidates]})
    extras = []
    for group in by_key.values():
        for q in group:
            if q.quantity_id not in matched:
                extras.append({"quantity_id": q.quantity_id, "family": q.family,
                               "semantic_key": q.semantic_key,
                               "identity_refs": list(q.object_identity_refs),
                               "status": "competing_identity" if len(group) > 1 else
                               "unmapped_requires_scope_review"})
    return {"targets": targets, "unmapped": extras,
            "abstained_ids": [q.quantity_id for q in run.quantities if q.abstained],
            "benchmark_score_granted": False}


def main(argv=None):
    from pb_combine_source_closed_runs import load_verified_sealed_run
    from pb_customer_output_verification import verify_sealed_customer_output
    from tools.report_gpt3_four_project_evidence import _json_customer_rows, _json_object
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("sealed", "customer", "identity-map"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args(argv)
    run = load_verified_sealed_run(args.sealed)
    rows = _json_customer_rows(args.customer)
    checked = verify_sealed_customer_output(run, rows)
    ids = {q.quantity_id for q in run.quantities if not q.abstained}
    if set(checked.verified_quantity_ids) != ids or len(rows) != len(ids):
        raise ValueError("customer bijection incomplete")
    mapping = _json_object(args.identity_map)
    if mapping["project_id"] != run.project_id or set(mapping["source_sha256s"]) != set(run.source_sha256s):
        raise ValueError("identity map source universe mismatch")
    print(json.dumps(reconcile_inventory(run, mapping["bindings"]), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
