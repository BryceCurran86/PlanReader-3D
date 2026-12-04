import hashlib
import json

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
