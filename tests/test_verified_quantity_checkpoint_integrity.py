"""Independent owner-checkpoint acceptance tests; no private PDF required."""
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path

import pytest

import pb_owner_verified_quantity_checkpoint as checkpoint
from pb_owner_native_page_checkpoint import native_page_checkpoint_scope
from pb_source_closed_run_export import sealed_source_closed_run_from_dict

pytestmark = pytest.mark.skipif(os.name != "posix", reason="owner-private POSIX checkpoint")
ARCHIVE = (Path(__file__).resolve().parents[1] / "docs" / "engineering"
           / "lot16_original_signed_eight_row_20261015" / "production")


@pytest.fixture
def publication():
    run = sealed_source_closed_run_from_dict(json.loads((ARCHIVE / "source_sealed_run.json").read_text()))
    rows = json.loads((ARCHIVE / "verified_customer_rows.json").read_text())
    summary = dict(
        project_id=run.project_id, source_sha256=run.source_sha256s[0],
        workspace_id=rows[0]["workspace_id"], family_group="all",
        complete_project_handoff=True, full_project_customer_first_gate="PROJECT_VERIFIED",
        benchmark_score_granted=False, frozen_v2_reconciliation_complete=False,
        status="source_attempt_recorded_unsealed", family_run_files={}, family_run_ids={},
        combined_run_file=None, customer_rows_file=None, customer_rows_verified=False,
    )
    family_rows = dict.fromkeys(checkpoint._FAMILY_ROWS.values())
    kwargs = dict(summary=summary, family_runs=[("opening_area", run)],
                  combined=run, rows=rows, family_rows=family_rows)
    return checkpoint.quantity_checkpoint_scope(summary), kwargs


def _rewrite_authenticated(scope, mutate):
    target, key, context = checkpoint._address(scope)
    body = json.loads(target.read_bytes()[32:])
    mutate(body)
    encoded = json.dumps(body, allow_nan=False, separators=(",", ":")).encode()
    target.write_bytes(hmac.digest(key, context + encoded, "sha256") + encoded)


@pytest.mark.parametrize("field,value", [
    ("workspace_id", 999),
    ("source_sha256", "0" * 64),
    ("full_project_customer_first_gate", "ABSTAIN"),
    ("benchmark_score_granted", True),
    ("customer_rows_verified", True),
])
def test_authenticated_receipt_with_wrong_scope_or_gate_is_rejected(tmp_path, publication, field, value):
    scope, kwargs = publication
    with native_page_checkpoint_scope(tmp_path / "cache", "1" * 40):
        assert checkpoint.save_verified_quantity_checkpoint(scope, **kwargs)
        restored = checkpoint.load_verified_quantity_checkpoint(scope)
        assert restored["combined"].to_dict() == kwargs["combined"].to_dict()
        assert restored["verified_partial_customer_rows"] == kwargs["rows"]
        _rewrite_authenticated(scope, lambda body: body["summary"].__setitem__(field, value))
        assert checkpoint.load_verified_quantity_checkpoint(scope) is None


@pytest.mark.parametrize("mutation", ["missing_customer", "duplicate_family", "orphan_family_rows"])
def test_authenticated_payload_still_needs_complete_family_and_customer_bijection(tmp_path, publication, mutation):
    scope, kwargs = publication
    def modify(body):
        if mutation == "missing_customer":
            body["rows"].pop()
        elif mutation == "duplicate_family":
            body["families"].append(body["families"][0])
        else:
            body["family_rows"]["verified_ceiling_customer_rows"] = body["rows"]
    with native_page_checkpoint_scope(tmp_path / "cache", "1" * 40):
        assert checkpoint.save_verified_quantity_checkpoint(scope, **kwargs)
        _rewrite_authenticated(scope, modify)
        assert checkpoint.load_verified_quantity_checkpoint(scope) is None


def test_interruption_during_atomic_checkpoint_link_leaves_retryable_cache(tmp_path, publication, monkeypatch):
    scope, kwargs = publication
    cache = tmp_path / "cache"
    with native_page_checkpoint_scope(cache, "1" * 40):
        def interrupted(*args, **kw):
            raise KeyboardInterrupt("interrupted before atomic link")
        with monkeypatch.context() as patch:
            patch.setattr(os, "link", interrupted)
            with pytest.raises(KeyboardInterrupt):
                checkpoint.save_verified_quantity_checkpoint(scope, **kwargs)
        assert sorted(path.name for path in cache.iterdir()) == [".local-key"]
        assert checkpoint.load_verified_quantity_checkpoint(scope) is None
        assert checkpoint.save_verified_quantity_checkpoint(scope, **kwargs)
        restored = checkpoint.load_verified_quantity_checkpoint(scope)
        assert restored["combined"].to_dict() == kwargs["combined"].to_dict()
        assert restored["verified_partial_customer_rows"] == kwargs["rows"]
