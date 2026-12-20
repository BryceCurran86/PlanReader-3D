/** PlanReader VR Editor Architectural & Builder Toolkit (PV21–PV35).
 *
 * Pure deterministic local design utilities — never creates verified source
 * measurement authority or modifies read-only source manifests.
 */
import type { CeilingDraft, PlacedWall, PlanPoint } from "./buildPlacement.ts";
import { newPlacementId, planLength } from "./buildPlacement.ts";
import type { WallAdditionOpening } from "./wallAdditionProtocol.ts";
import { pointInPolygon2D } from "./wetAreaWaterproofing.ts";
import { extractWallGraphTopology } from "./wallGraphTopology.ts";
import { defaultWallAssembly, type WallProfileId } from "./wallProfiles.ts";

export type Point3D = readonly [number, number, number];

/* ── PV21: 3D Laser Tape Measure ──────────────────────────────────────────── */
export type LaserMeasurement = {
  distanceM: number;
  distanceMm: number;
  horizontalM: number;
  verticalM: number;
  slopeDeg: number;
};

export function measureLaserSegment(a: Point3D, b: Point3D): LaserMeasurement {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const dz = b[2] - a[2];
  const horiz = Math.hypot(dx, dz);
  const dist3d = Math.hypot(horiz, dy);
  const slopeDeg = horiz > 1e-6 ? (Math.atan2(Math.abs(dy), horiz) * 180) / Math.PI : Math.abs(dy) > 1e-6 ? 90 : 0;
  return {
    distanceM: Math.round(dist3d * 1000) / 1000,
    distanceMm: Math.round(dist3d * 1000),
    horizontalM: Math.round(horiz * 1000) / 1000,
    verticalM: Math.round(Math.abs(dy) * 1000) / 1000,
    slopeDeg: Math.round(slopeDeg * 10) / 10,
  };
}

export function measureLaserPolyline(points: readonly PlanPoint[]): { perimeterM: number; enclosedAreaM2: number } {
  if (points.length < 2) return { perimeterM: 0, enclosedAreaM2: 0 };
  let perim = 0;
  for (let i = 1; i < points.length; i++) {
    perim += planLength(points[i - 1], points[i]);
  }
  let area = 0;
  if (points.length >= 3) {
    let s = 0;
    for (let i = 0; i < points.length; i++) {
      const a = points[i];
      const b = points[(i + 1) % points.length];
      s += a[0] * b[1] - b[0] * a[1];
    }
    area = Math.abs(s) * 0.5;
  }
  return {
    perimeterM: Math.round(perim * 1000) / 1000,
    enclosedAreaM2: Math.round(area * 100) / 100,
  };
}

/* ── PV22: Ortho Lock (0/45/90 deg) & Configurable Grid Snap ──────────────── */
export const GRID_SNAP_MM_OPTIONS = [10, 50, 100, 250] as const;

export function snapPlanPointWithOrtho(
  raw: PlanPoint,
  anchor: PlanPoint | null,
  options: { gridMm: number; orthoMode: "off" | "90" | "45" },
): PlanPoint {
  const stepM = Math.max(0.005, options.gridMm / 1000);
  const snap = (v: number) => Math.round(Math.round(v / stepM) * stepM * 1000) / 1000;
  if (!anchor || options.orthoMode === "off") {
    return [snap(raw[0]), snap(raw[1])];
  }
  const dx = raw[0] - anchor[0];
  const dz = raw[1] - anchor[1];
  const len = Math.hypot(dx, dz);
  if (len < 1e-6) return [snap(anchor[0]), snap(anchor[1])];
  const stepRad = options.orthoMode === "45" ? Math.PI / 4 : Math.PI / 2;
  const angle = Math.round(Math.atan2(dz, dx) / stepRad) * stepRad;
  const snappedLen = Math.max(stepM, Math.round(len / stepM) * stepM);
  return [
    Math.round((anchor[0] + Math.cos(angle) * snappedLen) * 1000) / 1000,
    Math.round((anchor[1] + Math.sin(angle) * snappedLen) * 1000) / 1000,
  ];
}

/* ── PV23: Live Room Area & Dimension Schedule ────────────────────────────── */
export type RoomScheduleRow = {
  roomIndex: number;
  label: string;
  areaM2: number;
  perimeterM: number;
  heightM: number;
  finish: string;
  centroid: PlanPoint;
};

/** The ceilings standing in a room's wall loop are its clear size; the loop itself runs down the middle of the walls. */
function clearRoomAreaM2(face: readonly PlanPoint[], faceAreaM2: number, ceilings: readonly CeilingDraft[]): number {
  let clear = 0;
  for (const c of ceilings) {
    const ring: readonly PlanPoint[] = c.polygon?.length ? c.polygon : [c.start, [c.end[0], c.start[1]], c.end, [c.start[0], c.end[1]]];
    let twice = 0, inside = 0;
    ring.forEach((p, i) => {
      const q = ring[(i + 1) % ring.length];
      twice += p[0] * q[1] - q[0] * p[1];
      if (pointInPolygon2D((p[0] + q[0]) / 2, (p[1] + q[1]) / 2, face)) inside += 1;
    });
    if (inside * 2 > ring.length) clear += Math.abs(twice) / 2;
  }
  return clear >= faceAreaM2 * 0.5 && clear <= faceAreaM2 ? clear : faceAreaM2;
}

export function computeRoomSchedule(
  walls: readonly PlacedWall[],
  ceilings: readonly CeilingDraft[],
  levelId: string,
  scopeKey: string,
): RoomScheduleRow[] {
  const topo = extractWallGraphTopology(walls, levelId, scopeKey);
  const levelCeilings = ceilings.filter(c => c.levelId === levelId && c.scopeKey === scopeKey);

  return topo.roomFaces.map((face, idx) => {
    let perim = 0;
    for (let i = 0; i < face.polygon.length; i++) {
      perim += planLength(face.polygon[i], face.polygon[(i + 1) % face.polygon.length]);
    }
    const matched = levelCeilings.find(c => {
      const cx = (c.start[0] + c.end[0]) / 2;
      const cz = (c.start[1] + c.end[1]) / 2;
      return Math.hypot(cx - face.centroid[0], cz - face.centroid[1]) < 1.5;
    });
    return {
      roomIndex: idx + 1,
      label: `Room ${idx + 1}`,
      areaM2: Math.round(clearRoomAreaM2(face.polygon, face.areaM2, levelCeilings) * 100) / 100,
      perimeterM: Math.round(perim * 100) / 100,
      heightM: matched ? Math.round(matched.heightM * 1000) / 1000 : 2.59,
      finish: matched?.previewFloorFinish ?? "standard",
      centroid: face.centroid,
    };
  });
}

/* ── PV24: Batch Wall Operations ──────────────────────────────────────────── */
export function applyBatchWallHeight(
  walls: readonly PlacedWall[],
  levelId: string,
  scopeKey: string,
  newHeightM: number,
): PlacedWall[] {
  const h = Math.max(2.0, Math.min(6.0, Math.round(newHeightM * 1000) / 1000));
  return walls.map(w => {
    if (w.levelId !== levelId || w.scopeKey !== scopeKey) return w;
    // Preserve opening clearance: never shrink below highest opening head
    const minNeeded = w.openings.reduce((acc, o) => Math.max(acc, o.sillHeightM + o.heightM + 0.05), 2.0);
    const safeH = Math.max(h, Math.round(minNeeded * 1000) / 1000);
    return { ...w, heightM: safeH, ...(w.endHeightM !== undefined ? { endHeightM: safeH } : {}) };
  });
}

export function applyBatchWallProfile(
  walls: readonly PlacedWall[],
  levelId: string,
  scopeKey: string,
  profile: WallProfileId,
  onlyRole?: "exterior" | "interior",
): PlacedWall[] {
  const nextAssembly = defaultWallAssembly(profile);
  return walls.map(w => {
    if (w.levelId !== levelId || w.scopeKey !== scopeKey) return w;
    const isExt = (w.assembly?.profile ?? "").startsWith("external");
    if (onlyRole === "exterior" && !isExt) return w;
    if (onlyRole === "interior" && isExt) return w;
    return { ...w, assembly: { ...nextAssembly, exteriorSide: w.assembly?.exteriorSide ?? "right" } };
  });
}

/* ── PV25: Quick Centered Opening & Midpoint Split ────────────────────────── */
export function centerOpeningOnWall(
  wall: PlacedWall,
  spec: { openingKind: "door" | "window" | "passage"; widthM: number; heightM: number; sillHeightM?: number },
): WallAdditionOpening | null {
  const len = planLength(wall.start, wall.end);
  const sill = spec.sillHeightM ?? (spec.openingKind === "window" ? 0.9 : 0);
  if (spec.widthM <= 0 || spec.widthM >= len - 0.1 || sill + spec.heightM > wall.heightM) return null;
  const offsetM = Math.round(((len - spec.widthM) / 2) * 1000) / 1000;
  // Reject overlap with existing openings
  const overlaps = wall.openings.some(o => offsetM < o.offsetM + o.widthM + 0.02 && offsetM + spec.widthM > o.offsetM - 0.02);
  if (overlaps) return null;
  return {
    openingId: newPlacementId(spec.openingKind),
    openingKind: spec.openingKind,
    offsetM,
    widthM: spec.widthM,
    heightM: spec.heightM,
    sillHeightM: sill,
  };
}

export function splitWallAtMidpoint(wall: PlacedWall): [PlacedWall, PlacedWall] | null {
  const len = planLength(wall.start, wall.end);
  if (len < 0.6) return null;
  const half = len / 2;
  if (wall.openings.some(o => o.offsetM < half + 0.02 && o.offsetM + o.widthM > half - 0.02)) return null;
  const mid: PlanPoint = [
    Math.round(((wall.start[0] + wall.end[0]) / 2) * 1000) / 1000,
    Math.round(((wall.start[1] + wall.end[1]) / 2) * 1000) / 1000,
  ];
  const first: PlacedWall = {
    ...wall,
    end: mid,
    openings: wall.openings.filter(o => o.offsetM + o.widthM <= half),
  };
  const second: PlacedWall = {
    ...wall,
    proposalId: newPlacementId("wall-split"),
    start: mid,
    openings: wall.openings
      .filter(o => o.offsetM >= half)
      .map(o => ({ ...o, offsetM: Math.round((o.offsetM - half) * 1000) / 1000 })),
  };
  return [first, second];
}

/* ── PV26–PV27: Australian House Templates & Quick Room Modules ───────────── */
export type HouseTemplateId = "au-3bed-family" | "au-2bed-granny" | "au-studio-garage";

export type HouseTemplateMeta = {
  id: HouseTemplateId;
  label: string;
  footprintM: string;
  roomsSummary: string;
};

export const AU_HOUSE_TEMPLATES: readonly HouseTemplateMeta[] = [
  { id: "au-3bed-family", label: "3-Bed 2-Bath Family Home (11 × 15 m)", footprintM: "11 × 15 m", roomsSummary: "Living/Kitchen, Master + Ensuite, 2 Beds, Bath, Laundry" },
  { id: "au-2bed-granny", label: "2-Bed Secondary Dwelling / Granny Flat (6 × 10 m)", footprintM: "6 × 10 m", roomsSummary: "Open Living/Kitchen, 2 Bedrooms, Bathroom" },
  { id: "au-studio-garage", label: "Studio + Double Garage (9 × 8 m)", footprintM: "9 × 8 m", roomsSummary: "Double Garage 6×6 m + Studio/Bath" },
];

export function instantiateHouseTemplate(
  templateId: HouseTemplateId,
  opts: { originX: number; originZ: number; heightM: number; scopeKey: string; levelId: string },
): PlacedWall[] {
  const { originX: ox, originZ: oz, heightM: h, scopeKey, levelId } = opts;
  const ext = { ...defaultWallAssembly("external-timber"), exteriorSide: "right" as const };
  const int = { ...defaultWallAssembly("internal-timber"), exteriorSide: "right" as const };

  const mkWall = (x0: number, z0: number, x1: number, z1: number, isExt: boolean, openings: WallAdditionOpening[] = []): PlacedWall => ({
    proposalId: newPlacementId(isExt ? "tpl-ext" : "tpl-int"),
    scopeKey,
    levelId,
    start: [Math.round((ox + x0) * 1000) / 1000, Math.round((oz + z0) * 1000) / 1000],
    end: [Math.round((ox + x1) * 1000) / 1000, Math.round((oz + z1) * 1000) / 1000],
    heightM: h,
    openings,
    assembly: isExt ? ext : int,
  });

  const door = (offsetM: number, widthM = 0.87): WallAdditionOpening => ({
    openingId: newPlacementId("tpl-door"),
    openingKind: "door",
    offsetM,
    widthM,
    heightM: 2.1,
    sillHeightM: 0,
  });
  const win = (offsetM: number, widthM = 1.8, heightM = 1.2, sillHeightM = 0.9): WallAdditionOpening => ({
    openingId: newPlacementId("tpl-win"),
    openingKind: "window",
    offsetM,
    widthM,
    heightM,
    sillHeightM,
  });

  if (templateId === "au-2bed-granny") {
    // 6m x 10m (60 m² compliant AU secondary dwelling)
    return [
      mkWall(0, 0, 6, 0, true, [door(2.5, 0.92), win(0.6, 1.4)]),
      mkWall(6, 0, 6, 10, true, [win(2.0, 1.8), win(6.5, 1.5)]),
      mkWall(6, 10, 0, 10, true, [win(1.2, 1.5), win(4.0, 1.2)]),
      mkWall(0, 10, 0, 0, true, [win(4.2, 1.0, 0.9, 1.2)]),
      // Living (z:0..5) | Bed1 (x:0..3, z:5..10) | Bath (x:3..6, z:5..7) | Bed2 (x:3..6, z:7..10)
      mkWall(0, 5, 6, 5, false, [door(1.1), door(4.1)]),
      mkWall(3, 5, 3, 10, false, [door(2.8)]),
      mkWall(3, 7, 6, 7, false),
    ];
  }

  if (templateId === "au-studio-garage") {
    // 9m x 8m: Garage (0..6, 0..6) + Studio (6..9, 0..8) + Rear Alfresco/Store (0..6, 6..8)
    return [
      mkWall(0, 0, 9, 0, true, [door(0.6, 4.8), door(7.0, 0.92)]),
      mkWall(9, 0, 9, 8, true, [win(2.5, 1.8)]),
      mkWall(9, 8, 0, 8, true, [win(2.0, 2.1), win(6.5, 1.5)]),
      mkWall(0, 8, 0, 0, true, [win(6.4, 1.0)]),
      mkWall(6, 0, 6, 8, false, [door(4.2)]),
      mkWall(0, 6, 6, 6, false, [door(2.5)]),
    ];
  }

  // Default: au-3bed-family (11m x 15m = 165 m²)
  return [
    // Exterior shell with front entry door, living windows, rear stacker, side windows
    mkWall(0, 0, 11, 0, true, [door(4.8, 1.2), win(1.0, 2.1), win(7.2, 2.1)]),
    mkWall(11, 0, 11, 15, true, [win(2.2, 1.8), win(7.0, 1.8), win(11.5, 1.8)]),
    mkWall(11, 15, 0, 15, true, [door(3.5, 3.0), win(8.0, 1.8)]),
    mkWall(0, 15, 0, 0, true, [win(2.0, 1.8), win(7.5, 1.2, 1.0, 1.1), win(11.5, 1.5)]),
    // Central hallway spine x=4.5 (z:0..9)
    mkWall(4.5, 0, 4.5, 9, false, [door(1.6), door(5.8)]),
    // Master Suite (0..4.5, 0..4.5) & Ensuite (0..4.5, 4.5..7) & Laundry (0..4.5, 7..9)
    mkWall(0, 4.5, 4.5, 4.5, false, [door(2.8, 0.82)]),
    mkWall(0, 7.0, 4.5, 7.0, false),
    // Open Living / Kitchen / Dining across rear (0..11, 9..15)
    mkWall(0, 9.0, 11, 9.0, false, [door(4.6, 1.8)]),
    // East wing: Bed 2 (4.5..11, 0..4.5) & Bed 3 + Main Bath (4.5..11, 4.5..9)
    mkWall(4.5, 4.5, 11, 4.5, false),
    mkWall(8.0, 4.5, 8.0, 9.0, false, [door(1.5, 0.82)]),
  ];
}

/* ── PV30: Australian Architectural Style Palettes ────────────────────────── */
export type AuStylePalette = {
  id: string;
  label: string;
  wallColour: string;
  roofColour: string;
  fenceColour: string;
  floorMaterialId: string;
};

export const AU_STYLE_PALETTES: readonly AuStylePalette[] = [
  { id: "modern-coastal", label: "Modern Coastal", wallColour: "#f4f1ea", roofColour: "#c7cbc9", fenceColour: "#6d7477", floorMaterialId: "oak-timber" },
  { id: "hamptons-classic", label: "Hamptons Classic", wallColour: "#edf0f3", roofColour: "#565d63", fenceColour: "#e2e5e8", floorMaterialId: "oak-timber" },
  { id: "contemporary-dark", label: "Contemporary Monument", wallColour: "#3c4043", roofColour: "#2e3236", fenceColour: "#363a3e", floorMaterialId: "polished-concrete" },
  { id: "warm-minimalist", label: "Warm Minimalist", wallColour: "#ebe3d5", roofColour: "#8c8478", fenceColour: "#7e776c", floorMaterialId: "porcelain-tile" },
];

/* ── PV31: Australian Solar / Daylight Position Calculator ────────────────── */
export function computeSunPosition(hourLocal: number, latitudeDeg = -27.5): {
  azimuthDeg: number;
  elevationDeg: number;
  position: Point3D;
  intensity: number;
  colourHex: string;
} {
  const h = Math.max(5.5, Math.min(19.0, hourLocal));
  const hourAngleRad = ((h - 12.0) * 15.0 * Math.PI) / 180;
  const latRad = (latitudeDeg * Math.PI) / 180;
  const elevRad = Math.asin(Math.max(0.05, Math.cos(latRad) * Math.cos(hourAngleRad)));
  const elevDeg = (elevRad * 180) / Math.PI;
  const azimDeg = ((h - 12.0) * 18.0 + 360) % 360;
  const dist = 45;
  const x = Math.sin(hourAngleRad) * Math.cos(elevRad) * dist;
  const y = Math.max(4, Math.sin(elevRad) * dist);
  const z = -Math.cos(hourAngleRad) * Math.cos(elevRad) * dist; // Northern sun in Australia!
  const golden = h < 7.5 || h > 16.5;
  return {
    azimuthDeg: Math.round(azimDeg * 10) / 10,
    elevationDeg: Math.round(elevDeg * 10) / 10,
    position: [Math.round(x * 100) / 100, Math.round(y * 100) / 100, Math.round(z * 100) / 100],
    intensity: golden ? 1.15 : 1.65,
    colourHex: golden ? "#ffd59e" : "#fffaf0",
  };
}

/* ── PV33: Guided Walkthrough Tour Stops ──────────────────────────────────── */
export type WalkthroughStop = {
  index: number;
  label: string;
  areaM2: number;
  eyePosition: Point3D;
};

export function buildWalkthroughTourStops(rooms: readonly RoomScheduleRow[], eyeHeightM = 1.65): WalkthroughStop[] {
  return rooms.map((r, i) => ({
    index: i,
    label: `${r.label} (${r.areaM2.toFixed(1)} m²)`,
    areaM2: r.areaM2,
    eyePosition: [r.centroid[0], eyeHeightM, r.centroid[1]],
  }));
}

/* ── PV35: Live Quantity Pill Summary ─────────────────────────────────────── */
export type LiveQuantitySummary = {
  roomsCount: number;
  wallsCount: number;
  openingsCount: number;
  floorAreaM2: number;
  wallNetAreaM2: number;
  summaryText: string;
};

export function computeLiveQuantityPill(
  walls: readonly PlacedWall[],
  ceilings: readonly CeilingDraft[],
  levelId: string,
  scopeKey: string,
): LiveQuantitySummary {
  const scopedWalls = walls.filter(w => w.levelId === levelId && w.scopeKey === scopeKey);
  const rooms = computeRoomSchedule(walls, ceilings, levelId, scopeKey);
  let openingsCount = 0;
  let wallNet = 0;
  for (const w of scopedWalls) {
    const len = planLength(w.start, w.end);
    const gross = len * w.heightM;
    const ded = w.openings.reduce((s, o) => s + o.widthM * o.heightM, 0);
    openingsCount += w.openings.length;
    wallNet += Math.max(0, gross - ded);
  }
  const floorAreaM2 = Math.round(rooms.reduce((s, r) => s + r.areaM2, 0) * 100) / 100;
  const wallNetAreaM2 = Math.round(wallNet * 100) / 100;
  return {
    roomsCount: rooms.length,
    wallsCount: scopedWalls.length,
    openingsCount,
    floorAreaM2,
    wallNetAreaM2,
    summaryText: `${rooms.length} rooms · ${floorAreaM2.toFixed(1)} m² floor · ${wallNetAreaM2.toFixed(1)} m² net walls · ${openingsCount} openings`,
  };
}
