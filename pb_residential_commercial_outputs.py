"""Phase C (T61-T66) Residential Commercial Quoting, Trade RFQ Packs, Formula Excel BOQ & Accounting Exports:
- T61: Branded Client Quotation PDF generator (reportlab, custom logo/ABN/licence/terms, zero third-party branding)
- T62: Subcontractor RFQ & Purchase Order split packs (ZIP of trade-specific PDFs + CSVs)
- T63: Formula-driven multi-tab Excel (.xlsx) BOQ workbook (openpyxl, live =SUM/=D*F formulas)
- T64: Visual Audit & Evidence Pack PDF (colour-coded overlay + locked SHAs + room/opening audit)
- T65: Finish Options & Client Variations comparison manager (side-by-side AUD deltas)
- T66: Accounting & construction software export connectors (Xero, MYOB, Buildxact, SimPRO)
"""
from __future__ import annotations

import csv
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from datetime import datetime, timezone
import io
import json
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from xml.sax.saxutils import escape
import zipfile

from pb_region import costing_in_local_units, current, heading, measure, page_size, say, tax_rate

COMMERCIAL_OUTPUTS_SCHEMA_VERSION = "1.0.0"

_TRADE_PACK_MAP: dict[str, tuple[str, ...]] = {
    "Concretor": ("slab", "concrete", "footing", "setdown"),
    "Carpenter_Framing": ("framing", "wall_plate", "lintel", "stud", "skirting", "architrave", "door", "truss"),
    "Roofer": ("roof", "fascia", "gutter", "downpipe", "ridge", "hip", "valley", "gable", "sarking", "soffit"),
    "Plasterer": ("plaster", "ceiling", "cornice", "square_set", "shadowline", "bulkhead"),
    "Waterproofer": ("waterproof", "waterstop"),
    "Tiler": ("tile", "tiling", "splashback"),
    "Painter": ("paint", "enamel", "sealer"),
    "Flooring": ("vinyl", "timber_floor", "carpet", "epoxy", "flooring"),
    "Cabinetmaker": ("cabinet", "joinery", "benchtop", "vanity"),
    "Plumber": ("plumb", "tap", "toilet", "basin", "shower", "hot_water", "waste"),
    "Electrician": ("elec", "downlight", "gpo", "fan", "data", "air_con"),
    "Insulator": ("insulation", "batt"),
    "Windows_Glazier": ("window", "glazing", "flyscreen"),
}


def _classify_line_to_trade_pack(rate_key: str, item_name: str) -> str:
    hay = f"{rate_key} {item_name}".lower()
    for pack_name, kws in _TRADE_PACK_MAP.items():
        if any(k in hay for k in kws):
            return pack_name
    return "General_Builder"


# ---------------------------------------------------------------------------
# T61: Branded Client Quotation PDF generator (reportlab)
# ---------------------------------------------------------------------------
def _cash(amount: float) -> str:
    return f"{current().symbol}{amount:,.2f}"


def generate_client_quote_pdf(
    live_costing: Mapping[str, Any],
    *,
    project_meta: Mapping[str, Any],
    company_profile: Optional[Mapping[str, Any]] = None,
    signoff: Optional[Mapping[str, Any]] = None,
    scope: Optional[Mapping[str, Sequence[str]]] = None,
    unresolved: int = 0,
) -> bytes:
    """Generate a clean, branded customer-ready residential Quotation PDF (zero third-party names)."""
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    live_costing = costing_in_local_units(live_costing)
    comp = dict(company_profile or {})
    company_name = str(comp.get("company_name") or "PlanReader Estimating").strip()
    abn = str(comp.get("company_abn") or "").strip()
    licence = str(comp.get("company_licence") or "").strip()
    phone = str(comp.get("company_phone") or "").strip()
    email = str(comp.get("company_email") or "").strip()
    terms = str(comp.get("company_terms") or "Quote valid for 30 days. Subject to site inspection and final engineering.").strip()
    logo_path = comp.get("logo_path")

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=page_size(), leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm, bottomMargin=16 * mm)
    styles = getSampleStyleSheet()
    title_st = ParagraphStyle("QuoteTitle", parent=styles["Heading1"], fontSize=18, textColor=colors.HexColor("#1b2a38"), spaceAfter=4)
    sub_st = ParagraphStyle("QuoteSub", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#4f5d6b"))
    h2_st = ParagraphStyle("QuoteH2", parent=styles["Heading2"], fontSize=12, textColor=colors.HexColor("#1b2a38"), spaceBefore=10, spaceAfter=4)
    body_st = ParagraphStyle("QuoteBody", parent=styles["Normal"], fontSize=8.5, leading=12)

    head_st = ParagraphStyle("QuoteHead", parent=body_st, fontName="Helvetica-Bold", fontSize=8, textColor=colors.white, alignment=2)

    story: list[Any] = []
    if logo_path and Path(str(logo_path)).is_file():
        try:
            story.append(RLImage(str(logo_path), width=38 * mm, height=14 * mm, kind="proportional"))
            story.append(Spacer(1, 3 * mm))
        except Exception:
            pass

    story.append(Paragraph(company_name, title_st))
    meta_bits = [b for b in (f"{current().business_number}: {abn}" if abn else "", f"Licence: {licence}" if licence else "", phone, email) if b]
    if meta_bits:
        story.append(Paragraph(" · ".join(meta_bits), sub_st))
    story.append(Spacer(1, 4 * mm))

    # A sign-off never turns lines that are still to be confirmed into a firm price, and looking a page over is not a sign-off.
    signed = bool((signoff or {}).get("approved_for_quote"))
    open_items = int(unresolved or 0) > 0 or any(ln.get("check_first") for ln in live_costing.get("lines") or ())
    approved = signed and not open_items and not (signoff or {}).get("acknowledgement_only")
    status_banner = ("APPROVED FOR CLIENT QUOTATION" if approved else
                     "PROVISIONAL ESTIMATE — ITEMS STILL TO BE CONFIRMED" if open_items else
                     "PROVISIONAL ESTIMATE — LOOKED OVER BY ESTIMATOR" if signed else "PROVISIONAL ESTIMATE — ESTIMATOR REVIEW ONLY")
    proj_name = str(project_meta.get("project_name") or project_meta.get("job_no") or "Residential Project")
    client_name = str(project_meta.get("client_name") or "Homeowner / Builder")
    site_addr = str(project_meta.get("site_address") or "Per Architectural Drawings")
    quote_date = datetime.now(timezone.utc).strftime("%d %b %Y")

    hdr_table = Table(
        [
            ["Project:", proj_name, "Date:", quote_date],
            ["Client:", client_name, "Status:", Paragraph(status_banner, body_st)],
            ["Site Address:", site_addr, "Source SHA:", str(project_meta.get("source_sha256") or "")[:16]],
        ],
        colWidths=[26 * mm, 76 * mm, 24 * mm, 52 * mm],
    )
    hdr_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f4f6f8")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d0d7de")),
        ("PADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(hdr_table)
    story.append(Spacer(1, 5 * mm))
    story.append(Paragraph("Schedule of Measured Trade Works", h2_st))

    rows: list[list[Any]] = [["Trade / Item", "Qty", "Unit", say("Rate (AUD)"), Paragraph(say("Total Ex GST"), head_st)]]
    review_rows: list[int] = []
    for ln in live_costing.get("lines") or ():
        qty = float(ln.get("effective_quantity") or ln.get("quantity") or 0.0)  # as priced, with its waste
        if qty <= 0:
            continue
        rows.append([
            Paragraph(escape(say(str(ln.get("item") or ln.get("rate_key") or ""))), body_st),
            f"{qty:,.2f}",
            str(ln.get("unit") or ""),
            _cash(float(ln.get('unit_rate') or 0.0)),
            _cash(float(ln.get('line_total') or 0.0)),
        ])
        if ln.get("check_first"):
            review_rows.append(len(rows))
            rows.append([Paragraph(f"Check first: {escape(say(str(ln['check_first'])))}", body_st), "", "", "", ""])

    tbl = Table(rows, colWidths=[92 * mm, 18 * mm, 16 * mm, 24 * mm, 28 * mm], repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1b2a38")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f9fafb")]),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d8dee4")),
        ("PADDING", (0, 0), (-1, -1), 3.5),
        *[("SPAN", (0, index), (-1, index)) for index in review_rows],
    ]))
    story.append(tbl)
    story.append(Spacer(1, 5 * mm))

    sub_ex = float(live_costing.get("subtotal_ex_gst") or 0.0)
    margin_amt = float(live_costing.get("margin_amount") or 0.0)
    gst_amt = float(live_costing.get("gst_amount") or 0.0)
    grand = float(live_costing.get("grand_total_inc_gst") or 0.0)
    totals = Table(
        [
            [say("Subtotal (Ex GST)"), _cash(sub_ex)],
            [f"Builder Margin ({float(live_costing.get('margin_pct') or 0.0):.1f}%)", _cash(margin_amt)],
            [say(f"GST ({tax_rate(live_costing.get('gst_pct')):.4g}%)") if current().code != "AU" else f"GST ({tax_rate(live_costing.get('gst_pct')):.1f}%)", _cash(gst_amt)],
            [say("GRAND TOTAL (INC GST · AUD)"), _cash(grand)],
        ],
        colWidths=[136 * mm, 42 * mm],
    )
    totals.setStyle(TableStyle([
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#e7f0f7")),
        ("FONTSIZE", (0, 0), (-1, -2), 9),
        ("FONTSIZE", (0, -1), (-1, -1), 10.5),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#b8c4d0")),
        ("PADDING", (0, 0), (-1, -1), 4.5),
    ]))
    story.append(totals)
    story.append(Spacer(1, 5 * mm))

    for heading, key in (("What is included", "inclusions"), ("Allowances, to be confirmed", "allowances"), ("What is not included", "exclusions")):
        if (scope or {}).get(key):
            story.append(Paragraph(heading, h2_st))
            story.append(Paragraph("<br/>".join(f"\u2022 {escape(say(str(x)))}" for x in scope[key]), body_st))
    story.append(Paragraph("Standard Progress Payment Stages", h2_st))
    stages = Table(
        [
            ["Stage", "%", say("Amount (Inc GST)")],
            ["1. Deposit", "5%", _cash(grand * 0.05)],
            ["2. Base / Slab Stage", "15%", _cash(grand * 0.15)],
            ["3. Frame Stage", "20%", _cash(grand * 0.20)],
            ["4. Enclosed / Lock-up Stage", "35%", _cash(grand * 0.35)],
            ["5. Fixing Stage", "15%", _cash(grand * 0.15)],
            ["6. Practical Completion", "10%", _cash(grand * 0.10)],
        ],
        colWidths=[116 * mm, 20 * mm, 42 * mm],
    )
    stages.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2f6")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d0d7de")),
        ("PADDING", (0, 0), (-1, -1), 3.5),
    ]))
    story.append(stages)
    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("Terms & Conditions", h2_st))
    story.append(Paragraph(terms, body_st))
    if approved:
        story.append(Spacer(1, 3 * mm))
        story.append(Paragraph(
            f"Estimator Sign-Off: {signoff.get('estimator_name')} · {signoff.get('signed_at')} · Digest: {str(signoff.get('signoff_digest') or '')[:16]}",
            sub_st,
        ))
    doc.build(story)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# T62: Subcontractor RFQ & Purchase Order split packs (ZIP of PDFs + CSVs)
# ---------------------------------------------------------------------------
def generate_subcontractor_rfq_packs(
    live_costing: Mapping[str, Any],
    *,
    purchasing_packs: Optional[Mapping[str, Any]] = None,
    project_meta: Mapping[str, Any],
    company_profile: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Split measured lines into trade-specific subcontractor RFQ/PO packages (ZIP of PDFs + CSVs)."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for ln in live_costing.get("lines") or ():
        qty = float(ln.get("quantity") or 0.0)
        if qty <= 0:
            continue
        pack_name = _classify_line_to_trade_pack(str(ln.get("rate_key") or ""), str(ln.get("item") or ""))
        grouped.setdefault(pack_name, []).append(dict(ln))

    zbuf = io.BytesIO()
    pack_summaries: list[dict[str, Any]] = []
    with zipfile.ZipFile(zbuf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for trade_name in sorted(grouped):
            lines = grouped[trade_name]
            sub_total = round(sum(float(x.get("line_total") or 0.0) for x in lines), 2)
            # CSV for subcontractor pricing return (blank Subbie Rate column for RFQ)
            cbuf = io.StringIO()
            writer = csv.writer(cbuf)
            writer.writerow(["Trade Package", "Item", "Quantity", "Unit", "Estimator Budget Rate", "Subcontractor Quote Rate", "Notes"])
            for ln in lines:
                writer.writerow([trade_name, ln.get("item"), ln.get("quantity"), ln.get("unit"), ln.get("unit_rate"), "", ln.get("rate_key")])
            zf.writestr(f"{trade_name}_RFQ.csv", cbuf.getvalue().encode("utf-8"))

            # Mini trade-only PDF
            mini_cost = {
                "lines": lines,
                "subtotal_ex_gst": sub_total,
                "margin_pct": 0.0,
                "margin_amount": 0.0,
                "gst_pct": current().tax_percent,
                "gst_amount": round(sub_total * 0.10, 2),
                "grand_total_inc_gst": round(sub_total * 1.10, 2),
            }
            pdf_bytes = generate_client_quote_pdf(
                mini_cost,
                project_meta={**dict(project_meta), "project_name": f"{project_meta.get('project_name', 'Project')} — {trade_name} RFQ"},
                company_profile=company_profile,
            )
            zf.writestr(f"{trade_name}_RFQ.pdf", pdf_bytes)
            pack_summaries.append({
                "trade_package": trade_name,
                "line_count": len(lines),
                "budget_ex_gst": sub_total,
            })

        if purchasing_packs and purchasing_packs.get("packs"):
            pbuf = io.StringIO()
            pw = csv.writer(pbuf)
            pw.writerow(["Trade", "Product", "Net Qty", "Waste %", "Order Packs", "Pack Unit", "How sure"])
            for pk in purchasing_packs["packs"]:
                pw.writerow([pk["trade"], pk["product"], pk["net_qty"], pk["waste_pct"], pk["order_packs"], pk["pack_unit"], pk.get("status", "")])
            for pk in purchasing_packs.get("not_ordered") or ():
                pw.writerow([pk["trade"], pk["product"], "", "", "", "", say("Not ordered. " + pk["why"])])
            zf.writestr("Material_Purchasing_Packs.csv", pbuf.getvalue().encode("utf-8"))

    return {
        "schema_version": COMMERCIAL_OUTPUTS_SCHEMA_VERSION,
        "trade_package_count": len(pack_summaries),
        "packages": pack_summaries,
        "zip_bytes": zbuf.getvalue(),
    }


# ---------------------------------------------------------------------------
# T63: Formula-driven multi-tab Excel (.xlsx) BOQ workbook (openpyxl)
# ---------------------------------------------------------------------------
def export_formula_boq_xlsx(
    nine_trade: Mapping[str, Any],
    live_costing: Mapping[str, Any],
    *,
    purchasing_packs: Optional[Mapping[str, Any]] = None,
    hardware_schedule: Optional[Mapping[str, Any]] = None,
    project_meta: Optional[Mapping[str, Any]] = None,
) -> bytes:
    """Export a multi-tab Excel BOQ workbook with live Excel formulas (zero static total strings)."""
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = openpyxl.Workbook()
    live_costing = costing_in_local_units(live_costing)
    cash = f'{current().symbol}#,##0.00'
    hdr_fill = PatternFill("solid", fgColor="1B2A38")
    hdr_font = Font(bold=True, color="FFFFFF")
    bold_font = Font(bold=True)

    # Sheet 1: Executive Summary (formulas referencing Sheet 2 'Trade Costing')
    ws_sum = wb.active
    ws_sum.title = "Executive Summary"
    meta = dict(project_meta or {})
    ws_sum["A1"] = "PlanReader 3D — Residential Construction BOQ & Estimate"
    ws_sum["A1"].font = Font(bold=True, size=14)
    ws_sum["A2"] = "Project:"
    ws_sum["B2"] = str(meta.get("project_name") or "Residential Plan")
    ws_sum["A3"] = "Source SHA-256:"
    ws_sum["B3"] = str(meta.get("source_sha256") or "")

    # Sheet 2: Trade Costing (live line formulas)
    ws_cost = wb.create_sheet("Trade Costing")
    cost_headers = [
        "Rate Key", "Trade Package", "Item", "Net Qty", "Waste %", "Order Qty", "Unit",
        "Labour Rate", "Material Rate", "Subcontract Rate", "Unit Rate", say("Line Total Ex GST"), "Check first",
    ]
    ws_cost.append(cost_headers)
    for cell in ws_cost[1]:
        cell.fill = hdr_fill
        cell.font = hdr_font

    row_idx = 2
    for ln in live_costing.get("lines") or ():
        qty = float(ln.get("quantity") or 0.0)
        if qty <= 0:
            continue
        rk = str(ln.get("rate_key") or "")
        item = str(ln.get("item") or rk)
        pkg = _classify_line_to_trade_pack(rk, item)
        waste = float(ln.get("waste_pct") or 0.0)
        lr = float(ln.get("labour_rate") or 0.0)
        mr = float(ln.get("material_rate") or 0.0)
        sr = float(ln.get("subcontract_rate") or 0.0)
        ur = float(ln.get("unit_rate") or 0.0)
        # If no L/M/S breakdown saved, place full unit rate into Subcontract column so formula =SUM(H:J) stays exact
        if abs((lr + mr + sr) - ur) > 0.01:
            lr, mr, sr = 0.0, 0.0, ur
        ws_cost.append([
            rk, pkg, say(item), round(qty, 4), waste / 100.0,
            f"=ROUND(D{row_idx}*(1+E{row_idx}),3)",
            str(ln.get("unit") or ""),
            lr, mr, sr,
            f"=SUM(H{row_idx}:J{row_idx})",
            f"=ROUND(F{row_idx}*K{row_idx},2)",
            say(str(ln.get("check_first") or "")),
        ])
        ws_cost[f"M{row_idx}"].data_type = "s"
        ws_cost[f"E{row_idx}"].number_format = "0.0%"
        for col in ("H", "I", "J", "K", "L"):
            ws_cost[f"{col}{row_idx}"].number_format = cash
        row_idx += 1

    last_cost_row = max(2, row_idx - 1)
    ws_cost.append(["", "", say("SUBTOTAL EX GST"), "", "", "", "", "", "", "", "", f"=SUM(L2:L{last_cost_row})"])
    ws_cost[f"L{row_idx}"].font = bold_font
    ws_cost[f"L{row_idx}"].number_format = cash

    # Link Executive Summary totals directly to Trade Costing via live formulas!
    margin_frac = float(live_costing.get("margin_pct") or 0.0) / 100.0
    gst_frac = tax_rate(live_costing.get("gst_pct")) / 100.0
    ws_sum["A5"] = "Metric"
    ws_sum["B5"] = say("Value (AUD)")
    ws_sum["A5"].fill = hdr_fill
    ws_sum["A5"].font = hdr_font
    ws_sum["B5"].fill = hdr_fill
    ws_sum["B5"].font = hdr_font
    ws_sum["A6"], ws_sum["B6"] = say("Measured Direct Cost Subtotal (Ex GST)"), f"='Trade Costing'!L{row_idx}"
    ws_sum["A7"], ws_sum["B7"] = "Builder Margin Rate", margin_frac
    ws_sum["A8"], ws_sum["B8"] = "Builder Margin Amount", "=ROUND(B6*B7,2)"
    ws_sum["A9"], ws_sum["B9"] = say("Total Before GST"), "=ROUND(B6+B8,2)"
    ws_sum["A10"], ws_sum["B10"] = say("GST Rate"), gst_frac
    ws_sum["A11"], ws_sum["B11"] = say("GST Amount"), "=ROUND(B9*B10,2)"
    ws_sum["A12"], ws_sum["B12"] = say("GRAND TOTAL (INC GST)"), "=ROUND(B9+B11,2)"
    ws_sum["A12"].font = bold_font
    ws_sum["B12"].font = bold_font
    for r in (6, 8, 9, 11, 12):
        ws_sum[f"B{r}"].number_format = cash
    for r in (7, 10):
        ws_sum[f"B{r}"].number_format = "0.0%"

    # Sheet 3: Room Schedule
    ws_rooms = wb.create_sheet("Room Schedule")
    ws_rooms.append([heading(t) for t in ("Room", "Floor Finish", "Floor Area (m²)", "Ceiling Profile", "Ceiling Area (m²)", "Net Wall Area (m²)",
                                          "Region ID", "Scope / review")])
    for cell in ws_rooms[1]:
        cell.fill = hdr_fill
        cell.font = hdr_font
    trades = nine_trade.get("trades") or {}
    measurements = nine_trade.get("measurements") or {}
    live_rooms = "floor_measurements" in measurements
    fl_rooms = (measurements.get("floor_measurements") or ()) if live_rooms else ((trades.get("5_floors") or {}).get("rooms") or ())
    cl_rooms = (measurements.get("ceiling_measurements") or ()) if live_rooms else ((trades.get("4_ceilings") or {}).get("rooms") or ())
    wl_rooms = ((measurements.get("wall_measurements") or {}).get("rooms") or ()) if live_rooms else ((trades.get("1_walls") or {}).get("rooms") or ())

    def room_id(row):
        value = row.get("region_id")
        return value.strip() if isinstance(value, str) and value.strip() else ""

    floor_ids = Counter(room_id(r) for r in fl_rooms)
    ceiling_ids = Counter(room_id(r) for r in cl_rooms)
    wall_ids = Counter(room_id(r) for r in wl_rooms)
    cl_by_id = {room_id(r): r for r in cl_rooms if room_id(r) and ceiling_ids[room_id(r)] == 1}
    wl_by_id = {room_id(r): r for r in wl_rooms if room_id(r) and wall_ids[room_id(r)] == 1}

    def area(value):
        return round(measure(float(value), "m²")[0], 3) if value is not None else None

    rr = 2
    for fr in fl_rooms:
        rid = room_id(fr)
        unique = bool(rid) and floor_ids[rid] == 1
        cr = (cl_by_id.get(rid) or {}) if unique else {}
        wr = (wl_by_id.get(rid) or {}) if unique else {}
        scope = []
        if live_rooms:
            scope.append("Review candidate")
            if parent := fr.get("included_in_parent_figured_region_id"):
                scope.append(f"Included in {parent}; do not add again")
            if fr.get("open_to_sky"):
                scope.append("Open to sky")
            if fr.get("void_to_below"):
                scope.append("Void to below")
            if not unique or ceiling_ids[rid] > 1 or wall_ids[rid] > 1:
                scope.append("Ambiguous room identity")
        ws_rooms.append([
            say(str(fr.get("display_name") or rid)),
            str(fr.get("flooring_finish") or "unspecified"),
            area(fr.get("finished_installation_area_m2")),
            str(cr.get("ceiling_profile") or "not resolved"),
            area(cr.get("measured_ceiling_area_m2")),
            area(wr.get("net_wall_area_m2")),
            rid,
            ". ".join(scope),
        ])
        for col in (1, 2, 4, 7, 8):
            ws_rooms.cell(rr, col).data_type = "s"
        rr += 1
    if rr > 2 and not live_rooms:
        ws_rooms.append(["TOTAL", "", f'=IF(COUNT(C2:C{rr-1})=ROWS(C2:C{rr-1}),SUM(C2:C{rr-1}),"")', "",
                         f'=IF(COUNT(E2:E{rr-1})=ROWS(E2:E{rr-1}),SUM(E2:E{rr-1}),"")',
                         f'=IF(COUNT(F2:F{rr-1})=ROWS(F2:F{rr-1}),SUM(F2:F{rr-1}),"")'])
        for col in ("A", "C", "E", "F"):
            ws_rooms[f"{col}{rr}"].font = bold_font

    # Sheet 4: Purchasing Packs
    ws_packs = wb.create_sheet("Purchasing Packs")
    ws_packs.append(["Trade", "Product", "Net Qty", "Waste %", "Order Packs", "Pack Unit", "How sure"])
    for cell in ws_packs[1]:
        cell.fill = hdr_fill
        cell.font = hdr_font
    for pk in (purchasing_packs or {}).get("packs") or ():
        ws_packs.append([pk["trade"], say(pk["product"]), pk["net_qty"], pk["waste_pct"] / 100.0, pk["order_packs"], pk["pack_unit"], pk.get("status", "")])
    for pk in (purchasing_packs or {}).get("not_ordered") or ():
        ws_packs.append([pk["trade"], pk["product"], None, None, None, None, say("Not ordered. " + pk["why"])])

    # Sheet 5: Hardware & Screens
    ws_hw = wb.create_sheet("Openings & Hardware")
    ws_hw.append(["Hardware / Screen Item", "Quantity"])
    for cell in ws_hw[1]:
        cell.fill = hdr_fill
        cell.font = hdr_font
    for k, v in (hardware_schedule or {}).items():
        if k != "schema_version" and isinstance(v, (int, float)):
            ws_hw.append([k.replace("_", " ").title(), v])

    for ws in wb.worksheets:
        for col_cells in ws.columns:
            max_len = max((len(str(c.value or "")) for c in col_cells), default=10)
            ws.column_dimensions[col_cells[0].column_letter].width = min(48, max(12, max_len + 3))
            ws[f"{col_cells[0].column_letter}1"].alignment = Alignment(horizontal="center")

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ---------------------------------------------------------------------------
# T64: Visual Audit & Evidence Pack PDF
# ---------------------------------------------------------------------------
def generate_visual_audit_evidence_pdf(
    page_result: Mapping[str, Any],
    *,
    overlay_png_bytes: Optional[bytes] = None,
    project_meta: Optional[Mapping[str, Any]] = None,
) -> bytes:
    """Generate a traceable Visual Audit Pack PDF embedding the colour-coded trace overlay + SHAs + evidence table."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm, bottomMargin=14 * mm)
    styles = getSampleStyleSheet()
    story: list[Any] = [
        Paragraph(f"PlanReader 3D — Visual Geometry & Quantity Audit Pack ({(project_meta or {}).get('project_name', 'Residential Plan')})", styles["Heading1"]),
        Paragraph(
            f"Source PDF SHA-256: {page_result.get('source_sha256', '')} | "
            f"Locked Wall Inventory SHA-256: {page_result.get('wall_inventory_sha256', '')} | "
            f"Floor Plan Page: {int(page_result.get('page_index') or 0) + 1}",
            styles["Normal"],
        ),
        Spacer(1, 4 * mm),
    ]
    if overlay_png_bytes:
        try:
            story.append(RLImage(io.BytesIO(overlay_png_bytes), width=250 * mm, height=130 * mm, kind="proportional"))
            story.append(Paragraph("Colour Legend: Walls (Blue) · Doors (Green) · Windows (Orange) · Openings (Yellow) · Unmatched Hashes (Magenta)", styles["Italic"]))
            story.append(Spacer(1, 4 * mm))
        except Exception:
            pass

    ev = page_result.get("residential_review") or {}
    nt = ev.get("unified_nine_trade_takeoff") or {}
    rows: list[list[Any]] = [["Trade", "Status", "Primary Quantity", "Unit", "Audit Evidence Basis"]]
    for r in nt.get("trade_ledger") or ():
        rows.append([str(r.get("trade") or ""), str(r.get("status") or ""), str(r.get("primary_quantity") or ""), str(r.get("unit") or ""), str(r.get("notes") or "")[:95]])
    tbl = Table(rows, colWidths=[48 * mm, 36 * mm, 28 * mm, 14 * mm, 138 * mm], repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1b2a38")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cfd7df")),
        ("PADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(tbl)
    doc.build(story)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# T65: Finish Options & Client Variations Comparison Manager
# ---------------------------------------------------------------------------
def compare_finish_options(
    nine_trade: Mapping[str, Any],
    base_costing: Mapping[str, Any],
    *,
    scenarios: Optional[Sequence[Mapping[str, Any]]] = None,
) -> dict[str, Any]:
    """Compare named client finish upgrade options side-by-side with exact AUD Ex/Inc GST deltas."""
    from pb_residential_roof_exterior_costing import compute_live_trade_costing

    if scenarios is None:
        scenarios = [] if current().code != "AU" else [          # Australian prices
            {"name": "Option A — Engineered Timber Floor Upgrade (+$55/m²)", "rate_deltas": {"floor_vinyl": 55.0}},
            {"name": "Option B — Square-Set Ceiling Upgrade (+$18/lm)", "rate_deltas": {"cornice_standard": 18.0}},
            {"name": "Option C — Premium Full-Height Wet-Area Tiling (+$30/m²)", "rate_deltas": {"wall_tiling_wet": 30.0}},
        ]

    base_rates = {str(ln["rate_key"]): float(ln["unit_rate"]) for ln in (base_costing.get("lines") or ()) if ln.get("rate_key")}
    base_ex = float(base_costing.get("subtotal_ex_gst") or 0.0)
    base_inc = float(base_costing.get("grand_total_inc_gst") or 0.0)
    margin_pct = float(base_costing.get("margin_pct") or 0.0)
    gst_pct = tax_rate(base_costing.get("gst_pct"))

    comparisons: list[dict[str, Any]] = []
    for sc in scenarios:
        ov = dict(base_rates)
        for rk, delta in (sc.get("rate_deltas") or {}).items():
            if rk in ov:
                ov[rk] = max(0.0, round(ov[rk] + float(delta), 2))
        for rk, exact in (sc.get("rate_overrides") or {}).items():
            ov[rk] = max(0.0, round(float(exact), 2))
        alt = compute_live_trade_costing(
            nine_trade,
            roof_exterior=nine_trade.get("roof_and_exterior"),
            complete_trades=nine_trade.get("complete_trades"),
            rate_overrides=ov,
            margin_pct=margin_pct,
            gst_pct=gst_pct,
        )
        alt_ex = float(alt["subtotal_ex_gst"])
        alt_inc = float(alt["grand_total_inc_gst"])
        comparisons.append({
            "option_name": str(sc.get("name") or "Option"),
            "subtotal_ex_gst": alt_ex,
            "grand_total_inc_gst": alt_inc,
            "delta_ex_gst": round(alt_ex - base_ex, 2),
            "delta_inc_gst": round(alt_inc - base_inc, 2),
        })

    return {
        "schema_version": COMMERCIAL_OUTPUTS_SCHEMA_VERSION,
        "base_ex_gst": base_ex,
        "base_inc_gst": base_inc,
        "options": comparisons,
    }


# ---------------------------------------------------------------------------
# T66: Accounting & Construction Software Export Connectors
# ---------------------------------------------------------------------------
def _cents_with_gst(amount: Any, gst_pct: float) -> Decimal:
    return (Decimal(str(amount or 0)) * (1 + Decimal(str(gst_pct)) / 100)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def export_accounting_connectors(
    live_costing: Mapping[str, Any],
    *,
    project_meta: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Export import-ready payloads for Xero, MYOB, Buildxact, and SimPRO."""
    live_costing = costing_in_local_units(live_costing)
    meta = dict(project_meta or {})
    job_ref = str(meta.get("job_no") or meta.get("project_name") or "PR-JOB-001")
    client = str(meta.get("client_name") or "Residential Client")
    date_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # The quantity each line is priced on, with its waste, so that quantity x rate is the quoted line.
    priced = []
    for ln in live_costing.get("lines") or ():
        qty = float(ln.get("effective_quantity") or ln.get("quantity") or 0.0)
        if qty > 0:
            priced.append((ln, qty))
    margin_pct = float(live_costing.get("margin_pct") or 0.0)
    margin = round(float(live_costing.get("margin_amount") or 0.0), 2)
    gst_pct = tax_rate(live_costing.get("gst_pct"))
    xero_tax = {"AU": "GST on Income", "NZ": "15% GST on Income"}.get(current().code, "")       # elsewhere the accountant picks it: a wrong one misstates a return
    margin_name = f"Builder margin ({margin_pct:g}%)"

    # 1. Xero Sales Invoice / Quote CSV
    xero_buf = io.StringIO()
    xw = csv.writer(xero_buf)
    xw.writerow(["*ContactName", "*InvoiceNumber", "*InvoiceDate", "*DueDate", "*Description", "*Quantity", "*UnitAmount", "*AccountCode", "*TaxType"])
    for ln, qty in priced:
        xw.writerow([client, f"Q-{job_ref}", date_iso, date_iso, ln.get("item"), qty, ln.get("unit_rate"), "200", xero_tax])
    if margin:
        xw.writerow([client, f"Q-{job_ref}", date_iso, date_iso, margin_name, 1, margin, "200", xero_tax])

    # 2. MYOB Item Sales Import CSV
    myob_buf = io.StringIO()
    mw = csv.writer(myob_buf)
    mw.writerow(["Co./Last Name", "Invoice #", "Date", "Item Number", "Quantity", "Description", "Price", "Inc-Tax Total", "Tax Code"])
    myob: list[list[Any]] = []
    for ln, qty in priced:
        myob.append([client, f"Q-{job_ref}", date_iso, ln.get("rate_key"), qty, ln.get("item"), ln.get("unit_rate"), _cents_with_gst(ln.get("line_total"), gst_pct), "GST"])
    if margin:
        myob.append([client, f"Q-{job_ref}", date_iso, "builder_margin", 1, margin_name, margin, _cents_with_gst(margin, gst_pct), "GST"])
    if myob and live_costing.get("grand_total_inc_gst") is not None:
        # GST rounded line by line can differ from GST on the whole job by a few cents: the largest line takes them.
        short = Decimal(str(live_costing["grand_total_inc_gst"])).quantize(Decimal("0.01"), ROUND_HALF_UP) - sum(row[7] for row in myob)
        if abs(short) <= Decimal("0.01") * len(myob):
            max(myob, key=lambda row: row[7])[7] += short
    mw.writerows(myob)

    # 3. Buildxact Estimate Import CSV
    bx_buf = io.StringIO()
    bw = csv.writer(bx_buf)
    bw.writerow(["Category", "Description", "Quantity", "UOM", "Unit Cost", "Markup %", "Tax %"])
    for ln, qty in priced:
        cat = _classify_line_to_trade_pack(str(ln.get("rate_key") or ""), str(ln.get("item") or ""))
        bw.writerow([cat, ln.get("item"), qty, ln.get("unit"), ln.get("unit_rate"), margin_pct, gst_pct])

    # 4. SimPRO Cost Centre JSON
    simpro_centres: dict[str, list[dict[str, Any]]] = {}
    for ln, qty in priced:
        cc = _classify_line_to_trade_pack(str(ln.get("rate_key") or ""), str(ln.get("item") or ""))
        simpro_centres.setdefault(cc, []).append({
            "PartNo": ln.get("rate_key"),
            "Name": ln.get("item"),
            "Qty": qty,
            "Unit": ln.get("unit"),
            "UnitPriceExTax": ln.get("unit_rate"),
            "TotalExTax": ln.get("line_total"),
        })
    if margin:
        simpro_centres["Builder margin"] = [{"PartNo": "builder_margin", "Name": margin_name, "Qty": 1, "Unit": "item", "UnitPriceExTax": margin, "TotalExTax": margin}]
    simpro_payload = {
        "JobReference": job_ref,
        "CustomerName": client,
        "DateIssued": date_iso,
        "Currency": current().currency,
        "CostCentres": [{"Name": cc, "Items": items} for cc, items in sorted(simpro_centres.items())],
        "SubtotalExTax": live_costing.get("total_ex_gst", live_costing.get("subtotal_ex_gst")),
        "TotalIncTax": live_costing.get("grand_total_inc_gst"),
    }

    return {
        "schema_version": COMMERCIAL_OUTPUTS_SCHEMA_VERSION,
        "xero_csv": xero_buf.getvalue(),
        "myob_csv": myob_buf.getvalue(),
        "buildxact_csv": bx_buf.getvalue(),
        "simpro_json": json.dumps(simpro_payload, indent=2),
    }
