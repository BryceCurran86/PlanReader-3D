import test from 'node:test';
import assert from 'node:assert/strict';
import {validCeilingFeatures,ceilingFeatureVertices,ceilingSurfaceArea,ceilingFeatureReturnArea,ceilingFinishAreas} from '../src/ceilingFeatures.ts';
const base={start:[0,0],end:[6,4],heightM:2.4};
const feature={id:'finish',u0:.25,u1:.75,v0:.25,v1:.75,offsetM:0,finish:'timber'};
test('coplanar finish has its own triangles without adding ceiling area',()=>{
 const c={...base,features:[feature]},ranges=[];
 assert.equal(validCeilingFeatures(c),true);
 ceilingFeatureVertices(c,ranges);
 assert.equal(ranges.length,1);
 assert.equal(ranges[0].count,6);
 assert.equal(ceilingFeatureReturnArea(c),0);
 assert.ok(Math.abs(ceilingSurfaceArea(c)-24)<1e-8);
});
test('raked ceiling retains total surface area',()=>{
 const c={...base,profile:{kind:'raked',axis:'x',riseM:1}};
 assert.ok(Math.abs(ceilingSurfaceArea({...c,features:[feature]})-ceilingSurfaceArea(c))<1e-8);
});
test('zero offset requires a finish and cannot request step lighting',()=>{
 for(const patch of [{finish:undefined},{led:true},{offsetM:.01}])
 assert.equal(validCeilingFeatures({...base,features:[{...feature,...patch}]}),false);
});

test('finish quantities conserve base and feature area separately',()=>{
 const c={...base,features:[feature]};
 const a=ceilingFinishAreas(c);
 assert.equal(a.baseAreaM2,18);
 assert.deepEqual(a.features,[{id:'finish',finish:'timber',areaM2:6}]);
 const r={...c,profile:{kind:'raked',axis:'x',riseM:1}};
 const b=ceilingFinishAreas(r);
 assert.ok(Math.abs(b.baseAreaM2+b.features[0].areaM2-ceilingSurfaceArea(r))<1e-8);
});
