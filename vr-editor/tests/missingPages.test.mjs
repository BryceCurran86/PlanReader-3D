import test from "node:test";
import assert from "node:assert/strict";
import {PAGE_KINDS,accountsFor,isMissing,makePages,numberedOpenings,pageStates,pagesDocument} from "../src/missingPages.ts";
import {ceilingHeightAt,elevation,houseOf,roofGaps,section,sheetEdges} from "../src/missingPageViews.ts";

const scopeKey="scope",levelId="level-1",out={profile:"external-timber",thicknessMm:140,exteriorSide:"right",sourceRole:"exterior"},inn={profile:"internal-timber",thicknessMm:90,exteriorSide:"left"};
const wall=(proposalId,start,end,openings=[],assembly=out)=>({proposalId,scopeKey,levelId,start,end,heightM:2.4,assembly,openings});
const window=(openingId,offsetM,widthM=1.8)=>({openingId,openingKind:"window",offsetM,widthM,heightM:1.2,sillHeightM:.9,glassFinish:"clear"});
const door=(openingId,offsetM,more={})=>({openingId,openingKind:"door",offsetM,widthM:.87,heightM:2.1,sillHeightM:0,doorMechanism:"swing",doorHingeEnd:"start",doorSwingSide:"left",...more});
const walls=()=>[wall("front",[0,0],[10,0],[window("w-front",1)]),wall("right",[10,0],[10,8]),wall("back",[10,8],[0,8],[window("w-back",2),door("d-back",6)]),wall("left",[0,8],[0,0]),wall("mid",[5,0],[5,8],[door("d-mid",3)],inn)];
const room=(id,start,end,more={})=>({proposalId:id,scopeKey,levelId,start,end,polygon:[start,[end[0],start[1]],end,[start[0],end[1]]],heightM:2.4,previewFloorFinish:"tiles",...more});
const gable={id:"roof-a",levelId,kind:"hip",x:-.5,z:-.5,y:2.4,width:11,depth:9,pitch:22.5,ridge:"x"};
const options={overhangM:.3,fasciaM:.17,gutterWidthM:.13,gutterDepthM:.14,materials:{},sections:[gable]};
const reference=()=>({storeys:[{page:3,rooms:{"design-ceiling-001":["BED 1",38],"design-ceiling-002":["LIVING",38]},
 openings:{"w-front":["window",1800,1200,["BED 1"]],"w-back":["window",1800,1200,["LIVING"]],"d-back":["door",870,2100,["LIVING"]],"d-mid":["door",870,2100,["BED 1","LIVING"]]},lines:{}}]});
const note=(more={})=>({pages:[{page:1,title:"COVER SHEET",kinds:["register"]},{page:3,title:"FLOOR PLAN",kinds:["floor_plan"]},{page:4,title:"WINDOW SCHEDULE",kinds:["schedule"]}],
 sizesNotRead:[{}],wallHeightRead:true,slabThicknessRead:true,roofRead:true,unhostedOpenings:0,servicesNotPlaced:0,fixturesOutsideHouse:0,doorsCoveredOver:0,...more});
const house=(more={})=>({scene:{objects:[{objectId:"x",levelId}],scope:{workspaceId:"w"}},build:{tool:null,start:null,history:[],walls:walls(),ceilings:[room("design-ceiling-001",[.07,.07],[4.95,7.93]),room("design-ceiling-002",[5.05,.07],[9.93,7.93])]},
 shell:{roof:"off",pitchDeg:22.5,slabMm:100,slabEnabled:true,roofOptions:options},slabs:[],items:[],reference:reference(),note:note(),name:"Test <house> & co",...more});
const state=(h,kind,ok=new Set())=>pageStates(h,ok).find(s=>s.kind===kind);

test("only the pages the plan set lacks are called missing, and nothing is called missing when its pages were not kept",()=>{
 const missing=h=>pageStates(h,new Set()).filter(isMissing).map(s=>s.kind);
 assert.deepEqual(missing(house()),["elevation","section","roof","slab","ceiling","electrical","finishes"]);
 assert.deepEqual(missing(house({note:{...note(),pages:[{page:1,title:"SCHEDULES",kinds:["schedule"]}]}})),["floor","elevation","section","roof","slab","ceiling","electrical"]);
 assert.deepEqual(missing(house({note:{...note(),pages:null}})),[]);
 assert.deepEqual(missing(house({note:null})),[]);
});

test("a house with everything accounted for makes every page but the electrical one",()=>{
 const h=house(),ready=pageStates(h,new Set()).filter(s=>s.ready).map(s=>s.kind);
 assert.deepEqual(ready,PAGE_KINDS.filter(k=>k!=="electrical"));
 const pages=makePages(ready,h,new Set(),"1 January 2027");
 assert.equal(pages.length,9);                                    // four elevations over two sheets
 for(const p of pages){assert.match(p.svg,/MADE FROM THE 3D HOUSE/);assert.match(p.svg,/Test &lt;house&gt; &amp; co/);assert.doesNotMatch(p.svg,/NaN|Infinity|undefined/);}
 assert.equal(pagesDocument(pages,h.name).match(/<svg /g).length,9);
});

test("an opening the take-off has and the house has lost must be confirmed before a page is made",()=>{
 const h=house();h.build.walls[2].openings=h.build.walls[2].openings.filter(o=>o.openingId!=="d-back");
 const s=state(h,"elevation");
 assert.equal(s.ready,false);assert.equal(s.confirm.length,1);assert.match(s.confirm[0].text,/door 870 mm wide at LIVING is in the take-off but not in the 3D house/);
 assert.throws(()=>makePages(["elevation"],h,new Set(),"x"),/not ready/);
 const made=makePages(["elevation"],h,new Set(s.confirm.map(c=>c.id)),"x");
 assert.match(made[0].svg,/1 item on this page was not read from the plans and was confirmed by the user/);
});

test("a size nobody printed is asked about, and asked again once it changes",()=>{
 const h=house({note:note({sizesNotRead:[{"w-front":"a standard height of 1,500 mm is used, because the plans print none"}]})}),first=state(h,"openings").confirm;
 assert.equal(first.length,1);assert.match(first[0].text,/W01, the window at BED 1: a standard height/);
 const ok=new Set(first.map(c=>c.id));assert.equal(state(h,"openings",ok).ready,true);
 h.build.walls[0].openings[0].heightM=1.5;assert.equal(state(h,"openings",ok).ready,false);
 assert.equal(state(h,"floor").confirm.length,0);                 // heights are not on a floor plan
});

test("unread roof, wall height, slab and door swing each hold up only the pages that show them",()=>{
 const h=house({note:note({roofRead:false,wallHeightRead:false,slabThicknessRead:false})});h.build.walls[4].openings[0].doorSwingUnverified=true;
 const asks=k=>accountsFor(k,h).confirm.map(c=>c.id.split(":")[0]);
 assert.deepEqual(asks("elevation"),["wall-height","roof"]);assert.deepEqual(asks("section"),["wall-height","roof","slab"]);
 assert.deepEqual(asks("roof"),["roof"]);assert.deepEqual(asks("slab"),["slab"]);assert.deepEqual(asks("floor"),["swing"]);assert.deepEqual(asks("openings"),[]);
});

test("what cannot be drawn cannot be ticked away",()=>{
 const none=house();none.shell={...none.shell,roofOptions:undefined};
 for(const k of ["elevation","section","roof"])assert.match(accountsFor(k,none).stop[0],/no roof yet/);
 assert.match(accountsFor("electrical",house()).stop[0],/No lights or power points/);
 const high=house();high.shell={...high.shell,roofOptions:{...options,sections:[{...gable,y:5}]}};
 assert.match(accountsFor("elevation",high).stop[0],/doesn't sit on the walls/);
 assert.throws(()=>makePages(["elevation"],high,new Set(accountsFor("elevation",high).confirm.map(c=>c.id)),"x"),/not ready/);
 const empty=house();empty.build.walls=[];assert.match(accountsFor("floor",empty).stop[0],/no walls/);
});

test("a gable end left open in the 3D house is not drawn as if it were closed",()=>{
 const h=house();h.shell={...h.shell,roofOptions:{...options,sections:[{...gable,kind:"gable"}]}};
 assert.match(accountsFor("elevation",h).stop[0],/close its gable ends/);
});

test("the plain roof the app puts on by itself is always asked about",()=>{
 const h=house({note:null,reference:null});h.shell={...h.shell,roof:"gable",roofOptions:undefined};
 assert.ok(accountsFor("roof",h).confirm.some(c=>c.id.startsWith("roof:")));
 assert.ok(!accountsFor("roof",house({note:null})).confirm.some(c=>c.id.startsWith("roof:")));
});

test("the electrical page counts what stands in the house against the take-off",()=>{
 const light=id=>({id,itemId:"lights-recessed-downlight-90-mm-white",hostId:"draft-ceiling:design-ceiling-001",target:"ceiling",point:[2,2.4,2],normal:[0,-1,0],side:1,turn:0});
 const h=house({items:[light("a"),light("b")]});h.reference.storeys[0].lines={"electrical.downlight_led":["Downlight",3,"No.","Measured"],"electrical.gpo_power_point":["Power point",null,"No.","Needs review"]};
 const said=accountsFor("electrical",h).confirm.map(c=>c.text).join("\n");
 assert.match(said,/Downlight: the take-off has 3 and the 3D house has 2/);assert.match(said,/could not count this: Power point/);assert.match(said,/no power points or switches/);
});

test("doors and windows are numbered once each and the plan and schedule agree",()=>{
 const h=house(),tags=numberedOpenings(h).map(q=>[q.tag,q.o.openingId]);
 assert.deepEqual(tags,[["W01","w-front"],["D01","d-mid"],["D02","d-back"],["W02","w-back"]]);
 const [floor]=makePages(["floor"],h,new Set(),"x"),[table]=makePages(["openings"],h,new Set(),"x");
 for(const [tag] of tags){assert.ok(floor.svg.includes(`>${tag}<`));assert.ok(table.svg.includes(`>${tag}<`));}
});

test("an elevation is not mirrored, hides the far side and leaves out the joins in a straight wall",()=>{
 const h=house();h.build.walls.splice(0,1,wall("f1",[0,0],[4,0],[window("w-front",1)]),wall("f2",[4,0],[10,0]));
 const model=houseOf([levelId],h.build,h.shell,[]),top=elevation(model,"top"),bottom=elevation(model,"bottom");
 const xs=v=>v.lines.filter(l=>l.kind==="opening").flatMap(l=>[l.a[0],l.b[0]]);
 // seen from the top of the plan, plan right is on the left of the page
 assert.ok(Math.abs(Math.min(...xs(top))-(-2.8))<.06&&Math.abs(Math.max(...xs(top))-(-1))<.06);
 assert.ok(Math.min(...xs(bottom))>2.9&&Math.max(...xs(bottom))<8.1);
 const upright=top.lines.filter(l=>l.kind==="outline"&&Math.abs(l.a[0]-l.b[0])<.01);
 assert.ok(upright.every(l=>Math.abs(l.a[0])<.2||Math.abs(l.a[0]+10)<.2));
});

test("windows in a wall standing up through a lower roof are seen, and hidden when they are behind it",()=>{
 const h=house(),tall=wall("spine",[0,4],[10,4],[{...window("high",2),sillHeightM:3.6,heightM:.4}],inn);tall.heightM=4.4;h.build.walls.push(tall);
 h.shell={...h.shell,roofOptions:{...options,sections:[{...gable,kind:"skillion",depth:4.6,high:"max",pitch:25,layer:1},{...gable,id:"roof-b",kind:"skillion",z:4.1,depth:4.4,pitch:8,high:"min",layer:0}]}};
 const model=houseOf([levelId],h.build,h.shell,[]),high=v=>v.lines.filter(l=>l.kind==="opening"&&l.a[1]>3).length;
 assert.ok(high(elevation(model,"bottom"))>0);assert.equal(high(elevation(model,"top")),0);
});

test("a section shows the true ceiling height where it is cut",()=>{
 const raked=room("r",[0,0],[10,8],{profile:{kind:"raked",axis:"z",riseM:1.6,highSide:"max"}});
 assert.ok(Math.abs(ceilingHeightAt(raked,[5,4])-3.2)<1e-9);
 assert.ok(Math.abs(ceilingHeightAt({...raked,profile:{kind:"vaulted",axis:"z",riseM:1}},[5,4])-3.4)<1e-9);
 const h=house(),cut=section(houseOf([levelId],h.build,h.shell,[]),"x",4);
 assert.ok(cut.texts.filter(t=>t.text==="2400").length===2);
 assert.equal(cut.fills.length>=4,true);                          // two outside walls, the middle one and the slab
});

test("a roof on its walls has no gaps and triangles of one sheet have no edges between them",()=>{
 const h=house();assert.equal(roofGaps(houseOf([levelId],h.build,h.shell,[])).openM,0);
 const square=[[[0,0,0],[2,0,0],[2,0,2]],[[0,0,0],[2,0,2],[0,0,2]]];
 assert.ok(Math.abs(sheetEdges(square).reduce((n,e)=>n+Math.hypot(e.b[0]-e.a[0],e.b[2]-e.a[2]),0)-8)<1e-6);
});

test("the low roof the 3D view adds over a lower storey is never measured on the roof plan",()=>{
 const h=house({note:null}),up=p=>[p[0]*.5,p[1]];
 h.build.walls.push(...walls().slice(0,4).map(w=>({...w,proposalId:"up-"+w.proposalId,levelId:"design-storey-2",openings:[],start:up(w.start),end:up(w.end)})));
 h.build.designStoreys=[{id:"design-storey-2",name:"Storey 2",above:levelId,rise:2.7,floorDepthM:.3,scopeKey}];
 h.shell={...h.shell,roof:"gable",roofOptions:undefined};
 const model=houseOf([levelId],h.build,h.shell,[]),low=model.levels.find(l=>l.id===levelId);
 assert.equal(model.levels.length,2);assert.equal(low.madeUp,true);assert.ok(low.roof.length>0);
 const pages=makePages(["roof"],h,new Set(accountsFor("roof",h).confirm.map(c=>c.id)),"x");
 assert.equal(pages.length,1);assert.match(pages[0].title,/over storey 2/);assert.match(pages[0].svg,/not shown or measured here/);
});
