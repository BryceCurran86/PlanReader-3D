import test from "node:test";import assert from "node:assert/strict";
import * as THREE from "three";
import {createPhotoFurnitureInstances} from "../src/photoFurnitureInstances.ts";
import {bakeRoomReflection,roomReflectionCentre,createRoomReflectionLighting} from "../src/roomReflectionLighting.ts";
const wall=(id,a,b,openings=[],scopeKey="s")=>({proposalId:id,scopeKey,levelId:"l",start:a,end:b,heightM:2.7,assembly:{profile:"external-timber",sourceRole:"exterior",exteriorSide:"left",thicknessMm:140},openings});
const win={openingId:"w",openingKind:"window",offsetM:1,widthM:2,heightM:1.3,sillHeightM:.8};
const walls=[wall("a",[0,0],[4,0],[win]),wall("b",[4,0],[4,4]),wall("c",[4,4],[0,4]),wall("d",[0,4],[0,0])];
const room={proposalId:"r",scopeKey:"s",levelId:"l",start:[.07,.07],end:[3.93,3.93],heightM:2.7,polygon:[[.07,.07],[3.93,.07],[3.93,3.93],[.07,3.93]]};
test("AG59 runtime instancing preserves transforms, ray hits and source material ownership",()=>{
 const scene=new THREE.Scene(),geo=new THREE.BoxGeometry(1,1,1),mat=new THREE.MeshStandardMaterial();
 const make=(x)=>{const g=new THREE.Group();g.userData.photographicFurniture="chair";g.position.x=x;const m=new THREE.Mesh(geo,mat);m.userData.sharedFurnitureAsset=true;m.castShadow=true;g.add(m);scene.add(g);return g;};
 const roots=[make(0),make(3),make(6)];scene.updateMatrixWorld(true);
 const layer=createPhotoFurnitureInstances(scene);layer.refresh(roots,o=>o.visible);assert.equal(layer.saved(),2);
 const batch=layer.layer.children[0];assert.equal(batch.count,3);assert.equal(batch.geometry,geo);assert.equal(batch.material,mat);
 const matrix=new THREE.Matrix4();batch.getMatrixAt(1,matrix);assert.equal(matrix.elements[12],3);
 assert.equal(roots[1].children[0].material.visible,false);assert.equal(roots[1].children[0].castShadow,false);
 const ray=new THREE.Raycaster(new THREE.Vector3(3,0,4),new THREE.Vector3(0,0,-1));assert.ok(ray.intersectObject(roots[1],true).length);
 layer.clear();assert.equal(roots[1].children[0].material,mat);assert.equal(roots[1].children[0].castShadow,true);assert.equal(layer.layer.children.length,0);layer.dispose();
});
test("AG57 room-specific reflection uses scoped real window and nearest occluder",()=>{
 assert.ok(roomReflectionCentre(room));const bright=bakeRoomReflection(room,walls,64,32);
 const dark=bakeRoomReflection(room,[{...walls[0],openings:[]},...walls.slice(1)],64,32);
 assert.ok(Math.max(...bright.image.data)>3);assert.equal(Math.max(...dark.image.data),1);
 const foreign=bakeRoomReflection(room,[wall("foreign",[0,0],[4,0],[win],"other"),...walls.slice(1)],64,32);assert.equal(Math.max(...foreign.image.data),1);
 bright.dispose();dark.dispose();foreign.dispose();
});
test("Reflection binding affects only eligible local fixture material and restores it",()=>{
 const metal=new THREE.MeshStandardMaterial({metalness:.7}),paint=new THREE.MeshStandardMaterial({roughness:.9});
 const group=new THREE.Group();group.position.set(2,0,2);group.add(new THREE.Mesh(new THREE.BoxGeometry(),metal),new THREE.Mesh(new THREE.BoxGeometry(),paint));
 const lighting=createRoomReflectionLighting();lighting.update([room],walls,[group],"s","l",true,1);
 assert.deepEqual(lighting.counts(),{rooms:1,materials:1});assert.ok(metal.envMap);assert.equal(paint.envMap,null);
 const old=metal.envMap;lighting.update([room],walls,[group],"s","l",false,1);assert.equal(metal.envMap,null);assert.equal(lighting.counts().rooms,0);assert.ok(old);
});
