import * as THREE from "three";
import {MeshoptSimplifier} from "meshoptimizer";
import type {RenderQuality} from "./visualRealism.ts";
type Simplified={geometry:THREE.BufferGeometry;errorM:number};
const cache=new WeakMap<THREE.BufferGeometry,Simplified|null>();
/** Preserve the original attributes, UV seams and full resolution raycast mesh.
 * Only simplify index topology; no new vertex positions. */
export async function prepareFurnitureLOD(g:THREE.BufferGeometry):Promise<Simplified|null>{
 if(cache.has(g))return cache.get(g)??null;
 await MeshoptSimplifier.ready;
 if(cache.has(g))return cache.get(g)??null;
 const p=g.getAttribute("position"),n=g.getAttribute("normal"),uv=g.getAttribute("uv"),index=g.index;
 if(!MeshoptSimplifier.supported||!index||index.count<900||!p||!(p.array instanceof Float32Array)||p.itemSize!==3||p.normalized||p instanceof THREE.InterleavedBufferAttribute||!n||!uv||g.groups.length>1){cache.set(g,null);return null;}
 const count=p.count,attrs=new Float32Array(count*5);
 for(let i=0;i<count;i++){attrs.set([n.getX(i),n.getY(i),n.getZ(i),uv.getX(i),uv.getY(i)],i*5);}
 const src=new Uint32Array(index.array),target=Math.floor(src.length*.36/3)*3;
 const [indices,error]=MeshoptSimplifier.simplifyWithAttributes(src,p.array,3,attrs,5,[.5,.5,.5,1,1],null,target,.012,["LockBorder"]);
 if(indices.length>src.length*.8||indices.length<3||!Number.isFinite(error)||error>.012){cache.set(g,null);return null;}
 const low=new THREE.BufferGeometry();for(const [key,attribute] of Object.entries(g.attributes))low.setAttribute(key,attribute);
 low.setIndex(new THREE.BufferAttribute(indices,1));g.computeBoundingBox();g.computeBoundingSphere();
 low.boundingBox=g.boundingBox?.clone()??null;low.boundingSphere=g.boundingSphere?.clone()??null;
 const size=g.boundingBox?.getSize(new THREE.Vector3()).length()??1;
 const value={geometry:low,errorM:error*size};cache.set(g,value);return value;
}
export function furnitureLOD(g:THREE.BufferGeometry){return cache.get(g)??null;}
export function disposeFurnitureLOD(g:THREE.BufferGeometry){cache.get(g)?.geometry.dispose();cache.delete(g);}
export function chooseFurnitureLOD(distance:number,errorM:number,scale:number,quality:RenderQuality,wasLow:boolean){
 if(quality==="high"||!Number.isFinite(distance)||!Number.isFinite(errorM)||!Number.isFinite(scale)||distance<=0)return false;
 const threshold=quality==="balanced"?9:5.5,angular=quality==="balanced"?.0015:.003;
 return distance>=threshold*(wasLow?.85:1.15)&&errorM*scale/distance<=angular*(wasLow?1.15:.85);
}
