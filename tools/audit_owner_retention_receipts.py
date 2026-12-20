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


def _record_stable_digest(path, hashes):
    """Never overwrite the first observed file identity on repeated reads."""
    path = Path(path)
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError("symbolic source or receipt path")
    observed = _stable_original_digest(path)
    if path in hashes and hashes[path] != observed:
        raise ValueError("source or receipt changed during audit")
    hashes[path] = observed
    return observed


def _authenticated_roster_hashes(roster):
    if not roster:
        raise ValueError("empty original source roster")
    hashes = {}
    for row in roster:
        path = Path(row["path"])
        if path in hashes:
            raise ValueError("duplicate original source path")
        if _record_stable_digest(path, hashes)[0] != row["sha256"]:
            raise ValueError("original source digest mismatch")
    return hashes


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
            originals = _authenticated_roster_hashes(roster)
            seal = run_dir / 'sealed' / f'{project}.json'
            customer = run_dir / 'customer' / f'{project}.customer_rows.json'
            if any(p.is_symlink() for f in (seal, customer) for p in (f, *f.parents)):
                raise ValueError('symbolic receipt path')
            before = {}
            for path in (seal, customer):
                if path in originals:
                    raise ValueError("receipt overlaps original source")
                _record_stable_digest(path, before)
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
    # Detect additive candidate rows claiming the same (family, canonical_entity_id)
    # as any protected baseline row (double-counting / entity shadowing).
    protected_entity_keys = {
        (old_quantities[key].family, entity_id)
        for key in ids
        for entity_id in old_quantities[key].trace_canonical_entity_ids
    }
    new_only_ids = sorted(set(new) - set(old))
    competing_entity_ids = sorted(
        key
        for key in new_only_ids
        if any(
            (new_quantities[key].family, entity_id) in protected_entity_keys
            for entity_id in new_quantities[key].trace_canonical_entity_ids
        )
    )
    protected_by_family: dict[str, dict[str, int]] = {}
    for key in sorted(ids):
        fam = old_quantities[key].family
        bucket = protected_by_family.setdefault(
            fam, {"expected": 0, "retained": 0, "missing": 0, "changed": 0}
        )
        bucket["expected"] += 1
        if key in retained:
            bucket["retained"] += 1
        elif key in missing:
            bucket["missing"] += 1
        else:
            bucket["changed"] += 1
    return {"expected_rows": len(ids), "retained_rows": len(retained),
            "retained_ids": sorted(retained), "missing_ids": sorted(missing),
            "changed_ids": sorted(changed), "new_ids": new_only_ids,
            "competing_entity_ids": competing_entity_ids,
            "protected_by_family": protected_by_family,
            "exact_protected_rows_retained": (
                not missing and not changed and not competing_entity_ids
            ),
            "fresh_replay_verified": False, "live_app_verified": False,
            "benchmark_score_granted": False, "commercial_promotion_granted": False}


def compare_protected_roster(baseline_dir, candidate_dir, source_dir, manifest, *, expected_count):
    """Audit exact historical subsets across projects against original source rosters.

    Manifest IDs are validation inputs only, never producer selectors. Missing
    projects fail closed; additive candidate quantities cannot replace old rows.
    """
    if type(expected_count) is not int or expected_count < 1 or type(manifest) is not dict or not manifest:
        raise ValueError("nonempty protected roster and positive expected count required")
    if Path(baseline_dir).resolve() == Path(candidate_dir).resolve():
        raise ValueError("baseline and candidate retention directories must differ")
    total = 0
    for project, ids in manifest.items():
        if (type(project) is not str or not re.fullmatch(r"[A-Za-z0-9_-]+", project)
                or type(ids) is not list or not ids
                or any(type(qid) is not str or not qid or qid != qid.strip() for qid in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError("invalid protected project or quantity roster")
        total += len(ids)
    if total != expected_count:
        raise ValueError("protected roster count mismatch")
    reports = []
    for project, ids in sorted(manifest.items()):
        report = {"project_id": project, "expected_rows": len(ids), "retained_rows": 0,
                  "exact_protected_rows_retained": False}
        try:
            originals = original_roster(project, Path(source_dir))
            hashes = _authenticated_roster_hashes(originals)
            source_paths = frozenset(hashes)
            expected_shas = {r["sha256"] for r in originals}
            inputs = []
            # Stable device/inode identities from the authenticated read, not
            # path spelling or digest equality. The latter can legitimately
            # match when a new independent run retains exact rows.
            file_identities = {identity[:2] for _, identity in hashes.values()}
            for root in (Path(baseline_dir), Path(candidate_dir)):
                seal = root / "sealed" / f"{project}.json"
                rows = root / "customer" / f"{project}.customer_rows.json"
                for path in (seal, rows):
                    if path in source_paths:
                        raise ValueError("receipt overlaps original source")
                    _, identity = _record_stable_digest(path, hashes)
                    if identity[:2] in file_identities:
                        raise ValueError("baseline and candidate reuse the same receipt or original file")
                    file_identities.add(identity[:2])
                run = load_verified_sealed_run(seal)
                if run.project_id != project or set(run.source_sha256s) != expected_shas:
                    raise ValueError("protected project source universe mismatch")
                inputs.extend((run, _json_customer_rows(rows)))
            checked = compare_verified_customer_retention(*inputs, protected_ids=ids, expected_count=len(ids))
            if any(_stable_original_digest(p) != digest for p, digest in hashes.items()):
                raise ValueError("source or retention receipt changed during audit")
            report.update(checked)
        except (OSError, ValueError, TypeError, RuntimeError) as exc:
            report["failure_type"] = type(exc).__name__
        reports.append(report)
    return {"projects": reports, "expected_rows": expected_count,
            "retained_rows": sum(r["retained_rows"] for r in reports),
            "exact_protected_rows_retained": all(r["exact_protected_rows_retained"] for r in reports),
            "fresh_replay_verified": False, "live_app_verified": False,
            "benchmark_score_granted": False, "commercial_promotion_granted": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--source-dir', type=Path, required=True)
    parser.add_argument('--protected-roster', type=Path)
    parser.add_argument('--expected-count', type=int)
    args = parser.parse_args(argv)
    if args.protected_roster is not None:
        if args.expected_count is None:
            parser.error('--expected-count is required with --protected-roster')
        report = compare_protected_roster(args.baseline, args.run_dir, args.source_dir,
                                          _json_object(args.protected_roster),
                                          expected_count=args.expected_count)
        passed = report['exact_protected_rows_retained']
    else:
        if args.expected_count is not None:
            parser.error('--expected-count requires --protected-roster')
        report = audit_receipts(_json_object(args.baseline), args.run_dir, args.source_dir)
        passed = report['full_hash_retention_verified']
    print(json.dumps(report, sort_keys=True, indent=2))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
