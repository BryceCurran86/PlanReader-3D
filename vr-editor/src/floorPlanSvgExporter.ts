/** Printable Dimensioned 2D Architectural Floor Plan SVG Exporter (Item 3).
 *
 * Pure deterministic TypeScript — converts live VR Editor walls, openings,
 * room schedule & lot boundary into a print-ready scaled A3/A4 vector SVG.
 */
import type { CeilingDraft, PlacedWall } from "./buildPlacement.ts";
import { planLength } from "./buildPlacement.ts";
import { swingLeafSpan } from "./localDoorMotion.ts";
import type { SiteBounds } from "./siteFence.ts";
import { computeRoomSchedule } from "./vrEditorToolkit.ts";

function escXml(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

export function buildDimensionedFloorPlanSvg(opts: {
  projectName: string;
  levelLabel: string;
  walls: readonly PlacedWall[];
  ceilings: readonly CeilingDraft[];
  levelId: string;
  scopeKey: string;
  siteBounds?: SiteBounds | null;
}): string {
  const scopedWalls = opts.walls.filter(w => w.levelId === opts.levelId && w.scopeKey === opts.scopeKey);
  const rooms = computeRoomSchedule(opts.walls, opts.ceilings, opts.levelId, opts.scopeKey);

  const allX: number[] = [];
  const allZ: number[] = [];
  for (const w of scopedWalls) {
    allX.push(w.start[0], w.end[0]);
    allZ.push(w.start[1], w.end[1]);
  }
  if (opts.siteBounds) {
    allX.push(opts.siteBounds.minX, opts.siteBounds.maxX);
    allZ.push(opts.siteBounds.minZ, opts.siteBounds.maxZ);
  }
  const minX = allX.length ? Math.min(...allX) - 1.0 : -5;
  const maxX = allX.length ? Math.max(...allX) + 1.0 : 5;
  const minZ = allZ.length ? Math.min(...allZ) - 1.0 : -5;
  const maxZ = allZ.length ? Math.max(...allZ) + 1.0 : 5;

  const spanX = Math.max(2, maxX - minX);
  const spanZ = Math.max(2, maxZ - minZ);
  const svgW = 1180;
  const svgH = 840;
  const padL = 60;
  const padT = 70;
  const drawW = svgW - 120;
  const drawH = svgH - 180;
  const scale = Math.min(drawW / spanX, drawH / spanZ);

  const tx = (x: number) => Math.round((padL + (x - minX) * scale) * 10) / 10;
  const tz = (z: number) => Math.round((padT + (z - minZ) * scale) * 10) / 10;

  const elems: string[] = [];

  // Lot boundary dashed box
  if (opts.siteBounds) {
    const bx = tx(opts.siteBounds.minX);
    const bz = tz(opts.siteBounds.minZ);
    const bw = Math.round((opts.siteBounds.maxX - opts.siteBounds.minX) * scale * 10) / 10;
    const bh = Math.round((opts.siteBounds.maxZ - opts.siteBounds.minZ) * scale * 10) / 10;
    elems.push(`<rect x="${bx}" y="${bz}" width="${bw}" height="${bh}" fill="#f8fafc" stroke="#64748b" stroke-width="1.5" stroke-dasharray="8 5" />`);
    elems.push(`<text x="${bx + 6}" y="${bz - 6}" font-size="11" fill="#475569">LOT BOUNDARY (${(opts.siteBounds.maxX - opts.siteBounds.minX).toFixed(1)} m × ${(opts.siteBounds.maxZ - opts.siteBounds.minZ).toFixed(1)} m)</text>`);
  }

  // Walls + door swings + window glazing + wall length dimension labels
  for (const w of scopedWalls) {
    const x1 = tx(w.start[0]);
    const y1 = tz(w.start[1]);
    const x2 = tx(w.end[0]);
    const y2 = tz(w.end[1]);
    const isExt = (w.assembly?.profile ?? "").startsWith("external") || (w.assembly?.profile ?? "").includes("brick");
    const strokeW = isExt ? Math.max(4, Math.min(9, 0.14 * scale)) : Math.max(2.5, Math.min(6, 0.09 * scale));
    elems.push(`<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${isExt ? "#0f172a" : "#334155"}" stroke-width="${strokeW.toFixed(1)}" stroke-linecap="square" />`);

    const lenM = planLength(w.start, w.end);
    const ux = (w.end[0] - w.start[0]) / Math.max(lenM, 1e-6);
    const uz = (w.end[1] - w.start[1]) / Math.max(lenM, 1e-6);
    const nx = -uz;
    const nz = ux;

    // Openings (swing doors = green leaf + arc; windows = orange double glass line; passages = dashed)
    for (const o of w.openings) {
      const ox1 = tx(w.start[0] + ux * o.offsetM);
      const oy1 = tz(w.start[1] + uz * o.offsetM);
      const ox2 = tx(w.start[0] + ux * (o.offsetM + o.widthM));
      const oy2 = tz(w.start[1] + uz * (o.offsetM + o.widthM));
      elems.push(`<line x1="${ox1}" y1="${oy1}" x2="${ox2}" y2="${oy2}" stroke="#ffffff" stroke-width="${(strokeW + 1.5).toFixed(1)}" />`);
      if (o.openingKind === "door" && o.doorMechanism !== "swing" && o.doorMechanism !== undefined) {
        elems.push(`<line x1="${ox1}" y1="${oy1}" x2="${ox2}" y2="${oy2}" stroke="#15803d" stroke-width="2" />`);
      } else if (o.openingKind === "door" && o.doorSwingUnverified) {
        elems.push(`<line x1="${ox1}" y1="${oy1}" x2="${ox2}" y2="${oy2}" stroke="#15803d" stroke-width="2" />`);
      } else if (o.openingKind === "door") {
        const span = swingLeafSpan(o);
        const sign = o.doorHingeEnd === "end" ? -1 : 1;
        const side = o.doorSwingSide === "left" ? 1 : -1;
        const hinge = span.offset + (sign === -1 ? span.width : 0);
        const hx = w.start[0] + ux * hinge, hz = w.start[1] + uz * hinge;
        const leafX = tx(hx + nx * side * span.width);
        const leafY = tz(hz + nz * side * span.width);
        const closedX = tx(hx + ux * sign * span.width);
        const closedY = tz(hz + uz * sign * span.width);
        const r = Math.round(span.width * scale * 10) / 10;
        elems.push(`<line x1="${tx(hx)}" y1="${tz(hz)}" x2="${leafX}" y2="${leafY}" stroke="#15803d" stroke-width="2" />`);
        elems.push(`<path d="M ${closedX} ${closedY} A ${r} ${r} 0 0 ${sign * side > 0 ? 1 : 0} ${leafX} ${leafY}" fill="none" stroke="#15803d" stroke-width="1.2" stroke-dasharray="3 2" />`);
      } else if (o.openingKind === "window") {
        elems.push(`<line x1="${ox1}" y1="${oy1}" x2="${ox2}" y2="${oy2}" stroke="#ea580c" stroke-width="3" />`);
      } else {
        elems.push(`<line x1="${ox1}" y1="${oy1}" x2="${ox2}" y2="${oy2}" stroke="#ca8a04" stroke-width="1.5" stroke-dasharray="4 3" />`);
      }
    }

    // Dimension text for walls >= 1.2m
    if (lenM >= 1.2) {
      const mx = (x1 + x2) / 2 + nx * 12;
      const my = (y1 + y2) / 2 + nz * 12;
      elems.push(`<text x="${mx.toFixed(1)}" y="${my.toFixed(1)}" font-size="10" fill="#1e293b" text-anchor="middle">${Math.round(lenM * 1000)}</text>`);
    }
  }

  // Room labels + m²
  for (const r of rooms) {
    const rx = tx(r.centroid[0]);
    const rz = tz(r.centroid[1]);
    elems.push(`<text x="${rx}" y="${rz - 4}" font-size="12" font-weight="700" fill="#0f172a" text-anchor="middle">${escXml(r.label)}</text>`);
    elems.push(`<text x="${rx}" y="${rz + 11}" font-size="11" fill="#0f766e" text-anchor="middle">${r.areaM2.toFixed(2)} m²</text>`);
  }

  const totalArea = rooms.reduce((s, r) => s + r.areaM2, 0);
  const scaleBarPx = Math.round(2.0 * scale * 10) / 10; // 2 metre scale bar

  return `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${svgW} ${svgH}" width="${svgW}" height="${svgH}" font-family="Segoe UI, Arial, sans-serif">
  <rect width="${svgW}" height="${svgH}" fill="#ffffff" />
  <rect x="20" y="20" width="${svgW - 40}" height="${svgH - 40}" fill="none" stroke="#0f172a" stroke-width="2" />
  <text x="38" y="48" font-size="18" font-weight="700" fill="#0f172a">${escXml(opts.projectName)} — ${escXml(opts.levelLabel)} (2D Floor Plan)</text>
  <text x="${svgW - 38}" y="48" font-size="12" fill="#475569" text-anchor="end">N ↑  |  Dimensions in mm  |  Local Draft</text>
  ${elems.join("\n  ")}
  <line x1="20" y1="${svgH - 86}" x2="${svgW - 20}" y2="${svgH - 86}" stroke="#0f172a" stroke-width="1.5" />
  <text x="38" y="${svgH - 60}" font-size="13" font-weight="700" fill="#0f172a">PlanReader 3D Architectural Sheet</text>
  <text x="38" y="${svgH - 40}" font-size="11" fill="#475569">Walls: ${scopedWalls.length} · Enclosed Rooms: ${rooms.length} · Total Enclosed Floor Area: ${totalArea.toFixed(2)} m²</text>
  <line x1="${svgW - 60 - scaleBarPx}" y1="${svgH - 48}" x2="${svgW - 60}" y2="${svgH - 48}" stroke="#0f172a" stroke-width="3" />
  <text x="${svgW - 60 - scaleBarPx / 2}" y="${svgH - 56}" font-size="11" fill="#0f172a" text-anchor="middle">2.0 m scale</text>
</svg>`;
}
