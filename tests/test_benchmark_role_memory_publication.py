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
