import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {importSiteBoundary,siteArea,sitePerimeter,createSiteFence,DEFAULT_FENCE} from "../src/siteFence.ts";
test("registered concave site follows its edges rather than its bounding rectangle",()=>{
 const sha="a".repeat(64),raw={sourceSha256:sha,pageIndex:0,dwellingPageIndex:1,registration:"matched_named_metric_controls_review",status:"review_only",verticesXZ:[[0,0],[20,0],[20,10],[10,10],[10,30],[0,30]]};
 const b=importSiteBoundary(raw,sha);
 assert.equal(siteArea(b),400);assert.equal(sitePerimeter(b),100);
 const scene=new THREE.Scene(),view=createSiteFence(scene);view.update(b,DEFAULT_FENCE,true);
 assert.deepEqual(scene.children[0].children.map(m=>m.geometry.parameters.width),[20,10,10,20,10,30]);
 assert.throws(()=>importSiteBoundary(raw,"b".repeat(64)));
 assert.throws(()=>importSiteBoundary({...raw,verticesXZ:[[0,0],[10,10],[0,10],[10,0]]},sha));
 view.dispose();assert.equal(scene.children.length,0);
});
