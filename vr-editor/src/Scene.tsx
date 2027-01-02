import {mergeGeometries} from "three/addons/utils/BufferGeometryUtils.js";
import {fitArchitecturalShadow,equalRenderInputs} from "./architecturalRenderDetail";
import {FLAG_KINDS,FLAG_REPAIRS,ISSUE_TYPES,ISSUE_LABELS,ISSUE_COLORS,ISSUE_REPAIR,validMarkShape,preferredMark,existingMark,removeFlag,type MarkShape,readReviewFlags,flagRadius,updateFlag,mergeFlags,syncReviewFlags,readRepairDiagnostics,acceptRepairDiagnostic,repairReplayStatus,readHistoricalFlags,type RepairDiagnostic,type IssueType,type FlagKind,type ReviewFlag,type FlagPoint} from "./reviewFlags";
import {startArchitecturalCompression} from "./architecturalAssets.ts";
import {createFinishedCorniceBatch} from "./finishedCorniceBatch";
import {xrQualityWindow,xrQualityLimit,adaptiveRenderQuality,type XrQualityState} from "./visualRealism";
import {bakeFloorDaylight} from "./floorDaylightBake";
import {whiteCeilingPaint,updateCeilingPaintLight} from "./ceilingPaint";
import {wallsPastRoof} from "./wallsPastRoof.ts";
import {closingWallMesh} from "./closingWallVisual";
import {sourceRoomFinishBatches,doorwayFinishes,previewSlabTop,renderSourceRoomFinishes} from "./sourceRoomAppearance";
import {bakeFloorContactLight,type FloorLightmap} from "./floorContactLightmap";
import {validFloorFinishRegions,finishVertices,snapPointInsideBoundary} from "./floorFinishRegions";
import {designLevelIds,localDesignElevations} from "./designStoreys";
import {lowestFloorDrop,wallsFromMainFloor} from "./steppedFloors";
import {localBuildingShell} from "./connectedDraftShell";
import {installSkylights} from "./skylightGeometry";
import {featureBounds,ceilingProfileOffset,placeCeilingFeature,editCeilingFeatureFinish} from "./ceilingFeatures";
import {serviceRouteStudy} from "./serviceRouteStudy";
import type {ServiceConnection} from "./serviceRouteStudy";
import {chooseVisibleObject} from "./objectPickPriority";
import {roomFloorHostId,roomFloorVertices,subdivideFloorRegions} from "./roomFloorRegions";
import {DesktopRenderGovernor,DesktopFrameDemand} from "./visualRealism";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import type { EditorObject, SceneManifest } from "./types";
import { studyColor } from "./finishStudy";
import { safeDrafts } from "./reviewDraft";
import type { DraftHistory, WallDraft } from "./reviewDraft";
import { maxRenderPixelRatio, mayRenderWallFace, shadowMapSize, VISUAL_PRESETS,realismBudget,architecturalShadowExtent,xrFramebufferScaleForMode,indirectEnvironmentIntensity } from "./visualRealism";
import { CoPresenceAvatarLayer, type CoPresenceConfig, type CoPresencePeer, type CoPresenceResponse } from "./vrCoPresence";
import { createStaticArchitectureBatch, freezeStaticMatrices, pruneMicroShadowCasters } from "./vrRenderOptimizer";
import {createMaterialDetailLibrary,physicalUV} from "./materialDetail";
import {createWindowDaylight} from "./windowDaylight.ts";
import {createIndependentSlabs,validSlab,adjustIndependentSlab} from "./independentSlabs";
import {createObjectEditHandles,objectGripModes,beginObjectDrag,beginSlabBodyDrag,objectDelta,adjustedObjectDelta,objectPreview,createObjectDragPreview} from "./objectEditHandles";
import type {ObjectTarget,ObjectDrag} from "./objectEditHandles";
import type {IndependentSlab} from "./independentSlabs";
import {createSiteFence,editGateAt,validFence,fenceLayout} from "./siteFence";
import {slabDragCandidate,NO_SLAB_SNAP} from "./slabEdgeSnap";
import type {FenceSettings,SiteBounds} from "./siteFence";
import {neutralStudioTexture} from "./neutralStudioTexture";
import {RGBELoader} from "three/addons/loaders/RGBELoader.js";
import {architecturalAssetUrl} from "./architecturalAssets";
import type { LightingMood, RenderQuality } from "./visualRealism";
import { createPresentationRoughnessTile, sourceWallUV } from "./surfaceDetail";
import type { SurfaceDetail } from "./surfaceDetail";
import type { SourceSurface } from "./sourceSurfaces";
import {displayWallFinishRegion} from "./sourceWallFinishRegions";
import { activeStart, buildGuide, newPlacementId, rotatedDraftWall,
  translatedDraftWall, validWallLength, viewRelativeNudge, aimOpening, validEditedWall } from "./buildPlacement";
import type { WallAxis, WallRotationPivot } from "./buildPlacement";
import type { BuildAction, BuildHit, BuildSizes, BuildState, WallVisual } from "./buildPlacement";
import { aimBuild, beginDraftGesture, createBuildOverlay, displayCeilingDraft,
  displayWallDraft, draftGesturePreview, magneticDraftWalls, directDraftGesture } from "./buildScene";
import type { DraftGesture, DraftPickKind } from "./buildScene";
import type {NudgeDirection} from "./NudgeCard";
import {roofSpace} from "./roofSpace";
import {turnHead,TURN_SPEED,LOOK_SPEED} from "./desktopHead";
import {createAxisMarkers} from "./axisMarkers";
import type {PlanMarker} from "./axisMarkers";
import {slabPick} from "./slabDrawing";
import {slabCorners,SLAB_SHAPES} from "./independentSlabs";
import type {SlabShape,SlabKind} from "./independentSlabs";
import {createDraftEditHandles,pickDraftEditHandle,createEditTag,activeDraftHandles} from "./draftEditHandles";
import type {HandleShape,DraftGripMode} from "./draftEditHandles";
import { roofEdges } from "./roofComponents";
import { CATALOGUE_DRAG_TYPE, OPENING_DRAG_TYPE, VISIBLE_CONSTRUCTION_STAGES as CONSTRUCTION_STAGES, isLiningStage } from "./constructionStages";
import {setLiningAppearance,LINING_BOARDS,makeShellCeilingLining} from "./constructionLiningVisual";
import {nominalShellFraming} from "./constructionFrameVisual";
import {roofJoinTrim} from "./roofSectionUnion";
import {roofBoardMeshes,roofCappingMeshes,roofDownpipes,roofGutterMeshes,lowerRoofDeck,outsideFloor,surfaceHeightAt,thickenTrim} from "./roofEdgeTrim";
import {ceilingStepLinings} from "./ceilingSteps";
import {roofPresentationParts,roofSkinAndGables,roofFaceComponents,gableComponents,roofComponentMaterial,roofCoveringFinish,setRoofComponentMaterial,adjustRoofDimension,adjustRoofFacePitch,moveVerandahPost,roofComponentKey,DEFAULT_ROOF_OPTIONS,roofPartOptions,validRoofOptions,upsertRoofSection} from "./roofPresentation";
import {junctionBackingMesh} from "./constructionJunctionVisual";
import {wallCornerJoins} from "./wallCornerJoin";
import {corniceContactRuns,corniceMesh} from "./fineConstructionTrim";
import {sourceWallLiningPreview,sourceCeilingLiningPreview} from "./sourceLiningPreview";
import type {LiningBoard} from "./constructionLiningVisual";
import type {AuWindClass} from "./auFramingVisual";
import {colorbondMetalTrimMaterial} from "./photorealMaterials";
import {
  fastShellFingerprint,
  HoverRaycastThrottle,
  recommendedAnisotropy,
  RenderPerfTelemetry,
  safeDisposeGeometry,
  safeDisposeMaterial,
  safeDisposeObjectTree,
  SCRATCH_BOX3,
  SCRATCH_PLANE_Y0,
  SCRATCH_VEC3_A,
  SCRATCH_VEC3_B,
} from "./renderPerformancePool";
import {buildSlabStageDetailVisual, buildWetAreaWaterproofingVisual} from "./wetAreaWaterproofing";
import type { ConstructionStage } from "./constructionStages";
import { getCatalogueItem,ITEM_CATALOGUE } from "./itemCatalogue";
import type {CatalogueGroup} from "./itemCatalogue";
import {contextGroups,contextChoices,initialFinishGroup,refreshFinishContext,activeContextFinish,contextTargetKey,localContextTarget} from "./contextFinishes";
import {HoverToolDwell} from "./hoverToolDwell";
import {applyMaterialDetailBudget} from "./materialQuality";
import type {FinishContext} from "./contextFinishes";
import {roofSurfaceVisual} from "./roofSurfaceVisual";
import {connectedRoofRelief} from "./corrugatedRoofGeometry";
import {createOutdoorEnvironment} from "./outdoorEnvironment";
import type { ControlMode, HistoryAction } from "./editorControls";
import { createFootprintGizmo, footprintGeometry, projectSourceHost, renderFootprintGeometry } from "./footprintScene";
import { footprintHandlePoint, projectCeiling, projectPlacement, projectWall, projectPlan, resizeFromHandle,resizeFromDimensions,footprintWidth,footprintDepth } from "./footprintResize";
import type { FootprintBounds, FootprintHandle, FootprintProjection } from "./footprintResize";
import { catalogueWallHost, createCatalogueScene, demoCatalogueHosts, draftCatalogueHosts, draftSiteHost } from "./catalogueScene";
import type { CatalogueHost } from "./catalogueScene";
import { buildMenuLayout, EMPTY_ITEM_BROWSER, updateItemBrowser } from "./catalogueMenu";
import type { ItemAction, MenuAction, NumericDraftField } from "./catalogueMenu";
import { verifiedSourceWallAnchors } from "./vrDraftSourceSnaps";
import { createVrPlanOverview } from "./vrPlanOverview";
import { showPlanItems } from "./planFittings";
import {planPresentationFrame} from "./planPresentationFrame";
import { standardThumbstick, walkDelta, collisionLimitedStep, snapTurn, navigationOffset, identityNavOffset, composeNavigationOffset, navigationWallFace, flightInput, turnAxis, verticalFlightStep, hoverClearsWalls, flightSpeed, thumbstickPressed, descentFloorLift, groundReturnDelta, inspectionTop, inspectionBounds } from "./vrStationaryNavigation";
import type { NavigationWall, NavOffset } from "./vrStationaryNavigation";
import {doorKey,localNavigationWalls} from "./walkthroughDoors";
import {nextDoorMechanism} from "./localDoorMotion";
import type {LocalDoorMotion} from "./localDoorMotion";
import { budgetHeadline } from "./vrAssemblyStudy";
import { defaultWallAssembly, wallAssembly, wallDimensionText, profileDetails } from "./wallProfiles";
import {chooseWallAim,wallAimWithin,MAGNET_ACQUIRE,nextMagnetDistance,magnetReleaseRadius} from "./wallMagnet";
import type {WallAim,WallTarget} from "./wallMagnet";
import {nextDragGain} from "./editorGestureSettings";
import type {EditorGestureSettings} from "./editorGestureSettings";
import {displayedMenuAction,thumbstickSector,adjacentMenuButton,resolveRectMenuFocus} from "./toolWheelInput";
import {createWallTextureLibrary} from "./wallTextures";
import {layerVisible,editableSurfaceVisible,draftWallLayerVisible,cycleLayer,itemLayerVisible} from "./constructionLayers";
import type {LayerOverrides} from "./constructionLayers";
import type { ImmersiveBudget } from "./vrAssemblyStudy";
import type { CatalogueItem } from "./itemCatalogue";
import { localFloorHostId, ceilingDraftHostId, itemGuide, makeItemHostId,canEditFloorFixture,openingHostId,cabinetOptions } from "./itemPlacement";
import type { ItemHit, PlacedItem } from "./itemPlacement";
import { evaluateSourceFloorTeleport,describeTeleportReason } from "./verifiedTeleport";
import { scopeKey } from "./reviewDraft";
import { safeWallMoves } from "./wallMoveStudy";
import type { MoveMode, WallMoveHistory } from "./wallMoveStudy";
import { PcVrSqueezeTracker, inspectPcVrController, standardSqueezePressed, questBPressed, questBEdge } from "./pcVr2Support";
import type { PcVrControllerInfo, PcVrInputSource } from "./pcVr2Support";
import type { PcVrSessionReport } from "./PcVr2SetupPanel";
import { drawReviewStamp, reviewStamp, safeCaptureSize } from "./reviewCapture";
import {desktopResolutionScale,highResolutionShadowSize,render8kReview} from "./highResolutionGraphics";
import type { CameraView, FocusTarget, InspectionSettings } from "./reviewInspection";
import { sourceWallDimensions } from "./sourceDimensions";
import {reviewDimensions} from "./vrDesignReview";
import type {DraftShell,ShellSettings} from "./connectedDraftShell";
import {reviewOpeningCorners} from "./sourceOpeningReview";

type Props = {
  serviceConnections?:readonly ServiceConnection[];
  manifest: SceneManifest;
  isSceneLoading:()=>boolean;
  visibleIds: ReadonlySet<string>;
  level: string;
  levels: readonly string[];
  onLevel: (level: string) => void;
  canAddStorey:boolean; onAddStorey:(copy:boolean)=>void;
  onStackedEdit?: (level:string,id:string)=>void;
  mode: ControlMode;
  canUndo: boolean;
  canRedo: boolean;
  onHistory: (action: HistoryAction) => void;
  canResetStarter: boolean;
  onResetStarter: () => void;
  canRestoreStarterObject: (id: string) => boolean;
  onRestoreStarterObject: (id: string) => void;
  gestureSettings: EditorGestureSettings;
  onGestureSettings: (settings: EditorGestureSettings) => void;
  onDone: () => void;
  toolFeedback?:string;
  onToolMessage: (message: string) => void;
  selectedId: string | null;
  draftPickKind:DraftPickKind;
  draftSelection:string|null;
  deselectSerial?:number;
  onDraftSelection:(id:string|null)=>void;
  onSelect: (id: string | null) => void;
  draftState: DraftHistory | null;
  onCycleStudy: (objectId: string) => void;
  outdoor:boolean;
  siteBounds:SiteBounds|null;
  independentSlabs:readonly IndependentSlab[];
  onIndependentSlabEdit:(previous:IndependentSlab,next:IndependentSlab)=>void;
  onIndependentSlabAdd:(kind:IndependentSlab["kind"],centre?:[number,number],shape?:SlabShape)=>IndependentSlab|null;
  onIndependentSlabRemove:(id:string)=>void;
  fence:FenceSettings;
  onFence:(fence:FenceSettings)=>void;
  onFenceGateEdit:(bounds:SiteBounds,fence:FenceSettings)=>void;
  onOutdoor:(enabled:boolean)=>void;
  mood: LightingMood;
  onMood:(mood:LightingMood)=>void;
  previewLights:boolean;
  onPreviewLights:(enabled:boolean)=>void;
  quality: RenderQuality;
  onQuality:(quality:RenderQuality)=>void;
  lockHighVr?: boolean;
  desktopNavMode?: "navigate" | "edit";
  /** Turn on the spot like a head. Off: swing round the building. */
  headView?: boolean;
  /** Which way the desktop view faces on the plan, for nudging left, right, up and down as seen. */
  facing?: {current:[number,number]};
  marker?: PlanMarker|null;
  issues?: readonly {at:readonly [number,number,number];level:string}[];
  slabDraw?: SlabKind|null;
  onSlabDraw?: (kind:SlabKind|null) => void;
  onSlabDrawn?: (kind:SlabKind,points:[number,number][]) => boolean;
  /** Desktop and headset run the same edits. */
  easyEdits?: {nudge:(way:NudgeDirection,mm:number)=>void;stretch:(end:"start"|"end",longer:boolean,mm:number)=>void;group:()=>void;squareUp:()=>void;remove:()=>void;gesture:(patch:Partial<EditorGestureSettings>)=>void;roof:(roof:ShellSettings["roof"])=>void;ends:readonly {end:"start"|"end";name:string}[]|null;canNudge:boolean;grouped:boolean};
  onObjectSelected?: (object:{kind:"slab"|"item";id:string}|{kind:"opening";wallId:string;id:string}|null) => void;
  coPresence?: CoPresenceConfig | null;
  coPresenceDraft?: unknown;
  coPresenceDraftRevision?: number;
  onCoPresencePeers?: (peers: CoPresencePeer[]) => void;
  onCoPresenceSharedDraft?: (draft: unknown, revision: number) => void;
  detail: SurfaceDetail;
  moveMode: MoveMode;
  addedWallSketch: WallVisual | null;
  addedWallSketches: WallVisual[];
  buildState: BuildState;
  buildLevel: string | null;
  buildSizes: BuildSizes;
  stage: ConstructionStage;
  onStage: (stage: ConstructionStage) => void;
  windClass?: AuWindClass;
  liningBoard:LiningBoard;
  onLiningBoard:(board:LiningBoard)=>void;
  layers:LayerOverrides;
  onLayers:(layers:LayerOverrides)=>void;
  allDimensions:boolean;
  shell:DraftShell|null;
  shellSettings:ShellSettings;
  onShellSettings:(settings:ShellSettings)=>void;
  slabMm:number;
  onSlab:(mm:number)=>void;
  onAllDimensions:(value:boolean)=>void;
  footprint: {
    box: FootprintBounds | null;
    projection: FootprintProjection | null;
    enabled: boolean;
    hint: string;
    onToggle: () => void;
    onResize: (box: FootprintBounds | null, drag?: symbol) => void;
    onReset: () => void;
  };
  onBuildAction: (action: BuildAction) => void;
  onBuildHint: (hint: string) => void;
  onBuildSizes:(sizes:BuildSizes)=>void;
  catalogue: {
    active: CatalogueItem | undefined;
    items: readonly PlacedItem[];
    demo: boolean;
    canUndo: boolean;
    turn: number;
    onAction: (action: ItemAction) => void;
    canRestoreOriginal: (id: string) => boolean;
    onPlace: (itemId: string, hit: ItemHit, edit?: Extract<BuildAction,{kind:"adjust"}>) => void;
  };
  teleportMode: boolean;
  teleportAvailable:boolean;
  onTeleportToggle:(enabled:boolean)=>void;
  onExportLocalDraft:()=>void;
  onReviewLocalWall:(proposalId:string)=>void;
  budget:{summary:ImmersiveBudget;onCapture:()=>void;onClear:()=>void};
  onTeleportMessage: (message: string) => void;
  wallMoveState: WallMoveHistory | null;
  onMoveDelta: (objectId: string, dx: number, dz: number) => void;
  captureSerial: number;
  capture8k?:boolean;
  onCapture: (message:string)=>void;
  onPcVrSessionReport: (status: PcVrSessionReport) => void;
  inspection: InspectionSettings;
  cameraRequest: {mode: CameraView; focus: FocusTarget; serial: number; point?: [number, number, number]; look?: [number, number, number]};
};

function point2(value: unknown): value is [number, number] {
  return Array.isArray(value) && value.length === 2 &&
    value.every((v) => typeof v === "number" && Number.isFinite(v));
}

function displayObject(row: EditorObject, roughness: number): THREE.Object3D | null {
  const shape = row.geometry;
  if (!shape || !point2(shape.start) || !point2(shape.end)) return null;
  const a = new THREE.Vector3(shape.start[0], 0, shape.start[1]);
  const b = new THREE.Vector3(shape.end[0], 0, shape.end[1]);
  if (a.distanceTo(b) <= 1e-8) return null;
  const trustworthy = row.renderState === "verified" &&
    row.unresolvedIssues.length === 0;
  const color = trustworthy ? 0xe8e4dc : 0xe0e1dc;
  const name = row.objectId;
  if (shape.kind === "wallFace" && mayRenderWallFace(shape.kind, shape.heightM)) {
    const h = shape.heightM;
    const data = new Float32Array([
      a.x, 0, a.z, b.x, 0, b.z, b.x, h, b.z,
      a.x, 0, a.z, b.x, h, b.z, a.x, h, a.z,
    ]);
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(data, 3));
    const surfaceUV = sourceWallUV(a.distanceTo(b), h);
    if (surfaceUV) geometry.setAttribute("uv", new THREE.BufferAttribute(surfaceUV, 2));
    geometry.computeVertexNormals();
    const material = new THREE.MeshStandardMaterial({
      color,
      transparent: false,
      opacity: 1,
      side: THREE.DoubleSide,
      roughness,
      metalness: 0,
      depthWrite: true,
    });
    const mesh = new THREE.Mesh(geometry, material);
    mesh.userData.objectId = name;
    // REVIEW surfaces may be incomplete; do not imply solid enclosure via shadows.
    mesh.castShadow = trustworthy;
    mesh.receiveShadow = trustworthy;
    mesh.userData.sourceWitnessedFace = trustworthy;
    return mesh;
  }
  // Unverified height is shown ONLY as source XY linework, never an extruded
  // "default 2.7m" wall or a user-billable surface.
  const lineGeometry = new THREE.BufferGeometry().setFromPoints([
    a.clone().add(new THREE.Vector3(0, 0.015, 0)),
    b.clone().add(new THREE.Vector3(0, 0.015, 0)),
  ]);
  const line = new THREE.Line(
    lineGeometry, new THREE.LineBasicMaterial({ color: 0x8999a5 })
  );
  line.userData.objectId = name;
  return line;
}

/** Render exactly the server-backed triangles. No inferred room closures,
 * thicknesses, heights, opening cutouts or default slabs.
 */
function displaySourceSurface(surface: SourceSurface): THREE.Mesh {
  const coordinates = new Float32Array(surface.vertices.flat());
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(coordinates, 3));
  geometry.computeVertexNormals();
  const tint = surface.kind === "floor" ? 0xbbb4a2 :
    surface.kind === "ceiling" ? 0xebedf1 : 0x777f87;
  const material = new THREE.MeshStandardMaterial({
    color: tint, roughness: 0.9, metalness: 0,
    side: THREE.DoubleSide, transparent: false,
  });
  const mesh = new THREE.Mesh(geometry, material);
  mesh.userData.objectId = surface.objectId;
  mesh.userData.surfaceId = surface.surfaceId;
  mesh.userData.surfaceKind = surface.kind;
  mesh.userData.sourceWitnessedSurface = true;
  mesh.castShadow = surface.kind === "roof";
  mesh.receiveShadow = true;
  return mesh;
}

function labelSprite(value: string): THREE.Sprite {
  const canvas = document.createElement("canvas");
  canvas.width = 640;
  canvas.height = 128;
  const ctx = canvas.getContext("2d");
  if (ctx) {
    ctx.fillStyle = "rgba(16, 25, 32, 0.93)";
    ctx.fillRect(0, 0, 640, 128);
    ctx.strokeStyle = "#40c4b5";
    ctx.lineWidth = 4;
    ctx.strokeRect(2, 2, 636, 124);
    ctx.fillStyle = "#ffffff";
    ctx.font = "bold 28px sans-serif";
    ctx.fillText(value.slice(0, 36), 22, 74);
  }
  const texture = new THREE.CanvasTexture(canvas);
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({
    map: texture, depthTest: false,
  }));
  sprite.scale.set(2.9, 0.58, 1);
  return sprite;
}

const NO_ISSUES:readonly {at:readonly [number,number,number];level:string}[]=[];
export function SceneView({ serviceConnections, manifest, isSceneLoading, visibleIds, level, levels, onLevel, canAddStorey, onAddStorey, onStackedEdit, mode, canUndo, canRedo, onHistory, gestureSettings, onGestureSettings, canResetStarter, onResetStarter, canRestoreStarterObject, onRestoreStarterObject, onDone, onToolMessage, toolFeedback, selectedId, draftPickKind, draftSelection, deselectSerial=0, onDraftSelection, onSelect, draftState, onCycleStudy, outdoor,onOutdoor,siteBounds,independentSlabs,onIndependentSlabEdit,onIndependentSlabAdd,onIndependentSlabRemove,fence,onFence,onFenceGateEdit,mood, onMood, previewLights, onPreviewLights, quality,onQuality, lockHighVr = false, desktopNavMode = "navigate", headView = true, facing, marker = null, issues = NO_ISSUES, slabDraw = null, onSlabDraw, onSlabDrawn, onObjectSelected, easyEdits, coPresence = null, coPresenceDraft = null, coPresenceDraftRevision = 0, onCoPresencePeers, onCoPresenceSharedDraft, detail, inspection, cameraRequest, captureSerial, capture8k, onCapture, onPcVrSessionReport, moveMode, wallMoveState, onMoveDelta, addedWallSketch, addedWallSketches, buildState, buildLevel, buildSizes, stage, onStage, windClass="N2", liningBoard,onLiningBoard,layers, onLayers, allDimensions, onAllDimensions, shell,shellSettings,onShellSettings,slabMm,onSlab, footprint, onBuildAction, onBuildHint, onBuildSizes, catalogue, teleportMode, teleportAvailable, onTeleportToggle,
  onExportLocalDraft, onReviewLocalWall, onTeleportMessage, budget }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const sceneLoading=useRef(isSceneLoading);sceneLoading.current=isSceneLoading;
  const interaction = useRef({ visibleIds, level, levels, onLevel, canAddStorey, onAddStorey, onStackedEdit, mode, canUndo, canRedo, onHistory, onDone, onToolMessage, toolFeedback });
  interaction.current = { visibleIds, level, levels, onLevel, canAddStorey, onAddStorey, onStackedEdit, mode, canUndo, canRedo, onHistory, onDone, onToolMessage, toolFeedback };
  const starterReset = useRef({ canResetStarter, onResetStarter, canRestoreStarterObject, onRestoreStarterObject });
  starterReset.current = { canResetStarter, onResetStarter, canRestoreStarterObject, onRestoreStarterObject };
  const easy = useRef({headView,facing,marker,issues,slabDraw,onSlabDraw,onSlabDrawn,onObjectSelected,easyEdits});
  easy.current = {headView,facing,marker,issues,slabDraw,onSlabDraw,onSlabDrawn,onObjectSelected,easyEdits};
  const gestures = useRef({ settings: gestureSettings, onChange: onGestureSettings });
  gestures.current = { settings: gestureSettings, onChange: onGestureSettings };
  const [renderError, setRenderError] = useState<string | null>(null);
  const flagScope=scopeKey(manifest),flagStorage="planreader-review-flags:"+flagScope;
  const [flagPanel,setFlagPanel]=useState(false);
  const [repairRecords,setRepairRecords]=useState<RepairDiagnostic[]>([]);
  const [repairHistory,setRepairHistory]=useState<{scope:string;count:number;registered:boolean}[]>([]);
  const [repairError,setRepairError]=useState("");
  const [replayStatus,setReplayStatus]=useState("checking");
  const [historicalFlags,setHistoricalFlags]=useState<ReviewFlag[]>([]);
  async function startRepairReplay(){
    try{setReplayStatus(await repairReplayStatus(flagScope,true));}
    catch{setRepairError("Could not start original-source replay.");}
  }
  async function showRepairHistory(parent:string){
    try{setHistoricalFlags(await readHistoricalFlags(flagScope,parent));}
    catch{setRepairError("Historical issue list unavailable.");}
  }
  const [repairLimit,setRepairLimit]=useState(50);
  const [repairSelection,setRepairSelection]=useState<string|null>(null);
  const repairData=useRef({records:repairRecords,selected:repairSelection});
  repairData.current={records:repairRecords,selected:repairSelection};
  const refreshRepairRef=useRef<()=>void>(()=>{});
  useEffect(()=>{
    let cancelled=false;
    setRepairRecords([]);setRepairHistory([]);setRepairSelection(null);setHistoricalFlags([]);
    const refresh=async()=>{try{
      const [result,status]=await Promise.all([readRepairDiagnostics(flagScope),repairReplayStatus(flagScope)]);
      if(!cancelled){setRepairRecords(result.records);setRepairHistory(result.history);setReplayStatus(status);setRepairError("");}
    }catch{if(!cancelled)setRepairError("Source review results unavailable on this server");}};
    refreshRepairRef.current=()=>{void refresh();};void refresh();
    const timer=window.setInterval(refresh,30000);
    return()=>{cancelled=true;clearInterval(timer);refreshRepairRef.current=()=>{};};
  },[flagScope]);
  async function acceptRepair(row:RepairDiagnostic){
    try{await acceptRepairDiagnostic(flagScope,row.issueId,row.diagnosticId);refreshRepairRef.current();}
    catch{setRepairError("Acceptance not recorded; refresh the issue and retry.");}
  }

  const [flags,setFlags]=useState<ReviewFlag[]>(()=>{try{return readReviewFlags(localStorage.getItem(flagStorage),flagScope);}catch{return [];}});
  const flagState=useRef<ReviewFlag[]>(flags);flagState.current=flags;
  const flagMode=useRef<FlagKind|"existing"|"remove"|null>(null);
  const issueType=useRef<IssueType>("unclassified");
  const markMode=useRef<MarkShape["kind"]>("plan-point");
  const markPoints=useRef<FlagPoint[]>([]);
  const markLevel=useRef<string|null>(null);
  const finishMarkRef=useRef<()=>void>(()=>{});
  const beginMarkRef=useRef<(k:FlagKind,t:IssueType,shape?:MarkShape["kind"])=>void>(()=>{});
  const [markCount,setMarkCount]=useState(0);
  const batchCount=useRef(0);
  const [batchSaved,setBatchSaved]=useState(0);
  const endBatchRef=useRef<()=>void>(()=>{});
  const [desktopIssueType,setDesktopIssueType]=useState<IssueType>("unclassified");
  const [databaseStatus,setDatabaseStatus]=useState("Local flags; database not yet synced");
  const [flagHint,setFlagHint]=useState("");
  const flagRevision=useRef(0);
  useEffect(()=>{flagRevision.current++;},[repairSelection,repairRecords]);
  const syncGeneration=useRef(0);
  const saveFlags=(next:ReviewFlag[])=>{setDatabaseStatus("Saved locally ? syncing");flagState.current=next;setFlags(next);flagRevision.current++;try{localStorage.setItem(flagStorage,JSON.stringify(next));}catch{setFlagHint("Storage unavailable; export flags before leaving.");}};
  const isLocalDesignOnly =
    manifest.scope.workspaceId === "starter-house-local" ||
    manifest.scope.documentId === "local-design" ||
    manifest.scope.documentId === "local-scratch-design";
  useEffect(()=>{try{const next=readReviewFlags(localStorage.getItem(flagStorage),flagScope);flagState.current=next;setFlags(next);}catch{flagState.current=[];setFlags([]);}flagMode.current=null;flagRevision.current++;},[flagStorage]);
  useEffect(()=>{
    if(isLocalDesignOnly){
      setDatabaseStatus("Local flags only (open a PlanReader workspace to sync)");
      return;
    }
    const generation=++syncGeneration.current;
    let cancelled=false;let retry:number|undefined;
    const run=async()=>{try{
      const remote=await syncReviewFlags(flagScope,flagState.current);
      if(cancelled||generation!==syncGeneration.current)return;
      const merged=mergeFlags(flagState.current,remote);
      if(JSON.stringify(merged)!==JSON.stringify(flagState.current)){flagState.current=merged;setFlags(merged);flagRevision.current++;try{localStorage.setItem(flagStorage,JSON.stringify(merged));}catch{}}
      setDatabaseStatus("Database synced ? "+remote.filter(f=>!f.removed).length+" stored");
    }catch(err){
      if(cancelled)return;
      if(err instanceof Error&&err.message.includes("HTTP 403")){
        if(retry!==undefined)window.clearInterval(retry);
        setDatabaseStatus("Local flags only (view-only or closed session)");
        return;
      }
      setDatabaseStatus("Database unavailable ? saved locally; retrying");
    }};
    const timer=window.setTimeout(run,450);retry=window.setInterval(run,15000);
    return()=>{cancelled=true;window.clearTimeout(timer);if(retry!==undefined)window.clearInterval(retry);};
  },[flagStorage,flags,isLocalDesignOnly]);
  const directSelection=useRef({kind:draftPickKind,id:draftSelection,reset:deselectSerial,onSelect:onDraftSelection});
  directSelection.current={kind:draftPickKind,id:draftSelection,reset:deselectSerial,onSelect:onDraftSelection};
  const callback = useRef(onSelect);
  callback.current = onSelect;
  const cycleCallback = useRef(onCycleStudy);
  cycleCallback.current = onCycleStudy;
  const teleportSettings = useRef({teleportMode,teleportAvailable,onTeleportToggle,onTeleportMessage});
  teleportSettings.current = {teleportMode,teleportAvailable,onTeleportToggle,onTeleportMessage};
  const exportDraftCallback=useRef(onExportLocalDraft);
  exportDraftCallback.current=onExportLocalDraft;
  const reviewDraftCallback=useRef(onReviewLocalWall);
  reviewDraftCallback.current=onReviewLocalWall;
  const liveBudget=useRef(budget);
  liveBudget.current=budget;
  const addedWallRef = useRef(addedWallSketch);
  addedWallRef.current = addedWallSketch;
  const addedWallsRef = useRef(addedWallSketches);
  addedWallsRef.current = addedWallSketches;
  const build = useRef({ buildState, buildLevel, buildSizes, onBuildAction, onBuildHint, onBuildSizes });
  build.current = { buildState, buildLevel, buildSizes, onBuildAction, onBuildHint, onBuildSizes };
  const construction = useRef({ stage, onStage, windClass, liningBoard,onLiningBoard,layers, onLayers, allDimensions, onAllDimensions, shell,shellSettings,onShellSettings,slabMm,onSlab });
  construction.current = { stage, onStage, windClass, liningBoard,onLiningBoard,layers, onLayers, allDimensions, onAllDimensions, shell,shellSettings,onShellSettings,slabMm,onSlab };
  const resize = useRef(footprint);
  resize.current = footprint;
  const serviceLinks=useRef(serviceConnections);serviceLinks.current=serviceConnections;
  const itemControls = useRef(catalogue);
  itemControls.current = catalogue;
  showPlanItems(catalogue.items);
  const moveSettings = useRef({ moveMode, wallMoveState, onMoveDelta });
  moveSettings.current = { moveMode, wallMoveState, onMoveDelta };
  const sessionReportCallback = useRef(onPcVrSessionReport);
  sessionReportCallback.current = onPcVrSessionReport;
  const visualSettings = useRef({ outdoor,onOutdoor,siteBounds,independentSlabs,onIndependentSlabEdit,onIndependentSlabAdd,onIndependentSlabRemove,fence,onFence,onFenceGateEdit,mood, onMood, previewLights, onPreviewLights, quality,onQuality, lockHighVr, desktopNavMode, detail, inspection, cameraRequest, captureSerial, capture8k, onCapture });
  visualSettings.current = { outdoor,onOutdoor,siteBounds,independentSlabs,onIndependentSlabEdit,onIndependentSlabAdd,onIndependentSlabRemove,fence,onFence,onFenceGateEdit,mood, onMood, previewLights, onPreviewLights, quality,onQuality, lockHighVr, desktopNavMode, detail, inspection, cameraRequest, captureSerial, capture8k, onCapture };
  const coPresenceRef = useRef({ config: coPresence, draft: coPresenceDraft, draftRevision: coPresenceDraftRevision, onPeers: onCoPresencePeers, onSharedDraft: onCoPresenceSharedDraft });
  coPresenceRef.current = { config: coPresence, draft: coPresenceDraft, draftRevision: coPresenceDraftRevision, onPeers: onCoPresencePeers, onSharedDraft: onCoPresenceSharedDraft };
  const picked = useRef(selectedId);
  picked.current = selectedId;
  const mappedDrafts=useMemo(()=>new Map<string,WallDraft>((draftState?safeDrafts(draftState,manifest):[])
    .map(d=>[d.objectId,d])),[draftState,manifest]);
  const draftMap=useRef(mappedDrafts);
  draftMap.current=mappedDrafts;

  useEffect(() => {
    const parent = host.current;
    if (!parent) return;

    const scene = new THREE.Scene();
    let renderer: THREE.WebGLRenderer;
    try {
      // P09: High-performance GPU hint, no unused stencil buffer or draw-buffer preservation
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: false,
        powerPreference: "high-performance",
        stencil: false,
        preserveDrawingBuffer: false,
      });
    } catch {
      setRenderError("WebGL is unavailable. The source evidence inspector remains usable without 3D.");
      return;
    }
    const gl=renderer.getContext(),debugRenderer=gl.getExtension("WEBGL_debug_renderer_info");
    const rendererName=String(gl.getParameter(debugRenderer?.UNMASKED_RENDERER_WEBGL??gl.RENDERER));
    const softwareDesktop=/swiftshader|llvmpipe|softpipe|software rasterizer/i.test(rendererName);
    const viewportLimit=gl.getParameter(gl.MAX_VIEWPORT_DIMS) as Int32Array;
    const desktopLimit=Math.min(renderer.capabilities.maxTextureSize,gl.getParameter(gl.MAX_RENDERBUFFER_SIZE),viewportLimit[0],viewportLimit[1]);
    let desktopQuality:RenderQuality=visualSettings.current.quality;
    const desktopPixelRatio=(quality:RenderQuality)=>desktopResolutionScale(Math.max(1,parent.clientWidth),Math.max(1,parent.clientHeight),window.devicePixelRatio||1,quality,desktopLimit,softwareDesktop);
    const compressedAssets=startArchitecturalCompression(renderer);
    const wallTextures=createWallTextureLibrary();
    const details=createMaterialDetailLibrary(!softwareDesktop);
    const initialPreset = VISUAL_PRESETS[visualSettings.current.mood];
    scene.background = new THREE.Color(initialPreset.background);
    const ground=new THREE.Group();ground.name="Ground";scene.add(ground);
    const environment=createOutdoorEnvironment(ground);
    const siteFence=createSiteFence(ground);
    const slabsView=createIndependentSlabs(scene);
    const ambient = new THREE.HemisphereLight(
      initialPreset.ambientSky, initialPreset.ambientGround, initialPreset.ambientIntensity,
    );
    scene.add(ambient);
    // Broad, soft secondary bounce approximates light reflected by the sky and surrounding ground.
    // No shadow pass or extra geometry: suitable for the headset budget.
    const windowDaylight=createWindowDaylight(scene);
    let lastWindowLightAt=-Infinity,windowLightKey:readonly unknown[]=[];const previousLightEye=new THREE.Vector3(Infinity,Infinity,Infinity);
    const architecturalBounce=new THREE.DirectionalLight(0xdbeaff,.36);
    architecturalBounce.position.set(-8,6,-10);scene.add(architecturalBounce);
    const groundBounce=new THREE.DirectionalLight(0xffe9d0,.20);
    groundBounce.position.set(5,-4,7);scene.add(groundBounce);
    const sunlight = new THREE.DirectionalLight(initialPreset.sunColor, initialPreset.sunIntensity);
    sunlight.position.set(...initialPreset.sunPosition);
    const lightCenter = new THREE.Vector3();
    sunlight.castShadow = true;
    sunlight.shadow.mapSize.set(shadowMapSize(visualSettings.current.quality),
      shadowMapSize(visualSettings.current.quality));
    sunlight.shadow.bias = -0.0002;
    sunlight.shadow.normalBias = 0.015;
    sunlight.shadow.radius = 2.4;
    scene.add(sunlight);
    const grid = new THREE.GridHelper(50, 50, 0x72919f, 0x91a9b0);
    grid.position.y = 0.005;
    scene.add(grid);

    const camera = new THREE.PerspectiveCamera(65, 1, 0.01, 2500);
    setRenderError(null);
    renderer.domElement.tabIndex = 0;
    renderer.domElement.setAttribute(
      "aria-label", "Building scene. Use Escape to finish the current tool."
    );
    renderer.domElement.setAttribute("aria-describedby", "editor-instructions");
    renderer.setPixelRatio(desktopPixelRatio(visualSettings.current.quality));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = initialPreset.exposure;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    // Static architectural lighting: refresh a shadow map on actual changes,
    // never every frame in a stationary scene.
    renderer.shadowMap.autoUpdate=false;
    // Small local HDR studio fallback; Three builds its filtered environment
    // lazily on the first render. No synchronous offscreen room render during
    // source switching. The photographic daylight HDR remains unchanged.
    const environmentMap=neutralStudioTexture();
    scene.environment=environmentMap;scene.environmentIntensity=.65;
    let outdoorHdr:THREE.DataTexture|null=null,disposedScene=false;
    const fallbackSky=new THREE.Color(initialPreset.background);
    // A source/example inspection scene uses the inexpensive neutral studio map.
    // The photographic exterior is illustrative only for the editable starter house.
    const architecturalStarter=manifest.scope.workspaceId==="starter-house-local";
    let hdrRequested=false;
    function ensureArchitecturalHDR(){if(hdrRequested)return;hdrRequested=true;void new RGBELoader().loadAsync(architecturalAssetUrl("outdoor.hdr")).then(hdr=>{
      if(disposedScene){hdr.dispose();return;}
      hdr.mapping=THREE.EquirectangularReflectionMapping;outdoorHdr=hdr;renderer.domElement.dataset.architecturalEnvironment="loaded";
    }).catch(error=>{if(!disposedScene)renderer.domElement.dataset.architecturalEnvironment="failed";console.error("Local architectural HDR unavailable",error);});}
    if(architecturalStarter||visualSettings.current.outdoor)ensureArchitecturalHDR();
    renderer.xr.enabled = true;
    renderer.xr.setReferenceSpaceType("local-floor");
    parent.append(renderer.domElement);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.rotateSpeed = 0.85;
    controls.zoomSpeed = 1.25;
    controls.panSpeed = 1.1;
    controls.screenSpacePanning = true;
    controls.minDistance = 0.25;
    controls.maxDistance = 2000;
    const onCanvasWheel = (event: WheelEvent) => {
      if (renderer.xr.isPresenting || event.deltaY >= 0) return;
      // When zooming inward inside a room, keep the orbit target ahead of the camera so zoom never stalls.
      if (camera.position.distanceTo(controls.target) < 1.0) {
        const fwd = new THREE.Vector3();
        camera.getWorldDirection(fwd);
        controls.target.addScaledVector(fwd, 1.5);
      }
    };
    renderer.domElement.addEventListener("wheel", onCanvasWheel, { passive: true });

    // Shared, deterministic micro-roughness texture: strictly illustrative,
    // unrelated to source finish schedules, plaster specification or rates.
    const roughTile = new THREE.DataTexture(
      createPresentationRoughnessTile(), 64, 64, THREE.RGBAFormat,
    );
    roughTile.wrapS = THREE.RepeatWrapping;
    roughTile.wrapT = THREE.RepeatWrapping;
    roughTile.colorSpace = THREE.NoColorSpace;
    roughTile.needsUpdate = true;

    const itemView = createCatalogueScene(scene,compressedAssets.loader);
    const coPresenceLayer = new CoPresenceAvatarLayer();
    scene.add(coPresenceLayer.group);
    let coPresenceInFlight = false;
    let lastCoPresenceSync = 0;
    let lastCoPresenceRoom: string | null = null;
    let lastCoPresencePeerId: string | null = null;
    let lastCoPresenceKnownDraftRev = 0;
    let lastCoPresenceSentDraftRev = -1;
    let lastAvatarTick = 0;
    const cpHeadPos = new THREE.Vector3();
    const cpHeadQuat = new THREE.Quaternion();
    const cpHeadEuler = new THREE.Euler(0, 0, 0, "YXZ");
    const cpHandPos = new THREE.Vector3();
    const cpLaserDir = new THREE.Vector3();
    const cpLaserTarget = new THREE.Vector3();
    const sourceItemHosts = itemControls.current.demo ? demoCatalogueHosts(scene) : [];
    sourceItemHosts.push(draftSiteHost(scene));
    let renderHosts = sourceItemHosts;
    const gizmo = createFootprintGizmo(scene);
    let draftItemHosts: CatalogueHost[] = [];
    let itemBrowser = EMPTY_ITEM_BROWSER;
    let stageMenuOpen = false;
    // All headset UX state is local to this viewer and resets on scene change.
    // The authenticated original scene and signed quantities never change.
    let selectedDraftId: string | null = directSelection.current.id;
    let gripMode:DraftGripMode="all";
    let objectGripMode:import("./objectEditHandles").ObjectGripMode="all";
    let lastExternalDraft=directSelection.current.id;
    let lastDeselect=directSelection.current.reset;
    let cachedMenu:ReturnType<typeof menuLayout>|null=null;
    let menuModelInputs:readonly unknown[]=[];
    let lastMenuLayoutTime=-Infinity;
    const updateDraftSelection=(id:string|null)=>{if(selectedDraftId!==id)gripMode="all";selectedDraftId=id;lastExternalDraft=id;directSelection.current.onSelect(id);};
    let inspectedWall:string|null=null;
    let hoveredDraftId: string | null = null;
    let multiSelect=false;
    let wallLock:WallAim|null=null;let hoveredSourceId:string|null=null;
    const selectedGroup=new Set<string>();
    const roofGroup=new Map<string,FinishContext>();
    const fixtureGroup=new Set<string>();
    const doorGroup=new Map<string,{proposalId:string;openingId:string}>();
    function doorIds(){return [...doorGroup.values()].filter(d=>build.current.buildState.walls.some(w=>w.proposalId===d.proposalId&&w.scopeKey===sceneScope&&w.levelId===build.current.buildLevel&&w.openings.some(o=>o.openingId===d.openingId&&o.openingKind==="door")));}
    function toggleDoorGroup(context:FinishContext){
      if(context.hit.target!=="opening")return false;
      try{
        const id=context.component?.id??context.hit.hostId;
        const prefix=id.startsWith("opening-component:")?"opening-component:":id.startsWith("opening:")?"opening:":"";
        if(!prefix)return false;
        const [proposalId,openingId]=JSON.parse(id.slice(prefix.length));
        if(!build.current.buildState.walls.some(w=>w.proposalId===proposalId&&w.scopeKey===sceneScope&&w.levelId===build.current.buildLevel&&w.openings.some(o=>o.openingId===openingId&&o.openingKind==="door")))return false;
        if(roofGroup.size||fixtureGroup.size||selectedGroup.size){reportTool("Clear other component selections first.");return true;}
        const key=JSON.stringify([proposalId,openingId]);if(doorGroup.has(key))doorGroup.delete(key);else doorGroup.set(key,{proposalId,openingId});
        cachedMenu=null;lastMenuLayoutTime=-Infinity;reportTool(doorIds().length+" doors selected.");return true;
      }catch{return false;}
    }
    function fixtureIds(){return itemControls.current.items.filter(p=>fixtureGroup.has(p.id)&&canEditFloorFixture(p)).map(p=>p.id);}
    function toggleFixtureGroup(context:FinishContext){const p=context.entry;if(!p||!canEditFloorFixture(p))return false;if(roofGroup.size||selectedGroup.size||doorGroup.size){reportTool("Clear other component selections first.");return true;}if(fixtureGroup.has(p.id))fixtureGroup.delete(p.id);else fixtureGroup.add(p.id);cachedMenu=null;lastMenuLayoutTime=-Infinity;reportTool(fixtureIds().length+" fittings selected.");return true;}
    function roofGroupContext():FinishContext|null{
      for(const [id,context] of roofGroup){
        if(shellFloorHosts.some(h=>h.id===id&&h.mesh.visible))return context;
        roofGroup.delete(id);
      }
      return null;
    }
    function toggleRoofGroup(context:FinishContext):boolean{
      const id=context.component?.id;
      if(fixtureGroup.size||doorGroup.size)return false;
      if(!id||!roofPartOptions(id)||!shellFloorHosts.some(h=>h.id===id&&h.mesh.visible))return false;
      if(selectedGroup.size){reportTool("Clear wall selection before selecting roof components.");return true;}
      const existing=roofGroupContext();
      if(existing&&roofPartOptions(existing.component!.id)!==roofPartOptions(id)){
        reportTool("Select matching component types, or clear selection first.");return true;
      }
      if(roofGroup.has(id))roofGroup.delete(id);else roofGroup.set(id,context);
      cachedMenu=null;lastMenuLayoutTime=-Infinity;reportTool(roofGroup.size+" roof components selected.");return true;
    }
    function groupIds(){return build.current.buildState.walls.filter(w=>w.scopeKey===sceneScope&&w.levelId===build.current.buildLevel&&selectedGroup.has(w.proposalId)).map(w=>w.proposalId);}
    function groupPaintContext():FinishContext|null{
      const ids=new Set(groupIds());
      const wall=build.current.buildState.walls.find(w=>ids.has(w.proposalId));
      if(!wall)return null;
      const dx=wall.end[0]-wall.start[0],dz=wall.end[1]-wall.start[1],length=Math.hypot(dx,dz);
      if(!Number.isFinite(length)||length<.001||wall.heightM<=0)return null;
      const hit:ItemHit={hostId:makeItemHostId("draft-wall",wall.proposalId),target:"wall",point:[(wall.start[0]+wall.end[0])/2,wall.heightM/2,(wall.start[1]+wall.end[1])/2],normal:[dz/length,0,-dx/length],side:1};
      return {hit,worldPoint:hit.point};
    }
    let deleteArmed = false, confirmStarterReset = false;
    let snapGrid: 0.05 | 0.1 | 0.25 = 0.05;
    let objectGrid=0.01;
    let snapAxis: WallAxis = "auto";
    let nudgeStep = 0.1;
    let panelPinned = true;
    let helpOpen = false;
    let toolsOpen=false,wallProfilesOpen=false,dimensions=false,radial=false,layersOpen=false;
    let flagCategory=false,flagClassify=false,flagTargetKind:FlagKind|null=null,flagTargetId:string|null=null;
    let cabinetPage:import("./catalogueMenu").CabinetPage="home";
    let workspace:import("./catalogueMenu").WorkspacePage="home";
    let recentItems:string[]=[];
    try{const stored=JSON.parse(localStorage.getItem("planreader-vr-recent-items-v1")??"[]");if(Array.isArray(stored))recentItems=stored.filter((v:unknown)=>typeof v==="string").slice(0,8);}catch{}
    let simpleHome=true,finishContext:FinishContext|null=null,finishGroup:CatalogueGroup|null=null,finishPage=0;
    const hoverDwell=new HoverToolDwell();let automaticContext=false,lastContextProbe=-Infinity,contextDragTarget:{kind:"wall"|"ceiling";id:string}|null=null;
    let lastMenuSignature="",lastMenuDraw=0,menuPose:"radial"|"panel"|null=null,lastMenuHover=-2;
    // Only a layout actually displayed can authorize a menu action.
    let displayedMenuLayout: ReturnType<typeof menuLayout> | null = null;
    let stickNeedsNeutral=false,menuFocus=-1,menuStickArmed=true,menuStickFocus=false,menuRayAtStick=-1;
    const closeTools=()=>{flagCategory=false;flagClassify=false;flagTargetKind=null;flagTargetId=null;if(automaticContext)hoverDwell.dismiss(contextTargetKey(finishContext));automaticContext=false;toolsOpen=false;displayedMenuLayout=null;menuPose=null;stickNeedsNeutral=true;menuFocus=-1;menuStickArmed=false;menuStickFocus=false;radial=false;simpleHome=true;workspace="home";finishContext=null;finishGroup=null;finishPage=0;cabinetPage="home";layersOpen=false;wallProfilesOpen=false;helpOpen=false;budgetOpen=false;slabTools=false;fenceTools=false;stageMenuOpen=false;angleTools=false;openingTools=false;numberPad=null;deleteArmed=false;confirmStarterReset=false;itemBrowser=EMPTY_ITEM_BROWSER;buildOverlay.hideMenu();};
    function openSelectedContext(context:FinishContext){
      // Overhead model manipulation never opens an unsolicited panel.
      if(topEditing())return;
      if(flagMode.current||flagClassify||flagCategory)return;
      if(modelDragActive())return;
      automaticContext=true;toolsOpen=true;finishContext=context;finishGroup=initialFinishGroup(context);finishPage=0;cabinetPage="home";simpleHome=true;radial=false;deleteArmed=false;
      displayedMenuLayout=null;cachedMenu=null;lastMenuLayoutTime=-Infinity;menuPose=null;lastMenuDraw=0;lastMenuHover=-2;menuFocus=-1;menuStickArmed=false;menuStickFocus=false;
    }
    function modelDragActive(){return !!(startPointer?.gesture||startPointer?.object||startPointer?.resize||xrGestures.some(Boolean)||xrResize.some(Boolean)||objectGrabs.some(Boolean)||fixtureGrabs.some(Boolean)||activeGrip);}
    function toggleTools(contextual=false){
      if(!renderer.xr.isPresenting||modelDragActive()||xrPress.some(Boolean))return;
      toolsOpen=!toolsOpen;
      if(toolsOpen){
        for(let i=0;i<xrPress.length;i++)if(xrPress[i]||xrGestures[i]||xrResize[i]){menuConsumed[i]=true;selectEnd(i);}
        activeGrip=null;automaticContext=false;radial=false;simpleHome=true;workspace="home";finishContext=null;finishGroup=null;finishPage=0;cabinetPage="home";
        const right=inputSources.findIndex(source=>source?.handedness==="right"&&source.targetRayMode==="tracked-pointer");
        if(!flagMode.current&&!floorPolygon&&contextual&&right>=0&&interaction.current.mode==="inspect"&&!resize.current.projection&&!resize.current.enabled){
          if(currentObject()?.kind==="slab"){slabTools=true;displayedMenuLayout=null;cachedMenu=null;menuPose=null;return;}
          syncItems();aimController(controllers[right]);finishContext=itemView.contextAt(raycaster,topEditing()?60:4);
          if(multiSelect)finishContext=roofGroupContext()??groupPaintContext();
          if(finishContext)finishGroup=multiSelect&&groupIds().length?"paint":initialFinishGroup(finishContext);
          else{closeTools();reportTool("Aim at a wall, floor, door or fitting, then squeeze right grip.");return;}
        }
        displayedMenuLayout=null;cachedMenu=null;lastMenuLayoutTime=-Infinity;menuPose=null;lastMenuDraw=0;lastMenuHover=-2;menuFocus=-1;menuStickArmed=false;menuStickFocus=false;
      }
      else closeTools();
    }
    let budgetOpen=false,budgetPage=0,slabTools=false,fenceTools=false;
    let gateMode:NonNullable<Extract<MenuAction,{area:"fence"}>["gateAction"]>|null=null;
    let gateMoveIndex:number|undefined;
    let gateMoveWitness:string|null=null;
    let slabPlacement:IndependentSlab["kind"]|null=null;
    const floorMaterials=ITEM_CATALOGUE.filter(i=>i.group==="floors"&&i.visual.kind==="surface");
    const floorChoices=["plank","tile","woven","fleck","stone"].flatMap(pattern=>floorMaterials.filter(i=>i.visual.kind==="surface"&&i.visual.pattern===pattern).slice(0,2));
    let floorPolygon:{levelId:string;points:[number,number][];itemId:string}|null=null;
    const floorGuide=new THREE.LineLoop(new THREE.BufferGeometry(),new THREE.LineBasicMaterial({color:0x31b9f4,depthTest:false}));
    const floorDots=new THREE.Points(new THREE.BufferGeometry(),new THREE.PointsMaterial({color:0xffc44d,size:.09,depthTest:false}));
    floorGuide.renderOrder=100;floorDots.renderOrder=101;scene.add(floorGuide,floorDots);
    function updateFloorGuide(){
      const points=floorPolygon?.points??[],v=points.map(p=>new THREE.Vector3(p[0],.035,p[1]));
      for(const o of [floorGuide,floorDots]){o.geometry.dispose();o.geometry=new THREE.BufferGeometry().setFromPoints(v);o.visible=v.length>0;}
    }
    function pickFloorCorner(){
      if(!floorPolygon)return;
      if(build.current.buildLevel!==floorPolygon.levelId){floorPolygon=null;updateFloorGuide();reportTool("Floor drawing cancelled: level changed.");return;}
      const hit=raycaster.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0,1,0),-.002),new THREE.Vector3());
      if(!hit||hit.distanceTo(raycaster.ray.origin)>60){reportTool("Aim down at the floor.");return;}
      const p=snapPointInsideBoundary([hit.x,hit.z],build.current.buildState.walls,sceneScope,floorPolygon.levelId,build.current.buildState.floorFinishRegions??[]);
      if(floorPolygon.points.length>=128||floorPolygon.points.some(v=>Math.hypot(v[0]-p[0],v[1]-p[1])<.02)){reportTool("Choose a distinct corner; open toolbox to finish.");return;}
      floorPolygon.points.push(p);updateFloorGuide();reportTool(floorPolygon.points.length+" corners (snapped inside boundary) · open toolbox to apply.");
    }
    updateFloorGuide();
    let compactMenu = true;
    let overviewOpen=false;
    let elevatedReturn: NavOffset|null=null;
    let navBase:XRReferenceSpace|null=null,navOffset=identityNavOffset();
    function setNavOffset(offset:NavOffset){
      navBase??=renderer.xr.getReferenceSpace();
      if(!navBase)throw Error("No XR reference space");
      renderer.xr.setReferenceSpace(navBase.getOffsetReferenceSpace(new XRRigidTransform(offset.position,offset.orientation)));
      navOffset=offset;
    }
    function moveNavOffset(offset:NavOffset){setNavOffset(composeNavigationOffset(navOffset,offset));}
    let walkSpeed=1.2, turnArmed=true, lastNavTime=0, groundReturnHeld=false;
    let flightOrigin:NavOffset|null=null;
    let ghostMode=false,openDoors=new Set<string>();
    const topEditing=()=>!!elevatedReturn||(!renderer.xr.isPresenting&&visualSettings.current.cameraRequest.mode==="plan");
    const displaySurface=(stage:ConstructionStage,kind?:"floor"|"ceiling"|"roof")=>
      editableSurfaceVisible(stage,kind,construction.current.layers,!!elevatedReturn,topEditing(),directSelection.current.kind==="ceilings"||gripMode==="rake"&&!!selectedDraftId);
    let openingTools = false;
    let openingIndex = 0;
    let numberPad: {field:NumericDraftField;digits:string}|null = null;
    let rotationPivot:WallRotationPivot="start";
    let angleTools=false;
    const joined=()=>gestures.current.settings.joined!==false;
    const axisMarkers=createAxisMarkers(scene);
    let slabPoints:[number,number][]=[],slabDrawing:SlabKind|null=null,slabShape:SlabShape="rectangle",slabFree=false;
    const slabGuideGroup=new THREE.Group();slabGuideGroup.name="Slab being drawn";scene.add(slabGuideGroup);
    const slabLine=new THREE.Line(new THREE.BufferGeometry(),new THREE.LineBasicMaterial({color:0xffa92e,depthTest:false})),slabDots=new THREE.Points(new THREE.BufferGeometry(),new THREE.PointsMaterial({color:0xffc44d,size:.16,depthTest:false}));
    slabLine.renderOrder=slabDots.renderOrder=100;slabLine.frustumCulled=slabDots.frustumCulled=false;slabGuideGroup.add(slabLine,slabDots);
    let slabTag:ReturnType<typeof createEditTag>|null=null,slabTagText="",slabGuideKey="";
    function slabGuides():[number,number][]{const level=build.current.buildLevel;return [...build.current.buildState.walls.filter(w=>w.levelId===level).flatMap(w=>[w.start,w.end]),...visualSettings.current.independentSlabs.filter(s=>s.levelId===level).flatMap(s=>s.outline&&s.outline.length>12?[]:slabCorners(s))];}
    function slabAimPick(){const hit=raycaster.ray.intersectPlane(SCRATCH_PLANE_Y0,new THREE.Vector3());return hit&&hit.distanceTo(raycaster.ray.origin)<=200?slabPick(slabPoints,[hit.x,hit.z],slabGuides(),slabFree):null;}
    function updateSlabGuide(){
      const wanted=slabDrawing??easy.current.slabDraw;
      if(wanted!==slabDrawing||!wanted&&slabPoints.length){slabDrawing=wanted;slabPoints=[];}
      slabGuideGroup.visible=!!slabDrawing;if(!slabDrawing){if(slabTag){scene.remove(slabTag.sprite);slabTag.dispose();slabTag=null;slabTagText="";}slabGuideKey="";return;}
      if(!renderer.xr.isPresenting)raycaster.setFromCamera(mouse,camera);const next=slabAimPick(),all=next?[...slabPoints,next.point]:slabPoints,key=JSON.stringify(all);if(key===slabGuideKey)return;slabGuideKey=key;
      const v=all.map(p=>new THREE.Vector3(p[0],.05,p[1]));if(all.length>2&&!next?.closes)v.push(v[0].clone());
      slabLine.geometry.dispose();slabLine.geometry=new THREE.BufferGeometry().setFromPoints(v);slabDots.geometry.dispose();slabDots.geometry=new THREE.BufferGeometry().setFromPoints(v);
      const last=slabPoints[slabPoints.length-1],text=!next?"":next.closes?"Click to finish":last?Math.round(Math.hypot(next.point[0]-last[0],next.point[1]-last[1])*1000)+" mm":"First corner";
      if(text!==slabTagText){if(slabTag){scene.remove(slabTag.sprite);slabTag.dispose();}slabTag=text?createEditTag(text,0xffa92e):null;slabTagText=text;if(slabTag)scene.add(slabTag.sprite);}
      if(slabTag&&next)slabTag.sprite.position.set(next.point[0],.5,next.point[1]);
    }
    function finishSlabDrawing(){
      if(!slabDrawing)return;if(slabPoints.length<3){reportTool("Pick at least three corners.");return;}
      if(!easy.current.onSlabDrawn?.(slabDrawing,[...slabPoints]))return;
      stopSlabDrawing();
    }
    function stopSlabDrawing(){slabPoints=[];slabDrawing=null;easy.current.onSlabDraw?.(null);easy.current.slabDraw=null;updateSlabGuide();}
    function addSlabCorner(){
      const pick=slabAimPick();if(!slabDrawing||!pick){reportTool("Aim at the ground.");return;}
      if(pick.closes){finishSlabDrawing();return;}
      if(slabPoints.length>=64||slabPoints.some(p=>Math.hypot(p[0]-pick.point[0],p[1]-pick.point[1])<.05)){reportTool("Pick a different corner.");return;}
      slabPoints.push(pick.point);reportTool(slabPoints.length<3?"Corner "+slabPoints.length+" set. Pick the next one.":"Pick the next corner, or click the first one to finish.");
    }
    const nextStep = (value: 0.05 | 0.1 | 0.25): 0.05 | 0.1 | 0.25 =>
      value === 0.05 ? 0.1 : value === 0.1 ? 0.25 : 0.05;
    function selectedDraftWall() {
      return build.current.buildState.walls.find(wall =>
        wall.proposalId === selectedDraftId && wall.levelId === build.current.buildLevel&&wall.scopeKey===sceneScope) ?? null;
    }
    function selectedDraftCeiling(){return build.current.buildState.ceilings.find(c=>c.proposalId===selectedDraftId&&c.levelId===build.current.buildLevel&&c.scopeKey===sceneScope)??null;}
    const toolsBusy = () => interaction.current.mode !== "inspect" || itemBrowser.open || stageMenuOpen || budgetOpen;
    const sourceVisible = (object: THREE.Object3D) => {
      const id = object.userData.objectId as string | undefined;
      return !id || interaction.current.visibleIds.has(id);
    };
    function pointerContext() {
      return [interaction.current.mode, build.current.buildState.tool, build.current.buildLevel,
        itemControls.current.active?.id, construction.current.stage, [...interaction.current.visibleIds].sort().join("\u0000"),JSON.stringify(construction.current.layers),build.current.buildState.walls,build.current.buildState.ceilings,directSelection.current.kind,topEditing(),resize.current.enabled?null:resize.current.projection,joined()] as const;
    }
    type PointerContext = ReturnType<typeof pointerContext>;
    const samePointerContext = (expected: PointerContext) =>
      pointerContext().every((value, index) => value === expected[index]);
    const reportTool = (message: string) => interaction.current.onToolMessage(message);
    let anchorKey: readonly unknown[] = [];
    let cachedAnchors: ReturnType<typeof verifiedSourceWallAnchors> = [];
    let segmentTargets: readonly WallTarget[] | null = null;
    let cachedSegments: {start:WallTarget["start"];end:WallTarget["end"];objectId:string}[] = [];
    function changeGestureSettings(patch: Partial<EditorGestureSettings>) {
      const settings = { ...gestures.current.settings, ...patch };
      gestures.current.settings = settings;
      gestures.current.onChange(settings);
      wallLock = null;
    }
    function snapOptions() {
      const { magnetic, magnetDistance } = gestures.current.settings;
      const targets = resize.current.projection ? null : visibleWallTargets();
      if (targets !== segmentTargets) {
        segmentTargets=targets;
        cachedSegments=targets?.filter(t=>t.kind==="source").map(t=>({start:t.start,end:t.end,objectId:t.id})) ?? [];
      }
      const key = [build.current.buildLevel, interaction.current.visibleIds, resize.current.projection];
      if (!key.every((v,i)=>v===anchorKey[i])) {
        anchorKey=key;
        cachedAnchors=resize.current.projection ? [] : verifiedSourceWallAnchors(manifest,build.current.buildLevel,interaction.current.visibleIds);
      }
      return {gridM:snapGrid,axis:snapAxis,wholeSide:gestures.current.settings.wholeSide===true,magnetic,magneticDistanceM:magnetDistance,preferredDraftId:wallLock?.target.kind==="draft"?wallLock.target.id:null,
        wallSegments:cachedSegments,
        verifiedAnchors: cachedAnchors};
    }
    function menuLayout(hint: string) {
      const target=currentObject();const feature=target?.kind==="ceiling-feature"?target.ceiling.features?.find(f=>f.id===target.id):undefined;
      const { buildState, buildLevel } = build.current;
      const { active, canUndo, turn } = itemControls.current;
      const liveContext=finishContext&&refreshFinishContext(finishContext,itemControls.current.items);
      const contextDraft=liveContext&&localContextTarget(liveContext);
      const originalId=contextDraft?(contextDraft.kind==="opening"?null:contextDraft.id):selectedDraftId;
      const restoreStarterObjectId=originalId&&starterReset.current.canRestoreStarterObject(originalId)?originalId:undefined;
      const activeFinishId=liveContext?activeContextFinish(liveContext,finishGroup,itemControls.current.items):undefined;
      const layout=buildMenuLayout(buildState, buildLevel, itemBrowser, active, canUndo, turn, hint,
        construction.current.stage, stageMenuOpen, {
          available: !!resize.current.box, enabled: resize.current.enabled, changed: !!resize.current.projection,
        }, interaction.current, {
          flagRemoval:flagMode.current==="remove",flagDrawing:flagMode.current&&flagMode.current!=="existing"&&flagMode.current!=="remove"?{kind:flagMode.current,shape:markMode.current,count:markPoints.current.length,saved:batchCount.current,issueLabel:ISSUE_LABELS[issueType.current]}:undefined,flagCategory,flagClassify,flagTargetLabel:flagTargetKind??undefined,
          floorPolygon:floorPolygon?{count:floorPolygon.points.length,itemId:floorPolygon.itemId,materials:floorChoices}:undefined,
          canRestoreOriginalFixture:!!liveContext?.entry&&itemControls.current.canRestoreOriginal(liveContext.entry.id),
          workspace,recentItems,simpleHome,outdoor:visualSettings.current.outdoor,quality:visualSettings.current.quality,finishContext:liveContext,shellSettings:construction.current.shellSettings,canDrawFloorPolygon:!!buildLevel&&!!construction.current.shell&&!resize.current.projection&&!resize.current.enabled&&floorChoices.length>0,finishGroup,finishPage,cabinetPage,activeFinishId,hoverContext:automaticContext,slabMm:construction.current.slabMm,slabTools,selectedSlab:slabTools?visualSettings.current.independentSlabs.find(s=>objectSelection?.kind==="slab"&&objectSelection.slab.id===s.id):undefined,canAddSlab:!!buildLevel&&visualSettings.current.independentSlabs.length<100,fenceTools,fence:visualSettings.current.fence,hasSite:!!visualSettings.current.siteBounds,
          canResetStarter:starterReset.current.canResetStarter,confirmStarterReset,restoreStarterObjectId,
           selectedWall: selectedDraftWall(), selectedCeiling:selectedDraftCeiling(),gripMode,objectGripMode,objectGripModes:target?objectGripModes(target):undefined,objectTitle:target?target.kind.toUpperCase()+" WORKBENCH":undefined,selectedFeature:feature?{led:!!feature.led,finish:feature.finish}:undefined, rotationPivot, connectedRotation:joined(), angleTools, feedback:interaction.current.toolFeedback, gridM: snapGrid, axis: snapAxis,
          nudgeM: nudgeStep, wholeSide:gestures.current.settings.wholeSide===true,canNudge:easy.current.easyEdits?.canNudge,grouped:easy.current.easyEdits?.grouped,nudgeEnds:easy.current.easyEdits?.ends?[easy.current.easyEdits.ends[0].name,easy.current.easyEdits.ends[1].name]:null,hasRoof:!!construction.current.shell?.roofM2,pinned: panelPinned, help: helpOpen, deleteArmed,
          compact: compactMenu, openingTools, openingIndex, numeric: numberPad,
          canTeleport:teleportSettings.current.teleportAvailable,
          teleport:teleportSettings.current.teleportMode,overview:overviewOpen,
          elevatedView:!!elevatedReturn,walkSpeed,objectGrid,ghost:ghostMode,night:visualSettings.current.mood==="night",previewLights:visualSettings.current.previewLights,...gestures.current.settings,multiSelect,selectedCount:groupIds().length,roofSelectedCount:roofGroup.size,fixtureGroupIds:fixtureIds(),doorGroup:doorIds(),
          budget:liveBudget.current.summary,budgetOpen,budgetPage,
          wallProfilesOpen,nextWallAssembly:build.current.buildSizes.wallAssembly,dimensions,allDimensions:construction.current.allDimensions,
          radial,layersOpen,layers:construction.current.layers,liningBoard:construction.current.liningBoard,liningHidden:!!selectedDraftId&&inspectedWall===selectedDraftId,
        });
      if(!layout.radial&&!angleTools&&!budgetOpen && !numberPad && !helpOpen && liveBudget.current.summary.status!=="disabled")layout.title+=" · "+budgetHeadline(liveBudget.current.summary);
      if(!layout.radial&&interaction.current.toolFeedback)layout.note=interaction.current.toolFeedback;
      return layout;
    }
    function menuAction(choice: MenuAction) {
      reportTool("");
      if(choice.area==="workspace"){
        workspace=choice.page;simpleHome=choice.page!=="advanced";radial=false;compactMenu=false;
        finishContext=null;finishGroup=null;itemBrowser=EMPTY_ITEM_BROWSER;
        if(choice.page!=="advanced"&&choice.page!=="nudge"){objectSelection=null;objectGripMode="all";updateDraftSelection(null);}
        return;
      }
      if(choice.area==="workspace-recent"){
        choice={area:"items",action:{kind:"choose",itemId:choice.itemId}};
      }
      if(choice.area==="items"&&choice.action.kind==="choose"){
        const id=choice.action.itemId;recentItems=[id,...recentItems.filter(i=>i!==id)].slice(0,8);
        try{localStorage.setItem("planreader-vr-recent-items-v1",JSON.stringify(recentItems));}catch{}
      }
      if(choice.area==="easy"){
        const e=easy.current.easyEdits;if(!e)return;const mm=Math.round(nudgeStep*1000);
        if(choice.action==="step"){nudgeStep=choice.mm/1000;return;}
        if(choice.action==="nudge"){e.nudge(choice.way,mm);return;}
        if(choice.action==="stretch"){const end=e.ends?.[choice.end];if(end)e.stretch(end.end,choice.longer,mm);return;}
        if(choice.action==="whole"){e.gesture({wholeSide:!gestures.current.settings.wholeSide});return;}
        if(choice.action==="joined"){e.gesture({joined:!joined()});return;}
        if(choice.action==="group"){e.group();return;}
        if(choice.action==="square-up"){e.squareUp();return;}
        if(choice.action==="delete"){if(!deleteArmed){deleteArmed=true;reportTool("Press Delete again to remove it.");return;}deleteArmed=false;e.remove();closeTools();return;}
        if(choice.action==="roof"){e.roof(choice.roof);return;}
        if(choice.action==="slab"){slabShape=choice.shape;slabPlacement="driveway";objectSelection=null;updateDraftSelection(null);closeTools();reportTool("Aim at the ground and press trigger to place it.");return;}
        if(choice.action==="draw-slab"){slabPlacement=null;slabPoints=[];slabDrawing="driveway";easy.current.slabDraw="driveway";easy.current.onSlabDraw?.("driveway");closeTools();reportTool("Trigger at each corner. Trigger the first corner again to finish.");return;}
        if(choice.action==="roof-space"){climbIntoRoof();closeTools();return;}
        return;
      }
      if(choice.area==="floor-polygon"){
        if(choice.action==="start"){
          if(!build.current.buildLevel||!construction.current.shell||resize.current.projection||resize.current.enabled||!floorChoices.length){reportTool("Select a storey with a closed floor first.");return;}
          floorPolygon={levelId:build.current.buildLevel,points:[],itemId:floorChoices[0].id};updateFloorGuide();closeTools();reportTool("Trigger each floor corner. Open toolbox to select material and finish.");return;
        }
        if(!floorPolygon)return;
        if(choice.action==="cancel"){floorPolygon=null;updateFloorGuide();closeTools();return;}
        if(choice.action==="undo"){floorPolygon.points.pop();updateFloorGuide();return;}
        if(choice.action==="material"){if(floorChoices.some(m=>m.id===choice.itemId))floorPolygon.itemId=choice.itemId!;return;}
        if(choice.action==="finish"){
          const region={id:newPlacementId("floor"),scopeKey:sceneScope,levelId:floorPolygon.levelId,polygon:[...floorPolygon.points],itemId:floorPolygon.itemId,rateM2:0,wastePct:10};
          const state=build.current.buildState;
          if(build.current.buildLevel!==region.levelId||!validFloorFinishRegions([...(state.floorFinishRegions??[]),region],state.walls,sceneScope)){reportTool("Invalid or overlapping polygon. Undo a corner or cancel.");return;}
          build.current.onBuildAction({kind:"floor-finish-region",region});floorPolygon=null;updateFloorGuide();closeTools();reportTool("Floor finish applied · rates editable in budget.");return;
        }
        return;
      }
      if(choice.area==="ceiling-feature"){
        const target=currentObject(),ceiling=target?.kind==="ceiling-feature"?target.ceiling:selectedDraftCeiling();if(!ceiling)return;
        let next:typeof ceiling|null=null;
        if(choice.action==="bulkhead"||choice.action==="recess")next=placeCeilingFeature(ceiling,newPlacementId("feature"),choice.action==="bulkhead"?-.25:.25);
        else if(target?.kind==="ceiling-feature"){
          const f=ceiling.features?.find(f=>f.id===target.id);if(!f)return;
          if(choice.action==="remove")next={...ceiling,features:ceiling.features!.filter(f=>f.id!==target.id)};
          else if(choice.action==="led")next=editCeilingFeatureFinish(ceiling,target.id,{led:!f.led});
          else if(choice.finish)next=editCeilingFeatureFinish(ceiling,target.id,{finish:choice.finish});
        }
        if(!next){reportTool("No valid feature location; select a larger clear ceiling.");return;}
        build.current.onBuildAction({kind:"adjust-ceiling",previous:ceiling,ceiling:next});
        closeTools();if(choice.action==="remove"){objectSelection=null;updateDraftSelection(ceiling.proposalId);}return;
      }
      if(choice.area==="object-grip"){const o=currentObject();if(!o||!objectGripModes(o).includes(choice.mode))return;objectGripMode=choice.mode;closeTools();reportTool("Drag the selected operation grip; release to apply.");return;}
      if(choice.area==="draft-grip"){
        const wall=selectedDraftWall(),ceiling=selectedDraftCeiling();if(!wall&&!ceiling||multiSelect)return;
        if(choice.mode==="flatten"){if(ceiling?.profile)build.current.onBuildAction({kind:"adjust-ceiling",previous:ceiling,ceiling:{...ceiling,profile:undefined}});gripMode="all";closeTools();return;}
        if(choice.mode==="rake"&&!wall&&(!ceiling||ceiling.profile?.kind==="vaulted")||wall===null&&(choice.mode==="rotate"||choice.mode==="thickness"))return;
        gripMode=choice.mode;closeTools();reportTool(choice.mode==="rake"?"Grab a top diamond; lift or lower the chosen end. The opposite end stays fixed.":choice.mode==="rotate"?"Grab the rotation ring and move around the wall.":"Grab the small "+choice.mode+" grip and release to apply.");return;
      }
      if(choice.area==="starter-object-reset"){
        if(starterReset.current.canRestoreStarterObject(choice.id)){
          starterReset.current.onRestoreStarterObject(choice.id);
          closeTools();
        }
        return;
      }
      if(choice.area==="starter-reset"){
        if(choice.action==="ask")confirmStarterReset=starterReset.current.canResetStarter;
        else {
          const confirmed=choice.action==="confirm"&&confirmStarterReset&&starterReset.current.canResetStarter;
          confirmStarterReset=false;
          if(confirmed){
            starterReset.current.onResetStarter();
            closeTools();
          }
        }
        return;
      }
      if(choice.area==="cabinet-page"){cabinetPage=choice.page;return;}
      if(choice.area==="opening-component"){
        if(multiSelect&&doorGroup.size){const doors=doorIds();if(doors.length!==doorGroup.size)return;if(choice.operation){operateDoorGroup(doors,choice.operation==="open");return;}if(choice.resize){build.current.onBuildAction({kind:"group-door-resize",doors,...choice.resize});return;}build.current.onBuildAction({kind:"group-door-finish",doors,frameColor:choice.frameColor,finish:choice.hardware});return;}
        const id=finishContext?.component?.id;if(!id?.startsWith("opening-component:"))return;
        try{
          const [proposalId,openingId,part]=JSON.parse(id.slice("opening-component:".length));
          if(typeof proposalId!=="string"||typeof openingId!=="string")return;
          if(choice.material&&["frame","jamb-left","jamb-right","architrave-left","architrave-right"].includes(part))build.current.onBuildAction({kind:"set-opening-covering",proposalId,openingId,part,material:choice.material});
          else if(part==="hardware"&&choice.hardware)build.current.onBuildAction({kind:"set-door-hardware",proposalId,openingId,finish:choice.hardware});
          else if((part==="jamb-left"||part==="jamb-right"||part==="architrave-left"||part==="architrave-right")&&choice.frameColor!==undefined)build.current.onBuildAction({kind:"set-opening-trim",proposalId,openingId,part,color:choice.frameColor});
          else if(part==="frame"&&choice.frameColor!==undefined)build.current.onBuildAction({kind:"set-opening-finish",proposalId,openingId,frameColor:choice.frameColor});
          else if(part==="glass"&&choice.glassFinish)build.current.onBuildAction({kind:"set-opening-finish",proposalId,openingId,glassFinish:choice.glassFinish});
        }catch{/* ignore invalid component identity */}
        return;
      }
      if(choice.area==="skylight"){
        if(multiSelect){reportTool("Select one roof face or skylight.");return;}
        const current=construction.current.shellSettings,options=current.roofOptions??DEFAULT_ROOF_OPTIONS,shell=construction.current.shell;
        const specs=options.skylights??[],component=finishContext?.component?.id;
        if(!shell||!component)return;
        let skylights=specs;
        if(choice.action==="install-fixed"||choice.action==="install-operable"){
          if(roofPartOptions(component)!=="roof"||!finishContext?.worldPoint)return;
          const [x,,z]=finishContext.worldPoint;
          skylights=[...specs,{id:crypto.randomUUID(),xM:Math.round(x*1000)/1000,zM:Math.round(z*1000)/1000,widthM:.6,depthM:.9,operable:choice.action==="install-operable",openDeg:0}];
        }else{
          const id=component.startsWith("draft-component:skylight:")?component.slice("draft-component:skylight:".length):"";
          const selected=specs.find(s=>s.id===id);if(!selected)return;
          if(choice.action==="remove")skylights=specs.filter(s=>s.id!==id);
          else if(choice.action==="toggle"&&selected.operable)skylights=specs.map(s=>s.id===id?{...s,openDeg:(s.openDeg??0)>0?0:30}:s);
          else if(choice.action==="adjust"&&choice.field&&choice.delta!==undefined){
            const field=choice.field,delta=choice.delta;
            skylights=specs.map(s=>s.id===id?{...s,[field]:Math.round((s[field]+delta)*1000)/1000}:s);
          }else return;
        }
        const roofOptions={...options,skylights};
        if(!validRoofOptions(roofOptions)||skylights.length&&!installSkylights(shell,skylights,build.current.buildState.ceilings.filter(c=>c.levelId===shell.levelId&&c.scopeKey===sceneScope))){reportTool("Skylight does not fit a single roof slope and ceiling with clearance.");return;}
        construction.current.onShellSettings({...current,roofOptions});
        if(choice.action==="remove"||choice.action.startsWith("install"))closeTools();
        return;
      }
      if(choice.area==="roof-edit"){
        const current=construction.current.shellSettings,options=current.roofOptions??DEFAULT_ROOF_OPTIONS;
        const part=finishContext?.component&&roofPartOptions(finishContext.component.id);if(!part)return;
        if(choice.roof){construction.current.onShellSettings({...current,roof:choice.roof});closeTools();return;}
        if(choice.pitch!==undefined){if(multiSelect&&roofGroup.size){reportTool("Select one roof face for pitch changes.");return;}const id=finishContext!.component!.id;const section=options.sections?.find(s=>s.id===roofComponentKey(id));if(section){if(section.kind!=="flat")construction.current.onShellSettings({...current,roofOptions:upsertRoofSection(options,{...section,pitch:Math.max(5,Math.min(60,section.pitch+choice.pitch))})});return;}if(part==="roof"&&roofComponentKey(id)){construction.current.onShellSettings({...current,roofOptions:adjustRoofFacePitch(options,id,current.pitchDeg,choice.pitch)});}else construction.current.onShellSettings({...current,pitchDeg:Math.max(5,Math.min(60,current.pitchDeg+choice.pitch))});return;}
        if(choice.postMove!==undefined&&construction.current.shell){if(multiSelect&&roofGroup.size){reportTool("Select one post for movement.");return;}construction.current.onShellSettings({...current,roofOptions:moveVerandahPost(construction.current.shell,options,finishContext!.component!.id,choice.postMove)});return;}
        const ids=multiSelect&&roofGroup.size?[...roofGroup.keys()].filter(id=>shellFloorHosts.some(h=>h.id===id&&h.mesh.visible)&&roofPartOptions(id)===part):[finishContext!.component!.id];
        if(!ids.length)return;
        let next=options;
        for(const id of ids){
          const changed=choice.field&&choice.delta!==undefined?adjustRoofDimension(next,id,choice.field,choice.delta):choice.material&&choice.color!==undefined?setRoofComponentMaterial(next,id,choice.material,choice.color):next;
          if(changed===next&&choice.field){reportTool("Group adjustment rejected: component limit reached.");return;}
          next=changed;
        }
        if(validRoofOptions(next))construction.current.onShellSettings({...current,roofOptions:next});return;
      }
      if(choice.area==="context-edit"){
        if(!finishContext)return;
        const context=refreshFinishContext(finishContext,itemControls.current.items);
        if(!context){closeTools();return;}
        const target=localContextTarget(context),b=build.current.buildState,level=build.current.buildLevel;
        const wall=target&&b.walls.find(w=>w.proposalId===target.id&&w.scopeKey===sceneScope&&w.levelId===level);
        const ceiling=target&&b.ceilings.find(w=>w.proposalId===target.id&&w.scopeKey===sceneScope&&w.levelId===level);
        if(choice.action==="restore-surface"&&!context.entry&&!context.component){itemControls.current.onAction({kind:"restore-surface",hit:context.hit});return;}
        if(choice.action==="remove"&&context.entry){
          if(!deleteArmed){deleteArmed=true;reportTool("Choose Remove selection again to confirm. Undo restores it.");return;}
          itemControls.current.onAction({kind:"remove-context-item",id:context.entry.id});closeTools();return;
        }
        if(choice.action==="slab"&&context.hit.hostId.startsWith("draft-floor:")){finishContext=null;automaticContext=false;slabTools=true;return;}
        if((choice.action==="install-door"||choice.action==="install-window")&&target?.kind==="wall"&&wall){
          updateDraftSelection(wall.proposalId);
          build.current.onBuildAction({kind:"tool",tool:choice.action==="install-door"?"door":"window"});
          closeTools();reportTool("Aim at the wall and trigger to install an opening.");return;
        }
        if(choice.action==="split-wall"&&target?.kind==="wall"&&wall){
          const dx=wall.end[0]-wall.start[0],dz=wall.end[1]-wall.start[1],length=Math.hypot(dx,dz);
          if(!length)return;
          const p=context.hit.point,offsetM=Math.round(((p[0]-wall.start[0])*dx+(p[2]-wall.start[1])*dz)/length*1000)/1000;
          build.current.onBuildAction({kind:"split-local-wall",proposalId:wall.proposalId,newId:newPlacementId("wall"),offsetM});closeTools();return;
        }
        if(choice.action==="wall"&&target?.kind==="wall"&&wall){updateDraftSelection(wall.proposalId);finishContext=null;automaticContext=false;simpleHome=false;return;}
        if(choice.action==="opening"&&target?.kind==="opening"&&wall){const i=wall.openings.findIndex(o=>o.openingId===target.openingId);if(i<0)return;updateDraftSelection(wall.proposalId);finishContext=null;automaticContext=false;simpleHome=false;openingTools=true;openingIndex=i;return;}
        if((choice.action==="move"||choice.action==="stretch")&&target?.kind==="ceiling"&&ceiling){contextDragTarget={kind:"ceiling",id:ceiling.proposalId};updateDraftSelection(ceiling.proposalId);build.current.onBuildAction({kind:"tool",tool:choice.action});closeTools();reportTool("Aim at selected ceiling, hold trigger and drag.");return;}
        reportTool("This object is not editable in the current design.");return;
      }
      if(choice.area==="fence"){if(choice.gateAction){closeTools();gateMode=choice.gateAction;gateMoveIndex=undefined;gateMoveWitness=null;reportTool("Aim at the fence or existing gate and trigger. B cancels.");return;}if(choice.close){fenceTools=false;return;}if(!choice.style&&choice.heightM===undefined&&!choice.color){fenceTools=true;return;}if(!visualSettings.current.siteBounds)return;const current=visualSettings.current.fence;visualSettings.current.onFence({...current,...(choice.style?{style:choice.style}:{}),...(choice.heightM!==undefined?{heightM:choice.heightM}:{}),...(choice.color?{color:choice.color}:{})});return;}
      if(choice.area==="independent-slab"){
        if(choice.action==="add"){slabPlacement=choice.kind;objectSelection=null;updateDraftSelection(null);closeTools();reportTool("Aim at the ground and press trigger to place a slab.");return;}
        const selected=currentObject();if(selected?.kind!=="slab")return;
        if(choice.action==="handles"){closeTools();reportTool("Drag labelled slab handles.");return;}
        if(choice.action==="remove"){if(!deleteArmed){deleteArmed=true;return;}visualSettings.current.onIndependentSlabRemove(selected.slab.id);objectSelection=null;closeTools();return;}
        if(choice.action==="finish"){deleteArmed=false;visualSettings.current.onIndependentSlabEdit(selected.slab,{...selected.slab,finish:choice.finish});return;}
        if(choice.action==="adjust"){deleteArmed=false;const next=adjustIndependentSlab(selected.slab,choice.field,choice.delta);if(next!==selected.slab)visualSettings.current.onIndependentSlabEdit(selected.slab,next);else reportTool("Slab adjustment outside design limits.");return;}
        return;
      }
      if(choice.area==="slab"){if(choice.mm===undefined){slabTools=!slabTools;return;}construction.current.onSlab(choice.mm);return;}
      if(choice.area==="footprint-size"){const b=resize.current.box;if(!b||!resize.current.enabled)return;resize.current.onResize(resizeFromDimensions(b,footprintWidth(b)+(choice.axis==="x"?choice.delta:0),footprintDepth(b)+(choice.axis==="z"?choice.delta:0),"centre"));return;}
      if(choice.area==="items"&&choice.action.kind==="edit-fixture-group"){if(multiSelect&&choice.action.ids.length===fixtureIds().length&&choice.action.ids.every(id=>fixtureGroup.has(id)))itemControls.current.onAction(choice.action);return;}
      if(choice.area==="items"&&choice.action.kind==="edit-fixture"){
        const live=finishContext&&refreshFinishContext(finishContext,itemControls.current.items);
        if(!live?.entry||live.entry.id!==choice.action.id){closeTools();reportTool("Select a current fitting first.");return;}
        itemControls.current.onAction(choice.action);return;
      }
      if(choice.area==="finish"){
        if(choice.action==="close"){closeTools();return;}
        if(choice.action==="back"){if(finishGroup){finishGroup=null;finishPage=0;cabinetPage="home";}else finishContext=null;return;}
        if(!finishContext)return;
        const liveContext=refreshFinishContext(finishContext,itemControls.current.items);
        if(!liveContext){closeTools();reportTool("Selected fitting is no longer available. Aim at a current object.");return;}
        finishContext=liveContext;
        if(choice.action==="hardware"&&choice.hardware){
          const hit=finishContext.hit;
          if(hit.target!=="opening"||!hit.opening?.door||!hit.hostId.startsWith("opening:"))return;
          try{const ids=JSON.parse(hit.hostId.slice(8));if(Array.isArray(ids)&&ids.length===2&&ids.every(id=>typeof id==="string"))build.current.onBuildAction({kind:"set-door-hardware",proposalId:ids[0],openingId:ids[1],finish:choice.hardware});}catch{/* invalid host ignored */}
          closeTools();return;
        }
        if(choice.action==="group"&&choice.group&&contextGroups(finishContext).includes(choice.group)){finishGroup=choice.group;finishPage=0;cabinetPage="home";return;}
        if(choice.action==="page"){const n=finishGroup?contextChoices(finishContext,finishGroup).length:contextGroups(finishContext).length;finishPage=Math.max(0,Math.min(Math.ceil(n/(finishGroup?6:8))-1,finishPage+(choice.step??0)));return;}
        if(choice.action==="apply"&&finishGroup&&choice.itemId&&contextChoices(finishContext,finishGroup).some(i=>i.id===choice.itemId)){
          if(multiSelect){
            if(!groupIds().length||finishGroup!=="paint"||finishContext.hit.target!=="wall"){reportTool("No valid wall group selected · finish not applied.");return;}
            const hits:ItemHit[]=[];
            const ids=new Set(groupIds());
            // Group selection names whole walls, not individual faces. Apply both
            // faces explicitly; retain other materials and all hosted fittings.
            for(const w of build.current.buildState.walls){
              if(!ids.has(w.proposalId)||w.scopeKey!==sceneScope||w.levelId!==build.current.buildLevel)continue;
              const dx=w.end[0]-w.start[0],dz=w.end[1]-w.start[1],length=Math.hypot(dx,dz);
              if(length<.001||w.heightM<=0){reportTool("Invalid selected wall · paint not applied.");return;}
              for(const side of [1,-1] as const)hits.push({hostId:makeItemHostId("draft-wall",w.proposalId),target:"wall",point:[(w.start[0]+w.end[0])/2,w.heightM/2,(w.start[1]+w.end[1])/2],normal:[dz/length*side,0,-dx/length*side],side});
            }
            if(hits.length!==ids.size*2){reportTool("Selection changed · paint not applied.");return;}
            itemControls.current.onAction({kind:"batch-wall-paint",itemId:choice.itemId,hits});return;
          }
          const existing=finishContext.entry&&getCatalogueItem(finishContext.entry.itemId);
          itemControls.current.onAction({kind:"apply-finish",itemId:choice.itemId,hit:finishContext.hit,...(existing?.visual.kind==="fixture"?{replaceId:finishContext.entry!.id}:{})});
          // Keep the selected face and palette open for repeated comparisons.
        }
        return;
      }
      if(choice.area==="lining"){
        if(choice.action==="board"){const i=LINING_BOARDS.indexOf(construction.current.liningBoard);construction.current.onLiningBoard(LINING_BOARDS[(i+1)%LINING_BOARDS.length]);}
        else{const wall=selectedDraftWall();if(wall){inspectedWall=inspectedWall===wall.proposalId?null:wall.proposalId;}}
        return;
      }
      if(choice.area==="layer"){construction.current.onLayers(cycleLayer(construction.current.layers,choice.layer));return;}
      if(choice.area==="wall-profile"){
        if(resize.current.enabled||resize.current.projection)return;
        const assembly=defaultWallAssembly(choice.profile),wall=selectedDraftWall();
        if(wall)build.current.onBuildAction({kind:"set-wall-assembly",proposalId:wall.proposalId,assembly});
        else build.current.onBuildSizes({...build.current.buildSizes,wallAssembly:assembly});
        wallProfilesOpen=false;return;
      }
      if(choice.area==="wall-angle"){
        if(resize.current.enabled||resize.current.projection||multiSelect)return;
        const wall=selectedDraftWall();if(!wall)return;
        if(choice.action==="panel"){angleTools=!angleTools;radial=!angleTools;openingTools=false;numberPad=null;deleteArmed=false;return;}
        if(choice.action==="connected"){changeGestureSettings({joined:!joined()});return;}
        if(choice.action==="pivot"){rotationPivot=rotationPivot==="start"?"centre":rotationPivot==="centre"?"end":"start";return;}
        if(choice.degrees!==undefined){
          build.current.onBuildAction({kind:"rotate-local-wall",previous:wall,angleDeg:choice.degrees,relative:true,pivot:rotationPivot,connected:joined()});
          // App reports the validated result, not an optimistic success message.
        }
        return;
      }
      if (choice.area === "number") {
        if(resize.current.enabled || resize.current.projection) {
          numberPad=null;openingTools=false;return;
        }
        const wall=selectedDraftWall();
        if (choice.action === "start") {
          if(choice.field==="nudge")numberPad={field:"nudge",digits:""};
          else if (wall && choice.field && (!choice.field.startsWith("opening-") ||
            wall.openings[openingIndex%wall.openings.length])) {
            numberPad={field:choice.field,digits:""};
          }
        } else if (choice.action === "cancel") numberPad=null;
        else if (numberPad) {
          if (choice.action === "clear") numberPad={...numberPad,digits:""};
          else if (choice.action === "erase") numberPad={...numberPad,digits:numberPad.digits.slice(0,-1)};
          else if (choice.action === "digit") {
            const digit=choice.digit??"";
            const text=numberPad.digits;
            const negative=numberPad.field==="x"||numberPad.field==="z";
            if ((/^[0-9]$/.test(digit) && text.length<8) ||
               (digit==="-"&&negative&&!text)) numberPad={...numberPad,digits:text+digit};
          } else if (choice.action === "apply") {
            const number=Number(numberPad.digits), field=numberPad.field;
            if(field==="nudge"){if(number>=1&&number<=20000){nudgeStep=number/1000;numberPad=null;}else reportTool("Enter 1 to 20000 mm.");return;}
            if (wall && /^-?[0-9]+$/.test(numberPad.digits) && Number.isSafeInteger(number)) {
              if(field==="angle"){
                if(number<0||number>360){reportTool("Enter an angle from 0 to 360 degrees.");return;}
                build.current.onBuildAction({kind:"rotate-local-wall",previous:wall,angleDeg:number,pivot:rotationPivot,connected:joined()});
              } else if (field.startsWith("opening-")) {
                const opening=wall.openings[openingIndex%wall.openings.length];
                if (opening) build.current.onBuildAction({kind:"exact-local-opening",
                  proposalId:wall.proposalId,openingId:opening.openingId,
                  field:field.slice(8) as "offset"|"width"|"height"|"sill",valueMm:number});
              } else build.current.onBuildAction({kind:"exact-local-wall",
                proposalId:wall.proposalId,field:field as "length"|"height"|"x"|"z",valueMm:number});
              if(field!=="angle")reportTool("Applied exact draft mm request. Invalid or conflicting geometry is rejected.");
              numberPad=null;
            } else reportTool(field==="angle"?"Enter a whole degree value.":"Enter a whole millimetre value to apply.");
          }
        }
      } else if (choice.area === "opening") {
        if(resize.current.enabled || resize.current.projection) {
          openingTools=false;return;
        }
        if(choice.action==="drag") {
          const wall=selectedDraftWall();
          const opening=wall?.openings[openingIndex%(wall.openings.length||1)];
          if(!opening)return;
          selectedDraftId=null;openingTools=false;numberPad=null;deleteArmed=false;
          build.current.onBuildAction({kind:"tool",tool:"opening-move"});
          reportTool("Aim at the door/window, hold trigger and slide along its draft wall.");
          return;
        }
        const wall=selectedDraftWall();
        const opening=wall?.openings[openingIndex%(wall.openings.length||1)];
        if (wall && opening) {
          if(choice.action==="flip-hinge"||choice.action==="flip-side"){build.current.onBuildAction({kind:"flip-door",proposalId:wall.proposalId,openingId:opening.openingId,flip:choice.action==="flip-hinge"?"hinge":"side"});return;}
          if(choice.action==="mechanism"){
            if(opening.openingKind==="door")build.current.onBuildAction({kind:"set-door-mechanism",proposalId:wall.proposalId,openingId:opening.openingId,mechanism:nextDoorMechanism(opening.doorMechanism)});
            return;
          }
          if(choice.action==="toggle"){
            const leaf=wallAdditionLayer.children.find(g=>g.visible&&g.userData.proposalId===wall.proposalId)?.children.find(c=>c instanceof THREE.Mesh&&c.visible&&c.userData.catalogueDoorLeaf===opening.openingId&&c.userData.localDoorMotion&&c.material instanceof THREE.MeshStandardMaterial&&c.material.visible);
            if(leaf instanceof THREE.Mesh)toggleLocalDoorLeaf(leaf);
            return;
          }
          const field=choice.action==="shift"?"offset":choice.action;
          const value=opening[choice.action==="shift"?"offsetM":
            choice.action==="width"?"widthM":"heightM"]*1000+choice.deltaMm;
          build.current.onBuildAction({kind:"exact-local-opening",
            proposalId:wall.proposalId,openingId:opening.openingId,
            field,valueMm:Math.round(value)});
          reportTool("Opening draft adjustment requested; collisions and invalid sizes are rejected.");
        }
      } else if (choice.area === "quest") {
        if(choice.action==="hide-tools"){closeTools();return;}
        if(choice.action.startsWith("flag-classify-")){
          const type=choice.action.slice("flag-classify-".length) as IssueType;if(!ISSUE_TYPES.includes(type))return;
          if(flagTargetId){const id=flagTargetId;saveFlags(flagState.current.map(f=>f.id===id?updateFlag(f,{issueType:type}):f));closeTools();reportTool("Issue classified: "+ISSUE_LABELS[type]);return;}
          const kind=flagTargetKind;if(!kind)return;closeTools();beginMark(kind,type);return;
        }
        if(choice.action==="flag-continue-mark"){closeTools();return;}
        if(choice.action==="flag-end-batch"){endBatch();closeTools();return;}
        if(choice.action==="flag-change-batch"){endBatch();flagCategory=true;flagClassify=false;cachedMenu=null;lastMenuLayoutTime=-Infinity;return;}
        if(choice.action==="flag-finish-mark"){finishPlanMark();closeTools();return;}
        if(choice.action==="flag-undo-point"){markPoints.current.pop();setMarkCount(markPoints.current.length);flagRevision.current++;cachedMenu=null;lastMenuLayoutTime=-Infinity;return;}
        if(choice.action==="flag-cancel-mark"){cancelMark();closeTools();return;}
        if(choice.action==="flag-use-area"||choice.action==="flag-use-line"||choice.action==="flag-use-point"){
          const kind=flagMode.current;if(!kind||kind==="existing"||kind==="remove")return;
          closeTools();beginMark(kind,issueType.current,choice.action==="flag-use-area"?"plan-area":choice.action==="flag-use-line"?"plan-line":"plan-point");return;
        }
        if(choice.action==="flag-menu"){flagCategory=true;flagClassify=false;cachedMenu=null;lastMenuLayoutTime=-Infinity;return;}
        if(choice.action==="flag-remove"){closeTools();flagMode.current="remove";reportTool("Aim at an issue highlight and trigger to remove it. Left trigger to finish.");return;}
        if(choice.action==="flag-existing"){closeTools();flagMode.current="existing";reportTool("Aim at the circle of an existing flag and trigger.");return;}
        if(choice.action.startsWith("flag-")){const kind=choice.action.slice(5) as FlagKind;if(FLAG_KINDS.includes(kind)){flagTargetKind=kind;flagTargetId=null;flagCategory=false;flagClassify=true;cachedMenu=null;lastMenuLayoutTime=-Infinity;}return;}
        if(choice.action==="more-tools"){workspace="advanced";radial=false;simpleHome=false;compactMenu=false;return;}
        if(choice.action==="home"){workspace="home";simpleHome=true;radial=false;finishContext=null;finishGroup=null;objectSelection=null;objectGripMode="all";updateDraftSelection(null);return;}
        if(choice.action==="quality"){const modes:RenderQuality[]=["performance","balanced","high"];visualSettings.current.onQuality(modes[(modes.indexOf(visualSettings.current.quality)+1)%modes.length]);return;}
        if(choice.action==="environment"){visualSettings.current.onOutdoor(!visualSettings.current.outdoor);return;}
        if(choice.action==="layers"){layersOpen=!layersOpen;return;}
        if(choice.action==="reset-layers"){construction.current.onLayers({});return;}
        if(choice.action==="wall-profiles"){wallProfilesOpen=!wallProfilesOpen;return;}
        if(choice.action==="dimensions"){dimensions=!dimensions;return;}
        if(choice.action==="all-dimensions"){construction.current.onAllDimensions(!construction.current.allDimensions);return;}
        if(choice.action==="budget"){budgetOpen=!budgetOpen;budgetPage=0;return;}
        if(choice.action==="budget-baseline"){liveBudget.current.onCapture();return;}
        if(choice.action==="budget-clear"){liveBudget.current.onClear();return;}
        if(choice.action==="budget-page"){budgetPage=(budgetPage+1)%Math.max(1,Math.ceil(liveBudget.current.summary.trades.length/4));return;}
        if(choice.action==="magnetic"){
          changeGestureSettings({magnetic:!gestures.current.settings.magnetic});
          hoveredDraftId=null;hoveredSourceId=null;return;
        }
        if(choice.action==="multi-select"){
          if(resize.current.enabled||resize.current.projection)return;
          multiSelect=!multiSelect;selectedGroup.clear();roofGroup.clear();fixtureGroup.clear();doorGroup.clear();
          if(multiSelect){
            const selected=currentObject();
            if(selected?.kind==="item"&&canEditFloorFixture(selected.entry))fixtureGroup.add(selected.entry.id);
            else if(selected?.kind==="opening"&&selected.wall.openings.some(o=>o.openingId===selected.id&&o.openingKind==="door"))doorGroup.set(JSON.stringify([selected.wall.proposalId,selected.id]),{proposalId:selected.wall.proposalId,openingId:selected.id});
            else if(selectedDraftId&&selectedDraftWall())selectedGroup.add(selectedDraftId);
          }
          slabPlacement=null;objectSelection=null;objectHandles.update(null);objectOutline.update(null);clearObjectDimension();
          updateDraftSelection(null);finishContext=null;finishGroup=null;wallLock=null;
          openingTools=false;numberPad=null;deleteArmed=false;
          if(multiSelect){build.current.onBuildAction({kind:"done"});select(null);}
          return;
        }
        if(choice.action==="group-paint"){
          if(!multiSelect||resize.current.enabled||resize.current.projection)return;
          const context=roofGroupContext()??groupPaintContext();if(!context){reportTool("Select at least one current component.");return;}
          finishContext=context;finishGroup=roofGroup.size?null:"paint";finishPage=0;cabinetPage="home";return;
        }
        if(choice.action==="clear-group"){deselectScene();interaction.current.onDone();return;}
        if (choice.action === "grid") snapGrid = nextStep(snapGrid);
        if(choice.action==="magnet-distance"){
          const magnetDistance=nextMagnetDistance(gestures.current.settings.magnetDistance);
          changeGestureSettings({magnetDistance});reportTool("Magnetic attraction · "+Math.round(magnetDistance*1000)+" mm");return;
        }
        if(choice.action==="object-grid"){objectGrid=objectGrid===0?0.01:objectGrid===0.01?0.05:objectGrid===0.05?0.1:objectGrid===0.1?0.25:0;reportTool("Object snap · "+(objectGrid?Math.round(objectGrid*1000)+" mm":"off"));return;}
        if(choice.action==="drag-gain"){
          const dragGain=nextDragGain(gestures.current.settings.dragGain);
          changeGestureSettings({dragGain});reportTool("Drag sensitivity · "+dragGain+"×");return;
        }
        if (choice.action === "nudge-size") nudgeStep = nudgeStep===.01?.05:nudgeStep===.05?.1:nudgeStep===.1?.25:nudgeStep===.25?.5:.01;
        if (choice.action === "axis") {
          const axes: WallAxis[] = ["auto","free","horizontal","vertical"];
          snapAxis = axes[(axes.indexOf(snapAxis)+1)%axes.length];
        }
        if (choice.action === "compact") compactMenu=!compactMenu;
        if (choice.action === "overview") overviewOpen=!overviewOpen;
        if(choice.action==="ghost"){ghostMode=!ghostMode;closeTools();reportTool(ghostMode?"Ghost mode: walk through walls.":"Solid wall collision restored.");return;}
        if(choice.action==="lighting-night"){visualSettings.current.onMood(visualSettings.current.mood==="night"?"daylight":"night");closeTools();return;}
        if(choice.action==="lighting-on"){visualSettings.current.onPreviewLights(!visualSettings.current.previewLights);closeTools();return;}
        if (choice.action === "walk-speed") walkSpeed=walkSpeed===.6?1.2:walkSpeed===1.2?2:.6;
        if (choice.action === "elevated-view") {toggleElevatedView();closeTools();}
        if (choice.action === "teleport") {
          if(teleportSettings.current.teleportMode||teleportSettings.current.teleportAvailable)
            teleportSettings.current.onTeleportToggle(!teleportSettings.current.teleportMode);
          else reportTool("Teleport requires a verified source-backed floor.");
          return;
        }
        if (choice.action === "save") exportDraftCallback.current();
        if (choice.action === "review") {
          const wall=selectedDraftWall();
          if(!wall)return;
          selectedDraftId=null;openingTools=false;numberPad=null;
          const session=renderer.xr.getSession();
          if(session) {
            void session.end().then(()=>reviewDraftCallback.current(wall.proposalId))
              .catch(()=>reportTool("Exit VR before starting authenticated assembly review."));
          } else reviewDraftCallback.current(wall.proposalId);
        }
        if (choice.action === "next-stage") {
          const current=CONSTRUCTION_STAGES.findIndex(entry=>entry.id===construction.current.stage);
          construction.current.onStage(CONSTRUCTION_STAGES[(current+1)%CONSTRUCTION_STAGES.length].id);
        }
        if (choice.action === "next-floor") {
          const levels=["all",...interaction.current.levels];
          const index=levels.indexOf(interaction.current.level);
          interaction.current.onLevel(levels[(index+1)%levels.length]);
          selectedDraftId=null;selectedGroup.clear();roofGroup.clear();fixtureGroup.clear();doorGroup.clear();multiSelect=false;openingTools=false;numberPad=null;
        }
        if (choice.action === "openings") {
          openingTools=!openingTools;angleTools=false;openingIndex=0;numberPad=null;radial=!openingTools;
        }
        if (choice.action === "next-opening") {
          const count=selectedDraftWall()?.openings.length??0;
          if(count) openingIndex=(openingIndex+1)%count;
        }
        if (choice.action === "pin") panelPinned = !panelPinned;
        if (choice.action === "recenter" && renderer.xr.isPresenting)
          buildOverlay.positionMenu(renderer.xr.getCamera(),panelPinned,true);
        if (choice.action === "help") { helpOpen = !helpOpen; numberPad=null; openingTools=false;
          selectedDraftId = null; deleteArmed=false; }
        if (choice.action === "back") { workspace="home";updateDraftSelection(null); objectSelection=null; objectGripMode="all"; deleteArmed=false; openingTools=false; numberPad=null; angleTools=false;radial=false;simpleHome=true; }
        reportTool(choice.action === "grid" ? "Draft grid: " + Math.round(snapGrid*1000) + " mm." :
          choice.action === "axis" ? "Wall alignment: " + snapAxis + "." : "");
      } else if (choice.area === "draft") {
        if (resize.current.enabled || resize.current.projection) {
          selectedDraftId=null; deleteArmed=false;
          reportTool("Finish or reset footprint resizing before editing draft walls.");
          return;
        }
        if(multiSelect){
          const proposalIds=groupIds();
          if(!proposalIds.length)return;
          if(choice.action==="delete"&&!deleteArmed){deleteArmed=true;reportTool("Confirm delete group. Undo restores all walls.");return;}
          deleteArmed=false;
          const facing=renderer.xr.getCamera().getWorldDirection(new THREE.Vector3());
          const delta=choice.direction?viewRelativeNudge(choice.direction,[facing.x,facing.z],nudgeStep):null;
          if(choice.action==="nudge"&&delta)build.current.onBuildAction({kind:"group-local-walls",proposalIds,operation:"translate",delta});
          else if(choice.action==="rotate")build.current.onBuildAction({kind:"group-local-walls",proposalIds,operation:"rotate"});
          else if(choice.action==="duplicate")build.current.onBuildAction({kind:"group-local-walls",proposalIds,operation:"duplicate",copyIds:proposalIds.map(()=>newPlacementId("wall-copy"))});
          else if(choice.action==="delete"){build.current.onBuildAction({kind:"group-local-walls",proposalIds,operation:"delete"});selectedGroup.clear();}
          return;
        }
        const wall = selectedDraftWall();
        if (!wall) { selectedDraftId=null; deleteArmed=false; return; }
        if (choice.action === "move" || choice.action === "stretch") {
          // Selecting a draft wall opens the edit tray; picking Grab or Stretch
          // switches straight into the existing verified trigger-drag workflow.
          // This never targets a signed/source wall.
          gripMode=choice.action;closeTools();reportTool("Hold the selected diamond and move your controller; release to apply.");
          return;
        }
        if (choice.action === "delete") {
          if (!deleteArmed) { deleteArmed=true; reportTool("Pull Confirm delete to remove this local draft wall."); }
          else {
            build.current.onBuildAction({kind:"delete-local-wall",proposalId:wall.proposalId});
            selectedDraftId=null; deleteArmed=false;
            reportTool("Draft wall deleted. Undo restores it.");
          }
          return;
        }
        deleteArmed=false;
        if (choice.action === "duplicate") {
          const id = newPlacementId("wall-copy");
          build.current.onBuildAction({kind:"duplicate-local-wall",proposalId:wall.proposalId,id});
          selectedDraftId=id;
          reportTool("Draft wall duplicated 500 mm to the side. Undo restores.");
          return;
        }
        const facing = renderer.xr.getCamera().getWorldDirection(new THREE.Vector3());
        const vector = choice.direction ?
          viewRelativeNudge(choice.direction,[facing.x,facing.z],nudgeStep) : null;
        const edited = choice.action === "rotate" ? rotatedDraftWall(wall) :
          vector ? translatedDraftWall(wall,vector[0],vector[1]) : null;
        if (edited) {
          build.current.onBuildAction({kind:"adjust",previous:wall,wall:edited});
          reportTool(choice.action === "rotate" ? "Rotated draft wall 90°." :
            "Moved draft wall " + Math.round(nudgeStep*1000) + " mm.");
        } else reportTool("Cannot move or rotate this wall beyond valid draft limits.");
      } else if (choice.area === "history") interaction.current.onHistory(choice.action);
      else if (choice.area === "done") interaction.current.onDone();
      else if (choice.area === "level") interaction.current.onLevel(choice.id);
      else if(choice.area==="storey"){if(interaction.current.canAddStorey){closeTools();interaction.current.onAddStorey(choice.copy);}return;}
      else if (choice.area === "footprint") {
        if (choice.reset) resize.current.onReset();
        else {if(!resize.current.enabled&&!elevatedReturn)toggleElevatedView();resize.current.onToggle();}
      } else if (choice.area === "view") {
        if (choice.stage) {
          construction.current.onStage(choice.stage);
          stageMenuOpen = false;
        } else stageMenuOpen = !stageMenuOpen;
      } else if (choice.area === "browse") itemBrowser = updateItemBrowser(itemBrowser, choice.action);
      else if (choice.area === "build") build.current.onBuildAction(choice.action);
      else {
        if (choice.action.kind === "choose") itemBrowser = { ...itemBrowser, open: false };
        itemControls.current.onAction(choice.action);
      }
    }
    const physical = new THREE.Group();
    scene.add(physical);
    const pickables: THREE.Object3D[] = [];
    const verifiedFloorMeshes: THREE.Object3D[] = [];
    const sourceOpeningLines: THREE.Line[] = [];
    const sourceById = new Map(manifest.objects.map(row => [row.objectId, row]));
    const finishesByObject=new Map<string,NonNullable<SceneManifest["sourceWallFinishRegions"]>>();
    for(const region of manifest.sourceWallFinishRegions??[]){
      const list=finishesByObject.get(region.objectId)??[];list.push(region);
      finishesByObject.set(region.objectId,list);
    }
    for (const row of manifest.objects) {
      const item = displayObject(row, initialPreset.materialRoughness);
      if (!item) continue;
      physical.add(item);
      pickables.push(item);
      for(const region of finishesByObject.get(row.objectId)??[]){
        const overlay=displayWallFinishRegion(region,row);
        if(overlay)item.add(overlay);
      }
      // Keep the original review material as the fallback after any study clears.
      if (item instanceof THREE.Mesh && item.material instanceof THREE.MeshStandardMaterial) {
        item.userData.originalReviewColor = item.material.color.getHex();
        item.material.roughnessMap = item.userData.sourceWitnessedFace &&
          visualSettings.current.detail === "subtle" ? roughTile : null;
        item.userData.originalOpacity = item.material.opacity;
        const geometry = row.geometry;
        if (geometry?.kind === "wallFace") {
          item.userData.originalHeight = geometry.heightM;
          // Recorded opening outlines are review-only, not a verified wall cutout.
          const preview=new THREE.Group();preview.userData.openingReview=true;
          for(const o of row.openingReview?.positioned??[]){
            const points=reviewOpeningCorners(geometry,o).map(p=>new THREE.Vector3(...p));
            const line=new THREE.Line(new THREE.BufferGeometry().setFromPoints(points),new THREE.LineDashedMaterial({color:0x58d9ef,dashSize:.08,gapSize:.04,depthWrite:false}));
            line.computeLineDistances();
            line.userData.sourceOpening = o;
            line.userData.sourceWallId = row.objectId;
            sourceOpeningLines.push(line);
            preview.add(line);
          }
          if(preview.children.length)item.add(preview);
          if (row.objectType === "wall") sourceItemHosts.push(catalogueWallHost(
            row.objectId, item, geometry.start, geometry.end, geometry.heightM,
          ));
        }
      }
    }
    // Optional verified room/ceiling/roof triangles are genuine existing
    // source-derived surface evidence, not the synthetic shadow ground plane.
    const edgesByRoof = roofEdges(manifest.sourceSurfaces ?? []);
    for (const surface of manifest.sourceSurfaces ?? []) {
      if (!sourceById.has(surface.objectId)) continue;
      const mesh = displaySourceSurface(surface);
      if(surface.kind==="floor")verifiedFloorMeshes.push(mesh);
      sourceItemHosts.push({ id: makeItemHostId(surface.kind, surface.surfaceId), target: surface.kind, mesh,
        roofEdges: edgesByRoof.get(surface.surfaceId) });
      physical.add(mesh);
      pickables.push(mesh);
      mesh.userData.originalReviewColor =
        (mesh.material as THREE.MeshStandardMaterial).color.getHex();
      mesh.userData.originalOpacity = 1;
    }
    const surfacesById=new Map((manifest.sourceSurfaces??[]).map(s=>[s.surfaceId,s]));
    const sourceLiningCache=new Map<THREE.Object3D,THREE.Group|null>();
    let sourceLiningKey:readonly unknown[]=[];
    let sourceLiningPending:THREE.Object3D[]=[];
    let sourceLiningCursor=0,sourceLiningVertices=0;
    const sourceGeometry = footprintGeometry([...new Set([
      ...pickables, ...sourceItemHosts.filter(host => host.target !== "site").map(host => host.mesh),
    ])]);
    let appliedProjection: FootprintProjection | null = null;
    function updateSourceLayout() {
      const next = resize.current.projection;
      if (next === appliedProjection) return;
      appliedProjection = next;
      itemView.clear();
      renderFootprintGeometry(sourceGeometry, next);
      renderHosts = next ? sourceItemHosts.map(host => projectSourceHost(host, next)) : sourceItemHosts;
    }
    // Source-independent wall proposals stay in a clearly tinted review layer.
    // Never insert them into pickables, original source witness, or quantity DTO.
    const wallAdditionLayer = new THREE.Group();
    const finishedCornices=createFinishedCorniceBatch(scene);
    const staticArchBatch=createStaticArchitectureBatch(scene, 18);
    let lastStaticOptKey:readonly unknown[]=[];
    let lastBatchSaved=0;
    wallAdditionLayer.name = "UnapprovedNewWallStudy";
    scene.add(wallAdditionLayer);
    const serviceLayer=new THREE.Group();serviceLayer.name="Provisional service routes";scene.add(serviceLayer);
    let serviceInputs:readonly unknown[]=[];
    function refreshServiceRoutes(){
      const inputs=[renderItems,serviceLinks.current,construction.current.stage,construction.current.layers,interaction.current.level,build.current.buildLevel];
      if(inputs.every((v,i)=>v===serviceInputs[i]))return;serviceInputs=inputs;
      for(const child of [...serviceLayer.children]){serviceLayer.remove(child);if(child instanceof THREE.Line){child.geometry.dispose();(child.material as THREE.Material).dispose();}}
      if(interaction.current.level!=="all"&&interaction.current.level!==build.current.buildLevel)return;
      const stage=construction.current.stage,layers=construction.current.layers;
      const study=serviceRouteStudy(renderItems,serviceLinks.current??[]);
      for(const route of study.routes){
        const electrical=route.kind==="electrical";
        if(!layerVisible(layers,electrical?"electrical":"plumbing",stage==="rough-in"||stage==="framing"))continue;
        const geometry=new THREE.BufferGeometry().setFromPoints(route.points.map(p=>new THREE.Vector3(...p)));
        const material=new THREE.LineBasicMaterial({color:electrical?0xf9c451:route.kind==="water"?0x4fc8ff:0xb67b52,depthTest:false,transparent:true,opacity:.9});
        const line=new THREE.Line(geometry,material);line.renderOrder=20;serviceLayer.add(line);
      }
    }
    const editHandles=createDraftEditHandles(true);scene.add(editHandles.group);
    const objectHandles=createObjectEditHandles(scene);
    const objectOutline=createObjectDragPreview(scene);
    let objectDimension:ReturnType<typeof createEditTag>|null=null,objectDimensionText="";
    function clearObjectDimension(){if(objectDimension){scene.remove(objectDimension.sprite);objectDimension.dispose();objectDimension=null;}objectDimensionText="";}
    function showObjectDimension(label:string,point:THREE.Vector3,valid:boolean){const key=label+valid;if(key!==objectDimensionText){clearObjectDimension();objectDimension=createEditTag(label,valid?0x35e5d2:0xff6559);scene.add(objectDimension.sprite);objectDimension.sprite.scale.set(.7,.145,1);objectDimensionText=key;}objectDimension?.sprite.position.copy(point).add(new THREE.Vector3(0,.38,0));}
    let objectSelection:ObjectTarget|null=null;
    const objectGrabs:(ObjectDrag|null)[]=[null,null];
    function currentObject():ObjectTarget|null{
      const o=objectSelection;if(!o)return null;
      if(o.kind==="skylight"){const shell=construction.current.shell,settings=construction.current.shellSettings;return shell?.skylights?.fixtures.some(f=>f.id===o.id)?{kind:"skylight",shell,settings,id:o.id,ceilings:build.current.buildState.ceilings.filter(c=>c.levelId===shell.levelId&&c.scopeKey===sceneScope)}:null;}
      if(o.kind==="ceiling-feature"){const ceiling=build.current.buildState.ceilings.find(c=>c.proposalId===o.ceiling.proposalId&&c.scopeKey===o.ceiling.scopeKey&&c.levelId===o.ceiling.levelId);return ceiling?.features?.some(f=>f.id===o.id)?{kind:"ceiling-feature",ceiling,id:o.id}:null;}
      if(o.kind==="roof"){const shell=construction.current.shell;return shell&&construction.current.shellSettings.roof!=="off"?{kind:"roof",shell,settings:construction.current.shellSettings}:null;}
      if(o.kind==="item"){const entry=itemControls.current.items.find(e=>e.id===o.entry.id);return entry?{kind:"item",entry}:null;}
      if(o.kind==="slab"){const slab=visualSettings.current.independentSlabs.find(s=>s.id===o.slab.id);return slab?{kind:"slab",slab}:null;}
      const wall=build.current.buildState.walls.find(w=>w.proposalId===o.wall.proposalId);return wall?.openings.some(a=>a.openingId===o.id)?{kind:"opening",wall,id:o.id}:null;
    }
    function pickObject():ObjectTarget|null{
      if(interaction.current.mode!=="inspect"||multiSelect||resize.current.enabled||resize.current.projection||itemControls.current.active||teleportSettings.current.teleportMode)return null;
      const maxDistance=topEditing()||!renderer.xr.isPresenting?60:4;
      syncItems();const ctx=itemView.contextAt(raycaster,maxDistance);
      const distance=ctx?.worldPoint?raycaster.ray.origin.distanceTo(SCRATCH_VEC3_A.set(...ctx.worldPoint)):Infinity;
      const candidates:{distance:number;target:ObjectTarget;priority:number}[]=[];
      if(ctx?.hit.target==="ceiling"&&ctx.worldPoint){
        const ceiling=build.current.buildState.ceilings.find(c=>ceilingDraftHostId(c.proposalId)===ctx.hit.hostId);
        if(ceiling){const [x,y,z]=ctx.worldPoint;
          for(const f of ceiling.features??[]){
            const [a,b,d,e]=featureBounds(ceiling,f),h=ceiling.heightM+ceilingProfileOffset(ceiling,x,z);
            if(x>=a-1e-6&&x<=d+1e-6&&z>=b-1e-6&&z<=e+1e-6&&y>=Math.min(h,h+f.offsetM)-.05&&y<=Math.max(h,h+f.offsetM)+.05)candidates.push({distance,target:{kind:"ceiling-feature",ceiling,id:f.id},priority:0});
          }
        }
      }
      const skyId=ctx?.component?.id.startsWith("draft-component:skylight:")?ctx.component.id.slice("draft-component:skylight:".length):null;
      const skyShell=construction.current.shell;
      if(skyId&&skyShell?.skylights?.fixtures.some(f=>f.id===skyId))candidates.push({distance,target:{kind:"skylight",shell:skyShell,settings:construction.current.shellSettings,id:skyId,ceilings:build.current.buildState.ceilings.filter(c=>c.levelId===skyShell.levelId&&c.scopeKey===sceneScope)},priority:0});
      if(!skyId&&ctx?.hit.target==="roof"&&construction.current.shell&&construction.current.shellSettings.roof!=="off")candidates.push({distance,target:{kind:"roof",shell:construction.current.shell,settings:construction.current.shellSettings},priority:0});
      if(ctx?.entry&&canEditFloorFixture(ctx.entry))candidates.push({distance,target:{kind:"item",entry:ctx.entry},priority:0});
      if(ctx?.hit.target==="opening"){for(const wall of build.current.buildState.walls)for(const o of wall.openings)if(openingHostId(wall.proposalId,o.openingId)===ctx.hit.hostId)candidates.push({distance,target:{kind:"opening",wall,id:o.openingId},priority:0});}
      const hit=slabsView.pick(raycaster);const slab=visualSettings.current.independentSlabs.find(s=>s.id===hit?.id&&(interaction.current.level==="all"||s.levelId===interaction.current.level));
      if(slab&&hit)candidates.push({distance:hit.distance,target:{kind:"slab",slab},priority:construction.current.stage==="slab"?-1:1});
      return chooseVisibleObject(candidates,distance,maxDistance);
    }
    function chooseObject(o:ObjectTarget,explicitSelection=false){objectGripMode="all";objectSelection=o;updateDraftSelection(null);select(null);closeTools();if(renderer.xr.isPresenting&&!topEditing()&&!explicitSelection){if(o.kind==="opening"){const i=o.wall.openings.findIndex(a=>a.openingId===o.id);if(i>=0){updateDraftSelection(o.wall.proposalId);toolsOpen=true;simpleHome=false;openingTools=true;openingIndex=i;}}cachedMenu=null;lastMenuLayoutTime=-Infinity;menuPose=null;}reportTool("Object selected · edit in toolbox or drag the outline grips.");}
    function startObject(index?:number){const o=currentObject();if(!o||multiSelect||interaction.current.mode!=="inspect"||resize.current.enabled||resize.current.projection)return null;const hand=index===undefined?undefined:controllers[index].getWorldPosition(new THREE.Vector3());return beginObjectDrag(o,raycaster.ray,hand,topEditing(),objectGripMode)??((index===undefined)&&(objectGripMode==="all"||objectGripMode==="move")&&o.kind==="slab"&&pickObject()?.kind==="slab"&&slabsView.pick(raycaster)?.id===o.slab.id?beginSlabBodyDrag(o,raycaster.ray,hand):null);}
    function handleFenceGateAim(){
      const mode=gateMode,bounds=visualSettings.current.siteBounds,fence=visualSettings.current.fence;
      if(!mode||!bounds||resize.current.enabled||resize.current.projection){gateMode=null;return;}
      const hit=siteFence.pick(raycaster);
      if(!hit){reportTool("Aim at a visible fence panel or gate.");return;}
      const gates=fence.gates??[],index=hit.gateIndex;
      let next:FenceSettings|null=null;
      if(mode==="pedestrian"||mode==="driveway")next=editGateAt(bounds,fence,hit.edge,hit.point,mode==="pedestrian"?1:3);
      else if(mode==="move"){
        if(gateMoveIndex===undefined){if(index===undefined){reportTool("Select the existing gate first.");return;}gateMoveIndex=index;gateMoveWitness=JSON.stringify([bounds,fence]);reportTool("Gate selected. Aim at its new location and trigger.");return;}
        if(gateMoveWitness!==JSON.stringify([bounds,fence])){gateMode=null;gateMoveIndex=undefined;reportTool("Fence changed; select the gate again.");return;}
        next=editGateAt(bounds,fence,hit.edge,hit.point,gates[gateMoveIndex].widthM,gateMoveIndex);
      }else{
        if(index===undefined||!gates[index]){reportTool("Aim at an existing gate.");return;}
        if(mode==="remove")next={...fence,gates:gates.filter((_,i)=>i!==index)};
        else {const g=gates[index],width=Math.round((g.widthM+(mode==="widen"?.1:-.1))*100)/100;const candidate={...fence,gates:gates.map((v,i)=>i===index?{...v,widthM:width}:v)};next=validFence(candidate)&&fenceLayout(bounds,candidate).unresolved===0?candidate:null;}
      }
      if(!next){reportTool("Gate does not fit here; choose a clear fence section.");return;}
      visualSettings.current.onFenceGateEdit(bounds,next);gateMode=null;gateMoveIndex=undefined;gateMoveWitness=null;reportTool("Gate updated · fence quantities and cost recalculated.");
    }
    /** Tell the desktop panel what is picked so its nudge keys act on it. */
    let announced="";
    function announceObject(){const o=currentObject(),v=o?.kind==="slab"?{kind:"slab" as const,id:o.slab.id}:o?.kind==="item"?{kind:"item" as const,id:o.entry.id}:o?.kind==="opening"?{kind:"opening" as const,wallId:o.wall.proposalId,id:o.id}:null,key=JSON.stringify(v);if(key===announced)return;announced=key;easy.current.onObjectSelected?.(v);}
    function slabAim(){return raycaster.ray.intersectPlane(SCRATCH_PLANE_Y0,SCRATCH_VEC3_B.set(0,0,0))?.clone()??null;}
    function placeSlabAtAim(){const point=slabAim(),kind=slabPlacement;if(!kind||!point){reportTool("Aim down at the ground to place your slab.");return;}const slab=visualSettings.current.onIndependentSlabAdd(kind,[Math.round(point.x*100)/100,Math.round(point.z*100)/100],slabShape);if(!slab){reportTool("Slab could not be added on this level.");return;}slabPlacement=null;chooseObject({kind:"slab",slab});reportTool("Slab placed · grab the surface to move, or drag a width/depth grip.");}
    function objectMovement(d:ObjectDrag,index?:number){
      const {dragGain,magnetic} = gestures.current.settings;
      return objectDelta(d,raycaster.ray,index===undefined?undefined:controllers[index].getWorldPosition(new THREE.Vector3()),dragGain,magnetic?objectGrid:0);
    }
    /** Same candidate for live preview and commit; slab edge snaps keep their state on the drag to avoid flicker. */
    function objectCandidate(d:ObjectDrag,delta:THREE.Vector3){
      const preview=objectPreview(d,delta);
      if(d.target.kind!=="slab"||preview.target.kind!=="slab"||!preview.valid)return preview;
      const c=slabDragCandidate(d.target.slab,preview.target.slab,visualSettings.current.independentSlabs,d.slabSnap??NO_SLAB_SNAP);d.slabSnap=c.snap;
      const label=(c.snapped?"Edge snapped · ":"")+preview.label+(c.overlaps.length?" · overlaps another slab":"");
      return {target:{...preview.target,slab:c.slab},valid:c.valid,label};
    }
    function finishObject(d:ObjectDrag,index?:number){
      clearObjectDimension();if(d.target.kind==="slab")chooseObject(d.target);const delta=objectMovement(d,index);if(!delta||delta.length()<.015)return;
      const preview=objectCandidate(d,delta);if(!preview.valid){reportTool(preview.label+" · edit rejected.");return;}
      const o=d.target,n=preview.target;
      if(o.kind==="roof"&&n.kind==="roof"||o.kind==="skylight"&&n.kind==="skylight"){construction.current.onShellSettings(n.settings);return;}
      if(o.kind==="ceiling-feature"&&n.kind==="ceiling-feature"){build.current.onBuildAction({kind:"adjust-ceiling",previous:o.ceiling,ceiling:n.ceiling});return;}
      if(o.kind==="opening"&&n.kind==="opening"){build.current.onBuildAction({kind:"adjust",previous:o.wall,wall:n.wall});return;}
      if(o.kind==="slab"&&n.kind==="slab"){visualSettings.current.onIndependentSlabEdit(o.slab,n.slab);return;}
      if(o.kind!=="item"||n.kind!=="item")return;
      const e=o.entry,next=n.entry,axis=d.tag.axis;
      if(axis==="MOVE")itemControls.current.onAction({kind:"edit-fixture",id:e.id,edit:"move-to",move:{from:e.point,to:[next.point[0],next.point[2]]}});
      else if(axis==="ROTATE")itemControls.current.onAction({kind:"edit-fixture",id:e.id,edit:"transform",transform:{rotationDeg:next.rotationDeg}});
      else if(axis==="WIDTH"||axis==="DEPTH"||axis==="HEIGHT")itemControls.current.onAction({kind:"resize-fixture-edge",previous:e,axis,opposite:!!d.tag.opposite,amount:delta.dot(d.tag.direction)});
    }
    const junctionLayer=new THREE.Group();junctionLayer.name="NominalDraftJunctionBacking";scene.add(junctionLayer);
    const shellGroup=new THREE.Group();shellGroup.name="LocalDraftConnectedShell";scene.add(shellGroup);
    let currentShell:DraftShell|null=null;
    let shellGeometryKey="";
    const roomFinishLayer=new THREE.Group();roomFinishLayer.name="Imported room finishes";scene.add(roomFinishLayer);
    let roomFinishInputs:readonly unknown[]=[];
    let roomContactLight:FloorLightmap|null=null;
    let roomDaylight:THREE.DataTexture|null=null;
    let roomBakeKey:readonly unknown[]=[];
    let surfaceDaylightInputs:readonly unknown[]=[];let surfaceDaylightMood:LightingMood|null=null;
    let wallDaylight:THREE.DataTexture|null=null,ceilingDaylight:THREE.DataTexture|null=null;
    const litSurfaces=new Set<THREE.MeshStandardMaterial>();
    function clearSurfaceDaylight(){
      staticArchBatch.clear();
      for(const m of litSurfaces){m.lightMap=null;m.needsUpdate=true;}
      litSurfaces.clear();wallDaylight?.dispose();ceilingDaylight?.dispose();wallDaylight=ceilingDaylight=null;
    }
    function refreshSurfaceDaylight(mood:LightingMood){
      const state=build.current.buildState,level=build.current.buildLevel,bounds=gardenBounds;
      const key=[state.walls,state.ceilings,level,currentShell,lastAddedWall,bounds,appliedProjection];
      if(!key.every((v,i)=>v===surfaceDaylightInputs[i])){
        surfaceDaylightInputs=key;clearSurfaceDaylight();surfaceDaylightMood=null;
        if(bounds&&level&&level!=="all"&&!appliedProjection&&currentShell){
          const heights=state.ceilings.filter(c=>c.levelId===level&&c.scopeKey===sceneScope).map(c=>c.heightM).sort((a,b)=>a-b);
          const h=heights[Math.floor(heights.length/2)]??2.4;
          wallDaylight=bakeFloorDaylight(state.walls,sceneScope,level,bounds,64,Math.min(1.3,h*.5),true);
          ceilingDaylight=bakeFloorDaylight(state.walls,sceneScope,level,bounds,64,Math.max(.1,h-.03));
          for(const root of [wallAdditionLayer,shellGroup])root.traverse(o=>{
            if(!(o instanceof THREE.Mesh)||!(o.material instanceof THREE.MeshStandardMaterial)||o.material.transparent||!o.material.visible)return;
            const map=o.userData.catalogueWallFace?wallDaylight:o.userData.surfaceKind==="ceiling"&&o.material.userData.whiteCeilingPaint?ceilingDaylight:null;
            if(!map||o.material.lightMap) return;
            const p=o.geometry.getAttribute("position");if(!p)return;
            const uv=new Float32Array(p.count*2);
            for(let i=0;i<p.count;i++){uv[i*2]=(p.getX(i)-bounds.minX)/(bounds.maxX-bounds.minX);uv[i*2+1]=(p.getZ(i)-bounds.minZ)/(bounds.maxZ-bounds.minZ);}
            o.geometry.setAttribute("uv1",new THREE.BufferAttribute(uv,2));
            o.material.lightMap=map;o.material.needsUpdate=true;litSurfaces.add(o.material);
          });
        }
        renderer.domElement.dataset.surfaceDaylight=String(litSurfaces.size);
      }
      if(surfaceDaylightMood===mood)return;surfaceDaylightMood=mood;
      const intensity=mood==="daylight"?.65:mood==="dusk"?.12:0;
      for(const m of litSurfaces)m.lightMapIntensity=intensity;
    }

    function refreshImportedFinishes(){
      const state=build.current.buildState,level=build.current.buildLevel;
      const slabs=visualSettings.current.independentSlabs,items=itemControls.current.items;
      const finishKey=items.filter(i=>i.target==="floor"&&getCatalogueItem(i.itemId)?.visual.kind==="surface").map(i=>i.hostId+"|"+i.itemId).sort().join(";");
      const inputs=[state.ceilings,state.walls,state.floorFinishRegions,level,slabs,finishKey,currentShell];
      if(inputs.every((v,i)=>v===roomFinishInputs[i]))return;
      roomFinishInputs=inputs;
      for(const child of [...roomFinishLayer.children]){roomFinishLayer.remove(child);safeDisposeObjectTree(child);}
      if(!level||level==="all"||!state.ceilings.some(c=>c.previewFloorFinish))return;
      // Explicit user finishes always win. Do not double-coat an edited room.
      if(state.floorFinishRegions?.some(r=>r.levelId===level)||items.some(i=>i.target==="floor"&&i.hostId===localFloorHostId(level)&&getCatalogueItem(i.itemId)?.visual.kind==="surface"))return;
      const excluded=new Set(state.ceilings.filter(c=>items.some(i=>i.target==="floor"&&i.hostId===roomFloorHostId(c.proposalId))).map(c=>c.proposalId));
      let top=(currentShell?.levelId===level?currentShell.surfaces.filter(s=>s.kind==="floor").flatMap(s=>s.vertices.flatMap((_,i)=>i%3===0&&s.vertices.slice(i,i+3).every(v=>Math.abs(v[1]-.002)<1e-6)?s.vertices.slice(i,i+3):[])):[]);
      if(!top.length){const base=slabs.filter(s=>s.levelId===level&&s.kind==="house"&&Math.abs(s.topM)<.005);if(base.length===1){const s=base[0];top=previewSlabTop(s.x,s.z,s.widthM,s.depthM);}}
      if(top.length){
        const bounds={minX:Infinity,minZ:Infinity,maxX:-Infinity,maxZ:-Infinity};
        for(const v of top){bounds.minX=Math.min(bounds.minX,v[0]);bounds.maxX=Math.max(bounds.maxX,v[0]);bounds.minZ=Math.min(bounds.minZ,v[2]);bounds.maxZ=Math.max(bounds.maxZ,v[2]);}
        const bakeKey=[state.walls,sceneScope,level,bounds.minX,bounds.minZ,bounds.maxX,bounds.maxZ];
        if(!equalRenderInputs(bakeKey,roomBakeKey)){
          roomContactLight?.texture.dispose();roomDaylight?.dispose();
          roomContactLight=bakeFloorContactLight(state.walls,sceneScope,level,bounds);
          roomDaylight=roomContactLight?bakeFloorDaylight(state.walls,sceneScope,level,bounds):null;
          roomBakeKey=bakeKey;
        }
      }else{roomContactLight?.texture.dispose();roomDaylight?.dispose();roomContactLight=null;roomDaylight=null;roomBakeKey=[];}
      const layer=renderSourceRoomFinishes(sourceRoomFinishBatches(state.ceilings,top,level,sceneScope,excluded,state.walls),details,roomContactLight);
      if(roomDaylight)for(const mesh of layer.children)if(mesh instanceof THREE.Mesh&&mesh.material instanceof THREE.MeshStandardMaterial){mesh.material.lightMap=roomDaylight;mesh.material.lightMapIntensity=visualSettings.current.mood==="daylight"?.8:visualSettings.current.mood==="dusk"?.16:0;}
      // a slim metal strip covers the join where two different floors meet under a door
      const joins=doorwayFinishes(state.ceilings,level,sceneScope,excluded,state.walls).filter((d,i,all)=>d.meets&&all[i-1]?.middle[0][0]!==d.middle[0][0]);
      for(const {middle:[a,b]} of joins){
        const length=Math.hypot(b[0]-a[0],b[1]-a[1]),strip=new THREE.Mesh(new THREE.BoxGeometry(length,.004,.028),new THREE.MeshStandardMaterial({color:0xa9adb0,metalness:.75,roughness:.35}));
        strip.position.set((a[0]+b[0])/2,.009,(a[1]+b[1])/2);strip.rotation.y=-Math.atan2(b[1]-a[1],b[0]-a[0]);strip.name="Floor join strip";strip.userData.surfaceKind="floor";strip.userData.previewOnly=true;strip.receiveShadow=true;layer.add(strip);
      }
      renderer.domElement.dataset.bakedDaylight=roomDaylight?"ready":"none";
      renderer.domElement.dataset.floorContactLight=roomContactLight?"baked":"none";
      renderer.domElement.dataset.draftWalls=String(state.walls.length);
      renderer.domElement.dataset.connectedShell=currentShell?"closed":"open";
      roomFinishLayer.add(layer);
      renderer.domElement.dataset.importedFinishBatches=String(layer.children.length);
    }

    let gardenBounds:{minX:number;maxX:number;minZ:number;maxZ:number}|null=null;
    let shellFloorHosts:CatalogueHost[]=[];
    let lastShellHosts:CatalogueHost[]|null=null;
    let combinedDraftHosts:CatalogueHost[]=[];
    let lastCombinedWallHosts:CatalogueHost[]|null=null;
    function registerShellComponent(mesh:THREE.Mesh,id:string,label:string,target:"roof"|"ceiling"="roof"){
      shellFloorHosts.push({id:"draft-component:"+id,target,mesh,component:{id:"draft-component:"+id,label,selectionOnly:true}});
    }
    let shellInputs:readonly unknown[]=[];
    let shellVisibilityInputs:readonly unknown[]=[];
    let regions:ReturnType<typeof subdivideFloorRegions>=[];
    let regionWalls:typeof build.current.buildState.walls|null=null,regionCeilings:typeof build.current.buildState.ceilings|null=null;
    function floorFinishMeshes(surface:{kind:string;vertices:[number,number,number][]},levelId:string,parent:THREE.Group,y=0){
      if(surface.kind!=="floor")return;
      const top=surface.vertices.flatMap((_,i)=>i%3===0&&surface.vertices.slice(i,i+3).every(v=>Math.abs(v[1]-.002)<1e-6)?surface.vertices.slice(i,i+3):[]);
      for(const r of build.current.buildState.floorFinishRegions??[]){
        if(r.levelId!==levelId||r.scopeKey!==sceneScope)continue;
        const item=getCatalogueItem(r.itemId);if(!item||item.visual.kind!=="surface")continue;
        const vertices=finishVertices(top,r);if(!vertices.length)continue;
        const g=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(vertices.flat(),3));g.computeVertexNormals();
        const pattern=item.visual.pattern,repeat=item.visual.repeatM??[.5,.5];physicalUV(g,repeat[0]*(pattern==="plank"?4:1),repeat[1]*(pattern==="plank"?2:1));
        const material=new THREE.MeshStandardMaterial({color:item.visual.color,roughness:item.visual.roughness,side:THREE.DoubleSide,polygonOffset:true,polygonOffsetFactor:-2,polygonOffsetUnits:-2});
        const maps=details.get(pattern==="plank"?"plank":pattern==="woven"?"woven":pattern==="tile"?"tile":pattern==="fleck"?"fleck":"concrete");
        material.map=maps.map;material.normalMap=maps.normalMap??null;material.roughnessMap=maps.roughnessMap??null;material.normalScale.setScalar(pattern==="plank"?.65:pattern==="tile"?.55:.25);
        const mesh=new THREE.Mesh(g,material);mesh.position.y=y+.008;mesh.receiveShadow=true;mesh.userData.surfaceKind="floor";mesh.userData.floorFinishRegion=r.id;mesh.name="Floor finish "+item.label;parent.add(mesh);
      }
    }
    // Up in the roof the timbers are always there, as they are in a finished house; from the rooms the ceiling hides them.
    let inRoofSpace=false,spaceShell:DraftShell|null=null,space:ReturnType<typeof roofSpace>|null=null;const spaceEye=new THREE.Vector3(1e9,0,0);
    function checkRoofSpace(eye:THREE.Vector3){
      if(spaceShell!==currentShell){spaceShell=currentShell;space=currentShell?roofSpace(currentShell):null;spaceEye.x=1e9;}
      if(spaceEye.distanceToSquared(eye)<.0025)return;spaceEye.copy(eye);const h=eye.y>1.9?space?.at(eye.x,eye.z):null;inRoofSpace=!!h&&eye.y>h.bottom+.02&&eye.y<h.top+.02;
    }
    /** Silver foil blanket under the roof sheets, seen only from inside the roof. */
    function addRoofFoil(parent:THREE.Group,vertices:readonly (readonly number[])[]){
      const under:number[]=[];
      for(let i=0;i+2<vertices.length;i+=3){
        const [a,b,c]=vertices.slice(i,i+3),up=(b[2]-a[2])*(c[0]-a[0])-(b[0]-a[0])*(c[2]-a[2]);if(Math.abs(up)<1e-9)continue;
        for(const v of up>0?[a,c,b]:[a,b,c])under.push(v[0],v[1]-.006,v[2]);
      }
      if(!under.length)return;
      const g=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(under,3));g.computeVertexNormals();
      const m=new THREE.Mesh(g,new THREE.MeshStandardMaterial({color:0xd3d8da,roughness:.48,metalness:.2,emissive:0x8b9296,emissiveIntensity:.42,side:THREE.FrontSide}));
      m.name="Roof foil blanket";m.userData.surfaceKind="roof";m.castShadow=false;m.receiveShadow=true;parent.add(m);
    }
    function addRoofEdges(parent:THREE.Group,shell:DraftShell|null|undefined,options:typeof DEFAULT_ROOF_OPTIONS,y=0,below:[number,number,number][]=[],lowerWalls:DraftShell["bearingWalls"]=[]){
      const joins=shell?.roofUnion?.joins;if(!shell||!joins?.length)return;
      const paint=(part:"fascia"|"bargeboard"|"flashing"|"gutter"|"downpipe",standard:number)=>options.materials[part]?.color??standard;
      // An upper downpipe carries on to the ground, or stops just above a lower roof or floor that juts out under it.
      const ground=.05-lowestFloorDrop(shell.explicitCeilings??[]),foot=(x:number,z:number)=>{const on=surfaceHeightAt(below,x,z);return on===null?ground-y:on+.08-y;};
      const past=wallsPastRoof(shell.bearingWalls??[],shell.roofSections??[]);
      for(const piece of past.raised){const m=closingWallMesh(piece,shell.bearingWalls??[],wallTextures);m.position.y=y;m.name="Wall past the roof";parent.add(m);}
      for(const [name,vertices,color] of [
        ["Fascia",roofBoardMeshes(joins,"fascia",options.fasciaM),paint("fascia",0x3e4449)],
        ["Bargeboard",roofBoardMeshes(joins,"bargeboard",options.fasciaM),paint("bargeboard",0x3e4449)],
        ["Edge capping",roofCappingMeshes(joins),paint("flashing",0x3e4449)],
        ["Wall capping",past.capping,paint("flashing",0x3e4449)],
        ["Gutter",roofGutterMeshes(joins,options.gutterWidthM,options.gutterDepthM),paint("gutter",0x383e43)],
        ["Downpipe",roofDownpipes(joins,shell.bearingWalls??[],options.gutterWidthM,options.gutterDepthM,.09,foot,lowerWalls),paint("downpipe",paint("gutter",0x383e43))],
      ] as const){
        if(!vertices.length)continue;
        const g=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(vertices.flat(),3));g.computeVertexNormals();
        const m=new THREE.Mesh(g,colorbondMetalTrimMaterial(color));m.position.y=y;m.name="Roof edge "+name.toLowerCase();m.userData.surfaceKind="roof";m.castShadow=true;m.receiveShadow=true;parent.add(m);
      }
    }
    let underStoreyInputs:readonly unknown[]=[],underStorey:DraftShell|null=null;
    /** In the all-storeys view a storey with another above it has no roof of its own: that roof would fill the rooms upstairs. */
    function shownShell():DraftShell|null{
      const shell=construction.current.shell,settings=construction.current.shellSettings,state=build.current.buildState;
      if(!shell||settings.roof==="off"||interaction.current.level!=="all"||!state.designStoreys?.some(s=>s.above===shell.levelId&&state.walls.some(w=>w.levelId===s.id&&w.scopeKey===sceneScope)))return shell;
      const inputs=[shell,settings,state.walls,state.ceilings];
      if(!inputs.every((v,i)=>v===underStoreyInputs[i])){
        underStoreyInputs=inputs;const here=(o:{levelId:string;scopeKey:string})=>o.levelId===shell.levelId&&o.scopeKey===sceneScope;
        underStorey=localBuildingShell(state.walls.filter(here),state.ceilings.filter(here),{...settings,roof:"off",roofOptions:undefined,slabEnabled:true});
      }
      return underStorey??shell;
    }
    function refreshShell(){
      const next=shownShell();
      const {walls,ceilings}=build.current.buildState;
      if(regionWalls!==walls||regionCeilings!==ceilings){regions=subdivideFloorRegions(ceilings,walls);regionWalls=walls;regionCeilings=ceilings;}
      const roofOptions=construction.current.shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS;
      const inputs=[next,roofOptions,regions,build.current.buildState.floorFinishRegions,walls,build.current.buildLevel,itemControls.current.items,construction.current.windClass];
      const changed=inputs.some((v,i)=>v!==shellInputs[i]);
      if(changed)shellInputs=inputs;
      // P10: Fast deterministic O(N/8) fingerprint instead of full JSON.stringify over all vertices
      const key=changed?fastShellFingerprint(next,roofOptions as unknown as Record<string,unknown>,regions,build.current.buildState.floorFinishRegions,walls,build.current.buildLevel,construction.current.windClass)+":i"+itemControls.current.items.length:shellGeometryKey;
      if(key!==shellGeometryKey){
        shellGeometryKey=key;currentShell=next;shellVisibilityInputs=[];
        itemView.clear();shellFloorHosts=[];gardenBounds=null;
        if(next){const vertices=next.surfaces.filter(s=>s.kind==="floor").flatMap(s=>s.vertices);if(vertices.length)gardenBounds={minX:Math.min(...vertices.map(v=>v[0])),maxX:Math.max(...vertices.map(v=>v[0])),minZ:Math.min(...vertices.map(v=>v[2])),maxZ:Math.max(...vertices.map(v=>v[2]))};}
        if(!gardenBounds&&walls.length){
          const scoped=walls.filter(w=>w.scopeKey===sceneScope&&w.levelId===build.current.buildLevel);
          const pts=scoped.flatMap(w=>[w.start,w.end]);
          if(pts.length)gardenBounds={minX:Math.min(...pts.map(p=>p[0])),maxX:Math.max(...pts.map(p=>p[0])),minZ:Math.min(...pts.map(p=>p[1])),maxZ:Math.max(...pts.map(p=>p[1]))};
        }
        // P03: Safe disposal preserving shared unit geometry & pooled material caches
        for(const child of [...shellGroup.children]){shellGroup.remove(child);safeDisposeObjectTree(child);}
        const roofParts=(next?roofPresentationParts(next,roofOptions):[]).flatMap(part=>{
          if(part.kind!=="skin")return [part];
          const groups=roofFaceComponents(part.vertices);
          // Separate the two roof slopes when an eave crosses the ridge.
          return groups.length>1?groups.map((face,i)=>({...part,id:i===0?part.id:part.id+"~"+i,vertices:face.vertices})): [part];
        });
        const coveringFinish=(p:typeof roofParts[number])=>roofComponentMaterial(roofOptions,p.id)??roofCoveringFinish(roofOptions,p.id.split("~")[0],p.vertices);
        const roofSurface=next?.surfaces.find(s=>s.kind==="roof");
        const roofFaces=roofSurface?roofFaceComponents(roofSkinAndGables(next?.skylights?.roofVertices??roofSurface.vertices).skin):[];
        const metal=(finish:ReturnType<typeof roofComponentMaterial>)=>!finish||finish.material==="steel"||finish.material==="aluminium";
        const connected=[...roofFaces.filter(f=>metal(roofComponentMaterial(roofOptions,f.id))),...roofParts.filter(p=>(p.kind==="skin"||p.kind==="verandah-roof")&&metal(coveringFinish(p)))];
        const relief=connectedRoofRelief(connected.map(p=>p.vertices));
        const roofRelief=new Map(connected.map((p,i)=>[p.id,relief?.[i]]));
        for(const section of next?.roofUnion?.meshes??[]){
          const visual=roofSurfaceVisual(section.vertices,details,roofComponentMaterial(roofOptions,section.id),false);
          const mesh=new THREE.Mesh(visual.geometry,visual.material);mesh.userData.surfaceKind="roof";mesh.castShadow=true;mesh.receiveShadow=true;shellGroup.add(mesh);
          registerShellComponent(mesh,next!.levelId+":"+section.id,"Independent roof "+section.id);
        }
        const houseFloor=next?.surfaces.filter(s=>s.kind==="floor").flatMap(s=>s.vertices).filter((_,i,all)=>all.slice(i-i%3,i-i%3+3).every(v=>v[1]>0))??[];
        for(const section of next?.roofUnion?.meshes??[]){
          // The lined underside covers eaves, patios and porches only. Inside the roof the timbers and foil show. A hip roof's eaves are lined level, the rest along the slope.
          const plan=next!.roofSections?.find(s=>s.id===section.id),level=plan?.kind==="hip"?plan.y-roofOptions.fasciaM+.012:null;
          const down=outsideFloor(section.vertices,houseFloor).map(v=>[v[0],level??v[1]-roofOptions.fasciaM+.012,v[2]] as [number,number,number]);
          if(!down.length)continue;
          const g=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(down.flat(),3));g.computeVertexNormals();
          const maps=details.get("plaster"),paint=roofOptions.materials.soffit;
          const m=new THREE.Mesh(g,new THREE.MeshStandardMaterial({color:paint?.color??0xf4f2ec,roughness:.88,side:THREE.DoubleSide,normalMap:maps.normalMap??null,roughnessMap:maps.roughnessMap??null}));
          m.name="Sloping soffit lining";m.userData.surfaceKind="roof";m.receiveShadow=true;m.castShadow=false;shellGroup.add(m);
        }
        for(const post of (roofOptions.posts??[]).filter(p=>p.levelId===next?.levelId)){
          const m=new THREE.Mesh(new THREE.BoxGeometry(post.widthM,post.heightM,post.widthM),colorbondMetalTrimMaterial(roofOptions.materials["verandah-post"]?.color??0x3a4046));
          m.position.set(post.x,post.heightM/2,post.z);m.name="Patio post";m.castShadow=true;m.receiveShadow=true;shellGroup.add(m);
        }
        for(const beam of (roofOptions.beams??[]).filter(b=>b.levelId===next?.levelId)){
          const a=new THREE.Vector3(...beam.from),b=new THREE.Vector3(...beam.to),along=b.clone().sub(a),length=along.length();if(length<.05)continue;
          const m=new THREE.Mesh(new THREE.BoxGeometry(beam.widthM,beam.depthM,length),colorbondMetalTrimMaterial(roofOptions.materials["verandah-beam"]?.color??0x3a4046));
          const z=along.normalize(),x=new THREE.Vector3(z.z,0,-z.x).normalize();m.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(x,new THREE.Vector3().crossVectors(z,x),z));
          m.position.copy(a).lerp(b,.5);m.name="Patio beam";m.castShadow=true;m.receiveShadow=true;shellGroup.add(m);
        }
        for(const face of [...(next?.roofUnion?.meshes??[]).map(m=>m.vertices),roofFaces.flatMap(f=>f.vertices)])addRoofFoil(shellGroup,face);
        addRoofEdges(shellGroup,next,roofOptions);
        for(const join of next?.roofUnion?.joins??[]){
          if(join.kind==="fascia"||join.kind==="bargeboard")continue;
          const vertices=roofJoinTrim(join,roofOptions.fasciaM);if(!vertices.length)continue;
          const g=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(vertices.flat(),3));g.computeVertexNormals();
          const m=new THREE.Mesh(g,colorbondMetalTrimMaterial(roofOptions.materials.flashing?.color??0x3e4449));m.userData.surfaceKind="roof";m.castShadow=true;m.receiveShadow=true;shellGroup.add(m);
        }
        const junctionGutters=roofGutterMeshes(next?.roofUnion?.joins??[],roofOptions.gutterWidthM,roofOptions.gutterDepthM);
        if(junctionGutters.length){const g=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(junctionGutters.flat(),3));g.computeVertexNormals();const m=new THREE.Mesh(g,colorbondMetalTrimMaterial(roofOptions.materials.gutter?.color??0x383e43));m.userData.surfaceKind="roof";m.castShadow=true;m.receiveShadow=true;shellGroup.add(m);}
        for(const component of next?.gableDrafts??[]){
          const m=closingWallMesh(component,walls.filter(w=>w.levelId===next!.levelId),wallTextures,roofComponentMaterial(roofOptions,component.id)?.color);
          shellGroup.add(m);registerShellComponent(m,next!.levelId+":"+component.id,"Independent gable "+component.id.split("@")[1]);
        }
        for(const surface of next?.surfaces??[]){
          const split=surface.kind==="roof"?roofSkinAndGables(next?.skylights?.roofVertices??surface.vertices):null;
          if(surface.kind==="roof"&&next&&split){

            for(const face of roofFaces){
              const {geometry,material}=roofSurfaceVisual(face.vertices,details,roofComponentMaterial(roofOptions,face.id),false,roofRelief.get(face.id));
              const mesh=new THREE.Mesh(geometry,material);mesh.userData.surfaceKind="roof";mesh.castShadow=true;mesh.receiveShadow=true;shellGroup.add(mesh);
              registerShellComponent(mesh,next.levelId+":"+face.id,"Roof face "+(face.id.split("@")[1]??""));
            }
            if(!next.gableDrafts?.length){
              const gableVerts=[...(split.gables.length?split.gables:(next.gableCandidates??[]).flatMap(g=>g.vertices)),...(next.gableInfill??[])];
              for(const gable of gableComponents(gableVerts)){
                const {geometry,material}=roofSurfaceVisual(gable.vertices,details,roofComponentMaterial(roofOptions,gable.id)??{color:0xe3ddd1,material:"painted"},true);
                const mesh=new THREE.Mesh(geometry,material);mesh.userData.surfaceKind="roof";mesh.userData.autoGable=true;mesh.castShadow=true;mesh.receiveShadow=true;shellGroup.add(mesh);
                registerShellComponent(mesh,next.levelId+":"+gable.id,"Gable "+(gable.id.split("@")[1]??""));
              }
            }
            continue;
          }
          const surfaceVertices=surface.kind==="ceiling"?next?.skylights?.ceilingVertices??surface.vertices:surface.vertices;
          const geometry=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(surfaceVertices.flat(),3));geometry.computeVertexNormals();
          const material=surface.kind==="ceiling"?whiteCeilingPaint():new THREE.MeshStandardMaterial({color:surface.kind==="floor"?0xb4b1a8:0xf4f0e6,roughness:.85,side:THREE.DoubleSide});
          physicalUV(geometry,.5,.5);
          if(surface.kind==="floor"){const maps=details.get("concrete");material.color.setHex(0xc8c5bc);material.map=maps.map;material.bumpMap=maps.bumpMap;material.bumpScale=.0015;material.roughness=.87;material.normalMap=maps.normalMap??null;material.roughnessMap=maps.roughnessMap??null;}
          if(surface.kind==="ceiling"){updateCeilingPaintLight(material,visualSettings.current.mood,false);const maps=details.get("plaster");material.normalMap=maps.normalMap??null;material.roughnessMap=maps.roughnessMap??null;material.normalScale.set(.15,.15);material.roughness=.86;}
          const mesh=new THREE.Mesh(geometry,material);mesh.userData.surfaceKind=surface.kind;mesh.receiveShadow=true;mesh.castShadow=surface.kind!=="floor";shellGroup.add(mesh);
          if(next&&surface.kind==="ceiling")registerShellComponent(mesh,next.levelId+":ceiling","Ceiling","ceiling");
          if(surface.kind==="floor"&&next){const vertices=surface.vertices.flatMap((_,i)=>i%3===0&&surface.vertices.slice(i,i+3).every(v=>Math.abs(v[1]-.002)<1e-6)?surface.vertices.slice(i,i+3):[]);if(vertices.length){const g=new THREE.BufferGeometry();g.setAttribute("position",new THREE.Float32BufferAttribute(vertices.flat(),3));g.computeVertexNormals();const host=new THREE.Mesh(g,new THREE.MeshBasicMaterial({side:THREE.DoubleSide,visible:false}));host.userData.surfaceKind="floor";shellGroup.add(host);shellFloorHosts.push({id:localFloorHostId(next.levelId),target:"floor",mesh:host});for(const c of regions.filter(c=>c.levelId===next.levelId)){const room=roomFloorVertices(vertices,c);if(!room.length)continue;const geometry=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(room.flat(),3));geometry.computeVertexNormals();const region=new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({side:THREE.DoubleSide,visible:false}));region.userData.surfaceKind="floor";shellGroup.add(region);shellFloorHosts.push({id:roomFloorHostId(c.proposalId),target:"floor",mesh:region});}}}
          if(next)floorFinishMeshes(surface,next.levelId,shellGroup);
          if(surface.kind==="ceiling"&&!next?.skylights){const lining=makeShellCeilingLining(surface.vertices);if(lining)shellGroup.add(lining); }
        }
        if(next){
          const framingPreview=nominalShellFraming(next);shellGroup.userData.trussPreview=framingPreview.userData.trussPreview;
          for(const accessory of framingPreview.children.slice())shellGroup.add(accessory);
          // CS06 + G09: AS 3740 wet-area waterproofing membrane (floor + 150mm perimeter / 1800mm shower upturn)
          const waterproofing=buildWetAreaWaterproofingVisual(regions,itemControls.current.items,next.levelId,sceneScope);
          if(waterproofing.children.length)shellGroup.add(waterproofing);
          // CS01 + G11: AS 2870 slab-stage black polythene DPM apron + PVC plumbing riser stubs
          const slabDetail=buildSlabStageDetailVisual(gardenBounds,itemControls.current.items,Math.max(.1,(construction.current.slabMm||100)/1000));
          if(slabDetail.children.length)shellGroup.add(slabDetail);
          for(const f of next.skylights?.fixtures??[]){
            for(const [kind,vertices] of [["glass",f.glass],["shaft",f.shaft],["frame",f.frame]] as const){
              const g=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(vertices.flat(),3));g.computeVertexNormals();
              const material=new THREE.MeshStandardMaterial({color:kind==="glass"?0xcce9f5:kind==="shaft"?0xf4f0e6:0x555d63,side:THREE.DoubleSide,transparent:kind==="glass",opacity:kind==="glass"?.22:1,depthWrite:kind!=="glass",roughness:kind==="glass"?.1:.8});
              const mesh=new THREE.Mesh(g,material);mesh.name="Skylight "+kind;mesh.userData.surfaceKind=kind==="shaft"?"ceiling":"roof";mesh.castShadow=kind!=="glass";mesh.receiveShadow=true;shellGroup.add(mesh);
              if(kind!=="frame")registerShellComponent(mesh,"skylight:"+f.id,"Skylight",kind==="shaft"?"ceiling":"roof");
            }
          }
          for(const part of roofParts){
            const choice=roofComponentMaterial(roofOptions,part.id);
            const isSkin=part.kind==="skin"||part.kind==="verandah-roof",board=part.kind==="fascia"||part.kind==="bargeboard";
            const visual=isSkin?roofSurfaceVisual(part.vertices,details,coveringFinish(part),false,roofRelief.get(part.id)):null;
            const g=visual?.geometry??new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute((board?thickenTrim(part.vertices):part.vertices).flat(),3));
            const isMetalTrim=["fascia","gutter","ridge","downpipe","flashing","bargeboard"].includes(part.kind);
            const material=visual?.material??(isMetalTrim&&(!choice||choice.material==="steel"||choice.material==="aluminium")
              ? colorbondMetalTrimMaterial(choice?.color??0x3a4046)
              : new THREE.MeshStandardMaterial({color:choice?.color??(part.kind==="soffit"?0xf4f2ec:isMetalTrim?0x3a4046:0x4c575c),roughness:part.kind==="soffit"?.88:isMetalTrim?.36:.62,metalness:isMetalTrim?.42:.05,envMapIntensity:isMetalTrim?1.3:1.0,side:THREE.DoubleSide}));
            if(!visual){g.computeVertexNormals();physicalUV(g,.3,1.4);if(choice){material.roughness=choice.material==="timber"||choice.material==="tile"?.88:.45;material.metalness=choice.material==="steel"||choice.material==="aluminium"?.45:0;}}
            if(part.kind==="soffit"){const maps=details.get("plaster");material.normalMap=maps.normalMap??null;material.roughnessMap=maps.roughnessMap??null;material.normalScale.set(.12,.12);}
            const mesh=new THREE.Mesh(g,material);if(relief&&(part.kind==="ridge"||part.kind==="flashing"))mesh.position.y=.018;mesh.name="Architectural roof "+part.kind;mesh.userData.surfaceKind="roof";mesh.castShadow=true;mesh.receiveShadow=true;shellGroup.add(mesh);registerShellComponent(mesh,next.levelId+":"+part.id,(part.kind==="skin"?"Roof overhang":part.kind==="soffit"?"Soffit":part.kind==="fascia"?"Fascia":part.kind==="downpipe"?"Downpipe":part.kind==="ridge"?"Ridge capping":part.kind==="bargeboard"?"Bargeboard":part.kind==="flashing"?"Flashing":part.kind==="verandah-post"?"Verandah post":part.kind==="verandah-beam"?"Verandah beam":part.kind==="verandah-roof"?"Verandah roof":part.kind==="verandah-base"?"Post base plate":part.kind==="verandah-cap"?"Post cap plate":"Gutter")+" · "+part.id.split("@")[1]);
          }
        }
      }
      const visibilityInputs=[construction.current.stage,construction.current.layers,construction.current.liningBoard,!!elevatedReturn,topEditing(),directSelection.current.kind,gripMode,selectedDraftId,inRoofSpace];
      if(visibilityInputs.every((v,i)=>v===shellVisibilityInputs[i]))return;
      shellVisibilityInputs=visibilityInputs;
      for(const mesh of shellGroup.children){
        const accessory=mesh.userData.constructionAccessory;
        if(mesh instanceof THREE.Mesh&&mesh.userData.illustrativeLining){
          const stage=construction.current.stage;
          mesh.visible=isLiningStage(stage)&&displaySurface(stage,"ceiling")&&layerVisible(construction.current.layers,"lining",true);
          if(isLiningStage(stage))setLiningAppearance(mesh,stage,construction.current.liningBoard);
        }else mesh.visible=accessory==="tie-down"?layerVisible(construction.current.layers,"tie-down",construction.current.stage==="framing"):accessory==="waterproofing"?layerVisible(construction.current.layers,"waterproofing",construction.current.stage==="lock-up"||construction.current.stage==="insulation"):accessory==="slab-detail"?layerVisible(construction.current.layers,"slab-detail",construction.current.stage==="slab"):accessory==="roof-frame"||accessory==="ceiling-frame"?!elevatedReturn&&layerVisible(construction.current.layers,accessory,construction.current.stage==="framing"||inRoofSpace):displaySurface(construction.current.stage,mesh.userData.surfaceKind);
      }
    }
    const buildOverlay = createBuildOverlay(scene);
    const planOverview=createVrPlanOverview(scene,manifest);
    const sceneScope = scopeKey(manifest);
    let lastAddedWall = "";
    let draftMeshes = new Map<string,{signature:string;object:THREE.Object3D}>();
    const wallHostCache=new WeakMap<THREE.Group,CatalogueHost[]>();
    let lastBuildWalls = build.current.buildState.walls;
    let lastBuildCeilings = build.current.buildState.ceilings;
    let lastBuildLevel = build.current.buildLevel;
    let lastBuildStoreys=build.current.buildState.designStoreys;
    let lastWindClass:AuWindClass=construction.current.windClass;
    let lastCeilingCutouts:DraftShell["skylights"]|undefined;
    let lastDraftProjection: FootprintProjection | null = null;
    let lastReviewSketch: WallVisual | null | undefined;
    let lastReviewWalls: WallVisual[] | undefined;
    const stackedShells=new THREE.Group();stackedShells.name="Design storey shell overview";scene.add(stackedShells);
    let stackedShellKey="",stackedRoofTop=0;let stackedShellInputs:readonly unknown[]=[];
    function refreshStackedShells(){
      const state=build.current.buildState,all=interaction.current.level==="all"&&!!state.designStoreys?.length;
      const settings=construction.current.shellSettings;
      const inputs=[all,state.walls,state.ceilings,state.designStoreys,settings,state.floorFinishRegions];
      if(inputs.every((v,i)=>v===stackedShellInputs[i]))return;
      stackedShellInputs=inputs;
      const sources=[...new Set(manifest.objects.map(o=>o.levelId).filter((v):v is string=>!!v))];
      const elevations=localDesignElevations(sources,state);
      const key=all?JSON.stringify([state.walls,state.ceilings,state.designStoreys,settings,state.floorFinishRegions]):"";
      if(key===stackedShellKey)return;stackedShellKey=key;stackedRoofTop=0;
      for(const o of [...stackedShells.children]){stackedShells.remove(o);safeDisposeObjectTree(o);}
      if(!all)return;
      const stackedLocals:[number,DraftShell,string,boolean][]=[];
      for(const [id,y] of Object.entries(elevations)){
        const upper=state.designStoreys?.find(s=>s.id===id),covered=state.designStoreys?.some(s=>s.above===id&&!!localBuildingShell(state.walls.filter(w=>w.levelId===s.id&&w.scopeKey===sceneScope),state.ceilings.filter(c=>c.levelId===s.id&&c.scopeKey===sceneScope),{...settings,roof:"off",roofOptions:undefined,slabEnabled:true}));
        const local=localBuildingShell(state.walls.filter(w=>w.levelId===id&&w.scopeKey===sceneScope),state.ceilings.filter(w=>w.levelId===id&&w.scopeKey===sceneScope),{...settings,...(covered?{roof:"off" as const,roofOptions:undefined}:{}),...(upper?{slabEnabled:true,slabMm:upper.floorDepthM*1000}:{})});
        for(const section of local?.roofUnion?.meshes??[]){
          const visual=roofSurfaceVisual(section.vertices,details,roofComponentMaterial(settings.roofOptions??DEFAULT_ROOF_OPTIONS,section.id),false);
          const mesh=new THREE.Mesh(visual.geometry,visual.material);mesh.position.y=y;mesh.userData.surfaceKind="roof";mesh.castShadow=true;mesh.receiveShadow=true;stackedShells.add(mesh);
          stackedRoofTop=Math.max(stackedRoofTop,...section.vertices.map(v=>v[1]+y));
        }
        const options=settings.roofOptions??DEFAULT_ROOF_OPTIONS;
        const junctionParts=(local?.roofUnion?.joins??[]).filter(j=>j.kind!=="fascia"&&j.kind!=="bargeboard").map(j=>({vertices:roofJoinTrim(j,options.fasciaM),color:options.materials.flashing?.color??0x3e4449}));
        if(local)stackedLocals.push([y,local,id,!!covered]);
        for(const part of junctionParts){if(!part.vertices.length)continue;const g=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(part.vertices.flat(),3));g.computeVertexNormals();const mesh=new THREE.Mesh(g,colorbondMetalTrimMaterial(part.color));mesh.position.y=y;mesh.userData.surfaceKind="roof";stackedShells.add(mesh);}
            for(const component of local?.gableDrafts??[]){
              const mesh=closingWallMesh(component,state.walls.filter(w=>w.levelId===id),wallTextures,roofComponentMaterial(settings.roofOptions??DEFAULT_ROOF_OPTIONS,component.id)?.color);mesh.position.y=y;stackedShells.add(mesh);
            }
        for(const s of local?.surfaces??[]){
          if(s.kind==="ceiling")continue;
          if(s.kind==="roof"){
            const split=roofSkinAndGables(s.vertices),options=settings.roofOptions??DEFAULT_ROOF_OPTIONS;
            for(const face of roofFaceComponents(split.skin)){
              const visual=roofSurfaceVisual(face.vertices,details,roofComponentMaterial(options,face.id),false);
              const mesh=new THREE.Mesh(visual.geometry,visual.material);mesh.position.y=y;mesh.userData.surfaceKind="roof";mesh.castShadow=true;mesh.receiveShadow=true;stackedShells.add(mesh);
            }
            if(!local?.gableDrafts?.length){
              const gableVerts=[...(split.gables.length?split.gables:(local?.gableCandidates??[]).flatMap(g=>g.vertices)),...(local?.gableInfill??[])];
              for(const gable of gableComponents(gableVerts)){
                const visual=roofSurfaceVisual(gable.vertices,details,roofComponentMaterial(options,gable.id)??{color:0xe3ddd1,material:"painted"},true);
                const mesh=new THREE.Mesh(visual.geometry,visual.material);mesh.position.y=y;mesh.userData.surfaceKind="roof";mesh.userData.autoGable=true;mesh.castShadow=true;mesh.receiveShadow=true;stackedShells.add(mesh);
              }
            }
            stackedRoofTop=Math.max(stackedRoofTop,...s.vertices.map(v=>v[1]+y));continue;
          }
          const g=new THREE.BufferGeometry();g.setAttribute("position",new THREE.Float32BufferAttribute(s.vertices.flat(),3));g.computeVertexNormals();
          const m=new THREE.Mesh(g,new THREE.MeshStandardMaterial({color:0xb7b0a3,roughness:.85,side:THREE.DoubleSide}));
          m.position.y=y;m.userData.surfaceKind=s.kind;m.castShadow=true;m.receiveShadow=true;stackedShells.add(m);floorFinishMeshes(s,id,stackedShells,y);
          stackedRoofTop=Math.max(stackedRoofTop,...s.vertices.map(v=>v[1]+y));
        }
      }
      const roofOptions=settings.roofOptions??DEFAULT_ROOF_OPTIONS,floorTop=(shell:DraftShell)=>shell.surfaces.filter(s=>s.kind==="floor").flatMap(s=>s.vertices).filter((_,i,all)=>all.slice(i-i%3,i-i%3+3).every(v=>v[1]>0));
      for(const [y,local,id,covered] of stackedLocals){
        if(settings.roof==="off")break;
        if(covered){
          // Parts of a lower storey that stick out from under the one above get a low flat roof.
          const upper=stackedLocals.filter(([,,other])=>state.designStoreys?.some(s=>s.id===other&&s.above===id)).flatMap(([,shell])=>floorTop(shell)),deck=lowerRoofDeck(floorTop(local),upper,local.heightM);
          if(!deck.length)continue;
          const visual=roofSurfaceVisual(deck,details,undefined,false),mesh=new THREE.Mesh(visual.geometry,visual.material);
          mesh.name="Lower storey roof";mesh.position.y=y;mesh.userData.surfaceKind="roof";mesh.castShadow=true;mesh.receiveShadow=true;stackedShells.add(mesh);continue;
        }
        // The same eaves, fascia and gutters as when the storey is shown alone. Downpipes are left off, as they would stop at this floor.
        for(const part of roofPresentationParts(local,roofOptions)){
          if(part.kind==="downpipe"||!part.vertices.length)continue;
          const skin=part.kind==="skin"||part.kind==="verandah-roof",choice=skin?roofComponentMaterial(roofOptions,part.id)??roofCoveringFinish(roofOptions,part.id,part.vertices):roofComponentMaterial(roofOptions,part.id);
          const visual=skin?roofSurfaceVisual(part.vertices,details,choice,false):null,board=part.kind==="fascia"||part.kind==="bargeboard";
          const g=visual?.geometry??new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute((board?thickenTrim(part.vertices):part.vertices).flat(),3));if(!visual)g.computeVertexNormals();
          const mesh=new THREE.Mesh(g,visual?.material??(part.kind==="soffit"?new THREE.MeshStandardMaterial({color:choice?.color??0xf4f2ec,roughness:.88,side:THREE.DoubleSide}):colorbondMetalTrimMaterial(choice?.color??0x3a4046)));
          mesh.name="Storey roof "+part.kind;mesh.position.y=y;mesh.userData.surfaceKind="roof";mesh.castShadow=true;mesh.receiveShadow=true;stackedShells.add(mesh);
          stackedRoofTop=Math.max(stackedRoofTop,...part.vertices.map(v=>v[1]+y));
        }
      }
      for(const [y,local] of stackedLocals){
        const below=stackedLocals.filter(([h])=>h<y-.5).flatMap(([h,l])=>[...(l.roofUnion?.meshes??[]),...l.surfaces.filter(s=>s.kind==="roof"||s.kind==="ceiling")].flatMap(s=>s.vertices.map(v=>[v[0],v[1]+h,v[2]] as [number,number,number])));
        addRoofEdges(stackedShells,local,settings.roofOptions??DEFAULT_ROOF_OPTIONS,y,below,stackedLocals.filter(([h])=>h<y-.5).flatMap(([,l])=>l.bearingWalls??[]));
      }
    }
    let lastInteractionLevel = interaction.current.level;
    function refreshWallAddition() {
      const { buildState, buildLevel } = build.current;
      const currentLevel = interaction.current.level;
      const ceilingCutouts=appliedProjection?undefined:construction.current.shell?.skylights;
      const stacked=(!buildLevel||currentLevel==="all")&&!!buildState.designStoreys?.length;

      refreshStackedShells();
      if (lastCeilingCutouts===ceilingCutouts&&lastBuildWalls === buildState.walls && lastBuildCeilings === buildState.ceilings &&
          lastBuildLevel === buildLevel && lastInteractionLevel === currentLevel && lastBuildStoreys===buildState.designStoreys&& lastWindClass===construction.current.windClass && lastDraftProjection === appliedProjection &&
          lastReviewSketch === addedWallRef.current && lastReviewWalls === addedWallsRef.current) return;
      lastCeilingCutouts=ceilingCutouts;
      lastWindClass=construction.current.windClass;
      const elevations=stacked?localDesignElevations([...new Set(manifest.objects.map(o=>o.levelId).filter((v):v is string=>!!v))],buildState):{};
      const offset=(id:string)=>stacked?(elevations[id]??0):0;
      // Drawn parts are frozen once placed, so a reused one must be told when its storey moves.
      const setHeight=(o:THREE.Object3D,y:number)=>{if(o.position.y===y)return;o.position.y=y;o.updateMatrix();o.updateMatrixWorld(true);};
      lastDraftProjection = appliedProjection;
      lastBuildWalls = buildState.walls;
      lastBuildCeilings = buildState.ceilings;
      lastBuildLevel = buildLevel;lastInteractionLevel = currentLevel;lastBuildStoreys=buildState.designStoreys;
      lastReviewSketch = addedWallRef.current;
      lastReviewWalls = addedWallsRef.current;
      const requested = [...lastReviewWalls, ...buildState.walls.filter(
        wall => stacked || !buildLevel || wall.levelId === buildLevel,
      )];
      if (lastReviewSketch) requested.push(lastReviewSketch);
      const byId = new Map<string, WallVisual>();
      for (const wall of requested) {
        const length = Math.hypot(wall.start[0] - wall.end[0], wall.start[1] - wall.end[1]);
        if (wall.scopeKey !== sceneScope || !validWallLength(length) ||
          !Number.isFinite(wall.heightM) || wall.heightM <= 0 || wall.heightM > 20) continue;
        byId.set(wall.proposalId, wall);
      }
      const active = [...byId.values()].map(wall => appliedProjection ? projectWall(wall, appliedProjection) : wall);
      const ceilings = buildState.ceilings.filter(ceiling => ceiling.scopeKey===sceneScope&&(stacked || !buildLevel || ceiling.levelId === buildLevel))
        .map(ceiling => appliedProjection ? projectCeiling(ceiling, appliedProjection) : ceiling);
      const signature = JSON.stringify([active, ceilings,ceilingCutouts?.cutDrafts,ceilingCutouts?.cutRanges,elevations,stacked,construction.current.windClass]);
      if (lastAddedWall === signature) return;
      finishedCornices.clear();
      lastAddedWall = signature;
      // Separate adjacency mesh: rebuilding junctions must not reset unchanged door poses.
      for(const child of [...junctionLayer.children]){junctionLayer.remove(child);if(child instanceof THREE.Mesh){child.geometry.dispose();(Array.isArray(child.material)?child.material:[child.material]).forEach(m=>m.dispose());}}
      for(const id of new Set(active.map(w=>w.levelId))){const here=active.filter(w=>w.levelId===id),drops=[...new Set(here.map(w=>w.floorDropM??0))];for(const drop of drops){const junctions=junctionBackingMesh(drop?here.filter(w=>w.floorDropM===drop).map(w=>({...w,heightM:drop,endHeightM:undefined,openings:[]})):wallsFromMainFloor(here));if(junctions){junctions.position.y=offset(id)-drop;junctionLayer.add(junctions);}}}
      itemView.clear();
      draftItemHosts = [];
      const joins=new Map([...new Set(active.map(w=>w.levelId))].flatMap(id=>[...wallCornerJoins(active.filter(w=>w.levelId===id)).entries()]));
      const nextMeshes=new Map<string,{signature:string;object:THREE.Object3D}>();
      const nextOpenDoors=new Set<string>();
      for (const wall of active) {
        const corner=joins.get(wall.proposalId);
        const key="wall:"+wall.proposalId,signature=JSON.stringify([wall,corner,construction.current.windClass]);
        const previous=draftMeshes.get(key);
        const reused=previous?.signature===signature;
        const group=reused && previous.object instanceof THREE.Group ? previous.object : displayWallDraft(wall,wallTextures,corner,details,construction.current.windClass);
        if(!reused){
          group.userData.reviewOnlyWallProposal = true;
          group.userData.proposalId = wall.proposalId;
          group.userData.wallDimensions=wallDimensionText(Math.hypot(wall.end[0]-wall.start[0],wall.end[1]-wall.start[1]),wall.heightM,wall.assembly);
          group.userData.wallProfile=profileDetails(wall.assembly).label;
          group.userData.masonryAssembly=profileDetails(wall.assembly).core==="masonry";
          wallAdditionLayer.add(group);
        }else for(const opening of wall.openings??[]){
          const id=doorKey(wall.proposalId,opening.openingId);
          if(openDoors.has(id))nextOpenDoors.add(id);
        }
        setHeight(group,offset(wall.levelId)-(wall.floorDropM??0));
        const runs=corniceContactRuns(wall,ceilings.filter(c=>c.levelId===wall.levelId).map(c=>wall.floorDropM?{...c,heightM:c.heightM+wall.floorDropM}:c)),corniceKey=JSON.stringify(runs);
        if(group.userData.corniceKey!==corniceKey){
          const old=group.children.find(c=>c.userData.nominalCornice);
          if(old instanceof THREE.Mesh){group.remove(old);old.geometry.dispose();(Array.isArray(old.material)?old.material:[old.material]).forEach(m=>m.dispose());}
          const cornice=corniceMesh(wall,runs,corner);if(cornice){updateCeilingPaintLight(cornice.material,visualSettings.current.mood,false);group.add(cornice);}group.userData.corniceKey=corniceKey;
        }
        nextMeshes.set(key,{signature,object:group});
        let hosts=wallHostCache.get(group);
        if(!hosts){hosts=draftCatalogueHosts(wall,group,corner);wallHostCache.set(group,hosts);}
        if(!stacked)draftItemHosts.push(...hosts);
      }
      for (const ceiling of ceilings) {
        const cutVertices=ceilingCutouts?.cutDrafts[ceiling.proposalId];
        const key="ceiling:"+ceiling.proposalId,signature=JSON.stringify([ceiling,cutVertices]);
        const previous=draftMeshes.get(key);
        // Only ceiling entries are meshes; check before narrowing for the host.
        const mesh=previous?.signature===signature && previous.object instanceof THREE.Mesh
          ? previous.object : displayCeilingDraft(ceiling,cutVertices,ceilingCutouts?.fixtures,ceilingCutouts?.cutRanges[ceiling.proposalId]);
        if(mesh!==previous?.object){
          mesh.userData.surfaceKind = "ceiling";
          mesh.userData.proposalId=ceiling.proposalId;
          mesh.userData.ceilingDimensions=`${Math.round(Math.abs(ceiling.end[0]-ceiling.start[0])*1000)} × ${Math.round(Math.abs(ceiling.end[1]-ceiling.start[1])*1000)} mm · H ${Math.round(ceiling.heightM*1000)}`;
          wallAdditionLayer.add(mesh);
        }
        setHeight(mesh,offset(ceiling.levelId));
        nextMeshes.set(key,{signature,object:mesh});
        if(!stacked)draftItemHosts.push({ id: ceilingDraftHostId(ceiling.proposalId), target: "ceiling", mesh, ceilingDraft: ceiling });
      }
      for(const levelId of new Set(ceilings.map(c=>c.levelId))){
        // Closes the step between two ceilings where no wall stands between the rooms.
        const vertices=ceilingStepLinings(ceilings.filter(c=>c.levelId===levelId),active.filter(w=>w.levelId===levelId));if(!vertices.length)continue;
        const key="ceiling-steps:"+levelId,signature=JSON.stringify(vertices),previous=draftMeshes.get(key);
        let mesh=previous?.signature===signature?previous.object:null;
        if(!mesh){
          const g=new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(vertices.flat(),3));g.computeVertexNormals();
          const maps=details.get("plaster"),material=new THREE.MeshStandardMaterial({color:0xefece5,roughness:.86,side:THREE.DoubleSide,normalMap:maps.normalMap??null,roughnessMap:maps.roughnessMap??null});material.normalScale.set(.18,.18);physicalUV(g,.5,.5);
          mesh=new THREE.Mesh(g,material);mesh.name="Ceiling step lining";mesh.userData.surfaceKind="ceiling";mesh.castShadow=true;mesh.receiveShadow=true;wallAdditionLayer.add(mesh);
        }
        setHeight(mesh,offset(levelId));nextMeshes.set(key,{signature,object:mesh});
      }
      for(const [key,entry] of draftMeshes){
        if(nextMeshes.get(key)?.object===entry.object)continue;
        wallAdditionLayer.remove(entry.object);
        safeDisposeObjectTree(entry.object);
      }
      draftMeshes=nextMeshes;
      openDoors=nextOpenDoors;
    }

    // Presentation-only shadow-catching floor; never a sourced slab, floor finish or quantity.
    // It exists solely below existing linework and cannot be selected.
    const presentationFloor = new THREE.Mesh(
      new THREE.PlaneGeometry(1, 1),
      new THREE.ShadowMaterial({ color: 0x293440, opacity: 0.15 }),
    );
    presentationFloor.rotation.x = -Math.PI / 2;
    presentationFloor.position.y = -0.01;
    presentationFloor.receiveShadow = true;
    scene.add(presentationFloor);
    const bbox = new THREE.Box3().setFromObject(physical);
    if (!bbox.isEmpty()) {
      const center = bbox.getCenter(new THREE.Vector3());
      const radius = Math.max(bbox.getSize(new THREE.Vector3()).length(), 4);
      controls.target.copy(center);
      const size = bbox.getSize(new THREE.Vector3());
      const shadowExtent = Math.min(150, Math.max(12, size.x, size.z) * 1.4);
      sunlight.shadow.camera.left = -shadowExtent;
      sunlight.shadow.camera.right = shadowExtent;
      sunlight.shadow.camera.top = shadowExtent;
      sunlight.shadow.camera.bottom = -shadowExtent;
      sunlight.shadow.camera.near = 0.5;
      sunlight.shadow.camera.far = 180;
      sunlight.shadow.camera.updateProjectionMatrix();
      presentationFloor.scale.set(Math.min(300, Math.max(20, size.x * 1.5)),
        Math.min(300, Math.max(20, size.z * 1.5)), 1);
      presentationFloor.position.x = center.x;
      presentationFloor.position.z = center.z;
      lightCenter.copy(center);
      sunlight.target.position.copy(center);
      sunlight.position.add(center);
      scene.add(sunlight.target);
      camera.position.set(center.x + radius, center.y + radius * 0.7,
        center.z + radius);
      camera.near = Math.max(0.01, radius / 5000);
      camera.far = Math.max(300, radius * 50);
      camera.updateProjectionMatrix();
    } else {
      camera.position.set(8, 6, 8);
      controls.target.set(0, 0, 0);
    }
    let presentationKey:readonly unknown[]=[];
    function syncPlanPresentation(){
      const box=gardenBounds??resize.current.box,site=visualSettings.current.siteBounds;
      const key=[box,site];
      if(key.every((v,i)=>v===presentationKey[i]))return;
      presentationKey=key;
      const frame=planPresentationFrame(box,site);if(!frame)return;
      grid.position.set(frame.x,.005,frame.z);
      grid.scale.set(frame.gridScale,1,frame.gridScale);
      presentationFloor.position.set(frame.x,-.01,frame.z);
      presentationFloor.scale.set(frame.floorWidth,frame.floorDepth,1);
      renderer.domElement.dataset.planCentre=frame.x.toFixed(3)+","+frame.z.toFixed(3);
    }
    syncPlanPresentation();
    controls.update();

    const raycaster = new THREE.Raycaster();
    const issueLayer=new THREE.Group();issueLayer.name="Source review flags";scene.add(issueLayer);
    let issueRevision=-1,issueLevel:string|null|undefined,flagCenter:THREE.Vector3|null=null,flagNormal:THREE.Vector3|null=null,flagKind:FlagKind|null=null,capturedTarget:string|null=null;
    function drawFlag(center:THREE.Vector3,normal:THREE.Vector3,radius:number,color=0xffb600,id?:string){
      const pts:THREE.Vector3[]=[];const u=new THREE.Vector3(1,0,0);if(Math.abs(u.dot(normal))>.9)u.set(0,1,0);u.cross(normal).normalize();const v=normal.clone().cross(u).normalize();
      for(let i=0;i<=48;i++){const a=i*Math.PI*2/48;pts.push(center.clone().addScaledVector(u,Math.cos(a)*radius).addScaledVector(v,Math.sin(a)*radius));}
      const ring=new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts),new THREE.LineBasicMaterial({color,depthTest:false,transparent:true,opacity:.95}));ring.renderOrder=999;ring.userData.flagId=id;issueLayer.add(ring);
    }
    function drawMark(mark:MarkShape,color:number,id?:string,preview=false){
      const points=mark.points.map(p=>new THREE.Vector3(...p));
      if(mark.reference==="storey-plan")points.forEach(p=>p.y+=.055);
      const add=(o:THREE.Object3D)=>{o.renderOrder=999;o.userData.flagId=id;o.updateMatrix();o.matrixAutoUpdate=false;issueLayer.add(o);};
      const parts:THREE.BufferGeometry[]=[];
      const segment=(a:THREE.Vector3,b:THREE.Vector3)=>{const d=b.clone().sub(a);if(d.length()<.001)return;
        const g=new THREE.CylinderGeometry(.025,.025,d.length(),6);
        g.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,1,0),d.normalize()));g.translate(...a.clone().lerp(b,.5).toArray());parts.push(g);};
      const flush=()=>{if(!parts.length)return;const g=mergeGeometries(parts,false);parts.forEach(g=>g.dispose());if(g)add(new THREE.Mesh(g,new THREE.MeshBasicMaterial({color,transparent:true,opacity:.82,depthTest:false,depthWrite:false})));};
      if(mark.kind==="object-box"&&points.length===2){
        const [a,b]=points,box=new THREE.Box3(a,b),size=box.getSize(new THREE.Vector3()).addScalar(.06),centre=box.getCenter(new THREE.Vector3());
        const corners=Array.from({length:8},(_,i)=>new THREE.Vector3(i&1?b.x+.03:a.x-.03,i&2?b.y+.03:a.y-.03,i&4?b.z+.03:a.z-.03));
        for(let i=0;i<8;i++)for(const bit of [1,2,4])if(!(i&bit))segment(corners[i],corners[i|bit]);
        const fill=new THREE.Mesh(new THREE.BoxGeometry(size.x,size.y,size.z),new THREE.MeshBasicMaterial({color,transparent:true,opacity:.12,depthTest:false,depthWrite:false}));fill.position.copy(centre);add(fill);flush();return;
      }
      for(const p of points)parts.push(new THREE.SphereGeometry(.065,8,6).translate(...p.toArray()));
      for(let i=1;i<points.length;i++)segment(points[i-1],points[i]);
      if(mark.kind==="plan-area"&&points.length>=3&&!preview){
        segment(points[points.length-1],points[0]);
        const tris=THREE.ShapeUtils.triangulateShape(points.map(p=>new THREE.Vector2(p.x,p.z)),[]);
        const geom=new THREE.BufferGeometry().setFromPoints(tris.flatMap(t=>t.map(i=>points[i])));
        add(new THREE.Mesh(geom,new THREE.MeshBasicMaterial({color,transparent:true,opacity:.28,side:THREE.DoubleSide,depthTest:false,depthWrite:false})));
      }
      if(mark.kind==="plan-point"&&points.length){const p=points[0];segment(p,p.clone().add(new THREE.Vector3(0,.5,0)));}
      flush();
    }
    function cancelMark(){flagMode.current=null;markPoints.current=[];markLevel.current=null;setMarkCount(0);batchCount.current=0;setBatchSaved(0);flagRevision.current++;setFlagHint("Marking stopped. Saved issues retained.");}
    function endBatch(){const count=batchCount.current;cancelMark();const msg=count+" issues marked. Saved issues retained.";setFlagHint(msg);reportTool(msg);}
    endBatchRef.current=endBatch;
    function beginMark(kind:FlagKind,type:IssueType,shape=preferredMark(kind,type)){
      if(!build.current.buildLevel){reportTool("Select the affected storey first.");setFlagHint("Select the affected storey first.");return;}
      flagMode.current=kind;issueType.current=type;markMode.current=shape;markPoints.current=[];markLevel.current=build.current.buildLevel;setMarkCount(0);batchCount.current=0;setBatchSaved(0);flagRevision.current++;
      if(shape!=="object-box"&&renderer.xr.isPresenting&&!topEditing())toggleElevatedView();
      const msg=shape==="object-box"?"Aim at each incorrect component and trigger. Left trigger opens Finish batch.":shape==="plan-area"?"Aim down in plan view and trigger each corner. Open tools to Finish area.":shape==="plan-line"?"Aim down and trigger both endpoints of the missing component.":"Aim down and trigger the intended position.";
      setFlagHint(msg);reportTool(msg);
    }
    function saveMark(mark:MarkShape,targetId:string|null){
      const kind=flagMode.current;if(!kind||(kind==="existing"||kind==="remove")||!validMarkShape(mark))return false;

      const pts=mark.points,center=pts.reduce((v,p)=>[v[0]+p[0]/pts.length,v[1]+p[1]/pts.length,v[2]+p[2]/pts.length] as FlagPoint,[0,0,0] as FlagPoint);
      const stamp=new Date().toISOString();
      const f:ReviewFlag={id:crypto.randomUUID(),kind,issueType:issueType.current,center,normal:[0,1,0],radiusM:Math.min(10,Math.max(.1,...pts.map(p=>Math.hypot(p[0]-center[0],p[1]-center[1],p[2]-center[2])))),levelId:markLevel.current,scope:flagScope,createdAt:stamp,updatedAt:stamp,targetId,note:"",resolved:false,mark};
      const duplicate=existingMark(flagState.current,f);
      markPoints.current=[];setMarkCount(0);flagRevision.current++;
      if(duplicate){refreshFlags();reportTool("Already marked. Select another "+kind+" or finish batch.");return true;}
      batchCount.current++;setBatchSaved(batchCount.current);
      saveFlags([...flagState.current,f]);refreshFlags();
      const msg=batchCount.current+" marked: "+ISSUE_LABELS[issueType.current]+" "+kind+". "+(markMode.current==="plan-area"?"Outline the next area.":"Select the next component.")+" Left trigger: finish batch.";
      setFlagHint(msg);reportTool(msg);return true;
    }
    function finishPlanMark(){
      const mark:MarkShape={kind:"plan-area",reference:"storey-plan",points:[...markPoints.current]};
      if(!saveMark(mark,null))reportTool("Outline needs at least three distinct corners and no crossing edges.");
    }
    finishMarkRef.current=finishPlanMark;beginMarkRef.current=beginMark;
    function refreshFlags(){
      if(issueRevision===flagRevision.current&&issueLevel===build.current.buildLevel)return;issueRevision=flagRevision.current;issueLevel=build.current.buildLevel;
      for(const obj of [...issueLayer.children]){issueLayer.remove(obj);if(obj instanceof THREE.Line||obj instanceof THREE.Mesh){obj.geometry.dispose();(obj.material as THREE.Material).dispose();}}
      for(const f of flagState.current)if(!f.removed&&!f.resolved&&(f.levelId===null||!build.current.buildLevel||f.levelId===build.current.buildLevel)){
        const color=ISSUE_COLORS[f.issueType??"unclassified"];
        if(f.mark)drawMark(f.mark,color,f.id);else drawFlag(new THREE.Vector3(...f.center),new THREE.Vector3(...f.normal),f.radiusM,color,f.id);
      }
      const selected=flagState.current.find(f=>f.id===repairData.current.selected&&!f.removed);
      const report=repairData.current.records.find(r=>r.issueId===selected?.id)?.diagnostic;
      if(selected&&report&&selected.levelId===build.current.buildLevel){
        // Show registered before/after linework in the same storey plan frame.
        // Blue and amber are comparison guides, not new source geometry.
        const level=selected.levelId,baseY=level?(stackedElevation(level)??0):0;
        for(const [lines,color,lift] of [[report.before,0xeaa435,.10],[report.after,0x32d1f1,.15],[report.guided,0xc084fc,.20]] as const){
          const points:THREE.Vector3[]=[];
          if(Array.isArray(lines))for(const line of lines.slice(0,100)){
            if(!Array.isArray(line)||line.length!==2||!line.every(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite)))continue;
            points.push(...line.map(p=>new THREE.Vector3(p[0],baseY+lift,p[1])));
          }
          if(points.length){const guide=new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(points),new THREE.LineBasicMaterial({color,depthTest:false,depthWrite:false,transparent:true,opacity:.95}));guide.renderOrder=998;issueLayer.add(guide);}
        }
      }
      if(flagMode.current&&markPoints.current.length)drawMark({kind:markMode.current,reference:"storey-plan",points:markPoints.current},ISSUE_COLORS[issueType.current],undefined,true);
    }
    function captureFlag(){
      const kind=flagMode.current;if(!kind)return false;
      if(kind==="existing"||kind==="remove"){
        const hit=raycaster.intersectObjects(issueLayer.children,false).find(h=>h.object.userData.flagId);
        const flag=flagState.current.find(f=>f.id===hit?.object.userData.flagId);
        if(!flag||flag.removed){reportTool("Aim at a visible review marker.");return true;}
        if(kind==="remove"){saveFlags(flagState.current.map(f=>f.id===flag.id?removeFlag(f):f));refreshFlags();reportTool("Issue removed. Select another marker or left trigger to finish.");return true;}
        const review=repairData.current.records.find(r=>r.issueId===flag.id);
        if(review){setRepairSelection(flag.id);reportTool("Source comparison: amber original, blue regenerated candidate. "+review.diagnostic.reason);}
        flagMode.current=null;flagTargetId=flag.id;flagTargetKind=flag.kind;flagClassify=true;toolsOpen=true;cachedMenu=null;lastMenuLayoutTime=-Infinity;menuPose=null;return true;
      }
      if(build.current.buildLevel!==markLevel.current){cancelMark();reportTool("Marking cancelled: storey changed.");return true;}
      if(markMode.current==="object-box"){
        const visible=(o:THREE.Object3D)=>{for(let p:THREE.Object3D|null=o;p;p=p.parent)if(!p.visible)return false;return true;};
        const hits=raycaster.intersectObjects([wallAdditionLayer,shellGroup,...pickables],true).filter(h=>h.distance<=60&&visible(h.object)&&h.object instanceof THREE.Mesh&&(Array.isArray(h.object.material)?h.object.material.some((m:THREE.Material)=>m.visible):h.object.material.visible));
        const hit=hits[0];if(!hit){reportTool("No existing mesh hit. Open tools to outline a plan area instead.");return true;}
        let target=hit.object,targetId:string|null=null;
        for(let o:THREE.Object3D|null=hit.object;o&&o!==scene;o=o.parent){const opening=o.userData.catalogueDoorLeaf??o.userData.catalogueWindowPane;const host=o.parent?.userData.proposalId;const id=kind==="opening"&&typeof opening==="string"&&typeof host==="string"?JSON.stringify([host,opening]):o.userData.proposalId??o.userData.objectId??o.userData.surfaceId;if(typeof id==="string"){target=o;targetId=id;break;}}
        if(kind==="wall"){
          const draft=build.current.buildState.walls.find(w=>w.proposalId===targetId&&w.levelId===markLevel.current);
          const source=targetId?sourceById.get(targetId):undefined;
          if(!draft&&source?.objectType!=="wall"){reportTool("Aim directly at a wall. Other components are not marked in this batch.");return true;}
        }
        const b=new THREE.Box3().setFromObject(target);if(b.isEmpty()){reportTool("No bounded object selected.");return true;}
        saveMark({kind:"object-box",reference:"rendered-object",points:[b.min.toArray() as FlagPoint,b.max.toArray() as FlagPoint]},targetId);return true;
      }
      // Explicit storey-plan plane: X/Z annotation only. Never infer missing component height.
      const p=raycaster.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0,1,0),0),new THREE.Vector3());
      if(!p||p.distanceTo(raycaster.ray.origin)>100||!Number.isFinite(p.x)||!Number.isFinite(p.z)){reportTool("Aim down at the storey plan. No geometry hit required.");return true;}
      const point:[number,number,number]=[Math.round(p.x*100)/100,0,Math.round(p.z*100)/100];
      if(markPoints.current.length>=64||markPoints.current.some(v=>Math.hypot(v[0]-point[0],v[2]-point[2])<.05)){reportTool("Choose a distinct point or finish the outline.");return true;}
      markPoints.current.push(point);setMarkCount(markPoints.current.length);flagRevision.current++;refreshFlags();
      if(markMode.current==="plan-point"||markMode.current==="plan-line"&&markPoints.current.length===2){saveMark({kind:markMode.current,reference:"storey-plan",points:[...markPoints.current]},null);return true;}
      reportTool(markPoints.current.length+" points marked. "+(markMode.current==="plan-area"?"Open tools to Finish area.":"Choose the second endpoint."));return true;
    }
    raycaster.params.Line = { threshold: 0.2 };
    const mouse = new THREE.Vector2();
    let hoveringCanvas = false;
    let lastController = -1;
    let lastBuildHint = "";
    function setBuildHint(hint: string) {
      if (lastBuildHint === hint) return;
      lastBuildHint = hint;
      build.current.onBuildHint(hint);
    }
    function aim() {
      const { buildState, buildLevel, buildSizes } = build.current;
      return aimBuild(buildState, buildLevel, buildSizes, raycaster.ray,snapOptions());
    }
    function place(hit: BuildHit) {
      build.current.onBuildAction({ kind: "place", hit, id: newPlacementId(hit.kind) });
    }
    let lastVisible: ReadonlySet<string> | null = null;
    let lastHosts: readonly CatalogueHost[] | null = null;
    let visibleHosts: readonly CatalogueHost[] = [];
    let itemsAtSource: readonly PlacedItem[] | null = null;
    let itemProjection: FootprintProjection | null = null;
    let renderItems: readonly PlacedItem[] = [];
    let syncedVisible:readonly CatalogueHost[]|null=null,syncedDraft:readonly CatalogueHost[]|null=null,syncedItems:readonly PlacedItem[]|null=null,syncedStage:ConstructionStage|null=null;
    let syncedLayers:LayerOverrides|null=null,syncedCutaway=false;
    function syncItems() {
      updateSourceLayout();
      refreshWallAddition();refreshShell();
      if(lastShellHosts!==shellFloorHosts||lastCombinedWallHosts!==draftItemHosts){lastShellHosts=shellFloorHosts;lastCombinedWallHosts=draftItemHosts;combinedDraftHosts=[...draftItemHosts,...shellFloorHosts];}
      const items = itemControls.current.items;
      if (itemsAtSource !== items || itemProjection !== appliedProjection) {
        itemsAtSource = items;
        itemProjection = appliedProjection;
        renderItems = appliedProjection ? items.map(item => projectPlacement(item, appliedProjection!)) : items;
      }
      if (lastVisible !== interaction.current.visibleIds || lastHosts !== renderHosts) {
        lastVisible = interaction.current.visibleIds;
        lastHosts = renderHosts;
        visibleHosts = renderHosts.filter(entry => sourceVisible(entry.mesh));
      }
      const stage=construction.current.stage;
      if(syncedVisible!==visibleHosts||syncedDraft!==combinedDraftHosts||syncedItems!==renderItems||syncedStage!==stage||syncedLayers!==construction.current.layers||syncedCutaway!==!!elevatedReturn){
        itemView.sync(visibleHosts,combinedDraftHosts,renderItems,stage,construction.current.layers,!!elevatedReturn);
        syncedVisible=visibleHosts;syncedDraft=combinedDraftHosts;syncedItems=renderItems;syncedStage=stage;syncedLayers=construction.current.layers;syncedCutaway=!!elevatedReturn;
      }
    }
    function placeSelectedItem(item: CatalogueItem) {
      syncItems();
      const { hit: target, reason } = itemView.candidate(raycaster, item, itemControls.current.turn);
      if (target) {itemControls.current.onPlace(item.id, target);return;}
      // Sliding-door catalogue selection can create a real local opening,
      // rather than requiring the user to cut a separate aperture first.
      if((item.visual.kind==="entry"||item.visual.kind==="opening-style"&&item.visual.type!=="covering"||item.group==="doors")&&!resize.current.projection&&!resize.current.enabled){
        const aimed=targetWallAim();
        const wall=aimed?.target.kind==="draft"?build.current.buildState.walls.find(w=>w.proposalId===aimed.target.id):undefined;
        if(wall&&aimed){
          const kind=item.visual.kind==="opening-style"&&item.visual.type==="window"?"window":"door";
          const sizes=item.visual.kind==="entry"?{...build.current.buildSizes,widthM:Math.max(build.current.buildSizes.widthM,item.visual.minWidthM),heightM:Math.max(build.current.buildSizes.heightM,item.visual.minHeightM)}:build.current.buildSizes;
          const result=aimOpening(wall,aimed.point,kind,sizes,newPlacementId(kind));
          if(!result||result.error){reportTool(result?.error??"Aim at a clear portion of the draft wall.");return;}
          const style=item.visual.kind==="opening-style"?item.visual.style:"hinged";
          const mechanism=style==="cavity"?"cavity":style==="barn"?"barn":style==="stacker"?"stacker":style==="wide-stacker"?"wide-stacker":(style==="slider"||style==="lift-slide"||style==="bypass")?(result.opening.widthM>=1.2?"two-panel":"sliding"):undefined;
          const opening={...result.opening,...(kind==="door"&&mechanism?{doorMechanism:mechanism as "cavity"|"barn"|"sliding"|"two-panel"|"stacker"|"wide-stacker"}:{})};
          const next={...wall,openings:[...wall.openings,opening]};
          if(!validEditedWall(next)){reportTool("Door opening does not fit this wall. Choose a narrower door or another location.");return;}
          const length=Math.hypot(wall.end[0]-wall.start[0],wall.end[1]-wall.start[1]),dx=(wall.end[0]-wall.start[0])/length,dz=(wall.end[1]-wall.start[1])/length,offset=opening.offsetM+opening.widthM/2;
          itemControls.current.onPlace(item.id,{hostId:openingHostId(wall.proposalId,opening.openingId),target:"opening",point:[wall.start[0]+dx*offset,opening.sillHeightM+opening.heightM/2,wall.start[1]+dz*offset],normal:[dz,0,-dx],side:1,opening:{widthM:opening.widthM,heightM:opening.heightM,door:kind==="door",window:kind==="window"}},{kind:"adjust",previous:wall,wall:next});
          return;
        }
      }
      reportTool(reason ?? itemGuide(item));
    }
    const select = (id: string | null) => {if(id)updateDraftSelection(null);callback.current(id);};
    let targetKey:readonly unknown[]=[];let targets:WallTarget[]=[];
    function visibleWallTargets(){
      const {buildState,buildLevel}=build.current;
      const stage=construction.current.stage,layers=construction.current.layers,projection=resize.current.projection;
      const key=[buildState.walls,buildLevel,interaction.current.visibleIds,stage,layers,projection,resize.current.enabled,moveSettings.current.wallMoveState,multiSelect];
      // The source wall list is bounded by the current visible scene; never edit it.
      if(key.every((v,i)=>v===targetKey[i]))return targets;
      targetKey=key;targets=[];
      if(!resize.current.enabled&&!projection){
        for(const w of buildState.walls){
          if(w.scopeKey!==sceneScope||w.levelId!==buildLevel)continue;
          if(!draftWallLayerVisible(stage,layers,profileDetails(w.assembly).core==="masonry"))continue;
          targets.push({key:"draft:"+w.proposalId,kind:"draft",id:w.proposalId,start:w.start,end:w.end,heightM:w.heightM,halfThickness:wallAssembly(w.assembly).thicknessMm/2000});
        }
      }
      if(!multiSelect&&displaySurface(stage,undefined)){
        const moves=new Map((moveSettings.current.wallMoveState?safeWallMoves(moveSettings.current.wallMoveState,manifest):[]).map(m=>[m.objectId,m]));
        for(const row of manifest.objects){
          const g=row.geometry;
          if(row.objectType!=="wall"||g?.kind!=="wallFace"||!interaction.current.visibleIds.has(row.objectId))continue;
          const move=moves.get(row.objectId),dx=(move?.dx??0)*(projection?.scaleX??1),dz=(move?.dz??0)*(projection?.scaleZ??1);
          const a=projection?projectPlan(g.start,projection):g.start,b=projection?projectPlan(g.end,projection):g.end;
          targets.push({key:"source:"+row.objectId,kind:"source",id:row.objectId,start:[a[0]+dx,a[1]+dz],end:[b[0]+dx,b[1]+dz],heightM:g.heightM,halfThickness:0});
        }
      }
      return targets;
    }
    function targetWallAim(previous=wallLock?.target.key??null){
      const {magnetic,magnetDistance} = gestures.current.settings;
      return chooseWallAim(raycaster.ray,visibleWallTargets().filter(t=>!multiSelect||t.kind==="draft"),previous,magnetic,magnetDistance);
    }
    // Source opening outlines carry review evidence only. Inspect the exact
    // outline, never fabricate a cutout or a swing/slide mechanism.
    const openingRay = new THREE.Raycaster();
    openingRay.params.Line = {threshold:.045};
    openingRay.far = 3;
    let selectedOpeningLine:THREE.Line|null=null;
    function inspectAimedSourceOpening(){
      if(multiSelect||resize.current.projection||elevatedReturn)return false;
      openingRay.ray.copy(raycaster.ray);
      const candidates=sourceOpeningLines.filter(line=>{
        const group=line.parent,wall=group?.parent;
        return !!wall&&wall.visible&&!!group?.visible&&sourceVisible(wall)
          &&!draftMap.current.get(wall.userData.objectId)?.heightM
          &&displaySurface(construction.current.stage,undefined)
          &&layerVisible(construction.current.layers,"openings",construction.current.stage!=="slab");
      });
      const hit=openingRay.intersectObjects(candidates,false)[0];
      if(!hit)return false;
      const line=hit.object as THREE.Line;
      const blocker=raycaster.intersectObjects(pickables.filter(obj=>obj!==line.parent?.parent&&obj.visible&&obj instanceof THREE.Mesh&&sourceVisible(obj)&&displaySurface(construction.current.stage,obj.userData.surfaceKind)),false)[0];
      if(blocker&&blocker.distance<hit.distance-.045)return false;
      if(selectedOpeningLine&&selectedOpeningLine.material instanceof THREE.LineDashedMaterial)selectedOpeningLine.material.color.setHex(0x58d9ef);
      selectedOpeningLine=line;
      if(line.material instanceof THREE.LineDashedMaterial)line.material.color.setHex(0xffdf70);
      const o=line.userData.sourceOpening as import("./sourceOpeningReview").ReviewOpening;
      select(line.userData.sourceWallId);
      reportTool(`Imported ${o.kind} ${Math.round(o.widthM*1000)} × ${Math.round(o.heightM*1000)} mm · review only; opening operation not verified.`);
      return true;
    }
    function toggleAimedDoor(){
      if(multiSelect||resize.current.projection||elevatedReturn)return false;
      const leaves:THREE.Mesh[]=[];
      const blockers:THREE.Object3D[]=[];
      for(const group of wallAdditionLayer.children){
        if(!group.visible)continue;
        for(const child of group.children){
          if(child instanceof THREE.Mesh&&child.visible&&child.material instanceof THREE.MeshStandardMaterial&&child.material.visible){
            if(child.userData.catalogueDoorLeaf&&child.userData.localDoorMotion)leaves.push(child);
            else if(child.userData.catalogueWallFace)blockers.push(child);
          }
        }
      }
      const hit=raycaster.intersectObjects(leaves,false)[0];
      if(!hit||hit.distance>3)return false;
      const blocked=raycaster.intersectObjects([...blockers,...pickables.filter(o=>o instanceof THREE.Mesh&&sourceVisible(o)&&displaySurface(construction.current.stage,o.userData.surfaceKind)&&!o.userData.surfaceKind)],false)[0];
      if(blocked&&blocked.distance<hit.distance-.015)return false;
      return toggleLocalDoorLeaf(hit.object as THREE.Mesh);
    }
    function operateDoorGroup(doors:readonly {proposalId:string;openingId:string}[],opening:boolean){
      if(resize.current.projection||elevatedReturn)return;
      const targets=doors.map(d=>{const group=wallAdditionLayer.children.find(g=>g.visible&&g.userData.proposalId===d.proposalId);return group?.children.find((p):p is THREE.Mesh=>p instanceof THREE.Mesh&&p.visible&&p.userData.catalogueDoorLeaf===d.openingId&&!!p.userData.localDoorMotion);});
      if(targets.some(p=>!p)){reportTool("Group operation rejected: a selected door is not visible or operable.");return;}
      for(const leaf of targets)setLocalDoorLeaf(leaf!,opening);
      reportTool(doors.length+(opening?" doors opened.":" doors closed."));
    }
    function toggleLocalDoorLeaf(leaf:THREE.Mesh){
      if(multiSelect||resize.current.projection||elevatedReturn||!leaf.parent||!leaf.userData.localDoorMotion)return false;
      const opening=!openDoors.has(doorKey(leaf.parent.userData.proposalId,leaf.userData.catalogueDoorLeaf));
      return setLocalDoorLeaf(leaf,opening);
    }
    function setLocalDoorLeaf(leaf:THREE.Mesh,opening:boolean){
      if(!leaf.parent||!leaf.userData.localDoorMotion)return false;
      const key=doorKey(leaf.parent.userData.proposalId,leaf.userData.catalogueDoorLeaf);
      for(const panel of leaf.parent.children){if(!(panel instanceof THREE.Mesh)||panel.userData.catalogueDoorLeaf!==leaf.userData.catalogueDoorLeaf||!panel.userData.localDoorMotion)continue;
      const motion=panel.userData.localDoorMotion as LocalDoorMotion;
      const pivot=new THREE.Vector3(...motion.pivot);
      panel.quaternion.setFromAxisAngle(new THREE.Vector3(...motion.axis),opening?motion.angle:0);
      panel.position.copy(pivot).sub(pivot.clone().applyQuaternion(panel.quaternion));
      if(opening)panel.position.add(new THREE.Vector3(...motion.translation));
      panel.updateMatrixWorld(true);}

      const next=new Set(openDoors);
      if(opening)next.add(key);else next.delete(key);
      openDoors=next;
      reportTool(opening?"Door opened.":"Door closed.");
      return true;
    }
    function stackedDraftTarget(){
      const state=build.current.buildState;
      if(interaction.current.level!=="all"||!state.designStoreys?.length||interaction.current.mode!=="inspect"||resize.current.enabled||resize.current.projection||teleportSettings.current.teleportMode)return null;
      const targets=[...state.walls,...state.ceilings].filter(o=>o.scopeKey===sceneScope);
      const meshes=wallAdditionLayer.children.filter(o=>o.visible&&targets.some(t=>t.proposalId===o.userData.proposalId));
      wallAdditionLayer.updateMatrixWorld(true);
      const hit=raycaster.intersectObjects(meshes,true).find(h=>{let o:THREE.Object3D|null=h.object;while(o&&o!==wallAdditionLayer){if(!o.visible)return null;o=o.parent;}return h.object instanceof THREE.Mesh&&(Array.isArray(h.object.material)?h.object.material.some(m=>m.visible):h.object.material.visible)&&!h.object.userData.selectionEdge;});
      if(!hit)return null;
      let root=hit.object;while(root.parent&&root.parent!==wallAdditionLayer)root=root.parent;
      const target=targets.find(t=>t.proposalId===root.userData.proposalId);
      return target??null;
    }
    function selectStackedDraft(){
      const target=stackedDraftTarget();if(!target)return false;
      updateDraftSelection(target.proposalId);select(null);
      reportTool("Selected stacked object · hold and drag to move it on its own storey.");
      return true;
    }
    function stackedElevation(id:string){
      return localDesignElevations([...new Set(manifest.objects.map(o=>o.levelId).filter((v):v is string=>!!v))],build.current.buildState)[id];
    }
    function stackedGesture():DraftGesture|null{
      const target=stackedDraftTarget();if(!target)return null;
      const y=stackedElevation(target.levelId);if(!Number.isFinite(y))return null;
      const state=build.current.buildState;
      const walls=state.walls.filter(w=>w.proposalId===target.proposalId),ceilings=state.ceilings.filter(w=>w.proposalId===target.proposalId);
      const ray=raycaster.ray.clone();ray.origin.y-=y;
      return directDraftGesture({...state,walls,ceilings},target.levelId,ray,walls.length?"walls":"ceilings",topEditing(),{magnetic:false});
    }
    function selectAtRay(pressedKey?:string|null) {
      if(selectStackedDraft())return;
      if(multiSelect){
        syncItems();const context=itemView.contextAt(raycaster,topEditing()||!renderer.xr.isPresenting?60:4);
        if(context&&(toggleDoorGroup(context)||toggleFixtureGroup(context)||toggleRoofGroup(context)))return;
        if(fixtureGroup.size||doorGroup.size||roofGroup.size){reportTool("Clear other component selections before selecting walls.");return;}
        // The same visible draft-wall ray targets serve desktop and XR. With magnet off use exact intersections only.
        if(!renderer.xr.isPresenting||!gestures.current.settings.magnetic){
          const aimed=chooseWallAim(raycaster.ray,visibleWallTargets().filter(t=>t.kind==="draft"),null,false);
          if(aimed){const id=aimed.target.id;if(selectedGroup.has(id))selectedGroup.delete(id);else selectedGroup.add(id);cachedMenu=null;lastMenuLayoutTime=-Infinity;reportTool(groupIds().length+" draft walls selected.");}
          return;
        }
      }
      const {magnetic,magnetDistance} = gestures.current.settings;
      if(renderer.xr.isPresenting&&magnetic&&!resize.current.enabled){
        const target=pressedKey?visibleWallTargets().find(t=>t.key===pressedKey):null;
        const aimed=pressedKey?(target?wallAimWithin(raycaster.ray,target,magnetReleaseRadius(magnetDistance)):null):pressedKey===null?null:targetWallAim();
        if(pressedKey!==undefined&&!aimed){if(pressedKey===null&&!multiSelect){selectedDraftId=null;pick(true);}else reportTool("Wall lock released · aim again.");return;}
        if(aimed){
          wallLock=aimed;
          if(aimed.target.kind==="source"){
            selectedDraftId=null;openingTools=false;numberPad=null;deleteArmed=false;
            select(aimed.target.id);reportTool("Imported wall selected · source geometry is read-only.");return;
          }
          const id=aimed.target.id;
          if(multiSelect){if(selectedGroup.has(id))selectedGroup.delete(id);else selectedGroup.add(id);}
          else updateDraftSelection(id);
          openingTools=false;openingIndex=0;numberPad=null;deleteArmed=false;
          select(null);reportTool(multiSelect?groupIds().length+" draft walls selected.":"Magnetic wall locked · open precision tools to edit.");return;
        }
        // No lock: do not cycle onto a different wall behind the aiming ray.
        if(multiSelect)return;
        selectedDraftId=null;openingTools=false;numberPad=null;deleteArmed=false;pick();return;
      }
      const walls = renderer.xr.isPresenting && !resize.current.enabled &&
        !resize.current.projection ?
        magneticDraftWalls(build.current.buildState, build.current.buildLevel, raycaster.ray, hoveredDraftId, magnetic ? magnetDistance*.15/MAGNET_ACQUIRE : 0) : [];
      if(multiSelect){
        const wall=walls[0];
        if(wall&&!itemBrowser.open&&!stageMenuOpen){
          if(selectedGroup.has(wall.proposalId))selectedGroup.delete(wall.proposalId);
          else selectedGroup.add(wall.proposalId);
          deleteArmed=false;select(null);reportTool(groupIds().length+" draft walls selected.");
        }
        return;
      }
      const index=walls.findIndex(wall=>wall.proposalId===selectedDraftId);
      const wall=walls.length?walls[(index+1)%walls.length]:null;
      if (wall && !itemBrowser.open && !stageMenuOpen) {
        updateDraftSelection(wall.proposalId);
        openingTools=false;openingIndex=0;numberPad=null;
        deleteArmed=false;
        select(null);
        reportTool("Draft wall selected · use the precision controls to edit.");
        return;
      }
      selectedDraftId=null;openingTools=false;numberPad=null;
      deleteArmed=false;
      pick();
    }
    function pick(excludeWalls=false) {
      const hits=raycaster.intersectObjects(pickables.filter(object =>
        sourceVisible(object) && displaySurface(construction.current.stage, object.userData.surfaceKind)&&(!excludeWalls||sourceById.get(object.userData.objectId)?.objectType!=="wall")), false);
      const candidates=[...new Set(hits.map(hit=>hit.object.userData.objectId)
        .filter((id):id is string=>typeof id==="string"))];
      const current=candidates.indexOf(picked.current??"");
      const next=candidates.length?candidates[(current+1)%candidates.length]:null;
      select(next);
      if(candidates.length>1) reportTool("Overlapping source objects: trigger again to cycle.");
    }
    const resizePlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), -0.06);
    type ResizeDrag = { box: FootprintBounds; corner: FootprintHandle; at: THREE.Vector3; hand?:THREE.Vector3; token: symbol; last?: string };
    function startResize(index?:number) {
      if (!resize.current.enabled || !resize.current.box) return null;
      gizmo.show(resize.current.box);
      const corner = gizmo.pick(raycaster);
      const at = raycaster.ray.intersectPlane(resizePlane, new THREE.Vector3());
      if(!corner)return null;
      const hand=index===undefined?undefined:controllers[index].getWorldPosition(new THREE.Vector3());
      const point=footprintHandlePoint(resize.current.box,corner);
      return at||hand?{box:resize.current.box,corner,at:at??new THREE.Vector3(point[0],.06,point[1]),hand,token:Symbol()}:null;
    }
    function resizeDrag(drag: ResizeDrag,index?:number) {
      if (!resize.current.enabled) return;
      const raw=index!==undefined&&drag.hand?controllers[index].getWorldPosition(new THREE.Vector3()).sub(drag.hand):raycaster.ray.intersectPlane(resizePlane,new THREE.Vector3())?.sub(drag.at);
      const {dragGain,magnetic} = gestures.current.settings;
      const at=raw?adjustedObjectDelta(raw,dragGain,magnetic?objectGrid:0).add(drag.at):null;
      if (!at) return;
      const [x, z] = footprintHandlePoint(drag.box, drag.corner);
      const next = resizeFromHandle(drag.box, drag.corner, [x + at.x - drag.at.x, z + at.z - drag.at.z]);
      const key = JSON.stringify(next);
      if (drag.last === key) return;
      drag.last = key;
      resize.current.onResize(next, drag.token);
    }
    let startPointer: { id: number; x: number; y: number;
      gesture: DraftGesture | null; resize: ResizeDrag | null; object:ObjectDrag|null; target:ObjectTarget|null; context: PointerContext } | null = null;
    function syncInputSelection(){
      if(lastDeselect!==directSelection.current.reset){lastDeselect=directSelection.current.reset;deselectScene(false);}
      if(lastExternalDraft!==directSelection.current.id){gripMode="all";lastExternalDraft=directSelection.current.id;selectedDraftId=lastExternalDraft;if(selectedDraftId)objectSelection=null;}
    }
    function selectedHandleShape():HandleShape|null{
      if(interaction.current.mode!=="inspect"||!selectedDraftId||toolsOpen||multiSelect||
        resize.current.enabled||resize.current.projection||itemControls.current.active||teleportSettings.current.teleportMode)return null;
      const {buildState,buildLevel}=build.current;
      const kind=directSelection.current.kind,stage=construction.current.stage,layers=construction.current.layers;
      const wall=kind!=="ceilings"?buildState.walls.find(w=>w.proposalId===selectedDraftId&&w.scopeKey===sceneScope&&w.levelId===buildLevel):null;
      if(wall&&draftWallLayerVisible(stage,layers,profileDetails(wall.assembly).core==="masonry"))return {kind:"wall",object:wall};
      const ceiling=kind!=="walls"&&displaySurface(stage,"ceiling")?buildState.ceilings.find(c=>c.proposalId===selectedDraftId&&c.scopeKey===sceneScope&&c.levelId===buildLevel):null;
      return ceiling?{kind:"ceiling",object:ceiling}:null;
    }
    function selectedDraftGrip(){const shape=objectSelection?null:selectedHandleShape();return shape?pickDraftEditHandle(shape,raycaster.ray,true,topEditing(),gripMode,renderer.xr.isPresenting?.24:.30):null;}
    function draftGesture() {
      const { buildState, buildLevel } = build.current;
      if (resize.current.projection||resize.current.enabled||itemControls.current.active) return null;
      if(interaction.current.mode==="inspect"&&!multiSelect&&!teleportSettings.current.teleportMode){
        const handle=selectedDraftGrip();
        if(handle)return handle;
        const kind=directSelection.current.kind;
        const stage=construction.current.stage;
        const layers=construction.current.layers;
        const allowed={...buildState,walls:buildState.walls.filter(w=>w.scopeKey===sceneScope&&w.levelId===buildLevel&&draftWallLayerVisible(stage,layers,profileDetails(w.assembly).core==="masonry")),ceilings:displaySurface(stage,"ceiling")?buildState.ceilings.filter(c=>c.scopeKey===sceneScope&&c.levelId===buildLevel):[]};
        return directDraftGesture(allowed,buildLevel,raycaster.ray,kind,topEditing(),snapOptions());
      }
      if(interaction.current.mode!=="draw")return null;
      const target=contextDragTarget;
      if(target&&(buildState.tool==="move"||buildState.tool==="stretch")){
        const scoped={...buildState,walls:target.kind==="wall"?buildState.walls.filter(w=>w.proposalId===target.id):[],ceilings:target.kind==="ceiling"?buildState.ceilings.filter(w=>w.proposalId===target.id):[]};
        return beginDraftGesture(scoped,buildLevel,raycaster.ray,snapOptions());
      }
      contextDragTarget=null;
      return beginDraftGesture(buildState, buildLevel, raycaster.ray,snapOptions());
    }
    function previewDrag(gesture: DraftGesture, controllerIndex?: number) {
      const { buildState, buildLevel, buildSizes } = build.current;
      if ((!gesture.direct&&buildState.tool !== gesture.mode)||(gesture.direct&&interaction.current.mode!=="inspect")||(!gesture.direct||interaction.current.level!=="all")&&buildLevel !== gesture.levelId) return null;
      const stacked=buildLevel===null&&interaction.current.level==="all"&&gesture.direct&&!!buildState.designStoreys?.length;
      if(buildLevel!==gesture.levelId&&!stacked)return null;
      const elevation=stacked?stackedElevation(gesture.levelId):0;if(!Number.isFinite(elevation))return null;
      const localRay=raycaster.ray.clone();localRay.origin.y-=elevation;
      const hand = controllerIndex === undefined || (topEditing()&&gesture.handleY===undefined) ? undefined :
        controllers[controllerIndex].getWorldPosition(new THREE.Vector3());
      const preview=draftGesturePreview(gesture, buildSizes, localRay, buildState,
        hand ? [hand.x, hand.z] : undefined,stacked?{magnetic:false}:snapOptions(),joined(),gestures.current.settings.dragGain,hand?hand.y-elevation:undefined);
      if(preview?.action&&gesture.handleY!==undefined&&"previous" in gesture){
        const action=preview.action;
        const before:HandleShape|null=gesture.kind==="wall"?{kind:"wall",object:gesture.previous}:gesture.kind==="ceiling"?{kind:"ceiling",object:gesture.previous}:null;
        const after:HandleShape|null=action.kind==="adjust"?{kind:"wall",object:action.wall}:action.kind==="adjust-ceiling"?{kind:"ceiling",object:action.ceiling}:null;
        if(before&&after&&before.kind===after.kind){
          const handles=activeDraftHandles(before,true,topEditing(),gripMode),next=activeDraftHandles(after,true,topEditing(),gripMode);
          const match=handles.map((h,i)=>({h,i})).filter(({h})=>h.mode===gesture.mode&&h.axis===gesture.handleAxis&&h.stretchStart===gesture.stretchStart&&h.heightDirection===gesture.heightDirection&&h.ceilingEdge?.axis===gesture.ceilingEdge?.axis&&h.ceilingEdge?.side===gesture.ceilingEdge?.side)
            .sort((a,b)=>Math.hypot(a.h.position[0]-gesture.from[0],a.h.position[2]-gesture.from[1])-Math.hypot(b.h.position[0]-gesture.from[0],b.h.position[2]-gesture.from[1]))[0];
          const grip=match&&next[match.i];
          if(grip)preview.aim.dimensionPosition=new THREE.Vector3(...grip.position).add(new THREE.Vector3(0,.28,0));
        }
      }
      if(stacked&&preview){for(const v of preview.aim.line??[])v.y+=elevation;if(preview.aim.dimensionPosition)preview.aim.dimensionPosition.y+=elevation;}
      return preview;
    }
    // What was on screen is what gets built: letting go of a trigger or button always jogs the hand a little.
    const dragTrail=new WeakMap<DraftGesture,{at:number;preview:NonNullable<ReturnType<typeof previewDrag>>}[]>();
    function trackDrag(gesture:DraftGesture,index?:number){
      const preview=previewDrag(gesture,index);if(!preview)return preview;
      const trail=dragTrail.get(gesture)??[];trail.push({at:performance.now(),preview});while(trail.length>2&&trail[1].at<performance.now()-400)trail.shift();dragTrail.set(gesture,trail);return preview;
    }
    function settledDrag(gesture:DraftGesture,index?:number){
      const now=performance.now(),trail=dragTrail.get(gesture),last=trail?.[trail.length-1];
      if(!trail||!last||!("previous" in gesture))return previewDrag(gesture,index);
      const held=index===undefined?last:[...trail].reverse().find(t=>t.at<=now-130)??trail[0];
      const at=(t:typeof last)=>t.preview.aim.line?.[0],a=at(held),b=at(last);
      // a quick flick is still followed to its end; only the small twitch of release is ignored
      return (a&&b&&a.distanceTo(b)>.12?last:held).preview;
    }
    function completeDrag(gesture: DraftGesture, controllerIndex?: number) {
      const preview = settledDrag(gesture, controllerIndex);
      if (!preview) {if(gesture.direct){reportTool("No measurable movement. Hold the selected diamond and translate your controller.");return true;}return false;}
      const { action } = preview;
      if (action?.kind === "drag") {
        build.current.onBuildAction({ ...action, id: newPlacementId(gesture.mode) });
      } else if (action) build.current.onBuildAction(action);
      else reportTool(preview.aim.hint);
      return true;
    }
    function applyRequestedCamera(){
      const requestedCamera=visualSettings.current.cameraRequest;
      if(renderer.xr.isPresenting||requestedCamera.serial===lastCameraSerial)return;
      const currentStage=construction.current.stage;
      const focus = requestedCamera.focus === "selected" ?
        pickables.find(obj => sourceVisible(obj) && obj.userData.objectId === picked.current) : null;
      const bounds = new THREE.Box3();
      const displayed = pickables.filter(object => sourceVisible(object) &&
        displaySurface(currentStage, object.userData.surfaceKind));
      for (const object of focus ? [focus] : [...displayed, ...wallAdditionLayer.children.filter(object => object.visible),...stackedShells.children])
        bounds.expandByObject(object);
      if(bounds.isEmpty()){
        const radius=Math.max(2,camera.position.distanceTo(controls.target)/2);
        bounds.setFromCenterAndSize(controls.target,new THREE.Vector3(radius,0,radius));
      }
      const center = bounds.getCenter(new THREE.Vector3());
      const diagonal = Math.max(3, bounds.getSize(new THREE.Vector3()).length());
      const distance = Math.max(4, diagonal * (requestedCamera.mode==="plan" ? .95 : 1.15));
      const offset = new THREE.Vector3();
      switch (requestedCamera.mode) {
        case "plan": offset.set(0, distance, 0.0001); break;
        case "north": offset.set(0, diagonal * 0.3, distance); break;
        case "east": offset.set(distance, diagonal * 0.3, 0); break;
        case "walk": {
          // Eye-level desktop walkthrough (1.65 m) — into a specific room if point is provided, otherwise house centre
          controls.enableRotate = true;
          if(requestedCamera.look&&requestedCamera.point){camera.up.set(0,1,0);camera.position.set(...requestedCamera.point);controls.target.set(...requestedCamera.look);camera.lookAt(controls.target);controls.update();camera.updateMatrixWorld(true);lastCameraSerial=requestedCamera.serial;return;}
          if(requestedCamera.look){
            // stand a couple of metres off, on the side of the middle of the house, and look straight at it
            const [lx,ly,lz]=requestedCamera.look,away=new THREE.Vector3(center.x-lx,0,center.z-lz);if(away.length()<.5)away.set(1,0,1);away.setLength(1.7);
            camera.up.set(0,1,0);camera.position.set(lx+away.x,ly>2.55?ly+.35:Math.max(1.5,Math.min(1.75,ly+.4)),lz+away.z);controls.target.set(lx,ly,lz);
            camera.lookAt(controls.target);controls.update();camera.updateMatrixWorld(true);lastCameraSerial=requestedCamera.serial;return;
          }
          const eyeY = requestedCamera.point?.[1] ?? 1.65;
          if (requestedCamera.point) {
            const [rx, , rz] = requestedCamera.point;
            // stand exactly there and face the length of the house
            const size=bounds.getSize(new THREE.Vector3()),alongX=size.x>=size.z,to=alongX?Math.sign(center.x-rx)||1:Math.sign(center.z-rz)||1;
            camera.position.set(rx, eyeY, rz);
            controls.target.set(rx+(alongX?to*1.5:.4), eyeY-.05, rz+(alongX?.4:to*1.5));
          } else {
            camera.position.set(center.x, eyeY, bounds.max.z + 2.2);
            controls.target.set(center.x, eyeY, center.z);
          }
          camera.up.set(0, 1, 0);
          camera.lookAt(controls.target);
          controls.update();
          camera.updateMatrixWorld(true);
          lastCameraSerial = requestedCamera.serial;
          return;
        }
        default: offset.set(distance * 0.75, distance * 0.6, distance * 0.75);
      }
      controls.enableRotate=requestedCamera.mode!=="plan";
      controls.mouseButtons.LEFT=requestedCamera.mode==="plan"?THREE.MOUSE.PAN:THREE.MOUSE.ROTATE;
      controls.target.copy(center);
      camera.position.copy(center).add(offset);
      // OrbitControls uses the camera up axis captured at construction.
      // Preserve that axis when switching to plan mode.
      camera.up.set(0,1,0);
      camera.lookAt(center);
      controls.update();
      camera.updateMatrixWorld(true);
      lastCameraSerial = requestedCamera.serial;
      // A link can open the house from one standing point: ?view=x,y,z,toX,toY,toZ in metres.
      const standing=(new URLSearchParams(window.location.search).get("view")??"").split(",").map(Number);
      if(standing.length===6&&standing.every(Number.isFinite)&&requestedCamera.mode==="isometric"){
        camera.position.set(standing[0],standing[1],standing[2]);controls.target.set(standing[3],standing[4],standing[5]);
        camera.lookAt(controls.target);controls.update();camera.updateMatrixWorld(true);
      }
    }
    // "What is this part?": the tap is answered from the take-off instead of selecting or moving anything.
    let askedAt:{id:number;x:number;y:number}|null=null;
    function reportTouchedPart(){
      const state=build.current.buildState,source=[...new Set(manifest.objects.map(o=>o.levelId).filter((v):v is string=>!!v))];
      const shown=(o:THREE.Object3D)=>{for(let p:THREE.Object3D|null=o;p;p=p.parent)if(!p.visible)return false;return true;};
      const hit=raycaster.intersectObjects(scene.children,true).find(h=>h.object instanceof THREE.Mesh&&shown(h.object)&&!h.object.userData.isGround&&(Array.isArray(h.object.material)?h.object.material:[h.object.material]).some((m:THREE.Material)=>m.visible&&(!m.transparent||m.opacity>.02)));
      const levels=designLevelIds(source,state),shownLevel=interaction.current.level,stacked=levels.length>1&&(!build.current.buildLevel||shownLevel==="all");
      window.dispatchEvent(new CustomEvent("planreader:part-touched",{detail:{point:hit?hit.point.toArray():null,workspaceId:manifest.scope.workspaceId,
        model:{walls:state.walls,ceilings:state.ceilings,items:itemControls.current.items,levels,elevations:localDesignElevations(source,state),level:stacked||levels.length<2?null:build.current.buildLevel??shownLevel}}}));
    }
    function pointerDown(e: PointerEvent) {
      if(document.documentElement.dataset.askPart==="on"&&!renderer.xr.isPresenting){if(e.button===0&&e.isPrimary)askedAt={id:e.pointerId,x:e.clientX,y:e.clientY};return;}
      if (renderer.xr.isPresenting || e.button !== 0 || !e.isPrimary ||
          e.altKey || e.ctrlKey || e.metaKey || !trackPointer(e)) return;
      // A throttled frame can still be displaying the previous view or selection.
      // Apply pending input state before taking the ray for a new gesture.
      applyRequestedCamera();
      syncInputSelection();
      editHandles.update(objectSelection?null:selectedHandleShape(),topEditing(),gripMode);
      camera.updateMatrixWorld(true);
      raycaster.setFromCamera(mouse, camera);
      if(captureFlag())return;
      if(slabDrawing??easy.current.slabDraw){updateSlabGuide();slabFree=e.shiftKey;startPointer={id:e.pointerId,x:e.clientX,y:e.clientY,gesture:null,resize:null,object:null,target:null,context:pointerContext()};headDrag=headMode()?{id:e.pointerId,x:e.clientX,y:e.clientY}:null;return;}
      const directDragAllowed = visualSettings.current.desktopNavMode === "edit" || e.shiftKey;
      const resizing = startResize();
      // In Navigate mode (default), left-drag rotates the camera even over walls/objects.
      // Only explicit resize/grip handles or Edit Drag mode (or Shift+drag) hijack the mouse to move geometry.
      const explicitGrip = !resizing && !slabPlacement ? selectedDraftGrip() : null;
      const explicitDraft = !resizing && !slabPlacement
        ? explicitGrip ?? (directDragAllowed ? (stackedGesture() ?? (directSelection.current.kind !== "auto" ? draftGesture() : null)) : null)
        : null;
      let object = !directDragAllowed || resizing || explicitDraft || slabPlacement ? null : startObject();
      let target = !directDragAllowed || resizing || object || explicitDraft || slabPlacement ? null : pickObject();
      if (target?.kind === "slab") { object = beginSlabBodyDrag(target, raycaster.ray); if (object) target = null; }
      const gesture = explicitDraft ?? (!directDragAllowed || resizing || object || target || slabPlacement ? null : draftGesture());
      startPointer = { id: e.pointerId, x: e.clientX, y: e.clientY, gesture, resize: resizing, object, target, context: pointerContext() };
      if (gesture || resizing || object || target || slabPlacement) {
        // Do not change the DOM selection bar while a pointer is held: its layout
        // can move the canvas and invalidate the drag ray. Select on release.
        controls.enabled = false;
        renderer.domElement.setPointerCapture(e.pointerId);
      } else if(headMode()){headDrag={id:e.pointerId,x:e.clientX,y:e.clientY};renderer.domElement.setPointerCapture(e.pointerId);}
    }
    /** Look around from where you stand. The plan view keeps its own pan. */
    const headMode=()=>easy.current.headView&&visualSettings.current.cameraRequest.mode!=="plan"&&!renderer.xr.isPresenting;
    let headDrag:{id:number;x:number;y:number}|null=null;
    const headFacing=new THREE.Vector3();
    function turnView(yaw:number,pitch:number){
      camera.getWorldDirection(headFacing);const d=turnHead([headFacing.x,headFacing.y,headFacing.z],yaw,pitch),reach=Math.max(1,camera.position.distanceTo(controls.target));
      controls.target.set(camera.position.x+d[0]*reach,camera.position.y+d[1]*reach,camera.position.z+d[2]*reach);camera.lookAt(controls.target);
    }
    function headMove(e:PointerEvent){
      if(!headDrag||headDrag.id!==e.pointerId||!(e.buttons&1)){headDrag=null;return;}
      const h=renderer.domElement.clientHeight||800,k=camera.fov*Math.PI/180/h*1.6;turnView((e.clientX-headDrag.x)*k,-(e.clientY-headDrag.y)*k);headDrag.x=e.clientX;headDrag.y=e.clientY;
    }
    function trackPointer(e: MouseEvent) {
      const rect = renderer.domElement.getBoundingClientRect();
      if (!rect.width || !rect.height) return false;
      mouse.set(((e.clientX - rect.left) / rect.width) * 2 - 1,
        -((e.clientY - rect.top) / rect.height) * 2 + 1);
      hoveringCanvas = Math.abs(mouse.x) <= 1 && Math.abs(mouse.y) <= 1;
      return hoveringCanvas;
    }
    function leaveCanvas() { hoveringCanvas = false; }
    function deselectScene(notifyParent=true){cancelMark();flagCenter=null;flagNormal=null;setFlagHint("");floorPolygon=null;updateFloorGuide();gateMode=null;gateMoveIndex=undefined;gateMoveWitness=null;
      cancelPointer();for(let i=0;i<xrPress.length;i++){menuConsumed[i]=true;selectEnd(i);}
      selectedGroup.clear();roofGroup.clear();fixtureGroup.clear();doorGroup.clear();multiSelect=false;wallLock=null;hoveredDraftId=null;hoveredSourceId=null;activeGrip=null;
      objectSelection=null;objectHandles.update(null);objectOutline.update(null);clearObjectDimension();
      if(notifyParent){updateDraftSelection(null);select(null);}
      else {selectedDraftId=directSelection.current.id;lastExternalDraft=selectedDraftId;}
      closeTools();editHandles.update(null);
    }
    function cancelPointer() {
      if (startPointer?.gesture || startPointer?.resize || startPointer?.object || startPointer?.target || slabPlacement) controls.enabled = true;
      startPointer = null;
      clearObjectDimension();leaveCanvas();
    }
    function pointerUp(e: PointerEvent) {
      if(askedAt){
        const from=askedAt;askedAt=null;
        if(from.id!==e.pointerId||Math.hypot(e.clientX-from.x,e.clientY-from.y)>6||!trackPointer(e))return;
        camera.updateMatrixWorld(true);raycaster.setFromCamera(mouse,camera);reportTouchedPart();return;
      }
      const start = startPointer;
      if (!start || start.id !== e.pointerId) return;
      startPointer = null;
      if (start.gesture || start.resize || start.object || start.target || slabPlacement) controls.enabled = true;
      if (renderer.xr.isPresenting || !samePointerContext(start.context) || !trackPointer(e)) return;
      reportTool("");
      camera.updateMatrixWorld(true);
      raycaster.setFromCamera(mouse, camera);
      if(!slabPlacement&&Math.hypot(e.clientX-start.x,e.clientY-start.y)<=6&&selectStackedDraft())return;
      if(slabPlacement){placeSlabAtAim();return;}
      if(slabDrawing){if(Math.hypot(e.clientX-start.x,e.clientY-start.y)<=6)addSlabCorner();return;}
      if(start.object){finishObject(start.object);return;}
      if(start.target){chooseObject(start.target);return;}
      objectSelection=null;
      if (start.resize) {
        resizeDrag(start.resize);
        return;
      }
      if (Math.hypot(e.clientX - start.x, e.clientY - start.y) > 6) {
        if(start.gesture){
          // Commit against the captured geometry and ray before selection callbacks can change state.
          completeDrag(start.gesture);
          if(start.gesture.direct&&"previous" in start.gesture){updateDraftSelection(start.gesture.previous.proposalId);select(null);}
        }
        return;
      }
      if (!start.gesture && !start.object && !start.target && visualSettings.current.desktopNavMode === "navigate") {
        const clickedTarget = pickObject();
        if (clickedTarget) { chooseObject(clickedTarget); return; }
        const clickedDraft = draftGesture();
        if (clickedDraft?.direct && "previous" in clickedDraft) {
          updateDraftSelection(clickedDraft.previous.proposalId);
          select(null);
          reportTool("Selected " + clickedDraft.kind + " · drag handles, hold Shift+drag, or switch to Edit Drag to move.");
          return;
        }
      }
      if(start.gesture?.direct&&"previous" in start.gesture){updateDraftSelection(start.gesture.previous.proposalId);select(null);reportTool("Selected draft "+start.gesture.kind+" · drag to move or use object details.");return;}
      const active = itemControls.current.active;
      if (active) {
        placeSelectedItem(active);
        return;
      }
      if (build.current.buildState.tool) {
        const target = aim();
        if (target.hit) place(target.hit);
        else reportTool(target.hint);
        return;
      }
      if (!resize.current.enabled){syncItems();if(!multiSelect&&interaction.current.mode==="inspect"&&itemView.operateCabinet(raycaster,60)){reportTool("Fitting operated.");return;}const context=itemView.contextAt(raycaster,60);finishContext=context;finishGroup=context?initialFinishGroup(context):null;finishPage=0;cabinetPage="home";updateDraftSelection(null);selectAtRay();if(context?.component)reportTool("Selected "+context.component.label); }
    }
    function dragOver(event: DragEvent) {
      if (event.dataTransfer?.types.some(type => type === CATALOGUE_DRAG_TYPE || type === OPENING_DRAG_TYPE) &&
          trackPointer(event)) {
        event.preventDefault();
        event.dataTransfer.dropEffect = "copy";
      }
    }
    function dropItem(event: DragEvent) {
      if (!trackPointer(event) || resize.current.enabled) return;
      reportTool("");
      const opening = event.dataTransfer?.getData(OPENING_DRAG_TYPE);
      raycaster.setFromCamera(mouse, camera);
      if (opening === "door" || opening === "frame" || opening === "window") {
        if (build.current.buildState.tool !== opening) return;
        event.preventDefault();
        const target = aim();
        if (target.hit?.kind === "opening") place(target.hit);
        else reportTool(target.hint);
        return;
      }
      const item = getCatalogueItem(event.dataTransfer?.getData(CATALOGUE_DRAG_TYPE) ?? null);
      if (!item || itemControls.current.active?.id !== item.id ||
          !itemLayerVisible(construction.current.stage,item,construction.current.layers)) return;
      event.preventDefault();
      placeSelectedItem(item);
    }
    renderer.domElement.addEventListener("dragover", dragOver);
    renderer.domElement.addEventListener("drop", dropItem);
    renderer.domElement.addEventListener("pointerdown", pointerDown, true);
    renderer.domElement.addEventListener("pointerup", pointerUp);
    renderer.domElement.addEventListener("pointermove", trackPointer);
    renderer.domElement.addEventListener("pointermove", headMove);
    renderer.domElement.addEventListener("pointerleave", leaveCanvas);
    renderer.domElement.addEventListener("pointercancel", cancelPointer);
    renderer.domElement.addEventListener("lostpointercapture", cancelPointer);
    window.addEventListener("blur", cancelPointer);

    // Controller selection uses exactly the same pickables and canonical
    // object IDs as desktop. No headset state changes any building geometry.
    const tempMatrix = new THREE.Matrix4();
    const controllers = [renderer.xr.getController(0), renderer.xr.getController(1)];
    const grips=[renderer.xr.getControllerGrip(0),renderer.xr.getControllerGrip(1)];
    grips.forEach(grip=>scene.add(grip));
    function aimController(controller: THREE.Group) {
      controller.updateWorldMatrix(true, false);
      tempMatrix.identity().extractRotation(controller.matrixWorld);
      raycaster.ray.origin.setFromMatrixPosition(controller.matrixWorld);
      raycaster.ray.direction.set(0, 0, -1).applyMatrix4(tempMatrix);
    }
    // This marker is never a source object: only a validated raycast hit
    // from the authenticated existing floor may authorise teleportation.
    const teleportMarker = new THREE.Mesh(
      new THREE.RingGeometry(.18,.24,32),
      new THREE.MeshBasicMaterial({color:0x4ee0b8,side:THREE.DoubleSide,
        depthWrite:false,transparent:true,opacity:.9}),
    );
    teleportMarker.rotation.x=-Math.PI/2;
    teleportMarker.visible=false;
    scene.add(teleportMarker);

    function candidateTeleport(index:number) {
      aimController(controllers[index]);
      const hit=raycaster.intersectObjects(verifiedFloorMeshes.filter(sourceVisible), false)[0];
      if (!hit) return {accepted:false as const,reason:"no_verified_source_floor" as const};
      const id=hit.object.userData.surfaceId as string|undefined;
      if (!id) return {accepted:false as const,reason:"no_verified_source_floor" as const};
      const head=renderer.xr.getCamera().getWorldPosition(new THREE.Vector3());
      return evaluateSourceFloorTeleport(
        manifest,id,[hit.point.x,hit.point.y,hit.point.z],
        [head.x,head.y,head.z],
      );
    }
    type FixtureGrab={entry:PlacedItem;hand:THREE.Vector3;planePoint:THREE.Vector3|null};
    const fixtureGrabs:(FixtureGrab|null)[]=[null,null];
    const fixturePlane=new THREE.Plane(new THREE.Vector3(0,1,0),-.002);
    function fixtureDestination(grab:FixtureGrab,index:number):[number,number]{
      const hand=controllers[index].getWorldPosition(new THREE.Vector3());
      const at=topEditing()&&grab.planePoint?raycaster.ray.intersectPlane(fixturePlane,new THREE.Vector3()):null;
      const raw=at&&grab.planePoint?at.clone().sub(grab.planePoint):hand.clone().sub(grab.hand);
      const {dragGain,magnetic} = gestures.current.settings;
      const delta=adjustedObjectDelta(raw,dragGain,magnetic?objectGrid:0),dx=delta.x,dz=delta.z;
      return [Math.round((grab.entry.point[0]+dx)*20)/20,Math.round((grab.entry.point[2]+dz)*20)/20];
    }
    const xrGestures: (DraftGesture | null)[] = [null, null];
    const xrResize: (ResizeDrag | null)[] = [null, null];
    const xrPress: ({ context: PointerContext; menu: string | null; wallKey?:string|null } | null)[] = [null, null];
    const menuConsumed=[false,false];
    function menuTarget(layout:ReturnType<typeof menuLayout>){
      if(!toolsOpen)return null;
      const rayHit=buildOverlay.menuHit(raycaster,layout);
      if(!layout.radial&&menuStickFocus){
        const target=resolveRectMenuFocus(layout,rayHit?.index??-1,menuFocus,menuRayAtStick);
        menuStickFocus=target.stickFocus;
        if(target.index>=0)return {index:target.index,action:layout.buttons[target.index].action};
      }
      if(rayHit?.action)return rayHit;
      if(layout.radial){
        const right=inputSources.find(s=>s?.handedness==="right");
        const i=thumbstickSector(standardThumbstick(right));
        if(i>=0)return {index:i,action:layout.buttons[i]?.disabled?null:layout.buttons[i]?.action??null};
      }
      return rayHit;
    }
    function activateMenu(choice:MenuAction){
      // Never leave a stale hit map live while changing a submenu.
      displayedMenuLayout=null;cachedMenu=null;lastMenuLayoutTime=-Infinity;menuFocus=-1;menuStickFocus=false;menuStickArmed=false;
      lastMenuSignature="";lastMenuHover=-2;
      buildOverlay.hideMenu();
      if(automaticContext&&choice.area!=="context-edit"&&!(choice.area==="finish"&&choice.action==="close"))automaticContext=false;
      menuAction(choice);
      if(choice.area==="workspace-recent"||choice.area==="build"||choice.area==="done"||choice.area==="footprint"||(choice.area==="items"&&choice.action.kind==="choose")||(choice.area==="draft"&&(choice.action==="move"||choice.action==="stretch"))||(choice.area==="opening"&&choice.action==="drag"))closeTools();
    }
    function activateDisplayedMenu(current: ReturnType<typeof menuLayout>) {
      const shown=displayedMenuLayout;
      if(!shown)return false;
      const hit=menuTarget(shown);
      if(!hit?.action)return false;
      const action=displayedMenuAction(shown,current,hit.index);
      if(!action)return false;
      activateMenu(action);return true;
    }
    function menuKey(layout: ReturnType<typeof menuLayout>) {
      const hit=menuTarget(layout);
      return hit ? JSON.stringify(hit.action) : null;
    }
    function beginXrGesture(index: number) {
      selectEnd(index);menuConsumed[index]=false;
      // Only one controller may own a model-edit grab at a time.
      if(xrPress[1-index]){menuConsumed[index]=true;return;}
      aimController(controllers[index]);
      syncInputSelection();
      const handedness=inputSources[index]?.handedness;
      if(handedness==="left"){
        toggleTools();menuConsumed[index]=true;return;
      }
      if(!toolsOpen&&flagMode.current&&handedness!=="left"){menuConsumed[index]=true;captureFlag();return;}
      // A visible selected grip owns the press before any connected wall hit.
      if(!toolsOpen&&handedness!=="left"){
        const selectedGrip=selectedDraftGrip();
        if(selectedGrip){
          xrPress[index]={context:pointerContext(),menu:null};
          const hand=controllers[index].getWorldPosition(new THREE.Vector3());
          selectedGrip.fromController=[hand.x,hand.z];selectedGrip.handleControllerY=hand.y;
          xrGestures[index]=selectedGrip;return;
        }
      }
      if(toolsOpen&&automaticContext&&displayedMenuLayout&&!buildOverlay.menuHit(raycaster,displayedMenuLayout)&&!menuStickFocus){closeTools();}
      if(toolsOpen){
        const layout = menuLayout("");
        menuConsumed[index]=true;
        // The first trigger press activates one button. Release never needs to hit it again.
        if(!activateDisplayedMenu(layout))reportTool("Aim at a visible button, or move right stick to choose, then trigger.");
        else {
          const actuator=inputSources[index]?.gamepad?.hapticActuators?.[0];
          try{if(actuator)void Promise.resolve(actuator.pulse(.45,45)).catch(()=>{});}catch{/* optional controller capability */}
        }
        return;
      }
      
      if(floorPolygon){menuConsumed[index]=true;pickFloorCorner();return;}
      const menu = null;
      xrPress[index] = { context: pointerContext(), menu,wallKey:!menu&&gestures.current.settings.magnetic&&!build.current.buildState.tool&&!itemControls.current.active&&!resize.current.enabled&&!teleportSettings.current.teleportMode?targetWallAim()?.target.key??null:undefined };
      if (toolsOpen && (itemBrowser.open || stageMenuOpen || budgetOpen || layersOpen || wallProfilesOpen || helpOpen || menu !== null)) return;
      if(gateMode){menuConsumed[index]=true;handleFenceGateAim();return;}
      if(slabPlacement||slabDrawing)return;
      const stacked=stackedGesture();
      if(stacked&&"previous" in stacked){menuConsumed[index]=true;interaction.current.onStackedEdit?.(stacked.levelId,stacked.previous.proposalId);reportTool("Storey object selected. Aim at an edit diamond to move it.");return;}
      xrResize[index] = startResize(index);
      if (!xrResize[index]) {
        syncInputSelection();
        // Match desktop priority: explicit wall/ceiling intent must not be stolen by a fixture or roof.
        const explicitDraft=selectedDraftGrip()??(directSelection.current.kind!=="auto"?draftGesture():null);
        objectGrabs[index]=explicitDraft?null:startObject(index);if(objectGrabs[index])return;
        const object=explicitDraft?null:pickObject();if(object){
          const previous=currentObject();
          const identity=(o:ObjectTarget)=>o.kind==="item"?o.kind+":"+o.entry.id:o.kind==="slab"?o.kind+":"+o.slab.id:o.kind==="roof"?o.kind:o.kind+":"+o.id;
          const repeat=previous&&identity(previous)===identity(object);
          chooseObject(object,true);
          if(repeat){selectEnd(index);toggleTools();}
          menuConsumed[index]=true;return;
        }
        if(!explicitDraft&&interaction.current.mode==="inspect"&&!resize.current.projection&&!resize.current.enabled&&!multiSelect&&!itemControls.current.active&&!teleportSettings.current.teleportMode){
          syncItems();const context=itemView.contextAt(raycaster,topEditing()?60:4),entry=context?.entry;
          if(entry&&canEditFloorFixture(entry)){
            chooseObject({kind:"item",entry},true);menuConsumed[index]=true;
            reportTool("Fitting selected. Aim at a diamond or open options.");return;
          }
        }
        // Explicitly selected components take precedence over magnetic wall grabs.
        const pickedContext=!explicitDraft&&interaction.current.mode==="inspect"&&!multiSelect&&!teleportSettings.current.teleportMode?itemView.contextAt(raycaster,topEditing()?60:4):null;
        if(pickedContext?.component&&!selectedHandleShape()){finishContext=pickedContext;finishGroup=null;finishPage=0;cabinetPage="home";reportTool("Selected "+pickedContext.component.label+" · right grip to edit.");return;}
        const gesture = explicitDraft ?? draftGesture();
        if (gesture && "previous" in gesture) {
          if(gesture.direct){
            const alreadySelected=selectedDraftId===gesture.previous.proposalId;
            updateDraftSelection(gesture.previous.proposalId);select(null);
            if(gesture.handleY===undefined&&alreadySelected&&handedness!=="left"){
              selectEnd(index);toggleTools();menuConsumed[index]=true;return;
            }
            if(gesture.handleY===undefined){
              // A surface press is selection only, irrespective of hand movement.
              menuConsumed[index]=true;reportTool("Selected. Aim at an edit diamond to move or resize.");return;
            }
          }
          const hand = controllers[index].getWorldPosition(new THREE.Vector3());
          gesture.fromController = [hand.x, hand.z];
          gesture.handleControllerY=hand.y;
        }
        xrGestures[index] = gesture;
      }
    }
    const selectStart0 = () => beginXrGesture(0), selectStart1 = () => beginXrGesture(1);
    const selectEnd = (index: number) => {
      xrGestures[index] = null; xrResize[index] = null; xrPress[index] = null;fixtureGrabs[index]=null;objectGrabs[index]=null;
    };
    // Some XR runtimes deliver selectend before select. Commit a held edit once,
    // then consume a possible trailing select rather than losing the drag.
    const finishNativeSelect=(index:number)=>{if(xrPress[index]&&!menuConsumed[index]){trigger(index);menuConsumed[index]=true;}selectEnd(index);};
    const selectEnd0 = () => finishNativeSelect(0), selectEnd1 = () => finishNativeSelect(1);
    const trigger=(index:number)=>{
      if (!renderer.xr.isPresenting) return;
      if(menuConsumed[index])return;
      // Mark native presses consumed before any model edit or selection callback.
      if(xrPress[index])menuConsumed[index]=true;
      lastController = index;
      aimController(controllers[index]);
      if(!toolsOpen&&flagMode.current){menuConsumed[index]=true;captureFlag();return;}
      const layout = toolsOpen?menuLayout(""):null;
      const press = xrPress[index];
      if (press && (!samePointerContext(press.context) || press.menu !== (layout?menuKey(layout):null))) {
        reportTool("Edit cancelled because the active tool, storey or geometry changed during the grab.");
        selectEnd(index);
        return;
      }
      reportTool("");
      const { buildState } = build.current;
      if(floorPolygon&&!toolsOpen){pickFloorCorner();return;}
      if(!xrGestures[index]&&!toolsOpen&&!gateMode&&!slabPlacement&&!slabDrawing&&selectStackedDraft())return;
      if(gateMode&&!toolsOpen){handleFenceGateAim();return;}
      if(slabDrawing){addSlabCorner();return;}
      if(slabPlacement){placeSlabAtAim();return;}
      const resizing = xrResize[index];
      if (resizing) {
        xrResize[index] = null;
        resizeDrag(resizing,index);
        return;
      }
      const object=objectGrabs[index];objectGrabs[index]=null;if(object){finishObject(object,index);return;}
      objectSelection=null;
      const fixture=fixtureGrabs[index];fixtureGrabs[index]=null;
      if(fixture){
        const to=fixtureDestination(fixture,index);
        if(Math.hypot(to[0]-fixture.entry.point[0],to[1]-fixture.entry.point[2])>=.025)itemControls.current.onAction({kind:"edit-fixture",id:fixture.entry.id,edit:"move-to",move:{from:fixture.entry.point,to}});
        else if(itemView.operateCabinet(raycaster,topEditing()?60:4))reportTool("Fitting operated.");
        else reportTool("Fitting selected · hold trigger and move it, or right grip for finishes.");
        return;
      }
      const gesture = xrGestures[index];
      xrGestures[index] = null;
      if (gesture && completeDrag(gesture, index)) return;
      if(gesture?.direct&&"previous" in gesture){updateDraftSelection(gesture.previous.proposalId);select(null);reportTool("Selected draft "+gesture.kind+" · hold trigger and drag grips; right grip opens finishes.");return;}
      // Native selectstart consumes its matching select; runtimes without start can use select.
      if(toolsOpen){activateDisplayedMenu(menuLayout(""));return;}
      if ((toolsOpen&&(itemBrowser.open || stageMenuOpen || budgetOpen || layersOpen || wallProfilesOpen || helpOpen)) || resize.current.enabled) return;
      const item = itemControls.current.active;
      if (item) {
        placeSelectedItem(item);
        return;
      }
      if (buildState.tool) {
        const placement = aim();
        if (placement.hit) place(placement.hit);
        else reportTool(placement.hint);
        return;
      }
      if(!teleportSettings.current.teleportMode){
        const switchDistance=itemView.previewSwitchDistance(raycaster);
        if(switchDistance<=3&&!multiSelect&&!elevatedReturn){
          const hit=raycaster.intersectObjects(pickables.filter(o=>o.visible&&o instanceof THREE.Mesh&&sourceVisible(o)&&displaySurface(construction.current.stage,o.userData.surfaceKind)),false)[0];
          if(!hit||hit.distance>=switchDistance-.02){visualSettings.current.onPreviewLights(!visualSettings.current.previewLights);reportTool("Local preview lights toggled (not electrical circuit wiring).");return;}
        }
        syncItems();const component=itemView.contextAt(raycaster,topEditing()?60:4);if(multiSelect&&component&&(toggleDoorGroup(component)||toggleFixtureGroup(component)||toggleRoofGroup(component)))return;if(multiSelect&&(fixtureGroup.size||doorGroup.size))return;if(component?.component&&!multiSelect){if(!topEditing())openSelectedContext(component);reportTool("Selected "+component.component.label+(topEditing()?" · right grip for editing options.":" · choose an editing option."));return;}
        if(multiSelect){selectAtRay(press?.wallKey);return;}
        if(!itemView.operateCabinet(raycaster,topEditing()?60:4)&&!toggleAimedDoor()&&!inspectAimedSourceOpening())selectAtRay(press?.wallKey);return;
      }
      if(!renderer.xr.isPresenting){
        teleportSettings.current.onTeleportMessage("Start a VR session before teleporting.");
        return;
      }
      const target=candidateTeleport(index);
      if(!target.accepted || !target.destination){
        teleportSettings.current.onTeleportMessage(describeTeleportReason(target.reason));
        return;
      }
      const space=renderer.xr.getReferenceSpace();
      if(!space || typeof XRRigidTransform==="undefined"){
        teleportSettings.current.onTeleportMessage("SteamVR has no movable WebXR reference space.");
        return;
      }
      const head=renderer.xr.getCamera().getWorldPosition(new THREE.Vector3());
      const x=head.x-target.destination[0];
      const z=head.z-target.destination[2];
      try {
        // An incremental XR reference-space offset moves the virtual
        // observer without modifying any PlanReader source geometry.
        moveNavOffset({position:{x,y:0,z},orientation:{x:0,y:0,z:0,w:1}});
        teleportSettings.current.onTeleportMessage(
          `Moved ${(target.distanceM??0).toFixed(1)}m on verified floor (review navigation only)`,
        );
      } catch {
        teleportSettings.current.onTeleportMessage(
          "SteamVR declined the teleport reference-space change.",
        );
      }
    };
    /** Stand up through the ceiling under the highest part of the roof. The ground control brings you back. */
    function climbIntoRoof(){
      const space=renderer.xr.getReferenceSpace();if(!renderer.xr.isPresenting||!space||typeof XRRigidTransform==="undefined"||!currentShell)return;
      const spot=roofSpace(currentShell).spot();if(!spot){reportTool("There is no roof space to climb into.");return;}
      try{
        if(elevatedReturn)toggleElevatedView();const head=renderer.xr.getCamera().getWorldPosition(new THREE.Vector3()),[x,y,z]=spot;
        flightOrigin??=navOffset;moveNavOffset(navigationOffset(head,{x:x-head.x,y:y-head.y,z:z-head.z},0));reportTool("You are in the roof. Look around, then return to the ground.");
      }catch{reportTool("The headset declined the move.");}
    }
    function toggleElevatedView(){
      const space=renderer.xr.getReferenceSpace();
      if(!renderer.xr.isPresenting||!space||typeof XRRigidTransform==="undefined")return;
      try{
        if(elevatedReturn){setNavOffset(elevatedReturn);elevatedReturn=null;reportTool("Returned to walkthrough position.");return;}
        const frame=planPresentationFrame(gardenBounds??resize.current.box);
        if(!frame){reportTool("Open a bounded building scene to use 3D bird's-eye.");return;}
        const head=renderer.xr.getCamera().getWorldPosition(new THREE.Vector3());
        const target={x:frame.x,y:frame.overviewHeight,z:frame.z};
        const offset=navigationOffset(head,{x:target.x-head.x,y:target.y-head.y,z:target.z-head.z},0);
        const previous=navOffset;
        moveNavOffset(offset);
        elevatedReturn=previous;
        reportTool("Bird’s-eye editing: aim at a wall, hold trigger and drag. Left stick pans. Walkthrough restores your position.");
      }catch{reportTool("The XR runtime declined the view change.");}
    }
    let collisionKey:readonly unknown[]=[];let collisionWalls:NavigationWall[]=[];let collisionWallTop=0;
    function cachedNavigationWalls(){
      const stage=construction.current.stage,layers=construction.current.layers;
      const key=[interaction.current.visibleIds,resize.current.projection,build.current.buildState.walls,build.current.buildLevel,moveSettings.current.wallMoveState,stage,layers,openDoors];
      if(key.every((v,i)=>v===collisionKey[i]))return collisionWalls;
      collisionKey=key;collisionWalls=[];collisionWallTop=0;
      const walls=collisionWalls;
      const sourceMoves=new Map((moveSettings.current.wallMoveState?safeWallMoves(moveSettings.current.wallMoveState,manifest):[]).map(m=>[m.objectId,m]));
        for(const row of manifest.objects){
          const g=row.geometry;
          if(row.objectType!=="wall"||!g||!point2(g.start)||!point2(g.end)||!navigationWallFace(g,interaction.current.visibleIds.has(row.objectId)&&displaySurface(stage,undefined)))continue;
          const projection=resize.current.projection;
          const w=projection?{start:projectPlan(g.start,projection),end:projectPlan(g.end,projection)}:g;
          const move=sourceMoves.get(row.objectId);
          const dx=(move?.dx??0)*(projection?.scaleX??1),dz=(move?.dz??0)*(projection?.scaleZ??1);
          if(g.kind==="wallFace")collisionWallTop=Math.max(collisionWallTop,g.heightM);
          walls.push({start:[w.start[0]+dx,w.start[1]+dz],end:[w.end[0]+dx,w.end[1]+dz]});
        }
        for(const raw of build.current.buildState.walls){
          if(raw.scopeKey!==sceneScope||(build.current.buildLevel&&raw.levelId!==build.current.buildLevel))continue;
          if(!draftWallLayerVisible(stage,layers,profileDetails(raw.assembly).core==="masonry"))continue;
          const w=resize.current.projection?projectWall(raw,resize.current.projection):raw;
          const showDoors=layerVisible(layers,"openings",stage!=="slab"&&stage!=="framing"&&stage!=="rough-in"&&stage!=="insulation");
          if(Number.isFinite(raw.heightM))collisionWallTop=Math.max(collisionWallTop,raw.heightM);
          walls.push(...localNavigationWalls(w,openDoors,showDoors));
        }
      return walls;
    }
    function stationaryNavigation(now:number){
      const dt=lastNavTime?Math.min(.05,Math.max(0,(now-lastNavTime)/1000)):0;
      lastNavTime=now;
      if(!renderer.xr.isPresenting||!dt||toolsOpen&&!automaticContext||xrPress.some(Boolean)||xrGestures.some(Boolean)||xrResize.some(Boolean)||objectGrabs.some(Boolean)||activeGrip||itemBrowser.open||(toolsOpen&&(stageMenuOpen||budgetOpen||layersOpen||wallProfilesOpen||helpOpen||numberPad))||resize.current.enabled||teleportSettings.current.teleportMode)return;
      const left=inputSources.find(s=>s?.handedness==="left"),right=inputSources.find(s=>s?.handedness==="right");
      const move=standardThumbstick(left),rightStick=standardThumbstick(right);
      if(stickNeedsNeutral){if(Math.hypot(...rightStick)<.2)stickNeedsNeutral=false;else return;}
      const turn=snapTurn(turnAxis(rightStick),turnArmed);
      turnArmed=turn.armed;
      const rise=flightInput(rightStick);
      // Right thumbstick press: drop straight back to the walking floor (one action per press).
      const pressed=thumbstickPressed(right),groundReturn=pressed&&!groundReturnHeld&&-navOffset.position.y>.01&&!elevatedReturn;groundReturnHeld=pressed;
      if(!move[0]&&!move[1]&&!turn.angle&&!rise&&!groundReturn)return;
      if(automaticContext){if(Math.hypot(...move)>.25||rise||groundReturn){closeTools();}else return;}
      const space=renderer.xr.getReferenceSpace();
      if(!space||typeof XRRigidTransform==="undefined")return;
      const headCamera=renderer.xr.getCamera(),head=headCamera.getWorldPosition(new THREE.Vector3());
      const direction=headCamera.getWorldDirection(new THREE.Vector3());
      const forward:[number,number]=Math.hypot(direction.x,direction.z)>.05?[direction.x,direction.z]:[0,-1];
      let delta=walkDelta(move,forward,walkSpeed,dt);
      const box=resize.current.box;
      if(!box)return;
      const navWalls=cachedNavigationWalls();
      // Hover/flight for roof inspection: lift is height above the walking level, kept when the stick is released.
      const lift=Math.max(0,-navOffset.position.y);
      const overBuilding=head.x>=box.minX&&head.x<=box.maxX&&head.z>=box.minZ&&head.z<=box.maxZ;
      const roofTop=inspectionTop(Math.max(collisionWallTop,stackedRoofTop),construction.current.shell?.surfaces.filter(s=>s.kind==="roof").flatMap(s=>s.vertices)??[]);
      if(groundReturn&&flightOrigin){try{setNavOffset(flightOrigin);flightOrigin=null;reportTool("Returned to take-off position.");}catch{reportTool("XR runtime declined ground return.");}return;}
      if(groundReturn&&overBuilding){reportTool("Move outside the building to descend safely.");return;}
      const dy=groundReturn?groundReturnDelta(lift):verticalFlightStep(rise,lift,roofTop,flightSpeed(walkSpeed),dt,descentFloorLift(lift,head.y,roofTop,overBuilding));
      if(!elevatedReturn&&lift<.001&&dy>0)flightOrigin=navOffset;
      if(lift+dy<.001)flightOrigin=null;
      if(groundReturn)reportTool("Back on the floor.");
      // Local navigation only: stay within the displayed building plus a 3m perimeter.
      const bounded=(at:number,d:number,min:number,max:number)=>at<min?Math.max(0,d):at>max?Math.min(0,d):Math.max(min,Math.min(max,at+d))-at;
      const limits=inspectionBounds(box,visualSettings.current.siteBounds);
      delta=[bounded(head.x,delta[0],limits.minX,limits.maxX),bounded(head.z,delta[1],limits.minZ,limits.maxZ)];
      if(!elevatedReturn&&!ghostMode&&!hoverClearsWalls(head.y+dy,collisionWallTop)){
        delta=collisionLimitedStep([head.x,head.z],delta,navWalls);
      }
      if(!delta[0]&&!delta[1]&&!turn.angle&&!dy)return;
      try{
        const offset=navigationOffset(head,{x:delta[0],y:dy,z:delta[1]},turn.angle);
        moveNavOffset(offset);
      }catch{lastNavTime=0;}
    }
    const select0 = () => trigger(0);
    const select1 = () => trigger(1);
    // SteamVR presents Sony Sense controllers as standard XR input sources.
    // Do not rely on a proprietary profile name or guessed Sony button IDs:
    // WebXR 'select' aims with the trigger, 'squeeze' invokes the grip action.
    // Some OpenXR/browser combinations omit squeeze events, so xr-standard
    // Gamepad button #1 is an opt-in semantic fallback (one action per release).
    const inputSources: (PcVrInputSource | null)[] = [null, null];
    const squeezeTracker = new PcVrSqueezeTracker();
    const report = (presenting = renderer.xr.isPresenting, performance?: PcVrSessionReport["performance"]) => {
      const controllerInfos = inputSources.map(inspectPcVrController)
        .filter((item): item is PcVrControllerInfo => item !== null);
      sessionReportCallback.current({presenting, controllers: controllerInfos, ...(performance?{performance}:{})});
    };
    function applyFinishSqueeze() {
      if (toolsBusy() || teleportSettings.current.teleportMode) return;
      const id = picked.current;
      if (id && sourceById.has(id)) cycleCallback.current(id);
    }
    // Standard Sense grip actions start/finish a reversible wall translation.
    // Original geometry stays untouched: only renderer Object3D.position moves.
    let activeGrip: { index:number; objectId:string; from:THREE.Vector3 } | null = null;
    const nativeGripSeen = [false,false], fallbackGripDown = [false,false];
    const previousB: (boolean|null)[] = [null,null];
    const beginGrip = (index:number) => {
      if (interaction.current.mode !== "wall-move" || itemBrowser.open || stageMenuOpen || budgetOpen || activeGrip) return;
      const id = picked.current;
      const row = sourceById.get(id ?? "");
      if (!id || !row || row.objectType !== "wall" ||
          !row.geometry || !["wallFace","wallLine"].includes(row.geometry.kind)) return;
      activeGrip = {index,objectId:id,
        from:controllers[index].getWorldPosition(new THREE.Vector3())};
    };
    const endGrip = (index:number) => {
      const held=activeGrip;
      if (!held || held.index !== index) return;
      activeGrip=null;
      if (interaction.current.mode !== "wall-move" || itemBrowser.open || stageMenuOpen || budgetOpen) return;
      const p=controllers[index].getWorldPosition(new THREE.Vector3());
      const dx=p.x-held.from.x,dz=p.z-held.from.z;
      if (Number.isFinite(dx)&&Number.isFinite(dz))
        moveSettings.current.onMoveDelta(held.objectId,dx,dz);
    };
    function handleGripAction(index:number){
      if(inputSources[index]?.handedness==="left"){toggleTools();return;}
      if(inputSources[index]?.handedness==="right"&&interaction.current.mode==="inspect"&&!resize.current.enabled&&!resize.current.projection&&!build.current.buildState.tool&&!itemControls.current.active){toggleTools(true);return;}
      if(moveSettings.current.moveMode!=="move")applyFinishSqueeze();
    }
    const nativeStart0 = () => {
      squeezeTracker.onNativeStart("0");
      nativeGripSeen[0] = true;
      if(inputSources[0]?.handedness!=="left")beginGrip(0);
    };
    const nativeStart1 = () => {
      squeezeTracker.onNativeStart("1");
      nativeGripSeen[1] = true;
      if(inputSources[1]?.handedness!=="left")beginGrip(1);
    };
    const nativeEnd0 = () => endGrip(0), nativeEnd1 = () => endGrip(1);
    const squeeze0 = () => {
      if (squeezeTracker.onNativeSqueeze("0"))handleGripAction(0);
    };
    const squeeze1 = () => {
      if (squeezeTracker.onNativeSqueeze("1"))handleGripAction(1);
    };
    const connected = (event: unknown, index: number) => {
      const source = event && typeof event === "object" && "data" in event
        ? (event as {data?: PcVrInputSource}).data ?? null : null;
      inputSources[index] = source;
      previousB[index]=null;
      squeezeTracker.clear(String(index));
      nativeGripSeen[index]=false;
      fallbackGripDown[index]=false;
      if(activeGrip?.index===index)activeGrip=null;
      report();
    };
    const disconnect = (index: number) => {
      inputSources[index] = null;
      previousB[index]=null;
      squeezeTracker.clear(String(index));
      selectEnd(index);
      menuConsumed[index]=false;
      nativeGripSeen[index]=false;
      fallbackGripDown[index]=false;
      if(activeGrip?.index===index)activeGrip=null;
      report();
    };
    const connected0 = (event: unknown) => connected(event, 0);
    const connected1 = (event: unknown) => connected(event, 1);
    const disconnected0 = () => disconnect(0);
    const disconnected1 = () => disconnect(1);
    const onSessionStart = () => {
      toolsOpen=false;automaticContext=false;hoverDwell.reset();ghostMode=false;displayedMenuLayout=null;menuPose=null;menuConsumed.fill(false);renderer.shadowMap.needsUpdate=true;
      previousB.fill(null);
      reportTool("Right trigger: select or grab diamond. Left trigger: options. Right grip: finishes. B: deselect.");
      elevatedReturn=null;navBase=null;navOffset=identityNavOffset();flightOrigin=null;floorPolygon=null;updateFloorGuide();gateMode=null;gateMoveIndex=undefined;gateMoveWitness=null;groundReturnHeld=false;turnArmed=true;lastNavTime=0;
      cancelPointer();
      lastController = -1;
      squeezeTracker.clear();
      nativeGripSeen.fill(false);
      fallbackGripDown.fill(false);
      activeGrip=null;
      report(true);
    };
    const onSessionEnd = () => {
      closeTools();ghostMode=false;renderer.shadowMap.enabled=true;
      budgetOpen=false;budgetPage=0;
      elevatedReturn=null;navBase=null;navOffset=identityNavOffset();flightOrigin=null;floorPolygon=null;updateFloorGuide();gateMode=null;gateMoveIndex=undefined;gateMoveWitness=null;groundReturnHeld=false;turnArmed=true;lastNavTime=0;
      buildOverlay.hideMenu();
      itemBrowser = EMPTY_ITEM_BROWSER;
      stageMenuOpen = false;
      xrGestures.fill(null);fixtureGrabs.fill(null);objectGrabs.fill(null);objectSelection=null;
      xrResize.fill(null);
      xrPress.fill(null);menuConsumed.fill(false);
      inputSources[0] = null;
      inputSources[1] = null;
      squeezeTracker.clear();
      nativeGripSeen.fill(false);
      fallbackGripDown.fill(false);
      activeGrip=null;
      report(false);
    };
    renderer.xr.addEventListener("sessionstart", onSessionStart);
    renderer.xr.addEventListener("sessionend", onSessionEnd);
    controllers[0].addEventListener("connected", connected0);
    controllers[1].addEventListener("connected", connected1);
    controllers[0].addEventListener("disconnected", disconnected0);
    controllers[1].addEventListener("disconnected", disconnected1);
    controllers[0].addEventListener("squeezestart", nativeStart0);
    controllers[1].addEventListener("squeezestart", nativeStart1);
    controllers[0].addEventListener("squeezeend", nativeEnd0);
    controllers[1].addEventListener("squeezeend", nativeEnd1);
    controllers[0].addEventListener("squeeze", squeeze0);
    controllers[1].addEventListener("squeeze", squeeze1);
    controllers[0].addEventListener("select", select0);
    controllers[1].addEventListener("select", select1);
    controllers[0].addEventListener("selectstart", selectStart0);
    controllers[1].addEventListener("selectstart", selectStart1);
    controllers[0].addEventListener("selectend", selectEnd0);
    controllers[1].addEventListener("selectend", selectEnd1);
    for (const controller of controllers) {
      const pointer = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints([
          new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 0, -2)
        ]),
        new THREE.LineBasicMaterial({ color: 0x45c6b4 })
      );
      controller.add(pointer);
      scene.add(controller);
    }

    // Keep local-floor / bounded-floor optional for the SteamVR OpenXR runtime.
    // The browser remains responsible for opening the immersive session.
    const vrButton = document.createElement("button");
    vrButton.id = "VRButton";
    vrButton.type = "button";
    Object.assign(vrButton.style, {position:"absolute",bottom:"20px",left:"50%",transform:"translateX(-50%)",padding:"12px 20px",zIndex:"999",background:"#18232c",color:"#fff",border:"1px solid #fff",borderRadius:"6px",cursor:"pointer"});
    vrButton.setAttribute("aria-label", "Enter or exit VR");
    let vrPending = false, vrSupported = false, vrClosed = false;
    let requestedSession: XRSession | null = null;
    const refreshVrButton = () => {
      if(vrClosed)return;
      const active = renderer.xr.isPresenting && !!renderer.xr.getSession();
      vrButton.textContent = vrPending ? "Connecting VR…" : active ? "Exit VR" : vrSupported ? "Enter VR" : "VR unavailable";
      vrButton.disabled = vrPending || (!active && !vrSupported);
    };
    const onVrEnded = () => {requestedSession=null;vrPending=false;refreshVrButton();};
    renderer.xr.addEventListener("sessionstart", refreshVrButton);
    renderer.xr.addEventListener("sessionend", onVrEnded);
    refreshVrButton();
    const xr = navigator.xr;
    if(xr)void xr.isSessionSupported("immersive-vr").then(supported=>{vrSupported=supported;refreshVrButton();}).catch(()=>{reportTool("Unable to check headset VR support. Open the secure headset browser URL.");});
    else vrButton.title="Open this app using HTTPS in a WebXR-compatible headset browser.";
    vrButton.onclick = async () => {
      if(vrPending||vrClosed||!xr)return;
      vrPending=true;refreshVrButton();
      let session: XRSession | null = null;
      try {
        const existing=renderer.xr.getSession();
        if(existing){await existing.end();return;}
        renderer.xr.setFramebufferScaleFactor(xrFramebufferScaleForMode(visualSettings.current.quality, !!visualSettings.current.lockHighVr));
        session=await xr.requestSession("immersive-vr",{optionalFeatures:["local-floor","bounded-floor"]});
        if(vrClosed){await session.end();return;}
        requestedSession=session;
        session.addEventListener("end",onVrEnded,{once:true});
        // Local reference space is guaranteed by immersive VR; floor tracking is optional.
        renderer.xr.setReferenceSpaceType(session.enabledFeatures?.includes("local-floor")?"local-floor":"local");
        await renderer.xr.setSession(session);
        // Use 0.5 peripheral foveation in standalone VR for sharp center vision + 35-45% GPU headroom (prevents Quest 3 side black voids).
        if(renderer.xr.getFoveation()!==undefined)renderer.xr.setFoveation(visualSettings.current.lockHighVr?0:visualSettings.current.quality==="performance"?1:0.5);
        if(vrClosed)await session.end().catch(()=>{});
        else if(!renderer.xr.isPresenting)throw new Error("Headset compositor did not start");
      } catch(error) {
        if(session)await session.end().catch(()=>{});
        requestedSession=null;
        if(!vrClosed)reportTool("VR connection failed: "+(error instanceof Error?error.message:String(error))+". Tap Enter VR to retry.");
      } finally {vrPending=false;refreshVrButton();}
    };
    parent.append(vrButton);

    function onResize() {
      // The compositor owns the immersive framebuffer; desktop ResizeObserver
      // events must not resize the renderer while the headset is presenting.
      if(renderer.xr.isPresenting)return;
      const width = Math.max(parent?.clientWidth || 1, 1);
      const height = Math.max(parent?.clientHeight || 1, 1);
      const ratio=desktopPixelRatio(desktopQuality);if(renderer.getPixelRatio()!==ratio)renderer.setPixelRatio(ratio);
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      renderer.setSize(width, height, false);
    }
    const resizeObserver = new ResizeObserver(onResize);
    resizeObserver.observe(parent);
    onResize();

    let selectedLabel: THREE.Sprite | null = null;
    let draftDimension:THREE.Sprite|null=null,draftDimensionKey="";
    let lastLabelId: string | null = null;
    const dimensionGroup=new THREE.Group();scene.add(dimensionGroup);
    let dimensionsKey:readonly unknown[]=[];
    function clearDimensions(){for(const child of [...dimensionGroup.children]){dimensionGroup.remove(child);if(child instanceof THREE.Sprite){child.material.map?.dispose();child.material.dispose();}}}
    function refreshDimensions(){
      const s=construction.current,visible=interaction.current.visibleIds,b=build.current.buildState,projection=resize.current.projection;
      const currentLevel=interaction.current.level,sourceMoves=moveSettings.current.wallMoveState;
      const key=[s.allDimensions,s.stage,s.layers,visible,b.walls,b.ceilings,currentLevel,projection,sourceMoves,!!elevatedReturn];
      if(key.every((v,i)=>v===dimensionsKey[i]))return;dimensionsKey=key;clearDimensions();
      if(!s.allDimensions)return;
      // Suppress original dimensions when source moves or footprint projection are active.
      const sourceVisibleIds=projection||sourceMoves?new Set<string>():visible;
      const geometry=projection?{walls:b.walls.map(w=>projectWall(w,projection)),ceilings:b.ceilings.map(c=>projectCeiling(c,projection))}:b;
      const entries=reviewDimensions(manifest,geometry,currentLevel,sourceVisibleIds).filter(d=>displaySurface(s.stage,d.kind==="wall"?undefined:d.kind));
      // Cap simultaneous sprites for standalone headset memory; selected dimensions remain available separately.
      for(const d of entries.slice(0,40)){const sprite=labelSprite(d.label);sprite.position.set(...d.position);sprite.scale.set(1.45,.29,1);dimensionGroup.add(sprite);}
    }
    let lastMood: LightingMood | null = null;
    let lastPreviewLighting=-Infinity;
    const lightEye=new THREE.Vector3();
    let lastQuality: RenderQuality | null = null;
    let shadowKey:readonly unknown[]=[];let lastShadowRefresh=-Infinity;
    let fittedShadowKey:readonly unknown[]=[];
    let shadowHouseBounds:{minX:number;maxX:number;minZ:number;maxZ:number}|null=null;
    let materialBudgetKey:readonly unknown[]=[];
    let lastPresenting=false;
    let lastDetail: SurfaceDetail | null = null;
    let lastCameraSerial: number | null = null;
    let lastCaptureSerial = visualSettings.current.captureSerial;
    let disposed = false;
    const gripPosition = new THREE.Vector3();
    let indexedMoveState: WallMoveHistory | null | undefined;
    const movesById = new Map<string, ReturnType<typeof safeWallMoves>[number]>();
    let planMoves:ReturnType<typeof safeWallMoves>=[];
    let appliedMovementKey:readonly unknown[]=[];
    let planExtra:WallVisual[]=[];let planExtraBatch:WallVisual[]|undefined;let planExtraSingle:WallVisual|null|undefined;
    let frameStart=0,previousFrame=0,frameCount=0,worstFrame=0;
    let qualityPreference:RenderQuality|null=null,wasPresenting=false;let xrBudget:XrQualityState={cap:1,slow:0,fast:0};
    let sourceAppearanceKey: readonly unknown[] = [];
    let surfaceVisibilityKey: readonly unknown[] = [];
    const hoverThrottle=new HoverRaycastThrottle();
    const perfTelemetry=new RenderPerfTelemetry();
    const maxAniso=recommendedAnisotropy(renderer.capabilities.getMaxAnisotropy(),false,softwareDesktop);
    renderer.domElement.dataset.maxAnisotropy=String(maxAniso);
    const desktopGovernor=new DesktopRenderGovernor(),desktopDemand=new DesktopFrameDemand();
    // Preserve XR adaptive budget; cap only software desktop renderers.
    if(softwareDesktop){desktopQuality="performance";onResize();}
    renderer.domElement.dataset.softwareRenderer=String(softwareDesktop);
    let desktopInputUntil=-Infinity;
    const yieldDesktopInput=(event:Event)=>{
      if(!renderer.xr.isPresenting&&event.target instanceof Node&&!renderer.domElement.contains(event.target))
        desktopInputUntil=performance.now()+120;
    };
    for(const type of ["pointerdown","pointerup","keydown","input","change"])window.addEventListener(type,yieldDesktopInput,true);
    // Smooth desktop keyboard walk-around: Arrow keys / WASD to walk & strafe, Q/E for height, Shift to sprint
    const walkKeys = new Set<string>();
    const WALK_CODES = new Set([
      "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
      "KeyW", "KeyS", "KeyA", "KeyD", "KeyQ", "KeyE", "PageUp", "PageDown",
    ]);
    let walkShift = false;
    let walkAlt = false;
    let lastWalkNow = performance.now();
    const kbWalkForward = new THREE.Vector3();
    const kbWalkRight = new THREE.Vector3();
    const kbWalkDelta = new THREE.Vector3();
    const isTypingTarget = (target: EventTarget | null) =>
      target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
    const onWalkKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || isTypingTarget(e.target)) return;
      if (moveSettings.current.moveMode !== "inspect" && e.code.startsWith("Arrow")) return;
      if (!WALK_CODES.has(e.code)) return;
      e.preventDefault();
      walkKeys.add(e.code);
      walkShift = e.shiftKey;
      walkAlt = e.altKey;
    };
    const onSlabKey = (e: KeyboardEvent) => {
      slabFree=e.shiftKey;if(!slabDrawing||renderer.xr.isPresenting||isTypingTarget(e.target))return;
      if(e.key==="Enter")finishSlabDrawing();else if(e.key==="Escape")stopSlabDrawing();else if(e.key==="Backspace"){slabPoints.pop();slabGuideKey="";}else return;
      e.preventDefault();e.stopImmediatePropagation();
    };
    window.addEventListener("keydown",onSlabKey,true);
    const onWalkKeyUp = (e: KeyboardEvent) => {
      walkKeys.delete(e.code);
      walkShift = e.shiftKey;
      walkAlt = e.altKey;
    };
    const onWalkBlur = () => { walkKeys.clear(); walkShift = false; walkAlt = false; };
    window.addEventListener("keydown", onWalkKeyDown);
    window.addEventListener("keyup", onWalkKeyUp);
    window.addEventListener("blur", onWalkBlur);

    renderer.setAnimationLoop((now) => {
      const presenting=renderer.xr.isPresenting;
      if(!presenting){
        const paused=document.hidden||sceneLoading.current();
        if(paused){desktopDemand.reset();desktopGovernor.idle();return;}
        const walking = walkKeys.size > 0;
        if(walking){
          const dt = Math.min(0.05, Math.max(0.004, (now - lastWalkNow) / 1000));
          const speed = walkShift ? 7.5 : walkAlt ? 1.2 : 3.4;
          camera.getWorldDirection(kbWalkForward);
          kbWalkForward.y = 0;
          if (kbWalkForward.lengthSq() < 1e-6) kbWalkForward.set(0, 0, -1);
          kbWalkForward.normalize();
          kbWalkRight.crossVectors(kbWalkForward, camera.up).normalize();
          kbWalkDelta.set(0, 0, 0);
          // arrows turn the head; on the flat plan they slide it instead
          const flat=visualSettings.current.cameraRequest.mode==="plan",key=(k:string)=>walkKeys.has(k)?1:0,slow=walkAlt?.35:walkShift?1.8:1;
          if(flat)kbWalkForward.set(0,0,-1),kbWalkRight.set(1,0,0);
          else{const yaw=(key("ArrowRight")-key("ArrowLeft"))*TURN_SPEED*slow*dt,look=(key("ArrowUp")-key("ArrowDown"))*LOOK_SPEED*slow*dt;if(yaw||look)turnView(yaw,look);}
          if (flat&&walkKeys.has("ArrowUp") || walkKeys.has("KeyW")) kbWalkDelta.add(kbWalkForward);
          if (flat&&walkKeys.has("ArrowDown") || walkKeys.has("KeyS")) kbWalkDelta.sub(kbWalkForward);
          if (flat&&walkKeys.has("ArrowRight") || walkKeys.has("KeyD")) kbWalkDelta.add(kbWalkRight);
          if (flat&&walkKeys.has("ArrowLeft") || walkKeys.has("KeyA")) kbWalkDelta.sub(kbWalkRight);
          if (kbWalkDelta.lengthSq() > 0) kbWalkDelta.normalize().multiplyScalar(speed * dt);
          if (walkKeys.has("KeyE") || walkKeys.has("PageUp")) kbWalkDelta.y += speed * 0.65 * dt;
          if (walkKeys.has("KeyQ") || walkKeys.has("PageDown")) kbWalkDelta.y -= speed * 0.65 * dt;
          if (camera.position.y + kbWalkDelta.y < 0.35) kbWalkDelta.y = Math.max(0, 0.35 - camera.position.y);
          camera.position.add(kbWalkDelta);
          controls.target.add(kbWalkDelta);
        }
        lastWalkNow = now;
        controls.mouseButtons.LEFT=headMode()?-1 as unknown as THREE.MOUSE:visualSettings.current.cameraRequest.mode==="plan"?THREE.MOUSE.PAN:THREE.MOUSE.ROTATE;
        if(easy.current.facing){camera.getWorldDirection(headFacing);if(visualSettings.current.cameraRequest.mode==="plan")easy.current.facing.current=[0,-1];else easy.current.facing.current=[headFacing.x,headFacing.z];}
        if((!walking && performance.now()<desktopInputUntil)||!desktopGovernor.allow(now,visualSettings.current.quality,false))return;
        controls.update();
        const state=[visualSettings.current.captureSerial,desktopGovernor.cap,flagRevision.current,itemView.motionRevision(),itemView.photoFurnitureCount(),interaction.current,visualSettings.current,construction.current,build.current,resize.current,itemControls.current,serviceLinks.current,moveSettings.current,directSelection.current,picked.current,draftMap.current,addedWallRef.current,addedWallsRef.current,openDoors,selectedDraftId,outdoorHdr,hoveringCanvas,mouse.x,mouse.y,camera.position.x,camera.position.y,camera.position.z,camera.quaternion.x,camera.quaternion.y,camera.quaternion.z,camera.quaternion.w,renderer.domElement.width,renderer.domElement.height];
        const pendingLining=sourceLiningCursor<sourceLiningPending.length&&sourceLiningCache.size<120&&sourceLiningVertices<1_000_000;
        if(!desktopDemand.shouldDraw(now,state,!!startPointer||!!headDrag||!!slabDrawing||pendingLining||walking)){desktopGovernor.idle();return;}
      }else{desktopGovernor.reset();desktopDemand.reset();}
      const renderStarted=performance.now();
      stationaryNavigation(now);
      updateSlabGuide();
      const axisBox=gardenBounds??resize.current.box;axisMarkers.update(axisBox,visualSettings.current.inspection.showGrid&&(renderer.xr.isPresenting?!!elevatedReturn:visualSettings.current.cameraRequest.mode!=="walk"));axisMarkers.issues(easy.current.issues,easy.current.issues.length>0);
      announceObject();if(renderer.xr.isPresenting&&easy.current.facing){renderer.xr.getCamera().getWorldDirection(headFacing);if(Math.hypot(headFacing.x,headFacing.z)>.05)easy.current.facing.current=elevatedReturn?[0,-1]:[headFacing.x,headFacing.z];}
      const eye=camera.getWorldPosition(SCRATCH_VEC3_B);checkRoofSpace(eye);
axisMarkers.mark(easy.current.marker,axisBox);
      // Multi-user VR co-presence: animate remote Builder/Client avatars smoothly and sync poses over LAN/HTTPS.
      const cpState = coPresenceRef.current;
      const cpDt = lastAvatarTick ? Math.min(0.1, Math.max(0.001, (now - lastAvatarTick) / 1000)) : 0.016;
      lastAvatarTick = now;
      if (cpState.config) {
        coPresenceLayer.tick(cpDt);
        if (lastCoPresenceRoom && lastCoPresenceRoom !== cpState.config.room && lastCoPresencePeerId) {
          void fetch(`/api/vr-studio/session/${encodeURIComponent(lastCoPresenceRoom)}/leave`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ peerId: lastCoPresencePeerId }),
          }).catch(() => {});
          coPresenceLayer.clear();
          lastCoPresenceKnownDraftRev = 0;
          lastCoPresenceSentDraftRev = -1;
        }
        lastCoPresenceRoom = cpState.config.room;
        lastCoPresencePeerId = cpState.config.peerId;
        if (!coPresenceInFlight && now - lastCoPresenceSync >= 140) {
          coPresenceInFlight = true;
          lastCoPresenceSync = now;
          const activeCam = presenting ? renderer.xr.getCamera() : camera;
          activeCam.getWorldPosition(cpHeadPos);
          activeCam.getWorldQuaternion(cpHeadQuat);
          cpHeadEuler.setFromQuaternion(cpHeadQuat, "YXZ");
          let leftHand: [number, number, number] | null = null;
          let rightHand: [number, number, number] | null = null;
          let laser: { origin: [number, number, number]; target: [number, number, number] } | null = null;
          if (presenting) {
            for (let i = 0; i < controllers.length; i++) {
              const src = inputSources[i];
              if (!src) continue;
              controllers[i].getWorldPosition(cpHandPos);
              const pt: [number, number, number] = [
                Math.round(cpHandPos.x * 1000) / 1000,
                Math.round(cpHandPos.y * 1000) / 1000,
                Math.round(cpHandPos.z * 1000) / 1000,
              ];
              if (src.handedness === "left") leftHand = pt;
              else {
                rightHand = pt;
                controllers[i].getWorldDirection(cpLaserDir).negate();
                cpLaserTarget.copy(cpHandPos).addScaledVector(cpLaserDir, 5.5);
                laser = {
                  origin: pt,
                  target: [
                    Math.round(cpLaserTarget.x * 1000) / 1000,
                    Math.round(cpLaserTarget.y * 1000) / 1000,
                    Math.round(cpLaserTarget.z * 1000) / 1000,
                  ],
                };
              }
            }
          }
          const cfg = cpState.config;
          const sendDraft = cfg.role === "builder" && cpState.draft && cpState.draftRevision > lastCoPresenceSentDraftRev;
          const payload = {
            peerId: cfg.peerId,
            name: cfg.name,
            role: cfg.role,
            workspace: cfg.workspace,
            inVr: presenting,
            head: [
              Math.round(cpHeadPos.x * 1000) / 1000,
              Math.round(cpHeadPos.y * 1000) / 1000,
              Math.round(cpHeadPos.z * 1000) / 1000,
            ],
            yaw: Math.round(cpHeadEuler.y * 1000) / 1000,
            pitch: Math.round(cpHeadEuler.x * 1000) / 1000,
            leftHand,
            rightHand,
            laser,
            knownDraftRevision: lastCoPresenceKnownDraftRev,
            ...(sendDraft ? { draftRevision: cpState.draftRevision, draft: cpState.draft } : {}),
          };
          if (sendDraft) lastCoPresenceSentDraftRev = cpState.draftRevision;
          void fetch(`/api/vr-studio/session/${encodeURIComponent(cfg.room)}/presence`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          })
            .then(r => (r.ok ? (r.json() as Promise<CoPresenceResponse>) : null))
            .then(data => {
              if (!data || disposedScene) return;
              coPresenceLayer.syncPeers(data.peers ?? [], cfg.peerId);
              coPresenceRef.current.onPeers?.(data.peers ?? []);
              if (data.sharedDraft && data.sharedDraftRevision > lastCoPresenceKnownDraftRev) {
                lastCoPresenceKnownDraftRev = data.sharedDraftRevision;
                coPresenceRef.current.onSharedDraft?.(data.sharedDraft, data.sharedDraftRevision);
              }
            })
            .catch(() => {})
            .finally(() => {
              coPresenceInFlight = false;
            });
        }
      } else if (lastCoPresenceRoom && lastCoPresencePeerId) {
        const leaveRoom = lastCoPresenceRoom;
        const leavePeer = lastCoPresencePeerId;
        lastCoPresenceRoom = null;
        lastCoPresencePeerId = null;
        coPresenceLayer.clear();
        void fetch(`/api/vr-studio/session/${encodeURIComponent(leaveRoom)}/leave`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ peerId: leavePeer }),
        }).catch(() => {});
      }
      const { mood: activeMood, quality: requestedQuality, detail: activeDetail,
        inspection: activeInspection } = visualSettings.current;
      if(presenting!==wasPresenting||qualityPreference!==requestedQuality){qualityPreference=requestedQuality;frameStart=previousFrame=frameCount=worstFrame=0;xrBudget={cap:xrQualityLimit(requestedQuality),slow:0,fast:0};}
      wasPresenting=presenting;
      // During an active desktop grab, defer resolution/shadow changes until release.
      const lockVr=!!visualSettings.current.lockHighVr;
      const activeQuality=!presenting&&startPointer&&lastQuality?lastQuality:presenting&&lockVr?requestedQuality:adaptiveRenderQuality(requestedQuality,presenting?xrBudget.cap:softwareDesktop?0:desktopGovernor.cap);
      renderer.domElement.dataset.effectiveQuality=activeQuality;renderer.domElement.dataset.activeRenderQuality=activeQuality;
      // Fallback xr-standard grips when SteamVR omits native squeeze events.
      // Native grip events always take precedence. Neither path changes source.
      const { buildState, buildLevel } = build.current;
      if (interaction.current.mode !== "wall-move" || itemBrowser.open || stageMenuOpen || budgetOpen) activeGrip=null;
      if (renderer.xr.isPresenting) {
        for (let index=0;index<inputSources.length;index++) {
          const b=questBPressed(inputSources[index]);
          const deselect=questBEdge(previousB[index],b);
          previousB[index]=b;
          if(deselect){deselectScene();interaction.current.onDone();reportTool("Selection cleared · edits retained.");continue;}
          const pressed=standardSqueezePressed(inputSources[index]);
          if (moveSettings.current.moveMode === "move" &&
              !nativeGripSeen[index] && pressed !== null && inputSources[index]?.handedness!=="left") {
            if (pressed && !fallbackGripDown[index]) beginGrip(index);
            if (!pressed && fallbackGripDown[index]) endGrip(index);
            fallbackGripDown[index] = pressed;
          }
          if (squeezeTracker.poll(String(index),pressed))handleGripAction(index);
        }
      }
      const moveState = moveSettings.current.wallMoveState;
      if (moveState !== indexedMoveState) {
        indexedMoveState = moveState;
        movesById.clear();
        planMoves=moveState?safeWallMoves(moveState,manifest):[];
        for (const move of planMoves) {
          if (!movesById.has(move.objectId)) movesById.set(move.objectId, move);
        }
      }
      let dragX=0,dragZ=0;
      if (activeGrip && moveSettings.current.moveMode === "move") {
        const p=controllers[activeGrip.index].getWorldPosition(gripPosition);
        dragX=p.x-activeGrip.from.x;dragZ=p.z-activeGrip.from.z;
      }
      const projectionX=resize.current.projection?.scaleX ?? 1;
      const projectionZ=resize.current.projection?.scaleZ ?? 1;
      // Imported object transforms change only on a move revision, projection,
      // or live grip delta. Avoid traversing all source objects on idle XR frames.
      const movementKey=[moveState,projectionX,projectionZ,activeGrip?.objectId,dragX,dragZ];
      if(!movementKey.every((v,i)=>v===appliedMovementKey[i])){
      appliedMovementKey=movementKey;
      for (const obj of pickables) {
        const id=obj.userData.objectId as string|undefined;
        const move=id === undefined ? undefined : movesById.get(id);
        const held=activeGrip?.objectId===id;
        const dx=(move?.dx??0)+(held?dragX:0);
        const dz=(move?.dz??0)+(held?dragZ:0);
        if (Number.isFinite(dx)&&Number.isFinite(dz)) {
          const x=dx*projectionX,z=dz*projectionZ;
          if(obj.position.x!==x||obj.position.y!==0||obj.position.z!==z)obj.position.set(x,0,z);
        }
      }
      }
      if (startPointer && !samePointerContext(startPointer.context)) cancelPointer();
      syncItems();refreshServiceRoutes();
      if(overviewOpen&&(planExtraBatch!==addedWallsRef.current||planExtraSingle!==addedWallRef.current)){
        planExtraBatch=addedWallsRef.current;planExtraSingle=addedWallRef.current;
        planExtra=[...planExtraBatch,...(planExtraSingle?[planExtraSingle]:[])];
      }
      planOverview.update(build.current.buildState,interaction.current.level,
        interaction.current.visibleIds,renderer.xr.isPresenting?renderer.xr.getCamera():camera,
        renderer.xr.isPresenting&&overviewOpen,resize.current.projection,planMoves,planExtra,construction.current.shell);
      gizmo.show(resize.current.enabled ? resize.current.box : null);
      if (startPointer?.resize && hoveringCanvas && !renderer.xr.isPresenting) {
        raycaster.setFromCamera(mouse, camera);
        resizeDrag(startPointer.resize);
      }
      const currentStage = construction.current.stage;
      syncInputSelection();
      refreshDimensions();refreshImportedFinishes();refreshSurfaceDaylight(activeMood);roomFinishLayer.visible=construction.current.stage==="finished"&&!appliedProjection;for(const batch of roomFinishLayer.children)for(const mesh of batch.children)if(mesh instanceof THREE.Mesh&&mesh.material instanceof THREE.MeshStandardMaterial&&mesh.material.lightMap)mesh.material.lightMapIntensity=visualSettings.current.mood==="daylight"?.8:visualSettings.current.mood==="dusk"?.18:0;for(const m of stackedShells.children)m.visible=displaySurface(construction.current.stage,m.userData.surfaceKind);
      if(now-lastPreviewLighting>=150){(renderer.xr.isPresenting?renderer.xr.getCamera():camera).getWorldPosition(lightEye);renderer.domElement.dataset.photoFurniture=String(itemView.photoFurnitureCount());renderer.domElement.dataset.mountedLights=String(itemView.mountedLightCount());renderer.domElement.dataset.roofParts=String(shellGroup.children.filter(o=>o.userData.surfaceKind==="roof"&&o.visible).length);renderer.domElement.dataset.savedFixtureDraws=String(itemView.savedFixtureDraws());
      itemView.updatePreviewLights(visualSettings.current.previewLights,lightEye);itemView.updateMicroDetail(lightEye,activeQuality);lastPreviewLighting=now;}
      const framing = currentStage === "framing" || currentStage === "rough-in" || currentStage==="insulation";
      const liningStage=isLiningStage(currentStage)?currentStage:null;
      // Preview only; keep original source surfaces, review openings and all quantity links intact.
      // Build at most one missing source overlay each frame, bounded in total, and reuse on finish switches.
      const sourceLiningAllowed=!!liningStage&&!appliedProjection&&layerVisible(construction.current.layers,"lining",true);
      const sourceLiningInputs=[liningStage,sourceLiningAllowed,construction.current.liningBoard,construction.current.layers,interaction.current.visibleIds,draftMap.current,topEditing(),directSelection.current.kind];
      const canShowSourceLining=(obj:THREE.Object3D)=>sourceLiningAllowed&&sourceVisible(obj)&&displaySurface(currentStage,obj.userData.surfaceKind)&&!draftMap.current.get(obj.userData.objectId)?.heightM;
      if(!sourceLiningInputs.every((v,i)=>v===sourceLiningKey[i])){
        sourceLiningKey=sourceLiningInputs;
        sourceLiningPending=[];sourceLiningCursor=0;
        for(const [obj,group] of sourceLiningCache)if(group){
          group.visible=canShowSourceLining(obj);
          if(group.visible&&liningStage)for(const child of group.children)if(child instanceof THREE.Mesh)setLiningAppearance(child,liningStage,construction.current.liningBoard);
        }
        if(sourceLiningAllowed)sourceLiningPending=pickables.filter(obj=>obj instanceof THREE.Mesh&&!sourceLiningCache.has(obj)&&canShowSourceLining(obj)&&(obj.userData.sourceWitnessedFace||obj.userData.surfaceKind==="ceiling")).slice(0,120);
      }
      if(liningStage&&sourceLiningAllowed&&sourceLiningCursor<sourceLiningPending.length&&sourceLiningCache.size<120&&sourceLiningVertices<1_000_000){
        const obj=sourceLiningPending[sourceLiningCursor++];
        const row=sourceById.get(obj.userData.objectId),surface=surfacesById.get(obj.userData.surfaceId);
        const group=surface?sourceCeilingLiningPreview(surface):row?sourceWallLiningPreview(row):null;
        if(group){
          let count=0;for(const child of group.children)if(child instanceof THREE.Mesh)count+=child.geometry.getAttribute("position").count;
          if(sourceLiningVertices+count<=1_000_000){
            sourceLiningVertices+=count;obj.add(group);group.visible=canShowSourceLining(obj);
            for(const child of group.children)if(child instanceof THREE.Mesh)setLiningAppearance(child,liningStage,construction.current.liningBoard);
            sourceLiningCache.set(obj,group);
          }else{for(const child of group.children)if(child instanceof THREE.Mesh){child.geometry.dispose();(Array.isArray(child.material)?child.material:[child.material]).forEach(m=>m.dispose());}sourceLiningCache.set(obj,null);}
        }else sourceLiningCache.set(obj,null);
      }
      junctionLayer.visible=layerVisible(construction.current.layers,"framing",currentStage==="framing"||currentStage==="insulation");
      for(const child of junctionLayer.children)child.visible=junctionLayer.visible;
      const visibilityKey=[currentStage,build.current.buildState.walls,construction.current.layers,interaction.current.visibleIds,
        resize.current.projection,draftMap.current,topEditing(),directSelection.current.kind,gripMode,selectedDraftId,lastAddedWall,construction.current.liningBoard,inspectedWall];
      if(!visibilityKey.every((v,i)=>v===surfaceVisibilityKey[i])){
      surfaceVisibilityKey=visibilityKey;
      // The merged walls hide their originals and put them back on release: release them before this pass, or the last view's walls cover the new one.
      staticArchBatch.clear();
      const importedDraft=build.current.buildState.walls.some(w=>w.scopeKey===sceneScope&&/^design-/.test(w.proposalId));
      for (const obj of pickables) {
        const kind = obj.userData.surfaceKind;
        const row=sourceById.get(obj.userData.objectId);
        const displayed = sourceVisible(obj)&&!(currentStage==="finished"&&importedDraft&&row?.geometry?.kind==="wallLine");
        const visible = displaySurface(currentStage, kind);
        if (obj instanceof THREE.Mesh && obj.material instanceof THREE.MeshStandardMaterial) {
          obj.visible = displayed;
          obj.material.visible = visible;
          obj.material.wireframe = !kind && framing;
          for(const child of obj.children)if(child.userData.openingReview)child.visible=visible&&!resize.current.projection&&layerVisible(construction.current.layers,"openings",currentStage!=="slab")&&!draftMap.current.get(obj.userData.objectId)?.heightM;
          for(const child of obj.children)if(child.userData.wallFinishReview)child.visible=visible&&currentStage==="finished"&&!resize.current.projection&&!draftMap.current.get(obj.userData.objectId)?.heightM;
          if (kind === "roof") obj.castShadow = visible;
        } else obj.visible = displayed && visible;
      }
      for (const shape of wallAdditionLayer.children) {
        shape.visible = true;
        if (shape instanceof THREE.Mesh && (shape.material instanceof THREE.MeshStandardMaterial||Array.isArray(shape.material))) {
          const ceilingVisible=displaySurface(currentStage,"ceiling");
          for(const material of Array.isArray(shape.material)?shape.material:[shape.material])material.visible=ceilingVisible;
          for(const child of shape.children)if(child instanceof THREE.Mesh){
            if(child.userData.illustrativeLining){child.visible=!!liningStage&&ceilingVisible&&layerVisible(construction.current.layers,"lining",true);if(liningStage)setLiningAppearance(child,liningStage,construction.current.liningBoard);}
            else if(child.userData.constructionAccessory==="ceiling-frame")child.visible=!topEditing()&&layerVisible(construction.current.layers,"ceiling-frame",currentStage==="framing");
            else if(child.userData.ceilingFeatureLed)child.visible=ceilingVisible&&currentStage==="finished"&&layerVisible(construction.current.layers,"finishes",true);
          }
        } else {
          const inspect=inspectedWall!==null&&shape.userData.proposalId===inspectedWall&&!shape.userData.masonryAssembly&&currentStage!=="slab";
          for (const child of shape.children) {
            if (child.userData.illustrativeFraming) child.visible = layerVisible(construction.current.layers,"framing",inspect||currentStage==="framing"||currentStage==="insulation");
            else if(child.userData.constructionAccessory==="bracing"||child.userData.constructionAccessory==="tie-down")child.visible=layerVisible(construction.current.layers,child.userData.constructionAccessory,inspect||currentStage==="framing");
            else if(child.userData.illustrativeInsulation)child.visible=layerVisible(construction.current.layers,"insulation",currentStage==="insulation");
            else if(child.userData.nominalCornice)child.visible=!topEditing()&&!inspect&&currentStage!=="slab"&&layerVisible(construction.current.layers,"wall",!framing)&&layerVisible(construction.current.layers,"ceiling",currentStage==="finished")&&layerVisible(construction.current.layers,"finishes",currentStage==="finished");
            else if(child.userData.illustrativeTrim)child.visible=!inspect&&currentStage!=="slab"&&layerVisible(construction.current.layers,"wall",!framing)&&layerVisible(construction.current.layers,"finishes",currentStage==="finished");
            else if(child instanceof THREE.Mesh&&child.userData.illustrativeLining){
              child.visible=!!liningStage&&!inspect&&layerVisible(construction.current.layers,"wall",true)&&layerVisible(construction.current.layers,"lining",true);
              if(liningStage)setLiningAppearance(child,liningStage,construction.current.liningBoard);
            }
            else if(child instanceof THREE.Mesh&&child.material instanceof THREE.MeshStandardMaterial){
              const showBody=layerVisible(construction.current.layers,"wall",currentStage!=="slab"&&(!framing||shape.userData.masonryAssembly===true)&&!inspect);
              child.material.visible=child.userData.exteriorTexture?showBody&&layerVisible(construction.current.layers,"envelope",!framing):
                (child.userData.catalogueDoorLeaf||child.userData.nominalOpeningFrame||child.userData.catalogueWindow)?layerVisible(construction.current.layers,"openings",currentStage!=="slab"&&!framing):showBody;
            } else if(child instanceof THREE.Line&&!child.userData.selectionEdge)child.visible=layerVisible(construction.current.layers,"wall",currentStage!=="slab")&&(currentStage!=="finished"||!child.userData.draftGuide);
          }
        }
      }
      }
      const origin = activeStart(buildState, buildLevel);
      const item = itemControls.current.active;
      const prompt = slabPlacement?"Aim at the ground · trigger to place slab":resize.current.enabled ? resize.current.hint || "Drag a green corner or gold edge handle." :
        item ? itemGuide(item) : buildGuide(buildState, buildLevel);
      let activeDimensionRay=false;
      if (renderer.xr.isPresenting) {
        // Probe at 10 Hz only, while inspecting, never during an active edit.
        const rightPointer=inputSources.findIndex(s=>s?.handedness==="right"&&s.targetRayMode==="tracked-pointer");
        const hoverAllowed=false; // Menus are explicitly triggered, never opened by aim dwell.
        if(topEditing()&&automaticContext)closeTools();
        if(modelDragActive()&&toolsOpen)closeTools();
        if(hoverAllowed&&!toolsOpen&&now-lastContextProbe>=100){
          lastContextProbe=now;aimController(controllers[rightPointer]);
          const overPanel=automaticContext&&displayedMenuLayout&&buildOverlay.menuHit(raycaster,displayedMenuLayout);
          if(!overPanel&&!menuStickFocus){
            const context=itemView.contextAt(raycaster,topEditing()?60:4),key=contextTargetKey(context);
            if(hoverDwell.observe(key,now)&&context&&!localContextTarget(context)&&key!==contextTargetKey(finishContext)){
              openSelectedContext(context);
            }
          }
        }else if(!hoverAllowed&&!toolsOpen)hoverDwell.reset();
        // Cache the menu model and avoid large canvas uploads on every XR frame.
        if(toolsOpen&&finishContext&&finishContext.entry&&!refreshFinishContext(finishContext,itemControls.current.items)){closeTools();reportTool("Selected fitting is no longer available. Aim at a current object.");}
        if(toolsOpen){
          const inputs=[workspace,recentItems,buildState,buildLevel,itemControls.current.items,itemControls.current.active,itemControls.current.canUndo,itemControls.current.turn,construction.current.shellSettings,currentStage,construction.current.layers,interaction.current.toolFeedback,prompt,finishContext,finishGroup,finishPage,cabinetPage,itemBrowser,selectedDraftId,stageMenuOpen,numberPad,budgetOpen,budgetPage,liveBudget.current.summary,visualSettings.current.quality,visualSettings.current.outdoor,
            interaction.current.mode,interaction.current.canUndo,interaction.current.canRedo,
            visualSettings.current.independentSlabs,construction.current.slabMm,construction.current.shell,gestures.current.settings,
            starterReset.current.canResetStarter,confirmStarterReset,visualSettings.current.fence,visualSettings.current.mood,visualSettings.current.previewLights,teleportSettings.current.teleportMode,teleportSettings.current.teleportAvailable,resize.current.enabled,resize.current.projection];
          // Immediate refresh for known changes; bounded fallback covers other live controls.
          if(!cachedMenu||inputs.some((v,i)=>v!==menuModelInputs[i])||now-lastMenuLayoutTime>=100){cachedMenu=menuLayout(prompt);menuModelInputs=inputs;lastMenuLayoutTime=now;}
        }
        const layout=toolsOpen?cachedMenu:null;
        if(layout){
          const hitLayout=displayedMenuLayout??layout;
          if(menuPose===null||!displayedMenuLayout)buildOverlay.sizeMenu(hitLayout);
          const pose=hitLayout.radial?"radial":"panel";
          // Keep one world-space anchor through submenu transitions. Never
          // attach the tool surface to a moving controller during selection.
          if(menuPose===null){if(finishContext?.worldPoint)buildOverlay.positionContextMenu(renderer.xr.getCamera(),new THREE.Vector3(...finishContext.worldPoint));else buildOverlay.positionMenu(renderer.xr.getCamera(),true,true);}
          // Stay world-locked until explicitly reopened or recentered.
          if(menuPose!==pose){menuPose=pose;lastMenuHover=-2;}
        }
        const isPointer = (source: PcVrInputSource | null | undefined) => source?.targetRayMode === "tracked-pointer";
        const favoured = !toolsOpen&&isPointer(inputSources[lastController]) ? lastController :
          inputSources.findIndex(source => isPointer(source) && source?.handedness === "right");
        const active = favoured >= 0 ? favoured : inputSources.findIndex(isPointer);
        if (active >= 0) aimController(controllers[active]);
        activeDimensionRay=active>=0&&!buildState.tool&&!item&&!toolsOpen;
        if(toolsOpen&&displayedMenuLayout&&!displayedMenuLayout.radial){
          const stick=standardThumbstick(inputSources.find(s=>s?.handedness==="right"));
          if(Math.hypot(...stick)<.25)menuStickArmed=true;
          else if(menuStickArmed&&Math.hypot(...stick)>.6){menuFocus=adjacentMenuButton(displayedMenuLayout,menuFocus,stick[0],stick[1]);menuRayAtStick=buildOverlay.menuHit(raycaster,displayedMenuLayout)?.index??-1;menuStickFocus=true;menuStickArmed=false;}
        }
        const hover=toolsOpen&&active>=0&&displayedMenuLayout?menuTarget(displayedMenuLayout):null;
        if(displayedMenuLayout&&(hover?.index??-1)!==lastMenuHover){
          buildOverlay.drawMenu(displayedMenuLayout,hover?.index??-1);
          lastMenuHover=hover?.index??-1;
        }
        const hostTool=buildState.tool==="door"||buildState.tool==="window"||buildState.tool==="frame"||buildState.tool==="move"||buildState.tool==="stretch"||buildState.tool==="opening-move";
        const canLock=active>=0&&!hover&&(!buildState.tool||hostTool)&&!item&&!toolsOpen&&!resize.current.enabled&&!teleportSettings.current.teleportMode;
        const {magnetic,magnetDistance}=gestures.current.settings;
        if(canLock&&magnetic){
          const held=xrPress[active]?.wallKey;
          const target=held?visibleWallTargets().find(t=>t.key===held):null;
          wallLock=held?(target?wallAimWithin(raycaster.ray,target,magnetReleaseRadius(magnetDistance)):null):hostTool?chooseWallAim(raycaster.ray,visibleWallTargets().filter(t=>t.kind==="draft"),wallLock?.target.key??null,magnetic,magnetDistance):targetWallAim();
        }else wallLock=null;
        hoveredSourceId=wallLock?.target.kind==="source"?wallLock.target.id:null;
        hoveredDraftId=wallLock?.target.kind==="draft"?wallLock.target.id:null;
        const heldResize = xrResize.findIndex(drag => drag !== null);
        if (heldResize >= 0 && xrPress[heldResize] && samePointerContext(xrPress[heldResize]!.context)) {
          aimController(controllers[heldResize]);
          resizeDrag(xrResize[heldResize]!,heldResize);
        }
        const held = xrGestures.findIndex(gesture => gesture !== null);
        if (held >= 0) aimController(controllers[held]);
        const ready = active >= 0 && !toolsOpen && !hover && !itemBrowser.open && !stageMenuOpen && !budgetOpen && !layersOpen && !wallProfilesOpen &&
          !helpOpen && !resize.current.enabled;
        const itemPick = ready && item ? itemView.candidate(raycaster, item, itemControls.current.turn) : null;
        const drag = held >= 0 && xrPress[held] && samePointerContext(xrPress[held]!.context) ? xrGestures[held] : null;
        const dragPreview=drag ? trackDrag(drag, held) : null;
        const buildTarget = dragPreview?.aim ?? (ready&&!item?aim():null);
        const draftAction=dragPreview?.action;
        buildOverlay.showWallGhost(draftAction?.kind==="adjust" ? draftAction.wall :
          draftAction?.kind==="drag" && drag?.mode==="wall"
          ? {start:draftAction.from,end:draftAction.to,heightM:buildSizes.wallHeightM,assembly:buildSizes.wallAssembly} : null);
        const heldFixture=fixtureGrabs.findIndex(Boolean);
        if(heldFixture>=0&&xrPress[heldFixture]&&samePointerContext(xrPress[heldFixture]!.context)){
          aimController(controllers[heldFixture]);const grabbed=fixtureGrabs[heldFixture]!,to=fixtureDestination(grabbed,heldFixture);
          itemView.aim({...grabbed.entry,point:[to[0],grabbed.entry.point[1],to[1]]});
        }else itemView.aim(finishContext?.hit??itemPick?.hit ?? null);
        buildOverlay.showAim(buildTarget, item || itemBrowser.open ? null : origin);
        if (layout && !flagCategory && !flagClassify && !simpleHome && !finishContext && !itemBrowser.open && !stageMenuOpen && !budgetOpen && !layersOpen && !wallProfilesOpen && !helpOpen && !selectedDraftWall())
          layout.note = itemPick?.hit ? "Pull the trigger to place." :
          itemPick?.reason ?? buildTarget?.hint ?? prompt;
        if(layout&&(!displayedMenuLayout||now-lastMenuDraw>=100)){
          const signature=JSON.stringify(layout);
          lastMenuDraw=now;
          if(signature!==lastMenuSignature||!displayedMenuLayout||(hover?.index??-1)!==lastMenuHover){
            buildOverlay.sizeMenu(layout);
            // The new button geometry may differ from the previous displayed
            // layout. Re-hit it after resizing rather than carrying an old index.
            if(displayedMenuLayout&&menuStickFocus&&!displayedMenuAction(displayedMenuLayout,layout,menuFocus)){
              menuStickFocus=false;menuFocus=-1;
            }
            if(active>=0)aimController(controllers[active]);
            const nextHover=active>=0?menuTarget(layout):null;
            if(buildOverlay.drawMenu(layout,nextHover?.index??-1)){
              buildOverlay.showMenu();lastMenuSignature=signature;displayedMenuLayout=layout;
              lastMenuDraw=now;lastMenuHover=nextHover?.index??-1;
            }else{displayedMenuLayout=null;buildOverlay.hideMenu();}
          }
        }
      } else {
        hoveredDraftId=null;hoveredSourceId=null;wallLock=null;
        const drag = startPointer?.gesture;
        const canAim = !!(buildState.tool || item || drag?.direct) && hoveringCanvas && (!startPointer || !!drag);
        // P08: Throttle idle desktop hover raycasts to 30 Hz while keeping active drags at full frame rate
        if (canAim && hoverThrottle.shouldProbe(now, false, !!drag)) {
          raycaster.setFromCamera(mouse, camera);
          const itemPick = item ? itemView.candidate(raycaster, item, itemControls.current.turn) : null;
          const dragPreview=!item&&drag?trackDrag(drag):null;
          const buildTarget=!item ? dragPreview?.aim??aim() : null;
          const draftAction=dragPreview?.action;
          buildOverlay.showWallGhost(draftAction?.kind==="adjust" ? draftAction.wall :
            draftAction?.kind==="drag" && drag?.mode==="wall"
            ? {start:draftAction.from,end:draftAction.to,heightM:buildSizes.wallHeightM,assembly:buildSizes.wallAssembly} : null);
          itemView.aim(finishContext?.hit??itemPick?.hit ?? null);
          buildOverlay.showAim(buildTarget, item ? null : origin);
          setBuildHint(item ? (itemPick?.hit ? "Click to place " + item.label + "." :
            itemPick?.reason ?? itemGuide(item)) : buildTarget?.hint ?? "");
        } else if (!canAim) {
          buildOverlay.showWallGhost(null);
          itemView.aim(finishContext?.hit ?? null);
          buildOverlay.showAim(null, item ? null : origin);
          setBuildHint("");
        }
      }
      itemView.highlightGroup(multiSelect?fixtureIds():[],multiSelect?[...roofGroup.keys(),...doorIds().map(d=>openingHostId(d.proposalId,d.openingId))]:[]);
      // Local draft-only selection/hover highlight. No source mesh or priced
      // quantity is modified; original colours are restored when deselected.
      for (const group of wallAdditionLayer.children) {
        if(group instanceof THREE.Mesh&&group.userData.surfaceKind==="ceiling"){for(const m of Array.isArray(group.material)?group.material:[group.material])if(m instanceof THREE.MeshStandardMaterial)updateCeilingPaintLight(m,activeMood,group.userData.proposalId===selectedDraftId);continue;}
        if (!group.userData.reviewOnlyWallProposal) continue;
        const id = group.userData.proposalId as string;
        const selected = id === selectedDraftId || (multiSelect&&selectedGroup.has(id))||finishContext?.hit.hostId==="draft-wall:"+id;
        const hovered = id === hoveredDraftId;
        const highlightState=selected ? 2 : hovered ? 1 : 0;
        if(group.userData.lastDraftHighlight===highlightState)continue;
        group.userData.lastDraftHighlight=highlightState;
        for (const part of group.children) {
          if (!(part instanceof THREE.Mesh || part instanceof THREE.Line)) continue;
          const material = part.material;
          if (!(material instanceof THREE.MeshBasicMaterial || material instanceof THREE.MeshStandardMaterial ||
                material instanceof THREE.LineBasicMaterial)) continue;
          if (part.userData.originalDraftColor === undefined)
            part.userData.originalDraftColor=material.color.getHex();
          const base = part.userData.originalDraftColor as number;
          if(part.userData.nominalCornice||part.userData.illustrativeTrim)continue;
          if(part.userData.selectionEdge){part.visible=selected||hovered;material.color.setHex(0x85dce8);continue;}
          if (material instanceof THREE.MeshStandardMaterial) {
            material.emissive.setHex(selected ? 0x208b9e : 0);
            material.emissiveIntensity=selected ? .055 : 0;
          } else material.color.setHex(selected ? 0x40eed8 : hovered ? 0xf2dc80 : base);
        }
      }
      const objectVisible=interaction.current.mode==="inspect"&&!multiSelect&&!toolsOpen&&!resize.current.enabled&&!resize.current.projection;
      const heldObject=objectGrabs.findIndex(g=>g!==null);
      const activeObjectDrag=objectVisible?(renderer.xr.isPresenting?(heldObject>=0&&xrPress[heldObject]&&samePointerContext(xrPress[heldObject]!.context)?objectGrabs[heldObject]:null):startPointer?.object??null):null;
      let previewObject=objectVisible?currentObject():null,previewValid=true;
      if(activeObjectDrag){
        if(renderer.xr.isPresenting)aimController(controllers[heldObject]);else{camera.updateMatrixWorld(true);raycaster.setFromCamera(mouse,camera);}
        const delta=objectMovement(activeObjectDrag,renderer.xr.isPresenting?heldObject:undefined);
        if(delta){const candidate=objectCandidate(activeObjectDrag,delta);previewObject=candidate.target;previewValid=candidate.valid;showObjectDimension(candidate.label,activeObjectDrag.tag.point.clone().add(delta),candidate.valid);}
        else clearObjectDimension();
      }else clearObjectDimension();
      const slabPoint=slabPlacement?slabAim():null;
      if(slabPlacement&&slabPoint&&buildLevel)objectOutline.update({kind:"slab",slab:{id:"placement-preview",kind:slabPlacement,levelId:buildLevel,x:slabPoint.x-1.5,z:slabPoint.z-1.5,widthM:3,depthM:3,topM:.01,thicknessMm:100}},true,true);
      else objectOutline.update(previewObject,previewValid,!!activeObjectDrag);
      objectHandles.update(slabPlacement?null:previewObject,topEditing(),objectGripMode);
      editHandles.update(objectSelection?null:selectedHandleShape(),topEditing(),gripMode);
      // One reusable on-model dimension sprite; no per-frame texture allocation.
      let target:THREE.Object3D|undefined;
      if(dimensions&&renderer.xr.isPresenting&&!toolsOpen){
        const id=hoveredDraftId??selectedDraftId;
        target=wallAdditionLayer.children.find(o=>o.visible&&o.userData.proposalId===id&&id);
        if(!target&&activeDimensionRay&&currentStage!=="slab"&&!elevatedReturn){
          target=raycaster.intersectObjects(wallAdditionLayer.children.filter(o=>o.visible&&o.userData.ceilingDimensions&&displaySurface(currentStage,"ceiling")),false)[0]?.object;
        }
      }
      const dimText=target?(target.userData.wallDimensions??target.userData.ceilingDimensions):"";
      const dimKey=dimText?String(dimText)+"|"+target!.uuid:"";
      if(dimKey!==draftDimensionKey){
        if(draftDimension){scene.remove(draftDimension);draftDimension.material.map?.dispose();draftDimension.material.dispose();draftDimension=null;}
        draftDimensionKey=dimKey;
        if(target&&dimText){
          draftDimension=labelSprite(dimText);
          const box=new THREE.Box3().setFromObject(target);
          draftDimension.position.copy(box.getCenter(new THREE.Vector3()));
          draftDimension.position.y=box.max.y+.18;
          draftDimension.scale.set(.8,.16,1);
          scene.add(draftDimension);
        }
      }
      // Aiming at source-backed floor is visible only in immersive VR.
      // Never display this marker over an invented presentation floor.
      teleportMarker.visible=false;
      if(renderer.xr.isPresenting && interaction.current.mode === "teleport" &&
          !itemBrowser.open && !stageMenuOpen && !budgetOpen && !layersOpen && !wallProfilesOpen && teleportSettings.current.teleportMode) {
        for(let index=0;index<controllers.length;index++) {
          const source=inputSources[index];
          if(!source || source.targetRayMode!=="tracked-pointer")continue;
          const target=candidateTeleport(index);
          if(target.accepted && target.destination){
            const [x,y,z]=target.destination;
            teleportMarker.position.set(x,y+.02,z);
            teleportMarker.visible=true;
            break;
          }
        }
      }
      const outdoor=visualSettings.current.outdoor&&!topEditing();
      // Show the packaged photographic environment only in outdoor daylight presentation; plan views remain neutral.
      if(activeQuality!=="performance"&&activeMood==="daylight"&&buildState.walls.length)ensureArchitecturalHDR();
      const photographicSky=outdoor&&activeMood==="daylight"&&outdoorHdr!==null;
      ground.position.y=-lowestFloorDrop(build.current.buildState.ceilings);presentationFloor.position.y=ground.position.y-.01;
      environment.update(outdoor,activeMood==="night",lightEye.x,lightEye.z,photographicSky,gardenBounds,activeQuality!=="performance",VISUAL_PRESETS[activeMood].sunPosition);
      const budget=realismBudget(activeQuality,renderer.xr.isPresenting,lockVr);
      const daylightActive=budget.detail&&!topEditing()&&!appliedProjection&&currentStage==="finished"&&layerVisible(construction.current.layers,"openings",true);
      const daylightKey=[buildState.walls,buildLevel,activeMood,activeQuality,daylightActive];
      const daylightChanged=!daylightKey.every((v,i)=>v===windowLightKey[i]);
      if(daylightChanged||daylightActive&&now-lastWindowLightAt>=250&&previousLightEye.distanceToSquared(lightEye)>.0025){
        windowLightKey=daylightKey;lastWindowLightAt=now;previousLightEye.copy(lightEye);
        windowDaylight.update(buildState.walls,sceneScope,buildLevel,activeMood,activeQuality,lightEye,daylightActive);
      }
      siteFence.update(visualSettings.current.siteBounds,visualSettings.current.fence,outdoor);
      slabsView.update(visualSettings.current.independentSlabs,interaction.current.level);
      if(gardenBounds&&shadowHouseBounds!==gardenBounds){shadowHouseBounds=gardenBounds;lightCenter.set((gardenBounds.minX+gardenBounds.maxX)/2,1.2,(gardenBounds.minZ+gardenBounds.maxZ)/2);const extent=architecturalShadowExtent(gardenBounds.maxX-gardenBounds.minX,gardenBounds.maxZ-gardenBounds.minZ);const sc=sunlight.shadow.camera;sc.left=sc.bottom=-extent;sc.right=sc.top=extent;sc.near=.5;sc.far=80;sc.updateProjectionMatrix();sunlight.target.position.copy(lightCenter);scene.add(sunlight.target);sunlight.position.set(...VISUAL_PRESETS[activeMood].sunPosition).add(lightCenter);shadowKey=[];}
      const nextMaterialKey=[activeQuality,lastAddedWall,currentShell,roomFinishInputs,itemControls.current.items,currentStage,construction.current.layers,renderer.xr.isPresenting];
      if(!nextMaterialKey.every((v,i)=>v===materialBudgetKey[i])){
        materialBudgetKey=nextMaterialKey;
        for(const layer of [wallAdditionLayer,shellGroup,roomFinishLayer,stackedShells])applyMaterialDetailBudget(layer,budget.detail);
        itemView.setDetailEnabled(budget.detail);
      }
      syncPlanPresentation();
      grid.visible = activeInspection.showGrid&&!outdoor;
      const useShadows=activeInspection.showShadows&&budget.shadows;
      sunlight.castShadow=useShadows;renderer.shadowMap.enabled=useShadows;
      presentationFloor.visible=useShadows&&!outdoor;
      itemView.setContactShadows(useShadows);
      const nextShadowKey=[itemView.lodTriangleSavings(),itemView.motionRevision(),itemView.photoFurnitureCount(),activeMood,activeQuality,useShadows,renderer.xr.isPresenting,openDoors,lastAddedWall,currentShell,buildState.walls,buildState.ceilings,visualSettings.current.independentSlabs,itemControls.current.items,currentStage,construction.current.layers,interaction.current.visibleIds,resize.current.projection,draftMap.current,moveSettings.current.wallMoveState];
      if(useShadows&&now-lastShadowRefresh>=budget.shadowRefreshMs&&(!nextShadowKey.every((v,i)=>v===shadowKey[i])||renderer.xr.isPresenting!==lastPresenting)){
        shadowKey=nextShadowKey;lastShadowRefresh=now;renderer.shadowMap.needsUpdate=true;
      }
      if (lastMood !== activeMood) {
        const preset = VISUAL_PRESETS[activeMood];
        fallbackSky.setHex(preset.background);
        ambient.color.setHex(preset.ambientSky);
        ambient.groundColor.setHex(preset.ambientGround);
        ambient.intensity = preset.ambientIntensity;
        // G15: Warm golden-hour dusk bounce & calibrated daylight sky-ground fill balance
        architecturalBounce.color.setHex(activeMood==="dusk"?0xffcba0:preset.ambientSky);
        architecturalBounce.intensity=activeMood==="night"?.04:activeMood==="dusk"?.24:activeMood==="studio"?.32:.38;
        architecturalBounce.position.set(-8,6,-10).add(lightCenter);
        groundBounce.color.setHex(activeMood==="dusk"?0xffb97a:0xffe9d0);
        groundBounce.intensity=activeMood==="night"?.03:activeMood==="dusk"?.16:activeMood==="studio"?.14:.22;
        groundBounce.position.set(5,-4,7).add(lightCenter);
        sunlight.color.setHex(preset.sunColor);
        sunlight.intensity = preset.sunIntensity;
        sunlight.position.set(...preset.sunPosition).add(lightCenter);
        renderer.toneMappingExposure = preset.exposure;
        for (const item of pickables) {
          if (item instanceof THREE.Mesh && item.material instanceof THREE.MeshStandardMaterial) {
            // Preserve authored PBR roughness across changes in illumination.
          }
        }
        for(const mesh of shellGroup.children)if(mesh instanceof THREE.Mesh&&mesh.userData.surfaceKind==="ceiling"&&mesh.material instanceof THREE.MeshStandardMaterial&&mesh.material.userData.whiteCeilingPaint)updateCeilingPaintLight(mesh.material,activeMood,false);
        for(const group of wallAdditionLayer.children)for(const child of group.children)if(child instanceof THREE.Mesh&&child.userData.nominalCornice&&child.material instanceof THREE.MeshStandardMaterial)updateCeilingPaintLight(child.material,activeMood,false);
        roomFinishLayer.traverse(o=>{if(o instanceof THREE.Mesh&&o.material instanceof THREE.MeshStandardMaterial&&o.material.lightMap===roomDaylight&&roomDaylight)o.material.lightMapIntensity=activeMood==="daylight"?.8:activeMood==="dusk"?.16:0;});
        lastMood = activeMood;
      }
      if (lastDetail !== activeDetail) {
        for (const item of pickables) {
          if (!(item instanceof THREE.Mesh) ||
              !(item.material instanceof THREE.MeshStandardMaterial)) continue;
          const nextMap = activeDetail === "subtle" && item.userData.sourceWitnessedFace
            ? roughTile : null;
          if (item.material.roughnessMap !== nextMap) {
            item.material.roughnessMap = nextMap;
            item.material.needsUpdate = true;
          }
        }
        lastDetail = activeDetail;
      }
      scene.background=photographicSky?outdoorHdr:fallbackSky;
      if(outdoor&&activeMood!=="studio"&&activeQuality!=="performance"){
        const fogHex=activeMood==="night"?0x111a2c:activeMood==="dusk"?0x504958:0xd4e3ee;
        const fogDensity=activeMood==="night"?0.0068:activeMood==="dusk"?0.0052:0.0036;
        if(!(scene.fog instanceof THREE.FogExp2)){scene.fog=new THREE.FogExp2(fogHex,fogDensity);}
        else if(scene.fog.color.getHex()!==fogHex||Math.abs(scene.fog.density-fogDensity)>1e-5){scene.fog.color.setHex(fogHex);scene.fog.density=fogDensity;}
      }else if(scene.fog!==null){scene.fog=null;}
      const desiredEnvironment=budget.detail&&activeMood==="daylight"&&outdoorHdr?outdoorHdr:environmentMap;
      if(scene.environment!==desiredEnvironment)scene.environment=desiredEnvironment;
      scene.environmentIntensity=indirectEnvironmentIntensity(activeMood,activeQuality,outdoorHdr!==null&&desiredEnvironment===outdoorHdr);
      if (lastQuality !== activeQuality||lastPresenting!==renderer.xr.isPresenting) {
        const size = highResolutionShadowSize(activeQuality,renderer.xr.isPresenting,softwareDesktop,renderer.capabilities.maxTextureSize);
        sunlight.shadow.mapSize.set(size, size);
        if (sunlight.shadow.map && sunlight.shadow.map.width!==size) {
          sunlight.shadow.map.dispose();
          sunlight.shadow.map = null;
          renderer.shadowMap.needsUpdate=true;
        }
        if(!renderer.xr.isPresenting){
          desktopQuality=activeQuality;
          onResize();
        }
        lastQuality = activeQuality;
        lastPresenting=renderer.xr.isPresenting;
      }
      const fitKey=[gardenBounds,currentShell,buildState.walls,buildState.ceilings,itemControls.current.items,activeMood,activeQuality,presenting,outdoor,appliedProjection,currentStage,construction.current.layers,interaction.current.visibleIds,visualSettings.current.independentSlabs,useShadows];
      if(!useShadows)fittedShadowKey=[];
      if(useShadows&&!equalRenderInputs(fitKey,fittedShadowKey)){
        fittedShadowKey=fitKey;
        const fitEligible=currentShell&&gardenBounds&&!appliedProjection;
        if(fitEligible&&gardenBounds){
          // P05: Reuse scratch Box3 during shadow frustum fit instead of per-mesh Box3 allocations
          const b=new THREE.Box3(new THREE.Vector3(gardenBounds.minX,-.2,gardenBounds.minZ),new THREE.Vector3(gardenBounds.maxX,0,gardenBounds.maxZ));
          scene.traverseVisible(o=>{if(o instanceof THREE.Mesh&&o.castShadow){SCRATCH_BOX3.setFromObject(o);b.union(SCRATCH_BOX3);}});
          b.expandByScalar(outdoor?5:2);
          // Maintain exact mood direction despite the previous fit moving the light.
          sunlight.target.position.copy(lightCenter);
          sunlight.position.set(...VISUAL_PRESETS[activeMood].sunPosition).add(lightCenter);
          if(fitArchitecturalShadow(sunlight,b,sunlight.shadow.mapSize.x)){renderer.shadowMap.needsUpdate=true;renderer.domElement.dataset.fittedShadow="true";}
        }else{
          const extent=gardenBounds?architecturalShadowExtent(gardenBounds.maxX-gardenBounds.minX,gardenBounds.maxZ-gardenBounds.minZ):12;
          const sc=sunlight.shadow.camera;sc.left=sc.bottom=-extent;sc.right=sc.top=extent;sc.near=.5;sc.far=80;sc.updateProjectionMatrix();
          sunlight.target.position.copy(lightCenter);sunlight.position.set(...VISUAL_PRESETS[activeMood].sunPosition).add(lightCenter);
          renderer.domElement.dataset.fittedShadow="false";renderer.shadowMap.needsUpdate=true;
        }
      }
      applyRequestedCamera();
      // Render-only proposals; underlying source geometry and manifest are untouched.
      // Ghost heights may only modify an EXISTING display wall-face mesh.
      const appearanceKey=[draftMap.current,moveState,activeGrip?.objectId,picked.current,
        hoveredSourceId,activeInspection.showGhosts,appliedProjection];
      if(!appearanceKey.every((v,i)=>v===sourceAppearanceKey[i])){
      sourceAppearanceKey=appearanceKey;
      for (const item of pickables) {
        if (!(item instanceof THREE.Mesh) || !(item.material instanceof THREE.MeshStandardMaterial)) continue;
        const id = item.userData.objectId as string;
        const row = sourceById.get(id);
        if (!row) continue;
        const draft = draftMap.current.get(id);
        const swatch = studyColor(row, draft?.swatch ? { objectId: id, swatch: draft.swatch } : null);
        const originalHeight = item.userData.originalHeight as number | undefined;
        const ghostHeight = draft?.heightM;
        const moved=movesById.has(id) ||
          activeGrip?.objectId===id;
        const ghost=(activeInspection.showGhosts && ghostHeight !== null &&
          ghostHeight !== undefined && originalHeight !== undefined) || moved;
        const colour = swatch ?? (ghost ? 0xb899de : item.userData.originalReviewColor as number);
        if (item.material.color.getHex() !== colour) item.material.color.setHex(colour);
        const originalOpacity = item.userData.originalOpacity as number;
        item.material.opacity = ghost ? 0.30 : originalOpacity;
        item.material.transparent = ghost || originalOpacity < 1;
        item.material.depthWrite = !ghost && originalOpacity >= 0.9;
        // Highlight selection without repainting the verified/source-study colour.
        const selected = picked.current === id;
        const hovered=hoveredSourceId===id;
        item.material.emissive.setHex(selected ? 0x16ad83 : hovered ? 0xe5a324 : 0);
        item.material.emissiveIntensity = selected||hovered ? .65 : 0;
        if (originalHeight !== undefined) {
          const height=activeInspection.showGhosts && ghostHeight !== null &&
            ghostHeight !== undefined ? ghostHeight : originalHeight;
          const position = item.geometry.getAttribute("position");
          if (position instanceof THREE.BufferAttribute && position.getY(2) !== Math.fround(height)) {
            // Triangle vertices 2, 4 and 5 are the upper face vertices.
            position.setY(2, height); position.setY(4, height); position.setY(5, height);
            position.needsUpdate = true;
            item.geometry.computeVertexNormals();
            item.geometry.computeBoundingBox();
            item.geometry.computeBoundingSphere();
          }
        }
      }
      }
      const labelVisible = picked.current && pickables.some(object => sourceVisible(object) && object.userData.objectId === picked.current &&
        displaySurface(currentStage, object.userData.surfaceKind));
      const labelKey = labelVisible && activeInspection.showLabels && !renderer.xr.isPresenting && !appliedProjection
        ? `${picked.current}|${activeInspection.showDimensions}` : null;
      if (labelKey !== lastLabelId) {
        if (selectedLabel) {
          scene.remove(selectedLabel);
          selectedLabel.material.map?.dispose();
          selectedLabel.material.dispose();
          selectedLabel = null;
        }
        lastLabelId = labelKey;
        if (picked.current && labelKey) {
          const id = picked.current;
          const sourceObject = pickables.find(x => x.userData.objectId === id);
          const row = sourceById.get(id);
          if (sourceObject && row) {
            const dims = activeInspection.showDimensions
              ? sourceWallDimensions(row) : null;
            selectedLabel = labelSprite(dims ? dims.label : id);
            const bounds = new THREE.Box3().setFromObject(sourceObject);
            selectedLabel.position.copy(bounds.getCenter(new THREE.Vector3()));
            selectedLabel.position.y += 1.2;
            scene.add(selectedLabel);
          }
        }
      }
      itemView.refreshPhotoInstances();
      // Build room reflections only in finished, unprojected local review.
      // Do not create new HDR/PMREM maps while the headset is presenting.
      if(!presenting||activeMood!=="daylight"||!budget.detail||currentStage!=="finished"||appliedProjection) itemView.refreshRoomReflections(buildState.ceilings,buildState.walls,sceneScope,build.current.buildLevel,currentStage==="finished"&&activeMood==="daylight"&&budget.detail&&!appliedProjection);
      const reflections=itemView.reflectionCounts();
      renderer.domElement.dataset.roomReflectionMaps=String(reflections.rooms);
      renderer.domElement.dataset.roomReflectiveMaterials=String(reflections.materials);
      renderer.domElement.dataset.photoInstanceSavings=String(itemView.photoInstanceSavings());renderer.domElement.dataset.lodTriangleSavings=String(itemView.lodTriangleSavings());
      finishedCornices.refresh(wallAdditionLayer.children,[surfaceVisibilityKey,lastAddedWall],currentStage==="finished"&&!topEditing()&&!appliedProjection,activeMood);
      renderer.domElement.dataset.corniceDrawSavings=String(finishedCornices.saved());
      const staticOptKey=[surfaceVisibilityKey,lastAddedWall,currentShell,roomFinishInputs,currentStage,activeMood,activeQuality,wallDaylight,ceilingDaylight];
      const staticOptChanged=staticOptKey.length!==lastStaticOptKey.length||!staticOptKey.every((v,i)=>Object.is(v,lastStaticOptKey[i]));
      if(staticOptChanged){
        lastStaticOptKey=staticOptKey;
        pruneMicroShadowCasters([wallAdditionLayer,shellGroup,stackedShells,roomFinishLayer],0.16);
        freezeStaticMatrices([wallAdditionLayer,shellGroup,stackedShells,roomFinishLayer,junctionLayer]);
      }
      // Never rebuild GPU static batches on pointer/controller hover (prevents 300ms stalls in Quest 3 VR!).
      const batchSkipIds=new Set<string>();
      if(selectedDraftId)batchSkipIds.add(selectedDraftId);
      staticArchBatch.refresh(
        [wallAdditionLayer,shellGroup,stackedShells,roomFinishLayer],
        staticOptKey,
        !topEditing()&&!appliedProjection&&!modelDragActive(),
        batchSkipIds,
      );
      lastBatchSaved=staticArchBatch.saved();
      renderer.domElement.dataset.staticBatchDrawSavings=String(lastBatchSaved);
      refreshFlags();
      renderer.render(scene, camera);
      const frameWorkMs=performance.now()-renderStarted;
      if(!presenting&&!staticOptChanged)desktopGovernor.complete(now,frameWorkMs);
      // P15: Rolling live performance & pool telemetry exposed for Desktop & Quest 3 diagnostics
      const perfSnap=perfTelemetry.recordFrame(now,frameWorkMs,renderer.info);
      if(perfSnap){
        renderer.domElement.dataset.perfFps=String(perfSnap.fps);
        renderer.domElement.dataset.perfFrameMs=String(perfSnap.frameMs);
        renderer.domElement.dataset.perfDrawCalls=String(perfSnap.drawCalls);
        renderer.domElement.dataset.perfTriangles=String(perfSnap.triangles);
        renderer.domElement.dataset.perfGeometries=String(perfSnap.geometries);
        renderer.domElement.dataset.perfTextures=String(perfSnap.textures);
        renderer.domElement.dataset.perfPoolHits=String(perfSnap.poolHits);
      }
      // Frame callback cadence is diagnostic, not a compositor/GPU time measurement.
      // Report cadence without silently changing selected rendering quality.
      if(renderer.xr.isPresenting){
        if(!frameStart){frameStart=now;previousFrame=now;}
        else{
          worstFrame=Math.max(worstFrame,now-previousFrame);previousFrame=now;frameCount++;
          const elapsed=now-frameStart;
          if(elapsed>=2000&&frameCount>0){
            const fps=frameCount*1000/elapsed;
            const target=(renderer.xr.getSession() as (XRSession&{frameRate?:number})|null)?.frameRate??72;
            if(visualSettings.current.lockHighVr){
              xrBudget={cap:xrQualityLimit(requestedQuality),slow:0,fast:0};
              if(renderer.xr.getFoveation()!==undefined&&renderer.xr.getFoveation()!==0)renderer.xr.setFoveation(0);
            }else{
              const adaptation=xrQualityWindow(requestedQuality,xrBudget,fps,target,renderer.xr.getFoveation());
              xrBudget=adaptation;
              if(adaptation.nextFoveation!==undefined)renderer.xr.setFoveation(adaptation.nextFoveation);
            }

            report(true,{fps:Math.round(fps),frameMs:elapsed/frameCount,worstMs:worstFrame,
              drawCalls:renderer.info.render.calls,triangles:renderer.info.render.triangles,
              geometries:renderer.info.memory.geometries,textures:renderer.info.memory.textures,
              foveation:renderer.xr.getFoveation()??0});
            frameStart=now;frameCount=0;worstFrame=0;
          }
        }
      }else{frameStart=0;previousFrame=0;frameCount=0;worstFrame=0;}
      const request = visualSettings.current;
      if (request.captureSerial !== lastCaptureSerial) {
        lastCaptureSerial = request.captureSerial;
        if (renderer.xr.isPresenting) {
          request.onCapture("Exit headset mode before exporting a desktop review image.");
        } else {
          try {
            const size = safeCaptureSize(renderer.domElement.width, renderer.domElement.height);
            if (!size) throw Error("Invalid capture canvas dimensions.");
            const copy = document.createElement("canvas");
            copy.width = size[0]; copy.height = size[1];
            const context = copy.getContext("2d");
            if (!context) throw Error("Canvas image export is unsupported.");
            // Copy within the same rendered frame: WebGL draw buffer is not
            // required to be preserved after this callback.
            if(request.capture8k)render8kReview(renderer,scene,camera,copy);else context.drawImage(renderer.domElement, 0, 0, copy.width, copy.height);
            const stamp = reviewStamp(manifest, interaction.current.visibleIds.size);
            drawReviewStamp(context, copy.width, copy.height, stamp);
            copy.toBlob(blob => {
              if (disposed) return;
              if (!blob) {
                request.onCapture("Browser could not encode the review image."); return;
              }
              const url = URL.createObjectURL(blob);
              const link = document.createElement("a");
              link.href = url; link.download = request.capture8k?stamp.filename.replace(".png","-8k.png"):stamp.filename; link.click();
              URL.revokeObjectURL(url);
              request.onCapture(request.capture8k?"Exported 7680 x 4320 rendered review image. Not a measurement.":"Exported a visual review image. This is not a measurement.");
            }, "image/png");
          } catch {
            request.onCapture("Review image export failed in this browser.");
          }
        }
      }
    });

    return () => {
      disposed = true;
      vrClosed=true;vrButton.onclick=null;
      renderer.xr.removeEventListener("sessionstart",refreshVrButton);
      renderer.xr.removeEventListener("sessionend",onVrEnded);
      const closingSession=requestedSession??renderer.xr.getSession();
      if(closingSession)void closingSession.end().catch(()=>{});
      renderer.setAnimationLoop(null);
      for(const type of ["pointerdown","pointerup","keydown","input","change"])window.removeEventListener(type,yieldDesktopInput,true);
      window.removeEventListener("keydown", onWalkKeyDown);
      window.removeEventListener("keydown",onSlabKey,true);
      window.removeEventListener("keyup", onWalkKeyUp);
      window.removeEventListener("blur", onWalkBlur);
      resizeObserver.disconnect();
      renderer.domElement.removeEventListener("dragover", dragOver);
      renderer.domElement.removeEventListener("drop", dropItem);
      if (lastCoPresenceRoom && lastCoPresencePeerId) {
        void fetch(`/api/vr-studio/session/${encodeURIComponent(lastCoPresenceRoom)}/leave`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ peerId: lastCoPresencePeerId }),
        }).catch(() => {});
      }
      coPresenceLayer.dispose();
      staticArchBatch.dispose();
      renderer.domElement.removeEventListener("wheel", onCanvasWheel);
      renderer.domElement.removeEventListener("pointerdown", pointerDown, true);
      renderer.domElement.removeEventListener("pointerup", pointerUp);
      renderer.domElement.removeEventListener("pointermove", trackPointer);
      renderer.domElement.removeEventListener("pointermove", headMove);
      axisMarkers.dispose();
      renderer.domElement.removeEventListener("pointerleave", leaveCanvas);
      renderer.domElement.removeEventListener("pointercancel", cancelPointer);
      renderer.domElement.removeEventListener("lostpointercapture", cancelPointer);
      window.removeEventListener("blur", cancelPointer);
      renderer.xr.removeEventListener("sessionstart", onSessionStart);
      renderer.xr.removeEventListener("sessionend", onSessionEnd);
      controllers[0].removeEventListener("connected", connected0);
      controllers[1].removeEventListener("connected", connected1);
      controllers[0].removeEventListener("disconnected", disconnected0);
      controllers[1].removeEventListener("disconnected", disconnected1);
      controllers[0].removeEventListener("squeezestart", nativeStart0);
      controllers[1].removeEventListener("squeezestart", nativeStart1);
      controllers[0].removeEventListener("squeezeend", nativeEnd0);
      controllers[1].removeEventListener("squeezeend", nativeEnd1);
      controllers[0].removeEventListener("squeeze", squeeze0);
      controllers[1].removeEventListener("squeeze", squeeze1);
      squeezeTracker.clear();
      sessionReportCallback.current({presenting:false,controllers:[]});
      controllers[0].removeEventListener("select", select0);
      controllers[1].removeEventListener("select", select1);
      controllers[0].removeEventListener("selectstart", selectStart0);
      controllers[1].removeEventListener("selectstart", selectStart1);
      controllers[0].removeEventListener("selectend", selectEnd0);
      controllers[1].removeEventListener("selectend", selectEnd1);
      controls.dispose();
      if (selectedLabel) {
        scene.remove(selectedLabel);
        selectedLabel.material.map?.dispose();
        selectedLabel.material.dispose();
      }
      if(draftDimension){scene.remove(draftDimension);draftDimension.material.map?.dispose();draftDimension.material.dispose();}
      clearDimensions();scene.remove(dimensionGroup);
      windowDaylight.dispose();itemView.dispose();finishedCornices.dispose();compressedAssets.dispose();
      editHandles.dispose();scene.remove(editHandles.group);objectHandles.dispose();objectOutline.dispose();clearObjectDimension();gizmo.dispose();
      scene.traverse((o) => {
        if (o instanceof THREE.Mesh || o instanceof THREE.Line) {
          safeDisposeGeometry(o.geometry);
          const materials = Array.isArray(o.material) ? o.material : [o.material];
          materials.forEach(m => safeDisposeMaterial(m));
        }
      });
      disposedScene=true;outdoorHdr?.dispose();
      roughTile.dispose();wallTextures.dispose();clearSurfaceDaylight();roomContactLight?.texture.dispose();roomDaylight?.dispose();details.dispose();environment.dispose();siteFence.dispose();slabsView.dispose();environmentMap.dispose();
      buildOverlay.dispose();
      planOverview.dispose();
      presentationFloor.geometry.dispose();
      presentationFloor.material.dispose();
      sunlight.shadow.dispose();
      const session = renderer.xr.getSession();
      if (session) void session.end().catch(() => undefined);
      renderer.dispose();
      vrButton.remove();
      renderer.domElement.remove();
    };
  }, [manifest]);

  return <div className={"scene-canvas" + (mode === "draw" || mode === "place" || mode === "resize" ? " is-building" : "")} ref={host}
    aria-label="3D building scene">
    {renderError && <div className="scene-loading" role="alert">{renderError}</div>}
    <div style={{position:"absolute",right:8,top:8,zIndex:15,maxWidth:320,background:"#182934",color:"white",padding:8,borderRadius:8}}>
      <button type="button" onClick={()=>setFlagPanel(v=>!v)}>Flagged issues ({flags.filter(f=>!f.removed&&!f.resolved).length})</button>
      {flagPanel&&<div style={{maxHeight:"48vh",overflowY:"auto"}}><p>Choose the issue and component. Existing objects get a 3D highlight; missing components use plan points, lines or an outlined area. Switch to plan view to mark absent ceilings.</p>
      <label>Issue type <select value={desktopIssueType} onChange={e=>setDesktopIssueType(e.target.value as IssueType)}>{ISSUE_TYPES.map(t=><option key={t} value={t}>{ISSUE_LABELS[t]}</option>)}</select></label>{FLAG_KINDS.map(k=><button key={k} type="button" onClick={()=>{beginMarkRef.current(k,desktopIssueType);}}>{k}</button>)}
      {flagMode.current&&flagMode.current!=="existing"&&flagMode.current!=="remove"&&<div>{(["plan-area","plan-line","plan-point"] as const).map(shape=><button type="button" key={shape} onClick={()=>{const k=flagMode.current;if(k&&k!=="existing"&&k!=="remove")beginMarkRef.current(k,issueType.current,shape);}}>{shape==="plan-area"?"Outline area":shape==="plan-line"?"Draw line":"Mark point"}</button>)}</div>}<button type="button" disabled={markCount<3} onClick={()=>finishMarkRef.current()}>Finish area ({markCount})</button><button type="button" onClick={()=>endBatchRef.current()}>Stop marking</button><button type="button" onClick={()=>endBatchRef.current()}>Finish batch ({batchSaved})</button>
      <p role="status">{flagHint}</p><p role="status">{databaseStatus}</p>
      <button type="button" onClick={()=>refreshRepairRef.current()}>Refresh source repair results</button>
      <button type="button" disabled={replayStatus==="running"||replayStatus==="not_configured"||replayStatus==="checking"} onClick={()=>void startRepairReplay()}>Run original-source repair review</button><p>Replay: {replayStatus}</p>
      {repairError&&<p role="status">{repairError}</p>}
      <p>{repairRecords.length} source diagnostic records. Amber = before; blue = regenerated candidate; purple = guided room topology. Comparison is not a measured correction.</p>
      {repairHistory.length>0&&<details><summary>Previous model issue history</summary>{repairHistory.map(h=><p key={h.scope}>{h.count} retained issues ? {h.registered?"registered predecessor":"same original source; coordinates not registered"} <button type="button" onClick={()=>void showRepairHistory(h.scope)}>Read history</button></p>)}{historicalFlags.slice(0,200).map(f=><p key={f.id}>{f.kind}: {ISSUE_LABELS[f.issueType??"unclassified"]} {f.removed?"(archived)":""} {f.note}</p>)}{historicalFlags.length>200&&<p>{historicalFlags.length} records loaded; first 200 displayed.</p>}</details>}
      {repairSelection&&<button type="button" onClick={()=>setRepairSelection(null)}>Hide comparison guides</button>}

      {flags.filter(f=>!f.removed).slice(0,repairLimit).map(f=><details key={f.id}><summary>{f.resolved?"Owner marked resolved: ":""}{ISSUE_LABELS[f.issueType??"unclassified"]} ? {f.kind} - {f.center.map(n=>n.toFixed(2)).join(", ")} m</summary><label>Component <select value={f.kind} onChange={e=>saveFlags(flagState.current.map(x=>x.id===f.id?updateFlag(x,{kind:e.target.value as FlagKind}):x))}>{FLAG_KINDS.map(k=><option key={k}>{k}</option>)}</select></label><label>Issue type <select value={f.issueType??"unclassified"} onChange={e=>saveFlags(flagState.current.map(x=>x.id===f.id?updateFlag(x,{issueType:e.target.value as IssueType}):x))}>{ISSUE_TYPES.map(t=><option key={t} value={t}>{ISSUE_LABELS[t]}</option>)}</select></label><textarea aria-label="Issue note" maxLength={2000} value={f.note} onChange={e=>saveFlags(flagState.current.map(x=>x.id===f.id?updateFlag(x,{note:e.target.value}):x))}/><p><strong>Repair proposal:</strong> {ISSUE_REPAIR[f.issueType??"unclassified"]}</p>{repairRecords.filter(r=>r.issueId===f.id).map(r=><div key={r.diagnosticId}><strong>Source replay: {r.diagnostic.outcome}</strong><p>{r.diagnostic.reason}</p><p>Tracer: {r.diagnostic.traceOutcome??"not run"}</p>{r.diagnostic.evidence?.slice(0,8).map((e,i)=><p key={i}>{e}</p>)}<button type="button" onClick={()=>setRepairSelection(repairSelection===f.id?null:f.id)}>{repairSelection===f.id?"Hide":"Show"} before/after guides</button>{r.ownerAccepted?<p>Owner accepted this tested preview; measurement authority unchanged.</p>:r.diagnostic.outcome==="tested_preview"&&<button type="button" onClick={()=>void acceptRepair(r)}>Accept tested preview</button>}</div>)}<ol>{FLAG_REPAIRS[f.kind].map(t=><li key={t}>{t}</li>)}</ol><button type="button" onClick={()=>saveFlags(flagState.current.map(x=>x.id===f.id?updateFlag(x,{resolved:!x.resolved}):x))}>{f.resolved?"Reopen":"Mark resolved"}</button><button type="button" onClick={()=>saveFlags(flagState.current.map(x=>x.id===f.id?removeFlag(x):x))}>Remove issue</button></details>)}
      {flags.filter(f=>!f.removed).length>repairLimit&&<button type="button" onClick={()=>setRepairLimit(n=>n+50)}>Show 50 more issues</button>}
      <button type="button" disabled={!flags.length} onClick={()=>{const blob=new Blob([JSON.stringify({scope:flagScope,flags:flags.filter(f=>!f.removed)},null,2)],{type:"application/json"}),url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download="planreader-review-flags.json";a.click();URL.revokeObjectURL(url);}}>Export issue list</button></div>}
    </div>
  </div>;
}
