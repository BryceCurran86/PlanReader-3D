"""Geometry-only entry point: classify the full original PDF, then trace floor plans.
No quantity, finish, price or VR consumer is invoked. Canonical candidates remain
candidates; dimension review is not yet a corrected-geometry receipt.
"""
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
import json

import fitz
from pb_source_floor_plan_page_scope import classify_source_floor_plan_pages, FLOOR_PLAN, NOT_FLOOR_PLAN
from pb_canonical_source_trace_runtime import trace_canonical_source_page


def trace_structural_document(pdf_path, output_dir):
    """Select structural pages automatically; retain each page's original frame."""
    source = Path(pdf_path)
    output = Path(output_dir)
    payload = source.read_bytes()
    digest = sha256(payload).hexdigest()
    with fitz.open(stream=payload, filetype="pdf") as doc:
        scope = classify_source_floor_plan_pages(
            doc, range(len(doc)), allow_corroborated_ocr_titles=True)
    output.mkdir(parents=True, exist_ok=True)
    report = {
        "source_sha256": digest,
        "page_decisions": [asdict(d) for d in scope.decisions],
        "selected_pages": [d.page_index + 1 for d in scope.decisions
                           if d.classification == FLOOR_PLAN],
        "evidence_only_pages": [d.page_index + 1 for d in scope.decisions
                                if d.classification == NOT_FLOOR_PLAN],
        "unresolved_pages": [d.page_index + 1 for d in scope.decisions
                             if d.classification not in {FLOOR_PLAN, NOT_FLOOR_PLAN}],
        "pages": [],
        "quantity_authorized": False,
        "commercial_publishable": False,
    }
    for decision in scope.decisions:
        if decision.classification != FLOOR_PLAN:
            continue
        # A mixed drawing needs independently isolated plan viewports.
        # Until supplied, do not trace the other views as structure.
        if decision.is_mixed_sheet and ((set(decision.view_types) |
                set(decision.viewport_types)) - {"floor_plan", "legend"}):
            report["pages"].append({"page": decision.page_index + 1,
                "status": "ABSTAINED", "reason": "mixed_sheet_plan_viewport_not_isolated"})
            continue
        page = decision.page_index + 1
        try:
            trace = trace_canonical_source_page(source, decision.page_index,
                expected_source_sha256=digest, include_preview_png=True)
        except (ValueError, RuntimeError, OSError) as exc:
            report["pages"].append({"page": page, "status": "ABSTAINED",
                                    "reason": str(exc)})
            continue
        model = trace.model
        dims = trace.summary.get("dimension_reference_stage")
        # The existing dimension stage authenticates companion registration.
        # Record where the actual dimension evidence came from, separately
        # from the page supplying the canonical structural linework.
        dimension_pages = set()
        if dims and dims.get("status") == "CANDIDATE":
            for line in dims.get("reference_lines", ()):
                if line.get("status") != "FACE_BOUND":
                    continue
                sources = line.get("companion_page_indices", ())
                if sources:
                    dimension_pages.update(i + 1 for i in sources)
                else:
                    dimension_pages.add(page)
            for registration in dims.get("companion_registrations", ()):
                if registration.get("status") == "REGISTERED" and (
                    registration.get("figures_on_traced_faces", 0)
                    or registration.get("ticks_on_traced_faces", 0)
                ):
                    dimension_pages.add(registration["companion_page_index"] + 1)
        stem = output / f"page-{page:03d}"
        stem.with_suffix(".json").write_text(json.dumps({
            "model": model, "dimension_reference_stage": dims,
            "unresolved_wall_gap_count": trace.summary.get("unresolved_wall_gap_count")
        }, indent=2, allow_nan=False), encoding="utf-8")
        if trace.preview_png is not None:
            stem.with_suffix(".png").write_bytes(trace.preview_png)
        report["pages"].append({"page": page, "status": "CANDIDATE",
            "exterior_status": model["exterior"]["status"],
            "wall_candidates": len(model["walls"]),
            "opening_closures": len(model["openings"]),
            "closed_room_candidates": sum(r["status"] == "candidate" for r in model["rooms"]),
            "unresolved_wall_gap_count": trace.summary.get("unresolved_wall_gap_count"),
            "dimension_status": dims.get("status") if dims else "UNAVAILABLE",
            "selected_dimension_pages": sorted(dimension_pages),
            "hash_corrected_room_closure_verified": False})
    if sha256(source.read_bytes()).hexdigest() != digest:
        raise RuntimeError("original PDF changed during trace")
    report["status"] = "CANDIDATE" if any(
        p["status"] == "CANDIDATE" for p in report["pages"]) else "ABSTAINED"
    (output / "geometry-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf")
    parser.add_argument("output_dir")
    args = parser.parse_args()
    print(json.dumps(trace_structural_document(args.pdf, args.output_dir), indent=2))
