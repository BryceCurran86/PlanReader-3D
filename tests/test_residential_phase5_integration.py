"""Targeted tests for Phase 5 production integration and 11-stage ordering (AG25)."""
from __future__ import annotations

from hashlib import sha256
from types import SimpleNamespace

import fitz

import pb_geometry_fixed_wall_pipeline as fixed


from pb_residential_candidate_review import REVIEW_EVIDENCE_STAGES


def test_ag25_ordered_pipeline_executes_review_stages_and_preserves_authority_gates(tmp_path, monkeypatch):
    import pb_geometry_approved_interior as interior
    import pb_new_source_modality_router as router
    import pb_new_source_trace_preview as preview
    import pb_source_floor_plan_page_scope as scope

    pdf = tmp_path / "house.pdf"
    with fitz.open() as doc:
        p0 = doc.new_page()
        p0.insert_text((50, 50), "VINYL")
        p1=doc.new_page()
        p1.insert_text((50, 50), "FSL 68560")
        p1.insert_text((50, 70), "JL 70660")
        p1.insert_text((50, 90), "TP 71150")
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
        ),
        SimpleNamespace(page_index=1,classification=scope.NOT_FLOOR_PLAN,is_mixed_sheet=False,
                        sheet_role="elevation",title="ELEVATIONS",view_types=("elevation",),viewport_types=()),
    ]
    monkeypatch.setattr(scope, "classify_source_floor_plan_pages", lambda *a, **k: SimpleNamespace(decisions=decisions))
    monkeypatch.setattr(router, "classify_source_page_modality", lambda *a, **k: SimpleNamespace(route="tiled_raster_underlay"))
    digest = sha256(pdf.read_bytes()).hexdigest()

    def fake_preview(*a, **k):
        stage_order=list(fixed.PRODUCER_STAGES["tiled_raster_underlay"])
        for stage in stage_order:
            k["raster_review_progress"](stage)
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
                    "stage_order": stage_order,
                    "wall_inventory_sha256": "a"*64,
                    "quantity_authorized": False,
                    "commercial_publishable": False,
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
    assert page["pipeline_receipt"]["completed_review_stages"]==list(fixed.REVIEW_STAGES)
    sidecar=page["residential_review"]
    assert sidecar["completed_review_evidence_stages"]==list(REVIEW_EVIDENCE_STAGES)
    assert sidecar["dimension_authority"]["scale_consensus_review"] is True
    assert sidecar["dimension_authority"]["authority_status"] == "REVIEW_CANDIDATE"
    assert sidecar["dimension_authority"]["physical_dimension_authority"] is False
    assert sidecar["opening_completeness_audit"]["admitted_count"]==1
    assert not sidecar["opening_completeness_audit"]["openings"][0]["host_authenticated"]
    assert sidecar["heights_evidence"]["plate_height_mm"]==2590.0
    assert sidecar["heights_evidence"]["joinery_head_height_mm"]==2100.0
    assert sidecar["heights_evidence"]["ceiling_height_mm"] is None
    assert sidecar["measurements"]["status"]=="REVIEW_CANDIDATE"
    assert sidecar["measurements"]["floor_measurements"][0]["raw_polygon_area_m2"]==16.0
    assert sidecar["measurements"]["floor_measurements"][0]["finished_installation_area_m2"] is None
    assert sidecar["measurements"]["wall_measurements"]["status"]=="ABSTAINED_NO_AUTHENTICATED_WALL_HEIGHT"
    assert sidecar["measurements"]["total_ceiling_area_m2"] is None
    assert page["quantity_authorized"] is False
    assert page["commercial_publishable"] is False
    assert sidecar["quantity_authorized"] is False
    assert all(s["status"] in ("BLOCKED","DEFERRED") for s in page["pipeline_receipt"]["downstream_stages"])
