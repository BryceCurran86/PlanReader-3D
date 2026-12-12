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
