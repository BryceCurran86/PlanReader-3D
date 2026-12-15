"""Offline complete-project formula replay on exported canonical quantity rows.

Never installs test rates in customer data. Explicit quantity-to-rate mappings
are required; no fuzzy matching, invented host identities or missing-as-zero.
"""
import argparse
import json
from dataclasses import asdict
from pathlib import Path
import runpy
import sys

# Support direct invocation from the repository root or another directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pb_builder_edition_architecture import price_canonical_quantities, canonical_quantity_id
from pb_cross_trade_geometry_reuse import DerivedTradeQuantity, bind_derived_quantity_rate_key


def replay_project(rows, bindings, rates, *, expected_quantity_ids=None):
    rates = tuple(rates)
    if any(not r.rate_key.startswith('TEST-ONLY:') for r in rates):
        raise ValueError('production rates forbidden in isolated replay')
    quantities = tuple(DerivedTradeQuantity(**row) for row in rows)
    ids = {canonical_quantity_id(q) for q in quantities}
    if len(ids) != len(quantities):
        raise ValueError('duplicate canonical quantity')
    if expected_quantity_ids is None:
        missing = None
        unexpected = None
    else:
        expected = tuple(expected_quantity_ids)
        if not expected or len(set(expected)) != len(expected):
            raise ValueError('nonempty unique expected quantity census required')
        missing = sorted(set(expected) - ids)
        unexpected = sorted(ids - set(expected))
    if set(bindings) - ids:
        raise ValueError("binding refers to an unknown project quantity")
    bound = []
    for q in quantities:
        key = bindings.get(canonical_quantity_id(q))
        if q.rate_key is not None:
            raise ValueError("replay requires unpriced original canonical rows")
        if key is not None:
            if not key.startswith("TEST-ONLY:"):
                raise ValueError("only isolated test catalogue rates permitted")
            q = bind_derived_quantity_rate_key(q, rate_key=key,
                    evidence_ids=("TEST-ONLY:explicit-project-binding",))
        bound.append(q)
    result = price_canonical_quantities(bound, rates)
    return {"input_rows": len(quantities), "priced_rows": len(result.lines),
            "missing_expected_ids": missing, "unexpected_ids": unexpected,
            "coverage_complete": missing == [] and unexpected == [],
            "replay_complete": bool(result.complete and missing == [] and unexpected == []),
            "unpriced_rows": len(result.unpriced), "result": asdict(result),
            "test_only": True, "commercial_projection_allowed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_json", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    payload = json.loads(args.project_json.read_text(encoding="utf-8"))
    fixture = runpy.run_path(str(Path(__file__).resolve().parents[1] /
                                  "tests/fixtures/synthetic_material_catalogue.py"))
    report = replay_project(payload["rows"], payload["bindings"], fixture["synthetic_trade_rates"](),
                            expected_quantity_ids=payload.get("expected_quantity_ids"))
    args.output.write_text(json.dumps(report, indent=2, default=str, allow_nan=False), encoding="utf-8")
    print(f"Priced {report['priced_rows']} of {report['input_rows']} rows; unpriced {report['unpriced_rows']}")
    return 0 if report["replay_complete"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
