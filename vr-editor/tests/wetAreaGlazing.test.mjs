import test from "node:test";import assert from "node:assert/strict";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
import {createCatalogueFixture} from "../src/catalogueFixtures.ts";
for(const [label,panes] of [["Recess shower 1870",3],["Recess shower 1680",3],["Corner shower 900",4]]){
 test(label+" has fixed and hinged safety glass",()=>{
 const i=ITEM_CATALOGUE.find(i=>i.label.startsWith(label)&&i.label.endsWith("White"));assert.ok(i);
 const g=createCatalogueFixture(i.visual,"floor").group;
 const glass=g.children.filter(p=>p.name==="Fixed shower glass"||p.name==="Shower hinged glass door (closed)");
 assert.equal(glass.length,panes);assert.equal(glass.filter(p=>p.name.includes("hinged")).length,1);
 assert.ok(glass.every(p=>p.material.transparent&&!p.castShadow));
 if(label.startsWith("Corner"))assert.ok(glass.some(p=>Math.abs(p.rotation.y-Math.PI/2)<.001)&&glass.some(p=>p.rotation.y===0));
 });
}
