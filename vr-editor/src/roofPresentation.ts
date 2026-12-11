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
export type RoofOptions={skylights?:SkylightSpec[];verandah?:VerandahOptions;componentDimensions?:Record<string,Partial<Record<RoofDimension,number>>>;overhangM:number;fasciaM:number;gutterWidthM:number;gutterDepthM:number;materials:Partial<Record<RoofPart,{color:number;material:RoofMaterial}>>; componentMaterials?:Record<string,{color:number;material:RoofMaterial}>};
export const DEFAULT_ROOF_OPTIONS:RoofOptions={overhangM:.30,fasciaM:.17,gutterWidthM:.13,gutterDepthM:.14,materials:{}};
export function validRoofOptions(o:RoofOptions){return (o.skylights===undefined||validSkylights(o.skylights))&&validVerandah(o.verandah)&&validComponentDimensions(o)&& Number.isFinite(o.overhangM)&&o.overhangM>=.05&&o.overhangM<=1.2&&Number.isFinite(o.fasciaM)&&o.fasciaM>=.075&&o.fasciaM<=.35&&Number.isFinite(o.gutterWidthM)&&o.gutterWidthM>=.075&&o.gutterWidthM<=.30&&Number.isFinite(o.gutterDepthM)&&o.gutterDepthM>=.05&&o.gutterDepthM<=.25&&Object.entries(o.materials).every(([part,m])=>["roof","gable","skin","soffit","fascia","gutter","downpipe","ridge","bargeboard","flashing","verandah-post","verandah-beam","verandah-roof","verandah-base","verandah-cap"].includes(part)&&m&&Number.isInteger(m.color)&&m.color>=0&&m.color<=0xffffff&&["steel","tile","painted","timber","aluminium"].includes(m.material))&&(!o.componentMaterials||Object.keys(o.componentMaterials).length<=64&&Object.entries(o.componentMaterials).every(([id,m])=>/^(roof|skin|soffit|fascia|gutter|gable|downpipe|ridge|bargeboard|flashing|verandah-post|verandah-beam|verandah-roof|verandah-base|verandah-cap)@(west|east|north|south)(?:~\d{1,2})?$/.test(id)&&m&&Number.isInteger(m.color)&&m.color>=0&&m.color<=0xffffff&&["steel","tile","painted","timber","aluminium"].includes(m.material)));}
export function roofPartOptions(id:string):RoofPart|null{const part=id.split(":").pop()?.split("@")[0];return ["roof","gable","skin","soffit","fascia","gutter","downpipe","ridge","bargeboard","flashing","verandah-post","verandah-beam","verandah-roof","verandah-base","verandah-cap"].includes(part??"")?part as RoofPart:null;}

type Part={kind:Kind;id:string;vertices:V[]};
const EPS=1e-6;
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
 if(!flat&&((eaveX>0)===(eaveZ>0)))return [];
 const ridgeCoordinate=skin.find(p=>near(p[1],high))!;
 const lowerSpan=eaveX?ridgeCoordinate[0]-minX:ridgeCoordinate[2]-minZ,upperSpan=eaveX?maxX-ridgeCoordinate[0]:maxZ-ridgeCoordinate[2];
 const lowerSlope=flat?0:rise/Math.max(EPS,lowerSpan),upperSlope=flat?0:rise/Math.max(EPS,upperSpan);
 const slopeAt=(p:V)=> (eaveX?p[0]:p[2])<=(eaveX?ridgeCoordinate[0]:ridgeCoordinate[2])?lowerSlope:upperSlope;
 const overhang=options.overhangM;
 const outer=(p:V):V=>{
  const dx=near(p[0],minX)?-overhang:near(p[0],maxX)?overhang:0,dz=near(p[2],minZ)?-overhang:near(p[2],maxZ)?overhang:0;
  return [p[0]+dx,p[1]-slopeAt(p)*(eaveX?Math.abs(dx):Math.abs(dz)),p[2]+dz];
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
  quad("soffit",down(a,.08),down(A,.14),down(B,.14),down(b,.08));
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
  const inset=(p:V,q:V):V=>[p[0]+(q[0]-p[0])*.20,p[1]+(q[1]-p[1])*.20+.008,p[2]+(q[2]-p[2])*.20];
  const raised=(p:V):V=>[p[0],p[1]+.008,p[2]];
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
    const path:V[]=[head,[head[0],head[1]-.12,head[2]],upper,[centre[0],.15,centre[2]]];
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
 // Cap only shared high roof edges; no fictitious ridge on flat roofs.
 if(!flat){
  side=eaveX?"north":"west";
  for(const {a,b,n} of edges.values()){
   if(n!==2||!near(a[1],high)||!near(b[1],high))continue;
   const span=Math.hypot(b[0]-a[0],b[2]-a[2]);if(span<EPS)continue;
   const nx=(b[2]-a[2])/span,nz=-(b[0]-a[0])/span;
   const cap=(p:V,t:number):V=>{const q:V=[p[0]+nx*t,p[1]+.018,p[2]+nz*t];q[1]-=Math.abs(t)*slopeAt(q);return q;};
   const half=roofDimension(options,"ridge@"+side,"ridgeWidthM")/2;
   quad("ridge",cap(a,-half),cap(b,-half),cap(b,0),cap(a,0));
   quad("ridge",cap(a,0),cap(b,0),cap(b,half),cap(a,half));
  }
 }
 return [...result.values(),...verandahParts(shell,options)];
}

/** Bounded schematic trim following an actual closed bearing ring, never a
 * bounding rectangle. Use the roof skin's own elevations at every edge. */
function irregularRoofTrim(shell:DraftShell,options:RoofOptions,skin:V[]):Part[]{
 const ring=localOutline(shell.bearingWalls??[]);if(!ring)return [];
 const points=ring.points,n=points.length;
 const signed=points.reduce((sum,p,i)=>{const q=points[(i+1)%n];return sum+p[0]*q[1]-q[0]*p[1];},0);
 const normals=points.map((p,i)=>{const q=points[(i+1)%n],dx=q[0]-p[0],dz=q[1]-p[1],l=Math.hypot(dx,dz),sign=Math.sign(signed);return [sign*dz/l,-sign*dx/l];});
 const result=new Map<string,Part>();
 const quad=(kind:Kind,side:string,a:V,b:V,c:V,d:V)=>{const id=kind+"@"+side;let part=result.get(id);if(!part){part={kind,id,vertices:[]};result.set(id,part);}part.vertices.push(a,b,c,a,c,d);};
 const down=(p:V,h:number):V=>[p[0],p[1]-h,p[2]];
 // Determine the roof elevation by interpolation on actual skin triangles.
 const yAt=(x:number,z:number):number|null=>{
  for(let k=0;k+2<skin.length;k+=3){
   const [a,b,c]=skin.slice(k,k+3),den=(b[2]-c[2])*(a[0]-c[0])+(c[0]-b[0])*(a[2]-c[2]);if(Math.abs(den)<1e-12)continue;
   const u=((b[2]-c[2])*(x-c[0])+(c[0]-b[0])*(z-c[2]))/den,v=((c[2]-a[2])*(x-c[0])+(a[0]-c[0])*(z-c[2]))/den;
   if(u>=-1e-6&&v>=-1e-6&&u+v<=1+1e-6)return u*a[1]+v*b[1]+(1-u-v)*c[1];
  }return null;
 };
 const corners=points.map((p,i)=>{const a=normals[(i+n-1)%n],b=normals[i],den=1+a[0]*b[0]+a[1]*b[1];return den>.25?[(a[0]+b[0])/den,(a[1]+b[1])/den]:b;});
 for(let i=0;i<n;i++){
  const p=points[i],q=points[(i+1)%n],dx=q[0]-p[0],dz=q[1]-p[1],l=Math.hypot(dx,dz),[nx,nz]=normals[i];
  const side=Math.abs(nx)>Math.abs(nz)?(nx<0?"west":"east"):(nz<0?"north":"south");
  const ts=[0,1];for(const v of skin){const t=((v[0]-p[0])*dx+(v[2]-p[1])*dz)/(l*l);if(t>EPS&&t<1-EPS&&Math.abs((v[0]-p[0])*dz-(v[2]-p[1])*dx)<EPS*l&&!ts.some(x=>Math.abs(x-t)<EPS))ts.push(t);}ts.sort((a,b)=>a-b);
  const at=(t:number):V|null=>{const x=p[0]+dx*t,z=p[1]+dz*t,y=yAt(x,z);return y===null?null:[x,y,z];};
  for(let j=0;j+1<ts.length;j++){
   const t=ts[j],u=ts[j+1],a=at(t),b=at(u);if(!a||!b)continue;
   const m=at((t+u)/2)!;if(!m)continue;
   const step=Math.min(.01,l*(u-t)/10),inY=yAt(m[0]-nx*step,m[2]-nz*step);
   const slope=inY===null?0:(inY-m[1])/step;
   const outer=(v:V,t:number):V=>{const normal=t<EPS?corners[i]:t>1-EPS?corners[(i+1)%n]:[nx,nz];return [v[0]+normal[0]*options.overhangM,v[1]-slope*options.overhangM,v[2]+normal[1]*options.overhangM];};
   const A=outer(a,t),B=outer(b,u);
   quad("skin",side,a,b,B,A);quad("soffit",side,down(a,.08),down(A,.14),down(B,.14),down(b,.08));
   const drains=shell.roofKind==="flat"||slope>.001;
   const trim=drains?"fascia":"bargeboard";
   const h=roofDimension(options,trim+"@"+side,drains?"fasciaM":"bargeHeightM");
   const sideFor=(k:number)=>{const [x,z]=normals[(k+n)%n];return Math.abs(x)>Math.abs(z)?(x<0?"west":"east"):(z<0?"north":"south");};
   const bottom=(v:V,parameter:number,adjacent:number):V=>down(v,shell.roofKind==="flat"&&(parameter<EPS||parameter>1-EPS)?Math.max(h,roofDimension(options,"fascia@"+sideFor(adjacent),"fasciaM")):h);
   quad(trim,side,A,B,bottom(B,u,i+1),bottom(A,t,i-1));
   if(!drains)continue;
   const width=roofDimension(options,"gutter@"+side,"gutterWidthM"),depth=roofDimension(options,"gutter@"+side,"gutterDepthM");
   const offset=(v:V,w:number,h:number):V=>{
    const adjacent=shell.roofKind==="flat"?(v===A&&t<EPS?(i+n-1)%n:v===B&&u>1-EPS?(i+1)%n:-1):-1;
    if(adjacent>=0){
     const [ax,az]=normals[adjacent],dot=nx*ax+nz*az,det=1-dot*dot;
     const other=sideFor(adjacent),otherWidth=roofDimension(options,"gutter@"+other,"gutterWidthM");
     const otherW=w===.015?w:otherWidth+(w-width);
     const otherDepth=roofDimension(options,"gutter@"+other,"gutterDepthM");
     if(det>EPS){
      const a=(w-dot*otherW)/det,b=(otherW-dot*w)/det;
      if(Math.hypot(a*nx+b*ax,a*nz+b*az)<=4*Math.max(w,otherW))
       return [v[0]+a*nx+b*ax,v[1]-h/depth*Math.max(depth,otherDepth),v[2]+a*nz+b*az];
     }
    }
    return [v[0]+nx*w,v[1]-h,v[2]+nz*w];
   };
   const C=offset(A,width,depth),D=offset(B,width,depth),E=offset(A,.015,depth),F=offset(B,.015,depth);
   quad("gutter",side,E,F,D,C);quad("gutter",side,C,D,offset(B,width,depth*.3),offset(A,width,depth*.3));quad("gutter",side,offset(A,.015,depth*.3),offset(B,.015,depth*.3),F,E);quad("gutter",side,offset(A,width,depth*.3),offset(B,width,depth*.3),offset(B,width-.025,depth*.3),offset(A,width-.025,depth*.3));
  }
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
