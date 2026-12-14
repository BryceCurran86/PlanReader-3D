import test from "node:test";
import assert from "node:assert/strict";
import {DEFAULT_ROOF_OPTIONS,addGableDraft,removeGableDraft,transformGableDraft,gableArea,validRoofOptions} from "../src/roofPresentation.ts";
const g={id:"gable@north",vertices:[[0,2.7,0],[4,2.7,0],[2,4.7,0]]};
test("gable installation is explicit and independent of roofing options",()=>{
 const a=addGableDraft(DEFAULT_ROOF_OPTIONS,g);
 assert.equal(a.gables.length,1);assert.ok(Math.abs(gableArea(a.gables[0])-4)<1e-9);
 assert.equal(DEFAULT_ROOF_OPTIONS.gables,undefined);
 assert.equal(addGableDraft(a,g),a);
 const b=transformGableDraft(a,g.id,1,2,3,2,2);
 assert.ok(Math.abs(gableArea(b.gables[0])-16)<1e-9);
 assert.equal(gableArea(a.gables[0]),gableArea(g));
 assert.equal(removeGableDraft(b,g.id).gables.length,0);
 assert.equal(b.overhangM,a.overhangM);
 assert.equal(validRoofOptions({...a,gables:[{...g,vertices:[[0,0,0],[0,0,0],[0,0,0]]}]}),false);
});

import {gableFinishQuantities,setRoofComponentMaterial} from "../src/roofPresentation.ts";
import {draftAssembly,STUDY_PROFILE} from "../src/vrDraftAssembly.ts";
test("gable cladding is measured and priced separately from roof covering",()=>{
 const o=setRoofComponentMaterial(addGableDraft(DEFAULT_ROOF_OPTIONS,g),g.id,"timber",0x112233);
 const q=gableFinishQuantities(o.gables,o);
 assert.deepEqual(q,{timber:4});
 const rows=draftAssembly({walls:[],ceilings:[]},STUDY_PROFILE,{floorM2:0,roofM2:20,slabM3:0,ceilingM2:0,gableFinishes:q});
 assert.equal(rows.find(r=>r.id==="roof").quantity,20);
 assert.equal(rows.find(r=>r.id==="gable-wall-timber").quantity,4);
});
