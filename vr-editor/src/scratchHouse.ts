/** Build-a-House-From-Scratch (Blank Block) launcher, Australian lot presets,
 * one-click room/shell generator, and live boundary setback compliance.
 *
 * Pure local design geometry only — never creates verified source authority.
 */
import type { BuildState, PlacedWall, PlanPoint } from "./buildPlacement.ts";
import { newPlacementId } from "./buildPlacement.ts";
import { STARTER_LEVEL, STARTER_SHELL } from "./starterHouse.ts";
import type { SiteBounds } from "./siteFence.ts";
import type { SceneManifest } from "./types.ts";
import { defaultWallAssembly } from "./wallProfiles.ts";

export type LotPreset = {
  id: string;
  label: string;
  widthM: number;
  depthM: number;
  frontSetbackM: number;
  sideSetbackM: number;
  rearSetbackM: number;
};

export const AU_LOT_PRESETS: readonly LotPreset[] = [
  { id: "small-400", label: "Small Lot · 12.5 × 32 m (400 m²)", widthM: 12.5, depthM: 32, frontSetbackM: 6, sideSetbackM: 1.5, rearSetbackM: 6 },
  { id: "std-450", label: "Standard Suburban · 15 × 30 m (450 m²)", widthM: 15, depthM: 30, frontSetbackM: 6, sideSetbackM: 1.5, rearSetbackM: 6 },
  { id: "family-576", label: "Family Block · 18 × 32 m (576 m²)", widthM: 18, depthM: 32, frontSetbackM: 6, sideSetbackM: 1.5, rearSetbackM: 6 },
  { id: "large-800", label: "Large Residential · 20 × 40 m (800 m²)", widthM: 20, depthM: 40, frontSetbackM: 6, sideSetbackM: 2.0, rearSetbackM: 6 },
];

export type LotSetbacks = {
  frontM: number;
  rearM: number;
  leftM: number;
  rightM: number;
};

export const DEFAULT_AU_SETBACKS: LotSetbacks = {
  frontM: 6.0,
  rearM: 6.0,
  leftM: 1.5,
  rightM: 1.5,
};

export type SetbackComplianceReport = {
  compliant: boolean;
  insideBoundary: boolean;
  clearances: {
    frontM: number;
    rearM: number;
    leftM: number;
    rightM: number;
  };
  warnings: string[];
};

export function createLotSiteBounds(widthM: number, depthM: number): SiteBounds {
  const w = Math.max(5, Math.min(200, Math.round(widthM * 100) / 100));
  const d = Math.max(8, Math.min(200, Math.round(depthM * 100) / 100));
  return {
    minX: 0,
    maxX: w,
    minZ: 0,
    maxZ: d,
  };
}

/** Clean blank residential lot manifest ready for building a house from scratch. */
export function blankBlockManifest(widthM = 15, depthM = 30, projectName = "New House (From Scratch)"): SceneManifest {
  return {
    schemaVersion: "1.0.0",
    scope: {
      workspaceId: `new-house-${Math.round(widthM)}x${Math.round(depthM)}`,
      projectId: projectName,
      documentId: "local-scratch-design",
      revisionId: "scratch-r1",
      snapshotId: "draft-only",
      sourceSha256: "0".repeat(64),
      modelRevision: 0,
    },
    coordinateSystem: { unit: "metres", sourceToModelTransform: null, renderOrigin: [0, 0, 0] },
    readOnly: true,
    commercialQuantityPublicationAllowed: false,
    objects: [
      {
        objectId: "scratch-level",
        canonicalObjectId: null,
        objectType: "design-level",
        levelId: STARTER_LEVEL,
        objectRevision: "local-draft",
        authority: "unverified",
        renderState: "review",
        geometry: null,
        dimensions: {},
        source: {
          sourceFileId: null,
          page: null,
          sheet: null,
          sourceRegion: null,
          originalGeometryRef: null,
          currentGeometryRef: null,
        },
        quantityLinks: [],
        unresolvedIssues: ["local_design_only"],
        canEdit: false,
      },
    ],
  };
}

export function blankBlockBuild(): BuildState {
  return {
    tool: "wall",
    start: null,
    walls: [],
    ceilings: [],
    history: [],
    future: [],
  };
}

export const BLANK_BLOCK_SHELL = { ...STARTER_SHELL };

/** Generate 4 connected rectangular walls (CW/CCW closed ring) so users can drop
 * a complete house shell or extension room onto the block in one click. */
export function createRectangularRoomWalls(opts: {
  x: number;
  z: number;
  widthM: number;
  depthM: number;
  heightM: number;
  scopeKey: string;
  levelId: string;
  external?: boolean;
}): PlacedWall[] {
  const x0 = Math.round(opts.x * 1000) / 1000;
  const z0 = Math.round(opts.z * 1000) / 1000;
  const x1 = Math.round((opts.x + Math.max(1.0, opts.widthM)) * 1000) / 1000;
  const z1 = Math.round((opts.z + Math.max(1.0, opts.depthM)) * 1000) / 1000;
  const h = Math.max(2.0, Math.min(6.0, opts.heightM));
  const external = opts.external ?? true;
  const assembly = {
    ...defaultWallAssembly(external ? "external-timber" : "internal-timber"),
    exteriorSide: "right" as const,
  };
  const corners: [PlanPoint, PlanPoint][] = [
    [[x0, z0], [x1, z0]],
    [[x1, z0], [x1, z1]],
    [[x1, z1], [x0, z1]],
    [[x0, z1], [x0, z0]],
  ];
  return corners.map(([start, end]) => ({
    proposalId: newPlacementId("room-wall"),
    scopeKey: opts.scopeKey,
    levelId: opts.levelId,
    start,
    end,
    heightM: h,
    openings: [],
    assembly,
  }));
}

/** Evaluate live clearances between draft walls and the property boundary / setbacks. */
export function checkLotSetbackCompliance(
  walls: readonly PlacedWall[],
  siteBounds: SiteBounds | null,
  setbacks: LotSetbacks = DEFAULT_AU_SETBACKS,
): SetbackComplianceReport | null {
  if (!siteBounds || !walls.length) return null;
  const pts = walls.flatMap(w => [w.start, w.end]);
  const bMinX = Math.min(...pts.map(p => p[0]));
  const bMaxX = Math.max(...pts.map(p => p[0]));
  const bMinZ = Math.min(...pts.map(p => p[1]));
  const bMaxZ = Math.max(...pts.map(p => p[1]));

  const leftM = Math.round((bMinX - siteBounds.minX) * 1000) / 1000;
  const rightM = Math.round((siteBounds.maxX - bMaxX) * 1000) / 1000;
  const frontM = Math.round((bMinZ - siteBounds.minZ) * 1000) / 1000;
  const rearM = Math.round((siteBounds.maxZ - bMaxZ) * 1000) / 1000;

  const warnings: string[] = [];
  const insideBoundary = leftM >= 0 && rightM >= 0 && frontM >= 0 && rearM >= 0;
  if (!insideBoundary) {
    if (leftM < 0) warnings.push(`Left wall extends ${Math.abs(leftM).toFixed(2)} m past left boundary`);
    if (rightM < 0) warnings.push(`Right wall extends ${Math.abs(rightM).toFixed(2)} m past right boundary`);
    if (frontM < 0) warnings.push(`Front wall extends ${Math.abs(frontM).toFixed(2)} m past front boundary`);
    if (rearM < 0) warnings.push(`Rear wall extends ${Math.abs(rearM).toFixed(2)} m past rear boundary`);
  } else {
    if (frontM < setbacks.frontM) warnings.push(`Front setback ${frontM.toFixed(2)} m < ${setbacks.frontM.toFixed(1)} m required`);
    if (rearM < setbacks.rearM) warnings.push(`Rear setback ${rearM.toFixed(2)} m < ${setbacks.rearM.toFixed(1)} m required`);
    if (leftM < setbacks.leftM) warnings.push(`Left setback ${leftM.toFixed(2)} m < ${setbacks.leftM.toFixed(1)} m required`);
    if (rightM < setbacks.rightM) warnings.push(`Right setback ${rightM.toFixed(2)} m < ${setbacks.rightM.toFixed(1)} m required`);
  }

  return {
    compliant: insideBoundary && warnings.length === 0,
    insideBoundary,
    clearances: { frontM, rearM, leftM, rightM },
    warnings,
  };
}
