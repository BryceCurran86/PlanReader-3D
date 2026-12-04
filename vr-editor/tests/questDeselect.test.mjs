import test from "node:test";
import assert from "node:assert/strict";
import {questBPressed,questBEdge} from "../src/pcVr2Support.ts";
const source=(pressed,patch={})=>({handedness:"right",targetRayMode:"tracked-pointer",profiles:["oculus-touch-v3"],gamepad:{mapping:"xr-standard",buttons:[{pressed:true},null,null,null,{pressed:true},{pressed}]},...patch});
test("Quest B is independent of trigger and A; fires once on press",()=>{
  assert.equal(questBPressed(source(false)),false);
  assert.equal(questBPressed(source(true)),true);
  const observations=[null,false,true,true,false,true];
  assert.deepEqual(observations.slice(1).map((p,i)=>questBEdge(observations[i],p)),[false,true,false,false,true]);
});
test("Left Y, unknown profiles, nonstandard mapping, missing button and reconnect abstain",()=>{
  assert.equal(questBPressed(source(true,{handedness:"left"})),null);
  assert.equal(questBPressed(source(true,{profiles:["generic-trigger-squeeze-thumbstick"]})),null);
  assert.equal(questBPressed(source(true,{gamepad:{mapping:"standard",buttons:[]}})),null);
  assert.equal(questBPressed(source(true,{gamepad:{mapping:"xr-standard",buttons:[]}})),null);
  assert.equal(questBPressed(null),null);
  assert.equal(questBEdge(null,true),false);
  assert.equal(questBEdge(true,null),false);
});
