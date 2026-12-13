import test from "node:test";
import assert from "node:assert/strict";
import {Matrix4} from "three";
import {auWallFramingVisual,auSpeedBraceMembers} from "../src/auFramingVisual.ts";
import {nominalWallConnections,nominalShellFraming} from "../src/constructionFrameVisual.ts";
import {nominalRoofTrusses} from "../src/nominalRoofTrusses.ts";
import {connectedDraftShell} from "../src/connectedDraftShell.ts";

const wall={
 proposalId:"w",scopeKey:"test",levelId:"ground",start:[0,0],end:[6,0],heightM:2.7,
 assembly:{profile:"external-timber",thicknessMm:140,exteriorSide:"left"},
 openings:[{openingId:"d",openingKind:"door",offsetM:2,widthM:1,heightM:2.1,sillHeightM:0}],
};

test("AU wall framing places plywood sheet in solid bay and skips the door aperture",()=>{
 const visual=auWallFramingVisual(wall);
 assert.ok(visual.sheets.length>=1);
 assert.equal(visual.certified,false);
 assert.ok(visual.freeBays>=2);
 // Sheet stays in the left solid bay (0–2) or right bay (3–6), never across the door.
 for(const s of visual.sheets){
  const midX=s.origin[0]+s.along[0]/2;
  assert.ok(midX<2-1e-6||midX>3+1e-6);
 }
 assert.ok(visual.rods.length>=4);
 for(const rod of visual.rods){
  assert.ok(rod.a[1]<0);assert.ok(rod.b[1]>2.7);
  assert.ok(rod.a[0]<2-1e-6||rod.a[0]>3+1e-6);
 }
});

test("short solid bay uses metal strap X instead of inventing a sheet panel",()=>{
 const short={...wall,end:[1.1,0],openings:[]};
 const visual=auWallFramingVisual(short);
 assert.equal(visual.sheets.length,0);
 assert.equal(visual.straps.length,2);
});

test("masonry and steel walls receive no timber AU accessories",()=>{
 assert.equal(auWallFramingVisual({...wall,assembly:{profile:"blockwork",thicknessMm:190,exteriorSide:"left"}}).rods.length,0);
 assert.equal(auWallFramingVisual({...wall,assembly:{profile:"internal-steel",thicknessMm:116,exteriorSide:"left"}}).sheets.length,0);
});

test("nominalWallConnections meshes expose bracing sheets and full-height rods",()=>{
 const group=nominalWallConnections(wall);
 assert.ok(group.userData.auFraming.sheets>=1);
 assert.ok(group.userData.auFraming.rods>=4);
 assert.ok(group.children.some(c=>c.userData.auBracingSheets));
 assert.ok(group.children.some(c=>c.userData.constructionAccessory==="tie-down"&&c.geometry.type==="CylinderGeometry"));
 const brace=group.children.find(c=>c.userData.auBracingSheets);
 const matrix=new Matrix4();brace.geometry.computeBoundingBox();
 for(let i=0;i<brace.count;i++){
  brace.getMatrixAt(i,matrix);
  const bounds=brace.geometry.boundingBox.clone().applyMatrix4(matrix);
  assert.ok(bounds.max.x<2+1e-3||bounds.min.x>3-1e-3);
 }
});

test("SpeedBrace zigzags every station and wraps to the top plate",()=>{
 const stations=[0,.9,1.8,2.7];
 const at=(u,v,y)=>[u,y,v];
 const members=auSpeedBraceMembers(stations,at,0,1.5,3,2.74,4.2,2.7);
 assert.ok(members.length>stations.length);
 // Wrap cues drop to plate height.
 assert.ok(members.some(m=>Math.min(m.a[1],m.b[1])<2.7));
});

test("gable shell shows 900 mm truss cue, SpeedBrace, nail plates and continuous rods",()=>{
 const points=[[0,0],[8,0],[8,6],[0,6]];
 const walls=points.map((start,i)=>({proposalId:"w"+i,scopeKey:"s",levelId:"ground",start,end:points[(i+1)%4],heightM:2.7,assembly:{profile:"external-timber",thicknessMm:140,exteriorSide:"left"},openings:[]}));
 const shell=connectedDraftShell(walls,{roof:"gable",pitchDeg:25,slabMm:100});
 const t=nominalRoofTrusses(shell);
 assert.equal(t.spacingAuthority,"illustrative_900mm_not_schedule");
 assert.ok(t.stations>=8&&t.stations<=12);
 assert.ok(t.speedBrace.length>4);
 assert.ok(t.nailPlates.length>t.stations);
 assert.equal(t.rods.length,t.stations*2);
 const group=nominalShellFraming(shell);
 assert.ok(group.children.some(c=>c.userData.constructionAccessory==="bracing"));
 assert.ok(group.userData.trussPreview.speedBrace>4);
 assert.ok(group.userData.trussPreview.nailPlates>0);
});
