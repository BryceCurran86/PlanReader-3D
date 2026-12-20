from tools.run_frozen120_owner_benchmark import _project_role_diagnostics


def test_project_report_preserves_role_memory_extrema_and_bounded_history():
    sample = {"elapsed_ms": 1000, "working_set_kb": 200, "private_kb": 300,
              "system_free_commit_kb": 400, "source_path": "never publish"}
    result = _project_role_diagnostics({"roles": [
        {"customer_bijection_verified": True},
        {"elapsed_seconds": 20, "resumed": True, "resource_usage": {
            "peak_private_kb": 300, "min_system_free_commit_kb": 400,
            "memory_diagnostics": {"sample_count": 40, "peak_private_sample": sample,
                "minimum_free_commit_sample": sample,
                "recent_samples": [sample] * 40, "private_path": "never publish"}
        }}
    ]})
    diagnostic, = result["role_memory_diagnostics"]
    assert diagnostic["role_index"] == 2 and diagnostic["resumed"] is True
    assert diagnostic["sample_count"] == 40
    assert diagnostic["peak_private_sample"]["private_kb"] == 300
    assert diagnostic["minimum_free_commit_sample"]["system_free_commit_kb"] == 400
    assert len(diagnostic["recent_samples"]) == 32
    assert "never publish" not in repr(result)
    assert result["role_process_resource_usage"]["peak_private_kb"] == 300


def test_legacy_project_report_does_not_invent_memory_samples():
    result = _project_role_diagnostics({"roles": [
        {"resource_usage": {"peak_private_kb": 100}},
        {"resource_usage": {"memory_diagnostics": "invalid"}},
    ]})
    assert "role_memory_diagnostics" not in result
    assert result["role_process_resource_usage"]["peak_private_kb"] == 100


def test_stage_telemetry_reaches_project_report(tmp_path):
    from tools.gpt3_owner_all_source_role_handoff import _read_stage_telemetry
    import json
    log=tmp_path/"role.log"
    sample={"stage":"ceiling_families","elapsed_seconds":2.1,"working_set_mb":100,"private_mb":None,"source_path":"secret"}
    log.write_text("SOURCE_STAGE_TELEMETRY "+json.dumps(sample)+"\n",encoding="utf-8")
    rows=_read_stage_telemetry(log)
    report=_project_role_diagnostics({"roles":[{"resource_usage":{"stage_telemetry":rows}}]})
    assert report["role_stage_telemetry"][0]["stages"]==[{k:v for k,v in sample.items() if k!="source_path"}]
    assert "secret" not in repr(report)


def test_detailed_physical_stage_timings_reach_report(tmp_path):
    import json
    from tools.gpt3_owner_all_source_role_handoff import _read_stage_telemetry
    from tools.run_frozen120_owner_benchmark import _project_role_diagnostics
    names = ("physical_footprint_trace", "physical_surface_authority",
             "physical_opening_void_authority", "physical_gross_wall_authority")
    samples = [{"stage": name, "elapsed_seconds": 1.5, "working_set_mb": 12,
                "private_mb": 20, "source_path": "private"} for name in names]
    samples.append(dict(samples[0], stage="unknown_private_stage"))
    log = tmp_path / "role.log"
    log.write_text("".join("SOURCE_STAGE_TELEMETRY "+json.dumps(r)+"\n" for r in samples), encoding="utf-8")
    rows = _read_stage_telemetry(log)
    report = _project_role_diagnostics({"roles":[{"resource_usage":{"stage_telemetry":rows}}]})
    assert [r["stage"] for r in report["role_stage_telemetry"][0]["stages"]] == list(names)
    assert all("source_path" not in r for r in rows)
