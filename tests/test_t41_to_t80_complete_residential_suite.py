"""Comprehensive automated verification suite for PlanReader T41-T80 & AG01-AG26.

Covers:
- Phase A (T41-T48): Outlined vector PDF detection, multi-storey + apartment alignment (AG09),
  multi-PDF package ingestion, tabular Door/Window/Finish schedules, 1-click estimator review
  persistence, SHA-256 disk cache, graphic metric scale-bar calibration, Rev A -> Rev B diff.
- Phase B (T49-T58): Per-room raked ceilings & skylights, Roof Plan vector tracing,
  Structural Engineering schedules, framing cutting list & 3.6/4.8/6.0 m stock lengths,
  wet-area tiling heights & splashbacks, cabinetry elevations, graphic electrical symbols,
  siteworks takeoff, material pack-size purchasing calculator, door hardware & screens.
- Phase C (T59-T66, AG02, AG03): Labour/Material/Subcontract splits + zero-double-billing audit,
  supplier CSV & XLSX rate import, tamper-evident sign-off digest, branded Client Quote PDF,
  Subcontractor RFQ ZIP packs, formula-driven 5-tab Excel BOQ (.xlsx), Visual Audit PDF,
  Finish Options AUD comparison, Xero/MYOB/Buildxact/SimPRO connectors.
- Phase D (T67-T74, AG19, AG20): 3D fixtures & downlights, live VR edit -> AUD recalculation,
  AG19 no-invented-defaults guard, local VR suite publishing + QR SVG, multi-storey designStoreys.
- Phase E (T75, T78): 10-plan residential corpus (single/two-storey, raked, apartment w/ party
  walls, wet stacks, stair voids) + SQLite online backup/restore & portable .zip archive security.
"""
from __future__ import annotations

import io
import json
import sqlite3
import zipfile
from pathlib import Path
from typing import Any

import fitz
import cv2
import numpy as np
import openpyxl
import pytest

from pb_residential_commercial_outputs import (
    compare_finish_options,
    export_accounting_connectors,
    export_formula_boq_xlsx,
    generate_client_quote_pdf,
    generate_subcontractor_rfq_packs,
    generate_visual_audit_evidence_pdf,
)
from pb_residential_deep_trades import (
    bind_raked_ceilings_and_skylights_to_rooms,
    build_framing_cutting_list,
    build_hardware_and_screens_schedule,
    compute_material_purchasing_packs,
    detect_graphic_electrical_plumbing_symbols,
    extract_detailed_cabinetry_elevations,
    extract_siteworks_takeoff,
    extract_structural_engineering_schedule,
    extract_wet_tiling_heights_and_splashbacks,
    trace_roof_plan_lines,
)
from pb_residential_ingestion_suite import (
    align_multistorey_levels,
    calibrate_scale_from_graphic_bar,
    classify_pdf_package_role,
    cross_check_schedules_against_openings,
    detect_outlined_vector_pdf,
    diff_ordered_geometry_revisions,
    parse_tabular_schedules,
    run_cached_ordered_geometry,
)
from pb_residential_ratebook_store import (
    get_estimator_signoff,
    import_supplier_price_list,
    list_estimator_review_actions,
    load_saved_ratebook,
    record_estimator_review_action,
    record_estimator_signoff,
    save_company_ratebook,
)
from pb_residential_roof_exterior_costing import compute_live_trade_costing
from pb_vr_local_suite_server import make_qr_badge_svg, publish_workspace_to_local_vr
from pb_vr_ordered_geometry_exporter import (
    build_multistorey_vr_design_from_ordered_geometry,
    build_vr_editable_design_from_ordered_geometry,
    build_vr_scene_manifest_from_ordered_geometry,
    recalculate_takeoff_from_vr_draft,
)
from pb_workspace_backup_archive import (
    backup_sqlite_database,
    export_portable_project_archive,
    restore_sqlite_database,
    verify_and_extract_project_archive,
)


def _make_sample_nine_trade_and_page(
    *,
    name: str = "Residence A",
    floor_m2: float = 140.0,
    tile_m2: float = 28.0,
    wall_net_m2: float = 310.0,
    wall_tile_m2: float = 42.0,
    ceiling_height_mm: float | None = 2590.0,
    roof_pitch_deg: float | None = 22.5,
    raked_rooms: int = 1,
    door_count: int = 10,
    window_count: int = 6,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Build a realistic canonical ordered-geometry page & 17-trade bundle (synthetic unit fixture)."""
    mm_per_pt = 35.2778  # 1:100
    # 10 m x 14 m rectangular plan -> 283.46 pt x 396.85 pt
    w_pt = (10000.0 / mm_per_pt)
    h_pt = (14000.0 / mm_per_pt)
    living_poly = [[50.0, 50.0], [50.0 + w_pt * 0.65, 50.0], [50.0 + w_pt * 0.65, 50.0 + h_pt * 0.55], [50.0, 50.0 + h_pt * 0.55]]
    bath_poly = [[50.0 + w_pt * 0.65, 50.0], [50.0 + w_pt, 50.0], [50.0 + w_pt, 50.0 + h_pt * 0.30], [50.0 + w_pt * 0.65, 50.0 + h_pt * 0.30]]
    bed_poly = [[50.0 + w_pt * 0.65, 50.0 + h_pt * 0.30], [50.0 + w_pt, 50.0 + h_pt * 0.30], [50.0 + w_pt, 50.0 + h_pt * 0.55], [50.0 + w_pt * 0.65, 50.0 + h_pt * 0.55]]
    garage_poly = [[50.0, 50.0 + h_pt * 0.55], [50.0 + w_pt, 50.0 + h_pt * 0.55], [50.0 + w_pt, 50.0 + h_pt], [50.0, 50.0 + h_pt]]

    regions = [
        {"region_id": "r-living", "display_name": "KITCHEN / DINING / LIVING", "role": "named_region", "polygon_pdf_pts": living_poly, "holes_pdf_pts": []},
        {"region_id": "r-bath", "display_name": "BATH", "role": "named_region", "polygon_pdf_pts": bath_poly, "holes_pdf_pts": []},
        {"region_id": "r-bed1", "display_name": "BED 1", "role": "named_region", "polygon_pdf_pts": bed_poly, "holes_pdf_pts": []},
        {"region_id": "r-garage", "display_name": "GARAGE", "role": "named_region", "polygon_pdf_pts": garage_poly, "holes_pdf_pts": []},
    ]
    openings = [
        {"opening_id": f"D{i+1:02d}", "label": f"D{i+1:02d}", "category": "hinged_door" if i < door_count - 1 else "cavity_slider", "measured_opening_width_mm": 820, "head_height_mm": 2040, "wall_location": "internal" if i > 0 else "external", "bounds_pdf_pts": [50.0 + 20 * i, 50.0, 72.0 + 20 * i, 56.0]}
        for i in range(door_count)
    ] + [
        {"opening_id": f"W{i+1:02d}", "label": f"W{i+1:02d}", "category": "window", "measured_opening_width_mm": 1500, "opening_height_mm": 1200, "sill_height_mm": 900, "wall_location": "external", "glazing_type": "obscure" if i == 0 else "clear", "bounds_pdf_pts": [50.0, 80.0 + 30 * i, 56.0, 120.0 + 30 * i]}
        for i in range(window_count)
    ]

    nine_trade = {
        "trade_ledger": [
            {"trade": "1_walls", "status": "MEASURED", "primary_quantity": wall_net_m2, "unit": "m2"},
            {"trade": "2_doors", "status": "MEASURED", "primary_quantity": door_count, "unit": "No."},
            {"trade": "3_windows", "status": "MEASURED", "primary_quantity": window_count, "unit": "No."},
            {"trade": "4_ceilings", "status": "MEASURED", "primary_quantity": floor_m2 + (3.5 if raked_rooms else 0.0), "unit": "m2"},
            {"trade": "5_floors", "status": "MEASURED", "primary_quantity": floor_m2, "unit": "m2"},
        ],
        "measurements": {
            "total_floor_area_m2": floor_m2,
            "total_ceiling_area_m2": round(floor_m2 + (3.5 if raked_rooms else 0.0), 3),
            "floor_totals_by_finish_m2": {
                "tiles": tile_m2,
                "concrete": 36.0,
                "vinyl": max(0.0, round(floor_m2 - tile_m2 - 36.0, 3)),
            },
            "wall_measurements": {
                "internal_dry_plasterboard_net_m2": round(max(0.0, wall_net_m2 - wall_tile_m2 * 1.5 - 40.0), 3),
                "internal_wet_area_net_m2": round(wall_tile_m2 * 1.5, 3),
                "internal_garage_net_m2": 40.0,
                "external_wall_net_area_m2": 115.0,
            },
        },
        "skirting": {"total_net_skirting_lm": 95.0, "total_wet_area_tile_skirting_lm": 14.0},
        "architraves": {"total_architrave_lm": 84.0},
        "cabinetry": {"assembly_count": 6, "total_cabinetry_lm": 18.4, "stone_benchtop_m2": 5.2},
        "framing": {"total_wall_plates_lm": 310.0, "total_lintel_order_length_lm": 24.5},
        "trades": {
            "paint_walls_m2": round(wall_net_m2 - wall_tile_m2, 3),
            "ceilings_m2": round(floor_m2 + (3.5 if raked_rooms else 0.0), 3),
            "floor_tiles_m2": tile_m2,
            "wall_tiles_m2": wall_tile_m2,
        },
    }
    roof_ext = {
        "roof_and_drainage": {
            "main_pitch_degrees": roof_pitch_deg,
            "sloped_main_roof_sheeting_area_m2": round(floor_m2 / 0.92, 2) if roof_pitch_deg else 0.0,
            "secondary_patio_roof_sheeting_area_m2": 12.0 if roof_pitch_deg else 0.0,
            "fascia_lm": 52.0 if roof_pitch_deg else 0.0,
            "gutter_lm": 52.0 if roof_pitch_deg else 0.0,
            "downpipe_count": 6 if roof_pitch_deg else 0,
            "eaves_soffit_area_m2": 26.0 if roof_pitch_deg else 0.0,
            "external_soffit_beading_lm": 52.0 if roof_pitch_deg else 0.0,
        },
        "ceiling_wall_junctions": {
            "square_set_lm": 22.0,
            "shadowline_lm": 0.0,
            "cornice_lm": 98.0,
            "total_ceiling_junction_lm": 120.0,
        },
    }
    complete_trades = {
        "slab_and_siteworks": {"total_slab_area_m2": floor_m2, "slab_volume_m3": round(floor_m2 * 0.10, 2), "slab_thickness_mm": 100, "thickness_source": "documented"},
        "wall_tiling_and_painting_split": {
            "zero_overlap_verified": True,
            "internal_wall_tiling_m2": wall_tile_m2,
            "internal_wet_wall_painting_m2": round(wall_tile_m2 * 0.5, 3),
        },
        "roof_details_and_insulation": {
            "roof_capping": {"total_ridge_and_hip_lm": 38.0 if roof_pitch_deg else 0.0, "gable_wall_area_m2": 14.5 if roof_pitch_deg else 0.0},
            "insulation": {"ceiling_batts_area_m2": floor_m2, "external_wall_batts_area_m2": 115.0, "roof_blanket_sarking_area_m2": round(floor_m2 / 0.92, 2) if roof_pitch_deg else 0.0},
        },
        "waterproofing": {"total_waterproofing_membrane_m2": round(tile_m2 + 18.5, 2), "doorway_waterstop_angles_lm": 3.2},
        "electrical_and_plumbing": {
            "electrical": {"total_fixture_count": 46},
            "plumbing": {"total_fixture_count": 7},
        },
    }
    page = {
        "page_index": 0,
        "source_sha256": f"a{'0' * 63}",
        "wall_inventory_sha256": f"b{'1' * 63}",
        "status": "CANDIDATE",
        "regions": regions,
        "openings": openings,
        "residential_review": {
            "dimension_authority": {"mm_per_pt": mm_per_pt},
            "heights_evidence": {
                "ceiling_height_mm": ceiling_height_mm,
                "roof_pitch_deg": roof_pitch_deg,
                "joinery_head_mm": 2100.0,
            },
            "measurements": {
                "floor_measurements": [
                    {"region_id": "r-living", "display_name": "KITCHEN / DINING / LIVING", "finished_installation_area_m2": 62.0, "flooring_finish": "vinyl"},
                    {"region_id": "r-bath", "display_name": "BATH", "finished_installation_area_m2": tile_m2, "flooring_finish": "tiles"},
                    {"region_id": "r-bed1", "display_name": "BED 1", "finished_installation_area_m2": 14.0, "flooring_finish": "vinyl"},
                    {"region_id": "r-garage", "display_name": "GARAGE", "finished_installation_area_m2": 36.0, "flooring_finish": "concrete"},
                ],
                "ceiling_measurements": [
                    {"region_id": "r-living", "display_name": "KITCHEN / DINING / LIVING", "ceiling_profile": "raked" if raked_rooms else "flat", "pitch_degrees": 12.0 if raked_rooms else 0.0},
                ],
            },
            "opening_completeness_audit": {"openings": openings},
            "unified_nine_trade_takeoff": {
                **nine_trade,
                "roof_and_exterior": roof_ext,
                "complete_trades": complete_trades,
            },
            "roof_and_exterior": roof_ext,
            "complete_trades": complete_trades,
            "deep_trades": {
                "raked_and_skylights_by_room": {
                    "raked_room_ids": ["r-living"] if raked_rooms else [],
                    "raked_room_count": raked_rooms,
                    "skylight_count_bound": 1,
                    "rooms": {
                        "r-living": {"ceiling_profile": "raked", "pitch_degrees": 12.0, "skylight_count": 1}
                    } if raked_rooms else {},
                }
            },
        },
    }
    return page, nine_trade, roof_ext, complete_trades


# ---------------------------------------------------------------------------
# Phase A (T41 - T48) + AG09 Multi-Storey Apartment Tests
# ---------------------------------------------------------------------------
def test_t41_outlined_vector_pdf_detection(tmp_path: Path) -> None:
    pdf_path = tmp_path / "outlined_docusign.pdf"
    doc = fitz.open()
    pg = doc.new_page(width=842, height=595)
    pg.insert_text((20, 20), "DocuSign Envelope ID: 12345678-ABCD-1234-ABCD-1234567890AB", fontsize=8)
    # Draw >= 450 vector outline paths with zero native drawing text
    for i in range(450):
        sh = pg.new_shape()
        sh.draw_line((40 + (i % 60) * 10, 60 + (i // 60) * 15), (45 + (i % 60) * 10, 68 + (i // 60) * 15))
        sh.finish(color=(0, 0, 0), width=0.5)
        sh.commit()
    doc.save(str(pdf_path))
    doc.close()

    res = detect_outlined_vector_pdf(pdf_path)
    assert res["is_outlined_vector_pdf"] is True
    assert res["outlined_vector_pages"] == [0]
    assert res["native_text_pages"] == []


def test_t47_graphic_scale_bar_calibration() -> None:
    doc = fitz.open()
    pg = doc.new_page(width=842, height=595)
    # At 1:100, 1 m = 10 mm on paper = 28.3465 pt
    step = 1000.0 / (25.4 / 72.0 * 100.0)
    for k in range(6):
        pg.insert_text((100.0 + k * step, 520.0), f"{k}m" if k == 5 else str(k), fontsize=8)
    cal = calibrate_scale_from_graphic_bar(pg)
    doc.close()
    assert cal["status"] == "CALIBRATED"
    assert abs(cal["implied_scale_ratio"] - 100.0) <= 4.0


def test_t44_tabular_door_window_finish_schedule_parser() -> None:
    doc = fitz.open()
    pg = doc.new_page(width=842, height=595)
    pg.insert_text((40, 40), "DOOR SCHEDULE & WINDOW SCHEDULE & FINISHES SCHEDULE", fontsize=11)
    pg.insert_text((40, 70), "D01   2040x820   Solid Core Entry Door", fontsize=9)
    pg.insert_text((40, 90), "D02   2040x720   Cavity Slider WC Lift-off", fontsize=9)
    pg.insert_text((40, 120), "W01   1200x1800  Aluminium Sliding Clear Flyscreen", fontsize=9)
    pg.insert_text((40, 140), "W02   900x600    Awning Obscure Glazing", fontsize=9)
    pg.insert_text((40, 170), "FL01  600x600 Porcelain Floor Tile R10", fontsize=9)
    sched = parse_tabular_schedules(doc)
    doc.close()

    assert len(sched["door_schedule"]) == 2
    assert len(sched["window_schedule"]) == 2
    assert len(sched["finish_schedule"]) == 1
    w02 = next(w for w in sched["window_schedule"] if w["code"] == "W02")
    assert w02["obscure"] is True
    xc = cross_check_schedules_against_openings(sched, [{"label": "D01"}, {"label": "W01"}])
    assert "D01" in xc["matched_door_codes"] and "D02" in xc["unmatched_schedule_door_codes"]
    assert "W01" in xc["matched_window_codes"] and "W02" in xc["unmatched_schedule_window_codes"]


def test_t42_and_ag09_multistorey_apartment_alignment_stair_void_and_wet_stacks() -> None:
    """AG09 + T42: Verify 2-level residential apartment with stair void, balcony & aligned wet stack."""
    lvl1_page, _, _, _ = _make_sample_nine_trade_and_page(ceiling_height_mm=2700.0)
    # Add stair & balcony to Level 2 (Upper Apartment Level) directly aligned over Level 1 BATH
    lvl2_page, _, _, _ = _make_sample_nine_trade_and_page(ceiling_height_mm=2700.0)
    lvl2_page["page_index"] = 1
    lvl2_page["regions"].append({
        "region_id": "r-stair",
        "display_name": "STAIR VOID",
        "role": "named_region",
        "polygon_pdf_pts": [[60.0, 60.0], [116.0, 60.0], [116.0, 145.0], [60.0, 145.0]],
        "holes_pdf_pts": [],
    })
    lvl2_page["regions"].append({
        "region_id": "r-balcony",
        "display_name": "BALCONY",
        "role": "named_region",
        "polygon_pdf_pts": [[50.0, 448.0], [190.0, 448.0], [190.0, 490.0], [50.0, 490.0]],
        "holes_pdf_pts": [],
    })
    aligned = align_multistorey_levels([lvl1_page, lvl2_page])
    assert aligned["storey_count"] == 2
    assert aligned["is_multistorey"] is True
    assert aligned["total_stair_void_deduction_m2"] > 3.0
    assert aligned["total_balcony_area_m2"] > 4.0
    assert aligned["total_inter_storey_floor_structure_m2"] > 50.0
    assert len(aligned["aligned_wet_plumbing_stacks"]) >= 1
    assert any(s["lower_room"] == "BATH" and s["upper_room"] == "BATH" and s["xy_offset_m"] <= 0.1 for s in aligned["aligned_wet_plumbing_stacks"])


def test_t43_multi_pdf_package_role_classification(tmp_path: Path) -> None:
    p_arch = tmp_path / "Lot22_Architectural_Plans.pdf"
    p_struct = tmp_path / "Lot22_Structural_Engineering.pdf"
    p_spec = tmp_path / "Standard_Inclusions_Specification.pdf"
    for p, txt in (
        (p_arch, "GROUND FLOOR PLAN SCALE 1:100 BED 1 KITCHEN GARAGE"),
        (p_struct, "STRUCTURAL ENGINEERING FOOTING AND SLAB PLAN WAFFLE POD SL82 L11TM"),
        (p_spec, "STANDARD INCLUSIONS SPECIFICATION DOCUMENT COLORBOND CORNICE"),
    ):
        d = fitz.open()
        pg = d.new_page()
        pg.insert_text((40, 40), txt, fontsize=10)
        d.save(str(p))
        d.close()

    assert classify_pdf_package_role(p_arch)["role"] == "architectural_plans"
    assert classify_pdf_package_role(p_struct)["role"] == "structural_engineering"
    assert classify_pdf_package_role(p_spec)["role"] == "specification"


def test_t46_sha256_disk_cache_hit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pdf_path = tmp_path / "cached_house.pdf"
    d = fitz.open()
    d.new_page().insert_text((40, 40), "FLOOR PLAN")
    d.save(str(pdf_path))
    d.close()

    calls = {"n": 0}

    def _fake_runner(path: Any) -> dict[str, Any]:
        calls["n"] += 1
        return {"source_sha256": "abc", "pages": [{"page_index": 0, "status": "CANDIDATE"}]}

    import pb_geometry_fixed_wall_pipeline as pipe_mod
    monkeypatch.setattr(pipe_mod, "run_ordered_geometry", _fake_runner)

    r1 = run_cached_ordered_geometry(pdf_path, cache_dir=tmp_path / "cache", use_cache=True)
    r2 = run_cached_ordered_geometry(pdf_path, cache_dir=tmp_path / "cache", use_cache=True)
    assert calls["n"] == 1
    assert r1["cache_hit"] is False
    assert r2["cache_hit"] is True


def test_t48_drawing_revision_diff_rev_a_to_rev_b() -> None:
    p_a, nt_a, re_a, ct_a = _make_sample_nine_trade_and_page(floor_m2=140.0, wall_net_m2=310.0)
    p_b, nt_b, re_b, ct_b = _make_sample_nine_trade_and_page(floor_m2=162.0, wall_net_m2=348.0)
    p_b["wall_inventory_sha256"] = f"c{'2' * 63}"
    p_a["residential_review"]["live_trade_costing"] = compute_live_trade_costing(nt_a, roof_exterior=re_a, complete_trades=ct_a)
    p_b["residential_review"]["live_trade_costing"] = compute_live_trade_costing(nt_b, roof_exterior=re_b, complete_trades=ct_b)
    p_b["residential_review"]["measurements"]["floor_measurements"][0]["finished_installation_area_m2"] = 84.0

    diff = diff_ordered_geometry_revisions({"pages": [p_a]}, {"pages": [p_b]})
    assert diff["wall_inventory_changed"] is True
    assert diff["cost_variation"]["delta_inc_gst"] > 0.0
    assert len(diff["room_area_deltas"]) >= 1
    assert len(diff["trade_quantity_deltas"]) >= 1


# ---------------------------------------------------------------------------
# Phase B (T49 - T58) Deep Residential Trade Extractors
# ---------------------------------------------------------------------------
def test_t49_to_t58_deep_trade_extractors() -> None:
    doc = fitz.open()
    # Page 0: Floor Plan with raked & skylight & wet notes
    p0 = doc.new_page(width=842, height=595)
    p0.insert_text((100, 100), "RAKED CEILING SKYLIGHT KITCHEN / DINING / LIVING", fontsize=9)
    p0.insert_text((260, 100), "BATH TILES TO 2100mm NICHE SHOWER SCREEN", fontsize=9)
    # Page 1: Roof Plan with vector ridges & 45-degree hips
    p1 = doc.new_page(width=842, height=595)
    p1.insert_text((40, 40), "ROOF PLAN SCALE 1:100", fontsize=11)
    sh = p1.new_shape()
    sh.draw_line((100, 200), (420, 200))  # ~11.3m ridge
    sh.draw_line((100, 200), (180, 120))  # ~4.0m 45-deg hip
    sh.draw_line((100, 200), (180, 280))  # ~4.0m 45-deg hip
    sh.draw_line((420, 200), (340, 120))
    sh.draw_line((420, 200), (340, 280))
    sh.finish(color=(0, 0, 0), width=1.0)
    sh.commit()
    # Page 2: Structural Engineering sheet
    p2 = doc.new_page(width=842, height=595)
    p2.insert_text((40, 40), "STRUCTURAL ENGINEERING FOOTING & SLAB PLAN", fontsize=11)
    p2.insert_text((40, 70), "WIND CLASSIFICATION: N3  SOIL CLASSIFICATION: CLASS H1", fontsize=9)
    p2.insert_text((40, 90), "CONCRETE GRADE N25 25MPa  SL82 TOP MESH  3-L11TM TRENCH MESH", fontsize=9)
    p2.insert_text((40, 110), "310mm WAFFLE PODS  EDGE BEAM: 400x500  BORED PIERS 450 DIA", fontsize=9)
    p2.insert_text((40, 130), "STEEL: 250UB 31.4  200PFC 22.9  89x89x5 SHS  M12 BOLT  PLY BRACE", fontsize=9)
    # Page 3: Electrical plan with graphic downlight circles (excluding legend)
    p3 = doc.new_page(width=842, height=595)
    p3.insert_text((40, 40), "ELECTRICAL PLAN", fontsize=11)
    for cx in (150, 220, 290, 360):
        sh3 = p3.new_shape()
        sh3.draw_circle((cx, 200), 4.0)
        sh3.finish(color=(0, 0, 0), width=0.6)
        sh3.commit()
    # Page 4: Site Plan
    p4 = doc.new_page(width=842, height=595)
    p4.insert_text((40, 40), "SITE PLAN LOT AREA 540 m2 SITE COVERAGE 44% DRIVEWAY 38 m2 RETAINING WALL", fontsize=9)

    page, nt, re_ext, ct = _make_sample_nine_trade_and_page()
    reg_sheets = {
        "sheets": [
            {"page_index": 0, "role": "floor_plan"},
            {"page_index": 1, "role": "roof_plan"},
            {"page_index": 2, "role": "structural"},
            {"page_index": 3, "role": "electrical_plan"},
            {"page_index": 4, "role": "site_plan"},
        ]
    }
    raked = bind_raked_ceilings_and_skylights_to_rooms(
        doc, 0, page["regions"], dominant_pitch_degrees=12.0, mm_per_pt=35.2778
    )
    assert raked["raked_room_count"] >= 1 and raked["skylight_count_bound"] >= 1

    roof_tr = trace_roof_plan_lines(doc, reg_sheets, mm_per_pt=35.2778)
    assert roof_tr["status"] == "TRACED"
    assert roof_tr["diagonal_hip_valley_segment_count"] >= 4
    assert roof_tr["traced_hip_and_valley_lm"] > 10.0

    struct = extract_structural_engineering_schedule(doc)
    assert struct["wind_classification"] == "N3"
    assert struct["soil_site_classification"] == "H1"
    assert struct["primary_concrete_grade"] == "N25"
    assert "SL82" in struct["slab_mesh_specs"]
    assert "310" in struct["waffle_pod_depths_mm"] or 310 in struct["waffle_pod_depths_mm"]
    assert len(struct["structural_steel_and_lvl_schedule"]) >= 2

    # Ensure RL444 reduced level is NEVER misclassified as rib mesh
    d_rl = fitz.open()
    d_rl.new_page().insert_text((40, 40), "FLOOR LEVEL RL444 DATUM 100.00")
    st_rl = extract_structural_engineering_schedule(d_rl)
    d_rl.close()
    assert "RL444" not in st_rl["slab_mesh_specs"]

    cut_no_stud = build_framing_cutting_list(
        ext_wall_run_lm=48.0, int_wall_run_lm=55.0, wall_height_mm=2590.0,
        openings=page["openings"], stud_spacing_mm=None, room_count=4,
    )
    assert cut_no_stud["plates_order_4800mm_lengths"] > 0
    assert cut_no_stud["stud_spacing_mm"] is None
    cut_450 = build_framing_cutting_list(
        ext_wall_run_lm=48.0, int_wall_run_lm=55.0, wall_height_mm=2590.0,
        openings=page["openings"], stud_spacing_mm=450, room_count=4,
    )
    assert cut_450["stud_spacing_mm"] == 450

    wet = extract_wet_tiling_heights_and_splashbacks(
        doc, reg_sheets, cabinetry_detail=nt["cabinetry"], wall_height_mm=2590.0
    )
    assert wet["tiled_shower_niche_mentions"] >= 1

    cab = extract_detailed_cabinetry_elevations(doc, nt["cabinetry"])
    assert cab["base_cabinetry_lm"] >= 0

    elec = detect_graphic_electrical_plumbing_symbols(doc, reg_sheets)
    assert elec["graphic_downlight_circle_symbols"] >= 4

    site = extract_siteworks_takeoff(doc, reg_sheets)
    assert site["status"] == "COMPUTED"
    assert site["lot_area_m2"] == 540.0

    packs = compute_material_purchasing_packs(nt, ct, framing_cutting_list=cut_no_stud)
    assert packs["pack_line_count"] >= 3

    hw = build_hardware_and_screens_schedule(page["openings"])
    assert hw["standard_butt_hinges_no"] >= 15
    assert hw["cavity_slider_track_and_pull_kits_no"] >= 1
    doc.close()


# ---------------------------------------------------------------------------
# Phase C (T45, T59 - T66, AG02, AG03) Commercial Outputs, Ratebook & Sign-off
# ---------------------------------------------------------------------------
def test_t45_t59_t60_ag02_ag03_ratebook_supplier_import_review_and_tamper_evident_signoff(tmp_path: Path) -> None:
    db_path = tmp_path / "company_ratebook.db"
    # T60: CSV supplier import + XLSX supplier import
    csv_bytes = (
        "rate_key,labour_rate,material_rate,subcontract_rate,waste_pct,markup_pct,supplier\n"
        "flooring_tiles,65,55,0,10,5,Beaumont Tiles\n"
        "ceilings_lined,45,25,0,5,0,CSR Gyprock\n"
    ).encode("utf-8")
    imp_csv = import_supplier_price_list(csv_bytes, "beaumont.csv", supplier_name="Beaumont Tiles", db_path=db_path)
    assert imp_csv["rows_imported"] == 2

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["rate_key", "unit_rate", "waste_pct", "supplier"])
    ws.append(["skirting_timber", 28.50, 8, "Bowens Timber"])
    buf = io.BytesIO()
    wb.save(buf)
    imp_xlsx = import_supplier_price_list(buf.getvalue(), "bowens.xlsx", supplier_name="Bowens", db_path=db_path)
    assert imp_xlsx["rows_imported"] == 1

    rb = load_saved_ratebook(db_path=db_path)
    assert rb["rate_overrides"]["flooring_tiles"] == 120.0
    assert rb["rate_overrides"]["skirting_timber"] == 28.5
    assert rb["lms_splits"]["flooring_tiles"]["labour_rate"] == 65.0
    assert rb["lms_splits"]["flooring_tiles"]["waste_pct"] == 10.0

    # T59 + AG02: L/M/S splits + zero-double-billing audit
    _, nt, re_ext, ct = _make_sample_nine_trade_and_page()
    cost = compute_live_trade_costing(
        nt, roof_exterior=re_ext, complete_trades=ct,
        rate_overrides=rb["rate_overrides"], lms_splits=rb["lms_splits"],
        margin_pct=15.0, gst_pct=10.0,
    )
    audit = cost["anti_double_billing_audit"]
    assert all(audit.values()), f"AG02 failed: {audit}"
    assert cost["labour_subtotal_ex_gst"] > 0.0
    assert cost["material_subtotal_ex_gst"] > 0.0

    # T45: 1-click estimator review confirm/dismiss persistence
    record_estimator_review_action(source_sha256="sha-1", item_key="p0_opening_0", action="confirmed", db_path=db_path)
    record_estimator_review_action(source_sha256="sha-1", item_key="p0_hash_1", action="dismissed", db_path=db_path)
    acts = list_estimator_review_actions(source_sha256="sha-1", db_path=db_path)
    assert acts["p0_opening_0"]["action"] == "confirmed"
    assert acts["p0_hash_1"]["action"] == "dismissed"

    # AG03: Tamper-evident SHA-256 estimator sign-off digest detects direct SQL tampering!
    so = record_estimator_signoff(
        source_sha256="pdf-sha-1", wall_inventory_sha256="wall-sha-1",
        estimator_name="Senior Estimator", approved=True, db_path=db_path,
    )
    assert so["approved_for_quote"] is True and so["signoff_integrity_valid"] is True
    loaded_so = get_estimator_signoff(source_sha256="pdf-sha-1", wall_inventory_sha256="wall-sha-1", db_path=db_path)
    assert loaded_so["approved_for_quote"] is True and loaded_so["signoff_integrity_valid"] is True

    # Tamper directly in SQLite (change estimator_name without recomputing SHA digest)
    con = sqlite3.connect(str(db_path))
    con.execute("UPDATE estimator_signoffs SET estimator_name='ForgedUser' WHERE source_sha256='pdf-sha-1'")
    con.commit()
    con.close()
    tampered = get_estimator_signoff(source_sha256="pdf-sha-1", wall_inventory_sha256="wall-sha-1", db_path=db_path)
    assert tampered["signoff_integrity_valid"] is False
    assert tampered["approved_for_quote"] is False


def test_t61_to_t66_commercial_outputs_pdf_rfq_xlsx_audit_options_connectors() -> None:
    page, nt, re_ext, ct = _make_sample_nine_trade_and_page()
    cost = compute_live_trade_costing(nt, roof_exterior=re_ext, complete_trades=ct, margin_pct=12.0, gst_pct=10.0)
    packs = compute_material_purchasing_packs(nt, ct)
    meta = {"project_name": "42 Parkside Residence", "job_no": "PR-1001", "source_sha256": page["source_sha256"]}
    company = {"company_name": "PlanReader Estimating Pty Ltd", "abn": "12 345 678 901"}

    # T61: Branded Client Quote PDF
    q_pdf = generate_client_quote_pdf(cost, project_meta=meta, company_profile=company)
    assert q_pdf[:4] == b"%PDF" and len(q_pdf) > 1500

    # T62: Subcontractor RFQ Packs ZIP
    rfq = generate_subcontractor_rfq_packs(cost, purchasing_packs=packs, project_meta=meta, company_profile=company)
    assert rfq["trade_package_count"] >= 5
    with zipfile.ZipFile(io.BytesIO(rfq["zip_bytes"]), "r") as zf:
        names = zf.namelist()
        assert any(n.endswith(".pdf") for n in names) and any(n.endswith(".csv") for n in names)

    # T63: Formula-driven multi-tab Excel BOQ (.xlsx)
    xlsx_bytes = export_formula_boq_xlsx(nt, cost, purchasing_packs=packs, project_meta=meta)
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=False)
    assert set(wb.sheetnames) >= {"Executive Summary", "Trade Costing", "Room Schedule", "Purchasing Packs"}
    boq_ws = wb["Trade Costing"]
    formulas = [str(cell.value) for row in boq_ws.iter_rows() for cell in row if isinstance(cell.value, str) and cell.value.startswith("=")]
    assert any("SUM(" in f for f in formulas)
    assert any("ROUND(" in f for f in formulas)

    # T64: Visual Audit Evidence PDF
    audit_pdf = generate_visual_audit_evidence_pdf(page, project_meta=meta)
    assert audit_pdf[:4] == b"%PDF" and len(audit_pdf) > 1000

    # T65: Finish Options & Variations AUD comparison
    opts = compare_finish_options(nt, cost)
    assert len(opts["options"]) >= 3

    # T66: Xero, MYOB, Buildxact, SimPRO connectors
    acct = export_accounting_connectors(cost, project_meta=meta)
    for k in ("xero_csv", "myob_csv", "buildxact_csv", "simpro_json"):
        assert k in acct and len(str(acct[k])) > 40


# ---------------------------------------------------------------------------
# Phase D (T67 - T73, AG19, AG20) VR Exporter, AG19 Guard & Live Recalculate
# ---------------------------------------------------------------------------
def test_t67_t68_t72_t73_ag19_ag20_vr_exporter_guards_recalculate_and_multistorey(tmp_path: Path) -> None:
    # Owner's rule: no printed height stands at 2,400 mm and says it is assumed. AG19 still holds for the roof: no pitch is invented.
    p_unauth, _, _, _ = _make_sample_nine_trade_and_page(ceiling_height_mm=None, roof_pitch_deg=None)
    m_unauth = build_vr_scene_manifest_from_ordered_geometry(p_unauth, workspace_id="ws-unauth", project_id="PR-U", for_editable_overlay=True)
    d_unauth = build_vr_editable_design_from_ordered_geometry(p_unauth, m_unauth)
    assert d_unauth["orderedGeometrySummary"]["heightAuthority"] == "assumed_standard_wall_height"
    assert d_unauth["orderedGeometrySummary"]["roofMode"] == "off"
    assert min(w["heightM"] for w in d_unauth["geometry"]["walls"]) == 2.4

    # Authenticated single-storey with raked ceiling, 3D fixtures & ceiling LED downlights
    p_ok, nt, re_ext, ct = _make_sample_nine_trade_and_page(ceiling_height_mm=2590.0, roof_pitch_deg=22.5, raked_rooms=1)
    m_ok = build_vr_scene_manifest_from_ordered_geometry(p_ok, workspace_id="ws-ok", project_id="PR-OK", for_editable_overlay=True)
    d_ok = build_vr_editable_design_from_ordered_geometry(p_ok, m_ok)
    assert d_ok["orderedGeometrySummary"]["exteriorWalls"] >= 4
    assert d_ok["orderedGeometrySummary"]["rakedCeilings"] >= 1
    assert d_ok["orderedGeometrySummary"]["placedFixtures"] == 0  # this page draws none, and none is guessed
    assert d_ok["orderedGeometrySummary"]["placedDownlights"] == 0  # no electrical plan, so no light is shown
    assert d_ok["orderedGeometrySummary"]["roofMode"] == "gable"
    assert d_ok["orderedGeometrySummary"]["roofPitchDeg"] == 22.5

    # T68 + AG20: Live VR Edit -> AUD Quote Recalculation
    base_cost = compute_live_trade_costing(nt, roof_exterior=re_ext, complete_trades=ct)
    edited = json.loads(json.dumps(d_ok))
    edited["geometry"]["walls"][0]["end"][0] += 2.5
    recalc = recalculate_takeoff_from_vr_draft(base_cost, edited)
    assert recalc["recalculated_from_vr_draft"] is True
    assert recalc["grand_total_inc_gst"] > 0.0
    assert recalc["delta_inc_gst"] != 0.0
    # nothing edited: every measured quantity stands; a longer wall only adds what it adds
    lines = lambda cost: {ln["rate_key"]: ln["quantity"] for ln in cost["lines"]}
    same = recalculate_takeoff_from_vr_draft(base_cost, d_ok, published_vr_draft=d_ok)
    assert lines(same) == {k: round(float(q), 3) for k, q in lines(base_cost).items() if q and q > 0}
    longer = lines(recalculate_takeoff_from_vr_draft(base_cost, edited, published_vr_draft=d_ok))
    assert {k for k, q in longer.items() if q != lines(same)[k]} <= {"framing_wall_plates", "external_facade_cladding", "internal_walls_dry_plasterboard",
                                                                     "insulation_wall_batts", "fascia", "gutters"}
    assert longer != lines(same)

    # T73: Multi-storey designStoreys ID format matches vr-editor /^design-level-[a-f0-9]{32}$/
    p_lvl2, _, _, _ = _make_sample_nine_trade_and_page(ceiling_height_mm=2590.0, roof_pitch_deg=22.5)
    p_lvl2["page_index"] = 1
    d_multi = build_multistorey_vr_design_from_ordered_geometry({"pages": [p_ok, p_lvl2]}, m_ok)
    storeys = d_multi["geometry"]["designStoreys"]
    assert len(storeys) == 1
    assert storeys[0]["id"].startswith("design-level-") and len(storeys[0]["id"]) == len("design-level-") + 32
    assert d_multi["orderedGeometrySummary"]["storeyCount"] == 2

    # T72: Local VR Suite publisher + QR SVG
    pub = publish_workspace_to_local_vr("ws-test", manifest=m_ok, design_draft=d_ok, base_live_costing=base_cost, workspaces_root=tmp_path)
    assert (Path(pub["workspace_dir"]) / "review_scene.json").is_file()
    assert (Path(pub["workspace_dir"]) / "editable_design_copy.json").is_file()
    assert (Path(pub["workspace_dir"]) / "base_costing.json").is_file()
    svg = make_qr_badge_svg(pub["quest3_url"])
    assert svg.startswith("<svg ") and "</svg>" in svg


@pytest.mark.parametrize(
    "url",
    [
        "https://192.168.10.25:8443/?workspace=ws-example",
        "http://127.0.0.1:8765/?workspace=" + "a" * 120 + "&mode=client",
    ],
)
def test_vr_launch_badge_decodes_to_exact_url(url: str) -> None:
    svg = make_qr_badge_svg(url)
    with fitz.open(stream=svg.encode("utf-8"), filetype="svg") as document:
        pixmap = document[0].get_pixmap(matrix=fitz.Matrix(3, 3), alpha=False)
    image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(
        pixmap.height, pixmap.width, pixmap.n
    )
    decoded, _, _ = cv2.QRCodeDetector().detectAndDecode(image)
    assert decoded == url


# ---------------------------------------------------------------------------
# Phase E (T75 & T78): 10-Plan Residential Corpus & SQLite Backup / ZIP Archive
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "plan_id,floor_m2,tile_m2,wall_m2,h_mm,pitch_deg,raked,doors,windows",
    [
        ("01_single_storey_gable", 165.0, 26.0, 340.0, 2590.0, 22.0, 0, 14, 8),
        ("02_single_storey_raked_skillion", 185.0, 32.0, 370.0, 2700.0, 12.0, 2, 16, 10),
        ("03_two_storey_family_home", 295.0, 48.0, 610.0, 2440.0, 25.0, 0, 24, 16),
        ("04_compact_townhouse", 132.0, 22.0, 290.0, 2550.0, 20.0, 0, 11, 7),
        ("05_duplex_party_wall_unit", 148.0, 24.0, 315.0, 2700.0, 22.5, 0, 12, 6),
        ("06_granny_flat_studio", 60.0, 12.0, 155.0, 2400.0, 15.0, 1, 5, 4),
        ("07_luxury_pavilion_high_ceil", 320.0, 62.0, 680.0, 3000.0, 18.0, 3, 26, 18),
        ("08_apartment_unit_midrise", 98.0, 18.0, 225.0, 2700.0, None, 0, 8, 5),
        ("09_renovation_extension_rear", 112.0, 20.0, 250.0, 2590.0, 14.0, 1, 9, 6),
        ("10_unconfirmed_height_review_plan", 150.0, 25.0, 310.0, None, None, 0, 12, 8),
    ],
)
def test_t75_ten_plan_residential_corpus_benchmark(
    plan_id: str,
    floor_m2: float,
    tile_m2: float,
    wall_m2: float,
    h_mm: float | None,
    pitch_deg: float | None,
    raked: int,
    doors: int,
    windows: int,
) -> None:
    """T75: Verify 10 diverse residential archetypes pass 17-trade costing, AG02 zero-double-billing, and VR invariants."""
    page, nt, re_ext, ct = _make_sample_nine_trade_and_page(
        name=plan_id,
        floor_m2=floor_m2,
        tile_m2=tile_m2,
        wall_net_m2=wall_m2,
        wall_tile_m2=round(tile_m2 * 1.4, 2),
        ceiling_height_mm=h_mm,
        roof_pitch_deg=pitch_deg,
        raked_rooms=raked,
        door_count=doors,
        window_count=windows,
    )
    cost = compute_live_trade_costing(nt, roof_exterior=re_ext, complete_trades=ct, margin_pct=10.0, gst_pct=10.0)
    assert cost["grand_total_inc_gst"] > 0.0
    assert all(cost["anti_double_billing_audit"].values()), f"{plan_id} AG02 failed"

    m = build_vr_scene_manifest_from_ordered_geometry(page, workspace_id=f"ws-{plan_id}", project_id=plan_id, for_editable_overlay=True)
    d = build_vr_editable_design_from_ordered_geometry(page, m)
    if h_mm is None:
        assert d["orderedGeometrySummary"]["heightAuthority"] == "assumed_standard_wall_height"
    else:
        assert d["orderedGeometrySummary"]["heightAuthority"] == "authenticated_source_height"
        assert d["orderedGeometrySummary"]["exteriorWalls"] >= 4
    if pitch_deg is None:
        assert d["orderedGeometrySummary"]["roofMode"] == "off"
    else:
        assert d["orderedGeometrySummary"]["roofMode"] == "gable"


def test_t78_sqlite_online_backup_and_portable_zip_archive_security(tmp_path: Path) -> None:
    db_src = tmp_path / "source_ratebook.db"
    save_company_ratebook({"flooring_tiles": 135.0}, margin_pct=14.0, gst_pct=10.0, db_path=db_src)

    bk = backup_sqlite_database(db_src, backup_dir=tmp_path / "backups")
    assert Path(bk["backup_path"]).is_file() and bk["bytes"] > 0 and bk["integrity_ok"] is True

    db_restored = tmp_path / "restored.db"
    res = restore_sqlite_database(bk["backup_path"], db_restored)
    assert res["integrity_ok"] is True
    assert load_saved_ratebook(db_path=db_restored)["rate_overrides"]["flooring_tiles"] == 135.0

    # Portable project archive round-trip with SHA-256 verification
    proj_dir = tmp_path / "project_lot16"
    proj_dir.mkdir()
    q_file = proj_dir / "quote.json"
    v_file = proj_dir / "review_scene.json"
    q_file.write_text('{"total": 177350.62}', encoding="utf-8")
    v_file.write_text('{"format": "manifest"}', encoding="utf-8")

    arch_path = tmp_path / "lot16_archive.zip"
    created = export_portable_project_archive(
        arch_path,
        files_to_bundle=[q_file, v_file, db_src],
        project_meta={"job": "Lot16"},
    )
    assert created["bundled_file_count"] == 3 and arch_path.is_file()

    dest_dir = tmp_path / "restored_project"
    restored = verify_and_extract_project_archive(arch_path, dest_dir)
    assert restored["verified_and_extracted_count"] == 3
    assert (dest_dir / "quote.json").is_file()
    assert (dest_dir / "source_ratebook.db").is_file()

    # Path traversal attack rejection
    bad_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("archive_manifest.json", json.dumps({"files": [{"file_name": "../escape.txt", "sha256": "0" * 64}]}))
        zf.writestr("../escape.txt", "pwned")
    with pytest.raises(ValueError, match="unsafe_archive_member_path"):
        verify_and_extract_project_archive(bad_zip, tmp_path / "safe_out")
