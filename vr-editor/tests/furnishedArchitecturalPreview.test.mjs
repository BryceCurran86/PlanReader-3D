import test from "node:test";import assert from "node:assert/strict";
import {wallCornerJoins} from "../src/wallCornerJoin.ts";
import {displayWallDraft} from "../src/buildScene.ts";
import {previewFixtureOutline,placeReviewFloorFixture,emptyItemDraft} from "../src/itemPlacement.ts";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
const w=(id,start,end,role="internal",openings=[])=>({proposalId:id,scopeKey:"s",levelId:"l",start,end,heightM:2.7,assembly:{profile:role==="external"?"external-timber":"internal-timber",sourceRole:role==="external"?"exterior":"internal",exteriorSide:"left",thicknessMm:90},openings});
test("Bounded imported T junction closes to solid near face but not across an opening",()=>{
 const a=w("a",[2,1.11],[2,3]),b=w("b",[0,1],[4,1]);
 const j=wallCornerJoins([a,b]).get("a").start;
 assert.ok(Math.abs(j.left[1]-1.045)<1e-9);assert.ok(Math.abs(j.right[1]-1.045)<1e-9);
 const opening={openingId:"d",openingKind:"door",offsetM:1.5,widthM:1,heightM:2.1,sillHeightM:0};
 assert.equal(wallCornerJoins([a,{...b,openings:[opening]}]).get("a"),undefined);
 assert.deepEqual(a.start,[2,1.11]);
});
test("Entry door retains independent painted material",()=>{
 const door={openingId:"entry",openingKind:"door",doorMechanism:"swing",offsetM:1,widthM:.93,heightM:2.1,sillHeightM:0,doorLeafWidthM:.87};
 const group=displayWallDraft(w("entry",[0,0],[3,0],"external",[door]));
 const mesh=group.children.find(c=>c.userData.catalogueDoorLeaf==="entry");
 assert.ok(mesh);assert.equal(mesh.material.color.getHex(),0x41474c);assert.equal(mesh.material.map,null);
});
test("Bounded preview outline admits valid furniture but rejects a crossing wall",()=>{
 const walls=[w("1",[0,0],[4,0],"external"),w("2",[4.03,0],[4,4],"external"),w("3",[4,4],[0,4],"external"),w("4",[0,4],[0,0],"external")];
 assert.ok(previewFixtureOutline(walls));
 const item=ITEM_CATALOGUE.find(x=>x.label.startsWith("Back-to-wall toilet"));const hit={target:"floor",hostId:"draft-floor:l",point:[2,.002,2],normal:[0,1,0],side:1},draft=emptyItemDraft("s");
 assert.equal(placeReviewFloorFixture(draft,"s","t",item.id,hit,0,walls).items.length,1);
 assert.equal(placeReviewFloorFixture(draft,"s","t",item.id,hit,0,[...walls,w("partition",[0,2],[4,2])]),draft);
});