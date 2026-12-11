"""Measure one layered CAD floor plan (shadow review report; nothing is published).

    python -m tools.measure_layered_plan --pdf plan.pdf --page 3 --output report.json
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path


def document_door_head_mm(payload: bytes) -> float | None:
    """The document's own joinery head-height note, through the existing authority."""
    import fitz

    from pb_document_joinery_head_height_authority import DocumentJoineryHeadHeightProducer
    from pb_source_visibility_authority import SourceVisibilityProducer

    with fitz.open(stream=payload, filetype="pdf") as doc:
        pages = [str(n) for n, page in enumerate(doc, 1) if "JOINERY HEIGHT" in " ".join(page.get_text().upper().split())]
    if not pages:
        return None
    source = SourceVisibilityProducer(producer_method="layered-plan-measurement", producer_version="1.0.0")
    digest = sha256(payload).hexdigest()
    published = source.ingest_native_pdf_bytes(
        document_id=f"live-source:{digest[:32]}", source_bytes=payload,
        source_locator="memory://layered-plan-measurement.pdf", page_ids=tuple(pages))
    result = DocumentJoineryHeadHeightProducer.from_source_visibility_producer(source).publish_revision(
        published.revision.revision_id)
    return None if result.evidence is None else float(result.evidence.head_height_mm)


def main() -> int:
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
