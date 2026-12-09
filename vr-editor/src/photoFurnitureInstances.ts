import * as THREE from "three";
/** Runtime counterpart of AG59's grouping model. Only repeated, opaque,
 * immutable glTF pieces are eligible. Original meshes stay raycastable at
 * their exact world transforms; only their render material is suppressed. */
export function createPhotoFurnitureInstances(scene:THREE.Scene){
 const layer=new THREE.Group();layer.name="Shared photographic furniture instances";scene.add(layer);
 const proxies:{mesh:THREE.Mesh;material:THREE.Material;castShadow:boolean;proxy:THREE.Material}[]=[];
 let dirty=true,saved=0;
 function clear(){
  for(const p of proxies){p.mesh.material=p.material;p.mesh.castShadow=p.castShadow;p.proxy.dispose();}
  proxies.length=0;
  for(const o of [...layer.children]){layer.remove(o);if(o instanceof THREE.InstancedMesh)o.dispose();}
  saved=0;dirty=true;
 }
 function refresh(roots:readonly THREE.Object3D[],visible:(o:THREE.Object3D)=>boolean){
  if(!dirty)return;saved=0;clear();
  const buckets=new Map<string,THREE.Mesh[]>();
  for(const root of roots){
   if(!root.userData.photographicFurniture||!visible(root))continue;
   root.updateWorldMatrix(true,true);
   root.traverse(o=>{
    if(!(o instanceof THREE.Mesh)||!o.userData.sharedFurnitureAsset||!visible(o)||Array.isArray(o.material)||!(o.material instanceof THREE.MeshStandardMaterial)||!o.material.visible||o.material.transparent||o.material.opacity!==1||o.geometry.morphAttributes.position?.length||o instanceof THREE.SkinnedMesh) return;
    const key=[o.geometry.uuid,o.material.uuid,o.castShadow,o.receiveShadow,o.layers.mask,o.renderOrder].join("|"),a=buckets.get(key)??[];a.push(o);buckets.set(key,a);
   });
  }
  const inverse=new THREE.Matrix4().copy(scene.matrixWorld).invert(),matrix=new THREE.Matrix4();
  for(const meshes of buckets.values()){
   if(meshes.length<2)continue;
   for(let start=0;start<meshes.length;start+=32){
    const list=meshes.slice(start,start+32);if(list.length<2)continue;
    const first=list[0],batch=new THREE.InstancedMesh(first.geometry,first.material,list.length);
    batch.name="Exact photographic furniture batch";batch.castShadow=first.castShadow;batch.receiveShadow=first.receiveShadow;batch.layers.mask=first.layers.mask;batch.renderOrder=first.renderOrder;
    list.forEach((m,i)=>{
     batch.setMatrixAt(i,matrix.multiplyMatrices(inverse,m.matrixWorld));
     const material=m.material as THREE.Material,proxy=new THREE.MeshBasicMaterial({visible:false,side:material.side});
     proxies.push({mesh:m,material,castShadow:m.castShadow,proxy});m.material=proxy;m.castShadow=false;
    });
    batch.instanceMatrix.needsUpdate=true;batch.computeBoundingBox();batch.computeBoundingSphere();layer.add(batch);saved+=list.length-1;
   }
  }
  dirty=false;
 }
 return {layer,refresh,clear,invalidate(){dirty=true},saved:()=>saved,dispose(){clear();scene.remove(layer)}};
}
