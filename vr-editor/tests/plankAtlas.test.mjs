import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {plankAtlasPixels} from "../src/plankAtlas.ts";
import {finishMesh} from "../src/catalogueGeometry.ts";
test("staggered photographic atlas has separate board tones and offset end joints",()=>{
 const source=new Uint8Array(4*4*4).fill(240),size=512;
 const colour=plankAtlasPixels(source,4,4,"colour",size);
 const at=(x,y)=>colour[(y*size+x)*4];
 assert.equal(colour.length,size*size*4);
 assert.ok(at(64,0)<at(64,64),"column zero starts at an end joint");
 assert.ok(at(192,128)<at(192,0),"adjacent board end joint is offset");
 assert.ok(at(0,80)<at(64,80),"long joint visible");
 assert.deepEqual(colour,plankAtlasPixels(source,4,4,"colour",size));
 assert.throws(()=>plankAtlasPixels(source,4,4,"colour",513),RangeError);
});
test("actual floor finish uses catalogue board dimensions and paired normal/roughness maps",()=>{
 const host=new THREE.Mesh(new THREE.PlaneGeometry(1.6,3.2).rotateX(-Math.PI/2),new THREE.MeshStandardMaterial());
 const mesh=finishMesh(host,{kind:"surface",slot:"finish",pattern:"plank",color:0xb68c62,roughness:.6,repeatM:[.2,1.6]},"floor",new THREE.Vector3(0,1,0),1);
 const uv=mesh.geometry.attributes.uv;
 const u=Array.from({length:uv.count},(_,i)=>uv.getX(i)),v=Array.from({length:uv.count},(_,i)=>uv.getY(i));
 assert.ok(Math.abs(Math.max(...u)-Math.min(...u)-2)<1e-6);
 assert.ok(Math.abs(Math.max(...v)-Math.min(...v)-1)<1e-6);
 assert.ok(mesh.material.map&&mesh.material.normalMap&&mesh.material.roughnessMap);
 assert.equal(mesh.material.map.image.width,512);
 for(const map of new Set([mesh.material.map,mesh.material.bumpMap,mesh.material.normalMap,mesh.material.roughnessMap]))map?.dispose();
 mesh.geometry.dispose();mesh.material.dispose();host.geometry.dispose();host.material.dispose();
});
