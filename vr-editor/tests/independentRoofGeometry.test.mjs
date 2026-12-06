import test from "node:test";
import assert from "node:assert/strict";
import {DEFAULT_ROOF_OPTIONS,adjustRoofDimension,adjustRoofFacePitch,roofFacePitch,roofComponentMaterial,setRoofComponentMaterial,roofPresentationParts,roofFaceComponents,validRoofOptions,verandahParts} from "../src/roofPresentation.ts";
const roof=[[0,2.7,0],[8,2.7,0],[8,2.7,6],[0,2.7,0],[8,2.7,6],[0,2.7,6]];
const shell={surfaces:[{kind:"roof",vertices:roof}],floorM2:48,roofM2:48,slabM3:4.8,ceilingM2:48,heightM:2.62,levelId:"ground"};
const parts=o=>new Map(roofPresentationParts(shell,o).map(p=>[p.id,p.vertices]));
test("fascia dimensions affect only selected side",()=>{
 const a=parts(DEFAULT_ROOF_OPTIONS);
 const o=adjustRoofDimension(DEFAULT_ROOF_OPTIONS,"fascia@west","fasciaM",.05);
 const b=parts(o);
 assert.ok(a.has("fascia@west"));
 assert.notDeepEqual(b.get("fascia@west"),a.get("fascia@west"));
 assert.deepEqual(b.get("fascia@east"),a.get("fascia@east"));
 assert.deepEqual(b.get("gutter@west"),a.get("gutter@west"));
});
test("downpipe position changes its geometry without changing opposite side",()=>{
 const a=parts(DEFAULT_ROOF_OPTIONS);
 const o=adjustRoofDimension(DEFAULT_ROOF_OPTIONS,"downpipe@north","pipePosition",.15);
 const b=parts(o);
 assert.ok(a.has("downpipe@north"));
 assert.notDeepEqual(a.get("downpipe@north"),b.get("downpipe@north"));
 assert.deepEqual(a.get("downpipe@south"),b.get("downpipe@south"));
});
test("flat roof has no ridge, flashing is independently identified",()=>{
 const p=parts(DEFAULT_ROOF_OPTIONS);
 assert.ok(p.has("flashing@north"));
 assert.ok(![...p.keys()].some(k=>k.startsWith("ridge@")));
 assert.equal(roofFaceComponents(roof).length,1);
});
test("finish and pitch overrides remain isolated",()=>{
 const o=setRoofComponentMaterial(DEFAULT_ROOF_OPTIONS,"roof@west","tile",0xa34d36);
 assert.equal(roofComponentMaterial(o,"roof@west").material,"tile");
 assert.equal(roofComponentMaterial(o,"roof@east"),undefined);
 const p=adjustRoofFacePitch(o,"roof@west",22.5,10);
 assert.equal(roofFacePitch(p,"roof@west",22.5),32.5);
 assert.equal(roofFacePitch(p,"roof@east",22.5),22.5);
 assert.ok(validRoofOptions(p));
});
test("verandah is opt-in and posts meet beam without entering house",()=>{
 assert.deepEqual(verandahParts(shell,DEFAULT_ROOF_OPTIONS),[]);
 const options={...DEFAULT_ROOF_OPTIONS,verandah:{side:"south",depthM:2,postWidthM:.14,beamHeightM:.24,beamWidthM:.14}};
 const p=verandahParts(shell,options);
 const posts=p.find(x=>x.kind==="verandah-post"),beam=p.find(x=>x.kind==="verandah-beam");
 assert.ok(posts&&beam);
 assert.ok(posts.vertices.every(v=>v[2]>6));
 assert.ok(Math.abs(Math.max(...posts.vertices.map(v=>v[1]))-Math.min(...beam.vertices.map(v=>v[1])))<1e-9);
 assert.ok(!validRoofOptions({...options,verandah:{...options.verandah,depthM:-1}}));
});

test("downpipe continuous rings stay outside thick exterior walls and meet the gutter",()=>{
 const bearingWalls=[{start:[0,0],end:[8,0],assembly:{thicknessMm:200}}];
 const model={...shell,bearingWalls};
 const vertices=roofPresentationParts(model).find(p=>p.id==="downpipe@north").vertices;
 assert.equal(vertices.length,288);
 assert.ok(vertices.flat().every(Number.isFinite));
 const bottom=vertices.filter(v=>Math.abs(v[1]-.15)<1e-8);
 assert.ok(bottom.length>=16);
 assert.ok(bottom.every(v=>v[2]<=-.1-.014));
 assert.ok(Math.abs(Math.min(...bottom.map(v=>v[0]))-(4-.045))<1e-8);
 // Each internal ring must share coordinates between adjacent tube sections.
 const key=v=>v.map(n=>n.toFixed(8)).join(",");
 const first=new Set(vertices.slice(0,96).map(key)),second=new Set(vertices.slice(96,192).map(key));
 assert.equal([...first].filter(v=>second.has(v)).length,16);
 const flipped={...model,surfaces:[{kind:"roof",vertices:roof.slice().reverse()}]};
 assert.deepEqual(roofPresentationParts(flipped).find(p=>p.id==="downpipe@north").vertices,vertices);
});
