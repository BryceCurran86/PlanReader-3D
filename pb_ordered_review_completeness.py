"""Read-only, source-bound completeness report for ordered review candidates."""

from __future__ import annotations

import csv
import io
import math
import re
import unicodedata
from collections import Counter
from collections.abc import Mapping
from xml.sax.saxutils import escape


def explain_processing_abstention(reason) -> str:
    code = str(reason or "No reason recorded by the producer.")
    if code == "outlined_vector_scale_conflicting_dimension_chains":
        return (f"{code}: Different dimension chains support conflicting scales. "
                "Identify the drawing viewport for each chain and confirm its scale before measuring.")
    return code


def build_ordered_completeness_report(report: Mapping, source_sha256: str, *, source_name: str = "") -> dict:
    """Describe candidate schedules without promoting them to take-off authority."""
    if not isinstance(source_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", source_sha256):
        raise ValueError("Invalid source SHA-256.")
    if not isinstance(source_name, str):
        raise ValueError("Invalid source name.")
    if (not isinstance(report, Mapping) or report.get("source_sha256") != source_sha256
            or report.get("quantity_authorized") is not False
            or report.get("commercial_publishable") is not False
            or not isinstance(report.get("pages"), list)):
        raise ValueError("Completeness report source or authority mismatch.")

    pages = report["pages"]
    indexes = []
    for page in pages:
        if not isinstance(page, Mapping) or type(page.get("page_index")) is not int or page["page_index"] < 0:
            raise ValueError("Invalid review page identity.")
        indexes.append(page["page_index"])
    repeated = {index for index, count in Counter(indexes).items() if count > 1}
    seen_plans = set()
    rows = []
    issues = [
        {"page": "", "category": "scope_unverified",
         "detail": "The complete drawing set and applicable trade and item inventory have not been independently established."},
        {"page": "", "category": "quantity_authority_unverified",
         "detail": "Ordered review quantities are candidates, not authenticated or commercial take-off quantities."},
        {"page": "", "category": "physical_identity_unreconciled",
         "detail": "Candidate rows may describe the same physical work across pages, levels or trades; do not add them together."},
    ]
    selection = report.get("page_selection", [])
    if not isinstance(selection, list):
        raise ValueError("Invalid source page selection.")
    seen_scope = set()
    for selected_page in selection:
        if (not isinstance(selected_page, Mapping) or type(selected_page.get("page_index")) is not int
                or selected_page["page_index"] < 0 or not isinstance(selected_page.get("classification"), str)
                or not selected_page["classification"]):
            raise ValueError("Invalid source page classification.")
        index = selected_page["page_index"]
        classification = selected_page["classification"]
        if (index, classification) in seen_scope:
            continue
        seen_scope.add((index, classification))
        if classification == "unproven":
            issues.append({"page": str(index + 1), "category": "source_page_role_unproven",
                           "detail": "The page role was not established; applicable work and its evidence remain unknown."})
        elif classification == "not_floor_plan":
            issues.append({"page": str(index + 1), "category": "non_floor_trade_coverage_unverified",
                           "detail": "This page is classified as a non-floor-plan sheet; its applicable trade evidence "
                                     "is not independently reconciled in this report."})
        elif classification == "floor_plan" and index not in indexes:
            issues.append({"page": str(index + 1), "category": "floor_plan_review_unavailable",
                           "detail": "A page classified as a floor plan has no review result."})
    if not pages:
        issues.append({"page": "", "category": "no_reviewed_pages",
                       "detail": "No floor-plan review result was produced; applicable items remain unknown."})
    for page in pages:
        index = page["page_index"]
        page_label = str(index + 1)
        if index in repeated:
            plan = page.get("plan_on_sheet")
            if not isinstance(plan, Mapping) or type(plan.get("number")) is not int or plan["number"] < 1:
                raise ValueError("Repeated PDF page lacks a unique plan identity.")
            identity = (index, plan["number"])
            if identity in seen_plans:
                raise ValueError("Duplicate plan identity on PDF page.")
            seen_plans.add(identity)
            page_label += f", plan {plan['number']}"
        if page.get("status") == "ABSTAINED":
            issues.append({"page": page_label, "category": "processing_abstained",
                           "detail": explain_processing_abstention(page.get("reason"))})
            continue
        if page.get("status") != "CANDIDATE":
            raise ValueError("Unexpected review page status.")
        if page.get("native_route_abstained_reason"):
            issues.append({"page": page_label, "category": "native_route_abstained",
                           "detail": str(page["native_route_abstained_reason"])})
        if page.get("review_only"):
            issues.append({"page": page_label, "category": "geometry_review_only",
                           "detail": f"Route: {page.get('trace_method') or 'review candidate'}. "
                                     + str(page.get("reason") or "Physical geometry is not authenticated.")})
        evidence = page.get("residential_review")
        if evidence is not None and not isinstance(evidence, Mapping):
            raise ValueError("Invalid candidate evidence.")
        if evidence is None or evidence.get("status") == "ABSTAINED":
            reason = evidence.get("reason") if evidence is not None else None
            issues.append({"page": page_label, "category": "candidate_evidence_unavailable",
                           "detail": str(reason or "No candidate schedule evidence was produced.")})
            continue
        if evidence.get("source_sha256", source_sha256) != source_sha256 or evidence.get("page_index", index) != index:
            raise ValueError("Candidate evidence source or page mismatch.")
        if evidence.get("quantity_authorized", False) is not False or evidence.get("commercial_publishable", False) is not False:
            raise ValueError("Candidate evidence authority mismatch.")
        checklist = evidence.get("discrepancy_review_checklist")
        if checklist is None:
            checklist = {}
        if not isinstance(checklist, Mapping) or not isinstance(checklist.get("items", []), list):
            raise ValueError("Invalid discrepancy checklist.")
        for issue in checklist.get("items", []):
            if not isinstance(issue, Mapping):
                raise ValueError("Invalid discrepancy item.")
            issues.append({"page": page_label, "category": str(issue.get("category") or "review"),
                           "detail": "Automated review observation, not independently verified: "
                                     + str(issue.get("detail") or "No detail recorded.")})
        takeoff = evidence.get("unified_nine_trade_takeoff")
        if takeoff is None:
            takeoff = {}
        if not isinstance(takeoff, Mapping):
            raise ValueError("Invalid candidate take-off.")
        if takeoff.get("quantity_authorized", False) is not False or takeoff.get("commercial_publishable", False) is not False:
            raise ValueError("Candidate take-off authority mismatch.")
        schedule = takeoff.get("schedule")
        if schedule is None:
            issues.append({"page": page_label, "category": "candidate_schedule_unavailable",
                           "detail": "No candidate schedule was produced for this page."})
            continue
        if (not isinstance(schedule, Mapping) or schedule.get("quantity_authorized") is not False
                or schedule.get("commercial_publishable") is not False
                or not isinstance(schedule.get("rows"), list)):
            raise ValueError("Invalid candidate schedule or authority.")
        checks = schedule.get("checks", [])
        if not isinstance(checks, list):
            raise ValueError("Invalid candidate schedule checks.")
        for check in checks:
            if not isinstance(check, Mapping) or type(check.get("passed")) is not bool:
                raise ValueError("Invalid candidate schedule check.")
            if not check["passed"]:
                issues.append({"page": page_label, "category": "candidate_schedule_check_failed",
                               "detail": str(check.get("check") or "Unnamed candidate schedule check failed.")})
        if schedule.get("storeys_may_overlap"):
            issues.append({"page": page_label, "category": "storeys_may_overlap",
                           "detail": "Candidate quantities may overlap between storeys; do not sum them."})
        keys = set()
        for row in schedule["rows"]:
            if not isinstance(row, Mapping) or not isinstance(row.get("key"), str) or not row["key"]:
                raise ValueError("Candidate row lacks a schedule identity.")
            if row["key"] in keys:
                raise ValueError("Duplicate candidate schedule identity on a plan.")
            keys.add(row["key"])
            quantity = row.get("quantity")
            if quantity is not None:
                try:
                    valid_quantity = (not isinstance(quantity, bool) and isinstance(quantity, (int, float))
                                      and math.isfinite(quantity))
                except OverflowError as exc:
                    raise ValueError("Invalid candidate quantity.") from exc
                if not valid_quantity:
                    raise ValueError("Invalid candidate quantity.")
            trades = row.get("trades", [])
            if not isinstance(trades, list) or not all(isinstance(trade, str) for trade in trades):
                raise ValueError("Invalid candidate trades.")
            rows.append({"page": page_label, "key": row["key"], "section": str(row.get("section") or ""),
                         "item": str(row.get("item") or ""), "quantity": quantity,
                         "unit": str(row.get("unit") or ""), "trades": ", ".join(trades),
                         "kind": str(row.get("kind") or ""), "of": str(row.get("of") or ""),
                         "producer_status": str(row.get("status") or ""),
                         "note": str(row.get("note") or "")})
            if quantity is None:
                issues.append({"page": page_label, "category": "candidate_quantity_unresolved",
                               "detail": f"{row.get('item') or row['key']}: "
                                         + str(row.get("note") or "Quantity not established by the candidate producer.")})
    return {"source_sha256": source_sha256, "source_name": source_name,
            "status": "EXCLUDED - INCOMPLETE OR UNVERIFIED",
            "quantity_authorized": False, "commercial_publishable": False,
            "candidates": rows, "issues": issues}


def _spreadsheet_safe(value):
    if isinstance(value, str):
        index = 0
        while index < len(value) and (value[index].isspace() or unicodedata.category(value[index]) in ("Cc", "Cf")):
            index += 1
        if value[index:index + 1] in ("=", "+", "-", "@"):
            return "'" + value
    return value


def _pdf_text(value):
    text = str(value)
    return escape("".join(
        char if ord(char) in (9, 10, 13) or 32 <= ord(char) <= 0xD7FF or 0xE000 <= ord(char) <= 0xFFFD
        or 0x10000 <= ord(char) <= 0x10FFFF else f"\\u{ord(char):04x}"
        for char in text
    ))


def ordered_completeness_csv(report: Mapping) -> str:
    """One CSV with explicit candidate and issue record types; no totals."""
    output = io.StringIO(newline="")
    columns = ("record_type", "source_name", "source_sha256", "set_status", "page", "key", "section", "item",
               "quantity", "unit", "trades", "kind", "of", "producer_status", "note", "category", "detail")
    writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    common = {"source_name": report["source_name"], "source_sha256": report["source_sha256"],
              "set_status": report["status"]}
    for kind, entries in (("REVIEW_ONLY_CANDIDATE", report["candidates"]), ("UNRESOLVED", report["issues"])):
        for entry in entries:
            writer.writerow({key: _spreadsheet_safe(value)
                             for key, value in {**common, "record_type": kind, **entry}.items()})
    return output.getvalue()


def ordered_completeness_pdf(report: Mapping) -> bytes:
    """Printable review report with the same candidate and issue records."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    output = io.BytesIO()
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(output, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm)
    story = [Paragraph("PlanReader - review-only completeness report", styles["Title"])]
    for text in (report["status"], f"Source: {report['source_name']}", f"Source SHA-256: {report['source_sha256']}",
                 "No candidate is an authorised take-off quantity. Page rows are not building totals."):
        story.append(Paragraph(_pdf_text(text), styles["BodyText"]))
    story.extend([Spacer(1, 5 * mm), Paragraph("Unresolved evidence and processing", styles["Heading2"])])
    for issue in report["issues"]:
        text = f"Page {issue['page'] or 'set'} | {issue['category']}: {issue['detail']}"
        story.append(Paragraph(_pdf_text(text), styles["BodyText"]))
        story.append(Spacer(1, 2 * mm))
    story.append(Paragraph("Review-only candidates", styles["Heading2"]))
    if not report["candidates"]:
        story.append(Paragraph("No candidate schedule rows produced; this does not establish zero items.", styles["BodyText"]))
    for row in report["candidates"]:
        quantity = "unresolved" if row["quantity"] is None else str(row["quantity"])
        text = (f"Page {row['page']} | {row['section']} | {row['item']} [{row['key']}] | "
                f"{quantity} {row['unit']} | {row['trades']} | kind: {row['kind']} | "
                f"of: {row['of']} | producer status: {row['producer_status']} | {row['note']}")
        story.append(Paragraph(_pdf_text(text), styles["BodyText"]))
        story.append(Spacer(1, 2 * mm))
    doc.build(story)
    return output.getvalue()
