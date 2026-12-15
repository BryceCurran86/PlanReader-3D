"""Source-free tests for the read-only wiring inventory, not acceptance."""
from pathlib import Path
import subprocess

import pytest

from tools.mass_validation_wiring_audit import (
    Route, audit_exact_checkout, audit_tree, inspect_route,
)


def _route(flag=None):
    return Route("H56", "synthetic caller", "entry.py", "entry", "producer", flag)


def _write(tmp_path, source):
    (tmp_path / "entry.py").write_text(source, encoding="utf-8")


@pytest.mark.parametrize("source", [
    "def entry():\n    producer(enabled=True)\n",
    "def entry():\n    options: dict = {'enabled': True}\n    producer(**options)\n",
])
def test_static_activation_is_not_runtime_acceptance(tmp_path, source):
    _write(tmp_path, source)
    row = inspect_route(tmp_path, _route("enabled"))
    assert row["static"] == "STATIC_PRESENT"
    assert row["call_lines"]
    assert len(row["file_sha256"]) == 64
    for stage in ("runtime", "tested", "source_verified", "live_verified"):
        assert row[stage] == "UNVERIFIED"


@pytest.mark.parametrize("source", [
    "def entry():\n    producer(enabled=False)\n",
    "def entry():\n    producer(enabled=1)\n",
    "def entry():\n    producer(enabled=True)\n    producer(enabled=False)\n",
    "def entry():\n    def hidden():\n        producer(enabled=True)\n",
    "def other():\n    producer(enabled=True)\n",
    "def entry():\n    options = {'enabled': True}\n    options = {}\n    producer(**options)\n",
])
def test_missing_or_ambiguous_activation_is_not_green(tmp_path, source):
    _write(tmp_path, source)
    assert inspect_route(tmp_path, _route("enabled"))["static"] == "MISSING"


def test_inventory_never_grants_authority(tmp_path):
    _write(tmp_path, "def entry():\n    producer()\n")
    report = audit_tree(tmp_path, (_route(), _route("enabled")))
    assert (report["static_present"], report["static_missing"]) == (1, 1)
    assert not report["benchmark_score_granted"]
    assert not report["commercial_promotion_granted"]
    assert not report["runtime_verified"]
    assert not report["live_verified"]


def _git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()


def test_exact_head_requires_clean_git_tree(tmp_path):
    _git(tmp_path, "init", "-q")
    _write(tmp_path, "def entry():\n    pass\n")
    _git(tmp_path, "add", "entry.py")
    _git(tmp_path, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
         "commit", "-qm", "fixture")
    head = _git(tmp_path, "rev-parse", "HEAD")
    assert audit_exact_checkout(tmp_path, head)["app_head"] == head
    with pytest.raises(ValueError, match="pinned head"):
        audit_exact_checkout(tmp_path, "0" * 40)
    _write(tmp_path, "def entry():\n    producer()\n")
    with pytest.raises(ValueError, match="dirty"):
        audit_exact_checkout(tmp_path, head)


def test_static_audit_does_not_read_outside_checkout(tmp_path):
    route = Route("H56", "invalid path", "../entry.py", "entry", "producer")
    row = inspect_route(tmp_path, route)
    assert row["static"] == "MISSING"
    assert row["reason"] == "ValueError"
