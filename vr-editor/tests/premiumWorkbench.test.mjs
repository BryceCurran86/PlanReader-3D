import test from "node:test";
import assert from "node:assert/strict";
import {Ray,Vector3} from "three";
import {activeObjectTags,beginObjectDrag,objectDelta,objectPreview,objectGripModes} from "../src/objectEditHandles.ts";
import {placeCeilingFeature,editCeilingFeatureFinish,ceilingFinishAreas,ceilingSurfaceArea} from "../src/ceilingFeatures.ts";
import {localBuildingShell,skylightLayoutFits} from "../src/connectedDraftShell.ts";
import {DEFAULT_ROOF_OPTIONS} from "../src/roofPresentation.ts";
import {pricedDesignGeometry,comparableCostCoverage} from "../src/vrAssemblyStudy.ts";
import {draftAssembly,draftAssemblyCost,STUDY_PROFILE} from "../src/vrDraftAssembly.ts";
import {buildMenuLayout,EMPTY_ITEM_BROWSER} from "../src/catalogueMenu.ts";
import {EMPTY_BUILD} from "../src/buildPlacement.ts";
const slab={kind:"slab",slab:{id:"s",kind:"garage",levelId:"ground",x:0,z:0,widthM:3,depthM:3,topM:.01,thicknessMm:100}};
const above=(p)=>new Ray(p.clone().add(new Vector3(0,5,0)),new Vector3(0,-1,0));
test("slab thickness can be controlled from overhead with only the chosen grip",()=>{
 const tags=activeObjectTags(slab,true,"vertical");assert.equal(tags.length,1);
 const tag=tags[0],ray=above(tag.point),g=beginObjectDrag(slab,ray,undefined,true,"vertical");
 assert.equal(g.tag.axis,"THICKNESS");
 const delta=objectDelta(g,above(tag.point.clone().addScaledVector(tag.overheadAxis,.05)),undefined,1,0);
 const next=objectPreview(g,delta);assert.ok(next.valid);assert.equal(next.target.slab.thicknessMm,150);
 assert.equal(activeObjectTags(slab,true,"move").length,1);
 assert.equal(activeObjectTags(slab,true,"resize").length,4);
 assert.ok(!objectGripModes(slab).includes("rotate"));
});
const ceiling={proposalId:"c",scopeKey:"s",levelId:"ground",start:[0,0],end:[8,6],heightM:2.7};
const points=[[0,0],[8,0],[8,6],[0,6]];
const walls=points.map((start,i)=>({proposalId:"w"+i,scopeKey:"s",levelId:"ground",start,end:points[(i+1)%4],heightM:2.7,assembly:{profile:"external-timber",thicknessMm:140,exteriorSide:"left"},openings:[]}));
const settings={roof:"gable",pitchDeg:25,slabMm:100,ridgeDeg:0};
test("feature placement, independent LED and timber finish never change the other features",()=>{
 const first=placeCeilingFeature(ceiling,"one",-.25),second=placeCeilingFeature(first,"two",.25);
 assert.ok(first&&second);assert.equal(second.features.length,2);
 const lit=editCeilingFeatureFinish(second,"one",{led:true}),finished=editCeilingFeatureFinish(lit,"one",{finish:"timber"});
 assert.equal(finished.features[0].led,true);assert.equal(finished.features[1],second.features[1]);
 const areas=ceilingFinishAreas(finished);assert.ok(areas.timber>0);
 assert.ok(Math.abs(areas.timber+areas.painted-ceilingSurfaceArea(finished))<1e-6);
 const lines=draftAssembly({walls:[],ceilings:[finished]},STUDY_PROFILE);
 assert.ok(lines.find(r=>r.id==="ceiling-timber-appearance").quantity>0);
 assert.ok(lines.find(r=>r.id==="ceiling-feature-led").quantity>0);
});
test("actual roof and ceiling preview geometry supplies independent live quantities",()=>{
 const g=pricedDesignGeometry({walls,ceilings:[ceiling]},"s","ground","ground",[],settings);
 assert.ok(g.shellMetrics.ceilingFrameM>0);assert.ok(g.shellMetrics.structure.trusses>0);
 const rows=draftAssembly(g,STUDY_PROFILE,g.shellMetrics);
 for(const id of ["preview-standard-trusses","preview-tie-rod","preview-tie-plates","preview-roof-battens","ceiling-feature-framing"])assert.ok(rows.find(r=>r.id===id)?.quantity>0,id);
});
test("installed skylights must remain positively hosted after geometry edits",()=>{
 const next={...settings,roofOptions:{...DEFAULT_ROOF_OPTIONS,skylights:[{id:"sky",xM:2,zM:1.5,widthM:1,depthM:1}]}};
 assert.ok(skylightLayoutFits(walls,[ceiling],next,"ground","s"));
 assert.equal(skylightLayoutFits(walls,[{...ceiling,start:[5,4]}],next,"ground","s"),false);
 assert.equal(skylightLayoutFits(walls,[ceiling],{...next,roof:"off"},"ground","s"),false);
 assert.ok(skylightLayoutFits(walls,[ceiling],settings,"ground","s"));
});
test("partial cost comparison refuses a new unpriced component",()=>{
 const line={id:"x",trade:"test",label:"x",unit:"each",quantity:1,purchase:1};
 const a=draftAssemblyCost([line],{x:{material:"10",labour:"5"}},0,0);
 const b=draftAssemblyCost([line,{...line,id:"y"}],{x:{material:"10",labour:"5"}},0,0);
 assert.equal(comparableCostCoverage(a,b),false);
 assert.ok(comparableCostCoverage(a,a));
});
test("selected object workbench contains only relevant operations",()=>{
 const q={selectedWall:null,gridM:.05,axis:"auto",nudgeM:.05,pinned:false,help:false,deleteArmed:false,simpleHome:true,objectGripModes:objectGripModes(slab),objectTitle:"SLAB WORKBENCH"};
 const menu=buildMenuLayout(EMPTY_BUILD,"ground",EMPTY_ITEM_BROWSER,undefined,false,0,"","finished",false,{available:false,enabled:false,changed:false},{mode:"inspect",canUndo:false,canRedo:false},q);
 assert.ok(menu.buttons.some(b=>b.action.area==="object-grip"&&b.action.mode==="vertical"));
 assert.ok(!menu.buttons.some(b=>b.action.area==="object-grip"&&b.action.mode==="rotate"));
});
