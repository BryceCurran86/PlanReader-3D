import * as THREE from "three";
import {RoundedBoxGeometry} from "three/addons/geometries/RoundedBoxGeometry.js";
import {mergeGeometries} from "three/addons/utils/BufferGeometryUtils.js";
import {applyFixtureFabric,fabricUV} from "./fixtureFabric.ts";
import type { ItemTarget, ItemVisual } from "./itemCatalogue";
import {
  ceramicWaterMaterial,
  engineeredStoneBenchtopMaterial,
  hardwoodFurnitureMaterial,
  pvdTapwareMaterial,
  recessedDownlightHaloMaterial,
  showerSafetyGlassMaterial,
  twoPackCabinetFrontMaterial,
  underCabinetLedMaterial,
  upholsteryFabricMaterial,
  vitreousChinaMaterial,
} from "./photorealMaterials.ts";
import { safeDisposeMaterial, sharedUnitQuad } from "./renderPerformancePool.ts";

import type {CabinetOptions} from "./itemPlacement.ts";
type FixtureSpec = Extract<ItemVisual, { kind: "fixture" }>;

export function createCatalogueFixture(spec: FixtureSpec, target: ItemTarget, cabinet?:CabinetOptions) {
  const group = new THREE.Group();
  const { widthM: w, heightM: h, depthM: d } = cabinet??spec;
  const {count,shape}=spec;
  const isCeramic=["toilet","bath","basin"].includes(shape)&&spec.metalness<.25;
  const isTapware=["mixer","gooseneck","square-spout","wall-spout","outdoor-tap","shower","rail"].includes(shape);
  const isSoftFurniture=["sofa","bed","dining-chair"].includes(shape);
  const isTimberTable=["dining-table","coffee-table"].includes(shape);
  const unshare=(m:THREE.MeshPhysicalMaterial)=>{const c=m.clone();c.userData={photorealUpgrade:"G12"};return c;};
  // G01 / G02 / G12: Physical materials by fixture archetype
  const body:THREE.MeshStandardMaterial = isCeramic
    ? vitreousChinaMaterial(spec.color)
    : isTapware
      ? pvdTapwareMaterial(spec.color)
      : isSoftFurniture
        ? unshare(upholsteryFabricMaterial(spec.color,0.92))
        : isTimberTable
          ? hardwoodFurnitureMaterial(spec.color)
          : new THREE.MeshStandardMaterial({
              color: spec.color, roughness: spec.metalness > 0.4 ? 0.22 : 0.48, metalness: spec.metalness,
              envMapIntensity: spec.metalness > .4 ? 1.25 : .8,
            });
  const detail = new THREE.MeshStandardMaterial({ color: 0x2d3337, roughness: 0.67 });
  const white = isCeramic ? vitreousChinaMaterial(0xf7f8f6) : new THREE.MeshStandardMaterial({ color: 0xf7f7f5, roughness: 0.24 });
  const lens = new THREE.MeshStandardMaterial({ color: 0xfff3db, emissive: 0xffedc9, emissiveIntensity: 0.85 });
  let worktop: THREE.Mesh | undefined;

  function mesh(geometry: THREE.BufferGeometry, x: number, y: number, z: number, material = body) {
    const part = new THREE.Mesh(geometry, material);
    part.position.set(x, y, z);
    part.receiveShadow = true;
    part.castShadow = true;
    group.add(part);
    return part;
  }
  function box(w: number, h: number, d: number, x: number, y: number, z: number, material = body) {
    return mesh(new THREE.BoxGeometry(w, h, d), x, y, z, material);
  }
  function softBox(w:number,h:number,d:number,x:number,y:number,z:number,material=body){
    return mesh(new RoundedBoxGeometry(w,h,d,2,Math.min(.035,w/4,h/4,d/4)),x,y,z,material);
  }
  function cylinder(radius: number, depth: number, x: number, y: number, z: number, material = body) {
    return mesh(new THREE.CylinderGeometry(radius, radius, depth, 16), x, y, z, material);
  }
  function disk(radius: number, depth: number, x: number, y: number, z: number, material = body) {
    const part = cylinder(radius, depth, x, y, z, material);
    part.rotation.x = Math.PI / 2;
    return part;
  }
  function oval(w: number, h: number, d: number, x: number, y: number, z: number, material = body) {
    const part = mesh(new THREE.SphereGeometry(1, 18, 12), x, y, z, material);
    part.scale.set(w / 2, h / 2, d / 2);
    return part;
  }
  // Batch only stationary, same-material pieces. Keep moving fronts and worktop
  // meshes independent for picking, animation and hosted fittings.
  function batchParts(parts:THREE.Mesh[],name:string,material:THREE.MeshStandardMaterial,owner:THREE.Group=group){
    if(parts.length<2||parts.some(part=>part.parent!==owner||part.material!==material))return null;
    const geometries=parts.map(part=>{part.updateMatrix();const g=part.geometry.index?part.geometry.toNonIndexed():part.geometry.clone();return g.applyMatrix4(part.matrix);});
    const merged=mergeGeometries(geometries,false);geometries.forEach(g=>g.dispose());
    if(!merged)return null;
    const detailNames=parts.map(part=>part.name);
    const first=parts[0],result=new THREE.Mesh(merged,material);
    result.castShadow=first.castShadow;result.receiveShadow=first.receiveShadow;
    for(const part of parts){owner.remove(part);part.geometry.dispose();}
    owner.add(result);result.name=name;result.userData.detailParts=detailNames;return result;
  }
  function pipe(points: [number, number, number][], radius: number, smooth = true) {
    if (smooth) {
      const curve = new THREE.CatmullRomCurve3(points.map(([x, y, z]) => new THREE.Vector3(x, y, z)));
      mesh(new THREE.TubeGeometry(curve, 16, radius, 10), 0, 0, 0);
      return;
    }
    for (let index = 1; index < points.length; index++) {
      const first = new THREE.Vector3(...points[index - 1]);
      const last = new THREE.Vector3(...points[index]);
      const middle = first.clone().lerp(last, 0.5);
      const segment = cylinder(radius, first.distanceTo(last), middle.x, middle.y, middle.z);
      segment.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), last.sub(first).normalize());
    }
  }

  // The control is a separate moving group; static fixture batching must not bake it.
  function tapControl(part:THREE.Mesh,pivot:THREE.Vector3,axis:"x"|"y"|"z",angle:number){
    const control=new THREE.Group();control.name="Operable tap control";
    control.position.copy(pivot);control.userData.tapMotion={axis,angle,open:false};
    group.add(control);group.updateMatrixWorld(true);control.attach(part);
    return control;
  }
  switch (shape) {
    case "shower-recess":
    case "shower-corner": {
      // G06 + G02: Optical Fresnel AS 1288 Grade-A shower safety glass & PVD chrome channels/hinges
      const glass=showerSafetyGlassMaterial();
      const metal=pvdTapwareMaterial("chrome");
      const panel=(a:number,b:number,z:number,rotate:boolean,door=false,leftHinge=false)=>{
        const length=b-a;if(length<.025)return;
        const x=(a+b)/2,firstPart=group.children.length;
        const add=(width:number,height:number,depth:number,along:number,y:number,offset:number,mat:THREE.MeshStandardMaterial)=>{
          const m=box(width,height,depth,rotate?z+offset:along,y,rotate?along:z+offset,mat);
          if(rotate)m.rotation.y=Math.PI/2;return m;
        };
        const pane=add(length-.014,h-.025,.008,x,h/2,0,glass);pane.name=door?"Shower hinged glass door (closed)":"Fixed shower glass";pane.castShadow=false;
        if(!door){add(.018,h,.022,a+.009,h/2,0,metal).name="Wall channel";add(length,.012,.023,x,.006,0,metal).name="Fixed glass bottom channel";}
        else {
          const hingeX=leftHinge?a+.026:b-.026;
          const pullX=leftHinge?b-.065:a+.065;
          for(const y of [h*.22,h*.78]){
            add(.045,.045,.027,hingeX,y,0,metal).name="Glass door hinge";
            for(const face of [-1,1]){
              add(.032,.032,.003,hingeX,y,face*.015,metal).name="Hinge cover plate";
              add(.006,.006,.002,hingeX,y,face*.017,detail).name="Hinge fastening recess";
            }
          }
          for(const face of [-1,1]){
            add(.018,.16,.018,pullX,h*.54,face*.035,metal).name="Glass door pull grip";
            for(const dy of [-.06,.06]){
              add(.018,.018,.034,pullX,h*.54+dy,face*.019,metal).name="Glass pull mounting post";
              add(.024,.024,.003,pullX,h*.54+dy,face*.006,detail).name="Glass isolation washer";
            }
          }
          const seal=new THREE.MeshStandardMaterial({color:0xbed0d0,roughness:.3,transparent:true,opacity:.55,depthWrite:false});
          add(length-.022,.012,.012,x,.016,0,seal).name="Flexible shower door sweep";
          const hinge=leftHinge?a:b,moving=new THREE.Group();
          moving.name="Operable shower glass door";moving.position.set(rotate?z:hinge,0,rotate?hinge:z);
          moving.userData.cabinetMotion={kind:"door",closed:moving.position.toArray(),travel:0,angle:-Math.PI/2,open:false};
          const pieces=group.children.slice(firstPart);group.add(moving);group.updateMatrixWorld(true);for(const part of pieces)moving.attach(part);
        }
      };
      if(shape==="shower-corner"){
        panel(-w/2,w/2,-d/2,false);
        const hinge=d/2-.09,door=Math.min(.744,d-.10),start=hinge-door;
        panel(-d/2,start,w/2,true);panel(start,hinge,w/2,true,true);panel(hinge,d/2,w/2,true);
      }else{
        const door=Math.min(.744,w*.58);
        const hinge=count===2?w/2-.328:-w/2+.782;
        const a=count===2?hinge-door:hinge,b=count===2?hinge:hinge+door;
        panel(-w/2,a,0,false);panel(a,b,0,false,true,count===3);panel(b,w/2,0,false);
      }
      break;
    }
    case "shower-screen": {
      const glass=showerSafetyGlassMaterial();
      const metal=pvdTapwareMaterial("chrome");
      const pane=box(w-.024,h-.018,.008,0,h/2,0,glass);pane.name="Shower safety-glass preview";pane.castShadow=false;
      box(.018,h,d,-w/2+.009,h/2,0,metal).name="Screen wall channel";
      box(w,.012,d,0,.006,0,metal).name="Screen bottom channel";
      for(const y of [h*.23,h*.78])box(.035,.045,d,w/2-.018,y,0,metal).name="Screen retaining clamp";
      break;
    }
    case "oven": {
      softBox(w,h,d*.94,0,h/2,-d*.03).name="Oven cabinet";
      box(w*.9,h*.095,.012,0,h*.87,d*.455,detail).name="Oven control fascia";
      const glass=new THREE.MeshStandardMaterial({color:0x20272a,metalness:.18,roughness:.12});
      box(w*.84,h*.56,.018,0,h*.47,d*.475,glass).name="Oven door glazing";
      box(w*.78,.021,.027,0,h*.765,d*.486).name="Oven handle";
      const ovenKnobs:THREE.Mesh[]=[];
      for(let i=0;i<4;i++){const knob=disk(Math.min(.017,w*.04,h*.027),.013,(i-1.5)*w*.18,h*.87,d*.47);knob.name="Oven control knob";ovenKnobs.push(knob);}
      batchParts(ovenKnobs,"Oven control knobs",body);
      box(w*.19,h*.026,.004,0,h*.92,d*.464,lens).name="Oven display";
      const ventParts:THREE.Mesh[]=[];
      for(let i=0;i<12;i++){
        const vent=softBox(w*.049,h*.012,.005,(i-5.5)*w*.061,h*.135,d*.482,detail);
        vent.name="Oven ventilation opening";ventParts.push(vent);
      }
      const vents=batchParts(ventParts,"Oven ventilation grille",detail);if(vents)vents.castShadow=false;
      const trim=new THREE.MeshStandardMaterial({color:0xa5adb0,metalness:.78,roughness:.32});
      const trimParts:THREE.Mesh[]=[];
      for(const sign of [-1,1]){
        trimParts.push(box(w*.84,.005,.004,0,h*.47+sign*h*.28,d*.486,trim));
        trimParts.push(box(.005,h*.56,.004,sign*w*.42,h*.47,d*.486,trim));
        trimParts.push(softBox(.023,.025,.018,sign*w*.34,h*.765,d*.477,trim));
      }
      batchParts(trimParts,"Oven glazing edge and handle mounts",trim);
      break;
    }
    case "washer": {
      softBox(w,h,d*.94,0,h/2,-d*.03).name="Appliance carcass";
      box(w*.94,h*.11,d*.02,0,h*.915,d*.45,detail).name="Appliance control fascia";
      box(w*.2,h*.03,d*.008,w*.26,h*.915,d*.464,lens).name="Appliance status display";
      disk(Math.min(w,h)*.045,d*.03,0,h*.915,d*.465).name="Programme dial";
      const r=Math.min(w*.34,h*.27),ring=mesh(new THREE.TorusGeometry(r,r*.09,10,48),0,h*.46,d*.455,detail);ring.scale.z=Math.min(1,d*.02/(r*.09));ring.name="Round door ring";
      const glass=new THREE.MeshStandardMaterial({color:0x20272a,metalness:.18,roughness:.12});
      disk(r*.93,d*.012,0,h*.46,d*.45,glass).name="Round door glass";
      box(w*.94,Math.min(.04,h*.05),d*.01,0,h*.045,d*.445,detail).name="Recessed appliance plinth";
      break;
    }
    case "fridge":
    case "dishwasher": {
      softBox(w,h,d*.92,0,h/2,-d*.04).name="Appliance carcass";
      const divisions=shape==="fridge"?[.32,.68]:[1];let bottom=.035;
      for(const fraction of divisions){const height=(h-.065)*fraction;softBox(w*.97,height-.008,d*.06,0,bottom+height/2,d*.46).name="Appliance door";box(w*.62,.019,.019,0,bottom+height-.04,d*.489,detail).name="Appliance handle";bottom+=height;}
      box(w*.85,Math.min(.035,h*.05),.012,0,.0175,d*.42,detail).name="Recessed appliance plinth";
      const fasciaY=h-Math.min(.055,h*.07);
      box(w*.84,Math.min(.028,h*.035),.008,0,fasciaY,d*.49,detail).name="Appliance control fascia";
      box(w*.17,Math.min(.012,h*.018),.005,-w*.23,fasciaY,d*.496,lens).name="Appliance status display";
      const buttons:THREE.Mesh[]=[];
      for(let i=0;i<4;i++){
        const button=softBox(w*.045,Math.min(.013,h*.018),.004,w*(.08+i*.075),fasciaY,d*.497,white);
        button.name="Appliance control button";buttons.push(button);
      }
      const buttonBatch=batchParts(buttons,"Appliance control buttons",white);if(buttonBatch){buttonBatch.castShadow=false;buttonBatch.userData.microDetailWidthM=.004;}
      const gasketParts:THREE.Mesh[]=[];let gasketBottom=.035;
      for(const fraction of divisions){
        const height=(h-.065)*fraction,cy=gasketBottom+height/2;
        for(const sign of [-1,1]){
          gasketParts.push(box(.004,height-.014,.004,sign*w*.478,cy,d*.435,detail));
          gasketParts.push(box(w*.95,.004,.004,0,cy+sign*(height-.014)/2,d*.435,detail));
        }
        gasketBottom+=height;
      }
      const gaskets=batchParts(gasketParts,"Appliance door perimeter seals",detail);if(gaskets)gaskets.castShadow=false;
      break;
    }
    case "cooktop": {
      softBox(w,h,d,0,h/2,0,detail).name="Induction glass surface";
      const ringMaterial=new THREE.MeshStandardMaterial({color:0x7b8183,roughness:.5});
      for(const x of [-.24,.24])for(const z of [-.23,.23]){const radius=Math.min(w,d)*.17;const ring=mesh(new THREE.TorusGeometry(radius,.0013,4,32),x*w,h+.001,z*d,ringMaterial);ring.rotation.x=-Math.PI/2;ring.name="Induction zone";ring.castShadow=false;}
      for(let i=0;i<4;i++){const x=(i-1.5)*w*.09;box(w*.055,.001,d*.012,x,h+.002,d*.43,ringMaterial).name="Cooktop touch control";}
      break;
    }
    case "wall-cabinet": {
      box(w,h,d*.88,0,0,d*.44).name="Overhead cupboard carcass";
      const doors=Math.max(1,count);
      for(let i=0;i<doors;i++){
        box(w/doors-.004,h-.006,d*.06,(i+.5)*w/doors-w/2,0,d*.91).name="Overhead cupboard door";
        const pull=doors===1?w*.38:(i===0?-1:1)*.03;
        box(.012,Math.min(.14,h*.2),d*.05,pull,-h/2+.1,d*.965,detail).name="Overhead cupboard handle";
      }
      break;
    }
    case "splashback": {
      const grout=new THREE.MeshStandardMaterial({color:0x96928a,roughness:.82});
      box(w,h,d*.45,0,0,d*.225,grout).name="Splashback backing";
      const columns=Math.max(1,Math.min(12,count)),rows=columns===1?1:3;
      const gap=columns===1?0:.002;
      for(let y=0;y<rows;y++)for(let x=0;x<columns;x++)box(w/columns-gap,h/rows-gap,d*.55,(x+.5)*w/columns-w/2,(y+.5)*h/rows-h/2,d*.725).name="Splashback face";
      break;
    }
    case "service-box":
      box(w, h, d, 0, h / 2, d / 2);
      for (let line = -1; line <= 1; line++) {
        box(w * 0.74, h * 0.05, d * 0.04,
          0, h / 2 + h * 0.18 * line, d, detail);
      }
      break;
    case "mixer":
      if (target === "wall") {
        disk(w / 2, 0.012, 0, 0, 0.008);
        disk(w * 0.22, d * 0.65, 0, 0, d * 0.42);
        const lever=softBox(w*.13,h*.45,.01,0,h*.12,d*.78);
        lever.name="Wall mixer control lever";
        tapControl(lever,new THREE.Vector3(0,0,d*.78),"z",Math.PI/5);
        break;
      }
      cylinder(w * 0.53, 0.008, 0, 0.004, 0);
      cylinder(w * 0.31, h, 0, h / 2, 0);
      pipe([[0, h * 0.8, 0], [0, h * 0.8, d * 0.85], [0, h * 0.7, d]], w * 0.16);
      const mixerLever=softBox(w*.2,.008,d*.4,0,h,d*.09);
      mixerLever.name="Radiused mixer lever";
      tapControl(mixerLever,new THREE.Vector3(0,h,0),"x",-Math.PI/7);
      cylinder(w*.315,.003,0,h*.88,0,detail).name="Cartridge seam";
      cylinder(w*.325,.005,0,.009,0).name="Escutcheon collar";
      cylinder(w*.12,.004,0,h*.7-.005,d,detail).name="Tap aerator";
      cylinder(w*.19,.004,0,h*.7-.001,d).name="Aerator retaining collar";
      break;
    case "gooseneck":
    case "square-spout":
      cylinder(w * 0.52, 0.009, 0, 0.0045, 0);
      cylinder(w * 0.36, h * 0.4, 0, h * 0.2, 0);
      pipe([[0, h * 0.28, 0], [0, h * 0.9, 0], [0, h, d * 0.47],
        [0, h * 0.86, d * 0.91], [0, h * 0.72, d]], w * 0.19, shape === "gooseneck");
      cylinder(w * (count > 1 ? 0.27 : 0.18), 0.025, 0, h * 0.72, d, count > 1 ? detail : body);
      const sideLever=softBox(w*.19,h*.16,.012,w*.47,h*.31,0);
      sideLever.name="Mixer control lever";
      tapControl(sideLever,new THREE.Vector3(w*.47,h*.24,0),"x",Math.PI/5);
      cylinder(w*.365,.003,0,h*.4,0,detail).name="Swivel joint seam";
      cylinder(w*.12,.004,0,h*.72-.014,d,detail).name="Tap aerator";
      cylinder(w*.19,.004,0,h*.72-.01,d).name="Aerator retaining collar";
      break;
    case "wall-spout":
    case "outdoor-tap":
      disk(w / 2, 0.01, 0, 0, 0.007);
      pipe([[0, 0, 0.01], [0, 0, d * 0.83], [0, -h * 0.3, d]], w * 0.17);
      const outletY=-h*.3;
      const collar=cylinder(w*.19,.006,0,outletY,d);collar.name="Spout outlet collar";
      cylinder(w*.12,.003,0,outletY-.004,d,detail).name="Recessed outlet screen";
      if (shape === "outdoor-tap") {
        cylinder(w * 0.13, h * 0.52, 0, h * 0.25, d * 0.35);
        const outdoorHandle=softBox(w*.8,.013,w*.17,0,h*.51,d*.35);
        outdoorHandle.name="Radiused tap handle";
        tapControl(outdoorHandle,new THREE.Vector3(0,h*.51,d*.35),"y",Math.PI/2);
        cylinder(w*.16,.006,0,h*.52,d*.35).name="Handle retaining cap";
        const thread:THREE.Mesh[]=[];
        for(let i=0;i<4;i++){
          const ring=mesh(new THREE.TorusGeometry(w*.17,.0012,5,16),0,outletY-.008-i*.003,d);
          ring.rotation.x=Math.PI/2;ring.name="Hose connector thread ring";thread.push(ring);
        }
        const threads=batchParts(thread,"Nominal hose connector threads",body);
        if(threads){threads.userData.microDetailWidthM=.0024;threads.castShadow=false;}
      }
      break;
    case "shower":
      disk(w * 0.24, 0.014, 0, 0, 0.009);
      if (count > 1) {
        cylinder(0.011, h, 0, 0, d * 0.37);
        disk(w * 0.36, 0.03, 0, h * 0.37, d * 0.83);
        pipe([[0, -h * 0.15, d * 0.42], [0, -h * 0.57, d * 0.37], [0, h * 0.33, d * 0.82]], 0.006);
      } else {
        pipe([[0, 0, 0.01], [0, h * 0.3, d * 0.6], [0, -h * 0.11, d]], 0.012);
        cylinder(w / 2, 0.026, 0, -h * 0.13, d);
      }
      // Nominal shower spray face: dark inset and small rubber nozzles.
      if(count<=1){
        const radius=w*.5, y=-h*.13-.014;
        cylinder(radius*.91,.003,0,y,d,detail).name="Recessed spray face";
        for(const ring of [0,.38,.72]){
          const n=ring===0?1:ring<.5?8:14;
          for(let i=0;i<n;i++){const a=i*2*Math.PI/n;const nozzle=cylinder(Math.min(.0025,radius*.045),.004,Math.cos(a)*radius*ring,y-.003,d+Math.sin(a)*radius*ring,white);nozzle.name="Rubber spray nozzle";nozzle.userData.microDetailWidthM=.004;}
        }
      }
      break;
    case "socket":
    case "switch":
    case "port":
    case "isolator":
      softBox(w, h, d, 0, 0, d / 2);
      const faceInset=Math.min(.002,w*.025,h*.025);
      softBox(w-2*faceInset,h-2*faceInset,.002,0,0,d+.0005,detail).name="Faceplate perimeter reveal";
      softBox(w-4*faceInset,h-4*faceInset,.003,0,0,d+.002,body).name="Clip-on faceplate";
      for (let index = 0; index < count; index++) {
        const horizontal = shape !== "switch" || w > h;
        const position = (index + 0.5) / count - 0.5;
        const x = horizontal ? position * w * 0.8 : 0;
        const y = horizontal ? 0 : position * h * 0.85;
        const componentWidth = w * (horizontal ? 0.72 / count : 0.6);
        const componentHeight = h * (horizontal ? 0.52 : 0.76 / count);
        if (shape === "socket") {
          box(componentWidth * 0.12, componentHeight * 0.34, 0.003, x - componentWidth * 0.22, y + h * 0.07, d+.004, detail).rotation.z=-Math.PI/6;
          box(componentWidth * 0.12, componentHeight * 0.34, 0.003, x + componentWidth * 0.22, y + h * 0.07, d+.004, detail).rotation.z=Math.PI/6;
          box(componentWidth * 0.11, componentHeight * 0.21, 0.003, x, y - h * 0.14, d+.004, detail);
        } else if (shape === "isolator") {
          disk(Math.min(componentWidth, componentHeight) * 0.4, 0.009, x, y, d+.004, detail);
        } else {
          const rocker=box(componentWidth,componentHeight,.005,x,y,d+.005,shape==="port"?detail:body);
          rocker.name=shape==="port"?"Data port insert":"Switch rocker";
          if(shape==="switch"){
            rocker.rotation.x=-.075;
            box(componentWidth*.58,.002,.002,x,y-componentHeight*.3,d+.008,detail).name="Switch rocker reveal";
          }else box(componentWidth*.55,componentHeight*.40,.003,x,y,d+.008,white).name="Data port shutter";
        }
      }
      break;
    case "alarm":
    case "downlight":
    case "fan":
      if(shape==="downlight"&&w<.2){
        // Recessed: the can sits up inside the ceiling, so only a thin trim ring shows below the plasterboard.
        const trim=mesh(new THREE.RingGeometry(w*.39,w*.5,40),0,0,.003,white);trim.name="Downlight bezel";trim.castShadow=false;
        const lip=mesh(new THREE.CylinderGeometry(w*.5,w*.5,.003,40,1,true),0,0,.0015,white);lip.rotation.x=Math.PI/2;lip.name="Downlight trim edge";lip.castShadow=false;
        const diffuser=mesh(new THREE.CircleGeometry(w*.39,32),0,0,.0035,lens);diffuser.name="Downlight luminous diffuser";diffuser.castShadow=false;
        const halo=new THREE.Mesh(sharedUnitQuad(),recessedDownlightHaloMaterial());
        halo.position.set(0,0,.004);halo.scale.set(w*2.6,w*2.6,1);
        halo.name="Downlight warm halo";halo.castShadow=false;halo.receiveShadow=false;group.add(halo);
        break;
      }
      disk(w / 2, d * 0.65, 0, 0, d * 0.35);
      disk(w * 0.39, d * 0.28, 0, 0, d * 0.76, shape === "downlight" ? lens : detail);
      if (shape === "alarm") {
        disk(w*.055,.005,w*.25,0,d*.95,lens).name="Alarm indicator";
        for(let i=0;i<6;i++){const angle=i*Math.PI/3;const vent=box(w*.13,w*.025,.003,Math.cos(angle)*w*.36,Math.sin(angle)*w*.36,d*.91,detail);vent.rotation.z=angle+Math.PI/2;vent.name="Alarm ventilation slot";}
      }
      if(shape==="downlight"){
        // Annular bezel must not cover the luminous lens with a solid opaque disk.
        const bezel=mesh(new THREE.RingGeometry(w*.365,w*.47,24),0,0,d*.935,white);
        bezel.name="Downlight bezel";bezel.castShadow=false;
        const diffuser=mesh(new THREE.CircleGeometry(w*.365,24),0,0,d*.94,lens);
        diffuser.name="Downlight luminous diffuser";diffuser.castShadow=false;
        // G14: Soft additive warm ceiling LED glow halo (zero extra shadow lights)
        const halo=new THREE.Mesh(sharedUnitQuad(),recessedDownlightHaloMaterial());
        halo.position.set(0,0,d*.96);halo.scale.set(w*2.6,w*2.6,1);
        halo.name="Downlight warm halo";halo.castShadow=false;halo.receiveShadow=false;
        group.add(halo);
      }
      if (shape === "fan") for (let index = -2; index <= 2; index++) {
        box(w * 0.62, w * 0.035, d * 0.18, 0, w * index * 0.105, d * 0.88);
      }
      break;
    case "ceiling-fan": {
      // Ceiling-mounted 4-blade architectural ceiling fan with downrod & central warm LED diffuser
      // Local +Z points downward from the ceiling surface (aligned to ceiling normal (0, -1, 0)).
      disk(0.075, 0.035, 0, 0, 0.018).name = "Ceiling fan canopy";
      disk(0.014, d * 0.62, 0, 0, d * 0.34, detail).name = "Ceiling fan downrod";
      disk(0.115, 0.068, 0, 0, d * 0.72).name = "Ceiling fan motor housing";
      const blades = Math.max(3, count || 4);
      const bladeLen = Math.max(0.32, w * 0.44);
      for (let i = 0; i < blades; i++) {
        const angle = (i * Math.PI * 2) / blades + Math.PI / 4;
        const r = 0.095 + bladeLen * 0.5;
        const blade = softBox(bladeLen, 0.115, 0.011, Math.cos(angle) * r, Math.sin(angle) * r, d * 0.73);
        blade.rotation.z = angle;
        blade.name = "Ceiling fan blade";
      }
      const lamp = mesh(new THREE.CircleGeometry(0.088, 24), 0, 0, d * 0.88, lens);
      lamp.name = "Ceiling fan LED diffuser";
      lamp.castShadow = false;
      break;
    }
    case "batten":
      box(w, h, d * 0.65, 0, 0, d * 0.32);
      box(w * 0.94, h * 0.77, d * 0.29, 0, 0, d * 0.79, lens);
      break;
    case "pendant":
      disk(w * 0.24, 0.02, 0, 0, 0.01);
      disk(0.005, h * 0.7, 0, 0, h * 0.36, detail);
      oval(w, w, w * (count > 1 ? 0.9 : 0.5), 0, 0, h * 0.8, count > 1 ? lens : body);
      break;
    case "sconce":
      disk(w * 0.34, 0.018, 0, 0, 0.01);
      cylinder(w / 2, h, 0, 0, d * 0.45);
      cylinder(w * 0.43, 0.005, 0, -h * 0.5, d * 0.45, lens);
      if (count > 1) cylinder(w * 0.43, 0.005, 0, h * 0.5, d * 0.45, lens);
      break;
    case "basin":
    case "bath": {
      const bowls = count === 3 ? 2 : 1;
      for (let index = 0; index < bowls; index++) {
        const x = ((index + 0.5) / bowls - 0.5) * w;
        const span = w / bowls;
        // Continuous outer shell, rolled rim and actual recessed bowl. No flat
        // dark ellipse pretending to be a cavity. Nominal catalogue envelope retained.
        const bowl=ceramicBowlGeometry(span,h,d);
        const shell=mesh(bowl,x,0,0,body);shell.name="Ceramic bowl shell";
        const drain=cylinder(Math.min(.028,span*.065),.003,x,h*.19+.002,0,detail);
        drain.name="Bowl drain";
        const wasteRadius=Math.min(.028,span*.065);
        const collar=mesh(new THREE.TorusGeometry(wasteRadius*.82,Math.min(.002,wasteRadius*.12),8,24),x,h*.19+.004,0,pvdTapwareMaterial("chrome"));
        collar.rotation.x=-Math.PI/2;collar.name="Waste flange";
        const plug=cylinder(Math.min(.017,span*.04),.004,x,h*.19+.004,0,pvdTapwareMaterial("chrome"));
        plug.name="Waste plug";
        const strainerParts:THREE.Mesh[]=[];
        for(let j=0;j<6;j++){
          const a=j*Math.PI/3,r=wasteRadius*.57;
          const slot=cylinder(Math.min(.0017,wasteRadius*.1),.001,x+r*Math.cos(a),h*.19+.006,r*Math.sin(a),detail);
          slot.name="Waste strainer recess";strainerParts.push(slot);
        }
        const strainer=batchParts(strainerParts,"Batched waste strainer recesses",detail);
        if(strainer){strainer.userData.microDetailWidthM=.0034;strainer.castShadow=false;}
      }
      break;
    }
    case "toilet":
      const pedestal=oval(w*.72,h*.38,d*.62,0,h*.19,d*.09);pedestal.name="Toilet pedestal";
      // G01: Combine glazed porcelain bowl + translucent water meniscus into 1 multi-group mesh (preserves 5-mesh budget!)
      const rawBowl=ceramicBowlGeometry(w,h*.38,d*.76);
      const rawWater=new THREE.CylinderGeometry(Math.min(.068,w*.19),Math.min(.068,w*.19),.002,16).translate(0,h*.38*.24,0);
      const nonIdxBowl=rawBowl.index?rawBowl.toNonIndexed():rawBowl;
      if(nonIdxBowl!==rawBowl)rawBowl.dispose();
      const nonIdxWater=rawWater.index?rawWater.toNonIndexed():rawWater;
      if(nonIdxWater!==rawWater)rawWater.dispose();
      if(nonIdxWater.getAttribute("uv"))nonIdxWater.deleteAttribute("uv");
      const mergedBowl=mergeGeometries([nonIdxBowl,nonIdxWater],true);
      nonIdxBowl.dispose();nonIdxWater.dispose();
      const bowl=new THREE.Mesh(mergedBowl??ceramicBowlGeometry(w,h*.38,d*.76),mergedBowl?[body,ceramicWaterMaterial()]:body);
      bowl.position.set(0,h*.25,d*.10);bowl.castShadow=true;bowl.receiveShadow=true;bowl.name="Recessed toilet bowl";
      bowl.userData.hasWaterMeniscus=true;group.add(bowl);
      const seat=mesh(new THREE.TorusGeometry(1,.10,8,40),0,h*.64,d*.10,white);seat.rotation.x=-Math.PI/2;seat.scale.set(w*.43,d*.33,h*.20);seat.name="Open toilet seat";
      const cistern=softBox(w*.89,h*.43,d*.31,0,h*.78,-d*.27);cistern.name="Toilet cistern";
      const hinges=[-1,1].map(sign=>{const m=box(w*.09,h*.024,d*.045,sign*w*.25,h*.63,-d*.14);m.name="Seat hinge cover";return m;});
      batchParts([cistern,pedestal,...hinges],"Toilet cistern",body);
      const flushRadius=Math.min(.023,w*.065);
      const flush=cylinder(flushRadius,.004,0,h,-d*.27,detail);flush.name="Flush button base";
      const chrome=pvdTapwareMaterial("chrome");
      cylinder(flushRadius*.94,.003,0,h+.003,-d*.27,chrome).name="Chrome dual flush button";
      const division=box(flushRadius*1.65,.001,.0012,0,h+.005,-d*.27,detail);division.name="Dual flush button division";
      const drain=cylinder(Math.min(.028,w*.065),.003,0,h*.25+h*.38*.19+.003,d*.10,detail);drain.name="Toilet water trap";
      batchParts([flush,drain,division],"Flush button",detail);
      break;
    case "rail":
      for (let index = 0; index < count; index++) {
        const y = ((index + 0.5) / count - 0.5) * h;
        disk(0.014, d, -w * 0.43, y, d * 0.51);
        disk(0.014, d, w * 0.43, y, d * 0.51);
        const rail = cylinder(0.011, w, 0, y, d);
        rail.rotation.z = Math.PI / 2;
      }
      break;
    case "sofa": {
      softBox(w*.94,h*.20,d*.90,0,h*.17,0).name="Upholstered sofa plinth";
      softBox(w*.94,h*.57,d*.18,0,h*.67,-d*.39).name="Upholstered back";
      const cushion=(sx:number,sy:number,sz:number,x:number,y:number,z:number)=>{
        const g=new RoundedBoxGeometry(sx,sy,sz,4,Math.min(sx,sy,sz)*.34);
        const m=mesh(g,x,y,z);m.name="Soft upholstered cushion";return m;
      };
      const pipingMaterial=body.clone();pipingMaterial.color.multiplyScalar(.76);pipingMaterial.roughness=.96;
      const piping:THREE.Mesh[]=[];
      function cushionPiping(sx:number,sz:number,x:number,y:number,z:number){
        const rx=sx/2-.004,rz=sz/2-.004,r=Math.min(rx,rz)*.23;
        if(r<=.002)return;
        const pts:THREE.Vector3[]=[];
        for(const [cx,cz,a] of [[rx-r,rz-r,0],[-rx+r,rz-r,Math.PI/2],[-rx+r,-rz+r,Math.PI],[rx-r,-rz+r,Math.PI*1.5]])
          for(let j=0;j<=5;j++){const t=a+j*Math.PI/10;pts.push(new THREE.Vector3(cx+r*Math.cos(t),0,cz+r*Math.sin(t)));}
        const seam=mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts,true),40,.0018,5,true),x,y,z,pipingMaterial);
        seam.name="Upholstery welt seam";seam.castShadow=false;piping.push(seam);
      }
      for(let i=0;i<3;i++){
        const x=(i-1)*w*.276;
        cushion(w*.27,h*.205,d*.675,x,h*.402,d*.045);
        cushionPiping(w*.27,d*.675,x,h*.402,d*.045);
        const back=cushion(w*.27,h*.40,d*.19,x,h*.69,-d*.29);back.rotation.x=-.12;
      }
      const sofaFeet:THREE.Mesh[]=[];
      for(const sign of [-1,1]){
        cushion(w*.105,h*.43,d*.91,sign*w*.447,h*.48,0);
        const pillow=cushion(w*.19,h*.37,d*.16,sign*w*.29,h*.65,-d*.12);pillow.rotation.z=sign*.19;pillow.rotation.x=-.24;
        for(const z of [-1,1]){const foot=softBox(.045,.11,.045,sign*w*.43,.055,z*d*.39,detail);foot.name="Sofa foot";sofaFeet.push(foot);}
      }
      batchParts(sofaFeet,"Sofa feet",detail);
      const weltBatch=batchParts(piping,"Batched upholstery welt seams",pipingMaterial);
      if(weltBatch){weltBatch.userData.microDetailWidthM=.0036;weltBatch.castShadow=false;}
      if(!piping.length)pipingMaterial.dispose();
      break;
    }
    case "bed": {
      const linen=unshare(upholsteryFabricMaterial(0xeee9df,.92));
      const throwMaterial=unshare(upholsteryFabricMaterial(spec.color,.94));
      for(const x of [-1,1])for(const z of [-1,1])softBox(.055,h*.065,.055,x*w*.41,h*.0325,z*d*.40,detail).name="Recessed bed leg";
      softBox(w,h*.26,d,0,h*.19,0,body).name="Upholstered bed base";
      mesh(new RoundedBoxGeometry(w*.98,h*.27,d*.98,4,.045),0,h*.45,0,white).name="Rounded mattress";
      const binding=new THREE.MeshStandardMaterial({color:0xbcb9b0,roughness:.95});
      const mattressSeams:THREE.Mesh[]=[];
      for(const y of [h*.36,h*.54]){
        const rx=w*.49-.003,rz=d*.49-.003,r=Math.min(.045,rx*.3,rz*.3);
        if(r<=0)continue;
        const pts:THREE.Vector3[]=[];
        for(const [cx,cz,a] of [[rx-r,rz-r,0],[-rx+r,rz-r,Math.PI/2],[-rx+r,-rz+r,Math.PI],[rx-r,-rz+r,Math.PI*1.5]])
          for(let j=0;j<=5;j++){const t=a+j*Math.PI/10;pts.push(new THREE.Vector3(cx+r*Math.cos(t),0,cz+r*Math.sin(t)));}
        const seam=mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts,true),48,.002,5,true),0,y,0,binding);
        seam.name="Mattress edge binding";mattressSeams.push(seam);
      }
      const mattressBatch=batchParts(mattressSeams,"Mattress binding seams",binding);
      if(mattressBatch){mattressBatch.userData.microDetailWidthM=.004;mattressBatch.castShadow=false;}
      if(!mattressSeams.length)binding.dispose();
      const quilt=new RoundedBoxGeometry(w*.98,h*.10,d*.71,4,.035),positions=quilt.getAttribute("position");
      for(let i=0;i<positions.count;i++){
        const x=positions.getX(i),z=positions.getZ(i),y=positions.getY(i);
        if(y>0)positions.setY(i,y+.012*Math.cos(x*13+z*3)*Math.cos(z*9));
      }
      quilt.computeVertexNormals();mesh(quilt,0,h*.62,d*.14,linen).name="Soft draped quilt";
      const drape=(length:number,across:boolean,sign:number)=>{
        const geo=new THREE.PlaneGeometry(length,h*.19,24,8);
        const pos=geo.getAttribute("position");
        for(let i=0;i<pos.count;i++){
          const u=pos.getX(i),v=pos.getY(i),t=(v+h*.095)/(h*.19);
          const wave=.009*Math.sin(u*19)+.005*Math.sin(u*37);
          const edge=(1-t)*wave;
          pos.setXYZ(i,across?u:sign*(w*.49+edge),h*.545+v,across?d*.493+edge:u+d*.14);
        }
        geo.computeVertexNormals();
        mesh(geo,0,0,0,linen).name="Draped quilt edge";
      };
      linen.side=THREE.DoubleSide;
      for(const sign of [-1,1])drape(d*.71,false,sign);
      drape(w*.98,true,1);
      softBox(w*.96,h*.05,d*.23,0,h*.69,d*.34,throwMaterial).name="Folded woven bed throw";
      for(const sign of [-1,1])softBox(w*.44,.085,d*.20,sign*w*.25,h*.64,-d*.20,linen).name="Layered accent cushion";
      applyFixtureFabric(group,[linen,throwMaterial]);
      mesh(new RoundedBoxGeometry(w,h*.8,.07,4,.028),0,h*.60,-d*.48).name="Upholstered headboard";
      const seams:THREE.Mesh[]=[];
      const stitch=new THREE.MeshStandardMaterial({color:0xd9d8d3,roughness:.91});
      for(const sign of [-1,1]){
        const pillow=mesh(new RoundedBoxGeometry(w*.42,.14,d*.22,4,.065),sign*w*.25,h*.67,-d*.30,white);pillow.rotation.z=sign*.045;pillow.name="Rounded linen pillow";
        const pts:THREE.Vector3[]=[];
        // A soft rounded rectangular seam around the pillow's midline.
        const rx=w*.195,rz=d*.099,r=Math.min(.065,rx*.4,rz*.4);
        for(const [cx,cz,angle] of [[rx-r,rz-r,0],[-rx+r,rz-r,Math.PI/2],[-rx+r,-rz+r,Math.PI],[rx-r,-rz+r,Math.PI*1.5]])for(let j=0;j<=4;j++){const t=angle+j*Math.PI/8;pts.push(new THREE.Vector3(cx+r*Math.cos(t),0,cz+r*Math.sin(t)));}
        const curve=new THREE.CatmullRomCurve3(pts,true,"centripetal");
        const seam=mesh(new THREE.TubeGeometry(curve,32,.0026,5,true),sign*w*.25,h*.67,-d*.30,stitch);seam.rotation.z=sign*.045;seam.name="Linen pillow piping";seams.push(seam);
      }
      const seamBatch=batchParts(seams,"Batched linen pillow seams",stitch);if(seamBatch)seamBatch.userData.microDetailWidthM=.0052;
      break;
    }
    case "dining-table": {
      softBox(w,.043,d,0,h-.0215,0).name="Rounded dining tabletop";
      for(const x of [-1,1])for(const z of [-1,1])softBox(.065,h-.05,.065,x*(w/2-.12),(h-.05)/2,z*(d/2-.10),detail).name="Dining table leg";
      break;
    }
    case "dining-chair": {
      softBox(w*.95,.075,d*.92,0,.465,0).name="Upholstered chair seat";
      softBox(w*.96,h*.43,.075,0,h*.78,-d*.41).name="Rounded upholstered chair back";
      for(const x of [-1,1])for(const z of [-1,1])box(.035,.43,.035,x*w*.39,.215,z*d*.36,detail).name="Chair leg";
      break;
    }
    case "coffee-table":
      cylinder(w*.5,.035,0,h-.0175,0);
      cylinder(w*.30,h-.035,0,(h-.035)/2,0,detail);
      break;
    case "vanity":
    case "cabinet":
    case "bench": {
      // G04: Recessed cabinet plinth with integrated warm 3000K shadowline LED strip (1 multi-group mesh — zero extra draw calls!)
      let plinth:THREE.Mesh;
      if(h<1.3){
        const pBody=new THREE.BoxGeometry(w*.91,h*.085,d*.80);
        const pLed=new THREE.BoxGeometry(w*.88,.006,.008).translate(0,h*.0435,d*.42);
        const mergedPlinth=mergeGeometries([pBody,pLed],true);
        pBody.dispose();pLed.dispose();
        plinth=new THREE.Mesh(mergedPlinth??new THREE.BoxGeometry(w*.91,h*.085,d*.80),mergedPlinth?[detail,underCabinetLedMaterial()]:detail);
        plinth.position.set(0,h*.0425,-d*.06);plinth.castShadow=true;plinth.receiveShadow=true;
        plinth.name="Recessed cabinet plinth";plinth.userData.hasPlinthLed=true;group.add(plinth);
      }else{
        plinth=box(w*.91,h*.085,d*.80,0,h*.0425,-d*.06,detail);plinth.name="Recessed cabinet plinth";
      }
      // Hollow joinery: an opened front reveals actual sides, back and shelves.
      const carcassStart=group.children.length;
      const board=Math.min(.018,w*.07,d*.08,h*.045),base=h*.085,top=h*.953,inner=top-base;
      for(const sign of [-1,1])box(board,inner,d*.91,sign*(w-board)/2,base+inner/2,-d*.035).name="Cabinet side panel";
      box(w-2*board,inner,board,0,base+inner/2,-d*.49+board/2).name="Cabinet back panel";
      for(const y of [base+board/2,top-board/2])box(w-2*board,board,d*.91,0,y,-d*.035).name="Cabinet carcass";
      const drawerUnit=shape==="cabinet"&&count===3&&h<1.3;
      if(!drawerUnit){
        box(w-2*board,board,d*.80,0,base+inner*.48,-d*.065).name="Interior shelf";
        if(count>1)for(let i=1;i<count;i++)box(board,inner-2*board,d*.84,(i/count-.5)*w,base+inner/2,-d*.07).name="Cabinet divider";
      }
      batchParts(group.children.slice(carcassStart).filter((node):node is THREE.Mesh=>node instanceof THREE.Mesh),"Cabinet carcass",body);
      // G03 + G04 + G02 + P04: Pooled 2-pack polyurethane cabinet fronts, engineered quartz stone benchtop & PVD handles (zero DataTexture churn)
      const topColor=cabinet?.topColor??(h<1.3?0xf1efe9:spec.color);
      const frontColor=cabinet?.frontColor??spec.color;
      const frontMaterial=twoPackCabinetFrontMaterial(frontColor);
      const hardware=pvdTapwareMaterial(cabinet?.handleColor??0x9b9fa2);
      const worktopMat=h<1.3?engineeredStoneBenchtopMaterial(topColor):twoPackCabinetFrontMaterial(topColor);
      worktop=softBox(w*1.018,h*.047,d*1.02,0,h*.9765,0,worktopMat);worktop.name="Bevelled benchtop";
      if(h<1.3){
        fabricUV(worktop.geometry,.85);
      }
      // Three-count cabinet is the catalogue drawer unit (not three skinny
      // doors); islands remain vertical panels. Reveals are actual gaps.
      const drawers=shape==="cabinet"&&count===3&&h<1.3;
      const lo=h*.09,hi=h*.94,span=hi-lo;
      const fixedHinges:THREE.Mesh[]=[],fixedReveals:THREE.Mesh[]=[];
      for(let i=0;i<count;i++){
        const panelWidth=drawers?w-.012:w/count-.009,panelHeight=drawers?span/count-.006:span-.008;
        const x=drawers?0:((i+.5)/count-.5)*w,y=drawers?lo+(i+.5)*span/count:(lo+hi)/2;
        const panelStart=group.children.length;
        const pullPosts:THREE.Mesh[]=[],movingHinges:THREE.Mesh[]=[];
        const front=softBox(panelWidth,panelHeight,.018,x,y,d*.5,frontMaterial);front.name=drawers?"Radiused drawer front":"Radiused cabinet front";
        fabricUV(front.geometry,.55);
        if(cabinet?.front==="shaker"){const rail=Math.min(.06,panelWidth/5,panelHeight/5);for(const sign of [-1,1]){box(rail,panelHeight,.012,x+sign*(panelWidth-rail)/2,y,d*.5+.012,frontMaterial);box(panelWidth-2*rail,rail,.012,x,y+sign*(panelHeight-rail)/2,d*.5+.012,frontMaterial);}}
        if(cabinet?.front==="fluted"){const n=Math.min(32,Math.max(3,Math.floor(panelWidth/.025)));for(let j=0;j<n;j++)softBox(panelWidth/n*.55,panelHeight,.012,x+((j+.5)/n-.5)*panelWidth,y,d*.5+.012,frontMaterial);}
        const pull=Math.min(.16,panelWidth*.48),handleY=drawers?y+panelHeight*.25:hi-.10;
        if(cabinet?.handle==="knob"){oval(.032,.032,.036,x,handleY,d*.5+.03,hardware);}
        else if(cabinet?.handle!=="none"){
        const handle=softBox(pull,.012,.016,x,handleY,d*.5+.029,hardware);handle.name="Cabinet pull";
        for(const sign of [-1,1]){const post=box(.012,.012,.025,x+sign*pull*.36,handleY,d*.5+.015,hardware);post.name="Pull mounting post";pullPosts.push(post);}
        }
        const moving=new THREE.Group();moving.name=drawers?"Operable drawer":"Operable cabinet door";
        moving.position.set(drawers?x:x-panelWidth/2,y,d*.5);moving.userData.cabinetMotion={kind:drawers?"drawer":"door",closed:moving.position.toArray(),travel:Math.min(d*.7,.55),open:false};
        group.add(moving);group.updateMatrixWorld(true);for(const piece of group.children.slice(panelStart).filter(piece=>piece!==moving))moving.attach(piece);
        if(drawers){
          const trayWidth=panelWidth*.92,trayDepth=d*.65,sideHeight=panelHeight*.65,thickness=Math.min(.012,trayWidth*.12,sideHeight*.15);
          function trayPiece(sx:number,sy:number,sz:number,x:number,y:number,z:number,name:string){const piece=new THREE.Mesh(new THREE.BoxGeometry(sx,sy,sz),body);piece.name=name;piece.position.set(x,y,z);piece.castShadow=true;piece.receiveShadow=true;moving.add(piece);}
          trayPiece(trayWidth,thickness,trayDepth,0,-panelHeight*.4,-trayDepth/2,"Drawer bottom");
          for(const sign of [-1,1])trayPiece(thickness,sideHeight,trayDepth,sign*(trayWidth-thickness)/2,-panelHeight*.4+sideHeight/2,-trayDepth/2,"Drawer side");
          trayPiece(trayWidth-2*thickness,sideHeight,thickness,0,-panelHeight*.4+sideHeight/2,-trayDepth+thickness/2,"Drawer back");
          // Separate telescopic slide members: fixed outer track and moving inner rail.
          const railLength=trayDepth*.88, railY=-panelHeight*.22;
          for(const sign of [-1,1]){
            const railX=sign*(trayWidth/2+.003);
            const innerRail=new THREE.Mesh(new THREE.BoxGeometry(.008,.024,railLength),hardware);
            innerRail.name="Moving drawer slide rail";innerRail.position.set(railX,railY,-trayDepth/2);moving.add(innerRail);
            const outerRail=box(.008,.034,railLength,x+railX+sign*.008,y+railY,d*.5-trayDepth/2,hardware);
            outerRail.name="Fixed drawer slide channel";
          }
        }else if(panelWidth>=.22&&panelHeight>=.28&&d>=.12){
          // Concealed nominal European cup hinges. Cup and arm follow door;
          // the mounting plate remains on the fixed carcass.
          const hingeX=Math.min(.025,panelWidth*.12),hingeOffset=Math.min(.09,panelHeight*.25);
          for(const sign of [-1,1]){
            const hy=sign*(panelHeight/2-hingeOffset);
            const cup=new THREE.Mesh(new THREE.CylinderGeometry(.0175,.0175,.004,16),hardware);
            cup.rotation.x=Math.PI/2;cup.position.set(hingeX,hy,-.011);cup.name="Concealed hinge cup flange";moving.add(cup);movingHinges.push(cup);
            const arm=new THREE.Mesh(new RoundedBoxGeometry(.026,.018,.026,2,.003),hardware);
            arm.position.set(hingeX*.55,hy,-.025);arm.name="Concealed hinge arm";moving.add(arm);movingHinges.push(arm);
            const mount=box(.018,.045,.032,x-panelWidth/2+.009,y+hy,d*.5-.042,hardware);
            mount.name="Fixed hinge mounting plate";fixedHinges.push(mount);
          }
        }
        // Preserve each independent front and pull. Small nominal fasteners
        // share their moving owner, so batching cannot change articulation.
        if(!drawers){
          batchParts(pullPosts,"Pull mounting posts",hardware,moving);
          batchParts(movingHinges,"Concealed moving hinges",hardware,moving);
        }
        const reveal=box(panelWidth*.88,.004,.003,x,drawers?y-panelHeight/2-.003:hi-.002,d*.485,detail);
        reveal.name="Joinery reveal";fixedReveals.push(reveal);
      }
      if(!drawers){
        batchParts(fixedHinges,"Fixed hinge mounting plates",hardware);
        batchParts(fixedReveals,"Joinery reveals",detail);
      }
      if (h >= 1.3) worktop = undefined;
      break;
    }
  }
  if(shape==="sofa"||shape==="bed"||shape==="dining-chair")applyFixtureFabric(group,shape==="bed"?[body,white]:[body]);
  const used = new Set<THREE.Material>();group.traverse(part=>{if(part instanceof THREE.Mesh)for(const material of Array.isArray(part.material)?part.material:[part.material])used.add(material);});
  for (const material of [body, detail, white, lens]) if (!used.has(material)) safeDisposeMaterial(material);
  return { group, worktop };
}

/** Bounded, closed ring shell, suitable for a bath or basin without a costly CSG pass. */
export function ceramicBowlGeometry(w:number,h:number,d:number){
 const rings:[[number,number],[number,number],[number,number],[number,number],[number,number],[number,number],[number,number],[number,number]]=[[.001,0],[.72,0],[.94,.18],[1,.93],[.98,1],[.88,.97],[.65,.24],[.001,.19]];
 const segments=40,positions:number[]=[],indices:number[]=[];
 for(const [radius,y] of rings)for(let i=0;i<segments;i++){const t=i*2*Math.PI/segments;positions.push(Math.cos(t)*w*.5*radius,y*h,Math.sin(t)*d*.5*radius);}
 for(let j=0;j<rings.length-1;j++)for(let i=0;i<segments;i++){const n=(i+1)%segments,a=j*segments+i,b=j*segments+n,c=(j+1)*segments+i,e=(j+1)*segments+n;indices.push(a,c,b,b,c,e);}
 // Close tiny centre holes at the bottom and inside the bowl.
 const bottom=positions.length/3;positions.push(0,0,0);const inner=positions.length/3;positions.push(0,h*.19,0);
 for(let i=0;i<segments;i++){const n=(i+1)%segments;indices.push(bottom,i,n,inner,(rings.length-1)*segments+n,(rings.length-1)*segments+i);}
 const g=new THREE.BufferGeometry();g.setAttribute("position",new THREE.Float32BufferAttribute(positions,3));g.setIndex(indices);g.computeVertexNormals();return g;
}

/** Toggle a selected front without moving the carcass or benchtop. */
export function toggleCabinetFront(object:THREE.Object3D):boolean{
 for(let node:THREE.Object3D|null=object;node;node=node.parent){const tap=node.userData.tapMotion;
  if(tap){tap.open=!tap.open;node.rotation[tap.axis as "x"|"y"|"z"]=tap.open?tap.angle:0;node.updateMatrixWorld(true);return true;}
  const m=node.userData.cabinetMotion;if(!m)continue;m.open=!m.open;node.position.fromArray(m.closed);if(m.kind==="drawer")node.position.z+=m.open?m.travel:0;else node.rotation.y=m.open?(m.angle??-Math.PI*.55):0;node.updateMatrixWorld(true);return true;}return false;
}
