"""CL05 title-block metadata and CL39 publication-review blockers (synthetic)."""
from pb_residential_title_block import extract_title_block_metadata
from pb_unified_building_takeoff import build_discrepancy_review_checklist

W, H = 1000.0, 700.0


def _words(text, x=800.0, y=650.0):
    out = []
    for i, tok in enumerate(text.split()):
        out.append((x + i * 5.0, y, x + i * 5.0 + 4.0, y + 3.0, tok))
    return out


def test_latest_revision_row_sets_status():
    words = _words("REVISION A 9/02/26 FOR APPROVAL B 1/03/26 PRELIMINARY C 20/07/26 FOR CONSTRUCTION DRAWN BY SHEET NO: A1.2")
    md = extract_title_block_metadata(words, page_width=W, page_height=H)
    assert md["revision"] == "C"
    assert md["issue_status"] == "construction"
    assert md["issue_status_basis"] == "latest_revision_amendment"
    assert md["sheet_number"] == "A1.2"
    assert md["construction_issue"] and not md["non_construction_issue"]


def test_status_field_and_level_title():
    words = _words("Drawing title: GROUND FLOOR PLAN Drawing number: 2/10 Project stage: Preliminary")
    md = extract_title_block_metadata(words, page_width=W, page_height=H)
    assert md["issue_status"] == "preliminary"
    assert md["issue_status_basis"] == "printed_status_field"
    assert md["sheet_number"] == "2/10"
    assert md["level_tag"] == "GROUND"
    assert md["non_construction_issue"]


def test_words_outside_title_block_ignored_and_abstains():
    words = _words("FOR CONSTRUCTION REV C", x=100.0, y=100.0)  # middle of sheet
    md = extract_title_block_metadata(words, page_width=W, page_height=H)
    assert md["status"] == "ABSTAINED" and md["issue_status"] is None


def test_unlabelled_detail_sheet_reference_is_not_sheet_number():
    words = _words("REFER TO REINFORCING DETAIL SHEET 450 CONSTRUCTION PLAN SET")
    md = extract_title_block_metadata(words, page_width=W, page_height=H)
    assert md["sheet_number"] is None and md["issue_status"] == "construction"


def test_checklist_blocks_on_non_construction_issue_and_unverified_scale():
    ev = {
        "title_block": {"non_construction_issue": True, "issue_status": "sales", "issue_status_basis": "x", "revision": None},
        "scale_cross_check": {"status": "UNVERIFIED", "axes": {"width": {"verified": False, "traced_extent_mm": 1.0, "nearest_printed_mm": 2.0}}},
        "space_accounting": {"printed_spaces_without_region": ["LAUNDRY"]},
    }
    cl = build_discrepancy_review_checklist(ev)
    cats = {i["category"] for i in cl["items"]}
    assert {"non_construction_issue_status", "scale_not_verified_against_printed_overalls", "printed_space_without_region"} <= cats
    assert cl["signoff_ready"] is False
    clean = build_discrepancy_review_checklist({"title_block": {"non_construction_issue": False}, "scale_cross_check": {"status": "VERIFIED"}})
    assert clean["signoff_ready"] is True
