import * as THREE from "three";
export const SLAB_KINDS=["house","garage","driveway","alfresco"] as const;
export type SlabKind=typeof SLAB_KINDS[number];
export const SLAB_FINISHES=["plain","broom","exposed","polished","tile","carpet","timber","vinyl"] as const;
export type SlabFinish=typeof SLAB_FINISHES[number];
export const SLAB_FINISH_MATERIALS:Record<SlabFinish,{color:number;roughness:number}>={plain:{color:0xbdbab1,roughness:.93},broom:{color:0xb5b2aa,roughness:1},exposed:{color:0x9e9484,roughness:.88},polished:{color:0xc8c6c0,roughness:.28},tile:{color:0xd9d4ca,roughness:.35},carpet:{color:0x8d8a85,roughness:1},timber:{color:0xa47a4f,roughness:.6},vinyl:{color:0xc2b8a8,roughness:.5}};
/** Applied finishes priced separately from the concrete pour; plain is the uncosted as-poured surface. */
export const COSTED_SLAB_FINISHES=["broom","exposed","polished","tile","carpet","timber","vinyl"] as const;
export type CostedSlabFinish=typeof COSTED_SLAB_FINISHES[number];
export type SlabFinishAreas=Partial<Record<CostedSlabFinish,number>>;
export const SLAB_FINISH_LABELS:Record<CostedSlabFinish,string>={broom:"Broom finish to independent slabs",exposed:"Exposed aggregate finish to independent slabs",polished:"Grind and polish to independent slabs",tile:"Floor tiling laid on independent slabs",carpet:"Carpet laid on independent slabs",timber:"Timber flooring laid on independent slabs",vinyl:"Vinyl flooring laid on independent slabs"};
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
/** Procedural, scale-true (1 repeat per metre) finish pattern; visual only. */
export function slabFinishTexture(finish:CostedSlabFinish){
 const size=64,data=new Uint8Array(size*size*4);
 let seed=finish.length*7919;const rand=()=>{seed=(seed*16807)%2147483647;return seed/2147483647;};
 for(let y=0;y<size;y++)for(let x=0;x<size;x++){
  let v=230;
  if(finish==="broom")v=214+Math.round(28*Math.sin(y*Math.PI/2+Math.sin(x*.21)))+Math.round(10*rand());
  if(finish==="exposed")v=rand()<.38?120+Math.round(90*rand()):205+Math.round(25*rand());
  if(finish==="polished")v=236+Math.round(14*Math.sin((x+y)*.09))+Math.round(5*rand());
  if(finish==="tile")v=x%32<2||y%32<2?150:226+Math.round(8*rand());
  if(finish==="carpet")v=170+Math.round(40*rand());
  if(finish==="timber")v=y%11<1?120:200+Math.round(25*Math.sin(x*.35+Math.floor(y/11)*2.1))+Math.round(6*rand());
  if(finish==="vinyl")v=x%64<1||y%16<1?190:222+Math.round(10*Math.sin(x*.05+y*.02));
  const i=(y*size+x)*4;data[i]=data[i+1]=data[i+2]=Math.max(0,Math.min(255,v));data[i+3]=255;
 }
 const t=new THREE.DataTexture(data,size,size);t.colorSpace=THREE.SRGBColorSpace;t.wrapS=t.wrapT=THREE.RepeatWrapping;t.magFilter=THREE.LinearFilter;t.minFilter=THREE.LinearMipmapLinearFilter;t.generateMipmaps=true;t.needsUpdate=true;return t;
}
export function createIndependentSlabs(scene: THREE.Scene) {
  const group = new THREE.Group();
  group.name = "Independent local slabs";
  scene.add(group);

  const materials = new Map(SLAB_FINISHES.map(finish => [
    finish, new THREE.MeshStandardMaterial(SLAB_FINISH_MATERIALS[finish]),
  ] as const));
  // Applied finishes render as an independent top-face overlay so the concrete body is unchanged.
  const overlayTextures = new Map(COSTED_SLAB_FINISHES.map(finish => [finish, slabFinishTexture(finish)] as const));
  const overlayMaterials = new Map(COSTED_SLAB_FINISHES.map(finish => [finish, new THREE.MeshStandardMaterial({
    ...SLAB_FINISH_MATERIALS[finish], map: overlayTextures.get(finish)!, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1,
  })] as const));
  type SlabMesh = THREE.Mesh<THREE.BoxGeometry, THREE.MeshStandardMaterial>;
  function syncOverlay(mesh: SlabMesh, slab: IndependentSlab, thickness: number) {
    let overlay = mesh.children.find(c => c.userData.slabFinishOverlay) as THREE.Mesh<THREE.PlaneGeometry, THREE.MeshStandardMaterial> | undefined;
    const finish = slab.finish && slab.finish !== "plain" ? slab.finish : null;
    if (!finish) { if (overlay) { mesh.remove(overlay); overlay.geometry.dispose(); } return; }
    const size = overlay?.geometry.parameters;
    if (!overlay || size!.width !== slab.widthM || size!.height !== slab.depthM) {
      const geometry = new THREE.PlaneGeometry(slab.widthM, slab.depthM);
      const uv = geometry.getAttribute("uv");
      for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) * slab.widthM, uv.getY(i) * slab.depthM);
      uv.needsUpdate = true;
      if (overlay) { overlay.geometry.dispose(); overlay.geometry = geometry; }
      else {
        overlay = new THREE.Mesh(geometry, overlayMaterials.get(finish)!);
        overlay.rotation.x = -Math.PI / 2;
        overlay.userData.slabFinishOverlay = true;
        overlay.receiveShadow = true;
        mesh.add(overlay);
      }
    }
    overlay.material = overlayMaterials.get(finish)!;
    overlay.name = finish + " slab finish";
    overlay.position.set(0, thickness / 2 + .002, 0);
  }
  const meshes = new Map<string, SlabMesh>();
  let pickTargets: SlabMesh[] = [];
  let previous: readonly IndependentSlab[] | null = null;
  let previousLevel = "";

  function remove(id: string, mesh: SlabMesh) {
    group.remove(mesh);
    for (const child of mesh.children) if (child instanceof THREE.Mesh) child.geometry.dispose();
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
      syncOverlay(mesh, slab, thickness);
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
      for (const material of overlayMaterials.values()) material.dispose();
      for (const texture of overlayTextures.values()) texture.dispose();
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

/** Top-face finish area per applied finish for the displayed level; each slab is costed on its own top face. */
export function slabFinishAreas(slabs:readonly IndependentSlab[],level:string):SlabFinishAreas{
 const out:SlabFinishAreas={};
 for(const s of slabs){
  if(!validSlab(s)||(level!=="all"&&s.levelId!==level)||!s.finish||s.finish==="plain")continue;
  out[s.finish]=Math.round(((out[s.finish]??0)+slabArea(s))*1e6)/1e6;
 }
 return out;
}
