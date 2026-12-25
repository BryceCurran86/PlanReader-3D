import csv
import io
from copy import deepcopy

import fitz
import pytest

from pb_ordered_review_completeness import (
    build_ordered_completeness_report,
    ordered_completeness_csv,
    ordered_completeness_pdf,
)


SHA = "a" * 64


def review():
    return {
        "source_sha256": SHA, "quantity_authorized": False, "commercial_publishable": False,
        "page_selection": [{"page_index": 0, "classification": "floor_plan"},
                           {"page_index": 2, "classification": "unproven"},
                           {"page_index": 3, "classification": "floor_plan"}],
        "pages": [
            {"page_index": 0, "status": "CANDIDATE", "review_only": True,
             "trace_method": "outlined_vector_cad_review",
             "native_route_abstained_reason": "new_trace_native_page_frame_unresolved",
             "residential_review": {
                "source_sha256": SHA, "page_index": 0,
                "discrepancy_review_checklist": {"items": [
                    {"category": "scale_not_verified", "detail": "Dimension chain unverified."},
                ]},
                "unified_nine_trade_takeoff": {"schedule": {
                    "quantity_authorized": False, "commercial_publishable": False,
                    "rows": [
                        {"key": "floor", "section": "Floors", "item": "=candidate", "quantity": 12.5,
                         "unit": "m2", "trades": ["Flooring"], "kind": "total", "status": "Measured"},
                        {"key": "walls", "section": "Walls", "item": "Wall surface", "quantity": None,
                         "unit": "m2", "trades": ["Painting"], "kind": "total", "note": "Height unverified"},
                    ],
                }},
            }},
            {"page_index": 1, "status": "ABSTAINED", "reason": "source_route_unsupported"},
        ],
    }


def test_exclusion_candidates_and_processing_reasons_are_preserved_in_all_outputs():
    report = build_ordered_completeness_report(review(), SHA)
    assert report["status"].startswith("EXCLUDED")
    assert report["quantity_authorized"] is False
    assert report["candidates"][0]["producer_status"] == "Measured"
    assert report["candidates"][0]["quantity"] == 12.5
    assert report["candidates"][1]["quantity"] is None
    assert any(i["category"] == "processing_abstained" and i["page"] == "2" for i in report["issues"])
    assert any(i["category"] == "candidate_quantity_unresolved" and "Height unverified" in i["detail"]
               for i in report["issues"])
    assert any(i["category"] == "scale_not_verified" and "not independently verified" in i["detail"]
               for i in report["issues"])
    assert any(i["category"] == "native_route_abstained" and "frame_unresolved" in i["detail"]
               for i in report["issues"])
    assert any(i["category"] == "source_page_role_unproven" and i["page"] == "3" for i in report["issues"])
    assert any(i["category"] == "floor_plan_review_unavailable" and i["page"] == "4" for i in report["issues"])
    assert any(i["category"] == "physical_identity_unreconciled" and "do not add" in i["detail"]
               for i in report["issues"])

    records = list(csv.DictReader(io.StringIO(ordered_completeness_csv(report))))
    assert records[0]["record_type"] == "REVIEW_ONLY_CANDIDATE"
    assert records[0]["item"] == "'=candidate"
    assert records[1]["quantity"] == ""
    assert any(r["category"] == "processing_abstained" for r in records)
    assert any(r["category"] == "physical_identity_unreconciled" for r in records)
    with fitz.open(stream=ordered_completeness_pdf(report), filetype="pdf") as pdf:
        text = "\n".join(page.get_text() for page in pdf)
    assert SHA in text
    assert "=candidate" in text
    assert "Height unverified" in text
    assert "source_route_unsupported" in text
    assert "new_trace_native_page_frame_unresolved" in text
    assert "source_page_role_unproven" in text
    assert "physical_identity_unreconciled" in text
    assert "EXCLUDED" in text


@pytest.mark.parametrize("value", ["=1+1", " \t+cmd", "\r@cmd", "-2+3", "\ufeff=1+1"])
def test_spreadsheet_formula_text_is_neutralised(value):
    source = review()
    source["pages"][0]["residential_review"]["discrepancy_review_checklist"]["items"][0]["category"] = value
    report = build_ordered_completeness_report(source, SHA)
    records = list(csv.DictReader(io.StringIO(ordered_completeness_csv(report))))
    assert any(row["category"] == "'" + value for row in records)


def test_failed_checks_and_untrusted_pdf_text_remain_visible():
    source = review()
    schedule = source["pages"][0]["residential_review"]["unified_nine_trade_takeoff"]["schedule"]
    schedule["checks"] = [{"passed": False, "check": "Overlapping rooms"}]
    schedule["storeys_may_overlap"] = True
    schedule["rows"][0]["item"] = "Broken \x00 <tag>"
    report = build_ordered_completeness_report(source, SHA)
    assert any(i["category"] == "candidate_schedule_check_failed" for i in report["issues"])
    assert any(i["category"] == "storeys_may_overlap" for i in report["issues"])
    with fitz.open(stream=ordered_completeness_pdf(report), filetype="pdf") as pdf:
        text = "\n".join(page.get_text() for page in pdf)
    assert r"\u0000" in text
    assert "<tag>" in text


def test_source_and_malformed_records_fail_closed():
    source = review()
    with pytest.raises(ValueError, match="source"):
        build_ordered_completeness_report(source, "b" * 64)
    source["pages"][0]["residential_review"]["page_index"] = 1
    with pytest.raises(ValueError, match="source or page"):
        build_ordered_completeness_report(source, SHA)
    source = review()
    source["pages"][0]["residential_review"]["unified_nine_trade_takeoff"]["schedule"]["rows"][0]["quantity"] = float("nan")
    with pytest.raises(ValueError, match="quantity"):
        build_ordered_completeness_report(source, SHA)
    source = review()
    schedule = source["pages"][0]["residential_review"]["unified_nine_trade_takeoff"]["schedule"]
    schedule["commercial_publishable"] = True
    with pytest.raises(ValueError, match="authority"):
        build_ordered_completeness_report(source, SHA)


@pytest.mark.parametrize("field", ["residential_review", "discrepancy_review_checklist", "unified_nine_trade_takeoff"])
def test_malformed_evidence_is_not_reported_as_merely_unavailable(field):
    source = review()
    page = source["pages"][0]
    if field == "residential_review":
        page[field] = []
    else:
        page["residential_review"][field] = []
    with pytest.raises(ValueError, match="Invalid"):
        build_ordered_completeness_report(source, SHA)


def test_unrepresentably_large_quantity_is_rejected():
    source = review()
    source["pages"][0]["residential_review"]["unified_nine_trade_takeoff"]["schedule"]["rows"][0]["quantity"] = 10 ** 400
    with pytest.raises(ValueError, match="Invalid candidate quantity"):
        build_ordered_completeness_report(source, SHA)


def test_duplicate_ids_fail_but_separately_identified_plans_are_not_summed():
    source = review()
    page = source["pages"][0]
    duplicate = deepcopy(page)
    source["pages"] = [page, duplicate]
    with pytest.raises(ValueError, match="plan identity"):
        build_ordered_completeness_report(source, SHA)
    page["plan_on_sheet"] = {"number": 1}
    duplicate["plan_on_sheet"] = {"number": 2}
    report = build_ordered_completeness_report(source, SHA)
    assert [row["page"] for row in report["candidates"]] == ["1, plan 1", "1, plan 1", "1, plan 2", "1, plan 2"]
    schedule = page["residential_review"]["unified_nine_trade_takeoff"]["schedule"]
    schedule["rows"].append(deepcopy(schedule["rows"][0]))
    with pytest.raises(ValueError, match="Duplicate candidate"):
        build_ordered_completeness_report(source, SHA)


def test_no_pages_is_unknown_not_zero():
    source = review()
    source["pages"] = []
    report = build_ordered_completeness_report(source, SHA)
    assert not report["candidates"]
    assert any(issue["category"] == "no_reviewed_pages" for issue in report["issues"])


def test_non_floor_page_trade_coverage_is_unverified_in_exports():
    source = review()
    source["page_selection"].extend([
        {"page_index": 4, "classification": "not_floor_plan", "selected": False},
        {"page_index": 4, "classification": "not_floor_plan", "selected": False},
    ])
    report = build_ordered_completeness_report(source, SHA)
    holds = [issue for issue in report["issues"] if issue["category"] == "non_floor_trade_coverage_unverified"]
    assert len(holds) == 1
    assert holds[0]["page"] == "5"
    assert "not independently reconciled" in holds[0]["detail"]
    records = list(csv.DictReader(io.StringIO(ordered_completeness_csv(report))))
    assert any(row["category"] == "non_floor_trade_coverage_unverified" and row["page"] == "5"
               for row in records)
    with fitz.open(stream=ordered_completeness_pdf(report), filetype="pdf") as pdf:
        text = "\n".join(page.get_text() for page in pdf)
    assert "non_floor_trade_coverage_unverified" in text
    assert "not independently reconciled" in text


def test_scale_conflict_explains_the_abstention_in_exports():
    source = review()
    source["pages"][1]["reason"] = "outlined_vector_scale_conflicting_dimension_chains"
    report = build_ordered_completeness_report(source, SHA)
    record = next(row for row in csv.DictReader(io.StringIO(ordered_completeness_csv(report)))
                  if row["category"] == "processing_abstained")
    assert "outlined_vector_scale_conflicting_dimension_chains" in record["detail"]
    assert "conflicting scales" in record["detail"]
    with fitz.open(stream=ordered_completeness_pdf(report), filetype="pdf") as pdf:
        text = "\n".join(page.get_text() for page in pdf)
    assert "conflicting scales" in text
