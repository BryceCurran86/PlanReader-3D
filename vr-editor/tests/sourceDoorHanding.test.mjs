import test from "node:test";
import assert from "node:assert/strict";
import {localDoorMotion,swingLeafSpan} from "../src/localDoorMotion.ts";
import {localNavigationWalls,doorKey} from "../src/walkthroughDoors.ts";
import {architecturalPlan} from "../src/architecturalPlan.ts";
const base={proposalId:"wall",scopeKey:"scope",levelId:"ground",start:[0,0],end:[6.18,0],heightM:2.7,assembly:{profile:"internal-timber",thicknessMm:140,exteriorSide:"left"}};
for(const hinge of ["start","end"])for(const side of ["left","right"])test("same handing in 3D navigation and plan "+hinge+" "+side,()=>{
 const o={openingId:"d",openingKind:"door",doorMechanism:"swing",offsetM:1,widthM:.95,heightM:2.1,sillHeightM:0,doorLeafWidthM:.87,doorHingeEnd:hinge,doorSwingSide:side};
 const wall={...base,openings:[o]},span=swingLeafSpan(o),motion=localDoorMotion(wall,o,.07);
 const segments=localNavigationWalls(wall,new Set([doorKey("wall","d")]));
 const leaf=segments.find(s=>Math.abs(s.halfThickness-.02)<1e-8);
 const plan=architecturalPlan({objects:[]},{walls:[wall]},"ground");
 const symbol=plan.lines.find(l=>l.kind==="door");
 assert.ok(leaf&&symbol&&motion);
 assert.ok(Math.abs(leaf.start[0]-motion.pivot[0])<1e-8);
 assert.ok(Math.abs(leaf.start[0]-symbol.a[0])<1e-8);
 assert.ok(Math.abs(leaf.end[1]-symbol.b[1])<1e-8);
 assert.equal(Math.round(span.width*1000),870);
 assert.equal(Math.sign(leaf.end[1]),side==="left"?1:-1);
});
test("clear room span differs from outside wall length",()=>{
 const c={levelId:"ground",polygon:[[.16,.07],[6.02,.07],[6.02,3],[.16,3]]};
 const p=architecturalPlan({objects:[]},{walls:[{...base,openings:[]}],ceilings:[c]},"ground");
 assert.ok(p.labels.some(l=>l.text==="5860 clear"));
 assert.ok(!p.labels.some(l=>l.text==="6180"));
});
test("unverified source opening does not invent swing",()=>{
 const o={openingId:"d",openingKind:"door",offsetM:1,widthM:.95,heightM:2.1,sillHeightM:0,doorSwingUnverified:true};
 const wall={...base,openings:[o]};
 assert.equal(localDoorMotion(wall,o,0),null);
 assert.equal(architecturalPlan({objects:[]},{walls:[wall]},"ground").lines.filter(l=>l.kind==="door").length,0);
});
