import test from "node:test";
import assert from "node:assert/strict";
import {planFittings} from "../src/planFittings.ts";
import {architecturalPlan} from "../src/architecturalPlan.ts";
import {ITEM_CATALOGUE} from "../src/itemCatalogue.ts";
const idOf=re=>ITEM_CATALOGUE.find(i=>re.test(i.id)&&i.visual.kind==="fixture").id;
const floor=(id,itemId,point,turn,fixtureSize)=>({id,itemId,hostId:"draft-floor:ground",target:"floor",point,normal:[0,1,0],side:1,turn,fixtureSize});
const span=(lines,k)=>{const v=lines.flat().map(p=>p[k]);return [Math.min(...v),Math.max(...v)].map(x=>+x.toFixed(3));};
test("a turned bath and the sink on its bench are drawn where they stand",()=>{
 const items=[floor("b",idOf(/bath-1500/),[2,0,3],1,{widthM:1.6,heightM:.56,depthM:.7}),
  floor("k",idOf(/kitchen-island/),[6,0,4],1,{widthM:2.4,heightM:.9,depthM:1}),
  {id:"s",itemId:idOf(/single-bowl-kitchen-sink/),hostId:"worktop:k",target:"worktop",point:[.5,.02,.2],normal:[0,1,0],side:1,turn:0,fixtureSize:{widthM:.6,heightM:.2,depthM:.4}}];
 const [bath,bench,sink]=planFittings(items);
 assert.deepEqual(span(bath.lines,0),[1.65,2.35]);assert.deepEqual(span(bath.lines,1),[2.2,3.8]);
 assert.deepEqual(span(bench.lines,1),[2.8,5.2]);
 assert.deepEqual(span(sink.lines,0),[6,6.4]);assert.deepEqual(span(sink.lines,1),[3.2,3.8]);
 const draw=level=>architecturalPlan({objects:[]},{walls:[]},level,undefined,null,[],[],null,[],false,[bath,bench,sink]).lines.filter(l=>l.kind==="fitting").length;
 assert.ok(draw("ground")>12);assert.equal(draw("upper"),0);
});
