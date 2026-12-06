import test from "node:test";
import assert from "node:assert/strict";
import {hardwareMaterial} from "../src/hardwareMaterial.ts";
import {displayWallDraft} from "../src/buildScene.ts";
import {starterBuild,starterManifest} from "../src/starterHouse.ts";
test("hardware finishes distinguish polished, brushed and coated surfaces",()=>{
 const chrome=hardwareMaterial(),brass=hardwareMaterial("brushed-brass"),nickel=hardwareMaterial("brushed-nickel"),black=hardwareMaterial("matte-black");
 assert.equal(chrome.metalness,1);assert.ok(chrome.roughness<brass.roughness);assert.ok(nickel.anisotropy>0);assert.equal(black.metalness,0);
 for(const m of [chrome,brass,nickel,black]){assert.equal(m.transmission,0);m.dispose();}
});
test("door hardware in production wall preview uses selected optical finish",()=>{
 const wall=starterBuild(starterManifest()).walls.find(w=>w.openings.some(o=>o.openingKind==="door"));
 const root=displayWallDraft({...wall,openings:wall.openings.map(o=>({...o,doorHardware:"brushed-nickel"}))});
 let n=0;root.traverse(o=>{if(o.userData.openingComponent?.part==="hardware"){assert.ok(o.material.anisotropy>0);n++;}});assert.ok(n>0);
});
