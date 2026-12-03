import test from "node:test";
import assert from "node:assert/strict";
import {localOutline,outlineArea,editLocalOutline,outlineBoundary,editConnectedOutline} from "../src/localOutline.ts";
import {EMPTY_BUILD,STARTING_SIZES,updateBuild} from "../src/buildPlacement.ts";
const w=(id,start,end,openings=[])=>({proposalId:id,scopeKey:"s",levelId:"g",start,end,heightM:2.7,openings});
const ring=[w("a",[0,0],[8,0]),w("b",[8,6],[8,0]),w("c",[8,6],[0,6]),w("d",[0,6],[0,0])];
test("closed outline follows actual connected walls independent of their direction",()=>{
 const o=localOutline(ring);
 assert.equal(o.areaM2,48);
 assert.equal(o.edges[1].reversed,true);
 assert.equal(localOutline(ring.slice(0,3)),null);
 assert.equal(localOutline([...ring,w("extra",[0,0],[2,2])]),null);
 assert.equal(outlineArea([[0,0],[4,4],[0,4],[4,0]]),null);
});
test("moving a corner or edge retains joined walls and rejects crossing",()=>{
 const moved=editLocalOutline(ring,{kind:"move-point",index:1,point:[10,0]});
 assert.deepEqual(moved[0].end,[10,0]);assert.deepEqual(moved[1].end,[10,0]);
 assert.equal(localOutline(moved).areaM2,54);
 const side=editLocalOutline(ring,{kind:"move-edge",index:1,delta:[2,0]});
 assert.equal(localOutline(side).areaM2,60);
 assert.equal(editLocalOutline(ring,{kind:"move-point",index:1,point:[4,7]}),null);
});
test("insertion creates a genuine concave point; removal restores area",()=>{
 const extra=editLocalOutline(ring,{kind:"insert-point",index:0,point:[4,2],newId:"e"});
 assert.equal(extra.length,5);assert.equal(localOutline(extra).areaM2,40);
 const removed=editLocalOutline(extra,{kind:"remove-point",index:1});
 assert.equal(removed.length,4);assert.equal(localOutline(removed).areaM2,48);
});
test("opening dimensions preserved, destructive splits rejected and stale edits do not apply",()=>{
 const door={openingId:"d1",openingKind:"door",offsetM:2,widthM:1,heightM:2.1,sillHeightM:0};
 const original=[{...ring[0],openings:[door]},...ring.slice(1)];
 const changed=editLocalOutline(original,{kind:"move-point",index:1,point:[10,0]});
 assert.equal(changed[0].openings[0].widthM,1);
 assert.equal(editLocalOutline(original,{kind:"insert-point",index:0,point:[2.5,0],newId:"e"}),null);
 const state={...EMPTY_BUILD,walls:original};
 const action={kind:"edit-local-outline",expected:JSON.stringify(original),edit:{kind:"move-point",index:1,point:[10,0]}};
 const next=updateBuild(state,action,"s","g",STARTING_SIZES);
 assert.notEqual(next,state);assert.equal(next.history.length,1);
 assert.equal(updateBuild(next,action,"s","g",STARTING_SIZES),next);
 assert.deepEqual(updateBuild(next,{kind:"undo"},"s","g",STARTING_SIZES).walls,original);
});

import {defaultWallAssembly} from "../src/wallProfiles.ts";
const exterior=ring.map(wall=>({...wall,assembly:defaultWallAssembly("external-timber")}));
const partition=w("partition",[0,3],[8,3]);
test("exterior edge enlargement retains the internal partition and moves hosted rectangular ceiling edge",()=>{
 const walls=[...exterior,partition];
 const ceiling={proposalId:"ceiling",scopeKey:"s",levelId:"g",start:[0,0],end:[8,3],heightM:2.7};
 const state={...EMPTY_BUILD,walls,ceilings:[ceiling]};
 assert.equal(localOutline(outlineBoundary(walls)).areaM2,48);
 const action={kind:"edit-local-outline",expected:JSON.stringify(walls),edit:{kind:"move-edge",index:1,delta:[2,0]}};
 const next=updateBuild(state,action,"s","g",STARTING_SIZES);
 assert.notEqual(next,state);
 assert.equal(localOutline(outlineBoundary(next.walls)).areaM2,60);
 assert.deepEqual(next.walls.find(w=>w.proposalId==="partition").end,[10,3]);
 assert.deepEqual(next.ceilings[0].end,[10,3]);
 const undo=updateBuild(next,{kind:"undo"},"s","g",STARTING_SIZES);
 assert.deepEqual(undo.walls,walls);assert.deepEqual(undo.ceilings,[ceiling]);
 assert.deepEqual(updateBuild(undo,{kind:"redo"},"s","g",STARTING_SIZES).walls,next.walls);
});
test("partitioned outline retains safe topology changes and rejects incomplete external ring",()=>{
 const walls=[...exterior,partition];
 const inserted=editConnectedOutline(walls,{kind:"insert-point",index:0,point:[4,0],newId:"new"});
 assert.ok(inserted);
 assert.equal(localOutline(outlineBoundary(inserted)).points.length,5);
 assert.equal(inserted.find(w=>w.proposalId==="partition"),partition);
 const removed=editConnectedOutline(inserted,{kind:"remove-point",index:1});
 assert.ok(removed);assert.equal(localOutline(outlineBoundary(removed)).areaM2,48);
 assert.equal(removed.find(w=>w.proposalId==="partition"),partition);
 assert.equal(editConnectedOutline(walls,{kind:"insert-point",index:1,point:[7,3],newId:"cut"}),null);
 assert.equal(editConnectedOutline(walls,{kind:"insert-point",index:0,point:[4,4],newId:"cross"}),null);
 assert.equal(editConnectedOutline(walls.filter(w=>w.proposalId!=="a"),{kind:"move-edge",index:0,delta:[1,0]}),null);
 assert.equal(editConnectedOutline([...walls,{...partition,proposalId:"other",levelId:"upper"}],{kind:"move-edge",index:1,delta:[2,0]}),null);
});

test("straight exterior split and join retain opening identity and dimensions",()=>{
 const door={openingId:"door",openingKind:"door",offsetM:2,widthM:1,heightM:2.1,sillHeightM:0};
 const window={openingId:"window",openingKind:"window",offsetM:5,widthM:1.2,heightM:1.1,sillHeightM:.9};
 const walls=[{...exterior[0],openings:[door,window]},...exterior.slice(1),partition];
 const split=editConnectedOutline(walls,{kind:"insert-point",index:0,point:[4,0],newId:"split"});
 assert.ok(split);
 assert.deepEqual(split.find(w=>w.proposalId==="a").openings,[door]);
 assert.deepEqual(split.find(w=>w.proposalId==="split").openings,[{...window,offsetM:1}]);
 assert.equal(split.find(w=>w.proposalId==="partition"),partition);
 const joined=editConnectedOutline(split,{kind:"remove-point",index:1});
 assert.ok(joined);
 assert.deepEqual(joined.find(w=>w.proposalId==="a").openings,[door,window]);
 assert.equal(editConnectedOutline(walls,{kind:"insert-point",index:0,point:[2.5,0],newId:"cut"}),null);
 const bent=editConnectedOutline(walls,{kind:"insert-point",index:0,point:[4,1],newId:"bend"});
 assert.ok(bent);
 const left=bent.find(w=>w.proposalId==="a"),right=bent.find(w=>w.proposalId==="bend");
 assert.deepEqual(left.end,[4,1]);assert.deepEqual(right.start,[4,1]);
 const run=Math.hypot(4,1);
 assert.equal(left.openings.length,1);assert.equal(right.openings.length,1);
 assert.ok(Math.abs(left.openings[0].offsetM-(2.5*run/4-.5))<1e-9);
 assert.ok(Math.abs(right.openings[0].offsetM-(1.6*run/4-.6))<1e-9);
 assert.deepEqual({...left.openings[0],offsetM:door.offsetM},door);
 assert.deepEqual({...right.openings[0],offsetM:window.offsetM},window);
 assert.equal(bent.find(w=>w.proposalId==="partition"),partition);
 assert.equal(localOutline(outlineBoundary(bent)).areaM2,44);
 const unbent=editConnectedOutline(bent,{kind:"remove-point",index:1});
 assert.ok(unbent);
 const apertures=unbent.find(w=>w.proposalId==="a").openings;
 assert.equal(apertures.length,2);
 for(const [actual,expected] of apertures.map((o,i)=>[o,[door,window][i]])){
  assert.ok(Math.abs(actual.offsetM-expected.offsetM)<1e-9);
  assert.deepEqual({...actual,offsetM:expected.offsetM},expected);
 }
 assert.equal(editConnectedOutline(walls,{kind:"insert-point",index:0,point:[2.5,1],newId:"bend-cut"}),null);
});
test("reverse-oriented perimeter split retains physical opening location",()=>{
 const door={openingId:"reverse",openingKind:"door",offsetM:1,widthM:1,heightM:2.1,sillHeightM:0};
 const walls=[exterior[0],{...exterior[1],openings:[door]},...exterior.slice(2)];
 const split=editConnectedOutline(walls,{kind:"insert-point",index:1,point:[8,3],newId:"reverse-split"});
 assert.ok(split);
 assert.deepEqual(split.find(w=>w.proposalId==="reverse-split").openings,[door]);
 const joined=editConnectedOutline(split,{kind:"remove-point",index:2});
 assert.ok(joined);
 assert.deepEqual(joined.find(w=>w.proposalId==="b").openings,[door]);
});

test("straight perimeter split and join preserve the entire ceiling and undo history",()=>{
 const ceiling={proposalId:"ceiling",scopeKey:"s",levelId:"g",start:[0,0],end:[8,6],heightM:2.7};
 const initial={...EMPTY_BUILD,walls:exterior,ceilings:[ceiling]};
 const edit=(state,edit)=>updateBuild(state,{kind:"edit-local-outline",expected:JSON.stringify(state.walls),edit},"s","g",STARTING_SIZES);
 const split=edit(initial,{kind:"insert-point",index:0,point:[4,0],newId:"split-ceiling"});
 assert.notEqual(split,initial);
 assert.strictEqual(split.ceilings,initial.ceilings);
 const joined=edit(split,{kind:"remove-point",index:1});
 assert.notEqual(joined,split);
 assert.strictEqual(joined.ceilings,initial.ceilings);
 assert.deepEqual(updateBuild(joined,{kind:"undo"},"s","g",STARTING_SIZES).walls,split.walls);
});
test("bent perimeter updates a matching full ceiling and refuses ambiguous partial ceilings",()=>{
 const ceiling={proposalId:"ceiling",scopeKey:"s",levelId:"g",start:[0,0],end:[8,6],heightM:2.7};
 const upper={...ceiling,proposalId:"upper",levelId:"upper"};
 const initial={...EMPTY_BUILD,walls:exterior,ceilings:[ceiling,upper]};
 const edit=(state,edit)=>updateBuild(state,{kind:"edit-local-outline",expected:JSON.stringify(state.walls),edit},"s","g",STARTING_SIZES);
 const bend={kind:"insert-point",index:0,point:[4,1],newId:"bend-ceiling"};
 const next=edit(initial,bend);
 assert.notEqual(next,initial);
 assert.equal(outlineArea(next.ceilings[0].polygon),44);
 assert.strictEqual(next.ceilings[1],upper);
 const joined=edit(next,{kind:"remove-point",index:1});
 assert.equal(outlineArea(joined.ceilings[0].polygon),48);
 assert.deepEqual(updateBuild(next,{kind:"undo"},"s","g",STARTING_SIZES).ceilings,initial.ceilings);
 const partial={...initial,ceilings:[{...ceiling,end:[8,3]}]};
 assert.strictEqual(edit(partial,bend),partial);
});
