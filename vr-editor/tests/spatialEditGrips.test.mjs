import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {readFileSync} from "node:fs";
import {createDraftEditHandles} from "../src/draftEditHandles.ts";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
import {createObjectEditHandles,objectTags,objectPreview,beginObjectDrag} from "../src/objectEditHandles.ts";

test("draft wall grips render diamonds and an amber rotation ring",()=>{
 const view=createDraftEditHandles(true);
 view.update({kind:"wall",object:{start:[0,0],end:[3,0],heightM:2.4}});
 const visible=view.group.children.filter(o=>o.isMesh&&o.visible);
 assert.equal(visible.length,6);
 assert.equal(visible.filter(o=>o.geometry.type==="OctahedronGeometry").length,5);
 const ring=visible.find(o=>o.geometry.type==="TorusGeometry");
 assert.ok(ring);
 assert.equal(ring.material.color.getHex(),0xe58b29);
 view.update(null);
 assert.equal(view.group.visible,false);
 view.dispose();
});
test("object grips are meshes, never floating button sprites",()=>{
 const scene=new THREE.Scene(),view=createObjectEditHandles(scene);
 view.update({kind:"slab",slab:{x:0,z:0,widthM:3,depthM:2,topM:0,thicknessMm:100}});
 const group=scene.getObjectByName("ObjectEditHandles");
 assert.equal(group.children.filter(o=>o.visible).length,6);
 assert.ok(group.children.filter(o=>o.visible).every(o=>o.isMesh&&o.geometry.type==="OctahedronGeometry"));
 view.update(null);
 assert.ok(group.children.every(o=>!o.visible));
 view.dispose();
 assert.equal(scene.getObjectByName("ObjectEditHandles"),undefined);
});
test("overhead automatic toolbox routes stay disabled in the live scene",()=>{
 const scene=readFileSync(new URL("../src/Scene.tsx",import.meta.url),"utf8");
 assert.match(scene,/function openSelectedContext\(context:FinishContext\)\{[\s\S]*?if\(topEditing\(\)\)return;/);
 assert.match(scene,/const hoverAllowed=!topEditing\(\)&&rightPointer>=0/);
 assert.match(scene,/if\(topEditing\(\)&&automaticContext\)closeTools\(\)/);
 assert.match(scene,/function chooseObject\(o:ObjectTarget\)[^\n]*if\(renderer.xr.isPresenting&&!topEditing\(\)\)/);
});

test("opposite fitting grips resize along the rotated outline and preserve the floor host",()=>{
 const item=ITEM_CATALOGUE.find(i=>i.label.startsWith("Three-seat sofa"));
 assert.ok(item);
 const entry={id:"test-sofa",itemId:item.id,turn:1,point:[2,0,3]};
 const target={kind:"item",entry}, grips=objectTags(target);
 const centre=grips.find(t=>t.axis==="MOVE").point;
 assert.deepEqual(centre.toArray(),[2,item.visual.heightM/2,3]);
 for(const axis of ["WIDTH","HEIGHT","DEPTH"]){
  const pair=grips.filter(t=>t.axis===axis);
  assert.equal(pair.length,2);
  assert.ok(pair[0].direction.dot(pair[1].direction)<-.999);
  for(const tag of pair){
   const drag=objectPreview({target,tag},tag.direction.clone().multiplyScalar(.1));
   assert.equal(drag.valid,true);
   assert.deepEqual(drag.target.entry.point,entry.point);
   const key=axis==="WIDTH"?"widthM":axis==="DEPTH"?"depthM":"heightM";
   assert.ok(Math.abs(drag.target.entry.fixtureSize[key]-item.visual[key]-(axis==="HEIGHT"?.1:.2))<.001);
  }
 }
 const scene=new THREE.Scene(),handles=createObjectEditHandles(scene);
 handles.update(target,true);
 const shown=scene.getObjectByName("ObjectEditHandles").children.filter(m=>m.visible);
 assert.equal(shown.filter(m=>m.name==="Edit WIDTH").length,2);
 assert.equal(shown.filter(m=>m.name==="Edit HEIGHT").length,0);
 assert.equal(shown.filter(m=>m.name==="Edit ROTATE").length,1);
 const ray=new THREE.Ray(centre.clone().add(new THREE.Vector3(0,5,0)),new THREE.Vector3(0,-1,0));
 assert.equal(beginObjectDrag(target,ray,undefined,true)?.tag.axis,"MOVE");
 handles.dispose();
});

test("slab outline edges stretch independently and retain the opposite edge and source identity",()=>{
 const slab={id:"drive",levelId:"ground",kind:"driveway",x:2,z:4,widthM:3,depthM:2,topM:.01,thicknessMm:100,finish:"broom"};
 const target={kind:"slab",slab};
 const tags=objectTags(target);
 for(const axis of ["WIDTH","DEPTH"]){
  const pair=tags.filter(t=>t.axis===axis);
  assert.equal(pair.length,2);
  const pos=axis==="WIDTH"?"x":"z",size=axis==="WIDTH"?"widthM":"depthM";
  for(const tag of pair){
   const result=objectPreview({target,tag},tag.direction.clone().multiplyScalar(.25));
   assert.equal(result.valid,true);
   const next=result.target.slab;
   assert.equal(next[size],slab[size]+.25);
   assert.equal(next[pos],slab[pos]-(tag.opposite?.25:0));
   assert.equal(tag.opposite?next[pos]+next[size]:next[pos],tag.opposite?slab[pos]+slab[size]:slab[pos]);
   assert.equal(next.id,slab.id);assert.equal(next.finish,slab.finish);assert.equal(next.thicknessMm,slab.thicknessMm);
   assert.equal(objectPreview({target,tag},tag.direction.clone().multiplyScalar(-10)).valid,false);
  }
 }
 assert.equal(slab.x,2);assert.equal(slab.z,4);
 const scene=new THREE.Scene(),view=createObjectEditHandles(scene);
 view.update(target,true);
 const shown=scene.getObjectByName("ObjectEditHandles").children.filter(m=>m.visible);
 assert.equal(shown.length,5);
 assert.ok(!shown.some(m=>m.name==="Edit THICKNESS"));
 const centre=tags.find(t=>t.axis==="MOVE").point;
 const ray=new THREE.Ray(centre.clone().add(new THREE.Vector3(0,5,0)),new THREE.Vector3(0,-1,0));
 assert.equal(beginObjectDrag(target,ray,undefined,true)?.tag.axis,"MOVE");
 view.dispose();
});
