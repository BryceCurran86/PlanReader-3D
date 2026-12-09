import test from "node:test";import assert from "node:assert/strict";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
import {createCatalogueFixture,toggleCabinetFront} from "../src/catalogueFixtures.ts";
for(const [label,panes] of [["Recess shower 1870",3],["Recess shower 1680",3],["Corner shower 900",4]]){
 test(label+" has fixed and hinged safety glass",()=>{
 const i=ITEM_CATALOGUE.find(i=>i.label.startsWith(label)&&i.label.endsWith("White"));assert.ok(i);
 const g=createCatalogueFixture(i.visual,"floor").group;
 const glass=[];g.traverse(p=>{if(p.name==="Fixed shower glass"||p.name==="Shower hinged glass door (closed)")glass.push(p);});
 assert.equal(glass.length,panes);assert.equal(glass.filter(p=>p.name.includes("hinged")).length,1);
 assert.ok(glass.every(p=>p.material.transparent&&!p.castShadow));
 const leaf=glass.find(p=>p.name.includes("hinged")),hinge=leaf.parent;
 const fixed=glass.find(p=>p.name==="Fixed shower glass"),before=fixed.position.clone();
 assert.equal(toggleCabinetFront(leaf),true);assert.equal(hinge.rotation.y,-Math.PI/2);
 assert.ok(fixed.position.equals(before));assert.equal(toggleCabinetFront(leaf),true);assert.equal(hinge.rotation.y,0);
 if(label.startsWith("Corner"))assert.ok(glass.some(p=>Math.abs(p.rotation.y-Math.PI/2)<.001)&&glass.some(p=>p.rotation.y===0));
 });
}
