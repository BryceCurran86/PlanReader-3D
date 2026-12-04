import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {sceneCoverage,reviewDimensions,captureAlternative,restoreAlternative,pricedAlternativeGeometry} from "../src/vrDesignReview.ts";
import {EMPTY_BUILD} from "../src/buildPlacement.ts";
import {scopeKey} from "../src/reviewDraft.ts";
const scene=JSON.parse(readFileSync(new URL("../public/synthetic-review-scene.json",import.meta.url),"utf8"));
const level=scene.objects[0].levelId;
const wall={proposalId:"wall-one",scopeKey:scopeKey(scene),levelId:level,start:[0,0],end:[4,0],heightM:2.7,openings:[]};
const build={...EMPTY_BUILD,walls:[wall]};
test("import coverage reports real fixture faces and guides, not fabricated material evidence",()=>{
 const result=sceneCoverage(scene);
 assert.equal(result.wallRecords,6);assert.equal(result.wallFaces,5);
 assert.equal(result.guideLines,1);assert.equal(result.verifiedWalls,0);
 assert.equal(result.wallAssemblies,"not supplied");
});
test("review dimensions contain local measurements but no unverified source dimensions",()=>{
 const dims=reviewDimensions(scene,build,level,new Set(scene.objects.map(o=>o.objectId)));
 assert.equal(dims.length,1);
 assert.match(dims[0].label,/4000 × 2700 × 116 mm · DRAFT/);
});
test("named alternatives round-trip the exact source and are isolated from later edits",()=>{
 const alt=captureAlternative(scene,build,null,"Version A","a");
 const edited={...wall,heightM:3};
 assert.equal(restoreAlternative(scene,alt).build.walls[0].heightM,2.7);
 assert.equal(edited.heightM,3);
 assert.throws(()=>restoreAlternative({...scene,scope:{...scene.scope,snapshotId:"another"}},alt));
 assert.throws(()=>captureAlternative(scene,build,null,"","x"));
});

test("alternatives restore or clear slabs, fencing and shell settings with the local design",()=>{
 const slab={id:"alfresco-slab",kind:"alfresco",levelId:level,x:1,z:2,widthM:4,depthM:3,topM:.01,thicknessMm:125,finish:"exposed"};
 const site={bounds:{minX:-2,maxX:10,minZ:-2,maxZ:9},fence:{style:"colorbond",heightM:1.8,color:"#626c68"}};
 const shell={roof:"gable",pitchDeg:25,slabMm:150,ridgeDeg:90,slabEnabled:false};
 const empty=captureAlternative(scene,build,null,"Baseline","base");
 const captured=captureAlternative(scene,build,null,"Extended","extended",{site,slabs:[slab],shell});
 slab.widthM=5;site.fence.heightM=2;shell.pitchDeg=35;
 const restored=restoreAlternative(scene,captured);
 assert.equal(captured.slabs,1);
 assert.deepEqual(restored.slabs,[{...slab,widthM:4}]);
 assert.deepEqual(restored.site,{...site,fence:{...site.fence,heightM:1.8}});
 assert.deepEqual(restored.shell,{...shell,pitchDeg:25});
 assert.deepEqual(restoreAlternative(scene,empty).slabs,[]);
 assert.equal(restoreAlternative(scene,empty).site,undefined);
 assert.equal(restoreAlternative(scene,empty).shell,undefined);
 assert.throws(()=>captureAlternative(scene,build,null,"Invalid","invalid",{slabs:[{...slab,levelId:"unrecognised-level"}]}),/Invalid independent slab geometry/);
});

import {pricedDesignGeometry} from "../src/vrAssemblyStudy.ts";
test("alternative costing uses captured slab size and level rather than the live design",()=>{
 const slab={id:"budget-slab",kind:"alfresco",levelId:level,x:1,z:2,widthM:4,depthM:3,topM:.01,thicknessMm:125};
 const alt=captureAlternative(scene,build,null,"Budget","budget",{slabs:[slab]});
 const saved=restoreAlternative(scene,alt);
 const captured=pricedDesignGeometry(saved.build,scopeKey(scene),level,"all",saved.slabs,saved.shell);
 const current=pricedDesignGeometry(build,scopeKey(scene),level,"all",[{...slab,widthM:8}]);
 assert.equal(captured.independentSlabM3,1.5);
 assert.equal(current.independentSlabM3,3);
 assert.equal(pricedDesignGeometry(saved.build,scopeKey(scene),level,"different",saved.slabs).independentSlabM3,0);
 assert.equal(pricedDesignGeometry(saved.build,"other",level,"all",saved.slabs).shellMetrics,undefined);
});

test("alternatives preserve explicit service links and never price missing endpoints as zero-length work",()=>{
 const links=[{id:"circuit",kind:"electrical",from:"board",to:"outlet",waypoints:[[1,2,3]],spec:{circuitId:"C1",cableMm2:2.5}}];
 const captured=captureAlternative(scene,build,null,"Services","services",{services:links});
 links[0].waypoints[0][0]=8;
 assert.equal(restoreAlternative(scene,captured).services[0].waypoints[0][0],1);
 assert.equal(restoreAlternative(scene,captured).services[0].spec.cableMm2,2.5);
 assert.deepEqual(pricedAlternativeGeometry(scene,captured,level,"all").serviceLengths,{electrical:null,water:null,drainage:null});
 const baseline=captureAlternative(scene,build,null,"Empty","empty");
 assert.deepEqual(restoreAlternative(scene,baseline).services,[]);
 assert.equal(pricedAlternativeGeometry(scene,baseline,level,"all").serviceLengths,undefined);
 assert.throws(()=>captureAlternative(scene,build,null,"Bad","bad",{services:[{...links[0],to:"board"}]}));
});
test("polygon ceiling review shows actual area, not bounding rectangle",()=>{
 const ceiling={proposalId:"c",scopeKey:scopeKey(scene),levelId:level,start:[0,0],end:[4,3],heightM:2.4,polygon:[[0,0],[4,0],[4,1],[2,1],[2,3],[0,3]]};
 const dims=reviewDimensions(scene,{...build,ceilings:[ceiling]},level,new Set());
 assert.match(dims.find(d=>d.key==="ceiling:c").label,/^8\.00 m²/);
});
