"""Comprehensive tests for Items #1-#10: complete 17-trade engine, ratebook, sign-off, multi-storey & VR cutouts."""
from __future__ import annotations

import fitz
import pytest

from pb_residential_complete_trades import (
    aggregate_multistorey_building_takeoff,
    compute_detailed_cabinetry_measurements,
    compute_ncc_waterproofing_takeoff,
    compute_wall_tiling_painting_and_cladding_split,
    extract_and_measure_bracing_and_steel,
    extract_and_measure_roof_details_and_insulation,
    extract_and_measure_slab_and_siteworks,
    extract_electrical_and_plumbing_fixtures,
)
from pb_residential_ratebook_store import (
    get_estimator_signoff,
    load_saved_ratebook,
    record_estimator_signoff,
    save_company_ratebook,
)
from pb_vr_ordered_geometry_exporter import (
    build_vr_editable_design_from_ordered_geometry,
    build_vr_scene_manifest_from_ordered_geometry,
)


def test_missing_wet_room_evidence_does_not_publish_zero_waterproofing():
    result = compute_ncc_waterproofing_takeoff([], [], mm_per_pt=100.0)
    assert result["status"] == "ABSTAINED_MISSING_SOURCE_EVIDENCE"
    for key in ("floor_membrane_m2", "shower_wall_membrane_m2",
                "wall_floor_upturn_150mm_lm", "doorway_waterstop_angles_lm",
                "total_waterproofing_membrane_m2"):
        assert result[key] is None


@pytest.mark.parametrize("drawn", [None, {"walls": [{"room": "BATH", "shower_wall_width_mm": 900}]}])
def test_assumed_shower_dimensions_remain_review_estimates(drawn):
    from pb_residential_takeoff_schedule import build_takeoff_schedule

    bath = {"region_id": "bath", "display_name": "BATH",
            "polygon_pdf_pts": [(0, 0), (20, 0), (20, 20), (0, 20)]}
    result = compute_ncc_waterproofing_takeoff([bath], [], mm_per_pt=100.0, drawn_wall_tiles=drawn)
    assert result["total_waterproofing_membrane_m2"] > 0
    assert result["status"] == "ACKNOWLEDGED_PARTIAL"
    assert "allowance" in result["shower_wall_basis"] or "assumed" in result["shower_wall_basis"]
    schedule = build_takeoff_schedule({"complete_trades": {"waterproofing": result}})
    assert next(row for row in schedule["rows"] if row["key"] == "membrane")["status"] == "Estimate"


@pytest.mark.parametrize("unresolved", [
    {"region_id": "mixed", "display_name": "BATH / BEDROOM",
     "polygon_pdf_pts": [(40, 0), (60, 0), (60, 20), (40, 20)]},
    {"region_id": "unclosed", "display_name": "LAUNDRY", "polygon_pdf_pts": []},
])
def test_unresolved_wet_room_holds_total_but_keeps_other_room_candidates(unresolved):
    known = {"region_id": "bath", "display_name": "BATH",
             "polygon_pdf_pts": [(0, 0), (20, 0), (20, 20), (0, 20)]}
    result = compute_ncc_waterproofing_takeoff([known, unresolved], [], mm_per_pt=100.0)
    assert result["status"] == "ACKNOWLEDGED_PARTIAL"
    reasons = result["unresolved_wet_rooms"] + result["unclosed_wet_rooms"]
    assert unresolved["display_name"] in reasons
    assert result["total_waterproofing_membrane_m2"] is None
    assert result["rooms"][0]["floor_membrane_m2"] == 4.0
    # the take-off still shows what was measured, held for review, and names the room it leaves out
    from pb_residential_takeoff_schedule import build_takeoff_schedule

    rows = {r["key"]: r for r in build_takeoff_schedule({"complete_trades": {"waterproofing": result}})["rows"]}
    assert rows["membrane"]["quantity"] == result["measured_rooms_waterproofing_membrane_m2"] > 4.0
    assert rows["membrane"]["status"] == "Needs review" and unresolved["display_name"] in rows["membrane"]["note"]
    assert rows["membrane.floor"]["quantity"] == 4.0
    assert result["doorway_waterstop_angles_lm"] is None


def test_items_1_to_7_complete_residential_trades_on_synthetic_gable_brick_house(tmp_path):
    pdf = tmp_path / "gable_brick_house.pdf"
    with fitz.open() as doc:
        # Page 1: Floor Plan
        p0 = doc.new_page()
        p0.insert_text((40, 40), "FLOOR PLAN")
        p0.insert_text((40, 60), "LEGEND: WC = TOILET, DW = DISHWASHER, FW = FLOOR WASTE")  # excluded!
        p0.insert_text((80, 100), "BATH")
        p0.insert_text((80, 120), "1,200mm VANITY")
        p0.insert_text((80, 140), "SHR")
        p0.insert_text((80, 160), "FW")
        p0.insert_text((80, 180), "WC")
        p0.insert_text((200, 100), "KITCHEN SINK")
        p0.insert_text((200, 120), "DW")
        p0.insert_text((200, 140), "TROUGH")
        p0.insert_text((200, 160), "EHWS")
        # Page 2: Slab & Bracing
        p1 = doc.new_page()
        p1.insert_text((40, 40), "SLAB PLAN — WAFFLE POD SLAB 175mm VOID, 85mm CONCRETE COVER, SL82 MESH")
        p1.insert_text((40, 60), "50mm SETDOWN TO BATHROOM · 25mm REBATE FOR GARAGE DOOR")
        p1.insert_text((40, 80), "POURED WITH MAIN SLAB · DRIVEWAY · RETAINING WALL")
        p1.insert_text((40, 100), "N3 BRACING SCHEDULE A - RESISTANCE REQUIRED = 88.5kN")
        p1.insert_text((40, 120), "250UB31.4 · 100x100x5 SHS · 240x45 LVL")
        # Page 3: Elevations & Energy Notes (Gable roof + full-height tiling + insulation)
        p2 = doc.new_page()
        p2.insert_text((40, 40), "GABLE END WALL · BRICK VENEER · SCYON AXON CLADDING")
        p2.insert_text((40, 60), "TILED WALL TO CEILING · SPLASHBACK")
        p2.insert_text((40, 80), "R4.0 insulation to ceilings · R2.0 insulation to external walls · R1.3 sisalation blanket")
        # Page 4: Electrical Plan
        p3 = doc.new_page()
        p3.insert_text((40, 40), "ELECTRICAL PLAN")
        p3.insert_text((40, 60), "NOTES: GPO HEIGHTS TO BE 300mm")  # excluded legend/note!
        for y in (100, 120, 140, 160):
            p3.insert_text((80, y), "DOUBLE GPO")
            p3.insert_text((180, y), "LED")
        p3.insert_text((80, 180), "CEILING FAN")
        p3.insert_text((180, 180), "SMOKE ALARM")
        p3.insert_text((260, 180), "A/C")
        doc.save(pdf)

    regions = [
        {"region_id": "liv", "display_name": "KITCHEN / LIVING", "role": "named_region", "polygon_pdf_pts": [(0, 0), (100, 0), (100, 60), (0, 60)]},
        {"region_id": "bath", "display_name": "BATH", "role": "named_region", "polygon_pdf_pts": [(100, 0), (130, 0), (130, 30), (100, 30)]},
        {"region_id": "ldry", "display_name": "LAUNDRY", "role": "named_region", "polygon_pdf_pts": [(100, 30), (130, 30), (130, 60), (100, 60)]},
    ]
    openings = [
        {"opening_id": "d_bath", "opening_category": "hinged_door", "takeoff_width_mm": 870.0, "adjacent_room_ids": ["liv", "bath"]},
        {"opening_id": "d_ldry", "opening_category": "hinged_door", "takeoff_width_mm": 820.0, "adjacent_room_ids": ["liv", "ldry"]},
    ]

    # Item #1: Slab
    slab = extract_and_measure_slab_and_siteworks(
        pdf, building_envelope_plan_m2=100.0, exterior_perimeter_m=42.0, outdoor_covered_zones_m2={"ALFRESCO": 20.0}
    )
    assert slab["status"] == "MEASURED"
    assert slab["slab_system"] == "waffle_pod_slab"
    assert slab["total_slab_area_m2"] == 120.0
    assert slab["documented_concrete_thickness_mm"] == 85
    assert slab["documented_waffle_pod_void_mm"] == 175
    assert slab["slab_topping_concrete_volume_m3"] == 10.2
    assert "SL82" in slab["reinforcing_specs_detected"]
    assert "retaining_wall" in slab["siteworks_detected"]

    # Item #2: Gable roof triangles + ridge + insulation
    roof_ins = extract_and_measure_roof_details_and_insulation(
        pdf,
        regions=regions,
        mm_per_pt=100.0,
        dominant_pitch_degrees=22.5,
        sloped_main_roof_m2=110.0,
        secondary_patio_roof_m2=20.0,
        total_ceiling_m2=96.0,
        garage_ceiling_m2=0.0,
        external_wall_net_m2=88.0,
        gable_evidenced=True,
    )
    assert roof_ins["roof_capping"]["gable_wall_area_m2"] > 0
    assert roof_ins["roof_capping"]["gable_bargeboard_lm"] > 0
    assert roof_ins["roof_capping"]["ridge_capping_lm"] == 13.0
    assert roof_ins["insulation"]["ceiling_batts_spec"] == "R4.0"
    assert roof_ins["insulation"]["external_wall_batts_spec"] == "R2.0"
    assert roof_ins["insulation"]["roof_blanket_sarking_spec"] == "R1.3"

    # Item #3: Wall tiling vs painting split (zero overlap!)
    wall_m = {
        "internal_dry_plasterboard_net_m2": 100.0,
        "internal_wet_area_net_m2": 50.0,
        "internal_garage_net_m2": 0.0,
        "total_net_wall_area_m2": 150.0,
        "external_wall_net_area_m2": 88.0,
        "rooms": [
            {"display_name": "KITCHEN / LIVING", "net_wall_area_m2": 100.0},
            {"display_name": "BATH", "net_wall_area_m2": 30.0},
            {"display_name": "LAUNDRY", "net_wall_area_m2": 20.0},
        ],
    }
    split = compute_wall_tiling_painting_and_cladding_split(
        pdf, wall_measurements=wall_m, wall_height_mm=2700.0,
        external_finishes={"all_detected_cladding_systems": {"brick_veneer": 1, "scyon_axon_cladding": 1}},
    )
    assert split["zero_overlap_verified"] is True
    assert split["internal_wall_tiling_m2"] > 30.0
    assert split["internal_wall_tiling_m2"] + split["total_internal_wall_painting_m2"] == 150.0
    assert split["multi_cladding_detected"] is True

    # Item #4: Detailed cabinetry
    cab = compute_detailed_cabinetry_measurements(
        pdf,
        regions=regions,
        cabinetry_takeoff={
            "measured_storage_frontage_lm": 4.0,
            "assemblies": [
                {"region_id": "liv", "cabinetry_type": "kitchen_joinery"},
                {"region_id": "bath", "cabinetry_type": "bathroom_vanity"},
                {"region_id": "ldry", "cabinetry_type": "laundry_joinery"},
            ],
        },
        mm_per_pt=100.0,
    )
    assert 1200 in cab["documented_vanity_widths_mm"]
    assert cab["estimated_benchtop_area_m2"] > 3.0

    # Item #5: NCC 2022 waterproofing
    wp = compute_ncc_waterproofing_takeoff(
        regions, openings, mm_per_pt=100.0,
        space_accounting={"spaces": [{"region_id": "bath", "space_class": "wet_area"}, {"region_id": "ldry", "space_class": "wet_area"}]},
    )
    assert wp["status"] == "ACKNOWLEDGED_PARTIAL"
    assert wp["wet_room_count"] == 2
    assert wp["floor_membrane_m2"] == 18.0
    assert wp["doorway_waterstop_angles_lm"] == 1.69

    # Item #6: Bracing, steel & studs override
    bs = extract_and_measure_bracing_and_steel(
        pdf, wall_frame_run_lm=50.0, wall_height_mm=2700.0, builder_stud_spacing_override_mm=450
    )
    assert bs["effective_stud_spacing_mm"] == 450
    assert bs["estimated_stud_count"] >= 110
    assert bs["nogging_run_lm"] == 100.0
    assert bs["total_required_bracing_kn"] == 88.5
    assert any("250UB31.4" in k for k in bs["structural_steel_and_posts"])

    # Item #7: Electrical & plumbing fixture counts (legend lines excluded!)
    ep = extract_electrical_and_plumbing_fixtures(
        pdf,
        registration={"sheets": [{"page_index": 3, "role": "electrical_plan"}]},
        floor_plan_page_index=0,
    )
    assert ep["electrical"]["counts_by_type"]["gpo_power_point"] == 4
    assert ep["electrical"]["counts_by_type"]["downlight_led"] == 4
    assert ep["electrical"]["counts_by_type"]["ceiling_fan"] == 1
    assert ep["plumbing"]["counts_by_type"]["wc_toilet"] == 1
    assert ep["plumbing"]["counts_by_type"]["dishwasher"] == 1
    assert ep["plumbing"]["counts_by_type"]["hot_water_system"] == 1


@pytest.mark.parametrize("electrical_sheet", [False, True])
def test_missing_fixture_observations_are_unknown_instead_of_zero(tmp_path, electrical_sheet):
    pdf = tmp_path / "source.pdf"
    with fitz.open() as doc:
        doc.new_page().insert_text((72, 72), "FLOOR PLAN")
        if electrical_sheet:
            doc.new_page().insert_text((72, 72), "ELECTRICAL PLAN")
        doc.save(pdf)
    registration = {"sheets": [{"page_index": 1, "role": "electrical_plan"}]} if electrical_sheet else {}
    fixtures = extract_electrical_and_plumbing_fixtures(pdf, registration=registration)
    electrical = fixtures["electrical"]
    plumbing = fixtures["plumbing"]
    assert electrical["total_fixture_count"] is None
    assert electrical["status"] == (
        "ABSTAINED_NO_ELECTRICAL_FIXTURES_DETECTED" if electrical_sheet
        else "ABSTAINED_NO_ELECTRICAL_SHEET_EVIDENCE"
    )
    assert plumbing["status"] == "ABSTAINED_NO_PLUMBING_FIXTURES_DETECTED"
    assert plumbing["total_fixture_count"] is None


@pytest.mark.parametrize("detected", [False, True])
def test_upper_storey_fixture_record_does_not_invent_zero_or_erase_abstention(tmp_path, detected):
    from hashlib import sha256
    from pb_residential_candidate_review import collect_candidate_evidence
    from pb_unified_building_takeoff import export_nine_trade_boq_csv
    import csv
    import io

    pdf = tmp_path / "source.pdf"
    with fitz.open() as doc:
        doc.new_page().insert_text((72, 72), "FIRST FLOOR PLAN")
        if detected:
            page = doc.new_page()
            page.insert_text((72, 72), "ELECTRICAL PLAN")
            page.insert_text((72, 100), "DOUBLE GPO")
        doc.save(pdf)
    digest = sha256(pdf.read_bytes()).hexdigest()
    result = {"source_sha256": digest, "page_index": 0, "status": "CANDIDATE",
              "quantity_authorized": False, "commercial_publishable": False,
              "regions": [], "openings": []}
    registration = {"source_sha256": digest, "cross_sheet_links": [],
                    "sheets": [{"page_index": 1, "role": "electrical_plan"}] if detected else []}
    evidence = collect_candidate_evidence(pdf, digest, result, None, registration,
                                          storey={"storey_below": True})
    takeoff = evidence["unified_nine_trade_takeoff"]
    ledger = {row["trade"]: row for row in takeoff["trade_ledger"]}
    electrical = ledger["16_electrical_fixtures"]
    # an upper floor keeps the count of its own sheet; one sheet shared by several floors is listed once when the whole set is read
    assert electrical["primary_quantity"] == (1 if detected else None)
    if not detected:
        assert electrical["status"] == "ABSTAINED_NO_ELECTRICAL_SHEET_EVIDENCE"
    assert ledger["17_plumbing_fixtures"]["primary_quantity"] is None
    assert detected or any("16_electrical_fixtures" in item["detail"]
               for item in evidence["discrepancy_review_checklist"]["items"]
               if item["category"] == "partial_or_abstained_trade")
    fallback = dict(takeoff, schedule=None, measurements=None)
    rows = list(csv.DictReader(io.StringIO(export_nine_trade_boq_csv(fallback))))
    assert next(row for row in rows if row["Trade"] == "16_electrical_fixtures")["Primary Quantity"] == ("1" if detected else "")


def test_item_8_multistorey_item_9_ratebook_signoff_and_item_10_vr_cutouts(tmp_path):
    # Item #8: Multi-storey Ground + Upper rollup
    fake_report = {
        "pages": [
            {
                "status": "CANDIDATE",
                "page_index": 2,
                "regions": [{"display_name": "LIVING"}, {"display_name": "STAIRS"}],
                "residential_review": {
                    "unified_nine_trade_takeoff": {
                        "measurements": {"floor_measurements": [{"region_id": "r1"}]},
                        "trade_ledger": [{"trade": "5_floors", "primary_quantity": 120.0, "unit": "m²"}],
                    },
                    "live_trade_costing": {"subtotal_ex_gst": 80000.0, "grand_total_inc_gst": 88000.0},
                },
            },
            {
                "status": "CANDIDATE",
                "page_index": 3,
                "regions": [{"display_name": "MASTER BED"}, {"display_name": "BALCONY"}],
                "residential_review": {
                    "unified_nine_trade_takeoff": {
                        "measurements": {"floor_measurements": [{"region_id": "r2"}]},
                        "trade_ledger": [{"trade": "5_floors", "primary_quantity": 95.0, "unit": "m²"}],
                    },
                    "live_trade_costing": {"subtotal_ex_gst": 65000.0, "grand_total_inc_gst": 71500.0},
                },
            },
        ]
    }
    ms = aggregate_multistorey_building_takeoff(fake_report)
    assert ms["is_multistorey"] is True
    assert ms["storey_count"] == 2
    assert ms["stairs_detected"] is True
    assert ms["balconies_detected"] is True
    assert ms["combined_grand_total_inc_gst"] == 159500.0
    assert ms["combined_trade_totals"][0]["quantity"] == 215.0

    # Item #9: Persistent SQLite ratebook & sign-off
    db = tmp_path / "ratebook.db"
    save_company_ratebook({"fascia": 24.5, "gutters": 21.0}, margin_pct=12.0, gst_pct=10.0, stud_spacing_override_mm=450, db_path=db)
    loaded = load_saved_ratebook(db_path=db)
    assert loaded["rate_overrides"]["fascia"] == 24.5
    assert loaded["margin_pct"] == 12.0
    assert loaded["stud_spacing_override_mm"] == 450

    so_before = get_estimator_signoff(source_sha256="abc", wall_inventory_sha256="def", db_path=db)
    assert so_before["approved_for_quote"] is False
    record_estimator_signoff(source_sha256="abc", wall_inventory_sha256="def", estimator_name="Bryce", approved=True, db_path=db)
    so_after = get_estimator_signoff(source_sha256="abc", wall_inventory_sha256="def", db_path=db)
    assert so_after["approved_for_quote"] is True and so_after["estimator_name"] == "Bryce"

    # Item #10: Clean VR scene manifest + full 3D editable design (walls, floors, ceilings, doors, windows, roof)
    page_res = {
        "source_sha256": "a" * 64,
        "wall_inventory_sha256": "b" * 64,
        "page_index": 2,
        "regions": [
            {"region_id": "r1", "display_name": "LIVING", "role": "named_region", "polygon_pdf_pts": [(0, 0), (50, 0), (50, 40), (0, 40)]},
        ],
        "residential_review": {
            "dimension_authority": {"mm_per_pt": 100.0},
            "heights_evidence": {"ceiling_height_mm": 2700.0, "joinery_head_height_mm": 2100.0},
            "roof_and_exterior": {"roof": {"pitch_degrees": 22.0}, "external_finishes": {"primary_cladding": "brick_veneer"}},
            "complete_trades": {"slab_footings_siteworks": {"slab_thickness_mm": 100.0}},
            "measurements": {
                "floor_measurements": [{"region_id": "r1", "flooring_finish": "vinyl"}],
                "ceiling_measurements": [{"region_id": "r1", "ceiling_profile": "raked", "pitch_degrees": 12.0}],
            },
            "opening_completeness_audit": {
                "openings": [
                    {"opening_id": "d1", "opening_category": "hinged_door", "wall_location": "external", "width_mm": 900.0, "label": "900", "bounds_pdf_pts": [20.0, -0.5, 29.0, 0.5]},
                    {"opening_id": "w1", "opening_category": "window", "wall_location": "external", "width_mm": 1500.0, "height_mm": 1200.0, "sill_height_mm": 900.0, "glazing_type": "obscure_sliding_glass", "bounds_pdf_pts": [49.5, 12.0, 50.5, 27.0]},
                ]
            },
        },
    }
    manifest = build_vr_scene_manifest_from_ordered_geometry(page_res, workspace_id="test-ws")
    assert manifest["schemaVersion"] == "1.0.0"
    assert manifest["cutoutSummary"]["punchedOpeningCutouts"] == 2
    assert manifest["cutoutSummary"]["doorsCoveredOver"] == 0
    assert manifest["cutoutSummary"]["floorSurfaces"] == 1
    assert manifest["cutoutSummary"]["ceilingSurfaces"] == 1
    wall_objs = [o for o in manifest["objects"] if o["objectType"] == "wall"]
    room_objs = [o for o in manifest["objects"] if o["objectType"] == "room"]
    assert len(wall_objs) == 6  # 4 outer walls, 2 split around door & window
    assert len(room_objs) == 1
    assert all(o["geometry"]["kind"] == "wallFace" and o["geometry"]["heightM"] == 2.7 for o in wall_objs)
    assert {s["kind"] for s in manifest["sourceSurfaces"]} == {"floor", "ceiling"}

    # Editable 3D VR design copy (planreader-local-vr-review v1)
    overlay_manifest = build_vr_scene_manifest_from_ordered_geometry(page_res, workspace_id="test-ws", for_editable_overlay=True)
    design = build_vr_editable_design_from_ordered_geometry(page_res, overlay_manifest)
    assert design["format"] == "planreader-local-vr-review"
    assert design["schema"] == 1
    summ = design["orderedGeometrySummary"]
    assert summ["exteriorWalls"] == 4
    assert summ["doors"] == 1
    assert summ["windows"] == 1
    assert summ["roomCeilings"] == 1
    assert summ["rakedCeilings"] == 1
    assert summ["roomFloorFinishes"] == 1
    assert design["geometry"]["ceilings"][0]["previewFloorFinish"] == "vinyl"
    assert design["geometry"]["ceilings"][0]["profile"]["kind"] == "raked"
    assert design["shell"]["roof"] == "gable" and design["shell"]["pitchDeg"] == 22.0
    hosted_ops = [op for w in design["geometry"]["walls"] for op in w["openings"]]
    assert any(op["openingKind"] == "door" and op["widthM"] == 0.9 for op in hosted_ops)
    assert any(op["openingKind"] == "window" and op["glassFinish"] == "frosted" for op in hosted_ops)
