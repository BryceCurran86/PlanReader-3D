import * as THREE from "three";
import {mergeGeometries} from "three/addons/utils/BufferGeometryUtils.js";
import {whiteCeilingPaint,updateCeilingPaintLight} from "./ceilingPaint.ts";
import type {LightingMood} from "./visualRealism.ts";
/** Finish-only spatial batches, with original wall-local meshes preserved.
 * Disable when viewing construction stages. No source geometry changes. */
export function createFinishedCorniceBatch(scene:THREE.Scene){
 const layer=new THREE.Group();layer.name="Spatial white cornice batches";scene.add(layer);
 const hidden=new Map<THREE.MeshStandardMaterial,boolean>();
 let lastKey:readonly unknown[]=[],mood:LightingMood|null=null,saved=0;
 const clear=()=>{
  for(const [m,v] of hidden)m.visible=v;hidden.clear();
  for(const o of [...layer.children]){layer.remove(o);if(o instanceof THREE.Mesh){o.geometry.dispose();o.material.dispose();}}
  lastKey=[];saved=0;mood=null;
 };
 function refresh(roots:readonly THREE.Object3D[],key:readonly unknown[],enabled:boolean,nextMood:LightingMood){
  const inputs=[...key,enabled];
  if(!inputs.every((v,i)=>v===lastKey[i])||inputs.length!==lastKey.length){
   clear();lastKey=inputs;
   if(enabled){
    const buckets=new Map<string,THREE.Mesh[]>(),point=new THREE.Vector3();
    for(const root of roots){
     if(!root.visible)continue;root.updateWorldMatrix(true,true);
     for(const o of root.children){
      if(!(o instanceof THREE.Mesh)||!o.visible||!(o.userData.nominalCornice||o.userData.illustrativeTrim&&o.name==="Profiled skirting and architraves")||!(o.material instanceof THREE.MeshStandardMaterial)||!o.material.visible||o.material.transparent)continue;
      o.geometry.computeBoundingBox();if(!o.geometry.boundingBox)continue;
      o.geometry.boundingBox.getCenter(point).applyMatrix4(o.matrixWorld);
      const k=[o.userData.nominalCornice?"cornice":"trim",o.material.color.getHex(),o.material.roughness,o.material.side,Math.floor(point.x/6),Math.round(point.y*100),Math.floor(point.z/6),o.castShadow,o.receiveShadow,o.layers.mask].join("|");
      const a=buckets.get(k)??[];a.push(o);buckets.set(k,a);
     }
    }
    const inverse=new THREE.Matrix4().copy(scene.matrixWorld).invert(),matrix=new THREE.Matrix4();
    for(const list of buckets.values()){
     if(list.length<2)continue;
     const parts=list.map(o=>o.geometry.clone().applyMatrix4(matrix.multiplyMatrices(inverse,o.matrixWorld)));
     const g=mergeGeometries(parts,false);parts.forEach(p=>p.dispose());if(!g)continue;
     const m=list[0].userData.nominalCornice?whiteCeilingPaint():(list[0].material as THREE.MeshStandardMaterial).clone(),mesh=new THREE.Mesh(g,m);mesh.name=list[0].userData.nominalCornice?"Batched finished cornices":"Batched profiled skirting and architraves";mesh.castShadow=list[0].castShadow;mesh.receiveShadow=list[0].receiveShadow;mesh.layers.mask=list[0].layers.mask;layer.add(mesh);
     for(const o of list){const mat=o.material as THREE.MeshStandardMaterial;hidden.set(mat,mat.visible);mat.visible=false;}
     saved+=list.length-1;
    }
   }
  }
  if(mood!==nextMood){mood=nextMood;for(const o of layer.children)if(o instanceof THREE.Mesh&&o.material.userData.whiteCeilingPaint)updateCeilingPaintLight(o.material,nextMood,false);}
 }
 return {refresh,clear,saved:()=>saved,dispose(){clear();scene.remove(layer)}};
}
