"""Targeted tests for Phase 3 heights and ceiling geometry (AG14-AG17)."""
from __future__ import annotations

import math
import fitz

from pb_residential_heights_ceilings import (
    FloorAndCeilingHeights,
    bind_opening_heights_and_sills,
    calculate_raked_ceiling_geometry,
    extract_ceiling_pitches_and_features,
    extract_floor_and_ceiling_heights,
)


def test_ag14_extracts_datum_levels_and_direct_heights(tmp_path):
    pdf = tmp_path / "elev_sec.pdf"
    with fitz.open() as doc:
        p0 = doc.new_page()
        p0.insert_text((50, 100), "FSL 68560")
        p0.insert_text((50, 120), "JL 70660")
        p0.insert_text((50, 140), "TP 71150")
        p1 = doc.new_page()
        p1.insert_text((50, 100), "FSL 68560")
        p1.insert_text((50, 120), "JL 70660")
        p1.insert_text((50, 140), "TP 71150")
        doc.save(pdf)

    h = extract_floor_and_ceiling_heights(pdf, evidence_page_indices=[0, 1])
    assert h.status == "AUTHENTICATED"
    assert h.floor_level_mm == 68560.0
    assert h.plate_height_mm == 2590.0
    assert h.joinery_head_height_mm == 2100.0
    assert h.ceiling_height_mm == 2590.0


def test_ag15_binds_head_and_sill_without_overriding_explicit_dimensions():
    heights = FloorAndCeilingHeights(
        status="AUTHENTICATED",
        floor_level_mm=68560.0,
        floor_level_tag="FSL",
        ceiling_level_mm=None,
        plate_level_mm=71150.0,
        joinery_level_mm=70660.0,
        plate_height_mm=2590.0,
        ceiling_height_mm=2590.0,
        joinery_head_height_mm=2100.0,
        ceiling_height_basis="nominal_datum_difference_TP_minus_floor",
        evidence_pages=(3, 6),
        evidence_notes=(),
    )
    openings = [
        {"opening_id": "d1", "kind": "hinged", "label": "870", "width_mm": 870.0, "bounds_pdf_pts": [0, 0, 25, 3]},
        {"opening_id": "d2", "kind": "coded_frame", "label": "2427 STACKER", "width_mm": 2700.0, "height_mm": 2400.0, "bounds_pdf_pts": [0, 0, 76, 3]},
        {"opening_id": "w1", "kind": "coded_frame", "label": "1218 SGW", "width_mm": 1800.0, "height_mm": 1200.0, "bounds_pdf_pts": [0, 0, 51, 3]},
    ]
    bound = bind_opening_heights_and_sills(openings, heights)
    assert bound[0]["head_height_mm"] == 2100.0
    assert bound[0]["wall_above_head_height_mm"] == 490.0
    # Explicit 2400 mm opening height MUST NOT be overridden by 2100 mm default
    assert bound[1]["head_height_mm"] == 2400.0
    assert bound[1]["wall_above_head_height_mm"] == 190.0
    # Window 1200h under 2100 head -> 900 mm sill
    assert bound[2]["sill_height_mm"] == 900.0
    assert bound[2]["wall_above_head_height_mm"] == 490.0


def test_ag16_raked_ceiling_geometry_from_pitch_and_rise_run():
    res = calculate_raked_ceiling_geometry(
        40.0, pitch_degrees=5.0, run_mm=4000.0, base_height_mm=2590.0,
    )
    assert res["status"] == "AUTHENTICATED"
    assert math.isclose(res["sloped_area_m2"], 40.0 / math.cos(math.radians(5.0)), rel_tol=1e-4)
    assert math.isclose(res["apex_height_mm"], 2590.0 + 4000.0 * math.tan(math.radians(5.0)), abs_tol=0.2)

    abstained = calculate_raked_ceiling_geometry(40.0)
    assert abstained["status"] == "ABSTAINED"


def test_ag17_feature_ceilings_bulkheads_skylights_and_transitions(tmp_path):
    pdf = tmp_path / "ceilings.pdf"
    with fitz.open() as doc:
        p = doc.new_page()
        p.insert_text((50, 80), "[RAKED CEILING]")
        p.insert_text((50, 100), "[FLAT CEILING]")
        p.insert_text((50, 120), "SKYLIGHT OVER")
        p.insert_text((50, 140), "BULKHEAD OVER. PAINTED.")
        p.insert_text((50, 160), "DROPPED CEILING")
        p.insert_text((50, 180), "Selected Colorbond roof sheeting @ 5° Pitch")
        doc.save(pdf)

    res = extract_ceiling_pitches_and_features(pdf)
    assert res["dominant_pitch_degrees"] == 5.0
    assert res["has_ceiling_height_transitions"] is True
    assert res["feature_counts"]["bulkhead"] == 1
    assert res["feature_counts"]["skylight"] == 1
    assert res["feature_counts"]["dropped_ceiling"] == 1
    assert res["feature_counts"]["raked_ceiling_zone"] == 1
    assert res["feature_counts"]["flat_ceiling_zone"] == 1


def test_ag14_vertical_datum_span_heights_ffl_fcl_tp(tmp_path):
    pdf = tmp_path / "vertical_datums.pdf"
    with fitz.open() as doc:
        p = doc.new_page(width=600, height=600)
        # Elevation view with FFL below TP and FCL, plus 2,740 (TP) and 2,700 (FCL) vertical bars
        p.insert_text((180, 300), "FFL", fontsize=7)
        p.insert_text((180, 180), "TP", fontsize=7)
        p.insert_text((205, 182), "FCL", fontsize=7)
        p.insert_text((168, 240), "2,740", fontsize=7)
        p.insert_text((198, 240), "2,700", fontsize=7)
        p.insert_text((228, 230), "2,100", fontsize=7)  # joinery bar must not hijack FCL
        p.insert_text((228, 245), "JOINERY", fontsize=7)
        doc.save(pdf)

    h = extract_floor_and_ceiling_heights(pdf, evidence_page_indices=[0])
    assert h.status == "AUTHENTICATED"
    assert h.ceiling_height_mm == 2700.0
    assert h.plate_height_mm == 2740.0
    assert h.ceiling_height_basis == "vertical_datum_span_FFL_to_FCL"
