import test from "node:test";
import assert from "node:assert/strict";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
import {editFixtureGroup,cabinetOptions,undoItem} from "../src/itemPlacement.ts";
const scope="group-test",level="ground";
const points=[[0,0],[10,0],[10,8],[0,8]];
const walls=points.map((start,i)=>({scopeKey:scope,levelId:level,proposalId:"wall-"+i,start,end:points[(i+1)%4],heightM:2.4,openings:[]}));
function fixture(id,shape,x,z){
 const item=ITEM_CATALOGUE.find(i=>i.visual.kind==="fixture"&&i.visual.shape===shape&&i.targets.includes("floor"));
 assert.ok(item);
 return {id,itemId:item.id,hostId:"draft-floor:"+level,target:"floor",point:[x,0,z],normal:[0,1,0],side:1,turn:0};
}
const sample=()=>({sourceKey:scope,items:[fixture("cabinet","cabinet",2,2),fixture("sofa","sofa",5,4)],history:[]});
test("group translation preserves relative distance and creates one undo",()=>{
 const before=sample();
 const {draft}=editFixtureGroup(before,scope,["cabinet","sofa"],{kind:"move",dx:.1,dz:.2},walls);
 assert.notStrictEqual(draft,before);
 assert.deepEqual(draft.items.map(p=>p.point),[[2.1,0,2.2],[5.1,0,4.2]]);
 assert.equal(draft.history.length,1);
 assert.deepEqual(undoItem(draft).items,before.items);
});
test("mixed cabinet and furniture dimensions change by the same delta",()=>{
 const before=sample(),cabinet=cabinetOptions(before.items[0]),sofa=ITEM_CATALOGUE.find(i=>i.id===before.items[1].itemId).visual;
 const {draft}=editFixtureGroup(before,scope,["cabinet","sofa"],{kind:"resize",field:"widthM",delta:.05},walls);
 assert.notStrictEqual(draft,before);
 assert.ok(Math.abs(draft.items[0].cabinet.widthM-cabinet.widthM-.05)<1e-8);
 assert.ok(Math.abs(draft.items[1].fixtureSize.widthM-sofa.widthM-.05)<1e-8);
});
test("invalid group transform is rejected without history or partial updates",()=>{
 const before=sample();
 for(const ids of [["cabinet","missing"],["cabinet","cabinet"]])assert.strictEqual(editFixtureGroup(before,scope,ids,{kind:"move",dx:.1,dz:0},walls).draft,before);
 assert.strictEqual(editFixtureGroup(before,scope,["cabinet","sofa"],{kind:"resize",field:"widthM",delta:20},walls).draft,before);
 assert.strictEqual(editFixtureGroup(before,scope,["cabinet","sofa"],{kind:"move",dx:-2,dz:0},walls).draft,before);
});
