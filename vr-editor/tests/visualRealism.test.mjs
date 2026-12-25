import test from "node:test";
import assert from "node:assert/strict";
import {
  isLightingMood, isRenderQuality, maxRenderPixelRatio, mayRenderWallFace,
  realismBudget, shadowMapSize, xrFramebufferScale, xrFramebufferScaleForMode, VISUAL_PRESETS,
} from "../src/visualRealism.ts";

test("four bounded illumination presets provide finite plausible values", () => {
  assert.deepEqual(Object.keys(VISUAL_PRESETS).sort(), ["daylight","dusk","night","studio"]);
  for (const [id, preset] of Object.entries(VISUAL_PRESETS)) {
    assert.equal(isLightingMood(id), true);
    assert.match(preset.label, /illustrative/);
    assert.ok(preset.exposure > 0 && preset.exposure <= 2);
    assert.ok(preset.ambientIntensity > 0 && preset.ambientIntensity <= 4);
    assert.ok(preset.sunIntensity > 0 && preset.sunIntensity <= 5);
    assert.equal(preset.sunPosition.length, 3);
    assert.ok(preset.sunPosition.every(Number.isFinite));
    assert.ok(preset.materialRoughness >= 0.5 && preset.materialRoughness <= 1);
    for (const field of ["background","ambientSky","ambientGround","sunColor"]) {
      assert.ok(Number.isInteger(preset[field]) && preset[field] >= 0 &&
        preset[field] <= 0xffffff);
    }
  }
  assert.equal(isLightingMood("photoreal_verified"), false);
  assert.equal(isLightingMood("__proto__"), false);
});

test("render quality caps are bounded and VR never gets a desktop pixel multiplier", () => {
  assert.equal(isRenderQuality("balanced"), true);
  assert.equal(isRenderQuality("high"), true);
  assert.equal(isRenderQuality("ultra"), false);
  assert.equal(maxRenderPixelRatio("balanced", false), 1.5);
  assert.equal(maxRenderPixelRatio("high", false), 2);
  assert.equal(maxRenderPixelRatio("high", true), 1);
  assert.deepEqual(["performance", "balanced", "high"].map(xrFramebufferScale), [0.8, 0.9, 1]);
  assert.equal(xrFramebufferScaleForMode("high", false), 1);
  assert.equal(xrFramebufferScaleForMode("high", true), 1.2);
  assert.equal(xrFramebufferScaleForMode("balanced", true), 1.05);
  assert.equal(xrFramebufferScaleForMode("performance", true), 0.9);
  const lockedXr = realismBudget("high", true, true);
  assert.equal(lockedXr.detail, true);
  assert.equal(lockedXr.shadows, true);
  assert.equal(lockedXr.landscape, true);
  assert.equal(lockedXr.shadowRefreshMs, 250);
  assert.ok(lockedXr.environmentIntensity > 0.85);
  for (const quality of ["performance", "balanced", "high"])
    assert.deepEqual(realismBudget(quality, false, true), realismBudget(quality, false, false), "The headset lock leaves the desktop view alone");
  assert.equal(shadowMapSize("high"), 2048);
  assert.equal(shadowMapSize("balanced"), 1024);
});

test("no missing, unknown or nonfinite height may be photorealistically extruded", () => {
  assert.equal(mayRenderWallFace("wallFace", 2.7), true);
  for (const h of [undefined,null,0,-1,NaN,Infinity,1000]) {
    assert.equal(mayRenderWallFace("wallFace",h), false);
  }
  assert.equal(mayRenderWallFace("wallLine",2.7),false);
  assert.equal(mayRenderWallFace("room",2.7),false);
});


import {xrQualityWindow,xrQualityLimit} from "../src/visualRealism.ts";
test("XR adaptation respects selected preset and recovers only after sustained healthy cadence",()=>{
 assert.equal(xrQualityLimit("performance"),0);
 assert.equal(xrQualityLimit("balanced"),1);
 assert.deepEqual(xrQualityWindow("balanced",{cap:2,slow:0,fast:4},72,72,.8),{cap:1,slow:0,fast:0,nextFoveation:.7000000000000001});
 const slow=xrQualityWindow("high",{cap:2,slow:1,fast:0},55,72,undefined);
 assert.deepEqual(slow,{cap:1,slow:0,fast:0});
 assert.equal(xrQualityWindow("high",{cap:1,slow:0,fast:3},72,72,undefined).cap,1);
 assert.equal(xrQualityWindow("high",{cap:1,slow:0,fast:4},72,72,undefined).cap,2);
});
test("severe XR stalls reduce detail promptly and unsupported foveation is never written",()=>{
 assert.deepEqual(xrQualityWindow("high",{cap:2,slow:0,fast:0},25,72,.4),{cap:1,slow:0,fast:0,nextFoveation:1});
 assert.deepEqual(xrQualityWindow("high",{cap:2,slow:0,fast:0},25,72,undefined),{cap:1,slow:0,fast:0});
 assert.deepEqual(xrQualityWindow("performance",{cap:2,slow:2,fast:4},NaN,72,NaN),{cap:0,slow:0,fast:0});
});


import {indirectEnvironmentIntensity} from "../src/visualRealism.ts";
import {readFileSync} from "node:fs";
test("indirect lighting follows the mood and actual environment instead of HDR availability",()=>{
 for(const quality of ["performance","balanced","high"]){
  const day=indirectEnvironmentIntensity("daylight",quality,false);
  const hdr=indirectEnvironmentIntensity("daylight",quality,true);
  const dusk=indirectEnvironmentIntensity("dusk",quality,false);
  const night=indirectEnvironmentIntensity("night",quality,false);
  assert.ok(day>hdr&&hdr>dusk&&dusk>night&&night>0);
  assert.equal(indirectEnvironmentIntensity("studio",quality,false),day);
  assert.equal(indirectEnvironmentIntensity("night",quality,true),night);
 }
 assert.equal(indirectEnvironmentIntensity("daylight","performance",false),.45);
 assert.ok(indirectEnvironmentIntensity("night","high",false)<indirectEnvironmentIntensity("daylight","performance",false));
});
test("live shadow invalidation follows draft wall, ceiling and slab edits",()=>{
 const source=readFileSync(new URL("../src/Scene.tsx",import.meta.url),"utf8");
 const key=source.split("\n").find(line=>line.includes("const nextShadowKey="));
 for(const field of ["buildState.walls","buildState.ceilings","visualSettings.current.independentSlabs"])assert.ok(key?.includes(field));
 assert.match(source,/indirectEnvironmentIntensity\(activeMood,activeQuality,outdoorHdr!==null&&desiredEnvironment===outdoorHdr\)/);
});
