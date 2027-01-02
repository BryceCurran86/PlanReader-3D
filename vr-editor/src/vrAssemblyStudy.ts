import {localFraming} from "./localFraming.ts";
import {floorFinishTotals} from "./floorFinishRegions.ts";
import {getCatalogueItem} from "./itemCatalogue.ts";
import type {DesignStorey} from "./designStoreys.ts";
import {fenceLayout} from "./siteFence.ts";
import type {ResolvedSiteFence} from "./siteFenceFallback.ts";
import {ceilingFinishAreas} from "./ceilingFeatures.ts";
import {structuralPreviewMetrics,ceilingFramingMetres} from "./constructionFrameVisual.ts";
import type {ServiceStudy} from "./serviceRouteStudy.ts";
import {verandahQuantities,DEFAULT_ROOF_OPTIONS,gableFinishQuantities} from "./roofPresentation.ts";
/** Shared local budget study for desktop and immersive display. No commercial authority. */
import {localBuildingShell,DEFAULT_SHELL} from "./connectedDraftShell.ts";
import type {ShellSettings} from "./connectedDraftShell.ts";
import {slabVolume,slabFinishAreas} from "./independentSlabs.ts";
import type {IndependentSlab,SlabFinishAreas} from "./independentSlabs.ts";
import type {BuildState} from "./buildPlacement.ts";
import {draftAssembly,draftAssemblyCost,STUDY_PROFILE} from "./vrDraftAssembly.ts";
import type {AssemblyProfile,AssemblyRates,ShellStudyMetrics} from "./vrDraftAssembly.ts";

export type StudyGeometry=Pick<BuildState,"walls"|"ceilings"|"floorFinishRegions">&{shellMetrics?:ShellStudyMetrics;independentSlabM3?:number;independentSlabFinishM2?:SlabFinishAreas;serviceLengths?:ServiceStudy["lengths"];siteFence?:ResolvedSiteFence;storeyStudies?:{id:string;geometry:StudyGeometry;suspended:boolean}[]};
/** Use identical scope and level rules for live and captured geometry. */
export function pricedDesignGeometry(build:StudyGeometry,sourceKey:string|null,buildLevel:string|null,level:string,slabs:readonly IndependentSlab[],settings:ShellSettings=DEFAULT_SHELL,designStoreys:readonly DesignStorey[]=[]):StudyGeometry{
 const inScope=(entry:{scopeKey:string;levelId:string})=>(!sourceKey||entry.scopeKey===sourceKey)&&(level==="all"||entry.levelId===level);
 const walls=build.walls.filter(inScope),ceilings=build.ceilings.filter(inScope);
 const finishes=slabFinishAreas(slabs,level);
 const independentSlabM3=slabs.reduce((total,slab)=>level==="all"||slab.levelId===level?total+slabVolume(slab):total,0);
 if(designStoreys.length&&sourceKey){
  const ids=[...new Set([...walls.map(w=>w.levelId),...ceilings.map(c=>c.levelId),...slabs.map(s=>s.levelId),...designStoreys.map(s=>s.id)])];
  const studies=ids.filter(id=>level==="all"||id===level).map(id=>{
   const suspended=designStoreys.some(s=>s.id===id),covered=designStoreys.some(s=>s.above===id);
   const local={walls:walls.filter(w=>w.levelId===id),ceilings:ceilings.filter(c=>c.levelId===id)};
   // A covered lower storey has no independent full roof; partial coverage requires design review.
   const localSettings:ShellSettings={...settings,...(covered?{roof:"off" as const,roofOptions:undefined}:{}),...(suspended?{slabEnabled:true}:{})};
   const geometry=pricedDesignGeometry(local,sourceKey,id,id,slabs,localSettings);
   return {id,geometry:suspended&&geometry.shellMetrics?{...geometry,shellMetrics:{...geometry.shellMetrics,slabM3:0}}:geometry,suspended};
  });
  return {...build,walls,ceilings,floorFinishRegions:build.floorFinishRegions?.filter(r=>r.scopeKey===sourceKey&&(level==="all"||r.levelId===level)),independentSlabM3,independentSlabFinishM2:Object.keys(finishes).length?finishes:undefined,storeyStudies:studies};
 }
 const geometry:StudyGeometry={walls,ceilings,floorFinishRegions:build.floorFinishRegions?.filter(r=>r.scopeKey===sourceKey&&(level==="all"||r.levelId===level)),independentSlabM3,...(Object.keys(finishes).length?{independentSlabFinishM2:finishes}:{})};
 if(!sourceKey||!buildLevel||[...walls,...ceilings].some(o=>o.levelId!==buildLevel))return geometry;
 const shell=localBuildingShell(walls,ceilings,settings);
 return shell?{...geometry,shellMetrics:{floorM2:shell.floorM2,roofM2:shell.roofM2,gableFinishes:gableFinishQuantities(shell.gableDrafts??[],settings.roofOptions??DEFAULT_ROOF_OPTIONS),slabM3:shell.slabM3,ceilingM2:shell.ceilingM2,ceilingFrameM:ceilingFramingMetres(shell),timberCeilingM2:ceilings.reduce((n,c)=>n+ceilingFinishAreas(c,shell.skylights?.cutDrafts[c.proposalId],shell.skylights?.cutRanges[c.proposalId]).timber,0),...(settings.roof!=="off"?{structure:structuralPreviewMetrics(shell)}:{}),...(shell.skylights?{skylights:{ceilingDeltaM2:shell.skylights.fixtures.filter(f=>!!f.ceilingId).reduce((n,f)=>n-f.ceilingAreaM2+f.shaftAreaM2,0),fixed:(settings.roofOptions?.skylights??[]).filter(s=>!s.operable).length,operable:(settings.roofOptions?.skylights??[]).filter(s=>s.operable).length}}:{}),verandah:verandahQuantities(shell,settings.roofOptions??DEFAULT_ROOF_OPTIONS)}}:geometry;
}
/** Sum physical quantities before pricing; missing geometry remains explicitly unpriced. */
export function aggregateStoreyLines(studies:NonNullable<StudyGeometry["storeyStudies"]>,p:AssemblyProfile,services?:ServiceStudy["lengths"]){
 const rows=new Map<string,import("./vrDraftAssembly.ts").AssemblyLine>();
 const sum=(a:number|null,b:number|null)=>a===null||b===null?null:Math.round((a+b)*1000)/1000;
 for(const [i,s] of studies.entries()){
  const g=s.geometry;
  const profile={...p,floorM2:null,roofPlanM2:null,electricalPoints:i===0?p.electricalPoints:0,plumbingPoints:i===0?p.plumbingPoints:0};
  const local=draftAssembly(g,profile,g.shellMetrics,g.independentSlabM3,i===0?services:undefined,g.independentSlabFinishM2);
  if(s.suspended){
   const floor=g.shellMetrics?.floorM2??null;
   local.push({id:"suspended-floor",trade:"Structural preview",label:"Provisional suspended floor system (engineering required)",unit:"m²",quantity:floor,purchase:floor===null?null:Math.round(floor*(1+p.wastePct/100)*1000)/1000});
   local.push({id:"storey-load-path",trade:"Structural preview",label:"Unresolved load paths, foundations, stairs and fire separation",unit:"each",quantity:null,purchase:null});
  }
  for(const line of local){const prev=rows.get(line.id);rows.set(line.id,prev?{...prev,quantity:sum(prev.quantity,line.quantity),purchase:sum(prev.purchase,line.purchase)}:line);}
 }
 return [...rows.values()];
}
export const assemblyFields:readonly [keyof AssemblyProfile,string,number][]=[
 ["spacingMm","Stud spacing (mm)",1],["nogginRows","Noggin rows",1],
 ["wastePct","Material waste (%)",0.1],["sheetM2","Board sheet area (m²)",0.01],
 ["paintCoverage","Paint coverage (m²/L/coat)",0.1],["paintCoats","Paint coats",1],
 ["paintPackL","Paint container (L)",0.1],["floorM2","Floor area allowance (m²)",0.01],
 ["floorPackM2","Floor carton coverage (m²)",0.01],["slabMm","Slab thickness (mm)",1],
 ["roofPlanM2","Roof horizontal projected area (m²)",0.01],["roofPitchDeg","Roof pitch (degrees)",0.1],
 ["electricalPoints","Electrical points allowance",1],["plumbingPoints","Plumbing points allowance",1],
];
export const nullableAssemblyFields=new Set<keyof AssemblyProfile>(["floorM2","roofPlanM2","electricalPoints","plumbingPoints"]);
export type AssemblyStudyConfig={enabled:boolean;followShell?:boolean;inputs:Record<string,string>;rates:AssemblyRates;mode:"margin"|"markup";margin:string;gst:string;baseline:StudyGeometry|null};
export function newAssemblyStudy():AssemblyStudyConfig{
 return {enabled:false,followShell:true,inputs:Object.fromEntries(assemblyFields.map(([key])=>[key,key==="spacingMm"?String(Math.round(localFraming().stud*1000)):STUDY_PROFILE[key]===null?"":String(STUDY_PROFILE[key])])),rates:{},mode:"margin",margin:"0",gst:"10",baseline:null};
}
type Cost=ReturnType<typeof draftAssemblyCost>;
export type StudyEvaluation={result:Cost|null;prior:Cost|null;error:string;baselineError:string};
export function evaluateAssemblyStudy(build:StudyGeometry,study:AssemblyStudyConfig):StudyEvaluation{
 const empty={result:null,prior:null,error:"",baselineError:""};
 if(!study.enabled)return empty;
 try{
  const p={...STUDY_PROFILE};
  for(const [key] of assemblyFields){
   const value=study.inputs[key]?.trim()??"";
   if(!value&&!nullableAssemblyFields.has(key))throw Error("Enter all required study assumptions.");
   if(value&&!/^(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)$/.test(value))throw Error("Enter positive numbers or zero.");
   Object.assign(p,{[key]:value?Number(value):null});
  }
  if(!study.margin.trim()||!study.gst.trim())throw Error("Enter margin/markup and GST, including zero if not applicable.");
  const calculate=(geometry:StudyGeometry)=>{
   const shell=study.followShell===false?undefined:geometry.shellMetrics;
   const rows=geometry.storeyStudies&&study.followShell!==false?aggregateStoreyLines(geometry.storeyStudies,p,geometry.serviceLengths):draftAssembly(geometry,p,shell,geometry.independentSlabM3,geometry.serviceLengths,geometry.independentSlabFinishM2);
   if(geometry.siteFence?.bounds){const {bounds,fence,source}=geometry.siteFence;const layout=fenceLayout(bounds,fence);const round=(n:number)=>Math.round(n*1000)/1000;const label=source==="fallback"?"Automatic fence allowance":"Local fence allowance";rows.push({id:"site-fence-"+fence.style,trade:"Fencing",label:label+" · "+fence.heightM+" m high",unit:"lm",quantity:round(layout.fenceM),purchase:round(layout.fenceM*(1+p.wastePct/100))});if(layout.gateCount)rows.push({id:"site-fence-gate",trade:"Fencing",label:"Gate supply and installation allowance",unit:"each",quantity:layout.gateCount,purchase:layout.gateCount});if(layout.unresolved)rows.push({id:"site-fence-unresolved",trade:"Fencing",label:"Gate position requires review",unit:"each",quantity:null,purchase:null});}
   const regions=geometry.floorFinishRegions??[],totals=floorFinishTotals(regions),rates={...study.rates};
   const covered=totals.reduce((n,r)=>n+r.areaM2,0),generic=rows.find(r=>r.id==="floor");
   if(generic&&generic.quantity!==null&&covered>0){
    const remainder=Math.max(0,generic.quantity-covered);
    generic.quantity=Math.round(remainder*1000)/1000;generic.purchase=Math.ceil(remainder*(1+p.wastePct/100)/p.floorPackM2-1e-9)*p.floorPackM2;
   }
   for(const [i,t] of totals.entries()){
    const region=regions[i],id="floor-region-"+region.id;
    rows.push({id,trade:"Flooring",label:getCatalogueItem(region.itemId)?.label??"Custom floor finish",unit:"m²",quantity:t.areaM2,purchase:t.orderM2});
    if(region.rateM2>0)rates[id]={material:region.rateM2.toFixed(2),labour:"0",...rates[id]};
   }
   return draftAssemblyCost(rows,rates,Number(study.margin),Number(study.gst),study.mode);
  };
  const result=calculate(build);
  let prior:Cost|null=null,baselineError="";
  if(study.baseline)try{prior=calculate(study.baseline);}catch{baselineError="Baseline no longer fits the current assumptions.";}
  return {result,prior,error:"",baselineError};
 }catch(e){return {...empty,error:e instanceof Error?e.message:"Invalid study inputs"};}
}
export function hasPricedWork(cost:Cost){
 return cost.rows.some(row=>row.quantity!==null&&row.quantity>0&&(row.material!==null||row.labour!==null));
}
export type ImmersiveBudget={status:"disabled"|"invalid"|"unpriced"|"partial"|"priced";total:number|null;material:number|null;labour:number|null;delta:number|null;walls:number;ceilings:number;hasBaseline:boolean;trades:{trade:string;cents:number|null;partial:boolean}[]};
/** A partial study delta is comparable only if the same positive cost components are priced on both sides. */
export function comparableCostCoverage(a:Cost,b:Cost){
 const positive=(c:Cost)=>new Map(c.rows.filter(r=>r.quantity!==null&&r.quantity>0).map(r=>[r.id,r]));
 const x=positive(a),y=positive(b);
 for(const id of new Set([...x.keys(),...y.keys()])){const p=x.get(id),q=y.get(id);if(p&&q&&((p.material===null)!==(q.material===null)||(p.labour===null)!==(q.labour===null)))return false;if(!p&&q&&(q.material===null||q.labour===null)||p&&!q&&(p.material===null||p.labour===null))return false;}
 return true;
}
export function immersiveBudget(build:StudyGeometry,study:AssemblyStudyConfig,evaluation:StudyEvaluation):ImmersiveBudget{
 const {result,prior}=evaluation;
 const summary:ImmersiveBudget={status:study.enabled?"invalid":"disabled",total:null,material:null,labour:null,delta:null,walls:build.walls.length,ceilings:build.ceilings.length,hasBaseline:!!study.baseline,trades:[]};
 if(!study.enabled||!result)return summary;
 const priced=hasPricedWork(result);
 summary.status=priced?(result.partial?"partial":"priced"):"unpriced";
 summary.total=priced?result.total:null;
 summary.material=result.rows.some(r=>r.quantity!==null&&r.quantity>0&&r.material!==null)?result.material:null;
 summary.labour=result.rows.some(r=>r.quantity!==null&&r.quantity>0&&r.labour!==null)?result.labour:null;
 summary.delta=priced&&prior&&hasPricedWork(prior)&&comparableCostCoverage(result,prior)?result.total-prior.total:null;
 const pricedTrades=new Set(result.rows.filter(r=>r.quantity!==null&&r.quantity>0&&(r.material!==null||r.labour!==null)).map(r=>r.trade));
 summary.trades=result.trades.map(t=>({trade:t.trade,cents:pricedTrades.has(t.trade)?t.cents:null,partial:t.partial}));
 return summary;
}
const moneyFormat=new Intl.NumberFormat("en-AU",{style:"currency",currency:"AUD"});
export const budgetMoney=(cents:number|null)=>cents===null?"Unpriced":moneyFormat.format(cents/100);
export function budgetHeadline(b:ImmersiveBudget){
 if(b.status==="disabled")return "Budget off · enable in desktop review";
 if(b.status==="invalid")return "Budget unavailable · check desktop assumptions";
 if(b.status==="unpriced")return "Budget unpriced · enter rates in desktop review";
 return (b.status==="partial"?"PARTIAL ":"STUDY ")+budgetMoney(b.total);
}
