import * as THREE from "three";
/** Aspect-matched lightmaps spend texels on the long axis instead of
 * oversampling the short axis. Bounded total allocation. */
export function contactLightDimensions(w:number,d:number,max=1024){
 if(![w,d,max].every(Number.isFinite)||w<=0||d<=0||max<128)return [128,128];
 const axis=Math.min(max,Math.max(128,2**Math.ceil(Math.log2(Math.max(w,d)*32))));
 return w>=d?[axis,Math.max(64,Math.ceil(axis*d/w))]:[Math.max(64,Math.ceil(axis*w/d)),axis];
}
/** Fit a directional light in its own view space around the actual
 * presentation bounds. Includes a ground margin for cast shadows. */
export function fitArchitecturalShadow(light:THREE.DirectionalLight,box:THREE.Box3,mapSize:number){
 if(box.isEmpty()||![...box.min.toArray(),...box.max.toArray()].every(Number.isFinite)||mapSize<1)return false;
 const center=box.getCenter(new THREE.Vector3()),size=box.getSize(new THREE.Vector3());
 const direction=light.position.clone().sub(light.target.position).normalize();
 if(direction.lengthSq()<.5)return false;
 const distance=Math.max(12,size.length()+8);
 light.target.position.copy(center);light.position.copy(center).addScaledVector(direction,distance);
 light.updateMatrixWorld(true);light.target.updateMatrixWorld(true);light.shadow.updateMatrices(light);
 const camera=light.shadow.camera,view=camera.matrixWorldInverse;
 const projected=new THREE.Box3();
 for(const x of [box.min.x,box.max.x])for(const y of [box.min.y,box.max.y])for(const z of [box.min.z,box.max.z])projected.expandByPoint(new THREE.Vector3(x,y,z).applyMatrix4(view));
 const w=projected.max.x-projected.min.x+2,h=projected.max.y-projected.min.y+2;
 const tx=w/mapSize,ty=h/mapSize,cx=Math.round((projected.min.x+projected.max.x)/2/tx)*tx,cy=Math.round((projected.min.y+projected.max.y)/2/ty)*ty;
 camera.left=cx-w/2-tx;camera.right=cx+w/2+tx;camera.bottom=cy-h/2-ty;camera.top=cy+h/2+ty;
 camera.near=Math.max(.1,-projected.max.z-2);camera.far=Math.max(camera.near+1,-projected.min.z+2);camera.updateProjectionMatrix();
 return true;
}
/** Wide openings emit from multiple positions with conserved total weight. */
export function apertureSampleOffsets(width:number){
 return width>=1.2?[-.30,0,.30]:[0];
}
/** Identical references and scalar bounds allow finish-only edits to reuse a bake. */
export function equalRenderInputs(a:readonly unknown[],b:readonly unknown[]){
 return a.length===b.length&&a.every((v,i)=>Object.is(v,b[i]));
}
