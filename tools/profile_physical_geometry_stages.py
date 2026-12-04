"""Diagnostic-only physical geometry extraction stage profiler & top-20 hotspot reporter.

Profiles individual W2/W3/W4 physical geometry stages (wall graph construction,
primitive lineage attachment, junction classification, near-miss detection, and
wall assembly), reports exact stage timings, peak traced memory, top-20 hotspot
functions, and SHA-256 output parity digests.

Diagnostic-only: never modifies source authority, quantities, or commercial rows.
"""

from __future__ import annotations

import argparse
import cProfile
import hashlib
import json
import pstats
import sys
import time
import tracemalloc
from typing import Any

from pb_wall_room_topology_junction_classifier import classify_junctions
from pb_wall_room_topology_stage_a import build_wall_graph_for_viewport
from pb_wall_room_topology_wall_assembly import assemble_wall_topology


def build_synthetic_cad_plan(grid_x: int = 16, grid_y: int = 10, hatch_per_room: int = 10) -> list[dict[str, Any]]:
    """Generate a deterministic multi-room CAD floor-plan segment dataset for profiling."""
    segs: list[dict[str, Any]] = []
    idx = 0
    for gx in range(grid_x):
        for gy in range(grid_y):
            x0, y0 = 50.0 + gx * 80.0, 50.0 + gy * 80.0
            x1, y1 = x0 + 80.0, y0 + 80.0
            for off in (0.0, 4.0):
                segs.append({"x1": x0, "y1": y0 + off, "x2": x0 + 30.0, "y2": y0 + off, "stroke_width": 0.5, "id": f"s{idx}"})
                idx += 1
                segs.append({"x1": x0 + 50.0, "y1": y0 + off, "x2": x1, "y2": y0 + off, "stroke_width": 0.5, "id": f"s{idx}"})
                idx += 1
                segs.append({"x1": x0 + off, "y1": y0, "x2": x0 + off, "y2": y1, "stroke_width": 0.5, "id": f"s{idx}"})
                idx += 1
            for h in range(hatch_per_room):
                segs.append(
                    {
                        "x1": x0 + 10.0 + h * 4.0,
                        "y1": y0 + 10.0,
                        "x2": x0 + 10.0 + h * 4.0,
                        "y2": y0 + 22.0,
                        "stroke_width": 0.15,
                        "id": f"h{idx}",
                    }
                )
                idx += 1
    return segs


def build_synthetic_angled_residential_plan(wings: int = 8) -> list[dict[str, Any]]:
    """Generate a structurally different non-orthogonal/concave residential plan (45-deg bays + L-wings)."""
    segs: list[dict[str, Any]] = []
    idx = 0
    for w in range(wings):
        ox, oy = 40.0 + (w % 4) * 220.0, 40.0 + (w // 4) * 220.0
        # L-shaped concave outer perimeter with 45-degree chamfered bay window and split collinear segments.
        ring = [
            (ox, oy),
            (ox + 60.0, oy),
            (ox + 120.0, oy),
            (ox + 150.0, oy + 30.0),  # 45-deg angled bay leg
            (ox + 150.0, oy + 90.0),
            (ox + 120.0, oy + 120.0),  # 45-deg return
            (ox + 80.0, oy + 120.0),
            (ox + 80.0, oy + 170.0),
            (ox, oy + 170.0),
            (ox, oy + 85.0),
        ]
        n = len(ring)
        for i in range(n):
            p0, p1 = ring[i], ring[(i + 1) % n]
            segs.append({"x1": p0[0], "y1": p0[1], "x2": p1[0], "y2": p1[1], "stroke_width": 0.6, "id": f"res_ext_{idx}"})
            idx += 1
        # Angled interior partitions and doorway gaps.
        segs.append({"x1": ox, "y1": oy + 85.0, "x2": ox + 45.0, "y2": oy + 85.0, "stroke_width": 0.4, "id": f"res_int_{idx}"}); idx += 1
        segs.append({"x1": ox + 65.0, "y1": oy + 85.0, "x2": ox + 120.0, "y2": oy + 85.0, "stroke_width": 0.4, "id": f"res_int_{idx}"}); idx += 1
        segs.append({"x1": ox + 60.0, "y1": oy, "x2": ox + 80.0, "y2": oy + 60.0, "stroke_width": 0.4, "id": f"res_ang_{idx}"}); idx += 1
        segs.append({"x1": ox + 80.0, "y1": oy + 120.0, "x2": ox + 40.0, "y2": oy + 170.0, "stroke_width": 0.4, "id": f"res_ang_{idx}"}); idx += 1
    return segs


def profile_geometry_stages(segments: list[dict[str, Any]], *, top_n: int = 20) -> dict[str, Any]:
    """Profile W2/W3/W4 geometry stages and return timings, memory, top-N hotspots, and parity digest."""
    # 1. Uninstrumented wall-clock timings & exact output parity digest.
    t0 = time.perf_counter()
    graph = build_wall_graph_for_viewport(segments)
    t1 = time.perf_counter()
    junctions, rels = classify_junctions(graph, document_id="doc-profile", page_id="p1", viewport_id="vp1")
    t2 = time.perf_counter()
    walls, rekeyed_junctions = assemble_wall_topology(graph, junctions, rels, viewport_id="vp1")
    t3 = time.perf_counter()

    parity_payload = {
        "graph_nodes": [
            {
                "id": n.get("id"),
                "x": n.get("x"),
                "y": n.get("y"),
                "degree": n.get("degree"),
                "merged_into_edge": n.get("merged_into_edge"),
            }
            for n in graph.get("nodes", ())
        ],
        "graph_edges": [
            {
                "id": e.get("id"),
                "a": e.get("a"),
                "b": e.get("b"),
                "x1": e.get("x1"),
                "y1": e.get("y1"),
                "x2": e.get("x2"),
                "y2": e.get("y2"),
                "primitive_lineage": e.get("primitive_lineage"),
            }
            for e in graph.get("edges", ())
        ],
        "walls": [
            {
                "candidate_id": w.candidate_id,
                "viewport_id": w.viewport_id,
                "centerline_pts": [list(p) for p in w.centerline_pts],
                "face_a_segment_ids": list(w.face_a_segment_ids),
                "face_b_segment_ids": list(w.face_b_segment_ids) if w.face_b_segment_ids is not None else None,
                "end_node_ids": list(w.end_node_ids),
                "junction_types": [jt.value for jt in w.junction_types],
                "length_m": w.length_m,
                "thickness_m": w.thickness_m,
                "confidence": w.confidence,
                "status": w.status.value,
                "reason_codes": list(w.reason_codes),
            }
            for w in walls
        ],
        "junctions": [
            {
                "node_id": j.node_id,
                "position_pt": list(j.position_pt),
                "junction_type": j.junction_type.value,
                "incident_wall_candidate_ids": list(j.incident_wall_candidate_ids),
                "status": j.status.value,
                "confidence": j.confidence,
                "reason_codes": list(j.reason_codes),
            }
            for j in rekeyed_junctions
        ],
        "relationships": [
            {
                "relationship_id": r.relationship_id,
                "from_edge_id": r.from_edge_id,
                "to_edge_id": r.to_edge_id,
                "relationship_type": r.relationship_type.value,
                "via_junction_id": r.via_junction_id,
                "confidence": r.confidence,
            }
            for r in rels
        ],
    }
    parity_sha256 = hashlib.sha256(
        json.dumps(parity_payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()

    # 2. Traced peak memory.
    tracemalloc.start()
    g_mem = build_wall_graph_for_viewport(segments)
    j_mem, r_mem = classify_junctions(g_mem, document_id="doc-profile", page_id="p1", viewport_id="vp1")
    assemble_wall_topology(g_mem, j_mem, r_mem, viewport_id="vp1")
    _curr, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    # 3. Top-N cProfile hotspots by cumulative time.
    pr = cProfile.Profile()
    pr.enable()
    g_p = build_wall_graph_for_viewport(segments)
    j_p, r_p = classify_junctions(g_p, document_id="doc-profile", page_id="p1", viewport_id="vp1")
    assemble_wall_topology(g_p, j_p, r_p, viewport_id="vp1")
    pr.disable()

    stats = pstats.Stats(pr)
    rows: list[dict[str, Any]] = []
    for (filename, lineno, funcname), (cc, nc, tt, ct, _callers) in stats.stats.items():
        rows.append(
            {
                "function": f"{filename}:{lineno}:{funcname}",
                "primitive_calls": cc,
                "total_calls": nc,
                "tottime_s": round(tt, 6),
                "cumtime_s": round(ct, 6),
            }
        )
    rows.sort(key=lambda r: (-r["cumtime_s"], -r["tottime_s"], r["function"]))

    return {
        "diagnostic_only": True,
        "input_segment_count": len(segments),
        "wall_count": len(walls),
        "junction_count": len(rekeyed_junctions),
        "relationship_count": len(rels),
        "stage_timings_s": {
            "stage_a_wall_graph": round(t1 - t0, 6),
            "w3_junction_classification": round(t2 - t1, 6),
            "w4_wall_assembly": round(t3 - t2, 6),
            "total": round(t3 - t0, 6),
        },
        "peak_traced_memory_mb": round(peak_bytes / (1024 * 1024), 3),
        "parity_sha256": parity_sha256,
        "top_hotspots": rows[:top_n],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grid-x", type=int, default=16)
    parser.add_argument("--grid-y", type=int, default=10)
    parser.add_argument("--hatch", type=int, default=10)
    parser.add_argument("--top", type=int, default=20)
    args = parser.parse_args(argv)
    segs = build_synthetic_cad_plan(args.grid_x, args.grid_y, args.hatch)
    report = profile_geometry_stages(segs, top_n=args.top)
    sys.stdout.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
