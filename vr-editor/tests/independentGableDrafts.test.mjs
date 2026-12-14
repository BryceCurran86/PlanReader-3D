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
