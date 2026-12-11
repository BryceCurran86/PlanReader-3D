import test from "node:test";import assert from "node:assert/strict";
import {nominalDoorSlab,glazedSliderSash} from "../src/openingFinishVisual.ts";
import {displayWallDraft} from "../src/buildScene.ts";
const wall={proposalId:"w",scopeKey:"s",levelId:"l",start:[0,0],end:[5,0],heightM:2.7,assembly:{profile:"external-timber",thicknessMm:140,exteriorSide:"left"}};
const o={openingId:"d",openingKind:"door",offsetM:1,widthM:2.4,heightM:2.1,sillHeightM:0,doorMechanism:"stacker"};
test("Exterior slider has transparent dielectric panes and moving aluminium sashes",()=>{
 const g=displayWallDraft({...wall,openings:[o]});const leaves=g.children.filter(m=>m.userData.catalogueDoorLeaf==="d");
 assert.equal(leaves.length,3);for(const m of leaves){assert.equal(m.material.userData.architecturalGlazing,"clear");assert.equal(m.material.transparent,true);assert.equal(m.castShadow,false);assert.ok(m.children.some(c=>c.name==="Glazed slider aluminium sash"));}
});
test("Internal robe slider has neutral painted finish rather than brown or invented glass",()=>{
 const w={...wall,assembly:{profile:"internal-timber",thicknessMm:70,exteriorSide:"left"}};
 const m=nominalDoorSlab(w,o);assert.equal(m.material.color.getHex(),0xf0efeb);assert.equal(m.material.transparent,false);assert.equal(glazedSliderSash(w,o),null);
});
