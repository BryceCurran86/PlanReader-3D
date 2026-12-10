import test from "node:test";
import assert from "node:assert/strict";
import {substrateMaps,createWallTextureLibrary} from "../src/wallTextures.ts";
import {NoColorSpace} from "three";
test("substrate relief and roughness are deterministic distinct linear channels",()=>{
 const a=substrateMaps("brick",64),b=substrateMaps("concrete",64);
 assert.deepEqual(a,substrateMaps("brick",64));
 assert.notDeepEqual(a.normal,b.normal);
 assert.ok(new Set(a.roughness).size>2);
 const lib=createWallTextureLibrary(),m=lib.get("brick-veneer-timber");
 assert.equal(m.normalMap.colorSpace,NoColorSpace);
 assert.equal(m.roughnessMap.colorSpace,NoColorSpace);
 assert.equal(m.normalMap,lib.get("brick-veneer-steel").normalMap);
 lib.dispose();
});
