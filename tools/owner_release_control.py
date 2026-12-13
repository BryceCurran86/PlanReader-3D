"""Local owner release coordination. Private receipts never leave this machine.

The OS lock is shared by all worktrees for this user, and is released by the
kernel even after a crashed process. It is not a GitHub branch protection rule.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess

REPO = Path(__file__).resolve().parents[1]
PROJECTS = ("lot16", "maryborough")


def state_root():
    return Path.home() / ".planreader-release"


def _now():
    return datetime.now(timezone.utc).isoformat()


def _head(head):
    if not isinstance(head, str) or not re.fullmatch(r"[0-9a-f]{40}", head):
        raise ValueError("release requires a full lowercase Git SHA")
    return head


def digest(path):
    with Path(path).open("rb") as stream:
        h = sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
        return h.hexdigest()


def _git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args],
                                   text=True, timeout=30).strip()


def checkout_identity(repo=REPO):
    head = _head(_git(repo, "rev-parse", "HEAD"))
    if _git(repo, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("release checkout must be clean")
    return head


@contextmanager
def release_lock(root=None):
    root = Path(root) if root is not None else state_root()
    root.mkdir(parents=True, exist_ok=True)
    # Never delete a lock file: a second inode would defeat serialization.
    with (root / "original-source.lock").open("a+b") as stream:
        if stream.seek(0, 2) == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise ValueError("another original-source replay or release operation is active") from exc
        else:
            import fcntl
            try:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError("another original-source replay or release operation is active") from exc
        try:
            yield root
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _read(root):
    path = root / "active.json"
    if not path.is_file():
        return None
    state = json.loads(path.read_text(encoding="utf-8"))
    if state.get("schema") != 1 or not isinstance(state.get("retention"), dict):
        raise ValueError("invalid release state")
    _head(state.get("head"))
    return state


def _write(root, state):
    path = root / "active.json"
    temporary = root / "active.tmp"
    temporary.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def freeze(root, head):
    head = _head(head)
    current = _read(root)
    if current is not None:
        if current["head"] != head:
            raise ValueError("another release head is frozen; queue work or explicitly retire it")
        return current
    state = {"schema": 1, "head": head, "frozen_at": _now(), "retention": {}}
    _write(root, state)
    return state


def require_frozen(root, head):
    state = _read(root)
    if state is None or state["head"] != _head(head):
        raise ValueError("original-source replay requires the frozen release head")
    return state


def retire(root, head, reason):
    state = require_frozen(root, head)
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("release retirement requires a concrete reason")
    state.update(retired_at=_now(), retirement_reason=reason.strip())
    # Preserve evidence and history even for aborted candidates.
    target = root / ("retired-" + head + "-" + str(os.stat(root / "active.json").st_mtime_ns) + ".json")
    if target.exists():
        raise ValueError("retired release receipt already exists")
    target.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
    (root / "active.json").unlink()


def receipt_identity(project, source_sha, archived, environment):
    from tools.run_gptmax_original_retention_check import SIGNED_FILES
    if project not in PROJECTS or not re.fullmatch(r"[0-9a-f]{64}", source_sha):
        raise ValueError("invalid original source identity")
    return {"project": project, "source_sha256": source_sha,
            "archives": {name: digest(Path(archived) / name) for name in SIGNED_FILES},
            "environment": environment}


def verify_record(record, *, head, identity):
    """Recheck actual saved output against immutable archived signed customer rows."""
    from tools.run_gptmax_original_retention_check import (
        SIGNED_FILES, compare_retained_source_files, compare_signed_customer_files,
    )
    if record.get("identity") != identity:
        raise ValueError("saved retention uses a different source, archive or environment")
    output, archived, pdf = (Path(record[k]) for k in ("output", "archived", "pdf"))
    receipt_path = output / "retention_receipt.json"
    if digest(receipt_path) != record["receipt_sha256"]:
        raise ValueError("retention receipt changed")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    if (receipt.get("producer_head_sha") != head
            or receipt.get("source_sha256") != identity["source_sha256"]
            or receipt.get("project") != identity["project"]
            or receipt.get("environment") != identity["environment"]
            or receipt.get("producer_returncode") != 0
            or any(receipt.get(k) is not True for k in (
                "source_replay_completed", "source_bytes_unchanged", "producer_head_unchanged",
                "archived_source_receipts_unchanged", "retention_verified"))
            or digest(pdf) != identity["source_sha256"]
            or {n: digest(archived / n) for n in SIGNED_FILES} != identity["archives"]):
        raise ValueError("retention receipt is stale or incomplete")
    files = compare_retained_source_files(output / "production", archived)
    if files != receipt.get("files") or not all(row["byte_identical"] for row in files):
        raise ValueError("retention output bytes changed")
    comparison = compare_signed_customer_files(output / "production", archived, identity["source_sha256"])
    if comparison.get("exact_protected_rows_retained") is not True:
        raise ValueError("protected customer retention failed")
    return receipt


def run_managed_retention(root, *, project, pdf, expected_source_sha256, archived, output, expected_head):
    from tools.run_gptmax_original_retention_check import _environment, run_retention_check
    state = require_frozen(root, expected_head)
    if checkout_identity() != expected_head or digest(pdf) != expected_source_sha256:
        raise ValueError("retention source or checkout mismatch")
    identity = receipt_identity(project, expected_source_sha256, archived, _environment(project))
    old = state["retention"].get(project)
    if old is not None:
        # Never silently repeat a successful replay, even with a new output path.
        result = verify_record(old, head=expected_head, identity=identity)
        print("Reusing verified exact-head original retention: " + old["output"])
        return result
    result = run_retention_check(project=project, pdf=pdf,
        expected_source_sha256=expected_source_sha256, archived=archived,
        output=output, expected_head=expected_head)
    if result.get("retention_verified") is True:
        record = {"identity": identity, "output": str(Path(output).resolve()),
                  "archived": str(Path(archived).resolve()), "pdf": str(Path(pdf).resolve()),
                  "receipt_sha256": digest(Path(output) / "retention_receipt.json")}
        verify_record(record, head=expected_head, identity=identity)
        state["retention"][project] = record
        _write(root, state)
    return result


def report(root, head):
    state = require_frozen(root, head)
    results = {}
    for project in PROJECTS:
        record = state["retention"].get(project)
        if record is None:
            results[project] = "MISSING"
            continue
        try:
            verify_record(record, head=head, identity=record["identity"])
        except (OSError, ValueError, TypeError, KeyError, RuntimeError):
            results[project] = "REJECTED"
        else:
            results[project] = "VERIFIED"
    return {"head": head, "signed_original_retention": results,
            "signed_retention_gate": all(v == "VERIFIED" for v in results.values()),
            "release_ready": False, "live_verified": False,
            "remaining_external_gates": ["required CI", "app/source acceptance", "actual deployment identity and functional verification"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "status", "check-retention", "retire"))
    parser.add_argument("--head", required=True)
    parser.add_argument("--reason")
    args = parser.parse_args()
    try:
        with release_lock() as root:
            if args.action == "freeze":
                if checkout_identity() != args.head:
                    raise ValueError("freeze must use the clean exact candidate checkout")
                subprocess.check_call(["git", "-C", str(REPO), "merge-base", "--is-ancestor", "origin/main", args.head])
                freeze(root, args.head)
                print("Frozen " + args.head)
            elif args.action == "retire":
                retire(root, args.head, args.reason)
                print("Retired (not a release approval) " + args.head)
            else:
                result = report(root, args.head)
                print(json.dumps(result, sort_keys=True))
                if args.action == "check-retention" and not result["signed_retention_gate"]:
                    return 2
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(2, "Release control: " + str(exc) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
