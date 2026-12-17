import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {
  GRAPHICS_UPGRADES_CATALOG,
  vitreousChinaMaterial,
  ceramicWaterMaterial,
  pvdTapwareMaterial,
  engineeredStoneBenchtopMaterial,
  twoPackCabinetFrontMaterial,
  underCabinetLedMaterial,
  showerSafetyGlassMaterial,
  structuralTimberMaterial,
  structuralBracingPlyMaterial,
  galvanizedHardwareMaterial,
  waterproofingMembraneMaterial,
  cavityInsulationMaterial,
  dampProofMembraneMaterial,
  pvcPlumbingStubMaterial,
  upholsteryFabricMaterial,
  hardwoodFurnitureMaterial,
  colorbondMetalTrimMaterial,
  recessedDownlightHaloMaterial,
} from "../src/photorealMaterials.ts";
import { createCatalogueFixture } from "../src/catalogueFixtures.ts";
import { displayWallDraft, illustrativeTimberFrame } from "../src/buildScene.ts";
import { makeLiningVisual, setLiningAppearance } from "../src/constructionLiningVisual.ts";
import { ITEM_CATALOGUE } from "../src/itemCatalogue.ts";
import { VISUAL_PRESETS } from "../src/visualRealism.ts";

test("G01-G15 catalog lists all 15 major graphics upgrades and preserves neutral daylight ground", () => {
  assert.equal(GRAPHICS_UPGRADES_CATALOG.length, 15);
  const ground = new THREE.Color(VISUAL_PRESETS.daylight.ambientGround);
  assert.equal(ground.r, ground.g);
  assert.equal(ground.g, ground.b);
});

test("G01 & G02: Ceramic plumbing uses vitreous china clearcoat + water meniscus and PVD metallic tapware", () => {
  const toiletItem = ITEM_CATALOGUE.find((i) => i.visual.kind === "fixture" && i.visual.shape === "toilet");
  assert.ok(toiletItem && toiletItem.visual.kind === "fixture");
  const built = createCatalogueFixture(toiletItem.visual, "floor");
  const bowl = built.group.getObjectByName("Recessed toilet bowl");
  assert.ok(bowl instanceof THREE.Mesh && Array.isArray(bowl.material));
  assert.ok(bowl.material[0] instanceof THREE.MeshPhysicalMaterial);
  assert.ok(bowl.material[0].clearcoat >= 0.9);
  assert.equal(bowl.material[0].ior, 1.52);
  assert.equal(bowl.userData.hasWaterMeniscus, true);
  assert.ok(bowl.material[1].transparent);

  const mixerItem = ITEM_CATALOGUE.find((i) => i.visual.kind === "fixture" && i.visual.shape === "mixer");
  assert.ok(mixerItem && mixerItem.visual.kind === "fixture");
  const tap = createCatalogueFixture(mixerItem.visual, "worktop");
  let foundPhysicalMetal = false;
  tap.group.traverse((o) => {
    if (o instanceof THREE.Mesh && o.material instanceof THREE.MeshPhysicalMaterial && o.material.metalness >= 0.9) {
      foundPhysicalMetal = true;
    }
  });
  assert.equal(foundPhysicalMetal, true);
  assert.ok(vitreousChinaMaterial().clearcoat > 0.9);
  assert.ok(ceramicWaterMaterial().transparent);
  assert.ok(pvdTapwareMaterial("brushed-brass").anisotropy > 0.5);
});

test("G03 & G04: Cabinets use engineered quartz stone benchtop, 2-pack satin fronts, and warm plinth LED", () => {
  const cabItem = ITEM_CATALOGUE.find((i) => i.visual.kind === "fixture" && i.visual.shape === "cabinet" && i.visual.heightM < 1.3);
  assert.ok(cabItem && cabItem.visual.kind === "fixture");
  const built = createCatalogueFixture(cabItem.visual, "floor", {
    widthM: 1.2, heightM: 0.9, depthM: 0.6, front: "shaker", handle: "bar",
    frontColor: 0xe6e4de, handleColor: 0xc5a36a, topColor: 0xf4f2ec,
  });
  assert.ok(built.worktop instanceof THREE.Mesh && built.worktop.material instanceof THREE.MeshPhysicalMaterial);
  assert.ok(built.worktop.material.clearcoat >= 0.5);
  assert.ok(built.worktop.material.normalMap !== null);
  const front = built.group.getObjectByName("Radiused cabinet front") ?? built.group.getObjectByName("Radiused drawer front");
  assert.ok(front instanceof THREE.Mesh && front.material instanceof THREE.MeshPhysicalMaterial);
  assert.ok(front.material.clearcoat >= 0.3);
  const plinth = built.group.getObjectByName("Recessed cabinet plinth");
  assert.ok(plinth instanceof THREE.Mesh && Array.isArray(plinth.material));
  assert.equal(plinth.userData.hasPlinthLed, true);
  assert.ok(plinth.material[1].emissiveIntensity > 1.0);
  assert.ok(engineeredStoneBenchtopMaterial().clearcoat > 0.5);
  assert.ok(twoPackCabinetFrontMaterial().clearcoat > 0.3);
  assert.ok(underCabinetLedMaterial().emissiveIntensity > 1);
});

test("G05: Hinged entry doors include rose escutcheon, lever, deadbolt, kickplate, floor stop & weather sweep while preserving leaf hex", () => {
  const wall = {
    proposalId: "ext-entry", scopeKey: "s", levelId: "ground",
    start: [0, 0], end: [4, 0], heightM: 2.7,
    assembly: { profile: "external-timber", thicknessMm: 140, exteriorSide: "left", sourceRole: "exterior" },
    openings: [{
      openingId: "d-entry", openingKind: "door", doorMechanism: "swing",
      doorHardware: "brushed-nickel", offsetM: 1.2, widthM: 0.92, heightM: 2.1, sillHeightM: 0,
    }],
  };
  const group = displayWallDraft(wall);
  const leaf = group.children.find((c) => c.userData.catalogueDoorLeaf === "d-entry");
  assert.ok(leaf instanceof THREE.Mesh);
  assert.equal(leaf.material.color.getHex(), 0x41474c);
  assert.equal(leaf.material.map, null);

  const names = [];
  const details = [];
  group.traverse((o) => {
    if (o.name) names.push(o.name);
    if (Array.isArray(o.userData.detailParts)) details.push(...o.userData.detailParts);
  });
  assert.ok(names.includes("Radiused door lever"));
  assert.ok(details.includes("Rose escutcheon"));
  assert.ok(details.includes("Upper deadbolt"));
  assert.ok(details.includes("Entry door kickplate"));
  assert.ok(names.includes("Floor door stop"));
  assert.ok(names.includes("Exterior door weather sweep"));
});

test("G06, G07, G08, G09, G10, G11, G12, G13, G14: Photoreal shaders for glass, framing, ply, waterproofing, lining, upholstery, roof & downlight halo", () => {
  // G06: shower-screen upgraded to Fresnel physical safety glass
  const screenItem = ITEM_CATALOGUE.find((i) => i.visual.kind === "fixture" && i.visual.shape === "shower-screen");
  assert.ok(screenItem && screenItem.visual.kind === "fixture");
  const screen = createCatalogueFixture(screenItem.visual, "floor");
  const pane = screen.group.getObjectByName("Shower safety-glass preview");
  assert.ok(pane instanceof THREE.Mesh && pane.material instanceof THREE.MeshPhysicalMaterial);
  assert.equal(pane.material.ior, 1.52);
  assert.equal(pane.material.clearcoat, 1.0);
  assert.equal(showerSafetyGlassMaterial().transmission, 0);

  // G07 & G08: Timber framing grain, F11 ply bracing texture, galvanized steel hardware
  const wall = {
    proposalId: "w-frame", scopeKey: "s", levelId: "ground",
    start: [0, 0], end: [5, 0], heightM: 2.7,
    assembly: { profile: "external-timber", thicknessMm: 140, exteriorSide: "left" },
    openings: [],
  };
  const frame = illustrativeTimberFrame(wall);
  assert.ok(frame.children.length > 0);
  const studMesh = frame.children.find((c) => c.userData.frameRole === "stud");
  assert.ok(studMesh instanceof THREE.InstancedMesh && studMesh.material.map !== null && studMesh.material.normalMap !== null);
  assert.ok(structuralTimberMaterial("stud", true).metalness > 0.8);
  assert.ok(structuralBracingPlyMaterial().map !== null);
  assert.ok(galvanizedHardwareMaterial("rod").metalness >= 0.85);

  // G09: Waterproofing & insulation textures
  assert.ok(waterproofingMembraneMaterial().clearcoat > 0.3);
  assert.ok(cavityInsulationMaterial().map !== null && cavityInsulationMaterial().normalMap !== null);

  // G10: Lining micro-relief & distinct finish roughness progression
  const lining = makeLiningVisual(3.6, 2.7, [], (x, y, off) => new THREE.Vector3(x, y, off));
  assert.ok(lining && lining.material instanceof THREE.MeshStandardMaterial);
  assert.ok(lining.material.normalMap !== null);
  setLiningAppearance(lining, "sheeted");
  const sheetedR = lining.material.roughness;
  setLiningAppearance(lining, "set");
  const setR = lining.material.roughness;
  setLiningAppearance(lining, "undercoat");
  const undercoatR = lining.material.roughness;
  assert.ok(sheetedR > setR && setR > undercoatR);

  // G11, G12, G13, G14
  assert.ok(dampProofMembraneMaterial().clearcoat > 0.2);
  assert.ok(pvcPlumbingStubMaterial().clearcoat > 0.2);
  assert.ok(upholsteryFabricMaterial(0x88847c).sheen >= 0.5);
  assert.ok(hardwoodFurnitureMaterial(0x9b744d).clearcoat >= 0.35);
  assert.ok(colorbondMetalTrimMaterial().clearcoat >= 0.3);

  const downlightItem = ITEM_CATALOGUE.find((i) => i.visual.kind === "fixture" && i.visual.shape === "downlight");
  assert.ok(downlightItem && downlightItem.visual.kind === "fixture");
  const dl = createCatalogueFixture(downlightItem.visual, "ceiling");
  assert.ok(dl.group.getObjectByName("Downlight warm halo"));
  assert.equal(recessedDownlightHaloMaterial().blending, THREE.AdditiveBlending);
});
