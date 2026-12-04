import {validSiteBounds,validFence,DEFAULT_FENCE} from "./siteFence.ts";
import type {FenceSettings,SiteBounds} from "./siteFence.ts";
import {validSlab} from "./independentSlabs.ts";
import type {IndependentSlab} from "./independentSlabs.ts";

/**
 * Visual fence when the drawing supplies no property boundary: a timber fence a fixed offset outside the
 * building footprint and every independent slab. It follows them as they are resized. A plan boundary always
 * wins, and so does a boundary the user drew; nothing here becomes survey or quantity evidence.
 */
export const FALLBACK_FENCE_OFFSET_M=3;
export const MIN_FALLBACK_OFFSET_M=.5,MAX_FALLBACK_OFFSET_M=50;
export const FALLBACK_TIMBER_FENCE:FenceSettings={style:"timber",heightM:1.8,color:"#9a7650"};
type Rect={minX:number;maxX:number;minZ:number;maxZ:number};
export type FenceSource="plan"|"user"|"fallback"|"none";
export type ResolvedSiteFence={bounds:SiteBounds|null;fence:FenceSettings;source:FenceSource};
export type SiteFenceInputs={
 /** Boundary currently held for this drawing: the plan's own boundary or one the user drew. */
 stored:SiteBounds|null;
 /** The drawing carries a property boundary; the fallback then never appears, even when it is hidden. */
 planBoundaryAvailable:boolean;
 /** Fence settings the user chose, if any. */
 fence:FenceSettings|null;
 footprint:Rect|null;
 slabs:readonly IndependentSlab[];
 enabled:boolean;
 offsetM?:number;
};

export function validFallbackOffset(n:number){return Number.isFinite(n)&&n>=MIN_FALLBACK_OFFSET_M&&n<=MAX_FALLBACK_OFFSET_M;}

/** Axis-aligned extent of the footprint and all valid slabs, expanded by the offset. */
export function fallbackSiteBounds(footprint:Rect|null,slabs:readonly IndependentSlab[],offsetM=FALLBACK_FENCE_OFFSET_M):SiteBounds|null{
 if(!validFallbackOffset(offsetM))return null;
 const rects:Rect[]=[];
 if(footprint&&[footprint.minX,footprint.maxX,footprint.minZ,footprint.maxZ].every(Number.isFinite)&&footprint.maxX>footprint.minX&&footprint.maxZ>footprint.minZ)rects.push(footprint);
 for(const s of slabs)if(validSlab(s))rects.push({minX:s.x,maxX:s.x+s.widthM,minZ:s.z,maxZ:s.z+s.depthM});
 if(!rects.length)return null;
 const r=(n:number)=>Math.round(n*1000)/1000;
 const b:SiteBounds={minX:r(Math.min(...rects.map(q=>q.minX))-offsetM),maxX:r(Math.max(...rects.map(q=>q.maxX))+offsetM),minZ:r(Math.min(...rects.map(q=>q.minZ))-offsetM),maxZ:r(Math.max(...rects.map(q=>q.maxZ))+offsetM)};
 return validSiteBounds(b)?b:null;
}

export function resolveSiteFence(i:SiteFenceInputs):ResolvedSiteFence{
 const chosen=i.fence&&validFence(i.fence)?i.fence:null;
 if(i.stored&&validSiteBounds(i.stored))return {bounds:i.stored,fence:chosen??DEFAULT_FENCE,source:i.stored.evidence?"plan":"user"};
 if(i.planBoundaryAvailable||!i.enabled)return {bounds:null,fence:chosen??DEFAULT_FENCE,source:"none"};
 const bounds=fallbackSiteBounds(i.footprint,i.slabs,i.offsetM??FALLBACK_FENCE_OFFSET_M);
 return bounds?{bounds,fence:chosen??FALLBACK_TIMBER_FENCE,source:"fallback"}:{bounds:null,fence:chosen??DEFAULT_FENCE,source:"none"};
}
