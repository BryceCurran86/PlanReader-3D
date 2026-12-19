"""General unit tests for nearest window label binding and thin-line fixture sub-region consolidation."""
from __future__ import annotations

import math

from pb_residential_opening_rules import bind_nearest_opening_labels, measure_opening_with_jamb_rule
from pb_residential_room_geometry import consolidate_fixture_split_subregions


def test_general_window_label_binding_mm_pair_wrapped_and_compact():
    # Scale: 35.28 mm/pt -> 1810mm = 51.3pt, 910mm = 25.8pt, 900mm = 25.5pt
    openings = [
        {"opening_id": "w1", "kind": "window", "bounds_pdf_pts": [100.0, 100.0, 151.3, 102.5]},
        {"opening_id": "w2", "kind": "window", "bounds_pdf_pts": [200.0, 100.0, 225.8, 102.5]},
        {"opening_id": "w3", "kind": "window", "bounds_pdf_pts": [300.0, 100.0, 302.5, 125.5]},
    ]
    words = [
        # Single-line mm pair: 1,200 - 1,810 asw
        (105.0, 92.0, 120.0, 97.0, "1,200", 0, 0, 0),
        (121.0, 92.0, 124.0, 97.0, "-", 0, 0, 1),
        (125.0, 92.0, 140.0, 97.0, "1,810", 0, 0, 2),
        (141.0, 92.0, 150.0, 97.0, "asw", 0, 0, 3),
        # Two-line wrapped mm pair: "1,800 -" / "910 asw obs"
        (202.0, 88.0, 220.0, 93.0, "1,800", 1, 0, 0),
        (221.0, 88.0, 224.0, 93.0, "-", 1, 0, 1),
        (202.0, 94.0, 212.0, 98.0, "910", 1, 1, 0),
        (213.0, 94.0, 222.0, 98.0, "asw", 1, 1, 1),
        (223.0, 94.0, 232.0, 98.0, "obs", 1, 1, 2),
        # Compact code: "18 - 09 adh"
        (305.0, 108.0, 312.0, 113.0, "18", 2, 0, 0),
        (313.0, 108.0, 316.0, 113.0, "-", 2, 0, 1),
        (317.0, 108.0, 324.0, 113.0, "09", 2, 0, 2),
        (325.0, 108.0, 336.0, 113.0, "adh", 2, 0, 3),
        # Unrelated niche nearby w2 must be ignored
        (200.0, 104.0, 225.0, 108.0, "04 - 06 Niche", 3, 0, 0),
    ]
    bound = bind_nearest_opening_labels(openings, words, mm_per_pt=35.28)
    m1 = measure_opening_with_jamb_rule(bound[0], mm_per_pt=35.28, default_head_height_mm=2100.0)
    m2 = measure_opening_with_jamb_rule(bound[1], mm_per_pt=35.28, default_head_height_mm=2100.0)
    m3 = measure_opening_with_jamb_rule(bound[2], mm_per_pt=35.28, default_head_height_mm=2100.0)

    assert m1.opening_height_mm == 1200.0 and m1.printed_width_mm == 1810.0 and m1.glazing_type == "sliding_glass"
    assert m2.opening_height_mm == 1800.0 and m2.printed_width_mm == 910.0 and m2.glazing_type == "obscure_sliding_glass"
    assert m3.opening_height_mm == 1800.0 and m3.printed_width_mm == 900.0 and m3.glazing_type == "double_hung"


def test_general_fixture_subregion_consolidation_merges_thin_line_and_blocks_walls_and_ties():
    # Scale: 50 mm/pt, nominal wall thickness: 100 mm -> thin line threshold = 35 mm = 0.70 pt
    # Parent ENS (2m x 2m = 40x40 pt) + Shower sub-region separated by 0.40 pt thin glass line (20 mm)
    # Plus separate room BED separated by 2.0 pt real wall (100 mm) -> must NOT merge!
    # Plus ambiguous sub-region touching BOTH ENS and BED via 0.40 pt -> must NOT merge!
    regions = [
        {"region_id": "ens", "display_name": "ENS.", "labels": ["ENS."], "role": "named_region", "polygon_pdf_pts": [(0, 0), (40, 0), (40, 40), (0, 40)]},
        {"region_id": "shower", "display_name": "Unlabelled", "labels": [], "role": "unclassified_enclosed_region", "polygon_pdf_pts": [(40.4, 0), (60, 0), (60, 20), (40.4, 20)]},
        {"region_id": "bed", "display_name": "BED 1", "labels": ["BED 1"], "role": "named_region", "polygon_pdf_pts": [(0, 42), (40, 42), (40, 82), (0, 82)]},
        {"region_id": "ambig", "display_name": "Unlabelled", "labels": [], "role": "unclassified_enclosed_region", "polygon_pdf_pts": [(0, 40.3), (10, 40.3), (10, 41.7), (0, 41.7)]},
    ]
    consolidated, summary = consolidate_fixture_split_subregions(
        regions, [], mm_per_pt=50.0, nominal_wall_thickness_mm=100.0,
    )
    assert summary["consolidated_count"] == 1
    assert summary["wall_inventory_unchanged"] is True
    ids = {r["region_id"] for r in consolidated}
    assert ids == {"ens", "bed", "ambig"}
    ens = next(r for r in consolidated if r["region_id"] == "ens")
    assert ens["consolidated_subregion_ids"] == ["shower"]


def test_floor_finish_excludes_spec_notes_and_applies_11mm_extension():
    from pb_residential_materials_measurements import (
        compute_independent_residential_measurements,
        identify_room_flooring_finishes,
    )

    regions = [
        {"region_id": "gar", "display_name": "GARAGE", "role": "named_region", "polygon_pdf_pts": [(0, 0), (60, 0), (60, 60), (0, 60)]},
        {"region_id": "liv", "display_name": "LIVING", "role": "named_region", "polygon_pdf_pts": [(60, 0), (100, 0), (100, 50), (60, 50)]},
    ]
    words = [
        (10.0, 10.0, 25.0, 14.0, "EPOXY", 0, 0, 0),
        (10.0, 20.0, 45.0, 24.0, "VINYL", 0, 1, 0),
        (25.0, 20.0, 45.0, 24.0, "THICKNESS:", 0, 1, 1),
        (46.0, 20.0, 55.0, 24.0, "4.5mm", 0, 1, 2),
        (70.0, 10.0, 85.0, 14.0, "VINYL", 1, 0, 0),
        (70.0, 20.0, 85.0, 24.0, "TIMBER", 1, 1, 0),
        (86.0, 20.0, 95.0, 24.0, "POST", 1, 1, 1),
    ]
    fin = identify_room_flooring_finishes(regions, words)
    assert fin["gar"]["flooring_finish"] == "epoxy"
    assert fin["liv"]["flooring_finish"] == "vinyl"

    meas = compute_independent_residential_measurements(
        regions,
        [],
        mm_per_pt=100.0,
        wall_height_mm=2590.0,
        page_words=words,
        apply_plasterboard_allowance=False,
        apply_flooring_extension=True,
        flooring_extension_mm=11.0,
        apply_doorway_extensions=False,
    )
    gar_row = next(r for r in meas["floor_measurements"] if r["region_id"] == "gar")
    liv_row = next(r for r in meas["floor_measurements"] if r["region_id"] == "liv")
    assert gar_row["flooring_extension_mm"] == 0.0
    assert gar_row["finished_installation_area_m2"] == gar_row["raw_polygon_area_m2"]
    assert liv_row["flooring_extension_mm"] == 11.0
    assert liv_row["finished_installation_area_m2"] > liv_row["raw_polygon_area_m2"]


def test_bind_nearest_opening_labels_doors_and_stackers():
    openings = [
        {"opening_id": "d1", "opening_category": "hinged_door", "label": None, "bounds_pdf_pts": [10.0, 10.0, 19.3, 12.0]},
        {"opening_id": "d2", "opening_category": "sliding_door", "label": None, "bounds_pdf_pts": [100.0, 10.0, 127.1, 12.0]},
        {"opening_id": "d3", "opening_category": "garage_door", "label": None, "bounds_pdf_pts": [200.0, 10.0, 248.0, 12.0]},
    ]
    words = [
        (12.0, 13.0, 17.0, 16.0, "870", 0, 0, 0),
        (12.0, 17.0, 25.0, 20.0, "100", 0, 1, 0),
        (26.0, 17.0, 35.0, 20.0, "STEP", 0, 1, 1),
        (105.0, 14.0, 125.0, 17.0, "21 - 27 - assd", 1, 0, 0),
        (210.0, 12.0, 245.0, 15.0, "2,100 - 4,800 Panel Lift Door", 2, 0, 0),
    ]
    bound = bind_nearest_opening_labels(openings, words, mm_per_pt=100.0)
    assert bound[0]["label"] == "870"
    assert bound[0]["printed_width_mm"] == 870.0
    assert bound[1]["opening_category"] == "stacker"
    assert bound[1]["height_mm"] == 2100.0 and bound[1]["width_mm"] == 2700.0
    assert bound[2]["height_mm"] == 2100.0 and bound[2]["width_mm"] == 4800.0


def test_bind_opening_wall_hosts_and_non_opening_numeric_filter():
    from pb_residential_opening_rules import build_opening_completeness_audit

    regions = [
        {"region_id": "bed1", "display_name": "BED 1", "role": "named_region", "polygon_pdf_pts": [(0, 0), (40, 0), (40, 40), (0, 40)]},
        {"region_id": "wir", "display_name": "WIR", "role": "named_region", "polygon_pdf_pts": [(42, 0), (62, 0), (62, 40), (42, 40)]},
    ]
    openings = [
        {"opening_id": "d_int", "opening_category": "hinged_door", "label": "870", "bounds_pdf_pts": [40.0, 15.0, 42.0, 24.0]},
        {"opening_id": "w_ext", "opening_category": "window", "label": "1218 SGW", "bounds_pdf_pts": [10.0, -1.0, 28.0, 1.0]},
    ]
    rejected = [
        {"label": "1110", "reason": "no_drawn_door_gap_of_the_printed_width", "opening_category": None},
        {"label": "870 CSD", "reason": "several_drawn_door_gaps_tie", "opening_category": "cavity_slider"},
    ]
    audit = build_opening_completeness_audit(openings, rejected, mm_per_pt=100.0, regions=regions)
    assert audit["host_bound_count"] == 2
    assert audit["internal_opening_count"] == 1
    assert audit["external_opening_count"] == 1
    assert audit["genuine_rejected_opening_count"] == 1
    d_int = next(o for o in audit["openings"] if o["opening_id"] == "d_int")
    w_ext = next(o for o in audit["openings"] if o["opening_id"] == "w_ext")
    assert d_int["wall_location"] == "internal" and d_int["host_wall_id"] == "wall-host:bed1|wir"
    assert w_ext["wall_location"] == "external" and w_ext["host_wall_id"] == "wall-host:bed1|EXTERIOR"
    assert audit["rejected_candidates"][0]["classification"] == "non_opening_numeric_annotation"
    assert audit["rejected_candidates"][1]["classification"] == "rejected_opening_candidate"


def test_block_level_timber_exclusion_wet_area_fw_tiles_and_parent_continuity():
    from pb_residential_materials_measurements import identify_room_flooring_finishes

    regions = [
        {"region_id": "bed1", "display_name": "BED 1", "role": "named_region", "polygon_pdf_pts": [(0, 0), (40, 0), (40, 40), (0, 40)]},
        {"region_id": "wir", "display_name": "WIR", "role": "named_region", "polygon_pdf_pts": [(42, 0), (62, 0), (62, 40), (42, 40)]},
        {"region_id": "bath", "display_name": "BATH", "role": "named_region", "polygon_pdf_pts": [(0, 42), (40, 42), (40, 80), (0, 80)]},
        {"region_id": "hall", "display_name": "HALL", "role": "named_region", "polygon_pdf_pts": [(42, 42), (62, 42), (62, 80), (42, 80)]},
    ]
    # Block 1 inside bed1: multi-line "140x140" / "TIMBER" / "POST" + "VINYL"
    # Block 2 inside bath: "FW" + "MAX 1:80 FALL"
    words = [
        (10.0, 10.0, 20.0, 14.0, "VINYL", 0, 0, 0),
        (10.0, 20.0, 20.0, 23.0, "140x140", 1, 0, 0),
        (10.0, 24.0, 20.0, 27.0, "TIMBER", 1, 1, 0),
        (10.0, 28.0, 20.0, 31.0, "POST", 1, 2, 0),
        (10.0, 50.0, 16.0, 54.0, "FW", 2, 0, 0),
        (10.0, 60.0, 28.0, 64.0, "MAX 1:80 FALL", 3, 0, 0),
    ]
    openings = [
        {"opening_id": "d_wir", "adjacent_room_ids": ["bed1", "wir"], "bounds_pdf_pts": [40.0, 15.0, 42.0, 24.0]},
        # hall connects to BOTH vinyl (wir/bed1) and tiles (bath) -> must stay unspecified (no guessing!)
        {"opening_id": "d_h1", "adjacent_room_ids": ["wir", "hall"], "bounds_pdf_pts": [45.0, 40.0, 55.0, 42.0]},
        {"opening_id": "d_h2", "adjacent_room_ids": ["bath", "hall"], "bounds_pdf_pts": [40.0, 55.0, 42.0, 65.0]},
    ]
    fin = identify_room_flooring_finishes(regions, words, openings=openings, mm_per_pt=100.0)
    assert fin["bed1"]["flooring_finish"] == "vinyl"
    assert fin["wir"]["flooring_finish"] == "vinyl"
    assert fin["wir"]["finish_source"].startswith("inherited_from_connected_room:")
    assert fin["bath"]["flooring_finish"] == "tiles"
    assert fin["bath"]["finish_source"] == "wet_area_floor_waste_fall_evidence"
    assert fin["hall"]["flooring_finish"] == "unspecified"


def test_full_engine_external_walls_tile_skirting_architrave_sides_and_exact_framing():
    from pb_unified_building_takeoff import (
        build_unified_nine_trade_takeoff,
        export_nine_trade_boq_csv,
    )

    regions = [
        {"region_id": "bed1", "display_name": "BED 1", "role": "named_region", "polygon_pdf_pts": [(0, 0), (40, 0), (40, 40), (0, 40)]},
        {"region_id": "bath", "display_name": "BATH", "role": "named_region", "polygon_pdf_pts": [(41, 0), (61, 0), (61, 40), (41, 40)]},
    ]
    openings = [
        # External entry door -> 1 architrave side, deducted from external facade wall
        {"opening_id": "d_ext", "opening_category": "hinged_door", "label": "1200", "printed_width_mm": 1200.0, "wall_location": "external", "bounds_pdf_pts": [10.0, -1.0, 22.0, 1.0]},
        # Internal door -> 2 architrave sides, NOT deducted from external facade wall
        {"opening_id": "d_int", "opening_category": "hinged_door", "label": "870", "printed_width_mm": 870.0, "wall_location": "internal", "bounds_pdf_pts": [40.0, 15.0, 41.0, 23.7]},
        # Robe slider -> 1 architrave side
        {"opening_id": "d_robe", "opening_category": "robe_slider", "label": "2 SLD DRS", "printed_width_mm": 1800.0, "wall_location": "internal", "bounds_pdf_pts": [10.0, 39.0, 28.0, 41.0]},
    ]
    space_accounting = {
        "spaces": [
            {"region_id": "bed1", "space_class": "bedroom"},
            {"region_id": "bath", "space_class": "wet_area"},
        ]
    }
    nt = build_unified_nine_trade_takeoff(
        regions=regions,
        openings=openings,
        mm_per_pt=100.0,
        wall_height_mm=2590.0,
        joinery_head_height_mm=2100.0,
        dominant_pitch_degrees=15.0,
        space_accounting=space_accounting,
        companion_framing_specs={"truss_spacing_mm": 900, "batten_spacing_mm": 600, "wind_class": "N3"},
    )
    wm = nt["measurements"]["wall_measurements"]
    assert wm["external_wall_gross_area_m2"] > 0
    assert wm["external_wall_net_area_m2"] < wm["external_wall_gross_area_m2"]
    assert wm["external_deducted_opening_ids"] == ["d_ext"]
    assert wm["internal_dry_plasterboard_net_m2"] > 0
    assert wm["internal_wet_area_net_m2"] > 0

    sk = nt["skirting"]
    assert sk["total_net_skirting_lm"] > 0
    assert sk["total_wet_area_tile_skirting_lm"] > 0

    arch_by_id = {i["opening_id"]: i for i in nt["architraves"]["items"]}
    assert arch_by_id["d_ext"]["trimmed_sides"] == 1
    assert arch_by_id["d_int"]["trimmed_sides"] == 2
    assert arch_by_id["d_robe"]["trimmed_sides"] == 1

    fr = nt["framing"]
    assert fr["wall_run_basis"] == "exact_envelope_and_shared_partition_geometry"
    assert fr["total_wall_plates_lm"] == round(fr["estimated_wall_frame_run_lm"] * 3.0, 3)
    assert fr["total_lintel_order_length_lm"] > fr["total_lintel_clear_span_lm"]
    assert fr["source_truss_spacing_mm"] == 900
    assert fr["estimated_truss_count"] >= 7
    assert fr["wind_class"] == "N3"

    csv_text = export_nine_trade_boq_csv(nt)
    assert "Total external wall area, openings taken out" in csv_text
    assert "Tile skirting" in csv_text
    assert "Wall plates, one bottom and two top" in csv_text
