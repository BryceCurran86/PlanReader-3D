import test from "node:test";
import assert from "node:assert/strict";
import {corrugatedRoofGeometry} from "../src/corrugatedRoofGeometry.ts";
test("corrugated roof creates actual relief and preserves horizontal extent",()=>{
 const input=[[0,2,0],[.76,2,0],[.76,2.5,1],[0,2,0],[.76,2.5,1],[0,2.5,1]];
 const snapshot=JSON.stringify(input),g=corrugatedRoofGeometry(input);
 assert.ok(g);const p=g.getAttribute("position");
 assert.ok(p.count>6);let relief=0;
 for(let i=0;i<p.count;i++){assert.ok(p.getX(i)>=-1e-6&&p.getX(i)<=.760001);const height=p.getY(i)-2-.5*p.getZ(i);assert.ok(height>=-1e-6&&height<=.018001);relief=Math.max(relief,height);}
 assert.ok(relief>.015);assert.equal(JSON.stringify(input),snapshot);g.dispose();
});
test("reject malformed roof mesh inputs",()=>{
 assert.equal(corrugatedRoofGeometry([[0,1,0]]),null);
 assert.equal(corrugatedRoofGeometry([[0,1,0],[1,1,0],[0,1,1]],0),null);
});

test("rotated roof ribs follow true cross-slope projection",()=>{
 const input=[[0,2,0],[1,2.5,0],[1,3,1],[0,2,0],[1,3,1],[0,2.5,1]];
 const g=corrugatedRoofGeometry(input);assert.ok(g);const p=g.getAttribute("position");
 for(let i=0;i<p.count;i++){const x=p.getX(i),z=p.getZ(i);const phase=(x-z)/Math.SQRT2*2*Math.PI/.076;
 const expected=.018*(.5-.5*Math.cos(phase));assert.ok(Math.abs(p.getY(i)-2-.5*(x+z)-expected)<.00001);}
 g.dispose();
});

import * as THREE from "three";
import {roofProfileUV} from "../src/corrugatedRoofGeometry.ts";
import {roofSurfaceVisual} from "../src/roofSurfaceVisual.ts";
import {createMaterialDetailLibrary,microSurfacePixels} from "../src/materialDetail.ts";
import {applyMaterialDetailBudget} from "../src/materialQuality.ts";
test("large sloped roof keeps full-coverage corrugation at performance quality",()=>{
 const vertices=[[0,2,0],[20,12,0],[20,12,12],[0,2,0],[20,12,12],[0,2,12]],snapshot=JSON.stringify(vertices),lib=createMaterialDetailLibrary();
 const visual=roofSurfaceVisual(vertices,lib,undefined,false);
 assert.equal(visual.relief,false);assert.equal(visual.geometry.getAttribute("position").count,6);
 const uv=visual.geometry.getAttribute("uv");assert.ok(Math.abs(uv.getX(0)-uv.getX(1))<1e-6);assert.ok(Math.abs(Math.abs(uv.getX(2)-uv.getX(1))-12/.076)<.0001);
 const normal=visual.material.normalMap,mesh=new THREE.Mesh(visual.geometry,visual.material);
 applyMaterialDetailBudget(mesh,false);assert.equal(visual.material.normalMap,normal);assert.equal(visual.material.roughnessMap,null);
 assert.equal(visual.material.normalScale.x,1);assert.equal(JSON.stringify(vertices),snapshot);
 const m=microSurfacePixels("roof",256).normal;assert.ok(Math.abs(m[64*4]-128)>60);assert.ok(Math.abs(m[192*4]-128)>60);
 const tile=roofSurfaceVisual(vertices,lib,{material:"tile",color:0x777777},false);assert.equal(tile.material.map,lib.get("roof-tile").map);
 const g=roofSurfaceVisual([[0,2,0],[1,2.5,0],[1,2.5,1]],lib,undefined,true);assert.ok(g.relief);assert.equal(g.geometry.getAttribute("uv").count,g.geometry.getAttribute("position").count);
 for(const v of [visual,tile,g]){v.geometry.dispose();v.material.dispose();}lib.dispose();
});

import {connectedRoofRelief} from "../src/corrugatedRoofGeometry.ts";
test("connected roof pieces receive actual relief on one shared sampling grid or all fall back",()=>{
 const face=[[0,2,0],[8,2,0],[8,4,4],[0,2,0],[8,4,4],[0,4,4]],edge=[[0,2,0],[8,2,0],[8,1.85,-.3],[0,2,0],[8,1.85,-.3],[0,1.85,-.3]];
 const g=connectedRoofRelief([face,edge]);assert.ok(g);assert.equal(g.length,2);
 const counts=g.map(x=>x.getAttribute("position").count/3);assert.ok(counts.every(x=>x>2));assert.ok(counts.reduce((a,b)=>a+b,0)<=60000);
 const seam=mesh=>{const p=mesh.getAttribute("position"),coords=new Set();for(let i=0;i<p.count;i++)if(Math.abs(p.getZ(i))<1e-7)coords.add(p.getX(i).toFixed(5)+":"+p.getY(i).toFixed(5));return coords;};
 assert.deepEqual(seam(g[0]),seam(g[1]));g.forEach(x=>x.dispose());
 assert.equal(connectedRoofRelief([face,edge],1),null);
});

test("connected roof has consistent upwards normals irrespective of triangle winding",()=>{
 const tri=[[0,2,0],[1,2,0],[1,2.5,1]];
 const g=connectedRoofRelief([tri,tri.slice().reverse()]);assert.ok(g);
 for(const mesh of g){const n=mesh.getAttribute("normal");for(let i=0;i<n.count;i++)assert.ok(n.getY(i)>0);}
 const samples=mesh=>{const p=mesh.getAttribute("position"),n=mesh.getAttribute("normal"),set=new Set();for(let i=0;i<p.count;i++)set.add([p.getX(i),p.getY(i),p.getZ(i),n.getX(i),n.getY(i),n.getZ(i)].map(v=>v.toFixed(5)).join(","));return set;};
 assert.deepEqual(samples(g[0]),samples(g[1]));g.forEach(x=>x.dispose());
});
