import test from "node:test";
import assert from "node:assert/strict";
import {newAssemblyStudy,evaluateAssemblyStudy,pricedDesignGeometry} from "../src/vrAssemblyStudy.ts";
import {localBuildingShell, DEFAULT_SHELL} from "../src/connectedDraftShell.ts";
import {EMPTY_BUILD,STARTING_SIZES,updateBuild} from "../src/buildPlacement.ts";
const geometry=(area,roof,volume)=>({walls:[],ceilings:[],shellMetrics:{floorM2:area,roofM2:roof,slabM3:volume,ceilingM2:area}});
const quantity=(r,id)=>r.rows.find(row=>row.id===id).quantity;
test("shell quantities update live and baseline retains its own dimensions",()=>{
 const base=geometry(80,86,8),next=geometry(100,108,10);
 const study={...newAssemblyStudy(),enabled:true,baseline:base,gst:"0",rates:{floor:{material:"0",labour:"10"}}};
 const e=evaluateAssemblyStudy(next,study);
 assert.equal(e.error,"");
 assert.equal(quantity(e.result,"floor"),100);
 assert.equal(quantity(e.result,"roof"),108);
 assert.equal(quantity(e.result,"slab"),10);
 assert.equal(quantity(e.prior,"floor"),80);
 assert.equal(e.result.total-e.prior.total,20000);
 assert.equal(quantity(e.result,"ceiling"),Math.round(100/2.88*1000)/1000);
});
test("manual override and missing shell do not fabricate floor or roof",()=>{
 const study={...newAssemblyStudy(),enabled:true,followShell:false};
 const e=evaluateAssemblyStudy(geometry(100,108,10),study);
 assert.equal(quantity(e.result,"floor"),null);
 assert.equal(quantity(e.result,"roof"),null);
 const missing=evaluateAssemblyStudy({walls:[],ceilings:[]},{...study,followShell:true});
 assert.equal(quantity(missing.result,"slab"),null);
});
test("explicit ceilings are not double counted with generated shell ceiling",()=>{
 const g={...geometry(100,108,10),ceilings:[{start:[0,0],end:[5,4]}]};
 const e=evaluateAssemblyStudy(g,{...newAssemblyStudy(),enabled:true});
 assert.equal(quantity(e.result,"ceiling"),Math.round(20/2.88*1000)/1000);
});

test("roof-only and slab-only models keep the rest of the live estimate valid",()=>{
 const points=[[0,0],[10,0],[10,8],[0,8]];
 const walls=points.map((start,i)=>({start,end:points[(i+1)%4],heightM:2.7,scopeKey:"local",
  levelId:"ground",proposalId:"wall-"+i,openings:[]}));
 const study={...newAssemblyStudy(),enabled:true};
 const roof=localBuildingShell(walls,[],{...DEFAULT_SHELL,roof:"flat",slabEnabled:false});
 const roofOnly=evaluateAssemblyStudy({walls,ceilings:[],shellMetrics:roof},study);
 assert.equal(roofOnly.error,"");
 assert.equal(quantity(roofOnly.result,"roof"),80);
 assert.equal(quantity(roofOnly.result,"floor"),0);
 assert.equal(quantity(roofOnly.result,"slab"),0);
 assert.equal(roof.ceilingM2,80);
 assert.equal(quantity(roofOnly.result,"ceiling"),Math.round(80/2.88*1000)/1000);

 const slab=localBuildingShell(walls,[],{...DEFAULT_SHELL,slabEnabled:true});
 const slabOnly=evaluateAssemblyStudy({walls,ceilings:[],shellMetrics:slab},study);
 assert.equal(slabOnly.error,"");
 assert.equal(quantity(slabOnly.result,"roof"),0);
 assert.equal(quantity(slabOnly.result,"floor"),80);
 assert.equal(quantity(slabOnly.result,"slab"),8);
 assert.equal(quantity(slabOnly.result,"ceiling"),0);
});

test("independent slab prices update separately from the shell and keep the baseline",()=>{
 const baseline={...geometry(80,86,8),independentSlabM3:1.5};
 const next={...baseline,independentSlabM3:3};
 const study={...newAssemblyStudy(),enabled:true,baseline,gst:"0",
  rates:{"independent-slabs":{material:"0",labour:"40"}}};
 const e=evaluateAssemblyStudy(next,study);
 assert.equal(e.error,"");
 assert.equal(quantity(e.result,"slab"),8);
 assert.equal(quantity(e.result,"independent-slabs"),3);
 assert.equal(quantity(e.prior,"independent-slabs"),1.5);
 assert.equal(e.result.total-e.prior.total,6000);

 const manual=evaluateAssemblyStudy(next,{...study,followShell:false});
 assert.equal(quantity(manual.result,"slab"),null);
 assert.equal(quantity(manual.result,"independent-slabs"),3);
 const removed=evaluateAssemblyStudy({walls:[],ceilings:[],independentSlabM3:0},study);
 assert.equal(removed.result.rows.some(r=>r.id==="independent-slabs"),false);
 assert.equal(removed.result.total-removed.prior.total,-6000);
 assert.match(evaluateAssemblyStudy({...next,independentSlabM3:-1},study).error,/Invalid independent slab volume/);
});

test("one connected wall drag updates floor, ceiling, wall and priced total from the committed geometry",()=>{
 const wall=(id,start,end)=>({proposalId:id,scopeKey:"local",levelId:"ground",start,end,heightM:2.4,openings:[]});
 const walls=[wall("front",[0,0],[4,0]),wall("right",[4,0],[4,3]),wall("back",[4,3],[0,3]),wall("left",[0,3],[0,0])];
 const initial={...EMPTY_BUILD,walls,ceilings:[{proposalId:"c",scopeKey:"local",levelId:"ground",start:[0,0],end:[4,3],heightM:2.4}]};
 const next=updateBuild(initial,{kind:"adjust",previous:walls[0],wall:{...walls[0],start:[0,-1],end:[4,-1]},connected:true,allowTJunctions:true},"local","ground",STARTING_SIZES);
 assert.notEqual(next,initial);
 const price=g=>pricedDesignGeometry(g,"local","ground","ground",[],{...DEFAULT_SHELL,slabEnabled:true});
 const before=price(initial),after=price(next);
 const study={...newAssemblyStudy(),enabled:true,gst:"0",baseline:before,rates:{floor:{material:"0",labour:"10"}}};
 const e=evaluateAssemblyStudy(after,study);
 assert.equal(e.error,"");assert.equal(quantity(e.result,"floor"),16);assert.equal(quantity(e.prior,"floor"),12);
 assert.equal(quantity(e.result,"ceiling"),Math.round(16/2.88*1000)/1000);
 assert.ok(quantity(e.result,"insulation")>quantity(e.prior,"insulation"));
 assert.equal(e.result.total-e.prior.total,4000);
});
