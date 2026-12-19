import * as THREE from "three";
import {mergeGeometries} from "three/addons/utils/BufferGeometryUtils.js";
import {safeDisposeGeometry} from "./renderPerformancePool.ts";
/** Only bake static, opaque children within their existing editable fixture.
 * Moving fronts are separate groups; attachment surfaces are explicitly protected.
 * Equal materials and shadow flags are required. No geometry/UV decimation. */
export function batchStaticFixtureParts(group:THREE.Group,protectedMesh?:THREE.Mesh){
 const candidates=new Map<string,THREE.Mesh[]>();
 for(const child of group.children){
  if(!(child instanceof THREE.Mesh)||child===protectedMesh||!child.visible||child instanceof THREE.InstancedMesh||Array.isArray(child.material)||!(child.material instanceof THREE.MeshStandardMaterial)||child.material.transparent||child.material.opacity<1||Object.keys(child.userData).length||child.geometry.morphAttributes.position?.length)continue;
  const g:THREE.BufferGeometry=child.geometry;const attrs=Object.entries(g.attributes).sort(([a],[b])=>a.localeCompare(b));
  if(attrs.some(([,v])=>v instanceof THREE.InterleavedBufferAttribute))continue;
  const key=[child.material.uuid,child.castShadow,child.receiveShadow,child.renderOrder,child.layers.mask,!!g.index,...attrs.map(([n,v])=>n+":"+v.itemSize+":"+v.normalized+":"+v.array.constructor.name)].join("|");
  const list=candidates.get(key)??[];list.push(child);candidates.set(key,list);
 }
 let removed=0;
 for(const list of candidates.values()){
  if(list.length<2||list.reduce((n,m)=>n+m.geometry.getAttribute("position").count,0)>180000)continue;
  const baked=list.map(m=>{m.updateMatrix();return m.geometry.clone().applyMatrix4(m.matrix);});
  const merged=mergeGeometries(baked,false);for(const g of baked)g.dispose();if(!merged)continue;
  merged.computeBoundingBox();merged.computeBoundingSphere();
  const first=list[0],mesh=new THREE.Mesh(merged,first.material);mesh.name="Static fixture detail batch";
  mesh.castShadow=first.castShadow;mesh.receiveShadow=first.receiveShadow;mesh.renderOrder=first.renderOrder;mesh.layers.mask=first.layers.mask;
  mesh.userData.batchedParts=list.map(m=>m.name);group.add(mesh);
  const originals=new Set(list.map(m=>m.geometry));
  for(const m of list)group.remove(m);
  // Do not dispose geometry still used by another part in this fixture or shared globally.
  group.traverse(o=>{if(o instanceof THREE.Mesh)originals.delete(o.geometry);});
  for(const g of originals)safeDisposeGeometry(g);removed+=list.length-1;
 }
 return removed;
}
