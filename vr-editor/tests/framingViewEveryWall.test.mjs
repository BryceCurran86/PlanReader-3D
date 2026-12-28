import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import * as THREE from "three";
import {illustrativeTimberFrame} from "../src/buildScene.ts";
import {createStaticArchitectureBatch} from "../src/vrRenderOptimizer.ts";

const wall=(extra={})=>({proposalId:"w",scopeKey:"s",levelId:"g",start:[0,0],end:[4,0],heightM:2.4,openings:[],...extra});
const boxes=(group,role)=>{
  const mesh=group.children.find(c=>c.userData.frameRole===role),out=[],m=new THREE.Matrix4();
  for(let i=0;i<(mesh?.count??0);i++){mesh.getMatrixAt(i,m);out.push(new THREE.Box3(new THREE.Vector3(-.5,-.5,-.5),new THREE.Vector3(.5,.5,.5)).applyMatrix4(m));}
  return out;
};

test("a raked wall's studs reach up under its sloping top and never through it",()=>{
  const frame=illustrativeTimberFrame(wall({endHeightM:3.6}));
  const studs=boxes(frame,"stud").sort((a,b)=>a.min.x-b.min.x);
  assert.ok(studs.length>6);
  for(const s of studs)assert.ok(s.max.y<=2.4+1.2*s.max.x/4+1e-6);
  assert.ok(studs.at(-1).max.y-studs[0].max.y>1);
  const plates=boxes(frame,"top-plate");
  assert.equal(plates.length,2);
  assert.ok(Math.max(...plates.map(p=>p.max.y))>3.55);
});

test("two clashing openings do not cost a wall its frame",()=>{
  const o=(openingId,offsetM)=>({openingId,kind:"window",offsetM,widthM:1.2,heightM:1,sillHeightM:1});
  assert.ok(illustrativeTimberFrame(wall({openings:[o("a",1),o("b",1.5)]})).children.length>0);
});

test("walls hidden for the framing view stay hidden once the merged walls are released",()=>{
  const scene=new THREE.Scene(),root=new THREE.Group();scene.add(root);
  const mats=[0,1,2].map(i=>{const m=new THREE.MeshStandardMaterial(),w=new THREE.Mesh(new THREE.BoxGeometry(2,2.4,.1),m);w.position.x=i*2;root.add(w);return m;});
  const batch=createStaticArchitectureBatch(scene,18);
  batch.refresh([root],["finished"],true);
  batch.clear();
  for(const m of mats)m.visible=false;      // the framing view
  batch.refresh([root],["framing"],true);
  assert.equal(batch.batchCount(),0);
  assert.ok(mats.every(m=>!m.visible));
  const scenePass=readFileSync(new URL("../src/Scene.tsx",import.meta.url),"utf8");
  const pass=scenePass.indexOf("surfaceVisibilityKey=visibilityKey;"),release=scenePass.indexOf("staticArchBatch.clear();",pass),first=scenePass.indexOf("for (const obj of pickables)",pass);
  assert.ok(pass>0&&release>pass&&release<first);
});
