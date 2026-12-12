import test from "node:test";import assert from "node:assert/strict";
import * as THREE from "three";
import {batchStaticFixtureParts} from "../src/fixtureDrawBatch.ts";
import {xrFoveationWindow} from "../src/visualRealism.ts";
import {bakeFloorDaylight} from "../src/floorDaylightBake.ts";
test("Static material batching preserves exact bounds, triangle counts and protected fittings",()=>{
 const root=new THREE.Group(),mat=new THREE.MeshStandardMaterial(),glass=new THREE.MeshStandardMaterial({transparent:true,opacity:.2});
 const add=(x,m=mat)=>{const o=new THREE.Mesh(new THREE.BoxGeometry(1,1,1),m);o.position.x=x;o.castShadow=true;o.receiveShadow=true;root.add(o);return o;};
 add(-2);add(0);add(2);const host=add(4),pane=add(6,glass),door=new THREE.Group();root.add(door);door.add(new THREE.Mesh(new THREE.BoxGeometry(1,1,1),mat));door.position.x=8;
 const before=new THREE.Box3().setFromObject(root),count=()=>{let n=0;root.traverse(o=>{if(o.isMesh)n+=(o.geometry.index?.count??o.geometry.getAttribute("position").count)/3;});return n;},tri=count();
 assert.equal(batchStaticFixtureParts(root,host),2);
 assert.equal(root.children.length,4);assert.ok(root.children.includes(host)&&root.children.includes(pane)&&root.children.includes(door));
 assert.ok(before.equals(new THREE.Box3().setFromObject(root)));assert.equal(count(),tri);
 assert.equal(root.children.find(o=>o.name==="Static fixture detail batch").material,mat);
});
test("Adaptive foveation stays within quality budget and recovers slowly",()=>{
 let s={slow:0,fast:0},f=0;for(let i=0;i<30;i++){s=xrFoveationWindow("high",s,40,72,f);f=s.next??f;}assert.equal(f,.5);
 for(let i=0;i<60;i++){s=xrFoveationWindow("high",s,72,72,f);f=s.next??f;}assert.ok(f<.001);
 assert.equal(xrFoveationWindow("balanced",{slow:0,fast:0},40,72,undefined).next,undefined);
});
test("Elevated receiver bake respects walls and stays bounded",()=>{
 const wall=(id,a,b,exterior,openings=[])=>({proposalId:id,scopeKey:"s",levelId:"l",start:a,end:b,heightM:2.7,assembly:{profile:exterior?"external-timber":"internal-timber",sourceRole:exterior?"exterior":"internal",thicknessMm:90,exteriorSide:"right"},openings});
 const a=wall("ext",[0,0],[4,0],true,[{openingId:"w",openingKind:"window",offsetM:1,widthM:2,heightM:1.2,sillHeightM:.8}]),b=wall("partition",[0,2],[4,2],false),bounds={minX:0,maxX:4,minZ:0,maxZ:4};
 const lit=bakeFloorDaylight([a],"s","l",bounds,64,2.4),blocked=bakeFloorDaylight([a,b],"s","l",bounds,64,2.4);
 const sample=(map,x,z)=>map.image.data[(Math.floor(z*16)*64+Math.floor(x*16))*4];
 assert.ok(sample(lit,2,3)>0);assert.equal(sample(blocked,2,3),0);assert.ok(sample(blocked,2,1)>0);
 assert.equal(bakeFloorDaylight([a],"s","l",bounds,64,NaN),null);
});
