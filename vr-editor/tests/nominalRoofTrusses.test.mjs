import {DEFAULT_ROOF_OPTIONS} from "../src/roofPresentation.ts";
import test from "node:test";
import assert from "node:assert/strict";
import {connectedDraftShell,localBuildingShell} from "../src/connectedDraftShell.ts";
import {nominalRoofTrusses} from "../src/nominalRoofTrusses.ts";
import {ceilingPerimeterMembers,nominalShellFraming} from "../src/constructionFrameVisual.ts";
const points=[[0,0],[8,0],[8,6],[0,6]];
const walls=points.map((start,i)=>({proposalId:"w"+i,scopeKey:"s",levelId:"ground",start,end:points[(i+1)%4],heightM:2.7,assembly:{profile:"external-timber",thicknessMm:140,exteriorSide:"left"},openings:[]}));
const settings={roof:"gable",pitchDeg:25,slabMm:100,ridgeDeg:0};
test("rectangular gable trusses have complete chord/web sets with full-height bearing rods",()=>{
 const shell=connectedDraftShell(walls,settings),t=nominalRoofTrusses(shell);
 assert.ok(t.stations>=8);assert.equal(t.members.length,t.stations*9);
 assert.equal(t.rods.length,t.stations*2);assert.equal(t.plates.length,t.rods.length*2);
 assert.ok(t.speedBrace.length>4);assert.ok(t.nailPlates.length>t.stations);
 assert.equal(t.spacingAuthority,"illustrative_900mm_not_schedule");
 for(const rod of t.rods){assert.ok(rod.a[1]<0&&rod.b[1]>2.7);assert.equal(rod.a[0],rod.b[0]);assert.equal(rod.a[2],rod.b[2]);assert.ok(Math.abs(rod.a[2])<1e-6||Math.abs(rod.a[2]-6)<1e-6);}
 const group=nominalShellFraming(shell);
 assert.ok(group.children.some(c=>c.userData.constructionAccessory==="tie-down"&&c.geometry.type==="CylinderGeometry"));
 assert.ok(group.children.some(c=>c.userData.constructionAccessory==="bracing"));
 assert.equal(group.userData.trussPreview.certified,false);
});
test("openings block rods, and an absent slab cannot receive a rod anchor",()=>{
 const changed=walls.map((w,i)=>i===0?{...w,openings:[{openingId:"door",openingKind:"door",offsetM:2,widthM:1,heightM:2.1,sillHeightM:0}]}:w);
 const shell=connectedDraftShell(changed,settings),t=nominalRoofTrusses(shell);
 assert.ok(t.rods.length<t.stations*2);
 assert.ok(t.rods.every(r=>Math.abs(r.a[2])>1e-6||r.a[0]<2||r.a[0]>3));
 assert.equal(nominalRoofTrusses(connectedDraftShell(walls,{...settings,slabEnabled:false})).rods.length,0);
});
test("raised ceiling and concave roof do not invent standard truss support",()=>{
 const ceiling={proposalId:"c",scopeKey:"s",levelId:"ground",start:[0,0],end:[8,6],heightM:2.7,profile:{kind:"raked",axis:"x",riseM:.5}};
 const raised=nominalRoofTrusses(localBuildingShell(walls,[ceiling],settings));
 assert.equal(raised.stations,0);assert.match(raised.reason,/Raised ceiling/);
 const perimeter=ceilingPerimeterMembers(ceiling);assert.equal(perimeter.length,4);
 assert.ok(perimeter.some(m=>Math.abs(m.a[1]-m.b[1])>.4));
});

test("vaulted ceiling below the roof has clearance-checked scissor chord envelope",()=>{
 const ceiling={proposalId:"c",scopeKey:"s",levelId:"ground",start:[0,0],end:[8,6],heightM:2.65,profile:{kind:"vaulted",axis:"z",riseM:.55}};
 const shell=localBuildingShell(walls,[ceiling],settings),t=nominalRoofTrusses(shell);
 assert.ok(t.stations>=8);assert.equal(t.scissorStations,t.stations);assert.equal(t.blocked,0);
 assert.equal(t.members.length,t.stations*9);
 for(let i=0;i<t.members.length;i+=9){
  const left=t.members[i+4],right=t.members[i+5];
  assert.equal(left.a[1],2.7);assert.equal(right.b[1],2.7);
  assert.ok(left.b[1]>=3.2+.044);assert.deepEqual(left.b,right.a);
 }
});
test("skylight conflict blocks only intersecting truss stations, not other trusses",()=>{
 const skylights=[{id:"sky",xM:2,zM:1.5,widthM:1,depthM:1}];
 const shell=localBuildingShell(walls,[],{...settings,roofOptions:{...DEFAULT_ROOF_OPTIONS,skylights}});
 assert.ok(shell.skylights);
 const t=nominalRoofTrusses(shell);
 assert.ok(t.blockedAperture>0);assert.ok(t.stations>0);
 assert.ok(t.members.every(m=>m.a[0]<1.45||m.a[0]>2.55));
});
test("an excessively raised ceiling never falls back to a standard chord crossing the space",()=>{
 const ceiling={proposalId:"c",scopeKey:"s",levelId:"ground",start:[0,0],end:[8,6],heightM:2.7,profile:{kind:"vaulted",axis:"z",riseM:2}};
 const shell=localBuildingShell(walls,[ceiling],settings),t=nominalRoofTrusses(shell);
 assert.equal(t.stations,0);assert.ok(t.blockedClearance>0);assert.equal(t.rods.length,0);
 const group=nominalShellFraming(shell);assert.equal(group.userData.trussPreview.blockedClearance,t.blockedClearance);
});
