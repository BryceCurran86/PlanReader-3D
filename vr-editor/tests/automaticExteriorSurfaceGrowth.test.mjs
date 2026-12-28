import test from "node:test";
import assert from "node:assert/strict";
import {starterManifest,starterBuild,STARTER_SHELL} from "../src/starterHouse.ts";
import {starterFurnishings} from "../src/starterFurnishings.ts";
import {EMPTY_BUILD,STARTING_SIZES,updateBuild} from "../src/buildPlacement.ts";
import {localBuildingShell} from "../src/connectedDraftShell.ts";
import {ceilingSurfaceArea} from "../src/ceilingFeatures.ts";
import {roomFloorVertices,subdivideFloorRegions,roomFloorHostId,roomFloorCentre} from "../src/roomFloorRegions.ts";
import {retainRoomFinishes,relocateFloorFixtures,currentItemPlacements} from "../src/itemPlacement.ts";
import {carryWallItems} from "../src/squareItems.ts";
import {squareResult} from "../src/buildPlacement.ts";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
import {pricedDesignGeometry} from "../src/vrAssemblyStudy.ts";
const scene=starterManifest(),original=starterBuild(scene);
const scope=original.walls[0].scopeKey,level=original.walls[0].levelId;
const run=(state,action)=>updateBuild(state,action,scope,level,STARTING_SIZES);
const move=(state,id,dx,dz)=>{const previous=state.walls.find(w=>w.proposalId===id);return run(state,{kind:"adjust",previous,wall:{...previous,start:[previous.start[0]+dx,previous.start[1]+dz],end:[previous.end[0]+dx,previous.end[1]+dz]},connected:true,allowTJunctions:true});};
const area=triangles=>{let n=0;for(let i=0;i<triangles.length;i+=3){const [a,b,c]=triangles.slice(i,i+3);n+=Math.abs((b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0]))/2;}return n;};
test("expanding the actual starter house extends the slab and only attached room ceilings",()=>{
 const next=move(original,"right",2,0);
 assert.notEqual(next,original);
 assert.deepEqual(next.walls.find(w=>w.proposalId==="bedroom-divider").end,[12,4]);
 const [living,bed1,bed2,bath]=next.ceilings;
 assert.equal(living,original.ceilings[0]);assert.equal(bed2,original.ceilings[2]);
 assert.deepEqual(bed1.end,[12,4]);assert.deepEqual(bath.end,[12,8]);
 const shell=localBuildingShell(next.walls,next.ceilings,STARTER_SHELL);
 assert.ok(shell);assert.equal(shell.floorM2,96);
 assert.equal(next.ceilings.reduce((n,c)=>n+ceilingSurfaceArea(c),0),96);
 const top=shell.surfaces.find(s=>s.kind==="floor").vertices.filter(p=>Math.abs(p[1]-.002)<1e-7);
 // Extract top triangles by whole triangle, not individual vertices.
 const floor=shell.surfaces.find(s=>s.kind==="floor").vertices;
 const surface=[];for(let i=0;i<floor.length;i+=3)if(floor.slice(i,i+3).every(p=>Math.abs(p[1]-.002)<1e-7))surface.push(...floor.slice(i,i+3));
 const regions=subdivideFloorRegions(next.ceilings,next.walls);
 assert.ok(Math.abs(regions.reduce((n,c)=>n+area(roomFloorVertices(surface,c)),0)-96)<1e-6);
 const g=pricedDesignGeometry(next,scope,level,level,[],STARTER_SHELL);
 assert.equal(g.shellMetrics.floorM2,96);
 assert.deepEqual(run(next,{kind:"undo"}).ceilings,original.ceilings);
});
test("starter floor finish, ceiling lights and hosted furnishings survive an exterior expansion",()=>{
 const next=move(original,"right",2,0);
 assert.notEqual(next,original);
 const furnishings=starterFurnishings(scene);
 const relocated=relocateFloorFixtures(furnishings,next.walls,level);
 assert.ok(relocated);
 const retained=retainRoomFinishes(relocated,original.ceilings,original.walls,next.ceilings,next.walls);
 assert.ok(retained);
 const placements=currentItemPlacements(retained.items,scene,next.walls,false,next.ceilings);
 assert.deepEqual(placements.map(p=>p.id).sort(),furnishings.items.map(p=>p.id).sort());
});
test("irregular ceiling keeps a new kink created by moving a split exterior segment",()=>{
 const pts=[[0,0],[3,0],[6,0],[6,4],[0,4]];
 const walls=pts.map((start,i)=>({...original.walls[0],proposalId:"edge"+i,start,end:pts[(i+1)%pts.length],openings:[]}));
 const ceiling={...original.ceilings[0],start:[0,0],end:[6,4],polygon:[[0,0],[6,0],[6,4],[0,4]]};
 const state={...EMPTY_BUILD,walls,ceilings:[ceiling]};
 const next=move(state,"edge0",0,-1);
 assert.notEqual(next,state);
 assert.ok(next.ceilings[0].polygon.some(p=>p[0]===3&&p[1]===-1));
 const shell=localBuildingShell(next.walls,next.ceilings,STARTER_SHELL);
 assert.ok(shell);assert.ok(Math.abs(ceilingSurfaceArea(next.ceilings[0])-shell.floorM2)<1e-6);
});
test("a floor material assigned to an expanding room retains its independent material identity",()=>{
 const next=move(original,"right",2,0),room=original.ceilings[1];
 const finish=ITEM_CATALOGUE.find(i=>i.targets.includes("floor")&&i.visual.kind==="surface");
 const centre=roomFloorCentre(room);
 const item={id:"room-material",itemId:finish.id,target:"floor",hostId:roomFloorHostId(room.proposalId),point:[centre[0],.006,centre[1]],normal:[0,1,0],side:1,turn:0};
 const draft={sourceKey:scope,items:[item],history:[]};
 const retained=retainRoomFinishes(draft,original.ceilings,original.walls,next.ceilings,next.walls);
 assert.ok(retained);assert.equal(retained.items[0].id,item.id);assert.equal(retained.items[0].itemId,item.itemId);
});

test("every starter wall stretches from either diamond with connected geometry and all furnishings retained",async()=>{
 const {Ray,Vector3}=await import("three");
 const {pickDraftEditHandle}=await import("../src/draftEditHandles.ts");
 const {draftGesturePreview}=await import("../src/buildScene.ts");
 const furnishings=starterFurnishings(scene);
 for(const w of original.walls)for(const end of ["start","end"]){
  const dx=w.end[0]-w.start[0],dz=w.end[1]-w.start[1],length=Math.hypot(dx,dz),sign=end==="end"?1:-1;
  const point=w[end],ray=new Ray(new Vector3(point[0],10,point[1]),new Vector3(0,-1,0));
  const gesture=pickDraftEditHandle({kind:"wall",object:w},ray,true,true,"stretch",.24);
  assert.ok(gesture,w.proposalId+end);
  gesture.fromController=[0,0];gesture.handleControllerY=1;
  const preview=draftGesturePreview(gesture,STARTING_SIZES,ray,original,[sign*dx/length*.5,sign*dz/length*.5],{magnetic:true,magneticDistanceM:.22},true,1,1);
  assert.ok(preview?.action,w.proposalId+end);
  const next=run(original,preview.action);assert.notEqual(next,original);
  const carried=carryWallItems(furnishings,original.walls,squareResult(original.walls,preview.action.square).edit);
  const relocated=relocateFloorFixtures(carried,next.walls,level);
  const retained=relocated&&retainRoomFinishes(relocated,original.ceilings,original.walls,next.ceilings,next.walls);
  assert.ok(retained,w.proposalId+end);
  assert.deepEqual(currentItemPlacements(retained.items,scene,next.walls,false,next.ceilings).map(p=>p.id).sort(),furnishings.items.map(p=>p.id).sort());
  assert.equal(run(next,{kind:"undo"}).walls,original.walls);
 }
});
