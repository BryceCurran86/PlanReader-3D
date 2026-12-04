from copy import deepcopy
from dataclasses import dataclass

import pytest

from tools import benchmark_topology_exact_parity as bench


@dataclass
class Wall:
    candidate_id: str
    endpoints: tuple
    lineage: dict


@pytest.mark.parametrize("changed", [
    Wall("same", (1., 3.), {"path": "a"}),
    Wall("same", (1., 2.), {"path": "b"}),
    Wall("same", [1., 2.], {"path": "a"}),
])
def test_full_digest_not_just_ids_or_counts(changed):
    original = Wall("same", (1., 2.), {"path": "a"})
    assert bench.exact_digest(original) != bench.exact_digest(changed)


def test_digest_preserves_scalar_and_mapping_key_types():
    assert bench.exact_digest({1: "a"}) != bench.exact_digest({"1": "a"})
    assert bench.exact_digest(True) != bench.exact_digest(1)
    assert bench.exact_digest(0.) != bench.exact_digest(-0.)
    with pytest.raises(ValueError, match="nonfinite"):
        bench.exact_digest(float("nan"))
    with pytest.raises(TypeError, match="unsupported"):
        bench.exact_digest(object())


@pytest.mark.parametrize("style", ["strip", "partitioned"])
def test_real_topology_pipeline_repeatable_on_two_plan_styles(style):
    result = bench.benchmark(style, 2, repeats=2)
    assert result["segment_count"] > 0
    assert len(result["samples_ns"]) == 2
    assert all(len(digest) == 64 for digest in result["output_sha256"].values())
    assert set(result["python_traced_stage_memory"]) == {"graph", "junctions", "assembly"}
    assert result["process_private_peak_bytes"] is None


def _report():
    return {"schema": "topology_exact_benchmark.v1", "script_sha256": "script",
            "environment": {"python": "same"}, "app_head": "baseline",
            "cases": [{"style": "strip", "rooms": 2, "input_sha256": "input",
                       "output_sha256": {"full": "output"}, "median_ns": {"total": 100}}]}


def test_comparison_requires_output_parity_before_speedup():
    before = _report()
    after = deepcopy(before)
    after["app_head"] = "candidate"
    after["cases"][0]["median_ns"]["total"] = 20
    result = bench.compare_reports(before, after)
    assert result["all_output_parity"] is True
    assert result["cases"][0]["speedup"] == 5
    assert result["original_source_acceptance"] is False
    after["cases"][0]["output_sha256"]["full"] = "changed"
    result = bench.compare_reports(before, after)
    assert result["all_output_parity"] is False
    assert result["cases"][0]["speedup"] is None


@pytest.mark.parametrize("field", ["environment", "script_sha256", "input_sha256"])
def test_comparison_rejects_unlike_measurement_conditions(field):
    before = _report()
    after = deepcopy(before)
    if field == "input_sha256":
        after["cases"][0][field] = "other input"
    else:
        after[field] = "different"
    with pytest.raises(ValueError, match="different"):
        bench.compare_reports(before, after)
