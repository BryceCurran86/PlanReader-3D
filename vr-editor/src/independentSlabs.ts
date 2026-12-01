import * as THREE from "three";
export const SLAB_KINDS=["house","garage","driveway","alfresco"] as const;
export type SlabKind=typeof SLAB_KINDS[number];
export const SLAB_FINISHES=["plain","broom","exposed","polished"] as const;
export type SlabFinish=typeof SLAB_FINISHES[number];
export const SLAB_FINISH_MATERIALS:Record<SlabFinish,{color:number;roughness:number}>={plain:{color:0xbdbab1,roughness:.93},broom:{color:0xb5b2aa,roughness:1},exposed:{color:0x9e9484,roughness:.88},polished:{color:0xc8c6c0,roughness:.28}};
export type IndependentSlab={id:string;kind:SlabKind;levelId:string;x:number;z:number;widthM:number;depthM:number;topM:number;thicknessMm:number;finish?:SlabFinish};
export function validSlab(s:IndependentSlab):boolean{return !!s&&typeof s.id==="string"&&s.id.length>0&&s.id.length<200&&typeof s.levelId==="string"&&s.levelId.length>0&&SLAB_KINDS.includes(s.kind)&&(s.finish===undefined||SLAB_FINISHES.includes(s.finish))&&[s.x,s.z,s.widthM,s.depthM,s.topM,s.thicknessMm].every(n=>Number.isFinite(n)&&Math.abs(n)<=10000)&&s.widthM>=.2&&s.widthM<=100&&s.depthM>=.2&&s.depthM<=100&&s.thicknessMm>=50&&s.thicknessMm<=600&&Math.abs(s.topM)<=30;}
export function slabArea(s:IndependentSlab){return s.widthM*s.depthM;}
export function slabVolume(s:IndependentSlab){return slabArea(s)*s.thicknessMm/1000;}
export function slabCorners(s:IndependentSlab):[number,number][]{return [[s.x,s.z],[s.x+s.widthM,s.z],[s.x+s.widthM,s.z+s.depthM],[s.x,s.z+s.depthM]];}
export function readSlabs(raw:unknown,levels?:ReadonlySet<string>):IndependentSlab[]{
 if(raw===undefined)return [];
 if(!Array.isArray(raw)||raw.length>100)throw Error("Invalid independent slabs");
 const ids=new Set<string>();
 return raw.map(v=>{if(!validSlab(v)||ids.has(v.id)||(levels&&!levels.has(v.levelId)))throw Error("Invalid independent slab geometry");ids.add(v.id);const {id,kind,levelId,x,z,widthM,depthM,topM,thicknessMm,finish}=v;return {id,kind,levelId,x,z,widthM,depthM,topM,thicknessMm,...(finish===undefined?{}:{finish})};});
}
export function createIndependentSlabs(scene: THREE.Scene) {
  const group = new THREE.Group();
  group.name = "Independent local slabs";
  scene.add(group);

  const materials = new Map(SLAB_FINISHES.map(finish => [
    finish, new THREE.MeshStandardMaterial(SLAB_FINISH_MATERIALS[finish]),
  ] as const));
  type SlabMesh = THREE.Mesh<THREE.BoxGeometry, THREE.MeshStandardMaterial>;
  const meshes = new Map<string, SlabMesh>();
  let pickTargets: SlabMesh[] = [];
  let previous: readonly IndependentSlab[] | null = null;
  let previousLevel = "";

  function remove(id: string, mesh: SlabMesh) {
    group.remove(mesh);
    mesh.geometry.dispose();
    meshes.delete(id);
  }

  function update(slabs: readonly IndependentSlab[], level: string) {
    if (previous === slabs && previousLevel === level) return;
    previous = slabs;
    previousLevel = level;
    const visibleIds = new Set<string>();
    pickTargets = [];

    for (const slab of slabs) {
      if (!validSlab(slab) || (level !== "all" && slab.levelId !== level) || visibleIds.has(slab.id)) continue;
      visibleIds.add(slab.id);

      const thickness = slab.thicknessMm / 1000;
      const material = materials.get(slab.finish ?? "plain")!;
      let mesh = meshes.get(slab.id);
      if (!mesh) {
        mesh = new THREE.Mesh(new THREE.BoxGeometry(slab.widthM, thickness, slab.depthM), material);
        mesh.userData.slabId = slab.id;
        mesh.receiveShadow = true;
        meshes.set(slab.id, mesh);
        group.add(mesh);
      } else {
        const size = mesh.geometry.parameters;
        if (size.width !== slab.widthM || size.height !== thickness || size.depth !== slab.depthM) {
          mesh.geometry.dispose();
          mesh.geometry = new THREE.BoxGeometry(slab.widthM, thickness, slab.depthM);
        }
        mesh.material = material;
      }
      mesh.name = slab.kind + " slab";
      mesh.position.set(slab.x + slab.widthM / 2, slab.topM - thickness / 2, slab.z + slab.depthM / 2);
      mesh.updateWorldMatrix(true, false);
      pickTargets.push(mesh);
    }

    for (const [id, mesh] of meshes) {
      if (!visibleIds.has(id)) remove(id, mesh);
    }
  }

  return {
    update,
    pick(ray: THREE.Raycaster) {
      const hit = ray.intersectObjects(pickTargets, false)[0];
      return hit ? { id: String(hit.object.userData.slabId), distance: hit.distance } : null;
    },
    dispose() {
      for (const [id, mesh] of meshes) remove(id, mesh);
      pickTargets = [];
      for (const material of materials.values()) material.dispose();
      scene.remove(group);
    },
  };
}

/** Local independent slabs never modify the imported source or shell. */
export function addIndependentSlab(slabs:IndependentSlab[],id:string,levelId:string,kind:SlabKind,x:number,z:number):IndependentSlab[]{
 const next:IndependentSlab={id,levelId,kind,x,z,widthM:3,depthM:3,topM:.01,thicknessMm:100};
 return slabs.length<100&&!slabs.some(s=>s.id===id)&&validSlab(next)?[...slabs,next]:slabs;
}
export type SlabAdjustment="widthM"|"depthM"|"thicknessMm"|"x"|"z"|"topM";
export function adjustIndependentSlab(s:IndependentSlab,field:SlabAdjustment,delta:number):IndependentSlab{
 if(!Number.isFinite(delta))return s;
 const next={...s,[field]:Math.round((s[field]+delta)*1000)/1000};
 return validSlab(next)?next:s;
}
