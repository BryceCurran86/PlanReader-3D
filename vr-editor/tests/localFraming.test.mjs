import test from "node:test";
import assert from "node:assert/strict";
import {setRegion} from "../src/region.ts";
import {trussSpacingAuthority} from "../src/localFraming.ts";
import {nominalFrameLayout,NOMINAL_TIMBER} from "../src/constructionDetailLayout.ts";
import {newAssemblyStudy} from "../src/vrAssemblyStudy.ts";
const gap=()=>{const at=nominalFrameLayout(4.8,2.4,[]).filter(m=>m.role==="stud").map(m=>m.x0).sort((a,b)=>a-b);return at[2]-at[1];};
test("studs and trusses stand as far apart as they usually do in the country",()=>{
 try{
  assert.deepEqual(nominalFrameLayout(4.8,2.4,[]),nominalFrameLayout(4.8,2.4,[],NOMINAL_TIMBER));assert.equal(trussSpacingAuthority(),"illustrative_900mm_not_schedule");assert.equal(newAssemblyStudy().inputs.spacingMm,"450");
  for(const [code,stud,truss] of [["US",.4064,610],["CA",.4064,610],["GB",.6,600],["NZ",.6,900]]){setRegion(code);assert.ok(Math.abs(gap()-stud)<1e-6,code+" "+gap());assert.equal(trussSpacingAuthority(),`illustrative_${truss}mm_not_schedule`);assert.equal(newAssemblyStudy().inputs.spacingMm,String(Math.round(stud*1000)));}
 }finally{setRegion("AU");}
});
