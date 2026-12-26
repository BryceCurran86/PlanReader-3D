import test from "node:test";import assert from "node:assert/strict";
import {EMPTY_BUILD,STARTING_SIZES,updateBuild} from "../src/buildPlacement.ts";
import {localBuildingShell} from "../src/connectedDraftShell.ts";
import {cutRoofFraming} from "../src/cutTrusses.ts";
import {openingsClash,solidStrips} from "../src/openingOverlap.ts";
import {intersectRoofSections} from "../src/roofSectionUnion.ts";
import {doorwayFinishes} from "../src/sourceRoomAppearance.ts";
import {validRoofOptions,DEFAULT_ROOF_OPTIONS} from "../src/roofPresentation.ts";
import {sectionHeightAt,roofOverWalls} from "../src/roofClosingWalls.ts";
// A 10 x 8 m house read off a plan: a 15 degree roof over the front, a 10 degree one lapping under it behind a high wall at z = 4.
const wall=(id,start,end,role="exterior",extra={})=>({proposalId:"design-"+id,scopeKey:"s",levelId:"ground",start,end,heightM:2.4,openings:[],
 assembly:{profile:role==="exterior"?"external-timber":"internal-timber",thicknessMm:role==="exterior"?140:116,exteriorSide:"right",sourceRole:role},...extra});
const door={openingId:"d",openingKind:"door",offsetM:2,widthM:.9,heightM:2.1,sillHeightM:0};
const high={openingId:"w",openingKind:"window",offsetM:1.8,widthM:1.5,heightM:.4,sillHeightM:2.9};
const walls=[wall("n",[0,0],[10,0]),wall("e",[10,0],[10,8]),wall("so",[10,8],[0,8]),wall("w",[0,8],[0,0]),
 wall("mid",[.07,4],[9.93,4],"internal",{heightM:3.45,openings:[door,high]}),wall("part",[5,4.04],[5,7.93],"internal")];
const ceiling=(id,z0,z1,x0=.07,x1=9.93,finish="vinyl")=>({proposalId:"design-ceiling-"+id,scopeKey:"s",levelId:"ground",start:[x0,z0],end:[x1,z1],heightM:2.4,previewFloorFinish:finish,polygon:[[x0,z0],[x1,z0],[x1,z1],[x0,z1]]});
const ceilings=[{...ceiling("1",.07,3.94),profile:{kind:"raked",axis:"z",riseM:1.04,highSide:"max"}},ceiling("2",4.06,7.93,.07,4.94,"carpet"),ceiling("3",4.06,7.93,5.06,9.93,"tile")];
const sections=[{id:"roof@north~1",levelId:"ground",kind:"skillion",ridge:"x",x:-.45,z:-.6,y:2.6-.6*Math.tan(Math.PI/12),width:10.9,depth:5.2,pitch:15,high:"max",layer:1,outline:[[0,0],[10.9,0],[10.9,5.2],[0,5.2]]},
 {id:"roof@north~2",levelId:"ground",kind:"skillion",ridge:"x",x:-.45,z:4,y:2.6-.6*Math.tan(Math.PI/18),width:10.9,depth:4.6,pitch:10,high:"min",layer:0,outline:[[0,0],[10.9,0],[10.9,4.6],[0,4.6]]}];
const settings={roof:"off",pitchDeg:15,slabMm:100,slabEnabled:true,roofOptions:{...DEFAULT_ROOF_OPTIONS,sections,posts:[{id:"p",levelId:"ground",x:1,z:-2,widthM:.135,heightM:2.2}],beams:[{id:"b",levelId:"ground",from:[0,2,0],to:[2,2,0],widthM:.07,depthM:.2}]}};
test("a roof traced on the roof plan keeps its outline, rises the way it is arrowed and passes over the lower one",()=>{
 assert.ok(validRoofOptions(settings.roofOptions));
 const union=intersectRoofSections(sections);assert.ok(Math.abs(union.areaM2-(10.9*5.2/Math.cos(Math.PI/12)+10.9*4.6/Math.cos(Math.PI/18)))<1e-6);
 assert.ok(sectionHeightAt(sections[0],5,4)>sectionHeightAt(sections[0],5,0));assert.ok(sectionHeightAt(sections[1],5,4)>sectionHeightAt(sections[1],5,8));
 assert.ok(!validRoofOptions({...settings.roofOptions,sections:[{...sections[0],outline:[[0,0],[1,0]]}]}));
});
test("the walls close up to the roof, and between the low roof and the high one",()=>{
 const shell=localBuildingShell(walls,ceilings,settings);assert.ok(shell);
 const all=shell.gableDrafts.flatMap(g=>g.vertices);assert.ok(shell.gableM2>10);
 assert.ok(all.every(([x,y,z])=>y>=2.39&&y<=Math.max(...sections.filter(s=>z>=s.z-.02&&z<=s.z+s.depth+.02).map(s=>sectionHeightAt(s,x,z)))+.01));
 assert.ok(all.some(([x,y,z])=>Math.abs(z-4)<.01&&x>1&&x<9&&y>3.5));
});
test("every roof timber lies between a wall or ceiling and the roof above it",()=>{
 const shell=localBuildingShell(walls,ceilings,settings),cut=cutRoofFraming(shell);assert.ok(cut.stations>=10);
 for(const m of cut.trusses)for(const p of [m.a,m.b]){
  const top=Math.max(...sections.filter(s=>p[2]>=s.z-.01&&p[2]<=s.z+s.depth+.01).map(s=>sectionHeightAt(s,p[0],p[2])));
  assert.ok(p[1]<=top+.001,"above the roof");assert.ok(p[1]>=2.3,"hanging below the ceiling");
 }
});
test("a window may sit over a door in the same wall, with wall between and above them",()=>{
 assert.equal(openingsClash(door,high),false);assert.equal(openingsClash(door,{...high,sillHeightM:1.5}),true);
 const strips=solidStrips([door,high],10).filter(s=>s.from>=2-1e-9&&s.to<=2.9+1e-9);
 assert.deepEqual(strips.map(s=>[s.bottom,s.top]),[[2.1,2.9],[3.3,null]]);
});
test("floors run in under a doorway and meet at the middle of the wall",()=>{
 const strips=doorwayFinishes(ceilings,"ground","s",new Set(),walls);assert.equal(strips.length,2);
 assert.deepEqual(strips.map(s=>s.finish).sort(),["carpet","vinyl"]);
 const z=strips.flatMap(s=>s.vertices.map(v=>v[2]));assert.ok(Math.min(...z)<3.94&&Math.max(...z)>4.06);
 assert.ok(strips.every(s=>s.vertices.some(v=>Math.abs(v[2]-4)<1e-9)));
});
test("a wall read off a plan can be moved though its neighbours only nearly meet it, and the rooms follow",()=>{
 const state={...EMPTY_BUILD,walls,ceilings},mid=walls[4],moved={...mid,start:[.07,4.2],end:[9.93,4.2]};
 const next=updateBuild(state,{kind:"adjust",previous:mid,wall:moved,connected:true,allowTJunctions:true},"s","ground",STARTING_SIZES);
 assert.notEqual(next,state);assert.ok(Math.abs(next.walls[5].start[1]-4.24)<1e-6);assert.equal(next.ceilings.length,3);
 assert.ok(Math.abs(next.ceilings[0].end[1]-4.14)<1e-3);assert.ok(Math.abs(next.ceilings[1].start[1]-4.26)<1e-3);
 assert.ok(localBuildingShell(next.walls,next.ceilings,settings));
});
test("fittings stay in a house whose outer walls do not quite close, and one the moved wall runs into steps clear",async()=>{
 const {currentItemPlacements,relocateFloorFixtures,localFloorHostId}=await import("../src/itemPlacement.ts");
 const gap=walls.map(w=>w.proposalId==="design-w"?{...w,end:[0,3]}:w),bench=z=>({id:"b"+z,itemId:"cabinets-kitchen-island-2100-mm-polar-white",hostId:localFloorHostId("ground"),target:"floor",point:[7.5,.002,z],normal:[0,1,0],side:1,turn:0});
 const draft={sourceKey:"s",items:[bench(1.5),bench(6)],past:[],future:[]};
 const seen=(d,w)=>currentItemPlacements(d.items,{objects:[]},w,false,ceilings).length;
 assert.equal(seen(draft,gap),2);
 const moved=gap.map(w=>w.proposalId==="design-mid"?{...w,start:[.07,5.8],end:[9.93,5.8]}:w),after=relocateFloorFixtures(draft,moved,"ground",gap);
 assert.ok(after);assert.equal(seen(after,moved),2);
 assert.deepEqual(after.items[0].point,draft.items[0].point);assert.notDeepEqual(after.items[1].point,draft.items[1].point);
});
test("an eave goes out with the wall it hangs past, at the same slope, and the roof stays up on the wall",()=>{
 const [high,low]=sections,tied={...low,follows:[[2,"design-so",.6]]};assert.ok(validRoofOptions({...settings.roofOptions,sections:[high,tied]}));
 assert.equal(roofOverWalls([tied],walls)[0],tied);
 const out=walls.map(w=>w.proposalId==="design-so"?{...w,start:[10,9],end:[0,9]}:w),next=roofOverWalls([high,tied],out);
 assert.equal(next[0],high);assert.ok(Math.abs(next[1].depth-5.6)<1e-9);assert.equal(next[1].pitch,10);
 assert.ok(sectionHeightAt(next[1],5,9)>=2.6-1e-9);
});

test("a room beside a taller raked room keeps its cornice along the shared wall",async()=>{
 const {corniceContactRuns,corniceMesh}=await import("../src/fineConstructionTrim.ts");
 const assembly={profile:"internal-timber",thicknessMm:110,exteriorSide:"left",sourceRole:"internal"};
 const tall={proposalId:"design-w",scopeKey:"s",levelId:"level-1",start:[0,0],end:[4,0],heightM:4.1,assembly,openings:[]};
 const low={proposalId:"c",scopeKey:"s",levelId:"level-1",start:[0,.055],end:[4,3],heightM:2.55};
 const raked={...low,proposalId:"r",start:[0,-3],end:[4,-.055],profile:{kind:"raked",axis:"z",riseM:1.5,highSide:"max"}};
 const runs=corniceContactRuns(tall,[low,raked]);
 assert.equal(runs.length,1);assert.equal(runs[0].heightM,2.55);assert.ok(runs[0].end-runs[0].start>3.9);
 const m=corniceMesh(tall,runs);m.geometry.computeBoundingBox();
 assert.ok(m.geometry.boundingBox.max.y<=2.551&&m.geometry.boundingBox.min.y>=2.49);
});
