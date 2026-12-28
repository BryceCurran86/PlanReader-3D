/** The X and Y lines of the plan drawn on the ground, numbered in metres, and a marker for the position being typed or edited. */
import * as THREE from "three";
import type {PlanPoint} from "./buildPlacement.ts";
export type PlanMarker={x?:number;y?:number;label?:string};
const X=0xd8453b,Y=0x2f7de0,MARK=0xf0a020;
export function axisTicks(from:number,to:number):number[]{
 const span=to-from,step=[1,2,5,10,20,50].find(s=>span/s<=16)??100,out:number[]=[];
 for(let v=Math.ceil(from/step)*step;v<=to+1e-9;v+=step)out.push(Math.round(v));return out;
}
function tag(text:string,color:number,size=.55){
 const canvas=document.createElement("canvas");canvas.width=256;canvas.height=96;const c=canvas.getContext("2d");
 if(c){c.fillStyle="rgba(16,28,38,.88)";c.beginPath();c.roundRect(4,4,248,88,18);c.fill();c.strokeStyle="#"+color.toString(16).padStart(6,"0");c.lineWidth=7;c.stroke();c.fillStyle="#fff";c.font="bold 50px sans-serif";c.textAlign="center";c.textBaseline="middle";c.fillText(text,128,50,236);}
 const map=new THREE.CanvasTexture(canvas);map.colorSpace=THREE.SRGBColorSpace;
 const sprite=new THREE.Sprite(new THREE.SpriteMaterial({map,depthTest:false,depthWrite:false}));sprite.material.sizeAttenuation=false;sprite.scale.set(size*.107,size*.04,1);sprite.renderOrder=40;return sprite;
}
const metres=(n:number)=>(Math.round(n*1000)/1000).toString()+" m";
export function createAxisMarkers(scene:THREE.Scene){
 const issues=new THREE.Group();issues.name="Clash markers";scene.add(issues);let issueKey="";
 const axes=new THREE.Group(),marks=new THREE.Group();axes.name="Plan axes";marks.name="Plan position marker";scene.add(axes,marks);
 const clear=(g:THREE.Group)=>{for(const o of [...g.children]){g.remove(o);if(o instanceof THREE.Sprite){o.material.map?.dispose();o.material.dispose();}else if(o instanceof THREE.Mesh||o instanceof THREE.LineSegments){o.geometry.dispose();(o.material as THREE.Material).dispose();}}};
 const lines=(g:THREE.Group,points:number[],color:number)=>{const m=new THREE.LineSegments(new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(points,3)),new THREE.LineBasicMaterial({color,depthTest:false,transparent:true}));m.renderOrder=38;g.add(m);};
 const arrow=(g:THREE.Group,at:PlanPoint,along:"x"|"y",color:number)=>{const m=new THREE.Mesh(new THREE.ConeGeometry(.14,.42,12),new THREE.MeshBasicMaterial({color,depthTest:false}));m.position.set(at[0],.03,at[1]);if(along==="x")m.rotation.z=-Math.PI/2;else m.rotation.x=Math.PI/2;m.renderOrder=39;g.add(m);};
 const put=(g:THREE.Group,text:string,color:number,x:number,z:number,size?:number)=>{const s=tag(text,color,size);s.position.set(x,.25,z);g.add(s);};
 let axisKey="",markKey="";
 return {
  update(box:{minX:number;maxX:number;minZ:number;maxZ:number}|null,visible:boolean){
   axes.visible=visible;if(!visible)return;
   const b=box??{minX:0,maxX:10,minZ:0,maxZ:10},x0=Math.min(0,Math.floor(b.minX))-1,x1=Math.max(0,Math.ceil(b.maxX))+2,z0=Math.min(0,Math.floor(b.minZ))-1,z1=Math.max(0,Math.ceil(b.maxZ))+2;
   const key=[x0,x1,z0,z1].join();if(key===axisKey)return;axisKey=key;clear(axes);
   // the numbers sit on the edges of the building, clear of the walls, and count from the plan's own zero
   const rowZ=z0,colX=x0,px:number[]=[x0,.02,rowZ,x1,.02,rowZ],py:number[]=[colX,.02,z0,colX,.02,z1];
   for(const v of axisTicks(x0+1,x1-1)){px.push(v,.02,rowZ-.15,v,.02,rowZ+.15);put(axes,String(v),X,v,rowZ-.55,.42);}
   for(const v of axisTicks(z0+1,z1-1)){py.push(colX-.15,.02,v,colX+.15,.02,v);put(axes,String(v),Y,colX-.75,v,.42);}
   lines(axes,px,X);lines(axes,py,Y);arrow(axes,[x1,rowZ],"x",X);arrow(axes,[colX,z1],"y",Y);
   put(axes,"X  →",X,x1+.9,rowZ);put(axes,"Y  ↓",Y,colX,z1+.7);
  },
  mark(m:PlanMarker|null,box:{minX:number;maxX:number;minZ:number;maxZ:number}|null){
   const key=JSON.stringify([m,box]);if(key===markKey)return;markKey=key;clear(marks);if(!m||m.x===undefined&&m.y===undefined)return;
   const b=box??{minX:0,maxX:10,minZ:0,maxZ:10},x0=Math.min(0,Math.floor(b.minX))-1,z0=Math.min(0,Math.floor(b.minZ))-1,x1=Math.max(b.maxX+2,m.x??0),z1=Math.max(b.maxZ+2,m.y??0);
   const p:number[]=[];
   if(m.x!==undefined){p.push(m.x,.04,z0,m.x,.04,m.y??z1);put(marks,"X "+metres(m.x),X,m.x,z0-1.15,.6);}
   if(m.y!==undefined){p.push(x0,.04,m.y,m.x??x1,.04,m.y);put(marks,"Y "+metres(m.y),Y,x0-1.5,m.y,.6);}
   lines(marks,p,MARK);
   if(m.x!==undefined&&m.y!==undefined){const dot=new THREE.Mesh(new THREE.SphereGeometry(.12,16,12),new THREE.MeshBasicMaterial({color:MARK,depthTest:false}));dot.position.set(m.x,.06,m.y);dot.renderOrder=41;marks.add(dot);if(m.label)put(marks,m.label,MARK,m.x,m.y-.6,.5);}
  },
  /** A red dot for something to fix and an amber one for something to check. */
  issues(list:readonly {at:readonly [number,number,number];level:string}[],visible:boolean){
   issues.visible=visible;const key=JSON.stringify(list.map(i=>[i.at,i.level]));if(key===issueKey)return;issueKey=key;clear(issues);
   for(const i of list){const m=new THREE.Mesh(new THREE.SphereGeometry(.07,16,12),new THREE.MeshBasicMaterial({color:i.level==="clash"?0xe23b2e:0xf0a020,depthTest:false,transparent:true,opacity:.85}));m.position.set(...i.at as [number,number,number]);m.renderOrder=42;issues.add(m);}
  },
  dispose(){clear(issues);scene.remove(issues);clear(axes);clear(marks);scene.remove(axes,marks);},
 };
}
