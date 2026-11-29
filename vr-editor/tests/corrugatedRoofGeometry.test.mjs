import test from "node:test";
import assert from "node:assert/strict";
import {corrugatedRoofGeometry} from "../src/corrugatedRoofGeometry.ts";
test("corrugated roof creates actual relief and preserves horizontal extent",()=>{
 const input=[[0,2,0],[.76,2,0],[.76,2.5,1],[0,2,0],[.76,2.5,1],[0,2.5,1]];
 const snapshot=JSON.stringify(input),g=corrugatedRoofGeometry(input);
 assert.ok(g);const p=g.getAttribute("position");
 assert.ok(p.count>6);let relief=0;
 for(let i=0;i<p.count;i++){assert.ok(p.getX(i)>=-1e-6&&p.getX(i)<=.760001);const height=p.getY(i)-2-.5*p.getZ(i);assert.ok(height>=-1e-6&&height<=.018001);relief=Math.max(relief,height);}
 assert.ok(relief>.015);assert.equal(JSON.stringify(input),snapshot);g.dispose();
});
test("reject malformed roof mesh inputs",()=>{
 assert.equal(corrugatedRoofGeometry([[0,1,0]]),null);
 assert.equal(corrugatedRoofGeometry([[0,1,0],[1,1,0],[0,1,1]],0),null);
});
