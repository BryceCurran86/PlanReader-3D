"""Targeted tests for the unified 9-trade building takeoff engine."""
from __future__ import annotations

import math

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
