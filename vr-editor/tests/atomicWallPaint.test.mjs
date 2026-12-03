import test from "node:test";
import assert from "node:assert/strict";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
import {applyWallPaintBatch,restoreSurfaceFinishes,emptyItemDraft,placeItem,undoItem,redoItem} from "../src/itemPlacement.ts";
const [a,b]=ITEM_CATALOGUE.filter(i=>i.group==="paint"&&i.targets.includes("wall"));
const hit=(id,side=1)=>({hostId:"draft-wall:"+id,target:"wall",point:[1,1,0],normal:[0,0,-side],side});
const allow=()=>true;
test("group paint commits every selected face in one undo and redo",()=>{
 const original=placeItem(emptyItemDraft("scope"),"scope","old",a.id,hit("w1"),0);
 const requests=[{id:"one",hit:hit("w1")},{id:"two",hit:hit("w2")},{id:"three",hit:hit("w2",-1)}];
 const next=applyWallPaintBatch(original,"scope",b.id,requests,allow);
 assert.equal(next.items.length,3);
 assert.ok(next.items.every(p=>p.itemId===b.id));
 assert.equal(next.history.length,original.history.length+1);
 assert.deepEqual(undoItem(next).items,original.items);
 assert.deepEqual(redoItem(undoItem(next)).items,next.items);
 assert.equal(applyWallPaintBatch(next,"scope",b.id,requests,allow),next);
});
test("reject entire batch on duplicate slot, invalid host or failed host validation",()=>{
 const draft=emptyItemDraft("scope");
 const requests=[{id:"one",hit:hit("w1")},{id:"two",hit:hit("w2")}];
 assert.equal(applyWallPaintBatch(draft,"scope",a.id,requests,()=>false),draft);
 assert.equal(applyWallPaintBatch(draft,"scope",a.id,[requests[0],{id:"duplicate",hit:hit("w1")}],allow),draft);
 assert.equal(applyWallPaintBatch(draft,"scope",a.id,[requests[0],{id:"bad",hit:{...hit("w2"),hostId:"wall:source"}}],allow),draft);
});
test("restore only selected face to baseline and preserve opposite face",()=>{
 const base=placeItem(emptyItemDraft("scope"),"scope","original",a.id,hit("w1"),0);
 const changed=applyWallPaintBatch(base,"scope",b.id,[{id:"front",hit:hit("w1")},{id:"back",hit:hit("w1",-1)}],allow);
 const restored=restoreSurfaceFinishes(changed,base,hit("w1"),allow);
 assert.equal(restored.items.find(p=>p.side===1).itemId,a.id);
 assert.equal(restored.items.find(p=>p.side===-1).itemId,b.id);
 assert.deepEqual(undoItem(restored).items,changed.items);
 assert.equal(restoreSurfaceFinishes(changed,base,hit("w1"),()=>false),changed);
 assert.equal(restoreSurfaceFinishes(changed,emptyItemDraft("other"),hit("w1"),allow),changed);
});


import {readFileSync} from "node:fs";
test("multi-select exposes group paint and cannot fall through to individual finish or geometry",()=>{
 const menu=readFileSync(new URL("../src/catalogueMenu.ts",import.meta.url),"utf8");
 const scene=readFileSync(new URL("../src/Scene.tsx",import.meta.url),"utf8");
 assert.match(menu,/label:roofCount\?"Edit selected components":"Paint selected walls",action:questAction\("group-paint"\),disabled:!\(count\|\|roofCount\)/);
 assert.match(menu,/function contextRows\(y:number\)\{if\(quest\?\.multiSelect\)return 0/);
 assert.match(scene,/if\(multiSelect\)finishContext=roofGroupContext\(\)\?\?groupPaintContext\(\)/);
 assert.match(scene,/if\(!groupIds\(\).length\|\|finishGroup!=="paint"\|\|finishContext.hit.target!=="wall"\)/);
});
