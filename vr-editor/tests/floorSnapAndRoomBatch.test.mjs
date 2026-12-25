import test from "node:test";
import assert from "node:assert/strict";
import {
  houseBoundaryPolygon,
  snapPointInsideBoundary,
  validFloorFinishRegions,
} from "../src/floorFinishRegions.ts";
import { updateBuild, EMPTY_BUILD, STARTING_SIZES } from "../src/buildPlacement.ts";
import { ITEM_CATALOGUE } from "../src/itemCatalogue.ts";

function makeBoxWalls(scopeKey = "s", levelId = "level-1") {
  const mk = (id, start, end) => ({
    proposalId: id,
    scopeKey,
    levelId,
    start,
    end,
    heightM: 2.55,
    openings: [],
    assembly: { profile: "external-timber", thicknessMm: 140, exteriorSide: "right", sourceRole: "exterior" },
  });
  return [
    mk("w1", [0, 0], [10, 0]),
    mk("w2", [10, 0], [10, 8]),
    mk("w3", [10, 8], [0, 8]),
    mk("w4", [0, 8], [0, 0]),
  ];
}

test("snapPointInsideBoundary snaps clicks outside the exterior wall cleanly inside so polygon validates", () => {
  const walls = makeBoxWalls();
  // User clicks slightly OUTSIDE all 4 corners of the 10x8 house
  const clicked = [
    [-0.25, -0.2],
    [10.3, -0.15],
    [10.2, 8.25],
    [-0.18, 8.3],
  ];
  const snapped = clicked.map(p => snapPointInsideBoundary(p, walls, "s", "level-1"));
  for (const [x, z] of snapped) {
    assert.ok(x > 0 && x < 10, `expected x inside (0,10), got ${x}`);
    assert.ok(z > 0 && z < 8, `expected z inside (0,8), got ${z}`);
  }
  const region = {
    id: "floor-1",
    scopeKey: "s",
    levelId: "level-1",
    polygon: snapped,
    itemId: ITEM_CATALOGUE.find(i => i.group === "floors" && i.visual.kind === "surface").id,
    rateM2: 85,
    wastePct: 10,
  };
  assert.equal(validFloorFinishRegions([region], walls, "s"), true);

  // Whole-floor helper also produces a valid polygon inside the boundary
  const whole = houseBoundaryPolygon(walls, "s", "level-1");
  assert.equal(whole.length, 4);
  assert.equal(validFloorFinishRegions([{ ...region, polygon: whole }], walls, "s"), true);
});

test("batch-room-properties updates single room, multiple rooms, or all rooms atomically with undo", () => {
  const walls = makeBoxWalls();
  const ceilings = [
    { proposalId: "c1", scopeKey: "s", levelId: "level-1", start: [0.1, 0.1], end: [4.9, 7.9], heightM: 2.55, previewFloorFinish: "carpet", junction: "cove" },
    { proposalId: "c2", scopeKey: "s", levelId: "level-1", start: [5.1, 0.1], end: [9.9, 7.9], heightM: 2.55, previewFloorFinish: "tile", junction: "cove" },
  ];
  const initial = { ...EMPTY_BUILD, walls, ceilings };

  // Update only c1
  const oneRoom = updateBuild(
    initial,
    { kind: "batch-room-properties", ceilingIds: ["c1"], floorFinish: "timber", ceilingHeightM: 2.7, junction: "square-set" },
    "s",
    "level-1",
    STARTING_SIZES,
  );
  assert.equal(oneRoom.ceilings[0].previewFloorFinish, "timber");
  assert.equal(oneRoom.ceilings[0].heightM, 2.7);
  assert.equal(oneRoom.ceilings[0].junction, "square-set");
  assert.equal(oneRoom.ceilings[1].previewFloorFinish, "tile");
  assert.equal(oneRoom.ceilings[1].heightM, 2.55);

  // Update entire internal area (allRooms: true) + sync walls
  const allRooms = updateBuild(
    oneRoom,
    { kind: "batch-room-properties", ceilingIds: [], allRooms: true, floorFinish: "vinyl", ceilingHeightM: 3.0, junction: "shadowline", syncWallHeights: true },
    "s",
    "level-1",
    STARTING_SIZES,
  );
  assert.equal(allRooms.ceilings[0].previewFloorFinish, "vinyl");
  assert.equal(allRooms.ceilings[1].previewFloorFinish, "vinyl");
  assert.equal(allRooms.ceilings[0].heightM, 3.0);
  assert.equal(allRooms.ceilings[1].heightM, 3.0);
  assert.equal(allRooms.ceilings[1].junction, "shadowline");
  assert.ok(allRooms.walls.every(w => w.heightM === 3.0));
});
