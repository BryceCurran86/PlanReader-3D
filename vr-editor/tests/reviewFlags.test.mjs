import test from "node:test";import assert from "node:assert/strict";
import {readReviewFlags,flagRadius,FLAG_REPAIRS,FLAG_KINDS} from "../src/reviewFlags.ts";
import {corrugatedRoofGeometry} from "../src/corrugatedRoofGeometry.ts";
const flag={id:"a",kind:"wall",center:[1,2,3],normal:[0,1,0],radiusM:1,levelId:"l",scope:"s",createdAt:"2026-12-11",note:"missing partition",resolved:false};
test("review flags are scoped, finite and persisted with repair suggestions",()=>{assert.deepEqual(readReviewFlags(JSON.stringify([flag]),"s"),[{...flag,issueType:"unclassified",updatedAt:flag.createdAt,targetId:null}]);assert.deepEqual(readReviewFlags(JSON.stringify([flag]),"other"),[]);assert.deepEqual(readReviewFlags(JSON.stringify([{...flag,radiusM:99},{...flag,normal:[0,0,0]}]),"s"),[]);assert.equal(flagRadius([0,0,0],[0,0,0]),.1);assert.equal(flagRadius([0,0,0],[30,0,0]),10);assert.ok(FLAG_KINDS.every(k=>FLAG_REPAIRS[k].length>=2));});
test("large roof relief mesh is bounded and falls back to planar PBR geometry",()=>{const tri=[[0,2,0],[100,2,0],[100,2,100]];const snapshot=JSON.stringify(tri),g=corrugatedRoofGeometry(Array.from({length:4},()=>tri).flat());assert.equal(g,null);assert.equal(JSON.stringify(tri),snapshot);});

import {createCatalogueFixture} from "../src/catalogueFixtures.ts";
test("downlight has an open bezel and exposed luminous diffuser",()=>{const {group}=createCatalogueFixture({kind:"fixture",shape:"downlight",widthM:.09,heightM:.09,depthM:.04,color:0xffffff,roughness:.4,metalness:0,count:1},"ceiling");const bezel=group.getObjectByName("Downlight bezel"),lens=group.getObjectByName("Downlight luminous diffuser");assert.equal(bezel.geometry.type,"RingGeometry");assert.equal(lens.geometry.type,"CircleGeometry");assert.ok(lens.position.z>bezel.position.z);assert.ok(lens.material.emissiveIntensity>0);});

import {updateFlag,mergeFlags,ISSUE_LABELS,ISSUE_REPAIR} from "../src/reviewFlags.ts";
test("legacy flags remain unclassified; classified changes survive stale sync",()=>{const old=readReviewFlags(JSON.stringify([flag]),"s")[0];assert.equal(old.issueType,"unclassified");const missing=updateFlag(old,{issueType:"missing"},Date.parse("2026-12-11T01:00:00Z"));assert.equal(mergeFlags([missing],[old])[0].issueType,"missing");assert.ok(ISSUE_REPAIR.extra.includes("false positive"));assert.ok(ISSUE_LABELS.extra.includes("Extra"));});

import {validMarkShape,preferredMark} from "../src/reviewFlags.ts";
test("missing ceilings use mesh independent closed plan outlines",()=>{
 const mark={kind:"plan-area",reference:"storey-plan",points:[[1,0,1],[4,0,1],[4,0,4],[1,0,4]]};
 assert.equal(preferredMark("ceiling","missing"),"plan-area");assert.equal(preferredMark("wall","missing"),"plan-line");assert.equal(preferredMark("lighting","missing"),"plan-point");assert.equal(preferredMark("wall","extra"),"object-box");
 assert.ok(validMarkShape(mark));assert.deepEqual(readReviewFlags(JSON.stringify([{...flag,mark}]),"s")[0].mark,mark);
 assert.equal(validMarkShape({...mark,points:[[1,0,1],[4,0,4],[4,0,1],[1,0,4]]}),false);
 assert.equal(validMarkShape({...mark,points:[[1,0,1],[4,2,1],[4,0,4]]}),false);
 assert.ok(validMarkShape({kind:"object-box",reference:"rendered-object",points:[[0,0,0],[1,2,3]]}));
});

import {existingMark} from "../src/reviewFlags.ts";
test("continuous marking deduplicates same target while retaining separate walls and classifications",()=>{
 const a={...flag,issueType:"extra",targetId:"wall-1",mark:{kind:"object-box",reference:"rendered-object",points:[[0,0,0],[1,2,3]]}};
 assert.equal(existingMark([a],{...a,id:"b"}),a);
 assert.equal(existingMark([a],{...a,id:"b",targetId:"wall-2",mark:{...a.mark,points:[[5,0,0],[6,2,3]]}}),undefined);
 assert.equal(existingMark([a],{...a,issueType:"incorrect_size"}),undefined);
 assert.equal(existingMark([{...a,resolved:true}],a),undefined);
 assert.equal(existingMark([a],{...a,levelId:"other"}),undefined);
 const line={...flag,issueType:"missing",mark:{kind:"plan-line",reference:"storey-plan",points:[[1,0,1],[3,0,1]]}};
 assert.equal(existingMark([line],{...line,mark:{...line.mark,points:[...line.mark.points].reverse()}}),line);
});

import {removeFlag} from "../src/reviewFlags.ts";
test("removed issues cannot reappear on stale sync and do not prevent a new mark",()=>{
 const a={...flag,issueType:"extra",updatedAt:"2026-12-11T01:00:00Z",targetId:"wall-a"};
 const removed=removeFlag(a);
 assert.equal(removed.removed,true);assert.equal(removed.resolved,true);
 assert.equal(mergeFlags([removed],[{...a,updatedAt:"2099-01-01T00:00:00Z"}])[0].removed,true);
 assert.equal(mergeFlags([a],[removed])[0].removed,true);
 assert.equal(existingMark([removed],a),undefined);
});
