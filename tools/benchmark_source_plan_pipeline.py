#!/usr/bin/env python3
"""Controlled local performance & parity benchmark for the PDF-to-VR source plan pipeline.

Measures repeatable wall-clock timings, peak Python memory (``tracemalloc``),
per-stage latency breakdown, and exact deterministic output-hash parity across
repetitions on any user-supplied local architectural PDFs. Strictly read-only
and never uploads or commits private source drawings.
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import statistics
import sys
import time
import tracemalloc
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from pb_vr_source_plan_scene_builder import (
    build_editable_vr_design_copy,
    classify_pdf_sheets,
    discover_all_floor_plan_pages,
    export_source_plan_review_scene,
    extract_documented_vertical_evidence,
    extract_source_plan_geometry,
)


def canonical_payload(value: Any) -> Any:
    """JSON-safe canonical form of pipeline output, keeping every coordinate, identity and label.

    Dataclasses become field mappings, mappings get sorted string keys, tuples/lists/sets become lists
    (sets sorted) and floats are rounded to 1e-6 so a geometry change of a micron or more alters the hash.
    """
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: canonical_payload(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, Mapping):
        return {str(k): canonical_payload(v) for k, v in value.items()}
    if isinstance(value, (set, frozenset)):
        return sorted((canonical_payload(v) for v in value), key=lambda v: json.dumps(v, sort_keys=True))
    if isinstance(value, (list, tuple)):
        return [canonical_payload(v) for v in value]
    if isinstance(value, bool) or value is None or isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            return repr(value)
        r = round(value, 6)
        return 0.0 if r == 0 else r
    return repr(value)


def output_fingerprint(components: Mapping[str, Any]) -> tuple[str, dict[str, str]]:
    """Overall and per-component SHA-256 over the full canonical outputs (not just object counts)."""
    parts = {
        name: hashlib.sha256(json.dumps(canonical_payload(v), sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        for name, v in components.items()
    }
    overall = hashlib.sha256(json.dumps(parts, sort_keys=True).encode("utf-8")).hexdigest()
    return overall, parts


def benchmark_pdf(
    pdf_path: Path,
    *,
    repeats: int = 3,
    scale_ratio: float | None = None,
    nominal_height_m: float | None = None,
    measure_memory: bool = True,
) -> dict[str, Any]:
    """Time ``repeats`` untraced runs; peak memory comes from one extra ``tracemalloc`` run.

    ``tracemalloc`` hooks every allocation and slowed the 3Laurel extraction about 8x when it was
    active during the timed runs, so it is kept out of them. Every run, traced or not, is hashed
    for output parity.
    """
    if not pdf_path.is_file():
        raise FileNotFoundError(f"benchmark_pdf_not_found:{pdf_path}")
    pdf_bytes = pdf_path.read_bytes()
    source_sha = hashlib.sha256(pdf_bytes).hexdigest()

    stage_runs: list[dict[str, float]] = []
    output_hashes: list[str] = []
    component_hash_runs: list[dict[str, str]] = []
    peak_kb_runs: list[float] = []
    last_inv: dict[str, Any] = {}

    timed_runs = max(1, repeats)
    for run_index in range(timed_runs + (1 if measure_memory else 0)):
        traced = run_index >= timed_runs
        if traced:
            tracemalloc.start()
        t0 = time.perf_counter()
        sheets = classify_pdf_sheets(pdf_path)
        t1 = time.perf_counter()
        pages = discover_all_floor_plan_pages(pdf_path)
        t2 = time.perf_counter()
        _ve = extract_documented_vertical_evidence(pdf_bytes)
        t3 = time.perf_counter()
        extracted = extract_source_plan_geometry(pdf_path, scale_ratio=scale_ratio)
        t4 = time.perf_counter()
        review = export_source_plan_review_scene(extracted)
        ve = extracted.vertical_evidence
        nh = nominal_height_m if (ve.wall_height_m is None or ve.wall_height_authority == "unknown_height") else None
        design = (
            build_editable_vr_design_copy(
                review,
                extracted,
                user_confirmed_nominal_wall_height_m=nh,
                user_confirmed_nominal_ceiling_height_m=nh,
            )
            if (nh is not None or (ve.wall_height_m is not None and ve.wall_height_authority != "unknown_height"))
            else None
        )
        t5 = time.perf_counter()
        if traced:
            _cur, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            peak_kb_runs.append(round(peak / 1024.0, 1))

        inv = extracted.inventory_summary()
        last_inv = inv
        overall, parts = output_fingerprint(
            {
                "sheets": sheets,
                "storeys": pages,
                "vertical_evidence": _ve,
                "extracted_geometry": extracted,
                "review_scene": review,
                "design_copy": design,
            }
        )
        output_hashes.append(overall)
        component_hash_runs.append(parts)
        if traced:
            continue
        stage_runs.append(
            {
                "classify_sheets_s": round(t1 - t0, 4),
                "discover_storeys_s": round(t2 - t1, 4),
                "vertical_evidence_s": round(t3 - t2, 4),
                "extract_geometry_s": round(t4 - t3, 4),
                "vr_export_s": round(t5 - t4, 4),
                "total_s": round(t5 - t0, 4),
            }
        )

    totals = [r["total_s"] for r in stage_runs]
    extracts = [r["extract_geometry_s"] for r in stage_runs]
    return {
        "file_name": pdf_path.name,
        "source_sha256_prefix": source_sha[:12],
        "repeats": len(stage_runs),
        "deterministic_output_parity": len(set(output_hashes)) == 1,
        "output_sha256_prefix": output_hashes[0][:12],
        "output_fingerprint_basis": "canonical_full_outputs_1e-6",
        "component_sha256_prefix": {k: v[:12] for k, v in component_hash_runs[0].items()},
        "nondeterministic_components": sorted(
            k for k in component_hash_runs[0] if len({run[k] for run in component_hash_runs}) > 1
        ),
        "median_total_s": round(statistics.median(totals), 4),
        "min_total_s": round(min(totals), 4),
        "max_total_s": round(max(totals), 4),
        "median_extract_geometry_s": round(statistics.median(extracts), 4),
        "peak_memory_kb_max": max(peak_kb_runs) if peak_kb_runs else None,
        "timing_basis": "untraced_runs_memory_measured_separately",
        "stage_runs": stage_runs,
        "summary": {
            "page_index": last_inv.get("page_index"),
            "scale_ratio": last_inv.get("scale_ratio"),
            "scale_authority": last_inv.get("scale_authority"),
            "wall_count": last_inv.get("wall_count"),
            "opening_count": last_inv.get("opening_count"),
            "internal_room_count": last_inv.get("internal_room_count"),
            "internal_room_area_m2": last_inv.get("internal_room_area_m2"),
            "simplification_delta_m2": last_inv.get("simplification_delta_m2"),
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--pdf", action="append", required=True, type=Path, help="Local architectural PDF path (repeatable)")
    parser.add_argument("--repeats", type=int, default=2, help="Controlled repetitions per PDF")
    parser.add_argument("--scale-ratio", type=float, default=None, help="Optional explicit 1:N scale override")
    parser.add_argument("--no-memory", action="store_true", help="Skip the separate tracemalloc run")
    parser.add_argument("--nominal-height-m", type=float, default=2.4, help="Nominal height for design copy if PDF has none")
    args = parser.parse_args(argv)

    results = [
        benchmark_pdf(
            p,
            repeats=args.repeats,
            scale_ratio=args.scale_ratio,
            nominal_height_m=args.nominal_height_m,
            measure_memory=not args.no_memory,
        )
        for p in args.pdf
    ]
    print(json.dumps({"results": results}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
