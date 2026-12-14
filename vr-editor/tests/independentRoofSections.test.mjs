import test from "node:test";
import assert from "node:assert/strict";
import {DEFAULT_ROOF_OPTIONS,upsertRoofSection,removeRoofSection,sectionGeometry,sectionArea,sectionSeams,addGableDraft,connectSectionGable,sectionGable} from "../src/roofPresentation.ts";
const s={id:"roof@north~0",levelId:"ground",kind:"gable",ridge:"x",x:0,z:0,y:2.7,width:4,depth:4,pitch:30};
test("separate roof sections permit resolved overlap and share exact matching edges",()=>{
 const a=upsertRoofSection(DEFAULT_ROOF_OPTIONS,s);
 const b=upsertRoofSection(a,{...s,id:"roof@north~1",x:4});
 assert.equal(b.sections.length,2);assert.equal(sectionSeams(b.sections).length,2);
 assert.equal(upsertRoofSection(b,{...s,id:"roof@north~2",x:2}).sections.length,3);
 assert.equal(sectionGeometry(s).length,12);assert.ok(Math.abs(sectionArea(s)-16/Math.cos(Math.PI/6))<1e-9);
});
test("linked gable follows geometry, but roof deletion detaches without deleting",()=>{
 let a=upsertRoofSection(DEFAULT_ROOF_OPTIONS,s);
 a=addGableDraft(a,{id:"gable@west",vertices:sectionGable(s,"start")});
 a=connectSectionGable(a,"gable@west",s.id,"start");
 const moved={...s,x:2,pitch:40};const b=upsertRoofSection(a,moved);
 assert.deepEqual(b.gables[0].vertices,sectionGable(moved,"start"));
 const c=removeRoofSection(b,s.id);assert.equal(c.gables.length,1);assert.equal(c.gables[0].connection,undefined);assert.deepEqual(c.gables[0].vertices,b.gables[0].vertices);
});
