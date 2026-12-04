import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {createArchitecturalGlass} from "../src/architecturalGlazing.ts";
import {createOpeningStyle} from "../src/extensionGeometry.ts";
import {displayWallDraft} from "../src/buildScene.ts";
import {starterBuild,starterManifest} from "../src/starterHouse.ts";
test("glazing is a bounded transparent dielectric with no refraction render pass",()=>{
 const clear=createArchitecturalGlass("clear"),tinted=createArchitecturalGlass("tinted"),frosted=createArchitecturalGlass("frosted");
 assert.ok(clear.opacity<tinted.opacity&&tinted.opacity<frosted.opacity);
 assert.ok(clear.roughness<frosted.roughness);
 for(const m of [clear,tinted,frosted]){
  assert.ok(m instanceof THREE.MeshPhysicalMaterial);
  assert.equal(m.ior,1.52);assert.equal(m.metalness,0);assert.equal(m.transmission,0);
  assert.equal(m.depthWrite,false);assert.equal(m.forceSinglePass,true);
  const shader={fragmentShader:"#include <opaque_fragment>"};
  m.onBeforeCompile(shader,{});assert.match(shader.fragmentShader,/glazingGrazing/);assert.match(shader.fragmentShader,/#include <opaque_fragment>/);
  m.dispose();
 }
});
test("default local window and catalogue glazed styles use the shared optical material",()=>{
 const wall=starterBuild(starterManifest()).walls.find(w=>w.openings.some(o=>o.openingKind==="window"));
 const opening=wall.openings.find(o=>o.openingKind==="window"),next={...wall,openings:wall.openings.map(o=>o===opening?{...o,glassFinish:"frosted"}:o)};
 const root=displayWallDraft(next),pane=root.children.find(n=>n.userData.catalogueWindow&&n.userData.openingComponent.openingId===opening.openingId);
 assert.equal(pane.material.userData.architecturalGlazing,"frosted");assert.equal(pane.castShadow,false);
 const design=createOpeningStyle({kind:"opening-style",type:"window",style:"slider",color:0x333333},1.8,1.2);
 let count=0;design.traverse(n=>{if(n.material?.userData.architecturalGlazing){count++;assert.equal(n.material.transmission,0);assert.equal(n.castShadow,false);}});
 assert.ok(count>0);
});
