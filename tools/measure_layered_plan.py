"""Measure one layered CAD floor plan (shadow review report; nothing is published).

    python -m tools.measure_layered_plan --pdf plan.pdf --page 3 --output report.json
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path


def main() -> int:
    from pb_document_door_head import document_door_head_mm
    from pb_layered_plan_measurement_shadow import measure_layered_plan

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--page", type=int, required=True, help="1-based page number")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    payload = args.pdf.read_bytes()
    door_head = document_door_head_mm(payload)
    report = {"source_sha256": sha256(payload).hexdigest(), "door_head_mm": door_head,
              **measure_layered_plan(payload, args.page, door_head_mm=door_head).to_dict()}
    args.output.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({k: report.get(k) for k in ("status", "reason", "door_head_mm", "ceiling_height_mm", "wall_run_m",
                                                  "enclosed_m2", "printed_area_checks", "unmatched_labels", "totals")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
