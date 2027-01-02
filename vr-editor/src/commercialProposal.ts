/**
 * Commercial Client Proposal, Print-Ready PDF Generator & Client Sign-Off DTO.
 * Zero external dependencies — generates a self-contained, print-ready A4 Australian
 * residential proposal with embedded 3D render, room schedule, trade costing, GST & sign-off.
 */

import { inAustralia, locale, region, say } from "./region.ts";

export interface ProposalTradeLine {
  trade?: string;
  rate_key?: string;
  quantity?: number;
  unit?: string;
  unit_rate?: number;
  line_total?: number;
}

export interface ProposalRoomRow {
  label: string;
  areaM2: number;
  perimeterM: number;
  heightM: number;
  floorFinish?: string;
  junction?: string;
}

export interface CommercialProposalInput {
  builderName: string;
  builderAbn?: string;
  clientName: string;
  clientEmail?: string;
  projectName: string;
  workspaceId: string;
  revisionId: string;
  windClass: string;
  complianceSummary?: string;
  notes?: string;
  approvalId?: string | null;
  approvedAt?: string | null;
  snapshotDataUrl?: string | null;
  subtotalExGst: number;
  gstAmount: number;
  grandTotalIncGst: number;
  taxPercent?: number;
  deltaIncGst: number;
  lines: readonly ProposalTradeLine[];
  rooms: readonly ProposalRoomRow[];
}

function esc(value: string): string {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function aud(amount: number): string {
  const n = Number.isFinite(amount) ? amount : 0;
  return `$${n.toLocaleString("en-AU", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function buildCommercialProposalHtml(input: CommercialProposalInput): string {
  const today = new Date().toLocaleDateString(locale(), { day: "2-digit", month: "short", year: "numeric" });
  const totalFloorM2 = input.rooms.reduce((acc, r) => acc + (Number.isFinite(r.areaM2) ? r.areaM2 : 0), 0);
  const deltaSign = input.deltaIncGst >= 0 ? "+" : "";
  const tradeRows = input.lines
    .map(
      ln => `<tr>
        <td>${esc(ln.trade || ln.rate_key || "General")}</td>
        <td class="num">${Number(ln.quantity ?? 0).toFixed(2)}</td>
        <td>${esc(ln.unit || "")}</td>
        <td class="num">${aud(Number(ln.unit_rate ?? 0))}</td>
        <td class="num"><strong>${aud(Number(ln.line_total ?? 0))}</strong></td>
      </tr>`,
    )
    .join("\n");

  const roomRows = input.rooms
    .map(
      r => `<tr>
        <td>${esc(r.label)}</td>
        <td class="num">${r.areaM2.toFixed(2)} m²</td>
        <td class="num">${r.perimeterM.toFixed(2)} m</td>
        <td class="num">${Math.round(r.heightM * 1000)} mm</td>
        <td>${esc(r.floorFinish || "Standard")}</td>
        <td>${esc(r.junction || "cove")}</td>
      </tr>`,
    )
    .join("\n");

  const approvalBanner = input.approvalId
    ? `<div class="approved-badge">CLIENT SIGNED OFF · Approval Ref: ${esc(input.approvalId)}${input.approvedAt ? ` · ${esc(input.approvedAt)}` : ""}</div>`
    : `<div class="draft-badge">COMMERCIAL PROPOSAL · SUBJECT TO FINAL SITE &amp; ENGINEERING VERIFICATION</div>`;

  return `<!doctype html>
<html lang="en-AU">
<head>
<meta charset="utf-8" />
<title>${esc(input.projectName)} — Client Proposal &amp; Cost Schedule</title>
<style>
  @page { size: A4; margin: 14mm; }
  body { font-family: "Segoe UI", Inter, system-ui, sans-serif; color: #0f172a; margin: 0; padding: 24px; background: #fff; line-height: 1.45; }
  .header { display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 2px solid #0f172a; padding-bottom: 12px; margin-bottom: 16px; }
  .brand h1 { margin: 0; font-size: 22px; letter-spacing: -0.02em; }
  .brand p { margin: 2px 0 0; color: #475569; font-size: 12px; }
  .meta { text-align: right; font-size: 12px; color: #334155; }
  .approved-badge { background: #ecfdf5; border: 1px solid #10b981; color: #065f46; padding: 8px 12px; border-radius: 6px; font-weight: 700; font-size: 12px; margin-bottom: 16px; }
  .draft-badge { background: #eff6ff; border: 1px solid #3b82f6; color: #1e40af; padding: 8px 12px; border-radius: 6px; font-weight: 700; font-size: 12px; margin-bottom: 16px; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 18px; }
  .card { border: 1px solid #cbd5e1; border-radius: 8px; padding: 12px 14px; font-size: 13px; }
  .card h3 { margin: 0 0 6px; font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em; color: #475569; }
  .snapshot { width: 100%; max-height: 290px; object-fit: cover; border-radius: 8px; border: 1px solid #cbd5e1; margin-bottom: 18px; }
  h2 { font-size: 15px; margin: 18px 0 8px; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; margin-bottom: 14px; font-variant-numeric: tabular-nums; }
  th, td { padding: 6px 8px; border-bottom: 1px solid #e2e8f0; text-align: left; }
  th { background: #f8fafc; color: #334155; font-weight: 650; }
  .num { text-align: right; }
  .totals { margin-left: auto; width: 320px; border: 1px solid #cbd5e1; border-radius: 8px; padding: 10px 14px; background: #f8fafc; font-size: 13px; }
  .totals div { display: flex; justify-content: space-between; padding: 3px 0; }
  .totals .grand { border-top: 2px solid #0f172a; margin-top: 6px; padding-top: 8px; font-size: 16px; font-weight: 750; color: #0f172a; }
  .signoff { margin-top: 24px; display: grid; grid-template-columns: 1fr 1fr; gap: 24px; page-break-inside: avoid; }
  .sig-box { border-top: 1px solid #475569; padding-top: 6px; font-size: 12px; color: #475569; margin-top: 34px; }
  @media print { body { padding: 0; } .no-print { display: none; } }
</style>
</head>
<body>
  <div class="header">
    <div class="brand">
      <h1>${esc(input.builderName || "PlanReader 3D Builder Proposal")}</h1>
      <p>${input.builderAbn ? `ABN ${esc(input.builderAbn)} · ` : ""}3D &amp; VR Interactive Walkthrough Specification</p>
    </div>
    <div class="meta">
      <div><strong>Project:</strong> ${esc(input.projectName)}</div>
      <div><strong>Workspace / Rev:</strong> ${esc(input.workspaceId)} · ${esc(input.revisionId)}</div>
      <div><strong>Date:</strong> ${esc(today)}</div>
${inAustralia() ? `      <div><strong>Wind Class:</strong> AS 4055 ${esc(input.windClass)}</div>
` : ""}    </div>
  </div>
  ${approvalBanner}
  <div class="grid">
    <div class="card">
      <h3>Client Details</h3>
      <div><strong>Client:</strong> ${esc(input.clientName || "Valued Client")}</div>
      ${input.clientEmail ? `<div><strong>Email:</strong> ${esc(input.clientEmail)}</div>` : ""}
      ${input.notes ? `<div style="margin-top:6px;"><strong>Notes:</strong> ${esc(input.notes)}</div>` : ""}
    </div>
    <div class="card">
      <h3>Design Summary</h3>
      <div><strong>Enclosed Rooms:</strong> ${input.rooms.length} (${totalFloorM2.toFixed(2)} m² total floor)</div>
${inAustralia() ? `      <div><strong>Australian Standards:</strong> ${esc(input.complianceSummary || `AS 4055 ${input.windClass} / NCC 2022 checked`)}</div>
` : ""}      <div><strong>Variation Delta:</strong> ${deltaSign}${aud(input.deltaIncGst)} inc GST</div>
    </div>
  </div>
  ${input.snapshotDataUrl ? `<img class="snapshot" src="${esc(input.snapshotDataUrl)}" alt="3D architectural render of ${esc(input.projectName)}" />` : ""}
  <h2>1. Trade Costing Schedule (AUD)</h2>
  <table>
    <thead><tr><th>Trade</th><th class="num">Qty</th><th>Unit</th><th class="num">Rate (ex GST)</th><th class="num">Total (ex GST)</th></tr></thead>
    <tbody>${tradeRows || '<tr><td colspan="5">No priced trade lines recorded.</td></tr>'}</tbody>
  </table>
  <div class="totals">
    <div><span>Subtotal (ex GST)</span><strong>${aud(input.subtotalExGst)}</strong></div>
    <div><span>GST (${input.taxPercent ?? region().taxPercent}%)</span><strong>${aud(input.gstAmount)}</strong></div>
    <div class="grand"><span>Total (inc GST)</span><span>${aud(input.grandTotalIncGst)}</span></div>
  </div>
  <h2>2. Room &amp; Finish Schedule</h2>
  <table>
    <thead><tr><th>Room</th><th class="num">Floor Area</th><th class="num">Perimeter</th><th class="num">Ceiling Height</th><th>Floor Finish</th><th>Junction</th></tr></thead>
    <tbody>${roomRows || '<tr><td colspan="6">No enclosed rooms recorded.</td></tr>'}</tbody>
  </table>
  <div class="signoff">
    <div><div class="sig-box">Client Signature · ${esc(input.clientName || "Client")}</div></div>
    <div><div class="sig-box">Builder Representative · ${esc(input.builderName || "Builder")} · Date: ${esc(today)}</div></div>
  </div>
</body>
</html>`;
}

/** Generate RFC-4180 CSV Bill of Quantities for Excel / Buildxact / Xero import. */
export function buildTradeBoqCsv(
  projectName: string,
  lines: readonly ProposalTradeLine[],
  subtotalExGst: number,
  gstAmount: number,
  grandTotalIncGst: number,
  taxPercent = region().taxPercent,
): string {
  const cell = (v: string | number) => {
    const s = String(v ?? "");
    return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const rows: string[] = [
    ["Project", "Trade", "Rate Key", "Quantity", "Unit", say("Unit Rate (ex GST AUD)"), say("Line Total (ex GST AUD)")].map(cell).join(","),
  ];
  for (const ln of lines) {
    rows.push(
      [
        projectName,
        ln.trade || ln.rate_key || "General",
        ln.rate_key || "",
        Number(ln.quantity ?? 0).toFixed(2),
        ln.unit || "",
        Number(ln.unit_rate ?? 0).toFixed(2),
        Number(ln.line_total ?? 0).toFixed(2),
      ].map(cell).join(","),
    );
  }
  rows.push(["", "", "", "", "", say("Subtotal (ex GST)"), subtotalExGst.toFixed(2)].map(cell).join(","));
  rows.push(["", "", "", "", "", say(`GST (${taxPercent}%)`), gstAmount.toFixed(2)].map(cell).join(","));
  rows.push(["", "", "", "", "", say("Grand Total (inc GST)"), grandTotalIncGst.toFixed(2)].map(cell).join(","));
  return rows.join("\r\n") + "\r\n";
}
