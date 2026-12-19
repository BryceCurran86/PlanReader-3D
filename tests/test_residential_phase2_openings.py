"""Targeted tests for Phase 2 residential openings (AG06-AG13)."""
from __future__ import annotations

import numpy as np

from pb_raster_ordered_geometry_review import _contact_threshold
from pb_residential_opening_rules import (
    ARCHITRAVE_TOLERANCE_MM,
    build_opening_completeness_audit,
    classify_opening_category,
    measure_opening_with_jamb_rule,
)


def test_ag06_to_ag11_opening_category_classification():
    assert classify_opening_category({"kind": "hinged", "label": "870"}) == "hinged_door"
    assert classify_opening_category({"kind": "sliding", "label": "870 CSD"}) == "cavity_slider"
    assert classify_opening_category({"kind": "coded_frame", "label": "2127 STACKER"}) == "stacker"
    assert classify_opening_category({"kind": "coded_frame", "label": "2142 BIFOLD"}) == "bifold"
    assert classify_opening_category({"kind": "coded_frame", "label": "2124 CRNR STACK"}) == "corner_stacker"
    assert classify_opening_category({"kind": "coded_frame", "label": "2148 PANEL LIFT"}) == "garage_door"
    assert classify_opening_category({"kind": "coded_frame", "label": "1218 SGW"}) == "window"
    assert classify_opening_category({"kind": "coded_frame", "label": "2110 SQ. SET OPENING"}) == "open_passage"


def test_ag08_corner_contact_threshold_admits_corner_stacker_and_rejects_floating():
    wall = np.zeros((100, 100), dtype=bool)
    lines = np.zeros((100, 100), dtype=bool)
    # Wall at left end (x=10..20, y=48..52); perpendicular frame line at right corner (x=70, y=50..90)
    wall[48:53, 10:21] = True
    lines[48:90, 70:72] = True

    # Strict two-wall check rejects corner opening
    assert _contact_threshold(wall, (20, 48, 70, 52), "horizontal", (1.0, 1.0), 90.0, 35.0) is None
    # Corner-aware check admits when perpendicular frame/wall exists at open corner
    admitted = _contact_threshold(
        wall, (20, 48, 70, 52), "horizontal", (1.0, 1.0), 90.0, 35.0,
        allow_corner_contact=True, line_mask=lines,
    )
    assert admitted is not None

    # Floating opening with no perpendicular corner contact stays rejected
    empty_lines = np.zeros((100, 100), dtype=bool)
    assert _contact_threshold(
        wall, (20, 48, 70, 52), "horizontal", (1.0, 1.0), 90.0, 35.0,
        allow_corner_contact=True, line_mask=empty_lines,
    ) is None


def test_ag12_bryce_jamb_and_architrave_rules_across_door_types():
    # Hinged door: nominal width, zero invented frame allowance, wall above head preserved
    hinged = measure_opening_with_jamb_rule(
        {"opening_id": "d1", "kind": "hinged", "label": "1200", "width_mm": 1200.0, "bounds_pdf_pts": [10, 10, 13, 44]},
        default_head_height_mm=2100.0,
        wall_height_mm=2590.0,
    )
    assert hinged.boundary_reference == "jamb"
    assert hinged.architrave_boundary_reference == "jamb"
    assert hinged.architrave_tolerance_mm == ARCHITRAVE_TOLERANCE_MM
    assert hinged.invented_frame_allowance_mm == 0.0
    assert hinged.takeoff_width_mm == 1200.0
    assert hinged.head_height_mm == 2100.0
    assert hinged.wall_above_head_height_mm == 490.0
    assert hinged.opening_area_m2 == round(1.2 * 2.1, 4)
    assert hinged.wall_above_head_area_m2 == round(1.2 * 0.49, 4)

    # Cavity slider WC 870 CSD
    csd = measure_opening_with_jamb_rule(
        {"opening_id": "d2", "kind": "sliding", "label": "870 CSD", "width_mm": 870.0, "bounds_pdf_pts": [20, 20, 45, 23]},
        default_head_height_mm=2100.0,
        wall_height_mm=2590.0,
    )
    assert csd.opening_category == "cavity_slider"
    assert csd.takeoff_width_mm == 870.0
    assert csd.invented_frame_allowance_mm == 0.0

    # Door with explicitly documented sidelight
    with_sidelight = measure_opening_with_jamb_rule(
        {
            "opening_id": "d3",
            "kind": "hinged",
            "label": "920 + 400 SIDELIGHT",
            "width_mm": 920.0,
            "documented_sidelight_width_mm": 400.0,
            "bounds_pdf_pts": [30, 30, 68, 33],
        },
        default_head_height_mm=2100.0,
        wall_height_mm=2590.0,
    )
    assert with_sidelight.takeoff_width_mm == 1320.0

    # Window: explicit height 1200, head 2100 -> sill 900, obscure glazing detected
    win = measure_opening_with_jamb_rule(
        {"opening_id": "w1", "kind": "coded_frame", "label": "1215 SGW OBS", "width_mm": 1500.0, "height_mm": 1200.0, "bounds_pdf_pts": [50, 50, 92, 53]},
        default_head_height_mm=2100.0,
        wall_height_mm=2590.0,
    )
    assert win.opening_category == "window"
    assert win.glazing_type == "obscure_sliding_glass"
    assert win.sill_height_mm == 900.0
    assert win.wall_above_head_height_mm == 490.0


def test_ag13_opening_completeness_audit_prevents_double_counting_and_tracks_rejections():
    openings = [
        {"opening_id": "a1", "kind": "hinged", "label": "870", "width_mm": 870.0, "bounds_pdf_pts": [10, 10, 35, 13]},
        # Duplicate overlapping opening at same bounds
        {"opening_id": "a1-dup", "kind": "hinged", "label": "870", "width_mm": 870.0, "bounds_pdf_pts": [10.1, 10.0, 34.9, 13.0]},
        {"opening_id": "a2", "kind": "sliding", "label": "870 CSD", "width_mm": 870.0, "bounds_pdf_pts": [50, 10, 75, 13]},
    ]
    rejected = [{"label": "1110", "reason": "no_drawn_door_gap_of_the_printed_width"}]
    audit = build_opening_completeness_audit(openings, rejected, default_head_height_mm=2100.0, wall_height_mm=2590.0)
    assert audit["admitted_count"] == 2
    assert audit["duplicate_suppressed_count"] == 1
    assert audit["rejected_count"] == 1
    assert audit["double_counting_prevented"] is True
    assert audit["counts_by_category"] == {"cavity_slider": 1, "hinged_door": 1}


def test_corner_contact_rejects_nearby_nonperpendicular_ink():
    wall=np.zeros((100,100),dtype=bool)
    lines=np.zeros_like(wall)
    wall[48:53,10:21]=True
    lines[56,68:75]=True
    assert _contact_threshold(wall,(20,48,70,52),"horizontal",(1.,1.),90.,35.,
                              allow_corner_contact=True,line_mask=lines) is None


def test_candidate_box_does_not_authenticate_opening_host():
    row={"opening_id":"candidate","kind":"hinged","width_mm":870,
         "bounds_pdf_pts":[10,10,35,13],"physical_opening_authenticated":False}
    measurement=measure_opening_with_jamb_rule(row,mm_per_pt=35)
    assert measurement.takeoff_width_mm==870
    assert not measurement.host_authenticated
    assert measurement.geometric_width_mm==875
    assert measurement.printed_vs_geometric_delta_mm==5
