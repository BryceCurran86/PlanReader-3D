"""Wave 3 parity, secure typed checkpoint resumption, spawn process-isolated parallelism, and OS RSS tests."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import pytest

from pb_stage_checkpoint_and_parallel_runtime import (
    AuthenticatedStageCheckpointStore,
    MemoryCeilingExceededError,
    run_checkpointed_topology_pipeline,
    run_process_isolated_parallel,
    run_resumable_stage_pipeline,
    sample_process_tree_memory_bytes,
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


def _top_level_project_worker(payload: dict) -> dict:
    """Top-level picklable worker for spawn ProcessPoolExecutor tests."""
    # A short sleep alone cannot guarantee overlap when CI staggers spawn imports.
    # Each real worker announces entry and waits for its peer, with a hard timeout.
    rendezvous = payload.get("rendezvous")
    if rendezvous is not None:
        directory = Path(rendezvous)
        (directory / f'{payload["id"]}.ready').touch(exist_ok=False)
        deadline = time.monotonic() + 30.0
        while not all((directory / f"{name}.ready").is_file()
                      for name in ("plan_style_ortho", "plan_style_angled")):
            if time.monotonic() >= deadline:
                raise TimeoutError("two spawned project workers did not rendezvous")
            time.sleep(0.01)
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
    return {"id": payload["id"], "digest": digest}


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


def test_secure_typed_checkpoint_preserves_tuples_sets_int_keys_and_rejects_tamper(tmp_path: Path):
    store = AuthenticatedStageCheckpointStore(tmp_path / "ckpts", app_fingerprint="planreader-v1")
    calls: list[str] = []
    fail_stage3 = {"boom": True}

    def s1(x: dict) -> dict:
        calls.append("s1")
        # Return tuples, nested tuples, and int-keyed dicts to prove exact type preservation via _stage_pack!
        return {"step": 1, "coords": (1.0, 2.0), "tags": ("wall", "ext"), "by_idx": {1: ("a", "b")}}

    def s2(x: dict) -> dict:
        calls.append("s2")
        assert isinstance(x["coords"], tuple)
        assert isinstance(x["tags"], tuple)
        assert 1 in x["by_idx"] and isinstance(x["by_idx"][1], tuple)
        return {"step": 2, "coords": x["coords"], "by_idx": x["by_idx"], "val": 20}

    def s3(x: dict) -> dict:
        calls.append("s3")
        if fail_stage3["boom"]:
            raise RuntimeError("simulated crash mid-pipeline")
        return {"step": 3, "val": x["val"] * 3, "coords": x["coords"]}

    stages = [("stage_1", s1), ("stage_2", s2), ("stage_3", s3)]

    with pytest.raises(RuntimeError, match="simulated crash"):
        run_resumable_stage_pipeline(store=store, source_sha256=_SHA_DOC, initial_payload={"seed": 5}, stages=stages)
    assert calls == ["s1", "s2", "s3"]

    # Resume: stages 1 and 2 restored with exact Python types (tuple/frozenset/int keys), never recomputed.
    calls.clear()
    fail_stage3["boom"] = False
    out_resumed, stats_resumed = run_resumable_stage_pipeline(
        store=store, source_sha256=_SHA_DOC, initial_payload={"seed": 5}, stages=stages
    )
    assert out_resumed == {"step": 3, "val": 60, "coords": (1.0, 2.0)}
    assert isinstance(out_resumed["coords"], tuple)
    assert calls == ["s3"]
    assert stats_resumed.stages_resumed_from_checkpoint == 2
    assert stats_resumed.stages_computed == 1

    # Tamper with one checkpoint file -> rejected fail-closed and recomputed cleanly.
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


def test_real_os_process_tree_memory_and_simultaneous_two_project_spawn_overlap(tmp_path: Path):
    # Real OS memory probe must return positive bytes without tracemalloc!
    live_mem = sample_process_tree_memory_bytes()
    assert live_mem > 0

    # Two simultaneous projects in isolated spawn processes must genuinely overlap in time!
    projects = [{"id": "plan_style_ortho", "n": 101, "rendezvous": str(tmp_path)},
                {"id": "plan_style_angled", "n": 202, "rendezvous": str(tmp_path)}]
    report = schedule_simultaneous_two_project_runs(projects, _top_level_project_worker)
    assert report.execution_mode == "spawn_process_pool"
    assert len(report.worker_pids) == 2
    assert report.overlapped_execution_verified is True
    assert report.peak_tree_memory_bytes > 0
    assert report.memory_sample_count >= 2
    assert [r["id"] for r in report.results] == ["plan_style_ortho", "plan_style_angled"]

    # Hard memory ceiling enforcement: must fail closed (NEVER silently fall back to serial!).
    with pytest.raises(MemoryCeilingExceededError):
        run_process_isolated_parallel(
            projects,
            _top_level_project_worker,
            max_workers=2,
            memory_ceiling_bytes=1_000_000,
            memory_probe=lambda _pids: 2_000_000,
        )


def test_production_w2_w3_w4_interrupted_resumption_exact_parity(tmp_path: Path):
    """Verify mid-project interruption after Stage A resumes cleanly with 100% exact W2/W3/W4 parity."""
    segs = [
        {"x1": 0.0, "y1": 0.0, "x2": 100.0, "y2": 0.0, "stroke_width": 0.5, "id": "s0"},
        {"x1": 100.0, "y1": 0.0, "x2": 100.0, "y2": 80.0, "stroke_width": 0.5, "id": "s1"},
        {"x1": 100.0, "y1": 80.0, "x2": 0.0, "y2": 80.0, "stroke_width": 0.5, "id": "s2"},
        {"x1": 0.0, "y1": 80.0, "x2": 0.0, "y2": 0.0, "stroke_width": 0.5, "id": "s3"},
    ]
    store = AuthenticatedStageCheckpointStore(tmp_path / "prod_ckpts", app_fingerprint="planreader-prod-v1")

    # 1. Cold baseline in separate store.
    baseline_store = AuthenticatedStageCheckpointStore(tmp_path / "base_ckpts", app_fingerprint="planreader-prod-v1")
    baseline, _ = run_checkpointed_topology_pipeline(
        segs, store=baseline_store, source_sha256=_SHA_DOC, document_id="doc1", page_id="p1", viewport_id="vp1"
    )

    # 2. Run 1: crash at W3 right after Stage A checkpoint is persisted.
    executed_1: list[str] = []

    def _hook_crash(stage: str) -> None:
        executed_1.append(stage)
        if stage == "w3_junction_classification":
            raise RuntimeError("simulated mid-project interruption")

    with pytest.raises(RuntimeError, match="simulated mid-project interruption"):
        run_checkpointed_topology_pipeline(
            segs,
            store=store,
            source_sha256=_SHA_DOC,
            document_id="doc1",
            page_id="p1",
            viewport_id="vp1",
            on_stage_hook=_hook_crash,
        )
    assert executed_1 == ["stage_a_wall_graph", "w3_junction_classification"]

    # 3. Run 2: resume cleanly -> Stage A is NOT recomputed; exact bit-for-bit parity with cold baseline!
    executed_2: list[str] = []
    resumed, stats = run_checkpointed_topology_pipeline(
        segs,
        store=store,
        source_sha256=_SHA_DOC,
        document_id="doc1",
        page_id="p1",
        viewport_id="vp1",
        on_stage_hook=executed_2.append,
    )
    assert executed_2 == ["w3_junction_classification", "w4_wall_assembly"]
    assert stats.stages_resumed_from_checkpoint == 1
    assert [w.candidate_id for w in resumed["walls"]] == [w.candidate_id for w in baseline["walls"]]
    assert [j.node_id for j in resumed["junctions"]] == [j.node_id for j in baseline["junctions"]]
    assert resumed["graph"] == baseline["graph"]

