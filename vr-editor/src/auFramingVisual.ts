/** Australian residential framing visuals for the VR editor (AS 1684 / AS 4440 / AS 4055 cues).
 *
 * Geometry follows the draft wall/roof extents and openings exactly. Member sizes,
 * spacing, bracing capacity and wind class are VR layout cues only — never certified
 * design, FIRM takeoff or a substitute for the structural schedule.
 */
import type { WallVisual } from "./buildPlacement.ts";
import { planLength, openingFits } from "./buildPlacement.ts";
import { wallAssembly, profileDetails } from "./wallProfiles.ts";
import { NOMINAL_TIMBER } from "./constructionDetailLayout.ts";

export const AU_WIND_CLASSES = ["N1", "N2", "N3", "N4", "C1", "C2", "C3"] as const;
export type AuWindClass = typeof AU_WIND_CLASSES[number];

export interface AuWindClassSpec {
  code: AuWindClass;
  cyclonic: boolean;
  standard: "AS 1684.2" | "AS 1684.3";
  designGustMs: number;
  bracingDemandKnPerM2: number;
  maxRodSpacingM: number;
  doubleHoldDown: boolean;
  label: string;
}

const WIND_SPECS: Record<AuWindClass, AuWindClassSpec> = {
  N1: { code: "N1", cyclonic: false, standard: "AS 1684.2", designGustMs: 34, bracingDemandKnPerM2: 0.12, maxRodSpacingM: 3.6, doubleHoldDown: false, label: "N1 (Non-cyclonic low)" },
  N2: { code: "N2", cyclonic: false, standard: "AS 1684.2", designGustMs: 40, bracingDemandKnPerM2: 0.18, maxRodSpacingM: 2.7, doubleHoldDown: false, label: "N2 (Non-cyclonic standard)" },
  N3: { code: "N3", cyclonic: false, standard: "AS 1684.2", designGustMs: 50, bracingDemandKnPerM2: 0.28, maxRodSpacingM: 1.8, doubleHoldDown: false, label: "N3 (Non-cyclonic high)" },
  N4: { code: "N4", cyclonic: false, standard: "AS 1684.2", designGustMs: 61, bracingDemandKnPerM2: 0.40, maxRodSpacingM: 1.5, doubleHoldDown: true, label: "N4 (Non-cyclonic severe)" },
  C1: { code: "C1", cyclonic: true, standard: "AS 1684.3", designGustMs: 50, bracingDemandKnPerM2: 0.34, maxRodSpacingM: 1.2, doubleHoldDown: true, label: "C1 (Cyclonic Region C)" },
  C2: { code: "C2", cyclonic: true, standard: "AS 1684.3", designGustMs: 61, bracingDemandKnPerM2: 0.48, maxRodSpacingM: 1.2, doubleHoldDown: true, label: "C2 (Cyclonic severe)" },
  C3: { code: "C3", cyclonic: true, standard: "AS 1684.3", designGustMs: 74, bracingDemandKnPerM2: 0.65, maxRodSpacingM: 0.9, doubleHoldDown: true, label: "C3 (Cyclonic extreme)" },
};

export function windClassSpec(windClass: AuWindClass = "N2"): AuWindClassSpec {
  return WIND_SPECS[windClass] ?? WIND_SPECS.N2;
}

export type AuMember = { a: [number, number, number]; b: [number, number, number]; width: number; depth: number };
export type AuSheet = {
  origin: [number, number, number];
  along: [number, number, number];
  up: [number, number, number];
  width: number;
  height: number;
  thickness: number;
};
export type AuWallFramingVisual = {
  sheets: AuSheet[];
  straps: AuMember[];
  rods: AuMember[];
  washers: AuMember[];
  hexNuts: AuMember[];
  freeBays: number;
  windClass: AuWindClass;
  bracingCapacityKn: number;
  certified: false;
};
const EPS = 1e-6;
const STUD = NOMINAL_TIMBER.memberWidth;
/** Visual sheet-brace bay: typical AS 1684 plywood panel length band (m). */
const SHEET_MIN = 1.2;
const SHEET_PREF = 2.4;
/** Rods sit near ends / opening jambs (~100 mm practice cue). */
const ROD_INSET = 0.1;
/** Nominal AS 1684 illustrative bracing unit rates (kN/m for F11 ply, kN per X-strap). */
const PLY_BRACE_KN_PER_M = 3.4;
const STRAP_BRACE_KN = 1.5;

type Interval = { lo: number; hi: number };
function freeIntervals(length: number, holes: { offsetM: number; widthM: number }[]): Interval[] {
  const cuts = holes
    .map((h) => ({ lo: h.offsetM, hi: h.offsetM + h.widthM }))
    .filter((h) => h.hi > h.lo)
    .sort((a, b) => a.lo - b.lo);
  const out: Interval[] = [];
  let cursor = 0;
  for (const h of cuts) {
    if (h.lo > cursor + EPS) out.push({ lo: cursor, hi: Math.min(length, h.lo) });
    cursor = Math.max(cursor, h.hi);
  }
  if (cursor < length - EPS) out.push({ lo: cursor, hi: length });
  return out.filter((i) => i.hi - i.lo > 0.05);
}

/** Exact wall-plane AU framing accessories from openings, free solid bays, and wind class. */
export function auWallFramingVisual(wall: WallVisual, windClass: AuWindClass = "N2"): AuWallFramingVisual {
  const spec = windClassSpec(windClass);
  const empty: AuWallFramingVisual = {
    sheets: [], straps: [], rods: [], washers: [], hexNuts: [],
    freeBays: 0, windClass: spec.code, bracingCapacityKn: 0, certified: false,
  };
  const length = planLength(wall.start, wall.end), h = wall.heightM;
  const assembly = wallAssembly(wall.assembly), p = profileDetails(assembly);
  if (p.core !== "timber" || !Number.isFinite(length) || length < 0.3 || length > 200 || !Number.isFinite(h) || h < 0.4 || h > 20) {
    return empty;
  }
  const holes = (wall.openings ?? []).filter((o) => openingFits(wall, o));
  const dx = (wall.end[0] - wall.start[0]) / length, dz = (wall.end[1] - wall.start[1]) / length;
  const depth = Math.min(p.frameMm, assembly.thicknessMm) / 2000;
  const point = (x: number, y: number, z: number): [number, number, number] => [
    wall.start[0] + dx * x - dz * z,
    y,
    wall.start[1] + dz * x + dx * z,
  ];
  const free = freeIntervals(length, holes);
  const sheets: AuSheet[] = [], straps: AuMember[] = [], rods: AuMember[] = [], washers: AuMember[] = [], hexNuts: AuMember[] = [];
  let bracingCapacityKn = 0;

  for (const bay of free) {
    const bayLen = bay.hi - bay.lo;
    if (bayLen >= SHEET_MIN) {
      const panel = Math.min(SHEET_PREF, bayLen - 2 * STUD);
      if (panel >= SHEET_MIN - EPS) {
        const x0 = bay.lo + (bayLen - panel) / 2, y0 = STUD, y1 = h - 2 * STUD;
        if (y1 - y0 > 0.5) {
          const origin = point(x0, y0, depth + 0.012);
          const alongEnd = point(x0 + panel, y0, depth + 0.012);
          const upEnd = point(x0, y1, depth + 0.012);
          sheets.push({
            origin,
            along: [alongEnd[0] - origin[0], alongEnd[1] - origin[1], alongEnd[2] - origin[2]],
            up: [upEnd[0] - origin[0], upEnd[1] - origin[1], upEnd[2] - origin[2]],
            width: panel,
            height: y1 - y0,
            thickness: 0.007,
          });
          bracingCapacityKn += panel * PLY_BRACE_KN_PER_M;
        }
      }
    } else if (bayLen >= 0.9) {
      const x0 = bay.lo + STUD, x1 = bay.hi - STUD, y0 = STUD + 0.05, y1 = h - 2 * STUD - 0.05;
      if (x1 - x0 > 0.4 && y1 - y0 > 0.4) {
        straps.push({ a: point(x0, y0, depth + 0.02), b: point(x1, y1, depth + 0.02), width: 0.03, depth: 0.006 });
        straps.push({ a: point(x1, y0, depth + 0.028), b: point(x0, y1, depth + 0.028), width: 0.03, depth: 0.006 });
        bracingCapacityKn += STRAP_BRACE_KN;
      }
    }
  }

  const rodXs: number[] = [];
  const addRodX = (candidate: number) => {
    if (rodXs.some((existing) => Math.abs(existing - candidate) < 0.06)) return;
    rodXs.push(candidate);
  };

  for (const bay of free) {
    if (bay.hi - bay.lo < ROD_INSET * 2 + STUD) continue;
    const xStart = bay.lo + ROD_INSET;
    const xEnd = bay.hi - ROD_INSET;
    addRodX(xStart);
    addRodX(xEnd);
    // AS 1684.3 cyclonic & high-wind intermediate continuous cyclone tie-down rods
    if (spec.cyclonic || spec.code === "N3" || spec.code === "N4") {
      const span = xEnd - xStart;
      if (span > spec.maxRodSpacingM + 0.15) {
        const count = Math.ceil(span / spec.maxRodSpacingM);
        for (let i = 1; i < count; i++) {
          addRodX(xStart + (span * i) / count);
        }
      }
    }
  }
  for (const o of holes) {
    const left = o.offsetM - ROD_INSET, right = o.offsetM + o.widthM + ROD_INSET;
    if (left > ROD_INSET) addRodX(left);
    if (right < length - ROD_INSET) addRodX(right);
  }
  const bottomY = -0.02, topY = h + STUD * 0.6;
  for (const x of rodXs.sort((a, b) => a - b)) {
    if (x < ROD_INSET * 0.5 || x > length - ROD_INSET * 0.5) continue;
    if (holes.some((o) => x >= o.offsetM - EPS && x <= o.offsetM + o.widthM + EPS)) continue;
    const rodDia = spec.cyclonic ? 0.014 : 0.012; // M12 / M14 threaded cyclone rod
    rods.push({ a: point(x, bottomY, depth + 0.015), b: point(x, topY, depth + 0.015), width: rodDia, depth: rodDia });
    const washerYs = spec.doubleHoldDown ? [0.012, 0.028, h - STUD * 0.5, h + STUD * 0.25] : [0.012, h - STUD * 0.5];
    for (const y of washerYs) {
      washers.push({ a: point(x, y - 0.004, depth + 0.015), b: point(x, y + 0.004, depth + 0.015), width: 0.055, depth: 0.055 });
    }
    // Hex locknuts above top washer and above bottom plate washer
    for (const y of [0.024, h + STUD * 0.42]) {
      hexNuts.push({ a: point(x, y - 0.006, depth + 0.015), b: point(x, y + 0.006, depth + 0.015), width: 0.022, depth: 0.022 });
    }
  }

  return {
    sheets,
    straps,
    rods,
    washers,
    hexNuts,
    freeBays: free.length,
    windClass: spec.code,
    bracingCapacityKn: Math.round(bracingCapacityKn * 100) / 100,
    certified: false,
  };
}

/** AS 4440-style SpeedBrace: zigzag both roof planes, crossing every truss station, wrap to plate. */
export function auSpeedBraceMembers(
  stations: number[],
  at: (u: number, v: number, y: number) => [number, number, number],
  v0: number, vr: number, v1: number,
  yEave: number, yRidge: number,
  h: number,
): AuMember[] {
  if (stations.length < 2) return [];
  const out: AuMember[] = [];
  const thin = 0.004, strap = 0.018;
  for (const side of [v0, v1] as const) {
    for (let i = 0; i + 1 < stations.length; i++) {
      const uA = stations[i], uB = stations[i + 1];
      const forward = i % 2 === 0;
      const yLow = yEave + (yRidge - yEave) * 0.1, yHigh = yRidge - (yRidge - yEave) * 0.1;
      const midV = side + (vr - side) * 0.15;
      const a = at(uA, midV, forward ? yLow : yHigh), b = at(uB, midV, forward ? yHigh : yLow);
      out.push({ a, b, width: strap, depth: thin });
    }
    const uFirst = stations[0], uLast = stations[stations.length - 1];
    for (const u of [uFirst, uLast]) {
      const roof = at(u, side, yEave + 0.02);
      const plate: [number, number, number] = [roof[0], h + 0.02, roof[2]];
      const under: [number, number, number] = [roof[0], h - STUD * 0.3, roof[2]];
      out.push({ a: roof, b: plate, width: strap, depth: thin });
      out.push({ a: plate, b: under, width: strap * 0.9, depth: thin });
    }
  }
  return out;
}

/** Small nail-plate discs at truss joints for visual exactness (not capacity). */
export function auTrussNailPlates(joints: [number, number, number][]): AuMember[] {
  const seen = new Set<string>(), out: AuMember[] = [];
  for (const p of joints) {
    const key = `${p[0].toFixed(3)},${p[1].toFixed(3)},${p[2].toFixed(3)}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ a: [p[0], p[1] - 0.004, p[2]], b: [p[0], p[1] + 0.004, p[2]], width: 0.07, depth: 0.07 });
  }
  return out;
}
