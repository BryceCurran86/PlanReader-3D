"""Targeted tests for the unified 9-trade building takeoff engine."""
from __future__ import annotations

import math

import pytest

from pb_unified_building_takeoff import build_unified_nine_trade_takeoff


def test_unified_nine_trade_takeoff_acknowledges_and_measures_all_9_trades():
    # Scale: 100 mm/pt -> 10 pt = 1.0 m
    # Bed 1 (4m x 4m = 16 m2), Bath (2m x 3m = 6 m2), Kitchen (4m x 4m = 16 m2), Robe (2m x 0.6m = 1.2 m2)
    regions = [
        {"region_id": "bed1", "display_name": "BED 1", "role": "named_region", "polygon_pdf_pts": [(0, 0), (40, 0), (40, 40), (0, 40)]},
        {"region_id": "bath", "display_name": "BATH", "role": "named_region", "polygon_pdf_pts": [(40, 0), (60, 0), (60, 30), (40, 30)]},
        {"region_id": "kit", "display_name": "KITCHEN", "role": "named_region", "polygon_pdf_pts": [(0, 40), (40, 40), (40, 80), (0, 80)]},
        {"region_id": "robe", "display_name": "ROBE", "role": "named_region", "polygon_pdf_pts": [(40, 30), (60, 30), (60, 36), (40, 36)]},
    ]
    openings = [
        {"opening_id": "d1", "opening_category": "hinged_door", "label": "870", "takeoff_width_mm": 870.0, "opening_height_mm": 2100.0, "opening_area_m2": round(0.87 * 2.1, 4), "wall_above_head_area_m2": round(0.87 * 0.49, 4), "bounds_pdf_pts": [39.5, 5.0, 40.5, 13.7]},
        {"opening_id": "w1", "opening_category": "window", "label": "1218 SGW", "takeoff_width_mm": 1800.0, "opening_height_mm": 1200.0, "opening_area_m2": round(1.8 * 1.2, 4), "wall_above_head_area_m2": round(1.8 * 0.49, 4), "glazing_type": "sliding_glass", "bounds_pdf_pts": [10.0, 0.0, 28.0, 1.0]},
        {"opening_id": "o1", "opening_category": "open_passage", "label": "2110 SQ. SET OPENING", "takeoff_width_mm": 1000.0, "opening_height_mm": 2100.0, "opening_area_m2": 2.1, "wall_above_head_area_m2": 0.49, "bounds_pdf_pts": [15.0, 39.5, 25.0, 40.5]},
    ]
    words = [
        (10.0, 10.0, 20.0, 14.0, "VINYL", 0, 0, 0),
        (45.0, 10.0, 55.0, 14.0, "TILES", 1, 0, 0),
        (45.0, 16.0, 58.0, 20.0, "VANITY", 2, 0, 0),
        (10.0, 50.0, 25.0, 54.0, "ISLAND", 3, 0, 0),
        (10.0, 56.0, 25.0, 60.0, "VINYL", 4, 0, 0),
        (5.0, 90.0, 35.0, 94.0, "STUDS @ 450MM CRS", 5, 0, 0),
    ]
    space_acc = {
        "spaces": [
            {"region_id": "bed1", "space_class": "bedroom"},
            {"region_id": "bath", "space_class": "wet_area"},
            {"region_id": "kit", "space_class": "living_open_plan"},
            {"region_id": "robe", "space_class": "robe_storage"},
        ]
    }

    res = build_unified_nine_trade_takeoff(
        regions=regions,
        openings=openings,
        mm_per_pt=100.0,
        wall_height_mm=2590.0,
        joinery_head_height_mm=2100.0,
        dominant_pitch_degrees=5.0,
        page_words=words,
        space_accounting=space_acc,
    )
    assert res["trades_acknowledged_count"] == 9
    assert res["total_trades"] == 9
    assert res["quantity_authorized"] is False

    # Skirting: BATH excluded; BED 1 (16m - 0.87m - 1.0m = 14.13m), KITCHEN (16m - 1.0m = 15.0m), ROBE (5.2m)
    assert res["skirting"]["status"] == "MEASURED"
    bath_sk = next(r for r in res["skirting"]["rooms"] if r["region_id"] == "bath")
    assert bath_sk["excluded"] is True
    assert math.isclose(res["skirting"]["total_net_skirting_lm"], 14.13 + 15.0 + 5.2, abs_tol=0.05)

    # Architraves: d1 = 2*(2*2.1 + 0.87) = 10.14 lm; w1 = 2*1.2 + 2*1.8 = 6.0 lm; o1 (sq set) = 0.0 lm -> 16.14 lm
    assert res["architraves"]["status"] == "MEASURED"
    assert math.isclose(res["architraves"]["total_architrave_lm"], 16.14, abs_tol=0.01)

    # Cabinetry: kitchen_joinery + bathroom_vanity + robe_wir_joinery
    assert res["cabinetry"]["assembly_count"] == 3
    assert res["cabinetry"]["measured_storage_frontage_lm"] == 2.0

    # Framing: stud spacing 450mm detected -> pb_carpentry_trade_authority items generated + 3 lintels
    assert res["framing"]["status"] == "MEASURED"
    assert res["framing"]["source_stud_spacing_mm"] == 450
    assert res["framing"]["lintel_count"] == 3
    assert len(res["framing"]["carpentry_authority_items"]) > 0


def test_batch_cd_internal_elev_cabinetry_framing_specs_21field_rows_boq_csv_and_checklist(tmp_path):
    import fitz
    from pb_unified_building_takeoff import (
        build_discrepancy_review_checklist,
        emit_canonical_takeoff_rows,
        export_nine_trade_boq_csv,
        extract_cabinetry_from_internal_elevations,
        extract_framing_specs_from_sheets,
    )

    pdf = tmp_path / "companion_sheets.pdf"
    with fitz.open() as doc:
        p0 = doc.new_page()
        p0.insert_text((40, 60), "VANITY 1200mm WITH OVERHEAD SHAVING CABINET")
        p0.insert_text((40, 80), "KITCHEN ISLAND BENCHTOP")
        p1 = doc.new_page()
        p1.insert_text((40, 60), "90x45 MGP10 STUDS @ 450MM CRS")
        p1.insert_text((40, 80), "TRUSSES @ 600MM CRS")
        p1.insert_text((40, 100), "WIND CLASS: N2")
        doc.save(pdf)

    cab = extract_cabinetry_from_internal_elevations(pdf, page_indices=[0])
    assert cab["counts_by_type"]["bathroom_vanity"] == 1
    assert cab["counts_by_type"]["kitchen_joinery"] == 1

    frm = extract_framing_specs_from_sheets(pdf, page_indices=[1])
    assert frm["stud_spacing_mm"] == 450
    assert frm["truss_spacing_mm"] == 600
    assert "90x45" in frm["timber_frame_sizes_mm"]
    assert "MGP10" in frm["timber_grades"]
    assert frm["wind_class"] == "N2"

    sample_takeoff = {
        "trade_ledger": [
            {"trade": "1_walls", "acknowledged": True, "status": "MEASURED", "primary_quantity": 420.5, "unit": "m²", "notes": "net"},
            {"trade": "6_skirting", "acknowledged": True, "status": "MEASURED", "primary_quantity": 106.6, "unit": "lm", "notes": "net"},
            {"trade": "9_framing", "acknowledged": True, "status": "ACKNOWLEDGED_PARTIAL", "primary_quantity": 41.4, "unit": "lm", "notes": "lintels"},
        ]
    }
    rows = emit_canonical_takeoff_rows(sample_takeoff, workspace_id=7)
    assert len(rows) == 3
    assert all(len(r) == 21 for r in rows)
    assert all(r["inclusion_status"] == "PROVISIONAL" for r in rows)

    csv_text = export_nine_trade_boq_csv(sample_takeoff)
    assert "1_walls" in csv_text and "420.5" in csv_text and "NO (Review Only)" in csv_text

    checklist = build_discrepancy_review_checklist({
        "opening_completeness_audit": {"rejected_candidates": [{"label": "1110", "reason": "no_gap"}], "openings": []},
        "space_accounting": {"unresolved_region_count": 4},
        "dimension_authority": {"unmatched_dimension_hash_count": 2},
        "unified_nine_trade_takeoff": sample_takeoff,
    })
    assert checklist["signoff_ready"] is False
    assert checklist["total_review_items"] == 4


def test_batch_e_vr_handoff_and_live_edit_recalculation():
    from pb_unified_building_takeoff import (
        build_vr_scene_handoff_from_ordered_geometry,
        recalculate_nine_trade_on_room_edit,
    )

    regions = [
        {"region_id": "bed1", "display_name": "BED 1", "role": "named_region", "polygon_pdf_pts": [(0, 0), (40, 0), (40, 40), (0, 40)]},
    ]
    openings = [
        {"opening_id": "w1", "opening_category": "window", "label": "1218 SGW", "takeoff_width_mm": 1800.0, "opening_height_mm": 1200.0, "sill_height_mm": 900.0, "bounds_pdf_pts": [10.0, 0.0, 28.0, 1.0]},
    ]
    page_result = {
        "source_sha256": "sha-test",
        "page_index": 2,
        "wall_inventory_sha256": "wall-sha",
        "regions": regions,
    }
    evidence = {
        "dimension_authority": {"mm_per_pt": 100.0},
        "heights_evidence": {"ceiling_height_mm": 2700.0, "joinery_head_height_mm": 2100.0},
        "ceiling_features": {"dominant_pitch_degrees": 25.0},
        "opening_completeness_audit": {"openings": openings},
        "unified_nine_trade_takeoff": {"trade_ledger": [{"trade": "5_floors", "primary_quantity": 16.0}]},
    }
    vr = build_vr_scene_handoff_from_ordered_geometry(page_result, evidence=evidence)
    assert vr["room_count"] == 1
    assert vr["opening_count"] == 1
    assert vr["openings"][0]["glazing_transparent"] is True
    assert vr["openings"][0]["glazing_opacity"] < 1.0
    assert vr["wall_height_m"] == 2.7
    assert vr["roof_pitch_degrees"] == 25.0
    assert vr["quantity_authorized"] is False

    # Resize BED 1 from 4m x 4m (16 m2) to 5m x 4m (20 m2) -> live recalc updates floors, walls, ceilings, skirting
    space_acc = {"spaces": [{"region_id": "bed1", "space_class": "bedroom"}]}
    recalc = recalculate_nine_trade_on_room_edit(
        regions, openings,
        edited_region_id="bed1",
        new_polygon_pdf_pts=[(0, 0), (50, 0), (50, 40), (0, 40)],
        mm_per_pt=100.0,
        wall_height_mm=2700.0,
        joinery_head_height_mm=2100.0,
        space_accounting=space_acc,
    )
    assert math.isclose(recalc["measurements"]["ceiling_measurements"][0]["measured_ceiling_area_m2"], 20.0, abs_tol=0.01)
    assert math.isclose(recalc["skirting"]["total_net_skirting_lm"], 18.0, abs_tol=0.01)
