import test from "node:test";
import assert from "node:assert/strict";
import {selectApprovedServiceSize,sizeServiceConnection} from "../src/serviceRouteStudy.ts";
const table=[{size:2.5,capacity:15,maxLengthM:20},{size:4,capacity:20,maxLengthM:40}];
test("select smallest approved capacity that meets demand and route length",()=>{
 assert.equal(selectApprovedServiceSize(12,15,table),2.5);
 assert.equal(selectApprovedServiceSize(12,30,table),4);
 assert.equal(selectApprovedServiceSize(30,30,table),null);
 assert.equal(selectApprovedServiceSize(12,15,[{size:2,capacity:Infinity,maxLengthM:30}]),null);
});
test("sizing preserves circuit and refuses drainage without confirmed fall",()=>{
 const c={id:"a",kind:"electrical",from:"x",to:"y",spec:{circuitId:"C1"}};
 const route={id:"a",kind:"electrical",points:[[0,0,0],[30,0,0]],lengthM:30};
 assert.deepEqual(sizeServiceConnection(c,route,{demand:12,table}).spec,{circuitId:"C1",cableMm2:4});
 assert.equal(sizeServiceConnection({...c,kind:"drainage",spec:{minimumFallPct:2}},{...route,kind:"drainage",fallPct:1},{demand:12,table:[{size:100,capacity:20,maxLengthM:40}]}),null);
});
