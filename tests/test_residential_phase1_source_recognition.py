"""Targeted tests for Phase 1 residential source recognition (AG02-AG05)."""
from __future__ import annotations

import fitz
import pytest

from pb_new_source_modality_router import classify_source_page_modality
from pb_residential_cross_sheet_registration import (
    audit_dimension_chain_authority,
    register_residential_drawing_set,
)
from pb_source_floor_plan_page_scope import (
    FLOOR_PLAN,
    NOT_FLOOR_PLAN,
    _infer_sheet_role,
    classify_source_floor_plan_pages,
)


def _make_title_sheet(doc: fitz.Document, title: str, body_lines: list[str] | None = None) -> None:
    page = doc.new_page(width=842, height=595)
    # Explicit title block in lower-right corner
    page.draw_rect(fitz.Rect(620, 480, 825, 580))
    page.insert_text((630, 505), "DRAWING TITLE:", fontsize=8)
    page.insert_text((630, 525), title, fontsize=11)
    page.insert_text((630, 548), "SCALE 1:100", fontsize=8)
    y = 80
    for line in body_lines or []:
        page.insert_text((80, y), line, fontsize=10)
        y += 18


def test_ag02_differentiates_all_seven_residential_sheet_roles(tmp_path):
    pdf = tmp_path / "residential_set.pdf"
    with fitz.open() as doc:
        _make_title_sheet(doc, "FLOOR PLAN", ["BED 1", "KITCHEN", "SECTION A-A", "2127 STACKER"])
        _make_title_sheet(doc, "ELEVATIONS", ["NORTH ELEVATION", "FSL 68560", "TP 71150", "JL 70660"])
        _make_title_sheet(doc, "SECTION VIEW", ["SECTION A-A", "FSL 68560", "TP 71150", "JL 70660"])
        _make_title_sheet(doc, "ROOF PLAN", ["5 DEG PITCH", "RIDGE"])
        _make_title_sheet(doc, "SLAB PLAN", ["WAFFLE POD SLAB"])
        _make_title_sheet(doc, "ELECTRICAL & LIGHTING PLAN", ["LED DOWNLIGHTS", "GPO"])
        _make_title_sheet(doc, "RETAINING DETAILS", ["TYPICAL RETAINING WALL DETAIL"])
        doc.save(pdf)

    with fitz.open(pdf) as doc:
        scope = classify_source_floor_plan_pages(doc, range(len(doc)), allow_corroborated_ocr_titles=False)
        packet = scope.build_source_set_admission_packet()

    roles = [d.sheet_role for d in scope.decisions]
    assert scope.decisions[0].classification == FLOOR_PLAN
    assert roles[1] == "elevation"
    assert roles[2] == "section"
    assert roles[3] == "roof_plan"
    assert roles[4] == "slab_plan"
    assert roles[5] == "electrical_plan"
    assert roles[6] == "detail"
    assert packet.floor_plan_pages == (0,)
    assert packet.elevation_pages == (1,)
    assert packet.section_pages == (2,)
    assert packet.roof_plan_pages == (3,)
    assert packet.slab_plan_pages == (4,)
    assert packet.electrical_plan_pages == (5,)
    assert packet.setout_or_detail_pages == (6,)


def test_ag02_electrical_plan_title_variants():
    assert _infer_sheet_role(NOT_FLOOR_PLAN, (), is_mixed=False, title="Electrical Plan") == "electrical_plan"
    assert _infer_sheet_role(NOT_FLOOR_PLAN, (), is_mixed=False, title="ELECTRICAL & LIGHTING PLAN") == "electrical_plan"
    assert _infer_sheet_role(NOT_FLOOR_PLAN, (), is_mixed=False, title="LIGHTING AND POWER PLAN") == "electrical_plan"


class _FakeRect:
    def __init__(self, w: float, h: float):
        self.x0, self.y0, self.x1, self.y1 = 0.0, 0.0, w, h

    def get_area(self) -> float:
        return self.x1 * self.y1


class _FakePage:
    def __init__(self, images: list[dict], vector_count: int):
        self.rect = _FakeRect(1000.0, 1000.0)
        self._images = images
        self._vectors = [object()] * vector_count

    def get_image_info(self, xrefs: bool = True):
        return self._images

    def get_drawings(self):
        return self._vectors


def test_ag03_recognizes_native_vector_raster_backed_and_mixed_format():
    vec_page = _FakePage([], 4500)
    vec = classify_source_page_modality(vec_page)
    assert vec.route == "native_vector"
    assert vec.format_kind == "native_vector"

    tiles = [
        {"bbox": (0, 0, 500, 500), "xref": 1},
        {"bbox": (500, 0, 1000, 500), "xref": 2},
        {"bbox": (0, 500, 500, 1000), "xref": 3},
        {"bbox": (500, 500, 1000, 1000), "xref": 4},
    ]
    pure_tiled = classify_source_page_modality(_FakePage(tiles, 20))
    assert pure_tiled.route == "tiled_raster_underlay"
    assert pure_tiled.format_kind == "raster_backed"

    mixed_tiled = classify_source_page_modality(_FakePage(tiles, 1200))
    assert mixed_tiled.route == "tiled_raster_underlay"
    assert mixed_tiled.format_kind == "mixed_format"

    single_scan = classify_source_page_modality(_FakePage([{"bbox": (0, 0, 1000, 1000), "xref": 10}], 15), residential_format_review=True)
    assert single_scan.route == "raster_backed_scan"
    assert single_scan.format_kind == "raster_backed"


def test_ag04_cross_sheet_registration_links_companion_sheets(tmp_path):
    pdf = tmp_path / "house_set.pdf"
    with fitz.open() as doc:
        _make_title_sheet(doc, "FLOOR PLAN", ["FSL 68560", "SECTION A-A", "2127 STACKER"])
        _make_title_sheet(doc, "ELEVATIONS", ["NORTH ELEVATION", "FSL 68560", "TP 71150", "JL 70660", "2127 STACKER"])
        _make_title_sheet(doc, "SECTION VIEW", ["SECTION A-A", "FSL 68560", "TP 71150", "JL 70660"])
        _make_title_sheet(doc, "ELECTRICAL PLAN", ["POWER & LIGHTING"])
        doc.save(pdf)

    reg = register_residential_drawing_set(pdf)
    assert reg["registration_status"] == "REGISTERED"
    links = {lnk["target_page_index"]: lnk for lnk in reg["cross_sheet_links"]}
    assert set(links) == {1, 2, 3}
    assert links[1]["target_role"] == "elevation"
    assert "shared_opening_codes" in links[1]["evidence_basis"]
    assert links[2]["target_role"] == "section"
    assert "shared_section_reference" in links[2]["evidence_basis"]
    assert links[3]["target_role"] == "electrical_plan"


def test_ag05_dimension_authority_authenticates_consensus_and_rejects_unrelated():
    stage = {
        "scale": {"status": "CONSENSUS", "mm_per_pt": 35.2778},
        "figures": [{"value_mm": 3510, "bbox_pdf_pts": [100.0, 100.0, 120.0, 108.0]}],
        "reference_lines": [{"id": "ref-1"}],
    }
    words = [
        (100.0, 100.0, 120.0, 108.0, "3510", 0, 0, 0),
        (50.0, 50.0, 75.0, 58.0, "SETBACK", 1, 0, 0),
        (78.0, 50.0, 98.0, 58.0, "4500", 1, 0, 1),
        (900.0, 900.0, 920.0, 908.0, "1200", 2, 0, 0),
    ]
    audit = audit_dimension_chain_authority(
        2, stage, page_words=words, outer_bounds_pdf_pts=(80.0, 80.0, 400.0, 400.0)
    )
    assert audit.authority_status == "AUTHENTICATED"
    assert audit.authenticated_figure_count == 1
    reasons = {r["text"]: r["reason"] for r in audit.rejected_unrelated_figures}
    assert reasons["4500"] == "unrelated_site_or_setback_dimension"
    assert reasons["1200"] == "outside_structural_footprint_dimension_scope"

    abstained = audit_dimension_chain_authority(2, {"scale": {"status": "UNRESOLVED"}})
    assert abstained.authority_status == "ABSTAINED"


def test_single_scan_recognition_does_not_change_legacy_canonical_route():
    page=_FakePage([{"bbox":(0,0,1000,1000),"xref":10}],15)
    assert classify_source_page_modality(page).route=="native_vector"
    assert classify_source_page_modality(page,residential_format_review=True).route=="raster_backed_scan"
