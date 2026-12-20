"""Branded Client Quotes, E-Sign Portal, VR Variation Orders, Subbie RFQs & AU Accounting Exports (C16–C20)."""
from __future__ import annotations

import csv
import hashlib
import hmac
import html
import io
import json
import secrets
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any


def _cents(amount: float | int | Decimal) -> int:
    d = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int((d * 100).to_integral_value(rounding=ROUND_HALF_UP))


def _fmt_aud(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    v = abs(cents) / 100.0
    return f"{sign}${v:,.2f}"


def build_branded_client_quote(
    *,
    company: dict[str, Any],
    project_name: str,
    client_name: str,
    client_email: str,
    trade_lines: list[dict[str, Any]],
    estimator_name: str,
    signoff_hash: str,
    validity_days: int = 30,
    gst_pct: float = 10.0,
    deposit_pct: float = 5.0,
    inclusions: list[str] | None = None,
    exclusions: list[str] | None = None,
) -> dict[str, Any]:
    """Build a canonical, exact-cent residential builder quote + clean branded HTML (C16)."""
    if not signoff_hash or len(signoff_hash) < 8:
        raise ValueError("Commercial quote publication requires an authenticated estimator sign-off hash.")
    if not trade_lines:
        raise ValueError("Cannot publish a commercial quote with zero trade lines.")

    issued_at = datetime.now(timezone.utc)
    valid_until = issued_at + timedelta(days=max(1, int(validity_days)))
    quote_number = f"Q-{issued_at.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"

    normalized_lines: list[dict[str, Any]] = []
    subtotal_cents = 0
    for idx, line in enumerate(trade_lines, start=1):
        qty = float(line.get("quantity", 0.0))
        rate = float(line.get("unit_rate_aud", 0.0))
        line_cents = _cents(line["total_aud"]) if "total_aud" in line else _cents(qty * rate)
        subtotal_cents += line_cents
        normalized_lines.append(
            {
                "line_no": idx,
                "trade": str(line.get("trade") or "General"),
                "description": str(line.get("description") or ""),
                "unit": str(line.get("unit") or "item"),
                "quantity": round(qty, 3),
                "unit_rate_aud": round(rate, 2),
                "subtotal_cents": line_cents,
                "subtotal_aud": round(line_cents / 100.0, 2),
            }
        )

    gst_cents = _cents(Decimal(subtotal_cents) * Decimal(str(gst_pct)) / Decimal("10000"))
    total_inc_gst_cents = subtotal_cents + gst_cents
    deposit_cents = _cents(Decimal(total_inc_gst_cents) * Decimal(str(deposit_pct)) / Decimal("10000"))

    # Standard AU residential HIA/QBCC progress schedule summing to 100%
    stages = [
        ("Deposit", deposit_pct, deposit_cents),
        ("Base / Slab Stage", 15.0, _cents(Decimal(total_inc_gst_cents) * Decimal("15") / Decimal("10000"))),
        ("Frame Stage", 20.0, _cents(Decimal(total_inc_gst_cents) * Decimal("20") / Decimal("10000"))),
        ("Enclosed / Lock-up Stage", 25.0, _cents(Decimal(total_inc_gst_cents) * Decimal("25") / Decimal("10000"))),
        ("Fixing Stage", 20.0, _cents(Decimal(total_inc_gst_cents) * Decimal("20") / Decimal("10000"))),
    ]
    allocated = sum(s[2] for s in stages)
    final_cents = total_inc_gst_cents - allocated
    stages.append(("Practical Completion", round(100.0 - sum(s[1] for s in stages), 1), final_cents))

    snapshot_payload = {
        "quote_number": quote_number,
        "company_id": company.get("company_id", ""),
        "company_name": company.get("name", "PlanReader Builder"),
        "abn": company.get("abn", ""),
        "builder_licence": company.get("builder_licence", ""),
        "project_name": project_name,
        "client_name": client_name,
        "client_email": client_email,
        "issued_at": issued_at.isoformat(),
        "valid_until": valid_until.isoformat(),
        "estimator_name": estimator_name,
        "signoff_hash": signoff_hash,
        "lines": normalized_lines,
        "subtotal_cents": subtotal_cents,
        "gst_cents": gst_cents,
        "total_inc_gst_cents": total_inc_gst_cents,
        "subtotal_aud": round(subtotal_cents / 100.0, 2),
        "gst_aud": round(gst_cents / 100.0, 2),
        "total_inc_gst_aud": round(total_inc_gst_cents / 100.0, 2),
        "progress_schedule": [
            {"stage": name, "percent": pct, "amount_cents": c, "amount_aud": round(c / 100.0, 2)}
            for name, pct, c in stages
        ],
        "inclusions": inclusions or ["Supply and installation per authenticated residential drawings"],
        "exclusions": exclusions or ["Council application fees, rock excavation and latent site conditions unless noted"],
    }
    snapshot_hash = hashlib.sha256(
        json.dumps(snapshot_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    snapshot_payload["snapshot_hash"] = snapshot_hash

    rows_html = "\n".join(
        f"<tr><td>{html.escape(l['trade'])}</td><td>{html.escape(l['description'])}</td>"
        f"<td style='text-align:right'>{l['quantity']:.2f} {html.escape(l['unit'])}</td>"
        f"<td style='text-align:right'>{_fmt_aud(l['subtotal_cents'])}</td></tr>"
        for l in normalized_lines
    )
    snapshot_payload["html"] = (
        f"<!doctype html><html><head><meta charset='utf-8'><title>{html.escape(quote_number)}</title></head>"
        f"<body style='font-family:Segoe UI,Arial,sans-serif;max-width:860px;margin:24px auto;color:#111'>"
        f"<h1>{html.escape(snapshot_payload['company_name'])}</h1>"
        f"<p>ABN: {html.escape(snapshot_payload['abn'])} | Licence: {html.escape(snapshot_payload['builder_licence'])}</p>"
        f"<h2>Client Quotation {html.escape(quote_number)} — {html.escape(project_name)}</h2>"
        f"<p>Prepared for: <strong>{html.escape(client_name)}</strong> | Valid until: {valid_until.strftime('%d %b %Y')}</p>"
        f"<table style='width:100%;border-collapse:collapse' border='1' cellpadding='6'>"
        f"<thead><tr><th>Trade</th><th>Scope</th><th>Qty</th><th>Amount (ex GST)</th></tr></thead>"
        f"<tbody>{rows_html}</tbody></table>"
        f"<p style='text-align:right'><strong>Subtotal (ex GST):</strong> {_fmt_aud(subtotal_cents)}<br>"
        f"<strong>GST ({gst_pct:.0f}%):</strong> {_fmt_aud(gst_cents)}<br>"
        f"<strong>Total (inc GST):</strong> {_fmt_aud(total_inc_gst_cents)}</p>"
        f"<p style='font-size:12px;color:#555'>Authenticated Estimator Sign-Off: {html.escape(estimator_name)} "
        f"| Snapshot SHA-256: {snapshot_hash[:16]}</p></body></html>"
    )
    return snapshot_payload


class ClientQuotePortal:
    """Signed shareable client quote links & e-signature acceptance ledger (C17)."""

    def __init__(self, portal_secret: str) -> None:
        self._secret = portal_secret.encode("utf-8")
        self._quotes: dict[str, dict[str, Any]] = {}
        self._acceptances: dict[str, dict[str, Any]] = {}

    def publish_share_link(self, quote: dict[str, Any], *, ttl_days: int = 30) -> dict[str, Any]:
        qid = quote["quote_number"]
        exp = int(time.time()) + max(1, int(ttl_days)) * 86400
        payload = f"{qid}:{quote['snapshot_hash']}:{exp}"
        sig = hmac.new(self._secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        token = f"{qid}.{exp}.{sig}"
        self._quotes[qid] = {**quote, "views": 0}
        return {"quote_number": qid, "share_token": token, "expires_at": exp}

    def verify_share_token(self, share_token: str) -> dict[str, Any]:
        parts = share_token.split(".")
        if len(parts) != 3:
            raise PermissionError("Malformed quote share token.")
        qid, exp_s, sig = parts
        quote = self._quotes.get(qid)
        if not quote:
            raise PermissionError("Unknown quote.")
        if int(exp_s) < int(time.time()):
            raise PermissionError("Quote share link has expired.")
        payload = f"{qid}:{quote['snapshot_hash']}:{exp_s}"
        expected = hmac.new(self._secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise PermissionError("Invalid quote share signature.")
        quote["views"] += 1
        return quote

    def accept_quote(self, *, share_token: str, signer_name: str, signer_ip: str = "127.0.0.1") -> dict[str, Any]:
        quote = self.verify_share_token(share_token)
        qid = quote["quote_number"]
        if qid in self._acceptances:
            return self._acceptances[qid]
        if not signer_name.strip():
            raise ValueError("Signer name is required for e-signature acceptance.")
        accepted_at = datetime.now(timezone.utc).isoformat()
        receipt_hash = hashlib.sha256(
            f"{qid}|{quote['snapshot_hash']}|{signer_name.strip()}|{accepted_at}|{signer_ip}".encode("utf-8")
        ).hexdigest()
        record = {
            "quote_number": qid,
            "snapshot_hash": quote["snapshot_hash"],
            "signer_name": signer_name.strip(),
            "signer_ip": signer_ip,
            "accepted_at": accepted_at,
            "total_inc_gst_aud": quote["total_inc_gst_aud"],
            "acceptance_receipt_hash": receipt_hash,
            "status": "accepted",
        }
        self._acceptances[qid] = record
        return record


def build_vr_variation_order(
    *,
    variation_number: str,
    project_name: str,
    baseline_trades: dict[str, float],
    edited_trades: dict[str, float],
    gst_pct: float = 10.0,
    reason: str = "Client VR design modification",
) -> dict[str, Any]:
    """Diff baseline authenticated trade costs vs VR-edited trade costs into a formal Variation Order (C18)."""
    all_trades = sorted(set(baseline_trades.keys()) | set(edited_trades.keys()))
    deltas: list[dict[str, Any]] = []
    net_ex_gst_cents = 0
    for trade in all_trades:
        base_c = _cents(baseline_trades.get(trade, 0.0))
        edit_c = _cents(edited_trades.get(trade, 0.0))
        diff_c = edit_c - base_c
        if diff_c == 0:
            continue
        net_ex_gst_cents += diff_c
        deltas.append(
            {
                "trade": trade,
                "baseline_aud": round(base_c / 100.0, 2),
                "revised_aud": round(edit_c / 100.0, 2),
                "delta_ex_gst_cents": diff_c,
                "delta_ex_gst_aud": round(diff_c / 100.0, 2),
            }
        )
    gst_cents = _cents(Decimal(net_ex_gst_cents) * Decimal(str(gst_pct)) / Decimal("10000"))
    net_inc_gst_cents = net_ex_gst_cents + gst_cents
    return {
        "variation_number": variation_number,
        "project_name": project_name,
        "reason": reason,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "changed_trades": deltas,
        "delta_ex_gst_cents": net_ex_gst_cents,
        "delta_gst_cents": gst_cents,
        "delta_inc_gst_cents": net_inc_gst_cents,
        "delta_ex_gst_aud": round(net_ex_gst_cents / 100.0, 2),
        "delta_gst_aud": round(gst_cents / 100.0, 2),
        "delta_inc_gst_aud": round(net_inc_gst_cents / 100.0, 2),
        "status": "pending_client_approval",
    }


def generate_subcontractor_rfq_packs(
    *,
    project_name: str,
    trade_lines: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Group trade scope lines into clean subcontractor RFQ packs with ZERO internal margin/cost leakage (C19)."""
    packs: dict[str, dict[str, Any]] = {}
    for line in trade_lines:
        trade = str(line.get("trade") or "General").strip()
        pack = packs.setdefault(
            trade,
            {
                "rfq_id": f"RFQ-{trade[:4].upper()}-{secrets.token_hex(2).upper()}",
                "project_name": project_name,
                "trade": trade,
                "items": [],
            },
        )
        # Deliberately omit internal unit_rate_aud, margin, markup, and total_aud!
        pack["items"].append(
            {
                "description": str(line.get("description") or ""),
                "unit": str(line.get("unit") or "item"),
                "quantity": round(float(line.get("quantity", 0.0)), 3),
                "spec_notes": str(line.get("spec_notes") or ""),
            }
        )
    return packs


def compare_subcontractor_bids(
    *,
    trade: str,
    internal_estimate_aud: float,
    bids: list[dict[str, Any]],
) -> dict[str, Any]:
    """Rank returned subcontractor bids against internal builder estimate (C19)."""
    est_c = _cents(internal_estimate_aud)
    ranked = []
    for b in bids:
        bid_c = _cents(b["quote_ex_gst_aud"])
        var_c = bid_c - est_c
        ranked.append(
            {
                "subcontractor": str(b["subcontractor"]),
                "quote_ex_gst_aud": round(bid_c / 100.0, 2),
                "variance_vs_estimate_aud": round(var_c / 100.0, 2),
                "variance_pct": round((var_c / est_c) * 100.0, 2) if est_c else 0.0,
            }
        )
    ranked.sort(key=lambda r: r["quote_ex_gst_aud"])
    return {
        "trade": trade,
        "internal_estimate_aud": round(est_c / 100.0, 2),
        "lowest_bid": ranked[0] if ranked else None,
        "ranked_bids": ranked,
    }


def export_accounting_formats(
    *,
    quote: dict[str, Any],
    account_code: str = "200",
    tax_type: str = "GST on Income",
) -> dict[str, Any]:
    """Generate validated Xero CSV, MYOB CSV, Buildxact CSV & Simpro JSON with exact-cent reconciliation (C20)."""
    lines = quote["lines"]
    expected_subtotal_cents = sum(l["subtotal_cents"] for l in lines)
    if expected_subtotal_cents != quote["subtotal_cents"]:
        raise ValueError("Quote line cents do not reconcile with quote subtotal_cents.")

    # 1. Xero Invoice CSV
    xero_buf = io.StringIO()
    xw = csv.writer(xero_buf)
    xw.writerow(["*ContactName", "*InvoiceNumber", "*Description", "*Quantity", "*UnitAmount", "*AccountCode", "*TaxType"])
    for l in lines:
        xw.writerow([
            quote["client_name"],
            quote["quote_number"],
            f"{l['trade']} - {l['description']}",
            f"{l['quantity']:.3f}",
            f"{(l['subtotal_cents'] / 100.0) / max(l['quantity'], 1e-6):.4f}" if l["quantity"] > 0 else f"{l['subtotal_aud']:.2f}",
            account_code,
            tax_type,
        ])

    # 2. MYOB CSV
    myob_buf = io.StringIO()
    mw = csv.writer(myob_buf)
    mw.writerow(["Co./Last Name", "Invoice #", "Description", "Account #", "Amount", "Tax Code"])
    for l in lines:
        mw.writerow([quote["client_name"], quote["quote_number"], f"{l['trade']} - {l['description']}", account_code, f"{l['subtotal_aud']:.2f}", "GST"])

    # 3. Buildxact CSV
    bx_buf = io.StringIO()
    bw = csv.writer(bx_buf)
    bw.writerow(["Category", "Item Description", "Unit", "Quantity", "Unit Cost", "Total Ex GST", "Tax"])
    for l in lines:
        bw.writerow([l["trade"], l["description"], l["unit"], f"{l['quantity']:.3f}", f"{l['unit_rate_aud']:.2f}", f"{l['subtotal_aud']:.2f}", "GST"])

    # 4. Simpro JSON
    simpro = {
        "QuoteNumber": quote["quote_number"],
        "ProjectName": quote["project_name"],
        "Customer": {"Name": quote["client_name"], "Email": quote["client_email"]},
        "Currency": "AUD",
        "SubtotalExTax": quote["subtotal_aud"],
        "TaxTotal": quote["gst_aud"],
        "TotalIncTax": quote["total_inc_gst_aud"],
        "CostCenters": [
            {
                "Name": l["trade"],
                "Description": l["description"],
                "Quantity": l["quantity"],
                "Unit": l["unit"],
                "ExTaxTotal": l["subtotal_aud"],
                "TaxCode": "GST",
            }
            for l in lines
        ],
    }

    return {
        "reconciled": True,
        "subtotal_cents": expected_subtotal_cents,
        "xero_csv": xero_buf.getvalue(),
        "myob_csv": myob_buf.getvalue(),
        "buildxact_csv": bx_buf.getvalue(),
        "simpro_json": json.dumps(simpro, indent=2),
    }
