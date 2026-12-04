import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import {createOpeningStyle} from "../src/extensionGeometry.ts";
test("window treatment finish override reaches draped fabric and blind slats",()=>{
 for(const style of ["curtain","sheer","roller","roman","venetian","vertical","shutter"]){
  const root=createOpeningStyle({kind:"opening-style",type:"covering",style,color:0xeeeeee},1.8,1.4,0x615449);
  assert.ok(root.getObjectByName("Wall mounting bracket"),style);
  assert.ok(root.getObjectByName("Head rail end cap"),style);
  const cloth=root.getObjectByName("Pleated fabric panel")??root.getObjectByName("Roller blind fabric")??root.getObjectByName("Vertical blind vanes")??root.getObjectByName("Horizontal blind slats");
  assert.equal(cloth.material.color.getHex(),0x615449,style);
  if(style==="curtain"||style==="sheer")assert.ok(root.getObjectByName("Weighted fabric hem"));
  else if(style==="shutter")assert.ok(root.getObjectByName("Shutter side stile"));
  else assert.ok(root.getObjectByName("Blind operating wand"));
  const geometries=new Set(),materials=new Set();root.traverse(n=>{if(n instanceof THREE.Mesh){geometries.add(n.geometry);materials.add(n.material);assert.ok([...n.geometry.attributes.position.array].every(Number.isFinite));}});
  assert.ok(geometries.size<20);geometries.forEach(g=>g.dispose());materials.forEach(m=>m.dispose());
 }
});
