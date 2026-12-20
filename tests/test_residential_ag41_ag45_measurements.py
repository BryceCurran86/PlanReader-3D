"""Targeted tests for Phase 4 measurement engine (AG41-AG45)."""
from __future__ import annotations

import math

from pb_residential_materials_measurements import (
    MIN_FLOORING_EXTENSION_MM,
    compute_closed_door_flooring_transition,
    compute_feature_ceiling_surface_area,
    compute_flooring_installation_allowance,
)


def test_ag42_minimum_11mm_flooring_extension_and_wall_construction_exceptions():
    # 12.0 m^2 room: 3 framed plasterboard walls (10 m total) + 1 concrete/hob wall (4 m) + 1 explicit exception (2 m)
    res = compute_flooring_installation_allowance(
        12.0,
        [
            {"segment_id": "w1", "length_m": 10.0, "wall_construction": "framed_plasterboard"},
            {"segment_id": "w2", "length_m": 4.0, "wall_construction": "concrete_wall"},
            {"segment_id": "w3", "length_m": 2.0, "wall_construction": "framed_plasterboard", "explicit_drawing_exception": True},
        ],
        extension_mm=8.0,  # below owner's minimum 11 mm -> must enforce >= 11 mm
    )
    assert res["status"] == "COMPUTED"
    assert res["applied_extension_mm"] == MIN_FLOORING_EXTENSION_MM == 11.0
    assert res["eligible_framed_perimeter_m"] == 10.0
    assert res["exempt_perimeter_m"] == 6.0
    assert math.isclose(res["extension_area_m2"], 10.0 * 0.011, abs_tol=1e-4)
    assert math.isclose(res["installation_area_m2"], 12.0 + 0.11, abs_tol=1e-4)


def test_ag43_closed_door_flooring_transition_uses_actual_closed_leaf_line():
    # Horizontal opening spanning y=[10.0, 14.0] (4 pt deep), closed leaf sits at y=11.0 (25% / 75% split!)
    opening = {
        "opening_id": "d1",
        "bounds_pdf_pts": [20.0, 10.0, 44.0, 14.0],
        "closed_leaf_line_pdf_pts": ((20.0, 11.0), (44.0, 11.0)),
    }
    tr = compute_closed_door_flooring_transition(
        opening, "bed1", "hall", finish_a="vinyl", finish_b="tiles", mm_per_pt=50.0,
    )
    assert tr["status"] == "COMPUTED"
    assert tr["transition_basis"] == "authenticated_closed_leaf_line"
    assert tr["gap_m2"] == 0.0
    assert tr["overlap_m2"] == 0.0
    assert tr["double_counting_prevented"] is True
    assert math.isclose(tr["room_a_extension_m2"] + tr["room_b_extension_m2"], tr["total_threshold_area_m2"], abs_tol=1e-5)
    assert math.isclose(tr["room_a_extension_m2"] / tr["total_threshold_area_m2"], 0.25, abs_tol=1e-3)


def test_ag44_ag45_feature_ceiling_surface_area_rake_bulkhead_and_skylight():
    # 40 m^2 living room raked at 12 deg, with 6 m bulkhead drop (0.4 m) and 1.2 m^2 skylight opening
    res = compute_feature_ceiling_surface_area(
        40.0,
        profile="raked",
        pitch_degrees=12.0,
        bulkhead_perimeter_m=6.0,
        bulkhead_drop_mm=400.0,
        skylight_opening_area_m2=1.2,
    )
    assert res["status"] == "COMPUTED"
    expected_sloped = 40.0 / math.cos(math.radians(12.0))
    assert math.isclose(res["base_surface_area_m2"], expected_sloped, abs_tol=1e-3)
    assert math.isclose(res["bulkhead_drop_area_m2"], 2.4, abs_tol=1e-4)
    assert math.isclose(res["skylight_deduction_m2"], 1.2, abs_tol=1e-4)
    assert math.isclose(res["net_ceiling_surface_area_m2"], expected_sloped + 2.4 - 1.2, abs_tol=1e-3)

    # Raked ceiling without authenticated pitch must abstain
    abstained = compute_feature_ceiling_surface_area(40.0, profile="raked", pitch_degrees=None)
    assert abstained["status"] == "ABSTAINED"
