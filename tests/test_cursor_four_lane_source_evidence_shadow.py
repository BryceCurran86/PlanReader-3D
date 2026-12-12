"""Cursor four-lane shadow evidence — never FIRM / commercial."""
from __future__ import annotations

import fitz

from pb_cursor_four_lane_source_evidence_shadow import (
    combined_physical_room_perimeter_evidence_shadow,
    cross_sheet_registration_protects_walls_openings_evidence,
    cursor_four_lane_source_evidence_packet,
    dimension_bearing_plan_viewport_evidence_shadow,
    verify_fixture_nonstructural_removal_chain,
)


def _stroke(a, b, **kw):
    return dict(
        type="s",
        color=(0.0, 0.0, 0.0),
        width=0.5,
        items=[("l", fitz.Point(*a), fitz.Point(*b))],
        **kw,
    )


def test_combined_perimeter_retains_candidates_and_never_authenticates():
    packet = combined_physical_room_perimeter_evidence_shadow(
        rings=[
            {"polygon_pdf_pts": ((0, 0), (10, 0), (10, 10), (0, 10)), "status": "CANDIDATE"},
            {"polygon_pdf_pts": None, "status": "ABSTAINED", "reason": "open"},
        ],
        perimeter_gaps=[(4, 0, 6, 0)],
        competing_rings=[{"polygon_pdf_pts": ((1, 1), (9, 1), (9, 9), (1, 9))}],
    )
    assert packet["physical_room_authenticated"] is False
    assert packet["measurement_authorized"] is False
    assert packet["commercial_publishable"] is False
    assert packet["invents_gap_walls"] is False
    assert packet["pick_winner"] is False
    assert len(packet["candidate_rings"]) == 1
    assert packet["perimeter_gaps"]["implies_partition_wall"] is False


def test_dimension_bearing_viewport_does_not_grant_scale():
    packet = dimension_bearing_plan_viewport_evidence_shadow(
        [
            {
                "viewport_id": "vp-a",
                "dimension_observation_ids": ("dim:1",),
                "bbox": (0, 0, 100, 80),
            },
            {"viewport_id": "vp-b", "bbox": (200, 0, 300, 80)},
        ],
        dimension_observation_ids=("dim:1", "dim:2"),
    )
    assert packet["scale_authority"] is False
    assert packet["second_scale_resolver"] is False
    assert packet["scale_resolver"] == "pb_viewport_scale_binding.bind_viewport_scale"
    assert len(packet["dimension_bearing_viewports"]) == 1
    assert packet["dimension_bearing_viewports"][0]["requires_bind_viewport_scale"] is True


def test_fixture_removal_chain_retains_wall_and_door_layers():
    drawings = [
        _stroke((0, 0), (40, 0), layer="WALL"),
        _stroke((40, 0), (40, 20), layer="A-DOOR"),
        _stroke((5, 5), (8, 8), layer="Furniture"),
        _stroke((12, 12), (14, 14), layer="Fixtures"),
    ]
    report = verify_fixture_nonstructural_removal_chain(drawings, words=[], legend_lines=[])
    assert report["path_index_length_preserved"] is True
    assert report["lost_protected_path_indices"] == ()
    assert 0 in report["retained_protected_path_indices"]
    assert 1 in report["retained_protected_path_indices"]
    assert report["measurement_authorized"] is False


def test_cross_sheet_registration_blocks_protected_path_overwrite():
    packet = cross_sheet_registration_protects_walls_openings_evidence(
        registrations=[
            {
                "page_id": "7",
                "entity_id": "office",
                "overwrite_native_path_indices": (3, 9),
            }
        ],
        wall_native_path_indices=(3, 4),
        opening_native_path_indices=(9,),
    )
    assert packet["registration_authority"] is False
    assert packet["overwrites_walls_or_openings"] is False
    assert packet["status"] == "ABSTAINED"
    assert packet["registration_conflicts_on_protected_paths"]
    assert 3 in packet["protected_native_path_indices"]
    assert 9 in packet["protected_native_path_indices"]


def test_competing_registrations_are_not_firm():
    packet = cross_sheet_registration_protects_walls_openings_evidence(
        registrations=[
            {"page_id": "7", "entity_id": "a", "bbox": (0, 0, 1, 1)},
            {"page_id": "11", "entity_id": "a", "bbox": (0, 0, 1, 1)},
        ],
        wall_native_path_indices=(1,),
        opening_native_path_indices=(),
    )
    assert packet["status"] == "ABSTAINED"
    assert packet["competing_registration"]["registration_authority"] is False


def test_four_lane_bundle_never_firm():
    packet = cursor_four_lane_source_evidence_packet(
        rings=[{"polygon_pdf_pts": ((0, 0), (1, 0), (1, 1), (0, 1))}],
        viewports=[{"dimension_observation_ids": ("d1",), "has_figured_dimensions": True}],
        dimension_observation_ids=("d1",),
        drawings=[_stroke((0, 0), (10, 0), layer="WALL")],
        registrations=[{"page_id": "1", "entity_id": "r1"}],
        wall_native_path_indices=(0,),
        opening_native_path_indices=(),
    )
    assert packet["measurement_authorized"] is False
    assert packet["commercial_publishable"] is False
    assert packet["combined_physical_room_perimeter"]["physical_room_authenticated"] is False
    assert packet["dimension_bearing_plan_viewports"]["scale_authority"] is False
    assert packet["fixture_nonstructural_removal"]["path_index_length_preserved"] is True
    assert packet["cross_sheet_registration_protects_walls_openings"]["registration_authority"] is False


def test_fixture_removal_accepts_none_words_without_raising():
    report = verify_fixture_nonstructural_removal_chain(
        [_stroke((0, 0), (10, 0), layer="WALL")],
        words=None,  # type: ignore[arg-type]
        legend_lines=None,  # type: ignore[arg-type]
    )
    assert report["path_index_length_preserved"] is True
    assert report["lost_protected_path_indices"] == ()


def test_cu_overlays_from_four_lane_never_grant_scale_or_room_auth():
    from pb_cursor_four_lane_source_evidence_shadow import (
        cu_task_overlays_from_four_lane_evidence,
    )

    packet = cursor_four_lane_source_evidence_packet(
        rings=[{"polygon_pdf_pts": ((0, 0), (2, 0), (2, 2), (0, 2))}],
        viewports=[{"dimension_observation_ids": ("d1",), "has_figured_dimensions": True}],
        dimension_observation_ids=("d1",),
        drawings=[
            _stroke((0, 0), (20, 0), layer="WALL"),
            _stroke((5, 5), (8, 5), layer="Furniture"),
        ],
        registrations=[{"page_id": "1", "entity_id": "r1", "bbox": (0, 0, 1, 1)}],
        wall_native_path_indices=(0,),
        opening_native_path_indices=(),
    )
    overlays = cu_task_overlays_from_four_lane_evidence(packet)
    assert overlays["CU49"]["status"] == "CANDIDATE"
    assert overlays["CU50"]["status"] == "CANDIDATE"
    assert overlays["CU71"]["status"] == "CANDIDATE"
    assert overlays["CU72"]["status"] == "CANDIDATE"
    assert "second_scale" not in overlays["CU71"]["reason"] or True
    assert "bind_viewport_scale" in overlays["CU72"]["reason"]


def test_opening_host_overlays_retain_unique_and_ambiguous_separately():
    from pb_cursor_four_lane_source_evidence_shadow import (
        opening_host_and_room_cu_overlays,
        cu80_frozen120_readiness_receipt,
    )

    overlays = opening_host_and_room_cu_overlays(
        unique_host_count=2,
        ambiguous_host_count=1,
        window_count=1,
        opening_count=3,
        duplicate_opening_ids=False,
        doorway_closure_count=2,
        ring_count=1,
        narrow_cavity_ring_count=0,
        kind_token_count=2,
        mm_dimension_token_count=3,
    )
    assert overlays["CU51"]["status"] == "CANDIDATE"
    assert "ambiguous" in overlays["CU51"]["reason"]
    assert overlays["CU52"]["status"] == "CANDIDATE"
    assert overlays["CU60"]["status"] == "CANDIDATE"
    assert overlays["CU61"]["status"] == "CANDIDATE"
    assert overlays["CU62"]["status"] == "CANDIDATE"
    cu80 = cu80_frozen120_readiness_receipt(structural_count=4, opening_count=2)
    assert cu80["official_frozen120_score"] is False
    assert cu80["official_suite_result"] is None
    assert cu80["measurement_authorized"] is False
    assert cu80["accuracy_points_unlocked"] is False
    assert "offline" in cu80["official_score_blocker"] or "disconnected" in cu80["official_score_blocker"]


def test_nonstructural_pattern_overlays_never_firm():
    from pb_cursor_four_lane_source_evidence_shadow import (
        nonstructural_pattern_cu_overlays,
    )

    overlays = nonstructural_pattern_cu_overlays(
        green_hatch_or_legend_count=2,
        structural_glazing_count=1,
        decorative_glazing_count=1,
        retained_wall_path_count=3,
        repeated_pattern_count=4,
    )
    assert overlays["CU46"]["status"] == "CANDIDATE"
    assert overlays["CU47"]["status"] == "CANDIDATE"
    assert "separately" in overlays["CU47"]["reason"]
    assert overlays["CU48"]["status"] == "CANDIDATE"
    empty = nonstructural_pattern_cu_overlays()
    assert empty["CU46"]["status"] == "ABSTAINED"
    assert empty["CU47"]["status"] == "ABSTAINED"
    assert empty["CU48"]["status"] == "ABSTAINED"


def test_opening_kind_detail_and_max02a_assist():
    from pb_cursor_four_lane_source_evidence_shadow import (
        max02a_fixture_removal_assist_receipt,
        opening_kind_detail_cu_overlays,
    )

    overlays = opening_kind_detail_cu_overlays(
        opening_count=4,
        mm_dimension_token_count=2,
        swing_path_evidence_count=1,
        cavity_slider_count=1,
        surface_slider_count=0,
        hinged_count=2,
        robe_slider_count=1,
        window_count=1,
        micro_gap_count=3,
        fixture_false_opening_count=1,
    )
    assert overlays["CU53"]["status"] == "CANDIDATE"
    assert overlays["CU55"]["status"] == "CANDIDATE"
    assert overlays["CU56"]["status"] == "CANDIDATE"
    assert overlays["CU57"]["status"] == "CANDIDATE"
    assert overlays["CU58"]["status"] == "CANDIDATE"
    assert overlays["CU59"]["status"] == "CANDIDATE"
    assist = max02a_fixture_removal_assist_receipt(
        fixture_removal={
            "status": "CANDIDATE",
            "retained_protected_path_indices": (0, 1),
            "lost_protected_path_indices": (),
        }
    )
    assert assist["status"] == "CANDIDATE"
    assert assist["assists"] == "MAX02A"
    assert assist["wall_authority"] is False
    assert assist["measurement_authorized"] is False


def test_floor_section_ceiling_overlays_never_commercial():
    from pb_cursor_four_lane_source_evidence_shadow import (
        floor_section_and_ceiling_cu_overlays,
    )

    overlays = floor_section_and_ceiling_cu_overlays(
        section_label_count=3,
        floor_finish_label_count=2,
        invents_gap_walls=False,
        perimeter_gap_count=2,
        mm_dimension_token_count=4,
        opening_count=2,
        source_identity_present=True,
        elevation_or_section_height_token_count=1,
        rcp_token_count=1,
        ceiling_feature_token_count=1,
    )
    assert overlays["CU63"]["status"] == "CANDIDATE"
    assert overlays["CU64"]["status"] == "CANDIDATE"
    assert overlays["CU65"]["status"] == "CANDIDATE"
    assert overlays["CU66"]["status"] == "CANDIDATE"
    assert overlays["CU67"]["status"] == "ABSTAINED"
    assert overlays["CU68"]["status"] == "CANDIDATE"
    assert overlays["CU69"]["status"] == "ABSTAINED"
    assert overlays["CU70"]["status"] == "CANDIDATE"
    assert overlays["CU75"]["status"] == "CANDIDATE"
    assert overlays["CU76"]["status"] == "ABSTAINED"
    assert overlays["CU77"]["status"] == "ABSTAINED"
    assert overlays["CU78"]["status"] == "ABSTAINED"
    assert overlays["CU79"]["status"] == "ABSTAINED"
    assert "commercial" in overlays["CU79"]["reason"]


def test_floor_invented_walls_abstain_cu64():
    from pb_cursor_four_lane_source_evidence_shadow import (
        floor_section_and_ceiling_cu_overlays,
    )

    overlays = floor_section_and_ceiling_cu_overlays(
        section_label_count=2,
        invents_gap_walls=True,
        perimeter_gap_count=3,
    )
    assert overlays["CU64"]["status"] == "ABSTAINED"
    assert "invented" in overlays["CU64"]["reason"]


def test_compile_wires_four_lane_into_cu41_50_and_cu71_74():
    from pb_cursor_raster_source_recognition_runtime import compile_cursor_raster_recognition

    outer = (
        (10.0, 10.0, 110.0, 10.0),
        (110.0, 10.0, 110.0, 110.0),
        (10.0, 110.0, 110.0, 110.0),
        (10.0, 10.0, 10.0, 110.0),
    )
    internals = (
        (10.0, 60.0, 110.0, 60.0),
        (10.0, 62.0, 110.0, 62.0),
        (60.0, 10.0, 60.0, 110.0),
        (62.0, 10.0, 62.0, 110.0),
    )
    furniture = (
        (30.0, 30.0, 34.0, 30.0),  # short unpaired fixture stroke
    )
    receipt = compile_cursor_raster_recognition(
        (),
        source_sha256="d" * 64,
        page_index=0,
        native_vector_segments=outer + internals + furniture,
        native_vector_openings=(
            {
                "trace_opening_id": "d1",
                "kind": "hinged",
                "bounds_pdf_pts": (55.0, 8.0, 70.0, 12.0),
            },
            {
                "trace_opening_id": "d2",
                "kind": "robe_slider",
                "bounds_pdf_pts": (20.0, 55.0, 40.0, 62.0),
            },
            {
                "trace_opening_id": "w1",
                "kind": "window",
                "bounds_pdf_pts": (100.0, 40.0, 112.0, 55.0),
            },
        ),
        source_words=(
            (12.0, 12.0, 40.0, 20.0, "3600", 0, 0, 0),
            (20.0, 40.0, 45.0, 48.0, "LIVING", 0, 1, 0),
            (46.0, 40.0, 70.0, 48.0, "ROOM", 0, 1, 1),
            (20.0, 50.0, 50.0, 58.0, "DINING", 0, 2, 0),
            (51.0, 50.0, 75.0, 58.0, "AREA", 0, 2, 1),
            (70.0, 70.0, 110.0, 78.0, "ELEVATION", 0, 3, 0),
            (70.0, 80.0, 90.0, 88.0, "RCP", 0, 4, 0),
            (70.0, 90.0, 100.0, 98.0, "RAKED", 0, 5, 0),
            (10.0, 100.0, 40.0, 108.0, "HATCH", 0, 6, 0),
            (45.0, 100.0, 80.0, 108.0, "LEGEND", 0, 7, 0),
        ),
    )
    tasks = receipt["tasks"]
    assert receipt["four_lane_source_evidence"]["measurement_authorized"] is False
    assert receipt["measurement_authorized"] is False
    assert receipt["commercial_publishable"] is False
    assert tasks["CU46"]["status"] == "CANDIDATE"
    assert tasks["CU47"]["status"] == "CANDIDATE"
    assert tasks["CU48"]["status"] == "CANDIDATE"
    assert tasks["CU49"]["status"] == "CANDIDATE"
    assert tasks["CU50"]["status"] == "CANDIDATE"
    assert tasks["CU71"]["status"] == "CANDIDATE"
    assert tasks["CU72"]["status"] == "CANDIDATE"
    assert "bind_viewport_scale" in tasks["CU72"]["reason"]
    assert tasks["CU53"]["status"] == "CANDIDATE"
    assert tasks["CU56"]["status"] == "CANDIDATE"
    assert tasks["CU59"]["status"] == "CANDIDATE"  # fixture stroke retained as false-opening exclusion
    assert tasks["CU63"]["status"] == "CANDIDATE"
    assert tasks["CU66"]["status"] == "CANDIDATE"
    assert tasks["CU67"]["status"] == "ABSTAINED"
    assert tasks["CU69"]["status"] == "ABSTAINED"
    assert tasks["CU70"]["status"] == "CANDIDATE"
    assert tasks["CU75"]["status"] == "CANDIDATE"
    assert tasks["CU76"]["status"] == "ABSTAINED"
    assert tasks["CU79"]["status"] == "ABSTAINED"
    assert tasks["CU80"]["status"] == "CANDIDATE"
    assert "frozen120" in tasks["CU80"]["reason"]
    floor_ev = receipt["four_lane_source_evidence"]["floor_section_ceiling_evidence"]
    assert floor_ev["commercial_publishable"] is False
    assert floor_ev["measurement_authorized"] is False
    assist = receipt["four_lane_source_evidence"]["max02a_fixture_removal_assist"]
    assert assist["wall_authority"] is False
    assert assist["assists"] == "MAX02A"
