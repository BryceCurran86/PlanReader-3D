"""Take-Off-to-Quote Bridge, PDF Quote Renderer & Onboarding Sample Loader (C33–C35)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from .quotes_and_exports import build_branded_client_quote


def bridge_takeoff_to_client_quote(
    *,
    company: dict[str, Any],
    ordered_report: Mapping[str, Any],
    live_costing: Mapping[str, Any],
    project_name: str,
    client_name: str,
    client_email: str,
    estimator_name: str,
    signoff_hash: str,
    gst_pct: float = 10.0,
    deposit_pct: float = 5.0,
) -> dict[str, Any]:
    """Convert authenticated ordered-geometry 17-trade costing into a branded client quote (C33)."""
    if ordered_report.get("commercial_publishable") is False and not ordered_report.get("quantity_authorized"):
        raise PermissionError("Cannot bridge unverified take-off into a commercial client quote before estimator sign-off.")

    raw_lines = live_costing.get("lines") or live_costing.get("trade_lines") or []
    trade_lines: list[dict[str, Any]] = []
    for item in raw_lines:
        if not isinstance(item, Mapping):
            continue
        qty = float(item.get("quantity", item.get("qty", 1.0)) or 0.0)
        total = float(item.get("subtotal_ex_gst", item.get("total_aud", item.get("total_ex_gst", 0.0))) or 0.0)
        rate = float(item.get("unit_rate_aud", item.get("unit_rate", total / max(qty, 1e-6))) or 0.0)
        if total <= 0 and qty <= 0:
            continue
        trade_lines.append(
            {
                "trade": str(item.get("trade") or item.get("category") or "General"),
                "description": str(item.get("description") or item.get("item") or item.get("trade") or "Trade scope"),
                "unit": str(item.get("unit") or "item"),
                "quantity": qty if qty > 0 else 1.0,
                "unit_rate_aud": rate,
                "total_aud": total,
            }
        )
    if not trade_lines:
        raise ValueError("No priced trade lines found in live costing output.")

    return build_branded_client_quote(
        company=company,
        project_name=project_name,
        client_name=client_name,
        client_email=client_email,
        trade_lines=trade_lines,
        estimator_name=estimator_name,
        signoff_hash=signoff_hash,
        gst_pct=gst_pct,
        deposit_pct=deposit_pct,
    )


def render_quote_pdf_bytes(quote: Mapping[str, Any]) -> bytes:
    """Render a branded client quote dict to a print-ready A4 PDF using PyMuPDF (C34)."""
    import fitz  # PyMuPDF

    doc = fitz.open()
    page = doc.new_page(width=595, height=842)  # A4 portrait
    y = 44.0

    # Header band
    page.draw_rect(fitz.Rect(36, 30, 559, 98), color=(0.08, 0.14, 0.25), fill=(0.08, 0.14, 0.25))
    page.insert_text((48, 56), str(quote.get("company_name", "PlanReader Builder")), fontsize=16, color=(1, 1, 1))
    meta_line = f"ABN: {quote.get('abn', '')}   |   Licence: {quote.get('builder_licence', '')}"
    page.insert_text((48, 76), meta_line, fontsize=9, color=(0.82, 0.88, 0.96))
    page.insert_text((400, 56), f"QUOTE {quote.get('quote_number', '')}", fontsize=12, color=(0.45, 0.85, 1.0))
    page.insert_text((400, 74), f"Issued: {str(quote.get('issued_at', ''))[:10]}", fontsize=8.5, color=(0.85, 0.9, 0.96))

    y = 118.0
    page.insert_text((40, y), f"Project: {quote.get('project_name', '')}", fontsize=12, color=(0.08, 0.12, 0.2))
    y += 16
    page.insert_text((40, y), f"Prepared for: {quote.get('client_name', '')} ({quote.get('client_email', '')})", fontsize=9.5, color=(0.25, 0.3, 0.38))
    y += 14
    page.insert_text((40, y), f"Valid until: {str(quote.get('valid_until', ''))[:10]}   |   Estimator: {quote.get('estimator_name', '')}", fontsize=9, color=(0.35, 0.4, 0.48))
    y += 22

    # Table header
    page.draw_rect(fitz.Rect(36, y - 12, 559, y + 6), color=(0.9, 0.93, 0.97), fill=(0.9, 0.93, 0.97))
    page.insert_text((42, y), "Trade", fontsize=9, color=(0.1, 0.15, 0.25))
    page.insert_text((145, y), "Description", fontsize=9, color=(0.1, 0.15, 0.25))
    page.insert_text((395, y), "Qty", fontsize=9, color=(0.1, 0.15, 0.25))
    page.insert_text((485, y), "Ex GST (AUD)", fontsize=9, color=(0.1, 0.15, 0.25))
    y += 18

    for line in quote.get("lines") or []:
        if y > 720:
            page = doc.new_page(width=595, height=842)
            y = 48.0
        trade = str(line.get("trade", ""))[:18]
        desc = str(line.get("description", ""))[:44]
        qty_s = f"{float(line.get('quantity', 0)):.2f} {line.get('unit', '')}"
        amt_s = f"${float(line.get('subtotal_aud', 0)):,.2f}"
        page.insert_text((42, y), trade, fontsize=8.5, color=(0.15, 0.15, 0.15))
        page.insert_text((145, y), desc, fontsize=8.5, color=(0.15, 0.15, 0.15))
        page.insert_text((395, y), qty_s, fontsize=8.5, color=(0.15, 0.15, 0.15))
        page.insert_text((485, y), amt_s, fontsize=8.5, color=(0.1, 0.1, 0.1))
        page.draw_line((36, y + 4), (559, y + 4), color=(0.88, 0.9, 0.93), width=0.5)
        y += 16

    y += 12
    page.insert_text((370, y), f"Subtotal (ex GST):   ${float(quote.get('subtotal_aud', 0)):,.2f}", fontsize=9.5, color=(0.1, 0.1, 0.1))
    y += 15
    page.insert_text((370, y), f"GST (10%):           ${float(quote.get('gst_aud', 0)):,.2f}", fontsize=9.5, color=(0.1, 0.1, 0.1))
    y += 17
    page.insert_text((370, y), f"TOTAL (inc GST):     ${float(quote.get('total_inc_gst_aud', 0)):,.2f}", fontsize=11, color=(0.05, 0.25, 0.12))
    y += 24

    # Progress payment schedule
    if quote.get("progress_schedule"):
        page.insert_text((40, y), "Progress Payment Schedule (HIA / QBCC Standard):", fontsize=9.5, color=(0.1, 0.15, 0.25))
        y += 14
        for st in quote["progress_schedule"]:
            page.insert_text((48, y), f"- {st['stage']} ({st['percent']:.1f}%): ${float(st['amount_aud']):,.2f} inc GST", fontsize=8.5, color=(0.2, 0.25, 0.3))
            y += 13

    y += 10
    sig_line = f"Snapshot SHA-256: {str(quote.get('snapshot_hash', ''))[:24]}   |   Sign-Off: {str(quote.get('signoff_hash', ''))[:16]}"
    page.insert_text((40, min(y, 815)), sig_line, fontsize=7.5, color=(0.45, 0.5, 0.55))

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def load_onboarding_sample_project(sample_id: str = "lot16-residential") -> dict[str, Any]:
    """Return a clean pre-verified residential sample project for trial builder onboarding (C35)."""
    samples = {
        "lot16-residential": {
            "sample_id": "lot16-residential",
            "project_name": "Lot 16 Single-Storey Residence (Sample)",
            "vr_workspace_slug": "lot16",
            "floor_area_m2": 214.6,
            "ceiling_height_mm": 2590,
            "rooms_count": 17,
            "walls_count": 60,
            "openings_count": 26,
            "signoff_hash": hashlib.sha256(b"sample-lot16-authenticated-v1").hexdigest()[:16],
            "trade_lines": [
                {"trade": "Concreting", "description": "Waffle pod slab & footings (214.6 m²)", "unit": "m2", "quantity": 214.6, "unit_rate_aud": 168.0},
                {"trade": "Carpentry", "description": "90mm MGP10 wall framing & roof trusses", "unit": "m2", "quantity": 214.6, "unit_rate_aud": 225.0},
                {"trade": "Roofing", "description": "COLORBOND corrugated roof, fascia & quad gutter", "unit": "m2", "quantity": 248.0, "unit_rate_aud": 92.0},
                {"trade": "Plastering", "description": "10mm plasterboard walls, flat & 12° raked ceilings", "unit": "m2", "quantity": 642.0, "unit_rate_aud": 38.5},
                {"trade": "Waterproofing & Tiling", "description": "Wet area AS 3740 membrane & porcelain floor/wall tiles", "unit": "m2", "quantity": 86.4, "unit_rate_aud": 135.0},
                {"trade": "Painting", "description": "3-coat internal & external acrylic paint system", "unit": "m2", "quantity": 790.0, "unit_rate_aud": 24.0},
            ],
        },
        "3laurel-dual-occ": {
            "sample_id": "3laurel-dual-occ",
            "project_name": "3 Laurel Street Main + Granny Flat (Sample)",
            "vr_workspace_slug": "3laurel",
            "floor_area_m2": 278.4,
            "ceiling_height_mm": 2700,
            "rooms_count": 25,
            "walls_count": 84,
            "openings_count": 46,
            "signoff_hash": hashlib.sha256(b"sample-3laurel-authenticated-v1").hexdigest()[:16],
            "trade_lines": [
                {"trade": "Concreting", "description": "Main dwelling + granny flat concrete slab", "unit": "m2", "quantity": 278.4, "unit_rate_aud": 172.0},
                {"trade": "Carpentry", "description": "2700mm framing, trusses & external soffits", "unit": "m2", "quantity": 278.4, "unit_rate_aud": 235.0},
                {"trade": "Plastering", "description": "Internal wall & ceiling linings + cornices", "unit": "m2", "quantity": 890.0, "unit_rate_aud": 39.0},
                {"trade": "Painting", "description": "Full interior & exterior finish", "unit": "m2", "quantity": 1080.0, "unit_rate_aud": 24.5},
            ],
        },
    }
    if sample_id not in samples:
        raise KeyError(f"Unknown sample_id '{sample_id}'. Available: {list(samples)}")
    return json.loads(json.dumps(samples[sample_id]))
