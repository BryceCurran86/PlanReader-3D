import test from "node:test";import assert from "node:assert/strict";
import * as THREE from "three";
import {microDetailVisible,updateFixtureMicroDetail} from "../src/fixtureMicroDetail.ts";
import {createFinishedCorniceBatch} from "../src/finishedCorniceBatch.ts";
test("Micro-detail LOD is opt-in, hysteretic and restores full detail in high quality",()=>{
 assert.equal(microDetailVisible(.0052,20,"balanced",true),false);
 assert.equal(microDetailVisible(.0052,20,"high",false),true);
 const root=new THREE.Group(),tiny=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial()),body=tiny.clone();tiny.userData.microDetailWidthM=.0052;root.add(tiny,body);
 updateFixtureMicroDetail([root],new THREE.Vector3(20,0,0),"balanced");assert.equal(tiny.visible,false);assert.equal(body.visible,true);
 updateFixtureMicroDetail([root],new THREE.Vector3(20,0,0),"high");assert.equal(tiny.visible,true);
});
test("Spatial trim batching preserves paint and restores original meshes in construction mode",()=>{
 const scene=new THREE.Scene(),roots=[];
 for(let i=0;i<3;i++){const g=new THREE.Group(),m=new THREE.Mesh(new THREE.BoxGeometry(.8,.067,.015),new THREE.MeshStandardMaterial({color:0xf4f1e8,roughness:.61,side:THREE.DoubleSide}));m.name="Profiled skirting and architraves";m.userData.illustrativeTrim=true;g.position.x=i;g.add(m);scene.add(g);roots.push(g);}
 const batch=createFinishedCorniceBatch(scene);batch.refresh(roots,[1],true,"daylight");assert.equal(batch.saved(),2);
 const merged=scene.children.find(c=>c.name==="Spatial white cornice batches").children[0];assert.equal(merged.material.color.getHex(),0xf4f1e8);assert.equal(merged.material.roughness,.61);assert.ok(roots.every(r=>!r.children[0].material.visible));
 batch.refresh(roots,[2],false,"daylight");assert.ok(roots.every(r=>r.children[0].material.visible));batch.dispose();
});
