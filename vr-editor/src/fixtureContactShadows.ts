import * as THREE from "three";

const TEXTURE_SIZE = 64;
const MAX_SHADOWS = 300;

function contactTexture() {
  const data = new Uint8Array(TEXTURE_SIZE * TEXTURE_SIZE * 4);
  for (let y = 0; y < TEXTURE_SIZE; y++) {
    for (let x = 0; x < TEXTURE_SIZE; x++) {
      const u = Math.abs((x + 0.5) / TEXTURE_SIZE * 2 - 1);
      const v = Math.abs((y + 0.5) / TEXTURE_SIZE * 2 - 1);
      const radius = Math.hypot(Math.max(0, u - 0.46), Math.max(0, v - 0.46));
      const falloff = Math.max(0, 1 - radius / 0.5);
      // Compact dense contact core plus a wider, softer penumbra.
      // The existing single instanced batch and texture remain unchanged.
      const broad=falloff*falloff*(3-2*falloff);
      const core=Math.max(0,1-Math.hypot(u,v)/.78);
      const alpha=Math.min(1,.72*broad+.28*core*core+.28*broad*core);
      data[(y * TEXTURE_SIZE + x) * 4 + 3] = Math.round(255 * (u<.04&&v<.04?1:alpha));
    }
  }
  const texture = new THREE.DataTexture(data, TEXTURE_SIZE, TEXTURE_SIZE, THREE.RGBAFormat);
  texture.magFilter = THREE.LinearFilter;
  texture.minFilter = THREE.LinearFilter;
  texture.needsUpdate = true;
  return texture;
}

/** A single ground-contact shading pass for local floor fixtures. The existing
 * lighting and directional shadows remain responsible for cast shadows. */
export function createFixtureContactShadows(scene: THREE.Scene) {
  const map = contactTexture();
  const geometry = new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2);
  const material = new THREE.MeshBasicMaterial({
    map, transparent: true, opacity: 0.23, depthWrite: false, toneMapped: false,
  });
  const mesh = new THREE.InstancedMesh(geometry, material, MAX_SHADOWS);
  mesh.name = "Floor fixture contact shadows";
  mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  mesh.frustumCulled = false;
  mesh.count = 0;
  mesh.visible = false;
  scene.add(mesh);

  const position = new THREE.Vector3();
  const rotation = new THREE.Quaternion();
  const scale = new THREE.Vector3();
  const forward = new THREE.Vector3(), up = new THREE.Vector3(0,1,0);
  const transform = new THREE.Matrix4();

  const floorRay=new THREE.Raycaster();
  const floorSamples=new THREE.Vector3();
  /** Grounded wall-floor contact, clipped to explicitly present local floor hosts. */
  function addWallRun(start:readonly number[],end:readonly number[],halfThickness:number,gaps:readonly (readonly [number,number])[],floorHosts:THREE.Mesh[]){
    if(!floorHosts.length||![...start,...end,halfThickness].every(Number.isFinite)||halfThickness<0)return;
    const dx=end[0]-start[0],dz=end[1]-start[1],length=Math.hypot(dx,dz);
    if(length<.05||length>200)return;
    const ux=dx/length,uz=dz/length,spread=.12;
    const intervals=gaps.filter(g=>g.length===2&&g.every(Number.isFinite)&&g[1]>g[0]).map(([a,b])=>[Math.max(0,a),Math.min(length,b)]).filter(([a,b])=>b>a).sort((a,b)=>a[0]-b[0]);
    const solid:[number,number][]=[];let cursor=0;
    for(const [a,b] of intervals){if(a>cursor)solid.push([cursor,a]);cursor=Math.max(cursor,b);}
    if(cursor<length)solid.push([cursor,length]);
    for(const [a,b] of solid)for(const side of [-1,1]){
      if(mesh.count>=MAX_SHADOWS)return;
      if(b-a<.08||b-a>20)continue;
      const offset=side*(halfThickness+spread/2);
      const grounded=[a+.01,(a+b)/2,b-.01].every(t=>{
        floorSamples.set(start[0]+ux*t-uz*offset,1,start[1]+uz*t+ux*offset);
        floorRay.set(floorSamples,new THREE.Vector3(0,-1,0));floorRay.far=1.05;
        return floorRay.intersectObjects(floorHosts,false).some(hit=>Math.abs(hit.point.y-.002)<.015);
      });
      if(!grounded)continue;
      const middle=(a+b)/2;
      position.set(start[0]+ux*middle-uz*offset,.008,start[1]+uz*middle+ux*offset);
      rotation.setFromAxisAngle(up,-Math.atan2(uz,ux));scale.set(b-a,1,spread);
      mesh.setMatrixAt(mesh.count++,transform.compose(position,rotation,scale));mesh.instanceMatrix.needsUpdate=true;
    }
  }
  return {
    addWallRun,
    clear() { mesh.count = 0; },
    add(node: THREE.Object3D, widthM: number, depthM: number) {
      if (mesh.count >= MAX_SHADOWS ||
          ![widthM, depthM].every(size => Number.isFinite(size) && size > 0 && size <= 20)) return;
      node.getWorldPosition(position);
      node.getWorldQuaternion(rotation);
      if(![position.x,position.y,position.z,rotation.x,rotation.y,rotation.z,rotation.w].every(Number.isFinite))return;
      // Contact occlusion lies on the floor, not on a tilted fixture mesh.
      // Retain world yaw but discard pitch and roll so the patch cannot float.
      forward.set(0,0,1).applyQuaternion(rotation);
      rotation.setFromAxisAngle(up,Math.hypot(forward.x,forward.z)>1e-6?Math.atan2(forward.x,forward.z):0);
      position.y += 0.004;
      const spread = Math.min(0.24, Math.max(.04,Math.min(widthM, depthM) * 0.30));
      scale.set(widthM + spread * 2, 1, depthM + spread * 2);
      mesh.setMatrixAt(mesh.count++, transform.compose(position, rotation, scale));
      mesh.instanceMatrix.needsUpdate = true;
    },
    setVisible(visible: boolean) { mesh.visible = visible; },
    dispose() {
      scene.remove(mesh);
      mesh.dispose();
      geometry.dispose();
      material.dispose();
      map.dispose();
    },
  };
}
