"""Unit tests for general roof, gable, eaves/soffit, fascia, gutter, downpipe, external finish & live costing."""
from __future__ import annotations

import fitz

from pb_residential_roof_exterior_costing import (
    compute_live_trade_costing,
    export_priced_boq_csv,
    extract_and_measure_roof_exterior_envelope,
)
from pb_unified_building_takeoff import build_unified_nine_trade_takeoff


def test_roof_eaves_fascia_gutter_downpipe_gables_and_external_finishes(tmp_path):
    pdf = tmp_path / "house_set.pdf"
    with fitz.open() as doc:
        # Page 1: Floor Plan
        p0 = doc.new_page()
        p0.insert_text((40, 40), "FLOOR PLAN")
        p0.insert_text((40, 60), "DP | DOWNPIPE LEGEND")  # must NOT be counted as a drawn DP
        p0.insert_text((100, 100), "ALFRESCO 24.00 m2")
        # Page 2: Elevations
        p1 = doc.new_page()
        p1.insert_text((40, 40), "SELECTED COLORBOND ROOF SHEETING @ 22° PITCH")
        p1.insert_text((40, 60), "Selected Colorbond roof sheeting @ 5° Pitch")
        p1.insert_text((40, 80), "JAMES HARDIE NEWPORT BOARD CLADDING")
        p1.insert_text((40, 100), "THE EAVES OVERHANG IS TO BE LINED WITH 4.5mm F/C SHEETING")
        p1.insert_text((40, 120), "600")
        p1.insert_text((80, 120), "600")
        p1.insert_text((120, 120), "600")
        # Page 3: Roof Plan
        p2 = doc.new_page()
        p2.insert_text((40, 40), "ROOF PLAN")
        p2.insert_text((40, 60), "SELECTED COLORBOND FASCIA & GUTTER.")
        for x, y in [(100, 100), (200, 100), (100, 200), (200, 200), (150, 200), (150, 100)]:
            p2.insert_text((x, y), "DP")
        doc.save(pdf)

    regions = [
        {"region_id": "r1", "display_name": "LIVING", "role": "named_region", "polygon_pdf_pts": [(0, 0), (100, 0), (100, 80), (0, 80)]},
    ]
    registration = {
        "sheets": [
            {"page_index": 0, "sheet_role": "floor_plan"},
            {"page_index": 1, "sheet_role": "elevation"},
            {"page_index": 2, "sheet_role": "roof_plan"},
        ]
    }
    res = extract_and_measure_roof_exterior_envelope(
        pdf,
        regions=regions,
        mm_per_pt=100.0,  # 10m x 8m = 80 m2 envelope, 36m perimeter
        wall_height_mm=2700.0,
        dominant_pitch_degrees=22.0,
        registration=registration,
        floor_plan_page_index=0,
        external_wall_net_area_m2=82.5,
        external_wall_gross_area_m2=97.2,
        exterior_perimeter_m=36.0,
    )
    rd = res["roof_and_drainage"]
    ef = res["external_finishes"]
    assert rd["status"] == "PROVISIONAL_ENVELOPE_ESTIMATE"
    assert rd["quantity_authorized"] is False
    assert rd["complex_roof_reconstruction"]["section_count"] >= 1
    assert rd["roof_material"] == "colorbond_sheet_roofing"
    assert rd["eave_overhang_mm"] == 600
    assert rd["eaves_soffit_area_m2"] > 20.0
    assert rd["fascia_lm"] > 36.0
    assert rd["gutter_lm"] == rd["fascia_lm"]
    assert rd["downpipe_count"] == 6
    assert rd["total_downpipe_drop_lm"] == round(6 * 2.7, 3)
    assert rd["secondary_patio_roof_sheeting_area_m2"] > 24.0
    assert rd["gables"]["kept_separate_from_roof_sheeting"] is True
    assert rd["gables"]["gable_evidenced"] is False
    assert rd["gables"]["gable_wall_area_m2"] == 0.0
    assert ef["primary_cladding_system"] == "james_hardie_weatherboard_cladding"
    assert ef["external_wall_net_area_m2"] == 82.5


def test_live_trade_costing_exact_decimal_overrides_and_csv(tmp_path):
    regions = [
        {"region_id": "bed1", "display_name": "BED 1", "role": "named_region", "polygon_pdf_pts": [(0, 0), (40, 0), (40, 40), (0, 40)]},
    ]
    openings = [
        {"opening_id": "d1", "opening_category": "hinged_door", "label": "870", "printed_width_mm": 870.0, "wall_location": "external", "bounds_pdf_pts": [10.0, -1.0, 18.7, 1.0]},
    ]
    nt = build_unified_nine_trade_takeoff(
        regions=regions,
        openings=openings,
        mm_per_pt=100.0,
        wall_height_mm=2590.0,
        joinery_head_height_mm=2100.0,
        dominant_pitch_degrees=12.0,
        space_accounting={"spaces": [{"region_id": "bed1", "space_class": "bedroom"}]},
    )
    roof_ext = {
        "roof_and_drainage": {
            "sloped_main_roof_sheeting_area_m2": 22.5,
            "eaves_soffit_area_m2": 7.8,
            "fascia_lm": 18.4,
            "gutter_lm": 18.4,
            "downpipe_count": 2,
        }
    }
    cost = compute_live_trade_costing(
        nt,
        roof_exterior=roof_ext,
        rate_overrides={"fascia": 25.00, "gutters": 22.00},
        margin_pct=15.0,
        gst_pct=10.0,
    )
    assert cost["double_billing_prevented"] is True
    assert cost["subtotal_ex_gst"] > 0
    assert cost["margin_amount"] > 0
    assert cost["gst_amount"] > 0
    assert cost["grand_total_inc_gst"] == round(cost["total_ex_gst"] + cost["gst_amount"], 2)
    by_key = {l["rate_key"]: l for l in cost["lines"]}
    assert by_key["fascia"]["unit_rate"] == 25.0
    assert by_key["fascia"]["rate_source"] == "owner_override"
    assert by_key["gutters"]["unit_rate"] == 22.0
    assert by_key["downpipes"]["quantity"] == 2
    csv_out = export_priced_boq_csv(cost)
    assert "Grand Total (Inc GST, AUD)" in csv_out
    assert "fascia" in csv_out


def test_repriced_candidate_costing_keeps_review_reasons():
    takeoff = {
        "quantity_authorized": False,
        "measurements": {"wall_measurements": {"internal_dry_plasterboard_net_m2": 10.0},
                         "total_ceiling_area_m2": 15.0},
        "schedule": {"rows": [
            {"key": "inner_wall", "status": "Needs review", "note": "Opening height unverified"},
        ], "storeys_may_overlap": True},
    }
    cost = compute_live_trade_costing(
        takeoff,
        roof_exterior={"roof_and_drainage": {"fascia_lm": 12.0}},
        rate_overrides={"fascia": 25.0},
    )
    lines = {line["rate_key"]: line for line in cost["lines"]}
    assert "Opening height unverified" in lines["internal_walls_dry_plasterboard"]["check_first"]
    assert "not authorised" in lines["ceilings_lined"]["check_first"].lower()
    assert "more than one floor" in lines["fascia"]["check_first"].lower()
    assert "not authorised" in lines["fascia"]["check_first"].lower()
    assert lines["fascia"]["quantity"] == 12.0 and lines["fascia"]["unit_rate"] == 25.0
    csv_out = export_priced_boq_csv(cost)
    assert "Opening height unverified" in csv_out
    from pb_residential_roof_exterior_costing import apply_costing_review_holds
    before = [line["check_first"] for line in cost["lines"]]
    apply_costing_review_holds(cost, takeoff)
    assert [line["check_first"] for line in cost["lines"]] == before


def test_incomplete_opening_counts_hold_related_prices_when_repriced():
    from pb_residential_takeoff_schedule import build_takeoff_schedule

    takeoff = {
        "openings": [{"opening_id": "w1", "opening_category": "window", "opening_area_m2": 1.0}],
        "trade_ledger": [
            {"trade": "2_doors", "primary_quantity": 1},
            {"trade": "3_windows", "primary_quantity": 1},
        ],
        "architraves": {"total_architrave_lm": 10.0},
        "skirting": {"total_net_skirting_lm": 7.0, "total_wet_area_tile_skirting_lm": 2.0},
        "framing": {"total_lintel_order_length_lm": 4.0, "lintel_count": 2},
        "complete_trades": {"waterproofing": {"doorway_waterstop_angles_lm": 1.0}},
    }
    takeoff["schedule"] = build_takeoff_schedule(
        takeoff, tags_not_read=[{"kind": "door", "tags_printed": 5, "openings_read": 1}],
    )
    for overrides in ({}, {"windows_supply_finish": 500.0}):
        cost = compute_live_trade_costing(takeoff, rate_overrides=overrides)
        lines = {line["rate_key"]: line for line in cost["lines"]}
        for key in ("doors_supply_hang", "windows_supply_finish", "framing_lintels", "architraves",
                    "skirting_timber", "skirting_wet_tile", "waterproofing_waterstop_angles"):
            assert "plan tags" in lines[key]["check_first"].lower()
        assert "plan tags" in export_priced_boq_csv(cost).lower()


def test_incomplete_floor_and_ceiling_hold_related_prices_when_repriced():
    from pb_residential_takeoff_schedule import build_takeoff_schedule

    takeoff = {"measurements": {
        "floor_measurements": [
            {"region_id": "a", "finished_installation_area_m2": 10.0},
            {"region_id": "b", "finished_installation_area_m2": None},
        ],
        "floor_totals_by_finish_m2": {"carpet": 10.0, "tiles": 3.0},
        "ceiling_measurements": [
            {"region_id": "a", "display_name": "A", "measured_ceiling_area_m2": 8.0},
            {"region_id": "b", "display_name": "B", "measured_ceiling_area_m2": None},
        ],
        "total_ceiling_area_m2": 8.0,
    }, "complete_trades": {"roof_details_and_insulation": {"insulation": {"ceiling_batts_area_m2": 8.0}}},
        "roof_and_exterior": {"roof_and_drainage": {"sloped_main_roof_sheeting_area_m2": 25.0}}}
    takeoff["schedule"] = build_takeoff_schedule(takeoff)
    for overrides in ({}, {"flooring_tiles": 99.0}):
        cost = compute_live_trade_costing(takeoff, roof_exterior=takeoff["roof_and_exterior"], rate_overrides=overrides)
        lines = {line["rate_key"]: line for line in cost["lines"]}
        for key in ("flooring_standard", "flooring_tiles"):
            assert "not measured" in lines[key]["check_first"].lower()
        for key in ("ceilings_lined", "insulation_ceiling_batts"):
            assert "ceiling shape not settled" in lines[key]["check_first"].lower()
        assert not lines["roof_sheeting_main"].get("check_first")
        assert "ceiling shape not settled" in export_priced_boq_csv(cost).lower()


def test_fixture_and_junction_price_rows_retain_their_schedule_holds():
    from pb_residential_takeoff_schedule import build_takeoff_schedule

    takeoff = {
        "roof_and_exterior": {"ceiling_wall_junctions": {
            "total_ceiling_junction_lm": 10.0, "cornice_lm": 10.0,
        }},
        "complete_trades": {"electrical_and_plumbing": {
            "electrical": {"total_fixture_count": 2}, "plumbing": {"total_fixture_count": 1},
        }},
    }
    takeoff["schedule"] = build_takeoff_schedule(takeoff, unread_rooms=["STUDY"])
    cost = compute_live_trade_costing(takeoff, roof_exterior=takeoff["roof_and_exterior"])
    lines = {line["rate_key"]: line for line in cost["lines"]}
    assert "study" in lines["ceiling_junction_cornice"]["check_first"].lower()
    for key in ("electrical_fixtures", "plumbing_fixtures"):
        assert "check against the plan" in lines[key]["check_first"].lower()


def test_unresolved_floor_finish_and_cornice_style_hold_matching_prices():
    from pb_residential_takeoff_schedule import build_takeoff_schedule

    takeoff = {
        "measurements": {"floor_measurements": [{"region_id": "a", "finished_installation_area_m2": 10.0}],
                         "floor_totals_by_finish_m2": {"unspecified": 10.0}},
        "roof_and_exterior": {"ceiling_wall_junctions": {
            "total_ceiling_junction_lm": 10.0, "cornice_lm": 10.0, "primary_cornice_style": "not_specified",
        }},
    }
    takeoff["schedule"] = build_takeoff_schedule(takeoff)
    cost = compute_live_trade_costing(takeoff, roof_exterior=takeoff["roof_and_exterior"])
    lines = {line["rate_key"]: line for line in cost["lines"]}
    assert "review" in lines["flooring_standard"]["check_first"].lower()
    assert "not printed" in lines["ceiling_junction_cornice"]["check_first"].lower()


def test_square_set_vs_cornice_styles_and_external_soffit_timber_beading(tmp_path):
    pdf = tmp_path / "cornice_and_beading.pdf"
    with fitz.open() as doc:
        p0 = doc.new_page()
        p0.insert_text((40, 40), "FLOOR PLAN")
        p0.insert_text((40, 60), "SQUARESET CEILING IN ENSUITE FOR FULL HEIGHT TILES")
        p0.insert_text((40, 80), "SQUARESET CEILING IN BATH FOR FULL HEIGHT TILES")
        p1 = doc.new_page()
        p1.insert_text((40, 40), "ELEVATIONS")
        p1.insert_text((40, 60), "SELECTED COLORBOND ROOF SHEETING @ 20° PITCH")
        p1.insert_text((40, 80), "450")
        p1.insert_text((80, 80), "450")
        p1.insert_text((40, 100), "19x19mm TIMBER SCOTIA TO EAVES SOFFIT")
        p1.insert_text((40, 120), "90mm COVE CORNICE THROUGHOUT DRY AREAS")
        # Internal elevation with 900mm bench heights must NEVER hijack eave overhang!
        p2 = doc.new_page()
        p2.insert_text((40, 40), "INTERNAL ELEVATIONS")
        for x in (40, 80, 120, 160, 200):
            p2.insert_text((x, 100), "900")
        doc.save(pdf)

    regions = [
        {"region_id": "liv", "display_name": "LIVING", "role": "named_region", "polygon_pdf_pts": [(0, 0), (60, 0), (60, 50), (0, 50)]},
        {"region_id": "ens", "display_name": "ENS.", "role": "named_region", "polygon_pdf_pts": [(60, 0), (80, 0), (80, 30), (60, 30)]},
        {"region_id": "bath", "display_name": "BATH", "role": "named_region", "polygon_pdf_pts": [(60, 30), (80, 30), (80, 50), (60, 50)]},
    ]
    res = extract_and_measure_roof_exterior_envelope(
        pdf,
        regions=regions,
        mm_per_pt=100.0,
        wall_height_mm=2700.0,
        dominant_pitch_degrees=20.0,
        registration={"sheets": [
            {"page_index": 0, "role": "floor_plan"},
            {"page_index": 1, "role": "elevation"},
            {"page_index": 2, "role": "elevation"},
        ]},
        floor_plan_page_index=0,
        external_wall_net_area_m2=65.0,
        external_wall_gross_area_m2=75.0,
        exterior_perimeter_m=26.0,
    )
    rd = res["roof_and_drainage"]
    cj = res["ceiling_wall_junctions"]
    assert rd["eave_overhang_mm"] == 450  # internal elevation 900s ignored!
    assert rd["external_soffit_beading_spec"] == "timber_scotia_beading"
    assert rd["external_soffit_beading_lm"] == 26.0
    assert cj["primary_cornice_style"] == "cove_90mm"
    assert cj["square_set_lm"] == 18.0  # ENS (10m) + BATH (8m)
    assert cj["cornice_lm"] == 22.0     # LIVING (22m)
    assert cj["total_ceiling_junction_lm"] == 40.0
    assert cj["double_counting_prevented"] is True
