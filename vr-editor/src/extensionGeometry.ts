import * as THREE from "three";
import {createArchitecturalGlass} from "./architecturalGlazing.ts";
import type {ArchitecturalGlazing} from "./architecturalGlazing.ts";
import {createWindowTreatment} from "./windowTreatmentGeometry.ts";
import type { DesignAssembly, OpeningStyle } from "./itemCatalogue.ts";

export type OpeningMotion={kind:"slide-x"|"slide-y"|"hinge-y"|"hinge-x";travel:number;closed:number[];open:boolean};
export function markOpeningPanel(group:THREE.Group,start:number,pivot:THREE.Vector3,kind:OpeningMotion["kind"],travel:number){
 const moving=new THREE.Group();moving.position.copy(pivot);moving.userData.openingMotion={kind,travel,closed:pivot.toArray(),open:false} satisfies OpeningMotion;
 const parts=group.children.slice(start);group.add(moving);group.updateMatrixWorld(true);for(const part of parts)moving.attach(part);return moving;
}
export function toggleOpeningPanel(object:THREE.Object3D){
 for(let p:THREE.Object3D|null=object;p;p=p.parent){if(p.userData.windowDriveTarget instanceof THREE.Group)return toggleOpeningPanel(p.userData.windowDriveTarget);const m=p.userData.openingMotion as OpeningMotion|undefined;if(!m)continue;const open=!m.open;const linked=(p.userData.linkedOpeningPanels as THREE.Group[]|undefined)??[p];for(const node of linked){const motion=node.userData.openingMotion as OpeningMotion;motion.open=open;node.position.fromArray(motion.closed);node.rotation.set(0,0,0);const v=open?motion.travel:0;if(motion.kind==="slide-x")node.position.x+=v;else if(motion.kind==="slide-y")node.position.y+=v;else if(motion.kind==="hinge-x")node.rotation.x=v;else node.rotation.y=v;const crank=node.userData.windowCrank as THREE.Group|undefined;if(crank){crank.rotation.z=open?Math.PI*.75:0;crank.updateMatrixWorld(true);}node.updateMatrixWorld(true);}return true;}return false;
}
export function createOpeningStyle(spec: OpeningStyle, width: number, height: number, finishColor?: number,glassFinish:ArchitecturalGlazing="clear") {
  const group = new THREE.Group();
  const material = new THREE.MeshStandardMaterial({ color: finishColor ?? spec.color, roughness: 0.38, metalness: .32 });
  const glass = createArchitecturalGlass(glassFinish);
  const bar = Math.min(0.044, width * 0.075, height * 0.075);
  function box(w: number, h: number, d: number, x: number, y: number, z: number, surface = material) {
    const part = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), surface);
    part.position.set(x, y, z);
    part.receiveShadow=true;part.castShadow=!surface.transparent;
    group.add(part);
    return part;
  }
  if (spec.type === "covering") {
    glass.dispose();
    material.dispose();
    return createWindowTreatment(finishColor===undefined?spec:{...spec,color:finishColor},width,height);
  }
  box(width, bar, 0.062, 0, bar / 2, 0);
  box(width, bar, 0.062, 0, height - bar / 2, 0);
  box(bar, height, 0.062, -(width - bar) / 2, height / 2, 0);
  box(bar, height, 0.062, (width - bar) / 2, height / 2, 0);
  const inner = width - bar * 2, clearHeight=height-bar*2;
  const gasket=new THREE.MeshStandardMaterial({color:0x343837,roughness:.84});
  const seal=Math.min(.006,bar*.2);
  for(const x of [-inner/2,inner/2])box(seal,clearHeight,.019,x,height/2,.032,gasket).name="Glazing seal";
  for(const y of [bar,height-bar])box(inner,seal,.019,0,y,.032,gasket).name="Glazing seal";
  if(spec.style==="louvre"){
    const count=Math.max(3,Math.min(24,Math.ceil(clearHeight/.15))),pitch=clearHeight/count;
    const slats:THREE.Group[]=[];
    for(let i=0;i<count;i++){const y=bar+(i+.5)*pitch,first=group.children.length;box(inner,pitch*.97,.012,0,y,0,glass);slats.push(markOpeningPanel(group,first,new THREE.Vector3(0,y,0),"hinge-x",Math.PI/3));}
    for(const slat of slats)slat.userData.linkedOpeningPanels=slats;
    return group;
  }
  if(spec.style==="double-hung"){
    const h=clearHeight/2;
    for(let i=0;i<2;i++){const y=bar+(i+.5)*h,z=i*.025,first=group.children.length;box(inner,h-.004,.012,0,y,z,glass);box(inner,bar,.036,0,y+(i===0?h/2-bar/2:-h/2+bar/2),z);markOpeningPanel(group,first,new THREE.Vector3(0,y,z),"slide-y",(i===0?1:-1)*(h-bar));}
    return group;
  }
  const panels = spec.style === "wide-stacker" || spec.style === "bifold" ? 4 :
    spec.style === "stacker" ? 3 :
    ["slider", "lift-slide", "casement", "bypass"].includes(spec.style) ? 2 : 1;
  const panelWidth=inner/panels,opaque=["cavity","barn","bypass"].includes(spec.style);
  if(opaque)glass.dispose();
  const movers:THREE.Group[]=[];
  for(let index=0;index<panels;index++){
    const first=group.children.length,x=-inner/2+(index+.5)*panelWidth;
    const sliding=["slider","lift-slide","stacker","wide-stacker","bypass"].includes(spec.style);
    const track=sliding?index*.028:0;
    box(panelWidth-.003,clearHeight,opaque?.044:.012,x,height/2,track,opaque?material:glass);
    if(!opaque){const rail=Math.min(bar*.65,panelWidth*.12);for(const sign of [-1,1]){box(rail,clearHeight,.028,x+sign*(panelWidth-rail)/2,height/2,track).name="Sash stile";box(panelWidth-2*rail,rail,.028,x,height/2+sign*(clearHeight-rail)/2,track).name="Sash rail";}}
    else if(index)box(bar,clearHeight,.046,x-panelWidth/2,height/2,track);
    if(spec.type==="door")box(bar*.38,height*.11,.046,x+panelWidth*.35,height*.45,track+.03);
    if(sliding&&index<panels-1)movers.push(markOpeningPanel(group,first,new THREE.Vector3(x,0,track),"slide-x",(panels-1-index)*panelWidth));
    else if(spec.style==="barn"||spec.style==="cavity")markOpeningPanel(group,first,new THREE.Vector3(x,0,track),"slide-x",panelWidth+.01);
    else if(spec.style==="casement")markOpeningPanel(group,first,new THREE.Vector3(x+(index===0?-1:1)*panelWidth/2,0,track),"hinge-y",(index===0?-1:1)*Math.PI*.48);
    else if(spec.style==="bifold")movers.push(markOpeningPanel(group,first,new THREE.Vector3(x-panelWidth/2,0,track),"hinge-y",(index%2===0?-1:1)*Math.PI*.48));
    else if(spec.style==="awning"){
      const sash=markOpeningPanel(group,first,new THREE.Vector3(x,height-bar,track),"hinge-x",Math.PI/5);
      const hw=new THREE.MeshStandardMaterial({color:0x9fa7aa,metalness:.75,roughness:.34});
      const scale=Math.min(1,width/.45,height/.35);
      const y=bar/2,z=.052;
      const housing=box(.095*scale,.028*scale,.035*scale,x,y,z,hw);
      housing.name="Awning winder housing";housing.userData.windowDriveTarget=sash;
      const crank=new THREE.Group();crank.name="Operable window winder";crank.position.set(x,y,z+.025*scale);
      crank.userData.windowDriveTarget=sash;
      const arm=new THREE.Mesh(new THREE.BoxGeometry(.055*scale,.012*scale,.012*scale),hw);arm.position.x=.023*scale;crank.add(arm);
      const knob=new THREE.Mesh(new THREE.CylinderGeometry(.012*scale,.012*scale,.024*scale,12),hw);knob.rotation.x=Math.PI/2;knob.position.set(.05*scale,0,.013*scale);crank.add(knob);
      group.add(crank);sash.userData.windowCrank=crank;
    }
  }
  if(spec.style==="stacker"||spec.style==="wide-stacker")for(const mover of movers)mover.userData.linkedOpeningPanels=movers;
  if(spec.style==="bifold"&&movers.length===4){
    for(let i=0;i<4;i+=2){const a=movers[i],b=movers[i+1];a.updateMatrixWorld(true);a.attach(b);b.userData.openingMotion.closed=b.position.toArray();b.userData.openingMotion.travel=Math.PI*.96;a.userData.linkedOpeningPanels=[a,b];b.userData.linkedOpeningPanels=[a,b];}
  }
  if (spec.style === "barn") box(width, bar / 2, 0.06, 0, height + 0.05, 0.045);
  return group;
}

export function createDesignAssembly(spec: DesignAssembly) {
  const group = new THREE.Group();
  const { widthM: w, heightM: h, depthM: d, shape } = spec;
  const primary = new THREE.MeshStandardMaterial({ color: spec.color, roughness: 0.72 });
  function coloured(color: number, opacity = 1) {
    return new THREE.MeshStandardMaterial({ color, roughness: 0.69, transparent: opacity < 1,
      opacity, depthWrite: opacity === 1, side: THREE.DoubleSide });
  }
  function mount(geometry: THREE.BufferGeometry, x: number, y: number, z: number, material = primary) {
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.set(x, y, z);
    mesh.receiveShadow = true;
    group.add(mesh);
    return mesh;
  }
  function box(width: number, height: number, depth: number, x: number, y: number, z: number, material = primary) {
    return mount(new THREE.BoxGeometry(width, height, depth), x, y, z, material);
  }
  const steps = Math.max(3, Math.round(h / 0.19));
  if (shape === "spiral-stair") {
    mount(new THREE.CylinderGeometry(0.058, 0.058, h, 12), 0, h / 2, 0);
    for (let index = 0; index < steps; index++) {
      const angle = index / steps * Math.PI * 2 * 0.86;
      box(w * 0.46, 0.045, w * 0.22, Math.cos(angle) * w * 0.25,
        (index + 1) * h / steps, Math.sin(angle) * w * 0.25).rotation.y = -angle;
    }
  } else if (shape.endsWith("-stair")) {
    const half = Math.ceil(steps / 2);
    for (let index = 0; index < steps; index++) {
      const y = (index + 1) * h / steps;
      if (shape === "straight-stair") {
        box(w, 0.055, d / steps * 1.03, 0, y, -d / 2 + (index + 0.5) * d / steps);
      } else if (index < half) {
        box(w, 0.055, d / half * 1.03, -w / 2, y, -d / 2 + (index + 0.5) * d / half);
      } else if (shape === "u-stair") {
        box(w, 0.055, d / (steps - half) * 1.03, w / 2 + 0.04, y,
          d / 2 - (index - half + 0.5) * d / (steps - half));
      } else {
        box(d / (steps - half), 0.055, w, (index - half + 0.5) * d / (steps - half), y, d / 2 + w / 2);
      }
    }
    if (shape !== "straight-stair") box(w * (shape === "u-stair" ? 2.04 : 1), 0.055, w,
      shape === "u-stair" ? 0 : -w / 2, half * h / steps, d / 2 + w / 2);
  } else if (shape.endsWith("-rail")) {
    for (const x of [-w / 2, 0, w / 2]) box(0.046, h, d, x, h / 2, 0);
    if (shape === "glass-rail") box(w, h * 0.83, 0.014, 0, h * 0.50, 0, coloured(0xa6cad4, 0.38));
    else {
      box(w, 0.046, d * 0.75, 0, h - 0.02, 0);
      if (shape === "wire-rail") for (let i = 1; i < 8; i++) box(w, 0.009, 0.009, 0, i * h / 8, 0);
      if (shape === "picket-rail") {
        const count = Math.ceil(w / 0.12);
        for (let i = 1; i < count; i++) box(0.022, h * 0.90, d * 0.32, -w / 2 + i * w / count, h / 2, 0);
      }
    }
  } else if (shape === "skillion" || shape === "gable" || shape === "insulated") {
    for (const x of [-w * 0.45, w * 0.45]) for (const z of [-d * 0.44, d * 0.44]) {
      const postHeight = shape === "gable" ? h - 0.23 : h - z * 0.11;
      box(0.095, postHeight, 0.095, x, postHeight / 2, z);
    }
    if (shape === "gable") {
      box(w * 0.52, 0.075, d, -w * 0.25, h, 0).rotation.z = 0.18;
      box(w * 0.52, 0.075, d, w * 0.25, h, 0).rotation.z = -0.18;
    } else box(w, shape === "insulated" ? 0.13 : 0.052, d, 0, h, 0).rotation.x = 0.11;
  } else if (shape.endsWith("-pool")) {
    const trim = coloured(0xd8d5c8);
    if (shape === "rounded-pool") {
      mount(new THREE.CylinderGeometry(1, 1, h, 36), 0, h / 2, 0, trim).scale.set(w / 2, 1, d / 2);
      mount(new THREE.CircleGeometry(1, 36).rotateX(-Math.PI / 2), 0, h + 0.002, 0).scale.set(w * 0.46, 1, d * 0.46);
    } else {
      box(w, h, d, 0, h / 2, 0, trim);
      box(w - 0.24, 0.016, d - 0.24, 0, h + 0.01, 0);
    }
  } else if (shape === "garden") {
    box(w, h, d, 0, h / 2, 0);
    box(w - 0.14, 0.025, d - 0.14, 0, h + 0.002, 0, coloured(0x6f6046));
  } else if (shape === "tree" || shape === "hedge") {
    if (shape === "tree") {
      mount(new THREE.CylinderGeometry(0.08, 0.12, h * 0.73, 12), 0, h * 0.365, 0, coloured(0x7e644c));
      mount(new THREE.IcosahedronGeometry(1, 2), 0, h * 0.73, 0).scale.set(w / 2, h * 0.34, d / 2);
    } else for (let index = 0; index < 6; index++)
      mount(new THREE.IcosahedronGeometry(1, 1), -w / 2 + (index + 0.5) * w / 6, h * 0.46, 0)
        .scale.set(w * 0.12, h * 0.54, d / 2);
  } else if (shape === "stepping") {
    for (let index = 0; index < 6; index++) box(w, h, d / 8, (index % 2 ? -1 : 1) * w * 0.07,
      h / 2, -d / 2 + (index + 0.5) * d / 6).rotation.y = (index % 2 ? 1 : -1) * 0.05;
  } else box(w, h, d, 0, h / 2, 0);
  return group;
}
