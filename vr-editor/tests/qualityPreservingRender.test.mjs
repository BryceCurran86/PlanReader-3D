import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {readFileSync} from "node:fs";
import {createOutdoorEnvironment} from "../src/outdoorEnvironment.ts";
import {materialDetailMaps,plankDetailMaps} from "../src/materialDetail.ts";
import {nearestPreviewLights} from "../src/lightingPreview.ts";
test("selected quality is stable during editing and cadence adaptation",()=>{
 const source=readFileSync(new URL("../src/Scene.tsx",import.meta.url),"utf8");
 assert.match(source,/const activeQuality=requestedQuality;/);
 assert.doesNotMatch(source,/modelDragActive\(\)\?0:adaptiveCap/);
 assert.doesNotMatch(source,/setFoveation\(tuning.nextFoveation\)/);
});
test("landscape instances retain all trees, shrubs, paving and caster roles",()=>{
 const scene=new THREE.Scene(),env=createOutdoorEnvironment(scene);
 const bounds={minX:0,maxX:10,minZ:0,maxZ:8};
 env.update(true,false,0,0,false,bounds,true);
 const garden=scene.getObjectByName("Illustrative landscaping");
 assert.equal(garden.children.length,5);
 assert.equal(garden.children.reduce((sum,m)=>sum+m.count,0),34);
 assert.equal(garden.children.filter(m=>m.castShadow).reduce((sum,m)=>sum+m.count,0),16);
 assert.ok(garden.children.every(m=>m.isInstancedMesh&&m.receiveShadow&&m.boundingSphere.radius>0));
 const before=[...garden.children];env.update(true,false,1,1,false,{...bounds},true);
 assert.deepEqual(garden.children,before);
 env.dispose();assert.equal(scene.children.length,0);
});
test("cached material templates preserve pixels and caller ownership",()=>{
 for(const factory of [()=>materialDetailMaps("concrete"),plankDetailMaps]){
  const a=factory(),b=factory();
  for(const key of Object.keys(a)){
   assert.notEqual(a[key],b[key]);assert.notEqual(a[key].image.data,b[key].image.data);
   assert.deepEqual(a[key].image.data,b[key].image.data);
   a[key].image.data[0]^=255;
   const c=factory();assert.equal(c[key].image.data[0],b[key].image.data[0]);Object.values(c).forEach(t=>t.dispose());
  }
  Object.values(a).forEach(t=>t.dispose());Object.values(b).forEach(t=>t.dispose());
 }
});
test("bounded fixture selection matches full sort including stable ties",()=>{
 const fixtures=Array.from({length:100},(_,i)=>({id:String(100-i),position:[i%9-4,2,i%7-3]}));
 fixtures.push({id:"bad",position:[NaN,0,0]},{id:"far",position:[20,0,0]});
 const eye=[0,0,0],distance=f=>f.position.reduce((sum,v,i)=>sum+(v-eye[i])**2,0);
 const oracle=fixtures.filter(f=>f.position.every(Number.isFinite)&&distance(f)<=100).sort((a,b)=>distance(a)-distance(b)||a.id.localeCompare(b.id)).slice(0,4);
 assert.deepEqual(nearestPreviewLights(fixtures,eye),oracle);
});
