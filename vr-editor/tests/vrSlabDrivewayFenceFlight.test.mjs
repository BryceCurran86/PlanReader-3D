import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {beginObjectDrag,beginSlabBodyDrag,objectDelta,objectPreview} from "../src/objectEditHandles.ts";
import {createIndependentSlabs,slabFinishAreas,slabArea,slabVolume} from "../src/independentSlabs.ts";
import {draftAssembly,draftAssemblyCost,STUDY_PROFILE} from "../src/vrDraftAssembly.ts";
import {pricedDesignGeometry,evaluateAssemblyStudy,newAssemblyStudy} from "../src/vrAssemblyStudy.ts";
import {snapSlabEdges,slabsOverlap,slabDragCandidate,newSlabOverlaps,NO_SLAB_SNAP,SLAB_SNAP_ENGAGE_M,SLAB_SNAP_RELEASE_M} from "../src/slabEdgeSnap.ts";
import {SLAB_KINDS,SLAB_FINISHES,readSlabs} from "../src/independentSlabs.ts";
import {saveVrReview,restoreVrReview} from "../src/vrDraftSave.ts";
import {resolveSiteFence,fallbackSiteBounds,rectUnionOutline,FALLBACK_TIMBER_FENCE,DEFAULT_AUTO_FENCE} from "../src/siteFenceFallback.ts";
import {DEFAULT_FENCE,validSiteBounds,siteArea} from "../src/siteFence.ts";
import {flightInput,turnAxis,verticalFlightStep,hoverClearsWalls,flightSpeed,thumbstickPressed,descentFloorLift,groundReturnDelta,WALL_TOP_CLEARANCE_M,ROOF_INSPECTION_CLEARANCE_M,navigationOffset,composeNavigationOffset,identityNavOffset} from "../src/vrStationaryNavigation.ts";

const V=(...a)=>new THREE.Vector3(...a);
const ray=(origin,point)=>new THREE.Ray(origin.clone(),point.clone().sub(origin).normalize());
const slab=(o={})=>({id:"s",levelId:"ground",kind:"garage",x:0,z:0,widthM:3,depthM:3,topM:.01,thicknessMm:100,...o});
const close=(a,b,e=1e-6)=>assert.ok(Math.abs(a-b)<=e,`${a} != ${b}`);

// (1) Ground-level slab drag/stretch parity with bird's-eye
function stretchFrom(eye,grab,release,s=slab()){
 const target={kind:"slab",slab:s};
 const d=beginSlabBodyDrag(target,ray(eye,grab));assert.ok(d,"lip grab");
 return {d,next:objectPreview(d,objectDelta(d,ray(eye,release),undefined,1,0)).target.slab};
}
test("edge lip stretches the slab identically from bird's-eye and from standing height",()=>{
 const views=[V(1.5,14,1.5),V(1.5,1.6,-4),V(-5,1.7,1.5)];
 for(const [grab,release,check] of [
  [V(3.05,.01,1.5),V(3.55,.01,1.5),s=>{close(s.widthM,3.5);close(s.x,0);}],
  [V(-.05,.01,1.5),V(-.75,.01,1.5),s=>{close(s.widthM,3.7);close(s.x,-.7);}],
  [V(1.5,.01,3.08),V(1.5,.01,2.3),s=>{close(s.depthM,2.22);close(s.z,0);}],
 ]){
  const results=views.map(eye=>stretchFrom(eye,grab,release));
  for(const {d,next} of results){assert.notEqual(d.tag.axis,"MOVE");check(next);assert.equal(next.thicknessMm,100);}
 }
});
test("grabbing inside the slab body still moves it from every viewpoint",()=>{
 for(const eye of [V(1.5,14,1.5),V(1.5,1.6,-4)]){
  const {d,next}=stretchFrom(eye,V(1.2,.01,1.4),V(2.2,.01,1.9));
  assert.equal(d.tag.axis,"MOVE");close(next.x,1);close(next.z,.5);assert.equal(next.widthM,3);assert.equal(next.depthM,3);
 }
});
test("a grazing standing-height ray stays bounded instead of throwing the slab to the horizon",()=>{
 const eye=V(1.5,1.6,-4),target={kind:"slab",slab:slab()};
 const d=beginSlabBodyDrag(target,ray(eye,V(1.5,.01,1.5)));assert.equal(d.tag.axis,"MOVE");
 const nearlyFlat=new THREE.Ray(eye.clone(),V(0,-.0005,1).normalize());
 const delta=objectDelta(d,nearlyFlat,undefined,1,0);
 assert.ok(delta&&delta.length()<10,"bounded delta "+delta?.length());
 // Well-conditioned bird's-eye drags are unchanged by the guard.
 const top=V(1.5,14,1.5),b=beginSlabBodyDrag(target,ray(top,V(1.5,.01,1.5)));
 const m=objectDelta(b,ray(top,V(4.5,.01,1.5)),undefined,1,0);close(m.x,3,1e-6);close(m.z,0,1e-6);
});
test("handle drags from standing height still reach the slab handles",()=>{
 const s=slab(),eye=V(1.5,1.6,-3),target={kind:"slab",slab:s};
 const d=beginObjectDrag(target,ray(eye,V(3,.23,1.5)),undefined,false);
 assert.ok(d);assert.equal(d.tag.axis,"WIDTH");
});

// (2) Independent slab finish overlays and costing
test("finish overlays are separate top-face meshes and leave the concrete body unchanged",()=>{
 const scene=new THREE.Scene(),view=createIndependentSlabs(scene);
 view.update([slab({finish:"plain"})],"ground");
 const body=scene.children[0].children[0];assert.equal(body.children.length,0);
 const position=body.position.clone();
 view.update([slab({finish:"exposed"})],"ground");
 const overlay=body.children.find(c=>c.userData.slabFinishOverlay);assert.ok(overlay);
 assert.ok(overlay.material.map);assert.equal(overlay.geometry.parameters.width,3);
 assert.ok(body.position.equals(position));
 view.update([slab({finish:"polished",widthM:4})],"ground");
 assert.equal(body.children.length,1);assert.equal(body.children[0].geometry.parameters.width,4);
 view.update([slab({finish:"plain",widthM:4})],"ground");assert.equal(body.children.length,0);
 const hit=new THREE.Raycaster(V(1.5,5,1.5),V(0,-1,0));view.update([slab({finish:"broom"})],"ground");
 assert.equal(view.pick(hit)?.id,"s");
 view.dispose();assert.equal(scene.children.length,0);
});
test("finish areas are priced per slab top face, separate from concrete volume",()=>{
 const slabs=[slab({id:"a",finish:"broom"}),slab({id:"b",x:5,widthM:2,depthM:4,finish:"broom"}),slab({id:"c",x:9,finish:"polished"}),slab({id:"d",x:13,finish:"plain"}),slab({id:"e",x:17}),slab({id:"f",levelId:"upper",finish:"exposed"})];
 assert.deepEqual(slabFinishAreas(slabs,"ground"),{broom:17,polished:9});
 assert.deepEqual(slabFinishAreas(slabs,"all"),{broom:17,polished:9,exposed:9});
 const g=pricedDesignGeometry({walls:[],ceilings:[]},null,null,"ground",slabs);
 assert.deepEqual(g.independentSlabFinishM2,{broom:17,polished:9});
 close(g.independentSlabM3,slabs.filter(s=>s.levelId==="ground").reduce((n,s)=>n+slabVolume(s),0));
 const rows=draftAssembly({walls:[],ceilings:[]},STUDY_PROFILE,undefined,g.independentSlabM3,undefined,g.independentSlabFinishM2);
 assert.equal(rows.find(r=>r.id==="independent-slab-finish-broom").quantity,17);
 assert.equal(rows.find(r=>r.id==="independent-slab-finish-polished").unit,"m²");
 assert.ok(!rows.some(r=>r.id==="independent-slab-finish-exposed"));
 const cost=draftAssemblyCost(rows,{"independent-slab-finish-broom":{material:"10"}},0,0);
 assert.ok(cost.rows.find(r=>r.id==="independent-slab-finish-broom"));
 // Unfinished slabs keep the earlier geometry shape exactly.
 assert.equal("independentSlabFinishM2" in pricedDesignGeometry({walls:[],ceilings:[]},null,null,"ground",[slab()]),false);
 assert.throws(()=>draftAssembly({walls:[],ceilings:[]},STUDY_PROFILE,undefined,0,undefined,{broom:-1}),/finish/);
 assert.throws(()=>draftAssembly({walls:[],ceilings:[]},STUDY_PROFILE,undefined,0,undefined,{terrazzo:2}),/finish/);
 const study={...newAssemblyStudy(),enabled:true};
 const result=evaluateAssemblyStudy(g,study).result;assert.ok(result.rows.some(r=>r.id==="independent-slab-finish-broom"));
});

// (3) Driveway edge snapping without merging or flicker
const garage=slab({id:"garage",kind:"garage",x:0,z:0,widthM:6,depthM:6});
const house=slab({id:"house",kind:"house",x:6,z:-4,widthM:10,depthM:12});
const drive=slab({id:"drive",kind:"driveway",x:1,z:8,widthM:4,depthM:6});
test("a dragged driveway abuts a neighbouring slab flush and stays a separate slab",()=>{
 const slabs=[garage,house,drive];
 // Front layout: driveway dragged up to the garage front (z axis).
 const r=snapSlabEdges(drive,{...drive,z:6.1},slabs);
 close(r.slab.z,6);assert.equal(r.snap.z.targetId,"garage");assert.deepEqual(r.overlaps,[]);
 assert.equal(r.slab.widthM,4);assert.equal(r.slab.id,"drive");assert.ok(!slabsOverlap(r.slab,garage));
 // Side layout: a driveway along the house side (x axis), structurally different arrangement.
 const side=slab({id:"side",kind:"driveway",x:18,z:0,widthM:3,depthM:8});
 const s=snapSlabEdges(side,{...side,x:16.12},[house,side]);
 close(s.slab.x,16);assert.equal(s.snap.x.targetEdge,"max");assert.deepEqual(s.overlaps,[]);
 // Small overlaps inside the engage band are pulled back to flush instead of merging.
 const o=snapSlabEdges(drive,{...drive,z:5.9},slabs);close(o.slab.z,6);assert.deepEqual(o.overlaps,[]);
});
test("snap hysteresis holds through jitter and releases only beyond the release band",()=>{
 const slabs=[garage,drive];
 let state=NO_SLAB_SNAP;const seen=[];
 for(const z of [6.3,6.14,6.2,6.12,6.22,6.18,6.3]){const r=snapSlabEdges(drive,{...drive,z},slabs,state);state=r.snap;seen.push(r.slab.z);}
 assert.deepEqual(seen,[6.3,6,6,6,6,6,6.3]);
 assert.ok(SLAB_SNAP_RELEASE_M>SLAB_SNAP_ENGAGE_M);
 // Without hysteresis state the same jitter would toggle.
 assert.equal(snapSlabEdges(drive,{...drive,z:6.2},slabs).slab.z,6.2);
});
test("stretching snaps only the dragged edge; every slab kind snaps; other levels never snap",()=>{
 const slabs=[garage,drive];
 const st=snapSlabEdges(drive,{...drive,z:6.1,depthM:7.9},slabs);
 close(st.slab.z,6);close(st.slab.depthM,8);close(st.slab.z+st.slab.depthM,14);
 for(const kind of SLAB_KINDS){const k={...drive,kind};close(snapSlabEdges(k,{...k,z:6.1},[garage,k]).slab.z,6);}
 const upper={...garage,levelId:"upper"};
 assert.equal(snapSlabEdges(drive,{...drive,z:6.1},[upper,drive]).slab.z,6.1);
 // Far-away slabs along the cross axis are ignored.
 const far=slab({id:"far",x:30,z:0,widthM:3,depthM:6});
 assert.equal(snapSlabEdges(drive,{...drive,z:6.1},[far,drive]).slab.z,6.1);
});

// (4) Automatic timber fence fallback
test("with no plan boundary a timber fence sits 3 m around the building and every slab and follows resizes",()=>{
 const footprint={minX:0,maxX:10,minZ:0,maxZ:8};
 const r=resolveSiteFence({stored:null,planBoundaryAvailable:false,fence:null,footprint,slabs:[],auto:DEFAULT_AUTO_FENCE});
 assert.equal(r.source,"fallback");assert.deepEqual(r.fence,FALLBACK_TIMBER_FENCE);assert.equal(r.fence.style,"timber");
 assert.deepEqual([r.bounds.minX,r.bounds.maxX,r.bounds.minZ,r.bounds.maxZ],[-3,13,-3,11]);assert.ok(validSiteBounds(r.bounds));
 const withDrive=resolveSiteFence({stored:null,planBoundaryAvailable:false,fence:null,footprint,slabs:[drive],auto:DEFAULT_AUTO_FENCE});
 assert.deepEqual([withDrive.bounds.minX,withDrive.bounds.maxX,withDrive.bounds.minZ,withDrive.bounds.maxZ],[-3,13,-3,17]);
 // Irregular: the fence steps in around the narrower driveway instead of boxing the whole envelope.
 assert.ok(withDrive.bounds.verticesXZ.length>4);assert.ok(siteArea(withDrive.bounds)<16*20-1);
 const grown=resolveSiteFence({stored:null,planBoundaryAvailable:false,fence:null,footprint:{...footprint,maxX:14},slabs:[],auto:{...DEFAULT_AUTO_FENCE,offsetM:4.5}});
 assert.deepEqual([grown.bounds.minX,grown.bounds.maxX],[-4.5,18.5]);
 // The automatic fence keeps its own style, which the user may change.
 const chosen={style:"colorbond",heightM:2.1,color:"#333333"};
 assert.deepEqual(resolveSiteFence({stored:null,planBoundaryAvailable:false,fence:DEFAULT_FENCE,footprint,slabs:[],auto:{...DEFAULT_AUTO_FENCE,fence:chosen}}).fence,chosen);
 assert.equal(fallbackSiteBounds(null,[]),null);assert.equal(fallbackSiteBounds(footprint,[],0),null);
});
test("a plan boundary or a user boundary always takes priority over the automatic fence",()=>{
 const footprint={minX:0,maxX:10,minZ:0,maxZ:8};
 const plan={minX:-20,maxX:30,minZ:-20,maxZ:40,verticesXZ:[[-20,-20],[30,-20],[30,40],[-20,40]],evidence:{sourceSha256:"a".repeat(64),pageIndex:0,registration:"matched_dwelling_outline_review",status:"review_only"}};
 const p=resolveSiteFence({stored:plan,planBoundaryAvailable:true,fence:DEFAULT_FENCE,footprint,slabs:[drive],auto:DEFAULT_AUTO_FENCE});
 assert.equal(p.source,"plan");assert.equal(p.bounds,plan);assert.deepEqual(p.fence,DEFAULT_FENCE);
 // Hidden plan boundary: no automatic substitute.
 assert.equal(resolveSiteFence({stored:null,planBoundaryAvailable:true,fence:null,footprint,slabs:[],auto:DEFAULT_AUTO_FENCE}).bounds,null);
 const user={minX:-1,maxX:12,minZ:-1,maxZ:9};
 const u=resolveSiteFence({stored:user,planBoundaryAvailable:false,fence:null,footprint,slabs:[],auto:DEFAULT_AUTO_FENCE});
 assert.equal(u.source,"user");assert.equal(u.bounds,user);assert.deepEqual(u.fence,DEFAULT_FENCE);
 assert.equal(resolveSiteFence({stored:null,planBoundaryAvailable:false,fence:null,footprint,slabs:[],auto:{...DEFAULT_AUTO_FENCE,enabled:false}}).source,"none");
});

// (5) Vertical flight / hover with roof inspection
test("right stick forward/back flies vertically without fighting snap turn",()=>{
 assert.equal(flightInput([0,-1]),1);assert.equal(flightInput([0,.8]),-.8);
 assert.equal(flightInput([.9,-.3]),0);assert.equal(flightInput([.5,-.6]),0);assert.equal(flightInput([0,-.2]),0);
 assert.equal(turnAxis([.9,-.3]),.9);assert.equal(turnAxis([.2,-.9]),0);assert.equal(flightInput([NaN,1]),0);
});
test("flight hovers in place, stops at walking level and at roof-inspection height",()=>{
 const wallTop=2.7,dt=.05;
 let lift=0;
 for(let i=0;i<20;i++)lift+=verticalFlightStep(1,lift,wallTop,1.5,dt);
 close(lift,1.5);
 assert.equal(verticalFlightStep(0,lift,wallTop,1.5,dt),0);
 for(let i=0;i<10000;i++)lift+=verticalFlightStep(1,lift,wallTop,1.5,dt);
 close(lift,wallTop+ROOF_INSPECTION_CLEARANCE_M);
 for(let i=0;i<10000;i++)lift+=verticalFlightStep(-1,lift,wallTop,1.5,dt);
 close(lift,0);
 assert.equal(verticalFlightStep(-1,0,wallTop,1.5,dt),0);
 // Already higher (bird's-eye) is not pulled down when rising.
 assert.equal(verticalFlightStep(1,40,wallTop,1.5,dt),0);assert.ok(verticalFlightStep(-1,40,wallTop,1.5,dt)<0);
 assert.ok(hoverClearsWalls(3.1,2.7));assert.ok(!hoverClearsWalls(2.9,2.7));
});
test("vertical navigation offsets compose into a stable lift",()=>{
 let nav=identityNavOffset();
 for(const dy of [.5,.5,-.25])nav=composeNavigationOffset(nav,navigationOffset({x:1,y:1.6,z:2},{x:0,y:dy,z:0},0));
 close(-nav.position.y,.75);close(nav.position.x,0);close(nav.position.z,0);
});

// Review follow-ups
test("conflicting coplanar overlaps are rejected identically in preview and commit; vertical separation is allowed",()=>{
 const a=slab({id:"a",kind:"alfresco",x:0,z:0,widthM:4,depthM:4}),b=slab({id:"b",kind:"garage",x:6,z:0,widthM:4,depthM:4});
 const slabs=[a,b];
 const deep=slabDragCandidate(a,{...a,x:4},slabs);assert.equal(deep.valid,false);assert.deepEqual(deep.overlaps,["b"]);
 // Preview frames and the commit use the same rule and state, so they agree.
 let state=NO_SLAB_SNAP,last;for(const x of [1.5,1.9,2.1,1.95]){last=slabDragCandidate(a,{...a,x},slabs,state);state=last.snap;}
 const commit=slabDragCandidate(a,{...a,x:1.95},slabs,state);assert.deepEqual(commit,last);assert.equal(commit.valid,true);close(commit.slab.x,2);
 const raised={...a,topM:1};assert.equal(slabsOverlap({...raised,x:6},b),false);
 assert.equal(slabsOverlap({...a,x:6,levelId:"upper"},b),false);assert.equal(slabsOverlap({...a,x:6},b),true);
 // Overlaps already present in an older draft are not blamed on an unrelated edit.
 const legacy={...a,x:5};assert.deepEqual(newSlabOverlaps(legacy,{...legacy,thicknessMm:120},slabs),[]);
 assert.deepEqual(newSlabOverlaps(null,{...a,id:"n",x:7},slabs),["b"]);
});
test("floor finishes beyond concrete render as overlays and are priced separately",()=>{
 for(const f of ["tile","carpet","timber","vinyl"])assert.ok(SLAB_FINISHES.includes(f));
 const slabs=[slab({id:"t",finish:"tile"}),slab({id:"c",x:4,finish:"carpet"}),slab({id:"w",x:8,finish:"timber",widthM:2}),slab({id:"v",x:11,finish:"vinyl"})];
 assert.deepEqual(readSlabs(slabs),slabs);
 assert.deepEqual(slabFinishAreas(slabs,"ground"),{tile:9,carpet:9,timber:6,vinyl:9});
 const rows=draftAssembly({walls:[],ceilings:[]},STUDY_PROFILE,undefined,0,undefined,slabFinishAreas(slabs,"ground"));
 for(const f of ["tile","carpet","timber","vinyl"])assert.ok(rows.some(r=>r.id==="independent-slab-finish-"+f));
 const scene=new THREE.Scene(),view=createIndependentSlabs(scene);view.update(slabs,"ground");
 assert.ok(scene.children[0].children.every(m=>m.children.length===1&&m.children[0].material.map));view.dispose();
});
test("the automatic fence follows an irregular stepped outline exactly and falls back to a hull for detached pieces",()=>{
 const L=rectUnionOutline([{minX:0,maxX:10,minZ:0,maxZ:4},{minX:0,maxX:4,minZ:4,maxZ:10}]);
 assert.equal(L.length,6);assert.equal(Math.abs(L.reduce((n,a,i)=>{const b=L[(i+1)%L.length];return n+a[0]*b[1]-b[0]*a[1];},0)/2),64);
 assert.equal(rectUnionOutline([{minX:0,maxX:1,minZ:0,maxZ:1},{minX:5,maxX:6,minZ:0,maxZ:1}]),null);
 const far=slab({id:"far",x:40,z:40,widthM:3,depthM:3});
 const hull=fallbackSiteBounds({minX:0,maxX:10,minZ:0,maxZ:8},[far]);
 assert.ok(validSiteBounds(hull));
 const inside=(p,poly)=>{let c=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){const [xi,zi]=poly[i],[xj,zj]=poly[j];if(zi>p[1]!==zj>p[1]&&p[0]<(xj-xi)*(p[1]-zi)/(zj-zi)+xi)c=!c;}return c;};
 for(const p of [[0,0],[10,8],[43,43],[40,40],[10,0],[0,8]])assert.ok(inside(p,hull.verticesXZ),"inside "+p);
});
test("automatic fence settings persist through draft save and restore",()=>{
 const scene={scope:{workspaceId:"w",projectId:"p",documentId:"d",revisionId:"r",snapshotId:"s",sourceSha256:"f".repeat(64),modelRevision:1},objects:[{levelId:"ground"}]};
 const autoFence={enabled:false,offsetM:4.2,fence:{style:"block",heightM:1.5,color:"#123456"}};
 const document=JSON.parse(saveVrReview(scene,{walls:[],ceilings:[],history:[],future:[]},null,{bounds:null,fence:DEFAULT_FENCE,autoFence}));
 assert.deepEqual(document.site.autoFence,autoFence);
 assert.deepEqual(restoreVrReview(scene,document).site.autoFence,autoFence);
 assert.equal("autoFence" in restoreVrReview(scene,{...document,site:{bounds:null,fence:DEFAULT_FENCE}}).site,false);
 assert.throws(()=>restoreVrReview(scene,{...document,site:{...document.site,autoFence:{...autoFence,offsetM:0}}}));
});
test("flight speed follows walk speed; stick press returns to the floor; descent stops above the roof",()=>{
 assert.equal(flightSpeed(.6),.75);assert.equal(flightSpeed(1.2),1.5);assert.equal(flightSpeed(2),2.5);assert.equal(flightSpeed(NaN),1.5);
 const pad=pressed=>({targetRayMode:"tracked-pointer",gamepad:{mapping:"xr-standard",axes:[0,0,0,0],buttons:[null,null,null,{pressed}]}});
 assert.equal(thumbstickPressed(pad(true)),true);assert.equal(thumbstickPressed(pad(false)),false);
 assert.equal(thumbstickPressed({...pad(true),gamepad:{...pad(true).gamepad,mapping:""}}),false);
 assert.equal(groundReturnDelta(6.5),-6.5);assert.equal(groundReturnDelta(0),0);
 const wallTop=2.7,headY=9,lift=7.4;
 close(descentFloorLift(lift,headY,wallTop,true),lift-(headY-(wallTop+WALL_TOP_CLEARANCE_M)));
 let l=lift,h=headY;for(let i=0;i<1000;i++){const dy=verticalFlightStep(-1,l,wallTop,1.5,.05,descentFloorLift(l,h,wallTop,true));l+=dy;h+=dy;}
 close(h,wallTop+WALL_TOP_CLEARANCE_M);
 assert.equal(descentFloorLift(lift,headY,wallTop,false),0);
});
