import test from "node:test";
import assert from "node:assert/strict";
import {drawnScale,drawnSize,feetAndInches,localLines,locale,readLength,region,say,sayPage,setRegion} from "../src/region.ts";
import {parsePreciseCommand} from "../src/preciseCommands.ts";
import {buildTradeBoqCsv,buildCommercialProposalHtml} from "../src/commercialProposal.ts";
import {AU_COLORBOND_SWATCHES,buildSelectionsScheduleHtml,computeSelectionDeltaAud} from "../src/auFinishSwatches.ts";
test.afterEach(()=>setRegion("AU"));
const proposal=()=>sayPage(buildCommercialProposalHtml({builderName:"B",clientName:"C",projectName:"P",workspaceId:"w",revisionId:"r",windClass:"N2",subtotalExGst:100,gstAmount:20,grandTotalIncGst:120,deltaIncGst:0,taxPercent:20,lines:[{trade:"Wall",quantity:2,unit:"m²",unit_rate:50,line_total:100}],rooms:[{label:"ROBE",areaM2:10,perimeterM:12,heightM:2.7}]}));

test("Australia is shown exactly as before, and anything unknown is Australia",()=>{
 for(const code of ["AU","","XX",null,undefined,{code:"AU",feet:true,rooms:{ROBE:"CLOSET"}}]){
  setRegion(code);
  for(const s of ["Wall 3,400 mm long · 12.5 m²","$1,200 inc GST (AUD)","AS 1684.2","ROBE"])assert.equal(say(s),s);
 }
 assert.equal(locale(),"en-AU");assert.equal(drawnSize(3400.4),"3400");assert.equal(drawnScale(100),"1:100");assert.match(proposal(),/size: A4/);
});
test("sizes, areas, money and rules follow the country",()=>{
 setRegion({code:"US",rooms:{ROBE:"CLOSET"}});
 assert.equal(say("Wall 3810 mm long"),"Wall 12'-6\" long");assert.equal(say("10 m² of 35 × 90 mm"),"107.6 sq ft of 1 3/8\" × 3 9/16\"");
 assert.equal(say("2.4 m, 5 m/s, M10, 3D"),"7.9 ft, 5 m/s, M10, 3D");assert.equal(say("BED 1 / ROBE"),"BED 1 / CLOSET");assert.equal(say("to AS 1684.2"),"to Australian AS 1684.2");
 setRegion("GB");assert.equal(say("$1,200 inc GST (AUD)"),"£1,200 inc VAT (GBP)");assert.equal(say("2700 mm"),"2700 mm");
 setRegion("NZ");assert.equal(say("ABN, AS/NZS 3000, GST"),"NZBN, AS/NZS 3000, GST");
 setRegion({code:"CA",feet:false,taxPercent:13});assert.equal(say("2700 mm + GST"),"2700 mm + GST/HST");assert.equal(region().taxPercent,13);
});
test("a tape's way of writing a size is read back to the same size",()=>{
 for(const mm of [0,6.35,25.4,300,304.8,311.15,2400,2743.2,3810,12345])assert.ok(Math.abs(readLength(feetAndInches(mm),"ft")-mm)<=.8,feetAndInches(mm));
 for(const [typed,mm] of [["12'6\"",3810],["12-6",3810],["12' 6 1/2\"",3822.7],["12 ft 6 in",3810],["12.5'",3810],["150\"",3810],["3810mm",3810],["2.4 m",2400],["6½\"",165.1],["-1'",-304.8]])assert.ok(Math.abs(readLength(typed,"ft")-mm)<.01,typed);
 assert.equal(readLength("8","ft"),2438.4);assert.ok(Math.abs(readLength("8","in")-203.2)<.01);
 for(const bad of ["","abc","12'14\"","1/0","1'2'3"])assert.ok(!Number.isFinite(readLength(bad,"ft"))||bad==="1/0");
});
test("a typed command can be in feet",()=>{
 assert.equal(parsePreciseCommand("set wall length to 14 feet 3 inches").mm,4343);assert.equal(parsePreciseCommand("make this wall 9' high").mm,2743);assert.equal(parsePreciseCommand("Make this wall 2700 mm high").mm,2700);
});
test("priced lines are turned into local units and come to the same money",()=>{
 const lines=[{quantity:10,unit:"m²",unit_rate:20,line_total:200},{quantity:3,unit:"No.",unit_rate:5,line_total:15}];
 setRegion("US");const [a,b]=localLines(lines);
 assert.equal(a.unit,"sq ft");assert.ok(Math.abs(a.quantity*a.unit_rate-200)<1e-9);assert.deepEqual(b,lines[1]);assert.match(buildTradeBoqCsv("P",[a],200,0,200),/Unit Rate \(ex sales tax USD\)/);
});
test("no Australian tax, rules, paper or upgrade price is printed for another country",()=>{
 setRegion("GB");const uk=proposal();
 assert.match(uk,/VAT \(20%\)/);assert.match(uk,/£100\.00/);assert.doesNotMatch(uk,/GST|AUD|AS 4055|Australian/);
 setRegion({code:"US",rooms:{ROBE:"CLOSET"}});const us=proposal();
 assert.match(us,/size: letter/);assert.match(us,/107\.6 sq ft/);assert.match(us,/8'-10 5\/16/);assert.match(us,/CLOSET/);assert.match(us,/margin: 14mm/);
 const roof=AU_COLORBOND_SWATCHES.find(s=>s.deltaAud>0);assert.equal(computeSelectionDeltaAud({roof}),0);
 assert.doesNotMatch(buildSelectionsScheduleHtml({builderName:"",clientName:"",projectName:"",workspaceId:"",selections:{roof},baseTotalIncGst:0}),/Colorbond|GST/);
});
