import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {draftGesturePreview} from "../src/buildScene.ts";
import {EMPTY_BUILD,STARTING_SIZES,updateBuild} from "../src/buildPlacement.ts";
import {connectedWallEdit} from "../src/connectedWallEdit.ts";
import {junctionOffsets} from "../src/wallJunctionSubdivision.ts";
const host={proposalId:"host",scopeKey:"scope",levelId:"ground",start:[0,0],end:[8,0],heightM:2.4,openings:[]};
const branch={...host,proposalId:"branch",start:[3,3],end:[3,1]};
const ray=(x,z)=>new THREE.Ray(new THREE.Vector3(x,8,z),new THREE.Vector3(0,-1,0));
test("stretch attaches a branch to the interior of a wall and admits subdivision",()=>{
 const state={...EMPTY_BUILD,walls:[host,branch]};
 const gesture={kind:"wall",mode:"stretch",levelId:"ground",previous:branch,from:[3,1],anchor:[3,3],stretchStart:false};
 const preview=draftGesturePreview(gesture,STARTING_SIZES,ray(3,.15),state,undefined,{magnetic:true,magneticDistanceM:.22},true);
 assert.ok(preview?.action);
 assert.deepEqual(preview.action.wall.end,[3,0]);
 const edited=updateBuild(state,preview.action,"scope","ground",STARTING_SIZES);
 assert.notEqual(edited,state);
 assert.deepEqual(junctionOffsets(edited.walls[0],edited.walls),[3]);
 const independent=draftGesturePreview(gesture,STARTING_SIZES,ray(3,.15),state,undefined,{magnetic:false},true);
 assert.ok(independent?.action);
 assert.notEqual(independent.action.wall.end[1],0);
});
test("new T rejects opening conflicts, crossing and overlap",()=>{
 const doorHost={...host,openings:[{openingId:"door",openingKind:"door",offsetM:2.5,widthM:1,heightM:2.1,sillHeightM:0}]};
 const attached={...branch,end:[3,0]};
 assert.ok(connectedWallEdit([host,branch],branch,attached,true));
 assert.equal(connectedWallEdit([host,branch],branch,attached,false),null);
 assert.equal(connectedWallEdit([doorHost,branch],branch,attached,true),null);
 assert.equal(connectedWallEdit([host,branch],branch,{...branch,end:[3,-1]},true),null);
 assert.equal(connectedWallEdit([host,branch],branch,{...branch,start:[2,0],end:[4,0]},true),null);
});

test("connected existing corner can stretch away from its old magnetic anchor",()=>{
 const corner={...host,proposalId:"corner",start:[8,0],end:[8,4]};
 const state={...EMPTY_BUILD,walls:[host,corner]};
 const gesture={kind:"wall",mode:"stretch",levelId:"ground",previous:host,from:[8,0],anchor:[0,0],stretchStart:false};
 const preview=draftGesturePreview(gesture,STARTING_SIZES,ray(8.15,0),state,undefined,{magnetic:true,magneticDistanceM:.22},true);
 assert.ok(preview?.action);
 assert.deepEqual(preview.action.wall.end,[8.15,0]);
 const next=updateBuild(state,preview.action,"scope","ground",STARTING_SIZES);
 assert.notEqual(next,state);
 assert.deepEqual(next.walls[1].start,[8.15,0]);
});
