import test from "node:test";
import assert from "node:assert/strict";
import { buildDimensionedFloorPlanSvg } from "../src/floorPlanSvgExporter.ts";
import { instantiateHouseTemplate } from "../src/vrEditorToolkit.ts";
import { createLotSiteBounds } from "../src/scratchHouse.ts";

test("buildDimensionedFloorPlanSvg generates scaled vector floor plan with walls, door swings, rooms & lot boundary", () => {
  const scopeKey = "svg-test";
  const levelId = "level-1";
  const walls = instantiateHouseTemplate("au-3bed-family", {
    originX: 2,
    originZ: 6,
    heightM: 2.59,
    scopeKey,
    levelId,
  });
  const site = createLotSiteBounds(15, 30);
  const svg = buildDimensionedFloorPlanSvg({
    projectName: "Lot 16 Family Home",
    levelLabel: "Ground Floor",
    walls,
    ceilings: [],
    levelId,
    scopeKey,
    siteBounds: site,
  });

  assert.ok(svg.startsWith("<?xml version=\"1.0\""));
  assert.ok(svg.includes("Lot 16 Family Home"));
  assert.ok(svg.includes("LOT BOUNDARY (15.0 m × 30.0 m)"));
  assert.ok(svg.includes("stroke=\"#15803d\""), "Must draw green door swing arcs");
  assert.ok(svg.includes("stroke=\"#ea580c\""), "Must draw orange window glazing lines");
  assert.ok(svg.includes("Room 1"), "Must label enclosed rooms");
  assert.ok(svg.includes("m²"), "Must print room areas in m²");
  assert.ok(svg.includes("2.0 m scale"), "Must include metric scale bar");
});
