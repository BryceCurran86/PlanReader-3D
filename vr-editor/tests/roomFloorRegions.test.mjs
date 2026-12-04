import test from "node:test";
import assert from "node:assert/strict";
import {roomFloorHostId,roomFloorVertices,roomFloorContains,roomFloorCentre,subdivideFloorRegions} from "../src/roomFloorRegions.ts";
import {starterManifest,starterBuild} from "../src/starterHouse.ts";
import {scopeKey} from "../src/reviewDraft.ts";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
import {emptyItemDraft,placeItem,currentItemPlacements,retainRoomFinishes} from "../src/itemPlacement.ts";
test("room regions clip to slab and preserve independent finish slots",()=>{
 const scene=starterManifest(),build=starterBuild(scene),key=scopeKey(scene);
 const top=[[0,.002,0],[10,.002,0],[10,.002,8],[0,.002,0],[10,.002,8],[0,.002,8]];
 const [a,b]=build.ceilings;
 const area=v=>{let sum=0;for(let i=0;i<v.length;i+=3){const [p,q,r]=v.slice(i,i+3);sum+=Math.abs((q[0]-p[0])*(r[2]-p[2])-(q[2]-p[2])*(r[0]-p[0]))/2;}return sum;};
 assert.equal(area(roomFloorVertices(top,a)),48);
 assert.equal(area(roomFloorVertices(top,b)),16);
 const items=ITEM_CATALOGUE.filter(i=>i.group==="floors"&&i.visual.kind==="surface");
 assert.ok(items.length>=2);
 const hit=(c,x,z)=>({hostId:roomFloorHostId(c.proposalId),target:"floor",point:[x,.006,z],normal:[0,1,0],side:1});
 let d=emptyItemDraft(key);
 d=placeItem(d,key,"a",items[0].id,hit(a,3,3),0);
 d=placeItem(d,key,"b",items[0].id,hit(b,8,2),0);
 d=placeItem(d,key,"c",items[1].id,hit(a,3,3),0);
 assert.deepEqual(d.items.map(i=>i.id),["b","c"]);
 const extra={...build.walls[4],proposalId:"extra-partition",start:[1,1],end:[2,1],openings:[]};
 assert.equal(currentItemPlacements(d.items,scene,[...build.walls,extra],false,build.ceilings).length,2);
});

test("diagonal partition creates two polygon floors with conserved slab area; dangling partition does not",()=>{
 const scene=starterManifest(),build=starterBuild(scene),c=build.ceilings[0];
 const [x0,z0]=c.start,[x1,z1]=c.end;
 const wall={...build.walls[0],proposalId:"diagonal",start:[x0,z0],end:[x1,z1],openings:[]};
 const top=[[x0,.002,z0],[x1,.002,z0],[x1,.002,z1],[x0,.002,z0],[x1,.002,z1],[x0,.002,z1]];
 const area=v=>{let sum=0;for(let i=0;i<v.length;i+=3){const [p,q,r]=v.slice(i,i+3);sum+=Math.abs((q[0]-p[0])*(r[2]-p[2])-(q[2]-p[2])*(r[0]-p[0]))/2;}return sum;};
 const regions=subdivideFloorRegions([c],[wall]);assert.equal(regions.length,2);
 assert.ok(regions.every(r=>r.polygon.length===3&&roomFloorContains(r,...roomFloorCentre(r))));
 assert.ok(Math.abs(regions.reduce((n,r)=>n+area(roomFloorVertices(top,r)),0)-Math.abs((x1-x0)*(z1-z0)))<1e-6);
 assert.deepEqual(subdivideFloorRegions([c],[{...wall,end:[(x0+x1)/2,(z0+z1)/2]}]),[c]);
});

test("connected L partition makes a concave room and preserves total floor area",()=>{
 const scene=starterManifest(),build=starterBuild(scene),c={...build.ceilings[0],start:[0,0],end:[6,8]};
 const w=(id,start,end)=>({...build.walls[0],proposalId:id,start,end,openings:[]});
 const partitions=[w("leg-a",[3,0],[3,4]),w("leg-b",[3,4],[6,4])];
 const regions=subdivideFloorRegions([c],partitions);assert.equal(regions.length,2);
 const concave=regions.find(r=>r.polygon.length>4);assert.ok(concave);assert.ok(roomFloorContains(concave,1,1));assert.ok(!roomFloorContains(concave,5,1));
 const top=[[0,.002,0],[6,.002,0],[6,.002,8],[0,.002,0],[6,.002,8],[0,.002,8]];
 const area=v=>{let sum=0;for(let i=0;i<v.length;i+=3){const [p,q,r]=v.slice(i,i+3);sum+=Math.abs((q[0]-p[0])*(r[2]-p[2])-(q[2]-p[2])*(r[0]-p[0]))/2;}return sum;};
 assert.ok(Math.abs(regions.reduce((sum,r)=>sum+area(roomFloorVertices(top,r)),0)-48)<1e-6);
 assert.ok(regions.every(r=>roomFloorContains(r,...roomFloorCentre(r))));
 assert.deepEqual(subdivideFloorRegions([c],[partitions[0]]),[c]);
});

test("ceiling-only resize keeps the chosen room flooring and resolves its displaced sample point",()=>{
 const scene=starterManifest(),build=starterBuild(scene),key=scopeKey(scene);
 const c=build.ceilings[0],item=ITEM_CATALOGUE.find(i=>i.group==="floors"&&i.visual.kind==="surface");
 const draft=placeItem(emptyItemDraft(key),key,"retain-floor",item.id,
  {hostId:roomFloorHostId(c.proposalId),target:"floor",point:[3,.006,3],normal:[0,1,0],side:1},0);
 const resized={...c,start:[0,0],end:[2,2]};
 const next=retainRoomFinishes(draft,[c],build.walls,[resized],build.walls);
 assert.ok(next);assert.equal(next.items[0].id,"retain-floor");assert.equal(next.items[0].itemId,item.id);
 const resolved=currentItemPlacements(next.items,scene,build.walls,false,[resized]);
 assert.equal(resolved.length,1);assert.equal(resolved[0].itemId,item.id);
 assert.ok(roomFloorContains(resized,resolved[0].point[0],resolved[0].point[2]));
});
