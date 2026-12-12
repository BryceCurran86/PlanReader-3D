import test from "node:test";import assert from "node:assert/strict";
import * as THREE from "three";
import {bakeFloorContactLight,attachFloorContactLight} from "../src/floorContactLightmap.ts";
import {windowDaylightCandidates} from "../src/windowDaylight.ts";
const wall={proposalId:"w",scopeKey:"s",levelId:"l",start:[0,1],end:[4,1],heightM:2.7,assembly:{profile:"external-timber",thicknessMm:140,exteriorSide:"left"},openings:[{openingId:"d",openingKind:"door",doorMechanism:"stacker",offsetM:1,widthM:2,heightM:2.1,sillHeightM:0}]};
test("Baked floor contact shadows do not fill open doorways or bleed between levels",()=>{
 const b={minX:0,maxX:4,minZ:0,maxZ:2},map=bakeFloorContactLight([wall],"s","l",b,128),data=map.texture.image.data;
 const px=(x,z)=>data[(Math.floor(z/2*128)*128+Math.floor(x/4*128))*4];
 assert.ok(px(.5,1.14)<220);assert.equal(px(2,1.14),255);assert.equal(px(.5,1.8),255);
 const g=new THREE.PlaneGeometry(1,1).rotateX(-Math.PI/2),m=new THREE.MeshStandardMaterial();
 attachFloorContactLight(g,m,map);assert.equal(m.aoMap,map.texture);assert.equal(g.getAttribute("uv1").count,g.getAttribute("position").count);
 assert.ok(bakeFloorContactLight([wall],"wrong","l",b,32).texture.image.data.every(x=>x===255));map.texture.dispose();
});
test("Glazed exterior sliding door contributes bounded daylight, opaque internal door does not",()=>{
 const eye=new THREE.Vector3(2,1,1);
 assert.equal(windowDaylightCandidates([wall],"s","l",eye).length,1);
 assert.equal(windowDaylightCandidates([{...wall,assembly:{profile:"internal-timber",thicknessMm:70,exteriorSide:"left"}}],"s","l",eye).length,0);
});