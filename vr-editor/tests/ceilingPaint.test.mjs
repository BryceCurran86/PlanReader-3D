import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {whiteCeilingPaint,updateCeilingPaintLight} from "../src/ceilingPaint.ts";
import {displayCeilingDraft} from "../src/buildScene.ts";
import {VISUAL_PRESETS} from "../src/visualRealism.ts";
test("Finished ceiling uses neutral flat white and neutral daylight bounce",()=>{
 const mesh=displayCeilingDraft({proposalId:"c",scopeKey:"s",levelId:"l",start:[0,0],end:[3,3],heightM:2.7});
 const m=mesh.material;
 assert.equal(m.color.getHex(),0xffffff);assert.equal(m.emissive.getHex(),0xffffff);assert.equal(m.roughness,.92);assert.equal(m.emissiveIntensity,.19);
 const ground=new THREE.Color(VISUAL_PRESETS.daylight.ambientGround);assert.equal(ground.r,ground.g);assert.equal(ground.g,ground.b);
 updateCeilingPaintLight(m,"daylight",true);assert.equal(m.emissive.getHex(),0x16ad83);
 updateCeilingPaintLight(m,"daylight",false);assert.equal(m.emissiveIntensity,.19);assert.equal(m.emissive.getHex(),0xffffff);
 updateCeilingPaintLight(m,"night",false);assert.ok(m.emissiveIntensity<.01);
});
test("Explicit timber ceiling material remains unchanged",()=>{
 const m=new THREE.MeshStandardMaterial({color:0xa2784f});
 updateCeilingPaintLight(m,"daylight",false);
 assert.equal(m.color.getHex(),0xa2784f);assert.equal(m.emissiveIntensity,0);
});
