import test from "node:test";
import assert from "node:assert/strict";
import {isPairSavedAsOneLeaf,localDoorMotion,nextDoorMechanism,stackerPanels} from "../src/localDoorMotion.ts";
import {openingAccessories} from "../src/openingAccessoryGeometry.ts";
import {localNavigationWalls,doorKey} from "../src/walkthroughDoors.ts";

const wall={proposalId:"w",levelId:"l",start:[0,0],end:[2.2,0],heightM:2.55,openings:[]};
const robe={openingId:"robe",openingKind:"door",offsetM:.2,widthM:1.8,heightM:2.04,sillHeightM:0,doorMechanism:"two-panel"};

test("a robe door is two leaves that slide past each other inside its opening",()=>{
  const panels=stackerPanels({...wall,openings:[robe]},robe);
  assert.equal(panels.length,2);
  assert.ok(panels.every(p=>Math.abs(p.widthM-.9)<1e-9));
  assert.ok(Math.abs(panels[0].translation[0]-.9)<1e-9);          // one slides in front of the other
  assert.equal(Math.hypot(...panels[1].translation),0);
  assert.notEqual(panels[0].track,panels[1].track);
  assert.equal(openingAccessories({...wall,openings:[robe]},robe).filter(a=>a.kind==="track").length,4);
});

test("half the opening can be walked through when it is open",()=>{
  const w={...wall,openings:[robe]};
  const walls=localNavigationWalls(w,new Set([doorKey("w","robe")]));
  assert.ok(walls.some(s=>Math.abs(s.start[0]-1.1)<1e-9&&Math.abs(s.end[0]-2)<1e-9));
});

test("an opening too narrow for a pair is not one, and the type comes up when stepping through them",()=>{
  assert.equal(localDoorMotion(wall,{...robe,widthM:1},.05),null);
  assert.equal(nextDoorMechanism("sliding"),"two-panel");
});

test("a wide slider saved as one leaf with nowhere to slide is a pair; one with a clear wall is left alone",()=>{
  assert.equal(isPairSavedAsOneLeaf({...robe,doorMechanism:"sliding",doorMotionUnverified:true}),true);
  assert.equal(isPairSavedAsOneLeaf({...robe,doorMechanism:"sliding"}),false);
  assert.equal(isPairSavedAsOneLeaf({...robe,doorMechanism:"sliding",doorMotionUnverified:true,widthM:.82}),false);
  assert.equal(isPairSavedAsOneLeaf({...robe,doorMechanism:"cavity",doorMotionUnverified:true}),false);
});
