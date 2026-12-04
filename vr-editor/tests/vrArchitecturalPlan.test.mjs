import test from "node:test";
import assert from "node:assert/strict";
import {architecturalPlan,planEditDimensions} from "../src/architecturalPlan.ts";
const wall={proposalId:"a",scopeKey:"scope",levelId:"ground",start:[0,0],end:[5,0],heightM:2.7,assembly:{profile:"internal-timber",thicknessMm:116,exteriorSide:"left"},openings:[{openingId:"d",openingKind:"door",offsetM:1,widthM:.9,heightM:2.1,sillHeightM:0},{openingId:"w",openingKind:"window",offsetM:3,widthM:1,heightM:1,sillHeightM:.9}]};
test("orthographic draft uses actual thickness, opening gaps, symbols and metric dimensions",()=>{
 const plan=architecturalPlan({objects:[]},{walls:[wall]},"ground");
 assert.ok(plan.labels.some(l=>l.text==="5000"));
 assert.ok(plan.lines.some(l=>l.kind==="wall"&&Math.abs(l.a[1]-.058)<1e-9));
 assert.ok(plan.lines.some(l=>l.kind==="door"));
 assert.equal(plan.lines.filter(l=>l.kind==="window").length,2);
 for(const l of plan.lines.filter(l=>l.kind==="wall")){
  assert.ok(!(Math.min(l.a[0],l.b[0])<1.9-1e-7&&Math.max(l.a[0],l.b[0])>1+1e-7));
 }
 assert.equal(architecturalPlan({objects:[]},{walls:[wall]},"upper").lines.length,0);
});
test("source evidence stays a line, unknown openings remain unlocated and source move updates position",()=>{
 const row={objectId:"s",objectType:"wall",levelId:"ground",renderState:"verified",geometry:{kind:"wallFace",start:[0,0],end:[3,0],heightM:2.7},openingReview:{recordCount:2,positioned:[{kind:"door",offsetM:1,widthM:.9}]}};
 const p=architecturalPlan({objects:[row]},{walls:[]},"ground",new Set(["s"]),null,[{objectId:"s",dx:1,dz:2}]);
 assert.equal(p.unlocated,1);assert.equal(p.lines.filter(l=>l.kind==="source").length,1);
 assert.deepEqual(p.lines[0].a,[1,2]);
 assert.equal(p.lines.some(l=>l.kind==="door"),false);
 assert.equal(architecturalPlan({objects:[row]},{walls:[]},"ground",new Set()).lines.length,0);
});

test("verified source floor outlines omit internal triangulation and obey level filtering",()=>{
 const row={objectId:"room",levelId:"ground",objectType:"room",geometry:null};
 const surface={objectId:"room",kind:"floor",renderState:"verified",vertices:[[0,0,0],[4,0,0],[4,0,3],[0,0,0],[4,0,3],[0,0,3]]};
 const scene={objects:[row],sourceSurfaces:[surface]};
 const plan=architecturalPlan(scene,{walls:[]},"ground");
 assert.equal(plan.lines.filter(l=>l.kind==="floor").length,4);
 assert.deepEqual(plan.bounds,[0,0,4,3]);
 assert.equal(architecturalPlan(scene,{walls:[]},"upper").lines.length,0);
});

test("live plan measurements display moved or resized geometry in millimetres",()=>{
 assert.equal(planEditDimensions({kind:"wall",object:{...wall,end:[3,4]}}),"Wall 5000 mm long · 2700 mm high");
 assert.equal(planEditDimensions({kind:"ceiling",object:{start:[5,3],end:[1,0],heightM:2.55}}),"Ceiling 4000 × 3000 mm · height 2550 mm");
 assert.equal(planEditDimensions({kind:"opening",object:{...wall.openings[0],offsetM:1.275}}),"Opening 900 × 2100 mm · 1275 mm from wall start");
 assert.equal(planEditDimensions({kind:"slab",object:{widthM:3.2,depthM:4,thicknessMm:125}}),"Slab 3200 × 4000 mm · 125 mm thick");
});


test("ceiling editing view draws every current ceiling, including ceilings outside wall bounds",()=>{
 const ceiling={proposalId:"c",scopeKey:"scope",levelId:"ground",start:[2,3],end:[8,9],heightM:2.7};
 const scene={objects:[]};
 const plan=architecturalPlan(scene,{walls:[],ceilings:[ceiling]},"ground",undefined,null,[],[],null,[],true);
 assert.equal(plan.lines.filter(l=>l.kind==="ceiling").length,4);
 assert.deepEqual(plan.bounds,[2,3,8,9]);
 assert.ok(plan.labels.some(l=>l.text==="Ceiling 2700 mm"));
 const moved=architecturalPlan(scene,{walls:[],ceilings:[{...ceiling,start:[4,5],end:[10,11],heightM:3}]},"ground",undefined,null,[],[],null,[],true);
 assert.deepEqual(moved.bounds,[4,5,10,11]);
 assert.ok(moved.labels.some(l=>l.text==="Ceiling 3000 mm"));
 assert.equal(architecturalPlan(scene,{walls:[],ceilings:[ceiling]},"upper",undefined,null,[],[],null,[],true).lines.length,0);
 assert.equal(architecturalPlan(scene,{walls:[],ceilings:[ceiling]},"ground").lines.length,0);
});
