/**
 * Australian Architectural Finish Swatches & Printable Client Selections Schedule PDF.
 * Colorbond Steel (roof/fascia/gutter), Dulux Interior Wall Paint, Engineered Stone,
 * Joinery & Flooring presets with indicative AUD upgrade deltas.
 */

import { inAustralia, locale, region, sayPage } from "./region.ts";

export interface FinishSwatch {
  id: string;
  category: "roof" | "wall" | "floor" | "cabinetry" | "benchtop";
  brand: string;
  label: string;
  hex: string;
  colorInt: number;
  deltaAud: number;
  floorHint?: "timber" | "tile" | "carpet" | "vinyl" | "concrete";
}

export const AU_COLORBOND_SWATCHES: readonly FinishSwatch[] = [
  { id: "cb-monument", category: "roof", brand: "Colorbond", label: "Monument", hex: "#323639", colorInt: 0x323639, deltaAud: 0 },
  { id: "cb-basalt", category: "roof", brand: "Colorbond", label: "Basalt", hex: "#5b6166", colorInt: 0x5b6166, deltaAud: 0 },
  { id: "cb-surfmist", category: "roof", brand: "Colorbond", label: "Surfmist", hex: "#e1e3de", colorInt: 0xe1e3de, deltaAud: 0 },
  { id: "cb-shale-grey", category: "roof", brand: "Colorbond", label: "Shale Grey", hex: "#babdb9", colorInt: 0xbabdb9, deltaAud: 0 },
  { id: "cb-woodland-grey", category: "roof", brand: "Colorbond", label: "Woodland Grey", hex: "#4d524c", colorInt: 0x4d524c, deltaAud: 450 },
  { id: "cb-ironstone", category: "roof", brand: "Colorbond", label: "Ironstone", hex: "#3c464f", colorInt: 0x3c464f, deltaAud: 450 },
  { id: "cb-dune", category: "roof", brand: "Colorbond", label: "Dune", hex: "#b7b1a5", colorInt: 0xb7b1a5, deltaAud: 350 },
  { id: "cb-windspray", category: "roof", brand: "Colorbond", label: "Windspray", hex: "#8c9495", colorInt: 0x8c9495, deltaAud: 350 },
];

export const AU_DULUX_WALL_SWATCHES: readonly FinishSwatch[] = [
  { id: "dulux-lexicon-qtr", category: "wall", brand: "Dulux", label: "Lexicon Quarter", hex: "#f4f5f4", colorInt: 0xf4f5f4, deltaAud: 0 },
  { id: "dulux-natural-white", category: "wall", brand: "Dulux", label: "Natural White", hex: "#f3f1ea", colorInt: 0xf3f1ea, deltaAud: 0 },
  { id: "dulux-vivid-white", category: "wall", brand: "Dulux", label: "Vivid White", hex: "#f8f9f8", colorInt: 0xf8f9f8, deltaAud: 0 },
  { id: "dulux-hog-bristle-half", category: "wall", brand: "Dulux", label: "Hog Bristle Half", hex: "#e2d9c8", colorInt: 0xe2d9c8, deltaAud: 380 },
  { id: "dulux-whisper-white", category: "wall", brand: "Dulux", label: "Whisper White", hex: "#f1ede2", colorInt: 0xf1ede2, deltaAud: 0 },
  { id: "dulux-tranquil-retreat", category: "wall", brand: "Dulux", label: "Tranquil Retreat", hex: "#cbc7be", colorInt: 0xcbc7be, deltaAud: 520 },
];

export const AU_FLOOR_SWATCHES: readonly FinishSwatch[] = [
  { id: "fl-hybrid-oak", category: "floor", brand: "Coastal Hybrid", label: "Blackbutt / Coastal Oak", hex: "#c8a97e", colorInt: 0xc8a97e, deltaAud: 1850, floorHint: "timber" },
  { id: "fl-vinyl-plank", category: "floor", brand: "Karndean", label: "Warm Oak Vinyl Plank", hex: "#bfa17b", colorInt: 0xbfa17b, deltaAud: 0, floorHint: "vinyl" },
  { id: "fl-porcelain-tile", category: "floor", brand: "Beaumont Tiles", label: "600x600 Matt Porcelain", hex: "#d6d3cb", colorInt: 0xd6d3cb, deltaAud: 2400, floorHint: "tile" },
  { id: "fl-plush-carpet", category: "floor", brand: "Godfrey Hirst", label: "Solution-Dyed Plush Carpet", hex: "#9c9489", colorInt: 0x9c9489, deltaAud: 650, floorHint: "carpet" },
  { id: "fl-polished-conc", category: "floor", brand: "Architectural", label: "Honed Concrete", hex: "#9fa3a6", colorInt: 0x9fa3a6, deltaAud: 3200, floorHint: "concrete" },
];

export const AU_CABINETRY_SWATCHES: readonly FinishSwatch[] = [
  { id: "cab-polar-white", category: "cabinetry", brand: "Laminex", label: "Polar White Silk", hex: "#f4f3ef", colorInt: 0xf4f3ef, deltaAud: 0 },
  { id: "cab-natural-oak", category: "cabinetry", brand: "Polytec", label: "Prime Oak Woodmatt", hex: "#b8956a", colorInt: 0xb8956a, deltaAud: 1450 },
  { id: "cab-sage-green", category: "cabinetry", brand: "Laminex", label: "Spinifex / Calm Sage", hex: "#8b9889", colorInt: 0x8b9889, deltaAud: 1650 },
  { id: "cab-charcoal", category: "cabinetry", brand: "Polytec", label: "Cinder / Matte Charcoal", hex: "#383d41", colorInt: 0x383d41, deltaAud: 1200 },
];

export const AU_BENCHTOP_SWATCHES: readonly FinishSwatch[] = [
  { id: "top-calacatta", category: "benchtop", brand: "Caesarstone", label: "Calacatta Nuvo (Silica-Free)", hex: "#f2f0eb", colorInt: 0xf2f0eb, deltaAud: 2200 },
  { id: "top-cloudburst", category: "benchtop", brand: "Caesarstone", label: "Cloudburst Concrete", hex: "#dedcd6", colorInt: 0xdedcd6, deltaAud: 1800 },
  { id: "top-pure-white", category: "benchtop", brand: "Smartstone", label: "Absolute Blanc 20mm", hex: "#f7f7f5", colorInt: 0xf7f7f5, deltaAud: 0 },
  { id: "top-rugged-dark", category: "benchtop", brand: "Caesarstone", label: "Rugged Concrete Charcoal", hex: "#5a5d60", colorInt: 0x5a5d60, deltaAud: 2100 },
];

export interface ClientSelectionRecord {
  roof?: FinishSwatch;
  wall?: FinishSwatch;
  floor?: FinishSwatch;
  cabinetry?: FinishSwatch;
  benchtop?: FinishSwatch;
}

export function computeSelectionDeltaAud(sel: ClientSelectionRecord): number {
  if (!inAustralia()) return 0;          // these are Australian prices
  return (
    (sel.roof?.deltaAud ?? 0) +
    (sel.wall?.deltaAud ?? 0) +
    (sel.floor?.deltaAud ?? 0) +
    (sel.cabinetry?.deltaAud ?? 0) +
    (sel.benchtop?.deltaAud ?? 0)
  );
}

function esc(v: string): string {
  return String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function buildSelectionsScheduleHtml(params: {
  builderName: string;
  clientName: string;
  projectName: string;
  workspaceId: string;
  selections: ClientSelectionRecord;
  baseTotalIncGst: number;
  snapshotDataUrl?: string | null;
}): string {
  const today = new Date().toLocaleDateString(locale(), { day: "2-digit", month: "short", year: "numeric" });
  const delta = computeSelectionDeltaAud(params.selections);
  const adjustedTotal = params.baseTotalIncGst + delta * (1 + region().taxPercent / 100);
  const rows: Array<{ area: string; swatch?: FinishSwatch }> = [
    { area: "Roof, Fascia & Gutters", swatch: params.selections.roof },
    { area: "Interior Wall Paint", swatch: params.selections.wall },
    { area: "Primary Flooring", swatch: params.selections.floor },
    { area: "Kitchen & Vanity Cabinetry", swatch: params.selections.cabinetry },
    { area: "Stone Benchtops", swatch: params.selections.benchtop },
  ];
  const tableBody = rows
    .map(r => {
      const s = r.swatch;
      const chip = s
        ? `<span style="display:inline-block;width:16px;height:16px;border-radius:4px;border:1px solid #94a3b8;background:${esc(s.hex)};vertical-align:middle;margin-right:8px"></span>`
        : "";
      return `<tr>
        <td><strong>${esc(r.area)}</strong></td>
        <td>${s ? inAustralia() ? esc(s.brand) : "Colour match" : "Standard Allowance"}</td>
        <td>${chip}${s ? esc(s.label) : "Builder Standard"}</td>
        <td style="text-align:right">${s && s.deltaAud > 0 && inAustralia() ? `+$${s.deltaAud.toLocaleString("en-AU", { minimumFractionDigits: 2 })}` : "Included"}</td>
      </tr>`;
    })
    .join("\n");

  return sayPage(`<!doctype html>
<html lang="en-AU">
<head>
<meta charset="utf-8" />
<title>${esc(params.projectName)} — Client Colour &amp; Selections Schedule</title>
<style>
  @page { size: A4; margin: 14mm; }
  body { font-family: "Segoe UI", Inter, system-ui, sans-serif; color: #0f172a; margin: 0; padding: 24px; line-height: 1.45; }
  .head { display: flex; justify-content: space-between; border-bottom: 2px solid #0f172a; padding-bottom: 10px; margin-bottom: 16px; }
  h1 { margin: 0; font-size: 21px; }
  .meta { text-align: right; font-size: 12px; color: #475569; }
  .snap { width: 100%; max-height: 260px; object-fit: cover; border-radius: 8px; border: 1px solid #cbd5e1; margin-bottom: 16px; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; margin-bottom: 16px; }
  th, td { padding: 8px 10px; border-bottom: 1px solid #e2e8f0; text-align: left; }
  th { background: #f8fafc; font-weight: 650; }
  .summary { margin-left: auto; width: 340px; border: 1px solid #cbd5e1; border-radius: 8px; padding: 12px 14px; background: #f8fafc; font-size: 13px; }
  .summary div { display: flex; justify-content: space-between; padding: 3px 0; }
  .summary .grand { border-top: 2px solid #0f172a; margin-top: 6px; padding-top: 8px; font-weight: 750; font-size: 15px; }
  .sigs { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; margin-top: 36px; }
  .sig { border-top: 1px solid #475569; padding-top: 6px; font-size: 12px; color: #475569; }
</style>
</head>
<body>
  <div class="head">
    <div>
      <h1>${esc(params.builderName || "PlanReader Builder")}</h1>
      <div style="font-size:12px;color:#475569">Client Colour &amp; Finish Selections Schedule</div>
    </div>
    <div class="meta">
      <div><strong>Project:</strong> ${esc(params.projectName)} (${esc(params.workspaceId)})</div>
      <div><strong>Client:</strong> ${esc(params.clientName || "Valued Client")}</div>
      <div><strong>Date:</strong> ${esc(today)}</div>
    </div>
  </div>
  ${params.snapshotDataUrl ? `<img class="snap" src="${esc(params.snapshotDataUrl)}" alt="3D preview" />` : ""}
  <table>
    <thead><tr><th>Selection Area</th><th>Brand / Range</th><th>Colour / Finish</th><th style="text-align:right">Upgrade Delta (ex GST)</th></tr></thead>
    <tbody>${tableBody}</tbody>
  </table>
  <div class="summary">
    <div><span>Base Estimate (inc GST)</span><strong>$${params.baseTotalIncGst.toLocaleString("en-AU", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</strong></div>
    <div><span>Selections Upgrade (ex GST)</span><strong>+$${delta.toLocaleString("en-AU", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</strong></div>
    <div class="grand"><span>Adjusted Total (inc GST)</span><span>$${adjustedTotal.toLocaleString("en-AU", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</span></div>
  </div>
  <div class="sigs">
    <div class="sig">Client Approval Signature · ${esc(params.clientName || "Client")}</div>
    <div class="sig">Builder Representative · ${esc(params.builderName || "Builder")} · ${esc(today)}</div>
  </div>
</body>
</html>`);
}
