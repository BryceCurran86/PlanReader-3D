import test from "node:test";
import assert from "node:assert/strict";
import { auWallFramingVisual, windClassSpec } from "../src/auFramingVisual.ts";
import { nominalWallConnections } from "../src/constructionFrameVisual.ts";
import { buildSlabStageDetailVisual, buildWetAreaWaterproofingVisual } from "../src/wetAreaWaterproofing.ts";
import { evaluateAuBuildingCompliance } from "../src/auStandardsCompliance.ts";
import { CONSTRUCTION_LAYERS } from "../src/constructionLayers.ts";
import { ITEM_CATALOGUE } from "../src/itemCatalogue.ts";

const makeWall = (id, start, end, heightM = 2.7, openings = [], profile = "external-timber") => ({
  proposalId: id, scopeKey: "lot16", levelId: "ground",
  start, end, heightM,
  assembly: { profile, thicknessMm: profile.startsWith("external") ? 140 : 90, exteriorSide: "left" },
  openings,
});

const makeRoom = (id, start, end, heightM = 2.59, finish = "timber") => ({
  proposalId: id, scopeKey: "lot16", levelId: "ground",
  start, end, heightM, previewFloorFinish: finish,
});

test("CS19-CS21: Cyclonic wind classes tighten cyclone rod spacing, add double washers/hex nuts & scale bracing demand", () => {
  const longWall = makeWall("w-north", [0, 0], [8, 0], 2.7, []);
  const n2 = auWallFramingVisual(longWall, "N2");
  const c2 = auWallFramingVisual(longWall, "C2");
  const c3 = auWallFramingVisual(longWall, "C3");

  assert.equal(windClassSpec("N2").standard, "AS 1684.2");
  assert.equal(windClassSpec("C2").standard, "AS 1684.3");
  assert.equal(windClassSpec("C2").cyclonic, true);

  assert.ok(c2.rods.length > n2.rods.length, "C2 cyclonic wall must place intermediate cyclone rods");
  assert.ok(c3.rods.length >= c2.rods.length, "C3 cyclonic wall must place >= C2 rods");
  assert.ok(c2.washers.length >= c2.rods.length * 4, "C2 double hold-down washers");
  assert.ok(c2.hexNuts.length === c2.rods.length * 2, "Every cyclone rod includes top and bottom hex locknuts");
  assert.ok(c2.bracingCapacityKn > 0);

  const connC2 = nominalWallConnections(longWall, "C2");
  assert.equal(connC2.userData.auFraming.windClass, "C2");
  assert.equal(connC2.userData.auFraming.rods, c2.rods.length);
});

test("CS01 & CS06: Wet-area waterproofing membrane (AS 3740) and concrete slab DPM/plumbing stubs simulate exact rooms", () => {
  assert.ok(CONSTRUCTION_LAYERS.some(([id]) => id === "waterproofing"));
  assert.ok(CONSTRUCTION_LAYERS.some(([id]) => id === "slab-detail"));

  const toiletCat = ITEM_CATALOGUE.find((i) => i.visual.kind === "fixture" && i.visual.shape === "toilet");
  const showerCat = ITEM_CATALOGUE.find((i) => i.visual.kind === "fixture" && i.visual.shape === "shower-recess");
  assert.ok(toiletCat && showerCat);

  const rooms = [
    makeRoom("design-ceiling-living", [0, 0], [5, 5], 2.59, "timber"),
    makeRoom("design-ceiling-ensuite", [5, 0], [7.5, 2.5], 2.59, "tile"),
  ];
  const items = [
    { id: "t1", itemId: toiletCat.id, hostId: "draft-floor:ground", target: "floor", point: [5.6, 0, 0.6], normal: [0, 1, 0], side: 1, turn: 0 },
    { id: "sh1", itemId: showerCat.id, hostId: "draft-floor:ground", target: "floor", point: [7.0, 0, 1.8], normal: [0, 1, 0], side: 1, turn: 0 },
  ];

  const wp = buildWetAreaWaterproofingVisual(rooms, items, "ground", "lot16");
  assert.equal(wp.userData.wetRoomCount, 1);
  assert.equal(wp.children.length, 2); // membrane mesh + bond-breaker fillets
  assert.equal(wp.userData.constructionAccessory, "waterproofing");

  const slab = buildSlabStageDetailVisual({ minX: 0, maxX: 8, minZ: 0, maxZ: 6 }, items, 0.1);
  assert.equal(slab.userData.stubCount, 2);
  assert.equal(slab.children.length, 2); // black polythene DPM apron + PVC riser stubs
  assert.equal(slab.userData.constructionAccessory, "slab-detail");
});

test("CS24-CS30: Live Australian Standards engine evaluates NCC 2022, Livable Housing, AS 1684/4055, AS 3740, AS 1288 & AS/NZS 3000", () => {
  const socketCat = ITEM_CATALOGUE.find((i) => i.visual.kind === "fixture" && i.visual.shape === "socket");
  const showerCat = ITEM_CATALOGUE.find((i) => i.visual.kind === "fixture" && i.visual.shape === "shower-recess");
  assert.ok(socketCat && showerCat);

  const walls = [
    makeWall("w-south", [0, 0], [8, 0], 2.59, [
      { openingId: "entry-door", openingKind: "door", doorMechanism: "swing", offsetM: 1, widthM: 0.92, heightM: 2.1, sillHeightM: 0 },
      { openingId: "narrow-bed-door", openingKind: "door", doorMechanism: "swing", offsetM: 3.5, widthM: 0.72, heightM: 2.04, sillHeightM: 0 },
      { openingId: "low-win", openingKind: "window", offsetM: 5.5, widthM: 1.5, heightM: 1.6, sillHeightM: 0.30 },
    ]),
    makeWall("w-east", [8, 0], [8, 6], 2.59, []),
    makeWall("w-north", [8, 6], [0, 6], 2.59, [
      { openingId: "patio-stacker", openingKind: "door", doorMechanism: "stacker", offsetM: 2, widthM: 2.4, heightM: 2.1, sillHeightM: 0 },
    ]),
    makeWall("w-west", [0, 6], [0, 0], 2.59, []),
    makeWall("w-wc", [5, 0], [5, 2.2], 2.59, [
      { openingId: "wc-door", openingKind: "door", doorMechanism: "swing", offsetM: 0.4, widthM: 0.87, heightM: 2.04, sillHeightM: 0 },
    ], "internal-timber"),
  ];
  const ceilings = [
    makeRoom("design-ceiling-living", [0, 0], [5, 6], 2.25, "timber"), // Below 2400 mm -> FAIL!
    makeRoom("design-ceiling-ensuite", [5, 0], [8, 2.5], 2.40, "tile"),
  ];
  const items = [
    { id: "sh1", itemId: showerCat.id, hostId: "draft-floor:ground", target: "floor", point: [7.2, 0, 1.8], normal: [0, 1, 0], side: 1, turn: 0 },
    // GPO placed 0.35 m from shower -> AS/NZS 3000 FAIL!
    { id: "gpo-wet", itemId: socketCat.id, hostId: "draft-wall:w-east", target: "wall", point: [7.5, 1.1, 1.9], normal: [-1, 0, 0], side: 1, turn: 0 },
  ];

  const report = evaluateAuBuildingCompliance({
    walls, ceilings, items, windClass: "C2", jurisdiction: "QLD", buildingClass: "housing", levelId: "ground", scopeKey: "lot16",
  });
  assert.equal(report.certified, false);
  assert.equal(report.windClass, "C2");
  assert.equal(report.bracing.cyclonic, true);
  assert.equal(report.checks.length, 7);

  const byId = new Map(report.checks.map((c) => [c.id, c]));
  assert.equal(byId.get("ncc-h3-ceiling-heights")?.status, "fail");
  assert.equal(byId.get("ncc-h8-livable-doors")?.status, "warn");
  assert.equal(byId.get("as3740-wet-areas")?.status, "warn"); // WC swing door lift-off hinge callout
  assert.equal(byId.get("as1288-safety-glazing")?.status, "pass");
  assert.ok((byId.get("as1288-safety-glazing")?.affectedIds.length ?? 0) >= 3); // low-win + stacker + shower
  assert.equal(byId.get("as3000-wet-electrical")?.status, "fail");
  assert.ok(report.summary.fail === 2);

  // Fixing living ceiling to 2.59 m and moving GPO away from shower clears both failures!
  const fixed = evaluateAuBuildingCompliance({
    walls,
    ceilings: [makeRoom("design-ceiling-living", [0, 0], [5, 6], 2.59, "timber"), ceilings[1]],
    items: [items[0], { ...items[1], point: [2.0, 1.1, 0.2] }],
    windClass: "N2",
    levelId: "ground",
    scopeKey: "lot16",
  });
  assert.equal(fixed.summary.fail, 0);
  const fixedById = new Map(fixed.checks.map((c) => [c.id, c]));
  assert.equal(fixedById.get("ncc-h3-ceiling-heights")?.status, "pass");
  assert.equal(fixedById.get("as3000-wet-electrical")?.status, "pass");
});
