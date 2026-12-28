import test from "node:test";
import assert from "node:assert/strict";
import {
  AU_BENCHTOP_SWATCHES,
  AU_CABINETRY_SWATCHES,
  AU_COLORBOND_SWATCHES,
  AU_DULUX_WALL_SWATCHES,
  AU_FLOOR_SWATCHES,
  buildSelectionsScheduleHtml,
  computeSelectionDeltaAud,
} from "../src/auFinishSwatches.ts";

test("Australian finish swatches compute accurate upgrade deltas and render print-ready selections HTML", () => {
  const sel = {
    roof: AU_COLORBOND_SWATCHES.find(s => s.id === "cb-woodland-grey"),
    wall: AU_DULUX_WALL_SWATCHES.find(s => s.id === "dulux-hog-bristle-half"),
    floor: AU_FLOOR_SWATCHES.find(s => s.id === "fl-hybrid-oak"),
    cabinetry: AU_CABINETRY_SWATCHES.find(s => s.id === "cab-natural-oak"),
    benchtop: AU_BENCHTOP_SWATCHES.find(s => s.id === "top-calacatta"),
  };
  const delta = computeSelectionDeltaAud(sel);
  assert.equal(delta, 450 + 380 + 1850 + 1450 + 2200);

  const html = buildSelectionsScheduleHtml({
    builderName: "Curran Homes",
    clientName: "Jane Smith",
    projectName: "Lot 1732",
    workspaceId: "lot1732",
    selections: sel,
    baseTotalIncGst: 184712.46,
  });
  assert.match(html, /Woodland Grey/);
  assert.match(html, /Hog Bristle Half/);
  assert.match(html, /Calacatta Nuvo/);
  assert.match(html, /\+\$6,330\.00/);
});
