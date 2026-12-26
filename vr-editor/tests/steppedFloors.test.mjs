import test from "node:test";
import assert from "node:assert/strict";
import {steppedSlab,wallsFromMainFloor,validFloorDrop} from "../src/steppedFloors.ts";

const wall=(id,start,end,drop)=>({proposalId:id,scopeKey:"s",levelId:"l",start,end,heightM:2.4+(drop??0),openings:[],assembly:{profile:"brick-veneer",thicknessMm:200,exteriorSide:"left",sourceRole:"exterior"},...(drop?{floorDropM:drop}:{})});
const walls=[wall("a",[0,0],[6,0]),wall("b",[6,0],[10,0],.5),wall("c",[10,0],[10,5],.5),wall("d",[10,5],[6,5],.5),wall("e",[6,5],[0,5]),wall("f",[0,5],[0,0])];
const garage={proposalId:"g",scopeKey:"s",levelId:"l",start:[6.1,.1],end:[9.9,4.9],heightM:2.4,floorDropM:.5,polygon:[[6.1,.1],[9.9,.1],[9.9,4.9],[6.1,4.9]]};
const flat=(y)=>[[0,y,0],[10,y,0],[10,y,5],[0,y,0],[10,y,5],[0,y,5]];
const areaAt=(v,y)=>{let a=0;for(let i=0;i+2<v.length;i+=3){const t=v.slice(i,i+3);if(t.every(p=>Math.abs(p[1]-y)<1e-6))a+=Math.abs((t[1][0]-t[0][0])*(t[2][2]-t[0][2])-(t[1][2]-t[0][2])*(t[2][0]-t[0][0]))/2;}return a;};

test("a lower garage floor is cut out of the slab and laid at its own level",()=>{
 const out=steppedSlab([...flat(.002),...flat(-.1)],walls,[garage]);
 const gone=50-areaAt(out,.002);
 assert.ok(gone>=3.8*4.8&&gone<=4*5.01+.5,"the main floor stops at the garage: "+gone);
 assert.ok(areaAt(out,.002-.5)>=3.8*4.8-1e-6);
});
test("the step shows only on the side of the house, never across the garage door",()=>{
 const out=steppedSlab([...flat(.002),...flat(-.1)],walls,[garage]);
 const risers=[];for(let i=0;i+2<out.length;i+=3){const t=out.slice(i,i+3);if(new Set(t.map(p=>p[1].toFixed(4))).size>1)risers.push(t);}
 assert.ok(risers.length>0);
 assert.ok(risers.every(t=>t.every(p=>Math.abs(p[0]-6.1)<.35)),"only beside the house");
});
test("a level house keeps its slab as it was, and the roof is set out from the main floor",()=>{
 const slab=[...flat(.002)];assert.deepEqual(steppedSlab(slab,walls,[{...garage,floorDropM:undefined}]),slab);
 assert.deepEqual(wallsFromMainFloor(walls).map(w=>+w.heightM.toFixed(6)),[2.4,2.4,2.4,2.4,2.4,2.4]);
 assert.ok(validFloorDrop(.57)&&!validFloorDrop(-.1)&&!validFloorDrop(2)&&!validFloorDrop("1"));
});
