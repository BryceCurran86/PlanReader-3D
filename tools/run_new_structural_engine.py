"""Minimal source-native structural engine runner; no benchmark or commercial pathway.

Usage: python tools/run_new_structural_engine.py original.pdf --page-index 2 --output-dir trace-output
Page indices are zero-based. Page selection remains an explicit input until
automatic floor-plan page selection has been independently authenticated.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from pb_canonical_source_trace_runtime import trace_canonical_source_page


def run(pdf: Path, page_index: int, output_dir: Path) -> dict:
    trace = trace_canonical_source_page(
        pdf, page_index,
        source_owned_doorway_chord_closures=True,
        include_preview_png=True,
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "trace_model.json").write_text(
        json.dumps(trace.model, indent=2, sort_keys=True), encoding="utf-8"
    )
    (output_dir / "trace_summary.json").write_text(
        json.dumps(trace.summary, indent=2, sort_keys=True, default=str),
        encoding="utf-8",
    )
    if trace.preview_png is not None:
        (output_dir / "trace_preview.png").write_bytes(trace.preview_png)
    receipt = trace.receipt()
    receipt["page_selection"] = "explicit_unverified"
    receipt["dimension_reference_stage"] = "included_in_canonical_trace"
    receipt["topology_only"] = True
    (output_dir / "receipt.json").write_text(
        json.dumps(receipt, indent=2, sort_keys=True), encoding="utf-8"
    )
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--page-index", type=int, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.pdf, args.page_index, args.output_dir), indent=2))


if __name__ == "__main__":
    main()
