import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {SLAB_SHAPES,addIndependentSlab,slabArea,slabCorners,readSlabs,slabFromCorners,editSlabCorner,createIndependentSlabs,validSlab,slabVolume} from "../src/independentSlabs.ts";
import {slabsOverlapInPlan} from "../src/slabEdgeSnap.ts";
const base={id:"a",kind:"driveway",levelId:"g",topM:.01,thicknessMm:100};
test("every ready-made shape is a real slab with its own area",()=>{
 const want={rectangle:9,"l-shape":6.75,"t-shape":9*(.4+.4*.6),"u-shape":9*(1-.4*.6),"cut-corner":9*(1-.045),triangle:4.5};
 for(const shape of SLAB_SHAPES){const [s]=addIndependentSlab([],"a","g","house",1,2,shape);assert.ok(validSlab(s),shape);
  if(shape==="round")assert.ok(Math.abs(slabArea(s)-Math.PI*2.25)<.06);else assert.ok(Math.abs(slabArea(s)-want[shape])<1e-9,shape);
  assert.ok(Math.abs(slabVolume(s)-slabArea(s)*.1)<1e-9);assert.deepEqual(readSlabs(JSON.parse(JSON.stringify([s]))),[s]);}
});
test("picked corners make the slab, square ones stay plain, crossed ones are refused",()=>{
 const s=slabFromCorners(base,[[0,0],[6,0],[6,2],[3,2],[3,5],[0,5]]);assert.equal(slabArea(s),21);assert.equal(s.widthM,6);
 assert.equal(slabFromCorners(base,[[0,0],[4,0],[4,3],[0,3]]).outline,undefined);
 assert.equal(slabFromCorners(base,[[0,0],[4,3],[4,0],[0,3]]),null);
});
test("corners move, get added and get removed without moving the others",()=>{
 const s=slabFromCorners(base,[[0,0],[4,0],[4,3],[0,3]]),m=editSlabCorner(s,2,{to:[6,3]});
 assert.deepEqual(slabCorners(m).map(p=>p.map(v=>Math.round(v*1000)/1000)),[[0,0],[4,0],[6,3],[0,3]]);
 const plus=editSlabCorner(s,0,{insert:true});assert.equal(slabCorners(plus).length,5);assert.equal(slabArea(plus),12);
 assert.equal(editSlabCorner(plus,1,{remove:true}).outline,undefined);
});
test("a slab in the hollow of an L does not overlap it",()=>{
 const l=slabFromCorners(base,[[0,0],[6,0],[6,2],[3,2],[3,5],[0,5]]),box=(x,z,w,d)=>({...base,id:"b",x,z,widthM:w,depthM:d});
 assert.equal(slabsOverlapInPlan(l,box(3,2,3,3)),false);assert.equal(slabsOverlapInPlan(l,box(2.5,2,3,3)),true);assert.equal(slabsOverlapInPlan(l,box(1,1,.5,.5)),true);
});
test("odd shapes are drawn at the right place and picked only where there is concrete",()=>{
 const scene=new THREE.Scene(),view=createIndependentSlabs(scene),l=slabFromCorners({...base,finish:"tile"},[[0,0],[6,0],[6,2],[3,2],[3,5],[0,5]]);view.update([l],"g");
 const at=(x,z)=>view.pick(new THREE.Raycaster(new THREE.Vector3(x,5,z),new THREE.Vector3(0,-1,0)));
 assert.equal(at(1,4)?.id,"a");assert.equal(at(5,1)?.id,"a");assert.equal(at(5,4),null);assert.ok(Math.abs(at(1,1).distance-4.99)<1e-4);
 const box=new THREE.Box3().setFromObject(scene);assert.ok(Math.abs(box.max.x-6)<1e-6&&Math.abs(box.max.z-5)<1e-6&&Math.abs(box.min.y+.09)<1e-6);view.dispose();
});
