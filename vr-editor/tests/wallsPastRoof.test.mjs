/** An outer wall the roof stops against, as a brick wall on the boundary, stands up past it: covered on top, and carried across a courtyard. */
import test from "node:test";
import assert from "node:assert/strict";
import {wallsPastRoof} from "../src/wallsPastRoof.ts";
import {sectionHeightAt} from "../src/roofClosingWalls.ts";

const wall=(id,start,end,more={})=>({proposalId:id,start,end,heightM:2.7,levelId:"level-1",scopeKey:"s",openings:[],assembly:{profile:"external-timber",sourceRole:"exterior",thicknessMm:140,exteriorSide:"left"},...more});
const walls=[wall("a",[0,0],[12,0]),wall("b",[12,0],[12,8]),wall("c",[12,8],[0,8]),wall("d",[0,8],[0,0])];
/** Rises towards the wall at z=8 and stops `short` of it; `notch` cuts a courtyard out beside that wall. */
const roof=(short,notch=false)=>{const d=9-short;return {id:"roof@north~1",levelId:"level-1",kind:"skillion",x:-1,z:-1,y:2.8,width:14,depth:d,pitch:5,ridge:"x",high:"max",layer:0,
 outline:notch?[[0,0],[14,0],[14,d],[9,d],[9,d-3],[5,d-3],[5,d],[0,d]]:[[0,0],[14,0],[14,d],[0,d]]};};
const span=(v,i)=>[Math.min(...v.map(p=>p[i])),Math.max(...v.map(p=>p[i]))];

test("the gap between a roof and the wall it stops against is covered, out past the face of that wall",()=>{
 const {capping,raised}=wallsPastRoof(walls,[roof(.23)]);
 assert.equal(raised.length,0);
 const [z0,z1]=span(capping,2),[x0,x1]=span(capping,0);
 assert.ok(z0<=7.77&&z0>7.7,"reaches over the roof edge: "+z0);assert.ok(z1>8.07&&z1<8.1,"covers the wall: "+z1);
 assert.ok(x0<.01&&x1>11.99);
 const roofHere=sectionHeightAt(roof(.23),6,8);assert.ok(Math.abs(span(capping,1)[1]-roofHere)<.05,"sits at the roof");
});
test("a roof that runs over its walls, and one too far away, are left alone",()=>{
 for(const s of [roof(-.6),roof(0),roof(.5)])assert.deepEqual(wallsPastRoof(walls,[s]),{capping:[],raised:[]});
 assert.deepEqual(wallsPastRoof(walls,[]),{capping:[],raised:[]});
 const {outline,...plain}=roof(.23);assert.deepEqual(wallsPastRoof(walls,[plain]),{capping:[],raised:[]});       // a roof nobody traced
});
test("the wall is carried across a courtyard at the height it has on both sides",()=>{
 const s=roof(.23,true),{raised}=wallsPastRoof(walls,[s]);
 assert.equal(raised.length,1);
 const [x0,x1]=span(raised[0].vertices,0),[y0,y1]=span(raised[0].vertices,1);
 assert.ok(Math.abs(x0-4)<.01&&Math.abs(x1-8)<.01,[x0,x1].join());assert.equal(y0,2.7);assert.ok(Math.abs(y1-(sectionHeightAt(s,6,8)-.02))<1e-6);
});
test("where the roof runs over its wall, a courtyard does not raise the wall",()=>{
 assert.deepEqual(wallsPastRoof(walls,[roof(-.6,true)]).raised,[]);
});
test("a wall drawn the other way round, or already up to the roof, gives the same cover and nothing doubled",()=>{
 const turned=walls.map(w=>({...w,start:w.end,end:w.start}));
 const a=wallsPastRoof(walls,[roof(.23,true)]),b=wallsPastRoof(turned,[roof(.23,true)]);
 for(const i of [0,1,2])for(const k of [0,1])assert.ok(Math.abs(span(a.capping,i)[k]-span(b.capping,i)[k])<.02);
 assert.equal(b.raised.length,1);
 assert.equal(wallsPastRoof(walls.map(w=>({...w,heightM:3.7})),[roof(.23,true)]).raised.length,0);
});
test("inside walls and slivers are ignored, and every number is usable",()=>{
 const inside=wall("i",[12,8],[0,8],{assembly:{profile:"internal-timber",sourceRole:"internal",thicknessMm:116,exteriorSide:"left"}});
 assert.deepEqual(wallsPastRoof([inside,wall("t",[3,8],[3.1,8])],[roof(.23)]),{capping:[],raised:[]});
 assert.ok(wallsPastRoof(walls,[roof(.23,true)]).capping.flat().every(Number.isFinite));
});
