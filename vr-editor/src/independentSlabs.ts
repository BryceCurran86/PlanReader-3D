import * as THREE from "three";
import {outlineArea} from "./localOutline.ts";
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
export type IndependentSlab={id:string;kind:SlabKind;levelId:string;x:number;z:number;widthM:number;depthM:number;topM:number;thicknessMm:number;finish?:SlabFinish;
 /** Corners as fractions of the width and depth, so an odd shape stretches, moves and snaps like a plain one. */
 outline?:[number,number][]};
export const SLAB_SHAPES=["rectangle","l-shape","t-shape","u-shape","cut-corner","triangle","round"] as const;
export type SlabShape=typeof SLAB_SHAPES[number];
export const SLAB_SHAPE_LABELS:Record<SlabShape,string>={rectangle:"Rectangle","l-shape":"L shape","t-shape":"T shape","u-shape":"U shape","cut-corner":"Cut corner",triangle:"Triangle",round:"Round"};
export function slabShapeOutline(shape:SlabShape):[number,number][]|undefined{
 if(shape==="l-shape")return [[0,0],[1,0],[1,.5],[.5,.5],[.5,1],[0,1]];
 if(shape==="t-shape")return [[0,0],[1,0],[1,.4],[.7,.4],[.7,1],[.3,1],[.3,.4],[0,.4]];
 if(shape==="u-shape")return [[0,0],[.3,0],[.3,.6],[.7,.6],[.7,0],[1,0],[1,1],[0,1]];
 if(shape==="cut-corner")return [[0,0],[.7,0],[1,.3],[1,1],[0,1]];
 if(shape==="triangle")return [[0,0],[1,1],[0,1]];
 if(shape==="round")return Array.from({length:32},(_,i)=>{const a=i*Math.PI/16;return [Math.round((.5+.5*Math.cos(a))*1e4)/1e4,Math.round((.5+.5*Math.sin(a))*1e4)/1e4] as [number,number];});
 return undefined;
}
const validOutline=(s:IndependentSlab)=>s.outline===undefined||Array.isArray(s.outline)&&s.outline.length>=3&&s.outline.length<=64&&s.outline.every(p=>Array.isArray(p)&&p.length===2&&p.every(v=>Number.isFinite(v)&&v>=-1e-6&&v<=1+1e-6))&&outlineArea(slabCorners(s))!==null;
/** Turn picked corners into a slab. Returns null when the sides cross or it is too small. */
export function slabFromCorners(base:Omit<IndependentSlab,"x"|"z"|"widthM"|"depthM"|"outline">,points:readonly [number,number][]):IndependentSlab|null{
 if(points.length<3||outlineArea(points as [number,number][])===null)return null;
 const mm=(n:number)=>Math.round(n*1000)/1000,xs=points.map(p=>p[0]),zs=points.map(p=>p[1]),x=mm(Math.min(...xs)),z=mm(Math.min(...zs)),widthM=mm(Math.max(...xs)-x),depthM=mm(Math.max(...zs)-z);
 if(widthM<.2||depthM<.2)return null;
 const clamp=(n:number)=>Math.max(0,Math.min(1,n)),outline=points.map(p=>[clamp((p[0]-x)/widthM),clamp((p[1]-z)/depthM)] as [number,number]);
 const plain=points.length===4&&outline.every(p=>p.every(v=>v<1e-6||v>1-1e-6));
 const slab:IndependentSlab={...base,x,z,widthM,depthM,...(plain?{}:{outline})};return validSlab(slab)?slab:null;
}
/** Move, add or remove one corner of any slab, keeping the others where they are. */
export function editSlabCorner(s:IndependentSlab,index:number,edit:{to:[number,number]}|{insert:true}|{remove:true}):IndependentSlab|null{
 const points=slabCorners(s),n=points.length;if(!Number.isInteger(index)||index<0||index>=n)return null;
 if("to" in edit)points[index]=edit.to;
 else if("insert" in edit){if(n>=64)return null;const a=points[index],b=points[(index+1)%n];points.splice(index+1,0,[(a[0]+b[0])/2,(a[1]+b[1])/2]);}
 else {if(n<=3)return null;points.splice(index,1);}
 const {x:_x,z:_z,widthM:_w,depthM:_d,outline:_o,...base}=s;return slabFromCorners(base,points);
}
export function validSlab(s:IndependentSlab):boolean{return !!s&&typeof s.id==="string"&&s.id.length>0&&s.id.length<200&&typeof s.levelId==="string"&&s.levelId.length>0&&SLAB_KINDS.includes(s.kind)&&(s.finish===undefined||SLAB_FINISHES.includes(s.finish))&&[s.x,s.z,s.widthM,s.depthM,s.topM,s.thicknessMm].every(n=>Number.isFinite(n)&&Math.abs(n)<=10000)&&s.widthM>=.2&&s.widthM<=100&&s.depthM>=.2&&s.depthM<=100&&s.thicknessMm>=50&&s.thicknessMm<=600&&Math.abs(s.topM)<=30&&validOutline(s);}
export function slabArea(s:IndependentSlab){return s.outline?outlineArea(slabCorners(s))??0:s.widthM*s.depthM;}
export function slabVolume(s:IndependentSlab){return slabArea(s)*s.thicknessMm/1000;}
export function slabCorners(s:IndependentSlab):[number,number][]{if(s.outline)return s.outline.map(([a,b])=>[s.x+a*s.widthM,s.z+b*s.depthM]);return [[s.x,s.z],[s.x+s.widthM,s.z],[s.x+s.widthM,s.z+s.depthM],[s.x,s.z+s.depthM]];}
export function readSlabs(raw:unknown,levels?:ReadonlySet<string>):IndependentSlab[]{
 if(raw===undefined)return [];
 if(!Array.isArray(raw)||raw.length>100)throw Error("Invalid independent slabs");
 const ids=new Set<string>();
 return raw.map(v=>{if(!validSlab(v)||ids.has(v.id)||(levels&&!levels.has(v.levelId)))throw Error("Invalid independent slab geometry");ids.add(v.id);const {id,kind,levelId,x,z,widthM,depthM,topM,thicknessMm,finish,outline}=v;return {id,kind,levelId,x,z,widthM,depthM,topM,thicknessMm,...(finish===undefined?{}:{finish}),...(outline===undefined?{}:{outline:outline.map((p:[number,number])=>[p[0],p[1]] as [number,number])})};});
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
  type SlabMesh = THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>;
  const bodyKey = (s: IndependentSlab, t: number) => JSON.stringify([s.widthM, t, s.depthM, s.outline]);
  /** Centred on the slab like a plain box, so moving and picking work the same for every shape. */
  function body(s: IndependentSlab, t: number): THREE.BufferGeometry {
    if (!s.outline) return new THREE.BoxGeometry(s.widthM, t, s.depthM);
    const g = new THREE.ExtrudeGeometry(shapeOf(s), { depth: t, bevelEnabled: false });
    g.rotateX(-Math.PI / 2); g.translate(0, -t / 2, 0); return g;
  }
  const shapeOf = (s: IndependentSlab) => new THREE.Shape(s.outline!.map(([a, b]) => new THREE.Vector2((a - .5) * s.widthM, (.5 - b) * s.depthM)));
  function syncOverlay(mesh: SlabMesh, slab: IndependentSlab, thickness: number) {
    let overlay = mesh.children.find(c => c.userData.slabFinishOverlay) as THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial> | undefined;
    const finish = slab.finish && slab.finish !== "plain" ? slab.finish : null;
    if (!finish) { if (overlay) { mesh.remove(overlay); overlay.geometry.dispose(); } return; }
    const key = bodyKey(slab, 0);
    if (!overlay || overlay.geometry.userData.key !== key) {
      const geometry: THREE.BufferGeometry = slab.outline ? new THREE.ShapeGeometry(shapeOf(slab)) : new THREE.PlaneGeometry(slab.widthM, slab.depthM);
      geometry.userData.key = key;
      const uv = geometry.getAttribute("uv");
      if (!slab.outline) for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getX(i) * slab.widthM, uv.getY(i) * slab.depthM);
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
        mesh = new THREE.Mesh(body(slab, thickness), material);
        mesh.geometry.userData.key = bodyKey(slab, thickness);
        mesh.userData.slabId = slab.id;
        mesh.receiveShadow = true;
        meshes.set(slab.id, mesh);
        group.add(mesh);
      } else {
        if (mesh.geometry.userData.key !== bodyKey(slab, thickness)) {
          mesh.geometry.dispose();
          mesh.geometry = body(slab, thickness);
          mesh.geometry.userData.key = bodyKey(slab, thickness);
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
export function addIndependentSlab(slabs:IndependentSlab[],id:string,levelId:string,kind:SlabKind,x:number,z:number,shape:SlabShape="rectangle"):IndependentSlab[]{
 const outline=slabShapeOutline(shape),next:IndependentSlab={id,levelId,kind,x,z,widthM:3,depthM:3,topM:.01,thicknessMm:100,...(outline?{outline}:{})};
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
