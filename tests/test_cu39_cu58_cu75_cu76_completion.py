"""Unit tests for CU39 (angled/curved walls), CU58/CU75 (outlined OCR heights & sills), and CU76 (RCP evidence)."""
from __future__ import annotations

import math
from pathlib import Path

import fitz
from shapely.affinity import rotate
from shapely.geometry import Polygon, box

from pb_residential_heights_ceilings import (
    extract_rcp_ceiling_evidence,
    ocr_labelled_ceiling_heights,
    ocr_labelled_opening_head_and_sill_heights,
)
from pb_residential_ingestion_suite import _extract_merged_cad_wall_centerlines


def test_cu39_recovers_angled_45deg_wall_and_rejects_thick_blocks() -> None:
    mm_per_pt = 25.4 / 72.0 * 100.0  # 1:100 -> ~35.278 mm/pt
    # Orthogonal horizontal wall (5.0 m x 0.14 m)
    h_wall = box(100.0, 100.0, 100.0 + 5000.0 / mm_per_pt, 100.0 + 140.0 / mm_per_pt)
    # 45-degree angled bay wall (2.4 m x 0.14 m) touching the right end of h_wall
    raw_diag = box(0.0, -70.0 / mm_per_pt, 2400.0 / mm_per_pt, 70.0 / mm_per_pt)
    diag_wall = rotate(raw_diag, 45.0, origin=(0.0, 0.0))
    from shapely.affinity import translate
    diag_wall = translate(diag_wall, xoff=100.0 + 5000.0 / mm_per_pt, yoff=100.0 + 70.0 / mm_per_pt)
    # Thick kitchen island block (2.0 m x 0.90 m) — must be rejected (> 340 mm)
    island = box(150.0, 150.0, 150.0 + 2000.0 / mm_per_pt, 150.0 + 900.0 / mm_per_pt)

    segs = _extract_merged_cad_wall_centerlines([h_wall, diag_wall, island], mm_per_pt)
    angled = [s for s in segs if s.get("angled")]
    assert len(angled) == 1
    a = angled[0]
    length_mm = math.hypot(a["end"][0] - a["start"][0], a["end"][1] - a["start"][1]) * mm_per_pt
    assert 2250.0 <= length_mm <= 2550.0
    assert 120.0 <= a["thickness_mm"] <= 160.0
    # Island must not appear
    assert len(segs) == 2


def test_cu58_cu75_ocr_labelled_ceiling_and_opening_heights() -> None:
    tokens = [
        ("CEILING", (10.0, 10.0, 60.0, 20.0), 0),
        ("2700", (64.0, 10.0, 92.0, 20.0), 0),
        ("WINDOW HEAD", (10.0, 40.0, 80.0, 50.0), 0),
        ("2100", (84.0, 40.0, 112.0, 50.0), 0),
        ("SILL", (10.0, 70.0, 38.0, 80.0), 0),
        ("900", (42.0, 70.0, 66.0, 80.0), 0),
        # Bare unpaired figure far away must be ignored
        ("2400", (400.0, 400.0, 428.0, 410.0), 0),
    ]
    assert ocr_labelled_ceiling_heights(tokens) == [2700]
    heads, sills = ocr_labelled_opening_head_and_sill_heights(tokens)
    assert heads == [2100]
    assert sills == [900]


def test_cu76_extracts_independent_rcp_evidence(tmp_path: Path) -> None:
    pdf_file = tmp_path / "sample_rcp.pdf"
    doc = fitz.open()
    p0 = doc.new_page(width=842, height=595)
    p0.insert_text((72, 72), "GROUND FLOOR PLAN SCALE 1:100")
    p1 = doc.new_page(width=842, height=595)
    p1.insert_text(
        (72, 72),
        "REFLECTED CEILING PLAN\n"
        "CEILING @ 2700mm\n"
        "10MM PLASTERBOARD WITH SQUARE SET CORNICE\n"
        "VILLABOARD TO WET AREAS\n"
        "BULKHEAD OVER KITCHEN ISLAND\n",
    )
    doc.save(str(pdf_file))
    doc.close()

    res = extract_rcp_ceiling_evidence(pdf_file)
    assert res["status"] == "EVIDENCED"
    assert res["rcp_page_indices"] == [1]
    assert "plasterboard" in res["materials_evidenced"]
    assert "villaboard" in res["materials_evidenced"]
    assert "square_set" in res["materials_evidenced"]
    assert "bulkhead" in res["features_evidenced"]
    assert 2700 in res["heights_mm"]

    # Non-RCP PDF must cleanly report NOT_PRESENT_IN_SET
    no_rcp = tmp_path / "no_rcp.pdf"
    doc2 = fitz.open()
    doc2.new_page().insert_text((72, 72), "SITE PLAN ONLY")
    doc2.save(str(no_rcp))
    doc2.close()
    res2 = extract_rcp_ceiling_evidence(no_rcp)
    assert res2["status"] == "NOT_PRESENT_IN_SET"
    assert res2["rcp_page_indices"] == []
