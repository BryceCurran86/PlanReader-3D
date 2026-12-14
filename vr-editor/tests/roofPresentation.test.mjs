import test from "node:test";
import assert from "node:assert/strict";
import {starterBuild,starterManifest,STARTER_SHELL} from "../src/starterHouse.ts";
import {localBuildingShell} from "../src/connectedDraftShell.ts";
import {roofPresentationParts,roofSkinAndGables,addGableDraft,gableArea} from "../src/roofPresentation.ts";
const build=starterBuild(starterManifest());
test("gable closures are separate from roof covering and rectangular roof gains bounded eaves",()=>{
 const shell=localBuildingShell(build.walls,build.ceilings,STARTER_SHELL),before=JSON.stringify(shell);
 const roof=shell.surfaces.find(s=>s.kind==="roof"),split=roofSkinAndGables(roof.vertices);
 assert.ok(split.skin.length>0);assert.equal(split.gables.length,0);assert.equal(split.skin.length,roof.vertices.length);
 assert.ok(shell.gableCandidates.length>0);assert.equal(shell.gableDrafts.length,0);assert.equal(shell.gableM2,0);
 const options=addGableDraft(STARTER_SHELL.roofOptions??DEFAULT_ROOF_OPTIONS,shell.gableCandidates[0]);
 const installed=localBuildingShell(build.walls,build.ceilings,{...STARTER_SHELL,roofOptions:options});
 assert.equal(installed.gableDrafts.length,1);assert.ok(installed.gableM2>0);
 assert.equal(installed.gableM2,gableArea(shell.gableCandidates[0]));assert.equal(installed.roofM2,shell.roofM2);
 const removedRoof=localBuildingShell(build.walls,build.ceilings,{...STARTER_SHELL,roof:"off",roofOptions:options});
 assert.equal(removedRoof.roofM2,0);assert.deepEqual(removedRoof.gableDrafts,installed.gableDrafts);
 const parts=roofPresentationParts(shell);assert.deepEqual([...new Set(parts.map(p=>p.kind))].sort(),["bargeboard","downpipe","fascia","flashing","gutter","ridge","skin","soffit"]);
 assert.equal(parts.filter(p=>p.kind==="skin").length,4);
 const skin=parts.filter(p=>p.kind==="skin").flatMap(p=>p.vertices);
 assert.ok(Math.abs(Math.min(...skin.map(v=>v[0]))+.3)<1e-7);assert.ok(Math.abs(Math.max(...skin.map(v=>v[0]))-10.3)<1e-7);
 assert.ok(Math.abs(Math.min(...skin.map(v=>v[2]))+.3)<1e-7);assert.ok(Math.abs(Math.max(...skin.map(v=>v[2]))-8.3)<1e-7);
 assert.ok(parts.every(p=>p.vertices.length%3===0&&p.vertices.flat().every(Number.isFinite)));
 assert.equal(JSON.stringify(shell),before);
});
test("slab-only or nonrectangular roof does not get invented eaves",()=>{
 const slab=localBuildingShell(build.walls,build.ceilings,{roof:"off",slabEnabled:true,slabMm:100,pitchDeg:22.5});
 assert.deepEqual(roofPresentationParts(slab),[]);
 const triangle={...slab,surfaces:[{kind:"roof",vertices:[[0,2.4,0],[10,2.4,0],[3,2.4,8]]}]};
 assert.deepEqual(roofPresentationParts(triangle),[]);
});

test("concave closed bearing ring produces selectable roof trim without filling recess",()=>{
 const template=build.walls.find(w=>w.assembly?.profile==="external-timber")??build.walls[0];
 const pts=[[0,0],[8,0],[8,4],[4,4],[4,6],[0,6]];
 const walls=pts.map((start,i)=>({...template,proposalId:"concave-"+i,start,end:pts[(i+1)%pts.length],openings:[],assembly:{profile:"external-timber",thicknessMm:140,exteriorSide:"left"}}));
 const shell=localBuildingShell(walls,[],STARTER_SHELL),parts=roofPresentationParts(shell);
 assert.equal(shell.floorM2,40);for(const kind of ["skin","fascia","gutter","soffit"])assert.ok(parts.some(p=>p.kind===kind),kind);
 assert.ok(parts.every(p=>p.vertices.flat().every(Number.isFinite)));
});

import {roofSkinPlanes,DEFAULT_ROOF_OPTIONS,adjustRoofFacePitch} from "../src/roofPresentation.ts";
test("oblique irregular overhangs share roof planes and trim drops beneath exact edges",()=>{
 const template=build.walls[0];
 const pts=[[0,0],[8,0],[8.1,4],[4,4.1],[4,6],[0,6]];
 const walls=pts.map((start,i)=>({...template,proposalId:"angled-"+i,start,end:pts[(i+1)%pts.length],openings:[],assembly:{profile:"external-timber",thicknessMm:140,exteriorSide:"left"}}));
 const settings={...STARTER_SHELL,roof:"gable",ridgeDeg:17,roofOptions:adjustRoofFacePitch(DEFAULT_ROOF_OPTIONS,"roof@north",22.5,7)};
 const shell=localBuildingShell(walls,[],settings),snapshot=JSON.stringify(shell),skin=roofSkinAndGables(shell.surfaces.find(s=>s.kind==="roof").vertices).skin;
 const planes=roofSkinPlanes(skin),parts=roofPresentationParts(shell,settings.roofOptions);
 assert.equal(planes.length,2);
 const covering=parts.filter(p=>p.kind==="skin").flatMap(p=>p.vertices);
 assert.ok(covering.length>0);assert.ok(parts.some(p=>p.kind==="ridge"));assert.ok(parts.some(p=>p.kind==="flashing"));
 const y=(p,v)=>p.x*v[0]+p.z*v[2]+p.h;
 for(let i=0;i<covering.length;i+=3){
  const tri=covering.slice(i,i+3);
  assert.ok(planes.some(p=>tri.every(v=>Math.abs(v[1]-y(p,v))<1e-6)));
  assert.ok(tri.every(v=>Math.abs(v[1]-Math.min(...planes.map(p=>y(p,v))))<1e-6));
 }
 for(const p of parts.filter(p=>p.kind==="fascia"||p.kind==="bargeboard"||p.kind==="soffit"||p.kind==="ridge")){
  const gap=p.kind==="ridge"?.006001:1e-6;
  assert.ok(p.vertices.every(v=>v[1]<=Math.min(...planes.map(q=>y(q,v)))+gap),p.id);
 }
 assert.equal(JSON.stringify(shell),snapshot);
});

test("irregular roof supplies attached nominal downpipes and corner-continuous flat gutter",()=>{
 const template=build.walls[0],pts=[[0,0],[8,0],[8,4],[4,4],[4,6],[0,6]];
 const walls=pts.map((start,i)=>({...template,proposalId:"drain-"+i,start,end:pts[(i+1)%pts.length],openings:[],assembly:{profile:"external-timber",thicknessMm:140,exteriorSide:"left"}}));
 for(const roof of ["flat","gable"]){
  const shell=localBuildingShell(walls,[],{...STARTER_SHELL,roof,ridgeDeg:0}),parts=roofPresentationParts(shell),pipes=parts.filter(p=>p.kind==="downpipe");
  assert.ok(pipes.length>0);assert.ok(pipes.every(p=>p.vertices.flat().every(Number.isFinite)&&p.vertices.some(v=>Math.abs(v[1]-.15)<1e-6)));
  if(roof==="flat"){const a=parts.find(p=>p.id==="gutter@west"),b=parts.find(p=>p.id==="gutter@north");assert.ok(a&&b);const keys=new Set(a.vertices.map(v=>v.map(n=>n.toFixed(6)).join(",")));assert.ok(b.vertices.some(v=>keys.has(v.map(n=>n.toFixed(6)).join(","))));}
 }
});

import {connectedGutterPreview,roofCoveringFinish,setRoofComponentMaterial} from "../src/roofPresentation.ts";
test("draining eave wraps onto both adjacent non-draining edges with shared trough corners",()=>{
 const edges=[
 {side:"north",a:[0,3,0],b:[8,3,0],nx:0,nz:-1,drains:true},
 {side:"east",a:[8,3,0],b:[8,4,4],nx:1,nz:0,drains:false},
 {side:"south",a:[8,4,4],b:[0,4,4],nx:0,nz:1,drains:true},
 {side:"west",a:[0,4,4],b:[0,3,0],nx:-1,nz:0,drains:false}];
 const p=connectedGutterPreview(edges,DEFAULT_ROOF_OPTIONS);
 const north=p.find(x=>x.id==="gutter@north"),east=p.find(x=>x.id==="gutter@east"),west=p.find(x=>x.id==="gutter@west");
 assert.ok(north&&east&&west);
 const key=v=>v.map(x=>x.toFixed(6)).join(",");
 const keys=new Set(north.vertices.map(key));
 assert.ok(new Set(east.vertices.map(key).filter(k=>keys.has(k))).size>=5);
 assert.ok(new Set(west.vertices.map(key).filter(k=>keys.has(k))).size>=5);
 assert.ok(east.vertices.some(v=>v[2]>.25&&v[2]<.35));
});
test("overhang finish inherits actual roof face finish unless explicitly overridden",()=>{
 const v=[[0,2,0],[2,2,0],[2,3,2]];
 const opts=setRoofComponentMaterial(DEFAULT_ROOF_OPTIONS,"roof@north","steel",0x123456);
 assert.equal(roofCoveringFinish(opts,"skin@east",v).color,0x123456);
 const override=setRoofComponentMaterial(opts,"skin@east","steel",0x654321);
 assert.equal(roofCoveringFinish(override,"skin@east",v).color,0x654321);
});
