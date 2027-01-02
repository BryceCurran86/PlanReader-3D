import test from "node:test";
import assert from "node:assert/strict";
import {inWords,planShare} from "../src/planShare.ts";
const raw={percent:65,from_you:10,standard:20,missing:5,parts:[{key:"roof_shape",part:"Roof shape",plan:0,you:100,standard:0,missing:0},{key:"x",part:"Bad",plan:"lots"}]};
test("the share read off the plan is shown with its parts, and a part that makes no sense is left out",()=>{
 const s=planShare(raw);assert.equal(s.plan,65);assert.deepEqual(s.parts.map(p=>p.part),["Roof shape"]);
 assert.equal(inWords(s),"65% from the plan, 10% from your answers, 20% standard sizes, 5% not known yet");assert.equal(inWords(s.parts[0]),"100% from your answers");
});
test("an older house, or nonsense, shows no percentage",()=>{for(const bad of [undefined,null,{},{percent:140,from_you:0,standard:0,missing:0},"65"])assert.equal(planShare(bad),null);});
