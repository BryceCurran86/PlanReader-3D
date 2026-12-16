"""Targeted tests for Phase 5 production integration and 11-stage ordering (AG25)."""
from __future__ import annotations

from hashlib import sha256
from types import SimpleNamespace

import fitz

import pb_geometry_fixed_wall_pipeline as fixed


EXPECTED_11_STAGES = [
    "1_select_drawing_pages",
    "2_remove_nonstructural_from_geometry",
    "3_trace_external_walls",
    "4_trace_internal_walls_and_match_hashes",
    "5_lock_structural_wall_inventory",
    "6_identify_and_authenticate_openings",
    "7_close_and_classify_physical_rooms",
    "8_apply_authenticated_dimensions_and_heights",
    "9_identify_materials_and_finish_boundaries",
    "10_calculate_floor_ceiling_and_wall_quantities",
    "11_validate_and_release_verified_measurements",
]


def test_ag25_ordered_pipeline_executes_all_11_stages_and_preserves_review_gates(tmp_path, monkeypatch):
    import pb_geometry_approved_interior as interior
    import pb_new_source_modality_router as router
    import pb_new_source_trace_preview as preview
    import pb_source_floor_plan_page_scope as scope

    pdf = tmp_path / "house.pdf"
    with fitz.open() as doc:
        p0 = doc.new_page()
        p0.insert_text((50, 50), "FSL 68560")
        p0.insert_text((50, 70), "JL 70660")
        p0.insert_text((50, 90), "TP 71150")
        p0.insert_text((50, 110), "VINYL")
        doc.save(pdf)

    decisions = [
        SimpleNamespace(
            page_index=0,
            classification=scope.FLOOR_PLAN,
            is_mixed_sheet=False,
            sheet_role="floor_plan",
            title="FLOOR PLAN",
            view_types=("floor_plan",),
            viewport_types=(),
        )
    ]
    monkeypatch.setattr(scope, "classify_source_floor_plan_pages", lambda *a, **k: SimpleNamespace(decisions=decisions))
    monkeypatch.setattr(router, "classify_source_page_modality", lambda *a, **k: SimpleNamespace(route="tiled_raster_underlay"))
    digest = sha256(pdf.read_bytes()).hexdigest()

    def fake_preview(*a, **k):
        return (
            {
                "source_sha256": digest,
                "page_index": 0,
                "dimension_reference_stage": {
                    "scale": {"status": "CONSENSUS", "mm_per_pt": 100.0},
                    "figures": [{"value_mm": 3500, "bbox_pdf_pts": [0, 0, 10, 10]}],
                    "reference_lines": [{"id": "r1"}],
                },
                "raster_ordered_geometry_review": {
                    "status": "CANDIDATE",
                    "stage_order": ["raster_review"],
                    "openings": [
                        {
                            "opening_id": "op-1",
                            "kind": "hinged",
                            "label": "870",
                            "width_mm": 870.0,
                            "bounds_pdf_pts": [10.0, 10.0, 18.7, 11.0],
                        }
                    ],
                    "rejected_openings": [],
                    "regions": [
                        {
                            "region_id": "reg-1",
                            "display_name": "BED 1",
                            "role": "named_region",
                            "polygon_pdf_pts": [(10.0, 10.0), (50.0, 10.0), (50.0, 50.0), (10.0, 50.0)],
                        }
                    ],
                    "unbound_labels": [],
                },
            },
            None,
        )

    monkeypatch.setattr(preview, "source_native_trace_preview", fake_preview)
    monkeypatch.setattr(interior, "trace_approved_interior", lambda *a, **k: (_ for _ in ()).throw(AssertionError("native called")))

    report = fixed.run_ordered_geometry(pdf, expected_source_sha256=digest)
    page = report["pages"][0]
    assert page["ordered_pipeline_stages"] == EXPECTED_11_STAGES
    assert page["dimension_authority"]["authority_status"] == "AUTHENTICATED"
    assert page["opening_completeness_audit"]["admitted_count"] == 1
    assert page["heights_evidence"]["plate_height_mm"] == 2590.0
    assert page["heights_evidence"]["joinery_head_height_mm"] == 2100.0
    assert page["measurements"]["status"] == "COMPUTED"
    assert page["measurements"]["wall_measurements"]["status"] == "COMPUTED"
    assert page["quantity_authorized"] is False
    assert page["commercial_publishable"] is False
