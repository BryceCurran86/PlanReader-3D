import test from "node:test";
import assert from "node:assert/strict";
import {validatedWallFinishRegions,displayWallFinishRegion} from "../src/sourceWallFinishRegions.ts";

const row={objectId:"wall",canonicalObjectId:"canonical-wall",objectRevision:"r1",
 objectType:"wall",renderState:"verified",geometry:{kind:"wallFace",start:[0,0],end:[4,0],heightM:2.4},
 source:{originalGeometryRef:"original"}};
const scope={sourceSha256:"a".repeat(64),snapshotId:"snap"};
const region={regionId:"tile",objectId:"wall",canonicalObjectId:"canonical-wall",objectRevision:"r1",
 originalGeometryRef:"original",physicalFaceId:"face",wallLocalFrameId:"frame",...scope,
 finishCode:"WT1",semanticFinish:"tile",areaM2:4,
 localTriangles:[[0,0],[4,0],[4,1],[0,0],[4,1],[0,1]],
 originAtStart:true,faceSide:1,placementEvidenceIds:["placement"],renderState:"review",commercialAuthority:false};
test("source finish renderer maps independent region to the registered face",()=>{
 assert.deepEqual(validatedWallFinishRegions([row],scope,[region]),[region]);
 const mesh=displayWallFinishRegion(region,row);
 const p=mesh.geometry.getAttribute("position");
 assert.equal(p.count,6);assert.ok(p.getZ(0)>0);
 assert.ok(mesh.geometry.getAttribute("normal").getZ(0)>.99);
 const reverse=displayWallFinishRegion({...region,originAtStart:false,faceSide:-1},row);
 assert.equal(reverse.geometry.getAttribute("position").getX(0),4);
 assert.ok(reverse.geometry.getAttribute("normal").getZ(0)<-.99);
 mesh.geometry.dispose();mesh.material.dispose();reverse.geometry.dispose();reverse.material.dispose();
});
test("stale, out-of-bounds, commercial or duplicate regions refuse",()=>{
 for(const bad of [{...region,snapshotId:"stale"},{...region,areaM2:5},
   {...region,commercialAuthority:true},{...region,placementEvidenceIds:[]}])
   assert.throws(()=>validatedWallFinishRegions([row],scope,[bad]));
 assert.throws(()=>validatedWallFinishRegions([row],scope,[region,region]));
});
