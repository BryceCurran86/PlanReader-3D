import test from "node:test";
import assert from "node:assert/strict";
import {openingAccessories,accessoryQuantities,accessorySurface} from "../src/openingAccessoryGeometry.ts";
import {openingAccessoryVisual} from "../src/openingAccessoryVisual.ts";
const wall={proposalId:"w",scopeKey:"s",levelId:"g",start:[0,0],end:[5,0],heightM:2.6};
const door={openingId:"d",openingKind:"door",offsetM:1,widthM:.9,heightM:2.04,sillHeightM:0};
test("swing fittings are measured and rendered by the same rows",()=>{const rows=openingAccessories(wall,door),meshes=openingAccessoryVisual(wall,door);assert.equal(meshes.reduce((n,m)=>n+m.count,0),rows.length);assert.ok(meshes.some(m=>m.name==="Door jamb stops"&&m.userData.accessoryKind==="stop"));assert.equal(rows.filter(r=>r.kind==="hinge").length,6);assert.equal(rows.filter(r=>r.kind==="stop").length,3);assert.ok(accessoryQuantities(wall,door).find(r=>r.kind==="stop").paintable);});
test("sliding tracks and window seals",()=>{assert.equal(openingAccessories(wall,{...door,doorMechanism:"wide-stacker"}).filter(r=>r.kind==="track").length,8);const w={...door,openingKind:"window",widthM:1.5,heightM:1,sillHeightM:1};assert.equal(openingAccessories(wall,w).filter(r=>r.kind==="seal").length,4);assert.equal(openingAccessories(wall,w).filter(r=>r.kind==="bead").length,8);assert.ok(accessoryQuantities(wall,w).every(r=>!r.paintable));});
test("contact face excluded and passage empty",()=>{assert.equal(accessorySurface({sx:1,sy:2,sz:3,contact:"x"}),16);assert.deepEqual(openingAccessories(wall,{...door,openingKind:"passage"}),[]);});
