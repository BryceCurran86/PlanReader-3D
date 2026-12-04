"""Wave 3 parity, checkpoint resumption, memory-bounded parallelism, and two-plan-style tests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pb_stage_checkpoint_and_parallel_runtime import (
    AuthenticatedStageCheckpointStore,
    run_memory_bounded_parallel,
    run_resumable_stage_pipeline,
    schedule_simultaneous_two_project_runs,
)
from pb_wall_finish_face_binding_authority import (
    _leader_endpoint_index,
    _leader_paths,
    _Line,
    _Terminator,
)
from pb_wall_room_topology_typed_negative_evidence import _rectangle_loops

_SHA_DOC = "a" * 64


def test_leader_paths_cached_index_and_deque_exact_parity():
    lines = (
        _Line("obs_1", "raw_1", (10.0, 10.0, 30.0, 10.0)),
        _Line("obs_2", "raw_2", (30.0, 10.0, 50.0, 20.0)),
        _Line("obs_3", "raw_3", (90.0, 90.0, 110.0, 90.0)),
    )
    terminators = (_Terminator("term_1", (49.0, 19.0, 51.0, 21.0), (50.0, 20.0)),)
    ann_bbox = (8.0, 8.0, 12.0, 12.0)

    uncached = _leader_paths(ann_bbox, lines, terminators)
    idx = _leader_endpoint_index(lines)
    cached = _leader_paths(ann_bbox, lines, terminators, by_endpoint=idx)
    assert cached == uncached
    assert len(cached) == 1
    assert cached[0][0] == ("obs_1", "obs_2")


def test_rectangle_loops_canonical_4cycle_parity_across_two_plan_styles():
    # Plan style 1: orthogonal multi-room grid (2 adjacent rectangles sharing a wall).
    ortho_edges = [
        {"id": "e0", "a": 0, "b": 1, "angle": 0.0},
        {"id": "e1", "a": 1, "b": 2, "angle": 90.0},
        {"id": "e2", "a": 2, "b": 3, "angle": 0.0},
        {"id": "e3", "a": 3, "b": 0, "angle": 90.0},
        {"id": "e4", "a": 1, "b": 4, "angle": 0.0},
        {"id": "e5", "a": 4, "b": 5, "angle": 90.0},
        {"id": "e6", "a": 5, "b": 2, "angle": 0.0},
    ]
    by_id_1 = {e["id"]: e for e in ortho_edges}
    loops_1 = _rectangle_loops({"edges": ortho_edges}, by_id_1)
    assert set(loops_1) == {("e0", "e1", "e2", "e3"), ("e1", "e4", "e5", "e6")}

    # Plan style 2: non-orthogonal angled residential wing (0/90-deg bay + separate 45/135-deg rotated wing).
    angled_edges = [
        {"id": "a0", "a": 0, "b": 1, "angle": 0.0},
        {"id": "a1", "a": 1, "b": 2, "angle": 90.0},
        {"id": "a2", "a": 2, "b": 3, "angle": 0.0},
        {"id": "a3", "a": 3, "b": 0, "angle": 90.0},
        {"id": "b0", "a": 10, "b": 11, "angle": 45.0},
        {"id": "b1", "a": 11, "b": 12, "angle": 135.0},
        {"id": "b2", "a": 12, "b": 13, "angle": 45.0},
        {"id": "b3", "a": 13, "b": 10, "angle": 135.0},
    ]
    by_id_2 = {e["id"]: e for e in angled_edges}
    loops_2 = _rectangle_loops({"edges": angled_edges}, by_id_2)
    assert set(loops_2) == {("a0", "a1", "a2", "a3"), ("b0", "b1", "b2", "b3")}


def test_authenticated_stage_checkpoint_interrupted_resumption_and_tamper_rejection(tmp_path: Path):
    store = AuthenticatedStageCheckpointStore(tmp_path / "ckpts", app_fingerprint="planreader-v1")
    calls: list[str] = []
    fail_stage3 = {"boom": True}

    def s1(x: dict) -> dict:
        calls.append("s1")
        return {"step": 1, "val": x["seed"] * 2}

    def s2(x: dict) -> dict:
        calls.append("s2")
        return {"step": 2, "val": x["val"] + 10}

    def s3(x: dict) -> dict:
        calls.append("s3")
        if fail_stage3["boom"]:
            raise RuntimeError("simulated crash mid-pipeline")
        return {"step": 3, "val": x["val"] * 3}

    stages = [("stage_1", s1), ("stage_2", s2), ("stage_3", s3)]

    # Run 1: crashes at stage_3 after persisting stage_1 and stage_2 checkpoints.
    try:
        run_resumable_stage_pipeline(store=store, source_sha256=_SHA_DOC, initial_payload={"seed": 5}, stages=stages)
    except RuntimeError as exc:
        assert "simulated crash" in str(exc)
    assert calls == ["s1", "s2", "s3"]

    # Run 2: resumes cleanly; stage_1 and stage_2 are NOT recomputed!
    calls.clear()
    fail_stage3["boom"] = False
    out_resumed, stats_resumed = run_resumable_stage_pipeline(
        store=store, source_sha256=_SHA_DOC, initial_payload={"seed": 5}, stages=stages
    )
    assert out_resumed == {"step": 3, "val": 60}
    assert calls == ["s3"]
    assert stats_resumed.stages_resumed_from_checkpoint == 2
    assert stats_resumed.stages_computed == 1

    # Tamper with one checkpoint file -> rejected fail-closed and recomputed cleanly!
    ckpt_files = sorted((tmp_path / "ckpts").glob("*.ckpt"))
    assert len(ckpt_files) == 3
    raw = bytearray(ckpt_files[0].read_bytes())
    raw[-1] ^= 0xFF
    ckpt_files[0].write_bytes(bytes(raw))

    calls.clear()
    out_after_tamper, stats_tamper = run_resumable_stage_pipeline(
        store=store, source_sha256=_SHA_DOC, initial_payload={"seed": 5}, stages=stages
    )
    assert out_after_tamper == out_resumed
    assert stats_tamper.tampered_or_stale_rejected == 1


def test_memory_bounded_parallel_and_simultaneous_two_project_scheduling():
    projects = [{"id": f"proj_{i}", "n": 100 + i} for i in range(4)]

    def _work(p: dict) -> str:
        return hashlib.sha256(json.dumps(p, sort_keys=True).encode("utf-8")).hexdigest()

    # Normal parallel execution preserves exact deterministic input order.
    par = schedule_simultaneous_two_project_runs(projects, _work, memory_probe=lambda: 100_000_000)
    seq = tuple(_work(p) for p in projects)
    assert par == seq

    # High memory pressure forces safe sequential fallback with identical output.
    throttled = run_memory_bounded_parallel(
        projects,
        _work,
        max_workers=2,
        memory_ceiling_bytes=1_000_000,
        memory_probe=lambda: 950_000,
    )
    assert throttled == seq
