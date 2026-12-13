"""CI speed changes retain exact-head checks, full suites and source integrity."""
from pathlib import Path
import re
import yaml
from scripts.ci_pytest_shard import partition, _FILE_TIME_FLOORS_MS

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"


def test_speed_preflight_dedup_keeps_both_python_versions_and_full_shards():
    source = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    shard = source.split("  shard:\n", 1)[1].split("  test:\n", 1)[0]
    assert "python-version: ['3.13', '3.14']" in shard
    assert "index: [0, 1, 2, 3]" in shard
    assert "Fast-fail workflow and source integrity contract assertions\n        if: matrix.index == 0" in shard
    assert "python -m pytest -p scripts.ci_pytest_shard -q -rs --durations=20 tests/" in shard
    assert "check_private_original_source_additions.py" in shard
    assert "check_v2_truth_separation.py" in shard
    assert 'run: test "$SHARD_RESULT" = success' in source


def test_specialist_cache_and_pr_only_cancellation():
    for name in ("test-gpt3-120-score-delta.yml", "test-gpt3-original-scope-v1-consumer.yml",
                 "test-gpt2-source-room-identity-eight.yml", "test-gpt2-original-raster-line-canonical-room.yml"):
        raw = (WORKFLOWS / name).read_text(encoding="utf-8")
        workflow = yaml.safe_load(raw)
        assert "github.run_id" in workflow["concurrency"]["group"]
        assert workflow["concurrency"]["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"
        for job in workflow["jobs"].values():
            for step in job["steps"]:
                if step.get("uses") == "actions/setup-python@v5":
                    assert step["with"]["cache"] == "pip"
                    assert set(step["with"]["cache-dependency-path"].split()) == {"requirements.txt", "requirements-ci-v1228.txt"}
        assert "check_full_plan_v2_integrity.py" in raw
        assert "check_provider_gold_isolation.py" in raw


def test_installer_cache_never_substitutes_packaging_or_integrity_checks():
    raw = (WORKFLOWS / "vr-desktop-windows.yml").read_text(encoding="utf-8")
    workflow = yaml.safe_load(raw)
    triggers = workflow.get("on", workflow.get(True))
    assert triggers["pull_request"]["paths"]
    assert "pb_*.py" not in triggers["pull_request"]["paths"]
    assert "workflow_dispatch" in triggers
    steps = workflow["jobs"]["windows-installer"]["steps"]
    cache = next(s for s in steps if s.get("uses") == "actions/cache@v4")
    assert cache["with"]["path"] == "~/.nuget/packages"
    assert "hashFiles(" in cache["with"]["key"]
    assert "Build-Desktop.ps1" in raw and "Verify-ReleaseSignature.ps1" in raw
    assert "release_integrity.py verify" in raw and "release_receipt.py" in raw


def test_recent_timing_floors_do_not_change_collection():
    assert _FILE_TIME_FLOORS_MS["tests/test_live_ceiling_feature_source_review.py"] >= 58740
    files = list(_FILE_TIME_FLOORS_MS)
    ids = [f"{name}::test_example" for name in files]
    parts = partition(ids, 4)
    assert sorted(x for part in parts for x in part) == sorted(ids)
    assert parts == partition(ids[::-1], 4)
