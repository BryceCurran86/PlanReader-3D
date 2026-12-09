import test from "node:test";import assert from "node:assert/strict";
import * as THREE from "three";
import {prepareFurnitureLOD,furnitureLOD,chooseFurnitureLOD,disposeFurnitureLOD} from "../src/furnitureLOD.ts";
import {createPhotoFurnitureInstances} from "../src/photoFurnitureInstances.ts";
test("Full geometry remains pickable while distant photographic rendering uses fewer triangles",async()=>{
 const scene=new THREE.Scene(),geo=new THREE.SphereGeometry(.5,64,32),material=new THREE.MeshStandardMaterial(),initial=geo.index.count;
 const lod=await prepareFurnitureLOD(geo);assert.ok(lod);assert.ok(lod.geometry.index.count<initial*.8);
 const g=new THREE.Group(),mesh=new THREE.Mesh(geo,material);g.userData.photographicFurniture="test";mesh.userData.sharedFurnitureAsset=true;g.add(mesh);scene.add(g);
 const b=createPhotoFurnitureInstances(scene);b.updateLOD([g],new THREE.Vector3(0,0,25),"balanced");b.refresh([g],o=>o.visible);
 assert.ok(b.trianglesSaved()>0);assert.equal(mesh.geometry,geo);assert.equal(geo.index.count,initial);scene.updateMatrixWorld(true);
 assert.ok(new THREE.Raycaster(new THREE.Vector3(0,0,2),new THREE.Vector3(0,0,-1)).intersectObject(g,true).length);
 b.updateLOD([g],new THREE.Vector3(0,0,25),"high");b.refresh([g],o=>o.visible);assert.equal(b.trianglesSaved(),0);assert.equal(mesh.material,material);
 b.dispose();disposeFurnitureLOD(geo);assert.equal(furnitureLOD(geo),null);geo.dispose();material.dispose();
});
test("LOD selection is conservative with near, high and error-heavy meshes",()=>{
 assert.equal(chooseFurnitureLOD(4,.005,1,"balanced",true),false);
 assert.equal(chooseFurnitureLOD(25,.005,1,"high",true),false);
 assert.equal(chooseFurnitureLOD(25,.5,1,"balanced",false),false);
 assert.equal(chooseFurnitureLOD(25,.005,1,"balanced",false),true);
});

