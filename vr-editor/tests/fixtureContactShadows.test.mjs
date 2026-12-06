import assert from "node:assert/strict";
import test from "node:test";
import * as THREE from "three";
import { createFixtureContactShadows } from "../src/fixtureContactShadows.ts";

test("contact shading follows floor mounts in one bounded soft-shadow batch", () => {
  const scene = new THREE.Scene();
  const view = createFixtureContactShadows(scene);
  const shadow = scene.children[0];
  assert.ok(shadow instanceof THREE.InstancedMesh);
  const { data, width, height } = shadow.material.map.image;
  assert.equal(data[3], 0);
  assert.equal(data[(width * Math.floor(height / 2) + Math.floor(width / 2)) * 4 + 3], 255);
  assert.equal(shadow.material.depthWrite, false);
  assert.equal(shadow.visible, false);

  const host = new THREE.Group(), fixture = new THREE.Group();
  host.position.set(5, 0.25, -2);
  fixture.position.set(1, 0.001, 3);
  fixture.rotation.y = Math.PI / 2;
  host.add(fixture);
  scene.add(host);
  view.add(fixture, 1.8, 0.8);
  view.add(fixture, 0, 0.8);
  assert.equal(shadow.count, 1);
  const matrix = new THREE.Matrix4(), p = new THREE.Vector3(), r = new THREE.Quaternion(), size = new THREE.Vector3();
  shadow.getMatrixAt(0, matrix);
  matrix.decompose(p, r, size);
  assert.ok(p.distanceTo(new THREE.Vector3(6, 0.255, 1)) < 1e-6);
  assert.ok(size.x > 1.8 && size.z > 0.8);
  assert.ok(Math.abs(r.dot(fixture.quaternion)) > 0.9999);
  view.setVisible(true);
  assert.equal(shadow.visible, true);

  for (let i = 0; i < 305; i++) view.add(fixture, 1, 1);
  assert.equal(shadow.count, 300);
  view.clear();
  assert.equal(shadow.count, 0);
  let disposed = 0;
  shadow.material.map.addEventListener("dispose", () => disposed++);
  view.dispose();
  assert.equal(shadow.parent, null);
  assert.equal(disposed, 1);
});


test("ambient contact patches remain horizontal even for tilted fixtures and reject nonfinite transforms",()=>{
 const scene=new THREE.Scene(),view=createFixtureContactShadows(scene),mesh=scene.children[0];
 const item=new THREE.Group();item.rotation.set(.4,.5,.3);item.position.set(1,2,3);scene.add(item);
 view.add(item,1,2);assert.equal(mesh.count,1);
 const matrix=new THREE.Matrix4(),p=new THREE.Vector3(),q=new THREE.Quaternion(),size=new THREE.Vector3();
 mesh.getMatrixAt(0,matrix);matrix.decompose(p,q,size);
 assert.ok(new THREE.Vector3(0,1,0).applyQuaternion(q).distanceTo(new THREE.Vector3(0,1,0))<1e-6);
 item.position.x=NaN;view.add(item,1,2);assert.equal(mesh.count,1);
 view.dispose();
});

import {createCatalogueScene} from "../src/catalogueScene.ts";
test("catalogue teardown removes owned preview lights, contact shadows and selection helpers",()=>{
 const scene=new THREE.Scene(),unrelated=new THREE.Group();scene.add(unrelated);
 const view=createCatalogueScene(scene);
 assert.ok(scene.children.length>1);
 view.dispose();assert.deepEqual(scene.children,[unrelated]);
});

test("wall-floor ambient contact skips doorway gaps and unsupported sides",()=>{
 const scene=new THREE.Scene(),view=createFixtureContactShadows(scene),shadow=scene.children[0];
 const floor=new THREE.Mesh(new THREE.PlaneGeometry(8,3).rotateX(-Math.PI/2),new THREE.MeshBasicMaterial({side:THREE.DoubleSide}));
 floor.position.set(2,.002,1.5);scene.add(floor);floor.updateMatrixWorld(true);
 view.addWallRun([0,0],[4,0],.05,[[1,2]],[floor]);
 assert.equal(shadow.count,2,"only solid wall segments on the grounded side");
 const matrix=new THREE.Matrix4(),p=new THREE.Vector3(),q=new THREE.Quaternion(),size=new THREE.Vector3();
 shadow.getMatrixAt(0,matrix);matrix.decompose(p,q,size);assert.ok(Math.abs(p.x-.5)<1e-6);assert.ok(Math.abs(size.x-1)<1e-6);assert.ok(p.z>0);
 shadow.getMatrixAt(1,matrix);matrix.decompose(p,q,size);assert.ok(Math.abs(p.x-3)<1e-6);assert.ok(Math.abs(size.x-2)<1e-6);
 view.addWallRun([0,0],[4,0],.05,[],[]);assert.equal(shadow.count,2);
 view.dispose();floor.geometry.dispose();floor.material.dispose();
});

test("contact profile has a dense core and smoothly declining penumbra",()=>{
 const scene=new THREE.Scene(),view=createFixtureContactShadows(scene),map=scene.children[0].material.map.image;
 const alpha=x=>map.data[(Math.floor(map.height/2)*map.width+x)*4+3];
 const samples=[32,40,48,56,63].map(alpha);
 assert.equal(samples[0],255);
 assert.ok(samples.every((v,i)=>i===0||v<=samples[i-1]));
 assert.ok(samples[2]>samples[3]&&samples[3]>samples[4]);
 assert.equal(scene.children.length,1);
 view.dispose();
});
