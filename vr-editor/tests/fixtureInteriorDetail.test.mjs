import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {createCatalogueFixture,toggleCabinetFront} from "../src/catalogueFixtures.ts";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
function fixture(shape){
 const entry=ITEM_CATALOGUE.find(i=>i.visual.kind==="fixture"&&i.visual.shape===shape);
 assert.ok(entry,shape);return createCatalogueFixture(entry.visual,entry.targets[0]).group;
}
function named(group,name){return group.getObjectByName(name);}
function dispose(group){const gs=new Set(),ms=new Set();group.traverse(n=>{if(n instanceof THREE.Mesh){gs.add(n.geometry);for(const m of Array.isArray(n.material)?n.material:[n.material])ms.add(m);}});gs.forEach(g=>g.dispose());ms.forEach(m=>m.dispose());}
test("cabinet fronts expose a hollow carcass, stationary shelf and actual drawer sides",()=>{
 const cabinet=fixture("bench");
 const carcass=named(cabinet,"Cabinet carcass"),front=named(cabinet,"Operable cabinet door");
 assert.ok(carcass&&front&&carcass.userData.detailParts.includes("Interior shelf")&&carcass.userData.detailParts.includes("Cabinet back panel"));
 assert.ok(carcass.geometry.attributes.position.count>100,"carcass retains actual panel geometry");
 const before=carcass.position.clone();assert.ok(toggleCabinetFront(front));assert.notEqual(front.rotation.y,0);assert.ok(carcass.position.equals(before));
 const item=ITEM_CATALOGUE.find(i=>i.visual.kind==="fixture"&&i.visual.shape==="cabinet"&&i.visual.count===3&&i.visual.heightM<1.3);
 assert.ok(item);const drawers=createCatalogueFixture(item.visual,"floor").group;
 assert.ok(named(drawers,"Drawer side")&&named(drawers,"Drawer back")&&named(drawers,"Drawer bottom"));
 assert.ok(toggleCabinetFront(named(drawers,"Operable drawer")));dispose(cabinet);dispose(drawers);
});
test("appliances, sanitary fittings, taps and electrical fixtures have distinct actual meshes",()=>{
 for(const [shape,name] of [["oven","Oven display"],["fridge","Appliance control fascia"],["dishwasher","Appliance status display"],["cooktop","Cooktop touch control"],["toilet","Seat hinge cover"],["gooseneck","Tap aerator"],["switch","Switch rocker"],["alarm","Alarm ventilation slot"],["downlight","Downlight bezel"]]){
  const g=fixture(shape);assert.ok(named(g,name)||g.children.some(n=>n.userData.detailParts?.includes(name)),shape+" "+name);
  let meshes=0;g.traverse(n=>{if(n instanceof THREE.Mesh){meshes++;assert.ok([...n.geometry.attributes.position.array].every(Number.isFinite));}});
  assert.ok(meshes<100,shape+" bounded geometry");dispose(g);
 }
});
