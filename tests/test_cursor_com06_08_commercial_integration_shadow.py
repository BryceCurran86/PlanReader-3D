"""COM06/07/08 Cursor commercial integration — never FIRM."""
from __future__ import annotations

from types import SimpleNamespace

from pb_cursor_com06_08_commercial_integration_shadow import (
    build_com06_08_commercial_integration_packet,
)
from pb_cursor_feature_ceiling_commercial_integration_shadow import (
    integrate_feature_ceiling_measurement_for_commercial,
)
from pb_cursor_flooring_allowance_boundary_shadow import (
    OWNER_FLOORING_ALLOWANCE_MM,
    verify_flooring_allowance_boundaries,
)
from pb_cursor_missing_measurement_recovery_shadow import (
    recover_missing_measurements_for_commercial,
)
from pb_universal_ceiling_feature_measurement import CeilingFeatureKind, CeilingFeatureSpec


def test_com06_feature_ceiling_connects_without_firm():
    packet = integrate_feature_ceiling_measurement_for_commercial(
        host_ceiling_id="host-ceil-1",
        source_sha256="a" * 64,
        revision_id="rev-1",
        host_gross_area_m2=20.0,
        features=(
            CeilingFeatureSpec(
                feature_id="bh-1",
                kind=CeilingFeatureKind.BULKHEAD,
                horizontal_area_m2=2.0,
                exposed_perimeter_m=8.0,
                vertical_drop_or_depth_m=0.3,
                evidence_ids=("e1",),
            ),
        ),
    )
    assert packet["status"] == "CANDIDATE"
    assert packet["measurement_authorized"] is False
    assert packet["commercial_publishable"] is False
    assert packet["feature_receipt"]["host_net_area_m2"] == 18.0
    assert packet["connected_quantity_authority"] is False


def test_com07_verifies_11mm_allowance_and_door_meeting():
    # Structural envelope 0..100; allowance 11 mm at 1 mm/pt => 11 pt inset.
    structural = (((0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0), (0.0, 0.0)),)
    left = (((11.0, 11.0), (50.0, 11.0), (50.0, 89.0), (11.0, 89.0), (11.0, 11.0)),)
    right = (((50.0, 11.0), (89.0, 11.0), (89.0, 89.0), (50.0, 89.0), (50.0, 11.0)),)
    door = (45.0, 40.0, 55.0, 60.0)
    ok = verify_flooring_allowance_boundaries(
        finished_face_rings_pdf_pts=(*left, *right),
        finish_ids=("vinyl", "tile"),
        structural_inside_face_rings_pdf_pts=structural,
        shared_doorway_boxes_pdf_pts=(door,),
        mm_per_pt=1.0,
        allowance_mm=OWNER_FLOORING_ALLOWANCE_MM,
    )
    assert OWNER_FLOORING_ALLOWANCE_MM == 11.0
    assert ok["status"] == "CANDIDATE"
    assert ok["measurement_authorized"] is False
    assert ok["meeting_rows"][0]["status"] == "CANDIDATE"

    blocked = verify_flooring_allowance_boundaries(
        finished_face_rings_pdf_pts=left,
        mm_per_pt=None,
        allowance_mm=11.0,
    )
    assert blocked["status"] == "ABSTAINED"
    assert blocked["reason"] == "independent_scale_mm_per_pt_unavailable"

    too_small = verify_flooring_allowance_boundaries(
        finished_face_rings_pdf_pts=left,
        mm_per_pt=1.0,
        allowance_mm=10.0,
    )
    assert too_small["status"] == "ABSTAINED"
    assert "11" in too_small["reason"]


def test_com07_rejects_gap_or_overlap_under_closed_door():
    left = (((0.0, 0.0), (49.0, 0.0), (49.0, 20.0), (0.0, 20.0), (0.0, 0.0)),)
    right = (((51.0, 0.0), (100.0, 0.0), (100.0, 20.0), (51.0, 20.0), (51.0, 0.0)),)
    door = (40.0, 0.0, 60.0, 20.0)
    gap = verify_flooring_allowance_boundaries(
        finished_face_rings_pdf_pts=(*left, *right),
        finish_ids=("a", "b"),
        shared_doorway_boxes_pdf_pts=(door,),
        mm_per_pt=1.0,
    )
    assert gap["status"] == "ABSTAINED"

    overlap_right = (((48.0, 0.0), (100.0, 0.0), (100.0, 20.0), (48.0, 20.0), (48.0, 0.0)),)
    overlap = verify_flooring_allowance_boundaries(
        finished_face_rings_pdf_pts=(*left, *overlap_right),
        finish_ids=("a", "b"),
        shared_doorway_boxes_pdf_pts=(door,),
        mm_per_pt=1.0,
    )
    assert overlap["status"] == "ABSTAINED"


def test_com08_packages_recoverable_drawn_openings_and_chain_rooms():
    drawn = (
        SimpleNamespace(
            status="resolved",
            label="870",
            reason="one_drawn_door_gap_of_the_printed_width",
            opening_box=(10.0, 10.0, 40.0, 20.0),
        ),
        SimpleNamespace(
            status="abstained",
            label="870 CSD",
            reason="no_drawn_door_gap_of_the_printed_width",
            opening_box=None,
        ),
    )
    packet = recover_missing_measurements_for_commercial(
        source_sha256="b" * 64,
        page_index=2,
        drawn_openings=drawn,
        existing_opening_boxes_pdf_pts=(),
        chain_room_rows=(
            {
                "physical_room_id": "room-garage",
                "location": "GARAGE",
                "printed_width_mm": 6000,
                "printed_depth_mm": 6580,
                "plan_area_m2": 39.48,
            },
        ),
        existing_room_ids=(),
    )
    assert packet["status"] == "CANDIDATE"
    assert packet["recoverable_opening_count"] == 1
    assert packet["unresolved_opening_count"] == 1
    assert packet["recoverable_room_count"] == 1
    assert packet["commercial_publishable"] is False
    assert packet["invents_openings"] is False


def test_com06_08_packet_aggregates_lanes():
    packet = build_com06_08_commercial_integration_packet(
        source_sha256="c" * 64,
        page_index=0,
        revision_id="rev",
        host_ceiling_id="host",
        host_gross_area_m2=10.0,
        ceiling_features=(
            {
                "feature_id": "sky-1",
                "kind": "SKYLIGHT",
                "horizontal_area_m2": 1.0,
                "exposed_perimeter_m": 4.0,
                "vertical_drop_or_depth_m": 0.5,
                "evidence_ids": ("e",),
            },
        ),
        finished_face_rings_pdf_pts=(
            ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0), (0.0, 0.0)),
        ),
        mm_per_pt=1.0,
        drawn_openings=(),
    )
    assert packet["lane"] == "cursor_com06_08_commercial_integration"
    assert packet["measurement_authorized"] is False
    assert packet["commercial_publishable"] is False
    assert packet["COM06_feature_ceiling"]["status"] == "CANDIDATE"
    assert packet["cu_overlays"]["CU77"]["status"] == "CANDIDATE"
    assert packet["cu_overlays"]["CU67"]["allowance_mm"] == 11.0
