import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {validSlab,slabArea,slabVolume,slabCorners,readSlabs,createIndependentSlabs} from "../src/independentSlabs.ts";
test("independent slab dimensions, volume and renderer follow the same geometry",()=>{
 const s={id:"slab1",kind:"garage",levelId:"ground",x:2,z:3,widthM:6,depthM:4,topM:.1,thicknessMm:150};
 assert.ok(validSlab(s));assert.equal(slabArea(s),24);assert.equal(slabVolume(s),3.6);
 assert.deepEqual(slabCorners(s),[[2,3],[8,3],[8,7],[2,7]]);
 assert.deepEqual(readSlabs([s],new Set(["ground"])),[s]);assert.throws(()=>readSlabs([s,s]));assert.throws(()=>readSlabs([{...s,widthM:-1}]));assert.throws(()=>readSlabs([s],new Set(["other"])));
 const scene=new THREE.Scene(),view=createIndependentSlabs(scene);
 view.update([s],"ground");assert.equal(scene.children[0].children.length,1);
 const mesh=scene.children[0].children[0];assert.equal(mesh.position.x,5);assert.equal(mesh.position.z,5);assert.equal(mesh.geometry.parameters.height,.15);
 view.update([s],"other");assert.equal(scene.children[0].children.length,0);view.dispose();assert.equal(scene.children.length,0);
});


test("slab moves and finishes reuse meshes and only changed geometry is disposed",()=>{
 const garage={id:"garage",kind:"garage",levelId:"ground",x:0,z:0,widthM:3,depthM:3,topM:.1,thicknessMm:100};
 const drive={...garage,id:"drive",kind:"driveway",x:5};
 const scene=new THREE.Scene(),view=createIndependentSlabs(scene);
 view.update([garage,drive],"ground");
 const group=scene.children[0], [garageMesh,driveMesh]=group.children;
 const garageGeometry=garageMesh.geometry,driveGeometry=driveMesh.geometry;
 let garageDisposals=0,driveDisposals=0;
 garageGeometry.addEventListener("dispose",()=>garageDisposals++);
 driveGeometry.addEventListener("dispose",()=>driveDisposals++);
 const pick=(x,z)=>view.pick(new THREE.Raycaster(new THREE.Vector3(x,3,z),new THREE.Vector3(0,-1,0)))?.id;

 const finished={...garage,x:10,finish:"polished"};
 view.update([finished,drive],"ground");
 assert.equal(group.children[0],garageMesh);
 assert.equal(garageMesh.geometry,garageGeometry);
 assert.equal(garageMesh.material.roughness,.28);
 assert.equal(pick(1,1),undefined);
 assert.equal(pick(11,1),"garage");

 view.update([{...finished,widthM:4},drive],"ground");
 assert.equal(group.children[0],garageMesh);
 assert.notEqual(garageMesh.geometry,garageGeometry);
 assert.equal(garageDisposals,1);
 assert.equal(driveMesh.geometry,driveGeometry);
 assert.equal(driveDisposals,0);
 view.update([{...finished,widthM:4}],"ground");
 assert.equal(pick(6,1),undefined);
 assert.equal(driveDisposals,1);
 view.dispose();
 assert.equal(garageDisposals,1);
 assert.equal(driveDisposals,1);
});
