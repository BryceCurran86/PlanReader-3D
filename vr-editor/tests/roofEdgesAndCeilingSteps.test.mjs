import test from "node:test";import assert from "node:assert/strict";
import {ceilingStepLinings} from "../src/ceilingSteps.ts";
import {intersectRoofSections} from "../src/roofSectionUnion.ts";
import {roofBoardMeshes,roofCappingMeshes,roofDownpipes,roofGutterMeshes,outsideFloor,surfaceHeightAt,thickenTrim} from "../src/roofEdgeTrim.ts";
const ceiling=(id,x0,z0,x1,z1,heightM,extra={})=>({scopeKey:"s",proposalId:id,levelId:"l",start:[x0,z0],end:[x1,z1],heightM,...extra});
const wall=(id,a,b,heightM=2.55,openings=[],extra={})=>({scopeKey:"s",proposalId:id,levelId:"l",start:a,end:b,heightM,openings,assembly:{thicknessMm:140},...extra});
const span=(v,i)=>[Math.min(...v.map(p=>p[i])),Math.max(...v.map(p=>p[i]))];
const near=(a,b,e=.01)=>assert.ok(Math.abs(a-b)<e,`${a} is not ${b}`);
test("a raked room open to a low hall gets an upright lining up to its own slope",()=>{
 const rooms=[ceiling("raked",0,0,5,4,2.6,{profile:{kind:"raked",axis:"z",riseM:1,highSide:"max"}}),ceiling("hall",5.03,1,8,2,2.55)];
 for(const order of [rooms,[...rooms].reverse()]){
  const v=ceilingStepLinings(order,[]);assert.ok(v.length);
  near(span(v,1)[0],2.55);near(span(v,1)[1],2.6+2/4);assert.deepEqual(span(v,2).map(n=>Math.round(n*100)/100),[1,2]);
  const at1=Math.max(...v.filter(p=>Math.abs(p[2]-1)<1e-6).map(p=>p[1]));near(at1,2.6+1/4);
 }
});
test("a full-height wall needs no lining, and a low one is closed above",()=>{
 const rooms=[ceiling("high",0,0,5,4,3.4),ceiling("low",5.12,0,8,4,2.55)];
 assert.equal(ceilingStepLinings(rooms,[wall("w",[5.06,0],[5.06,4],3.4)]).length,0);
 assert.ok(ceilingStepLinings(rooms,[wall("w",[5.06,0],[5.06,4],2.55)]).length);
 assert.equal(ceilingStepLinings([rooms[0],{...rooms[1],heightM:3.4}],[wall("w",[5.06,0],[5.06,4],3.4)]).length,0);
});
test("rooms apart, on other storeys or meeting exactly level get nothing",()=>{
 assert.equal(ceilingStepLinings([ceiling("a",0,0,2,2,2.4),ceiling("b",3,0,5,2,3)],[]).length,0);
 assert.equal(ceilingStepLinings([ceiling("a",0,0,2,2,2.4),{...ceiling("b",2,0,5,2,3),levelId:"up"}],[]).length,0);
 assert.equal(ceilingStepLinings([ceiling("a",0,0,2,2,2.4),ceiling("b",2,0,5,2,2.4)],[]).length,0);
});
const skillion={id:"roof@north~1",levelId:"l",kind:"skillion",ridge:"x",x:0,z:0,y:2.5,width:16,depth:6,pitch:10};
const hip={id:"roof@north~1",levelId:"l",kind:"hip",ridge:"x",x:0,z:0,y:2.5,width:10,depth:8,pitch:22.5};
test("boards have thickness and capping goes on every edge without a gutter",()=>{
 const joins=intersectRoofSections([skillion]).joins,fascia=roofBoardMeshes(joins,"fascia",.17),barge=roofBoardMeshes(joins,"bargeboard",.17);
 assert.ok(fascia.length&&barge.length);near(span(fascia,1)[0],2.33);near(span(barge,0)[0],-.012,.002);
 const cap=roofCappingMeshes(joins);assert.ok(cap.length);assert.ok(!cap.some(p=>p[2]<-.03));     // none along the low, guttered side
 assert.equal(roofCappingMeshes(intersectRoofSections([hip]).joins).length,0);
 assert.ok([...fascia,...barge,...cap].flat().every(Number.isFinite));
});
test("the gutter stays below the roof sheet and within its size",()=>{
 const v=roofGutterMeshes(intersectRoofSections([hip]).joins,.13,.14);
 near(span(v,1)[0],2.36);assert.ok(span(v,1)[1]<2.5);near(span(v,0)[0],-.13);near(span(v,2)[1],8.13);
 assert.deepEqual(roofGutterMeshes([],.13,.14),[]);
});
test("downpipes stand on a wall, clear of its openings, and not over a patio",()=>{
 const joins=intersectRoofSections([skillion]).joins,front=o=>[wall("w",[.5,.6],[15.5,.6],2.6,o)];
 const v=roofDownpipes(joins,front([]),.13,.14,.09);assert.ok(v.length);near(span(v,1)[0],.05,.05);assert.ok(span(v,2)[1]<.6);
 const window={openingId:"o",openingKind:"window",offsetM:0.1,widthM:2,heightM:1.2,sillHeightM:.9};
 const moved=roofDownpipes(joins,front([window]),.13,.14,.09).filter(p=>p[1]<1);assert.ok(moved.length);assert.ok(Math.min(...moved.map(p=>p[0]))>2.6);
 assert.equal(roofDownpipes(joins,[],.13,.14,.09).length,0);
 assert.equal(roofDownpipes(joins,[wall("far",[.5,4],[15.5,4],3)],.13,.14,.09).length,0);
});
test("an upper downpipe reaches the ground, or stops above a lower roof",()=>{
 const joins=intersectRoofSections([skillion]).joins,walls=[wall("w",[.5,.6],[15.5,.6],2.6)];
 const porch=[[0,-.5,0],[5,-.5,0],[5,-.5,3],[0,-.5,0],[5,-.5,3],[0,-.5,3]];
 const v=roofDownpipes(joins,walls,.13,.14,.09,(x,z)=>{const on=surfaceHeightAt(porch,x,z);return on===null?-2.9:on+.08;});
 near(Math.min(...v.filter(p=>p[0]<5).map(p=>p[1])),-.42,.05);near(Math.min(...v.filter(p=>p[0]>10).map(p=>p[1])),-2.9,.05);
 assert.equal(surfaceHeightAt(porch,6,1),null);
 const lower=o=>[wall("low",[.5,.45],[15.5,.45],2.4,o)],out=v=>Math.min(...v.filter(p=>p[1]<-2&&p[0]<5).map(p=>p[2]));
 const plain=roofDownpipes(joins,walls,.13,.14,.09,-2.9),pushed=roofDownpipes(joins,walls,.13,.14,.09,-2.9,lower([]));near(out(plain)-out(pushed),.15);
 const below=roofDownpipes(joins,walls,.13,.14,.09,-2.9,lower([{openingId:"o",openingKind:"window",offsetM:.1,widthM:2,heightM:1.2,sillHeightM:.9}]));assert.ok(Math.min(...below.filter(p=>p[1]<1).map(p=>p[0]))>2.6);
});
test("eave lining keeps the strip outside the house only",()=>{
 const area=v=>{let n=0;for(let i=0;i<v.length;i+=3){const [a,b,c]=v.slice(i,i+3);n+=Math.abs((b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0]))/2;}return n;};
 const rect=(x0,z0,x1,z1,y)=>[[x0,y,z0],[x1,y,z0],[x1,y,z1],[x0,y,z0],[x1,y,z1],[x0,y,z1]];
 near(area(outsideFloor(rect(0,0,10,8,3),rect(.6,.6,9.4,7.4,0))),80-8.8*6.8,1e-6);
 near(area(outsideFloor(rect(0,0,10,8,3),[])),80,1e-6);assert.equal(outsideFloor(rect(1,1,2,2,3),rect(0,0,3,3,0)).length,0);
});
test("flat trim becomes a closed board",()=>{
 const v=thickenTrim([[0,0,0],[2,0,0],[2,-.2,0],[0,0,0],[2,-.2,0],[0,-.2,0]],.02);assert.equal(v.length,36);assert.deepEqual(span(v,2),[-.01,.01]);
});
