from __future__ import annotations

from pathlib import Path

from pb_vr_edit_runtime_costing_and_plan_export import (
    DragFrameTimeGovernor,
    EditModeToolboxGuard,
    EditableSceneHistoryStore,
    compute_multi_trade_edit_costing,
    generate_two_way_architectural_plan,
)
from tools.audit_no_job_specific_shared_rules import audit_shared_source


def test_ag61_ag62_ag63_drag_governor_toolbox_guard_and_undo_save() -> None:
    # AG61: drag governor keeps frame under 11ms and defers heavy rebuilds until commit
    gov = DragFrameTimeGovernor(frame_budget_ms=11.0)
    plan = gov.schedule_drag_frame(
        [
            {"region_id": "active_wall_gizmo", "priority": 1, "cost_ms": 3.5},
            {"region_id": "adjacent_junction", "priority": 2, "cost_ms": 4.0},
            {"region_id": "full_gi_rebake", "priority": 5, "cost_ms": 18.0},
        ]
    )
    assert plan.within_vr_budget is True
    assert plan.estimated_frame_ms == 7.5
    assert plan.immediate_regions == ("active_wall_gizmo", "adjacent_junction")
    assert plan.deferred_regions == ("full_gi_rebake",)
    assert gov.flush_on_drag_commit() == ("full_gi_rebake",)

    # AG62: toolbox suppressed during active drag/resize, allowed when idle
    guard = EditModeToolboxGuard()
    guard.set_mode("dragging")
    blocked = guard.request_toolbox_open()
    assert blocked.allowed is False
    assert guard.suppressed_count == 1
    guard.set_mode("idle")
    assert guard.request_toolbox_open().allowed is True

    # AG63: deterministic undo/redo + checksum-verified save/reopen round-trip
    store = EditableSceneHistoryStore({"walls": [{"id": "W1", "length_m": 4.0}]}, source_sha256="abc123")
    store.commit_edit({"walls": [{"id": "W1", "length_m": 5.0}]}, "stretch_w1")
    assert store.current_scene["walls"][0]["length_m"] == 5.0
    assert store.undo()["walls"][0]["length_m"] == 4.0
    assert store.redo()["walls"][0]["length_m"] == 5.0

    saved = store.serialize()
    reopened = EditableSceneHistoryStore.reopen(saved)
    assert reopened.source_sha256 == "abc123"
    assert reopened.current_scene["walls"][0]["length_m"] == 5.0
    assert reopened.undo()["walls"][0]["length_m"] == 4.0


def test_ag64_ag65_multi_trade_costing_and_two_way_plan_export() -> None:
    # AG64: multi-trade live costing deltas without mutating sealed baseline
    sealed = {
        "wall_area_m2": 100.0,
        "floor_area_m2": 60.0,
        "roof_area_m2": 75.0,
        "electrical_points": 20.0,
        "plumbing_fixtures": 5.0,
    }
    edited = {
        "wall_area_m2": 110.0,
        "floor_area_m2": 70.0,
        "roof_area_m2": 85.0,
        "electrical_points": 22.0,
        "plumbing_fixtures": 6.0,
    }
    report = compute_multi_trade_edit_costing(sealed, edited)
    assert report.sealed_baseline_preserved is True
    assert len(report.trades) == 6
    assert report.total_delta_cost > 0.0
    by_trade = {t.trade: t for t in report.trades}
    assert by_trade["framing"].delta_cost == 680.0
    assert by_trade["flooring"].delta_cost == 850.0
    assert by_trade["plumbing"].delta_cost == 620.0

    # AG65: two-way synchronised 2D architectural plan JSON + SVG export
    export = generate_two_way_architectural_plan(
        walls=[
            {"id": "W1", "start": (0.0, 0.0), "end": (5.0, 0.0)},
            {"id": "W2", "start": (5.0, 0.0), "end": (5.0, 4.0)},
        ],
        openings=[{"id": "D1", "kind": "hinged_door", "start": (1.0, 0.0), "end": (1.82, 0.0)}],
        rooms=[{"id": "R1", "name": "Living"}],
    )
    assert export.wall_count == 2
    assert export.opening_count == 1
    assert export.dimension_count == 2
    assert export.plan_json["walls"][0]["length_mm"] == 5000
    assert "<svg" in export.plan_svg and "5000" in export.plan_svg and "4000" in export.plan_svg


def test_ag61_ag65_zero_job_specific_rules() -> None:
    module_path = Path("pb_vr_edit_runtime_costing_and_plan_export.py")
    assert audit_shared_source(module_path.read_text(encoding="utf-8"), filename=str(module_path)) == ()
