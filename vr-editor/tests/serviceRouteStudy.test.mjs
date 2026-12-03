import test from "node:test";
import assert from "node:assert/strict";
import {fixtureServiceObstacles,serviceSegmentBlocked,readServiceConnections,serviceRouteStudy} from "../src/serviceRouteStudy.ts";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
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

const fixture=(overrides={})=>{
 const item=ITEM_CATALOGUE.find(i=>i.visual.kind==="fixture"&&i.targets.includes("floor"));
 assert.ok(item,"a floor fixture must exist in the catalogue");
 return {id:"fixture-obstacle",itemId:item.id,target:"floor",point:[1.5,0,0],turn:0,fixtureSize:{widthM:.6,heightM:2,depthM:1},...overrides};
};
test("real floor fixture creates exclusion volume and both electrical and water routes avoid it",()=>{
 const obstacles=fixtureServiceObstacles([fixture()]);
 assert.equal(obstacles.length,1);
 assert.deepEqual(obstacles[0].min,[1.2,0,-.5]);
 assert.deepEqual(obstacles[0].max,[1.8,2,.5]);
 const result=serviceRouteStudy(items,links.slice(0,2),obstacles);
 assert.deepEqual(result.unresolved,[]);
 assert.equal(result.routes.length,2);
 for(const route of result.routes){
  assert.ok(route.lengthM>(route.kind==="electrical"?3:4));
  assert.ok(route.points.length>2);
  for(let i=1;i<route.points.length;i++)assert.equal(serviceSegmentBlocked(route.points[i-1],route.points[i],obstacles),false);
  assert.equal(result.lengths[route.kind],route.lengthM);
 }
});
test("fixture rotation, resizing and relocation update obstacle geometry and restore unobstructed lengths",()=>{
 const rotated=fixtureServiceObstacles([fixture({rotationDeg:90})])[0];
 assert.ok(Math.abs(rotated.min[0]-1)<1e-9);
 assert.ok(Math.abs(rotated.max[2]-.3)<1e-9);
 const resized=fixtureServiceObstacles([fixture({fixtureSize:{widthM:1,heightM:2,depthM:2}})])[0];
 assert.equal(resized.min[0],1);
 assert.equal(resized.max[2],1);
 const moved=fixtureServiceObstacles([fixture({point:[1.5,0,4]})]);
 assert.equal(serviceRouteStudy(items,links.slice(0,2),moved).lengths.electrical,3);
 assert.equal(serviceRouteStudy(items,links.slice(0,2),moved).lengths.water,4);
 assert.deepEqual(fixtureServiceObstacles([fixture({target:"wall"}),fixture({fixtureSize:{widthM:NaN,heightM:2,depthM:1}})]),[]);
});
test("blocked electrical route is unresolved rather than counted as straight through a solid",()=>{
 const obstacles=[{min:[-.1,0,-.1],max:[.1,2,.1]}];
 const result=serviceRouteStudy(items,[links[0]],obstacles);
 assert.deepEqual(result.unresolved,["e"]);
 assert.equal(result.routes.length,0);
 assert.equal(result.lengths.electrical,null);
});
test("drainage detour preserves downhill fall and rejects an insufficient design gradient",()=>{
 const drainItems=[p("waste1","plumbing-rough-in-waste-1",[0,1,0]),p("waste2","plumbing-rough-in-floor-waste-1",[5,.5,0])];
 const obstacles=fixtureServiceObstacles([fixture()]);
 const result=serviceRouteStudy(drainItems,[{...links[2],spec:{minimumFallPct:5}}],obstacles);
 assert.deepEqual(result.unresolved,[]);
 assert.ok(result.routes[0].fallPct>=5);
 assert.ok(result.routes[0].points.length>2);
 for(let i=1;i<result.routes[0].points.length;i++){
  const points=result.routes[0].points;
  assert.ok(points[i][1]<=points[i-1][1]+1e-8);
  assert.equal(serviceSegmentBlocked(points[i-1],points[i],obstacles),false);
 }
 const steep=serviceRouteStudy(drainItems,[{...links[2],spec:{minimumFallPct:10}}],obstacles);
 assert.deepEqual(steep.unresolved,["d"]);
 assert.equal(steep.lengths.drainage,null);
 const uphill=[drainItems[1],drainItems[0]].map((entry,i)=>({...entry,id:i?"waste2":"waste1"}));
 assert.deepEqual(serviceRouteStudy(uphill,[links[2]]).unresolved,["d"]);
});
