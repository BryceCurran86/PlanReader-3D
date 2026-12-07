"""Read-only audit of externally supplied historical retention hash receipts.

A prefix match is diagnostic, never full exact retention. No source extraction,
score, quantity mutation, or claim of a fresh replay is made by this tool.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

from pb_combine_source_closed_runs import load_verified_sealed_run
from pb_customer_output_verification import verify_sealed_customer_output
from tools.gpt3_original_source_preflight import _stable_original_digest
from tools.gpt3_owner_all_source_role_handoff import original_roster
from tools.report_gpt3_four_project_evidence import _json_customer_rows, _json_object


def audit_receipts(baseline: dict, run_dir: Path, source_dir: Path) -> dict:
    if not isinstance(baseline, dict) or not baseline:
        raise ValueError('nonempty historical project receipt map required')
    reports = []
    for project, expected in sorted(baseline.items()):
        if (not re.fullmatch(r'[A-Za-z0-9_-]+', project)
                or type(expected) is not dict or set(expected) != {'rows', 'sealed_sha256', 'customer_sha256'}
                or type(expected['rows']) is not int or expected['rows'] < 1
                or any(type(expected[k]) is not str or not re.fullmatch(r'(?:[a-f0-9]{16}|[a-f0-9]{64})', expected[k])
                       for k in ('sealed_sha256', 'customer_sha256'))):
            raise ValueError('invalid historical project receipt')
        item = {'project_id': project, 'expected_rows': expected['rows'], 'verified_rows': 0,
                'status': 'UNVERIFIED'}
        try:
            roster = original_roster(project, source_dir)
            originals = {r['path']: _stable_original_digest(r['path']) for r in roster}
            if any(originals[r['path']][0] != r['sha256'] for r in roster):
                raise ValueError('original source changed after roster validation')
            seal = run_dir / 'sealed' / f'{project}.json'
            customer = run_dir / 'customer' / f'{project}.customer_rows.json'
            if any(p.is_symlink() for f in (seal, customer) for p in (f, *f.parents)):
                raise ValueError('symbolic receipt path')
            before = {p: _stable_original_digest(p) for p in (seal, customer)}
            signed = load_verified_sealed_run(seal)
            rows = _json_customer_rows(customer)
            if signed.project_id != project or set(signed.source_sha256s) != {r['sha256'] for r in roster}:
                raise ValueError('signed project/source universe mismatch')
            checked = verify_sealed_customer_output(signed, rows)
            ids = {q.quantity_id for q in signed.quantities if not q.abstained}
            if checked.customer_row_count != len(rows) or set(checked.verified_quantity_ids) != ids or len(rows) != len(ids):
                raise ValueError('customer bijection incomplete')
            if any(_stable_original_digest(p) != v for p, v in {**originals, **before}.items()):
                raise ValueError('source or receipt changed during audit')
            actual = {'sealed_sha256': before[seal][0], 'customer_sha256': before[customer][0]}
            matches = all(actual[k].startswith(expected[k]) for k in actual)
            full = all(len(expected[k]) == 64 for k in actual)
            item.update(verified_rows=len(rows), **actual, status=(
                'MISMATCH' if not matches or len(rows) != expected['rows'] else
                'FULL_HASH_MATCH' if full else 'PREFIX_MATCH_ONLY'))
        except (OSError, ValueError, TypeError, RuntimeError) as exc:
            item['failure_type'] = type(exc).__name__
        reports.append(item)
    return {'projects': reports, 'expected_rows': sum(x['expected_rows'] for x in reports),
            'verified_rows': sum(x['verified_rows'] for x in reports),
            'full_hash_retention_verified': all(x['status'] == 'FULL_HASH_MATCH' for x in reports),
            'fresh_replay_verified': False, 'benchmark_score_granted': False,
            'commercial_promotion_granted': False}


def compare_verified_customer_retention(baseline_run, baseline_rows,
                                        candidate_run, candidate_rows, *,
                                        protected_ids=None, expected_count=None):
    """Compare independently sealed rows, never restore rows from an archive.

    A subset can be requested by exact signed quantity IDs; new source-backed
    rows are reported separately, not counted as recovered historical rows.
    """
    old_check = verify_sealed_customer_output(baseline_run, baseline_rows)
    new_check = verify_sealed_customer_output(candidate_run, candidate_rows)
    if (baseline_run.project_id != candidate_run.project_id
            or set(baseline_run.source_sha256s) != set(candidate_run.source_sha256s)
            or set(baseline_run.revision_ids) != set(candidate_run.revision_ids)):
        raise ValueError("retention source universe mismatch")
    def index(run, rows, verified):
        indexed = {}
        for row in rows:
            key = row.get("quantity_id")
            if type(key) is not str or not key or key != key.strip() or key in indexed:
                raise ValueError("invalid retention customer identity")
            indexed[key] = json.dumps(row, sort_keys=True, separators=(",", ":"),
                                      ensure_ascii=False, allow_nan=False)
        quantities = {q.quantity_id: q for q in run.quantities if not q.abstained}
        if set(indexed) != set(verified.verified_quantity_ids) or set(indexed) != set(quantities):
            raise ValueError("retention customer identity mismatch")
        return indexed, quantities
    old, old_quantities = index(baseline_run, baseline_rows, old_check)
    new, new_quantities = index(candidate_run, candidate_rows, new_check)
    if protected_ids is None:
        ids = set(old)
    else:
        if (not isinstance(protected_ids, (tuple, list))
                or not protected_ids
                or any(type(key) is not str or key not in old for key in protected_ids)
                or len(set(protected_ids)) != len(protected_ids)):
            raise ValueError("protected IDs must be unique signed baseline customer identities")
        ids = set(protected_ids)
    if not ids:
        raise ValueError("nonempty historical customer baseline required")
    if expected_count is not None and (type(expected_count) is not int or expected_count != len(ids)):
        raise ValueError("historical protected count mismatch")
    missing = ids - set(new)
    changed = {key for key in ids & set(new)
               if old[key] != new[key] or old_quantities[key] != new_quantities[key]}
    retained = ids - missing - changed
    return {"expected_rows": len(ids), "retained_rows": len(retained),
            "retained_ids": sorted(retained), "missing_ids": sorted(missing),
            "changed_ids": sorted(changed), "new_ids": sorted(set(new) - set(old)),
            "exact_protected_rows_retained": not missing and not changed,
            "fresh_replay_verified": False, "live_app_verified": False,
            "benchmark_score_granted": False, "commercial_promotion_granted": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--source-dir', type=Path, required=True)
    args = parser.parse_args(argv)
    report = audit_receipts(_json_object(args.baseline), args.run_dir, args.source_dir)
    print(json.dumps(report, sort_keys=True, indent=2))
    return 0 if report['full_hash_retention_verified'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
