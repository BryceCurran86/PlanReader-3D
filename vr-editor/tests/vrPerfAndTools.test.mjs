import test from "node:test";
import assert from "node:assert/strict";
import {
  AdaptivePerfController,
  GeometryMaterialPool,
  WallSpatialGrid,
  computeLodTier,
  detectRecommendedQualityTier,
} from "../src/vrPerfEngine.ts";
import {
  AU_HOUSE_TEMPLATES,
  AU_STYLE_PALETTES,
  applyBatchWallHeight,
  applyBatchWallProfile,
  buildWalkthroughTourStops,
  centerOpeningOnWall,
  computeLiveQuantityPill,
  computeRoomSchedule,
  computeSunPosition,
  instantiateHouseTemplate,
  measureLaserPolyline,
  measureLaserSegment,
  snapPlanPointWithOrtho,
  splitWallAtMidpoint,
} from "../src/vrEditorToolkit.ts";
import { extractWallGraphTopology } from "../src/wallGraphTopology.ts";
import { localBuildingShell } from "../src/connectedDraftShell.ts";
import { BLANK_BLOCK_SHELL, blankBlockBuild } from "../src/scratchHouse.ts";
import { updateBuild } from "../src/buildPlacement.ts";

const SCOPE = "perf-test-scope";
const LEVEL = "level-1";

test("PV06-PV08: AdaptivePerfController, GeometryMaterialPool, LOD & WallSpatialGrid", () => {
  assert.equal(detectRecommendedQualityTier("Mozilla/5.0 (OculusBrowser Quest 3)", false), "quest-fast");
  assert.equal(detectRecommendedQualityTier("Mozilla/5.0 (Windows NT 10.0)", false), "balanced");

  const ctrl = new AdaptivePerfController("ultra");
  let snap = ctrl.recordFrame(16.6);
  for (let i = 0; i < 30; i++) snap = ctrl.recordFrame(30);
  assert.equal(snap.recommendedTier, "balanced");

  let disposed = 0;
  const pool = new GeometryMaterialPool();
  const r1 = pool.acquire("box-1", () => ({ dispose: () => { disposed += 1; } }));
  const r2 = pool.acquire("box-1", () => ({ dispose: () => { disposed += 1; } }));
  assert.strictEqual(r1, r2);
  assert.equal(pool.stats().hits, 1);
  assert.equal(pool.release("box-1"), false);
  assert.equal(pool.release("box-1"), true);
  assert.equal(disposed, 1);

  assert.equal(computeLodTier(5, "balanced"), 0);
  assert.equal(computeLodTier(20, "balanced"), 1);
  assert.equal(computeLodTier(35, "balanced"), 2);

  const tplWalls = instantiateHouseTemplate("au-3bed-family", { originX: 0, originZ: 0, heightM: 2.59, scopeKey: SCOPE, levelId: LEVEL });
  const grid = new WallSpatialGrid(tplWalls, 2.0);
  const nearOrigin = grid.queryRadius([0, 0], 1.5);
  assert.ok(nearOrigin.length >= 2);
});

test("PV09: extractWallGraphTopology memoizes repeated calls by structural fingerprint", () => {
  const walls = instantiateHouseTemplate("au-3bed-family", { originX: 0, originZ: 0, heightM: 2.59, scopeKey: SCOPE, levelId: LEVEL });
  const first = extractWallGraphTopology(walls, LEVEL, SCOPE);
  const second = extractWallGraphTopology(walls, LEVEL, SCOPE);
  assert.strictEqual(first, second, "Identical wall geometry must hit memoized topology cache");
  assert.ok(first.outerAreaM2 > 160 && first.outerAreaM2 < 170, `Expected ~165 m² 3-bed template, got ${first.outerAreaM2}`);
  assert.ok(first.roomFaces.length >= 6, `Expected >=6 enclosed rooms in 3-bed template, got ${first.roomFaces.length}`);
});

test("PV21-PV25: Laser measure, ortho snap, room schedule, batch wall ops, centered opening & split", () => {
  const seg = measureLaserSegment([0, 0, 0], [3, 4, 0]);
  assert.equal(seg.distanceM, 5);
  assert.equal(seg.distanceMm, 5000);
  assert.equal(seg.verticalM, 4);
  assert.ok(Math.abs(seg.slopeDeg - 53.1) < 0.2);

  const poly = measureLaserPolyline([[0, 0], [4, 0], [4, 3], [0, 3]]);
  assert.equal(poly.enclosedAreaM2, 12);

  const snapped = snapPlanPointWithOrtho([4.12, 0.23], [0, 0], { gridMm: 50, orthoMode: "90" });
  assert.equal(snapped[1], 0, "90-degree ortho lock snaps near-horizontal drag to Z=0");
  assert.equal(snapped[0], 4.15);

  const walls = instantiateHouseTemplate("au-2bed-granny", { originX: 0, originZ: 0, heightM: 2.44, scopeKey: SCOPE, levelId: LEVEL });
  const taller = applyBatchWallHeight(walls, LEVEL, SCOPE, 2.7);
  assert.ok(taller.every(w => w.heightM === 2.7));

  const brickExt = applyBatchWallProfile(taller, LEVEL, SCOPE, "brick-veneer-timber", "exterior");
  assert.ok(brickExt.some(w => w.assembly?.profile === "brick-veneer-timber"));

  const plainWall = { ...walls[walls.length - 1], openings: [] };
  const centered = centerOpeningOnWall(plainWall, { openingKind: "door", widthM: 0.87, heightM: 2.1 });
  assert.ok(centered && centered.offsetM > 0);

  const split = splitWallAtMidpoint(plainWall);
  assert.ok(split && split.length === 2);
});

test("PV26-PV35: AU house templates auto-build slab, ceilings, roof, room schedule, sun path & tour", () => {
  assert.equal(AU_HOUSE_TEMPLATES.length, 3);
  assert.equal(AU_STYLE_PALETTES.length, 4);

  const sizes = { wallHeightM: 2.59, ceilingHeightM: 2.59, widthM: 0.87, heightM: 2.1 };
  let build = blankBlockBuild();
  const tplWalls = instantiateHouseTemplate("au-3bed-family", { originX: 2, originZ: 6, heightM: 2.59, scopeKey: SCOPE, levelId: LEVEL });
  build = updateBuild(build, { kind: "add-room-box", walls: tplWalls }, SCOPE, LEVEL, sizes);

  assert.equal(build.walls.length, tplWalls.length);
  assert.ok(build.ceilings.length >= 6, "3-bed template must auto-generate all enclosed room ceilings/floors");

  // Batch wall height action updates both walls and ceilings with full Undo
  const raised = updateBuild(build, { kind: "batch-wall-height", heightM: 2.7 }, SCOPE, LEVEL, sizes);
  assert.ok(raised.walls.every(w => w.heightM === 2.7));
  assert.ok(raised.ceilings.every(c => c.heightM === 2.7));
  const undone = updateBuild(raised, { kind: "undo" }, SCOPE, LEVEL, sizes);
  assert.ok(undone.walls.every(w => w.heightM === 2.59));

  // Concrete slab & roof auto-generate over the 11x15m = 165m² house!
  const shell = localBuildingShell(build.walls, build.ceilings, BLANK_BLOCK_SHELL);
  assert.ok(shell && Math.abs(shell.floorM2 - 165) < 0.5, `Expected ~165 m² slab, got ${shell?.floorM2}`);

  const rooms = computeRoomSchedule(build.walls, build.ceilings, LEVEL, SCOPE);
  assert.ok(rooms.length >= 6);
  const pill = computeLiveQuantityPill(build.walls, build.ceilings, LEVEL, SCOPE);
  assert.ok(pill.floorAreaM2 > 160 && pill.openingsCount >= 10);

  const tour = buildWalkthroughTourStops(rooms, 1.65);
  assert.equal(tour.length, rooms.length);
  assert.equal(tour[0].eyePosition[1], 1.65);

  const noon = computeSunPosition(12.0);
  const dusk = computeSunPosition(17.5);
  assert.ok(noon.elevationDeg > dusk.elevationDeg);
  assert.equal(dusk.colourHex, "#ffd59e");
});

test("a room's size is the clear size inside its walls, not to the middle of them", () => {
  const wall = (id, start, end) => ({ proposalId: id, scopeKey: SCOPE, levelId: LEVEL, start, end, heightM: 2.4, openings: [] });
  const walls = [wall("a", [0, 0], [4, 0]), wall("b", [4, 0], [4, 3]), wall("c", [4, 3], [0, 3]), wall("d", [0, 3], [0, 0])];
  const ceiling = { proposalId: "c1", scopeKey: SCOPE, levelId: LEVEL, start: [0.05, 0.05], end: [3.95, 2.95], heightM: 2.4,
    polygon: [[0.05, 0.05], [3.95, 0.05], [3.95, 2.95], [0.05, 2.95]] };
  assert.equal(computeRoomSchedule(walls, [ceiling], LEVEL, SCOPE)[0].areaM2, 11.31);
  assert.equal(computeRoomSchedule(walls, [], LEVEL, SCOPE)[0].areaM2, 12);
});
