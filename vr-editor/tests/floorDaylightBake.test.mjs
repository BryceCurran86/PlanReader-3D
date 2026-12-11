import test from "node:test";import assert from "node:assert/strict";
import {bakeFloorDaylight} from "../src/floorDaylightBake.ts";
import {createCatalogueFixture} from "../src/catalogueFixtures.ts";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
const wall=(id,start,end,exterior,openings=[])=>({proposalId:id,scopeKey:"s",levelId:"l",start,end,heightM:2.7,assembly:{profile:exterior?"external-timber":"internal-timber",sourceRole:exterior?"exterior":"internal",thicknessMm:90,exteriorSide:"right"},openings});
test("Static daylight respects real apertures and opaque partitions",()=>{
 const a=wall("ext",[0,0],[4,0],true,[{openingId:"w",openingKind:"window",offsetM:1,widthM:2,heightM:1.2,sillHeightM:.8}]),b=wall("partition",[0,2],[4,2],false);
 const bounds={minX:0,maxX:4,minZ:0,maxZ:4};const lit=bakeFloorDaylight([a],"s","l",bounds,64),blocked=bakeFloorDaylight([a,b],"s","l",bounds,64);
 const sample=(map,x,z)=>map.image.data[(Math.floor(z*16)*64+Math.floor(x*16))*4];
 assert.ok(sample(lit,2,3)>0);assert.equal(sample(blocked,2,3),0);assert.ok(sample(blocked,2,1)>0);assert.equal(lit.channel,1);
});
test("Dining catalogue provides full physical meshes",()=>{
 for(const shape of ["dining-table","dining-chair"]){const item=ITEM_CATALOGUE.find(i=>i.visual.shape===shape);const result=createCatalogueFixture(item.visual,"floor");assert.ok(result.group.children.length>=5);}
});