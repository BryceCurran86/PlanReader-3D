"""Synthetic pressure: no allocation or competition with the owner replay."""
import subprocess
import pytest
from tools import four_job_windows_launcher as launcher
from tools.gpt3_owner_all_source_role_handoff import _safe_memory_diagnostics


@pytest.mark.parametrize("samples,expected", [
    ([(1024, 2048, 4096)] * 40 + [(1024, 2048, 1023)], "SYSTEM_MEMORY_GUARD"),
    ([(1024, 2048, 4096), (1024, 4096, 4096)], "MEMORY_LIMIT"),
    ([(0, 0, None)], "MEMORY_SAMPLING_UNAVAILABLE"),
])
def test_synthetic_pressure_records_samples_and_reaps(monkeypatch, tmp_path, samples, expected):
    class Worker:
        pid = 123
        stopped = False
        reaped = False

        def wait(self, timeout=None):
            if not self.stopped:
                raise subprocess.TimeoutExpired("worker", timeout)
            self.reaped = True
            return -9

        def poll(self):
            return -9 if self.stopped else None

        def kill(self):
            self.stopped = True

    worker = Worker()
    readings = iter(samples)
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda *a, **k: worker)
    monkeypatch.setattr(launcher, "sample_memory_kb", lambda pid: next(readings))
    monkeypatch.setattr(launcher, "kill_tree", lambda proc: (proc.kill(), proc.wait()))
    rc, status, usage = launcher.run_logged(
        ["worker"], tmp_path, tmp_path / "synthetic.log", poll_s=1,
        max_private_mb=3, min_free_commit_mb=1,
    )
    assert (rc, status) == (None, expected)
    assert worker.stopped and worker.reaped
    diag = usage["memory_diagnostics"]
    assert diag["sample_count"] == len(samples)
    assert len(diag["recent_samples"]) == min(32, len(samples))
    assert diag["first_sample"]["private_kb"] == samples[0][1]
    assert diag["recent_samples"][-1]["system_free_commit_kb"] == samples[-1][2]
    assert _safe_memory_diagnostics(diag) == diag


def test_diagnostic_publication_discards_untrusted_fields_and_bounds_history():
    value = {"sample_count": 80, "min_free_commit_mb": 3072,
             "first_sample": {"private_kb": True, "path": "private"},
             "recent_samples": [{"elapsed_ms": i, "source": "private"} for i in range(80)],
             "source": "private"}
    result = _safe_memory_diagnostics(value)
    assert len(result["recent_samples"]) == 32
    assert result["recent_samples"][0]["elapsed_ms"] == 48
    assert result["first_sample"]["private_kb"] is None
    assert "private" not in str(result).replace("private_kb", "").replace("max_private_mb", "")
    assert _safe_memory_diagnostics(None) is None
