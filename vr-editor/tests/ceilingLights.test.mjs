import test from "node:test";
import assert from "node:assert/strict";
import {CEILING_FITTINGS,MOST_ITEMS,changeLights,gridPoints,lineUp,onCeilings,planPictures,roomAt,startingGrid} from "../src/ceilingLights.ts";
import {emptyItemDraft,undoItem} from "../src/itemPlacement.ts";

const room=(id,start,end,more={})=>({proposalId:id,scopeKey:"s",levelId:"level-1",start,end,heightM:2.55,...more});
const plain=room("a",[0,0],[4,3]),ell=room("b",[5,0],[9,4],{polygon:[[5,0],[9,0],[9,2],[7,2],[7,4],[5,4]]});
const light="lights-recessed-downlight-90-mm-white",ids=()=>{let n=0;return ()=>"n"+(++n);};
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-9,`${a} is not ${b}`);

test("the usual downlight is offered, lights come first and everything fixes to a ceiling",()=>{
 assert.ok(CEILING_FITTINGS.some(i=>i.id===light));assert.equal(CEILING_FITTINGS[0].group,"lights");
 assert.ok(CEILING_FITTINGS.every(i=>i.targets.includes("ceiling")));
});

test("an even grid leaves half a gap at each wall, and a set distance starts from the walls",()=>{
 const even=gridPoints(plain,{columns:2,rows:3,wallM:null}).points;
 assert.equal(even.length,6);assert.deepEqual([...new Set(even.map(p=>p[0]))],[1,3]);assert.deepEqual([...new Set(even.map(p=>p[1]))],[.5,1.5,2.5]);
 const set=gridPoints(plain,{columns:3,rows:2,wallM:.6}).points;
 [.6,2,3.4].forEach((x,i)=>near([...new Set(set.map(p=>p[0]))][i],x));[.6,2.4].forEach((z,i)=>near([...new Set(set.map(p=>p[1]))][i],z));
 assert.deepEqual(gridPoints(plain,{columns:1,rows:1,wallM:.6}).points,[[2,1.5]]);
 assert.ok(gridPoints(plain,startingGrid(plain)).points.length>=1);
});

test("lights that miss an L-shaped room are left out and counted",()=>{
 const made=gridPoints(ell,{columns:2,rows:2,wallM:null});
 assert.equal(made.points.length,3);assert.equal(made.leftOut,1);
 assert.ok(made.points.every(p=>!(p[0]>7&&p[1]>2)));
});

test("a whole grid goes in as one step and one undo takes it all back",()=>{
 const start=emptyItemDraft("s"),points=gridPoints(plain,{columns:3,rows:2,wallM:null}).points;
 const made=changeLights(start,"s",[plain,ell],points.map(point=>({itemId:light,point})),[],ids());
 assert.equal(made.added,6);assert.equal(made.draft.history.length,1);assert.equal(undoItem(made.draft).items.length,0);
 const one=made.draft.items[0];assert.equal(one.hostId,"draft-ceiling:a");near(one.anchor.xFraction,(4/6)/4);assert.deepEqual(one.normal,[0,-1,0]);
 assert.equal(onCeilings(made.draft.items,[plain]).length,6);
});

test("taking some out and putting others in is still one step",()=>{
 const first=changeLights(emptyItemDraft("s"),"s",[plain],[{itemId:light,point:[1,1]},{itemId:light,point:[3,1]}],[],ids()).draft;
 const next=changeLights(first,"s",[plain],[{itemId:light,point:[1,1]}],["n1"],()=>"m1");
 assert.equal(next.added,1);assert.equal(next.removed,1);assert.deepEqual(next.draft.items.map(i=>i.id),["n2","m1"]);assert.equal(next.draft.history.length,2);
});

test("what cannot go in is named and the rest still goes in",()=>{
 const made=changeLights(emptyItemDraft("s"),"s",[plain],[[1,1],[1.05,1],[20,20],[.02,1],[3,2]].map(point=>({itemId:light,point})),[],ids());
 assert.equal(made.added,2);assert.deepEqual(made.refused.map(r=>r.includes("on top")),[true,false,false]);
 const same=emptyItemDraft("s");assert.equal(changeLights(same,"s",[plain],[{itemId:light,point:[20,20]}],[],ids()).draft,same);
});

test("a full house says so",()=>{
 const big=room("big",[0,0],[100,100]),many=Array.from({length:MOST_ITEMS+5},(_,i)=>({itemId:light,point:[1+i%20,1+Math.floor(i/20)]}));
 const made=changeLights(emptyItemDraft("s"),"s",[big],many,[],ids());
 assert.equal(made.added,MOST_ITEMS);assert.equal(made.refused.length,5);assert.match(made.refused[0],/already has 300/);
});

test("a click lines up with the nearest light only when it is nearly in line",()=>{
 assert.deepEqual(lineUp([1.08,2],[[1,0],[3,2.05]]),{point:[1,2.05],x:true,z:true});
 assert.deepEqual(lineUp([1.3,1],[[1,0]]),{point:[1.3,1],x:false,z:false});
 assert.equal(roomAt([plain,ell],[8,3]),undefined);assert.equal(roomAt([plain,ell],[6,3]),ell);
});

test("only whole picture records from the house's own folder are used",()=>{
 const good={levelId:"level-1",page:3,widthPx:10,heightPx:10,metresPerPx:.01,originX:0,originZ:0,url:"/api/editor/workspaces/w/plan-picture/3"};
 const bad=[{...good,url:"https://example.com/a.png"},{...good,url:"/api/editor/workspaces/other/plan-picture/3"},{...good,url:good.url+"/../../x"},{...good,metresPerPx:0},null];
 assert.deepEqual(planPictures({storeys:[good,...bad]},"w"),[good]);assert.deepEqual(planPictures(undefined,"w"),[]);
});
