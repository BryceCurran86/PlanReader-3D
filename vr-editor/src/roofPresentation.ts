import {lowestFloorDrop} from "./steppedFloors.ts";
import {rawSectionGeometry,intersectRoofSections} from "./roofSectionUnion.ts";
import {localOutline} from "./localOutline.ts";
import {validSkylights} from "./skylightGeometry.ts";
import type {SkylightSpec} from "./skylightGeometry.ts";
import type {DraftShell} from "./connectedDraftShell.ts";
type V=[number,number,number];
type Kind="skin"|"soffit"|"fascia"|"gutter"|"downpipe"|"ridge"|"bargeboard"|"flashing"|"verandah-post"|"verandah-beam"|"verandah-roof"|"verandah-base"|"verandah-cap";
export type RoofPart="roof"|"gable"|"skin"|"soffit"|"fascia"|"gutter"|"downpipe"|"ridge"|"bargeboard"|"flashing"|"verandah-post"|"verandah-beam"|"verandah-roof"|"verandah-base"|"verandah-cap";
export type RoofMaterial="steel"|"tile"|"painted"|"timber"|"aluminium";
export type RoofDimension="overhangM"|"fasciaM"|"gutterWidthM"|"gutterDepthM"|"pipeDiameterM"|"pipePosition"|"ridgeWidthM"|"bargeHeightM"|"facePitchDeg";
export type VerandahOptions={postPositions?:Record<string,number>;side:"north"|"south"|"east"|"west";depthM:number;postWidthM:number;beamHeightM:number;beamWidthM:number};
export type GableDraft={id:string;vertices:V[];connection?:{sectionId:string;end:"start"|"end"}};
export type RoofSection={id:string;levelId:string;kind:"flat"|"gable"|"skillion"|"hip";x:number;z:number;y:number;width:number;depth:number;pitch:number;ridge:"x"|"z";
 /** A single slope may rise to its near side instead of its far one, cover only part of its rectangle, and pass over a roof of another layer. */
 high?:"max"|"min";outline?:[number,number][];layer?:number;
 /** Outline edge, the wall it hangs past and how far: that edge goes where the wall goes. */
 follows?:[number,string,number][]};
export type RoofPost={id:string;levelId:string;x:number;z:number;widthM:number;heightM:number};
export type RoofBeam={id:string;levelId:string;from:[number,number,number];to:[number,number,number];widthM:number;depthM:number};
export type RoofOptions={posts?:RoofPost[];beams?:RoofBeam[];gables?:GableDraft[];sections?:RoofSection[];skylights?:SkylightSpec[];verandah?:VerandahOptions;componentDimensions?:Record<string,Partial<Record<RoofDimension,number>>>;overhangM:number;fasciaM:number;gutterWidthM:number;gutterDepthM:number;materials:Partial<Record<RoofPart,{color:number;material:RoofMaterial}>>; componentMaterials?:Record<string,{color:number;material:RoofMaterial}>};
export const DEFAULT_ROOF_OPTIONS:RoofOptions={overhangM:.30,fasciaM:.17,gutterWidthM:.13,gutterDepthM:.14,materials:{}};
export function validRoofOptions(o:RoofOptions){return validRoofPosts(o.posts)&&validRoofBeams(o.beams)&&validGableDrafts(o.gables)&&validRoofSections(o.sections)&&validRoofConnections(o)&&(o.skylights===undefined||validSkylights(o.skylights))&&validVerandah(o.verandah)&&validComponentDimensions(o)&& Number.isFinite(o.overhangM)&&o.overhangM>=.05&&o.overhangM<=1.2&&Number.isFinite(o.fasciaM)&&o.fasciaM>=.075&&o.fasciaM<=.35&&Number.isFinite(o.gutterWidthM)&&o.gutterWidthM>=.075&&o.gutterWidthM<=.30&&Number.isFinite(o.gutterDepthM)&&o.gutterDepthM>=.05&&o.gutterDepthM<=.25&&Object.entries(o.materials).every(([part,m])=>["roof","gable","skin","soffit","fascia","gutter","downpipe","ridge","bargeboard","flashing","verandah-post","verandah-beam","verandah-roof","verandah-base","verandah-cap"].includes(part)&&m&&Number.isInteger(m.color)&&m.color>=0&&m.color<=0xffffff&&["steel","tile","painted","timber","aluminium"].includes(m.material))&&(!o.componentMaterials||Object.keys(o.componentMaterials).length<=64&&Object.entries(o.componentMaterials).every(([id,m])=>/^(roof|skin|soffit|fascia|gutter|gable|downpipe|ridge|bargeboard|flashing|verandah-post|verandah-beam|verandah-roof|verandah-base|verandah-cap)@(west|east|north|south)(?:~\d{1,2})?$/.test(id)&&m&&Number.isInteger(m.color)&&m.color>=0&&m.color<=0xffffff&&["steel","tile","painted","timber","aluminium"].includes(m.material)));}
export function roofPartOptions(id:string):RoofPart|null{const part=id.split(":").pop()?.split("@")[0];return ["roof","gable","skin","soffit","fascia","gutter","downpipe","ridge","bargeboard","flashing","verandah-post","verandah-beam","verandah-roof","verandah-base","verandah-cap"].includes(part??"")?part as RoofPart:null;}

type Part={kind:Kind;id:string;vertices:V[]};
type GutterEdge={side:string;a:V;b:V;nx:number;nz:number;drains:boolean};
type GutterRun=GutterEdge&{width:number;depth:number};
/** Return the trough around corners, but do not invent full-length gutters
 * climbing non-draining gable rakes. Short connectors between eaves join.
 * This is an editable visual preview, not a source drainage design. */
export function connectedGutterPreview(edges:readonly GutterEdge[],options:RoofOptions):Part[]{
 const parts=new Map<string,Part>(),n=edges.length;
 if(n<3)return [];
 const length=(e:GutterEdge)=>Math.hypot(e.b[0]-e.a[0],e.b[2]-e.a[2]);
 const interp=(a:V,b:V,t:number)=>a.map((v,j)=>v+(b[j]-v)*t) as V;
 const at=(i:number)=>edges[(i+n)%n];
 const runs:GutterRun[]=[];
 const add=(e:GutterEdge,a:V,b:V)=>{
  if(Math.hypot(b[0]-a[0],b[2]-a[2])<1e-5)return;
  runs.push({...e,a,b,width:roofDimension(options,"gutter@"+e.side,"gutterWidthM"),depth:roofDimension(options,"gutter@"+e.side,"gutterDepthM")});
 };
 for(let i=0;i<n;i++){
  const e=edges[i],len=length(e);if(len<1e-5)continue;
  if(e.drains){add(e,e.a,e.b);continue;}
  const prev=at(i-1),next=at(i+1);
  // Nominal 300mm return, extends no more than 450mm on wide profiles.
  const r=Math.min(.45,Math.max(.30,2*roofDimension(options,"gutter@"+e.side,"gutterWidthM")));
  const before=prev.drains,after=next.drains;
  if(before&&after&&len<=2*r){add(e,e.a,e.b);continue;}
  if(before)add(e,e.a,interp(e.a,e.b,Math.min(1,r/len)));
  if(after)add(e,interp(e.a,e.b,Math.max(0,1-r/len)),e.b);
 }
 const same=(a:V,b:V)=>Math.hypot(a[0]-b[0],a[1]-b[1],a[2]-b[2])<1e-5;
 const profile=(run:GutterRun)=>[[.015,1],[run.width,1],[run.width,.30],[run.width-.025,.30],[.015,.30]] as [number,number][];
 const section=(run:GutterRun,p:V,other?:GutterRun):V[]=>{
  const own=profile(run),adj=other?profile(other):null;
  return own.map(([w,h],i)=>{
   if(other&&adj){
    const [v,k]=adj[i],dot=run.nx*other.nx+run.nz*other.nz,den=1-dot*dot;
    if(den>1e-8){
     const a=(w-dot*v)/den,b=(v-dot*w)/den;
     if(Math.hypot(a*run.nx+b*other.nx,a*run.nz+b*other.nz)<4*Math.max(run.width,other.width)){
      return [p[0]+a*run.nx+b*other.nx,p[1]-Math.max(h*run.depth,k*other.depth),p[2]+a*run.nz+b*other.nz] as V;
     }
    }
    // Near-collinear runs: one shared cross section, not two independent caps.
    if(dot>.999){
     const nx=run.nx+other.nx,nz=run.nz+other.nz,l=Math.hypot(nx,nz),r=Math.max(w,v);
     return [p[0]+nx/l*r,p[1]-Math.max(h*run.depth,k*other.depth),p[2]+nz/l*r] as V;
    }
   }
   return [p[0]+run.nx*w,p[1]-run.depth*h,p[2]+run.nz*w] as V;
  });
 };
 const quad=(id:string,a:V,b:V,c:V,d:V)=>{let part=parts.get(id);if(!part){part={id,kind:"gutter",vertices:[]};parts.set(id,part);}part.vertices.push(a,b,c,a,c,d);};
 for(let i=0;i<runs.length;i++){
  const run=runs[i],prev=runs[(i+runs.length-1)%runs.length],next=runs[(i+1)%runs.length];
  const before=prev!==run&&same(prev.b,run.a)?prev:undefined,after=next!==run&&same(run.b,next.a)?next:undefined;
  const a=section(run,run.a,before),b=section(run,run.b,after),id="gutter@"+run.side;
  // Outer lip, open trough bottom and inner wall. No solid top.
  for(const [j,k] of [[0,1],[1,2],[2,3],[4,0]])quad(id,a[j],b[j],b[k],a[k]);
  if(!before)quad(id,a[0],a[1],a[2],a[4]);
  if(!after)quad(id,b[4],b[2],b[1],b[0]);
  else{
   const c=section(after,after.a,run);
   for(const [j,k] of [[0,1],[1,2],[2,3],[4,0]])if(!same(b[j],c[j])||!same(b[k],c[k]))quad(id,b[j],c[j],c[k],b[k]);
  }
 }
 return [...parts.values()];
}

const EPS=1e-6;
type RoofPlane={x:number;z:number;h:number};
const planeY=(p:RoofPlane,x:number,z:number)=>p.x*x+p.z*z+p.h;
/** Local gable/flat shell is the lower envelope of its actual roof planes.
 * Verify that relationship on the original skin before extending it. */
export function roofSkinPlanes(skin:readonly V[]):RoofPlane[]|null{
 const planes:RoofPlane[]=[];
 for(let i=0;i+2<skin.length;i+=3){
  const [a,b,c]=skin.slice(i,i+3),dx=b[0]-a[0],dz=b[2]-a[2],ex=c[0]-a[0],ez=c[2]-a[2],det=dx*ez-dz*ex;
  if(Math.abs(det)<1e-10)continue;
  const x=((b[1]-a[1])*ez-(c[1]-a[1])*dz)/det,z=(dx*(c[1]-a[1])-ex*(b[1]-a[1]))/det,h=a[1]-x*a[0]-z*a[2];
  if(![x,z,h].every(Number.isFinite))return null;
  if(!planes.some(p=>Math.hypot(p.x-x,p.z-z,p.h-h)<1e-6))planes.push({x,z,h});
 }
 if(!planes.length||planes.length>2)return null;
 return skin.every(v=>Math.abs(v[1]-Math.min(...planes.map(p=>planeY(p,v[0],v[2]))))<1e-5)?planes:null;
}
const onRoof=(planes:readonly RoofPlane[],x:number,z:number):V=>[x,Math.min(...planes.map(p=>planeY(p,x,z))),z];
/** Clip every projected overhang polygon to each actual roof face. This
 * avoids a twisted quad where its outer edge crosses the ridge at a
 * different parameter from its inner edge. */
function roofPlaneStrip(vertices:readonly V[],planes:readonly RoofPlane[]):V[]{
 const output:V[]=[];
 for(const plane of planes){
  let poly=vertices.map(v=>[v[0],planeY(plane,v[0],v[2]),v[2]] as V);
  for(const other of planes){
   if(other===plane)continue;
   const clipped:V[]=[];
   const diff=(v:V)=>planeY(plane,v[0],v[2])-planeY(other,v[0],v[2]);
   for(let i=0;i<poly.length;i++){
    const a=poly[i],b=poly[(i+1)%poly.length],da=diff(a),db=diff(b),inside=da<=EPS,next=db<=EPS;
    if(inside)clipped.push(a);
    if(inside!==next&&Math.abs(da-db)>1e-12){const t=da/(da-db),x=a[0]+(b[0]-a[0])*t,z=a[2]+(b[2]-a[2])*t;clipped.push([x,planeY(plane,x,z),z]);}
   }
   poly=clipped;
  }
  for(let i=1;i+1<poly.length;i++){
   const [a,b,c]=[poly[0],poly[i],poly[i+1]];
   if(Math.abs((b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0]))>1e-10)output.push(a,b,c);
  }
 }
 return output;
}
/** Cap the ridge using the actual covering triangles, including eaves.
 * Trim the cap to their plan extent so it cannot float beyond the barge. */
function ridgeCover(skin:readonly V[],planes:readonly RoofPlane[],half:number):V[]{
 if(planes.length!==2)return [];
 const [a,b]=planes,gradient=Math.hypot(a.x-b.x,a.z-b.z);
 if(gradient<EPS)return [];
 const distance=(v:V)=>(planeY(a,v[0],v[2])-planeY(b,v[0],v[2]))/gradient;
 const clip=(poly:V[],sign:number)=>{
  const out:V[]=[];
  for(let i=0;i<poly.length;i++){
   const p=poly[i],q=poly[(i+1)%poly.length],dp=sign*distance(p)-half,dq=sign*distance(q)-half;
   if(dp<=EPS)out.push(p);
   if((dp<=EPS)!==(dq<=EPS)&&Math.abs(dp-dq)>1e-12){const t=dp/(dp-dq);out.push(p.map((v,j)=>v+(q[j]-v)*t) as V);}
  }
  return out;
 };
 const out:V[]=[];
 for(let i=0;i+2<skin.length;i+=3){
  const poly=clip(clip(skin.slice(i,i+3),1),-1);
  for(let j=1;j+1<poly.length;j++){
   const [p,q,r]=[poly[0],poly[j],poly[j+1]];
   if(Math.abs((q[0]-p[0])*(r[2]-p[2])-(q[2]-p[2])*(r[0]-p[0]))<1e-10)continue;
   out.push(...[p,q,r].map(v=>[v[0],v[1]+.006,v[2]] as V));
  }
 }
 return out;
}
/** Outer trim must split at an actual ridge crossing, too. */
function roofEdgeChain(a:V,b:V,planes:readonly RoofPlane[]):V[]{
 if(planes.length!==2)return [a,b];
 const [p,q]=planes,diff=(v:V)=>planeY(p,v[0],v[2])-planeY(q,v[0],v[2]),da=diff(a),db=diff(b);
 if(da*db>=-1e-12||Math.abs(da-db)<EPS)return [a,b];
 const t=da/(da-db);
 return [a,onRoof(planes,a[0]+(b[0]-a[0])*t,a[2]+(b[2]-a[2])*t),b];
}

/** The canonical roof includes vertical gable closure triangles. Treat these
 * as wall infill rather than applying metal roofing to the entire facade. */
export function roofSkinAndGables(vertices:readonly V[]){
 const skin:V[]=[],gables:V[]=[];
 for(let i=0;i+2<vertices.length;i+=3){
  const [a,b,c]=vertices.slice(i,i+3);
  const area=Math.abs((b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0]));
  (area>EPS?skin:gables).push(a,b,c);
 }
 return {skin,gables};
}
/** Presentation-only eaves, continuous mitred corners and gutters for an
 * unambiguous rectangular, axis-aligned flat/gable roof. Never extrapolate
 * over concave plans or invent hips/valleys. Does not change shell quantities. */
export function roofPresentationParts(shell:DraftShell,options:RoofOptions=DEFAULT_ROOF_OPTIONS):Part[]{
 if(!validRoofOptions(options))return [];
 const roof=shell.surfaces.find(s=>s.kind==="roof");if(!roof)return [];
 const {skin}=roofSkinAndGables(roof.vertices);if(skin.length<6)return [];
 const planes=roofSkinPlanes(skin);if(!planes)return [];
 const minX=Math.min(...skin.map(p=>p[0])),maxX=Math.max(...skin.map(p=>p[0])),minZ=Math.min(...skin.map(p=>p[2])),maxZ=Math.max(...skin.map(p=>p[2]));
 const w=maxX-minX,d=maxZ-minZ;if(w<1||d<1||w>200||d>200)return [];
 const near=(a:number,b:number)=>Math.abs(a-b)<EPS;
 const key=(p:V)=>p.map(n=>Math.round(n*1e6)).join(",");
 const edges=new Map<string,{a:V;b:V;n:number}>();
 let area=0;
 for(let i=0;i<skin.length;i+=3){
  const [a,b,c]=skin.slice(i,i+3);area+=Math.abs((b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0]))/2;
  for(const [p,q] of [[a,b],[b,c],[c,a]]){const k=[key(p),key(q)].sort().join("|"),e=edges.get(k);if(e)e.n++;else edges.set(k,{a:p,b:q,n:1});}
 }
 if(Math.abs(area-w*d)>1e-5*Math.max(1,w*d))return irregularRoofTrim(shell,options,skin);
 const boundary=[...edges.values()].filter(e=>e.n===1);
 if(!boundary.length||boundary.some(({a,b})=>!((near(a[0],b[0])&&(near(a[0],minX)||near(a[0],maxX)))||(near(a[2],b[2])&&(near(a[2],minZ)||near(a[2],maxZ))))))return [];
 const low=Math.min(...skin.map(p=>p[1])),high=Math.max(...skin.map(p=>p[1])),rise=high-low;
 const flat=rise<EPS;
 const eaveX=boundary.filter(({a,b})=>near(a[0],b[0])&&near(a[1],low)&&near(b[1],low)).length;
 const eaveZ=boundary.filter(({a,b})=>near(a[2],b[2])&&near(a[1],low)&&near(b[1],low)).length;
 if(!flat&&((eaveX>0)===(eaveZ>0)))return irregularRoofTrim(shell,options,skin);
 const ridgeCoordinate=skin.find(p=>near(p[1],high))!;
 const lowerSpan=eaveX?ridgeCoordinate[0]-minX:ridgeCoordinate[2]-minZ,upperSpan=eaveX?maxX-ridgeCoordinate[0]:maxZ-ridgeCoordinate[2];
 const lowerSlope=flat?0:rise/Math.max(EPS,lowerSpan),upperSlope=flat?0:rise/Math.max(EPS,upperSpan);
 const slopeAt=(p:V)=> (eaveX?p[0]:p[2])<=(eaveX?ridgeCoordinate[0]:ridgeCoordinate[2])?lowerSlope:upperSlope;
 const overhang=options.overhangM;
 const outer=(p:V):V=>{
  const dx=near(p[0],minX)?-overhang:near(p[0],maxX)?overhang:0,dz=near(p[2],minZ)?-overhang:near(p[2],maxZ)?overhang:0;
  return onRoof(planes,p[0]+dx,p[2]+dz);
 };
 const result=new Map<string,Part>();
 let side="";
 const quad=(kind:Kind,a:V,b:V,c:V,d:V)=>{const id=kind+"@"+side;let part=result.get(id);if(!part){part={kind,id,vertices:[]};result.set(id,part);}part.vertices.push(a,b,c,a,c,d);};
 const down=(p:V,h:number):V=>[p[0],p[1]-h,p[2]];
 const drained=new Set<string>();
 for(const {a,b} of boundary){
  side=near(a[0],b[0])?(near(a[0],minX)?"west":"east"):(near(a[2],minZ)?"north":"south");
  const A=outer(a),B=outer(b);
  quad("skin",a,b,B,A);
  quad("soffit",down(a,.14),down(A,.14),down(B,.14),down(b,.14));
  const trim=!flat&&(!near(a[1],low)||!near(b[1],low))?"bargeboard":"fascia";
  const trimHeight=roofDimension(options,trim+"@"+side,trim==="bargeboard"?"bargeHeightM":"fasciaM");
  const trimBottom=(p:V):V=>{
   const cornerX=near(p[0],minX-overhang)||near(p[0],maxX+overhang);
   const cornerZ=near(p[2],minZ-overhang)||near(p[2],maxZ+overhang);
   if(!cornerX||!cornerZ)return down(p,trimHeight);
   const other=side==="west"||side==="east"?(near(p[2],minZ-overhang)?"north":"south"):(near(p[0],minX-overhang)?"west":"east");
   const otherKind=flat?"fascia":trim==="fascia"?"bargeboard":"fascia";
   return down(p,Math.max(trimHeight,roofDimension(options,otherKind+"@"+other,otherKind==="fascia"?"fasciaM":"bargeHeightM")));
  };
  quad(trim,A,B,trimBottom(B),trimBottom(A));
  // Perimeter drip-edge flashing follows the actual sloping trim, with
  // a narrow return onto the roof skin and a folded vertical lip.
  const inset=(p:V,q:V):V=>[p[0]+(q[0]-p[0])*.20,p[1]+(q[1]-p[1])*.20+.003,p[2]+(q[2]-p[2])*.20];
  const raised=(p:V):V=>[p[0],p[1]+.003,p[2]];
  quad("flashing",inset(A,a),inset(B,b),raised(B),raised(A));
  quad("flashing",raised(A),raised(B),down(B,.045),down(A,.045));
  if(!flat&&(!near(a[1],low)||!near(b[1],low)))continue;
  const nx=near(a[0],b[0])?(near(a[0],minX)?-1:1):0,nz=near(a[2],b[2])?(near(a[2],minZ)?-1:1):0;
  const offset=(p:V,t:number,y:number):V=>{
   // At a flat roof corner both runs share the intersection of their offset lines.
   const x=flat&&(near(p[0],minX-overhang)||near(p[0],maxX+overhang))?(near(p[0],minX-overhang)?-1:1):nx;
   const z=flat&&(near(p[2],minZ-overhang)||near(p[2],maxZ+overhang))?(near(p[2],minZ-overhang)?-1:1):nz;
   const other=nx!==0?(z<0?"north":"south"):(x<0?"west":"east");
   const ownWidth=roofDimension(options,"gutter@"+side,"gutterWidthM");
   const otherWidth=roofDimension(options,"gutter@"+other,"gutterWidthM");
   const otherT=t===.015?t:otherWidth+(t-ownWidth);
   const ownDepth=roofDimension(options,"gutter@"+side,"gutterDepthM");
   const otherDepth=roofDimension(options,"gutter@"+other,"gutterDepthM");
   const corner=flat&&x!==0&&z!==0;
   const sharedY=corner?y/ownDepth*Math.max(ownDepth,otherDepth):y;
   return [p[0]+x*(corner&&nx===0?otherT:t),p[1]-sharedY,p[2]+z*(corner&&nz===0?otherT:t)];
  };
  // Recessed open gutter trough with a folded outer lip, not a solid box.
  const width=roofDimension(options,"gutter@"+side,"gutterWidthM"),depth=roofDimension(options,"gutter@"+side,"gutterDepthM"),lip=.025,top=depth*.30;
  const i=offset(A,.015,depth),j=offset(B,.015,depth),k=offset(B,width,depth),l=offset(A,width,depth);
  quad("gutter",i,j,k,l);
  quad("gutter",l,k,offset(B,width,top),offset(A,width,top));
  quad("gutter",offset(A,width,top),offset(B,width,top),offset(B,width-lip,top),offset(A,width-lip,top));
  quad("gutter",offset(A,.015,top),offset(B,.015,top),j,i);
  // Nominal downpipe preview, one per eave side. Do not infer stormwater
  // outlet, hydraulic capacity or underground drainage from this geometry.
  if(!drained.has(side)){
   drained.add(side);
   const t=roofDimension(options,"downpipe@"+side,"pipePosition"),radius=roofDimension(options,"downpipe@"+side,"pipeDiameterM")/2;
   // Use a stable fraction of the entire eave, independent of triangulation or winding.
   const along=nx!==0?minZ+(maxZ-minZ)*t:minX+(maxX-minX)*t;
   const fixed=nx!==0?(nx<0?minX:maxX):(nz<0?minZ:maxZ);
   const base:V=nx!==0?[fixed,low,along]:[along,low,fixed];
   // Attach to the outside wall face, not its centreline.
   const thickness=Math.max(.1,...(shell.bearingWalls??[]).filter(w=>nx!==0?near(w.start[0],fixed)&&near(w.end[0],fixed):near(w.start[1],fixed)&&near(w.end[1],fixed)).map(w=>(w.assembly?.thicknessMm??100)/1000));
   const standOff=thickness/2+radius+.015;
   const centre:V=[base[0]+nx*standOff,0,base[2]+nz*standOff];
   const gutterOffset=overhang+(.015+width)/2;
   const head:V=[base[0]+nx*gutterOffset,low-slopeAt(base)*overhang-depth,base[2]+nz*gutterOffset];
   const bend=Math.max(.18,Math.abs(gutterOffset-standOff));
   const upper:V=[centre[0],head[1]-.12-bend,centre[2]];
   if(upper[1]>.25){
    // Shared mitered rings make the elbows continuous rather than two intersecting tubes.
    const path:V[]=[head,[head[0],head[1]-.12,head[2]],upper,[centre[0],.15-lowestFloorDrop(shell.explicitCeilings??[]),centre[2]]];
    const direction=(p:V,q:V):V=>{const d:V=[q[0]-p[0],q[1]-p[1],q[2]-p[2]],n=Math.hypot(...d);return d.map(x=>x/n) as V;};
    const tangent:V=[-nz,0,nx];
    const rings=path.map((p,i)=>{
     const incoming=direction(path[Math.max(0,i-1)],path[Math.max(1,i)]),outgoing=direction(path[Math.min(i,path.length-2)],path[Math.min(i+1,path.length-1)]);
     const sum:V=[incoming[0]+outgoing[0],incoming[1]+outgoing[1],incoming[2]+outgoing[2]],n=Math.hypot(...sum),axis=sum.map(x=>x/n) as V;
     const normal:V=[tangent[1]*axis[2]-tangent[2]*axis[1],tangent[2]*axis[0]-tangent[0]*axis[2],tangent[0]*axis[1]-tangent[1]*axis[0]];
     const miter=1/Math.max(.5,axis[0]*incoming[0]+axis[1]*incoming[1]+axis[2]*incoming[2]);
     return Array.from({length:16},(_,k):V=>{const t=k*Math.PI/8;return p.map((x,j)=>x+radius*(tangent[j]*Math.cos(t)+normal[j]*Math.sin(t)*miter)) as V;});
    });
    for(let i=0;i<rings.length-1;i++)for(let k=0;k<16;k++){const j=(k+1)%16;quad("downpipe",rings[i][k],rings[i][j],rings[i+1][j],rings[i+1][k]);}
   }
  }
 }
 // Cap actual ridge only, over the exact main and extended skin.
 if(!flat){
  const ridgeSide=eaveX?"north":"west",id="ridge@"+ridgeSide;
  const cover=[...skin,...[...result.values()].filter(p=>p.kind==="skin").flatMap(p=>p.vertices)];
  const vertices=ridgeCover(cover,planes,roofDimension(options,id,"ridgeWidthM")/2);
  if(vertices.length)result.set(id,{id,kind:"ridge",vertices});
 }
 return [...result.values(),...verandahParts(shell,options)];
}

/** Bounded schematic trim following an actual closed bearing ring, never a
 * bounding rectangle. Extend only verified local roof planes at every edge. */
function irregularRoofTrim(shell:DraftShell,options:RoofOptions,skin:V[]):Part[]{
 const ring=localOutline(shell.bearingWalls??[]);if(!ring)return [];
 const planes=roofSkinPlanes(skin);if(!planes)return [];
 const points=ring.points,n=points.length;
 const signed=points.reduce((sum,p,i)=>{const q=points[(i+1)%n];return sum+p[0]*q[1]-q[0]*p[1];},0);
 const normals=points.map((p,i)=>{const q=points[(i+1)%n],dx=q[0]-p[0],dz=q[1]-p[1],l=Math.hypot(dx,dz),sign=Math.sign(signed);return [sign*dz/l,-sign*dx/l];});
 const result=new Map<string,Part>();
 const quad=(kind:Kind,side:string,a:V,b:V,c:V,d:V)=>{const id=kind+"@"+side;let part=result.get(id);if(!part){part={kind,id,vertices:[]};result.set(id,part);}part.vertices.push(a,b,c,a,c,d);};
 const down=(p:V,h:number):V=>[p[0],p[1]-h,p[2]];
 // Evaluate exact original roof face planes, including outside the ring.
 const yAt=(x:number,z:number)=>Math.min(...planes.map(p=>planeY(p,x,z)));
 const corners=points.map((p,i)=>{const a=normals[(i+n-1)%n],b=normals[i],den=1+a[0]*b[0]+a[1]*b[1];return den>.25?[(a[0]+b[0])/den,(a[1]+b[1])/den]:b;});
 const sideFor=(k:number)=>{const [x,z]=normals[(k+n)%n];return Math.abs(x)>Math.abs(z)?(x<0?"west":"east"):(z<0?"north":"south");};
 const drainAt=(x:number,z:number,k:number)=>{
  if(planes.length===1&&Math.hypot(planes[0].x,planes[0].z)<EPS)return true;
  const [nx,nz]=normals[(k+n)%n],p=planes.reduce((a,b)=>planeY(a,x,z)<=planeY(b,x,z)?a:b);
  return -(p.x*nx+p.z*nz)>Math.max(.001,.10*Math.hypot(p.x,p.z));
 };
 const adjacentDrain=(k:number,atEnd:boolean)=>{
  const a=points[(k+n)%n],b=points[(k+1+n)%n],t=atEnd?.999:.001;
  return drainAt(a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t,k);
 };
 const pipeRuns:{side:string;a:V;b:V;nx:number;nz:number;wallA:V;wallB:V;width:number;depth:number}[]=[];
 const gutterEdges:GutterEdge[]=[];

 for(let i=0;i<n;i++){
  const p=points[i],q=points[(i+1)%n],dx=q[0]-p[0],dz=q[1]-p[1],l=Math.hypot(dx,dz),[nx,nz]=normals[i];
  const side=Math.abs(nx)>Math.abs(nz)?(nx<0?"west":"east"):(nz<0?"north":"south");
  const ts=[0,1];for(const v of skin){const t=((v[0]-p[0])*dx+(v[2]-p[1])*dz)/(l*l);if(t>EPS&&t<1-EPS&&Math.abs((v[0]-p[0])*dz-(v[2]-p[1])*dx)<EPS*l&&!ts.some(x=>Math.abs(x-t)<EPS))ts.push(t);}ts.sort((a,b)=>a-b);
  const at=(t:number):V|null=>{const x=p[0]+dx*t,z=p[1]+dz*t,y=yAt(x,z);return y===null?null:[x,y,z];};
  for(let j=0;j+1<ts.length;j++){
   const t=ts[j],u=ts[j+1],a=at(t),b=at(u);if(!a||!b)continue;
   const m=at((t+u)/2)!;if(!m)continue;
   const step=Math.min(.01,l*(u-t)/10),inY=yAt(m[0]-nx*step,m[2]-nz*step);
   const slope=(inY-m[1])/step;
   const outer=(v:V,t:number):V=>{const normal=t<EPS?corners[i]:t>1-EPS?corners[(i+1)%n]:[nx,nz];return onRoof(planes,v[0]+normal[0]*options.overhangM,v[2]+normal[1]*options.overhangM);};
   const A=outer(a,t),B=outer(b,u);
   const id="skin@"+side;let covering=result.get(id);if(!covering){covering={kind:"skin",id,vertices:[]};result.set(id,covering);}
   // Clip two plan triangles individually; even concave corner strips
   // cannot acquire a raised diagonal when the displaced ridge changes.
   covering.vertices.push(...roofPlaneStrip([a,b,B],planes),...roofPlaneStrip([a,B,A],planes));
   const outerChain=roofEdgeChain(A,B,planes);
   // Soffit follows the same broken edge below the skin, not above it.
   for(let k=0;k+1<outerChain.length;k++){
    const v=outerChain[k],w=outerChain[k+1],span=Math.hypot(B[0]-A[0],B[2]-A[2]);
    if(span<EPS)continue;
    const fraction=(p:V)=>Math.max(0,Math.min(1,((p[0]-A[0])*(B[0]-A[0])+(p[2]-A[2])*(B[2]-A[2]))/(span*span)));
    const inner=(p:V)=>{const t=fraction(p);return onRoof(planes,a[0]+(b[0]-a[0])*t,a[2]+(b[2]-a[2])*t);};
    quad("soffit",side,down(inner(v),.14),down(v,.14),down(w,.14),down(inner(w),.14));
   }
   const drains=drainAt(m[0],m[2],i);
   const trim=drains?"fascia":"bargeboard";
   const h=roofDimension(options,trim+"@"+side,drains?"fasciaM":"bargeHeightM");
   const bottom=(v:V,parameter:number,adjacent:number):V=>{
    if(parameter>EPS&&parameter<1-EPS)return down(v,h);
    const otherDrains=adjacentDrain(adjacent,parameter<EPS),other=otherDrains?"fascia":"bargeboard";
    return down(v,Math.max(h,roofDimension(options,other+"@"+sideFor(adjacent),otherDrains?"fasciaM":"bargeHeightM")));
   };
   for(let k=0;k+1<outerChain.length;k++){
    const v=outerChain[k],w=outerChain[k+1];
    quad(trim,side,v,w,bottom(w,k===outerChain.length-2?u:.5,i+1),bottom(v,k===0?t:.5,i-1));
    // Narrow coplanar return and vertical drip lip. No raised roofing band.
    const inset=(p:V)=>onRoof(planes,p[0]-nx*.06,p[2]-nz*.06);
    const flash=roofPlaneStrip([inset(v),inset(w),w,v],planes);
    const fid="flashing@"+side;let fp=result.get(fid);if(!fp){fp={id:fid,kind:"flashing",vertices:[]};result.set(fid,fp);}
    fp.vertices.push(...flash.map(p=>[p[0],p[1]+.003,p[2]] as V));
    quad("flashing",side,[v[0],v[1]+.003,v[2]],[w[0],w[1]+.003,w[2]],down(w,.045),down(v,.045));
   }
   for(let k=0;k+1<outerChain.length;k++){
    const v=outerChain[k],w=outerChain[k+1],mid=v.map((x,j)=>(x+w[j])/2) as V;
    gutterEdges.push({side,a:v,b:w,nx,nz,drains:drainAt(mid[0],mid[2],i)});
   }
   if(!drains)continue;
   const width=roofDimension(options,"gutter@"+side,"gutterWidthM"),depth=roofDimension(options,"gutter@"+side,"gutterDepthM");
   for(let k=0;k+1<outerChain.length;k++){
    const v=outerChain[k],w=outerChain[k+1];
    if(Math.hypot(w[0]-v[0],w[2]-v[2])>.3)pipeRuns.push({side,a:v,b:w,nx,nz,wallA:a,wallB:b,width,depth});
   }
  }
 }
 for(const part of connectedGutterPreview(gutterEdges,options))result.set(part.id,part);
 // Schematic drainage preview for irregular roofs, attached to an actual
 // rendered trough and outside its bearing wall. Source locations remain unverified.
 for(const side of [...new Set(pipeRuns.map(r=>r.side))]){
  const run=pipeRuns.filter(r=>r.side===side).sort((a,b)=>Math.hypot(b.b[0]-b.a[0],b.b[2]-b.a[2])-Math.hypot(a.b[0]-a.a[0],a.b[2]-a.a[2]))[0];
  const {a,b,nx,nz,width,depth,wallA,wallB}=run;
  const t=roofDimension(options,"downpipe@"+side,"pipePosition"),radius=Math.min(roofDimension(options,"downpipe@"+side,"pipeDiameterM")/2,(width-.015)/2);
  const base=a.map((v,j)=>v+(b[j]-v)*t) as V,wall=wallA.map((v,j)=>v+(wallB[j]-v)*t) as V;
  const thickness=Math.max(.1,...(shell.bearingWalls??[]).filter(w=>Math.abs((w.start[0]-wall[0])*nx+(w.start[1]-wall[2])*nz)<.03&&Math.abs((w.end[0]-wall[0])*nx+(w.end[1]-wall[2])*nz)<.03).map(w=>(w.assembly?.thicknessMm??100)/1000));
  const standoff=thickness/2+radius+.015,head:V=[base[0]+nx*(width+.015)/2,base[1]-depth,base[2]+nz*(width+.015)/2];
  const foot:V=[wall[0]+nx*standoff,.15-lowestFloorDrop(shell.explicitCeilings??[]),wall[2]+nz*standoff],upper:V=[foot[0],head[1]-.12-Math.max(.18,Math.hypot(head[0]-foot[0],head[2]-foot[2])),foot[2]];
  if(upper[1]<=.3||radius<=0)continue;
  const path:V[]=[head,[head[0],head[1]-.12,head[2]],upper,foot],tangent:V=[-nz,0,nx];
  const direction=(a:V,b:V)=>{const v=b.map((x,j)=>x-a[j]) as V,n=Math.hypot(...v);return v.map(x=>x/n) as V;};
  const rings=path.map((p,i)=>{
   const incoming=direction(path[Math.max(0,i-1)],path[Math.max(1,i)]),outgoing=direction(path[Math.min(i,path.length-2)],path[Math.min(i+1,path.length-1)]);
   const sum=incoming.map((v,j)=>v+outgoing[j]) as V,n=Math.hypot(...sum),axis=sum.map(v=>v/n) as V;
   const normal:V=[tangent[1]*axis[2]-tangent[2]*axis[1],tangent[2]*axis[0]-tangent[0]*axis[2],tangent[0]*axis[1]-tangent[1]*axis[0]];
   const miter=1/Math.max(.5,axis.reduce((v,x,j)=>v+x*incoming[j],0));
   return Array.from({length:12},(_,k)=>p.map((x,j)=>x+radius*(tangent[j]*Math.cos(k*Math.PI/6)+normal[j]*Math.sin(k*Math.PI/6)*miter)) as V);
  });
  for(let i=0;i<rings.length-1;i++)for(let k=0;k<12;k++){const j=(k+1)%12;quad("downpipe",side,rings[i][k],rings[i][j],rings[i+1][j],rings[i+1][k]);}
 }
 if(planes.length===2){
  const [p,q]=planes,dx=p.x-q.x,dz=p.z-q.z;
  const id="ridge@"+(Math.abs(dx)>Math.abs(dz)?"north":"west");
  const cover=[...skin,...[...result.values()].filter(p=>p.kind==="skin").flatMap(p=>p.vertices)];
  const vertices=ridgeCover(cover,planes,roofDimension(options,id,"ridgeWidthM")/2);
  if(vertices.length)result.set(id,{id,kind:"ridge",vertices});
 }
 return [...result.values()];
}

export function roofComponentKey(id:string):string|null{
 const key=id.split(":").pop()??"";
 return /^(roof|skin|soffit|fascia|gutter|gable|downpipe|ridge|bargeboard|flashing|verandah-post|verandah-beam|verandah-roof|verandah-base|verandah-cap)@(west|east|north|south)(?:~\d{1,2})?$/.test(key)?key:null;
}
export function roofComponentMaterial(options:RoofOptions,id:string){
 const key=roofComponentKey(id),part=roofPartOptions(id);
 return (key?options.componentMaterials?.[key]:undefined)??(part?options.materials[part]:undefined);
}
/** Match an overhang triangle to its adjoining roof face, not the compass
 * bearing of the wall it overhangs. Explicitly selected skin finishes win. */
export function roofCoveringFinish(options:RoofOptions,id:string,vertices:readonly V[]){
 const own=roofComponentMaterial(options,id);
 if(own)return own;
 const face=roofFaceComponents(vertices)[0];
 return (face?roofComponentMaterial(options,face.id):undefined)??options.materials.roof;
}
export function setRoofComponentMaterial(options:RoofOptions,id:string,material:RoofMaterial,color:number):RoofOptions{
 const key=roofComponentKey(id),part=roofPartOptions(id);
 if(!part)return options;
 const next=key?{...options,componentMaterials:{...options.componentMaterials,[key]:{material,color}}}:{...options,materials:{...options.materials,[part]:{material,color}}};
 return validRoofOptions(next)?next:options;
}
/** Cardinal gable ends are independent; non-cardinal infill retains the legacy group. */
export function gableComponents(vertices:readonly V[]):{id:string;vertices:V[]}[]{
 const groups=new Map<string,V[]>();
 const minX=Math.min(...vertices.map(p=>p[0])),minZ=Math.min(...vertices.map(p=>p[2]));
 for(let i=0;i+2<vertices.length;i+=3){
  const t=vertices.slice(i,i+3),[a,b,c]=t;
  const id=t.every(p=>Math.abs(p[0]-a[0])<EPS)?"gable@"+(Math.abs(a[0]-minX)<EPS?"west":"east"):t.every(p=>Math.abs(p[2]-a[2])<EPS)?"gable@"+(Math.abs(a[2]-minZ)<EPS?"north":"south"):"gable";
  if(Math.hypot(...[b[0]-a[0],b[1]-a[1],b[2]-a[2]])<EPS||!c)continue;
  groups.set(id,[...(groups.get(id)??[]),...t]);
 }
 return [...groups].map(([id,vertices])=>({id,vertices}));
}

const DIMENSIONS:Record<RoofDimension,[number,number,number]>={overhangM:[.05,1.2,.30],fasciaM:[.075,.35,.17],gutterWidthM:[.075,.30,.13],gutterDepthM:[.05,.25,.14],pipeDiameterM:[.05,.20,.09],pipePosition:[.05,.95,.5],ridgeWidthM:[.10,.60,.26],bargeHeightM:[.075,.35,.17],facePitchDeg:[5,60,22.5]};
function validComponentDimensions(o:RoofOptions){
 return o.componentDimensions===undefined||Object.keys(o.componentDimensions).length<=64&&Object.entries(o.componentDimensions).every(([id,fields])=>roofComponentKey(id)===id&&fields&&typeof fields==="object"&&Object.entries(fields).every(([field,v])=>{const bounds=DIMENSIONS[field as RoofDimension];return !!bounds&&typeof v==="number"&&Number.isFinite(v)&&v>=bounds[0]-EPS&&v<=bounds[1]+EPS;}));
}
export function roofDimension(o:RoofOptions,id:string,field:RoofDimension):number{
 const key=roofComponentKey(id);
 return (key?o.componentDimensions?.[key]?.[field]:undefined)??(field==="pipeDiameterM"||field==="pipePosition"||field==="ridgeWidthM"||field==="bargeHeightM"||field==="facePitchDeg"?DIMENSIONS[field][2]:o[field]);
}
export function adjustRoofDimension(o:RoofOptions,id:string,field:RoofDimension,delta:number):RoofOptions{
 const key=roofComponentKey(id),part=roofPartOptions(id);
 if(!part||!Number.isFinite(delta))return o;
 const allowed=field==="ridgeWidthM"?part==="ridge":field==="bargeHeightM"?part==="bargeboard":field==="facePitchDeg"?part==="roof":field==="fasciaM"?part==="fascia":field==="gutterWidthM"||field==="gutterDepthM"?part==="gutter":field==="pipeDiameterM"||field==="pipePosition"?part==="downpipe":part==="roof"||part==="skin"||part==="soffit";
 if(!allowed)return o;
 // Overhang remains shared to keep the mitred roof shell closed.
 const value=Math.round((roofDimension(o,id,field)+delta)*1000)/1000;
 if(value<DIMENSIONS[field][0]-EPS||value>DIMENSIONS[field][1]+EPS)return o;
 if(field==="overhangM")return {...o,overhangM:value};
 if(!key)return field==="fasciaM"||field==="gutterWidthM"||field==="gutterDepthM"?{...o,[field]:value}:o;
 const next={...o,componentDimensions:{...o.componentDimensions,[key]:{...o.componentDimensions?.[key],[field]:value}}};
 return validRoofOptions(next)?next:o;
}

/** Group coplanar roof triangles by their outward slope, not triangle index.
 * Stable cardinal face keys survive rectangular wall resizing. Oblique
 * slopes use their dominant horizontal normal; flat roofs retain one face. */
export function roofFaceComponents(vertices:readonly V[]):{id:string;vertices:V[]}[]{
 const groups=new Map<string,V[]>();
 for(let i=0;i+2<vertices.length;i+=3){
  const t=vertices.slice(i,i+3),[a,b,c]=t;
  const u=b.map((v,j)=>v-a[j]),v=c.map((n,j)=>n-a[j]);
  let nx=u[1]*v[2]-u[2]*v[1],ny=u[2]*v[0]-u[0]*v[2],nz=u[0]*v[1]-u[1]*v[0];
  if(Math.abs(ny)<EPS)continue;
  if(ny<0){nx=-nx;nz=-nz;ny=-ny;}
  const side=Math.hypot(nx,nz)<EPS?"":Math.abs(nx)>=Math.abs(nz)?(nx<0?"west":"east"):(nz<0?"north":"south");
  const id=side?"roof@"+side:"roof";
  const group=groups.get(id)??[];group.push(...t);groups.set(id,group);
 }
 return [...groups].map(([id,vertices])=>({id,vertices}));
}

export function roofFacePitch(options:RoofOptions|undefined,id:string,fallback:number):number{
 const key=roofComponentKey(id),value=key?options?.componentDimensions?.[key]?.facePitchDeg:undefined;
 return typeof value==="number"&&Number.isFinite(value)&&value>=5&&value<=60?value:fallback;
}
export function adjustRoofFacePitch(options:RoofOptions,id:string,fallback:number,delta:number):RoofOptions{
 const key=roofComponentKey(id);
 if(!key||roofPartOptions(id)!=="roof"||!Number.isFinite(delta))return options;
 const value=Math.max(5,Math.min(60,roofFacePitch(options,id,fallback)+delta));
 const next={...options,componentDimensions:{...options.componentDimensions,[key]:{...options.componentDimensions?.[key],facePitchDeg:value}}};
 return validRoofOptions(next)?next:options;
}

export function validVerandah(o:VerandahOptions|undefined):boolean{
 if(o===undefined)return true;
 return !!o&&(o.postPositions===undefined||Object.keys(o.postPositions).length<=32&&Object.entries(o.postPositions).every(([k,v])=>/^\d{1,2}$/.test(k)&&Number.isFinite(v)&&v>=0&&v<=1))&&["north","south","east","west"].includes(o.side)&&[[o.depthM,.6,4],[o.postWidthM,.09,.3],[o.beamHeightM,.14,.45],[o.beamWidthM,.09,.3]].every(([v,min,max])=>Number.isFinite(v)&&v>=min&&v<=max);
}
/** Opt-in nominal rectangular verandah support preview, not engineered spans.
 * Supports are generated outside the existing roof boundary, never inside it. */
export function verandahParts(shell:DraftShell,options:RoofOptions):Part[]{
 const o=options.verandah;if(!o||!validVerandah(o))return [];
 const roof=shell.surfaces.find(s=>s.kind==="roof");if(!roof)return [];
 const {skin}=roofSkinAndGables(roof.vertices);if(!skin.length)return [];
 const xs=skin.map(p=>p[0]),zs=skin.map(p=>p[2]),minX=Math.min(...xs),maxX=Math.max(...xs),minZ=Math.min(...zs),maxZ=Math.max(...zs);
 const alongX=o.side==="north"||o.side==="south",sign=o.side==="north"||o.side==="west"?-1:1;
 const start=alongX?minX:minZ,end=alongX?maxX:maxZ,edge=alongX?(sign<0?minZ:maxZ):(sign<0?minX:maxX);
 const h=shell.heightM-.08,span=end-start,outer=edge+sign*o.depthM;
 if(span<1||span>20||h-o.beamHeightM<1.8)return [];
 const result:Part[]=[];
 const box=(kind:Kind,lo:number,hi:number,near:number,far:number,bottom:number,top:number,index?:number)=>{
  const p=(a:number,b:number,y:number):V=>alongX?[a,y,b]:[b,y,a];
  const v=[p(lo,near,bottom),p(hi,near,bottom),p(hi,far,bottom),p(lo,far,bottom),p(lo,near,top),p(hi,near,top),p(hi,far,top),p(lo,far,top)];
  const vertices:V[]=[];for(const [a,b,c,d] of [[0,1,2,3],[4,7,6,5],[0,4,5,1],[1,5,6,2],[2,6,7,3],[3,7,4,0]])vertices.push(v[a],v[b],v[c],v[a],v[c],v[d]);
  const id=kind+"@"+o.side+(index===undefined?"":"~"+index);const existing=result.find(p=>p.id===id);if(existing)existing.vertices.push(...vertices);else result.push({kind,id,vertices});
 };
 // Extend a nominal single-slope canopy from the wall to the outer beam.
 // Keep its low edge above the beam and its high edge below the wall top.
 const innerY=shell.heightM+.02,outerY=h+.025;
 const p=(a:number,b:number,y:number):V=>alongX?[a,y,b]:[b,y,a];
 const A=p(start,edge,innerY),B=p(end,edge,innerY),C=p(end,outer,outerY),D=p(start,outer,outerY);
 result.push({kind:"verandah-roof",id:"verandah-roof@"+o.side,vertices:[A,B,C,A,C,D]});
 const half=o.postWidthM/2,bh=o.beamWidthM/2;
 const bays=Math.max(1,Math.ceil((span-o.postWidthM)/2.4));
 const centres=Array.from({length:bays+1},(_,i)=>start+half+(span-o.postWidthM)*(o.postPositions?.[String(i)]??i/bays));
 if(centres.some((p,i)=>i>0&&p-centres[i-1]<o.postWidthM+.05))return [];
 for(let i=0;i<centres.length;i++){const centre=centres[i];box("verandah-post",centre-half,centre+half,outer-half,outer+half,0,h-o.beamHeightM,i);
  // Nominal visible connection plates; no fastener sizing or engineering claim.
  box("verandah-base",centre-half-.025,centre+half+.025,outer-half-.025,outer+half+.025,0,.012,i);
  box("verandah-cap",centre-half-.015,centre+half+.015,outer-half-.015,outer+half+.015,h-o.beamHeightM-.012,h-o.beamHeightM,i);
 }
 box("verandah-beam",start,end,outer-bh,outer+bh,h-o.beamHeightM,h);
 return result;
}

/** Explicitly move one post along the beam, retaining every other post.
 * A proposed overlap is rejected against the current geometry. */
export function moveVerandahPost(shell:DraftShell,options:RoofOptions,id:string,delta:number):RoofOptions{
 const o=options.verandah,key=roofComponentKey(id),m=key?.match(/^verandah-post@(north|south|east|west)~(\d+)$/);
 if(!o||!m||m[1]!==o.side||!Number.isFinite(delta))return options;
 const current=verandahParts(shell,options).filter(p=>p.kind==="verandah-post"),index=Number(m[2]);
 if(!current.some(p=>p.id===key)||current.length<2)return options;
 const position=Math.max(0,Math.min(1,(o.postPositions?.[String(index)]??index/(current.length-1))+delta));
 const next={...options,verandah:{...o,postPositions:{...o.postPositions,[String(index)]:position}}};
 return verandahParts(shell,next).filter(p=>p.kind==="verandah-post").length===current.length?next:options;
}
export type VerandahQuantities={posts:number;postLm:number;beamLm:number;roofM2:number;connections:number};
export function verandahQuantities(shell:DraftShell,options:RoofOptions):VerandahQuantities|undefined{
 const parts=verandahParts(shell,options),posts=parts.filter(p=>p.kind==="verandah-post"),beam=parts.find(p=>p.kind==="verandah-beam"),roof=parts.find(p=>p.kind==="verandah-roof");
 if(!posts.length||!beam||!roof||!options.verandah)return undefined;
 const extent=(p:Part,axis:number)=>Math.max(...p.vertices.map(v=>v[axis]))-Math.min(...p.vertices.map(v=>v[axis]));
 const axis=options.verandah.side==="north"||options.verandah.side==="south"?0:2;
 let roofM2=0;
 for(let i=0;i<roof.vertices.length;i+=3){const [a,b,c]=roof.vertices.slice(i,i+3),u=b.map((x,j)=>x-a[j]),v=c.map((x,j)=>x-a[j]);roofM2+=Math.hypot(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])/2;}
 return {posts:posts.length,postLm:posts.reduce((n,p)=>n+extent(p,1),0),beamLm:extent(beam,axis),roofM2,connections:parts.filter(p=>p.kind==="verandah-base"||p.kind==="verandah-cap").length};
}

/** Independent, explicitly installed local wall infill. Stored in metres,
 * not regenerated from roof settings. No inferred structural authority. */
export function validGableDrafts(gables:unknown):boolean{
 if(gables===undefined)return true;
 if(!Array.isArray(gables)||gables.length>64)return false;
 const ids=new Set<string>();
 return gables.every(g=>{
  if(!g||typeof g.id!=="string"||!/^gable@(west|east|north|south)(?:~\d{1,2})?$/.test(g.id)||ids.has(g.id)||!Array.isArray(g.vertices)||g.vertices.length<3||g.vertices.length>300||g.vertices.length%3!==0)return false;
  ids.add(g.id);
  return g.vertices.every((v:unknown)=>Array.isArray(v)&&v.length===3&&v.every(n=>typeof n==="number"&&Number.isFinite(n)&&Math.abs(n)<=10000))&&g.vertices.every((_:unknown,i:number)=>i%3!==0||gableTriangleArea(g.vertices[i],g.vertices[i+1],g.vertices[i+2])>1e-9);
 });
}
function gableTriangleArea(a:V,b:V,c:V):number{
 const u=b.map((n,i)=>n-a[i]),v=c.map((n,i)=>n-a[i]);
 return Math.hypot(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])/2;
}
export function gableArea(g:GableDraft):number{
 let area=0;for(let i=0;i<g.vertices.length;i+=3)area+=gableTriangleArea(g.vertices[i],g.vertices[i+1],g.vertices[i+2]);return area;
}
export function addGableDraft(o:RoofOptions,g:GableDraft):RoofOptions{
 const next={...o,gables:[...(o.gables??[]),{id:g.id,vertices:g.vertices.map(v=>[...v] as V)}]};
 return validRoofOptions(next)?next:o;
}
export function removeGableDraft(o:RoofOptions,id:string):RoofOptions{
 return {...o,gables:(o.gables??[]).filter(g=>g.id!==id)};
}
export function transformGableDraft(o:RoofOptions,id:string,dx:number,dy:number,dz:number,widthScale:number,heightScale:number):RoofOptions{
 if(![dx,dy,dz,widthScale,heightScale].every(Number.isFinite)||widthScale<=0||heightScale<=0)return o;
 const next={...o,gables:(o.gables??[]).map(g=>{
  if(g.id!==id)return g;
  if(g.connection)return g;
  const x=g.vertices.reduce((s,v)=>s+v[0],0)/g.vertices.length,z=g.vertices.reduce((s,v)=>s+v[2],0)/g.vertices.length,y=Math.min(...g.vertices.map(v=>v[1]));
  return {...g,vertices:g.vertices.map(v=>[x+(v[0]-x)*widthScale+dx,y+(v[1]-y)*heightScale+dy,z+(v[2]-z)*widthScale+dz] as V)};
 })};
 return validRoofOptions(next)?next:o;
}

/** Group actual independent gable wall face areas by selected finish.
 * Unspecified stays unpriced unless a user explicitly supplies a rate. */
export function gableFinishQuantities(gables:readonly GableDraft[],options:RoofOptions):Partial<Record<RoofMaterial|"unspecified",number>>{
 const totals:Partial<Record<RoofMaterial|"unspecified",number>>={};
 for(const g of gables){const material=roofComponentMaterial(options,g.id)?.material??"unspecified";totals[material]=(totals[material]??0)+gableArea(g);}
 return totals;
}

export function validRoofBeams(raw:unknown):boolean{
 const point=(p:unknown)=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite);
 return raw===undefined||Array.isArray(raw)&&raw.length<=64&&raw.every(b=>b&&typeof b.id==="string"&&typeof b.levelId==="string"&&point(b.from)&&point(b.to)&&[b.widthM,b.depthM].every(n=>Number.isFinite(n)&&n>=.03&&n<=.8));
}
export function validRoofPosts(raw:unknown):boolean{
 return raw===undefined||Array.isArray(raw)&&raw.length<=64&&raw.every(p=>p&&typeof p.id==="string"&&typeof p.levelId==="string"&&[p.x,p.z,p.widthM,p.heightM].every(Number.isFinite)&&p.widthM>=.04&&p.widthM<=.8&&p.heightM>=.3&&p.heightM<=12);
}
/** Independent local roof sections. The visible envelope resolves overlap without double-counting. */
export function validRoofSections(raw:unknown):boolean{
 if(raw===undefined)return true;
 if(!Array.isArray(raw)||raw.length>32)return false;
 const ids=new Set<string>();
 for(const s of raw){
  if(!s||typeof s.id!=="string"||!/^roof@north~\d{1,2}$/.test(s.id)||ids.has(s.id)||typeof s.levelId!=="string"||!s.levelId||!["flat","gable","skillion","hip"].includes(s.kind)||!["x","z"].includes(s.ridge))return false;
  ids.add(s.id);
  if(![s.x,s.z,s.y,s.width,s.depth,s.pitch].every(Number.isFinite)||Math.abs(s.x)>10000||Math.abs(s.z)>10000||s.y<0||s.y>100||s.width<.2||s.width>200||s.depth<.2||s.depth>200||s.pitch<0||s.pitch>60||(s.kind!=="flat"&&s.pitch<(s.outline?.5:5)))return false;
  if(s.high!==undefined&&!["max","min"].includes(s.high)||s.layer!==undefined&&(!Number.isInteger(s.layer)||s.layer<0||s.layer>8))return false;
  if(s.follows!==undefined&&(!s.outline||!Array.isArray(s.follows)||s.follows.length>80||!s.follows.every((f:unknown)=>Array.isArray(f)&&f.length===3&&Number.isInteger(f[0])&&f[0]>=0&&f[0]<s.outline!.length&&typeof f[1]==="string"&&f[1].length<200&&Number.isFinite(f[2])&&Math.abs(f[2])<=5)))return false;
  if(s.outline!==undefined&&(!Array.isArray(s.outline)||s.outline.length<3||s.outline.length>80||!s.outline.every((p:unknown)=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite))))return false;
 }
 return [...new Set(raw.map(s=>s.levelId))].every(level=>!!intersectRoofSections(raw.filter(s=>s.levelId===level)));
}
export function sectionGeometry(s:RoofSection):V[]{return rawSectionGeometry(s);}
export function sectionArea(s:RoofSection):number{
 return s.width*s.depth/(s.kind==="flat"?1:Math.cos(s.pitch*Math.PI/180));
}
export function sectionGable(s:RoofSection,end:"start"|"end"):V[]|null{
 if(s.kind!=="gable")return null;
 const span=s.ridge==="x"?s.depth:s.width,run=s.ridge==="x"?s.width:s.depth,u=end==="start"?0:run;
 const at=(v:number,y:number):V=>[s.x+(s.ridge==="x"?u:v),y,s.z+(s.ridge==="x"?v:u)];
 return [at(0,s.y),at(span,s.y),at(span/2,s.y+span/2*Math.tan(s.pitch*Math.PI/180))];
}
function validRoofConnections(o:RoofOptions):boolean{
 const used=new Set<string>();
 return (o.gables??[]).every(g=>{
  if(g.connection===undefined)return true;
  const c=g.connection;if(!c||!["start","end"].includes(c.end))return false;
  const s=o.sections?.find(s=>s.id===c.sectionId),key=c.sectionId+":"+c.end;
  if(!s||s.kind!=="gable"||used.has(key))return false;
  used.add(key);const expected=sectionGable(s,c.end)!;
  return g.vertices.length===3&&g.vertices.every((v,i)=>v.every((n,j)=>Math.abs(n-expected[i][j])<1e-6));
 });
}
export function upsertRoofSection(o:RoofOptions,s:RoofSection):RoofOptions{
 const sections=[...(o.sections??[]).filter(v=>v.id!==s.id),{...s}];
 const gables=o.gables?.map(g=>{
  if(g.connection?.sectionId!==s.id)return g;
  const vertices=sectionGable(s,g.connection.end);
  return vertices?{...g,vertices}:{id:g.id,vertices:g.vertices};
 });
 const next={...o,sections,gables};return validRoofOptions(next)?next:o;
}
export function removeRoofSection(o:RoofOptions,id:string):RoofOptions{
 return {...o,sections:(o.sections??[]).filter(s=>s.id!==id),gables:o.gables?.map(g=>g.connection?.sectionId===id?{id:g.id,vertices:g.vertices}:g)};
}
export function connectSectionGable(o:RoofOptions,id:string,sectionId:string,end:"start"|"end"):RoofOptions{
 const s=o.sections?.find(s=>s.id===sectionId),g=o.gables?.find(g=>g.id===id);
 if(!s||!g)return o;const vertices=sectionGable(s,end);if(!vertices)return o;
 const next={...o,gables:o.gables!.map(v=>v.id===id?{...v,vertices,connection:{sectionId,end}}:v)};
 return validRoofOptions(next)?next:o;
}
export function disconnectSectionGable(o:RoofOptions,id:string):RoofOptions{
 return {...o,gables:o.gables?.map(g=>g.id===id?{id:g.id,vertices:g.vertices}:g)};
}
/** Exact touching edges with equal endpoint elevations share a seam.
 * Mismatched elevations or partial edge contacts are not silently welded. */
export function sectionSeams(sections:readonly RoofSection[]):{a:string;b:string;vertices:V[]}[]{
 const out:{a:string;b:string;vertices:V[]}[]=[];
 const edges=(s:RoofSection)=>{
  const span=s.ridge==="x"?s.depth:s.width,run=s.ridge==="x"?s.width:s.depth;
  const at=(u:number,v:number):V=>[s.x+(s.ridge==="x"?u:v),s.y+ (s.kind==="flat"?0:s.kind==="skillion"?v*Math.tan(s.pitch*Math.PI/180):Math.min(v,span-v)*Math.tan(s.pitch*Math.PI/180)),s.z+(s.ridge==="x"?v:u)];
  const cuts=s.kind==="gable"?[0,span/2,span]:[0,span];
  return [[at(0,0),at(run,0)],[at(0,span),at(run,span)],...([0,run].flatMap(u=>cuts.slice(1).map((v,i)=>[at(u,cuts[i]),at(u,v)])))];
 };
 const same=(a:V,b:V)=>a.every((v,i)=>Math.abs(v-b[i])<1e-6);
 for(let i=0;i<sections.length;i++)for(const b of sections.slice(i+1)){const a=sections[i];if(a.levelId!==b.levelId)continue;for(const e of edges(a))for(const f of edges(b))if(same(e[0],f[0])&&same(e[1],f[1])||same(e[0],f[1])&&same(e[1],f[0]))out.push({a:a.id,b:b.id,vertices:e});}
 return out;
}
