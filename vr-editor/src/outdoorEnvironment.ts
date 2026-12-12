import * as THREE from "three";
import {photoTexture} from "./architecturalAssets.ts";
/** Non-measurable presentation only: never registered as a pick or navigation host. */
export function createOutdoorEnvironment(scene:THREE.Scene){
 const size=256,bytes=new Uint8Array(size*size*4);
 let seed=1709;
 const rand=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296;};
 for(let y=0;y<size;y++)for(let x=0;x<size;x++){
  const u=x/size*Math.PI*2,v=y/size*Math.PI*2;
  const patch=Math.sin(u*3+Math.cos(v*2))*.45+Math.sin(v*5+Math.sin(u*4))*.25+Math.cos(u*7-v*9)*.12;
  const blade=Math.sin(u*83+Math.sin(v*31)*1.3)*.5+.5,fleck=rand(),i=(y*size+x)*4;
  bytes[i]=Math.round(76+patch*16+blade*13+fleck*11);bytes[i+1]=Math.round(99+patch*19+blade*17+fleck*13);bytes[i+2]=Math.round(52+patch*13+blade*8+fleck*10);bytes[i+3]=255;
 }
 const texture=new THREE.DataTexture(bytes,size,size);
 texture.colorSpace=THREE.SRGBColorSpace;texture.wrapS=texture.wrapT=THREE.RepeatWrapping;
 texture.repeat.set(240,240);texture.anisotropy=4;texture.magFilter=THREE.LinearFilter;texture.minFilter=THREE.LinearMipmapLinearFilter;texture.generateMipmaps=true;texture.needsUpdate=true;
 const photo=photoTexture("grass-colour.jpg");if(photo)photo.repeat.set(120,120);
 // Break the obvious photographic repetition with a world-space, low-frequency
 // colour field. No extra geometry, texture lookups or shadow passes.
 const grassMaterial=new THREE.MeshStandardMaterial({map:photo??texture,color:0xffffff,roughness:.98,metalness:0});
 grassMaterial.onBeforeCompile=shader=>{
  shader.vertexShader=shader.vertexShader.replace("#include <common>","#include <common>\nvarying vec2 vLawnWorld;").replace("#include <begin_vertex>","#include <begin_vertex>\nvLawnWorld=(modelMatrix*vec4(position,1.0)).xz;");
  shader.fragmentShader=shader.fragmentShader.replace("#include <common>","#include <common>\nvarying vec2 vLawnWorld;").replace("#include <color_fragment>","#include <color_fragment>\nfloat lawnPatch=sin(vLawnWorld.x*.57+sin(vLawnWorld.y*.29))*cos(vLawnWorld.y*.43)+.4*sin(dot(vLawnWorld,vec2(.21,.33)));\ndiffuseColor.rgb*=mix(vec3(.80,.86,.70),vec3(1.10,1.07,.98),smoothstep(-1.4,1.4,lawnPatch));");
 };
 grassMaterial.customProgramCacheKey=()=>"world-lawn-variation-v1";
 const grass=new THREE.Mesh(new THREE.PlaneGeometry(240,240),grassMaterial);
 grass.rotation.x=-Math.PI/2;grass.position.y=-.04;grass.receiveShadow=true;grass.name="PresentationGrass";scene.add(grass);
 const sky=new THREE.Mesh(new THREE.SphereGeometry(110,24,12),new THREE.ShaderMaterial({
  side:THREE.BackSide,depthWrite:false,toneMapped:false,
  uniforms:{night:{value:0},sunDirection:{value:new THREE.Vector3(10,9,7).normalize()}},
  vertexShader:"varying vec3 vDirection; void main(){vDirection=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0);}",
  fragmentShader:`varying vec3 vDirection; uniform float night; uniform vec3 sunDirection;
  void main(){
   vec3 d=normalize(vDirection); float t=smoothstep(-0.035,0.85,d.y);
   vec3 day=mix(vec3(.84,.89,.94),vec3(.19,.43,.76),pow(t,.65));
   float sunFacing=max(0.0,dot(d,sunDirection));
   float haze=exp(-max(0.0,d.y)*7.0);
   day=mix(day,vec3(.97,.91,.82),haze*.32);
   day+=vec3(.30,.23,.14)*pow(sunFacing,24.0)*.48;
   float cloudField=sin(d.x*18.0+d.z*11.0)*.35+sin(d.z*31.0-d.x*9.0)*.18+sin(d.x*57.0+d.z*41.0)*.09;
   float cloud=smoothstep(.16,.43,cloudField)*smoothstep(.03,.28,d.y)*(1.0-smoothstep(.72,.95,d.y));
   day=mix(day,vec3(.94,.95,.96),cloud*.64);
   vec3 dark=mix(vec3(.12,.18,.24),vec3(.015,.035,.09),t);
   gl_FragColor=vec4(clamp(mix(day,dark,night),0.0,1.0),1.0);
  }`
 }));
 sky.name="PresentationSky";sky.renderOrder=-10;sky.frustumCulled=false;scene.add(sky);
 const garden=new THREE.Group();garden.name="Illustrative landscaping";
 type Bounds={minX:number;maxX:number;minZ:number;maxZ:number};
 let lastBounds:Bounds|null=null;
 const trunkGeometry=new THREE.CylinderGeometry(.075,.13,2.4,8);
 const leafGeometry=new THREE.IcosahedronGeometry(1,2);
 const leafPositions=leafGeometry.getAttribute("position");
 const leafColors=new Float32Array(leafPositions.count*3);
 for(let i=0;i<leafPositions.count;i++){const x=leafPositions.getX(i),y=leafPositions.getY(i),z=leafPositions.getZ(i);const ripple=1+.12*Math.sin(x*19+z*11)*Math.cos(y*17);leafPositions.setXYZ(i,x*ripple,y*ripple,z*ripple);const shade=.68+.32*(.5+.5*Math.sin(x*21+y*13+z*17));leafColors.set([shade*.88,shade,shade*.74],i*3);}
 leafGeometry.setAttribute("color",new THREE.BufferAttribute(leafColors,3));leafGeometry.computeVertexNormals();
 const trunkMaterial=new THREE.MeshStandardMaterial({color:0x786550,roughness:.95});
 const leafMaterial=new THREE.MeshStandardMaterial({color:0x728858,roughness:.96,vertexColors:true});
 const mulchMaterial=new THREE.MeshStandardMaterial({color:0x65513e,roughness:1});
 const pavingPhoto=photoTexture("concrete-colour.jpg");
 const pavingMaterial=new THREE.MeshStandardMaterial({color:0xb0aaa0,map:pavingPhoto??null,roughness:.91});
 const bedGeometry=new THREE.BoxGeometry(1,.045,1);
 const pathGeometry=new THREE.BoxGeometry(1,.045,1);
 function populate(b:Bounds|null){
  for(const child of garden.children)if(child instanceof THREE.InstancedMesh)child.dispose();garden.clear();lastBounds=b?{...b}:null;if(!b){scene.remove(garden);return;}scene.add(garden);
  const width=b.maxX-b.minX,depth=b.maxZ-b.minZ;if(![b.minX,b.maxX,b.minZ,b.maxZ].every(Number.isFinite)||width<2||depth<2||width>100||depth>100)return;
  const batches=new Map<string,{geometry:THREE.BufferGeometry;material:THREE.Material;objects:THREE.Object3D[];castShadow:boolean}>();
  const put=(g:THREE.BufferGeometry,m:THREE.Material,x:number,y:number,z:number,sx:number,sy:number,sz:number,castShadow=false)=>{
   const key=g.uuid+":"+m.uuid+":"+castShadow;
   let batch=batches.get(key);if(!batch){batch={geometry:g,material:m,objects:[],castShadow};batches.set(key,batch);}
   const object=new THREE.Object3D();object.position.set(x,y,z);object.scale.set(sx,sy,sz);batch.objects.push(object);return object;
  };
  // Illustrative planting only, outside the editable starter-house envelope.
  const trees=[[b.minX-3,b.minZ-3],[b.maxX+3,b.maxZ+3]];
  for(const [x,z] of trees){put(trunkGeometry,trunkMaterial,x,1.18,z,1,1,1,true);
   for(let i=0;i<7;i++){const a=i*2.39996;put(leafGeometry,leafMaterial,x+Math.cos(a)*.72,2.3+i%3*.28,z+Math.sin(a)*.72,1.1,.85,1.05,true);}
  }
  const z=b.maxZ+1.8;
  put(bedGeometry,mulchMaterial,(b.minX+b.maxX)/2,-.012,z,Math.min(width,12),1,.9);
  const count=Math.min(16,Math.max(3,Math.floor(width/.85)));
  for(let i=0;i<count;i++){const x=(b.minX+b.maxX)/2+((i+.5)/count-.5)*Math.min(width,12);
   const shrub=put(leafGeometry,leafMaterial,x,.26,z,.35,.32,.36);shrub.rotation.y=i*1.7;
  }
  // Separate garden stepping stones, not a claimed driveway or access route.
  for(let i=0;i<6;i++)put(pathGeometry,pavingMaterial,b.minX-1.4,-.01,b.minZ+1+i*.65,.55,1,.42);
  for(const batch of batches.values()){
   const mesh=new THREE.InstancedMesh(batch.geometry,batch.material,batch.objects.length);
   batch.objects.forEach((object,i)=>{object.updateMatrix();mesh.setMatrixAt(i,object.matrix);});
   mesh.castShadow=batch.castShadow;mesh.receiveShadow=true;mesh.instanceMatrix.needsUpdate=true;
   mesh.computeBoundingBox();mesh.computeBoundingSphere();garden.add(mesh);
  }
 }
 let previous:string|null=null;
 return {update(enabled:boolean,night:boolean,x:number,z:number,photographicSky=false,bounds:Bounds|null=null,detail=true,sunDirection?:readonly [number,number,number]){
  if(enabled&&detail&&(bounds===null?lastBounds!==null:!lastBounds||bounds.minX!==lastBounds.minX||bounds.maxX!==lastBounds.maxX||bounds.minZ!==lastBounds.minZ||bounds.maxZ!==lastBounds.maxZ))populate(bounds);
  garden.visible=enabled&&detail&&!!bounds;
  grass.visible=enabled;sky.visible=enabled&&!photographicSky;
  if(!enabled)return;
  grass.position.x=Math.round(x/20)*20;grass.position.z=Math.round(z/20)*20;
  sky.position.set(x,0,z);
  if(sunDirection)sky.material.uniforms.sunDirection.value.set(...sunDirection).normalize();
  const key=String(night);
  if(previous!==key){sky.material.uniforms.night.value=night?1:0;grass.material.color.setHex(night?0x64727c:0xffffff);previous=key;}
 },dispose(){for(const child of garden.children)if(child instanceof THREE.InstancedMesh)child.dispose();scene.remove(grass,sky,garden);for(const g of [trunkGeometry,leafGeometry,bedGeometry,pathGeometry])g.dispose();for(const m of [trunkMaterial,leafMaterial,mulchMaterial,pavingMaterial])m.dispose();grass.geometry.dispose();grass.material.dispose();sky.geometry.dispose();sky.material.dispose();texture.dispose();photo?.dispose();pavingPhoto?.dispose();}};
}
