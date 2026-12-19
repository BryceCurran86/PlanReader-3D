"""Targeted tests for Phase 2 doors, windows and openings (AG31-AG35)."""
from __future__ import annotations

from pb_residential_opening_rules import (
    build_opening_completeness_audit,
    detect_lift_off_hinge_annotations,
    measure_opening_with_jamb_rule,
)


def test_ag32_ag33_door_width_reconciliation_and_separate_leaf_clear_assembly():
    # Scale: 35.28 mm/pt -> 24.66 pt = 870 mm
    ok_door = measure_opening_with_jamb_rule(
        {
            "opening_id": "d1",
            "kind": "hinged",
            "label": "870",
            "width_mm": 870.0,
            "clear_opening_width_mm": 820.0,
            "bounds_pdf_pts": [10.0, 10.0, 34.66, 13.0],
        },
        mm_per_pt=35.28,
    )
    assert ok_door.width_reconciliation_status == "RECONCILED"
    assert ok_door.leaf_width_mm == 870.0
    assert ok_door.clear_opening_width_mm == 820.0
    assert ok_door.assembly_width_mm is None

    # Material discrepancy (> 8% and > 65 mm) flagged for review
    discrepancy = measure_opening_with_jamb_rule(
        {
            "opening_id": "d2",
            "kind": "hinged",
            "label": "870",
            "width_mm": 870.0,
            "bounds_pdf_pts": [10.0, 10.0, 45.0, 13.0],  # 1235 mm drawn vs 870 mm printed
        },
        mm_per_pt=35.28,
    )
    assert discrepancy.width_reconciliation_status == "DISCREPANCY_REVIEW"
    assert abs(discrepancy.printed_vs_geometric_delta_mm) > 300.0

    # Assembly with explicit sidelight preserves separate assembly width
    entry = measure_opening_with_jamb_rule(
        {
            "opening_id": "d3",
            "kind": "hinged",
            "label": "920 + 400 SIDELIGHT",
            "width_mm": 920.0,
            "documented_sidelight_width_mm": 400.0,
            "bounds_pdf_pts": [10.0, 10.0, 47.4, 13.0],
        },
        mm_per_pt=35.28,
    )
    assert entry.leaf_width_mm == 920.0
    assert entry.assembly_width_mm == 1320.0
    assert entry.width_reconciliation_status == "RECONCILED"


def test_ag34_lift_off_hinge_detection_and_local_callout_precedence():
    words = [
        (10.0, 10.0, 40.0, 16.0, "WC", 0, 0, 0),
        (42.0, 10.0, 80.0, 16.0, "DOOR", 0, 0, 1),
        (82.0, 10.0, 120.0, 16.0, "LIFT-OFF", 0, 0, 2),
        (122.0, 10.0, 160.0, 16.0, "HINGES", 0, 0, 3),
    ]
    notes = detect_lift_off_hinge_annotations(words)
    assert len(notes) == 1
    assert notes[0]["hardware_type"] == "lift_off_hinges"
    assert notes[0]["scope"] == "general_note_local_callout_takes_precedence"

    audit = build_opening_completeness_audit(
        [{"opening_id": "wc1", "kind": "sliding", "label": "870 CSD", "width_mm": 870.0, "bounds_pdf_pts": [10, 10, 34.7, 13]}],
        mm_per_pt=35.28,
        page_words=words,
    )
    assert audit["counts_by_category"] == {"cavity_slider": 1}
    assert len(audit["hardware_annotations"]) == 1
    assert audit["width_reconciliation_counts"] == {"RECONCILED": 1}
