from pathlib import Path
from hashlib import sha256
import json
import os
import subprocess
import sys

import pytest

from tools import owner_release_control as control

A = "a" * 40
B = "b" * 40


def test_freeze_cannot_replace_active_and_retirement_preserves_history(tmp_path):
    with control.release_lock(tmp_path) as root:
        first = control.freeze(root, A)
        assert control.freeze(root, A) == first
        with pytest.raises(ValueError, match="another release head"):
            control.freeze(root, B)
        with pytest.raises(ValueError, match="frozen release head"):
            control.require_frozen(root, B)
        with pytest.raises(ValueError, match="concrete reason"):
            control.retire(root, A, "")
        assert not control.report(root, A)["signed_retention_gate"]
        control.retire(root, A, "verified regression requires new candidate")
        assert len(list(root.glob("retired-*.json"))) == 1
        control.freeze(root, B)


def test_cross_process_lock_rejects_other_worktree_and_recovers(tmp_path):
    code = ("from pathlib import Path; from tools.owner_release_control import release_lock; "
            "ctx=release_lock(Path(__import__('sys').argv[1])); ctx.__enter__(); print('acquired')")
    args = [sys.executable, "-B", "-c", code, str(tmp_path)]
    with control.release_lock(tmp_path):
        child = subprocess.run(args, capture_output=True, text=True, timeout=15)
        assert child.returncode != 0
        assert "another original-source replay" in child.stderr
    child = subprocess.run(args, capture_output=True, text=True, timeout=15)
    assert child.returncode == 0 and "acquired" in child.stdout
    # Child exited without explicitly unlocking: kernel releases the lock.
    with control.release_lock(tmp_path):
        pass


def test_managed_retention_reuses_exact_verified_receipt_and_rejects_tampering(tmp_path, monkeypatch):
    from tools import run_gptmax_original_retention_check as audit
    root = tmp_path / "state"
    pdf = tmp_path / "source.pdf"
    pdf.write_bytes(b"synthetic test source")
    archive = tmp_path / "archive"
    archive.mkdir()
    for name in audit.SIGNED_FILES:
        (archive / name).write_text("{}")
    monkeypatch.setattr(control, "checkout_identity", lambda: A)
    monkeypatch.setattr(audit, "_environment", lambda project: {"test": True})
    monkeypatch.setattr(audit, "compare_signed_customer_files",
                        lambda *a: {"exact_protected_rows_retained": True})
    calls = []
    def fake_run(**kw):
        calls.append(kw)
        output = kw["output"]
        production = output / "production"
        production.mkdir(parents=True)
        for name in audit.SIGNED_FILES:
            (production / name).write_bytes((archive / name).read_bytes())
        receipt = {"producer_head_sha": A, "project": kw["project"],
                   "source_sha256": kw["expected_source_sha256"], "environment": {"test": True},
                   "producer_returncode": 0,
                   **dict.fromkeys(("source_replay_completed", "source_bytes_unchanged",
                       "producer_head_unchanged", "archived_source_receipts_unchanged",
                       "retention_verified"), True),
                   "files": audit.compare_retained_source_files(production, archive)}
        (output / "retention_receipt.json").write_text(json.dumps(receipt))
        return receipt
    monkeypatch.setattr(audit, "run_retention_check", fake_run)
    args = dict(project="lot16", pdf=pdf, expected_source_sha256=sha256(pdf.read_bytes()).hexdigest(),
                archived=archive, output=tmp_path / "first", expected_head=A)
    with control.release_lock(root):
        with pytest.raises(ValueError, match="frozen release head"):
            control.run_managed_retention(root, **args)
        control.freeze(root, A)
        result = control.run_managed_retention(root, **args)
        reused = control.run_managed_retention(root, **dict(args, output=tmp_path / "second"))
        assert result == reused and len(calls) == 1
        assert not (tmp_path / "second").exists()
        status = control.report(root, A)
        assert status["signed_original_retention"] == {"lot16": "VERIFIED", "maryborough": "MISSING"}
        assert not status["release_ready"] and not status["live_verified"]
        (args["output"] / "production" / audit.SIGNED_FILES[0]).write_text("tampered")
        assert control.report(root, A)["signed_original_retention"]["lot16"] == "REJECTED"
        with pytest.raises(ValueError, match="output bytes changed"):
            control.run_managed_retention(root, **args)
        assert len(calls) == 1


def test_live_smoke_gate_rejects_stale_or_failed_receipts():
    from pb_live_release_acceptance import CHECKS
    valid = {"schema": "planreader-live-smoke-v1", "head": A, "observed_head": A,
             "run_id": "1"*32, "passed": True, "checks": {k: {"passed": True} for k in CHECKS}}
    assert control.validate_live_smoke(valid, A) == valid
    for bad in (dict(valid, head=B), dict(valid, observed_head=B), dict(valid, passed=False),
                dict(valid, run_id=""), dict(valid, checks={}),
                dict(valid, checks=dict(valid["checks"], builder_pricing={"passed": False}))):
        with pytest.raises(ValueError, match="smoke"):
            control.validate_live_smoke(bad, A)


def test_live_gate_refuses_missing_original_retention(tmp_path):
    with control.release_lock(tmp_path):
        control.freeze(tmp_path, A)
        with pytest.raises(ValueError, match="retention gate"):
            control.verify_live(tmp_path, A, "http://localhost:8501/", 9337)


def test_publish_gate_requires_verified_exact_tree(tmp_path, monkeypatch):
    with control.release_lock(tmp_path):
        control.freeze(tmp_path, A)
        monkeypatch.setattr(control, "checkout_identity", lambda repo: A)
        monkeypatch.setattr(control, "remote_main", lambda: B)
        calls=[]
        monkeypatch.setattr(control.subprocess, "check_call", lambda cmd: calls.append(cmd))
        with pytest.raises(ValueError, match="retention gate"):
            control.publish_retention_status(tmp_path, A, tmp_path)
        assert len(calls)==1 and "merge-base" in calls[0]
        state=control.require_frozen(tmp_path, A)
        state["retention"]={p: {"identity": {}} for p in control.PROJECTS}
        control._write(tmp_path,state)
        monkeypatch.setattr(control, "report", lambda *a: {"signed_retention_gate": True})
        monkeypatch.setattr(control, "_git", lambda *a: "c"*40)
        monkeypatch.setattr(control, "verify_record", lambda *a,**k: {"producer_tree_sha": "d"*40})
        with pytest.raises(ValueError, match="candidate tree"):
            control.publish_retention_status(tmp_path, A, tmp_path)
        assert not any(cmd[0]=="gh" for cmd in calls)
        monkeypatch.setattr(control, "verify_record", lambda *a,**k: {"producer_tree_sha": "c"*40})
        assert control.publish_retention_status(tmp_path, A, tmp_path)["published"]
        assert calls[-1][0]=="gh" and any(A in part for part in calls[-1])


def test_live_gate_requires_current_merged_tree_and_fresh_result(tmp_path, monkeypatch):
    from pb_live_release_acceptance import CHECKS
    with control.release_lock(tmp_path):
        control.freeze(tmp_path, A)
        monkeypatch.setattr(control, "report", lambda *a: {"signed_retention_gate": True})
        monkeypatch.setattr(control, "remote_main", lambda: B)
        monkeypatch.setattr(control, "_git", lambda repo, *args: "c"*40 if A in args[-1] else "d"*40)
        with pytest.raises(ValueError, match="tree differs"):
            control.verify_live(tmp_path, A, "http://127.0.0.1:8501/", 9337)
        monkeypatch.setattr(control, "_git", lambda *a: "c"*40)
        payload={"schema":"planreader-live-smoke-v1","head":B,"observed_head":B,"run_id":"2"*32,
                 "passed":True,"checks":{k:{"passed":True} for k in CHECKS}}
        monkeypatch.setattr(control.subprocess,"check_output",lambda *a,**k:json.dumps(payload))
        assert control.verify_live(tmp_path,A,"http://127.0.0.1:8501/",9337)["live_smoke_verified"]
        assert control.require_frozen(tmp_path,A)["live_smoke"]["main_head"]==B
