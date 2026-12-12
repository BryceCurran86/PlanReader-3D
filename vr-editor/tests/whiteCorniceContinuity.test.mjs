import test from "node:test";import assert from "node:assert/strict";
import {corniceContactRuns,corniceMesh} from "../src/fineConstructionTrim.ts";
import {wallCornerJoins} from "../src/wallCornerJoin.ts";
const wall=(id,a,b,openings=[])=>({proposalId:id,scopeKey:"s",levelId:"l",start:a,end:b,heightM:2.7,assembly:{profile:"internal-timber",sourceRole:"internal",exteriorSide:"left",thicknessMm:90},openings});
test("Cornice follows concave actual ceiling, not its rectangular bounds; paint matches ceiling",()=>{
 const w=wall("w",[0,0],[4,0]);const c={proposalId:"c",scopeKey:"s",levelId:"l",heightM:2.7,start:[0,.045],end:[4,2],polygon:[[0,.045],[1,.045],[1,.6],[3,.6],[3,.045],[4,.045],[4,2],[0,2]]};
 const runs=corniceContactRuns(w,[c]);assert.equal(runs.length,2);assert.ok(runs.every(r=>r.side===1));assert.ok(Math.abs(runs[0].end-1)<.00001);assert.ok(Math.abs(runs[1].start-3)<.00001);
 const m=corniceMesh(w,runs);assert.equal(m.material.color.getHex(),0xffffff);assert.equal(m.material.userData.whiteCeilingPaint,true);assert.ok(m.material.emissiveIntensity>0);
});
test("Unique collinear imported butt gaps close without altering source geometry or openings",()=>{
 const a=wall("a",[0,0],[2,0]),b=wall("b",[2.05,0],[4,0]);const before=JSON.stringify([a,b]);const j=wallCornerJoins([a,b]);assert.equal(j.get("a").end.left[0],2.025);assert.equal(j.get("b").start.left[0],2.025);assert.equal(JSON.stringify([a,b]),before);
 const o={openingId:"d",openingKind:"door",offsetM:1,widthM:1,heightM:2.1,sillHeightM:0};assert.equal(wallCornerJoins([{...a,openings:[o]},b]).size,0);
 assert.equal(wallCornerJoins([a,b,wall("c",[2.04,0],[2.04,2])]).size,0);
});
