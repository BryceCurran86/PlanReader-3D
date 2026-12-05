import type {BuildState,PlanPoint} from "./buildPlacement.ts";
import {MAX_DRAFT_WALLS,openingFits} from "./buildPlacement.ts";
import {validCeilingFeatures} from "./ceilingFeatures.ts";
export type DesignStorey={id:string;above:string;heightM:number;floorDepthM:number};
export const MAX_DESIGN_STOREYS=8;
export function readDesignStoreys(raw:unknown,sourceLevels:readonly string[]):DesignStorey[]{
 if(raw===undefined)return [];
 if(!Array.isArray(raw)||raw.length>MAX_DESIGN_STOREYS)throw Error("Invalid design storeys");
 const ids=new Set(sourceLevels),result:DesignStorey[]=[];
 for(const entry of raw){
  if(!entry||typeof entry!=="object"||typeof entry.id!=="string"||!/^design-level-[a-f0-9]{32}$/.test(entry.id)||ids.has(entry.id)||typeof entry.above!=="string"||!ids.has(entry.above)||result.some(x=>x.above===entry.above)||!Number.isFinite(entry.heightM)||entry.heightM<2||entry.heightM>6||!Number.isFinite(entry.floorDepthM)||entry.floorDepthM<.15||entry.floorDepthM>.6)throw Error("Invalid design storey");
  ids.add(entry.id);result.push({id:entry.id,above:entry.above,heightM:entry.heightM,floorDepthM:entry.floorDepthM});
 }
 return result;
}
export function createDesignStorey(state:BuildState,scope:string,sourceLevels:readonly string[],above:string,id:string,heightM:number,floorDepthM:number,copy:boolean):BuildState{
 const levels=readDesignStoreys([...(state.designStoreys??[]),{id,above,heightM,floorDepthM}],sourceLevels);
 const walls=state.walls.filter(w=>w.scopeKey===scope&&w.levelId===above);
 const ceilings=state.ceilings.filter(c=>c.scopeKey===scope&&c.levelId===above);
 if(copy&&(!walls.length||!ceilings.length||state.walls.length+walls.length>MAX_DRAFT_WALLS||state.ceilings.length+ceilings.length>MAX_DRAFT_WALLS))throw Error("Copy requires editable walls and ceilings within geometry limits");
 const clonePoint=(p:PlanPoint):PlanPoint=>[...p];
 const nextWalls=copy?walls.map((w,i)=>({...structuredClone(w),proposalId:id+"-wall-"+i,levelId:id,heightM,start:clonePoint(w.start),end:clonePoint(w.end),openings:w.openings.map((o,j)=>({...structuredClone(o),openingId:id+"-opening-"+i+"-"+j}))})):[];
 if(nextWalls.some(w=>w.openings.some(o=>!openingFits(w,o))))throw Error("Storey height cannot contain copied openings");
 const nextCeilings=copy?ceilings.map((c,i)=>({...structuredClone(c),proposalId:id+"-ceiling-"+i,levelId:id,heightM,features:c.features?.map((f,j)=>({...f,id:id+"-feature-"+i+"-"+j}))})):[];
 if(nextCeilings.some(c=>!validCeilingFeatures(c)))throw Error("Storey height cannot contain copied ceiling features");
 return {...state,designStoreys:levels,walls:[...state.walls,...nextWalls],ceilings:[...state.ceilings,...nextCeilings],tool:null,start:null,ceilingPoints:undefined,history:[...state.history,{walls:state.walls,ceilings:state.ceilings,designStoreys:state.designStoreys??[],floorFinishRegions:state.floorFinishRegions??[]}].slice(-50),future:[]};
}
export function designLevelIds(source:readonly string[],state:Pick<BuildState,"designStoreys">):string[]{return [...new Set([...source,...(state.designStoreys??[]).map(x=>x.id)])];}
export function designStoreyElevations(source:Readonly<Record<string,number>>,state:Pick<BuildState,"designStoreys"|"walls"|"ceilings">):Record<string,number>{
 const result={...source};
 for(const level of state.designStoreys??[]){
  const base=result[level.above];if(!Number.isFinite(base))continue;
  const heights=[...state.walls.filter(w=>w.levelId===level.above).map(w=>w.heightM),...state.ceilings.filter(c=>c.levelId===level.above).map(c=>c.heightM+(c.profile?.riseM??0)+Math.max(0,...(c.features??[]).map(f=>f.offsetM)))];
  const nominal=state.designStoreys?.find(s=>s.id===level.above)?.heightM;
  if(!heights.length&&nominal===undefined)continue;
  result[level.id]=base+Math.max(nominal??0,...heights)+level.floorDepthM;
 }
 return result;
}

/** Existing source levels have no authenticated vertical datum in the manifest.
 * Only a single source level can be treated as the local design zero. */
export function localDesignElevations(sourceLevels:readonly string[],state:Pick<BuildState,"designStoreys"|"walls"|"ceilings">){
 return designStoreyElevations(sourceLevels.length===1?{[sourceLevels[0]]:0}:{},state);
}

/** In the whole-building view, use the unique top of the local design chain.
 * Multiple unrelated source levels require an explicit supporting level. */
export function nextStoreySupport(sourceLevels:readonly string[],state:Pick<BuildState,"designStoreys">,selected:string|null):string|null{
 const levels=designLevelIds(sourceLevels,state);
 const occupied=new Set((state.designStoreys??[]).map(s=>s.above));
 if(selected)return levels.includes(selected)&&!occupied.has(selected)?selected:null;
 const available=levels.filter(id=>!occupied.has(id));
 return available.length===1?available[0]:null;
}
