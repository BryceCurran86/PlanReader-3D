import test from "node:test";
import assert from "node:assert/strict";
import {junctionOffsets,subdivideLocalJunctions} from "../src/wallJunctionSubdivision.ts";
import {STARTING_SIZES,EMPTY_BUILD,planLength} from "../src/buildPlacement.ts";
import {emptyItemDraft,placeItem} from "../src/itemPlacement.ts";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
const wall=(proposalId,start,end,openings=[])=>({proposalId,start,end,openings,scopeKey:"local",levelId:"ground",heightM:2.4});
const run=(walls,items=emptyItemDraft("local"))=>{let i=0;return subdivideLocalJunctions({...EMPTY_BUILD,walls},items,"local","ground",STARTING_SIZES,()=> "section-"+ ++i);};
test("T junction splits once, preserves length, and does not split again",()=>{
 const walls=[wall("main",[0,0],[8,0]),wall("partition",[4,0],[4,3])];
 assert.deepEqual(junctionOffsets(walls[0],walls),[4]);
 const result=run(walls);assert.equal(result.count,1);assert.equal(result.build.walls.length,3);assert.equal(result.build.history.length,1);
 assert.equal(result.build.walls.reduce((n,w)=>n+planLength(w.start,w.end),0),11);
 assert.equal(run(result.build.walls,result.items).count,0);
});
test("cross junction subdivides both walls, multiple junctions preserve segment order",()=>{
 const result=run([wall("main",[0,0],[10,0]),wall("cross",[3,-2],[3,2]),wall("tee",[7,0],[7,2])]);
 assert.equal(result.count,3);assert.equal(result.build.walls.length,6);
 assert.deepEqual(result.build.walls.slice(0,3).map(w=>[w.start[0],w.end[0]]),[[0,3],[3,7],[7,10]]);
});
test("does not cut through a door or across a different floor",()=>{
 const door={openingId:"door",offsetM:3.5,widthM:1,heightM:2.04,sillHeightM:0,openingKind:"door"};
 const walls=[wall("main",[0,0],[8,0],[door]),wall("tee",[4,0],[4,3]),{...wall("other",[6,0],[6,3]),levelId:"upper"}];
 assert.deepEqual(junctionOffsets(walls[0],walls),[]);assert.equal(run(walls).count,0);
});
test("both original face finishes survive subdivision and one face can change independently",()=>{
 const paints=ITEM_CATALOGUE.filter(i=>i.group==="paint"&&i.targets.includes("wall"));assert.ok(paints.length>=3);
 const hit=(id,side,offset)=>({hostId:"draft-wall:"+id,target:"wall",point:[offset,1.2,0],normal:[0,0,-side],side,anchor:{kind:"wall",offsetM:offset}});
 let items=placeItem(emptyItemDraft("local"),"local","left",paints[0].id,hit("main",1,1),0);
 items=placeItem(items,"local","right",paints[1].id,hit("main",-1,1),0);
 const result=run([wall("main",[0,0],[8,0]),wall("tee",[4,0],[4,3])],items);
 assert.equal(result.items.items.length,4);
 const updated=placeItem(result.items,"local","changed",paints[2].id,hit("section-1",1,1),0);
 assert.equal(updated.items.length,4);
 assert.equal(updated.items.find(p=>p.hostId==="draft-wall:section-1"&&p.side===1).itemId,paints[2].id);
 assert.equal(updated.items.find(p=>p.hostId==="draft-wall:section-1"&&p.side===-1).itemId,paints[1].id);
 assert.equal(updated.items.find(p=>p.hostId==="draft-wall:main"&&p.side===1).itemId,paints[0].id);
});

test("starter subdivision preserves original geometry, opening positions, assemblies and hosted furnishings",async()=>{
 const {starterManifest,starterBuild,starterBounds}=await import("../src/starterHouse.ts");
 const {starterFurnishings}=await import("../src/starterFurnishings.ts");
 const {scopeKey}=await import("../src/reviewDraft.ts");
 const {currentItemPlacements}=await import("../src/itemPlacement.ts");
 const scene=starterManifest(),initial=starterBuild(scene),items=starterFurnishings(scene);
 let i=0;const result=subdivideLocalJunctions(initial,items,scopeKey(scene),"ground",STARTING_SIZES,()=> "starter-section-"+ ++i);
 assert.ok(result.count>0);
 assert.equal(result.build.walls.length,initial.walls.length+result.count);
 assert.deepEqual(result.build.ceilings,initial.ceilings);
 assert.deepEqual(starterBounds(result.build.walls),starterBounds(initial.walls));
 const round=n=>Math.round(n*1e6)/1e6;
 const length=walls=>round(walls.reduce((n,w)=>n+planLength(w.start,w.end),0));
 assert.equal(length(result.build.walls),length(initial.walls));
 const openings=walls=>walls.flatMap(w=>w.openings.map(o=>{
  const l=planLength(w.start,w.end);
  return {...o,offsetM:undefined,position:w.start.map((v,k)=>round(v+(w.end[k]-v)*o.offsetM/l))};
 })).sort((a,b)=>a.openingId.localeCompare(b.openingId));
 assert.deepEqual(openings(result.build.walls),openings(initial.walls));
 for(const w of result.build.walls){
  const original=initial.walls.find(o=>[w.start,w.end].every(p=>{
   const dx=o.end[0]-o.start[0],dz=o.end[1]-o.start[1];
   const x=p[0]-o.start[0],z=p[1]-o.start[1],dot=x*dx+z*dz;
   return Math.abs(x*dz-z*dx)<1e-6&&dot>=-1e-6&&dot<=dx*dx+dz*dz+1e-6;
  }));
  assert.ok(original,"Every new section lies on original wall geometry");
  assert.deepEqual(w.assembly,original.assembly);
  assert.equal(w.heightM,original.heightM);
 }
 const retained=currentItemPlacements(result.items.items,scene,result.build.walls,false,result.build.ceilings);
 for(const item of items.items)assert.ok(retained.some(p=>p.id===item.id&&p.itemId===item.itemId),"Retain "+item.id);
 assert.equal(subdivideLocalJunctions(result.build,result.items,scopeKey(scene),"ground",STARTING_SIZES,()=> "unexpected-"+ ++i).count,0);
});
