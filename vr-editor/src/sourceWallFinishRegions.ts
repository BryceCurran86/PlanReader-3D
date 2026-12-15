/** Read-only source finish region geometry. Never an editable or priced quantity. */
import * as THREE from "three";
import type {EditorObject, WorkspaceScope} from "./types.ts";

export interface WallFinishRegion {
  regionId:string; objectId:string; canonicalObjectId:string; objectRevision:string;
  originalGeometryRef:string; physicalFaceId:string; wallLocalFrameId:string;
  sourceSha256:string; snapshotId:string; finishCode:string; semanticFinish:string;
  areaM2:number; localTriangles:[number,number][]; originAtStart:boolean;
  faceSide:1|-1; placementEvidenceIds:string[]; renderState:"review"; commercialAuthority:false;
}
const finite=(x:unknown):x is number=>typeof x==="number"&&Number.isFinite(x);
const id=(x:unknown):x is string=>typeof x==="string"&&x.trim().length>0;
function signedArea(a:number[],b:number[],c:number[]) {
  return ((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))/2;
}
export function validatedWallFinishRegions(rows:readonly EditorObject[],scope:WorkspaceScope,raw:unknown):WallFinishRegion[]{
  if(raw===undefined)return [];
  if(!Array.isArray(raw)||raw.length>20000)throw Error("invalid wall finish regions");
  const owners=new Map(rows.map(o=>[o.objectId,o])), seen=new Set<string>();
  const out:WallFinishRegion[]=[]; let triangles=0;
  const sides=new Map<string,string>();
  for(const item of raw){
    if(!item||typeof item!=="object"||Array.isArray(item))throw Error("invalid finish region");
    const r=item as WallFinishRegion, row=owners.get(r.objectId), g=row?.geometry;
    if(!row||row.renderState!=="verified"||row.objectType!=="wall"||g?.kind!=="wallFace"
      ||!id(r.regionId)||seen.has(r.regionId)||!id(r.physicalFaceId)||!id(r.wallLocalFrameId)
      ||!id(r.finishCode)||!id(r.semanticFinish)||!id(r.canonicalObjectId)
      ||r.canonicalObjectId!==row.canonicalObjectId||r.objectRevision!==row.objectRevision
      ||!id(r.originalGeometryRef)||r.originalGeometryRef!==row.source.originalGeometryRef
      ||r.sourceSha256!==scope.sourceSha256||r.snapshotId!==scope.snapshotId
      ||r.renderState!=="review"||r.commercialAuthority!==false
      ||typeof r.originAtStart!=="boolean"||![-1,1].includes(r.faceSide)
      ||!Array.isArray(r.placementEvidenceIds)||!r.placementEvidenceIds.length
      ||!r.placementEvidenceIds.every(id)||!finite(r.areaM2)||r.areaM2<=0
      ||!Array.isArray(r.localTriangles)||r.localTriangles.length<3
      ||r.localTriangles.length%3!==0||r.localTriangles.length>6000)
      throw Error("finish region authority or geometry mismatch");
    const length=Math.hypot(g.end[0]-g.start[0],g.end[1]-g.start[1]);
    if(length<=1e-8||!r.localTriangles.every(p=>Array.isArray(p)&&p.length===2
      &&p.every(finite)&&p[0]>=-1e-8&&p[0]<=length+1e-8&&p[1]>=-1e-8&&p[1]<=g.heightM+1e-8))
      throw Error("finish region outside wall");
    const sideKey=JSON.stringify([r.objectId,r.faceSide]);
    const faceKey=JSON.stringify([r.physicalFaceId,r.wallLocalFrameId,r.originAtStart]);
    if(sides.has(sideKey)&&sides.get(sideKey)!==faceKey)throw Error('competing finish face side');
    sides.set(sideKey,faceKey);
    let area=0;
    for(let i=0;i<r.localTriangles.length;i+=3){
      const a=Math.abs(signedArea(...r.localTriangles.slice(i,i+3) as [[number,number],[number,number],[number,number]]));
      if(a<=1e-10)throw Error("degenerate finish triangle");
      area+=a;
    }
    if(Math.abs(area-r.areaM2)>1e-7)throw Error("finish area mismatch");
    triangles+=r.localTriangles.length/3;
    if(triangles>20000)throw Error("finish triangle cap");
    seen.add(r.regionId);out.push(r);
  }
  return out;
}

export function displayWallFinishRegion(region:WallFinishRegion,row:EditorObject):THREE.Mesh|null{
  const g=row.geometry;if(g?.kind!=="wallFace")return null;
  const dx=g.end[0]-g.start[0],dz=g.end[1]-g.start[1],length=Math.hypot(dx,dz);
  if(length<=1e-8)return null;
  const nx=-dz/length*region.faceSide,nz=dx/length*region.faceSide;
  const point=([u,z]:[number,number])=>{
    const t=(region.originAtStart?u:length-u)/length;
    return [g.start[0]+t*dx+nx*.001,z,g.start[1]+t*dz+nz*.001];
  };
  const vertices:number[]=[];
  for(let i=0;i<region.localTriangles.length;i+=3){
    const a=region.localTriangles[i],b=region.localTriangles[i+1],c=region.localTriangles[i+2];
    const sign=signedArea(a,b,c)*(region.originAtStart?1:-1);
    vertices.push(...point(a),...point(sign*region.faceSide>0?b:c),
                  ...point(sign*region.faceSide>0?c:b));
  }
  const geometry=new THREE.BufferGeometry();
  geometry.setAttribute("position",new THREE.Float32BufferAttribute(vertices,3));
  geometry.computeVertexNormals();
  // Illustrative material tint, not an invented manufacturer/colour specification.
  const tile=/tile|ceramic/i.test(region.semanticFinish);
  const paint=/paint/i.test(region.semanticFinish);
  const material=new THREE.MeshStandardMaterial({color:tile?0x9aaeb4:paint?0xe8dfcb:0xb6ada3,
      roughness:tile ? .45 : .85,side:THREE.FrontSide,polygonOffset:true,
      polygonOffsetFactor:-1,polygonOffsetUnits:-1});
  const mesh=new THREE.Mesh(geometry,material);
  mesh.userData.wallFinishReview=true;
  mesh.userData.finishRegionId=region.regionId;
  mesh.userData.finishCode=region.finishCode;
  return mesh;
}
