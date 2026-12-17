import {updateFixtureMicroDetail} from "./fixtureMicroDetail.ts";
import {createPhotoFurnitureInstances} from "./photoFurnitureInstances.ts";
import {createRoomReflectionLighting} from "./roomReflectionLighting.ts";
import {batchStaticFixtureParts} from "./fixtureDrawBatch.ts";
import {createPhotographicFurniture,furnitureAssetId} from "./photographicFurniture.ts";
import * as THREE from "three";
import { nearestRoofEdge } from "./roofComponents.ts";
import type { RoofEdge } from "./roofComponents.ts";
import { roofComponentMesh } from "./roofComponentGeometry.ts";
import { showConstructionSurface } from "./constructionStages.ts";
import type { ConstructionStage } from "./constructionStages.ts";
import {itemLayerVisible,EMPTY_LAYERS} from "./constructionLayers.ts";
import type {LayerOverrides} from "./constructionLayers.ts";
import type { CeilingDraft } from "./buildPlacement.ts";
import { openingFits, planLength } from "./buildPlacement.ts";
import type { PlanPoint, WallVisual } from "./buildPlacement.ts";
import { getCatalogueItem,ITEM_CATALOGUE } from "./itemCatalogue.ts";
import type {FinishContext} from "./contextFinishes.ts";
import type { CatalogueItem, ItemTarget, ItemVisual } from "./itemCatalogue.ts";
import { makeItemHostId, openingFitMessage, openingHostId, timberFitsWall, splashbackFitsWall, worktopId } from "./itemPlacement.ts";
import type { ItemHit, OpeningSize, PlacedItem, Vector, WallSection } from "./itemPlacement.ts";
import { createCatalogueFixture,toggleCabinetFront } from "./catalogueFixtures.ts";
import {createFixtureContactShadows} from "./fixtureContactShadows.ts";
import {applyMaterialDetailBudget,ownedDetailTextures} from "./materialQuality.ts";
import { finishMesh, trimRun } from "./catalogueGeometry.ts";
import {architraveMitres} from "./architraveMitres.ts";
import {skirtingEndCuts,applySkirtingCuts} from "./skirtingMitres.ts";
import type {WallCornerJoins} from "./wallCornerJoin.ts";
import { createEntryAssembly, createTimberSection } from "./exteriorGeometry.ts";
import { createDesignAssembly, createOpeningStyle,toggleOpeningPanel } from "./extensionGeometry.ts";
import { SITE_HOST_ID } from "./itemPlacement.ts";
import {wallAssembly} from "./wallProfiles.ts";
import {applyMicroDetailShadowPolicy,isSharedGeometry,isSharedMaterial,isSharedTexture} from "./renderPerformancePool.ts";

type WallRun = WallSection & { gaps: [number, number][] };
type Opening = { start: PlanPoint; end: PlanPoint; bottom: number; top: number; size: OpeningSize;
  reviewLeaf?: THREE.Mesh;reviewWindowParts?:THREE.Mesh[];glassFinish?:"clear"|"tinted"|"frosted";frameColor?:number;localOpening?:{proposalId:string;openingId:string} };
type OpeningFinish = Extract<ItemVisual, { kind: "surface" }>;
export type CatalogueHost = {
  id: string;
  target: ItemTarget;
  mesh: THREE.Mesh;
  component?:{id:string;label:string;selectionOnly:boolean};
  run?: WallRun;
  opening?: Opening;
  roofEdges?: RoofEdge[];
  ceilingDraft?: CeilingDraft;
  halfThickness?:number;
  cornerJoins?:WallCornerJoins;
  finishFaces?:{left:THREE.Mesh;right:THREE.Mesh};
};

export function catalogueWallHost(id: string, mesh: THREE.Mesh, start: PlanPoint, end: PlanPoint, heightM: number): CatalogueHost {
  return { id: makeItemHostId("wall", id), target: "wall", mesh, run: { start, end, heightM, gaps: [], apertures: [] } };
}

function xy(point: PlanPoint, y = 0) {
  return new THREE.Vector3(point[0], y, point[1]);
}

export function draftCatalogueHosts(wall: WallVisual, group: THREE.Group,cornerJoins?:WallCornerJoins): CatalogueHost[] {
  const hosts: CatalogueHost[] = [];
  const face = group.children.find(child=>child.userData.catalogueMountFace) ?? group.children.find(child => child.userData.catalogueWallFace);
  const floorGaps: [number, number][] = [];
  const apertures: WallSection["apertures"] = [];
  const leaves = new Map(group.children.flatMap(child => child instanceof THREE.Mesh &&
    typeof child.userData.catalogueDoorLeaf === "string"
    ? [[child.userData.catalogueDoorLeaf as string, child] as const] : []));
  const start = xy(wall.start), end = xy(wall.end);
  const tangent = end.clone().sub(start).normalize();
  const openings = (wall.openings ?? []).filter(opening => openingFits(wall, opening))
    .sort((a, b) => a.offsetM - b.offsetM);
  let lastEnd = 0;
  for (const opening of openings) {
    if (opening.offsetM < lastEnd - 0.000001) continue;
    lastEnd = opening.offsetM + opening.widthM;
    const bottom = opening.sillHeightM, top = bottom + opening.heightM;
    apertures.push({ from: opening.offsetM, to: lastEnd, bottom, top });
    if (bottom < 0.001) floorGaps.push([opening.offsetM, lastEnd]);
    const a = start.clone().addScaledVector(tangent, opening.offsetM);
    const b = start.clone().addScaledVector(tangent, lastEnd);
    const outline: Opening = { start: [a.x, a.z], end: [b.x, b.z], bottom, top,
      size: { widthM: opening.widthM, heightM: opening.heightM, door: opening.openingKind === "door",
         window: opening.openingKind === "window" },
      reviewLeaf: leaves.get(opening.openingId),glassFinish:opening.glassFinish,frameColor:opening.frameColor,
      localOpening:{proposalId:wall.proposalId,openingId:opening.openingId},
      reviewWindowParts:opening.openingKind==="window"?group.children.filter((part):part is THREE.Mesh=>part instanceof THREE.Mesh&&part.userData.openingComponent?.openingId===opening.openingId&&["frame","glass"].includes(part.userData.openingComponent.part)):undefined };
    const points = [xy(outline.start, bottom), xy(outline.end, bottom), xy(outline.end, top),
      xy(outline.start, bottom), xy(outline.end, top), xy(outline.start, top)];
    const geometry = new THREE.BufferGeometry().setFromPoints(points);
    geometry.computeVertexNormals();
    const mesh = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ side: THREE.DoubleSide, visible: false }));
    group.add(mesh);
    const openingId=openingHostId(wall.proposalId, opening.openingId);
    hosts.push({ id: openingId, target: "opening", mesh, opening: outline });
    let componentIndex=0;
    group.traverse(part=>{const tag=part.userData.openingComponent;if(!(part instanceof THREE.Mesh)||tag?.openingId!==opening.openingId)return;const id="opening-component:"+JSON.stringify([wall.proposalId,opening.openingId,tag.part,componentIndex++]);hosts.push({id,target:"opening",mesh:part,opening:outline,component:{id,label:tag.part==="frame"?(outline.size.door?"Door frame":"Window frame"):tag.part==="glass"?"Window glass":tag.part==="jamb-left"?"Jamb - left face":tag.part==="jamb-right"?"Jamb - right face":tag.part==="architrave-left"?"Architrave - left face":tag.part==="architrave-right"?"Architrave - right face":"Door hardware",selectionOnly:true}});});
  }
  if (face instanceof THREE.Mesh) {
    const left=group.children.find(c=>c.userData.draftFinishFace==="left"),right=group.children.find(c=>c.userData.draftFinishFace==="right");
    const finishFaces=left instanceof THREE.Mesh&&right instanceof THREE.Mesh?{left,right}:undefined;
    hosts.push({ id: makeItemHostId("draft-wall", wall.proposalId), target: "wall", mesh: face, finishFaces,cornerJoins,halfThickness:wallAssembly(wall.assembly).thicknessMm/2000,
      run: { start: wall.start, end: wall.end, heightM: wall.heightM, gaps: floorGaps, apertures } });
  }
  return hosts;
}

export function draftSiteHost(scene: THREE.Scene): CatalogueHost {
  const geometry = new THREE.PlaneGeometry(20000, 20000).rotateX(-Math.PI / 2).translate(0, -0.025, 0);
  const mesh = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ visible: false }));
  scene.add(mesh);
  return { id: SITE_HOST_ID, target: "site", mesh };
}

/** Only the built-in demo asks for these planes. They cannot become evidence or teleport targets. */
export function demoCatalogueHosts(scene: THREE.Scene): CatalogueHost[] {
  const hosts: CatalogueHost[] = [];
  for (const [room, from, to] of [["west", 0, 4], ["east", 4, 9]] as const) {
    for (const target of ["floor", "ceiling"] as const) {
      const floor = target === "floor";
      const plane = new THREE.PlaneGeometry(to - from, 7)
        .rotateX(floor ? -Math.PI / 2 : Math.PI / 2)
        .translate((to + from) * 0.5, floor ? 0 : 2.4, 3.5);
      const mesh = new THREE.Mesh(plane, new THREE.MeshStandardMaterial({
        color: floor ? 0xb9a78d : 0xd7d3c7, roughness: 0.89,
      }));
      mesh.receiveShadow = true;
      scene.add(mesh);
      hosts.push({ id: makeItemHostId(target, "demo-" + room), target, mesh });
    }
  }
  return hosts;
}

function trimMount(host: CatalogueHost, item: CatalogueItem, normal: THREE.Vector3) {
  const group = new THREE.Group();
  const spec = item.visual;
  if (spec.kind !== "trim") return group;
  const vertical = new THREE.Vector3(0, 1, 0);
  if (host.run) {
    const { start, end, gaps } = host.run;
    const length = planLength(start, end);
    const origin = xy(start);
    const along = xy(end).sub(origin).normalize();
    const at = (distance: number) => origin.clone().addScaledVector(along, distance);
    const cuts=host.halfThickness?skirtingEndCuts(start,end,host.halfThickness,normal,host.cornerJoins):null;
    const segment=(from:number,to:number)=>{const a=at(from),b=at(to),mesh=trimRun(a,b,vertical,normal,spec);if(!mesh)return;applySkirtingCuts(mesh,a,b,normal,spec.depthM,cuts,from===0,to===length);group.add(mesh);};
    let left = 0;
    for (const [from, until] of gaps) {
      segment(left,from);
      left = until;
    }
    segment(left,length);
  }
  if (host.opening) {
    const { start, end, bottom, top } = host.opening;
    const left = xy(start, top), right = xy(end, top);
    const mitres=architraveMitres(left,right,bottom,normal,spec);
    group.add(...mitres.children.slice());
  }
  return group;
}

function dispose(root: THREE.Object3D) {
  const geometries = new Set<THREE.BufferGeometry>();
  const materials = new Set<THREE.Material>();
  const textures = new Set<THREE.Texture>();
  root.traverse(object => {
    if (!(object instanceof THREE.Mesh)||object.userData.sharedFurnitureAsset) return;
    if (!isSharedGeometry(object.geometry)) geometries.add(object.geometry);
    const faces = Array.isArray(object.material) ? object.material : [object.material];
    for (const material of faces) if (!isSharedMaterial(material)) materials.add(material);
  });
  for(const geometry of geometries)geometry.dispose();
  for (const material of materials) {
    if (material instanceof THREE.MeshStandardMaterial) for(const texture of ownedDetailTextures(material))if(texture&&!isSharedTexture(texture))textures.add(texture);
    material.dispose();
  }
  for(const texture of textures)texture.dispose();
}

/** Keep a room finish above its parent slab finish, regardless of the
 * direction from which it was selected. No change to the quantity geometry. */
export function localFloorFinishLift(hostId:string):number {
  return hostId.startsWith("draft-room-floor:") ? .002 : .0008;
}
export function preferRoomFloor<T extends {distance:number;hostId:string}>(hits:readonly T[]):T|undefined {
  const first=hits[0];
  if(!first?.hostId.startsWith("draft-floor:"))return first;
  return hits.find(h=>h.hostId.startsWith("draft-room-floor:")&&Math.abs(h.distance-first.distance)<=.012)??first;
}

function surfaceKey(entry: PlacedItem) {
  return JSON.stringify([entry.hostId, entry.target === "wall" || entry.target === "opening" ? entry.side : 1]);
}

import {MAX_PREVIEW_LIGHTS,nearestPreviewLights,previewLightingRole,previewBeam} from "./lightingPreview.ts";

export function createCatalogueScene(scene: THREE.Scene,ktx2?:import("three/addons/loaders/KTX2Loader.js").KTX2Loader) {
  const mounts: THREE.Object3D[] = [];
  const photoFurniture=createPhotographicFurniture(ktx2);let furnitureDetail=true;
  const photoInstances=createPhotoFurnitureInstances(scene),roomReflections=createRoomReflectionLighting();let fixtureRevision=0,motionRevision=0;let countsRevision=-1,cachedCounts={photos:0,saved:0};
  function renderCounts(){if(countsRevision!==fixtureRevision){countsRevision=fixtureRevision;cachedCounts={photos:mounts.filter(m=>!!m.userData.photographicFurniture).length,saved:mounts.reduce((n,m)=>n+(m.userData.savedDraws??0),0)};}return cachedCounts;}
  const contactShadows = createFixtureContactShadows(scene);
  const mountedEntries=new Map<THREE.Object3D,PlacedItem>();
  const previewFixtures: {id:string;node:THREE.Object3D;shape:string}[]=[];
  const previewSwitches: THREE.Object3D[]=[];
  const previewPool=Array.from({length:MAX_PREVIEW_LIGHTS},()=>{
    const light=new THREE.SpotLight(0xffe5c4,0,6,Math.PI/4,.7,2);light.castShadow=false;scene.add(light,light.target);return light;
  });
  const previewPoint=new THREE.Vector3(),previewDirection=new THREE.Vector3(),previewRotation=new THREE.Quaternion();
  function visibleInScene(node:THREE.Object3D){for(let p:THREE.Object3D|null=node;p;p=p.parent)if(!p.visible)return false;return !!node.parent;}
  function updatePreviewLights(enabled:boolean,eye:THREE.Vector3){
    const fixtures=enabled?previewFixtures.filter(f=>visibleInScene(f.node)).map(f=>{f.node.getWorldPosition(previewPoint);return {...f,position:previewPoint.toArray()};}):[];
    const nearest=nearestPreviewLights(fixtures,eye.toArray());
    previewPool.forEach((light,i)=>{const f=nearest[i];if(!f){light.intensity=0;return;}const beam=previewBeam(f.shape);f.node.getWorldQuaternion(previewRotation);previewDirection.set(0,0,1).applyQuaternion(previewRotation).normalize();light.position.set(...f.position).addScaledVector(previewDirection,.065);light.target.position.copy(light.position).add(previewDirection);light.target.updateMatrixWorld(true);light.color.setHex(beam.color);light.intensity=beam.candela;light.angle=beam.angle;light.penumbra=beam.penumbra;light.distance=beam.range;});
  }
  function previewSwitchDistance(ray:THREE.Raycaster){
    const hit=ray.intersectObjects(previewSwitches.filter(visibleInScene),true)[0];return hit?.distance??Infinity;
  }
  const coveredLeaves = new Map<THREE.Mesh, boolean>();
  const hosts = new Map<THREE.Object3D, CatalogueHost>();
  const hostById=new Map<string,CatalogueHost>();
  let lastAimHost:CatalogueHost|null=null;
  let lastAimKey="";
  let meshes: THREE.Object3D[] = [];
  let sourceKey: readonly CatalogueHost[] | null = null;
  let draftKey: readonly CatalogueHost[] | null = null;
  let itemKey: readonly PlacedItem[] | null = null;
  let stageKey: ConstructionStage = "finished";
  let layersKey:LayerOverrides=EMPTY_LAYERS;
  let cutawayKey=false;
  const marker = new THREE.Mesh(new THREE.RingGeometry(0.036, 0.047, 22),
    new THREE.MeshBasicMaterial({ color: 0x78ffe1, side: THREE.DoubleSide, depthWrite: false }));
  marker.visible = false;
  scene.add(marker);
  const up = new THREE.Vector3(0, 1, 0);
  const front = new THREE.Vector3(0, 0, 1);

  function clear() {
    roomReflections.reset();photoInstances.clear();fixtureRevision++;
    for (const [leaf, visible] of coveredLeaves) leaf.visible = visible;
    coveredLeaves.clear();
    for (const root of mounts) root.removeFromParent();
    for (const root of mounts) dispose(root);
    mounts.length = 0;mountedEntries.clear();previewFixtures.length=0;previewSwitches.length=0;
    contactShadows.clear();
    for(const light of previewPool)light.intensity=0;
    hosts.clear();hostById.clear();lastAimHost=null;lastAimKey="";
    marker.visible=false;delete marker.userData.host;componentOutline.visible=false;componentOutline.setFromObject(emptyOutlineTarget);
    meshes = [];
    sourceKey = draftKey = itemKey = null;
  }

  /** Strict fast path: independent wall/floor/ceiling finish edits only.
   * Geometry, worktop children, openings, other construction stages and lining
   * precedence remain on the original full rebuild path. */
  function updateSurfaceFinishes(previous:readonly PlacedItem[],next:readonly PlacedItem[],stage:ConstructionStage,layers:LayerOverrides,cutaway:boolean){
    if(stage!=="finished"||cutaway)return false;
    const before=new Map(previous.map(p=>[p.id,p])),after=new Map(next.map(p=>[p.id,p]));
    const same=(a:PlacedItem,b:PlacedItem|undefined)=>!!b&&(a===b||JSON.stringify(a)===JSON.stringify(b));
    const removed=previous.filter(p=>!same(p,after.get(p.id))),added=next.filter(p=>!same(p,before.get(p.id)));
    if(!removed.length&&!added.length)return true;
    const changed=[...removed,...added];
    const independent=(p:PlacedItem)=>{const i=getCatalogueItem(p.itemId);return i?.visual.kind==="surface"&&i.visual.slot==="finish"&&["wall","floor","ceiling"].includes(p.target)&&itemLayerVisible(stage,i,layers);};
    if(!changed.every(independent))return false;
    const keys=new Set(changed.map(surfaceKey));
    if([...previous,...next].some(p=>keys.has(surfaceKey(p))&&(()=>{const v=getCatalogueItem(p.itemId)?.visual;return v?.kind==="surface"&&v.slot==="lining";})()))return false;
    const byId=new Map([...hosts.values()].map(h=>[h.id,h]));
    const pending:{placement:PlacedItem;node:THREE.Mesh;host:CatalogueHost}[]=[];
    // Prepare first; if a host is missing, fall back without mutating existing mounts.
    for(const p of added){
      const host=byId.get(p.hostId),item=getCatalogueItem(p.itemId);
      if(!host||host.target!==p.target||item?.visual.kind!=="surface"){for(const a of pending)dispose(a.node);return false;}
      const normal=new THREE.Vector3(...p.normal);
      const face=host.finishFaces&&host.run?((host.run.end[0]-host.run.start[0])*normal.z-(host.run.end[1]-host.run.start[1])*normal.x>0?host.finishFaces.left:host.finishFaces.right):null;
      const node=finishMesh(face??host.mesh,item.visual,host.target,normal,face?1:p.side,item.id.startsWith("substrates-exterior-plywood-")?"plywood":item.id.startsWith("substrates-precast-concrete-")?"concrete":item.id.startsWith("facades-smooth-exterior-render-")?"plaster":undefined);
      if(face)node.position.set(0,0,0);
      if(host.target==="floor"&&host.id.startsWith("draft-"))node.position.set(0,localFloorFinishLift(host.id),0);
      if(host.target==="wall"&&host.halfThickness&&!face)node.position.addScaledVector(normal,host.halfThickness);
      pending.push({placement:p,node,host});
    }
    const oldIds=new Set(removed.map(p=>p.id));
    for(let i=mounts.length-1;i>=0;i--){const node=mounts[i],entry=mountedEntries.get(node);if(entry&&oldIds.has(entry.id)){node.removeFromParent();dispose(node);mountedEntries.delete(node);mounts.splice(i,1);}}
    for(const {placement,node,host} of pending){host.mesh.add(node);node.updateWorldMatrix(true,true);mounts.push(node);mountedEntries.set(node,placement);}
    return true;
  }

  function sync(source: readonly CatalogueHost[], drafts: readonly CatalogueHost[], items: readonly PlacedItem[],
    stage: ConstructionStage = "finished",layers:LayerOverrides=EMPTY_LAYERS,cutaway=false) {
    if (sourceKey === source && draftKey === drafts && itemKey === items && stageKey === stage&&layersKey===layers&&cutawayKey===cutaway) return;
    if(sourceKey===source&&draftKey===drafts&&itemKey&&stageKey===stage&&layersKey===layers&&cutawayKey===cutaway&&updateSurfaceFinishes(itemKey,items,stage,layers,cutaway)){itemKey=items;return;}
    clear();
    sourceKey = source;
    draftKey = drafts;
    itemKey = items;
    stageKey = stage;layersKey=layers;cutawayKey=cutaway;
    items = items.filter(placement => {
      const item = getCatalogueItem(placement.itemId);
      return !!item && itemLayerVisible(stage,item,layers)&&!(cutaway&&(placement.target==="roof"||placement.target==="ceiling"));
    });
    const byId = new Map<string, CatalogueHost>();
    function addHost(host: CatalogueHost) {
      hosts.set(host.mesh, host);hostById.set(host.id,host);
      byId.set(host.id, host);
    }
    for (const host of [...source, ...drafts]) addHost(host);
    const visibleFinishes = new Set(items.filter(placement => {
      const visual = getCatalogueItem(placement.itemId)?.visual;
      return visual?.kind === "surface" && visual.slot === "finish";
    }).map(surfaceKey));
    const designedDoors = new Set<string>();
    const doorFinishes = new Map<string, OpeningFinish>();
    for (const placement of items) {
      const item = getCatalogueItem(placement.itemId);
      const opening = byId.get(placement.hostId)?.opening;
      if (!item || !opening || openingFitMessage(item, opening.size)) continue;
      if (item.visual.kind === "entry" || (item.visual.kind === "opening-style" && item.visual.type === "door"))
        designedDoors.add(placement.hostId);
      if (item.group === "doors" && item.visual.kind === "surface") doorFinishes.set(surfaceKey(placement), item.visual);
    }
    for (const placement of items) {
      const item = getCatalogueItem(placement.itemId);
      const host = byId.get(placement.hostId);
      if (!item || !host || host.target !== placement.target) continue;
      const normal = new THREE.Vector3(...placement.normal);
      const point = new THREE.Vector3(...placement.point);
      const { visual } = item;
      if (host.target === "opening" && openingFitMessage(item, host.opening?.size)) continue;
      let node: THREE.Object3D;
      let actualFinishFace=false;
      if (visual.kind === "roof-component") {
        const edge = host.roofEdges?.find(row => row.key === placement.roofEdgeKey);
        if (!edge) continue;
        node = roofComponentMesh(edge, visual);
      } else if (visual.kind === "surface") {
        if (item.group === "doors" && designedDoors.has(host.id)) continue;
        if (visual.slot === "lining" && visibleFinishes.has(surfaceKey(placement))) continue;
        const face=host.finishFaces&&host.run?((host.run.end[0]-host.run.start[0])*normal.z-(host.run.end[1]-host.run.start[1])*normal.x>0?host.finishFaces.left:host.finishFaces.right):null;
        actualFinishFace=!!face;
        node = finishMesh(face??host.mesh, visual, host.target, normal, face?1:placement.side,item.id.startsWith("substrates-exterior-plywood-")?"plywood":item.id.startsWith("substrates-precast-concrete-")?"concrete":item.id.startsWith("facades-smooth-exterior-render-")?"plaster":undefined);
        if(face)node.position.set(0,0,0);
        if(host.target==="floor"&&host.id.startsWith("draft-"))node.position.set(0,localFloorFinishLift(host.id),0);
      } else if (visual.kind === "trim") {
        node = trimMount(host, item, normal);
      } else if (visual.kind === "entry" || visual.kind === "opening-style") {
        const opening = host.opening;
        if (!opening) continue;
        const { widthM, heightM } = opening.size;
        const entryFront = xy(opening.end).sub(xy(opening.start)).normalize()
          .cross(up).multiplyScalar(placement.side);
        const frontFinish = doorFinishes.get(surfaceKey(placement));
        const rearFinish = doorFinishes.get(surfaceKey({ ...placement, side: placement.side === 1 ? -1 : 1 }));
        const assembly = visual.kind === "entry" ? createEntryAssembly(visual, widthM, heightM, frontFinish, rearFinish) :
          createOpeningStyle(visual, widthM, heightM, visual.type === "door" ? frontFinish?.color : visual.type==="window"?opening.frameColor:undefined,opening.glassFinish);
        assembly.position.copy(xy(opening.start, opening.bottom).lerp(xy(opening.end, opening.bottom), 0.5));
        assembly.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(
          up.clone().cross(entryFront), up, entryFront,
        ));
        if (opening.reviewLeaf&&visual.kind!=="opening-style"||opening.reviewLeaf&&visual.kind==="opening-style"&&visual.type==="door") {
          const leaf=opening.reviewLeaf;if(!coveredLeaves.has(leaf))coveredLeaves.set(leaf,leaf.visible);leaf.visible=false;
        }
        if(visual.kind==="opening-style"&&visual.type==="window"){
          for(const part of opening.reviewWindowParts??[]){if(!coveredLeaves.has(part))coveredLeaves.set(part,part.visible);part.visible=false;}
          // Bind each visible moving pane to the same exact local opening. Do not
          // attach new geometry to source windows or silently redirect a selection.
          if(opening.localOpening){const {proposalId,openingId}=opening.localOpening;let index=0;
            assembly.traverse(part=>{if(!(part instanceof THREE.Mesh)||!(part.material instanceof THREE.MeshStandardMaterial)||!part.material.userData.architecturalGlazing)return;
              const id="opening-component:"+JSON.stringify([proposalId,openingId,"glass","styled",index++]);
              addHost({id,target:"opening",mesh:part,opening,component:{id,label:"Window glass",selectionOnly:true}});
            });
          }
        }
        node = assembly;
      } else if (visual.kind === "timber") {
        if (!timberFitsWall(visual, placement.point, placement.turn, host.run)) continue;
        const section = createTimberSection(visual);
        const axis = visual.mount === "post" ? up : front;
        section.quaternion.setFromUnitVectors(axis, normal);
        section.quaternion.multiply(new THREE.Quaternion().setFromAxisAngle(axis, placement.turn * Math.PI / 2));
        section.position.copy(point).addScaledVector(normal, 0.001);
        node = section;
      } else if (visual.kind === "design-assembly") {
        node = createDesignAssembly(visual);
        if (host.target === "wall") {
          // Flyovers project out from the selected wall face and travel with that wall.
          node.position.set(point.x, 0, point.z).addScaledVector(normal, visual.depthM / 2);
          node.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(up.clone().cross(normal), up, normal));
        } else {
          node.position.copy(point).addScaledVector(normal, 0.002);
          node.quaternion.setFromUnitVectors(up, normal);
          node.quaternion.multiply(new THREE.Quaternion().setFromAxisAngle(up, placement.turn * Math.PI / 2));
        }
      } else {
        const { group, worktop } = createCatalogueFixture(visual.kind==="fixture"&&placement.fixtureSize?{...visual,...placement.fixtureSize}:visual, host.target,placement.cabinet);
        group.position.set(...placement.point).addScaledVector(normal, 0.001);
        const useUp = host.target === "floor" || host.target === "worktop";
        group.quaternion.setFromUnitVectors(useUp ? up : front, normal);
        group.quaternion.multiply(new THREE.Quaternion().setFromAxisAngle(useUp ? up : front, (placement.rotationDeg??placement.turn*90)*Math.PI/180));
        if(visual.kind==="fixture"&&!furnitureAssetId(placement.itemId)&&!["shower-screen","shower-recess","shower-corner"].includes(visual.shape)){
          group.userData.savedDraws=batchStaticFixtureParts(group,worktop);
        }
        if (worktop) addHost({ id: worktopId(placement.id), target: "worktop", mesh: worktop });
        applyMicroDetailShadowPolicy(group);
        node = group;
      }
      // Stored wall anchors remain on the design centreline. Mount to the selected physical face.
      if(host.target==="wall"&&host.halfThickness&&!actualFinishFace)node.position.addScaledVector(normal,host.halfThickness);
      // A local leaf finish must follow its swing/slide/overhead transform.
      const parent=visual.kind==="surface"&&item.group==="doors"&&host.opening?.reviewLeaf&&!designedDoors.has(host.id)?host.opening.reviewLeaf:host.mesh;
      if(parent.userData.nominalDoorSlab&&visual.kind==="surface")node.position.addScaledVector(normal,.019);
      parent.add(node);
      node.updateWorldMatrix(true, true);
      mounts.push(node);mountedEntries.set(node,placement);
      if(node instanceof THREE.Group&&host.target==="floor"&&visual.kind==="fixture"&&furnitureAssetId(placement.itemId)){
        const group=node,size=placement.fixtureSize??visual;
        void photoFurniture.attach(group,placement,size,()=>mountedEntries.get(group)===placement&&!!group.parent,dispose,()=>furnitureDetail).then(()=>{photoInstances.invalidate();fixtureRevision++;});
      }
      if (host.target === "floor" && visual.kind === "fixture" && normal.y >= 0.999&&!["shower-screen","shower-recess","shower-corner"].includes(visual.shape)) {
        const size = placement.cabinet ?? placement.fixtureSize ?? visual;
        contactShadows.add(node,size.widthM,size.depthM);
      }
      const lightingRole=previewLightingRole(item);
      if(lightingRole==="light"&&visual.kind==="fixture")previewFixtures.push({id:placement.id,node,shape:visual.shape});
      if(lightingRole==="switch")previewSwitches.push(node);
    }
    // Approximate ambient occlusion only on actual local floor surfaces and solid wall runs.
    if(stage==="finished"){
      const floorHosts=drafts.filter(h=>h.target==="floor"&&h.id.startsWith("draft-floor:")).map(h=>h.mesh);
      for(const host of drafts)if(host.target==="wall"&&host.run&&host.id.startsWith("draft-wall:"))contactShadows.addWallRun(host.run.start,host.run.end,host.halfThickness??0,host.run.gaps,floorHosts);
    }
    meshes = [...hosts.keys()];
  }

  function candidate(raycaster: THREE.Raycaster, item: CatalogueItem, turn = 0, selectedHit?:THREE.Intersection): { hit: ItemHit | null; reason?: string } {
    let intersections=selectedHit?[selectedHit]:raycaster.intersectObjects(meshes, false);
    if(!selectedHit&&item.group==="floors"){
      const preferred=preferRoomFloor(intersections.map(hit=>({hit,distance:hit.distance,hostId:hosts.get(hit.object)?.id??""})));
      if(preferred&&preferred.hit!==intersections[0])intersections=[preferred.hit,...intersections.filter(hit=>hit!==preferred.hit)];
    }
    for (const hit of intersections) {
      const host = hosts.get(hit.object);
      if (!host || !hit.face || host.component?.selectionOnly) continue;
      if(host.id.startsWith("draft-room-floor:")&&item.visual.kind!=="surface")continue;
      // Keep floor and interior placement available under roof finishes and behind opening targets.
      if ((host.target === "opening" || host.target === "roof" || host.target === "site" ||
          (host.target === "ceiling" && !showConstructionSurface(stageKey, "ceiling")) ||
          item.targets.includes("site")) && !item.targets.includes(host.target)) continue;
      if (!item.targets.includes(host.target)) return { hit: null };
      if (host.target === "opening") {
        const reason = openingFitMessage(item, host.opening?.size);
        if (reason) return { hit: null, reason };
      }
      const local = host.mesh.worldToLocal(hit.point.clone());
      if (item.visual.kind === "timber" && !timberFitsWall(item.visual, local.toArray() as Vector, turn, host.run)) {
        return { hit: null, reason: "Move the timber clear of the wall edge or opening, or rotate it." };
      }
      if(item.visual.kind==="fixture"&&item.visual.shape==="splashback"&&(!host.id.startsWith("draft-wall:")||!splashbackFitsWall(item.visual,local.toArray() as Vector,turn,host.run)))return {hit:null,reason:"Keep the entire splashback inside one local wall face and clear of openings."};
      const normal = hit.face.normal.clone().normalize();
      const worldNormal = normal.clone().applyNormalMatrix(new THREE.Matrix3().getNormalMatrix(host.mesh.matrixWorld));
      const side:1|-1 = worldNormal.dot(raycaster.ray.direction) > 0 ? -1 : 1;
      if (host.target === "roof" && worldNormal.y * side <= 0.001) {
        return { hit: null, reason: "Aim at the top of the roof face." };
      }
      if (host.target === "worktop" && (normal.y < 0.9 || side < 0)) return { hit: null };
      const point = local.toArray() as Vector;
      const edge = item.visual.kind === "roof-component"
        ? nearestRoofEdge(host.roofEdges ?? [], item.visual, point) : undefined;
      if (item.visual.kind === "roof-component" && !edge) return { hit: null, reason: "Aim closer to a matching roof edge." };
      const hitValue: ItemHit = { hostId: host.id, target: host.target, point,
        normal: normal.multiplyScalar(side).toArray() as Vector, side, opening: host.opening?.size,
        roofEdgeKey: edge?.key };
      if (host.id.startsWith("draft-wall:") && host.run && !host.opening) {
        const { start, end } = host.run;
        const length = Math.hypot(end[0] - start[0], end[1] - start[1]);
        const along = ((point[0] - start[0]) * (end[0] - start[0]) +
          (point[2] - start[1]) * (end[1] - start[1])) / length;
        hitValue.anchor = { kind: "wall", offsetM: Math.max(0, Math.min(length, along)) };
        // The side key must be relative to the wall tangent, not triangle winding.
        // Opposite physical faces remain independent even on double-sided meshes.
        const facing=hitValue.normal[0]*(end[1]-start[1])-hitValue.normal[2]*(end[0]-start[0]);
        hitValue.side=facing>=0?1:-1;
        hitValue.normal=[(end[1]-start[1])/length*hitValue.side,0,-(end[0]-start[0])/length*hitValue.side];
      }
      if (host.ceilingDraft) {
        const { start, end } = host.ceilingDraft;
        hitValue.anchor = { kind: "ceiling",
          xFraction: THREE.MathUtils.clamp((point[0] - Math.min(start[0], end[0])) / Math.abs(end[0] - start[0]), 0, 1),
          zFraction: THREE.MathUtils.clamp((point[2] - Math.min(start[1], end[1])) / Math.abs(end[1] - start[1]), 0, 1) };
      }
      return { hit: hitValue };
    }
    return { hit: null };
  }

  function contextAt(ray:THREE.Raycaster,maxDistance=4):FinishContext|null{
    // One explicit controller action, never per-frame catalogue traversal.
    const previousFar=ray.far;ray.far=Math.min(previousFar,maxDistance+.10);
    try{
    const hostHits=ray.intersectObjects(meshes.filter(mesh=>visibleInScene(mesh)),false).filter(h=>{
      const host=hosts.get(h.object);
      if(!host||!visibleInScene(h.object))return false;
      if(host.target==="ceiling"||host.target==="roof")return !cutawayKey&&showConstructionSurface(stageKey,host.target);
      if(host.target==="floor")return showConstructionSurface(stageKey,"floor");
      return stageKey!=="slab";
    });
    const picked=ray.intersectObjects(mounts.filter(visibleInScene),true).find(h=>visibleInScene(h.object)&&h.distance<=maxDistance);
    if(picked&&picked.distance<=(hostHits[0]?.distance??Infinity)+.10){
      for(let p:THREE.Object3D|null=picked.object;p;p=p.parent){
        const entry=mountedEntries.get(p);
        if(entry){const componentHost=hosts.get(picked.object);if(componentHost?.component?.selectionOnly&&picked.face){const point=componentHost.mesh.worldToLocal(picked.point.clone()).toArray() as Vector;const normal=picked.face.normal.clone().normalize().toArray() as Vector;return {hit:{hostId:componentHost.id,target:"opening",point,normal,side:1,opening:componentHost.opening?.size},component:componentHost.component,worldPoint:picked.point.toArray() as Vector};}const preferred=preferRoomFloor(hostHits.map(hit=>({distance:hit.distance,hostId:hosts.get(hit.object)!.id,hit})));const firstHost=preferred&&hosts.get(preferred.hit.object);if(entry.target==="floor"&&entry.hostId.startsWith("draft-floor:")&&firstHost?.id.startsWith("draft-room-floor:")&&getCatalogueItem(entry.itemId)?.visual.kind==="surface")break;return {hit:entry,entry,worldPoint:picked.point.toArray() as Vector};}
      }
    }
    const first=preferRoomFloor(hostHits.map(hit=>({distance:hit.distance,hostId:hosts.get(hit.object)!.id,hit})))?.hit;
    if(!first||first.distance>maxDistance)return null;
    const host=hosts.get(first.object)!;
    if(host.component?.selectionOnly&&first.face){const point=host.mesh.worldToLocal(first.point.clone()).toArray() as Vector;const normal=first.face.normal.clone().normalize().toArray() as Vector;return {hit:{hostId:host.id,target:host.target,point,normal,side:1,opening:host.opening?.size},component:host.component,worldPoint:first.point.toArray() as Vector};}
    const probe=ITEM_CATALOGUE.find(i=>i.targets.includes(host.target)&&
      (host.target==="opening"?i.group===(host.opening?.size.door?"doors":"windows"):
        host.target==="wall"||host.target==="ceiling"?i.group==="paint":
        host.target==="floor"?i.group==="floors":host.target==="roof"?i.group==="roofing":host.target==="site"?i.group==="landscaping":i.group==="tapware"));
    if(!probe)return null;
    // Reuse the exact visible intersection chosen above. A second unfiltered
    // raycast can hit a hidden roof or an unrelated host before this surface.
    const result=candidate(ray,probe,0,first);
    return result.hit&&result.hit.hostId===host.id?{hit:result.hit,worldPoint:first.point.toArray() as Vector}:null;
    }finally{ray.far=previousFar;}
  }

  const emptyOutlineTarget=new THREE.Object3D();
  const componentOutline=new THREE.BoxHelper(emptyOutlineTarget,0x16ad83);componentOutline.visible=false;scene.add(componentOutline);
  function aim(hit: ItemHit | null) {
    componentOutline.visible=false;
    marker.visible = false;
    if (!hit) {lastAimHost=null;lastAimKey="";return;}
    const host = hostById.get(hit.hostId);
    if (!host) return;
    if(host.component){if(lastAimHost!==host)componentOutline.setFromObject(host.mesh);componentOutline.visible=true;}
    lastAimHost=host;
    const key=hit.point.join(",")+"|"+hit.normal.join(",");
    if(lastAimKey===key&&marker.userData.host===host){marker.visible=true;return;}
    lastAimKey=key;marker.userData.host=host;
    const normal = new THREE.Vector3(...hit.normal).applyNormalMatrix(new THREE.Matrix3().getNormalMatrix(host.mesh.matrixWorld));
    marker.position.copy(host.mesh.localToWorld(new THREE.Vector3(...hit.point))).addScaledVector(normal, 0.015+(host.halfThickness??0));
    marker.quaternion.setFromUnitVectors(front, normal);
    marker.visible = true;
  }

  function operateCabinet(ray:THREE.Raycaster,maxDistance=4){
    const hit=ray.intersectObjects(mounts.filter(visibleInScene),true).find(h=>visibleInScene(h.object)&&h.distance<=maxDistance);
    if(!hit)return false;
    const barrier=ray.intersectObjects(meshes,false).find(h=>visibleInScene(h.object)&&hosts.get(h.object)?.target==="wall");
    if(barrier&&barrier.distance<hit.distance-.025)return false;
    const changed=toggleCabinetFront(hit.object)||toggleOpeningPanel(hit.object);if(changed)motionRevision++;return changed;
  }
  const groupOutlines=new Map<THREE.Object3D,THREE.BoxHelper>();
  function highlightGroup(itemIds:readonly string[],hostIds:readonly string[]){
    const ids=new Set(itemIds),selected=new Set(hostIds),targets=new Set<THREE.Object3D>();
    for(const root of mounts){const item=mountedEntries.get(root);if(item&&(ids.has(item.id)||selected.has(item.hostId))&&visibleInScene(root))targets.add(root);}
    for(const id of selected){const host=hostById.get(id);if(host&&visibleInScene(host.mesh))targets.add(host.mesh);}
    for(const [target,outline] of groupOutlines)if(!targets.has(target)){scene.remove(outline);outline.dispose();groupOutlines.delete(target);}
    for(const target of targets){let outline=groupOutlines.get(target);if(!outline){outline=new THREE.BoxHelper(target,0x39e6b0);outline.raycast=()=>{};groupOutlines.set(target,outline);scene.add(outline);}else outline.update();}
  }
  function setDetailEnabled(enabled:boolean){furnitureDetail=enabled;for(const root of mounts)applyMaterialDetailBudget(root,enabled);applyMaterialDetailBudget(photoInstances.layer,enabled);}
  return { mountedLightCount:()=>previewFixtures.filter(f=>visibleInScene(f.node)).length, motionRevision:()=>motionRevision,updateMicroDetail:(eye:THREE.Vector3,quality:import("./visualRealism.ts").RenderQuality)=>{updateFixtureMicroDetail(mounts,eye,quality);photoInstances.updateLOD(mounts,eye,quality);},lodTriangleSavings:photoInstances.trianglesSaved,refreshPhotoInstances:()=>photoInstances.refresh(mounts,visibleInScene),
    photoInstanceSavings:photoInstances.saved,
    refreshRoomReflections:(rooms:readonly import("./buildPlacement.ts").CeilingDraft[],walls:readonly import("./buildPlacement.ts").WallVisual[],scope:string,level:string|null,enabled:boolean)=>roomReflections.update(rooms,walls,mounts,scope,level,enabled,fixtureRevision),
    reflectionCounts:roomReflections.counts,
    savedFixtureDraws:()=>renderCounts().saved, photoFurnitureCount:()=>renderCounts().photos, sync, clear, candidate, aim, highlightGroup,contextAt,operateCabinet, updatePreviewLights, previewSwitchDistance, setDetailEnabled,
    setContactShadows: contactShadows.setVisible,
    dispose() { highlightGroup([],[]);clear();photoInstances.dispose();photoFurniture.dispose(); contactShadows.dispose();scene.remove(marker,componentOutline);marker.geometry.dispose();marker.material.dispose();componentOutline.dispose();for(const light of previewPool){scene.remove(light,light.target);light.dispose();} },
  };
}
