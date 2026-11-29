import * as THREE from "three";
// Presentation mesh only. Subdivide planar roof triangles into strips along a
// deterministic horizontal cross-slope axis; no change to the canonical shell.
export function corrugatedRoofGeometry(vertices:readonly (readonly number[])[],pitch=.076,depth=.018){
 const out:number[]=[];const step=pitch/6;
 if(vertices.length%3||vertices.length>12000||!Number.isFinite(step)||step<=0||!Number.isFinite(depth)||depth<0)return null;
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
  const normal=tri[1].clone().sub(tri[0]).cross(tri[2].clone().sub(tri[0])).normalize();
  if(Math.abs(normal.y)<.1)return null;
  // Ribs run downslope; the projected cross-slope coordinate is constant on a rib.
  const axis=new THREE.Vector3(-normal.z,0,normal.x);if(axis.lengthSq()<1e-12)axis.set(1,0,0);else axis.normalize();
  if(axis.x<-1e-8||(Math.abs(axis.x)<=1e-8&&axis.z<0))axis.negate();
  const lo=Math.floor(Math.min(...tri.map(v=>v.dot(axis)))/step),hi=Math.ceil(Math.max(...tri.map(v=>v.dot(axis)))/step);
  if(hi-lo>20000)return null;
  const emit=(v:V)=>{out.push(v.x,v.y+depth*(.5-.5*Math.cos(v.dot(axis)*2*Math.PI/pitch)),v.z);};
  for(let j=lo;j<hi;j++){const poly=clip(clip(tri,axis,j*step,true),axis,(j+1)*step,false);
   for(let k=1;k+1<poly.length;k++){emit(poly[0]);emit(poly[k]);emit(poly[k+1]);if(out.length>900000)return null;}
  }
 }
 if(!out.length)return null;
 const g=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(out,3));g.computeVertexNormals();return g;
}
