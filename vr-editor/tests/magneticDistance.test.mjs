import test from "node:test";
import assert from "node:assert/strict";
import {Ray,Vector3} from "three";
import {chooseWallAim,nextMagnetDistance,magnetRadius,magnetReleaseRadius,MAGNET_ACQUIRE,MAGNET_RELEASE} from "../src/wallMagnet.ts";
import {snapDraftWallPoint} from "../src/buildPlacement.ts";
const wall={key:"draft:a",id:"a",kind:"draft",start:[0,0],end:[4,0],heightM:2.4,halfThickness:.05};
const ray=new Ray(new Vector3(2,4,.18),new Vector3(0,-1,0));
test("magnetic attraction presets change acquisition but exact selection remains available",()=>{
 assert.equal(chooseWallAim(ray,[wall],null,true,.05),null);
 assert.equal(chooseWallAim(ray,[wall],null,true,.22)?.target.id,"a");
 assert.equal(chooseWallAim(ray,[wall],null,false,.35),null);
 const direct=new Ray(new Vector3(2,4,0),new Vector3(0,-1,0));
 assert.equal(chooseWallAim(direct,[wall],null,false,.05)?.exact,true);
});
test("release hysteresis scales with acquisition and defaults are retained",()=>{
 assert.equal(magnetRadius(undefined),MAGNET_ACQUIRE);
 assert.ok(Math.abs(magnetReleaseRadius(undefined)-MAGNET_RELEASE)<1e-9);
 assert.equal(magnetRadius(NaN),MAGNET_ACQUIRE);
 assert.equal(magnetRadius(100),.35);
 assert.equal(magnetRadius(-1),.025);
 assert.equal(nextMagnetDistance(.22),.35);
 assert.equal(nextMagnetDistance(.35),.05);
 assert.ok(magnetReleaseRadius(.10)>.10);
});
test("local wall endpoint attraction scales independently from the grid",()=>{
 const state={walls:[{levelId:"ground",proposalId:"a",start:[0,0],end:[4,0]}]};
 const raw=[.12,.10];
 assert.equal(snapDraftWallPoint(state,"ground",raw,null,{magnetic:true,magneticDistanceM:.05}).kind,"grid");
 assert.equal(snapDraftWallPoint(state,"ground",raw,null,{magnetic:true,magneticDistanceM:.22}).kind,"corner");
 assert.equal(snapDraftWallPoint(state,"ground",raw,null,{magnetic:false,magneticDistanceM:.35}).kind,"grid");
 assert.equal(snapDraftWallPoint(state,"upper",raw,null,{magnetic:true,magneticDistanceM:.35}).kind,"grid");
});
