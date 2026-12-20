import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {validFloorFinishRegions} from "../src/floorFinishRegions.ts";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
import {wallCornerJoins} from "../src/wallCornerJoin.ts";
import {displayWallDraft} from "../src/buildScene.ts";
import {draftCatalogueHosts} from "../src/catalogueScene.ts";
import {defaultWallAssembly} from "../src/wallProfiles.ts";
import {createPhysicalToolTray} from "../src/physicalToolTray.ts";
import {openingFrameVisual,nominalDoorSlab} from "../src/openingFinishVisual.ts";
import {starterBuild,starterManifest} from "../src/starterHouse.ts";

const assembly={...defaultWallAssembly("external-timber"),exteriorSide:"right"};
const wall=(id,start,end,more={})=>({proposalId:id,start,end,scopeKey:"s",levelId:"ground",heightM:2.4,openings:[],assembly,...more});
const front=wall("front",[0,0],[4,0]),right=wall("right",[4,0],[4,3]);
const near=(actual,expected)=>actual.forEach((n,i)=>assert.ok(Math.abs(n-expected[i])<1e-6,actual+" != "+expected));

test("external 90 degree corner has coincident inside and outside face endpoints",()=>{
 const joins=wallCornerJoins([front,right]);
 const a=joins.get("front").end,b=joins.get("right").start;
 near(a.right,[4.07,-.07]);near(a.left,[3.93,.07]);
 near(a.right,b.right);near(a.left,b.left);
 const groups=[displayWallDraft(front,undefined,joins.get("front")),displayWallDraft(right,undefined,joins.get("right"))];
 for(const [index,group] of groups.entries()){
  const host=draftCatalogueHosts([front,right][index],group).find(h=>h.target==="wall");
  const face=host.finishFaces.right.geometry.getAttribute("position");
  assert.ok(Array.from({length:face.count},(_,i)=>i).some(i=>Math.abs(face.getX(i)-4.07)<1e-6&&Math.abs(face.getZ(i)+.07)<1e-6));
 }
 assert.deepEqual(front.end,[4,0]);assert.deepEqual(right.start,[4,0]);
});
test("starter house four external corners stay joined after connected perimeter edits",()=>{
 const walls=starterBuild(starterManifest()).walls,joins=wallCornerJoins(walls);
 for(const name of ["front","right","back","left"]){
  assert.ok(joins.get(name).start);assert.ok(joins.get(name).end);
 }
});
test("unequal wall thickness has matching physical miters without moving the centreline",()=>{
 const other={...right,assembly:{...assembly,thicknessMm:253}};
 const j=wallCornerJoins([front,other]);
 near(j.get("front").end.right,j.get("right").start.right);
 near(j.get("front").end.right,[4.1265,-.07]);
});
test("no guessing across gaps, levels, incompatible heights, nearby openings or 3-way junctions",()=>{
 const variants=[{...right,start:[4.01,0]}, {...right,levelId:"upper"}, {...right,heightM:2.7}, {...right,openings:[{openingId:"d",openingKind:"door",offsetM:0,widthM:.8,heightM:2.04,sillHeightM:0}]}, {...right,end:[.1,.01]}];
 for(const other of variants)assert.equal(wallCornerJoins([front,other]).size,0);
 assert.equal(wallCornerJoins([front,right,wall("third",[4,0],[5,1])]).size,0);
});
test("tool keys and swatches are reused, hover changes only instance colours",()=>{
 const group=new THREE.Group(),tray=createPhysicalToolTray(group);
 const action={area:"done"},layout={title:"Tools",note:"",width:400,height:200,buttons:[
  {label:"Paint",x:10,y:20,w:180,h:70,action,swatch:0xabcdef},
  {label:"Close",x:210,y:20,w:180,h:70,action}
 ]};
 tray.update(layout);assert.equal(group.children.length,2);assert.equal(tray.keys.count,2);assert.equal(tray.samples.count,1);
 const version=tray.keys.instanceMatrix.version,col=new THREE.Color();tray.keys.getColorAt(0,col);const initial=col.getHex();
 tray.highlight(0);tray.keys.getColorAt(0,col);assert.notEqual(col.getHex(),initial);assert.equal(tray.keys.instanceMatrix.version,version);
 tray.highlight(-1);tray.keys.getColorAt(0,col);assert.equal(col.getHex(),initial);
 tray.update({...layout,radial:true});assert.equal(tray.keys.count,0);tray.dispose();
});
test("opening frames and solid door leaves have physical depth and do not change aperture metadata",()=>{
 const door={openingId:"d",openingKind:"door",offsetM:1,widthM:.9,heightM:2.04,sillHeightM:0};
 const w={...front,openings:[door]};const frame=openingFrameVisual(w,door);
 assert.equal(frame.count,3);
 const group=displayWallDraft(w),leaf=group.children.find(c=>c.userData.catalogueDoorLeaf==="d");
 leaf.geometry.computeBoundingBox();
 assert.ok(leaf.geometry.boundingBox.max.z-leaf.geometry.boundingBox.min.z>.03);
 assert.equal(leaf.children.length,4);
 assert.equal(leaf.userData.localDoorMotion.kind,"swing");
 assert.equal(openingFrameVisual(w,{...door,openingKind:"window"}).count,4);
 assert.ok(nominalDoorSlab(w,door));assert.equal(door.widthM,.9);
});

test("source-imported small corner gaps receive render-only miters; ambiguous gaps abstain",()=>{
 const a={...front,assembly:{...assembly,sourceRole:"exterior"}},b={...right,start:[4.03,0],assembly:{...assembly,sourceRole:"exterior"}};
 const j=wallCornerJoins([a,b]);assert.equal(j.size,2);near(j.get(a.proposalId).end.right,j.get(b.proposalId).start.right);assert.deepEqual(b.start,[4.03,0]);
 assert.equal(wallCornerJoins([a,b,{...b,proposalId:"third",start:[4.04,0],end:[5,1]}]).size,0);
 assert.equal(wallCornerJoins([a,{...b,start:[4.13,0]}]).size,0);
 assert.equal(wallCornerJoins([a,{...b,openings:[{openingId:"d",openingKind:"door",offsetM:0,widthM:.8,heightM:2.04,sillHeightM:0}]}]).size,0);
});

test("custom floor validation excludes source party walls from the exterior perimeter",()=>{
 const exterior={...assembly,sourceRole:"exterior"};
 const walls=[{...front,assembly:exterior},{...right,assembly:exterior},wall("back",[4,3],[0,3],{assembly:exterior}),wall("left",[0,3],[0,0],{assembly:exterior})];
 const party=wall("party",[2,0],[2,3],{assembly:{...assembly,sourceRole:"party_wall"}});
 const item=ITEM_CATALOGUE.find(i=>i.group==="floors"&&i.visual.kind==="surface");
 assert.ok(item);
 const r={id:"finish",scopeKey:"s",levelId:"ground",polygon:[[.5,.5],[1.5,.5],[1.5,1.5],[.5,1.5]],itemId:item.id,rateM2:10,wastePct:0};
 assert.equal(validFloorFinishRegions([r],[...walls,party],"s"),true);
 assert.equal(validFloorFinishRegions([{...r,polygon:[[3,1],[5,1],[5,2],[3,2]]}],[...walls,party],"s"),false);
 assert.equal(validFloorFinishRegions([r,{...r,id:"duplicate"}],[...walls,party],"s"),false);
});
test("source-backed collinear wall seam closes at a T without guessing a branch or moving measurements",()=>{
 const a={...front,assembly:{...assembly,sourceRole:"exterior"}};
 const b=wall("continuation",[4.04,0],[8,0],{assembly:a.assembly});
 const branch=wall("branch",[4.02,.10],[4.02,3],{assembly:{...defaultWallAssembly("internal-timber"),sourceRole:"internal"}});
 const before=JSON.stringify([a,b,branch]),j=wallCornerJoins([a,b,branch]);
 near(j.get(a.proposalId).end.left,j.get(b.proposalId).start.left);
 near(j.get(a.proposalId).end.right,j.get(b.proposalId).start.right);
 assert.ok(j.get(branch.proposalId)?.start,"branch must meet the through wall across its seam");
 assert.ok(Math.abs(j.get(branch.proposalId).start.left[1]-.07)<1e-6);
 assert.ok(Math.abs(j.get(branch.proposalId).start.right[1]-.07)<1e-6);
 assert.equal(JSON.stringify([a,b,branch]),before);
 const competitor={...b,proposalId:"competition",start:[4.03,0]};
 assert.equal(wallCornerJoins([a,b,competitor,branch]).has(a.proposalId),false);
 const opening={openingId:"door",openingKind:"door",offsetM:0,widthM:.8,heightM:2.04,sillHeightM:0};
 assert.equal(wallCornerJoins([a,{...b,openings:[opening]},branch]).has(a.proposalId),false);
 assert.equal(wallCornerJoins([a,{...b,levelId:"upper"},branch]).has(a.proposalId),false);
});
