import test from "node:test";
import assert from "node:assert/strict";
import {newAssemblyStudy,evaluateAssemblyStudy,immersiveBudget,budgetHeadline,pricedDesignGeometry} from "../src/vrAssemblyStudy.ts";
import {buildMenuLayout,EMPTY_ITEM_BROWSER} from "../src/catalogueMenu.ts";
import {EMPTY_BUILD} from "../src/buildPlacement.ts";
const w={proposalId:"wall",scopeKey:"scope",levelId:"ground",start:[0,0],end:[4,0],heightM:2.7,openings:[]};
const geometry={walls:[w],ceilings:[]};
const summarize=(g,s)=>immersiveBudget(g,s,evaluateAssemblyStudy(g,s));
test("disabled and missing rates never display a false zero budget",()=>{
 const s=newAssemblyStudy();
 assert.equal(summarize(geometry,s).status,"disabled");
 s.enabled=true;
 const b=summarize(geometry,s);
 assert.equal(b.status,"unpriced");assert.equal(b.total,null);assert.equal(b.material,null);assert.match(budgetHeadline(b),/unpriced/);
 s.inputs.spacingMm="invalid";
 assert.equal(summarize(geometry,s).status,"invalid");
});
test("live geometry and baseline use exactly the same current rates",()=>{
 const s={...newAssemblyStudy(),enabled:true,baseline:geometry,rates:{paint:{material:"25",labour:"10"}}};
 const current={walls:[{...w,end:[8,0]}],ceilings:[]};
 const b=summarize(current,s);
 assert.equal(b.status,"partial");
 assert.ok(b.material>0);assert.ok(b.labour>0);assert.ok(b.delta>0);
 assert.equal(b.total,evaluateAssemblyStudy(current,s).result.total);
 assert.equal(b.delta,b.total-evaluateAssemblyStudy(geometry,s).result.total);
 assert.match(budgetHeadline(b),/^PARTIAL/);
 assert.equal(b.trades.find(t=>t.trade==="Framing").cents,null);
 assert.equal(b.hasBaseline,true);
});
test("explicit zero prices remain distinguishable from missing prices",()=>{
 const s={...newAssemblyStudy(),enabled:true,rates:{paint:{material:"0",labour:"0"}}};
 const b=summarize(geometry,s);
 assert.equal(b.status,"partial");assert.equal(b.total,0);
 assert.equal(b.material,0);assert.equal(b.labour,0);
});
test("selected storey and source scope constrain local budget geometry in both shell modes",()=>{
 const upper={...w,proposalId:"upper",levelId:"upper",end:[8,0]};
 const foreign={...w,proposalId:"foreign",scopeKey:"other"};
 const groundCeiling={proposalId:"ground-ceiling",scopeKey:"scope",levelId:"ground",start:[0,0],end:[2,2],heightM:2.7};
 const upperCeiling={...groundCeiling,proposalId:"upper-ceiling",levelId:"upper",end:[3,2]};
 const input={walls:[w,upper,foreign],ceilings:[groundCeiling,upperCeiling]};
 const slab={id:"ground-slab",levelId:"ground",kind:"garage",x:0,z:0,widthM:2,depthM:3,topM:.01,thicknessMm:100,finish:"broom"};
 const slabs=[slab,{...slab,id:"upper-slab",levelId:"upper",widthM:4},{...slab,id:"slab-only-level",levelId:"terrace"}];
 for(const storeys of [[],[{id:"upper",above:"ground",heightM:2.7,floorDepthM:.3}]]){
  const ground=pricedDesignGeometry(input,"scope","ground","ground",slabs,undefined,storeys);
  const all=pricedDesignGeometry(input,"scope",null,"all",slabs,undefined,storeys);
  assert.deepEqual(ground.walls.map(x=>x.proposalId),["wall"]);
  assert.deepEqual(ground.ceilings.map(x=>x.proposalId),["ground-ceiling"]);
  assert.deepEqual(all.walls.map(x=>x.proposalId),["wall","upper"]);
  for(const followShell of [true,false]){
   const study={...newAssemblyStudy(),enabled:true,followShell};
   const rows=evaluateAssemblyStudy(ground,study).result.rows;
   assert.equal(rows.find(r=>r.id==="studs").quantity,10);
   assert.equal(rows.find(r=>r.id==="ceiling").quantity,1.389);
   assert.equal(rows.find(r=>r.id==="independent-slabs").quantity,.6);
   assert.equal(rows.find(r=>r.id==="independent-slab-finish-broom").quantity,6);
   const allRows=evaluateAssemblyStudy(all,study).result.rows;
   assert.equal(allRows.find(r=>r.id==="independent-slabs").quantity,2.4);
   assert.equal(allRows.find(r=>r.id==="independent-slab-finish-broom").quantity,24);
  }
  const removed=pricedDesignGeometry({...input,independentSlabFinishM2:{broom:99}},"scope","ground","ground",[],undefined,storeys);
  assert.equal(removed.independentSlabFinishM2,undefined);
 }
});
test("headset budget panel exposes same estimate and baseline controls",()=>{
 const s={...newAssemblyStudy(),enabled:true,rates:{paint:{material:"25"}}};
 const b=summarize(geometry,s);
 const q={selectedWall:null,gridM:.05,axis:"auto",nudgeM:.05,pinned:false,help:false,deleteArmed:false,compact:true,budget:b,budgetOpen:true};
 const menu=buildMenuLayout(EMPTY_BUILD,"ground",EMPTY_ITEM_BROWSER,undefined,false,0,"","finished",false,undefined,undefined,q);
 assert.match(menu.title,/LIVE CONSTRUCTION BUDGET/);
 assert.equal(menu.helpLines[0],budgetHeadline(b));
 assert.ok(menu.buttons.some(b=>b.action.action==="budget-baseline"&&!b.disabled));
 assert.ok(menu.buttons.some(b=>b.action.action==="budget-clear"&&b.disabled));
 const flagged={...EMPTY_BUILD,walls:[{...w,openings:[{openingId:"u",openingKind:"door",offsetM:1,widthM:.9,heightM:2,sillHeightM:0,heightUnverified:true}]}]};
 const flaggedMenu=buildMenuLayout(flagged,"ground",EMPTY_ITEM_BROWSER,undefined,false,0,"","finished",false,undefined,undefined,q);
 assert.match(flaggedMenu.note,/unverified opening dimensions/i);
 const closed=buildMenuLayout(EMPTY_BUILD,"ground",EMPTY_ITEM_BROWSER,undefined,false,0,"","finished",false,undefined,undefined,{...q,budgetOpen:false});
 assert.ok(closed.buttons.some(b=>b.action.action==="budget"));
});
