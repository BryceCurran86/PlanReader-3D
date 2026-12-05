import test from "node:test";
import {Scene,Raycaster,Vector3} from "three";
import assert from "node:assert/strict";
import {fenceLayout,moveFenceVertex,DEFAULT_FENCE,sitePerimeter,editGateAt,createSiteFence} from "../src/siteFence.ts";
import {readAutoFence,DEFAULT_AUTO_FENCE} from "../src/siteFenceFallback.ts";
import {inspectionTop,inspectionBounds,verticalFlightStep,descentFloorLift} from "../src/vrStationaryNavigation.ts";
import {evaluateAssemblyStudy,newAssemblyStudy} from "../src/vrAssemblyStudy.ts";
const bounds={minX:0,maxX:10,minZ:0,maxZ:8};
const fence={...DEFAULT_FENCE,gates:[{edge:0,center:.5,widthM:3},{edge:1,center:.5,widthM:1}]};
test("gate openings and fencing partition the actual perimeter",()=>{
 const l=fenceLayout(bounds,fence);
 assert.equal(l.gateCount,2);assert.equal(l.unresolved,0);
 assert.equal(l.gateM,4);assert.equal(l.fenceM,32);
 assert.equal(l.gateM+l.fenceM,sitePerimeter(bounds));
 const overlap=fenceLayout(bounds,{...fence,gates:[...fence.gates,{edge:0,center:.5,widthM:2}]});
 assert.equal(overlap.unresolved,1);assert.equal(overlap.gateCount,2);
});
test("manual corners validate without mutating original",()=>{
 const next=moveFenceVertex(bounds,0,[-2,0]);assert.ok(next);
 assert.equal(next.minX,-2);assert.equal(bounds.minX,0);
 assert.equal(moveFenceVertex(bounds,0,[10,8]),null);
 const auto=readAutoFence({...DEFAULT_AUTO_FENCE,fence});
 assert.deepEqual(auto.fence.gates,fence.gates);
 assert.notEqual(auto.fence.gates,fence.gates);
});
test("live budget subtracts gates from fencing and prices gates separately",()=>{
 const study={...newAssemblyStudy(),enabled:true,rates:{"site-fence-colorbond":{material:"50",labour:"25"},"site-fence-gate":{material:"100",labour:"50"}}};
 const result=evaluateAssemblyStudy({walls:[],ceilings:[],siteFence:{bounds,fence,source:"user"}},study).result;
 assert.ok(result);
 assert.equal(result.rows.find(r=>r.id==="site-fence-colorbond").quantity,32);
 assert.equal(result.rows.find(r=>r.id==="site-fence-gate").quantity,2);
});
test("roof ridge controls flight clearance and site bounds expand safely",()=>{
 const top=inspectionTop(2.7,[[0,6,0],[2,4,1]]);assert.equal(top,6);
 assert.equal(descentFloorLift(6,7.6,top,true),4.7);
 assert.equal(verticalFlightStep(-1,4.7,top,2,.05,4.7),0);
 assert.deepEqual(inspectionBounds(bounds,{minX:-8,maxX:20,minZ:-5,maxZ:12}),{minX:-9,maxX:21,minZ:-6,maxZ:13});
});

test("aimed gate placement moves across edges, rejects corners and overlapping gates",()=>{
 const empty={...DEFAULT_FENCE};
 const a=editGateAt(bounds,empty,0,[5,0],3);assert.ok(a);
 assert.equal(a.gates[0].center,.5);
 assert.equal(editGateAt(bounds,a,0,[5.5,0],1),null);
 assert.equal(editGateAt(bounds,a,0,[.1,0],1),null);
 const b=editGateAt(bounds,a,1,[10,4],3,0);assert.ok(b);
 assert.equal(b.gates[0].edge,1);assert.equal(a.gates[0].edge,0);
 assert.equal(fenceLayout(bounds,b).fenceM,33);
});
test("rendered gate and panel expose the correct geometry identity to controller picking",()=>{
 const scene=new Scene(),view=createSiteFence(scene);
 try{
  view.update(bounds,fence,true);
  const ray=new Raycaster(new Vector3(5,.8,-2),new Vector3(0,0,1));
  const gate=view.pick(ray);assert.equal(gate.edge,0);assert.equal(gate.gateIndex,0);
  ray.set(new Vector3(1,.8,-2),new Vector3(0,0,1));
  const panel=view.pick(ray);assert.equal(panel.edge,0);assert.equal(panel.gateIndex,undefined);
  view.update(bounds,fence,false);assert.equal(view.pick(ray),null);
 }finally{view.dispose();}
});
