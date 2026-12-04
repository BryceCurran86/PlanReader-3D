#!/usr/bin/env python3
"""Controlled local performance & parity benchmark for the PDF-to-VR source plan pipeline.

Measures repeatable wall-clock timings, peak Python memory (``tracemalloc``),
per-stage latency breakdown, and exact deterministic output-hash parity across
repetitions on any user-supplied local architectural PDFs. Strictly read-only
and never uploads or commits private source drawings.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
import time
import tracemalloc
from collections.abc import Sequence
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


def benchmark_pdf(
    pdf_path: Path,
    *,
    repeats: int = 3,
    scale_ratio: float | None = None,
    nominal_height_m: float | None = None,
) -> dict[str, Any]:
    if not pdf_path.is_file():
        raise FileNotFoundError(f"benchmark_pdf_not_found:{pdf_path}")
    pdf_bytes = pdf_path.read_bytes()
    source_sha = hashlib.sha256(pdf_bytes).hexdigest()

    stage_runs: list[dict[str, float]] = []
    output_hashes: list[str] = []
    peak_kb_runs: list[float] = []
    last_inv: dict[str, Any] = {}

    for _ in range(max(1, repeats)):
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
        _cur, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        inv = extracted.inventory_summary()
        last_inv = inv
        payload = json.dumps(
            {
                "inventory": inv,
                "review_wall_count": len(review.get("objects", [])),
                "design_wall_count": len(design["geometry"]["walls"]) if design else None,
                "design_ceiling_count": len(design["geometry"]["ceilings"]) if design else None,
                "sheet_count": len(sheets),
                "storey_count": len(pages),
            },
            sort_keys=True,
        )
        output_hashes.append(hashlib.sha256(payload.encode("utf-8")).hexdigest())
        peak_kb_runs.append(round(peak / 1024.0, 1))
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
        "median_total_s": round(statistics.median(totals), 4),
        "min_total_s": round(min(totals), 4),
        "max_total_s": round(max(totals), 4),
        "median_extract_geometry_s": round(statistics.median(extracts), 4),
        "peak_memory_kb_max": max(peak_kb_runs),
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
    parser.add_argument("--nominal-height-m", type=float, default=2.4, help="Nominal height for design copy if PDF has none")
    args = parser.parse_args(argv)

    results = [
        benchmark_pdf(p, repeats=args.repeats, scale_ratio=args.scale_ratio, nominal_height_m=args.nominal_height_m)
        for p in args.pdf
    ]
    print(json.dumps({"results": results}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
