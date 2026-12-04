import * as THREE from "three";
import {objectTags,beginObjectDrag,objectPreview} from "../src/objectEditHandles.ts";
import {featureCeilingMembers} from "../src/constructionFrameVisual.ts";
import test from "node:test";
import assert from "node:assert/strict";
import {ceilingFeatureVertices,ceilingFeatureReturnArea,validCeilingFeatures,ceilingSurfaceArea,featureLedLength} from "../src/ceilingFeatures.ts";
import {displayCeilingDraft} from "../src/buildScene.ts";
import {EMPTY_BUILD,STARTING_SIZES,updateBuild} from "../src/buildPlacement.ts";
import {draftAssembly,STUDY_PROFILE} from "../src/vrDraftAssembly.ts";
const c={proposalId:"ceiling",scopeKey:"local",levelId:"ground",start:[0,0],end:[4,4],heightM:2.7};
const f={id:"step",u0:.25,v0:.25,u1:.75,v1:.75,offsetM:.3};
const apply=(state,action)=>updateBuild(state,action,"local","ground",STARTING_SIZES);
const area=(vertices)=>{
 let result=0;for(let i=0;i<vertices.length;i+=3){
  const [a,b,c]=vertices.slice(i,i+3),u=b.map((v,j)=>v-a[j]),v=c.map((v,j)=>v-a[j]);
  result+=Math.hypot(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])/2;
 }return result;
};
test("raised ceiling replaces base area and adds only vertical returns",()=>{
 const stepped={...c,features:[f]},vertices=ceilingFeatureVertices(stepped);
 assert.ok(validCeilingFeatures(stepped));assert.ok(Math.abs(area(vertices)-18.4)<1e-6);
 assert.ok(Math.abs(ceilingFeatureReturnArea(stepped)-2.4)<1e-6);
 assert.ok(vertices.some(v=>Math.abs(v[1]-3)<1e-6));
 const mesh=displayCeilingDraft(stepped);assert.equal(mesh.geometry.getAttribute("position").count,vertices.length);mesh.geometry.dispose();mesh.material.dispose();
});
test("wall-edge dropped bulkhead excludes the wall contact return",()=>{
 const stepped={...c,features:[{...f,u0:0,u1:1,v0:0,v1:.25,offsetM:-.3}]};
 assert.ok(validCeilingFeatures(stepped));assert.ok(Math.abs(ceilingFeatureReturnArea(stepped)-1.2)<1e-6);
 assert.ok(Math.abs(area(ceilingFeatureVertices(stepped))-17.2)<1e-6);
});
test("concave feature hole must stay inside the ceiling and avoid overlap",()=>{
 const polygon=[[0,0],[4,0],[4,1],[2,1],[2,4],[0,4]];
 const base={...c,polygon};
 assert.equal(validCeilingFeatures({...base,features:[f]}),false);
 const accepted={...base,features:[{...f,u0:.1,u1:.4,v0:.3,v1:.8}]};
 assert.ok(validCeilingFeatures(accepted));
 assert.ok(Math.abs(area(ceilingFeatureVertices(accepted))-(10+ceilingFeatureReturnArea(accepted)))<1e-6);
 assert.equal(validCeilingFeatures({...c,features:[f,{...f,id:"other"}]}),false);
});
test("feature edit is undoable and changes lining/paint, not floor area",()=>{
 const before={...EMPTY_BUILD,ceilings:[c]},after=apply(before,{kind:"adjust-ceiling",previous:c,ceiling:{...c,features:[f]}});
 assert.notEqual(after,before);assert.equal(apply(after,{kind:"undo"}).ceilings,before.ceilings);
 const rows=s=>draftAssembly(s,{...STUDY_PROFILE,floorM2:16});
 const get=(r,id)=>r.find(v=>v.id===id).quantity;
 assert.equal(get(rows(after),"floor"),get(rows(before),"floor"));
 assert.ok(get(rows(after),"ceiling")>get(rows(before),"ceiling"));
 assert.ok(get(rows(after),"paint")>get(rows(before),"paint"));
});

test("raked and vaulted ceiling areas follow actual slope and preserve floor projection",()=>{
 const raked={...c,profile:{kind:"raked",axis:"x",riseM:1}};
 assert.ok(Math.abs(ceilingSurfaceArea(raked)-4*Math.hypot(4,1))<1e-6);
 const vault={...c,profile:{kind:"vaulted",axis:"x",riseM:1}};
 assert.ok(Math.abs(ceilingSurfaceArea(vault)-8*Math.hypot(2,1))<1e-6);
 assert.ok(ceilingFeatureVertices(vault).some(v=>Math.abs(v[0]-2)<1e-6&&Math.abs(v[1]-3.7)<1e-6));
 const state={...EMPTY_BUILD,ceilings:[c]},next=apply(state,{kind:"adjust-ceiling",previous:c,ceiling:vault});
 assert.notEqual(next,state);assert.equal(apply(next,{kind:"undo"}).ceilings,state.ceilings);
 const rows=draftAssembly(next,{...STUDY_PROFILE,floorM2:16});
 assert.equal(rows.find(r=>r.id==="floor").quantity,16);
 assert.ok(rows.find(r=>r.id==="ceiling").quantity>16/STUDY_PROFILE.sheetM2);
});
test("feature LED and separate finish geometry preserve ownership and price length",()=>{
 const feature={...f,led:true,finish:"dark"},draft={...c,features:[feature]};
 assert.equal(featureLedLength(draft),8);
 const ranges=[],vertices=ceilingFeatureVertices(draft,ranges);
 assert.equal(ranges.length,1);assert.equal(ranges[0].feature.id,feature.id);
 assert.equal(ranges[0].start+ranges[0].count,vertices.length);
 const mesh=displayCeilingDraft(draft);
 assert.equal(mesh.material.length,2);
 assert.equal(mesh.children.filter(o=>o.name==="Ceiling feature LED").length,4);
 mesh.traverse(o=>{if(o.isMesh){o.geometry.dispose();for(const m of Array.isArray(o.material)?o.material:[o.material])m.dispose();}});
 const rows=draftAssembly({...EMPTY_BUILD,ceilings:[draft]},STUDY_PROFILE);
 assert.equal(rows.find(r=>r.id==="ceiling-feature-led").quantity,8);
 assert.equal(validCeilingFeatures({...c,features:[{...feature,finish:"bad"}]}),false);
});

test("feature grips resize and move the independent region with a live valid preview",()=>{
 const ceiling={...c,features:[f]},target={kind:"ceiling-feature",ceiling,id:f.id};
 const grips=objectTags(target);assert.equal(grips.length,6);
 const rayAt=p=>new THREE.Ray(p.clone().add(new THREE.Vector3(0,4,0)),new THREE.Vector3(0,-1,0));
 const width=grips.find(g=>g.axis==="WIDTH"&&!g.opposite);
 const drag=beginObjectDrag(target,rayAt(width.point),undefined,true);
 assert.equal(drag.tag.axis,"WIDTH");
 const preview=objectPreview(drag,new THREE.Vector3(.4,0,0));assert.ok(preview.valid);
 assert.equal(preview.target.ceiling.features[0].u0,.25);
 assert.equal(preview.target.ceiling.features[0].u1,.85);
 const move=beginObjectDrag(target,rayAt(grips.find(g=>g.axis==="MOVE").point),undefined,true);
 assert.equal(objectPreview(move,new THREE.Vector3(2,0,0)).valid,false);
 assert.deepEqual(ceiling.features,[f]);
});
test("nominal framing follows raised face and contains vertical return members",()=>{
 const draft={...c,features:[f]},members=featureCeilingMembers(draft);
 assert.ok(members.length>0);
 assert.ok(members.some(m=>Math.hypot(m.b[0]-m.a[0],m.b[2]-m.a[2])<1e-7&&Math.abs(m.b[1]-m.a[1]-.3)<1e-7));
 const rows=draftAssembly({...EMPTY_BUILD,ceilings:[draft]},STUDY_PROFILE);
 assert.ok(rows.find(r=>r.id==="ceiling-feature-framing").quantity>0);
});
