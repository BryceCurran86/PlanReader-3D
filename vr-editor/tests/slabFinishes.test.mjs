import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {readSlabs,validSlab,slabArea,slabVolume,SLAB_FINISHES,createIndependentSlabs,adjustIndependentSlab} from "../src/independentSlabs.ts";
const slab={id:"a",kind:"garage",levelId:"ground",x:0,z:0,widthM:3,depthM:4,topM:.01,thicknessMm:100};
test("legacy slabs remain unchanged and finish choices survive import and edits",()=>{
 assert.deepEqual(readSlabs([slab]),[slab]);
 for(const finish of SLAB_FINISHES){const s={...slab,finish};assert.ok(validSlab(s));assert.deepEqual(readSlabs([s]),[s]);assert.equal(adjustIndependentSlab(s,"widthM",.25).finish,finish);assert.equal(slabArea(s),slabArea(slab));assert.equal(slabVolume(s),slabVolume(slab));}
 assert.throws(()=>readSlabs([{...slab,finish:"invalid"}]));
});
test("finish changes rendered material without changing geometry",()=>{
 const scene=new THREE.Scene(),view=createIndependentSlabs(scene);
 view.update([{...slab,finish:"plain"}],"ground");
 const group=scene.children[0],mesh=group.children[0],roughness=mesh.material.roughness,position=mesh.position.clone();
 view.update([{...slab,finish:"polished"}],"ground");
 assert.ok(group.children[0].material.roughness<roughness);
 assert.ok(group.children[0].position.equals(position));
 view.dispose();assert.equal(scene.children.length,0);
});
