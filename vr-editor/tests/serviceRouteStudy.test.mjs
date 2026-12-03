import test from "node:test";
import assert from "node:assert/strict";
import {readServiceConnections,serviceRouteStudy} from "../src/serviceRouteStudy.ts";
const p=(id,itemId,point)=>({id,itemId,point});
const links=[{id:"e",kind:"electrical",from:"board",to:"outlet"},{id:"w",kind:"water",from:"water1",to:"water2"},{id:"d",kind:"drainage",from:"waste1",to:"waste2"}];
const items=[p("board","electrical-rough-in-board-1",[0,1,0]),p("outlet","electrical-rough-in-outlet-1",[3,1,0]),p("water1","plumbing-rough-in-cold-hot-1",[0,1,0]),p("water2","plumbing-rough-in-supply-1",[4,1,0]),p("waste1","plumbing-rough-in-waste-1",[0,0,0]),p("waste2","plumbing-rough-in-floor-waste-1",[5,0,0])];
test("explicit links survive JSON persistence and recompute all service lengths after movement",()=>{
 const saved=readServiceConnections(JSON.parse(JSON.stringify(links)));
 assert.deepEqual(saved,links);
 assert.deepEqual(serviceRouteStudy(items,saved).lengths,{electrical:3,water:4,drainage:5});
 const moved=items.map((p,i)=>i%2?{...p,point:[p.point[0]+2,p.point[1],p.point[2]]}:p);
 const after=serviceRouteStudy(moved,saved);
 assert.deepEqual(after.lengths,{electrical:5,water:6,drainage:7});
 assert.deepEqual(after.routes[0].points[1],[5,1,0]);
});
test("missing endpoints and incompatible trade links remain unresolved",()=>{
 assert.equal(serviceRouteStudy(items.filter(p=>p.id!=="outlet"),links).lengths.electrical,null);
 assert.equal(serviceRouteStudy(items,[{...links[0],to:"water2"}]).routes.length,0);
 assert.throws(()=>readServiceConnections([...links,links[0]]));
 assert.throws(()=>readServiceConnections([{...links[0],waypoints:[[Infinity,0,0]]}]));
 assert.deepEqual(readServiceConnections(undefined),[]);
});
