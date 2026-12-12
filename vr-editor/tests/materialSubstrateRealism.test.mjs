import test from "node:test";
import assert from "node:assert/strict";
import {substrateMaps,createWallTextureLibrary} from "../src/wallTextures.ts";
import {NoColorSpace} from "three";
test("substrate relief and roughness are deterministic distinct linear channels",()=>{
 const a=substrateMaps("brick",64),b=substrateMaps("concrete",64);
 assert.deepEqual(a,substrateMaps("brick",64));
 assert.notDeepEqual(a.normal,b.normal);
 assert.ok(new Set(a.roughness).size>2);
 const lib=createWallTextureLibrary(),m=lib.get("brick-veneer-timber");
 assert.equal(m.normalMap.colorSpace,NoColorSpace);
 assert.equal(m.roughnessMap.colorSpace,NoColorSpace);
 assert.equal(m.normalMap,lib.get("brick-veneer-steel").normalMap);
 lib.dispose();
});

import * as THREE from "three";
import {finishMesh} from "../src/catalogueGeometry.ts";
import {detailPixels,microSurfacePixels} from "../src/materialDetail.ts";
test("paint roughness is authoritative rather than multiplied by raw plaster",()=>{
 const host=new THREE.Mesh(new THREE.PlaneGeometry(2,2),new THREE.MeshStandardMaterial());
 for(const roughness of [.95,.72,.44,.23]){
  const mesh=finishMesh(host,{kind:"surface",slot:"finish",pattern:"solid",color:0xffffff,roughness},"wall",new THREE.Vector3(0,0,1),1);
  assert.equal(mesh.material.roughness,roughness);
  assert.equal(mesh.material.roughnessMap,null);
  assert.ok(mesh.material.normalMap);
  assert.equal(mesh.material.bumpMap,null);
 }
});
test("tile grout is recessed and rougher than its polished face",()=>{
 const p=detailPixels("tile",256),m=microSurfacePixels("tile",256);
 const centre=(128*256+128)*4,edge=(128*256)*4;
 assert.ok(p.relief[centre]>p.relief[edge]);
 assert.ok(m.roughness[edge]>m.roughness[centre]);
});

import {createCatalogueFixture} from "../src/catalogueFixtures.ts";
test("benchtop gets its own stone finish without changing carcass or host",()=>{
 const fixture=createCatalogueFixture({kind:"fixture",shape:"bench",widthM:1.8,heightM:.9,depthM:.6,color:0xaaaaaa,count:2,metalness:0},"floor");
 const top=fixture.group.getObjectByName("Bevelled benchtop");
 const carcass=fixture.group.getObjectByName("Cabinet carcass");
 assert.ok(top.material.map&&top.material.normalMap&&top.material.roughnessMap);
 assert.notEqual(top.material,carcass.material);
 assert.equal(carcass.material.map,null);
});
