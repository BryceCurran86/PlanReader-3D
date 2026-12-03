import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {readFileSync} from "node:fs";
import {createDraftEditHandles} from "../src/draftEditHandles.ts";
import {createObjectEditHandles} from "../src/objectEditHandles.ts";

test("draft wall grips render diamonds and an amber rotation ring",()=>{
 const view=createDraftEditHandles(true);
 view.update({kind:"wall",object:{start:[0,0],end:[3,0],heightM:2.4}});
 const visible=view.group.children.filter(o=>o.isMesh&&o.visible);
 assert.equal(visible.length,5);
 assert.equal(visible.filter(o=>o.geometry.type==="OctahedronGeometry").length,4);
 const ring=visible.find(o=>o.geometry.type==="TorusGeometry");
 assert.ok(ring);
 assert.equal(ring.material.color.getHex(),0xe58b29);
 view.update(null);
 assert.equal(view.group.visible,false);
 view.dispose();
});
test("object grips are meshes, never floating button sprites",()=>{
 const scene=new THREE.Scene(),view=createObjectEditHandles(scene);
 view.update({kind:"slab",slab:{x:0,z:0,widthM:3,depthM:2,topM:0,thicknessMm:100}});
 const group=scene.getObjectByName("ObjectEditHandles");
 assert.equal(group.children.filter(o=>o.visible).length,4);
 assert.ok(group.children.filter(o=>o.visible).every(o=>o.isMesh&&o.geometry.type==="OctahedronGeometry"));
 view.update(null);
 assert.ok(group.children.every(o=>!o.visible));
 view.dispose();
 assert.equal(scene.getObjectByName("ObjectEditHandles"),undefined);
});
test("overhead automatic toolbox routes stay disabled in the live scene",()=>{
 const scene=readFileSync(new URL("../src/Scene.tsx",import.meta.url),"utf8");
 assert.match(scene,/function openSelectedContext\(context:FinishContext\)\{[\s\S]*?if\(topEditing\(\)\)return;/);
 assert.match(scene,/const hoverAllowed=!topEditing\(\)&&rightPointer>=0/);
 assert.match(scene,/if\(topEditing\(\)&&automaticContext\)closeTools\(\)/);
 assert.match(scene,/function chooseObject\(o:ObjectTarget\)[^\n]*if\(renderer.xr.isPresenting&&!topEditing\(\)\)/);
});
