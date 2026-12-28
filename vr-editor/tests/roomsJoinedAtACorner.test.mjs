import test from "node:test";
import assert from "node:assert/strict";
import {extractWallGraphTopology} from "../src/wallGraphTopology.ts";
import {paintArchitecturalPlan} from "../src/architecturalPlan.ts";
const wall=(id,a,b)=>({proposalId:id,scopeKey:"s",levelId:"g",start:a,end:b,heightM:2.7,assembly:{profile:"internal-timber",thicknessMm:90,exteriorSide:"left"},openings:[]});
const box=(id,x0,z0,x1,z1)=>[wall(id+1,[x0,z0],[x1,z0]),wall(id+2,[x1,z0],[x1,z1]),wall(id+3,[x1,z1],[x0,z1]),wall(id+4,[x0,z1],[x0,z0])];
const areas=walls=>extractWallGraphTopology(walls,"g","s").roomFaces.map(f=>+f.areaM2.toFixed(2)).sort((a,b)=>a-b);
test("a large room with a small one hung on a single wall inside it is still a room",()=>{
 assert.deepEqual(areas([...box("o",0,0,10,8),...box("i",4,3,6,5),wall("bridge",[0,4],[4,4])]),[4,76]);
});
test("walls meeting four centimetres out of line still close their room",()=>{
 assert.equal(areas([wall("a",[0,0],[5,0]),wall("b",[5,0],[5,4]),wall("c",[5,4],[2,4]),wall("d",[2,3],[2,4.048]),wall("e",[2,4.048],[0,4.048]),wall("f",[0,4.048],[0,0])]).length,1);
});
test("two sizes on top of each other are not both written",()=>{
 const said=[],ctx=new Proxy({measureText:t=>({width:t.length*6}),fillText:t=>said.push(t)},{get:(o,k)=>o[k]??(()=>{}),set:()=>true});
 const label=(x,text)=>({at:[x,1],text});
 paintArchitecturalPlan(ctx,{lines:[],labels:[label(1,"1000"),label(1.02,"1001"),label(4,"4000")],bounds:[0,0,5,5],level:"g",unlocated:0},800,800);
 assert.ok(said.includes("1000")&&said.includes("4000")&&!said.includes("1001"));
});
