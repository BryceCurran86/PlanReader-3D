import hashlib
import json
import os
import shutil

import pytest

from tests.test_customer_output_verification import sealed_and_rows, SHA
from tools import audit_owner_retention_receipts as audit


@pytest.fixture
def setup(tmp_path, monkeypatch):
    project = 'project-7'
    source = tmp_path / 'original.pdf'
    source.write_bytes(b'fixture original')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    # The fixture's signed source digest is supplied by the fixture issuer;
    # substitute only the source-file authentication boundary in this test.
    actual_stable = audit._stable_original_digest
    def stable(path):
        value, identity = actual_stable(path)
        return (SHA if path == source and value == digest else value, identity)
    monkeypatch.setattr(audit, '_stable_original_digest', stable)
    monkeypatch.setattr(audit, 'original_roster', lambda p, root: [{'path': source, 'sha256': SHA}])
    sealed, rows = sealed_and_rows()
    for name in ('sealed', 'customer'):
        (tmp_path / name).mkdir()
    seal = tmp_path / 'sealed' / f'{project}.json'
    customer = tmp_path / 'customer' / f'{project}.customer_rows.json'
    seal.write_text(sealed.to_json())
    customer.write_text(json.dumps(rows))
    baseline = {project: {'rows': len(rows), 'sealed_sha256': hashlib.sha256(seal.read_bytes()).hexdigest(),
                          'customer_sha256': hashlib.sha256(customer.read_bytes()).hexdigest()}}
    return baseline, tmp_path, source, customer, rows


def test_full_digest_and_prefix_distinct(setup):
    baseline, root, _, _, _ = setup
    report = audit.audit_receipts(baseline, root, root)
    assert report['full_hash_retention_verified']
    assert report['verified_rows'] == 2
    assert not report['fresh_replay_verified'] and not report['benchmark_score_granted']
    baseline['project-7']['customer_sha256'] = baseline['project-7']['customer_sha256'][:16]
    report = audit.audit_receipts(baseline, root, root)
    assert report['projects'][0]['status'] == 'PREFIX_MATCH_ONLY'
    assert not report['full_hash_retention_verified']


@pytest.mark.parametrize('mutation', ['count', 'bytes', 'missing', 'duplicate', 'source'])
def test_audit_fails_closed(setup, mutation):
    baseline, root, source, customer, rows = setup
    if mutation == 'count':
        baseline['project-7']['rows'] += 1
    elif mutation == 'bytes':
        customer.write_text(json.dumps(rows, indent=2))
    elif mutation == 'missing':
        customer.unlink()
    elif mutation == 'duplicate':
        customer.write_text(json.dumps(rows + rows))
    else:
        source.write_bytes(b'changed')
    report = audit.audit_receipts(baseline, root, root)
    assert not report['full_hash_retention_verified']
    assert report['projects'][0]['status'] in ('UNVERIFIED', 'MISMATCH')


def test_compare_verified_retention_exact_and_subset():
    sealed, rows = sealed_and_rows()
    result = audit.compare_verified_customer_retention(sealed, rows, sealed, rows,
                                                      expected_count=2)
    assert result["exact_protected_rows_retained"]
    assert result["retained_rows"] == 2
    assert not result["live_app_verified"]
    subset = audit.compare_verified_customer_retention(sealed, rows, sealed, rows,
        protected_ids=["qty-1"], expected_count=1)
    assert subset["retained_ids"] == ["qty-1"]


@pytest.mark.parametrize("ids,count", [(["missing"],1),(["qty-1","qty-1"],2),
                                      ([],0),("qty-1",1),(["qty-1"],2)])
def test_compare_verified_retention_refuses_unbound_targets(ids,count):
    sealed, rows = sealed_and_rows()
    with pytest.raises(ValueError):
        audit.compare_verified_customer_retention(sealed, rows, sealed, rows,
            protected_ids=ids, expected_count=count)


def test_compare_verified_retention_same_count_is_not_retention():
    from tests.test_customer_output_verification import quantity, trace, authority
    from pb_source_closed_run_export import seal_source_closed_run
    from pb_quantity_takeoff_adapter import quantities_to_takeoff_output_rows
    baseline, old_rows = sealed_and_rows()
    quantities = (quantity("qty-1", "floor-1", value=12.6),
                  quantity("qty-new", "floor-new", value=13))
    traces = {q.quantity_id:trace(q) for q in quantities}
    candidate = seal_source_closed_run(quantities, project_id="project-7",
                                       traces_by_quantity_id=traces)
    rows = quantities_to_takeoff_output_rows(quantities, traces_by_quantity_id=traces,
        authorities_by_quantity_id={q.quantity_id:authority() for q in quantities})
    report = audit.compare_verified_customer_retention(baseline, old_rows, candidate, rows)
    assert report["retained_rows"] == 0
    assert report["changed_ids"] == ["qty-1"]
    assert report["missing_ids"] == ["qty-2"]
    assert report["new_ids"] == ["qty-new"]
    assert not report["exact_protected_rows_retained"]


def test_protected_roster_exact_and_missing_candidate(setup):
    _, root, _, _, _ = setup
    candidate = root / "candidate"
    for name in ("sealed", "customer"):
        shutil.copytree(root / name, candidate / name)
    manifest = {"project-7": ["qty-1", "qty-2"]}
    result = audit.compare_protected_roster(root, candidate, root, manifest, expected_count=2)
    assert result["retained_rows"] == 2
    assert result["exact_protected_rows_retained"]
    assert not result["live_app_verified"]
    (candidate / "sealed" / "project-7.json").unlink()
    result = audit.compare_protected_roster(root, candidate, root, manifest, expected_count=2)
    assert result["retained_rows"] == 0
    assert not result["exact_protected_rows_retained"]


def test_protected_roster_refuses_same_directory(setup):
    _, root, _, _, _ = setup
    with pytest.raises(ValueError, match="directories must differ"):
        audit.compare_protected_roster(root, root / ".", root,
            {"project-7": ["qty-1", "qty-2"]}, expected_count=2)


@pytest.mark.parametrize("hardlinked_role", ["sealed", "customer"])
def test_protected_roster_refuses_reused_hardlinked_receipt(setup, hardlinked_role):
    _, root, _, _, _ = setup
    candidate = root / "candidate"
    for name in ("sealed", "customer"):
        (candidate / name).mkdir(parents=True, exist_ok=True)
        original = next((root / name).iterdir())
        target = candidate / name / original.name
        if name == hardlinked_role:
            try:
                os.link(original, target)
            except OSError as exc:
                pytest.skip(f"hardlinks unavailable: {exc}")
        else:
            shutil.copyfile(original, target)
    result = audit.compare_protected_roster(root, candidate, root,
        {"project-7": ["qty-1", "qty-2"]}, expected_count=2)
    assert not result["exact_protected_rows_retained"]
    assert result["retained_rows"] == 0


@pytest.mark.parametrize("manifest,count", [({"project-7": ["qty-1"]}, 2),
    ({"project-7": ["qty-1", "qty-1"]}, 2), ({"../foreign": ["qty-1"]}, 1)])
def test_protected_roster_rejects_invalid_scope(setup, manifest, count):
    _, root, _, _, _ = setup
    with pytest.raises(ValueError):
        audit.compare_protected_roster(root, root / "candidate", root, manifest, expected_count=count)

@pytest.mark.parametrize("mode", ["empty", "duplicate"])
def test_both_audits_refuse_incomplete_or_duplicate_source_roster(setup, monkeypatch, mode):
    baseline, root, source, _, _ = setup
    row = {"path": source, "sha256": SHA}
    monkeypatch.setattr(audit, "original_roster",
                        lambda *_: [] if mode == "empty" else [row, row])
    assert not audit.audit_receipts(baseline, root, root)["full_hash_retention_verified"]
    result = audit.compare_protected_roster(root, root / "candidate", root,
        {"project-7": ["qty-1", "qty-2"]}, expected_count=2)
    assert not result["exact_protected_rows_retained"]


def test_repeated_receipt_read_cannot_overwrite_initial_identity(setup, monkeypatch):
    _, root, _, customer, _ = setup
    candidate = root / "candidate"
    for name in ("sealed", "customer"):
        shutil.copytree(root / name, candidate / name)
    stable = audit._stable_original_digest
    reads = 0
    def changed(path):
        nonlocal reads
        digest, identity = stable(path)
        if path == customer:
            reads += 1
            if reads >= 2:
                # Same bytes on a replacement inode; the first identity is lost.
                identity = (*identity, 1)
        return digest, identity
    monkeypatch.setattr(audit, "_stable_original_digest", changed)
    result = audit.compare_protected_roster(root, candidate, root,
        {"project-7": ["qty-1", "qty-2"]}, expected_count=2)
    assert reads >= 2
    assert not result["exact_protected_rows_retained"]
    assert result["retained_rows"] == 0


def test_same_values_with_foreign_revision_are_not_retained():
    from dataclasses import replace
    from tests.test_customer_output_verification import quantity, trace, authority
    from pb_source_closed_run_export import seal_source_closed_run
    from pb_quantity_takeoff_adapter import quantities_to_takeoff_output_rows
    q = quantity("qty-1", "floor-1")
    q = replace(q, metadata={**q.metadata, "revision_id": "rev-other"})
    old, old_rows = sealed_and_rows()
    traces = {q.quantity_id: replace(trace(q), revision_id="rev-other",
                                     current_revision_id="rev-other")}
    new = seal_source_closed_run((q,), project_id="project-7", traces_by_quantity_id=traces)
    rows = quantities_to_takeoff_output_rows((q,), traces_by_quantity_id=traces,
        authorities_by_quantity_id={q.quantity_id: authority()})
    with pytest.raises(ValueError, match="retention source universe mismatch"):
        audit.compare_verified_customer_retention(old, old_rows, new, rows,
            protected_ids=["qty-1"], expected_count=1)
