import type {PlanPoint,PlacedWall} from "./buildPlacement.ts";
import {outlineArea,localOutline} from "./localOutline.ts";
import {profileDetails} from "./wallProfiles.ts";
import {roomFloorVertices} from "./roomFloorRegions.ts";
import {ShapeUtils,Vector2} from "three";
import {getCatalogueItem} from "./itemCatalogue.ts";
export type FloorFinishRegion={id:string;scopeKey:string;levelId:string;polygon:PlanPoint[];itemId:string;rateM2:number;wastePct:number};
type Vertex=[number,number,number];
export function regionTriangles(points:PlanPoint[]):Vertex[]{
 return ShapeUtils.triangulateShape(points.map(p=>new Vector2(...p)),[]).flatMap(t=>t.map(i=>[points[i][0],.002,points[i][1]] as Vertex));
}
export function triangleArea(v:readonly Vertex[]){
 let area=0;for(let i=0;i+2<v.length;i+=3){const [a,b,c]=v.slice(i,i+3);area+=Math.abs((b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0]))/2;}return area;
}
export function finishVertices(top:readonly Vertex[],r:FloorFinishRegion){
 return roomFloorVertices(top,{proposalId:r.id,scopeKey:r.scopeKey,levelId:r.levelId,start:r.polygon[0],end:r.polygon[1],heightM:0,polygon:r.polygon});
}
export function validFloorFinishRegions(regions:readonly FloorFinishRegion[],walls:readonly PlacedWall[],scope?:string){
 if(regions.length>128||new Set(regions.map(r=>r.id)).size!==regions.length)return false;
 for(let i=0;i<regions.length;i++){
  const r=regions[i],item=getCatalogueItem(r.itemId);
  if(!r.id||r.id.length>128||typeof r.scopeKey!=="string"||typeof r.levelId!=="string"||scope!==undefined&&r.scopeKey!==scope||item?.group!=="floors"||item.visual.kind!=="surface"||!Array.isArray(r.polygon)||r.polygon.length<3||r.polygon.length>128||r.polygon.some(p=>!Array.isArray(p)||p.length!==2||p.some(n=>!Number.isFinite(n)||Math.abs(n)>10000))||!Number.isFinite(r.rateM2)||r.rateM2<0||r.rateM2>100000||!Number.isFinite(r.wastePct)||r.wastePct<0||r.wastePct>100)return false;
  const area=outlineArea(r.polygon);if(area===null||area<.0025)return false;
  const local=walls.filter(w=>w.scopeKey===r.scopeKey&&w.levelId===r.levelId),external=local.filter(w=>profileDetails(w.assembly).role==="external"),ring=localOutline(external.length?external:local);
  if(!ring||Math.abs(triangleArea(finishVertices(regionTriangles(ring.points),r))-area)>1e-6)return false;
  for(const prior of regions.slice(0,i))if(prior.scopeKey===r.scopeKey&&prior.levelId===r.levelId&&triangleArea(finishVertices(regionTriangles(prior.polygon),r))>1e-6)return false;
 }
 return true;
}
export function floorFinishTotals(regions:readonly FloorFinishRegion[]){
 return regions.map(r=>{const areaM2=outlineArea(r.polygon)??0,orderM2=areaM2*(1+r.wastePct/100);return {id:r.id,areaM2,orderM2,cost:orderM2*r.rateM2};});
}
