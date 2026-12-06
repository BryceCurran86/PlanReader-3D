import type {CatalogueItem} from "./itemCatalogue.ts";
export const MAX_PREVIEW_LIGHTS=4;
export function previewLightingRole(item:CatalogueItem):"light"|"switch"|null{
 const v=item.visual;
 if(v.kind!=="fixture")return null;
 if(item.group==="electrical"&&v.shape==="switch")return "switch";
 return item.group==="lights"&&["downlight","batten","pendant","sconce"].includes(v.shape)?"light":null;
}
export function nearestPreviewLights<T extends {id:string;position:readonly [number,number,number]}>(fixtures:readonly T[],eye:readonly [number,number,number]):T[]{
 const distance=(p:readonly number[])=>(p[0]-eye[0])**2+(p[1]-eye[1])**2+(p[2]-eye[2])**2;
 if(!eye.every(Number.isFinite))return [];
 const nearest:{f:T;d:number}[]=[];
 for(const f of fixtures){
  if(!f.position.every(Number.isFinite))continue;
  const d=distance(f.position);if(d>100)continue;
  const at=nearest.findIndex(x=>d<x.d||d===x.d&&f.id.localeCompare(x.f.id)<0);
  if(at<0)nearest.push({f,d});else nearest.splice(at,0,{f,d});
  if(nearest.length>MAX_PREVIEW_LIGHTS)nearest.pop();
 }
 return nearest.map(x=>x.f);
}

/** Illustrative fixture beam profiles, not certified photometric ratings. */
export function previewBeam(shape:string){
 switch(shape){
 case "downlight":return {candela:120,angle:Math.PI/5,penumbra:.72,range:6,color:0xffefd9};
 case "sconce":return {candela:55,angle:Math.PI/2.5,penumbra:.88,range:4,color:0xffd7ac};
 case "pendant":return {candela:90,angle:Math.PI/2.1,penumbra:.85,range:6,color:0xffe2bd};
 case "batten":return {candela:100,angle:Math.PI/2.2,penumbra:.92,range:6,color:0xfff5e8};
 default:return {candela:55,angle:Math.PI/2.1,penumbra:.9,range:6,color:0xffe5c4};
 }
}
