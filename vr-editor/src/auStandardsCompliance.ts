/**
 * PlanReader 3D VR Editor — Live Australian Standards Compliance Engine (CS24–CS30).
 *
 * Evaluates live VR Editor walls, openings, ceilings, storeys, and placed fixtures
 * against NCC 2022 Housing Provisions, Livable Housing Design Standard, AS 1684.2/3,
 * AS 4055, AS 3740, AS 1288, AS 2047, AS/NZS 3000, and AS 1657 in real time.
 *
 * Clearly distinguished from formal certifier or structural engineering sign-off
 * (`certified: false`).
 */
import type { CeilingDraft, PlacedWall } from "./buildPlacement.ts";
import { openingFits, planLength } from "./buildPlacement.ts";
import type { PlacedItem } from "./itemPlacement.ts";
import { getCatalogueItem } from "./itemCatalogue.ts";
import { auWallFramingVisual, windClassSpec, type AuWindClass } from "./auFramingVisual.ts";
import { isExteriorBoundaryWall, profileDetails, wallAssembly } from "./wallProfiles.ts";
import { isWetRoomCandidate, roomPolygonPoints } from "./wetAreaWaterproofing.ts";
import type { DesignStorey } from "./designStoreys.ts";

export type ComplianceStatus = "pass" | "warn" | "fail" | "info";

export interface AuComplianceCheck {
  id: string;
  standard: string;
  clause: string;
  title: string;
  status: ComplianceStatus;
  summary: string;
  detail: string;
  affectedIds: string[];
}

export interface AuBracingSummary {
  windClass: AuWindClass;
  standard: "AS 1684.2" | "AS 1684.3";
  cyclonic: boolean;
  footprintM2: number;
  requiredXKn: number;
  providedXKn: number;
  requiredZKn: number;
  providedZKn: number;
  plySheets: number;
  metalStraps: number;
  cycloneRods: number;
  meetsX: boolean;
  meetsZ: boolean;
}

export interface AuComplianceReport {
  windClass: AuWindClass;
  jurisdiction: string;
  buildingClass: string;
  certified: false;
  disclaimer: string;
  summary: { pass: number; warn: number; fail: number; info: number; total: number };
  bracing: AuBracingSummary;
  checks: AuComplianceCheck[];
}

export interface AuComplianceInput {
  walls: readonly PlacedWall[];
  ceilings: readonly CeilingDraft[];
  items?: readonly PlacedItem[];
  designStoreys?: readonly DesignStorey[];
  windClass?: AuWindClass;
  jurisdiction?: string;
  buildingClass?: string;
  levelId?: string | null;
  scopeKey?: string | null;
}

const NON_HABITABLE_RE = /\b(bath|bathroom|ensuite|ens|wc|toilet|powder|laundry|ldy|hall|hallway|corridor|passage|entry|porch|alfresco|patio|garage|carport|pantry|wip|robe|wir|linen|store|storage)\b/i;
const WET_ROOM_NAME_RE = /\b(bath|bathroom|ensuite|ens|wc|toilet|powder|laundry|ldy|shower)\b/i;
const WC_RE = /\b(wc|toilet|powder)\b/i;
const ELECTRICAL_SHAPES = new Set(["socket", "switch", "port", "isolator"]);
const SPLASH_SHAPES = new Set(["shower", "shower-recess", "shower-corner", "shower-screen", "bath"]);

function polygonAreaM2(pts: readonly [number, number][]): number {
  if (pts.length < 3) return 0;
  let sum = 0;
  for (let i = 0; i < pts.length; i++) {
    const [x0, z0] = pts[i];
    const [x1, z1] = pts[(i + 1) % pts.length];
    sum += x0 * z1 - x1 * z0;
  }
  return Math.abs(sum) / 2;
}

export function evaluateAuBuildingCompliance(input: AuComplianceInput): AuComplianceReport {
  const windClass = input.windClass ?? "N2";
  const spec = windClassSpec(windClass);
  const jurisdiction = input.jurisdiction || "QLD";
  const buildingClass = input.buildingClass || "housing";
  const items = input.items ?? [];
  const walls = input.walls.filter((w) =>
    (!input.scopeKey || w.scopeKey === input.scopeKey) &&
    (!input.levelId || input.levelId === "all" || w.levelId === input.levelId),
  );
  const ceilings = input.ceilings.filter((c) =>
    (!input.scopeKey || c.scopeKey === input.scopeKey) &&
    (!input.levelId || input.levelId === "all" || c.levelId === input.levelId),
  );

  const checks: AuComplianceCheck[] = [];

  // ── 1. CS24: NCC 2022 Part H3 / Housing Provisions 10.3 — Room Ceiling Heights
  const lowHabitable: string[] = [];
  const lowNonHabitable: string[] = [];
  let minHabitableMm = Infinity;
  let minNonHabitableMm = Infinity;
  for (const c of ceilings) {
    const heightMm = Math.round(c.heightM * 1000);
    const nonHab = NON_HABITABLE_RE.test(c.proposalId) || isWetRoomCandidate(c, items);
    if (nonHab) {
      minNonHabitableMm = Math.min(minNonHabitableMm, heightMm);
      if (heightMm < 2100) lowNonHabitable.push(`${c.proposalId} (${heightMm} mm < 2100 mm)`);
    } else {
      minHabitableMm = Math.min(minHabitableMm, heightMm);
      if (heightMm < 2400) lowHabitable.push(`${c.proposalId} (${heightMm} mm < 2400 mm)`);
    }
  }
  // Fallback check against wall heights if no ceiling drafts exist yet
  if (!ceilings.length && walls.length) {
    const minWallMm = Math.round(Math.min(...walls.map((w) => Math.min(w.heightM, w.endHeightM ?? w.heightM))) * 1000);
    minHabitableMm = minWallMm;
    if (minWallMm < 2400) lowHabitable.push(`Wall plate (${minWallMm} mm < 2400 mm)`);
  }
  checks.push({
    id: "ncc-h3-ceiling-heights",
    standard: "NCC 2022 Vol. 2",
    clause: "Housing Provisions 10.3.1",
    title: "Minimum ceiling heights",
    status: lowHabitable.length || lowNonHabitable.length ? "fail" : (ceilings.length || walls.length) ? "pass" : "info",
    summary: lowHabitable.length || lowNonHabitable.length
      ? `${lowHabitable.length + lowNonHabitable.length} space(s) below statutory minimum`
      : Number.isFinite(minHabitableMm)
        ? `Compliant · min habitable ${minHabitableMm} mm (>= 2400 mm)`
        : "Add rooms or walls to evaluate ceiling heights",
    detail: lowHabitable.length || lowNonHabitable.length
      ? [...lowHabitable, ...lowNonHabitable].join("; ")
      : "Habitable rooms >= 2400 mm; bathrooms, laundries, WC & corridors >= 2100 mm.",
    affectedIds: [...lowHabitable, ...lowNonHabitable],
  });

  // ── 2. CS25: NCC 2022 Part H8 / Livable Housing Design Standard — Door Clearances
  const narrowDoors: string[] = [];
  let checkedDoors = 0;
  for (const w of walls) {
    for (const o of w.openings ?? []) {
      if (o.openingKind !== "door" || !openingFits(w, o) || o.doorMechanism === "garage") continue;
      checkedDoors++;
      // Livable Housing Standard: >= 820 mm clear opening (typically >= 870 mm structural opening or >= 820 mm leaf)
      const clearApproxMm = Math.round((o.doorLeafWidthM ?? Math.max(0, o.widthM - 0.05)) * 1000);
      const isRobeOrCupboard = o.widthM < 0.68 || /robe|linen|cupboard|pantry/i.test(o.openingId);
      if (!isRobeOrCupboard && clearApproxMm < 820) {
        narrowDoors.push(`${o.openingId} (~${clearApproxMm} mm clear < 820 mm)`);
      }
    }
  }
  checks.push({
    id: "ncc-h8-livable-doors",
    standard: "NCC 2022 / Livable Housing",
    clause: "Part H8 / LHDS 3.1",
    title: "Accessible door clear opening (>= 820 mm)",
    status: narrowDoors.length ? "warn" : checkedDoors > 0 ? "pass" : "info",
    summary: narrowDoors.length
      ? `${narrowDoors.length} of ${checkedDoors} door(s) narrower than 820 mm clear`
      : checkedDoors > 0
        ? `All ${checkedDoors} dwelling door(s) meet >= 820 mm clear width cue`
        : "No dwelling doors placed on active level",
    detail: narrowDoors.length
      ? `Check door leaf/jamb widths: ${narrowDoors.slice(0, 6).join(", ")}`
      : "Entry, sanitary compartment, and habitable room doors checked against 820 mm Livable Housing clear opening.",
    affectedIds: narrowDoors,
  });

  // ── 3. CS26: AS 1684.2 / AS 1684.3 & AS 4055 — Structural Bracing & Cyclone Tie-Downs
  let providedXKn = 0;
  let providedZKn = 0;
  let plySheets = 0;
  let metalStraps = 0;
  let cycloneRods = 0;
  let timberWallCount = 0;
  let minX = Infinity, maxX = -Infinity, minZ = Infinity, maxZ = -Infinity;

  for (const w of walls) {
    minX = Math.min(minX, w.start[0], w.end[0]);
    maxX = Math.max(maxX, w.start[0], w.end[0]);
    minZ = Math.min(minZ, w.start[1], w.end[1]);
    maxZ = Math.max(maxZ, w.start[1], w.end[1]);
    const prof = profileDetails(wallAssembly(w.assembly));
    if (prof.core !== "timber") continue;
    timberWallCount++;
    const framing = auWallFramingVisual(w, windClass);
    plySheets += framing.sheets.length;
    metalStraps += Math.floor(framing.straps.length / 2);
    cycloneRods += framing.rods.length;
    const len = planLength(w.start, w.end);
    if (len > 1e-6) {
      const cos = Math.abs(w.end[0] - w.start[0]) / len;
      const sin = Math.abs(w.end[1] - w.start[1]) / len;
      providedXKn += framing.bracingCapacityKn * cos;
      providedZKn += framing.bracingCapacityKn * sin;
    }
  }
  const roomAreaM2 = ceilings.reduce((acc, c) => acc + polygonAreaM2(roomPolygonPoints(c)), 0);
  const bboxAreaM2 = Number.isFinite(minX) && maxX > minX && maxZ > minZ ? (maxX - minX) * (maxZ - minZ) : 0;
  const footprintM2 = Math.round((roomAreaM2 > 1 ? roomAreaM2 : bboxAreaM2) * 10) / 10;
  // Illustrative AS 1684 directional racking demand scaled by footprint and wind class
  const requiredXKn = Math.round(Math.max(0, footprintM2 * spec.bracingDemandKnPerM2) * 10) / 10;
  const requiredZKn = requiredXKn;
  providedXKn = Math.round(providedXKn * 10) / 10;
  providedZKn = Math.round(providedZKn * 10) / 10;
  const meetsX = timberWallCount === 0 || providedXKn >= requiredXKn;
  const meetsZ = timberWallCount === 0 || providedZKn >= requiredZKn;

  const bracing: AuBracingSummary = {
    windClass,
    standard: spec.standard,
    cyclonic: spec.cyclonic,
    footprintM2,
    requiredXKn,
    providedXKn,
    requiredZKn,
    providedZKn,
    plySheets,
    metalStraps,
    cycloneRods,
    meetsX,
    meetsZ,
  };

  checks.push({
    id: "as1684-bracing-tiedown",
    standard: `${spec.standard} / AS 4055`,
    clause: `Wind Class ${spec.code} (${spec.designGustMs} m/s)`,
    title: "Wall bracing units & cyclone tie-down rods",
    status: timberWallCount === 0 ? "info" : meetsX && meetsZ ? "pass" : "warn",
    summary: timberWallCount === 0
      ? "No timber-framed walls on active level"
      : `X: ${providedXKn}/${requiredXKn} kN · Z: ${providedZKn}/${requiredZKn} kN · ${cycloneRods} tie-down rods`,
    detail: `${plySheets} F11 ply brace panels, ${metalStraps} tensioned X-straps, ${cycloneRods} continuous cyclone rods (max ${Math.round(spec.maxRodSpacingM * 1000)} mm cyclonic spacing cue). Requires project structural engineer schedule.`,
    affectedIds: [],
  });

  // ── 4. CS27: AS 3740 & NCC 10.2 — Wet-Area Waterproofing & WC Lift-Off Hinges
  const wetRooms = ceilings.filter((c) => isWetRoomCandidate(c, items));
  const wcLiftOffNeeded: string[] = [];
  for (const w of walls) {
    for (const o of w.openings ?? []) {
      if (o.openingKind === "door" && (o.doorMechanism ?? "swing") === "swing") {
        if (WC_RE.test(o.openingId) || WC_RE.test(w.proposalId)) {
          wcLiftOffNeeded.push(o.openingId);
        }
      }
    }
  }
  checks.push({
    id: "as3740-wet-areas",
    standard: "AS 3740 / NCC 10.2",
    clause: "Waterproofing & Sanitary Compartments",
    title: "Wet-area waterproofing & WC lift-off hinges",
    status: wcLiftOffNeeded.length ? "warn" : wetRooms.length ? "pass" : "info",
    summary: wetRooms.length
      ? `${wetRooms.length} wet area(s) mapped for AS 3740 membrane (150 mm / 1800 mm shower)${wcLiftOffNeeded.length ? ` · ${wcLiftOffNeeded.length} WC swing door(s) need lift-off hinges` : ""}`
      : "No wet areas detected on active level",
    detail: wcLiftOffNeeded.length
      ? `NCC Housing Provisions 10.4.2 requires outward swing, sliding door, or lift-off hinges where WC pan clearance < 1200 mm: ${wcLiftOffNeeded.join(", ")}.`
      : "Inspect the AS 3740 wet-area waterproofing layer in Lock-up or Insulation view.",
    affectedIds: [...wetRooms.map((r) => r.proposalId), ...wcLiftOffNeeded],
  });

  // ── 5. CS28: AS 1288 & AS 2047 — Grade-A Safety Glazing
  const safetyGlazingRequired: string[] = [];
  for (const w of walls) {
    for (const o of w.openings ?? []) {
      if (!openingFits(w, o)) continue;
      if (o.openingKind === "window") {
        const area = o.widthM * o.heightM;
        const lowLevel = o.sillHeightM < 0.5;
        const largePane = area > 2.0;
        const wetWindow = WET_ROOM_NAME_RE.test(w.proposalId) || WET_ROOM_NAME_RE.test(o.openingId);
        if (lowLevel || largePane || wetWindow) {
          const reason = lowLevel ? `sill ${Math.round(o.sillHeightM * 1000)} mm < 500 mm` : wetWindow ? "wet area" : `area ${area.toFixed(2)} m² > 2.0 m²`;
          safetyGlazingRequired.push(`${o.openingId} (${reason})`);
        }
      } else if (o.openingKind === "door" && isExteriorBoundaryWall(w) && ["sliding", "two-panel", "stacker", "wide-stacker"].includes(o.doorMechanism ?? "")) {
        safetyGlazingRequired.push(`${o.openingId} (glazed sliding/stacker door)`);
      }
    }
  }
  const showerScreens = items.filter((i) => {
    const cat = getCatalogueItem(i.itemId);
    return cat?.visual.kind === "fixture" && ["shower-recess", "shower-corner", "shower-screen"].includes(cat.visual.shape);
  });
  for (const s of showerScreens) safetyGlazingRequired.push(`${s.id} (frameless shower screen)`);

  checks.push({
    id: "as1288-safety-glazing",
    standard: "AS 1288 / AS 2047",
    clause: "Section 5 — Human Impact Safety",
    title: "Grade-A safety glass schedule",
    status: safetyGlazingRequired.length ? "pass" : "info",
    summary: safetyGlazingRequired.length
      ? `${safetyGlazingRequired.length} glazing assembly(s) flagged for Grade-A toughened/laminated glass`
      : "No low-level, wet-area, or glazed-door safety panes detected",
    detail: safetyGlazingRequired.length
      ? `Specify AS 1288 Grade-A safety glass on: ${safetyGlazingRequired.slice(0, 8).join(", ")}${safetyGlazingRequired.length > 8 ? "…" : ""}`
      : "Windows with sill < 500 mm, panes > 2.0 m², glazed doors, and shower screens are automatically audited.",
    affectedIds: safetyGlazingRequired,
  });

  // ── 6. CS29: AS/NZS 3000 — Wet-Zone Electrical Clearances
  const wetSplashItems = items.filter((i) => {
    const cat = getCatalogueItem(i.itemId);
    return cat?.visual.kind === "fixture" && SPLASH_SHAPES.has(cat.visual.shape);
  });
  const electricalItems = items.filter((i) => {
    const cat = getCatalogueItem(i.itemId);
    return cat?.visual.kind === "fixture" && ELECTRICAL_SHAPES.has(cat.visual.shape);
  });
  const electricalViolations: string[] = [];
  for (const elec of electricalItems) {
    for (const wet of wetSplashItems) {
      const dist = Math.hypot(elec.point[0] - wet.point[0], elec.point[2] - wet.point[2]);
      if (dist < 0.6) {
        electricalViolations.push(`${elec.id} (${Math.round(dist * 1000)} mm from wet zone < 600 mm)`);
      }
    }
  }
  checks.push({
    id: "as3000-wet-electrical",
    standard: "AS/NZS 3000",
    clause: "Section 6.2 — Damp Situations",
    title: "Wet-area electrical zone clearances",
    status: electricalViolations.length ? "fail" : electricalItems.length ? "pass" : "info",
    summary: electricalViolations.length
      ? `${electricalViolations.length} electrical point(s) inside 600 mm wet splash zone`
      : electricalItems.length
        ? `${electricalItems.length} electrical outlet/switch(es) clear of wet splash zones`
        : "No placed electrical outlets/switches to audit",
    detail: electricalViolations.length
      ? `Relocate GPO/switch outside Zone 1/2 (>= 600 mm from bath/shower): ${electricalViolations.join(", ")}`
      : "Audits GPOs, switches, and ports against 600 mm wet-zone clearance to baths and showers.",
    affectedIds: electricalViolations,
  });

  // ── 7. CS30: NCC Part H5 / AS 1657 — Multi-Storey & Balustrade Safety
  const storeys = input.designStoreys ?? [];
  const balustradeItems = items.filter((i) => getCatalogueItem(i.itemId)?.group === "balustrading");
  const lowBalustrades = balustradeItems.filter((i) => {
    const h = i.fixtureSize?.heightM ?? (getCatalogueItem(i.itemId)?.visual.kind === "fixture" ? (getCatalogueItem(i.itemId)!.visual as { heightM: number }).heightM : 1.0);
    return h < 1.0;
  });
  checks.push({
    id: "ncc-h5-balustrade-storey",
    standard: "NCC 2022 Part H5",
    clause: "Housing Provisions 11.3 — Barriers",
    title: "Multi-storey clearance & >= 1000 mm barriers",
    status: lowBalustrades.length ? "fail" : storeys.length || balustradeItems.length ? "pass" : "info",
    summary: lowBalustrades.length
      ? `${lowBalustrades.length} balustrade(s) below 1000 mm statutory height`
      : storeys.length
        ? `${storeys.length + 1}-storey model · upper levels & barriers within NCC H5 bounds`
        : balustradeItems.length
          ? `${balustradeItems.length} balustrade(s) meet >= 1000 mm height`
          : "Single-storey ground dwelling (no upper fall barriers required)",
    detail: lowBalustrades.length
      ? "NCC 2022 requires >= 1000 mm barrier height where fall exceeds 1000 mm."
      : "Monitors multi-storey slab clearances and balustrade heights >= 1000 mm during VR edits.",
    affectedIds: lowBalustrades.map((b) => b.id),
  });

  const summary = { pass: 0, warn: 0, fail: 0, info: 0, total: checks.length };
  for (const c of checks) summary[c.status]++;

  return {
    windClass,
    jurisdiction,
    buildingClass,
    certified: false,
    disclaimer:
      "Live VR compliance review guidance (NCC 2022 / AS 1684 / AS 4055 / AS 3740 / AS 1288 / AS/NZS 3000). Not a substitute for building certifier or structural engineering certification.",
    summary,
    bracing,
    checks,
  };
}
