import test from "node:test";
import assert from "node:assert/strict";
import { starterManifest, starterBuild, STARTER_SHELL } from "../src/starterHouse.ts";
import { starterFurnishings } from "../src/starterFurnishings.ts";
import { EMPTY_ITEM_BROWSER, buildMenuLayout } from "../src/catalogueMenu.ts";
import { addIndependentSlab } from "../src/independentSlabs.ts";
import { freshSlabHistory } from "../src/slabHistory.ts";
import { restoreStarterGeometry, sameStarterDesign, starterResetDestination } from "../src/starterReset.ts";

test("a confirmed starter reset can undo and redo the same complete design", () => {
  const scene = starterManifest();
  const original = {
    build: starterBuild(scene), items: starterFurnishings(scene), slabs: freshSlabHistory(),
    shell: STARTER_SHELL, site: null, services: [],
  };
  const before = {
    build: { ...original.build, walls: original.build.walls.slice(1) },
    items: { ...original.items, items: original.items.items.slice(1) },
    slabs: freshSlabHistory(addIndependentSlab([], "drive", "ground", "driveway", 0, 0)),
    shell: { ...original.shell, roof: "flat" },
    services: [{id:"water-link",kind:"water",from:"supply",to:"tap"}],
    site: { bounds: { minX: -5, minZ: -5, maxX: 15, maxZ: 15 },
      fence: { style: "colorbond", heightM: 1.8, color: "#626c68" } },
  };
  const reset = { before, original };
  assert.equal(sameStarterDesign(before, original), false);
  assert.equal(starterResetDestination(reset, original, "undo"), before);
  assert.equal(starterResetDestination(reset, { ...before, site: { ...before.site } }, "redo"), original);
  assert.equal(starterResetDestination(reset, before, "undo"), null);
  assert.equal(starterResetDestination(reset, { ...original, shell: { ...original.shell, roof: "gable" } }, "undo"), null);
  assert.equal(starterResetDestination(reset, { ...before, items: original.items }, "redo"), null);
  assert.equal(starterResetDestination(null, original, "undo"), null);
});

test("the headset requires a second reset action and disarms if the design changes", () => {
  const build = starterBuild(starterManifest());
  const layout = state => buildMenuLayout(build, "ground", EMPTY_ITEM_BROWSER, undefined,
    false, 0, "", "finished", false, undefined, undefined, {
      selectedWall: null, gridM: .05, axis: "auto", nudgeM: .05, pinned: true,
      help: false, deleteArmed: false, simpleHome: true, ...state,
    });
  const home = layout({ canResetStarter: true });
  assert.deepEqual(home.buttons.find(b => b.label === "Reset starter house…").action,
    { area: "starter-reset", action: "ask" });
  assert.equal(home.buttons.some(b => b.action.action === "confirm"), false);
  const confirmation = layout({ canResetStarter: true, confirmStarterReset: true });
  assert.deepEqual(confirmation.buttons.map(b => b.action.action), ["cancel", "confirm"]);
  assert.equal(confirmation.buttons[1].disabled, false);
  assert.equal(layout({ confirmStarterReset: true }).buttons[1].disabled, true);
});

test("selected geometry restores through the same level and connection guards", () => {
  const original=starterBuild(starterManifest());
  const wall=original.walls[0], ceiling=original.ceilings[0];
  const editedWall={...wall,heightM:2.6};
  const editedCeiling={...ceiling,heightM:2.55};
  const current={...original,walls:[editedWall,...original.walls.slice(1)],
    ceilings:[editedCeiling,...original.ceilings.slice(1)]};
  assert.deepEqual(restoreStarterGeometry(current,original,wall.proposalId,wall.levelId),
    {kind:"adjust",previous:editedWall,wall,connected:true,allowTJunctions:true});
  assert.deepEqual(restoreStarterGeometry(current,original,ceiling.proposalId,ceiling.levelId),
    {kind:"adjust-ceiling",previous:editedCeiling,ceiling});
  assert.equal(restoreStarterGeometry(current,original,wall.proposalId,"upper"),null);
  assert.equal(restoreStarterGeometry(original,original,wall.proposalId,wall.levelId),null);
});

import {readFileSync} from "node:fs";
test("a service-only edit enables starter reset and undo retains links",()=>{
 const scene=starterManifest();
 const original={build:starterBuild(scene),items:starterFurnishings(scene),slabs:freshSlabHistory(),shell:STARTER_SHELL,site:null,services:[]};
 const before={...original,services:[{id:"link",kind:"electrical",from:"board",to:"socket",spec:{circuitId:"A",cableMm2:2.5}}]};
 assert.equal(sameStarterDesign(before,original),false);
 assert.equal(sameStarterDesign({...original,services:[]},original),true);
 const reset={before,original};
 assert.deepEqual(starterResetDestination(reset,original,"undo").services,before.services);
 assert.deepEqual(starterResetDestination(reset,before,"redo").services,[]);
 assert.equal(starterResetDestination(reset,{...before,services:[...before.services,{id:"new",kind:"water",from:"a",to:"b"}]},"redo"),null);
 const source=readFileSync(new URL("../src/App.tsx",import.meta.url),"utf8");
 assert.ok(source.includes("services:serviceConnections"));
 assert.ok(source.includes("setServiceStore({scene:manifest,connections:design.services})"));
});
