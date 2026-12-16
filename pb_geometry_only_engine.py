"""Legacy diagnostic entry point: classify the full original PDF, then trace floor plans.
For the residential ordered app/CLI controller use pb_geometry_fixed_wall_pipeline.
This diagnostic purposely retains its independent exterior checkpoint and does
not select the tiled-raster ordered review route.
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


def render_hash_markout(model, correction):
    """Clean, colour-coded candidate geometry in the original native frame."""
    from pb_dimension_referenced_room_stage import ring_colour
    frame = model["native_page_frame"]
    with fitz.open() as doc:
        page = doc.new_page(width=frame["native_width"], height=frame["native_height"])
        page.set_rotation(frame["rotation"])
        def draw(row, colour, fill):
            shape = page.new_shape()
            for ring in [row["polygon_pdf_pts"], *row.get("interior_hole_rings_pdf_pts", ())]:
                pts = [fitz.Point(*p) for p in ring]
                if len(pts) >= 3:
                    shape.draw_polyline(pts + [pts[0]])
            shape.finish(color=colour, fill=fill, width=0.45, even_odd=True)
            shape.commit()
        for room in correction["rooms"]:
            rgb = ring_colour(room["source_room_id"])
            draw(room, rgb, tuple(0.65+0.35*v for v in rgb) if room["status"] == "candidate" else None)
        for wall in [*correction["walls"], *correction["fills"]]:
            draw(wall, (0.12,0.12,0.12), (0.12,0.12,0.12))
        for opening in model["openings"]:
            page.draw_rect(fitz.Rect(*opening["bounds_pdf_pts"]), color=(0.15,0.45,0.85), width=0.75)
        return page.get_pixmap(matrix=fitz.Matrix(2,2), alpha=False).tobytes("png")


def trace_structural_document(pdf_path, output_dir, *, exterior_only=False):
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
            if exterior_only:
                from pb_new_source_trace_preview import source_native_trace_preview
                exterior, png = source_native_trace_preview(source, decision.page_index,
                    exterior_only=True, include_preview_png=True)
                stem = output / f"page-{page:03d}-exterior"
                stem.with_suffix(".json").write_text(json.dumps(exterior, indent=2, allow_nan=False), encoding="utf-8")
                if png is not None:
                    stem.with_suffix(".png").write_bytes(png)
                report["pages"].append({"page": page, "status": exterior["status"],
                    "reason": exterior["reason"], "interior_tracing_allowed": exterior["interior_tracing_allowed"],
                    "native_preflight_status": exterior["native_preflight_status"]})
                continue
            trace = trace_canonical_source_page(source, decision.page_index,
                expected_source_sha256=digest, include_preview_png=True,
                hash_geometry_correction=True, require_exterior_checkpoint=True)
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
        correction = trace.summary.get("hash_corrected_geometry")
        stem = output / f"page-{page:03d}"
        stem.with_suffix(".json").write_text(json.dumps({
            "model": model, "dimension_reference_stage": dims,
            "hash_corrected_geometry": correction,
            "unresolved_wall_gap_count": trace.summary.get("unresolved_wall_gap_count")
        }, indent=2, allow_nan=False), encoding="utf-8")
        if trace.preview_png is not None:
            stem.with_suffix(".png").write_bytes(trace.preview_png)
        if correction and correction.get("status") == "CANDIDATE":
            stem.with_name(stem.name + "-hash-corrected").with_suffix(".png").write_bytes(
                render_hash_markout(model, correction))
        report["pages"].append({"page": page, "status": "CANDIDATE",
            "exterior_status": model["exterior"]["status"],
            "wall_candidates": len(model["walls"]),
            "opening_closures": len(model["openings"]),
            "closed_room_candidates": sum(r["status"] == "candidate" for r in model["rooms"]),
            "unresolved_wall_gap_count": trace.summary.get("unresolved_wall_gap_count"),
            "dimension_status": dims.get("status") if dims else "UNAVAILABLE",
            "selected_dimension_pages": sorted(dimension_pages),
            "hash_geometry_status": correction.get("status") if correction else "UNAVAILABLE",
            "hash_geometry_reason": correction.get("reason") if correction else None,
            "hash_corrected_room_closure_verified": False})
    if sha256(source.read_bytes()).hexdigest() != digest:
        raise RuntimeError("original PDF changed during trace")
    report["status"] = "CANDIDATE" if any(
        p["status"] == "CANDIDATE" for p in report["pages"]) else "ABSTAINED"
    # Return the same JSON-compatible report that is persisted on disk.
    report = json.loads(json.dumps(report, allow_nan=False))
    (output / "geometry-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf")
    parser.add_argument("output_dir")
    parser.add_argument("--include-interior", action="store_true",
                        help="Only trace rooms after the exterior checkpoint passes")
    args = parser.parse_args()
    print(json.dumps(trace_structural_document(args.pdf, args.output_dir,
                      exterior_only=not args.include_interior), indent=2))
