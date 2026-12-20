import test from "node:test";
import assert from "node:assert/strict";
import { extractWallGraphTopology, syncAutoRoomCeilingsToWalls } from "../src/wallGraphTopology.ts";
import { localBuildingShell } from "../src/connectedDraftShell.ts";
import { updateBuild } from "../src/buildPlacement.ts";
import {
  AU_LOT_PRESETS,
  BLANK_BLOCK_SHELL,
  blankBlockBuild,
  blankBlockManifest,
  checkLotSetbackCompliance,
  createLotSiteBounds,
  createRectangularRoomWalls,
} from "../src/scratchHouse.ts";

const SCOPE = "test-scope";
const LEVEL = "level-1";

function wall(id, start, end, role = "exterior") {
  return {
    proposalId: id,
    scopeKey: SCOPE,
    levelId: LEVEL,
    start,
    end,
    heightM: 2.59,
    openings: [],
    assembly: {
      profile: role === "exterior" ? "external-timber" : "internal-stud",
      thicknessMm: role === "exterior" ? 140 : 90,
      exteriorSide: "right",
      sourceRole: role,
    },
  };
}

test("extractWallGraphTopology recovers outer perimeter and rooms across T-junction L-extensions and auto-extends slab/roof", () => {
  // Original 6x4m box + 4x3m extension wing attached via T-junction on the right wall
  const walls = [
    wall("w1", [0, 0], [6, 0]),
    wall("w2", [6, 0], [6, 4]),
    wall("w3", [6, 4], [0, 4]),
    wall("w4", [0, 4], [0, 0]),
    // Extension wing attached to w2 at (6, 0) and (6, 3) -> creates T-junction at (6, 3)!
    wall("w5", [6, 0], [10, 0]),
    wall("w6", [10, 0], [10, 3]),
    wall("w7", [10, 3], [6, 3]),
  ];

  const topo = extractWallGraphTopology(walls, LEVEL, SCOPE);
  assert.ok(topo.outerLoop, "L-shaped extension with T-junction must recover outerLoop");
  assert.equal(topo.outerLoop.length, 6, "L-shaped outer perimeter has 6 corners");
  assert.ok(Math.abs(topo.outerAreaM2 - 36) < 0.05, `Expected 6*4 + 4*3 = 36 m², got ${topo.outerAreaM2}`);
  assert.equal(topo.roomFaces.length, 2, "Must recover both enclosed rooms (24 m² + 12 m²)");

  // Verify localBuildingShell generates slab & roof over the extended 36 m² L-shape!
  const shell = localBuildingShell(walls, [], {
    roof: "gable",
    pitchDeg: 22.5,
    eaveMm: 450,
    slabMm: 100,
    ridgeAxis: "auto",
  });
  assert.ok(shell, "localBuildingShell must auto-extend slab and roof across T-junction L-extension");
  assert.ok(Math.abs(shell.floorM2 - 36) < 0.1, `Slab area should be ~36 m², got ${shell.floorM2}`);
  assert.ok(shell.roofM2 > 36, "Pitched roof area with eaves must exceed 36 m²");
});

test("extractWallGraphTopology peels dangling dead-end walls and fails closed on open 3-wall U-shapes", () => {
  // 4-wall room + 1 dangling unfinished partition stub
  const withStub = [
    wall("w1", [0, 0], [5, 0]),
    wall("w2", [5, 0], [5, 4]),
    wall("w3", [5, 4], [0, 4]),
    wall("w4", [0, 4], [0, 0]),
    wall("stub", [2.5, 0], [2.5, 2], "interior"),
  ];
  const topoStub = extractWallGraphTopology(withStub, LEVEL, SCOPE);
  assert.ok(topoStub.outerLoop, "Dangling stub must not break outer loop");
  assert.ok(Math.abs(topoStub.outerAreaM2 - 20) < 0.05);
  assert.equal(topoStub.roomFaces.length, 1);

  // Open 3-wall U-shape (missing closing exterior wall) -> must return null (fail-closed!)
  const openU = [
    wall("u1", [0, 0], [5, 0]),
    wall("u2", [5, 0], [5, 4]),
    wall("u3", [5, 4], [0, 4]),
  ];
  const topoOpen = extractWallGraphTopology(openU, LEVEL, SCOPE);
  assert.equal(topoOpen.outerLoop, null, "Open 3-wall U-shape must not invent a closing wall");
  assert.equal(topoOpen.roomFaces.length, 0);
});

test("add-room-box from scratch auto-generates walls, ceiling/floor, concrete slab & roof, and preserves finishes when extended", () => {
  const manifest = blankBlockManifest(15, 30);
  const key = `${manifest.scope.sourceSha256}:level-1`;
  const sizes = { wallHeightM: 2.59, ceilingHeightM: 2.59, widthM: 0.87, heightM: 2.1 };

  let build = blankBlockBuild();
  assert.equal(build.walls.length, 0);
  assert.equal(build.ceilings.length, 0);

  // 1. Drop a 10x8m house shell from scratch
  build = updateBuild(
    build,
    {
      kind: "add-room-box",
      walls: createRectangularRoomWalls({ x: 2.5, z: 8, widthM: 10, depthM: 8, heightM: 2.59, scopeKey: key, levelId: "level-1", external: true }),
    },
    key,
    "level-1",
    sizes,
  );
  assert.equal(build.walls.length, 4, "add-room-box adds 4 exterior walls");
  assert.equal(build.ceilings.length, 1, "add-room-box auto-creates room ceiling & floor");

  // Assign a floor finish & raked profile to the room ceiling to prove they survive wall edits
  const styledCeiling = {
    ...build.ceilings[0],
    previewFloorFinish: { materialId: "oak-timber", colour: "#a8794d" },
    profile: { kind: "raked", axis: "z", riseM: 0.9, highSide: "max" },
  };
  build = { ...build, ceilings: [styledCeiling] };

  // 2. Attach a 4x4m bedroom wing on the east side (x: 12.5..16.5, z: 8..12 -> T-junction on east wall x=12.5!)
  build = updateBuild(
    build,
    {
      kind: "add-room-box",
      walls: createRectangularRoomWalls({ x: 12.5, z: 8, widthM: 4, depthM: 4, heightM: 2.59, scopeKey: key, levelId: "level-1", external: true }),
    },
    key,
    "level-1",
    sizes,
  );
  assert.equal(build.ceilings.length, 2, "Adding attached room box auto-creates second room ceiling/floor");
  const preserved = build.ceilings.find(c => c.proposalId === styledCeiling.proposalId);
  assert.ok(preserved, "Original room ceiling ID must be preserved");
  assert.equal(preserved.previewFloorFinish?.materialId, "oak-timber", "Floor finish must survive extension");
  assert.equal(preserved.profile?.kind, "raked", "Raked ceiling profile must survive extension");

  // 3. Verify concrete slab & roof extend to 10*8 + 4*4 = 96 m²
  const shell = localBuildingShell(build.walls, [], BLANK_BLOCK_SHELL);
  assert.ok(shell, "Combined from-scratch house must generate slab + roof");
  assert.ok(Math.abs(shell.floorM2 - 96) < 0.2, `Expected 96 m² slab, got ${shell.floorM2}`);
});

test("scratchHouse lot presets and setback compliance report compliant vs encroaching walls", () => {
  const preset = AU_LOT_PRESETS[0]; // 12.5 x 32 m, front 6m, rear 6m, side 1.5m
  const site = createLotSiteBounds(preset.widthM, preset.depthM);
  assert.equal(site.maxX - site.minX, 12.5);
  assert.equal(site.maxZ - site.minZ, 32);

  // Compliant 8x10m house placed at x=2.25..10.25, z=8..18 -> Left/Right=2.25m >= 1.5m, Front=8m >= 6m, Rear=14m >= 6m
  const okWalls = createRectangularRoomWalls({ x: 2.25, z: 8, widthM: 8, depthM: 10, heightM: 2.59, scopeKey: SCOPE, levelId: LEVEL, external: true });
  const okCheck = checkLotSetbackCompliance(okWalls, site);
  assert.equal(okCheck.compliant, true);
  assert.equal(okCheck.warnings.length, 0);

  // Too-wide 12m house -> Left/Right clearance = 0.25m < 1.5m side setback
  const wideWalls = createRectangularRoomWalls({ x: 0.25, z: 8, widthM: 12, depthM: 10, heightM: 2.59, scopeKey: SCOPE, levelId: LEVEL, external: true });
  const warnCheck = checkLotSetbackCompliance(wideWalls, site);
  assert.equal(warnCheck.compliant, false);
  assert.ok(warnCheck.warnings.some(w => w.includes("Left")));
  assert.ok(warnCheck.warnings.some(w => w.includes("Right")));

  // Outside lot boundary (15m wide on 12.5m lot)
  const overWalls = createRectangularRoomWalls({ x: -1, z: 8, widthM: 15, depthM: 10, heightM: 2.59, scopeKey: SCOPE, levelId: LEVEL, external: true });
  const overCheck = checkLotSetbackCompliance(overWalls, site);
  assert.equal(overCheck.compliant, false);
  assert.equal(overCheck.insideBoundary, false);
});
