import test from "node:test";import assert from "node:assert/strict";
import * as THREE from "three";
import {fitFurnitureTemplate,furnitureAssetId} from "../src/photographicFurniture.ts";
import {placeRoomReviewFixture,placeRoomReviewWallFixture,emptyItemDraft} from "../src/itemPlacement.ts";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
const wall=(id,a,b,openings=[])=>({proposalId:id,scopeKey:"s",levelId:"l",start:a,end:b,heightM:2.7,assembly:{profile:"external-timber",sourceRole:"exterior",exteriorSide:"left",thicknessMm:140},openings});
const walls=[wall("a",[0,0],[4,0]),wall("b",[4,0],[4,4]),wall("c",[4,4],[0,4]),wall("d",[0,4],[0,0])];
const room={proposalId:"r",scopeKey:"s",levelId:"l",start:[.07,.07],end:[3.93,3.93],heightM:2.7,polygon:[[.07,.07],[3.93,.07],[3.93,3.93],[.07,3.93]]};
const toilet=ITEM_CATALOGUE.find(i=>i.label.startsWith("Back-to-wall toilet")&&i.label.endsWith("White"));
const hit=(x,z)=>({target:"floor",hostId:"draft-floor:l",point:[x,.007,z],normal:[0,1,0],side:1});
test("Room placement vetoes partial room overlap, wall thickness and known door sweep",()=>{
 const d=emptyItemDraft("s");
 assert.equal(placeRoomReviewFixture(d,"s","t",toilet.id,hit(2,2),0,walls,room).items.length,1);
 assert.equal(placeRoomReviewFixture(d,"s","t",toilet.id,hit(.20,2),0,walls,room),d);
 const door={openingId:"op",openingKind:"door",doorMechanism:"swing",offsetM:1,widthM:.9,heightM:2.1,sillHeightM:0,doorHingeEnd:"start",doorSwingSide:"left"};
 const ww=[{...walls[0],openings:[door]},...walls.slice(1)];
 assert.equal(placeRoomReviewFixture(d,"s","t",toilet.id,hit(1.5,.80),0,ww,room,{doorClearance:.15}),d);
 assert.equal(placeRoomReviewFixture(d,"s","t",toilet.id,hit(2,2),0,walls,{...room,scopeKey:"foreign"}),d);
});
test("Wall mounted shower fittings anchor on correct side and reject window overlap",()=>{
 const d=emptyItemDraft("s"),i=ITEM_CATALOGUE.find(i=>i.label.startsWith("Overhead shower rose")&&i.label.endsWith("Chrome"));
 assert.equal(placeRoomReviewWallFixture(d,"s","rose",i.id,walls[0],room,2,2,-1).items.length,1);
 assert.equal(placeRoomReviewWallFixture(d,"s","rose",i.id,walls[0],room,2,2,1),d);
 const window={openingId:"w",openingKind:"window",offsetM:1,widthM:2,heightM:1.2,sillHeightM:1};
 assert.equal(placeRoomReviewWallFixture(d,"s","rose",i.id,{...walls[0],openings:[window]},room,2,2,-1),d);
});
test("Photographic furniture preserves semantic footprint, floor anchor and shared geometry",()=>{
 const group=new THREE.Group(),mesh=new THREE.Mesh(new THREE.BoxGeometry(2,1,1),new THREE.MeshStandardMaterial());mesh.position.set(5,2,3);group.add(mesh);
 const copy=fitFurnitureTemplate(group,1.8,.76,.9),bounds=new THREE.Box3().setFromObject(copy),size=bounds.getSize(new THREE.Vector3());
 assert.ok(Math.abs(bounds.min.y)<1e-7);assert.ok(Math.abs(size.x-1.8)<1e-7&&Math.abs(size.y-.76)<1e-7&&Math.abs(size.z-.9)<1e-7);
 const child=copy.children[0].children[0];assert.equal(child.geometry,mesh.geometry);assert.equal(child.userData.sharedFurnitureAsset,true);
 assert.equal(furnitureAssetId("furniture-dining-chair-linen"),"dining_chair_02");
 assert.equal(furnitureAssetId("furniture-queen-bed-linen"),null);
});
