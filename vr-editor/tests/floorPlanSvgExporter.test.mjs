import test from "node:test";
import assert from "node:assert/strict";
import { buildDimensionedFloorPlanSvg } from "../src/floorPlanSvgExporter.ts";
import { architecturalPlan } from "../src/architecturalPlan.ts";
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

test("only hinged doors get swing arcs, dotted where the plans do not say which way they swing", () => {
  const wall = {
    proposalId: "opening-wall",
    scopeKey: "opening-test",
    levelId: "ground",
    start: [0, 0],
    end: [5, 0],
    heightM: 2.7,
    assembly: { profile: "internal-timber", thicknessMm: 116, exteriorSide: "left" },
  };
  const render = opening => buildDimensionedFloorPlanSvg({
    projectName: "Opening test",
    levelLabel: "Ground",
    walls: [{ ...wall, openings: [opening] }],
    ceilings: [],
    levelId: "ground",
    scopeKey: "opening-test",
  });
  for (const doorMechanism of ["garage", "sliding", "stacker", "wide-stacker", "cavity", "barn"]) {
    const svg = render({
      openingId: doorMechanism,
      openingKind: "door",
      doorMechanism,
      ...(doorMechanism==="sliding"||doorMechanism==="cavity"?{doorMotionUnverified:true}:{}),
      offsetM: 1,
      widthM: 0.9,
      heightM: 2.1,
      sillHeightM: 0,
    });
    assert.doesNotMatch(svg, /<path d="M [^"]+ A /, `${doorMechanism} must not have a swing arc`);
  }
  const unverified = render({
    openingId: "unverified",
    openingKind: "door",
    doorMechanism: "swing",
    doorSwingUnverified: true,
    offsetM: 1,
    widthM: 0.9,
    heightM: 2.1,
    sillHeightM: 0,
  });
  assert.match(unverified, /<path d="M [^"]+ A [^>]*stroke-dasharray="1 3"/);
});

test("exported swing handing and leaf width match the editor plan", () => {
  const scale = 1060 / 7;
  for (const hinge of ["start", "end"]) for (const side of ["left", "right"]) {
    const opening = {
      openingId: "swing", openingKind: "door", doorMechanism: "swing",
      doorHingeEnd: hinge, doorSwingSide: side, doorLeafWidthM: 0.65,
      offsetM: 1, widthM: 0.9, heightM: 2.1, sillHeightM: 0,
    };
    const wall = {
      proposalId: "wall", scopeKey: "test", levelId: "ground",
      start: [0, 0], end: [5, 0], heightM: 2.7,
      assembly: { profile: "internal-timber", thicknessMm: 116, exteriorSide: "left" },
      openings: [opening],
    };
    const svg = buildDimensionedFloorPlanSvg({
      projectName: "Test", levelLabel: "Ground", walls: [wall], ceilings: [],
      levelId: "ground", scopeKey: "test",
    });
    const line = svg.match(/<line x1="([^"]+)" y1="([^"]+)" x2="([^"]+)" y2="([^"]+)" stroke="#15803d"/);
    const arc = svg.match(/<path d="M ([^ ]+) ([^ ]+) A ([^ ]+) [^ ]+ 0 0 ([01]) ([^ ]+) ([^"]+)"/);
    assert.ok(line && arc, `${hinge} ${side} must include a leaf and arc`);
    const symbol = architecturalPlan({ objects: [] }, { walls: [wall] }, "ground").lines.find(l => l.kind === "door");
    const expected = [60 + (symbol.a[0] + 1) * scale, 70 + (symbol.a[1] + 1) * scale,
      60 + (symbol.b[0] + 1) * scale, 70 + (symbol.b[1] + 1) * scale];
    for (let i = 0; i < 4; i++) assert.ok(Math.abs(Number(line[i + 1]) - expected[i]) < 0.11, `${hinge} ${side} leaf point ${i}`);
    assert.ok(Math.abs(Number(arc[3]) - opening.doorLeafWidthM * scale) < 0.11);
    assert.equal(Number(arc[4]), (hinge === "start") === (side === "left") ? 1 : 0);
  }
});
