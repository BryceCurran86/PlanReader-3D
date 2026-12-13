"""Cursor MB05/MB06/MB07 shadow assist — never FIRM."""
from __future__ import annotations

from pb_cursor_mb_exclusion_net_openplan_shadow import (
    classify_internal_exclusion_rings_shadow,
    cursor_mb05_mb06_mb07_packet,
    grouped_open_plan_section_floor_evidence_shadow,
    net_physical_room_area_candidate_shadow,
)


def _square(x0, y0, s):
    return ((x0, y0), (x0 + s, y0), (x0 + s, y0 + s), (x0, y0 + s))


def test_mb05_classifies_compact_fixture_vs_walled_cavity():
    parent = _square(0, 0, 200)
    fixture_hole = _square(20, 20, 20)  # compact, no wall hits
    cavity_hole = _square(120, 40, 60)  # larger + wall path hits
    packet = classify_internal_exclusion_rings_shadow(
        parent_ring_pdf_pts=parent,
        interior_hole_rings_pdf_pts=(fixture_hole, cavity_hole),
        fixture_candidate_bboxes=((18, 18, 42, 42),),
        fixture_typed_count=1,
        bounding_wall_path_indices_per_hole=((), (10, 11, 12)),
        page_index=6,
        source_sha256="a" * 64,
    )
    assert packet["wall_authority"] is False
    assert packet["measurement_authorized"] is False
    assert packet["deletes_exclusion_geometry"] is False
    by_idx = {r["exclusion_index"]: r for r in packet["classifications"]}
    assert by_idx[0]["classification"] == "removable_fixture"
    assert by_idx[0]["status"] == "CANDIDATE"
    assert by_idx[1]["classification"] == "structural_wall_cavity"
    assert by_idx[1]["status"] == "CANDIDATE"


def test_mb05_conflict_abstains():
    parent = _square(0, 0, 100)
    hole = _square(10, 10, 20)
    packet = classify_internal_exclusion_rings_shadow(
        parent_ring_pdf_pts=parent,
        interior_hole_rings_pdf_pts=(hole,),
        fixture_candidate_bboxes=((8, 8, 35, 35),),
        fixture_typed_count=2,
        bounding_wall_path_indices_per_hole=((1, 2, 3),),
    )
    row = packet["classifications"][0]
    assert row["classification"] == "ambiguous_exclusion"
    assert row["status"] == "ABSTAINED"


def test_mb06_net_subtracts_classified_only_and_blocks_on_ambiguous():
    parent = _square(0, 0, 100)  # 10000
    classifications = (
        {"classification": "structural_wall_cavity", "area_pt2": 400.0},
        {"classification": "removable_fixture", "area_pt2": 100.0},
    )
    ok = net_physical_room_area_candidate_shadow(
        parent_ring_pdf_pts=parent,
        exclusion_classifications=classifications,
        bound_mm_per_pt=25.4,  # caller-supplied only
    )
    assert ok["status"] == "CANDIDATE"
    assert ok["gross_area_pt2"] == 10000.0
    assert ok["net_area_pt2"] == 9500.0
    assert ok["measurement_authorized"] is False
    assert ok["scale_authority"] is False
    assert ok["bound_mm_per_pt_supplied"] is True
    assert ok["net_area_m2_candidate"] is not None

    blocked = net_physical_room_area_candidate_shadow(
        parent_ring_pdf_pts=parent,
        exclusion_classifications=classifications
        + ({"classification": "ambiguous_exclusion", "area_pt2": 50.0},),
    )
    assert blocked["status"] == "ABSTAINED"
    assert blocked["ambiguous_exclusion_pt2"] == 50.0
    # Ambiguous not subtracted from candidate net figure
    assert blocked["net_area_pt2"] == 9500.0


def test_mb07_groups_labels_without_partition_and_blocks_with_wall():
    parent = _square(0, 0, 300)
    labels = (
        {"text": "ZONE A", "bbox": (40, 40, 80, 55), "finish_code": "FT3"},
        {"text": "ZONE B", "bbox": (200, 40, 250, 55), "finish_code": "FT3"},
        {"text": "ZONE C", "bbox": (100, 200, 160, 220), "finish_code": "FT3"},
    )
    grouped = grouped_open_plan_section_floor_evidence_shadow(
        section_labels=labels,
        parent_ring_pdf_pts=parent,
        shared_finish_codes=("FT3",),
        page_index=6,
    )
    assert grouped["status"] == "CANDIDATE"
    assert grouped["section_count"] == 3
    assert grouped["physical_parent_grouped"] is True
    assert grouped["invents_section_walls"] is False
    assert grouped["floor_measurement_complete"] is False
    assert grouped["commercial_publishable"] is False
    assert "FT3" in grouped["shared_finish_codes"]

    # Vertical wall between ZONE A and ZONE B midpoints
    blocked = grouped_open_plan_section_floor_evidence_shadow(
        section_labels=labels[:2],
        parent_ring_pdf_pts=parent,
        wall_segment_bboxes=((140, 20, 150, 80),),
    )
    assert blocked["status"] == "ABSTAINED"
    assert blocked["blocked_pair_count"] >= 1
    assert blocked["physical_parent_grouped"] is False


def test_mb07_does_not_use_job_names_as_authority_keys():
    src = open("pb_cursor_mb_exclusion_net_openplan_shadow.py", encoding="utf-8").read()
    for banned in ("Food Prep", "Wash Up", "Dry Store", "Maryborough", "FOOD PREP"):
        assert banned not in src


def test_composed_packet_without_rings_still_runs_mb07_labels():
    labels = (
        {"text": "ZONE A", "bbox": (40, 40, 80, 55), "finish_code": "FT3"},
        {"text": "ZONE B", "bbox": (200, 40, 250, 55), "finish_code": "FT3"},
    )
    packet = cursor_mb05_mb06_mb07_packet(
        rings=(),
        section_labels=labels,
        page_index=6,
    )
    assert packet["reason"] == "no_candidate_room_rings_mb07_label_assist_only"
    assert packet["mb05"]["status"] == "ABSTAINED"
    assert packet["mb06"]["status"] == "ABSTAINED"
    assert packet["mb07"]["status"] == "CANDIDATE"
    assert packet["mb07"]["section_count"] == 2
    assert packet["first_failing_gate"] == (
        "layered_room_rings_unavailable_open_to_exterior_or_empty"
    )
    # Raw unmarked page words must not mint section groups without a parent.
    raw_words = (
        {"text": "NOTE", "bbox": (40, 40, 80, 55)},
        {"text": "SCALE", "bbox": (200, 40, 250, 55)},
    )
    raw_packet = cursor_mb05_mb06_mb07_packet(rings=(), section_labels=raw_words)
    assert raw_packet["mb07"]["status"] == "ABSTAINED"


def test_composed_packet_from_rings_and_fixture_evidence():
    ring = {
        "polygon_pdf_pts": _square(0, 0, 200),
        "interior_hole_rings_pdf_pts": (_square(30, 30, 15),),
        "bounding_wall_path_indices": (),
    }
    fx = {
        "fx02_typed_fixture_identity_candidates": {
            "typed_count": 1,
            "candidates": [
                {
                    "bbox_pdf_pts": (28, 28, 48, 48),
                    "fixture_type": "equipment",
                }
            ],
        }
    }
    labels = (
        {"text": "PREP", "bbox": (60, 60, 90, 75), "finish_code": "FT3"},
        {"text": "STORE", "bbox": (120, 60, 160, 75), "finish_code": "FT3"},
    )
    packet = cursor_mb05_mb06_mb07_packet(
        rings=(ring,),
        fixture_restore_evidence=fx,
        section_labels=labels,
        page_index=6,
        source_sha256="b" * 64,
    )
    assert packet["lane"] == "cursor_mb05_mb06_mb07"
    assert packet["measurement_authorized"] is False
    assert packet["commercial_publishable"] is False
    assert packet["mb05"]["removable_fixture_count"] >= 1
    assert packet["mb06"]["gross_area_pt2"] > 0
    assert packet["mb07"]["status"] == "CANDIDATE"
