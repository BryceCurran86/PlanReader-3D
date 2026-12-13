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


def test_duplicate_full_pilot_is_manual_only():
    pilot = yaml.safe_load((WORKFLOWS / "ci-shard-pilot.yml").read_text(encoding="utf-8"))
    triggers = pilot.get("on", pilot.get(True))
    assert set(triggers) == {"workflow_dispatch"}
    assert set(pilot["jobs"]) == {"shard", "verify"}


def test_parallel_application_checks_gate_required_receipts_on_both_versions():
    ci = yaml.safe_load((WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))
    shard, final = ci["jobs"]["shard"], ci["jobs"]["test"]
    step = next(s for s in shard["steps"] if s.get("name") == "Parallel application route and smoke checks")
    assert step["if"] == "matrix.index == 3"
    assert "tests/test_canonical_trace_route_guard.py tests/test_verified_private_sources.py" in step["run"]
    assert "python tests/ci_smoke.py" in step["run"]
    assert shard["strategy"]["matrix"]["python-version"] == ["3.13", "3.14"]
    assert final["needs"] == "shard"
    assert "always()" in final["if"]
    steps = {s.get("name"): s for s in final["steps"] if s.get("name")}
    assert steps["Require every automatic shard to succeed"]["run"] == 'test "$SHARD_RESULT" = success'
    assert steps["Install dependencies"]["if"] == "github.event_name == 'workflow_dispatch'"
    assert steps["Install receipt and lint tools only"]["if"] == "github.event_name != 'workflow_dispatch'"
    assert steps["Smoke test (envelope, quotes, copy, reconcile, publish)"]["if"] == "github.event_name == 'workflow_dispatch'"
    assert "Verify every collected test executed exactly once across four shards" in steps


def test_timing_telemetry_aggregates_only_public_test_file_names():
    from collections import defaultdict
    from scripts.ci_pytest_shard import collect_file_timing
    durations = defaultdict(float)
    collect_file_timing(durations, "tests/test_example.py::test_case[private-param]", 0.125)
    collect_file_timing(durations, "tests/test_example.py::test_other", 0.250)
    collect_file_timing(durations, "tests/../private.py::test_case", 8.0)
    collect_file_timing(durations, "C:/private.py::test_case", 8.0)
    collect_file_timing(durations, "tests/test_example.py::test_bad", float("nan"))
    assert dict(durations) == {"tests/test_example.py": 375.0}


def test_full_public_timing_snapshot_used_without_changing_test_membership():
    from scripts.ci_pytest_shard import _observed_file_timings
    timings = _observed_file_timings()
    assert len(timings) >= 2500
    assert timings["tests/test_live_ceiling_feature_source_review.py"] >= 58740
    ids = [f"{path}::test_case_{i}" for path in timings for i in range(3)]
    ids += ["tests/test_brand_new_file.py::test_new"]
    parts = partition(ids, 4)
    assert sorted(n for part in parts for n in part) == sorted(ids)
    assert parts == partition(ids[::-1], 4)
    owners = {}
    for index, part in enumerate(parts):
        for nodeid in part:
            assert owners.setdefault(nodeid.split("::")[0], index) == index
    loads = [sum(timings.get(path, 25) for path, owner in owners.items() if owner == i)
             for i in range(4)]
    assert max(loads) <= min(loads) * 1.10
