"""Optional isolated-runner full-suite sharding; never a release-gate waiver."""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from collections import defaultdict
from pathlib import Path

import pytest


def digest(ids: list[str]) -> str:
    return hashlib.sha256(json.dumps(sorted(ids), ensure_ascii=True,
                                    separators=(",", ":")).encode()).hexdigest()


# Conservative lower bounds (milliseconds per file) from Python 3.13
# shard logs of successful runs 45807089738 (2026-11-26) and
# 49065396533, 49071432504 and 49071432516 (2026-12-13). These affect only
# scheduling, never collection, selection eligibility or release criteria.
_FILE_TIME_FLOORS_MS = {
    "tests/test_three_laurel_source_scope_negative_audit.py": 84950,
    "tests/test_migration_control_plane.py": 66020,
    "tests/test_automatic_rerun_stress.py": 29310,
    "tests/test_workspace_state_matrix.py": 18280,
    "tests/test_three_laurel_open_bottom_fifth_generation_negative.py": 16330,
    "tests/test_migration_control_plane_seven_blockers.py": 36000,
    "tests/test_preview_entry_cap_evidence_v1.py": 10720,
    "tests/test_autopilot_model_rerun_stability.py": 11810,
    "tests/test_page_frame_wall_boundary_shadow_diff_v1.py": 10040,
    "tests/test_u1_lineage_architecture_review.py": 8140,
    "tests/test_composition_smoke.py": 8000,
    "tests/test_legacy_workspace_compat.py": 7550,
    "tests/test_takeoff_row_contract_drift.py": 10880,
    "tests/test_page_frame_shadow_v1.py": 10330,
    "tests/test_opening_quantity_first_fail_shadow.py": 9480,
    "tests/test_physical_opening_viewport_scope_shadow_adversarial.py": 10660,
    "tests/test_physical_opening_seeded_existence_v1.py": 9450,
    "tests/test_review_merge_survives_auto_rerun.py": 8140,
    "tests/test_source_join_readiness_shadow.py": 7690,
    "tests/test_annotation_cycle_shadow.py": 9220,
    "tests/test_layered_finished_face_gate_v1.py": 11680,
    "tests/test_sliding_door_far_wall_index.py": 5480,
    "tests/test_auto_geometry_takeoff_row_contract.py": 6660,
    "tests/test_typed_floor_finish_bounding_wall_abstention.py": 9480,
    "tests/test_live_ceiling_feature_source_review.py": 81150,
    "tests/test_document_batch_analysis.py": 15220,
    "tests/test_signed_output_gate_path_coverage.py": 9300,
    "tests/test_source_closed_project_handoff.py": 15350,
    "tests/test_live_physical_opening_void_composition.py": 6450,
    "tests/test_layered_plan_publication.py": 4950,
    "tests/test_ceiling_lining_review_promotion_v1.py": 4120,
    "tests/test_source_run_speed_paths.py": 3980,
    "tests/test_physical_opening_seeded_candidate_structures_v1.py": 9000,
    "tests/test_physical_opening_candidate_structure_v1.py": 7680,
    "tests/test_c15_ceiling_lining_shadow_provider_v2.py": 4840,
    "tests/test_owner_verified_quantity_checkpoint.py": 4830,
    "tests/test_floor_grid_cell_veto_shadow.py": 4670,
    "tests/test_source_chain_bounded_room_shadow.py": 19960,
    "tests/test_gpt3_strict_json_import_safety.py": 7020,
    "tests/test_source_ceiling_lining_shadow_pipeline_v1.py": 5670,
    "tests/test_layered_dark_painted_collector_forwarding_v1.py": 8000,
    "tests/test_live_physical_net_wall_integration.py": 9920,
    "tests/test_drawn_opening_symbol_shadow.py": 15080,
    "tests/test_semantic_conflict_diagnostic_v1.py": 4790,
    "tests/test_source_closed_project_handoff_cross_view_ceiling.py": 6780,
    "tests/test_gpt1_live_ceiling_exact_original_page_universe_20261030.py": 4730,
    "tests/test_validator_replay_harness.py": 4280,
    "tests/test_auto_geometry_publication_transactions.py": 3080,
    "tests/test_page_title_raster_recovery.py": 3020,
    "tests/test_migration_control_plane_five_remaining.py": 4460,
    "tests/test_gpt1_source_complexity_handoff_status.py": 4340,
    "tests/test_c15_ceiling_lining_source_room_provider_v3.py": 5530,
    "tests/test_glazing_anatomy_inventory_shadow_core.py": 2830,
    "tests/test_perf_geometry_engine_optimisations.py": 2670,
    "tests/test_plan_callout_glazing_strip_shadow_cases.py": 2400,
}


def _observed_file_timings() -> dict[str, int]:
    """Pinned public CI observations; scheduling hints only, never test selection."""
    path = Path(__file__).with_name("ci_pytest_file_timings.json")
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    weights = snapshot["weights_ms"]
    if (snapshot["schema"] != 1 or snapshot["file_count"] != len(weights)
            or not weights or any(not p.startswith("tests/") or not p.endswith(".py")
                                  or type(v) is not int or v < 0
                                  for p, v in weights.items())):
        raise ValueError("invalid observed test duration snapshot")
    return weights


def partition(nodeids: list[str], count: int, *,
              time_floors_ms: dict[str, int] | None = None) -> list[list[str]]:
    """Keep file fixtures together; balance estimated execution cost."""
    observed = _observed_file_timings() if time_floors_ms is None else {}
    if time_floors_ms is None:
        time_floors_ms = _FILE_TIME_FLOORS_MS
    if any(type(v) is not int or v < 0 for v in time_floors_ms.values()):
        raise ValueError("invalid test duration floor")
    if count < 1 or count > 16 or not nodeids or len(set(nodeids)) != len(nodeids):
        raise ValueError("invalid shard count or duplicate/empty collection")
    groups: dict[str, list[str]] = defaultdict(list)
    for nodeid in nodeids:
        groups[nodeid.split("::", 1)[0]].append(nodeid)
    bins: list[list[str]] = [[] for _ in range(count)]
    # Measured complete file durations include setup/call/teardown. A small
    # per-item runner overhead is added; unknown files retain the old estimate.
    # Historical slow-file floors still protect against over-optimistic samples.
    weights = {
        path: (max(observed[path], time_floors_ms.get(path, 0)) + 4 * len(group)
               if path in observed else max(25 * len(group), time_floors_ms.get(path, 0)))
        for path, group in groups.items()
    }
    loads = [0] * count
    for path, group in sorted(groups.items(), key=lambda pair: (-weights[pair[0]], pair[0])):
        target = min(range(count), key=lambda i: (loads[i], len(bins[i]), i))
        bins[target].extend(sorted(group))
        loads[target] += weights[path]
    if any(not part for part in bins):
        raise ValueError("empty shard")
    return [sorted(part) for part in bins]


def receipt(nodeids: list[str], count: int, index: int) -> dict:
    if not 0 <= index < count:
        raise ValueError("invalid shard index")
    return _partition_receipt(nodeids, count, index, partition(nodeids, count))


def _partition_receipt(nodeids, count, index, parts):
    return {"count": count, "index": index, "total": len(nodeids),
            "collection": digest(nodeids),
            "parts": [{"count": len(part), "digest": digest(part)} for part in parts],
            "selected": len(parts[index]), "selected_digest": digest(parts[index])}


def verify_receipts(rows: list[dict], count: int) -> int:
    """All runners must independently discover the same complete partition."""
    if len(rows) != count or sorted(row["index"] for row in rows) != list(range(count)):
        raise ValueError("missing or repeated shard receipt")
    baseline = rows[0]
    if len(baseline["parts"]) != count or not baseline["total"]:
        raise ValueError("invalid partition")
    for row in rows:
        if (row["count"] != count or row["total"] != baseline["total"]
                or row["collection"] != baseline["collection"]
                or row["parts"] != baseline["parts"] or row.get("exitstatus") != 0):
            raise ValueError("collection drift or failed shard")
        part = baseline["parts"][row["index"]]
        if part["count"] <= 0 or row["selected"] != part["count"] or row["selected_digest"] != part["digest"]:
            raise ValueError("shard selection mismatch")
        if (row.get("completed") != part["count"]
                or row.get("completed_digest") != part["digest"]):
            raise ValueError("shard execution incomplete or duplicated")
    if sum(part["count"] for part in baseline["parts"]) != baseline["total"]:
        raise ValueError("incomplete partition")
    return baseline["total"]


_RECORD: dict | None = None
_COMPLETED: list[str] = []
_FILE_TIMINGS_MS: dict[str, float] = defaultdict(float)


def collect_file_timing(timings, nodeid, duration):
    """Aggregate public test file durations, never test parameters or output."""
    path = nodeid.split("::", 1)[0]
    if (path.startswith("tests/") and path.endswith(".py")
            and not any(part in ("", ".", "..") for part in path.split("/"))
            and math.isfinite(duration) and duration >= 0):
        timings[path] += duration * 1000


def pytest_terminal_summary(terminalreporter):
    if (os.environ.get("PLANREADER_CI_FILE_TIMINGS") == "1"
            and os.environ.get("PLANREADER_PRIVATE_ORIGINAL_POLICY") == "skip_missing_in_public_ci"):
        terminalreporter.write_line("CI_FILE_TIMINGS_MS " + json.dumps(
            {path: round(value) for path, value in _FILE_TIMINGS_MS.items()},
            sort_keys=True, separators=(",", ":")))


def pytest_runtest_logreport(report):
    if os.environ.get("PLANREADER_CI_FILE_TIMINGS") == "1":
        collect_file_timing(_FILE_TIMINGS_MS, report.nodeid, report.duration)
    # Teardown runs even for setup skips/xfails; count every item exactly once.
    if report.when == "teardown":
        _COMPLETED.append(report.nodeid)


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    global _RECORD
    count = int(os.environ["PLANREADER_CI_SHARDS"])
    index = int(os.environ["PLANREADER_CI_SHARD_INDEX"])
    ids = [item.nodeid for item in items]
    try:
        if not 0 <= index < count:
            raise ValueError("invalid shard index")
        parts = partition(ids, count)
        _RECORD = _partition_receipt(ids, count, index, parts)
        selected = set(parts[index])
    except ValueError as exc:
        raise pytest.UsageError(str(exc)) from exc
    excluded = [item for item in items if item.nodeid not in selected]
    items[:] = [item for item in items if item.nodeid in selected]
    config.hook.pytest_deselected(items=excluded)
    print(f"Full collection {_RECORD['total']}; shard {index + 1}/{count}: {len(items)} tests")


def pytest_sessionfinish(session, exitstatus):
    if _RECORD is None:
        return
    # The runner's temporary directory is outside source/evidence archives.
    target = Path(os.environ["PLANREADER_CI_SHARD_RECEIPT"])
    target.write_text(json.dumps({**_RECORD, "exitstatus": int(exitstatus),
                                 "completed": len(_COMPLETED),
                                 "completed_digest": digest(_COMPLETED)},
                                 sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    count = int(sys.argv[2])
    rows = [json.loads(p.read_text(encoding="utf-8")) for p in folder.rglob("receipt.json")]
    total = verify_receipts(rows, count)
    print(f"All {count} successful shards account for {total} collected tests.")
