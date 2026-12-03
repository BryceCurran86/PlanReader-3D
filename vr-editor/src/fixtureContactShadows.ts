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
      const alpha = falloff * falloff * (3 - 2 * falloff);
      data[(y * TEXTURE_SIZE + x) * 4 + 3] = Math.round(255 * alpha);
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

  return {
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
      const spread = Math.min(0.18, Math.min(widthM, depthM) * 0.25);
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
