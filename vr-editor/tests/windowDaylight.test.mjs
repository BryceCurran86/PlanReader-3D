import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {windowDaylightCandidates,createWindowDaylight,MAX_DAYLIGHT_BOUNCES} from "../src/windowDaylight.ts";
import {starterBuild,starterManifest} from "../src/starterHouse.ts";
import {profileDetails,wallAssembly} from "../src/wallProfiles.ts";
const built=starterBuild(starterManifest()),wall=built.walls.find(w=>w.openings.some(o=>o.openingKind==="window")&&profileDetails(w.assembly).role==="external");
test("daylight is scoped to actual exterior local windows",()=>{
 assert.ok(wall);
 const eye=new THREE.Vector3((wall.start[0]+wall.end[0])/2,1.5,(wall.start[1]+wall.end[1])/2);
 const c=windowDaylightCandidates([wall],wall.scopeKey,wall.levelId,eye);
 assert.ok(c.length>0&&c.length<=MAX_DAYLIGHT_BOUNCES);
 assert.equal(windowDaylightCandidates([wall],"wrong-scope",wall.levelId,eye).length,0);
 assert.equal(windowDaylightCandidates([wall],wall.scopeKey,"wrong-level",eye).length,0);
 assert.equal(windowDaylightCandidates([{...wall,openings:[]}],wall.scopeKey,wall.levelId,eye).length,0);
 assert.ok(c.every(x=>x.direction.y<0&&Number.isFinite(x.area)&&x.area>0));
 const assembly=wallAssembly(wall.assembly),flipped={...wall,assembly:{...assembly,exteriorSide:assembly.exteriorSide==="left"?"right":"left"}};
 const other=windowDaylightCandidates([flipped],wall.scopeKey,wall.levelId,eye);
 assert.ok(Math.abs(c[0].direction.x+other[0].direction.x)<1e-6&&Math.abs(c[0].direction.z+other[0].direction.z)<1e-6);
});
test("window bounce pool uses no shadow maps and disables itself at night and performance tier",()=>{
 const scene=new THREE.Scene(),pool=createWindowDaylight(scene);
 const eye=new THREE.Vector3((wall.start[0]+wall.end[0])/2,1.5,(wall.start[1]+wall.end[1])/2);
 const lights=scene.children.filter(x=>x.isSpotLight);
 assert.equal(lights.length,MAX_DAYLIGHT_BOUNCES);
 pool.update([wall],wall.scopeKey,wall.levelId,"daylight","balanced",eye,true);
 assert.ok(lights.some(x=>x.visible&&x.intensity>0));assert.ok(lights.every(x=>!x.castShadow));
 for(const [m,q,e] of [["night","high",true],["daylight","performance",true],["daylight","high",false]]){
  pool.update([wall],wall.scopeKey,wall.levelId,m,q,eye,e);assert.ok(lights.every(x=>!x.visible&&x.intensity===0));
 }
 pool.dispose();assert.equal(scene.children.length,0);
});
