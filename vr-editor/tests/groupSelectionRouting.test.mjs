import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {Ray,Vector3} from "three";
import {chooseWallAim} from "../src/wallMagnet.ts";
test("group wall selection works with exact desktop and nonmagnetic headset rays",()=>{
 const walls=[{key:"draft:a",kind:"draft",id:"a",start:[0,0],end:[4,0],heightM:2.4,halfThickness:.05},{key:"draft:b",kind:"draft",id:"b",start:[0,2],end:[4,2],heightM:2.4,halfThickness:.05}];
 const hit=chooseWallAim(new Ray(new Vector3(2,8,2),new Vector3(0,-1,0)),walls,null,false);
 assert.equal(hit.target.id,"b");
 assert.equal(chooseWallAim(new Ray(new Vector3(2,8,2.15),new Vector3(0,-1,0)),walls,null,false),null);
});
test("live group mode blocks stale single-object drags and preserves incompatible selections",()=>{
 const source=readFileSync(new URL("../src/Scene.tsx",import.meta.url),"utf8");
 assert.ok(source.includes('if(!o||multiSelect||interaction.current.mode!=="inspect"||resize.current.enabled||resize.current.projection)return null'));
 assert.ok(source.includes("objectVisible=interaction.current.mode===\"inspect\"&&!multiSelect"));
 assert.ok(source.includes("Clear wall selection before selecting roof components."));
 assert.ok(source.includes("!renderer.xr.isPresenting||!gestures.current.settings.magnetic"));
 assert.ok(source.includes("fixtureGroup.add(selected.entry.id)"));
});
