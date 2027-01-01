import test from "node:test";import assert from "node:assert/strict";
import {intersectRoofSections,rawSectionGeometry,roofMeshArea,roofJoinTrim} from "../src/roofSectionUnion.ts";
import {roofGutterMeshes} from "../src/roofEdgeTrim.ts";
const s={id:"roof@north~0",levelId:"ground",kind:"gable",ridge:"x",x:0,z:0,y:3,width:8,depth:4,pitch:30};
test("rectangular hip roof has four slopes and exact covering area",()=>{const h={...s,kind:"hip"};const m=intersectRoofSections([h]);assert.ok(Math.abs(m.areaM2-32/Math.cos(Math.PI/6))<1e-6);assert.ok(m.joins.some(j=>j.kind==="ridge"));assert.ok(rawSectionGeometry(h).length>=12);});
test("cross gables clip overlap and produce valleys",()=>{const b={...s,id:"roof@north~1",ridge:"z",x:2,z:-2,width:4,depth:6};const m=intersectRoofSections([s,b]);assert.ok(m.areaM2<roofMeshArea(rawSectionGeometry(s))+roofMeshArea(rawSectionGeometry(b)));assert.ok(m.joins.some(j=>j.kind==="valley"));assert.ok(m.joins.filter(j=>j.kind==="valley").every(j=>roofJoinTrim(j,.17).flat().every(Number.isFinite)));});
test("coincident roofs count once",()=>{const m=intersectRoofSections([s,{...s,id:"roof@north~1"}]);assert.ok(Math.abs(m.areaM2-roofMeshArea(rawSectionGeometry(s)))<1e-6);});

test("step between adjacent flat roofs is excluded from roof area and closed vertically",()=>{const a={...s,kind:"flat",width:4,depth:4},b={...a,id:"roof@north~1",x:4,y:4};const m=intersectRoofSections([a,b]);const steps=m.joins.filter(j=>j.kind==="step");assert.equal(steps.length,1);assert.equal(m.areaM2,32);assert.ok(Math.abs(roofMeshArea(roofJoinTrim(steps[0],.17))-4)<1e-6);});
test("flat perimeter gutter has continuous shared corner profiles",()=>{const a={...s,kind:"flat",width:4,depth:4};const m=intersectRoofSections([a]);const v=roofGutterMeshes(m.joins,.13,.14);assert.equal(v.length,4*9*6);assert.ok(v.flat().every(Number.isFinite));assert.ok(v.some(p=>Math.abs(p[0]+.13)<1e-6&&Math.abs(p[2]+.13)<1e-6));});
