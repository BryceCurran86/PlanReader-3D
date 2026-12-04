"""Regression, exact parity, and memory-safety tests for production geometry engine optimisations."""

from __future__ import annotations

import hashlib
import math
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from pb_migration_contracts import canonical_contract_json, stable_contract_id
from pb_wall_room_topology_junction_classifier import (
    classify_junctions,
    detect_near_miss_node_pairs,
)
from pb_wall_room_topology_primitive_lineage import (
    _BoxPrefilter,
    attach_lineage_to_split_fragments,
)
from pb_wall_room_topology_stage_a import build_wall_graph_for_viewport
from pb_wall_room_topology_wall_assembly import assemble_wall_topology
from tools.profile_physical_geometry_stages import (
    build_synthetic_angled_residential_plan,
    build_synthetic_cad_plan,
    profile_geometry_stages,
)


def test_canonical_contract_json_and_stable_contract_id_exact_parity():
    payload = {"z": 1, "a": [2.5, "ok", None, True], "m": {"k": "v"}}
    assert canonical_contract_json(payload) == '{"a":[2.5,"ok",null,true],"m":{"k":"v"},"z":1}'
    # Canonical ASCII prefix hits fast path and matches legacy normalization identically.
    assert stable_contract_id("topo", payload) == stable_contract_id("  TOPO  ", payload)
    assert stable_contract_id("wall_cand", payload).startswith("wall_cand_")


def test_detect_near_miss_node_pairs_2d_grid_exact_parity_with_bruteforce():
    # Mix of aligned grid nodes and off-grid nodes with close pairs.
    nodes = []
    idx = 0
    for gx in range(8):
        for gy in range(8):
            nodes.append({"id": idx, "x": gx * 20.0, "y": gy * 20.0, "degree": 1})
            idx += 1
            if (gx + gy) % 3 == 0:
                nodes.append({"id": idx, "x": gx * 20.0 + 5.0, "y": gy * 20.0 + 4.0, "degree": 1})
                idx += 1

    snap_tol = 2.5
    mult = 3.0
    review_band = snap_tol * mult
    expected = []
    for i, a in enumerate(nodes):
        for b in nodes[i + 1 :]:
            d = math.hypot(a["x"] - b["x"], a["y"] - b["y"])
            if snap_tol < d <= review_band:
                expected.append((a["id"], b["id"], d))

    actual = detect_near_miss_node_pairs(
        {"nodes": nodes}, snap_tolerance_pt=snap_tol, review_multiplier=mult
    )
    assert actual == expected


def test_detect_near_miss_tiny_subnormal_radius_no_overflow():
    """Regression for GPT1 review: tiny positive review_band must never overflow grid division."""
    nodes = [
        {"id": 0, "x": 1e6, "y": 1e6, "degree": 1},
        {"id": 1, "x": 1e6 + 1e-320, "y": 1e6, "degree": 1},
        {"id": 2, "x": 0.0, "y": 0.0, "degree": 1},
    ]
    # Subnormal positive radius must fall back cleanly without OverflowError / ValueError.
    res = detect_near_miss_node_pairs({"nodes": nodes}, snap_tolerance_pt=1e-322, review_multiplier=2.0)
    assert isinstance(res, list)
    # Very small but finite radius (1e-13) also handled cleanly with exact brute-force parity.
    tiny_nodes = [
        {"id": 0, "x": 0.0, "y": 0.0, "degree": 1},
        {"id": 1, "x": 1.5e-13, "y": 0.0, "degree": 1},
    ]
    res_tiny = detect_near_miss_node_pairs({"nodes": tiny_nodes}, snap_tolerance_pt=1e-13, review_multiplier=2.0)
    assert res_tiny == [(0, 1, 1.5e-13)]


def test_box_prefilter_and_attach_lineage_exact_parity():
    sources = [
        {"x1": 0.0, "y1": 0.0, "x2": 100.0, "y2": 0.0, "id": "s1", "width": 0.5},
        {"x1": 0.0, "y1": 10.0, "x2": 100.0, "y2": 10.0, "id": "s2", "width": 0.5},
        {"x1": 50.0, "y1": -20.0, "x2": 50.0, "y2": 30.0, "id": "s3", "width": 0.25},
    ]
    prefilter = _BoxPrefilter(sources)
    selected = prefilter.select(10.0, 40.0, 0.0, 0.0)
    assert [s["id"] for s in selected] == ["s1"]

    splits = [((0.0, 0.0), (50.0, 0.0)), ((50.0, 0.0), (100.0, 0.0))]
    attached = attach_lineage_to_split_fragments(splits, sources)
    assert len(attached) == 2
    for frag in attached:
        assert frag["primitive_lineage"]["source_primitive_ids"] == ["s1"]
        assert frag["primitive_lineage"]["attribute_conflicts"] == []


def test_zero_copy_ocr_image_hash_matches_tobytes():
    arr = np.arange(120 * 80 * 3, dtype=np.uint8).reshape((80, 120, 3))
    non_contig = arr[:, ::2, :]
    assert not non_contig.flags.c_contiguous
    contig = non_contig if non_contig.flags.c_contiguous else np.ascontiguousarray(non_contig)
    assert hashlib.sha256(memoryview(contig)).hexdigest() == hashlib.sha256(non_contig.tobytes()).hexdigest()


def test_profiler_and_memory_bounded_parallel_parity():
    segs = build_synthetic_cad_plan(grid_x=6, grid_y=4, hatch_per_room=4)
    report = profile_geometry_stages(segs, top_n=10)
    assert report["diagnostic_only"] is True
    assert report["wall_count"] > 0
    assert report["peak_traced_memory_mb"] < 256.0
    assert len(report["top_hotspots"]) == 10

    # Verify memory-bounded parallel execution produces bit-for-bit identical digests.
    def _run_once(_: int) -> str:
        g = build_wall_graph_for_viewport(segs)
        j, r = classify_junctions(g, document_id="doc-par", page_id="p1", viewport_id="vp1")
        w, j2 = assemble_wall_topology(g, j, r, viewport_id="vp1")
        return hashlib.sha256(
            "|".join(x.candidate_id for x in w).encode("utf-8")
            + b"::"
            + "|".join(x.node_id for x in j2).encode("utf-8")
        ).hexdigest()

    seq = _run_once(0)
    with ThreadPoolExecutor(max_workers=2) as pool:
        par = list(pool.map(_run_once, (1, 2)))
    assert par == [seq, seq]


def test_cross_plan_two_structurally_different_styles_exact_determinism():
    """Verify general engine-wide optimisations across two structurally distinct plan styles."""
    # Plan style 1: dense orthogonal commercial/office grid with double-line cavities & hatch noise.
    ortho_segs = build_synthetic_cad_plan(grid_x=8, grid_y=5, hatch_per_room=6)
    r_ortho_1 = profile_geometry_stages(ortho_segs, top_n=5)
    r_ortho_2 = profile_geometry_stages(ortho_segs, top_n=5)
    assert r_ortho_1["parity_sha256"] == r_ortho_2["parity_sha256"]
    assert r_ortho_1["wall_count"] > 0

    # Plan style 2: non-orthogonal angled bay-window & concave L-wing residential plan.
    angled_segs = build_synthetic_angled_residential_plan(wings=8)
    r_ang_1 = profile_geometry_stages(angled_segs, top_n=5)
    r_ang_2 = profile_geometry_stages(angled_segs, top_n=5)
    assert r_ang_1["parity_sha256"] == r_ang_2["parity_sha256"]
    assert r_ang_1["wall_count"] > 0
    assert r_ang_1["parity_sha256"] != r_ortho_1["parity_sha256"]

