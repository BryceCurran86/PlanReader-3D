import test from "node:test";
import assert from "node:assert/strict";
import {createDesignStorey,readDesignStoreys,designStoreyElevations,designLevelIds,nextStoreySupport} from "../src/designStoreys.ts";
import {EMPTY_BUILD,updateBuild,STARTING_SIZES} from "../src/buildPlacement.ts";
import {pricedDesignGeometry,aggregateStoreyLines} from "../src/vrAssemblyStudy.ts";
import {STUDY_PROFILE} from "../src/vrDraftAssembly.ts";
const id="design-level-"+"a".repeat(32);
const scope="design";
const points=[[0,0],[8,0],[8,6],[0,6]];
const base={...EMPTY_BUILD,walls:points.map((start,i)=>({proposalId:"wall-"+i,scopeKey:scope,levelId:"ground",start,end:points[(i+1)%4],heightM:2.7,openings:[],assembly:{profile:"external-timber",thicknessMm:140,exteriorSide:"left"}})),ceilings:[{proposalId:"ceiling",scopeKey:scope,levelId:"ground",start:[0,0],end:[8,6],heightM:2.7}]};
test("copied storey is independent, correctly elevated and undoable",()=>{
 const original=JSON.stringify(base),next=createDesignStorey(base,scope,["ground"],"ground",id,2.7,.3,true);
 assert.equal(JSON.stringify(base),original);
 assert.equal(next.walls.length,8);
 assert.deepEqual(designLevelIds(["ground"],next),["ground",id]);
 assert.equal(designStoreyElevations({ground:0},next)[id],3);
 assert.notEqual(next.walls[4].start,base.walls[0].start);
 const undo=updateBuild(next,{kind:"undo"},scope,id,STARTING_SIZES);
 assert.equal(undo.walls.length,4);assert.deepEqual(undo.designStoreys,[]);
 const redo=updateBuild(undo,{kind:"redo"},scope,"ground",STARTING_SIZES);
 assert.equal(redo.walls.length,8);assert.equal(redo.designStoreys[0].id,id);
});
test("blank levels persist in metadata and invalid relationships reject",()=>{
 const next=createDesignStorey(base,scope,["ground"],"ground",id,2.7,.3,false);
 assert.equal(next.walls.length,4);
 assert.deepEqual(readDesignStoreys(next.designStoreys,["ground"]),next.designStoreys);
 assert.throws(()=>readDesignStoreys([{...next.designStoreys[0],above:id}],["ground"]));
 assert.throws(()=>createDesignStorey(next,scope,["ground"],"ground",id,2.7,.3,false));
});
test("multi-storey budget includes suspended floor and unresolved structural review",()=>{
 const next=createDesignStorey(base,scope,["ground"],"ground",id,2.7,.3,true);
 const g=pricedDesignGeometry(next,scope,null,"all",[],{roof:"gable",pitchDeg:25,slabMm:100,slabEnabled:true},next.designStoreys);
 assert.equal(g.storeyStudies.length,2);
 const rows=aggregateStoreyLines(g.storeyStudies,STUDY_PROFILE);
 assert.equal(rows.find(r=>r.id==="suspended-floor").quantity,48);
 assert.equal(rows.find(r=>r.id==="storey-load-path").quantity,null);
 assert.equal(rows.find(r=>r.id==="floor").quantity,96);
 assert.equal(rows.find(r=>r.id==="slab").quantity,4.8);
});

test("upper-storey adjustment retains lower-storey objects and undo identity",()=>{
 const next=createDesignStorey(base,scope,["ground"],"ground",id,2.7,.3,true);
 const previous=next.walls[4],wall={...previous,start:[0,1],end:[8,1]};
 const edited=updateBuild(next,{kind:"adjust",previous,wall},scope,id,STARTING_SIZES);
 assert.notEqual(edited,next);
 assert.deepEqual(edited.walls.slice(0,4),next.walls.slice(0,4));
 assert.deepEqual(edited.walls.find(w=>w.proposalId===previous.proposalId).start,[0,1]);
 assert.deepEqual(updateBuild(edited,{kind:"undo"},scope,id,STARTING_SIZES).walls,next.walls);
});
test("unresolved imported vertical datum remains unavailable for stacked editing",()=>{
 const next=createDesignStorey(base,scope,["ground"],"ground",id,2.7,.3,true);
 assert.equal(designStoreyElevations({},next)[id],undefined);
});

test("whole-building view can add successive storeys without selecting a level first",()=>{
 const next=createDesignStorey(base,scope,["ground"],"ground",id,2.7,.3,true);
 assert.equal(nextStoreySupport(["ground"],base,null),"ground");
 assert.equal(nextStoreySupport(["ground"],next,null),id);
 assert.equal(nextStoreySupport(["ground"],next,"ground"),null);
 const second="design-level-"+"b".repeat(32);
 const third=createDesignStorey(next,scope,["ground"],id,second,2.7,.3,true);
 assert.equal(nextStoreySupport(["ground"],third,null),second);
 assert.equal(designStoreyElevations({ground:0},third)[second],6);
 assert.equal(nextStoreySupport(["ground","other"],base,null),null);
});
