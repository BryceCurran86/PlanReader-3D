import test from "node:test";
import assert from "node:assert/strict";
import { buildCommercialProposalHtml, buildTradeBoqCsv } from "../src/commercialProposal.ts";

test("buildCommercialProposalHtml produces print-ready A4 proposal with XSS escaping, rooms, trades, GST and sign-off", () => {
  const html = buildCommercialProposalHtml({
    builderName: "Curran Homes <QLD>",
    builderAbn: "12 345 678 901",
    clientName: "Jane & John Smith",
    clientEmail: "smith@example.com",
    projectName: "Lot 1732 Mangrove",
    workspaceId: "lot1732",
    revisionId: "rev-42",
    windClass: "N2",
    complianceSummary: "AS 4055 N2 · 4 pass",
    notes: "Raked ceilings & square set throughout",
    approvalId: "APR-LOT1732-1001",
    approvedAt: "2026-12-26",
    subtotalExGst: 167920.42,
    gstAmount: 16792.04,
    grandTotalIncGst: 184712.46,
    deltaIncGst: 4200.0,
    lines: [
      { trade: "Plasterboard & Square Set", quantity: 384.2, unit: "m2", unit_rate: 45, line_total: 17289 },
    ],
    rooms: [
      { label: "Living / Dining", areaM2: 56.2, perimeterM: 31.4, heightM: 2.57, floorFinish: "vinyl", junction: "square-set" },
    ],
  });

  assert.match(html, /Curran Homes &lt;QLD&gt;/);
  assert.match(html, /Jane &amp; John Smith/);
  assert.match(html, /APR-LOT1732-1001/);
  assert.match(html, /\$184,712\.46/);
  assert.match(html, /Plasterboard &amp; Square Set/);
  assert.match(html, /56\.20 m²/);
  assert.match(html, /square-set/);
});

test("buildTradeBoqCsv exports RFC-4180 CSV with trade lines, subtotal, GST and grand total", () => {
  const csv = buildTradeBoqCsv(
    "Lot 1732, Mangrove",
    [{ trade: "Plasterboard", rate_key: "pb_wall", quantity: 384.2, unit: "m2", unit_rate: 45, line_total: 17289 }],
    167920.42,
    16792.04,
    184712.46,
  );
  assert.match(csv, /"Lot 1732, Mangrove",Plasterboard,pb_wall,384\.20,m2,45\.00,17289\.00/);
  assert.match(csv, /Subtotal \(ex GST\),167920\.42/);
  assert.match(csv, /Grand Total \(inc GST\),184712\.46/);
});
