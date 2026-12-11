import * as THREE from "three";
import {createFinishedCorniceBatch} from "../src/finishedCorniceBatch.ts";
import test from "node:test";import assert from "node:assert/strict";
import {clipImportedFinishAtWalls,roomFloorVertices} from "../src/roomFloorRegions.ts";
import {corniceContactRuns,corniceMesh} from "../src/fineConstructionTrim.ts";
import {createCatalogueFixture} from "../src/catalogueFixtures.ts";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
const w={proposalId:"wall",scopeKey:"s",levelId:"l",start:[2,0],end:[2,4],heightM:2.7,assembly:{profile:"internal-timber",sourceRole:"internal",exteriorSide:"left",thicknessMm:100},openings:[]};
const room={proposalId:"room",scopeKey:"s",levelId:"l",start:[0,0],end:[4,4],heightM:2.7,polygon:[[0,0],[4,0],[4,4],[0,4]]};
const floor=[[0,0,0],[4,0,0],[4,0,4],[0,0,0],[4,0,4],[0,0,4]];
const area=vs=>{let a=0;for(let i=0;i<vs.length;i+=3){const [p,q,r]=vs.slice(i,i+3);a+=Math.abs((q[0]-p[0])*(r[2]-p[2])-(q[2]-p[2])*(r[0]-p[0]))/2;}return a;};
test("Finish clipping removes actual solid wall coverage but keeps the doorway threshold",()=>{
 const base=roomFloorVertices(floor,room),door={openingId:"d",openingKind:"door",offsetM:1,widthM:1,heightM:2.1,sillHeightM:0};
 assert.ok(Math.abs(area(clipImportedFinishAtWalls(base,room,[w]))-(16-.098*4))<1e-6);
 assert.ok(Math.abs(area(clipImportedFinishAtWalls(base,room,[{...w,openings:[door]}]))-(16-.098*3))<1e-6);
 assert.equal(area(clipImportedFinishAtWalls(base,room,[{...w,scopeKey:"other"}])),16);
});
test("Imported cornice contact uses real interior side despite uncertain wall finish orientation",()=>{
 const wall={...w,start:[0,0],end:[4,0],assembly:{...w.assembly,profile:"external-timber",sourceRole:"exterior",exteriorSide:"left"}};
 const c={...room,start:[0,.05],polygon:[[0,.05],[4,.05],[4,4],[0,4]]};
 const runs=corniceContactRuns(wall,[c]);assert.equal(runs.length,1);assert.equal(runs[0].side,1);
 const mesh=corniceMesh(wall,runs);assert.ok(mesh.geometry.index);assert.equal(mesh.material.color.getHex(),0xffffff);
});
test("Bedding piping remains a single detail batch per fixture",()=>{
 const item=ITEM_CATALOGUE.find(i=>i.visual.shape==="bed");const group=createCatalogueFixture(item.visual,"floor").group;
 assert.equal(group.children.filter(c=>c.name==="Batched linen pillow seams").length,1);
});


test("Finished cornice batches preserve triangle count and restore original visibility",()=>{
 const scene=new THREE.Scene(),roots=[];
 for(let i=0;i<3;i++){
  const a={...w,proposalId:"w"+i,start:[i*.8,0],end:[i*.8+.7,0]};
  const m=corniceMesh(a,[{side:1,start:0,end:.7}]);m.visible=true;
  const root=new THREE.Group();root.add(m);scene.add(root);roots.push(root);
 }
 const batch=createFinishedCorniceBatch(scene),tri=roots.reduce((n,r)=>n+r.children[0].geometry.index.count/3,0);
 batch.refresh(roots,[1],true,"daylight");assert.equal(batch.saved(),2);
 assert.ok(roots.every(r=>!r.children[0].material.visible));
 const layer=scene.children.find(x=>x.name==="Spatial white cornice batches");
 assert.equal(layer.children[0].geometry.index.count/3,tri);
 batch.refresh(roots,[2],false,"night");assert.equal(batch.saved(),0);assert.ok(roots.every(r=>r.children[0].material.visible));batch.dispose();
});
