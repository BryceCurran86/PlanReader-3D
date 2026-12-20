import * as THREE from "three";
export type FenceStyle="timber"|"colorbond"|"block"|"rendered";
export type FenceGate={edge:number;center:number;widthM:number};
export type FenceSettings={style:FenceStyle;heightM:number;color:string;gates?:FenceGate[]};
export type SitePoint=[number,number];
export type SiteEvidence={sourceSha256:string;pageIndex:number;dwellingPageIndex?:number;registration:"matched_named_metric_controls_review"|"matched_dwelling_outline_review";status:"review_only"};
export type SiteBounds={minX:number;maxX:number;minZ:number;maxZ:number;verticesXZ?:SitePoint[];evidence?:SiteEvidence};
export function siteCorners(b:SiteBounds):SitePoint[]{return b.verticesXZ??[[b.minX,b.minZ],[b.maxX,b.minZ],[b.maxX,b.maxZ],[b.minX,b.maxZ]];}
export function siteArea(b:SiteBounds){const p=siteCorners(b);return Math.abs(p.reduce((sum,a,i)=>{const q=p[(i+1)%p.length];return sum+a[0]*q[1]-q[0]*a[1];},0))/2;}
export function sitePerimeter(b:SiteBounds){const p=siteCorners(b);return p.reduce((sum,a,i)=>{const q=p[(i+1)%p.length];return sum+Math.hypot(q[0]-a[0],q[1]-a[1]);},0);}
const cross=(a:SitePoint,b:SitePoint,c:SitePoint)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
const on=(a:SitePoint,b:SitePoint,p:SitePoint)=>Math.abs(cross(a,b,p))<1e-8&&p[0]>=Math.min(a[0],b[0])-1e-8&&p[0]<=Math.max(a[0],b[0])+1e-8&&p[1]>=Math.min(a[1],b[1])-1e-8&&p[1]<=Math.max(a[1],b[1])+1e-8;
function intersects(a:SitePoint,b:SitePoint,c:SitePoint,d:SitePoint){return cross(a,b,c)*cross(a,b,d)<0&&cross(c,d,a)*cross(c,d,b)<0||on(a,b,c)||on(a,b,d)||on(c,d,a)||on(c,d,b);}
export function validSiteEvidence(e:unknown):e is SiteEvidence{if(!e||typeof e!=="object")return false;const x=e as SiteEvidence;return typeof x.sourceSha256==="string"&&/^[a-f0-9]{64}$/i.test(x.sourceSha256)&&Number.isInteger(x.pageIndex)&&x.pageIndex>=0&&(x.registration==="matched_dwelling_outline_review"&&x.dwellingPageIndex===undefined||x.registration==="matched_named_metric_controls_review"&&typeof x.dwellingPageIndex==="number"&&Number.isInteger(x.dwellingPageIndex)&&x.dwellingPageIndex>=0&&x.pageIndex!==x.dwellingPageIndex)&&x.status==="review_only";}
export function importSiteBoundary(raw:unknown,expectedSha:string):SiteBounds{
 if(!raw||typeof raw!=="object")throw Error("Invalid site boundary record");const r=raw as SiteEvidence&{verticesXZ:SitePoint[]};
 if(!validSiteEvidence(r)||r.sourceSha256.toLowerCase()!==expectedSha.toLowerCase()||!Array.isArray(r.verticesXZ)||r.verticesXZ.length<3||r.verticesXZ.length>100||!r.verticesXZ.every(p=>Array.isArray(p)&&p.length===2&&p.every(n=>typeof n==="number"&&Number.isFinite(n))))throw Error("Boundary source or registration does not match this drawing");
 const p=r.verticesXZ.map(v=>[...v] as SitePoint),b:SiteBounds={minX:Math.min(...p.map(v=>v[0])),maxX:Math.max(...p.map(v=>v[0])),minZ:Math.min(...p.map(v=>v[1])),maxZ:Math.max(...p.map(v=>v[1])),verticesXZ:p,evidence:{sourceSha256:r.sourceSha256,pageIndex:r.pageIndex,dwellingPageIndex:r.dwellingPageIndex,registration:r.registration,status:r.status}};
 if(!validSiteBounds(b))throw Error("Invalid or intersecting property polygon");return b;
}

export const FENCE_STYLES:readonly FenceStyle[]=["timber","colorbond","block","rendered"];
export const DEFAULT_FENCE:FenceSettings={style:"colorbond",heightM:1.8,color:"#626c68"};
export function validSiteBounds(b:SiteBounds){
 if(!b||![b.minX,b.maxX,b.minZ,b.maxZ].every(n=>Number.isFinite(n)&&Math.abs(n)<=10000)||b.maxX-b.minX<.5||b.maxZ-b.minZ<.5||b.maxX-b.minX>1000||b.maxZ-b.minZ>1000)return false;
 if(b.evidence!==undefined&&(!b.verticesXZ||!validSiteEvidence(b.evidence)))return false;
 if(b.verticesXZ===undefined)return true;
 const p=b.verticesXZ;if(!Array.isArray(p)||p.length<3||p.length>100||!p.every(v=>Array.isArray(v)&&v.length===2&&v.every(n=>Number.isFinite(n)&&Math.abs(n)<=10000)))return false;
 if(Math.abs(Math.min(...p.map(v=>v[0]))-b.minX)>1e-6||Math.abs(Math.max(...p.map(v=>v[0]))-b.maxX)>1e-6||Math.abs(Math.min(...p.map(v=>v[1]))-b.minZ)>1e-6||Math.abs(Math.max(...p.map(v=>v[1]))-b.maxZ)>1e-6)return false;
 for(let i=0;i<p.length;i++){for(let j=i+1;j<p.length;j++){if(Math.hypot(p[i][0]-p[j][0],p[i][1]-p[j][1])<.1)return false;if(j===i+1||(i===0&&j===p.length-1))continue;if(intersects(p[i],p[(i+1)%p.length],p[j],p[(j+1)%p.length]))return false;}}
 return siteArea(b)>=1;
}
export function validFence(s:FenceSettings){return FENCE_STYLES.includes(s.style)&&Number.isFinite(s.heightM)&&s.heightM>=.6&&s.heightM<=3&&/^#[0-9a-f]{6}$/i.test(s.color)&&(s.gates===undefined||Array.isArray(s.gates)&&s.gates.length<=100&&s.gates.every(g=>!!g&&Number.isInteger(g.edge)&&g.edge>=0&&g.edge<100&&Number.isFinite(g.center)&&g.center>0&&g.center<1&&Number.isFinite(g.widthM)&&g.widthM>=.6&&g.widthM<=6));}
/** One shared gate layout for visuals and takeoff. Invalid or overlapping gates
 * are not silently resized or subtracted; report unresolved count. */
export function fenceLayout(bounds:SiteBounds,settings:FenceSettings){
 if(!validSiteBounds(bounds)||!validFence(settings))throw Error("Invalid fence design");
 const corners=siteCorners(bounds),segments:{a:SitePoint;b:SitePoint;gate:boolean;edge:number;gateIndex?:number}[]=[];
 let unresolved=0;
 for(const g of settings.gates??[])if(g.edge>=corners.length)unresolved++;
 for(let i=0;i<corners.length;i++){
  const a=corners[i],b=corners[(i+1)%corners.length],len=Math.hypot(b[0]-a[0],b[1]-a[1]);
  const gates=(settings.gates??[]).map((g,index)=>({...g,index})).filter(g=>g.edge===i).map(g=>({lo:g.center*len-g.widthM/2,hi:g.center*len+g.widthM/2,index:g.index})).sort((a,b)=>a.lo-b.lo);
  const at=(d:number):SitePoint=>[a[0]+(b[0]-a[0])*d/len,a[1]+(b[1]-a[1])*d/len];
  let cursor=0;
  const add=(lo:number,hi:number,gate:boolean,gateIndex?:number)=>{if(hi-lo>1e-8)segments.push({a:at(lo),b:at(hi),gate,edge:i,gateIndex});};
  for(const g of gates){if(g.lo<cursor+.05||g.hi>len-.05){unresolved++;continue;}add(cursor,g.lo,false);add(g.lo,g.hi,true,g.index);cursor=g.hi;}
  add(cursor,len,false);
 }
 const length=(gate:boolean)=>segments.filter(s=>s.gate===gate).reduce((n,s)=>n+Math.hypot(s.b[0]-s.a[0],s.b[1]-s.a[1]),0);
 return {segments,fenceM:length(false),gateM:length(true),gateCount:segments.filter(s=>s.gate).length,unresolved};
}
export function copyFenceSettings(s:FenceSettings):FenceSettings{return {style:s.style,heightM:s.heightM,color:s.color,...(s.gates?{gates:s.gates.map(g=>({...g}))}:{})};}
/** Local polygon vertex edit never modifies registered plan evidence. */
export function moveFenceVertex(bounds:SiteBounds,index:number,point:SitePoint):SiteBounds|null{
 if(bounds.evidence||!validSiteBounds(bounds)||!Number.isInteger(index)||index<0||index>=siteCorners(bounds).length||!point.every(Number.isFinite))return null;
 const p=siteCorners(bounds).map((v,i)=>(i===index?[...point]:[...v]) as SitePoint);
 const next={minX:Math.min(...p.map(v=>v[0])),maxX:Math.max(...p.map(v=>v[0])),minZ:Math.min(...p.map(v=>v[1])),maxZ:Math.max(...p.map(v=>v[1])),verticesXZ:p};
 return validSiteBounds(next)?next:null;
}
export function fenceTexture(style:FenceStyle){
 const size=64,data=new Uint8Array(size*size*4);
 for(let y=0;y<size;y++)for(let x=0;x<size;x++){
  let v=255;
  if(style==="timber")v=x%16<2?105:220+Math.round(25*Math.sin(x*2+y*.13));
  if(style==="colorbond")v=205+Math.round(50*Math.sin(x*Math.PI/8)**2);
  if(style==="block")v=y%16<2||(x+(Math.floor(y/16)%2)*16)%32<2?145:239;
  const i=(y*size+x)*4;data[i]=data[i+1]=data[i+2]=v;data[i+3]=255;
 }
 const t=new THREE.DataTexture(data,size,size);t.colorSpace=THREE.SRGBColorSpace;t.wrapS=t.wrapT=THREE.RepeatWrapping;t.magFilter=THREE.LinearFilter;t.minFilter=THREE.LinearMipmapLinearFilter;t.generateMipmaps=true;t.needsUpdate=true;return t;
}
/** Presentation only, one surface per boundary edge, no collision or construction quantities. */
export function createSiteFence(scene:THREE.Object3D){
 const group=new THREE.Group();group.name="Visual property fence";scene.add(group);let key="";
 const material=new THREE.MeshStandardMaterial({roughness:.92,side:THREE.DoubleSide});const gateMaterial=new THREE.MeshStandardMaterial({color:0x45413b,roughness:.8,side:THREE.DoubleSide});let texture:THREE.DataTexture|null=null;
 function clear(){for(const m of [...group.children]){group.remove(m);if(m instanceof THREE.Mesh)m.geometry.dispose();}}
 function update(bounds:SiteBounds|null,settings:FenceSettings,visible:boolean){
  group.visible=!!bounds&&visible&&validSiteBounds(bounds)&&validFence(settings);if(!group.visible||!bounds)return;
  const next=JSON.stringify([bounds,settings]);if(next===key)return;key=next;clear();texture?.dispose();texture=fenceTexture(settings.style);material.map=texture;material.color.set(settings.color);material.needsUpdate=true;
  const h=settings.heightM;
  for(const {a,b,gate,edge,gateIndex} of fenceLayout(bounds,settings).segments){const length=Math.hypot(b[0]-a[0],b[1]-a[1]);
   const g=new THREE.PlaneGeometry(length,h);const uv=g.getAttribute("uv");for(let j=0;j<uv.count;j++)uv.setXY(j,uv.getX(j)*length,uv.getY(j)*h);uv.needsUpdate=true;
   const m=new THREE.Mesh(g,gate?gateMaterial:material);m.name=gate?"Provisional fence gate":"Fence panel";m.userData.fenceEdge=edge;m.userData.gateIndex=gateIndex;m.position.set((a[0]+b[0])/2,h/2,(a[1]+b[1])/2);m.rotation.y=-Math.atan2(b[1]-a[1],b[0]-a[0]);group.add(m);
  }
 }
 return {update,pick(ray:THREE.Raycaster){if(!group.visible)return null;group.updateMatrixWorld(true);const hit=ray.intersectObjects(group.children,false)[0];return hit?{edge:hit.object.userData.fenceEdge as number,gateIndex:hit.object.userData.gateIndex as number|undefined,point:[hit.point.x,hit.point.z] as SitePoint}:null;},dispose(){clear();texture?.dispose();material.dispose();gateMaterial.dispose();scene.remove(group);}};
}

/** Place or adjust one gate against the aimed fence edge. Reject unresolved or overlapping geometry. */
export function editGateAt(bounds:SiteBounds,fence:FenceSettings,edge:number,point:SitePoint,widthM:number,index?:number):FenceSettings|null{
 if(!validSiteBounds(bounds)||!validFence(fence)||!Number.isInteger(edge)||edge<0||edge>=siteCorners(bounds).length||!point.every(Number.isFinite))return null;
 const p=siteCorners(bounds),a=p[edge],b=p[(edge+1)%p.length],dx=b[0]-a[0],dz=b[1]-a[1],len=Math.hypot(dx,dz);
 const center=((point[0]-a[0])*dx+(point[1]-a[1])*dz)/(len*len);
 const gate={edge,center,widthM},gates=[...(fence.gates??[])];
 if(index===undefined)gates.push(gate);else if(Number.isInteger(index)&&index>=0&&index<gates.length)gates[index]=gate;else return null;
 const next={...fence,gates};
 return validFence(next)&&fenceLayout(bounds,next).unresolved===0?next:null;
}
