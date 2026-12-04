"""Source-free independent W2/W3/W4 benchmark, not original-source acceptance.

Run the identical script in clean baseline and candidate checkouts on the
same machine. Full typed output digests are independent of producer hashing.
"""
from __future__ import annotations

import argparse
from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from enum import Enum
import hashlib
import json
import math
import os
from importlib import metadata
from pathlib import Path
import platform
import statistics
import subprocess
import time
import tracemalloc


def _typed(value):
    if isinstance(value, Enum):
        return ["enum", type(value).__qualname__, _typed(value.value)]
    if value is None or type(value) in (bool, int, str):
        return [type(value).__name__, value]
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("nonfinite output cannot establish parity")
        return ["float", value.hex()]
    if is_dataclass(value) and not isinstance(value, type):
        return ["record", type(value).__qualname__,
                [[field.name, _typed(getattr(value, field.name))] for field in fields(value)]]
    if isinstance(value, Mapping):
        return ["mapping", [[_typed(key), _typed(item)] for key, item in value.items()]]
    if type(value) in (tuple, list):
        return [type(value).__name__, [_typed(item) for item in value]]
    if type(value) in (set, frozenset):
        return [type(value).__name__, sorted((_typed(item) for item in value), key=_encode)]
    raise TypeError("unsupported output type: " + type(value).__name__)


def _encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def exact_digest(value):
    return hashlib.sha256(_encode(_typed(value)).encode("utf-8")).hexdigest()


def synthetic_segments(style, rooms):
    if style not in ("strip", "partitioned") or type(rooms) is not int or not 1 <= rooms <= 128:
        raise ValueError("invalid synthetic plan")
    segments = []
    def line(x, y, xx, yy, width=1.0):
        segments.append(dict(id=f"s{len(segments)}", kind="line", x1=x, y1=y, x2=xx, y2=yy,
                             width=width, stroke=(0, 0, 0), fill=None, layer="", dashes=""))
    for i in range(rooms):
        x = i * 100.0
        if style == "strip":
            for offset in (0.0, 5.0):
                line(x, offset, x + 100, offset)
                line(x, 80 - offset, x + 100, 80 - offset)
                line(x + offset, 0, x + offset, 80)
        else:
            line(x, 0, x + 100, 0)
            line(x, 80, x + 100, 80)
            line(x, 0, x, 32)
            line(x, 42, x, 80)
            line(x + 50, 0, x + 50, 80)
            line(x, 40, x + 50, 40)
    line(rooms * 100.0, 0, rooms * 100.0, 80)
    return segments


def _run_once(segments, *, trace=False):
    from pb_wall_room_topology_stage_a import build_wall_graph_for_viewport
    from pb_wall_room_topology_junction_classifier import classify_junctions
    from pb_wall_room_topology_wall_assembly import assemble_wall_topology
    timings, memory = {}, {}
    def stage(name, fn):
        if trace:
            before, _ = tracemalloc.get_traced_memory()
            tracemalloc.reset_peak()
        start = time.perf_counter_ns()
        result = fn()
        timings[name] = time.perf_counter_ns() - start
        if trace:
            after, peak = tracemalloc.get_traced_memory()
            memory[name] = {"entry_bytes": before, "exit_bytes": after, "peak_bytes": peak}
        return result

    graph = stage("graph", lambda: build_wall_graph_for_viewport(segments))
    graph_digest = exact_digest(graph) if not trace else None
    junctions, relationships = stage("junctions", lambda: classify_junctions(
        graph, document_id="synthetic", page_id="page", viewport_id="viewport"))
    junction_digest = exact_digest((junctions, relationships)) if not trace else None
    walls, rekeyed = stage("assembly", lambda: assemble_wall_topology(
        graph, junctions, relationships, viewport_id="viewport"))
    digests = None if trace else {
        "graph": graph_digest,
        "junctions_and_relationships": junction_digest,
        "walls_and_rekeyed_junctions": exact_digest((walls, rekeyed)),
        "final_graph_and_all_records": exact_digest((graph, junctions, relationships, walls, rekeyed)),
    }
    return timings, memory, digests


def benchmark(style, rooms, repeats=3):
    if type(repeats) is not int or not 2 <= repeats <= 20:
        raise ValueError("repeats must be between 2 and 20")
    segments = synthetic_segments(style, rooms)
    input_digest = exact_digest(segments)
    _run_once(segments)  # warmup, excluded from timing
    if exact_digest(segments) != input_digest:
        raise ValueError("topology mutated benchmark inputs during warmup")
    samples = []
    expected = None
    for _ in range(repeats):
        timing, _, digests = _run_once(segments)
        if expected is not None and expected != digests:
            raise ValueError("nondeterministic topology output across repeated runs")
        expected = digests
        samples.append({**timing, "total": sum(timing.values())})
        if exact_digest(segments) != input_digest:
            raise ValueError("topology mutated benchmark inputs")
    if tracemalloc.is_tracing():
        raise RuntimeError("benchmark requires independent allocation tracing")
    tracemalloc.start()
    try:
        _, allocation, _ = _run_once(segments, trace=True)
    finally:
        tracemalloc.stop()
    if exact_digest(segments) != input_digest:
        raise ValueError("topology mutated benchmark inputs during tracing")
    return {
        "style": style, "rooms": rooms, "segment_count": len(segments),
        "input_sha256": input_digest, "output_sha256": expected,
        "samples_ns": samples,
        "median_ns": {key: statistics.median(row[key] for row in samples) for key in samples[0]},
        "python_traced_stage_memory": allocation,
        "process_private_peak_bytes": None,
    }


def compare_reports(before, after):
    """No speedup claim for unlike environments, inputs or changed output."""
    keys = ("schema", "script_sha256", "environment")
    if any(before[key] != after[key] for key in keys):
        raise ValueError("different benchmark protocol or environment")
    if len(before["cases"]) != len(after["cases"]) or not before["cases"]:
        raise ValueError("different benchmark case inventory")
    results = []
    for old, new in zip(before["cases"], after["cases"], strict=True):
        if any(old[key] != new[key] for key in ("style", "rooms", "input_sha256")):
            raise ValueError("different benchmark inputs")
        equal = old["output_sha256"] == new["output_sha256"]
        if old["median_ns"]["total"] <= 0 or new["median_ns"]["total"] <= 0:
            raise ValueError("invalid runtime")
        results.append({"style": old["style"], "full_output_parity": equal,
                        "speedup": old["median_ns"]["total"] / new["median_ns"]["total"] if equal else None})
    return {"cases": results, "all_output_parity": all(row["full_output_parity"] for row in results),
            "original_source_acceptance": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rooms", type=int, default=16)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--compare", nargs=2, type=Path)
    args = parser.parse_args(argv)
    if args.compare:
        report = compare_reports(*(json.loads(path.read_text(encoding="utf-8")) for path in args.compare))
        print(_encode(report))
        return 0 if report["all_output_parity"] else 2
    if any(os.environ.get(key) for key in (
        "PB_OWNER_NATIVE_PAGE_CACHE", "PB_OWNER_NATIVE_PAGE_CACHE_APP",
        "GPTMAX_W2_SHORT_SOURCE_AUDIT",
    )):
        raise ValueError("disable checkpoint and special audit controls for the cold-kernel benchmark")
    root = Path(__file__).resolve().parents[1]
    def git(*parts):
        return subprocess.check_output(("git", "-C", str(root), *parts), text=True).strip()
    if git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("tracked checkout must be clean")
    dependencies = {}
    for name in ("PyMuPDF", "numpy", "shapely", "opencv-python", "opencv-python-headless"):
        try:
            dependencies[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            dependencies[name] = None
    report = {
        "schema": "topology_exact_benchmark.v1",
        "app_head": git("rev-parse", "HEAD"),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "machine": platform.machine(), "processor": platform.processor(),
                        "cpu_count": os.cpu_count(), "python_hash_seed": os.environ.get("PYTHONHASHSEED"),
                        "dependencies": dependencies},
        "cases": [benchmark(style, args.rooms, args.repeats) for style in ("strip", "partitioned")],
        "original_source_acceptance": False,
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
