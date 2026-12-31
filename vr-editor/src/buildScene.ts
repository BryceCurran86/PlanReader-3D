import {openingsApart,solidStrips} from "./openingOverlap.ts";
import {whiteCeilingPaint} from "./ceilingPaint.ts";
import {glazedSliderSash,isGlazedSlider} from "./openingFinishVisual.ts";
import {hardwareMaterial} from "./hardwareMaterial.ts";
import type {CeilingEdge} from "./ceilingFeatures.ts";
import {grabRayMotion} from "./grabRayMotion.ts";
import {outlineArea} from "./localOutline.ts";
import * as THREE from "three";
import {roomFloorContains} from "./roomFloorRegions.ts";
import {ceilingFeatureVertices,validCeilingFeatures,featureLedSegments,ceilingProfileOffset,rakeCeilingEdge} from "./ceilingFeatures.ts";
import {
  activeStart, aimOpening, buildGuide, MAX_DRAFT_WALLS, nearWall,
  openingFits, wallHeightAt, planLength, projectOnWall, snappedPoint, snapDraftWallPoint, validWallLength,
  draftShape, validCeiling, validEditedWall, joinedWallEdit, rotateDraftWallTo,
} from "./buildPlacement.ts";
import type { BuildAction, BuildHit, BuildSizes, BuildState, CeilingDraft, PlanPoint, PlacedWall, SquareMove, WallSnapOptions, WallVisual } from "./buildPlacement.ts";
import {flushDelta,furthest,moveWalls,squareDelta,stretchCarries,stretchWall,wallRun,wallsToMove} from "./squareWallEdit.ts";
const GHOST_WALLS=24;
import type { WallAdditionOpening } from "./wallAdditionProtocol.ts";
import {localDoorMotion,stackerPanels} from "./localDoorMotion.ts";
import { exactDraftOpening } from "./vrDraftGeometry.ts";

import type { MenuLayout } from "./catalogueMenu";
import {wallAssembly,profileDetails} from "./wallProfiles.ts";
import {chooseWallAim} from "./wallMagnet.ts";
import type {WallTextureLibrary} from "./wallTextures.ts";
import {menuButtonAt} from "./toolWheelInput.ts";
import {nominalFrameLayout,NOMINAL_TIMBER} from "./constructionDetailLayout.ts";
import type {FrameMember} from "./constructionDetailLayout.ts";
import {makeLiningVisual} from "./constructionLiningVisual.ts";
import {nominalWallConnections,nominalCeilingFraming,nominalCutCeilingFraming,nominalFeatureCeilingFraming} from "./constructionFrameVisual.ts";
import {fineTrimMesh} from "./fineConstructionTrim.ts";
import type {WallCornerJoins} from "./wallCornerJoin.ts";
import {MENU_ATLAS_SIZE,menuAtlasScale} from "./menuAtlas.ts";
import {openingFrameVisual,nominalDoorSlab,windowDetailVisual,openingTrimVisual} from "./openingFinishVisual.ts";
import {createArchitecturalGlass} from "./architecturalGlazing.ts";
import {openingAccessoryVisual} from "./openingAccessoryVisual.ts";
import {RoundedBoxGeometry} from "three/addons/geometries/RoundedBoxGeometry.js";
import {mergeGeometries} from "three/addons/utils/BufferGeometryUtils.js";
import {physicalUV} from "./materialDetail.ts";
import type {MaterialDetailLibrary} from "./materialDetail.ts";
import type {AuWindClass} from "./auFramingVisual.ts";
import {cavityInsulationMaterial,structuralTimberMaterial} from "./photorealMaterials.ts";
import {freezeStaticMesh,getPooledMaterial,sharedUnitBox} from "./renderPerformancePool.ts";

function atOffset(wall: WallVisual, offset: number, height: number): THREE.Vector3 {
  const t = offset / planLength(wall.start, wall.end);
  return new THREE.Vector3(
    THREE.MathUtils.lerp(wall.start[0], wall.end[0], t), height,
    THREE.MathUtils.lerp(wall.start[1], wall.end[1], t),
  );
}

function openingOutline(wall: WallVisual, opening: WallAdditionOpening) {
  const a = opening.offsetM, b = a + opening.widthM;
  const bottom = opening.sillHeightM, top = bottom + opening.heightM;
  return [atOffset(wall, a, bottom), atOffset(wall, a, top),
    atOffset(wall, b, top), atOffset(wall, b, bottom)];
}

/** A raked wall's members, each cut off under the sloping top plates; one with nothing left under them goes. */
function rakedFrameMembers(members:FrameMember[],wall:WallVisual):FrameMember[]{
  const plates=NOMINAL_TIMBER.memberWidth*NOMINAL_TIMBER.topPlates;
  return members.flatMap(m=>{
    if(m.role==="top-plate"||m.role==="bottom-plate")return [m];
    const top=Math.min(wallHeightAt(wall,m.x0),wallHeightAt(wall,m.x1))-plates;
    if(m.role==="nogging")return m.y1<=top?[m]:[];
    return top-m.y0>.02?[{...m,y1:m.y1>=top||isFullHeight(m)?top:m.y1}]:[];
  });
}
const isFullHeight=(m:FrameMember)=>m.role==="stud"||m.role==="king"||m.role==="end-backing";

/** Two windows one over the other share their side studs: the same stick is not cut twice. */
function onceEach(members:FrameMember[]):FrameMember[]{
  const inside=(a:FrameMember,b:FrameMember)=>a.role===b.role&&a.x0>=b.x0-1e-6&&a.x1<=b.x1+1e-6&&a.y0>=b.y0-1e-6&&a.y1<=b.y1+1e-6;
  return members.filter((m,i)=>!members.some((o,j)=>j!==i&&inside(m,o)&&(!inside(o,m)||j<i)));
}
/** The timbers of one framed wall, measured along it and up from the floor. Empty for masonry. */
export function wallTimbers(wall:WallVisual):FrameMember[]{
  const length=planLength(wall.start,wall.end);
  if(!Number.isFinite(length)||length<.05||length>200||!(wall.heightM>=.1)||wall.heightM>20||profileDetails(wall.assembly).core==="masonry")return [];
  const holes=openingsApart((wall.openings??[]).filter(o=>openingFits(wall,o))).map(o=>({x0:o.offsetM,x1:o.offsetM+o.widthM,y0:o.sillHeightM,y1:o.sillHeightM+o.heightM}));
  const end=wall.endHeightM??wall.heightM;
  try{const members=onceEach(nominalFrameLayout(length,Math.max(wall.heightM,end),holes));return Math.abs(end-wall.heightM)>1e-4?rakedFrameMembers(members,wall):members;}catch{return [];}
}
/** Exact draft-wall timber members from openings (plates/studs/jambs/lintels/noggings).
 * Visual layout only — not engineered sizing, wind design or priced takeoff. */
export function illustrativeTimberFrame(wall: WallVisual) {
  const group = new THREE.Group();
  group.userData.illustrativeFraming = true;
  group.visible = false;
  const length = planLength(wall.start, wall.end);
  if (!Number.isFinite(length) || length < .05 || length > 200 || !Number.isFinite(wall.heightM) || wall.heightM < .1 || wall.heightM > 20) return group;
  // The same openings the wall itself is cut for: two that clash must not cost the wall its whole frame.
  const assembly=wallAssembly(wall.assembly),profile=profileDetails(assembly);
  if(profile.core==="masonry")return group;
  const depth = Math.min(profile.frameMm,assembly.thicknessMm)/1000;
  const angle = -Math.atan2(wall.end[1]-wall.start[1],wall.end[0]-wall.start[0]);
  const endHeight=wall.endHeightM??wall.heightM,raked=Math.abs(endHeight-wall.heightM)>1e-4;
  const members=wallTimbers(wall);if(!members.length)return group;
  // G07 + P01/P02/P06: Pooled procedural MGP10 pine / LVL / galvanized steel stick framing
  const isSteel=profile.core==="steel";
  const byRole=new Map<string,typeof members>();
  for(const m of members){const list=byRole.get(m.role)??[];list.push(m);byRole.set(m.role,list);}
  const transform=new THREE.Object3D();
  for(const [role,chunk] of byRole){
    if(!chunk.length)continue;
    const mesh=new THREE.InstancedMesh(sharedUnitBox(),structuralTimberMaterial(role,isSteel),chunk.length);
    chunk.forEach((m,i)=>{
      transform.position.copy(atOffset(wall,(m.x0+m.x1)/2,(m.y0+m.y1)/2));
      transform.rotation.y=angle;
      transform.scale.set(Math.max(1e-4,m.x1-m.x0),Math.max(1e-4,m.y1-m.y0),depth);
      transform.updateMatrix();
      mesh.setMatrixAt(i,transform.matrix);
    });
    if(raked&&role==="top-plate"){
      // The plates lie along the slope of the wall's top.
      const slope=Math.atan2(endHeight-wall.heightM,length);
      transform.rotation.order="YXZ";
      chunk.forEach((_,i)=>{
        const t=NOMINAL_TIMBER.memberWidth;
        transform.position.copy(atOffset(wall,length/2,(wall.heightM+endHeight)/2-(i+.5)*t/Math.cos(slope)));
        transform.rotation.set(0,angle,slope);
        transform.scale.set(length/Math.cos(slope),t,depth);
        transform.updateMatrix();
        mesh.setMatrixAt(i,transform.matrix);
      });
      transform.rotation.set(0,angle,0);
    }
    mesh.userData.nominalFrameRoles=chunk.map(m=>m.role);
    mesh.userData.frameRole=role;
    mesh.instanceMatrix.needsUpdate=true;
    mesh.computeBoundingBox();mesh.computeBoundingSphere();
    mesh.userData.illustrativeFraming=true;
    mesh.castShadow=true;mesh.receiveShadow=true;
    freezeStaticMesh(mesh);
    group.add(mesh);
  }
  return group;
}

export function displayWallDraft(wall: WallVisual,textures?:WallTextureLibrary,joins:WallCornerJoins={},details?:MaterialDetailLibrary,windClass:AuWindClass="N2") {
  const group = new THREE.Group();
  const faces: number[] = [],colors:number[]=[],mountFaces:number[]=[],exteriorFaces:number[]=[],exteriorUV:number[]=[],leftFinish:number[]=[],rightFinish:number[]=[];
  const texture=textures?.get(wallAssembly(wall.assembly).profile);
  const assembly=wallAssembly(wall.assembly),profile=profileDetails(assembly);
  const length=planLength(wall.start,wall.end);
  if(!Number.isFinite(length)||length<.001)return group;
  const normal=new THREE.Vector3(-(wall.end[1]-wall.start[1])/length,0,(wall.end[0]-wall.start[0])/length);
  const half=assembly.thicknessMm/2000;
  const exterior=new THREE.Color(profile.outerColor),interior=new THREE.Color(0xeeeae1);
  const left=assembly.exteriorSide==="left"?exterior:interior,rightColor=assembly.exteriorSide==="right"?exterior:interior;
  function panel(points: THREE.Vector3[], vertices: number[]) {
    for (const index of [0, 1, 2, 0, 2, 3]) vertices.push(...points[index].toArray());
  }
  function surface(from: number, to: number, bottom: number, top: number, followsTop=false) {
    const leftTop=followsTop?wallHeightAt(wall,from):top,rightTop=followsTop?wallHeightAt(wall,to):top;
    if (to <= from || Math.max(leftTop,rightTop) <= bottom) return;
    const p=[atOffset(wall,from,bottom),atOffset(wall,from,Math.max(bottom,leftTop)),atOffset(wall,to,Math.max(bottom,rightTop)),atOffset(wall,to,bottom)];
    panel(p,mountFaces);
    const startJoin=Math.abs(from)<1e-7?joins.start:undefined,endJoin=Math.abs(to-length)<1e-7?joins.end:undefined;
    const facePoint=(v:THREE.Vector3,i:number,side:"left"|"right")=>{
      const join=i<2?startJoin:endJoin,point=join?.[side];
      return point?new THREE.Vector3(point[0],v.y,point[1]):v.clone().addScaledVector(normal,side==="left"?half:-half);
    };
    const a=p.map((v,i)=>facePoint(v,i,"left")),b=p.map((v,i)=>facePoint(v,i,"right"));
    function face(points:THREE.Vector3[],color:THREE.Color){
      panel(points,faces);
      const maxH=Math.max(wall.heightM,wall.endHeightM??wall.heightM,0.5);
      for(const idx of [0,1,2,0,2,3]){
        const y=points[idx].y;
        const floorAo=Math.min(1,Math.max(0,y/0.24));
        const ceilAo=Math.min(1,Math.max(0,(maxH-y)/0.18));
        const ao=0.89+0.11*(0.35+0.65*floorAo)*(0.45+0.55*ceilAo);
        colors.push(color.r*ao,color.g*ao,color.b*ao);
      }
    }
    face([...a].reverse(),left);face(b,rightColor);
    panel([...a].reverse(),leftFinish);panel(b,rightFinish);
    if(texture&&profile.role==="external"){
      const side=assembly.exteriorSide==="left"?1:-1;
      // Keep cladding exactly on the shared miter plane; depth bias handles overlay ordering.
      const points=side===1?a:b;
      const ordered=side===1?[...points].reverse():points;
      panel(ordered,exteriorFaces);
      for(const index of [0,1,2,0,2,3]){
        const v=ordered[index],along=(v.x-wall.start[0])*(wall.end[0]-wall.start[0])/length+(v.z-wall.start[1])*(wall.end[1]-wall.start[1])/length;
        exteriorUV.push(along/texture.repeat[0],v.y/texture.repeat[1]);
      }
    }
    for(let i=0;i<4;i++){
      // The adjacent wall owns the matching miter plane: omit buried end
      // faces instead of overlapping them. Unjoined ends retain a full cap.
      if((i===0&&startJoin)||(i===2&&endJoin))continue;
      const j=(i+1)%4;face([a[j],a[i],b[i],b[j]],interior);
    }

  }
  function addMesh(vertices: number[], color: number, opacity: number, wallFace = false, doorId?: string) {
    if (!vertices.length) return;
    const geometry = new THREE.BufferGeometry().setAttribute("position",
      new THREE.Float32BufferAttribute(vertices, 3));
    if(wallFace)geometry.setAttribute("color",new THREE.Float32BufferAttribute(colors,3));
    geometry.computeVertexNormals();
    const plaster=wallFace&&details?details.get("plaster"):null;
    if(plaster){const repeat=plaster.normalMap?1:.4;physicalUV(geometry,repeat,repeat,[(wall.end[0]-wall.start[0])/length,(wall.end[1]-wall.start[1])/length]);}
    const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({
      color:wallFace?0xffffff:color,vertexColors:wallFace, side: THREE.DoubleSide, transparent: opacity < 1, opacity, depthWrite: opacity === 1, roughness: 0.82,
    }));
    if(plaster){const material=mesh.material as THREE.MeshStandardMaterial;material.bumpMap=plaster.normalMap?null:plaster.bumpMap;material.normalMap=plaster.normalMap??null;material.normalScale.set(.18,.18);material.roughnessMap=plaster.roughnessMap??null;material.bumpScale=.0012;material.roughness=.86;mesh.receiveShadow=true;mesh.castShadow=true;}
    mesh.userData.catalogueWallFace = wallFace;
    if (doorId) mesh.userData.catalogueDoorLeaf = doorId;
    group.add(mesh);
  }
  const openings = openingsApart((wall.openings ?? []).filter(opening => openingFits(wall, opening)));
  for(const s of solidStrips(openings,length))surface(s.from,s.to,s.bottom,s.top??wall.heightM,s.top===null);
  for (const opening of openings) {
    const frame=openingFrameVisual(wall,opening);if(frame)group.add(frame);
    const trims=openingTrimVisual(wall,opening);if(trims.length)group.add(...trims);
    const points = openingOutline(wall, opening);
    const openingGuide=new THREE.Line(new THREE.BufferGeometry().setFromPoints(points),new THREE.LineBasicMaterial({ color: 0xf5d9ad }));openingGuide.userData.draftGuide=true;group.add(openingGuide);
    if(opening.openingKind==="window"){
      // Inset glass to the actual frame opening; keep a single economical
      // reflective pane rather than costly screen-space transmission in VR.
      const t=Math.min(.045,opening.widthM/8,opening.heightM/8)+.008;
      const a=opening.offsetM+t,b=opening.offsetM+opening.widthM-t,lo=opening.sillHeightM+t,hi=opening.sillHeightM+opening.heightM-t;
      const glazing=[atOffset(wall,a,lo),atOffset(wall,a,hi),atOffset(wall,b,hi),atOffset(wall,b,lo)];
      const glass:number[]=[];panel(glazing,glass);addMesh(glass,0xb5d0d9,.42);
      const pane=group.children[group.children.length-1];pane.userData.catalogueWindow=true;pane.userData.openingComponent={openingId:opening.openingId,part:"glass"};
      if(pane instanceof THREE.Mesh&&pane.material instanceof THREE.MeshStandardMaterial){pane.material.dispose();pane.material=createArchitecturalGlass(opening.glassFinish??"clear");pane.castShadow=false;}
      for(const detail of openingAccessoryVisual(wall,opening))group.add(detail);
    }
    if (opening.openingKind === "door") {
      const panels=stackerPanels(wall,opening);
      if(panels.length){

        const angle=-Math.atan2(wall.end[1]-wall.start[1],wall.end[0]-wall.start[0]);
        for(const p of panels){
          const slab=nominalDoorSlab(wall,{...opening,offsetM:p.offsetM,widthM:p.widthM});if(!slab)continue;
          slab.position.addScaledVector(normal,p.track);slab.updateMatrix();slab.geometry.applyMatrix4(slab.matrix);slab.position.set(0,0,0);slab.quaternion.identity();slab.scale.set(1,1,1);
          slab.userData.catalogueDoorLeaf=opening.openingId;slab.userData.localDoorMotion={...localDoorMotion(wall,opening,0),translation:p.translation};slab.castShadow=!slab.userData.glazedSlider;slab.receiveShadow=true;
          const sash=glazedSliderSash(wall,{...opening,offsetM:p.offsetM,widthM:p.widthM},p.track);if(sash)slab.add(sash);
          if(Math.hypot(...p.translation)>.001){
            const material=hardwareMaterial(opening.doorHardware);
            for(const side of [-1,1]){
              const position=atOffset(wall,p.offsetM+Math.min(.075,p.widthM*.16),opening.sillHeightM+Math.min(1.02,opening.heightM*.6)).addScaledVector(normal,p.track+side*.023);
              const pull=new THREE.Mesh(new RoundedBoxGeometry(.032,.13,.008,2,.003),material);
              pull.name="Stacker recessed pull";pull.position.copy(position);pull.rotation.y=angle;
              pull.userData.openingComponent={openingId:opening.openingId,part:"hardware"};slab.add(pull);
            }
          }
          group.add(slab);
        }
        for(const detail of openingAccessoryVisual(wall,opening))group.add(detail);
        continue;
      }
      const leaf: number[] = [];
      panel(points, leaf);
      addMesh(leaf, 0xe4e1d8, 1, false, opening.openingId);
      const door=group.children[group.children.length-1];
      const slab=nominalDoorSlab(wall,opening);
      if(slab&&door instanceof THREE.Mesh){
        slab.updateMatrix();door.geometry.dispose();door.geometry=slab.geometry.applyMatrix4(slab.matrix);
        if(isGlazedSlider(wall,opening)){
          (Array.isArray(door.material)?door.material:[door.material]).forEach(m=>m.dispose());door.material=slab.material;door.userData.glazedSlider=true;
          const sash=glazedSliderSash(wall,opening);if(sash)door.add(sash);
        }else { (Array.isArray(door.material)?door.material:[door.material]).forEach(m=>m.dispose());door.material=slab.material; }
        door.userData.nominalDoorSlab=true;
        if(door.material instanceof THREE.MeshStandardMaterial){if(!door.userData.glazedSlider)door.material.roughness=.52;door.castShadow=!door.userData.glazedSlider;door.receiveShadow=true;}
      }
      for(const detail of openingAccessoryVisual(wall,opening))group.add(detail);
      door.userData.localDoorMotion=localDoorMotion(wall,opening,wallAssembly(wall.assembly).thicknessMm/2000);
      door.userData.doorHinge=door.userData.localDoorMotion?.kind==="swing"?new THREE.Vector3(...door.userData.localDoorMotion.pivot):atOffset(wall,opening.offsetM,opening.sillHeightM);
      // Render a moving latch and leaf-side hinge plates independently of
      // the fixed jamb accessories. These are nominal visual details only.
      let movingHardware:THREE.BufferGeometry|null=null;
      if((opening.doorMechanism??"swing")==="swing"&&opening.widthM>=.4&&opening.heightM>=1.2&&door instanceof THREE.Mesh){
        const width=opening.doorLeafWidthM??(opening.widthM-.014);
        const end=opening.doorHingeEnd==="end",sign=end?-1:1;
        const hinge=(opening.widthM-width)/2+(end?width:0);
        const latch=(opening.widthM-width)/2+(end?0:width);
        const angle=-Math.atan2(wall.end[1]-wall.start[1],wall.end[0]-wall.start[0]);
        const face=opening.doorSwingSide==="left"?1:-1;
        const parts:THREE.BufferGeometry[]=[];
        function detail(g:THREE.BufferGeometry,x:number,y:number,z:number){
          const pos=atOffset(wall,opening.offsetM+x,opening.sillHeightM+y).addScaledVector(normal,z);
          g.rotateY(angle);g.translate(pos.x,pos.y,pos.z);if(g.index){const flat=g.toNonIndexed();g.dispose();parts.push(flat);}else parts.push(g);
        }
        for(const y of [.18,opening.heightM*.5,opening.heightM-.18]){
          detail(new RoundedBoxGeometry(.025,.071,.0025,1,.001),hinge+sign*.014,y,face*.020);
          for(const dy of [-.023,.023])detail(new THREE.SphereGeometry(.003,8,5).scale(1,1,.25),hinge+sign*.016,y+dy,face*.022);
        }
        const y=Math.min(1.02,opening.heightM*.6);
        detail(new RoundedBoxGeometry(.0025,.052,.024,1,.001),latch+sign*.001,y,0);
        detail(new RoundedBoxGeometry(.009,.011,.013,1,.002),latch+sign*.005,y,0);
        movingHardware=mergeGeometries(parts,false);parts.forEach(g=>g.dispose());
      }
      if(opening.doorMechanism!=="garage"&&opening.widthM>=.4&&opening.heightM>=1.2){

        const material=getPooledMaterial(`opening-hw:${opening.doorHardware??"chrome"}`,()=>hardwareMaterial(opening.doorHardware));
        const angle=-Math.atan2(wall.end[1]-wall.start[1],wall.end[0]-wall.start[0]);
        const sliding=["cavity","sliding","two-panel","stacker","wide-stacker","barn"].includes(opening.doorMechanism??"");
        const isExtEntry=profile.role==="external"&&!sliding;
        const extSign=assembly.exteriorSide==="left"?1:-1;
        const hingeAtEnd=opening.doorHingeEnd==="end";
        const handleDir=hingeAtEnd?1:-1;
        const latchY=Math.min(1.02,opening.heightM*.6);
        const nonIdx=(g:THREE.BufferGeometry)=>{if(!g.index)return g;const f=g.toNonIndexed();g.dispose();return f;};
        for(const side of [-1,1]){
          const position=atOffset(wall,opening.offsetM+(hingeAtEnd?.10:opening.widthM-.10),opening.sillHeightM+latchY).addScaledVector(normal,side*.023);
          // 1. Rose escutcheon + lock/privacy snib + entry deadbolt + entry kickplate (batched into 1 plate mesh per side)
          const plateParts:THREE.BufferGeometry[]=[];
          const detailParts:string[]=[];
          if(sliding){
            plateParts.push(nonIdx(new RoundedBoxGeometry(.036,.132,.008,2,.004)));
            detailParts.push("Flush pull bezel");
          }else{
            plateParts.push(nonIdx(new THREE.CylinderGeometry(.027,.027,.009,18).rotateX(Math.PI/2)));
            plateParts.push(nonIdx(new THREE.CylinderGeometry(.016,.016,.009,16).rotateX(Math.PI/2).translate(0,-.068,0)));
            plateParts.push(nonIdx(new RoundedBoxGeometry(isExtEntry?.010:.022,.008,.014,1,.002).translate(0,-.068,side*.009)));
            detailParts.push("Rose escutcheon",isExtEntry?"Lock cylinder":"Privacy turn-snib");
            if(isExtEntry){
              plateParts.push(nonIdx(new THREE.CylinderGeometry(.024,.024,.010,16).rotateX(Math.PI/2).translate(0,.105,0)));
              plateParts.push(nonIdx(new RoundedBoxGeometry(.014,.024,.014,1,.003).translate(0,.105,side*.009)));
              detailParts.push("Upper deadbolt");
              if(side===extSign){
                const kpWidth=Math.max(.3,(opening.doorLeafWidthM??(opening.widthM-.014))-.08);
                const kpDx=opening.widthM/2-(hingeAtEnd?.10:opening.widthM-.10);
                plateParts.push(nonIdx(new THREE.BoxGeometry(kpWidth,.18,.003).translate(kpDx,.115-latchY,0)));
                detailParts.push("Entry door kickplate");
              }
            }
          }
          const combinedPlate=mergeGeometries(plateParts,false);plateParts.forEach(g=>g.dispose());
          const plate=new THREE.Mesh<THREE.BufferGeometry,THREE.MeshStandardMaterial>(combinedPlate??new RoundedBoxGeometry(.045,.095,.018,2,.005),material);
          plate.name="Door hardware backplate";
          plate.userData.openingComponent={openingId:opening.openingId,part:"hardware"};
          plate.userData.detailParts=detailParts;
          plate.position.copy(position);plate.rotation.y=angle;plate.castShadow=false;plate.receiveShadow=true;door.add(plate);

          // 2. Ergonomic lever with spindle neck (or sliding finger grip) — preserves 4 child meshes per door leaf
          let leverGeo:THREE.BufferGeometry;
          if(sliding){
            leverGeo=new RoundedBoxGeometry(.028,.105,.006,2,.003);
          }else{
            const neck=nonIdx(new THREE.CylinderGeometry(.009,.009,.036,12).rotateX(Math.PI/2));
            const grip=nonIdx(new RoundedBoxGeometry(.115,.019,.016,2,.005).translate(handleDir*.046,0,side*.016));
            leverGeo=mergeGeometries([neck,grip],false)??new RoundedBoxGeometry(.105,.024,.035,2,.003);
            neck.dispose();grip.dispose();
          }
          const lever=new THREE.Mesh(leverGeo,material);
          lever.name=sliding?"Sliding door recessed pull":"Radiused door lever";
          lever.userData.openingComponent={openingId:opening.openingId,part:"hardware"};
          lever.position.copy(position).addScaledVector(normal,side*.020);lever.rotation.y=angle;
          lever.castShadow=false;lever.receiveShadow=true;door.add(lever);

          if(movingHardware){
            // Convert world-coordinate nominal hardware into this backplate's
            // local coordinates; all pieces then follow the same leaf pivot.
            plate.updateMatrix();
            const local=movingHardware.clone().applyMatrix4(plate.matrix.clone().invert());
            const base=plate.geometry.index?plate.geometry.toNonIndexed():plate.geometry.clone();
            const joined=mergeGeometries([base,local],false);
            base.dispose();local.dispose();
            if(joined){
              plate.geometry.dispose();plate.geometry=joined;movingHardware.dispose();movingHardware=null;
              plate.userData.detailParts=[...(plate.userData.detailParts??["Backplate"]),
                "Moving hinge leaves, fasteners and latch"];
            }
          }
        }
      }
      if(movingHardware){
        // Conservative fallback: never drop detail if the geometry layouts
        // cannot be merged.
        const detail=new THREE.Mesh(movingHardware,hardwareMaterial(opening.doorHardware));
        detail.name="Moving hinge leaves, fasteners and latch";
        detail.userData.openingComponent={openingId:opening.openingId,part:"hardware"};door.add(detail);
      }
    }
  }
  addMesh(faces, 0xeeeae1, 1, true);
  const wallFace=group.children.find(c=>c.userData.catalogueWallFace);
  if(wallFace instanceof THREE.Mesh){const edges=new THREE.LineSegments(new THREE.EdgesGeometry(wallFace.geometry,25),new THREE.LineBasicMaterial({color:0x85dce8,transparent:true,opacity:.85}));edges.userData.selectionEdge=true;edges.visible=false;group.add(edges);}
  if(texture&&exteriorFaces.length){
    const g=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(exteriorFaces,3)).setAttribute("uv",new THREE.Float32BufferAttribute(exteriorUV,2));
    g.computeVertexNormals();
    const mesh=new THREE.Mesh(g,new THREE.MeshStandardMaterial({map:texture.texture,color:profile.outerColor,roughness:1,normalMap:texture.normalMap,roughnessMap:texture.roughnessMap,normalScale:new THREE.Vector2(1.05,1.05),envMapIntensity:1.15,side:THREE.DoubleSide,polygonOffset:true,polygonOffsetFactor:-1,polygonOffsetUnits:-1}));
    mesh.castShadow=true;mesh.receiveShadow=true;mesh.userData.exteriorTexture=true;group.add(mesh);
  }
  // G09: Fibrous earthwool/glasswool R-value thermal cavity insulation batts
  if(mountFaces.length&&profile.core!=="masonry"){
    const g=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(mountFaces,3));
    g.computeVertexNormals();
    physicalUV(g,.58,1.16,[(wall.end[0]-wall.start[0])/length,(wall.end[1]-wall.start[1])/length]);
    const insulation=new THREE.Mesh(g,cavityInsulationMaterial());
    insulation.name="Thermal cavity insulation batts";
    insulation.userData.illustrativeInsulation=true;insulation.receiveShadow=true;insulation.visible=false;group.add(insulation);
  }
  if(mountFaces.length){
    const mountGeometry=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(mountFaces,3));
    mountGeometry.computeVertexNormals();
    const mount=new THREE.Mesh(mountGeometry,new THREE.MeshBasicMaterial({side:THREE.DoubleSide,visible:false}));
    mount.userData.catalogueMountFace=true;
    group.add(mount);
    // Finish hosts follow the actual solid-face perimeter and opening cuts,
    // including the miter. The original centre-plane remains the pick anchor.
    for(const [side,vertices] of [["left",leftFinish],["right",rightFinish]] as const){
      const geometry=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(vertices,3));
      geometry.computeVertexNormals();
      const face=new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({visible:false,side:THREE.DoubleSide}));
      face.userData.draftFinishFace=side;group.add(face);
    }
  }
  const trim=fineTrimMesh(wall,joins);if(trim)group.add(trim);
  const timber=illustrativeTimberFrame(wall);if(timber)group.add(timber);
  for(const accessory of nominalWallConnections(wall,windClass).children.slice())group.add(accessory);
  if(profile.core!=="masonry"&&Math.abs((wall.endHeightM??wall.heightM)-wall.heightM)<1e-7){
    const holes=openings.map(o=>({x0:o.offsetM,x1:o.offsetM+o.widthM,y0:o.sillHeightM,y1:o.sillHeightM+o.heightM}));
    const sides=profile.role==="internal"?[1,-1]:[assembly.exteriorSide==="left"?-1:1];
    for(const side of sides){
      const lining=makeLiningVisual(length,wall.heightM,holes,(x,y,offset)=>atOffset(wall,x,y).addScaledVector(normal,side*(half+offset)));
      if(lining)group.add(lining);
    }
  }
  // A floor-level guide keeps draft walls visible and selectable from Top view.
  const outline = new THREE.Line(new THREE.BufferGeometry().setFromPoints([
    atOffset(wall, 0, 0.018), atOffset(wall, 0, wall.heightM),
    atOffset(wall, planLength(wall.start, wall.end), wall.endHeightM??wall.heightM),
    atOffset(wall, planLength(wall.start, wall.end), 0.018), atOffset(wall, 0, 0.018),
  ]), new THREE.LineBasicMaterial({ color: 0xa589e4 }));
  outline.userData.draftGuide=true;group.add(outline);
  return group;
}

const PLAN = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
type Aim = { hit: BuildHit | null; dimensionPosition?: THREE.Vector3; marker?: PlanPoint; line?: THREE.Vector3[]; valid?: boolean; hint: string };

function ceilingEditOutline(c:CeilingDraft){
 const line=c.polygon?.map(p=>new THREE.Vector3(p[0],c.heightM,p[1]))??rectangle(c.start,c.end,c.heightM);
 if(c.profile)for(const p of line)p.y+=ceilingProfileOffset(c,p.x,p.z);
 return [...line,line[0]];
}
function editDimensionPosition(line:THREE.Vector3[]){
 return new THREE.Box3().setFromPoints(line).getCenter(new THREE.Vector3()).add(new THREE.Vector3(0,.25,0));
}
function rectangle(start: PlanPoint, end: PlanPoint, height: number) {
  const [left, right] = [Math.min(start[0], end[0]), Math.max(start[0], end[0])];
  const [front, back] = [Math.min(start[1], end[1]), Math.max(start[1], end[1])];
  return [[left, front], [right, front], [right, back], [left, back]]
    .map(([x, z]) => new THREE.Vector3(x, height, z));
}

export function displayCeilingDraft(draft: CeilingDraft,cutVertices?:[number,number,number][],cutFixtures?:NonNullable<import('./connectedDraftShell.ts').DraftShell['skylights']>['fixtures'],cutRanges?:import('./ceilingFeatures.ts').FeatureMeshRange[]) {
  const corners = draft.polygon?.map(p=>new THREE.Vector3(p[0],draft.heightM,p[1]))??rectangle(draft.start, draft.end, draft.heightM);
  const triangles=THREE.ShapeUtils.triangulateShape(corners.map(p=>new THREE.Vector2(p.x,p.z)),[]);
  const ranges:import("./ceilingFeatures.ts").FeatureMeshRange[]=cutRanges?[...cutRanges]:[];
  const geometry = new THREE.BufferGeometry().setFromPoints(cutVertices?cutVertices.map(v=>new THREE.Vector3(...v)):(draft.profile||draft.features?.length)?ceilingFeatureVertices(draft,ranges).map(v=>new THREE.Vector3(...v)):triangles.flatMap(t=>t.map(i=>corners[i])));
  geometry.computeVertexNormals();
  const base=whiteCeilingPaint();
  const materials=[base];
  if(ranges.some(r=>r.feature.finish&&r.feature.finish!=="plaster")){
   geometry.addGroup(0,ranges[0].start,0);
   for(const r of ranges){
    const finish=r.feature.finish;
    if(!finish||finish==="plaster"){geometry.addGroup(r.start,r.count,0);continue;}
    const mat=new THREE.MeshStandardMaterial({color:finish==="timber"?0xa2784f:finish==="dark"?0x383b42:0xffffff,side:THREE.DoubleSide,roughness:finish==="timber"?.72:.88});
    geometry.addGroup(r.start,r.count,materials.length);materials.push(mat);
   }
  }
  const mesh=new THREE.Mesh(geometry,materials.length>1?materials:base);
  for(const segment of featureLedSegments(draft)){
   const a=new THREE.Vector3(...segment.from),b=new THREE.Vector3(...segment.to),direction=b.clone().sub(a);
   const strip=new THREE.Mesh(new THREE.BoxGeometry(direction.length(),.016,.016),new THREE.MeshStandardMaterial({color:0xfff2da,emissive:0xffd49b,emissiveIntensity:3}));
   strip.position.copy(a).lerp(b,.5);strip.quaternion.setFromUnitVectors(new THREE.Vector3(1,0,0),direction.normalize());strip.name="Ceiling feature LED";strip.userData.ceilingFeatureLed=true;mesh.add(strip);
  }
  const left=Math.min(draft.start[0],draft.end[0]),front=Math.min(draft.start[1],draft.end[1]);
  const lining=makeLiningVisual(Math.abs(draft.end[0]-draft.start[0]),Math.abs(draft.end[1]-draft.start[1]),[],(x,y,offset)=>new THREE.Vector3(left+x,draft.heightM-offset,front+y),"standard",draft.polygon?triangles.map(t=>t.map(i=>[corners[i].x-left,corners[i].z-front] as [number,number]) as [[number,number],[number,number],[number,number]]):undefined);
  if(cutVertices||draft.profile||draft.features?.length){if(lining){lining.traverse(o=>{if(o instanceof THREE.Mesh){o.geometry.dispose();(Array.isArray(o.material)?o.material:[o.material]).forEach(m=>m.dispose());}});}const framing=cutVertices?nominalCutCeilingFraming(cutVertices,cutFixtures??[],draft):nominalFeatureCeilingFraming(draft);if(framing)mesh.add(framing);}
  else{if(lining)mesh.add(lining);const framing=nominalCeilingFraming(draft);if(framing)mesh.add(framing);}
  return mesh;
}

type DragDraw = { mode: "wall" | "ceiling"; from: PlanPoint };
type DragEdit = { mode: "move" | "stretch"; from: PlanPoint; anchor: PlanPoint; stretchStart?: boolean };
type DragOpening = {kind:"opening";mode:"opening-move";from:PlanPoint;
  previous:PlacedWall;openingId:string};
export type DraftGesture = (DragDraw | (DragEdit & (
  { kind: "wall"; previous: PlacedWall } | { kind: "ceiling"; previous: CeilingDraft }
)) | DragOpening) & { levelId: string; fromController?: PlanPoint; precisionSource?:boolean; direct?:boolean; handleY?:number; handleAxis?:"height"|"rotate"|"width"|"depth"|"thickness"|"rake";ceilingEdge?:CeilingEdge;handlePlanDirection?:PlanPoint;overheadHeight?:boolean; heightDirection?:-1; handleOriginY?:number; handleControllerY?:number;grabPoint?:[number,number,number];grabRayOrigin?:[number,number,number];grabRayDirection?:[number,number,number] };

function planPoint(ray: THREE.Ray) {
  const floor = ray.intersectPlane(PLAN, new THREE.Vector3());
  return floor && snappedPoint([floor.x, floor.z]);
}

function ceilingHost(ceilings: CeilingDraft[], ray: THREE.Ray, levelId: string) {
  let closest: { ceiling: CeilingDraft; hit: THREE.Vector3; distance: number } | null = null;
  for (const ceiling of ceilings) {
    if (ceiling.levelId !== levelId) continue;
    if(ceiling.profile||ceiling.features?.length||ceiling.polygon){
      const verts=ceilingFeatureVertices(ceiling);
      for(let i=0;i<verts.length;i+=3){
       const hit=ray.intersectTriangle(new THREE.Vector3(...verts[i]),new THREE.Vector3(...verts[i+1]),new THREE.Vector3(...verts[i+2]),false,new THREE.Vector3());
       if(!hit)continue;const distance=ray.origin.distanceToSquared(hit);
       if(!closest||distance<closest.distance)closest={ceiling,hit,distance};
      }
      continue;
    }
    const plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), -ceiling.heightM);
    const hit = ray.intersectPlane(plane, new THREE.Vector3());
    if (!hit) continue;
    // Polygon ceiling recesses are empty space, not selectable ceiling bodies.
    if(ceiling.polygon&&!roomFloorContains(ceiling,hit.x,hit.z))continue;
    const points = rectangle(ceiling.start, ceiling.end, ceiling.heightM);
    if (hit.x < points[0].x - .2 || hit.x > points[2].x + .2 ||
        hit.z < points[0].z - .2 || hit.z > points[2].z + .2) continue;
    const distance = ray.origin.distanceToSquared(hit);
    if (!closest || closest.distance > distance) closest = { ceiling, hit, distance };
  }
  return closest;
}

export function beginDraftGesture(state: BuildState, levelId: string | null, ray: THREE.Ray,
  options: WallSnapOptions = {}): DraftGesture | null {
  if (!levelId || !state.tool) return null;
  // A level controller ray can hit a vertical wall but never the floor.
  // Recognise that direct wall contact as a valid draft manipulation target.
  const directWall = state.tool === "move" || state.tool === "stretch" ||
    state.tool === "opening-move"
    ? openingHost(state.walls.filter(wall => wall.levelId === levelId), ray, null,options) : null;
  const directCeiling = state.tool === "move" || state.tool === "stretch" ? ceilingHost(state.ceilings,ray,levelId) : null;
  const from = planPoint(ray) ?? (directWall && snappedPoint(directWall.point)) ?? (directCeiling && snappedPoint([directCeiling.hit.x,directCeiling.hit.z]));
  if (!from) return null;
  const mode = state.tool;
  if (mode === "wall" || mode === "ceiling") {
    const aligned = mode === "wall" ? snapDraftWallPoint(state, levelId, from, null, options) : null;
    const alignedStart = aligned?.point ?? from;
    return activeStart(state, levelId) || !alignedStart ? null :
      { mode, from: alignedStart, levelId, precisionSource:aligned?.kind==="verified" };
  }
  if (mode !== "move" && mode !== "stretch" && mode !== "opening-move") return null;
  const floor = new THREE.Vector3(from[0], 0, from[1]);
  if(mode==="opening-move"){
    const host=openingHost(state.walls.filter(wall=>wall.levelId===levelId),ray,floor,options);
    if(!host)return null;
    const projection=projectOnWall(host.wall,host.point);
    const opening=host.wall.openings.filter(item=>
      Math.abs(item.offsetM+item.widthM/2-projection.offset)<item.widthM/2+0.12)
      .sort((a,b)=>Math.abs(a.offsetM+a.widthM/2-projection.offset)-
        Math.abs(b.offsetM+b.widthM/2-projection.offset))[0];
    return opening?{kind:"opening",mode,from,levelId,previous:host.wall,
      openingId:opening.openingId}:null;
  }
  const wall = openingHost(state.walls.filter(draft => draft.levelId === levelId), ray, floor,options);
  const ceiling = ceilingHost(state.ceilings, ray, levelId);
  const nearestWall = wall && (mode === "move" || Math.min(
    planLength(wall.wall.start, wall.point), planLength(wall.wall.end, wall.point)) < .4);
  const nearestCeiling = ceiling && rectangle(ceiling.ceiling.start, ceiling.ceiling.end, ceiling.ceiling.heightM)
    .map((point, index) => ({ point, index, distance: point.distanceToSquared(ceiling.hit) }))
    .sort((a, b) => a.distance - b.distance)[0];
  const ceilingHit = ceiling && nearestCeiling && (mode === "move" || nearestCeiling.distance < .16);
  if (wall && nearestWall && (!ceiling || !ceilingHit || wall.distance <= ceiling.distance)) {
    const { start, end } = wall.wall;
    const stretchStart = planLength(start, wall.point) < planLength(end, wall.point);
    return { kind: "wall", mode, from, levelId, previous: wall.wall,
      anchor: stretchStart ? end : start, stretchStart };
  }
  if (ceiling && nearestCeiling && ceilingHit) {
    const fixed = rectangle(ceiling.ceiling.start, ceiling.ceiling.end, ceiling.ceiling.heightM)[(nearestCeiling.index + 2) % 4];
    return { kind: "ceiling", mode, from, levelId, previous: ceiling.ceiling, anchor: [fixed.x, fixed.z] };
  }
  return null;
}

export type DraftPickKind="auto"|"walls"|"ceilings";
/** Inspect-mode drag: use the existing validated move gesture, not a second
 * geometry editing path. A top-view wall hit wins over a covering ceiling. */
export function directDraftGesture(state:BuildState,levelId:string|null,ray:THREE.Ray,
 kind:DraftPickKind,top:boolean,options:WallSnapOptions={}):DraftGesture|null{
 const move={...state,tool:"move" as const};
 const wall=()=>beginDraftGesture({...move,ceilings:[]},levelId,ray,options);
 const ceiling=()=>beginDraftGesture({...move,walls:[]},levelId,ray,options);
 const gesture=kind==="walls"?wall():top&&kind==="auto"?wall()??ceiling():kind==="ceilings"?ceiling():
   beginDraftGesture(move,levelId,ray,options);
 if(!gesture||!("previous" in gesture)||gesture.kind==="opening")return gesture?{...gesture,direct:true}:null;
 const middle=new THREE.Vector3((gesture.previous.start[0]+gesture.previous.end[0])/2,gesture.kind==="wall"?gesture.previous.heightM/2:gesture.previous.heightM,(gesture.previous.start[1]+gesture.previous.end[1])/2);
 const grabPoint=ray.closestPointToPoint(middle,new THREE.Vector3()).toArray() as [number,number,number];
 return {...gesture,direct:true,grabPoint,grabRayOrigin:ray.origin.toArray() as [number,number,number],grabRayDirection:ray.direction.toArray() as [number,number,number]};
}

/** Closest vertical-axis coordinate to the aiming ray; parallel rays abstain. */
export function verticalHandleY(ray:THREE.Ray,anchor:PlanPoint):number|null{
  const dx=ray.direction.x,dz=ray.direction.z,den=dx*dx+dz*dz;
  if(den<1e-6)return null;
  const t=((anchor[0]-ray.origin.x)*dx+(anchor[1]-ray.origin.z)*dz)/den;
  return t>=0?ray.origin.y+t*ray.direction.y:null;
}
/** Scale existing-object pointer displacement around the original grab point.
 * Creation gestures retain absolute placement semantics. */
export function scaledDraftPointer(from:PlanPoint,to:PlanPoint,gain:number):PlanPoint{
 const g=Number.isFinite(gain)?Math.max(.25,Math.min(5,gain)):1;
 return [from[0]+(to[0]-from[0])*g,from[1]+(to[1]-from[1])*g];
}
function validDraftWallGesture(
  state: BuildState | undefined, previous: PlacedWall, wall: PlacedWall, connected: boolean,
): boolean {
  if (!validEditedWall(wall)) return false;
  if (!connected) return true;
  if (!state) return false;
  return joinedWallEdit(state, previous, wall, true) !== null;
}

const CONNECTED_GESTURE_BLOCKED =
  "Connected edit blocked: junction, wall size or opening conflict. Turn Junctions OFF to edit independently.";

export function draftGesturePreview(gesture: DraftGesture, sizes: BuildSizes, ray: THREE.Ray,
  state?: BuildState, controllerPosition?: PlanPoint, options: WallSnapOptions = {}, connected=false, dragGain=1, controllerY?:number) {
  const gain=Number.isFinite(dragGain)?Math.max(.25,Math.min(5,dragGain)):1;
  const rayMotion=gesture.grabPoint&&gesture.grabRayOrigin&&gesture.grabRayDirection?grabRayMotion(ray,gesture.grabRayOrigin,gesture.grabRayDirection,gesture.grabPoint):null;
  if("previous" in gesture&&gesture.kind==="wall"&&gesture.handleAxis==="rake"){
    const previous=gesture.previous,delta=(rayMotion?.y??(controllerY!==undefined&&gesture.handleControllerY!==undefined?controllerY-gesture.handleControllerY:0))*gain;
    if(Math.abs(delta)<.01)return null;
    const start=previous.heightM,end=previous.endHeightM??start;
    const wall={...previous,heightM:gesture.stretchStart?Math.round((start+delta)*100)/100:start,endHeightM:gesture.stretchStart?end:Math.round((end+delta)*100)/100};
    const valid=validEditedWall(wall),line=[new THREE.Vector3(wall.start[0],wall.heightM,wall.start[1]),new THREE.Vector3(wall.end[0],wall.endHeightM,wall.end[1])];
    return {action:valid?{kind:"adjust" as const,previous,wall}:null,aim:{hit:null,valid,line,dimensionPosition:editDimensionPosition(line),hint:valid?"Wall end height · "+Math.round((gesture.stretchStart?wall.heightM:wall.endHeightM)*1000)+" mm":"Wall height or opening clearance invalid."} as Aim};
  }
  if("previous" in gesture&&gesture.kind==="ceiling"&&gesture.handleAxis==="rake"&&gesture.ceilingEdge){
    const planar=gesture.overheadHeight&&gesture.handlePlanDirection&&rayMotion?rayMotion.x*gesture.handlePlanDirection[0]+rayMotion.z*gesture.handlePlanDirection[1]:null;
    const vertical=rayMotion?.y??(controllerY!==undefined&&gesture.handleControllerY!==undefined?controllerY-gesture.handleControllerY:0);
    const delta=(planar!==null&&Math.abs(planar)>Math.abs(vertical)?planar:vertical)*gain;
    if(Math.abs(delta)<.01)return null;
    const previous=gesture.previous,ceiling=rakeCeilingEdge(previous,gesture.ceilingEdge,delta);
    const line=ceilingEditOutline(ceiling??previous);
    const edge=gesture.ceilingEdge,axis=edge.axis==="x"?0:1,coord=edge.side==="min"?Math.min(previous.start[axis],previous.end[axis]):Math.max(previous.start[axis],previous.end[axis]);
    const position=gesture.anchor.slice() as PlanPoint;position[axis]=coord;
    const height=ceiling?ceiling.heightM+ceilingProfileOffset(ceiling,...position):previous.heightM;
    return {action:ceiling?{kind:"adjust-ceiling" as const,previous,ceiling}:null,aim:{hit:null,valid:!!ceiling,line,dimensionPosition:editDimensionPosition(line),hint:ceiling?"Edge height · "+Math.round(height*1000)+" mm":"Invalid rake; flatten first to change axis."} as Aim};
  }
  if("previous" in gesture&&gesture.kind==="wall"&&gesture.handleAxis==="thickness"&&gesture.handlePlanDirection){
    const axis=gesture.handlePlanDirection;
    const delta=rayMotion?rayMotion.x*axis[0]+rayMotion.z*axis[1]:null;
    if(delta===null||!Number.isFinite(delta))return null;
    const previous=gesture.previous,assembly=wallAssembly(previous.assembly),thicknessMm=Math.round(assembly.thicknessMm+delta*gain*1000);
    if(thicknessMm===assembly.thicknessMm)return null;
    const wall={...previous,assembly:{...assembly,thicknessMm}};
    const valid=thicknessMm>=50&&thicknessMm<=600&&validEditedWall(wall);
    const line=[new THREE.Vector3(wall.start[0],wall.heightM,wall.start[1]),new THREE.Vector3(wall.end[0],wall.heightM,wall.end[1])];
    return {action:valid?{kind:"adjust" as const,previous,wall}:null,aim:{hit:null,valid,line,dimensionPosition:editDimensionPosition(line),hint:valid?"Thickness · "+thicknessMm+" mm":"Wall thickness must be 50–600 mm."} as Aim};
  }
  if("previous" in gesture && gesture.kind!=="opening" && gesture.handleAxis==="height"){
    const planarHeight=gesture.overheadHeight&&gesture.handlePlanDirection&&rayMotion?rayMotion.x*gesture.handlePlanDirection[0]+rayMotion.z*gesture.handlePlanDirection[1]:null;
    const aimedHeight=rayMotion?(planarHeight!==null&&Math.abs(planarHeight)>Math.abs(rayMotion.y)?planarHeight:rayMotion.y):null;
    const currentY=aimedHeight!==null&&gesture.handleOriginY!==undefined?gesture.handleOriginY+aimedHeight*gain:controllerY!==undefined&&gesture.handleControllerY!==undefined
      ? gesture.handleOriginY!+(controllerY-gesture.handleControllerY)*gain
      : verticalHandleY(ray,gesture.anchor);
    if(currentY===null||gesture.handleOriginY===undefined||!Number.isFinite(currentY))return null;
    const heightDelta=(currentY-gesture.handleOriginY)*(rayMotion||controllerY!==undefined&&gesture.handleControllerY!==undefined?1:gain);
    const heightM=Math.round((gesture.previous.heightM+heightDelta*(gesture.heightDirection??1))*100)/100;
    if(Math.abs(heightM-gesture.previous.heightM)<.009)return null;
    const next={...gesture.previous,heightM};
    const valid=heightM>=.1&&heightM<=20&&(gesture.kind==="wall"?validEditedWall({...gesture.previous,heightM}):validCeiling(next.start,next.end)&&validCeilingFeatures(next));
    const action:BuildAction=gesture.kind==="wall"?{kind:"adjust",previous:gesture.previous,wall:{...gesture.previous,heightM}}:{kind:"adjust-ceiling",previous:gesture.previous,ceiling:{...gesture.previous,heightM}};
    const line=gesture.kind==="wall"?[new THREE.Vector3(next.start[0],heightM,next.start[1]),new THREE.Vector3(next.end[0],heightM,next.end[1])]:ceilingEditOutline(next);
    return {action:valid?action:null,aim:{hit:null,valid,line,dimensionPosition:editDimensionPosition(line),hint:valid?"Height · "+Math.round(heightM*1000)+" mm":"Height or hosted opening is invalid."} as Aim};
  }
  const handleHit=gesture.handleY===undefined?null:ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0,1,0),-gesture.handleY),new THREE.Vector3());
  if(gesture.handleAxis==="rotate"&&"previous" in gesture&&gesture.kind==="wall"){
    const centre=gesture.anchor;
    const point:PlanPoint|null=rayMotion&&controllerPosition?[gesture.from[0]+rayMotion.x*gain,gesture.from[1]+rayMotion.z*gain]:gesture.fromController&&controllerPosition?[gesture.from[0]+(controllerPosition[0]-gesture.fromController[0])*gain,gesture.from[1]+(controllerPosition[1]-gesture.fromController[1])*gain]:handleHit?scaledDraftPointer(gesture.from,[handleHit.x,handleHit.z],gain):null;
    if(!point||!point.every(Number.isFinite)||planLength(point,centre)<.02||planLength(gesture.from,centre)<.02)return null;
    const delta=Math.atan2(point[1]-centre[1],point[0]-centre[0])-Math.atan2(gesture.from[1]-centre[1],gesture.from[0]-centre[0]);
    const old=Math.atan2(gesture.previous.end[1]-gesture.previous.start[1],gesture.previous.end[0]-gesture.previous.start[0])*180/Math.PI;
    // Magnetic mode keeps the familiar five-degree increments. With it off,
    // preserve fine rotation instead of silently snapping to five degrees.
    const step=options.magnetic===false?1:5;
    const angle=Math.round((old+delta*180/Math.PI)/step)*step;
    if(Math.abs(Math.sin((angle-old)*Math.PI/360))<1e-6||Math.abs(Math.sin(delta/2))<.004)return null;
    const wall=rotateDraftWallTo(gesture.previous,angle,"centre");
    if(!wall)return null;
    const action:BuildAction={kind:"adjust",previous:gesture.previous,wall,...(connected?{connected:true,allowTJunctions:true}:{})};
    const valid=validDraftWallGesture(state,gesture.previous,wall,connected);
    const line=[new THREE.Vector3(wall.start[0],wall.heightM,wall.start[1]),
      new THREE.Vector3(wall.end[0],wall.heightM,wall.end[1])];
    const hint=valid?"Rotation · "+angle+"°":connected?CONNECTED_GESTURE_BLOCKED:"Rotation is invalid.";
    return {action:valid?action:null,aim:{hit:null,valid,line,dimensionPosition:editDimensionPosition(line),hint} as Aim};
  }
  // With Quest controllers, manipulation should follow the hand in X/Z, not
  // require aiming at an imaginary ground plane throughout the drag.
  const current = "previous" in gesture && gesture.fromController && controllerPosition
    ? snappedPoint([gesture.from[0] + (controllerPosition[0] - gesture.fromController[0])*gain,
        gesture.from[1] + (controllerPosition[1] - gesture.fromController[1])*gain])
    : "previous" in gesture && rayMotion && !handleHit ? snappedPoint([gesture.from[0]+rayMotion.x*gain,gesture.from[1]+rayMotion.z*gain]) : handleHit ? snappedPoint("previous" in gesture?scaledDraftPointer(gesture.from,[handleHit.x,handleHit.z],gain):[handleHit.x,handleHit.z]) : gesture.handleY!==undefined ? null : (()=>{const p=planPoint(ray);return p&&"previous" in gesture?snappedPoint(scaledDraftPointer(gesture.from,p,gain)):p;})();
  if (!current) return null;
  const floor = ray.intersectPlane(PLAN, new THREE.Vector3());
  const aligned = gesture.mode === "wall" && !("previous" in gesture) && state && floor
    ? snapDraftWallPoint(state, gesture.levelId, [floor.x, floor.z], gesture.from, options) : null;
  const to = aligned?.point ?? current;
  const delta = planLength(gesture.from, to);
  if (delta < ("previous" in gesture ? .01 : .045)) return null;
  let line: THREE.Vector3[], valid: boolean, action: BuildAction;
  if (!("previous" in gesture)) {
    const { from, levelId, mode } = gesture;
    if (mode === "wall") {
      valid = validWallLength(planLength(from, to));
      line = [new THREE.Vector3(from[0], 0.025, from[1]), new THREE.Vector3(to[0], 0.025, to[1])];
    } else {
      valid = validCeiling(from, to);
      line = rectangle(from, to, sizes.ceilingHeightM ?? sizes.wallHeightM);
      line.push(line[0]);
    }
    action = { kind: "drag", levelId, from, to, id: "",
      precisionSource:gesture.precisionSource===true || aligned?.kind==="verified" };
  } else if (gesture.kind === "opening") {
    const {previous,openingId,from}=gesture;
    const opening=previous.openings.find(item=>item.openingId===openingId);
    if(!opening)return null;
    const length=planLength(previous.start,previous.end);
    if(length<0.05)return null;
    const direction:[number,number]=[
      (previous.end[0]-previous.start[0])/length,
      (previous.end[1]-previous.start[1])/length];
    const along=(to[0]-from[0])*direction[0]+(to[1]-from[1])*direction[1];
    const offsetMm=Math.round((opening.offsetM+along)*20)*50;
    const changed=exactDraftOpening(previous,openingId,"offset",offsetMm);
    valid=!!changed;
    const nextOpening=(changed??previous).openings.find(item=>item.openingId===openingId)!;
    line=openingOutline(changed??previous,nextOpening);
    action={kind:"exact-local-opening",proposalId:previous.proposalId,openingId,
      field:"offset",valueMm:offsetMm};
  } else if (gesture.kind === "wall" && connected && state && options.square !== false && state.walls.includes(gesture.previous)) {
    const {previous,mode,from,stretchStart}=gesture,end=stretchStart?"start" as const:"end" as const,radius=options.magnetic===false?0:Math.min(.2,(options.magneticDistanceM??.22)*.6);
    const run=wallRun(previous),raw:PlanPoint=[to[0]-from[0],to[1]-from[1]];
    let result:ReturnType<typeof furthest>,square:SquareMove,distance:number;
    if(mode==="move"){
      const ids=wallsToMove(state.walls,previous.proposalId,options.wholeSide),d=flushDelta(state.walls,ids,squareDelta(state.walls,ids,raw),radius);
      distance=Math.hypot(...d);if(distance<.01)return null;
      result=furthest(k=>moveWalls(state.walls,ids,[d[0]*k,d[1]*k]),distance);
      square={kind:"move",ids,delta:result.result.edit?.delta??d};
    }else{
      const out:PlanPoint=stretchStart?[-run.u[0],-run.u[1]]:run.u,moving=previous[end],carries=stretchCarries(state.walls,previous.proposalId,end,options.wholeSide);
      let along=raw[0]*out[0]+raw[1]*out[1];
      if(carries.length){const d=flushDelta(state.walls,carries,[out[0]*along,out[1]*along],radius);along=d[0]*out[0]+d[1]*out[1];}
      else if(options.magnetic!==false){
        const snapTo=snapDraftWallPoint({walls:state.walls.filter(w=>w!==previous&&w.scopeKey===previous.scopeKey)},gesture.levelId,[moving[0]+out[0]*along,moving[1]+out[1]*along],gesture.anchor,{...options,magnetic:true,verifiedAnchors:[],wallSegments:[]});
        if(snapTo&&(snapTo.kind==="corner"||snapTo.kind==="wall-face"))along=(snapTo.point[0]-moving[0])*out[0]+(snapTo.point[1]-moving[1])*out[1];
      }
      distance=Math.abs(along);if(distance<.01)return null;
      result=furthest(k=>stretchWall(state.walls,previous.proposalId,end,along*k,options.wholeSide),distance);
      const got=result.result.edit?.delta,done=got?got[0]*out[0]+got[1]*out[1]:along;
      square={kind:"stretch",id:previous.proposalId,end,distanceM:done,...(options.wholeSide?{whole:true}:{})};
    }
    const edit=result.result.edit,old=new Set(state.walls),ghosts=edit?edit.walls.filter(w=>!old.has(w)):undefined;
    const shape=edit?.walls.find(w=>w.proposalId===previous.proposalId)??previous;
    valid=!!edit&&(ghosts??[]).every(validEditedWall);
    line=[new THREE.Vector3(shape.start[0],shape.heightM,shape.start[1]),new THREE.Vector3(shape.end[0],shape.heightM,shape.end[1])];
    const moved=Math.round((edit?Math.hypot(...edit.delta):distance)*1000),length=Math.round(planLength(shape.start,shape.end)*1000);
    const hint=!valid?result.result.reason??"That size will not work.":(mode==="move"?"Moved "+moved+" mm":"Wall · "+length+" mm long")+(result.stopped?" · stops here: "+result.stopped.toLowerCase():"");
    return {action:valid?{kind:"adjust" as const,previous,wall:shape,connected:true,allowTJunctions:true,square}:null,ghosts,aim:{hit:null,valid,line,dimensionPosition:editDimensionPosition(line),hint} as Aim};
  } else if (gesture.kind === "wall") {
    const { previous, mode, from, anchor, stretchStart } = gesture;
    const moving = stretchStart ? previous.start : previous.end;
    const rawTarget:PlanPoint=[moving[0]+to[0]-from[0],moving[1]+to[1]-from[1]];
    const peers=state&&{walls:state.walls.filter(w=>w.proposalId!==previous.proposalId&&w.scopeKey===previous.scopeKey)};
    const attachedEndpoint=connected&&peers?.walls.some(w=>w.levelId===gesture.levelId&&
      (planLength(w.start,moving)<.000001||planLength(w.end,moving)<.000001));
    const junction=mode==="stretch"&&!attachedEndpoint&&peers&&options.magnetic!==false
      ? snapDraftWallPoint(peers,gesture.levelId,rawTarget,anchor,{...options,magnetic:true,verifiedAnchors:[],wallSegments:[]}) : null;
    const target=junction&&(junction.kind==="corner"||junction.kind==="wall-face")?junction.point:snappedPoint(rawTarget);
    if (!target) return null;
    const shape = mode === "stretch"
      ? {...previous,start:stretchStart?target:anchor,end:stretchStart?anchor:target}
      : draftShape(previous, mode, from, to, anchor);
    if (!shape) return null;
    valid = validDraftWallGesture(state,previous,shape,connected);
    line = [new THREE.Vector3(shape.start[0], shape.heightM, shape.start[1]),
      new THREE.Vector3(shape.end[0], shape.heightM, shape.end[1])];
    action = { kind: "adjust", previous, wall: shape, ...(connected ? {connected:true,allowTJunctions:true} : {}) };
  } else {
    const { previous, mode, from, anchor } = gesture;
    const corner: PlanPoint = [anchor[0] === Math.min(previous.start[0], previous.end[0])
      ? Math.max(previous.start[0], previous.end[0]) : Math.min(previous.start[0], previous.end[0]),
    anchor[1] === Math.min(previous.start[1], previous.end[1])
      ? Math.max(previous.start[1], previous.end[1]) : Math.min(previous.start[1], previous.end[1])];
    const target: PlanPoint = [corner[0] + (gesture.handleAxis==="depth"?0:to[0] - from[0]), corner[1] + (gesture.handleAxis==="width"?0:to[1] - from[1])];
    const shape = draftShape(previous, mode, from, mode === "stretch" ? target : to, anchor);
    if (!shape) return null;
    valid = validCeiling(shape.start, shape.end)&&validCeilingFeatures(shape);
    line = ceilingEditOutline(shape);
    action = { kind: "adjust-ceiling", previous, ceiling: shape };
  }
  const hint = !valid ? connected&&"previous" in gesture&&gesture.kind==="wall" ? CONNECTED_GESTURE_BLOCKED : "Size is invalid or an opening would no longer fit."
    : gesture.mode === "opening-move" ?
      "Release to slide draft opening along its host wall."
    : gesture.mode === "wall" && !("previous" in gesture)
    ? "Release to place · " + Math.round(delta * 1000) + " mm" +
      (aligned?.kind === "corner" ? " · corner snap" :
       aligned?.kind === "verified" ? " · verified source guide (draft only)" :
       aligned?.kind === "straight" ? " · straight" : "")
    : action.kind==="adjust" ? "Wall · "+Math.round(planLength(action.wall.start,action.wall.end)*1000)+" × "+Math.round(action.wall.heightM*1000)+" mm"
    : action.kind==="adjust-ceiling" ? "Ceiling · "+Math.round(Math.abs(action.ceiling.end[0]-action.ceiling.start[0])*1000)+" × "+Math.round(Math.abs(action.ceiling.end[1]-action.ceiling.start[1])*1000)+" mm"
    : "Release to apply to the draft.";
  const aim: Aim = { hit: null, valid, line, hint,
    ...("previous" in gesture?{dimensionPosition:editDimensionPosition(line)}:{}),
    marker: gesture.mode === "wall" && !("previous" in gesture) ? to : undefined };
  return { action: valid ? action : null, aim };
}

function openingHost(walls: PlacedWall[], ray: THREE.Ray, floor: THREE.Vector3 | null,options:WallSnapOptions={}) {
  if(options.magnetic===true){
    const targets=walls.map(w=>({key:"draft:"+w.proposalId,id:w.proposalId,kind:"draft" as const,start:w.start,end:w.end,heightM:w.heightM,halfThickness:wallAssembly(w.assembly).thicknessMm/2000}));
    const aim=chooseWallAim(ray,targets,options.preferredDraftId?"draft:"+options.preferredDraftId:null,true,options.magneticDistanceM);
    const wall=aim&&walls.find(w=>w.proposalId===aim.target.id);
    if(aim&&wall)return {wall,point:aim.point,distance:aim.distance*aim.distance};
  }
  type HostHit = { wall: PlacedWall; point: PlanPoint; distance: number };
  let direct: HostHit | null = null;
  let fromAbove: HostHit | null = null;
  for (const wall of walls) {
    const normal = new THREE.Vector3(wall.end[1] - wall.start[1], 0, wall.start[0] - wall.end[0]).normalize();
    const plane = new THREE.Plane().setFromNormalAndCoplanarPoint(normal,
      new THREE.Vector3(wall.start[0], 0, wall.start[1]));
    const target = ray.intersectPlane(plane, new THREE.Vector3());
    if (target && target.y >= 0 && target.y <= wall.heightM) {
      const point: PlanPoint = [target.x, target.z];
      const { offset, length } = projectOnWall(wall, point);
      const distance = ray.origin.distanceToSquared(target);
      if (offset >= 0 && offset <= length && (!direct || distance < direct.distance)) {
        direct = { wall, point, distance };
      }
    }
    if (floor) {
      const point: PlanPoint = [floor.x, floor.z];
      const projection = projectOnWall(wall, point);
      if (nearWall(projection) && (!fromAbove || projection.distance < fromAbove.distance)) {
        fromAbove = { wall, point, distance: projection.distance };
      }
    }
  }
  return direct ?? fromAbove;
}

// All overlapping local draft targets are ordered by distance, with a stable
// proposal ID tie-break. The caller may cycle them on repeated trigger presses.
export function pickDraftWalls(state: BuildState, levelId: string | null,
  ray: THREE.Ray): PlacedWall[] {
  if (!levelId) return [];
  const floor = ray.intersectPlane(PLAN, new THREE.Vector3());
  return state.walls.filter(wall => wall.levelId === levelId)
    .map(wall => openingHost([wall],ray,floor))
    .filter((hit): hit is NonNullable<typeof hit> => !!hit)
    .sort((a,b) => a.distance-b.distance ||
      a.wall.proposalId.localeCompare(b.wall.proposalId))
    .map(hit => hit.wall);
}
/** Exact visible draft faces win; near misses use bounded magnetic tolerance.
 * The previous hover receives a wider release band only when no exact face is hit. */
export function magneticDraftWalls(state:BuildState,levelId:string|null,ray:THREE.Ray,previous:string|null=null,strength=.15):PlacedWall[]{
 if(!levelId||!Number.isFinite(strength)||strength<0||strength>.4)return [];
 const exact:{wall:PlacedWall;distance:number}[]=[],near:{wall:PlacedWall;miss:number;distance:number}[]=[];
 const floor=ray.intersectPlane(PLAN,new THREE.Vector3());
 for(const wall of state.walls){
  if(wall.levelId!==levelId)continue;
  const length=planLength(wall.start,wall.end);if(length<.05)continue;
  const normal=new THREE.Vector3(wall.end[1]-wall.start[1],0,wall.start[0]-wall.end[0]).normalize();
  const plane=new THREE.Plane().setFromNormalAndCoplanarPoint(normal,new THREE.Vector3(wall.start[0],0,wall.start[1]));
  const hit=ray.intersectPlane(plane,new THREE.Vector3());
  const tolerance=strength*(wall.proposalId===previous?1.6:1);
  if(hit){
   const {offset}=projectOnWall(wall,[hit.x,hit.z]);
   const miss=Math.hypot(Math.max(0,-offset,offset-length),Math.max(0,-hit.y,hit.y-wall.heightM));
   if(miss<1e-7){exact.push({wall,distance:ray.origin.distanceToSquared(hit)});continue;}
   if(miss<=tolerance&&strength>0){near.push({wall,miss,distance:ray.origin.distanceToSquared(hit)});continue;}
  }
  if(floor&&strength>0){
   const projection=projectOnWall(wall,[floor.x,floor.z]);
   const miss=Math.hypot(projection.distance,Math.max(0,-projection.offset,projection.offset-length));
   if(miss<=tolerance)near.push({wall,miss,distance:ray.origin.distanceToSquared(floor)});
  }
 }
 if(exact.length)return exact.sort((a,b)=>a.distance-b.distance||a.wall.proposalId.localeCompare(b.wall.proposalId)).map(x=>x.wall);
 return near.sort((a,b)=>Number(b.wall.proposalId===previous)-Number(a.wall.proposalId===previous)||a.miss-b.miss||a.distance-b.distance||a.wall.proposalId.localeCompare(b.wall.proposalId)).map(x=>x.wall);
}

export function pickDraftWall(state: BuildState, levelId: string | null,
  ray: THREE.Ray): PlacedWall | null {
  return pickDraftWalls(state,levelId,ray)[0] ?? null;
}

export function aimBuild(state: BuildState, levelId: string | null, sizes: BuildSizes, ray: THREE.Ray,
  options: WallSnapOptions = {}): Aim {
  const guide = buildGuide(state, levelId);
  if (!state.tool || !levelId) return { hit: null, hint: guide };
  const floor = ray.intersectPlane(PLAN, new THREE.Vector3());
  if (state.tool === "move" || state.tool === "stretch" || state.tool === "opening-move") {
    const edit = beginDraftGesture(state, levelId, ray,options);
    if (!edit || !("previous" in edit)) return { hit: null, hint: guide };
    const { previous } = edit;
    const marker = state.tool === "move" || edit.kind === "opening" ?
      edit.from : edit.kind === "wall" ?
      edit.stretchStart ? previous.start : previous.end : undefined;
    return { hit: null, marker, hint: guide };
  }
  if(state.tool==="ceiling-polygon"){
    const point=floor&&snappedPoint([floor.x,floor.z]);
    const points=state.ceilingPoints?.levelId===levelId?state.ceilingPoints.points:[];
    if(!point)return {hit:null,hint:guide};
    const closing=points.length>=3&&planLength(point,points[0])<=.22;
    const next=closing?points[0]:point;
    const valid=closing?outlineArea(points)!==null:points.length<25&&!points.some(p=>planLength(p,next)<.05);
    const line=[...points,next].map(p=>new THREE.Vector3(p[0],.045,p[1]));
    return {hit:valid?{kind:"ceiling-polygon",levelId,point:next}:null,marker:next,line,valid,hint:closing?(valid?"Trigger to close ceiling outline":"Outline intersects itself · undo a corner"):guide};
  }
  if (state.tool === "wall" || state.tool === "ceiling") {
    const ceiling = state.tool === "ceiling";
    if ((ceiling ? state.ceilings : state.walls).length >= MAX_DRAFT_WALLS) return { hit: null, hint: guide };
    const start = activeStart(state, levelId);
    const snap = state.tool === "wall" && floor
      ? snapDraftWallPoint(state, levelId, [floor.x, floor.z], start, options) : null;
    const point = snap?.point ?? (floor && snappedPoint([floor.x, floor.z]));
    if (!point) return { hit: null, hint: "Aim at the plan to place a point." };
    const hit: BuildHit = { kind: state.tool, levelId, point,
      precisionSource:snap?.kind==="verified" };
    if (!start) return { hit, marker: point,
      hint: snap?.kind === "wall-face" ? "Place wall start · magnetic wall snap" : snap?.kind === "corner" ? "Place wall start · corner snap" :
        snap?.kind === "verified" ? "Place wall start · verified source guide (draft only)" : guide };
    if (ceiling) {
      const valid = validCeiling(start, point);
      const line = rectangle(start, point, sizes.ceilingHeightM ?? sizes.wallHeightM);
      return { hit: valid ? hit : null, marker: point, valid, line: [...line, line[0]], hint: guide };
    }
    const length = planLength(start, point);
    const valid = validWallLength(length);
    return {
      hit: valid ? hit : null, marker: point, valid,
      line: [new THREE.Vector3(start[0], 0.025, start[1]), new THREE.Vector3(point[0], 0.025, point[1])],
      hint: valid
        ? "Place wall end · " + Math.round(length * 1000) + " mm" +
          (snap?.kind === "wall-face" ? " · magnetic wall snap" : snap?.kind === "corner" ? " · corner snap" :
           snap?.kind === "verified" ? " · verified source guide (draft only)" :
           snap?.kind === "straight" ? " · straight" : "")
        : "Wall length must be 50 mm to 200 m.",
    };
  }
  const host = openingHost(state.walls.filter(wall => wall.levelId === levelId), ray, floor,options);
  const result = host && aimOpening(host.wall, host.point, state.tool, sizes);
  if (!host || !result) return { hit: null, hint: guide };
  if (result.error) return { hit: null, hint: result.error };
  const label = state.tool;
  return {
    hit: { kind: "opening", levelId, proposalId: host.wall.proposalId, point: host.point },
    line: openingOutline(host.wall, result.opening), valid: true,
    hint: "Place " + label + " · " + Math.round(result.opening.widthM * 1000) + " × " + Math.round(result.opening.heightM * 1000) + " mm",
  };
}

export function createBuildOverlay(scene: THREE.Scene) {
  const canvas = document.createElement("canvas");
  // A CanvasTexture must retain its allocation across different menu layouts.
  canvas.width = MENU_ATLAS_SIZE;
  canvas.height = MENU_ATLAS_SIZE;
  const context = canvas.getContext("2d");
  const texture = new THREE.CanvasTexture(canvas);
  // UI is near the viewer and frequently edited; avoid regenerating mipmaps.
  texture.generateMipmaps=false;
  texture.minFilter=THREE.LinearFilter;
  texture.magFilter=THREE.LinearFilter;
  texture.colorSpace = THREE.SRGBColorSpace;
  const menu = new THREE.Mesh(new THREE.PlaneGeometry(1, 1),
    new THREE.MeshBasicMaterial({ map: texture, toneMapped: false, transparent: true, depthTest: false, depthWrite: false }));
  menu.renderOrder = 23;
  menu.visible = false;
  scene.add(menu);
  // Render in the same transparent pass as the menu atlas. An opaque
  // LineLoop is drawn BEFORE the transparent menu even with higher renderOrder,
  // and is therefore hidden by its background on WebXR. Four reusable solid
  // strips give a legible outline without atlas uploads or thin GL lines.
  const hoverGeometry=new THREE.PlaneGeometry(1,1);
  const hoverMaterial=new THREE.MeshBasicMaterial({color:0xffd75a,transparent:true,opacity:1,depthTest:false,depthWrite:false,toneMapped:false,side:THREE.DoubleSide});
  const menuHighlight=new THREE.Group();menuHighlight.name="toolbox-hover-highlight";menuHighlight.visible=false;menu.add(menuHighlight);
  const strips=Array.from({length:4},()=>{
    const mesh=new THREE.Mesh(hoverGeometry,hoverMaterial);mesh.renderOrder=24;mesh.frustumCulled=false;menuHighlight.add(mesh);return mesh;
  });
  function highlightMenu(layout:MenuLayout,hover:number){
    const b=layout.buttons[hover];
    menuHighlight.visible=!layout.radial&&!!b&&!b.disabled&&layout.width>0&&layout.height>0;
    if(!menuHighlight.visible)return;
    const x=(b.x+b.w/2)/layout.width-.5,y=.5-(b.y+b.h/2)/layout.height;
    const w=b.w/layout.width,h=b.h/layout.height,dx=Math.min(7,b.w/4)/layout.width,dy=Math.min(7,b.h/4)/layout.height;
    strips[0].position.set(x,y+h/2-dy/2,.003);strips[0].scale.set(w,dy,1);
    strips[1].position.set(x,y-h/2+dy/2,.003);strips[1].scale.set(w,dy,1);
    strips[2].position.set(x-w/2+dx/2,y,.003);strips[2].scale.set(dx,h,1);
    strips[3].position.set(x+w/2-dx/2,y,.003);strips[3].scale.set(dx,h,1);
  }
  const mark = new THREE.Mesh(new THREE.RingGeometry(0.037, 0.057, 24),
    new THREE.MeshBasicMaterial({ color: 0x71f7dc, side: THREE.DoubleSide }));
  mark.rotation.x = -Math.PI / 2;
  mark.visible = false;
  scene.add(mark);
  // The live length is shown next to the point in the world, rather than
  // only on the distant tool panel where a Quest user must look away.
  const dimensionCanvas = document.createElement("canvas");
  dimensionCanvas.width = 640;
  dimensionCanvas.height = 96;
  const dimensionContext = dimensionCanvas.getContext("2d");
  const dimensionTexture = new THREE.CanvasTexture(dimensionCanvas);
  dimensionTexture.colorSpace = THREE.SRGBColorSpace;
  const dimensionMaterial = new THREE.SpriteMaterial({
    map: dimensionTexture, depthTest: false, depthWrite: false,
  });
  const dimensionSprite = new THREE.Sprite(dimensionMaterial);
  dimensionSprite.scale.set(.85, .13, 1);
  dimensionSprite.renderOrder = 22;
  dimensionSprite.visible = false;
  scene.add(dimensionSprite);
  let lastDimension = "";
  const positions = new THREE.Float32BufferAttribute(new Float32Array(26*3), 3);
  const geometry = new THREE.BufferGeometry().setAttribute("position", positions);
  const outline = new THREE.Line(geometry, new THREE.LineBasicMaterial({ color: 0x71f7dc }));
  outline.frustumCulled = false;
  outline.visible = false;
  scene.add(outline);
  // Local-only 3D moving-wall outline: shows where the entire wall will land
  // before release, including height, without moving any source-backed meshes.
  const ghostPositions = new THREE.Float32BufferAttribute(new Float32Array(72*GHOST_WALLS),3);
  const ghostGeometry=new THREE.BufferGeometry().setAttribute("position",ghostPositions);
  const ghost=new THREE.LineSegments(ghostGeometry,new THREE.LineBasicMaterial({
    color:0x75f7db,transparent:true,opacity:0.9,depthTest:false}));
  ghost.frustumCulled=false;
  ghost.renderOrder=18;
  ghost.visible=false;
  scene.add(ghost);
  let lastGhost: readonly number[] | null = null;
  type GhostShape={start:PlanPoint;end:PlanPoint;heightM:number;assembly?:WallVisual["assembly"]};
  /** Every wall an edit would change, so nothing moves on release that was not shown first. */
  function showWallGhost(shown:GhostShape|readonly GhostShape[]|null){
    const shapes=(shown===null?[]:Array.isArray(shown)?shown as readonly GhostShape[]:[shown as GhostShape]).filter(s=>planLength(s.start,s.end)>=.001).slice(0,GHOST_WALLS);
    ghost.visible=shapes.length>0;
    if(!shapes.length)return;
    const key=shapes.flatMap(s=>[s.start[0],s.start[1],s.end[0],s.end[1],s.heightM,wallAssembly(s.assembly).thicknessMm]);
    if(lastGhost&&key.length===lastGhost.length&&key.every((v,i)=>v===lastGhost![i]))return;
    lastGhost=key;
    let index=0;
    for(const {start,end,heightM,assembly} of shapes){
    const length=planLength(start,end),half=wallAssembly(assembly).thicknessMm/2000;
    const nx=-(end[1]-start[1])/length*half,nz=(end[0]-start[0])/length*half;
    const points=[[start[0]+nx,.035,start[1]+nz],[end[0]+nx,.035,end[1]+nz],[end[0]-nx,.035,end[1]-nz],[start[0]-nx,.035,start[1]-nz],
      [start[0]+nx,heightM,start[1]+nz],[end[0]+nx,heightM,end[1]+nz],[end[0]-nx,heightM,end[1]-nz],[start[0]-nx,heightM,start[1]-nz]];
    for(const [a,b] of [[0,1],[1,2],[2,3],[3,0],[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]])for(const i of [a,b])ghostPositions.setXYZ(index++,points[i][0],points[i][1],points[i][2]);
    }
    ghostPositions.needsUpdate=true;
    ghostGeometry.setDrawRange(0,index);
  }

  const previousHead = new THREE.Vector3();
  const previousFacing = new THREE.Vector3();
  const head = new THREE.Vector3();
  const facing = new THREE.Vector3();
  const right = new THREE.Vector3();
  let drawn = "";
  function positionMenu(camera: THREE.Camera, pinned = false, force = false) {
    camera.getWorldPosition(head);
    camera.getWorldDirection(facing);
    facing.y = 0;
    if (facing.lengthSq() < 0.01) facing.set(0,0,-1);
    facing.normalize();
    // Pinned is world-locked during editing, but auto-recentres if the user
    // walks too far away and would otherwise lose the control surface.
    if (!force && pinned && menu.visible && menu.position.distanceTo(head) < 2.25) return;
    if (!force && !pinned && menu.visible &&
      previousHead.distanceToSquared(head) <= 0.36 &&
      previousFacing.dot(facing) > 0.75) return;
    previousHead.copy(head);
    previousFacing.copy(facing);
    right.set(-facing.z, 0, facing.x);
    // A compact virtual workbench below the sightline, not a screen
    // covering the building. Stable until explicitly reopened/recentered.
    menu.position.copy(head).addScaledVector(facing, 1.05).addScaledVector(right,-.18);
    menu.position.y -= 0.48;
    menu.lookAt(head);
    menu.updateMatrixWorld();
    menu.visible = true;
  }
  function positionContextMenu(camera:THREE.Camera,point:THREE.Vector3){
    camera.getWorldPosition(head);
    const ray=point.clone().sub(head);
    // Offset beside the target, within comfortable reach and sight. Position
    // once on explicit selection; no controller- or gaze-following jitter.
    const distance=ray.length();if(!Number.isFinite(distance)||distance<.05){positionMenu(camera,true,true);return;}
    ray.normalize();const lateral=new THREE.Vector3(-ray.z,0,ray.x).normalize();
    menu.position.copy(head).addScaledVector(ray,Math.min(1.25,Math.max(.65,distance-.25))).addScaledVector(lateral,-.62);
    menu.position.y=Math.max(head.y-.63,Math.min(head.y+.18,menu.position.y));
    menu.lookAt(head);menu.updateMatrixWorld();menu.visible=true;
  }
  function positionHandMenu(camera:THREE.Camera,hand:THREE.Object3D){
    camera.getWorldPosition(head);
    hand.getWorldPosition(menu.position);
    menu.position.y+=.18;
    // Keep the tool wheel at a comfortable readable distance even if the hand is near the face.
    const offset=menu.position.clone().sub(head);
    const distance=offset.length();
    if(distance<.65||distance>1.0){if(distance<.001)offset.set(0,-.4,-.5);menu.position.copy(head).add(offset.setLength(Math.max(.65,Math.min(1.0,distance))));}
    menu.lookAt(head);menu.updateMatrixWorld();menu.visible=true;
  }
  function sizeMenu(layout: MenuLayout) {
    // Larger angular hit targets without changing the menu action mapping.
    const scale=layout.radial?950:Math.max(900,layout.height/.68,layout.width/.98);
    const width = layout.width / scale, height = layout.height / scale;
    if (menu.scale.x !== width || menu.scale.y !== height) {
      menu.scale.set(width, height, 1);
      menu.updateMatrixWorld();
    }
  }
  function menuHit(raycaster: THREE.Raycaster, layout: MenuLayout) {
    const uv = menu.visible ? raycaster.intersectObject(menu, false)[0]?.uv : undefined;
    if (!uv) return null;
    const x = uv.x * layout.width, y = (1 - uv.y) * layout.height;
    const index=menuButtonAt(layout,x,y);
    return { action: layout.buttons[index]?.action ?? null, index };
  }
  function drawMenu(layout: MenuLayout, hover: number) {
    const key = JSON.stringify([layout, layout.radial?hover:-1]);
    highlightMenu(layout,hover);
    const scale=menuAtlasScale(layout.width,layout.height);
    if(!context||!scale)return false;
    if(drawn===key)return true;
    context.setTransform(1,0,0,1,0,0);
    context.clearRect(0,0,canvas.width,canvas.height);
    context.setTransform(scale[0],0,0,scale[1],0,0);
    context.textAlign="left";context.textBaseline="alphabetic";context.globalAlpha=1;
    context.globalCompositeOperation="source-over";
    context.fillStyle = "#171a20";
    if(layout.radial){context.beginPath();context.arc(layout.width/2,layout.height/2,layout.width/2-2,0,Math.PI*2);context.fill();}
    // Transparent gaps expose the building between individual physical keys.
    else {context.fillStyle="#18232c";context.fillRect(0,0,layout.width,layout.height);}
    context.font = "bold 33px sans-serif";
    context.fillStyle = "#f5f7fa";
    if(layout.radial){/* title is rendered in the centre below */}
    else context.fillText(layout.title, 20, 45, layout.width - 40);
    if (layout.subtitle) {
      context.fillStyle = "#d4deec";
      context.font = "bold 27px sans-serif";
      context.textAlign = "center";
      context.fillText(layout.subtitle, layout.width / 2, 105, 560);
      context.textAlign = "left";
    }
    for (const section of layout.sections ?? []) {
      context.fillStyle = "#a6c5eb";
      context.font = "bold 24px sans-serif";
      context.fillText(section.label, 20, section.y, layout.width - 40);
    }
    if (layout.helpLines) {
      context.font = "bold 27px sans-serif";
      layout.helpLines.forEach((line,index) => {
        context.fillStyle = index%2===0 ? "#f5f7fa" : "#b6c1d0";
        context.fillText(line, 28, 95+index*44, layout.width-56);
      });
    }
    if(layout.radial){
      const cx=layout.width/2,cy=layout.height/2,outer=layout.width/2-4,inner=layout.width*.145;
      for(let i=0;i<8;i++){
        const button=layout.buttons[i],angle=i*Math.PI/4-Math.PI/2,half=Math.PI/8-.012;
        const active=i===hover&&!button.disabled;
        context.beginPath();context.arc(cx,cy,outer,angle-half,angle+half);
        context.arc(cx,cy,inner,angle+half,angle-half,true);context.closePath();
        context.fillStyle=button.disabled?"#292d35":active?"#9dbce4":"#353f50";context.fill();
        context.strokeStyle="#171a20";context.lineWidth=3;context.stroke();
        context.font="bold 32px sans-serif";context.fillStyle=active?"#111924":button.disabled?"#a0a9b6":"#fff";context.textAlign="center";context.textBaseline="middle";
        context.fillText(button.label,cx+Math.cos(angle)*218,cy+Math.sin(angle)*218,162);
      }
      context.beginPath();context.arc(cx,cy,inner-5,0,Math.PI*2);context.fillStyle=hover===8?"#9dbce4":"#242b36";context.fill();
      context.fillStyle=hover===8?"#111924":"#fff";context.font="bold 27px sans-serif";context.fillText("Close",cx,cy-12,140);
      context.font="18px sans-serif";context.fillText("Grip / trigger",cx,cy+22,150);
      context.textAlign="left";context.textBaseline="alphabetic";
      texture.needsUpdate=true;drawn=key;return true;
    }
    for (const [index, button] of layout.buttons.entries()) {
      const highlight = !button.disabled&&button.active;
      context.fillStyle=button.disabled?"#30343c":highlight?"#246a64":"#30434d";
      context.fillRect(button.x,button.y,button.w,button.h);
      if(highlight){context.strokeStyle="#abc8ed";context.lineWidth=3;context.strokeRect(button.x+2,button.y+2,button.w-4,button.h-4);}
      if(button.swatch!==undefined){context.fillStyle="#"+button.swatch.toString(16).padStart(6,"0");context.fillRect(button.x+10,button.y+(button.h-30)/2,29,30);}
      const middle = button.y + button.h / 2;
      // Colour samples are physical swatches, separate from the text atlas.
      context.fillStyle = button.disabled ? "#a7b0bd" : "#fff";
      context.font = "bold 28px sans-serif";
      context.textAlign = "center";
      const inset = button.swatch === undefined ? 0 : 38;
      context.fillText(button.label, button.x + (button.w + inset) * 0.5, middle + 9, button.w - 18 - inset);
      context.textAlign = "left";
    }
    context.fillStyle = "#e4eaf2";
    context.font = "27px sans-serif";
    if(layout.radial){context.textAlign="center";context.fillText(layout.note,layout.width/2,layout.height-33,240);context.textAlign="left";}
    else context.fillText(layout.note, 20, layout.height - 23, layout.width - 40);
    texture.needsUpdate = true;drawn=key;return true;
  }
  function showAim(aim: Aim | null, origin: PlanPoint | null) {
    const marker = aim?.marker ?? origin;
    const position=aim?.dimensionPosition;
    const text = (position||marker) && aim?.line && aim.valid !== false &&
      (/\bmm\b/.test(aim.hint)||aim.hint.includes("°")) ? aim.hint : "";
    dimensionSprite.visible = !!text;
    if (text) {
      if(position)dimensionSprite.position.copy(position);
      else if(marker)dimensionSprite.position.set(marker[0], 0.38, marker[1]);
      if (text !== lastDimension && dimensionContext) {
        lastDimension = text;
        dimensionContext.clearRect(0, 0, 640, 96);
        dimensionContext.fillStyle = "rgba(12, 31, 38, .96)";
        dimensionContext.fillRect(0, 0, 640, 96);
        dimensionContext.fillStyle = "#b2fff0";
        dimensionContext.font = "bold 32px sans-serif";
        dimensionContext.textAlign = "center";
        dimensionContext.textBaseline = "middle";
        dimensionContext.fillText(text, 320, 48, 610);
        dimensionTexture.needsUpdate = true;
      }
    }
    mark.visible = !!marker;
    if (marker) {
      mark.position.set(marker[0], 0.027, marker[1]);
      mark.material.color.setHex(aim?.valid === false ? 0xffab78 : 0x71f7dc);
    }
    outline.visible = !!aim?.line;
    if (aim?.line) {
      let changed=geometry.drawRange.count!==aim.line.length;
      aim.line.forEach((point,i)=>{
        if(positions.getX(i)!==Math.fround(point.x)||positions.getY(i)!==Math.fround(point.y)||positions.getZ(i)!==Math.fround(point.z)){
          positions.setXYZ(i,point.x,point.y,point.z);
          changed=true;
        }
      });
      if(changed){
        positions.needsUpdate=true;
        geometry.setDrawRange(0,aim.line.length);
      }
      outline.material.color.setHex(aim.valid === false ? 0xffab78 : 0x71f7dc);
    }
  }
  return { positionMenu, positionContextMenu, positionHandMenu, sizeMenu, menuHit, drawMenu, showAim, showWallGhost,
    showMenu: () => { menu.visible = true; },
    hideMenu: () => { menu.visible = false;menuHighlight.visible=false; },
    dispose: () => { texture.dispose(); dimensionTexture.dispose(); dimensionMaterial.dispose();hoverGeometry.dispose();hoverMaterial.dispose(); } };
}
