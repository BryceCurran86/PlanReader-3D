import test from "node:test";import assert from "node:assert/strict";
import {answerFor} from "../src/partReference.ts";
import {showConstructionItem} from "../src/constructionStages.ts";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
const wall=(id,a,b,role,openings=[],levelId="level-1")=>({scopeKey:"s",proposalId:id,levelId,start:a,end:b,heightM:2.4,assembly:{sourceRole:role},openings});
const line=(n,q=1,u="m²")=>[n,q,u,"Measured"];
const storey=page=>({page,rooms:{"design-ceiling-001":["BED 1",12]},openings:{w1:["window",1800,1200,["BED 1"]]},
 lines:{outer_wall:line("Outside walls"),inner_wall:line("Inside walls"),"openings.window":line("Windows",3,"No."),ceiling:line("Ceilings"),floor:line("Floors"),roof:line("Roof"),"electrical.gpo_power_point":line("Power points",9,"No.")}});
const up="design-level-"+"a".repeat(32);
const model={walls:[wall("design-ext-1",[0,0],[4,0],"exterior",[{openingId:"w1",openingKind:"window",offsetM:1,widthM:1.8,heightM:1.2,sillHeightM:.9}]),wall("design-int-1",[0,3],[4,3],"interior"),wall("design-s2-ext-1",[0,0],[4,0],"exterior",[],up)],
 ceilings:[{proposalId:"design-ceiling-001",levelId:"level-1",start:[0,0],end:[4,3],heightM:2.4,polygon:[[0,0],[4,0],[4,3],[0,3]]},{proposalId:"design-s2-ceiling-001",levelId:up,start:[0,0],end:[4,3],heightM:2.4,polygon:[[0,0],[4,0],[4,3],[0,3]]}],
 items:[{id:"p",itemId:"electrical-double-power-point-white",hostId:"draft-wall:design-int-1",target:"wall",point:[3,.3,3],normal:[0,0,-1],side:1,turn:0}],
 levels:["level-1",up],elevations:{"level-1":0,[up]:2.7},level:null};
const ref={storeys:[storey(3),storey(4)]};
test("a tapped part gives its own take-off lines and plan page",()=>{
 const w=answerFor([1.9,1.5,.05],model,ref);assert.equal(w.name,"Window");assert.match(w.detail,/1,800 wide x 1,200 high, sill at 900/);assert.equal(w.page,3);assert.equal(w.lines[0][0],"Windows");
 assert.equal(answerFor([.3,1.5,.05],model,ref).name,"Outside wall");
 assert.equal(answerFor([1,1.5,2.95],model,ref).name,"Inside wall");
 const p=answerFor([3,.3,2.95],model,ref);assert.match(p.name,/power point/i);assert.equal(p.lines[0][1],9);assert.equal(p.detail,"In BED 1");
 assert.equal(answerFor([2,2.4,1.5],model,ref).name,"BED 1 ceiling");
 assert.equal(answerFor([2,0,1.5],model,ref).name,"BED 1 floor");
});
test("the storey touched is the one answered for",()=>{
 const f=answerFor([2,2.7,1.5],model,ref);assert.equal(f.page,4);assert.equal(f.name,"BED 1 floor");
 assert.equal(answerFor([2,6,1.5],model,ref).name,"Roof");
 assert.equal(answerFor([2,1.5,.05],{...model,level:up},ref).page,4);
});
test("a part the take-off knows nothing of is not named",()=>{
 assert.equal(answerFor([2,1,1.5],model,{storeys:[]}),null);assert.equal(answerFor([9,1,9],model,ref),null);
});

test("the services view shows the lights, points and fixtures the trades connect to",()=>{
 const seen=(stage,...ids)=>ids.map(id=>showConstructionItem(stage,ITEM_CATALOGUE.find(i=>i.group===id)));
 assert.deepEqual(seen("rough-in","lights","electrical","bathroom","tapware","cabinets"),[true,true,true,true,false]);
 assert.deepEqual(seen("framing","lights","electrical","bathroom"),[true,true,false]);
 assert.deepEqual(seen("slab","lights","electrical"),[false,false]);
});

test("a wall at the assumed height says so, until it is given another",()=>{
 const assumed={storeys:[{...storey(3),assumedWallHeightMm:2400},storey(4)]};
 assert.match(answerFor([.3,1.5,.05],model,assumed).detail,/assumed: the plan prints no wall height/);
 assert.doesNotMatch(answerFor([.3,1.5,.05],model,ref).detail,/assumed/);
 const raised={...model,walls:model.walls.map(w=>({...w,heightM:2.7}))};
 assert.doesNotMatch(answerFor([.3,1.5,.05],raised,assumed).detail,/assumed/);
});
