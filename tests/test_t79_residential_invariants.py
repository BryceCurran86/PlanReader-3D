"""Permanent T79 CI Invariant Gate for PlanReader Residential Production Engine.

Guards non-negotiable owner requirements permanently on every push & PR:
1. Zero user-facing 'Premier Brushworks' / 'PB-' branding in commercial outputs, UI & launcher.
2. Canonical 21-column `takeoff_rows` DB contract preserved (AG01).
3. Zero-double-billing & area conservation invariants on all 17 residential trades (AG02).
4. Tamper-evident estimator sign-off integrity gate (AG03).
5. Zero fabricated default VR wall height (2400 mm) or roof pitch (22 deg) when unauthenticated (AG19).
"""
from __future__ import annotations

import io
import re
from pathlib import Path

import fitz
import pytest

from pb_residential_commercial_outputs import (
    export_accounting_connectors,
    export_formula_boq_xlsx,
    generate_client_quote_pdf,
    generate_subcontractor_rfq_packs,
)
from pb_residential_roof_exterior_costing import compute_live_trade_costing
from pb_vr_ordered_geometry_exporter import (
    build_vr_editable_design_from_ordered_geometry,
    build_vr_scene_manifest_from_ordered_geometry,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
_FORBIDDEN_BRAND_RE = re.compile(r"premier\s*brushworks", re.IGNORECASE)


@pytest.mark.parametrize("flags", [
    {"quantity_authorized": False, "commercial_publishable": False},
    {"quantity_authorized": False},
    {"commercial_publishable": False},
])
def test_review_only_costing_cannot_become_approved_quote_by_acknowledgement(flags) -> None:
    cost = compute_live_trade_costing({"measurements": {"total_ceiling_area_m2": 15.0}})
    cost.pop("quantity_authorized")
    cost.pop("commercial_publishable")
    cost.update(flags)
    signoff = {"approved_for_quote": True, "estimator_name": "Reviewer", "signed_at": "today"}
    pdf = generate_client_quote_pdf(cost, project_meta={}, signoff=signoff)
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        text = "\n".join(page.get_text("text") for page in doc)
    assert "PROVISIONAL ESTIMATE" in text
    assert "APPROVED FOR CLIENT QUOTATION" not in text
    assert "Estimator Sign-Off:" not in text


def test_provisional_pdf_retains_literal_priced_line_review_reasons() -> None:
    cost = compute_live_trade_costing({"measurements": {"total_ceiling_area_m2": 15.0}})
    cost["lines"][0]["check_first"] = "Review opening <D1> & verify on site"
    pdf = generate_client_quote_pdf(cost, project_meta={}, signoff={"approved_for_quote": True})
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        text = "\n".join(page.get_text("text") for page in doc)
    assert "Candidate Trade Works" in text
    assert "Review opening <D1> & verify on site" in text
    assert "Schedule of Measured Trade Works" not in text


def test_review_workbook_uses_live_room_measurements_without_inventing_totals() -> None:
    import openpyxl

    takeoff = {
        "quantity_authorized": False,
        "measurements": {
            "floor_measurements": [
                {"region_id": "room", "display_name": "ROOM", "flooring_finish": "tiles",
                 "finished_installation_area_m2": 10.0},
                {"region_id": "robe", "display_name": "ROBE", "flooring_finish": "tiles",
                 "finished_installation_area_m2": 2.0, "included_in_parent_figured_region_id": "room"},
            ],
            "ceiling_measurements": [{"region_id": "room", "ceiling_profile": "flat",
                                      "measured_ceiling_area_m2": 9.5}],
            "total_ceiling_area_m2": 9.5,
            "wall_measurements": {"rooms": [{"region_id": "room", "net_wall_area_m2": 25.0}]},
        },
    }
    cost = compute_live_trade_costing(takeoff)
    workbook = openpyxl.load_workbook(io.BytesIO(export_formula_boq_xlsx(takeoff, cost)))
    assert "REVIEW" in workbook["Executive Summary"]["A4"].value
    assert "Candidate" in workbook["Executive Summary"]["A6"].value
    assert "not authorised" in workbook["Trade Costing"]["M2"].value.lower()
    rooms = workbook["Room Schedule"]
    assert [rooms.cell(2, col).value for col in (1, 3, 5, 6, 7)] == ["ROOM", 10.0, 9.5, 25.0, "room"]
    assert [rooms.cell(3, col).value for col in (1, 3, 5, 6, 7)] == ["ROBE", 2.0, None, None, "robe"]
    assert "included" in rooms["H3"].value.lower()
    assert all(rooms.cell(row, 1).value != "TOTAL" for row in range(2, rooms.max_row + 1))


def test_review_workbook_does_not_bind_ambiguous_room_id_or_execute_room_name() -> None:
    import openpyxl

    takeoff = {"measurements": {
        "floor_measurements": [{"region_id": "r", "display_name": "=1+1", "finished_installation_area_m2": 1.0}],
        "ceiling_measurements": [{"region_id": "r", "measured_ceiling_area_m2": 1.0},
                                 {"region_id": "r", "measured_ceiling_area_m2": 2.0}],
        "wall_measurements": {"rooms": [{"region_id": "r", "net_wall_area_m2": 3.0}]},
    }}
    cost = compute_live_trade_costing(takeoff)
    cost["lines"] = [{"rate_key": "test", "item": "Item", "quantity": 1.0, "unit": "No.",
                      "check_first": "=1+1"}]
    workbook = openpyxl.load_workbook(io.BytesIO(export_formula_boq_xlsx(takeoff, cost)))
    rooms = workbook["Room Schedule"]
    assert rooms["A2"].value == "=1+1" and rooms["A2"].data_type == "s"
    assert rooms["E2"].value is None and rooms["F2"].value == 3.0
    assert "ambiguous" in rooms["H2"].value.lower()
    assert workbook["Trade Costing"]["M2"].value == "=1+1"
    assert workbook["Trade Costing"]["M2"].data_type == "s"


def test_t79_zero_prohibited_branding_in_user_facing_files_and_outputs() -> None:
    user_facing_files = [
        REPO_ROOT / "LAUNCH_PLANREADER_SUITE.bat",
        REPO_ROOT / "pb_residential_commercial_outputs.py",
        REPO_ROOT / "pb_ordered_geometry_review_ui.py",
        REPO_ROOT / "pb_vr_local_suite_server.py",
        REPO_ROOT / "pb_residential_ratebook_store.py",
    ]
    for path in user_facing_files:
        text = path.read_text(encoding="utf-8")
        assert not _FORBIDDEN_BRAND_RE.search(text), f"Prohibited branding found in {path.name}"

    nt = {
        "measurements": {
            "floor_totals_by_finish_m2": {"tiles": 20.0, "vinyl": 80.0},
            "total_ceiling_area_m2": 100.0,
            "wall_measurements": {
                "internal_dry_plasterboard_net_m2": 180.0,
                "internal_wet_area_net_m2": 60.0,
                "external_wall_net_area_m2": 95.0,
            },
        },
        "skirting": {"total_net_skirting_lm": 72.0},
        "architraves": {"total_architrave_lm": 60.0},
        "trade_ledger": [
            {"trade": "2_doors", "primary_quantity": 8},
            {"trade": "3_windows", "primary_quantity": 5},
        ],
    }
    re_ext = {
        "ceiling_wall_junctions": {"square_set_lm": 10.0, "cornice_lm": 70.0, "total_ceiling_junction_lm": 80.0},
    }
    ct = {
        "wall_tiling_and_painting_split": {
            "zero_overlap_verified": True,
            "internal_wall_tiling_m2": 30.0,
            "internal_wet_wall_painting_m2": 30.0,
        },
    }
    cost = compute_live_trade_costing(nt, roof_exterior=re_ext, complete_trades=ct)
    pdf_bytes = generate_client_quote_pdf(cost, project_meta={"project_name": "Invariant Check"})
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    pdf_text = "\n".join(p.get_text("text") or "" for p in doc)
    doc.close()
    assert not _FORBIDDEN_BRAND_RE.search(pdf_text)

    acct = export_accounting_connectors(cost)
    for k, val in acct.items():
        assert not _FORBIDDEN_BRAND_RE.search(str(val)), f"Prohibited branding in connector {k}"

    rfq = generate_subcontractor_rfq_packs(cost, project_meta={"project_name": "Invariant Check"})
    assert rfq["trade_package_count"] >= 1
    xlsx = export_formula_boq_xlsx(nt, cost)
    assert len(xlsx) > 2000


def test_t79_ag01_canonical_21_column_takeoff_rows_contract() -> None:
    app_src = (REPO_ROOT / "pb_planreader_3d_app.py").read_text(encoding="utf-8")
    # Ensure the old 22-column mismatch INSERT never returns
    m = re.search(r"INSERT INTO takeoff_rows\s*\(([^)]+)\)\s*VALUES\s*\(([^)]+)\)", app_src)
    assert m is not None
    cols = [c.strip() for c in m.group(1).split(",") if c.strip()]
    placeholders = [p.strip() for p in m.group(2).split(",") if p.strip()]
    assert len(cols) == 21, f"Expected canonical 21 takeoff_rows columns, found {len(cols)}"
    assert len(placeholders) == 21, f"Expected 21 VALUES placeholders, found {len(placeholders)}"


def test_t79_ag02_zero_double_billing_wall_and_ceiling_conservation() -> None:
    nt = {
        "flooring_schedule": {"total_finished_area_m2": 150.0, "by_finish": {"tile": 30.0, "concrete": 35.0, "vinyl": 85.0}},
        "ceilings_schedule": {"total_ceiling_area_m2": 150.0, "ceiling_junctions": {"square_set_lm": 25.0, "cornice_90mm_cove_lm": 95.0, "total_junction_lm": 120.0}},
        "walls_schedule": {"net_internal_wall_area_m2": 320.0, "tiled_wall_area_m2": 45.0, "painted_wall_area_m2": 275.0},
        "openings_schedule": {"door_count": 12, "window_count": 7, "skirting_lm": 95.0, "architrave_lm": 80.0},
    }
    cost = compute_live_trade_costing(nt, margin_pct=15.0, gst_pct=10.0)
    audit = cost["anti_double_billing_audit"]
    assert audit["unique_rate_keys"] is True
    assert audit["wall_tiling_painting_conservation"] is True
    assert audit["ceiling_junction_conservation"] is True
    assert audit["exact_cent_subtotal_match"] is True


def test_t79_ag19_vr_never_fabricates_wall_height_or_roof_pitch() -> None:
    page = {
        "page_index": 0,
        "source_sha256": "f" * 64,
        "wall_inventory_sha256": "e" * 64,
        "status": "CANDIDATE",
        "regions": [{
            "region_id": "r1",
            "display_name": "LIVING",
            "role": "named_region",
            "polygon_pdf_pts": [[20.0, 20.0], [180.0, 20.0], [180.0, 140.0], [20.0, 140.0]],
            "holes_pdf_pts": [],
        }],
        "openings": [],
        "residential_review": {
            "dimension_authority": {"mm_per_pt": 35.2778},
            "heights_evidence": {"ceiling_height_mm": None, "roof_pitch_deg": None},
            "measurements": {"floor_measurements": []},
            "opening_completeness_audit": {"openings": []},
        },
    }
    manifest = build_vr_scene_manifest_from_ordered_geometry(page, workspace_id="ws-inv", project_id="PR-INV", for_editable_overlay=True)
    design = build_vr_editable_design_from_ordered_geometry(page, manifest)
    assert design["orderedGeometrySummary"]["heightAuthority"] == "unresolved_no_fabricated_height"
    assert design["orderedGeometrySummary"]["roofMode"] == "off"
    assert design["orderedGeometrySummary"]["roofPitchDeg"] is None
    assert design["orderedGeometrySummary"]["exteriorWalls"] == 0
