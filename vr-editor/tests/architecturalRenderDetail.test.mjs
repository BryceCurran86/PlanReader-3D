import test from "node:test";import assert from "node:assert/strict";
import * as THREE from "three";
import {contactLightDimensions,fitArchitecturalShadow,apertureSampleOffsets,equalRenderInputs} from "../src/architecturalRenderDetail.ts";
import {bakeFloorContactLight} from "../src/floorContactLightmap.ts";
import {bakeFloorDaylight} from "../src/floorDaylightBake.ts";
import {createOutdoorEnvironment} from "../src/outdoorEnvironment.ts";
import {createPhotoFurnitureInstances} from "../src/photoFurnitureInstances.ts";
test("long house contact maps are aspect-matched and improve world detail without expanding all maps",()=>{
 const [w,h]=contactLightDimensions(30,12);assert.equal(w,1024);assert.equal(h,410);
 const map=bakeFloorContactLight([],"s","l",{minX:0,maxX:30,minZ:0,maxZ:12});
 assert.equal(map.texture.image.width,w);assert.equal(map.texture.image.height,h);assert.equal(map.texture.image.data.length,w*h*4);map.texture.dispose();
 assert.deepEqual(contactLightDimensions(4,4),[128,128]);assert.deepEqual(contactLightDimensions(12,30),[410,1024]);
});
test("fitted directional shadow contains every corner of off-origin multi-storey bounds",()=>{
 const light=new THREE.DirectionalLight();light.position.set(10,9,7);
 const box=new THREE.Box3(new THREE.Vector3(0,-2,100),new THREE.Vector3(31,10,112));
 assert.equal(fitArchitecturalShadow(light,box,2048),true);
 const cam=light.shadow.camera;cam.updateMatrixWorld(true);
 for(const x of [0,31])for(const y of [-2,10])for(const z of [100,112]){
  const p=new THREE.Vector3(x,y,z).project(cam);assert.ok(Math.max(Math.abs(p.x),Math.abs(p.y),Math.abs(p.z))<=1,JSON.stringify(p));
 }
 assert.ok(cam.right-cam.left<62);assert.ok(cam.top-cam.bottom<62);
 assert.equal(fitArchitecturalShadow(light,new THREE.Box3(),2048),false);
});
test("wide aperture energy stays bounded and daylight stays blocked behind an opaque full partition",()=>{
 assert.deepEqual(apertureSampleOffsets(3),[-.3,0,.3]);assert.deepEqual(apertureSampleOffsets(.8),[0]);
 const wall=(id,start,end,exterior,openings=[])=>({proposalId:id,scopeKey:"s",levelId:"l",start,end,heightM:2.7,assembly:{profile:exterior?"external-timber":"internal-timber",sourceRole:exterior?"exterior":"internal",thicknessMm:90,exteriorSide:"right"},openings});
 const a=wall("ext",[0,0],[6,0],true,[{openingId:"w",openingKind:"window",offsetM:1,widthM:4,heightM:1.2,sillHeightM:.8}]),b=wall("block",[0,2],[6,2],false),bounds={minX:0,maxX:6,minZ:0,maxZ:6};
 const light=bakeFloorDaylight([a],"s","l",bounds,64),dark=bakeFloorDaylight([a,b],"s","l",bounds,64);
 const sample=(t,x,z)=>t.image.data[(Math.floor(z/6*64)*64+Math.floor(x/6*64))*4];
 assert.ok(sample(light,3,3)>0);assert.equal(sample(dark,3,3),0);assert.ok(sample(light,1,1)>0);
 for(let i=0;i<light.image.data.length;i+=4)assert.ok(light.image.data[i]<=166);light.dispose();dark.dispose();
});
test("bake cache uses immutable geometry references and exact bounds",()=>{
 const walls=[],a=[walls,"s","l",0,0,31,12];assert.ok(equalRenderInputs(a,[walls,"s","l",0,0,31,12]));
 assert.equal(equalRenderInputs(a,[[],"s","l",0,0,31,12]),false);assert.equal(equalRenderInputs(a,[walls,"s","l",0,0,30,12]),false);
});
test("outdoor landscape allocates only when visible and sky follows light direction",()=>{
 const scene=new THREE.Scene(),env=createOutdoorEnvironment(scene),bounds={minX:0,maxX:8,minZ:0,maxZ:8};
 env.update(false,false,0,0,false,bounds,true);assert.ok(!scene.getObjectByName("Illustrative landscaping"));
 env.update(true,false,0,0,false,bounds,true,[0,1,0]);assert.ok(scene.getObjectByName("Illustrative landscaping"));
 assert.deepEqual(scene.getObjectByName("PresentationSky").material.uniforms.sunDirection.value.toArray(),[0,1,0]);env.dispose();
});
test("distant repeated furniture retains separate spatial draw batches and exact raycast meshes",()=>{
 const scene=new THREE.Scene(),instance=createPhotoFurnitureInstances(scene),g=new THREE.BoxGeometry(1,1,1),m=new THREE.MeshStandardMaterial(),roots=[];
 for(const x of [0,1,40,41]){
  const r=new THREE.Group();r.userData.photographicFurniture=true;r.position.x=x;
  const mesh=new THREE.Mesh(g,m);mesh.userData.sharedFurnitureAsset=true;r.add(mesh);scene.add(r);roots.push(r);
 }
 instance.refresh(roots,()=>true);assert.equal(instance.layer.children.length,2);assert.equal(instance.saved(),2);
 for(const b of instance.layer.children){assert.equal(b.count,2);assert.ok(b.boundingBox.max.x-b.boundingBox.min.x<3);}
 instance.dispose();assert.ok(roots.every(r=>r.children[0].material===m));g.dispose();m.dispose();
});
