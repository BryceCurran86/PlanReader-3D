"""Targeted tests for Phase 3 room geometry and dimensions (AG36-AG40)."""
from __future__ import annotations

from pb_residential_room_geometry import (
    audit_complete_space_accounting,
    authenticate_multi_sheet_alignment,
    reconcile_wall_faces,
)


def test_ag37_wall_face_reconciliation():
    rec = reconcile_wall_faces(
        nominal_internal_thickness_mm=90.0,
        nominal_external_thickness_mm=240.0,
        plasterboard_lining_mm=10.0,
        wall_inventory_sha256="sha-locked",
    )
    assert rec["status"] == "RECONCILED"
    assert rec["internal_wall"]["centreline_to_structural_face_mm"] == 45.0
    assert rec["internal_wall"]["centreline_to_finished_face_mm"] == 55.0
    assert rec["internal_wall"]["total_finished_thickness_mm"] == 110.0
    assert rec["external_wall"]["centreline_to_external_face_mm"] == 120.0
    assert rec["wall_inventory_unchanged"] is True

    abstained = reconcile_wall_faces(nominal_internal_thickness_mm=None)
    assert abstained["status"] == "ABSTAINED"


def test_ag38_ag39_complete_space_accounting_and_complex_rooms():
    # L-shaped ensuite, open-plan living with internal island hole, WC, robe, pantry, unresolved narrow void
    l_shape = [(0, 0), (40, 0), (40, 20), (20, 20), (20, 40), (0, 40)]
    outer_living = [(0, 0), (100, 0), (100, 80), (0, 80)]
    island_hole = [(40, 30), (60, 30), (60, 50), (40, 50)]
    rect = [(0, 0), (20, 0), (20, 20), (0, 20)]

    regions = [
        {"region_id": "r1", "display_name": "ENS.", "role": "named_region", "labels": ["ENS."], "polygon_pdf_pts": l_shape},
        {"region_id": "r2", "display_name": "KITCHEN / DINING / LIVING", "role": "named_region", "labels": ["KITCHEN", "DINING", "LIVING"], "polygon_pdf_pts": outer_living, "interior_hole_rings_pdf_pts": [island_hole]},
        {"region_id": "r3", "display_name": "WC", "role": "named_region", "labels": ["WC"], "polygon_pdf_pts": rect},
        {"region_id": "r4", "display_name": "ROBE", "role": "named_region", "labels": ["ROBE"], "polygon_pdf_pts": rect},
        {"region_id": "r5", "display_name": "PANTRY", "role": "named_region", "labels": ["PANTRY"], "polygon_pdf_pts": rect},
        {"region_id": "r6", "display_name": "Narrow residual — review", "role": "narrow_void_review", "labels": [], "polygon_pdf_pts": rect},
    ]
    audit = audit_complete_space_accounting(regions, mm_per_pt=100.0)
    assert audit["total_enclosed_regions"] == 6
    assert audit["accounted_regions"] == 6
    assert audit["unresolved_region_count"] == 1
    assert audit["unresolved_region_ids"] == ["r6"]
    assert audit["artificial_partitions_invented"] is False
    assert audit["counts_by_space_class"]["wet_area"] == 1
    assert audit["counts_by_space_class"]["living_open_plan"] == 1
    assert audit["counts_by_space_class"]["wc_toilet"] == 1
    assert audit["counts_by_space_class"]["robe_storage"] == 1
    assert audit["counts_by_space_class"]["pantry"] == 1
    assert audit["complex_geometry_counts"]["l_shaped_or_recessed"] == 1
    assert audit["complex_geometry_counts"]["with_internal_holes"] == 1
    assert audit["complex_geometry_counts"]["shared_open_plan_spaces"] == 1


def test_ag40_multi_sheet_alignment():
    reg = {
        "sheets": [
            {"page_index": 2, "title": "FLOOR PLAN", "printed_scales": [100]},
            {"page_index": 3, "title": "ELEVATIONS", "printed_scales": [100]},
            {"page_index": 6, "title": "SECTION VIEW", "printed_scales": [100]},
        ],
        "cross_sheet_links": [
            {
                "floor_plan_page_index": 2,
                "target_page_index": 3,
                "target_role": "elevation",
                "evidence_basis": ["same_verified_document_sha256", "shared_printed_scale", "target_sheet_datum_levels_present"],
                "shared_scales": [100],
                "shared_opening_codes": ["2127 STACKER"],
            },
            {
                "floor_plan_page_index": 2,
                "target_page_index": 6,
                "target_role": "section",
                "evidence_basis": ["same_verified_document_sha256", "shared_printed_scale", "section_sheet_identified"],
                "shared_scales": [100],
                "shared_section_refs": ["A-A"],
            },
        ],
    }
    aligned = authenticate_multi_sheet_alignment(reg, floor_plan_page_index=2)
    assert aligned["status"] == "ALIGNED_EVIDENCE"
    assert aligned["linked_sheet_count"] == 2
    assert aligned["scale_aligned_count"] == 2
    assert aligned["datum_aligned_count"] == 1
    assert aligned["reference_aligned_count"] == 2
    assert aligned["spatial_coordinate_transform_authenticated"] is False
