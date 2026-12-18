"""Regression tests for universal AU CAD title-block, height, and 4-digit HHWW opening rules."""
from __future__ import annotations

import fitz

from pb_residential_heights_ceilings import extract_floor_and_ceiling_heights
from pb_residential_opening_rules import bind_nearest_opening_labels
from pb_source_floor_plan_page_scope import FLOOR_PLAN, NOT_FLOOR_PLAN, classify_source_floor_plan_pages


def test_corroborated_a3_title_block_and_cover_sheet_exclusion(tmp_path):
    pdf_path = tmp_path / "au_a3_set.pdf"
    doc = fitz.open()
    # Page 1: Cover sheet with drawing list mentioning FLOOR PLAN and ROOF PLAN
    p1 = doc.new_page(width=1191, height=842)
    p1.insert_text((100, 150), "DRAWING INDEX\n003 FLOOR PLAN\n009 ROOF PLAN", fontsize=12)
    p1.insert_text((920, 740), "JOB NUMBER: 101\nCOVER SHEET\nDRAWING NO: 001\nSHEET SIZE: A3\nSCALE: NTS\nDRAWN: ES", fontsize=9)
    # Page 2: Actual Floor Plan with bottom-right A3 title block
    p2 = doc.new_page(width=1191, height=842)
    p2.insert_text((920, 740), "JOB NUMBER: 101\nFLOOR PLAN\nDRAWING NO: 003\nSHEET SIZE: A3\nSCALE: 1 : 100\nDRAWN: ES", fontsize=9)
    # Page 3: Section
    p3 = doc.new_page(width=1191, height=842)
    p3.insert_text((920, 740), "JOB NUMBER: 101\nSECTION\nDRAWING NO: 006\nSHEET SIZE: A3\nSCALE: 1 : 50\nDRAWN: ES", fontsize=9)
    # Page 4: Electrical Layout
    p4 = doc.new_page(width=1191, height=842)
    p4.insert_text((920, 740), "JOB NUMBER: 101\nELECTRICAL LAYOUT\nDRAWING NO: 007\nSHEET SIZE: A3\nSCALE: 1 : 100\nDRAWN: ES", fontsize=9)
    # Page 5: Slab Setout
    p5 = doc.new_page(width=1191, height=842)
    p5.insert_text((920, 740), "JOB NUMBER: 101\nSLAB SETOUT\nDRAWING NO: 008\nSHEET SIZE: A3\nSCALE: 1 : 100\nDRAWN: ES", fontsize=9)
    doc.save(pdf_path)
    doc.close()

    with fitz.open(pdf_path) as check_doc:
        scope = classify_source_floor_plan_pages(check_doc, range(len(check_doc)))
    assert scope.floor_plan_page_indices == (1,)
    assert scope.decisions[0].classification == NOT_FLOOR_PLAN
    assert scope.decisions[0].sheet_role == "register"
    assert scope.decisions[1].classification == FLOOR_PLAN
    assert scope.decisions[2].sheet_role == "section"
    assert scope.decisions[3].sheet_role == "electrical_plan"
    assert scope.decisions[4].sheet_role == "slab_plan"


def test_au_elevation_and_section_heights_extraction(tmp_path):
    pdf_path = tmp_path / "au_heights.pdf"
    doc = fitz.open()
    p1 = doc.new_page(width=1191, height=842)
    p1.insert_text((100, 200), "FFL\nTOP PLATE\nFRAME\n2590\nJOINERY\n2100\nSGD JOINERY\n2400", fontsize=10)
    p2 = doc.new_page(width=1191, height=842)
    p2.insert_text((100, 200), "LEVEL PLASTERBOARD\nCEILING @ 2550mm\nRAKED PLASTERBOARD\nCEILING @ 15º", fontsize=10)
    doc.save(pdf_path)
    doc.close()

    heights = extract_floor_and_ceiling_heights(pdf_path, evidence_page_indices=[0, 1])
    assert heights.ceiling_height_mm == 2550.0
    assert heights.plate_height_mm == 2590.0
    assert heights.joinery_head_height_mm == 2100.0


def test_hhww_opening_codes_and_equal_distance_polygon_tiebreak():
    mm_per_pt = 35.277778
    openings = [
        {"opening_id": "op-win", "opening_category": "window", "bounds_pdf_pts": [100.0, 100.0, 168.0, 103.0]},  # ~2400mm
        {"opening_id": "op-gar", "opening_category": "window", "bounds_pdf_pts": [300.0, 100.0, 436.0, 106.0]},  # ~4800mm
        {"opening_id": "op-sgd", "opening_category": "window", "bounds_pdf_pts": [500.0, 100.0, 551.0, 103.0]},  # ~1800mm
    ]
    # Two identical labels at equal distance from op-win to verify no Polygon < Polygon TypeError
    page_words = [
        (120.0, 92.0, 134.0, 98.0, "0924", 0, 0, 0),
        (135.0, 92.0, 148.0, 98.0, "SW", 0, 0, 1),
        (120.0, 105.0, 134.0, 111.0, "0924", 1, 0, 0),
        (135.0, 105.0, 148.0, 111.0, "SW", 1, 0, 1),
        (350.0, 90.0, 370.0, 96.0, "2148", 2, 0, 0),
        (371.0, 90.0, 410.0, 96.0, "SECTIONAL", 2, 0, 1),
        (510.0, 90.0, 526.0, 96.0, "2118", 3, 0, 0),
        (527.0, 90.0, 544.0, 96.0, "SGD", 3, 0, 1),
    ]
    bound = bind_nearest_opening_labels(openings, page_words, mm_per_pt=mm_per_pt)
    assert bound[0]["label"] == "0924 SW"
    assert bound[0]["height_mm"] == 900.0 and bound[0]["width_mm"] == 2400.0
    assert bound[1]["label"] == "2148 SECTIONAL"
    assert bound[1]["opening_category"] == "garage_door"
    assert bound[1]["height_mm"] == 2100.0 and bound[1]["width_mm"] == 4800.0
    assert bound[2]["label"] == "2118 SGD"
    assert bound[2]["opening_category"] == "sliding_door"
    assert bound[2]["height_mm"] == 2100.0 and bound[2]["width_mm"] == 1800.0


def test_multistorey_apartment_rotated_title_block_and_rl_heights(tmp_path):
    pdf_path = tmp_path / "au_apartment_set.pdf"
    doc = fitz.open()
    # Rotated 90° A3 apartment sheet with boilerplate discipline legend + General Arrangement Ground Level
    p1 = doc.new_page(width=842, height=1191)
    p1.set_rotation(90)
    p1.insert_text(
        (740, 200),
        "PROJECT NAME\n9 x 1-BEDROOM\nAPARTMENTS\nGENERAL ARRANGEMENT\nPLAN - GROUND LEVEL\nDRAWN: JS\nAUTHORISED FOR ISSUE\nCEILING PLANS\nELEVATIONS\nFLOOR PLANS\nROOF PLANS\nSECTIONS\nSITE PLAN",
        fontsize=8,
    )
    p2 = doc.new_page(width=842, height=1191)
    p2.set_rotation(90)
    p2.insert_text(
        (740, 200),
        "PROJECT NAME\n9 x 1-BEDROOM\nAPARTMENTS\nGENERAL ARRANGEMENT\nPLAN - LEVEL 1\nDRAWN: JS\nAUTHORISED FOR ISSUE\nCEILING PLANS\nELEVATIONS\nFLOOR PLANS\nROOF PLANS\nSECTIONS\nSITE PLAN",
        fontsize=8,
    )
    p3 = doc.new_page(width=842, height=1191)
    p3.set_rotation(90)
    p3.insert_text(
        (200, 300),
        "GROUND LEVEL RL 41.600\nLEVEL 1 RL 44.750\nDOOR LEAF 2040",
        fontsize=10,
    )
    p3.insert_text(
        (740, 200),
        "PROJECT NAME\nELEVATIONS SHEET 1\nDRAWN: JS\nAUTHORISED FOR ISSUE",
        fontsize=8,
    )
    doc.save(pdf_path)
    doc.close()

    with fitz.open(pdf_path) as check_doc:
        scope = classify_source_floor_plan_pages(check_doc, range(len(check_doc)))
    assert scope.floor_plan_page_indices == (0, 1)
    assert scope.decisions[0].title == "GENERAL ARRANGEMENT PLAN - GROUND LEVEL"
    assert scope.decisions[1].title == "GENERAL ARRANGEMENT PLAN - LEVEL 1"
    assert scope.decisions[2].sheet_role == "elevation"

    heights = extract_floor_and_ceiling_heights(pdf_path, evidence_page_indices=[2])
    assert heights.floor_level_mm == 41600.0
    assert heights.plate_height_mm == 3150.0
    assert heights.joinery_head_height_mm == 2040.0

