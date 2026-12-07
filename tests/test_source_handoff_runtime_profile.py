"""Runtime diagnostics must not alter production evidence or exceptions."""
import pytest

from tools import run_source_closed_project_handoff as handoff


@pytest.mark.parametrize("mode", (None, "stages", "cpu"))
def test_checkpoint_keeps_monotonic_time_and_is_opt_in(monkeypatch, capsys, mode):
    if mode is None:
        monkeypatch.delenv("PB_SOURCE_HANDOFF_PROFILE", raising=False)
    else:
        monkeypatch.setenv("PB_SOURCE_HANDOFF_PROFILE", mode)
    monkeypatch.setattr(handoff, "perf_counter", lambda: 8.25)
    assert handoff._runtime_checkpoint(5.0, "physical_claim") == 8.25
    output = capsys.readouterr().err
    assert "SOURCE_STAGE_TELEMETRY " in output
    output = "".join(line for line in output.splitlines(keepends=True) if not line.startswith("SOURCE_STAGE_TELEMETRY "))
    assert output == ("" if mode is None else
                      "SOURCE_STAGE physical_claim elapsed_seconds=3.250000\n")


@pytest.mark.parametrize("mode", ("stages", "cpu"))
def test_cpu_profile_preserves_original_exception(monkeypatch, capsys, mode):
    monkeypatch.setenv("PB_SOURCE_HANDOFF_PROFILE", mode)
    original = RuntimeError("original failure")
    with pytest.raises(RuntimeError) as caught:
        with handoff._profile_source_handoff():
            raise original
    assert caught.value is original
    output = capsys.readouterr().err
    assert ("SOURCE_CPU_PROFILE" in output) == (mode == "cpu")
    assert "original failure" not in output


def test_cpu_profile_does_not_modify_returned_evidence(monkeypatch, capsys):
    monkeypatch.setenv("PB_SOURCE_HANDOFF_PROFILE", "cpu")
    payload = {"sealed": False, "customer_rows": []}
    with handoff._profile_source_handoff():
        result = payload
    assert result is payload
    assert "SOURCE_CPU_PROFILE" in capsys.readouterr().err


def test_resource_checkpoint_reports_snapshot(monkeypatch, capsys):
    import json
    from tools import four_job_windows_launcher as launcher
    monkeypatch.setenv("PB_SOURCE_HANDOFF_PROFILE", "resources")
    monkeypatch.setattr(handoff, "perf_counter", lambda: 8.25)
    monkeypatch.setattr(launcher, "sample_memory_kb", lambda pid: (120, 240, 360))
    assert handoff._runtime_checkpoint(5.0, "physical_claim") == 8.25
    timing, memory, telemetry = capsys.readouterr().err.splitlines()
    assert json.loads(telemetry.removeprefix("SOURCE_STAGE_TELEMETRY "))["working_set_mb"] == 120/1024
    assert timing == "SOURCE_STAGE physical_claim elapsed_seconds=3.250000"
    report = json.loads(memory.removeprefix("SOURCE_STAGE_MEMORY "))
    assert report == {"stage": "physical_claim", "working_set_kb": 120,
                      "private_kb": 240 if handoff.os.name == "nt" else None,
                      "system_available_kb": 360}


def test_resource_sampling_failure_does_not_interrupt_stage(monkeypatch, capsys):
    import json
    from tools import four_job_windows_launcher as launcher
    monkeypatch.setenv("PB_SOURCE_HANDOFF_PROFILE", "resources")
    monkeypatch.setattr(handoff, "perf_counter", lambda: 8.25)
    def fail(pid):
        raise OSError("private diagnostic detail")
    monkeypatch.setattr(launcher, "sample_memory_kb", fail)
    assert handoff._runtime_checkpoint(5.0, "physical_claim") == 8.25
    output = capsys.readouterr().err
    assert "private diagnostic detail" not in output
    report = json.loads(output.splitlines()[1].removeprefix("SOURCE_STAGE_MEMORY "))
    assert report == {"stage": "physical_claim", "working_set_kb": None,
                      "private_kb": None, "system_available_kb": None}
