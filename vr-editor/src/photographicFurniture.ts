import {prepareFurnitureLOD,disposeFurnitureLOD} from "./furnitureLOD.ts";
import * as THREE from "three";
import {GLTFLoader} from "three/addons/loaders/GLTFLoader.js";
import type {PlacedItem} from "./itemPlacement.ts";
import {applyMaterialDetailBudget,ownedDetailTextures} from "./materialQuality.ts";
/** Locally bundled, checksum-verified CC0 Poly Haven models. These are
 * presentation replacements only: catalogue identity, edit grips, contact
 * footprint and pricing keep the original semantic object. */
const MODELS:Readonly<Record<string,string>>={
 "furniture-dining-chair-linen":"dining_chair_02",
 "furniture-dining-table-1800-mm-oak":"dining_table",
 "furniture-round-coffee-table-oak":"coffee_table_round_01",
 "furniture-three-seat-sofa-linen":"sofa_03",
 "furniture-lounge-armchair-linen":"modern_arm_chair_01",
 "furniture-bedside-table-oak":"painted_wooden_nightstand",
};
export const furnitureAssetId=(itemId:string)=>MODELS[itemId]??({
 "furniture-three-seat-sofa-charcoal":"sofa_02",
 "furniture-lounge-armchair-charcoal":"mid_century_lounge_chair",
 "furniture-bedside-table-charcoal":"side_table_01",
 } as Record<string,string>)[itemId]??null;
export function fitFurnitureTemplate(model:THREE.Object3D,width:number,height:number,depth:number){
 const b=new THREE.Box3().setFromObject(model),size=b.getSize(new THREE.Vector3()),center=b.getCenter(new THREE.Vector3());
 if(b.isEmpty()||![width,height,depth,size.x,size.y,size.z].every(n=>Number.isFinite(n)&&n>.02))return null;
 const ratios=[width/size.x,height/size.y,depth/size.z];if(ratios.some(n=>n<.35||n>2.5))return null;
 const root=new THREE.Group(),inner=model.clone(true);inner.position.sub(new THREE.Vector3(center.x,b.min.y,center.z));root.add(inner);root.scale.set(...ratios as [number,number,number]);
 root.name="Poly Haven photographic furniture";
 root.traverse(o=>{if(o instanceof THREE.Mesh){o.userData.sharedFurnitureAsset=true;o.castShadow=true;o.receiveShadow=true;}});
 return root;
}
function disposeTemplate(root:THREE.Object3D){
 const gs=new Set<THREE.BufferGeometry>(),ms=new Set<THREE.Material>(),ts=new Set<THREE.Texture>();
 root.traverse(o=>{if(o instanceof THREE.Mesh){gs.add(o.geometry);for(const m of Array.isArray(o.material)?o.material:[o.material])ms.add(m);}});
 for(const g of gs){disposeFurnitureLOD(g);g.dispose();}
 for(const m of ms){if(m instanceof THREE.MeshStandardMaterial){for(const t of ownedDetailTextures(m))ts.add(t);for(const t of [m.aoMap,m.metalnessMap,m.emissiveMap,m.alphaMap])if(t)ts.add(t);}m.dispose();}
 for(const t of ts)t.dispose();
}
export function createPhotographicFurniture(ktx2?:import("three/addons/loaders/KTX2Loader.js").KTX2Loader){
 const cache=new Map<string,Promise<THREE.Object3D|null>>(),templates=new Set<THREE.Object3D>();let disposed=false;
 const loader=new GLTFLoader();if(ktx2)loader.setKTX2Loader(ktx2);
 function load(id:string){
  let task=cache.get(id);
  if(!task){const base=import.meta.env.BASE_URL+"furniture-assets/"+id+"/";task=(ktx2?loader.loadAsync(base+"compressed.gltf").catch(()=>loader.loadAsync(base+"model.gltf")):loader.loadAsync(base+"model.gltf")).then(gltf=>{
    if(disposed){disposeTemplate(gltf.scene);return null;}
    templates.add(gltf.scene);gltf.scene.traverse(o=>{if(o instanceof THREE.Mesh)for(const m of Array.isArray(o.material)?o.material:[o.material])if(m instanceof THREE.MeshStandardMaterial){for(const t of [m.map,m.normalMap,m.roughnessMap,m.aoMap])if(t)t.anisotropy=4;}});
    const geometries=new Set<THREE.BufferGeometry>();gltf.scene.traverse(o=>{if(o instanceof THREE.Mesh)geometries.add(o.geometry);});
    return Promise.all([...geometries].map(g=>prepareFurnitureLOD(g).catch(()=>null))).then(()=>{if(disposed){for(const g of geometries)disposeFurnitureLOD(g);return null;}return gltf.scene;});
  }).catch(()=>null);cache.set(id,task);}
  return task;
 }
 async function attach(group:THREE.Group,placement:PlacedItem,size:{widthM:number;heightM:number;depthM:number},alive:()=>boolean,removePlaceholder:(node:THREE.Object3D)=>void,detail:()=>boolean){
  const id=furnitureAssetId(placement.itemId);if(!id)return;
  const template=await load(id);if(!template||disposed||!alive())return;
  const fitted=fitFurnitureTemplate(template,size.widthM,size.heightM,size.depthM);if(!fitted)return;
  for(const child of [...group.children]){group.remove(child);removePlaceholder(child);}
  group.add(fitted);group.userData.photographicFurniture=id;
  applyMaterialDetailBudget(fitted,detail());
 }
 return {attach,dispose(){disposed=true;for(const root of templates)disposeTemplate(root);templates.clear();cache.clear();}};
}
