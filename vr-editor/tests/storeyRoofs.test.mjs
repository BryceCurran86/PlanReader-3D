import test from "node:test";import assert from "node:assert/strict";
import {lowerRoofDeck} from "../src/roofEdgeTrim.ts";import {localBuildingShell} from "../src/connectedDraftShell.ts";
const rect=(x0,z0,x1,z1,y=.002)=>[[x0,y,z0],[x1,y,z0],[x1,y,z1],[x0,y,z0],[x1,y,z1],[x0,y,z1]];
const flat=v=>{let n=0;for(let i=0;i<v.length;i+=3){const [a,b,c]=v.slice(i,i+3);n+=Math.abs((b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0]))/2;}return n;};
test("only the part of a lower storey outside the one above gets a flat roof, turned down to its walls",()=>{
 const deck=lowerRoofDeck(rect(0,0,10,8),rect(0,0,6,8),2.7);
 assert.ok(Math.abs(flat(deck)-32)<1e-6);assert.ok(Math.min(...deck.map(p=>p[0]))>=6-1e-6);
 const ys=deck.map(p=>p[1]);assert.ok(Math.abs(Math.max(...ys)-2.78)<1e-9);assert.ok(Math.min(...ys)<2.7);
 assert.deepEqual(lowerRoofDeck(rect(0,0,10,8),rect(-1,-1,11,9),2.7),[]);
});
const ring=points=>points.map((p,i)=>({scopeKey:"s",proposalId:"w"+i,levelId:"l",start:p,end:points[(i+1)%points.length],heightM:2.7,openings:[],assembly:{profile:"external-timber",thicknessMm:140,sourceRole:"exterior"}}));
const settings={roof:"gable",pitchDeg:22.5,slabMm:100,slabEnabled:true};
const upright=v=>{let n=0;for(let i=0;i<v.length;i+=3){const [a,b,c]=v.slice(i,i+3),u=b.map((x,j)=>x-a[j]),w=c.map((x,j)=>x-a[j]);n+=Math.hypot(u[1]*w[2]-u[2]*w[1],u[2]*w[0]-u[0]*w[2],u[0]*w[1]-u[1]*w[0])/2;}return n;};
test("a wall a little off square is still closed up to the roof, without changing measured areas",()=>{
 const plan=lean=>localBuildingShell(ring([[0,0],[10,0],[10,20],[3+lean,20],[3,8],[0,8]]),[],settings);
 const square=plan(0),off=plan(.05),all=s=>upright([...s.gableCandidates.flatMap(g=>g.vertices),...s.gableInfill]);
 assert.equal(square.gableInfill.length,0);assert.ok(off.gableInfill.length>0);
 assert.ok(Math.abs(all(off)-all(square))<1,`${all(off)} against ${all(square)}`);
 assert.equal(off.gableM2,0);
});
