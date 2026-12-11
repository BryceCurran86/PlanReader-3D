import * as THREE from "three";
export const ROOF_PROFILE_PITCH=.076,ROOF_PROFILE_DEPTH=.018;
function roofBasis(a:THREE.Vector3,b:THREE.Vector3,c:THREE.Vector3){
 const normal=b.clone().sub(a).cross(c.clone().sub(a)).normalize();
 if(normal.y<0)normal.negate();
 const axis=new THREE.Vector3(-normal.z,0,normal.x);
 if(axis.lengthSq()<1e-12)axis.set(1,0,0);else axis.normalize();
 if(axis.x<-1e-8||(Math.abs(axis.x)<=1e-8&&axis.z<0))axis.negate();
 const downslope=normal.clone().cross(axis).normalize();
 return {axis,downslope,normal};
}
/** Roof UVs follow each actual face's cross-slope and slope axes. Global
 * phase keeps adjacent coplanar triangles and eave strips registered. */
export function roofProfileUV(g:THREE.BufferGeometry,pitch=ROOF_PROFILE_PITCH,length=1.4){
 const p=g.getAttribute("position"),uv=new Float32Array(p.count*2);
 for(let i=0;i+2<p.count;i+=3){
  const vs=[0,1,2].map(j=>new THREE.Vector3().fromBufferAttribute(p,i+j));
  const {axis,downslope}=roofBasis(vs[0],vs[1],vs[2]);
  vs.forEach((v,j)=>{uv[(i+j)*2]=v.dot(axis)/pitch;uv[(i+j)*2+1]=v.dot(downslope)/length;});
 }
 g.setAttribute("uv",new THREE.BufferAttribute(uv,2));return g;
}
// Presentation mesh only. Subdivide planar roof triangles into strips along a
// deterministic horizontal cross-slope axis; no change to the canonical shell.
export function corrugatedRoofGeometry(vertices:readonly (readonly number[])[],pitch=ROOF_PROFILE_PITCH,depth=ROOF_PROFILE_DEPTH,segments=6,maxTriangles=12000,connected=false){
 const out:number[]=[],uv:number[]=[],normals:number[]=[];const step=pitch/segments;
 if(!Number.isInteger(segments)||segments<2||segments>6||!Number.isInteger(maxTriangles)||maxTriangles<1||maxTriangles>80000||vertices.length%3||vertices.length>12000||!Number.isFinite(step)||step<=0||!Number.isFinite(depth)||depth<0)return null;
 type V=THREE.Vector3;
 const clip=(poly:V[],axis:V,edge:number,greater:boolean)=>{
  const result:V[]=[];
  for(let i=0;i<poly.length;i++){const a=poly[i],b=poly[(i+1)%poly.length],da=a.dot(axis)-edge,db=b.dot(axis)-edge,inside=greater?da>=-1e-8:da<=1e-8,next=greater?db>=-1e-8:db<=1e-8;
   if(inside)result.push(a);if(inside!==next&&Math.abs(da-db)>1e-12)result.push(a.clone().lerp(b,da/(da-db)));
  }return result;
 };
 for(let i=0;i<vertices.length;i+=3){
  const tri=vertices.slice(i,i+3).map(v=>new THREE.Vector3(v[0],v[1],v[2]));
  if(tri.some(v=>!Number.isFinite(v.x+v.y+v.z)))return null;
  const {normal,axis,downslope}=roofBasis(tri[0],tri[1],tri[2]);
  if(Math.abs(normal.y)<.1)return null;
  const lo=Math.floor(Math.min(...tri.map(v=>v.dot(axis)))/step),hi=Math.ceil(Math.max(...tri.map(v=>v.dot(axis)))/step);
  if(hi-lo>20000)return null;
  const reliefAt=(u:number)=>depth*(.5-.5*Math.cos(u*2*Math.PI));
  // A consistent piecewise-linear profile is essential: original triangulation
  // may add different intermediate points on the two sides of the roof/eave join.
  for(let j=lo;j<hi;j++){
   const poly=clip(clip(tri,axis,j*step,true),axis,(j+1)*step,false);
   const low=reliefAt(j/segments),high=reliefAt((j+1)/segments);
   const stripNormal=normal.clone().addScaledVector(axis,-normal.y*(high-low)/step).normalize();
   const emit=(v:V)=>{const u=v.dot(axis)/pitch,t=Math.max(0,Math.min(1,(v.dot(axis)-j*step)/step));
    out.push(v.x,v.y+(connected?low+(high-low)*t:reliefAt(u)),v.z);
    uv.push(u,v.dot(downslope)/1.4);if(connected)normals.push(...stripNormal.toArray());
   };
   for(let k=1;k+1<poly.length;k++){
    const a=poly[0],b=poly[k],c=poly[k+1],cross=b.clone().sub(a).cross(c.clone().sub(a));
    if(connected&&Math.abs(cross.y)<1e-12)continue;
    emit(a);if(connected&&cross.y<0){emit(c);emit(b);}else{emit(b);emit(c);}
    if(out.length>maxTriangles*9)return null;
   }
  }
 }
 if(!out.length)return null;
 const g=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(out,3));g.setAttribute("uv",new THREE.Float32BufferAttribute(uv,2));if(connected)g.setAttribute("normal",new THREE.Float32BufferAttribute(normals,3));else g.computeVertexNormals();return g;
}

/** Use one identical corrugation sampling grid for all connected roof pieces,
 * with a whole-roof triangle budget. No isolated raised edge fallback. */
export function connectedRoofRelief(parts:readonly (readonly (readonly number[])[])[],budget=60000){
 for(const segments of [4,2]){
  const result:THREE.BufferGeometry[]=[];let remaining=budget;
  for(const vertices of parts){
   const g=corrugatedRoofGeometry(vertices,ROOF_PROFILE_PITCH,ROOF_PROFILE_DEPTH,segments,remaining,true);
   if(!g)break;
   result.push(g);remaining-=g.getAttribute("position").count/3;
  }
  if(result.length===parts.length)return result;
  for(const g of result)g.dispose();
 }
 return null;
}
