import {displayCeilingDraft} from "../src/buildScene.ts";
import * as THREE from "three";
import {objectTags,beginObjectDrag,objectPreview} from "../src/objectEditHandles.ts";
import test from "node:test";
import assert from "node:assert/strict";
import {connectedDraftShell,localBuildingShell,DEFAULT_SHELL} from "../src/connectedDraftShell.ts";
import {installSkylights,validSkylights} from "../src/skylightGeometry.ts";
import {DEFAULT_ROOF_OPTIONS} from "../src/roofPresentation.ts";
const points=[[0,0],[8,0],[8,6],[0,6]];
const walls=points.map((start,i)=>({proposalId:"w"+i,scopeKey:"local",levelId:"ground",start,end:points[(i+1)%4],heightM:2.7,openings:[]}));
const spec={id:"skylight",xM:2,zM:1.5,widthM:1,depthM:1};
const settings={...DEFAULT_SHELL,roof:"gable",ridgeDeg:0};
const projected=v=>{let n=0;for(let i=0;i<v.length;i+=3){const [a,b,c]=v.slice(i,i+3);n+=Math.abs((b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0]))/2;}return n;};
test("roof and ceiling are actually cut and shaft returns are quantified",()=>{
 const shell=connectedDraftShell(walls,settings),result=installSkylights(shell,[spec]);
 assert.ok(result);assert.ok(Math.abs(projected(result.roofVertices)-47)<1e-6);
 assert.ok(Math.abs(projected(result.ceilingVertices)-47)<1e-6);
 assert.ok(Math.abs(result.fixtures[0].roofAreaM2-1/Math.cos(Math.PI/8))<1e-6);
 assert.equal(result.fixtures[0].glass.length,6);assert.equal(result.fixtures[0].shaft.length,24);
 const changed=localBuildingShell(walls,[],{...settings,roofOptions:{...DEFAULT_ROOF_OPTIONS,skylights:[spec]}});
 assert.ok(changed.skylights);assert.equal(changed.floorM2,shell.floorM2);
 assert.ok(Math.abs(changed.roofM2-(shell.roofM2-result.fixtures[0].roofAreaM2))<1e-6);
 assert.ok(Math.abs(changed.ceilingM2-(shell.ceilingM2-1+result.fixtures[0].shaftAreaM2))<1e-6);
});
test("ridge crossings, edge cuts, overlapping openings and missing ceiling are blocked",()=>{
 const shell=connectedDraftShell(walls,settings);
 assert.equal(installSkylights(shell,[{...spec,zM:3}]),null);
 assert.equal(installSkylights(shell,[{...spec,xM:.2}]),null);
 assert.equal(validSkylights([spec,{...spec,id:"other"}]),false);
 const changed=localBuildingShell(walls,[{...walls[0],start:[5,4],end:[8,6]}],{...settings,roofOptions:{...DEFAULT_ROOF_OPTIONS,skylights:[spec]}});
 assert.ok(changed.skylightBlocked);assert.equal(changed.skylights,undefined);
});
test("flat roof aperture and multiple separated skylights preserve area",()=>{
 const shell=connectedDraftShell(walls,{...settings,roof:"flat"});
 const result=installSkylights(shell,[spec,{...spec,id:"two",xM:5}]);
 assert.ok(result);assert.ok(Math.abs(projected(result.roofVertices)-46)<1e-6);assert.equal(result.fixtures.length,2);
});

test("operable skylight rotates rigidly about upper edge; quantities and cutout remain constant",()=>{
 const shell=connectedDraftShell(walls,settings);
 const closed=installSkylights(shell,[{...spec,operable:true,openDeg:0}]),open=installSkylights(shell,[{...spec,operable:true,openDeg:30}]);
 assert.ok(closed&&open);
 assert.deepEqual(open.roofVertices,closed.roofVertices);assert.deepEqual(open.ceilingVertices,closed.ceilingVertices);
 assert.deepEqual(open.fixtures[0].frame,closed.fixtures[0].frame);
 assert.equal(open.fixtures[0].shaftAreaM2,closed.fixtures[0].shaftAreaM2);
 const a=closed.fixtures[0].glass,b=open.fixtures[0].glass;
 assert.ok(b.some((v,i)=>v[1]>a[i][1]+.05));
 for(let i=0;i<a.length;i++)for(let j=0;j<i;j++)assert.ok(Math.abs(Math.hypot(...a[i].map((n,k)=>n-a[j][k]))-Math.hypot(...b[i].map((n,k)=>n-b[j][k])))<1e-6);
 assert.equal(validSkylights([{...spec,openDeg:30}]),false);
 assert.equal(validSkylights([{...spec,operable:true,openDeg:90}]),false);
});

test("custom stepped ceiling accepts a skylight within one feature and rejects crossings",()=>{
 const ceiling={proposalId:"custom",scopeKey:"local",levelId:"ground",start:[0,0],end:[8,6],heightM:2.5,features:[{id:"raised",u0:.125,v0:.125,u1:.375,v1:.375,offsetM:.15}]};
 const opts=skylights=>({...settings,roofOptions:{...DEFAULT_ROOF_OPTIONS,skylights}});
 const shell=localBuildingShell(walls,[ceiling],opts([spec]));
 assert.ok(shell.skylights);assert.equal(shell.skylights.fixtures[0].ceilingId,"custom");
 const vertices=shell.skylights.cutDrafts.custom;
 assert.ok(Math.abs(projected(vertices)-47)<1e-6);
 assert.equal(shell.ceilingM2,0);
 assert.ok(shell.skylights.fixtures[0].shaft.every(v=>v[1]>=2.65-1e-6));
 const crossing=localBuildingShell(walls,[ceiling],opts([{...spec,xM:1}]));
 assert.ok(crossing.skylightBlocked);assert.equal(crossing.skylights,undefined);
 const overlap=localBuildingShell(walls,[ceiling,{...ceiling,proposalId:"overlap"}],opts([spec]));
 assert.ok(overlap.skylightBlocked);
});

test("skylight grips move and stretch with opposite edge fixed and invalid ridge crossing rejected",()=>{
 const opts={...settings,roofOptions:{...DEFAULT_ROOF_OPTIONS,skylights:[spec]}};
 const shell=localBuildingShell(walls,[],opts),target={kind:"skylight",shell,settings:opts,id:spec.id,ceilings:[]};
 const tags=objectTags(target);assert.equal(tags.length,5);
 const grip=tags.find(t=>t.axis==="WIDTH"&&!t.opposite);
 const ray=new THREE.Ray(grip.point.clone().add(new THREE.Vector3(0,4,0)),new THREE.Vector3(0,-1,0));
 const drag=beginObjectDrag(target,ray,undefined,true);assert.equal(drag.tag.axis,"WIDTH");
 const preview=objectPreview(drag,new THREE.Vector3(.2,0,0));assert.ok(preview.valid);
 const resized=preview.target.settings.roofOptions.skylights[0];
 assert.equal(resized.widthM,1.2);assert.equal(resized.xM,2.1);
 assert.ok(Math.abs(resized.xM-resized.widthM/2-(spec.xM-spec.widthM/2))<1e-6);
 const move=tags.find(t=>t.axis==="MOVE");
 const moveRay=new THREE.Ray(move.point.clone().add(new THREE.Vector3(0,4,0)),new THREE.Vector3(0,-1,0));
 const moveDrag=beginObjectDrag(target,moveRay,undefined,true);
 assert.equal(objectPreview(moveDrag,new THREE.Vector3(0,0,1.5)).valid,false);
 assert.equal(target.settings.roofOptions.skylights[0].widthM,1);
});

test("cutout preserves independent feature material, LED strips and nominal step framing",()=>{
 const ceiling={proposalId:"custom",scopeKey:"local",levelId:"ground",start:[0,0],end:[8,6],heightM:2.5,features:[{id:"raised",u0:.125,v0:.125,u1:.375,v1:.375,offsetM:.15,finish:"dark",led:true}]};
 const shell=localBuildingShell(walls,[ceiling],{...settings,roofOptions:{...DEFAULT_ROOF_OPTIONS,skylights:[spec]}});
 assert.ok(shell.skylights);
 const cut=shell.skylights.cutDrafts.custom,ranges=shell.skylights.cutRanges.custom;
 assert.ok(ranges.length===1);assert.equal(ranges[0].feature.finish,"dark");
 assert.equal(ranges[0].start+ranges[0].count,cut.length);
 const mesh=displayCeilingDraft(ceiling,cut,shell.skylights.fixtures,ranges);
 assert.equal(mesh.material.length,2);
 assert.equal(mesh.children.filter(o=>o.name==="Ceiling feature LED").length,4);
 assert.ok(mesh.children.some(o=>o.userData.constructionAccessory==="ceiling-frame"));
 mesh.traverse(o=>{if(o.isMesh){o.geometry.dispose();for(const m of Array.isArray(o.material)?o.material:[o.material])m.dispose();}});
});
test("skylight can be hosted by a single raked ceiling plane",()=>{
 const ceiling={proposalId:"raked",scopeKey:"local",levelId:"ground",start:[0,0],end:[8,6],heightM:2.4,profile:{kind:"raked",axis:"z",riseM:.4}};
 const shell=localBuildingShell(walls,[ceiling],{...settings,roofOptions:{...DEFAULT_ROOF_OPTIONS,skylights:[spec]}});
 assert.ok(shell.skylights);assert.ok(shell.skylights.fixtures[0].ceilingAreaM2>1);
});
