"""Targeted tests for Phase 4 materials and independent measurements (AG18-AG23)."""
from __future__ import annotations

import math
import fitz

from pb_residential_materials_measurements import (
    compute_independent_residential_measurements,
    identify_room_flooring_finishes,
    identify_wall_finishes_across_sheets,
)


def test_ag18_ag19_ag21_flooring_identification_nonrectangular_and_doorway_transitions():
    # Two adjacent rooms: Room 1 is L-shaped (non-rectangular) TILES, Room 2 is rectangular VINYL
    # Scale: 100 mm/pt -> 10 pt = 1.0 m
    l_shape = [(0, 0), (40, 0), (40, 20), (20, 20), (20, 40), (0, 40)]  # area = 1200 pt^2 = 12.0 m^2
    rect = [(40, 0), (80, 0), (80, 30), (40, 30)]  # area = 1200 pt^2 = 12.0 m^2
    regions = [
        {"region_id": "r1", "display_name": "ENSUITE", "role": "named_region", "polygon_pdf_pts": l_shape},
        {"region_id": "r2", "display_name": "BED 1", "role": "named_region", "polygon_pdf_pts": rect},
    ]
    words = [
        (5.0, 5.0, 15.0, 10.0, "TILES", 0, 0, 0),
        (50.0, 10.0, 65.0, 15.0, "VINYL", 1, 0, 0),
    ]
    openings = [
        {
            "opening_id": "d1",
            "opening_category": "hinged_door",
            "label": "870",
            "takeoff_width_mm": 870.0,
            "opening_area_m2": round(0.87 * 2.1, 4),
            "wall_above_head_area_m2": round(0.87 * 0.49, 4),
            "bounds_pdf_pts": [39.5, 5.0, 40.5, 13.7],  # sits right on shared wall x=40
        }
    ]

    fin = identify_room_flooring_finishes(regions, words)
    assert fin["r1"]["flooring_finish"] == "tiles"
    assert fin["r2"]["flooring_finish"] == "vinyl"

    meas = compute_independent_residential_measurements(
        regions, openings, mm_per_pt=100.0, wall_height_mm=2590.0, page_words=words,
        plasterboard_allowance_mm=10.0,
    )
    assert meas["status"] == "COMPUTED"
    r1 = meas["floor_measurements"][0]
    r2 = meas["floor_measurements"][1]
    assert r1["is_non_rectangular"] is True
    assert math.isclose(r1["raw_polygon_area_m2"], 12.0, abs_tol=1e-4)
    assert r1["plasterboard_deduction_m2"] > 0
    assert len(meas["doorway_finish_transitions"]) == 1
    assert meas["doorway_finish_transitions"][0]["overlap_m2"] == 0.0
    assert meas["doorway_finish_transitions"][0]["meeting_line"] == "closed_door_centerline"
    assert r1["doorway_threshold_extension_m2"] == r2["doorway_threshold_extension_m2"] > 0


def test_ag20_wall_finishes_and_distinct_face_heights(tmp_path):
    pdf = tmp_path / "wall_finishes.pdf"
    with fitz.open() as doc:
        p = doc.new_page()
        p.insert_text((50, 80), "1,050 TILES")
        p.insert_text((50, 100), "2,100 TILES")
        p.insert_text((50, 120), "TILED WALL TO CEILING")
        p.insert_text((50, 140), "BULKHEAD OVER. PAINTED.")
        p.insert_text((50, 160), "Scyon 'AXON' wall cladding")
        p.insert_text((50, 180), "SPLASHBACK")
        doc.save(pdf)

    res = identify_wall_finishes_across_sheets(pdf, default_wall_height_mm=2590.0)
    assert res["counts_by_finish_type"]["tiled_wall"] == 3
    assert res["counts_by_finish_type"]["painted_wall"] == 1
    assert res["counts_by_finish_type"]["cladding"] == 1
    assert res["counts_by_finish_type"]["feature_surface"] == 1
    assert res["distinct_face_finish_heights_mm"] == [1050.0, 2100.0, 2590.0]


def test_ag22_ag23_independent_ceiling_rake_and_gross_net_wall_with_above_head_preservation():
    # Single 4m x 5m room (20 m^2 floor, 18 m perimeter) with [RAKED CEILING] at 10 degrees
    poly = [(0, 0), (40, 0), (40, 50), (0, 50)]  # at 100 mm/pt -> 4m x 5m
    regions = [{"region_id": "liv", "display_name": "LIVING", "role": "named_region", "polygon_pdf_pts": poly}]
    words = [(10.0, 20.0, 30.0, 25.0, "[RAKED CEILING]", 0, 0, 0)]
    openings = [
        {
            "opening_id": "d1",
            "opening_category": "hinged_door",
            "opening_area_m2": round(1.2 * 2.1, 4),
            "wall_above_head_area_m2": round(1.2 * 0.49, 4),
            "bounds_pdf_pts": [0.0, 10.0, 1.0, 22.0],
        },
        # Duplicate opening ID on same room must NOT be double-deducted
        {
            "opening_id": "d1",
            "opening_category": "hinged_door",
            "opening_area_m2": round(1.2 * 2.1, 4),
            "wall_above_head_area_m2": round(1.2 * 0.49, 4),
            "bounds_pdf_pts": [0.0, 10.0, 1.0, 22.0],
        },
    ]

    meas = compute_independent_residential_measurements(
        regions, openings, mm_per_pt=100.0, wall_height_mm=2590.0,
        page_words=words, dominant_pitch_degrees=10.0,
    )
    ceil = meas["ceiling_measurements"][0]
    assert ceil["ceiling_profile"] == "raked"
    assert ceil["measured_independently_of_floor"] is True
    assert math.isclose(ceil["measured_ceiling_area_m2"], 20.0 / math.cos(math.radians(10.0)), rel_tol=1e-4)

    wm = meas["wall_measurements"]
    assert wm["status"] == "COMPUTED"
    assert wm["duplicate_deductions_prevented"] is True
    assert math.isclose(wm["total_gross_wall_area_m2"], 18.0 * 2.59, abs_tol=1e-3)
    assert math.isclose(wm["total_opening_deduction_m2"], 1.2 * 2.1, abs_tol=1e-3)
    assert math.isclose(wm["total_preserved_wall_above_head_m2"], 1.2 * 0.49, abs_tol=1e-3)
    assert math.isclose(wm["total_net_wall_area_m2"], 18.0 * 2.59 - 1.2 * 2.1, abs_tol=1e-3)
