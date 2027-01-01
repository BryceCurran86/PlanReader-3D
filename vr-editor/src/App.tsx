import {FloorFinishPanel} from "./FloorFinishPanel";
import {createDesignStorey,designLevelIds,nextStoreySupport} from "./designStoreys";
import {nominalRoofTrusses} from "./nominalRoofTrusses";
import {fixtureServiceObstacles,serviceRouteStudy,serviceEndpointKinds,sizeServiceConnection} from "./serviceRouteStudy";
import type {ServiceConnection,ServiceKind,ServiceSpec} from "./serviceRouteStudy";
import {subdivideLocalJunctions} from "./wallJunctionSubdivision";
import {retainRoomFinishes,relocateFloorFixtures,editFixtureGroup,editCabinet,resizeLocalFixtureEdge,rehostSplitWallItems,rehostSplitOpeningItems,rehostOutlineItems} from "./itemPlacement";
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CommandPreview } from "./CommandPreview";
import { isSceneManifest } from "./types";
import { downgradeLocalManifest } from "./localManifestSafety";
import { nextStudy } from "./finishStudy";
import { ReviewWorkbench } from "./ReviewWorkbench";
import { ReviewNotesPanel } from "./ReviewNotesPanel";
import { PlanRevisionHistory } from "./PlanRevisionHistory";
import { WallAdditionPanel } from "./WallAdditionPanel";
import { BuildTools } from "./BuildTools";
import { VrDraftReviewPanel } from "./VrDraftReviewPanel";
import { AssemblyStudyPanel, useAssemblyStudy } from "./AssemblyStudyPanel";
import {pricedDesignGeometry} from "./vrAssemblyStudy";
import { saveVrReview, restoreVrReview } from "./vrDraftSave";
import {DesignReviewPanel} from "./DesignReviewPanel";
import {captureAlternative,restoreAlternative} from "./vrDesignReview";
import type {DesignAlternative} from "./vrDesignReview";
import { ConstructionView, ConstructionLayerPanel, StandardsPanel } from "./ConstructionView";
import { AU_WIND_CLASSES, type AuWindClass } from "./auFramingVisual";
import { REGIONS, inAustralia, locale, localLines, region, sayDrawing, sayPage, setRegion } from "./region";
import { evaluateAuBuildingCompliance } from "./auStandardsCompliance";
import {
  AU_HOUSE_TEMPLATES,
  AU_STYLE_PALETTES,
  computeLiveQuantityPill,
  computeRoomSchedule,
  computeSunPosition,
  instantiateHouseTemplate,
  measureLaserSegment,
  type HouseTemplateId,
} from "./vrEditorToolkit";
import { QUALITY_PRESETS, detectRecommendedQualityTier, type QualityTier } from "./vrPerfEngine";
import { buildDimensionedFloorPlanSvg } from "./floorPlanSvgExporter";
import { MissingPagesPanel } from "./MissingPagesPanel";
import {inWords,planShare} from "./planShare.ts";
import { LightsPanel } from "./LightsPanel";
import {ArchitecturalPlan} from "./ArchitecturalPlanPanel";
import {SLAB_KINDS,SLAB_FINISHES,SLAB_SHAPES,SLAB_SHAPE_LABELS,slabArea,slabVolume,slabCorners,slabFromCorners,editSlabCorner,addIndependentSlab} from "./independentSlabs";
import type {IndependentSlab,SlabKind,SlabFinish,SlabShape} from "./independentSlabs";
import { freshSlabHistory, recordSlabEdit, replaceSlab, stepSlabHistory } from "./slabHistory";
import {newSlabOverlaps} from "./slabEdgeSnap";
import { restoreStarterGeometry, sameStarterDesign, starterResetDestination } from "./starterReset";
import type { StarterDesign, StarterReset } from "./starterReset";
import type { SlabHistory } from "./slabHistory";
import {DEFAULT_FENCE,FENCE_STYLES,validSiteBounds,validFence,importSiteBoundary,siteArea,sitePerimeter,siteCorners,moveFenceVertex,fenceLayout} from "./siteFence";
import type {FenceSettings,SiteBounds,FenceStyle} from "./siteFence";
import {resolveSiteFence,DEFAULT_AUTO_FENCE,validFallbackOffset} from "./siteFenceFallback";
import type {AutoFenceSettings} from "./siteFenceFallback";
import type {LiningBoard} from "./constructionLiningVisual";
import type {LayerOverrides} from "./constructionLayers";
import {itemLayerVisible,itemLayer} from "./constructionLayers";
import { activeControl, historyShortcut, historyTarget } from "./editorControls";
import type { ControlMode, HistoryAction, HistoryTarget } from "./editorControls";
import { DEFAULT_GESTURE_SETTINGS, DRAG_GAINS } from "./editorGestureSettings";
import { MAGNET_DISTANCES } from "./wallMagnet";
import {FindOption,KeyCard,ToolboxBar} from "./Toolbox";
import type {ToolboxId} from "./desktopKeys";
import {TOOLBOXES} from "./desktopKeys";
import {roofSpace} from "./roofSpace";
import {ClashPanel,useClashes} from "./ClashPanel";
import {NudgeCard,wallEnds} from "./NudgeCard";
import type {NudgeDirection,NudgeTarget} from "./NudgeCard";
import type {PlanMarker} from "./axisMarkers";
import {squareResult} from "./buildPlacement";
import {carryWallItems} from "./squareItems";
import {furthest,squareDelta,wallSide,wallsToMove} from "./squareWallEdit";
import type {SquareMove} from "./buildPlacement";
import { footprintBounds, originalPlacement, projectWall, projectCeiling } from "./footprintResize";
import type { FootprintProjection } from "./footprintResize";
import { CataloguePricingPanel } from "./CataloguePricingPanel";
import { isRoughIn } from "./constructionStages";
import type { ConstructionStage } from "./constructionStages";
import { ItemCataloguePanel } from "./ItemCataloguePanel";
import { ITEM_CATALOGUE, getCatalogueItem, itemCanRotate } from "./itemCatalogue";
import { applyWallPaintBatch, restoreSurfaceFinishes, originalLocalFixture, restoreLocalFloorFixture, currentItemPlacements, emptyItemDraft, itemGuide, placeItem, replaceItemFinish, editLocalFloorFixture, redoItem, removeItem, undoItem } from "./itemPlacement";
import type { ItemDraft, ItemHit, PlacedItem } from "./itemPlacement";
import type { ItemAction } from "./catalogueMenu";
import {roomFloorCentre} from "./roomFloorRegions";
import { activeStart, millimetrePoint, viewRelativeNudge, buildGuide, EMPTY_BUILD, newPlacementId, STARTING_SIZES, updateBuild } from "./buildPlacement";
import type { BuildAction, BuildState, WallVisual } from "./buildPlacement";
import {CeilingPolygonPanel} from "./CeilingPolygonPanel";
import { LocalOutlinePanel } from "./LocalOutlinePanel";
import {PreciseCommandPanel} from "./PreciseCommandPanel";
import {localBuildingShell,DEFAULT_SHELL,skylightLayoutFits} from "./connectedDraftShell";
import { HouseList } from "./HouseList";
import { askedHouse, chooseHouse } from "./houseChooser";
import {starterManifest,starterBuild,starterBounds,STARTER_SHELL} from "./starterHouse";
import {starterFurnishings} from "./starterFurnishings";
import {
  AU_LOT_PRESETS,
  BLANK_BLOCK_SHELL,
  DEFAULT_AU_SETBACKS,
  blankBlockBuild,
  blankBlockManifest,
  checkLotSetbackCompliance,
  createLotSiteBounds,
  createRectangularRoomWalls,
} from "./scratchHouse";
import type {DraftPickKind} from "./buildScene";
import type {ShellSettings} from "./connectedDraftShell";
import {canChangeShell,recordShellEdit,shellHistoryDestination,stepShellHistory} from "./shellHistory";
import type {ShellHistory} from "./shellHistory";
import {DEFAULT_ROOF_OPTIONS,validRoofOptions,addGableDraft,removeGableDraft,transformGableDraft,gableArea,roofComponentMaterial,setRoofComponentMaterial,upsertRoofSection,removeRoofSection,sectionArea,connectSectionGable,disconnectSectionGable,sectionSeams} from "./roofPresentation";
import { PcVr2SetupPanel } from "./PcVr2SetupPanel";
import type { PcVrSessionReport } from "./PcVr2SetupPanel";
import { freshReviewNotes } from "./reviewNotes";
import type { ReviewNotesState } from "./reviewNotes";
import { applyDraft, draftHeightSuggestion, freshDrafts, redoDraft, safeDrafts, scopeKey, undoDraft } from "./reviewDraft";
import type { DraftHistory } from "./reviewDraft";
import { applyWallMove, freshWallMoves, redoWallMove, resetWallMoves, safeWallMoves, undoWallMove } from "./wallMoveStudy";
import type { MoveMode, WallMoveHistory } from "./wallMoveStudy";
import type { SceneManifest } from "./types";
import { VISUAL_PRESETS } from "./visualRealism";
import type { LightingMood, RenderQuality } from "./visualRealism";
import {
  buildClientJoinUrl,
  generatePeerId,
  parseSessionUrlParams,
  sanitizeRoomCode,
  type CoPresenceConfig,
  type CoPresencePeer,
  type CoPresenceRole,
} from "./vrCoPresence";
import { buildCommercialProposalHtml, buildTradeBoqCsv } from "./commercialProposal";
import {
  AU_BENCHTOP_SWATCHES,
  AU_CABINETRY_SWATCHES,
  AU_COLORBOND_SWATCHES,
  AU_DULUX_WALL_SWATCHES,
  AU_FLOOR_SWATCHES,
  buildSelectionsScheduleHtml,
  computeSelectionDeltaAud,
  type ClientSelectionRecord,
  type FinishSwatch,
} from "./auFinishSwatches";
import { buildServerQrImageUrl, WebRtcVoiceRoom } from "./vrVoiceChat";
import type { SurfaceDetail } from "./surfaceDetail";
import { DEFAULT_INSPECTION, filterEvidence, nextReview, sourceSheets, summarizeEvidence } from "./reviewInspection";
import { sourceDimensionCount } from "./sourceDimensions";
import type { CameraView, FocusTarget, InspectionSettings, ReviewFilter } from "./reviewInspection";

// Three.js/WebXR is optional. Keep the initial evidence inspector lightweight.
const SceneView = lazy(() => import("./Scene").then(m => ({ default: m.SceneView })));

type CatalogueSession = { scene: SceneManifest; itemId: string | null; turn: number; draft: ItemDraft };
const NO_ITEMS: readonly PlacedItem[] = [];

const EMPTY_SLAB_HISTORY = freshSlabHistory();

/** Cut each wall where another one meets it, so every length can be moved by itself. Skipped if any fitting would be lost. */
function splitAtJunctions(scene:SceneManifest,from:{build:BuildState;items:ItemDraft},level:string){
  const next=subdivideLocalJunctions(from.build,from.items,scopeKey(scene),level,STARTING_SIZES,()=>newPlacementId("wall"));
  if(!next.count)return from;
  const collect=(d:ItemDraft,b:BuildState)=>new Set(currentItemPlacements(d.items,scene,b.walls,false,b.ceilings).map(p=>p.id));
  const kept=collect(next.items,next.build);
  return [...collect(from.items,from.build)].every(id=>kept.has(id))?{build:{...next.build,history:from.build.history,future:from.build.future},items:next.items}:from;
}
const EMPTY_SERVICE_CONNECTIONS:ServiceConnection[]=[];
export function App() {
  const [serviceStore,setServiceStore]=useState<{scene:SceneManifest;connections:ServiceConnection[]}|null>(null);
  const [serviceKind,setServiceKind]=useState<ServiceKind>("electrical");
  const [serviceFrom,setServiceFrom]=useState("");
  const [serviceTo,setServiceTo]=useState("");
  const [manifest, setManifest] = useState<SceneManifest | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  // Source-scoped, bounded, local-only visual proposals. No persistence or pricing.
  const [draftState, setDraftState] = useState<DraftHistory | null>(null);
  const [addedWallSketch, setAddedWallSketch] = useState<WallVisual | null>(null);
  const [addedWallBatchSketches, setAddedWallBatchSketches] = useState<WallVisual[]>([]);
  const [placed, setPlaced] = useState<{ scene: SceneManifest; build: BuildState } | null>(null);
  const originalFinishDraft=useRef<ItemDraft|null>(null);
  const originalStarter=useRef<{scene:SceneManifest;design:StarterDesign}|null>(null);
  const [starterReset,setStarterReset]=useState<({scene:SceneManifest}&StarterReset)|null>(null);
  const resizeJournal=useRef(new WeakMap<BuildState["walls"],WeakMap<BuildState["walls"],{items:ItemDraft;otherItems:ItemDraft}>>());
  const ceilingFinishJournal=useRef(new WeakMap<BuildState["ceilings"],WeakMap<BuildState["ceilings"],{items:ItemDraft;otherItems:ItemDraft}>>());
  const [buildSizes, setBuildSizes] = useState(STARTING_SIZES);
  const [buildHint, setBuildHint] = useState("");
  const [vrRate,setVrRate]=useState("");
  const [vrDraftStatus,setVrDraftStatus]=useState("");
  const [recoveryScene,setRecoveryScene]=useState<SceneManifest|null>(null);
  const [alternativeStore,setAlternativeStore]=useState<{scene:SceneManifest;entries:DesignAlternative[]}|null>(null);
  const [allDimensions,setAllDimensions]=useState(false);
  const [shellStore,setShellStore]=useState<({scene:SceneManifest}&ShellHistory)|null>(null);
  const [toolMessage, setToolMessage] = useState("");
  const [lastEdit, setLastEdit] = useState<HistoryTarget>("source");
  const [demoScene, setDemoScene] = useState<SceneManifest | null>(null);
  const [starterScene,setStarterScene]=useState<SceneManifest|null>(null);
  const [draftPickKind,setDraftPickKind]=useState<DraftPickKind>("auto");
  const [draftSelection,setDraftSelection]=useState<string|null>(null);
  const [deselectSerial,setDeselectSerial]=useState(0);
  const [panel, setPanel] = useState<"plan" | "build" | "items" | "review" | "settings">("build");
  const [lotPresetId, setLotPresetId] = useState<string>(AU_LOT_PRESETS[1].id);
  const [selectedCeilingId, setSelectedCeilingId] = useState<string>("");
  const catalogueOpen = panel === "items";
  const [lastToolbox,setLastToolbox]=useState<ToolboxId>("walls");
  // Other parts of the app open a panel; the toolbox shown always agrees with it.
  const toolbox:ToolboxId=panel==="items"?"items":panel==="review"?"check":panel==="plan"?"file":panel==="settings"?(lastToolbox==="framing"?"framing":"view"):["items","check","file","framing","view"].includes(lastToolbox)?"walls":lastToolbox;
  const share=planShare((manifest as {readFromPlan?:unknown}|null)?.readFromPlan);
  const inBox=(...ids:ToolboxId[])=>({"data-group":ids.join(" "),hidden:!ids.includes(toolbox)});
  const [findOpen,setFindOpen]=useState(false);
  const [headView,setHeadView]=useState(true);
  const facing=useRef<[number,number]>([0,-1]);
  const [marker,setMarker]=useState<PlanMarker|null>(null);
  const [nudgeMm,setNudgeMm]=useState(100);
  const [slabDraw,setSlabDraw]=useState<SlabKind|null>(null);
  const [slabKind,setSlabKind]=useState<SlabKind>("driveway");
  const [pickedObject,setPickedObject]=useState<{kind:"slab"|"item";id:string}|{kind:"opening";wallId:string;id:string}|null>(null);
  const [stage, setStage] = useState<ConstructionStage>("finished");
  const [windClass, setWindClass] = useState<AuWindClass>("N2");
  const [auJurisdiction, setAuJurisdiction] = useState("QLD");
  const [auBuildingClass, setAuBuildingClass] = useState("housing");
  const [planPreview,setPlanPreview]=useState(false);
  const [gestureSettings,setGestureSettings]=useState(DEFAULT_GESTURE_SETTINGS);
  const [liningBoard,setLiningBoard]=useState<LiningBoard>("standard");
  const [layers,setLayers]=useState<LayerOverrides>({});
  const [catalogueSession, setCatalogueSession] = useState<CatalogueSession | null>(null);
  const [wallReview, setWallReview] = useState<{ scene: SceneManifest; proposalId: string; request: number } | null>(null);
  const wallReviewPanel = useRef<HTMLDetailsElement>(null);
  const planFile = useRef<HTMLInputElement>(null);
  const [wallMoveState, setWallMoveState] = useState<WallMoveHistory | null>(null);
  const [moveMode, setMoveMode] = useState<MoveMode>("inspect");
  const [moveError, setMoveError] = useState<string | null>(null);
  const [reviewNotes, setReviewNotes] = useState<ReviewNotesState | null>(null);
  const [level, setLevel] = useState("all");
  const [outdoor,setOutdoor]=useState(true);
  const [slabStore,setSlabStore]=useState<{ scene: SceneManifest; history: SlabHistory } | null>(null);
  const [siteStore,setSiteStore]=useState<{scene:SceneManifest;bounds:SiteBounds|null;fence:FenceSettings;autoFence?:AutoFenceSettings}|null>(null);
  const [lightingMood, setLightingMood] = useState<LightingMood>("daylight");
  const [previewLights,setPreviewLights]=useState(true);
  const [renderQuality, setRenderQuality] = useState<RenderQuality>("high");
  // Default OFF so standalone Quest 3 runs smoothly at 72Hz with peripheral foveation & adaptive headroom; enable for PC VR Link.
  const [lockHighVr, setLockHighVr] = useState(false);
  const [desktopNavMode, setDesktopNavMode] = useState<"navigate" | "edit">("navigate");
  const initialSessionParams = useMemo(() => parseSessionUrlParams(window.location.search), []);
  const [coPresencePeerId] = useState(() => generatePeerId());
  const [coPresenceRoomInput, setCoPresenceRoomInput] = useState(
    () => initialSessionParams.room || sanitizeRoomCode(new URLSearchParams(window.location.search).get("workspace") || "HOUSE1"),
  );
  const [coPresenceRoleInput, setCoPresenceRoleInput] = useState<CoPresenceRole>(
    () => (initialSessionParams.room ? initialSessionParams.role : "builder"),
  );
  const [coPresenceNameInput, setCoPresenceNameInput] = useState(
    () => initialSessionParams.name || (initialSessionParams.room && initialSessionParams.role === "client" ? "Client 1" : "Builder"),
  );
  const [coPresenceJoined, setCoPresenceJoined] = useState(() => !!initialSessionParams.room);
  const [coPresenceDrawerOpen, setCoPresenceDrawerOpen] = useState(false);
  const [coPresencePeers, setCoPresencePeers] = useState<CoPresencePeer[]>([]);
  const [questHttpsOrigin, setQuestHttpsOrigin] = useState<string>("");
  const [clientAccess, setClientAccess] = useState<string>("");
  const [coPresenceDraftRev, setCoPresenceDraftRev] = useState(1);
  const [roomsBulkOpen, setRoomsBulkOpen] = useState(false);
  const [selectedRoomIds, setSelectedRoomIds] = useState<string[]>([]);
  const [bulkPaintId, setBulkPaintId] = useState<string>(() => ITEM_CATALOGUE.find(i => i.group === "paint" && i.visual.kind === "surface")?.id ?? "");
  const [bulkFloorFinish, setBulkFloorFinish] = useState<"timber" | "tile" | "carpet" | "vinyl" | "concrete">("timber");
  const [bulkCeilingMm, setBulkCeilingMm] = useState<number>(2700);
  const [bulkSyncWalls, setBulkSyncWalls] = useState<boolean>(true);
  const [bulkJunction, setBulkJunction] = useState<"square-set" | "cove" | "shadowline">("square-set");
  const [proposalDrawerOpen, setProposalDrawerOpen] = useState(false);
  const [builderName, setBuilderName] = useState("PlanReader Builder");
  const [builderAbn, setBuilderAbn] = useState("");
  const [clientNameInput, setClientNameInput] = useState("");
  const [clientEmailInput, setClientEmailInput] = useState("");
  const [proposalNotes, setProposalNotes] = useState("");
  const [clientApproval, setClientApproval] = useState<{ id: string; at: string } | null>(null);
  const [jobhubPublishedId, setJobhubPublishedId] = useState<string | null>(null);
  const [helpOpen, setHelpOpen] = useState(false);
  const [savedRevisionAt, setSavedRevisionAt] = useState<string | null>(null);
  const [unsavedEdits, setUnsavedEdits] = useState(false);
  const [autosaveRecovery, setAutosaveRecovery] = useState<{ savedAt: string; walls: BuildState["walls"]; ceilings: BuildState["ceilings"] } | null>(null);
  const [revisionsOpen, setRevisionsOpen] = useState(false);
  const [fileMenuOpen, setFileMenuOpen] = useState(false);
  const [missingPagesOpen, setMissingPagesOpen] = useState(false);
  const [lightsOpen, setLightsOpen] = useState(false);
  const [auFinishesOpen, setAuFinishesOpen] = useState(false);
  const [auSelections, setAuSelections] = useState<ClientSelectionRecord>({
    roof: AU_COLORBOND_SWATCHES[0],
    wall: AU_DULUX_WALL_SWATCHES[0],
    floor: AU_FLOOR_SWATCHES[1],
    cabinetry: AU_CABINETRY_SWATCHES[0],
    benchtop: AU_BENCHTOP_SWATCHES[2],
  });
  const voiceRoomRef = useRef<WebRtcVoiceRoom | null>(null);
  const [voiceActive, setVoiceActive] = useState(false);
  const [voiceMuted, setVoiceMuted] = useState(false);
  const [voiceStatus, setVoiceStatus] = useState("");
  const [serverRevisions, setServerRevisions] = useState<Array<{ revision_id: string; saved_at: string; walls: number; ceilings: number; items: number }>>([]);
  const [serverSignoffs, setServerSignoffs] = useState<Array<{ approval_id: string; recorded_at: string; client_name: string; builder_name: string; grand_total_inc_gst: number; notes?: string }>>([]);
  const [surfaceDetail, setSurfaceDetail] = useState<SurfaceDetail>("subtle");
  const [clientMode, setClientMode] = useState<boolean>(() => new URLSearchParams(window.location.search).get("mode") === "client");
  const [liveQuoteSync, setLiveQuoteSync] = useState<string>("");
  const [liveQuoteData, setLiveQuoteData] = useState<{
    subtotal_ex_gst: number;
    gst_amount: number;
    grand_total_inc_gst: number;
    delta_inc_gst: number;
    tax_percent: number;
    lines: Array<{ trade?: string; rate_key?: string; quantity?: number; unit?: string; unit_rate?: number; line_total?: number }>;
  } | null>(null);
  const [, redraw] = useState(0);
  const [costDrawerOpen, setCostDrawerOpen] = useState(false);
  const [inspection, setInspection] = useState<InspectionSettings>({ ...DEFAULT_INSPECTION });
  const [sourceSheet, setSourceSheet] = useState("");
  const [cameraRequest, setCameraRequest] = useState<{mode: CameraView; focus: FocusTarget; serial: number; point?: [number, number, number]; look?: [number, number, number]}>({mode:"isometric",focus:"scene",serial:0});
  const [clipboardMessage, setClipboardMessage] = useState<string | null>(null);
  const [captureSerial,setCaptureSerial]=useState(0);
  const [capture8k,setCapture8k]=useState(false);
  const [captureStatus,setCaptureStatus]=useState<string|null>(null);
  const [pcVrSession, setPcVrSession] = useState<PcVrSessionReport>({presenting:false,controllers:[]});
  const [teleportMode,setTeleportMode] = useState(false);
  const [teleportMessage,setTeleportMessage] = useState<string|null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [houseList, setHouseList] = useState<{ houses: string[]; asked: string | null } | null>(null);
  const [authenticatedSource, setAuthenticatedSource] = useState(false);
  const pendingLoad = useRef<AbortController | null>(null);
  const latestManifest = useRef(manifest);
  latestManifest.current=manifest;
  const handleSelect = useCallback((id: string | null) => {
    setSelectedId(id);
    setClipboardMessage(null);
    if (!id) setInspection(current => current.isolateSelected ? { ...current, isolateSelected: false } : current);
  }, []);
  const inspect = (patch: Partial<InspectionSettings>) =>
    setInspection(current => ({ ...current, ...patch }));
  const requestCamera = (mode: CameraView, focus: FocusTarget = "scene", point?: [number, number, number], look?: [number, number, number]) =>
    setCameraRequest(current => ({ mode, focus, point, look, serial: current.serial + 1 }));
  async function copySelectedRef() {
    const row = manifest?.objects.find(o => o.objectId === selectedId);
    if (!row) return;
    const value = [
      manifest!.scope.projectId, manifest!.scope.documentId,
      manifest!.scope.revisionId, manifest!.scope.snapshotId,
      row.objectId, row.source.sheet ?? "unknown-sheet",
      row.source.page ?? "unknown-page",
      row.source.originalGeometryRef ?? "unresolved-source",
    ].join(" | ");
    try {
      await navigator.clipboard.writeText(value);
      setClipboardMessage("Copied source reference (not measurement authority).");
    } catch { setClipboardMessage("Clipboard permission denied."); }
  }
  const handleCycleStudy = useCallback((objectId: string) => {
    if (!manifest) return;
    setLastEdit("source");
    const row = manifest.objects.find(o => o.objectId === objectId) ?? null;
    setDraftState(current => {
      const state = current?.scopeKey === scopeKey(manifest) ? current : freshDrafts(manifest);
      const existing = safeDrafts(state, manifest).find(d => d.objectId === objectId);
      const next = nextStudy(row, existing?.swatch ? { objectId, swatch: existing.swatch } : null);
      return applyDraft(state, manifest, objectId, { swatch: next?.swatch ?? null });
    });
  }, [manifest]);

  const handleMoveDelta = useCallback((id: string, dx: number, dz: number) => {
    if (!manifest || moveMode !== "move") return;
    setLastEdit("wall-move");
    setWallMoveState(current => {
      const state = current?.scopeKey === scopeKey(manifest) ? current : freshWallMoves(manifest);
      const old = safeWallMoves(state, manifest).find(m => m.objectId === id);
      const proposed = applyWallMove(state, manifest, id,
        (old?.dx ?? 0) + dx, (old?.dz ?? 0) + dz);
      setMoveError(proposed.reason);
      return proposed.state;
    });
  }, [manifest, moveMode]);

  const startLoad = useCallback(() => {
    pendingLoad.current?.abort();
    const request = new AbortController();
    pendingLoad.current = request;
    setError(null);
    setBusy(true);
    return request;
  }, []);

  const finishLoad = useCallback((request: AbortController, result: SceneManifest | Error,
    origin: "workspace" | "local" | "demo" | "starter" | "scratch",
    scratchLot?: { widthM: number; depthM: number },
  ) => {
    if (pendingLoad.current !== request || request.signal.aborted) return;
    pendingLoad.current = null;
    setBusy(false);
    if (result instanceof Error) {
      setError(result.message);
      return;
    }
    setRegion((result as { region?: unknown }).region ?? localStorage.getItem("planreader-country"));
    latestManifest.current = result;
    setManifest(result);
    setSlabStore(null);
    const initialSite=result.siteBoundary!==undefined
      ? {scene:result,bounds:importSiteBoundary(result.siteBoundary,result.scope.sourceSha256),fence:DEFAULT_FENCE}
      : origin === "scratch"
        ? {scene:result,bounds:createLotSiteBounds(scratchLot?.widthM ?? 15, scratchLot?.depthM ?? 30),fence:DEFAULT_FENCE}
        : null;
    setSiteStore(initialSite);
    originalStarter.current=null;
    setStarterReset(null);
    setAuthenticatedSource(origin === "workspace");
    setDemoScene(origin === "demo" ? result : null);
    setStarterScene(origin==="starter"||origin==="scratch"?result:null);
    setDraftSelection(null);setDraftPickKind("auto");
    setDraftState(freshDrafts(result)); setReviewNotes(freshReviewNotes(result));
    setWallMoveState(freshWallMoves(result)); setMoveMode("inspect"); setMoveError(null);
    setTeleportMode(false); setTeleportMessage(null);
    originalFinishDraft.current=emptyItemDraft(scopeKey(result));
    if (origin === "scratch") {
      const build = blankBlockBuild();
      const items = emptyItemDraft(scopeKey(result));
      setPlaced({scene:result,build});
      setCatalogueSession({scene:result,itemId:null,turn:0,draft:items});
    } else if (origin === "starter") {
      const initial=starterBuild(result);
      const key=scopeKey(result);
      let normalized:{build:BuildState;items:ItemDraft}={build:initial,items:starterFurnishings(result)};
      for (const level of new Set(initial.walls.map(w=>w.levelId))) {
        normalized=subdivideLocalJunctions(normalized.build,normalized.items,key,level,STARTING_SIZES,()=>newPlacementId("wall"));
      }
      const build={...normalized.build,history:[],future:[]};
      const items={...normalized.items,history:[],future:[]};
      originalStarter.current={scene:result,design:{build,items,slabs:EMPTY_SLAB_HISTORY,shell:STARTER_SHELL,site:initialSite,services:EMPTY_SERVICE_CONNECTIONS}};
      originalFinishDraft.current=items;
      setPlaced({scene:result,build});
      setCatalogueSession({scene:result,itemId:null,turn:0,draft:items});
    } else {
      setPlaced(null);
      setCatalogueSession(null);
    }
    setShellStore(origin==="starter"||origin==="scratch"?{scene:result,settings:origin==="scratch"?BLANK_BLOCK_SHELL:STARTER_SHELL}:null);
    setAddedWallSketch(null); setAddedWallBatchSketches([]); setWallReview(null);
    setSelectedId(null); setClipboardMessage(null); setCaptureStatus(null);
    setInspection({ ...DEFAULT_INSPECTION }); setSourceSheet(""); setLevel("all");
    setStage("finished"); setPanel(origin==="scratch"||origin==="starter"?"build":"plan"); setLastEdit("source");
    setBuildHint(""); setToolMessage(origin==="scratch"?"Blank block ready · draw walls or use Quick Add Room in Build & Site.":"");setVrRate("");setVrDraftStatus("");
    setCameraRequest(current => ({ mode: origin==="scratch"?"plan":"isometric", focus: "scene", serial: current.serial + 1 }));
  }, []);

  useEffect(() => {
    const request = startLoad();
    const readHouses = async (): Promise<string[] | null> => {
      try {
        const response = await fetch("/api/workspaces", {
          credentials: "include", headers: { Accept: "application/json" },
          signal: AbortSignal.any([request.signal, AbortSignal.timeout(8000)]),
        });
        const data = response.ok ? await response.json() as { workspaces?: unknown } : null;
        return Array.isArray(data?.workspaces) ? data.workspaces.filter((h): h is string => typeof h === "string") : null;
      } catch { return null; }
    };
    const showHouses = (houses: string[] | null, asked: string | null) => {
      if (pendingLoad.current !== request || request.signal.aborted) return;
      pendingLoad.current = null;
      setBusy(false);
      setHouseList({ houses: houses ?? [], asked });
    };
    void (async () => {
      const search = window.location.search;
      const choice = chooseHouse(search, askedHouse(search).full ? null : await readHouses());
      if (request.signal.aborted) return;
      if (choice.kind === "starter") { finishLoad(request, starterManifest(), "starter"); return; }
      if (choice.kind === "redirect") { window.location.replace(window.location.pathname + choice.search); return; }
      if (choice.kind === "list") { showHouses(await readHouses(), choice.asked); return; }
      const { workspace } = choice;
      try {
        const response = await fetch(`/api/editor/workspaces/${encodeURIComponent(workspace)}/manifest`, {
          credentials: "include", headers: { Accept: "application/json" },
          cache: "no-store", signal: request.signal,
        });
        if (response.status === 404) { showHouses(await readHouses(), workspace); return; }
        if (!response.ok) {
          throw new Error(response.status === 401 || response.status === 403
            ? "Sign in to PlanReader to open this workspace, or open a local scene."
            : `Could not open the workspace (HTTP ${response.status}).`);
        }
        const data: unknown = await response.json();
        if (!isSceneManifest(data) || data.scope.workspaceId !== workspace)
          throw new Error("The workspace returned an invalid scene or different workspace ID.");
        finishLoad(request, data, "workspace");
        // If this workspace also publishes a schema-valid editable 3D design draft
        // (walls, doors, windows, ceilings, floor finishes & roof), hydrate it automatically.
        try {
          const draftResponse = await fetch(`/api/editor/workspaces/${encodeURIComponent(workspace)}/draft`, {
            credentials: "include", headers: { Accept: "application/json" },
            cache: "no-store",
          });
          if (draftResponse.ok) {
            const draftData: unknown = await draftResponse.json();
            if (latestManifest.current === data) {
              const leftOut: string[] = [];
              const restored = restoreVrReview(data, draftData, leftOut);
              let split = { build: restored.build, items: restored.itemDraft };
              for (const lv of new Set(restored.build.walls.map(w => w.levelId)))
                split = splitAtJunctions(data, split, lv);
              setPlaced({ scene: data, build: split.build });
              setServiceStore({ scene: data, connections: restored.services });
              setSiteStore(restored.site ? { scene: data, ...restored.site } : null);
              setSlabStore({ scene: data, history: freshSlabHistory(restored.slabs) });
              setShellStore(restored.shell ? { scene: data, settings: restored.shell } : null);
              setCatalogueSession({ scene: data, itemId: null, turn: 0, draft: split.items });
              setPanel("build");
              setLastEdit("draw");
              if (leftOut.length) setToolMessage(`Building loaded. ${leftOut.length} fitting${leftOut.length === 1 ? "" : "s"} could not be read and ${leftOut.length === 1 ? "was" : "were"} left out: ${leftOut.slice(0, 5).join(", ")}${leftOut.length > 5 ? "…" : ""}`);
            }
          }
        } catch (error) {
          // The read-only source view stays open, but say why the finished building is missing.
          if (latestManifest.current === data)
            setToolMessage(`The saved 3D building could not be opened, so only the basic source view is shown: ${error instanceof Error ? error.message : "unknown error"}.`);
        }
      } catch (error) {
        finishLoad(request, error instanceof Error ? error : new Error("Workspace failed to load."), "workspace");
      }
    })();
    return () => { pendingLoad.current?.abort(); };
  }, [startLoad, finishLoad]);

  async function importManifest(file: File | undefined) {
    if (!file) return;
    const request = startLoad();
    try {
      if (file.size > 25 * 1024 * 1024) throw new Error("Choose a scene JSON file under 25 MB.");
      const data: unknown = JSON.parse(await file.text());
      if (!isSceneManifest(data)) throw new Error("Choose a valid PlanReader scene JSON file.");
      finishLoad(request, downgradeLocalManifest(data), "local");
    } catch (error) {
      const message = error instanceof SyntaxError ? "This file is not valid JSON." :
        error instanceof Error ? error.message : "Could not open this scene file.";
      finishLoad(request, new Error(message), "local");
    }
  }

  async function openSyntheticDemo() {
    const request = startLoad();
    try {
      const response = await fetch(new URL("synthetic-review-scene.json", window.location.href), {
        cache: "no-store", signal: request.signal,
      });
      if (!response.ok) throw new Error("The example scene could not be opened.");
      const data: unknown = await response.json();
      if (!isSceneManifest(data)) throw new Error("The example scene could not be read.");
      finishLoad(request, { ...data, objects: data.objects.map(object => ({
        ...object, renderState: "review",
        unresolvedIssues: [...new Set([...object.unresolvedIssues, "synthetic_fixture_only"])],
      })) }, "demo");
    } catch (error) {
      finishLoad(request, error instanceof Error ? error : new Error("The example scene is unavailable."), "demo");
    }
  }

  const buildState = placed && placed.scene === manifest ? placed.build : EMPTY_BUILD;
  useEffect(() => {
    void fetch("/api/health")
      .then(r => (r.ok ? r.json() : null))
      .then((h: { quest_https_url?: string; client_access?: string } | null) => {
        if (h?.client_access) setClientAccess(h.client_access);
        if (h?.quest_https_url) setQuestHttpsOrigin(h.quest_https_url);
      })
      .catch(() => {});
  }, []);
  useEffect(() => {
    if (coPresenceJoined && coPresenceRoleInput === "builder") {
      setCoPresenceDraftRev(r => r + 1);
    }
  }, [coPresenceJoined, coPresenceRoleInput, buildState.walls, buildState.ceilings]);
  // Commercial auto-save to localStorage so builders never lose edits on accidental refresh
  useEffect(() => {
    if (!manifest) return;
    const key = `planreader-vr-autosave:${manifest.scope.workspaceId || scopeKey(manifest)}`;
    if (buildState.history.length > 0) {
      setUnsavedEdits(true);
      try {
        localStorage.setItem(key, JSON.stringify({
          savedAt: new Date().toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" }),
          walls: buildState.walls,
          ceilings: buildState.ceilings,
        }));
      } catch {
        // Ignore quota errors
      }
    }
  }, [manifest, buildState.history.length, buildState.walls, buildState.ceilings]);
  useEffect(() => {
    if (!manifest) { setAutosaveRecovery(null); return; }
    const key = `planreader-vr-autosave:${manifest.scope.workspaceId || scopeKey(manifest)}`;
    try {
      const raw = localStorage.getItem(key);
      if (!raw) { setAutosaveRecovery(null); return; }
      const parsed = JSON.parse(raw) as { savedAt?: string; walls?: BuildState["walls"]; ceilings?: BuildState["ceilings"] };
      if (Array.isArray(parsed.walls) && Array.isArray(parsed.ceilings) && parsed.walls.length > 0) {
        setAutosaveRecovery({ savedAt: parsed.savedAt || "recent", walls: parsed.walls, ceilings: parsed.ceilings });
      }
    } catch {
      setAutosaveRecovery(null);
    }
  }, [manifest]);
  // Pro keyboard shortcuts: Ctrl+S save, M toggle mouse mode, 1-5 camera presets, ? help
  useEffect(() => {
    const onShortcut = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      const typing = !!(t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable));
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void saveDraftToServer();
        return;
      }
      if ((e.ctrlKey || e.metaKey) && !typing && !e.altKey) {
        const way = ({ ArrowLeft: "left", ArrowRight: "right", ArrowUp: "forward", ArrowDown: "back", PageUp: "up", PageDown: "down" } as Record<string, NudgeDirection>)[e.key];
        if (way) { e.preventDefault(); nudgePicked(way); return; }
      }
      if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
      const key = e.key.toLowerCase(), box = TOOLBOXES.find(t => t.key === e.key);
      if (box) { openToolbox(box.id); return; }
      if (e.key === "?") { setHelpOpen(v => !v); return; }
      if (e.key === "/") { e.preventDefault(); setFindOpen(true); return; }
      if (e.shiftKey || !manifest) return;
      if (key === "m") setDesktopNavMode(m => (m === "navigate" ? "edit" : "navigate"));
      else if (key === "o") setHeadView(v => { setToolMessage(v ? "The mouse now swings round the house." : "You now turn on the spot, like a head."); return !v; });
      else if (key === "f") standInside();
      else if (key === "b") { setPlanPreview(false); requestCamera("isometric"); }
      else if (key === "t") { setPlanPreview(false); requestCamera("plan"); }
      else if (key === "p") { enterMode("inspect"); setPlanPreview(v => !v); }
      else if (key === "x") onStage(stage === "framing" ? "finished" : "framing");
      else if (key === "l") changeGesture({ wholeSide: !gestureSettings.wholeSide });
      else if (key === "j") changeGesture({ joined: gestureSettings.joined === false });
      else if (key === "g") groupSelectedSide();
      else if (key === "u") onBuildAction({ kind: "square-up" });
      else if (key === "n") { openToolbox("walls"); onBuildAction({ kind: "tool", tool: "wall" }); }
      else if (key === "h") flipPickedDoor("hinge");
      else if (key === "k") flipPickedDoor("side");
      else if (e.key === "Delete") deletePicked();
    };
    window.addEventListener("keydown", onShortcut);
    return () => window.removeEventListener("keydown", onShortcut);
  });
  const sourceLevels=useMemo(()=>[...new Set((manifest?.objects??[]).map(o=>o.levelId).filter((id):id is string=>!!id))].sort(),[manifest]);
  const levels=useMemo(()=>designLevelIds(sourceLevels,buildState),[sourceLevels,buildState.designStoreys]);
  const buildLevel=level==="all"?(levels[0]??null):levels.includes(level)?level:null;
  const storeySupport=nextStoreySupport(sourceLevels,buildState,buildLevel);
  // Undoing a newly added storey must not strand editing on a removed level.
  useEffect(()=>{
    if(manifest&&level!=="all"&&!levels.includes(level)){
      setLevel(levels.length===1?levels[0]:"all");
      setDraftSelection(null);
      setDeselectSerial(n=>n+1);
    }
  },[manifest,level,levels]);
  function addDesignLevel(copy:boolean){
    if(!manifest||!storeySupport||projection||resizeEnabled){setToolMessage("Choose an available supporting storey and finish any footprint preview.");return;}
    try{
      const id=newPlacementId("design-level");
      const next=createDesignStorey(buildState,scopeKey(manifest),sourceLevels,storeySupport,id,Math.max(2,Math.min(6,buildSizes.wallHeightM)),.3,copy);
      deselectAll();setPlaced({scene:manifest,build:next});setLevel(id);setStage("finished");requestCamera(cameraRequest.mode);setLastEdit("draw");
      setToolMessage("Design storey added · provisional 300 mm floor construction, engineering review required.");
    }catch(e){setToolMessage(e instanceof Error?e.message:"Cannot add storey");}
  }
  const catalogue = catalogueSession?.scene === manifest ? catalogueSession : null;
  const serviceConnections=serviceStore?.scene===manifest?serviceStore.connections:EMPTY_SERVICE_CONNECTIONS;
  const draftSlot=new URLSearchParams(window.location.search).get("draftSlot");
  const recoverySuffix=draftSlot&&/^[a-zA-Z0-9_-]{1,64}$/.test(draftSlot)?":slot:"+draftSlot:"";
  const recoveryKey=manifest?"planreader-vr-recovery:"+scopeKey(manifest)+recoverySuffix:null;
  const recoveryDraft=catalogue?.draft??null;
  const slabHistory = slabStore?.scene === manifest ? slabStore.history : EMPTY_SLAB_HISTORY;
  const independentSlabs = slabHistory.slabs;
  const savedSite=siteStore?.scene===manifest?siteStore:undefined;
  useEffect(()=>{
    if(!manifest||recoveryScene!==manifest||!recoveryKey)return;
    const timer=window.setTimeout(()=>{
      try{
        const saved=saveVrReview(manifest,buildState,recoveryDraft,savedSite,independentSlabs,shellStore?.scene===manifest?shellStore.settings:DEFAULT_SHELL,serviceConnections);
        if(new Blob([saved]).size>3*1024*1024)throw Error("Recovery limit exceeded");
        localStorage.setItem(recoveryKey,saved);
      }catch{setVrDraftStatus("Automatic local recovery could not save; export a draft manually.");}
    },750);
    return ()=>window.clearTimeout(timer);
  },[manifest,recoveryScene,recoveryKey,buildState,recoveryDraft,savedSite,independentSlabs,shellStore,serviceConnections]);
  function restoreRecovery(){
    if(!manifest||!recoveryKey)return;
    try{
      const saved=localStorage.getItem(recoveryKey);
      if(!saved)throw Error("No local recovery saved for this source snapshot.");
      if(new Blob([saved]).size>3*1024*1024)throw Error("Recovery file exceeds the safe limit.");
      const restored=restoreVrReview(manifest,JSON.parse(saved));
      setPlaced({scene:manifest,build:restored.build});
      setServiceStore({scene:manifest,connections:restored.services??[]});
      setSiteStore(restored.site?{scene:manifest,...restored.site}:null);
      setSlabStore({ scene: manifest, history: freshSlabHistory(restored.slabs) });
      setShellStore(restored.shell?{scene:manifest,settings:restored.shell}:null);
      setCatalogueSession({scene:manifest,itemId:null,turn:0,draft:restored.itemDraft});
      setLastEdit("draw");setRecoveryScene(manifest);
      setVrDraftStatus("Recovered local draft. Automatic local recovery enabled.");
    }catch(e){setVrDraftStatus(e instanceof Error?e.message:"Local recovery unavailable.");}
  }
  function toggleRecovery(){
    if(!manifest||!recoveryKey)return;
    if(recoveryScene===manifest){setRecoveryScene(null);return;}
    try{
      if(localStorage.getItem(recoveryKey)){
        setVrDraftStatus("A recovery already exists. Restore it or discard it before enabling a new one.");return;
      }
      setRecoveryScene(manifest);
    }catch{setVrDraftStatus("Browser local storage unavailable.");}
  }
  const [availableWorkspaces, setAvailableWorkspaces] = useState<string[]>([]);
  const [qualityTier, setQualityTier] = useState<QualityTier>(() =>
    detectRecommendedQualityTier(typeof navigator !== "undefined" ? navigator.userAgent : "", false),
  );
  const [sunHour, setSunHour] = useState<number>(11.5);
  const [selectedTemplateId, setSelectedTemplateId] = useState<HouseTemplateId>("au-3bed-family");
  const [customLotW, setCustomLotW] = useState<number>(15);
  const [customLotD, setCustomLotD] = useState<number>(30);
  const [laserA, setLaserA] = useState<[number, number, number]>([0, 0, 0]);
  const [laserB, setLaserB] = useState<[number, number, number]>([4, 2.59, 3]);
  const [tourRoomIdx, setTourRoomIdx] = useState<number>(0);
  const [showGroundGhost, setShowGroundGhost] = useState<boolean>(true);
  useEffect(() => {
    let active = true;
    fetch("/api/workspaces", { headers: { Accept: "application/json" } })
      .then(r => (r.ok ? r.json() : null))
      .then((d: { workspaces?: string[] } | null) => {
        if (active && Array.isArray(d?.workspaces)) setAvailableWorkspaces(d.workspaces);
      })
      .catch(() => {});
    return () => { active = false; };
  }, []);
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !e.shiftKey) {
        e.preventDefault();
        stepHistory("undo");
      } else if ((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === "y" || (e.shiftKey && e.key.toLowerCase() === "z"))) {
        e.preventDefault();
        stepHistory("redo");
      } else if (e.key === "Escape") {
        onBuildAction({ kind: "done" });
      } else if (e.shiftKey && e.key.toLowerCase() === "p" && manifest) {
        e.preventDefault();
        setClientMode(v => !v);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });
  function discardRecovery(){
    if(!recoveryKey)return;
    try{setRecoveryScene(null);localStorage.removeItem(recoveryKey);setVrDraftStatus("Local recovery discarded.");}
    catch{setVrDraftStatus("Could not discard local recovery.");}
  }
  const activeItem = getCatalogueItem(catalogue?.itemId ?? null);
  const isDemo = manifest !== null && manifest === demoScene;
  const isStarter=!!manifest&&manifest===starterScene;
  const baseFootprint = useMemo(() => {
    if (!manifest) return null;
    // An opened plan keeps its own outline: one drawn wall must not become the whole building.
    const built = buildState.walls.filter(w => w.levelId === (buildState.walls[0]?.levelId)).length >= 4;
    const planned = isStarter || built ? null : footprintBounds(manifest, isDemo);
    if (planned) return planned;
    if (buildState.walls.length > 0) {
      const sb = starterBounds(buildState.walls);
      if (sb) return sb;
      const pts = buildState.walls.flatMap(w => [w.start, w.end]);
      if (pts.length) {
        return {
          minX: Math.min(...pts.map(p => p[0])),
          maxX: Math.max(...pts.map(p => p[0])),
          minZ: Math.min(...pts.map(p => p[1])),
          maxZ: Math.max(...pts.map(p => p[1])),
        };
      }
    }
    return footprintBounds(manifest, isDemo);
  }, [manifest, isDemo, isStarter, buildState.walls]);
  const site=siteStore&&siteStore.scene===manifest?siteStore:null;
  const siteBounds=site?.bounds??null;
  const fence=site?.fence??DEFAULT_FENCE;
  async function importBoundaryFile(file:File){const source=manifest;if(!source)return;try{if(file.size>1024*1024)throw Error("Boundary file too large");const data:unknown=JSON.parse(await file.text());if(latestManifest.current!==source)return;const bounds=importSiteBoundary(data,source.scope.sourceSha256);setSiteStore({scene:source,bounds,fence,...(site?.autoFence?{autoFence:site.autoFence}:{})});setVrDraftStatus("Imported registered boundary for visual review only.");}catch(e){setVrDraftStatus(e instanceof Error?e.message:"Boundary import failed");}}
  const fallbackFence=site?.autoFence??DEFAULT_AUTO_FENCE;
  function editSite(bounds:SiteBounds|null,nextFence=fence,autoFence=site?.autoFence){if(manifest&&(!bounds||validSiteBounds(bounds))&&validFence(nextFence))setSiteStore({scene:manifest,bounds,fence:nextFence,...(autoFence?{autoFence}:{})});}
  /** Automatic-fence settings are kept with the site so drafts, alternatives and recovery restore them. */
  function setFallbackFence(next:AutoFenceSettings){editSite(siteBounds,fence,next);}
  // The building's outline follows its walls by itself; there is nothing to resize by hand.
  const projection = null as FootprintProjection | null, resizeEnabled = false;
  const studyGeometry=useMemo(()=>projection?{walls:buildState.walls.map(w=>projectWall(w,projection)),ceilings:buildState.ceilings.map(w=>projectCeiling(w,projection))}:{walls:buildState.walls,ceilings:buildState.ceilings,floorFinishRegions:buildState.floorFinishRegions},[projection,buildState.walls,buildState.ceilings,buildState.floorFinishRegions]);
  const shellHistory:ShellHistory=shellStore&&shellStore.scene===manifest?shellStore:{settings:DEFAULT_SHELL};
  const shellSettings=shellHistory.settings;
  const hasHostedFloorItems=!!catalogue?.draft.items.some(p=>p.hostId.startsWith("draft-floor:"));
  const shell=useMemo(()=>manifest&&buildLevel?localBuildingShell(studyGeometry.walls.filter(w=>w.levelId===buildLevel&&w.scopeKey===scopeKey(manifest)),studyGeometry.ceilings.filter(c=>c.levelId===buildLevel&&c.scopeKey===scopeKey(manifest)),shellSettings):null,[manifest,buildLevel,studyGeometry,shellSettings]);
  const trussPreview=useMemo(()=>shell?nominalRoofTrusses(shell):null,[shell]);
  const pricedStudyGeometry=useMemo(()=>pricedDesignGeometry(studyGeometry,manifest?scopeKey(manifest):null,buildLevel,level,independentSlabs,shellSettings,buildState.designStoreys),[manifest,buildLevel,level,studyGeometry,independentSlabs,shellSettings,buildState.designStoreys]);
  const activeFootprint = projection?.draft ?? baseFootprint;
  const sourceCommandsEnabled = authenticatedSource && !projection && !resizeEnabled;
  const displayedSite=useMemo(()=>resolveSiteFence({stored:siteBounds,planBoundaryAvailable:manifest?.siteBoundary!==undefined,fence:site?.fence??null,footprint:activeFootprint??null,slabs:independentSlabs,auto:fallbackFence}),[siteBounds,manifest,site,activeFootprint,independentSlabs,fallbackFence]);
  function editDisplayedFence(next:FenceSettings){if(!validFence(next))return;if(displayedSite.source==="fallback")setFallbackFence({...fallbackFence,fence:next});else editSite(siteBounds,next);}
  const mode = activeControl({ resize: resizeEnabled, place: !!activeItem, draw: !!buildState.tool,
    wallMove: moveMode === "move", teleport: teleportMode && sourceCommandsEnabled });
  const undoTarget = historyTarget(mode, lastEdit, !!projection);
  const currentStarter:StarterDesign|null=isStarter&&catalogue
    ? {build:buildState,items:catalogue.draft,slabs:slabHistory,shell:shellSettings,site,services:serviceConnections}
    : null;
  const starterOriginal=originalStarter.current?.scene===manifest?originalStarter.current.design:null;
  const scopedStarterReset=starterReset?.scene===manifest?starterReset:null;
  const canResetStarter=mode==="inspect"&&!projection&&!!currentStarter&&!!starterOriginal&&
    !sameStarterDesign(currentStarter,starterOriginal);
  const canMoveSource = !projection && !resizeEnabled;

  function changeCatalogue(update: (previous: CatalogueSession) => CatalogueSession) {
    if (!manifest) return;
    setCatalogueSession(previous => update(previous?.scene === manifest ? previous : {
      scene: manifest, itemId: null, turn: 0, draft: emptyItemDraft(scopeKey(manifest)),
    }));
  }
  const alternatives=alternativeStore&&alternativeStore.scene===manifest?alternativeStore.entries:[];
  function saveAlternative(name:string){
    if(!manifest||projection||resizeEnabled)return;
    if(alternatives.length>=8){setVrDraftStatus("Maximum eight alternatives per open scene.");return;}
    try{
      const entry=captureAlternative(manifest,buildState,catalogue?.draft??null,name,newPlacementId("alternative"),
        {site:savedSite,slabs:independentSlabs,shell:shellSettings,services:serviceConnections});
      setAlternativeStore({scene:manifest,entries:[...alternatives,entry]});
      setVrDraftStatus("Alternative captured with site, slab and shell settings.");
    }catch(e){setVrDraftStatus(e instanceof Error?e.message:"Cannot capture alternative.");}
  }
  function loadAlternative(entry:DesignAlternative){
    if(!manifest||projection||resizeEnabled)return;
    try{
      const restored=restoreAlternative(manifest,entry);
      deselectAll();
      setPlaced({scene:manifest,build:restored.build});
      setServiceStore({scene:manifest,connections:restored.services??[]});
      setSiteStore(restored.site?{scene:manifest,...restored.site}:null);
      setSlabStore({ scene: manifest, history: freshSlabHistory(restored.slabs) });
      setShellStore(restored.shell?{scene:manifest,settings:restored.shell}:null);
      setCatalogueSession({scene:manifest,itemId:null,turn:0,draft:restored.itemDraft});
      setLastEdit("draw");
      setVrDraftStatus("Restored "+entry.name+" · walls, ceilings, items, slabs, site and shell.");
    }catch(e){setVrDraftStatus(e instanceof Error?e.message:"Cannot restore alternative.");}
  }
  function exportLocalVrDraft() {
    if(!manifest)return;
    try {
      const text=saveVrReview(manifest,buildState,catalogue?.draft??null,savedSite,independentSlabs,shellSettings,serviceConnections);
      const blob=new Blob([text],{type:"application/json"});
      const url=URL.createObjectURL(blob);
      const anchor=document.createElement("a");
      const safe=manifest.scope.projectId.replace(/[^a-zA-Z0-9_-]/g,"_").slice(0,64);
      anchor.href=url;anchor.download="planreader-vr-draft-"+safe+".json";
      document.body.append(anchor);anchor.click();anchor.remove();
      setTimeout(()=>URL.revokeObjectURL(url),30000);
      setVrDraftStatus("Local draft download requested. The original source and customer quantities were not modified.");
    } catch {
      setVrDraftStatus("Could not create a local draft download.");
    }
  }
  async function reopenLocalVrDraft(file:File) {
    const source=manifest;
    if(!source)return;
    if(file.size>3*1024*1024) {
      setVrDraftStatus("Draft file exceeds the 3 MB review limit.");return;
    }
    try {
      const data:unknown=JSON.parse(await file.text());
      if(latestManifest.current!==source)
        throw Error("The open source scene changed. Reopen this draft against its original snapshot.");
      const restored=restoreVrReview(source,data);
      setPlaced({scene:source,build:restored.build});
      setServiceStore({scene:source,connections:restored.services});
      setSiteStore(restored.site?{scene:source,...restored.site}:null);
      setSlabStore({ scene: source, history: freshSlabHistory(restored.slabs) });
      setShellStore(restored.shell?{scene:source,settings:restored.shell}:null);
      setCatalogueSession({scene:source,itemId:null,turn:0,draft:restored.itemDraft});
      setLastEdit("draw");
      setVrDraftStatus("Review-only draft reopened for the exact original source snapshot. No customer records changed.");
    } catch(error) {
      setVrDraftStatus(error instanceof Error?error.message:"Could not read local VR draft.");
    }
  }
  function commitJunctionEdit(next:BuildState):boolean {
    if(!manifest||!buildLevel||next.walls===buildState.walls)return false;
    const before=catalogue?.draft??emptyItemDraft(scopeKey(manifest));
    const result=subdivideLocalJunctions(next,before,scopeKey(manifest),buildLevel,buildSizes,()=>newPlacementId("wall"));
    if(!result.count)return false;
    const collect=(draft:ItemDraft,geometry:BuildState)=>currentItemPlacements(draft.items,manifest,[...activeBatchSketches,...geometry.walls,...(activeAddedWallSketch?[activeAddedWallSketch]:[])],isDemo,geometry.ceilings);
    const retained=new Set(collect(result.items,result.build).map(p=>p.id));
    if(collect(before,buildState).some(p=>!retained.has(p.id))||result.items.items.some(p=>!before.items.some(q=>q.id===p.id)&&!retained.has(p.id))){setToolMessage("Junction subdivision rejected: a hosted finish or fitting would be lost.");return true;}
    const integrated={...result.build,history:next.history};
    const forward=resizeJournal.current.get(buildState.walls)??new WeakMap();forward.set(integrated.walls,{items:before,otherItems:result.items});resizeJournal.current.set(buildState.walls,forward);
    const reverse=resizeJournal.current.get(integrated.walls)??new WeakMap();reverse.set(buildState.walls,{items:result.items,otherItems:before});resizeJournal.current.set(integrated.walls,reverse);
    setPlaced({scene:manifest,build:integrated});changeCatalogue(current=>({...current,draft:result.items}));setLastEdit("draw");setToolMessage(result.count+" wall junction sections created · independent room-facing finishes retained."+(result.blocked?" Some junctions could not be split safely.":""));return true;
  }
  function applyBuild(action: BuildAction) {
    if (!manifest) return;
    const candidate=updateBuild(buildState,action,scopeKey(manifest),buildLevel,buildSizes);
    if((candidate.walls!==buildState.walls||candidate.ceilings!==buildState.ceilings)&&!skylightLayoutFits(candidate.walls,candidate.ceilings,shellSettings,buildLevel,scopeKey(manifest))){setToolMessage("Edit would invalidate an installed skylight. Remove or reposition it first.");return;}
    if(action.kind!=="undo"&&action.kind!=="redo"&&action.kind!=="tool"&&action.kind!=="done"&&commitJunctionEdit(candidate))return;
    setPlaced(previous => {
      const current = previous?.scene === manifest ? previous.build : EMPTY_BUILD;
      const build = current === buildState ? candidate : updateBuild(current, action, scopeKey(manifest), buildLevel, buildSizes);
      return build === current ? previous : { scene: manifest, build };
    });
  }

  function enterMode(next: ControlMode) {
    if (next !== "draw" && buildState.tool) applyBuild({ kind: "done" });
    if (next !== "place" && activeItem)
      changeCatalogue(current => ({ ...current, itemId: null }));
    if (next !== "wall-move" && moveMode === "move") setMoveMode("inspect");
    if (next !== "teleport" && teleportMode) setTeleportMode(false);
    setBuildHint(""); setToolMessage(""); setMoveError(null); setTeleportMessage(null);
  }

  function deselectAll() {
    enterMode("inspect");
    handleSelect(null);setDraftSelection(null);setWallReview(null);setDeselectSerial(n=>n+1);
  }
  function starterRestoreAction(id: string) {
    return starterOriginal&&mode==="inspect"&&!projection
      ? restoreStarterGeometry(buildState,starterOriginal.build,id,buildLevel)
      : null;
  }

  function restoreSelectedStarterObject(id: string) {
    const action=starterRestoreAction(id);
    if (action) onBuildAction(action);
  }

  function applyStarterDesign(design: StarterDesign) {
    if (!manifest) return;
    deselectAll();
    setPlaced({scene:manifest,build:design.build});
    setCatalogueSession({scene:manifest,itemId:null,turn:0,draft:design.items});
    setSlabStore({scene:manifest,history:design.slabs});
    setShellStore({scene:manifest,settings:design.shell});
    setSiteStore(design.site?{scene:manifest,...design.site}:null);
    setServiceStore({scene:manifest,connections:design.services});
    setLastEdit("starter");
  }

  function resetStarterHouse() {
    if (!manifest || !canResetStarter || !currentStarter || !starterOriginal) return;
    setStarterReset({scene:manifest,before:currentStarter,original:starterOriginal});
    applyStarterDesign(starterOriginal);
    setToolMessage("Starter house restored. Undo brings back your design.");
  }

  function cancelTool() {
    if (mode === "inspect") deselectAll();
    else enterMode("inspect");
  }

  function openPanel(next: typeof panel) {
    if (next !== "items" && mode === "place") enterMode("inspect");
    setPanel(next);
  }

  function canRestoreOriginalFixture(id: string) {
    const baseline=originalFinishDraft.current;
    return !!(catalogue&&baseline&&isStarter&&mode==="inspect"&&!projection&&
      originalLocalFixture(catalogue.draft,baseline,id));
  }

  function onItemAction(action: ItemAction) {
    if(action.kind==="edit-fixture-group"){
      if(!manifest||!catalogue||projection||resizeEnabled||mode!=="inspect")return;
      const walls=[...activeBatchSketches,...buildState.walls,...(activeAddedWallSketch?[activeAddedWallSketch]:[])];
      const apply=(draft:ItemDraft)=>editFixtureGroup(draft,scopeKey(manifest),action.ids,action.edit,walls);
      const result=apply(catalogue.draft);
      if(result.draft!==catalogue.draft){changeCatalogue(current=>({...current,draft:apply(current.draft).draft}));setLastEdit("place");}
      setToolMessage(result.reason);return;
    }
    if(action.kind==="restore-fixture"){
      const baseline=originalFinishDraft.current;
      if(!manifest||!catalogue||!baseline||!canRestoreOriginalFixture(action.id))return;
      const walls=[...activeBatchSketches,...buildState.walls,...(activeAddedWallSketch?[activeAddedWallSketch]:[])];
      const restored=restoreLocalFloorFixture(catalogue.draft,baseline,action.id,walls);
      if(restored.draft!==catalogue.draft){
        const kept=new Set(currentItemPlacements(restored.draft.items,manifest,walls,isDemo,buildState.ceilings).map(item=>item.id));
        if(!kept.has(action.id)||placedItems.some(item=>!kept.has(item.id))){
          setToolMessage("Restoring the original fitting would invalidate a hosted item.");
          return;
        }
        changeCatalogue(current=>current.draft===catalogue.draft?{...current,draft:restored.draft}:current);
        setLastEdit("place");
      }
      setToolMessage(restored.reason);
      return;
    }
    if(action.kind==="batch-wall-paint"||action.kind==="restore-surface"){
      if(!manifest||!catalogue||projection||resizeEnabled||mode!=="inspect"){setToolMessage("Finish the active edit first.");return;}
      const key=scopeKey(manifest), walls=[...activeBatchSketches,...buildState.walls,...(activeAddedWallSketch?[activeAddedWallSketch]:[])];
      const baseline=originalFinishDraft.current;
      const accepts=(items:PlacedItem[],ids:string[])=>{
        const visible=new Set(currentItemPlacements(items,manifest,walls,isDemo,buildState.ceilings).map(p=>p.id));
        return ids.every(id=>visible.has(id));
      };
      const hits=action.kind==="batch-wall-paint"?action.hits.map(hit=>({id:newPlacementId("item"),hit})):[];
      const apply=(draft:ItemDraft)=>action.kind==="batch-wall-paint"
        ?applyWallPaintBatch(draft,key,action.itemId,hits,accepts)
        :baseline?restoreSurfaceFinishes(draft,baseline,action.hit,accepts):draft;
      const next=apply(catalogue.draft);
      if(next===catalogue.draft){setToolMessage("No compatible finish changes applied.");return;}
      changeCatalogue(current=>({...current,draft:apply(current.draft)}));
      setLastEdit("place");
      if(action.kind==="batch-wall-paint"){
        const item=getCatalogueItem(action.itemId);
        if(item){if(!itemLayerVisible(stage,item,layers))setStage("finished");if(layers[itemLayer(item)]==="hide")setLayers(current=>({...current,[itemLayer(item)]:"auto"}));}
      }
      setToolMessage(action.kind==="batch-wall-paint"?"Selected walls painted · one undo.":"Original surface finishes restored · one undo.");
      return;
    }
    if(action.kind==="remove-context-item"){
      if(!manifest||!catalogue||projection||resizeEnabled||mode!=="inspect"||!catalogue.draft.items.some(p=>p.id===action.id)){setToolMessage("Selected placement is no longer editable.");return;}
      changeCatalogue(current=>({...current,draft:removeItem(current.draft,action.id)}));setLastEdit("place");setToolMessage("Placement removed. Undo restores it and attached items.");return;
    }
    if(action.kind==="resize-fixture-edge"){
      if(!manifest||!catalogue||projection||resizeEnabled||mode!=="inspect"){setToolMessage("Finish the active edit first.");return;}
      const key=scopeKey(manifest),walls=[...activeBatchSketches,...buildState.walls,...(activeAddedWallSketch?[activeAddedWallSketch]:[])];
      const apply=(draft:ItemDraft)=>resizeLocalFixtureEdge(draft,key,action.previous,action.axis,action.opposite,action.amount,walls);
      const result=apply(catalogue.draft);
      if(result.draft===catalogue.draft){setToolMessage(result.reason);return;}
      const before=currentItemPlacements(catalogue.draft.items,manifest,walls,isDemo,buildState.ceilings);
      const after=currentItemPlacements(result.draft.items,manifest,walls,isDemo,buildState.ceilings);
      if(!after.some(p=>p.id===action.previous.id)||before.some(p=>!after.some(q=>q.id===p.id))){setToolMessage("Resize would invalidate a hosted item.");return;}
      setLastEdit("place");changeCatalogue(current=>({...current,draft:apply(current.draft).draft}));setToolMessage(result.reason+" · local design only.");return;
    }
    if(action.kind==="edit-cabinet"){
      if(!manifest||!catalogue||projection||resizeEnabled||mode!=="inspect")return;
      const walls=[...activeBatchSketches,...buildState.walls,...(activeAddedWallSketch?[activeAddedWallSketch]:[])];
      const result=editCabinet(catalogue.draft,scopeKey(manifest),action.id,action.patch,walls);
      if(result.draft!==catalogue.draft){changeCatalogue(current=>({...current,draft:editCabinet(current.draft,scopeKey(manifest),action.id,action.patch,walls).draft}));setLastEdit("place");}
      setToolMessage(result.reason);return;
    }
    if(action.kind==="edit-fixture"){
      if(!manifest||!catalogue||projection||resizeEnabled||mode!=="inspect"){setToolMessage("Finish the active edit first.");return;}
      const key=scopeKey(manifest),walls=[...activeBatchSketches,...buildState.walls,...(activeAddedWallSketch?[activeAddedWallSketch]:[])];
      const newId=newPlacementId("item");
      const apply=(draft:ItemDraft)=>editLocalFloorFixture(draft,key,action.id,action.edit,walls,newId,action.move,action.transform);
      const result=apply(catalogue.draft);
      if(result.draft===catalogue.draft){setToolMessage(result.reason);return;}
      const before=currentItemPlacements(catalogue.draft.items,manifest,walls,isDemo,buildState.ceilings);
      const after=currentItemPlacements(result.draft.items,manifest,walls,isDemo,buildState.ceilings);
      if(after.length<before.length||!after.some(p=>p.id===(action.edit==="duplicate"?newId:action.id))||before.some(p=>!after.some(q=>q.id===p.id))){setToolMessage("Edit would invalidate a hosted item.");return;}
      setLastEdit("place");changeCatalogue(current=>({...current,draft:apply(current.draft).draft}));setToolMessage(result.reason+" · local design only.");return;
    }
    if(action.kind==="apply-finish"){
      if(!manifest||!catalogue||projection||resizeEnabled||mode!=="inspect"){setToolMessage("Finish or cancel the active edit before changing a finish.");return;}
      const item=getCatalogueItem(action.itemId);
      if(!item){setToolMessage("This finish is no longer in the catalogue.");return;}
      const key=scopeKey(manifest);
      const id=newPlacementId("item");
      const apply=(draft:ItemDraft)=>action.replaceId?replaceItemFinish(draft,key,action.replaceId!,action.itemId):placeItem(draft,key,id,action.itemId,action.hit,0);
      const next=apply(catalogue.draft);
      const walls=[...activeBatchSketches,...buildState.walls,...(activeAddedWallSketch?[activeAddedWallSketch]:[])];
      const targetId=action.replaceId??id;
      if(action.replaceId&&catalogue.draft.items.find(p=>p.id===action.replaceId)?.itemId===item.id){setToolMessage("Already applied: "+item.label);return;}
      if(next===catalogue.draft||!currentItemPlacements(next.items,manifest,walls,isDemo,buildState.ceilings).some(i=>i.id===targetId)){
        setToolMessage("Finish unchanged or not compatible with this design object.");return;
      }
      setLastEdit("place");
      if(!itemLayerVisible(stage,item,layers))setStage("finished");
      if(layers[itemLayer(item)]==="hide")setLayers(current=>({...current,[itemLayer(item)]:"auto"}));
      changeCatalogue(current=>({...current,draft:apply(current.draft)}));
      setToolMessage("Applied "+item.label+" · local design only.");
      return;
    }
    if (action.kind === "choose") {
      const item = getCatalogueItem(action.itemId);
      if (!item) return;
      enterMode("place");
      if(layers[itemLayer(item)]==="hide")setLayers(current=>({...current,[itemLayer(item)]:"auto"}));
      if (!itemLayerVisible(stage,item,layers)) setStage(isRoughIn(item) ? "rough-in" : "finished");
      setPanel("items");
      setLastEdit("place");
      changeCatalogue(current => ({ ...current, itemId: item.id, turn: 0 }));
    } else if (action.kind === "undo" || action.kind === "redo") {
      setLastEdit("place");
      changeCatalogue(current => ({ ...current, draft: action.kind === "undo" ? undoItem(current.draft) : redoItem(current.draft) }));
    } else if (action.kind === "rotate") {
      if (activeItem && itemCanRotate(activeItem))
        changeCatalogue(current => ({ ...current, turn: (current.turn + 1) % 4 }));
    } else if (mode === "place") enterMode("inspect");
  }

  function placeSelectedItem(itemId: string, hit: ItemHit, edit?: Extract<BuildAction,{kind:"adjust"}>) {
    if (mode !== "place" || activeItem?.id !== itemId) return;
    if (projection) {
      const wall = hit.anchor?.kind === "wall" ? [...buildState.walls, ...activeBatchSketches,
        ...(activeAddedWallSketch ? [activeAddedWallSketch] : [])].find(row => "draft-wall:" + row.proposalId === hit.hostId) : undefined;
      hit = originalPlacement(hit, projection, wall);
    }
    if(edit){
      if(!manifest||!catalogue||projection||resizeEnabled)return;
      const next=updateBuild(buildState,edit,scopeKey(manifest),buildLevel,buildSizes);
      const before=catalogue.draft,id=newPlacementId("item");
      const after=placeItem(before,scopeKey(manifest),id,itemId,hit,catalogue.turn);
      const collect=(draft:ItemDraft,geometry:BuildState)=>currentItemPlacements(draft.items,manifest,[...activeBatchSketches,...geometry.walls,...(activeAddedWallSketch?[activeAddedWallSketch]:[])],isDemo,geometry.ceilings);
      const ids=new Set(collect(after,next).map(p=>p.id));
      if(next===buildState||after===before||!ids.has(id)||collect(before,buildState).some(p=>!ids.has(p.id))){setToolMessage("Installation rejected: opening or selected assembly does not fit.");return;}
      const journal=resizeJournal.current;
      const forward=journal.get(buildState.walls)??new WeakMap();forward.set(next.walls,{items:before,otherItems:after});journal.set(buildState.walls,forward);
      const reverse=journal.get(next.walls)??new WeakMap();reverse.set(buildState.walls,{items:after,otherItems:before});journal.set(next.walls,reverse);
      setPlaced({scene:manifest,build:next});
      changeCatalogue(current=>({...current,draft:after,itemId:null}));
      setLastEdit("draw");setToolMessage("Opening and selected assembly installed.");return;
    }
    const id = newPlacementId("item");
    const draft = catalogue && placeItem(catalogue.draft, scopeKey(catalogue.scene), id, itemId, hit, catalogue.turn);
    if (catalogue && draft === catalogue.draft) {
      setToolMessage(catalogue.draft.items.length >= 300 ? "This draft already has 300 placements." : "Choose a new location or a different item.");
      return;
    }
    setToolMessage("");
    setLastEdit("place");
    changeCatalogue(current => current.itemId === itemId ? { ...current,
      draft: placeItem(current.draft, scopeKey(current.scene), id, itemId, hit, current.turn),
      itemId: null,
    } : current);
  }

  /** All or nothing: the fittings already in the house must all still be there afterwards. */
  function changeCeilingLights(draft: ItemDraft, said: string) {
    if (!manifest || projection || resizeEnabled) return false;
    const walls = [...activeBatchSketches, ...buildState.walls, ...(activeAddedWallSketch ? [activeAddedWallSketch] : [])];
    const after = new Set(currentItemPlacements(draft.items, manifest, walls, isDemo, buildState.ceilings).map(i => i.id)), had = new Set((catalogue?.draft.items ?? []).map(i => i.id));
    if (draft.items.some(i => !had.has(i.id) && !after.has(i.id)) || placedItems.some(i => draft.items.some(d => d.id === i.id) && !after.has(i.id))) return false;
    setLastEdit("place"); changeCatalogue(current => ({ ...current, draft, itemId: null })); setToolMessage(said);
    return true;
  }

  function onBuildAction(action: BuildAction) {
    if (!manifest || ((projection || resizeEnabled) && action.kind !== "done" && action.kind !== "saved")) {setToolMessage("Apply or reset the footprint preview before editing walls.");return;}
    if(action.kind==="floor-finish-region"||action.kind==="remove-floor-finish-region"){
      const next=updateBuild(buildState,action,scopeKey(manifest),buildLevel,buildSizes);
      if(next===buildState){setToolMessage("Floor finish rejected: invalid boundary or overlap.");return;}
      setPlaced({scene:manifest,build:next});setLastEdit("draw");setToolMessage("Floor finish region updated.");return;
    }
    if(action.kind==="undo"||action.kind==="redo"){
      const next=updateBuild(buildState,action,scopeKey(manifest),buildLevel,buildSizes);
      const record=next.walls!==buildState.walls?resizeJournal.current.get(buildState.walls)?.get(next.walls):next.ceilings!==buildState.ceilings?ceilingFinishJournal.current.get(buildState.ceilings)?.get(next.ceilings):undefined;
      if(record){
        if(catalogue?.draft.items!==record.items.items){setToolMessage("Undo later fitting edits before undoing or redoing the footprint.");return;}
        setPlaced({scene:manifest,build:next});changeCatalogue(current=>({...current,draft:record.otherItems}));return;
      }
    }
    if(action.kind==="split-local-wall"){
      const next=updateBuild(buildState,action,scopeKey(manifest),buildLevel,buildSizes);
      const left=next.walls.find(w=>w.proposalId===action.proposalId),right=next.walls.find(w=>w.proposalId===action.newId),old=buildState.walls.find(w=>w.proposalId===action.proposalId);
      if(next===buildState||!left||!right||!old){setToolMessage("Cannot split here: keep clear of openings and wall endpoints.");return;}
      const before=catalogue?.draft??emptyItemDraft(scopeKey(manifest));
      const offset=Math.hypot(left.end[0]-left.start[0],left.end[1]-left.start[1]);
      const split=rehostSplitWallItems(before,old.proposalId,right.proposalId,offset);
      if(!split){setToolMessage("Cannot safely rehost all wall fittings.");return;}
      const after=rehostSplitOpeningItems(split,old.proposalId,right.proposalId,right.openings.map(o=>o.openingId));
      const collect=(items:ItemDraft,geometry:BuildState)=>currentItemPlacements(items.items,manifest,[...activeBatchSketches,...geometry.walls,...(activeAddedWallSketch?[activeAddedWallSketch]:[])],isDemo,geometry.ceilings);
      const retained=new Set(collect(after,next).map(p=>p.id));
      if(collect(before,buildState).some(p=>!retained.has(p.id))||after.items.some(p=>!before.items.some(q=>q.id===p.id)&&!retained.has(p.id))){setToolMessage("Split would invalidate a hosted finish or fitting.");return;}
      const beforeMap=resizeJournal.current.get(buildState.walls)??new WeakMap();beforeMap.set(next.walls,{items:before,otherItems:after});resizeJournal.current.set(buildState.walls,beforeMap);
      const afterMap=resizeJournal.current.get(next.walls)??new WeakMap();afterMap.set(buildState.walls,{items:after,otherItems:before});resizeJournal.current.set(next.walls,afterMap);
      setPlaced({scene:manifest,build:next});changeCatalogue(current=>({...current,draft:after}));setLastEdit("draw");setDraftSelection(action.newId);setToolMessage("Wall sections split; compatible finishes and fittings retained.");return;
    }
    if(action.kind==="square-edit"||action.kind==="square-up"||action.kind==="adjust"||action.kind==="adjust-ceiling"||action.kind==="reshape-ceiling"||action.kind==="edit-local-outline"){
      const editLevel=buildLevel??(level==="all"&&buildState.designStoreys?.length&&(action.kind==="adjust"||action.kind==="adjust-ceiling")?action.previous.levelId:null);
      const next=updateBuild(buildState,action,scopeKey(manifest),editLevel,buildSizes);
      const square=action.kind==="square-edit"||action.kind==="adjust"?action.square:undefined;
      if(next===buildState){setToolMessage(action.kind==="square-up"?"These walls are already square, or a door or window leaves no room to straighten them.":square?squareResult(buildState.walls,square).reason??"That change does not fit.":"Edit rejected: check connected walls, openings and ceiling geometry.");return;}
      const before=catalogue?.draft??emptyItemDraft(scopeKey(manifest));
      const squared=square?squareResult(buildState.walls,square).edit:action.kind==="square-up"?{walls:next.walls,carried:[],startShift:new Map<string,number>(),openings:[],added:[],delta:[0,0] as [number,number],removed:buildState.walls.filter(w=>!next.walls.some(n=>n.proposalId===w.proposalId)).map(w=>w.proposalId)}:null;
      const rehosted=squared?carryWallItems(before,buildState.walls,squared):action.kind==="edit-local-outline"?rehostOutlineItems(before,buildState.walls,next.walls):before;
      if(!rehosted){setToolMessage("Outline edit would invalidate a hosted fitting or combine incompatible finishes.");return;}
      const after=next.walls!==buildState.walls?relocateFloorFixtures(rehosted,next.walls,editLevel??undefined,buildState.walls):rehosted;
      if(!after){setToolMessage("Edit rejected: no collision-free position for an affected fitting.");return;}
      const integrated=next.walls!==buildState.walls&&editLevel?subdivideLocalJunctions(next,after,scopeKey(manifest),editLevel,buildSizes,()=>newPlacementId("wall")):null;
      const geometry=integrated?.count?{...integrated.build,history:next.history}:next;
      if(!skylightLayoutFits(geometry.walls,geometry.ceilings,shellSettings,editLevel,scopeKey(manifest))){setToolMessage("Edit would invalidate an installed skylight. Reposition or remove it first.");return;}
      const items=retainRoomFinishes(integrated?.count?integrated.items:after,buildState.ceilings,buildState.walls,geometry.ceilings,geometry.walls);
      if(!items){setToolMessage("Edit rejected: room finishes cannot be reconciled without losing a material choice.");return;}
      const collect=(draft:ItemDraft,g:BuildState)=>currentItemPlacements(draft.items,manifest,[...activeBatchSketches,...g.walls,...(activeAddedWallSketch?[activeAddedWallSketch]:[])],isDemo,g.ceilings);
      const retained=new Set(collect(items,geometry).map(p=>p.id));
      if(collect(before,buildState).some(p=>!retained.has(p.id))||items.items.some(p=>!before.items.some(q=>q.id===p.id)&&!retained.has(p.id))){setToolMessage("Edit rejected: a hosted finish or fitting cannot be retained.");return;}
      if(items!==before){
        if(geometry.walls!==buildState.walls){
          const forward=resizeJournal.current.get(buildState.walls)??new WeakMap();forward.set(geometry.walls,{items:before,otherItems:items});resizeJournal.current.set(buildState.walls,forward);
          const reverse=resizeJournal.current.get(geometry.walls)??new WeakMap();reverse.set(buildState.walls,{items,otherItems:before});resizeJournal.current.set(geometry.walls,reverse);
        }else if(geometry.ceilings!==buildState.ceilings){
          const journal=ceilingFinishJournal.current;
          const forward=journal.get(buildState.ceilings)??new WeakMap();forward.set(geometry.ceilings,{items:before,otherItems:items});journal.set(buildState.ceilings,forward);
          const reverse=journal.get(geometry.ceilings)??new WeakMap();reverse.set(buildState.ceilings,{items,otherItems:before});journal.set(geometry.ceilings,reverse);
        }
        changeCatalogue(current=>({...current,draft:items}));
      }
      setPlaced({scene:manifest,build:geometry});if(activeItem)enterMode("inspect");setLastEdit("draw");setToolMessage("Building, plan and hosted fittings updated together.");return;
    }
    if(action.kind==="rotate-local-wall"){
      const next=updateBuild(buildState,action,scopeKey(manifest),buildLevel,buildSizes);
      if(next===buildState){setToolMessage("Wall rotation rejected or unchanged. Check junctions, angle and opening clearance.");return;}
      if(catalogue?.draft.items.length){
        const collect=(walls:typeof buildState.walls)=>currentItemPlacements(catalogue.draft.items,manifest,
          [...activeBatchSketches,...walls,...(activeAddedWallSketch?[activeAddedWallSketch]:[])],isDemo,buildState.ceilings);
        const retained=new Set(collect(next.walls).map(i=>i.id));
        if(collect(buildState.walls).some(i=>!retained.has(i.id))){
          setToolMessage("Rotation blocked: a hosted item would no longer fit its wall. Move the item first.");return;
        }
      }
      setLastEdit("draw");applyBuild(action);setToolMessage(action.connected?"Wall angle updated · adjoining walls retained.":"Wall angle updated · independent rotation.");return;
    }
    if (action.kind === "tool") {
      if (!buildLevel) return;
      if (buildState.tool === action.tool) {
        enterMode("inspect");
        return;
      }
      enterMode("draw");
      if ((action.tool === "ceiling"||action.tool==="ceiling-polygon") && stage !== "finished") setStage("finished");
      else if (stage === "slab") setStage("framing");
    } else {
      setBuildHint(""); setToolMessage("");
    }
    if (action.kind !== "done") setLastEdit("draw");
    applyBuild(action);
  }

  function openToolbox(id: ToolboxId) {
    setLastToolbox(id);
    openPanel(id === "items" ? "items" : id === "check" ? "review" : id === "file" ? "plan" : id === "view" || id === "framing" ? "settings" : "build");
    if (id === "framing" && toolbox !== "framing" && stage === "finished") onStage("framing");
  }
  function changeGesture(patch: Partial<typeof gestureSettings>) {
    setGestureSettings(s => ({ ...s, ...patch }));
    if (patch.wholeSide !== undefined) setToolMessage(patch.wholeSide ? "Moving a wall now takes its whole side." : "Moving a wall now takes just that piece.");
    if (patch.joined !== undefined) setToolMessage(patch.joined ? "Walls stay joined as they move." : "Walls now move on their own.");
  }
  function standInRoof() {
    if (!shell) return;
    const space = roofSpace(shell), spot = space.spot();
    if (!spot) { setToolMessage(shell.roofM2 ? "This roof sits too close to the ceiling to get inside it." : "Add a roof first."); return; }
    setPlanPreview(false);
    requestCamera("walk", "scene", spot, space.outlook(spot));
  }
  function standInside() {
    setPlanPreview(false);
    const room = [...levelCeilings].sort((a, b) => Math.abs((b.end[0] - b.start[0]) * (b.end[1] - b.start[1])) - Math.abs((a.end[0] - a.start[0]) * (a.end[1] - a.start[1])))[0];
    const at = room && roomFloorCentre(room);
    requestCamera("walk", "scene", at ? [at[0], 1.65, at[1]] : undefined);
  }
  const pickedWall = buildState.walls.find(w => w.proposalId === draftSelection);
  const pickedCeiling = buildState.ceilings.find(c => c.proposalId === draftSelection);
  const picked: NudgeTarget | null = pickedWall ? { kind: "wall", wall: pickedWall } : pickedCeiling ? { kind: "ceiling", ceiling: pickedCeiling } : pickedObject?.kind === "slab" ? (s => s ? { kind: "slab", slab: s } as const : null)(independentSlabs.find(s => s.id === pickedObject.id)) :
    pickedObject?.kind === "opening" ? ((w, o) => w && o ? { kind: "opening", wall: w, opening: o } as const : null)(buildState.walls.find(w => w.proposalId === pickedObject.wallId), buildState.walls.find(w => w.proposalId === pickedObject.wallId)?.openings.find(o => o.openingId === pickedObject.id)) :
    pickedObject?.kind === "item" ? { kind: "item", id: pickedObject.id } : null;
  /** The part of a move that fits, with the reason it stopped, as one undo step. */
  function runSquare(make: (k: number) => SquareMove, distance: number) {
    const best = furthest(k => squareResult(buildState.walls, make(k)), distance), edit = best.result.edit;
    if (!edit) { setToolMessage(best.result.reason ?? "That change does not fit."); return; }
    const full = make(1), size = full.kind === "move" ? Math.hypot(...full.delta) : Math.abs(full.distanceM), done = Math.hypot(...edit.delta);
    onBuildAction({ kind: "square-edit", square: size ? make(done / size) : full });
    if (best.stopped) setToolMessage(`Moved ${Math.round(done * 1000)} mm, then stopped: ${best.stopped.toLowerCase()}`);
  }
  function nudgePicked(way: NudgeDirection, mm = nudgeMm) {
    if (!manifest || !picked) { setToolMessage("Click something first, then nudge it."); return; }
    const step = mm / 1000;
    if (!(step > 0)) { setToolMessage("Type how far to nudge, in millimetres."); return; }
    if (way === "up" || way === "down") {
      const by = way === "up" ? step : -step, at = (n: number) => Math.round((n + by) * 1000) / 1000;
      if (picked.kind === "slab") editLocalSlab(picked.slab, { ...picked.slab, topM: at(picked.slab.topM) });
      else if (picked.kind === "ceiling") onBuildAction({ kind: "adjust-ceiling", previous: picked.ceiling, ceiling: { ...picked.ceiling, heightM: at(picked.ceiling.heightM) } });
      else if (picked.kind === "wall") onBuildAction({ kind: "exact-local-wall", proposalId: picked.wall.proposalId, field: "height", valueMm: Math.round(at(picked.wall.heightM) * 1000) });
      else if (picked.kind === "opening") onBuildAction({ kind: "exact-local-opening", proposalId: picked.wall.proposalId, openingId: picked.opening.openingId, field: "sill", valueMm: Math.round(at(picked.opening.sillHeightM) * 1000) });
      else setToolMessage("This stands on the floor, so it cannot be raised.");
      return;
    }
    const d = viewRelativeNudge(way, facing.current, step);
    if (!d) return;
    if (picked.kind === "wall") {
      const wall = picked.wall;
      if (gestureSettings.joined === false) {
        const shift = (p: [number, number]) => millimetrePoint([p[0] + d[0], p[1] + d[1]])!;
        onBuildAction({ kind: "adjust", previous: wall, wall: { ...wall, start: shift(wall.start), end: shift(wall.end) } });
        return;
      }
      const ids = wallsToMove(buildState.walls, wall.proposalId, gestureSettings.wholeSide), real = squareDelta(buildState.walls, ids, d);
      if (Math.hypot(...real) < step * .5) { setToolMessage("This wall is joined at its ends, so it only moves sideways. Use Longer or Shorter to change its length."); return; }
      runSquare(k => ({ kind: "move", ids, delta: [real[0] * k, real[1] * k] }), Math.hypot(...real));
    } else if (picked.kind === "slab") editLocalSlab(picked.slab, { ...picked.slab, x: Math.round((picked.slab.x + d[0]) * 1000) / 1000, z: Math.round((picked.slab.z + d[1]) * 1000) / 1000 });
    else if (picked.kind === "ceiling") {
      const shift = (p: [number, number]) => millimetrePoint([p[0] + d[0], p[1] + d[1]])!, c = picked.ceiling;
      onBuildAction({ kind: "adjust-ceiling", previous: c, ceiling: { ...c, start: shift(c.start), end: shift(c.end), ...(c.polygon ? { polygon: c.polygon.map(shift) } : {}) } });
    } else if (picked.kind === "opening") {
      const w = picked.wall, len = Math.hypot(w.end[0] - w.start[0], w.end[1] - w.start[1]), along = (d[0] * (w.end[0] - w.start[0]) + d[1] * (w.end[1] - w.start[1])) / len;
      if (Math.abs(along) < step * .5) { setToolMessage("A door or window slides along its wall. Try the other arrows."); return; }
      onBuildAction({ kind: "exact-local-opening", proposalId: w.proposalId, openingId: picked.opening.openingId, field: "offset", valueMm: Math.round((picked.opening.offsetM + along) * 1000) });
    } else onItemAction({ kind: "edit-fixture-group", ids: [picked.id], edit: { kind: "move", dx: d[0], dz: d[1] } });
  }
  function stretchPicked(end: "start" | "end", longer: boolean, mm = nudgeMm) {
    if (picked?.kind !== "wall") return;
    const id = picked.wall.proposalId, by = (longer ? 1 : -1) * mm / 1000, whole = gestureSettings.wholeSide;
    if (gestureSettings.joined === false) {
      const w = picked.wall, len = Math.hypot(w.end[0] - w.start[0], w.end[1] - w.start[1]), u = [(w.end[0] - w.start[0]) / len * by, (w.end[1] - w.start[1]) / len * by];
      const next = end === "end" ? { ...w, end: millimetrePoint([w.end[0] + u[0], w.end[1] + u[1]])! } : { ...w, start: millimetrePoint([w.start[0] - u[0], w.start[1] - u[1]])! };
      onBuildAction({ kind: "adjust", previous: w, wall: next });
      return;
    }
    runSquare(k => ({ kind: "stretch", id, end, distanceM: by * k, ...(whole ? { whole: true } : {}) }), Math.abs(by));
  }
  function groupSelectedSide() {
    if (!pickedWall) { setToolMessage("Click a wall first, then group its side."); return; }
    if (pickedWall.groupId) { onBuildAction({ kind: "group-walls", proposalIds: buildState.walls.filter(w => w.groupId === pickedWall.groupId).map(w => w.proposalId), groupId: null }); setToolMessage("Walls ungrouped. Each piece moves by itself."); return; }
    const ids = wallSide(buildState.walls, pickedWall.proposalId);
    onBuildAction({ kind: "group-walls", proposalIds: ids, groupId: newPlacementId("group") });
    setToolMessage(ids.length > 1 ? `${ids.length} walls grouped. They now move together.` : "This side is a single wall already.");
  }
  function flipPickedDoor(flip: "hinge" | "side") {
    if (picked?.kind !== "opening" || picked.opening.openingKind !== "door") { setToolMessage("Click a door first, then flip it."); return; }
    if ((picked.opening.doorMechanism ?? "swing") !== "swing") { setToolMessage("This door slides, so it has no hinge to flip."); return; }
    onBuildAction({ kind: "flip-door", proposalId: picked.wall.proposalId, openingId: picked.opening.openingId, flip });
    setToolMessage(flip === "hinge" ? "The door is now hinged on the other side." : "The door now opens the other way.");
  }
  function deletePicked() {
    if (!picked) return;
    if (picked.kind === "wall") { onBuildAction({ kind: "delete-local-wall", proposalId: picked.wall.proposalId }); setDraftSelection(null); }
    else if (picked.kind === "slab") deleteLocalSlab(picked.slab.id, picked.slab.levelId);
    else if (picked.kind === "item") onItemAction({ kind: "remove-context-item", id: picked.id });
    else if (picked.kind === "opening") onBuildAction({ kind: "adjust", previous: picked.wall, wall: { ...picked.wall, openings: picked.wall.openings.filter(o => o !== picked.opening) } });
    else return;
    setToolMessage("Deleted. Undo brings it back.");
  }
  /** Show on the ground where the X or Y box being typed in points to. */
  function markField(target: EventTarget | null) {
    const box = target instanceof HTMLInputElement && target.parentElement?.className === "length-input" ? target.parentElement.firstElementChild : target;
    const field = box instanceof HTMLInputElement && box.dataset.axis ? box : null;
    if (!field) { setMarker(null); return; }
    const home = field.closest("[data-point]") ?? field.closest("label") ?? field.parentElement!, read = (axis: string) => {
      const f = field.dataset.axis === axis ? field : home.querySelector<HTMLInputElement>(`input[data-axis="${axis}"]`), n = f ? f.valueAsNumber : NaN;
      return Number.isFinite(n) ? n / (f!.dataset.unit === "mm" ? 1000 : 1) : undefined;
    };
    setMarker({ x: read("x"), y: read("y"), label: field.dataset.markLabel });
  }
  function drawnSlab(kind: SlabKind, points: [number, number][]) {
    if (!buildLevel) return false;
    const slab = slabFromCorners({ id: newPlacementId("slab"), kind, levelId: buildLevel, topM: .01, thicknessMm: 100 }, points);
    if (!slab) { setToolMessage("Those sides cross or are too short. Take back a corner and try again."); return false; }
    if (newSlabOverlaps(null, slab, independentSlabs).length) { setToolMessage("That overlaps another slab at the same level."); return false; }
    changeIndependentSlabs(slabs => slabs.length < 100 ? [...slabs, slab] : slabs);
    setToolMessage(`Slab added · ${slabArea(slab).toFixed(2)} m² · ${slabVolume(slab).toFixed(2)} m³ of concrete.`);
    return true;
  }
  function changeIndependentSlabs(update: (slabs: IndependentSlab[]) => IndependentSlab[]) {
    if (!manifest || resizeEnabled || projection) return;
    const next = update(independentSlabs);
    if (next === independentSlabs) return;
    setSlabStore(current => {
      const history = current?.scene === manifest ? current.history : EMPTY_SLAB_HISTORY;
      const changed = recordSlabEdit(history, history === slabHistory ? next : update(history.slabs));
      return changed === history ? current : { scene: manifest, history: changed };
    });
    setLastEdit("slab");
  }

  function createLocalSlab(kind: SlabKind, centre?:[number,number], shape?: SlabShape):IndependentSlab|null {
    if (!buildLevel) return null;
    const id = newPlacementId("slab");
    const x=centre?centre[0]-1.5:baseFootprint?.minX??0;
    let z=centre?centre[1]-1.5:(baseFootprint?.minZ??0)-3;
    const trial=(at:number)=>addIndependentSlab(independentSlabs,id,buildLevel,kind,x,at,shape).find(s=>s.id===id);
    // The default spot steps forward past existing slabs; an aimed spot is the user's choice and is refused if it overlaps.
    for(let i=0;!centre&&i<30;i++){const c=trial(z);if(!c||!newSlabOverlaps(null,c,independentSlabs).length)break;z-=3.2;}
    const add=(slabs:IndependentSlab[])=>addIndependentSlab(slabs,id,buildLevel,kind,x,z,shape);
    const created=add(independentSlabs).find(s=>s.id===id);
    if(!created)return null;
    if(newSlabOverlaps(null,created,independentSlabs).length){setToolMessage("A new slab cannot overlap an existing slab at the same level. Aim beside it.");return null;}
    changeIndependentSlabs(add);
    return created;
  }

  function deleteLocalSlab(id: string, levelId = buildLevel) {
    changeIndependentSlabs(slabs => slabs.some(s => s.id === id && s.levelId === levelId)
      ? slabs.filter(s => s.id !== id)
      : slabs);
  }

  function editLocalSlab(previous: IndependentSlab, next: IndependentSlab) {
    if(newSlabOverlaps(previous,next,independentSlabs).length){setToolMessage("Slab edit rejected: it would overlap another slab at the same level and depth.");return;}
    changeIndependentSlabs(slabs => replaceSlab(slabs, previous, next));
  }
  function editShellSettings(next:ShellSettings){
    if(!manifest||projection||resizeEnabled||mode!=="inspect")return false;
    if(!skylightLayoutFits(studyGeometry.walls,studyGeometry.ceilings,next,buildLevel,scopeKey(manifest))){setToolMessage("Roof edit rejected: installed skylight would no longer fit its roof and ceiling.");return false;}
    if(!canChangeShell(shellSettings,next,hasHostedFloorItems)){setToolMessage("Shell edit rejected: invalid settings or hosted floor items.");return false;}
    if(recordShellEdit(shellHistory,next,hasHostedFloorItems)===shellHistory)return false;
    setShellStore(current=>recordShellEdit(current?.scene===manifest?current:{scene:manifest,settings:DEFAULT_SHELL},next,hasHostedFloorItems));
    setLastEdit("shell");return true;
  }
  function changeSlab(thickness:number){
    if(!manifest||!Number.isFinite(thickness)||thickness!==0&&(thickness<50||thickness>600))return;
    if(thickness===0&&catalogue?.draft.items.some(p=>p.hostId.startsWith("draft-floor:"))){setToolMessage("Remove or relocate hosted floor items before removing their slab.");return;}
    if(!editShellSettings({...shellSettings,slabEnabled:thickness!==0,slabMm:thickness||shellSettings.slabMm}))return;
    setToolMessage(thickness?"Concrete slab · "+thickness+" mm · local design only.":"Concrete slab hidden from local design.");
  }
  function onStage(next: ConstructionStage) {
    if (next === stage) return;
    if ((activeItem && !itemLayerVisible(next,activeItem,layers)) || next === "slab" ||
        (buildState.tool === "ceiling"||buildState.tool==="ceiling-polygon") && next !== "finished") enterMode("inspect");
    setStage(next);
  }

  function changeLevel(id: string) {
    if (id === level) return;
    enterMode("inspect");
    setLevel(id || "all");
    handleSelect(null);
    requestCamera(cameraRequest.mode);
  }

  function reviewWall(proposalId: string) {
    if (!manifest) return;
    enterMode("inspect");
    setPanel("review");
    setWallReview(previous => ({ scene: manifest, proposalId, request: (previous?.request ?? 0) + 1 }));
    requestAnimationFrame(() => {
      if (!wallReviewPanel.current) return;
      wallReviewPanel.current.open = true;
      wallReviewPanel.current.scrollIntoView({ block: "nearest" });
    });
  }
  const reviewDraft = wallReview && wallReview.scene === manifest
    ? buildState.walls.find(wall => wall.proposalId === wallReview.proposalId) ?? null : null;
  const allForLevel = useMemo(() => manifest ? filterEvidence(manifest, level, null, {
    ...DEFAULT_INSPECTION, reviewFilter: inspection.reviewFilter, search: inspection.search,
  }).filter(object => !sourceSheet || object.source.sheet === sourceSheet) : [],
  [manifest, level, inspection.reviewFilter, inspection.search, sourceSheet]);
  const selected = allForLevel.find(object => object.objectId === selectedId) ?? null;
  const isolateId = inspection.isolateSelected ? selected?.objectId : null;
  const visible = useMemo(() => manifest ? {
    ...manifest, objects: isolateId ? allForLevel.filter(object => object.objectId === isolateId) : allForLevel,
  } : null, [manifest, allForLevel, isolateId]);
  const visibleIds = useMemo(() => new Set(visible?.objects.map(object => object.objectId)), [visible]);
  const summaries = summarizeEvidence(visible?.objects ?? []);
  const sheets = sourceSheets(manifest?.objects ?? []);
  useEffect(() => {
    if (selectedId && !selected) handleSelect(null);
  }, [selectedId, selected, handleSelect]);
  const activeNotes = manifest && reviewNotes?.scopeKey === scopeKey(manifest)
    ? reviewNotes : manifest ? freshReviewNotes(manifest) : null;
  const activeDraftState = manifest && draftState?.scopeKey === scopeKey(manifest)
    ? draftState : manifest ? freshDrafts(manifest) : null;
  const activeWallMoves = manifest && wallMoveState?.scopeKey === scopeKey(manifest)
    ? wallMoveState : manifest ? freshWallMoves(manifest) : null;
  const currentMove = activeWallMoves && manifest
    ? safeWallMoves(activeWallMoves, manifest).find(m => m.objectId === selectedId)
    : undefined;
  const activeAddedWallSketch = visible && addedWallSketch?.scopeKey === scopeKey(visible)
    ? addedWallSketch : null;
  const activeBatchSketches = useMemo(() => visible ? addedWallBatchSketches.filter(
    sketch => sketch.scopeKey === scopeKey(visible),
  ) : [], [visible, addedWallBatchSketches]);
  const placedItems = useMemo(() => {
    if (!manifest || !catalogue) return NO_ITEMS;
    const drafts = [...activeBatchSketches, ...buildState.walls];
    if (activeAddedWallSketch) drafts.push(activeAddedWallSketch);
    return currentItemPlacements(catalogue.draft.items, manifest, drafts, isDemo, buildState.ceilings);
  }, [manifest, catalogue?.draft.items, activeBatchSketches, buildState.walls, buildState.ceilings, activeAddedWallSketch, isDemo]);
  const auCompliance = useMemo(() => manifest && inAustralia() ? evaluateAuBuildingCompliance({
    walls: buildState.walls,
    ceilings: buildState.ceilings,
    items: placedItems,
    designStoreys: buildState.designStoreys,
    windClass,
    jurisdiction: auJurisdiction,
    buildingClass: auBuildingClass,
    levelId: buildLevel,
    scopeKey: scopeKey(manifest),
  }) : null, [manifest, buildState.walls, buildState.ceilings, buildState.designStoreys, placedItems, windClass, auJurisdiction, auBuildingClass, buildLevel]);
  const missingPagesInput = useMemo(() => missingPagesOpen && manifest ? { scene: manifest, build: buildState, shell: shellSettings, slabs: independentSlabs, items: placedItems, name: manifest.scope.projectId || manifest.scope.workspaceId } : null, [missingPagesOpen, manifest, buildState, shellSettings, independentSlabs, placedItems]);
  const serviceStudy=useMemo(()=>serviceRouteStudy(placedItems,serviceConnections,fixtureServiceObstacles(placedItems)),[placedItems,serviceConnections]);
  const clashInput = { walls: buildState.walls, ceilings: buildState.ceilings, items: placedItems, routes: serviceStudy.routes, shell, levelId: buildLevel };
  const clashes = useClashes(clashInput, toolbox === "framing" || stage === "framing");
  const routedStudyGeometry=useMemo(()=>({...pricedStudyGeometry,...(serviceConnections.length?{serviceLengths:serviceStudy.lengths}:{}),siteFence:displayedSite}),[pricedStudyGeometry,serviceStudy,serviceConnections.length,displayedSite]);
  const assemblyStudy=useAssemblyStudy(routedStudyGeometry,manifest?JSON.stringify(manifest.scope):null);
  const serviceEndpoints=placedItems.filter(p=>serviceEndpointKinds(p).includes(serviceKind));
  const reviewCount = manifest?.objects.filter(o => o.unresolvedIssues.length > 0).length ?? 0;
  const movements = undoTarget === "wall-move" ? activeWallMoves :
    undoTarget === "source" ? activeDraftState : null;
  const starterUndo=!projection?starterResetDestination(scopedStarterReset,currentStarter,"undo"):null;
  const starterRedo=!projection?starterResetDestination(scopedStarterReset,currentStarter,"redo"):null;
  const canUndo = undoTarget === "starter" ? !!starterUndo : undoTarget === "draw" ? !projection && (!!buildState.history.length || !!activeStart(buildState, buildLevel)) :
    undoTarget === "place" ? !!catalogue?.draft.history.length :
    undoTarget === "slab" ? !projection && !!slabHistory.past.length :
    undoTarget === "shell" ? !projection && !!shellHistoryDestination(shellHistory,"undo",hasHostedFloorItems) : !!movements?.past.length;
  const canRedo = undoTarget === "starter" ? !!starterRedo : undoTarget === "draw" ? !projection && !!buildState.future?.length :
    undoTarget === "place" ? !!catalogue?.draft.future?.length :
    undoTarget === "slab" ? !projection && !!slabHistory.future.length :
    undoTarget === "shell" ? !projection && !!shellHistoryDestination(shellHistory,"redo",hasHostedFloorItems) : !!movements?.future.length;

  function stepHistory(action: HistoryAction) {
    if (!manifest || (action === "undo" ? !canUndo : !canRedo)) return;
    setToolMessage("");
    if (undoTarget === "starter") {
      const next=action==="undo"?starterUndo:starterRedo;
      if(next)applyStarterDesign(next);
      return;
    }
    if (undoTarget === "draw") return onBuildAction({ kind: action });
    if (undoTarget === "place") return onItemAction({ kind: action });
    if (undoTarget === "shell") {
      setShellStore(current=>current?.scene===manifest?stepShellHistory(current,action,hasHostedFloorItems):current);
    } else if (undoTarget === "slab") {
      setSlabStore(current => current?.scene === manifest
        ? { scene: manifest, history: stepSlabHistory(current.history, action) }
        : current);
    } else if (undoTarget === "wall-move") {
      setWallMoveState(current => current?.scopeKey === scopeKey(manifest) ?
        (action === "undo" ? undoWallMove(current) : redoWallMove(current)) : current);
      setMoveError(null);
    } else {
      setDraftState(current => current?.scopeKey === scopeKey(manifest) ?
        (action === "undo" ? undoDraft(current) : redoDraft(current)) : current);
    }
  }

  const controlKeys = useRef<((event: KeyboardEvent) => void) | null>(null);
  controlKeys.current = event => {
    const target = event.target;
    if (!manifest || event.defaultPrevented ||
        (target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)))) return;
    if (event.key === "Escape") {
      event.preventDefault();
      deselectAll();
      return;
    }
    if (mode === "wall-move" && selected?.objectType === "wall" && selected.geometry &&
        !event.ctrlKey && !event.metaKey && !event.altKey) {
      const step = event.shiftKey ? 0.5 : 0.05;
      const offset = event.key === "ArrowUp" ? [0, -step] : event.key === "ArrowDown" ? [0, step] :
        event.key === "ArrowLeft" ? [-step, 0] : event.key === "ArrowRight" ? [step, 0] : null;
      if (offset) {
        event.preventDefault();
        handleMoveDelta(selected.objectId, offset[0], offset[1]);
        return;
      }
    }
    const action = historyShortcut(event);
    if (action) {
      event.preventDefault();
      stepHistory(action);
    }
  };
  useEffect(() => {
    const keyDown = (event: KeyboardEvent) => controlKeys.current?.(event);
    window.addEventListener("keydown", keyDown);
    return () => window.removeEventListener("keydown", keyDown);
  }, []);

  const canTeleport = sourceCommandsEnabled && !!manifest?.sourceSurfaces?.some(
    surface => surface.kind === "floor" && visibleIds.has(surface.objectId),
  );
  function toggleTeleport(enabled: boolean) {
    enterMode(enabled ? "teleport" : "inspect");
    setTeleportMode(enabled && canTeleport);
  }
  function reportHeadset(session: PcVrSessionReport) {
    if (pcVrSession.presenting && !session.presenting && teleportMode) toggleTeleport(false);
    setPcVrSession(session);
  }

  useEffect(() => {
    if (!canTeleport && teleportMode) setTeleportMode(false);
  }, [canTeleport, teleportMode]);

  const unresolved = allForLevel.some(object => object.unresolvedIssues.length > 0);
  const canMoveSelected = !!selected?.geometry && selected.objectType === "wall";
  const historyLabel = { draw: "draft geometry", place: "item placement", resize: "footprint resize",
    "wall-move": "wall position", source: "source study", slab: "independent slabs", starter: "starter house reset", shell: "roof and main slab" }[undoTarget];
  const hint = toolMessage || (
    mode === "place" && activeItem ? buildHint || itemGuide(activeItem) :
    mode === "draw" ? buildHint || buildGuide(buildState, buildLevel) :
    mode === "wall-move" ? "Select a source wall. Use the arrow keys or hold the headset grip to move it." :
    mode === "teleport" ? "In VR, point the trigger at a verified floor." :
    !buildLevel && levels.length > 1 ? "Choose a level to draw. Drag to orbit." :
    "Click an object to select; drag a draft object to move. Top 3D: drag empty space to pan.");
  const planKind = isStarter ? "Editable starter house" : isDemo ? "Example plan" : authenticatedSource ? "PlanReader workspace" : "Local scene";
  const cameraOptions: readonly [CameraView, string][] = [
    ["isometric", "3D"], ["walk", "Walk (Eye Level)"], ["plan", "Top 3D"], ["north", "Front"], ["east", "Side"],
  ];
  const levelCeilings = useMemo(
    () => manifest && buildLevel ? buildState.ceilings.filter(c => c.levelId === buildLevel && c.scopeKey === scopeKey(manifest)) : [],
    [manifest, buildLevel, buildState.ceilings],
  );
  const activeCeilingForPanel = useMemo(() => {
    if (!levelCeilings.length) return null;
    const fromDraft = draftSelection ? levelCeilings.find(c => c.proposalId === draftSelection) : undefined;
    if (fromDraft) return fromDraft;
    const fromSelect = selectedCeilingId ? levelCeilings.find(c => c.proposalId === selectedCeilingId) : undefined;
    return fromSelect ?? levelCeilings[0];
  }, [levelCeilings, draftSelection, selectedCeilingId]);
  const setbackCompliance = useMemo(
    () => checkLotSetbackCompliance(buildState.walls.filter(w => !buildLevel || w.levelId === buildLevel), displayedSite.bounds, DEFAULT_AU_SETBACKS),
    [buildState.walls, buildLevel, displayedSite.bounds],
  );
  function startBlankBlock(widthM?: number, depthM?: number) {
    const preset = AU_LOT_PRESETS.find(p => p.id === lotPresetId) ?? AU_LOT_PRESETS[1];
    const w = widthM ?? preset.widthM;
    const d = depthM ?? preset.depthM;
    finishLoad(startLoad(), blankBlockManifest(w, d), "scratch", { widthM: w, depthM: d });
  }
  const liveRoomSchedule = useMemo(
    () => (manifest && buildLevel ? computeRoomSchedule(buildState.walls, buildState.ceilings, buildLevel, scopeKey(manifest)) : []),
    [manifest, buildLevel, buildState.walls, buildState.ceilings],
  );
  const liveQtyPill = useMemo(
    () => (manifest && buildLevel ? computeLiveQuantityPill(buildState.walls, buildState.ceilings, buildLevel, scopeKey(manifest)) : null),
    [manifest, buildLevel, buildState.walls, buildState.ceilings],
  );
  const sunTelemetry = useMemo(() => computeSunPosition(sunHour), [sunHour]);

  function applyHouseTemplate(templateId: HouseTemplateId) {
    if (!manifest || !buildLevel) return;
    const lot = displayedSite.bounds;
    const ox = lot ? Math.round((lot.minX + 1.5) * 100) / 100 : 0;
    const oz = lot ? Math.round((lot.minZ + 6.0) * 100) / 100 : 0;
    const walls = instantiateHouseTemplate(templateId, {
      originX: ox,
      originZ: oz,
      heightM: buildSizes.wallHeightM,
      scopeKey: scopeKey(manifest),
      levelId: buildLevel,
    });
    onBuildAction({ kind: "add-room-box", walls });
    const tpl = AU_HOUSE_TEMPLATES.find(t => t.id === templateId);
    setToolMessage(`Placed ${tpl?.label ?? templateId} with automatic slab, room ceilings, floors & roof.`);
  }

  function quickAddRoom(widthM: number, depthM: number, external = true) {
    if (!manifest || !buildLevel) return;
    const lot = displayedSite.bounds;
    const baseX = lot ? Math.round((lot.minX + Math.max(1.5, (lot.maxX - lot.minX - widthM) / 2)) * 100) / 100 : 0;
    const baseZ = lot ? Math.round((lot.minZ + Math.min(6.0, Math.max(1.5, (lot.maxZ - lot.minZ - depthM) / 3))) * 100) / 100 : 0;
    const walls = createRectangularRoomWalls({
      x: baseX,
      z: baseZ,
      widthM,
      depthM,
      heightM: buildSizes.wallHeightM,
      scopeKey: scopeKey(manifest),
      levelId: buildLevel,
      external,
    });
    onBuildAction({ kind: "add-room-box", walls });
    setToolMessage(`Added ${widthM} × ${depthM} m ${external ? "exterior shell" : "room"} with automatic slab, floor, ceiling & roof.`);
  }

  async function syncLiveTakeoffQuote(silent = false) {
    if (!manifest) return;
    try {
      if (!silent) setLiveQuoteSync("Recalculating generic-rate quote…");
      const draftJson = saveVrReview(manifest, buildState, catalogue?.draft ?? null, savedSite, independentSlabs, shellSettings, serviceConnections);
      const wsId = manifest.scope.workspaceId || "local-draft";
      const res = await fetch(`/api/editor/workspaces/${encodeURIComponent(wsId)}/recalculate`, {
        method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: draftJson,
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const d = await res.json() as {
        subtotal_ex_gst?: number;
        gst_amount?: number;
        grand_total_inc_gst?: number;
        delta_inc_gst?: number;
        gst_pct?: number;
        priced_on_assumed_wall_height_mm?: number | null;
        lines?: Array<{ trade?: string; rate_key?: string; quantity?: number; unit?: string; unit_rate?: number; line_total?: number }>;
      };
      const tot = Number(d.grand_total_inc_gst ?? 0);
      const del = Number(d.delta_inc_gst ?? 0);
      const sign = del >= 0 ? "+" : "";
      setLiveQuoteData({
        subtotal_ex_gst: Number(d.subtotal_ex_gst ?? 0),
        gst_amount: Number(d.gst_amount ?? 0),
        grand_total_inc_gst: tot,
        delta_inc_gst: del,
        lines: Array.isArray(d.lines) ? localLines(d.lines) : [],
        tax_percent: Number(d.gst_pct ?? region().taxPercent),
      });
      const deltaStr = Math.abs(del) >= 0.01 ? ` (${sign}$${del.toLocaleString("en-AU", { minimumFractionDigits: 2, maximumFractionDigits: 2 })})` : "";
      setLiveQuoteSync(`Live Quote: $${tot.toLocaleString("en-AU", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} inc GST${deltaStr}${d.priced_on_assumed_wall_height_mm ? ` · walls assumed ${d.priced_on_assumed_wall_height_mm.toLocaleString("en-AU")} mm` : ""}`);
    } catch {
      if (!silent) setLiveQuoteSync("Live server quote sync unavailable.");
    }
  }

  // Auto-sync live generic-rate costing whenever a workspace loads or geometry/items change
  const autoCostRef = useRef<() => void>(() => {});
  autoCostRef.current = () => { void syncLiveTakeoffQuote(true); };
  useEffect(() => {
    if (!manifest || (!buildState.walls.length && !buildState.ceilings.length)) return;
    const timer = window.setTimeout(() => autoCostRef.current(), 650);
    return () => window.clearTimeout(timer);
  }, [manifest, buildState.walls, buildState.ceilings, placedItems.length]);

  async function saveDraftToServer() {
    if (!manifest || !authenticatedSource) return;
    try {
      setLiveQuoteSync("Saving revision to server…");
      const draftJson = saveVrReview(manifest, buildState, catalogue?.draft ?? null, savedSite, independentSlabs, shellSettings, serviceConnections);
      const res = await fetch(`/api/editor/workspaces/${encodeURIComponent(manifest.scope.workspaceId)}/save`, {
        method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: draftJson,
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const d = await res.json() as { revision_id?: string };
      setLiveQuoteSync(`Saved revision ${d.revision_id ?? "ok"}`);
      setSavedRevisionAt(new Date().toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" }));
      setUnsavedEdits(false);
      setAutosaveRecovery(null);
      try { localStorage.removeItem(`planreader-vr-autosave:${manifest.scope.workspaceId || scopeKey(manifest)}`); } catch {}
    } catch {
      setLiveQuoteSync("Server save unavailable.");
    }
  }

  function exportCommercialProposalPdf() {
    if (!manifest) return;
    const canvas = document.querySelector(".scene-canvas canvas") as HTMLCanvasElement | null;
    let snapshotDataUrl: string | null = null;
    try { snapshotDataUrl = canvas ? canvas.toDataURL("image/png") : null; } catch {}
    const scope = scopeKey(manifest);
    const levelRooms = buildState.ceilings.filter(c => c.scopeKey === scope && (!buildLevel || c.levelId === buildLevel));
    const rooms = levelRooms.map((c, idx) => ({
      label: liveRoomSchedule[idx]?.label || `Room ${idx + 1}`,
      areaM2: liveRoomSchedule[idx]?.areaM2 ?? 0,
      perimeterM: liveRoomSchedule[idx]?.perimeterM ?? 0,
      heightM: c.heightM,
      floorFinish: c.previewFloorFinish ?? "Standard",
      junction: c.junction ?? "cove",
    }));
    const html = sayPage(buildCommercialProposalHtml({
      builderName: builderName.trim() || "PlanReader Builder",
      builderAbn: builderAbn.trim() || undefined,
      clientName: clientNameInput.trim() || "Valued Client",
      clientEmail: clientEmailInput.trim() || undefined,
      projectName: manifest.scope.projectId || manifest.scope.workspaceId,
      workspaceId: manifest.scope.workspaceId,
      revisionId: manifest.scope.revisionId,
      windClass,
      complianceSummary: auCompliance ? `AS 4055 ${windClass} · ${auCompliance.summary.pass} pass, ${auCompliance.summary.warn} warn, ${auCompliance.summary.fail} fail` : undefined,
      notes: proposalNotes.trim() || undefined,
      approvalId: clientApproval?.id ?? null,
      approvedAt: clientApproval?.at ?? null,
      snapshotDataUrl,
      subtotalExGst: liveQuoteData?.subtotal_ex_gst ?? 0,
      gstAmount: liveQuoteData?.gst_amount ?? 0,
      grandTotalIncGst: liveQuoteData?.grand_total_inc_gst ?? 0,
      deltaIncGst: liveQuoteData?.delta_inc_gst ?? 0,
      lines: liveQuoteData?.lines ?? [],
      taxPercent: liveQuoteData?.tax_percent,
      rooms,
    }));
    const win = window.open("", "_blank", "noopener,noreferrer");
    if (win) {
      win.document.write(html);
      win.document.close();
      win.focus();
      setTimeout(() => { try { win.print(); } catch {} }, 350);
    } else {
      const blob = new Blob([html], { type: "text/html;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${(manifest.scope.workspaceId || "proposal").replace(/[^a-z0-9-_]/gi, "_")}_client_proposal.html`;
      a.click();
      URL.revokeObjectURL(url);
    }
    setToolMessage("Generated print-ready Client Proposal & Cost Schedule.");
  }

  async function recordClientSignOff() {
    if (!manifest) return;
    const wsId = manifest.scope.workspaceId || "local-draft";
    try {
      const res = await fetch(`/api/editor/workspaces/${encodeURIComponent(wsId)}/signoff`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({
          builderName: builderName.trim() || "PlanReader Builder",
          builderAbn: builderAbn.trim(),
          clientName: clientNameInput.trim() || "Client",
          clientEmail: clientEmailInput.trim(),
          notes: proposalNotes.trim(),
          grandTotalIncGst: liveQuoteData?.grand_total_inc_gst ?? 0,
          revisionId: manifest.scope.revisionId,
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const d = await res.json() as { approval_id?: string; recorded_at?: string };
      const id = d.approval_id || `APR-${wsId.toUpperCase()}`;
      const at = d.recorded_at || new Date().toISOString();
      setClientApproval({ id, at });
      setToolMessage(`Client sign-off recorded (${id}).`);
    } catch {
      setToolMessage("Unable to record sign-off on server.");
    }
  }

  async function publishToJobHub() {
    if (!manifest) return;
    const wsId = manifest.scope.workspaceId || "local-draft";
    try {
      const draftJson = saveVrReview(manifest, buildState, catalogue?.draft ?? null, savedSite, independentSlabs, shellSettings, serviceConnections);
      const res = await fetch(`/api/editor/workspaces/${encodeURIComponent(wsId)}/publish-jobhub`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({
          builderName: builderName.trim() || "PlanReader Builder",
          clientName: clientNameInput.trim() || "Client",
          draft: JSON.parse(draftJson),
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const d = await res.json() as { job_id?: string };
      const jid = d.job_id || `JH-${wsId.toUpperCase()}`;
      setJobhubPublishedId(jid);
      setToolMessage(`Published live design & 17-trade take-off to JobHub (${jid}).`);
    } catch {
      setToolMessage("Unable to publish to JobHub on server.");
    }
  }

  async function loadWorkspaceRevisions() {
    if (!manifest) return;
    const wsId = manifest.scope.workspaceId || "local-draft";
    try {
      const res = await fetch(`/api/editor/workspaces/${encodeURIComponent(wsId)}/revisions`, { headers: { Accept: "application/json" } });
      if (!res.ok) return;
      const d = await res.json() as {
        revisions?: Array<{ revision_id: string; saved_at: string; walls: number; ceilings: number; items: number }>;
        signoffs?: Array<{ approval_id: string; recorded_at: string; client_name: string; builder_name: string; grand_total_inc_gst: number; notes?: string }>;
      };
      setServerRevisions(Array.isArray(d.revisions) ? d.revisions : []);
      setServerSignoffs(Array.isArray(d.signoffs) ? d.signoffs : []);
    } catch {}
  }

  async function restoreServerRevision(revId: string) {
    if (!manifest) return;
    const wsId = manifest.scope.workspaceId || "local-draft";
    try {
      const res = await fetch(`/api/editor/workspaces/${encodeURIComponent(wsId)}/revisions/${encodeURIComponent(revId)}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json() as { geometry?: { walls?: BuildState["walls"]; ceilings?: BuildState["ceilings"] } };
      if (Array.isArray(data.geometry?.walls) && Array.isArray(data.geometry?.ceilings)) {
        setPlaced(prev => (prev ? { ...prev, build: { ...prev.build, walls: data.geometry!.walls!, ceilings: data.geometry!.ceilings! } } : prev));
        setToolMessage(`Restored saved revision ${revId}.`);
      }
    } catch {
      setToolMessage(`Could not restore revision ${revId}.`);
    }
  }

  useEffect(() => {
    if (voiceActive && voiceRoomRef.current) {
      void voiceRoomRef.current.syncPeers(coPresencePeers.map(p => p.peerId));
    }
  }, [voiceActive, coPresencePeers]);
  useEffect(() => {
    if (!coPresenceJoined && voiceRoomRef.current) {
      voiceRoomRef.current.stop();
      voiceRoomRef.current = null;
      setVoiceActive(false);
      setVoiceMuted(false);
      setVoiceStatus("");
    }
  }, [coPresenceJoined]);
  useEffect(() => () => { voiceRoomRef.current?.stop(); }, []);
  async function toggleVrVoiceChat() {
    if (voiceActive) {
      voiceRoomRef.current?.stop();
      voiceRoomRef.current = null;
      setVoiceActive(false);
      setVoiceMuted(false);
      setVoiceStatus("Voice disconnected.");
      return;
    }
    const roomCode = sanitizeRoomCode(coPresenceRoomInput || manifest?.scope.workspaceId || "HOUSE1");
    const vrVoice = new WebRtcVoiceRoom(roomCode, coPresencePeerId);
    try {
      const ok = await vrVoice.start(coPresencePeers.map(p => p.peerId));
      if (!ok) { setVoiceStatus("Microphone / WebRTC unavailable on this browser."); return; }
      voiceRoomRef.current = vrVoice;
      setVoiceActive(true);
      setVoiceMuted(false);
      setVoiceStatus("Voice live · talking in " + roomCode);
    } catch {
      setVoiceStatus("Microphone permission denied.");
    }
  }
  function applyAuSwatch(swatch: FinishSwatch) {
    setAuSelections(prev => ({ ...prev, [swatch.category]: swatch }));
    if (swatch.category === "roof") {
      const nextMats = {
        ...(shellSettings.roofOptions?.materials ?? {}),
        skin: { color: swatch.colorInt, material: "steel" as const },
        fascia: { color: swatch.colorInt, material: "steel" as const },
        gutter: { color: swatch.colorInt, material: "steel" as const },
        ridge: { color: swatch.colorInt, material: "steel" as const },
        bargeboard: { color: swatch.colorInt, material: "steel" as const },
      };
      editShellSettings({
        ...shellSettings,
        roofOptions: {
          overhangM: 0.45,
          fasciaM: 0.18,
          gutterWidthM: 0.12,
          gutterDepthM: 0.12,
          ...(shellSettings.roofOptions ?? {}),
          materials: nextMats,
        },
      });
      setToolMessage(`Applied Colorbond ${swatch.label} to roof, fascia & gutters.`);
    } else if (swatch.category === "floor" && swatch.floorHint && manifest) {
      onBuildAction({ kind: "batch-room-properties", ceilingIds: [], allRooms: true, floorFinish: swatch.floorHint });
      setToolMessage(`Applied ${swatch.brand} ${swatch.label} flooring across house.`);
    } else {
      setToolMessage(`Selected ${swatch.brand} ${swatch.label} (${swatch.deltaAud > 0 ? `+$${swatch.deltaAud}` : "Included"}).`);
    }
  }
  function exportSelectionsSchedulePdf() {
    if (!manifest) return;
    const canvas = document.querySelector(".scene-canvas canvas") as HTMLCanvasElement | null;
    let snapshotDataUrl: string | null = null;
    try { snapshotDataUrl = canvas ? canvas.toDataURL("image/png") : null; } catch {}
    const html = buildSelectionsScheduleHtml({
      builderName: builderName.trim() || "PlanReader Builder",
      clientName: clientNameInput.trim() || "Valued Client",
      projectName: manifest.scope.projectId || manifest.scope.workspaceId,
      workspaceId: manifest.scope.workspaceId,
      selections: auSelections,
      baseTotalIncGst: liveQuoteData?.grand_total_inc_gst ?? 0,
      snapshotDataUrl,
    });
    const win = window.open("", "_blank", "noopener,noreferrer");
    if (win) {
      win.document.write(html);
      win.document.close();
      win.focus();
      setTimeout(() => { try { win.print(); } catch {} }, 350);
    } else {
      const blob = new Blob([html], { type: "text/html;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${(manifest.scope.workspaceId || "selections").replace(/[^a-z0-9-_]/gi, "_")}_selections_schedule.html`;
      a.click();
      URL.revokeObjectURL(url);
    }
    setToolMessage("Generated printable Client Colour & Selections Schedule PDF.");
  }

  function exportTradeBoqCsv() {
    if (!manifest || !liveQuoteData) return;
    const csv = buildTradeBoqCsv(
      manifest.scope.projectId || manifest.scope.workspaceId,
      liveQuoteData.lines,
      liveQuoteData.subtotal_ex_gst,
      liveQuoteData.gst_amount,
      liveQuoteData.grand_total_inc_gst,
      liveQuoteData.tax_percent,
    );
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${(manifest.scope.workspaceId || "boq").replace(/[^a-z0-9-_]/gi, "_")}_trade_boq.csv`;
    a.click();
    URL.revokeObjectURL(url);
    setToolMessage("Exported live trade Bill of Quantities (CSV).");
  }

  function teleportToRoomIndex(idx: number) {
    if (!manifest) return;
    const scope = scopeKey(manifest);
    const levelRooms = buildState.ceilings.filter(c => c.scopeKey === scope && (!buildLevel || c.levelId === buildLevel));
    const room = levelRooms[idx % Math.max(1, levelRooms.length)];
    if (!room) return;
    const pts = room.polygon && room.polygon.length >= 3 ? room.polygon : [room.start, room.end];
    const cx = pts.reduce((a, p) => a + p[0], 0) / pts.length;
    const cz = pts.reduce((a, p) => a + p[1], 0) / pts.length;
    setPlanPreview(false);
    requestCamera("walk", "scene", [cx, 1.65, cz]);
  }

  async function generateVariationOrder() {
    if (!manifest || !authenticatedSource) return;
    try {
      setLiveQuoteSync("Generating Variation Order…");
      const draftJson = saveVrReview(manifest, buildState, catalogue?.draft ?? null, savedSite, independentSlabs, shellSettings, serviceConnections);
      const res = await fetch(`/api/editor/workspaces/${encodeURIComponent(manifest.scope.workspaceId)}/variation`, {
        method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ project_name: manifest.scope.projectId, draft: JSON.parse(draftJson) }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const d = await res.json() as { variation_order?: { variation_number?: string; delta_inc_gst_aud?: number } };
      const vo = d.variation_order;
      const blob = new Blob([JSON.stringify(d, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `${vo?.variation_number ?? "variation-order"}.json`;
      a.click();
      URL.revokeObjectURL(a.href);
      const del = Number(vo?.delta_inc_gst_aud ?? 0);
      setLiveQuoteSync(`${vo?.variation_number ?? "VO"} exported (${del >= 0 ? "+" : ""}$${del.toLocaleString("en-AU", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} Inc GST)`);
    } catch {
      setLiveQuoteSync("Variation Order export unavailable.");
    }
  }

  function export2dFloorPlanSvg() {
    if (!manifest || !buildLevel) return;
    const svg = sayDrawing(buildDimensionedFloorPlanSvg({
      projectName: manifest.scope.projectId || "PlanReader 3D",
      levelLabel: buildLevel,
      walls: buildState.walls,
      ceilings: buildState.ceilings,
      levelId: buildLevel,
      scopeKey: scopeKey(manifest),
      siteBounds: displayedSite.bounds,
    }));
    const blob = new Blob([svg], { type: "image/svg+xml;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${(manifest.scope.workspaceId || "planreader").replace(/[^a-z0-9-_]/gi, "_")}_2d_plan.svg`;
    a.click();
    URL.revokeObjectURL(a.href);
    setToolMessage("Exported printable dimensioned 2D architectural floor plan SVG.");
  }

  function exportViewportSnapshotPng() {
    const canvas = document.querySelector<HTMLCanvasElement>(".viewport canvas");
    if (!canvas) { setToolMessage("3D canvas not ready for snapshot."); return; }
    try {
      const out = document.createElement("canvas");
      out.width = canvas.width;
      out.height = canvas.height + 44;
      const ctx = out.getContext("2d");
      if (!ctx) return;
      ctx.fillStyle = "#0f172a";
      ctx.fillRect(0, 0, out.width, out.height);
      ctx.drawImage(canvas, 0, 0);
      ctx.fillStyle = "#f8fafc";
      ctx.font = "600 15px Segoe UI, sans-serif";
      const title = `${manifest?.scope.projectId ?? "PlanReader 3D"} · ${buildState.walls.length} walls · ${new Date().toLocaleDateString(locale())}`;
      ctx.fillText(title, 16, canvas.height + 28);
      const a = document.createElement("a");
      a.href = out.toDataURL("image/png");
      a.download = `${(manifest?.scope.workspaceId ?? "planreader-3d").replace(/[^a-z0-9-_]/gi, "_")}_snapshot.png`;
      a.click();
      setToolMessage("Exported branded 3D PNG snapshot.");
    } catch {
      setToolMessage("Snapshot export failed.");
    }
  }

  return <div className="app-shell">
    <header className="app-header">
      <h1><a href="/dashboard" style={{ color: "inherit", textDecoration: "none" }} title="Back to Builder Pipeline Dashboard">PlanReader 3D &amp; VR</a>{clientMode ? " · Client Walkthrough" : ""}</h1>
      <div className="project-actions">
        <a href="/dashboard" style={{ color: "#99f6e4", fontSize: "12px", fontWeight: 600, textDecoration: "none", padding: "5px 9px", border: "1px solid #2b4c57", borderRadius: "6px" }}>Dashboard</a>
        {manifest && <span className="header-state" data-source-key={scopeKey(manifest)} data-draft-walls={buildState.walls.length} data-placed-items={placedItems.length} title="Presentation assets: Poly Haven (CC0) and PlanReader">{planKind}</span>}
        {liveQtyPill && liveQtyPill.wallsCount > 0 && <span className="perf-hud-pill" title="Live local geometry summary & GPU tier">{liveQtyPill.summaryText} · {QUALITY_PRESETS[qualityTier].label}</span>}
        {liveQuoteSync && (
          <button
            type="button"
            className="live-quote-pill"
            data-live-quote="true"
            aria-expanded={costDrawerOpen}
            title="Click to inspect live generic-rate trade costing breakdown"
            onClick={() => setCostDrawerOpen(v => !v)}
          >
            {liveQuoteSync} {costDrawerOpen ? "▴" : "▾"}
          </button>
        )}
        {manifest && (
          <button
            type="button"
            aria-expanded={auFinishesOpen}
            onClick={() => setAuFinishesOpen(v => !v)}
            style={{
              background: auFinishesOpen ? "#0f766e" : undefined,
              color: auFinishesOpen ? "#f0fdfa" : undefined,
              borderColor: auFinishesOpen ? "#2dd4bf" : undefined,
            }}
            title="1-click Australian Colorbond, Dulux, flooring, cabinetry & stone benchtop finishes + Client Selections Schedule PDF"
          >
            AU Finishes{computeSelectionDeltaAud(auSelections) > 0 ? ` (+$${computeSelectionDeltaAud(auSelections).toLocaleString("en-AU")})` : ""}
          </button>
        )}
        {manifest && (
          <button
            type="button"
            aria-expanded={roomsBulkOpen}
            onClick={() => setRoomsBulkOpen(v => !v)}
            style={{
              background: roomsBulkOpen ? "#4338ca" : undefined,
              color: roomsBulkOpen ? "#eef2ff" : undefined,
              borderColor: roomsBulkOpen ? "#818cf8" : undefined,
            }}
            title="Select 1 room, multiple rooms, or the entire internal area to change wall paint, flooring, ceiling height, and cornice/square-set all at once"
          >
            Rooms &amp; Bulk
          </button>
        )}
        {manifest && (
          <button
            type="button"
            aria-expanded={coPresenceDrawerOpen}
            onClick={() => setCoPresenceDrawerOpen(v => !v)}
            style={{
              background: coPresenceJoined ? "#065f46" : undefined,
              color: coPresenceJoined ? "#ecfdf5" : undefined,
              borderColor: coPresenceJoined ? "#10b981" : undefined,
            }}
            title="Link 2 or more Quest 3 headsets / desktops into the same VR house with QR code & live voice chat"
          >
            {coPresenceJoined
              ? `● Multi-VR (${Math.max(1, coPresencePeers.length)})${voiceActive ? " 🎙" : ""}`
              : "Multi-VR"}
          </button>
        )}
        {manifest && (
          <button
            type="button"
            aria-expanded={proposalDrawerOpen}
            onClick={() => setProposalDrawerOpen(v => !v)}
            style={{
              background: clientApproval ? "#065f46" : proposalDrawerOpen ? "#0369a1" : undefined,
              color: clientApproval || proposalDrawerOpen ? "#f0f9ff" : undefined,
              borderColor: clientApproval ? "#10b981" : proposalDrawerOpen ? "#38bdf8" : undefined,
            }}
            title="Generate print-ready Client Proposal PDF, record Client Sign-Off & Send to JobHub"
          >
            {clientApproval ? `✓ Approved` : "Proposal"}
          </button>
        )}
        {manifest && unsavedEdits && <span className="pill review" title="Press Ctrl+S or Save Revision to save to server" style={{ whiteSpace: "nowrap" }}>● Unsaved</span>}
        {manifest && !unsavedEdits && savedRevisionAt && <span className="pill verified" style={{ whiteSpace: "nowrap" }}>✓ Saved</span>}
        {manifest && <button type="button" aria-pressed={clientMode} onClick={() => setClientMode(v => !v)}>{clientMode ? "Estimator" : "Client Tour"}</button>}
        {!clientMode && availableWorkspaces.length > 0 && (
          <select
            aria-label="Switch published residential project"
            value={availableWorkspaces.includes(manifest?.scope.workspaceId ?? "") ? manifest!.scope.workspaceId : ""}
            onChange={e => {
              const slug = e.currentTarget.value;
              if (slug) {
                window.location.href = `${window.location.pathname}?workspace=${encodeURIComponent(slug)}`;
              }
            }}
          >
            <option value="">Switch plan…</option>
            {availableWorkspaces.map(ws => <option key={ws} value={ws}>{ws.toUpperCase()}</option>)}
          </select>
        )}
        <div style={{ position: "relative", display: "inline-block", flexShrink: 0 }}>
          <button type="button" aria-expanded={fileMenuOpen} onClick={() => setFileMenuOpen(v => !v)}>File &amp; Export ▾</button>
          {fileMenuOpen && (
            <div style={{ position: "fixed", right: "14px", top: "52px", zIndex: 90, minWidth: "220px", background: "#0f1d26", border: "1px solid #3b5866", borderRadius: "8px", padding: "6px", display: "flex", flexDirection: "column", gap: "4px", boxShadow: "0 12px 32px rgba(0,0,0,0.45)" }}>
              {manifest && authenticatedSource && !clientMode && <button type="button" onClick={() => { setFileMenuOpen(false); void saveDraftToServer(); }}>Save Revision (Ctrl+S)</button>}
              {manifest && authenticatedSource && !clientMode && <button type="button" onClick={() => { setFileMenuOpen(false); setRevisionsOpen(true); void loadWorkspaceRevisions(); }}>Revisions &amp; Approvals</button>}
              {manifest && <button type="button" onClick={() => { setFileMenuOpen(false); void syncLiveTakeoffQuote(false); }}>Recalculate Live Quote</button>}
              {manifest && authenticatedSource && !clientMode && <button type="button" onClick={() => { setFileMenuOpen(false); void generateVariationOrder(); }}>Export Variation Order</button>}
              {manifest && !clientMode && <button type="button" onClick={() => { setFileMenuOpen(false); setMissingPagesOpen(true); }}>Missing plan pages…</button>}
              {manifest && <button type="button" onClick={() => { setFileMenuOpen(false); export2dFloorPlanSvg(); }}>Export 2D Plan SVG</button>}
              {manifest && <button type="button" onClick={() => { setFileMenuOpen(false); exportViewportSnapshotPng(); }}>Export 3D Snapshot PNG</button>}
              {manifest && <button type="button" onClick={() => { setFileMenuOpen(false); exportSelectionsSchedulePdf(); }}>Export Selections Schedule PDF</button>}
              {!clientMode && <button type="button" onClick={() => { setFileMenuOpen(false); startBlankBlock(); }}>+ New Blank Block</button>}
              {!clientMode && <button type="button" onClick={() => { setFileMenuOpen(false); planFile.current?.click(); }}>Open Scene JSON…</button>}
            </div>
          )}
        </div>
        {manifest && <button type="button" aria-pressed={helpOpen} onClick={() => setHelpOpen(v => !v)} title="Keyboard shortcuts & VR controls (?)">?</button>}
        <input ref={planFile} type="file" accept="application/json,.json" hidden
          onChange={event => { void importManifest(event.currentTarget.files?.[0]); event.currentTarget.value = ""; }} />
      </div>
    </header>
    {lightsOpen && manifest && <LightsPanel workspaceId={manifest.scope.workspaceId} sourceKey={scopeKey(manifest)} sourceLevels={sourceLevels} level={buildLevel ?? ""} build={buildState} draft={catalogue?.draft ?? emptyItemDraft(scopeKey(manifest))} placed={placedItems} onApply={changeCeilingLights} onClose={() => setLightsOpen(false)} />}
    {missingPagesInput && <MissingPagesPanel input={missingPagesInput} onClose={() => setMissingPagesOpen(false)} />}
    {busy && <p className="load-message" role="status">Opening scene…</p>}
    {error && <p className="load-message error" role="alert">{error}</p>}
    {autosaveRecovery && !unsavedEdits && manifest && (
      <div className="quick-preset-row" style={{ padding: "6px 14px", background: "#422006", color: "#fef3c7", borderBottom: "1px solid #d97706", alignItems: "center", justifyContent: "space-between" }} role="status">
        <span><strong>Autosave found ({autosaveRecovery.savedAt}):</strong> You have unsaved local edits from your previous session on {manifest.scope.workspaceId}.</span>
        <div className="quick-preset-row" style={{ margin: 0 }}>
          <button type="button" style={{ background: "#d97706", color: "#fff" }} onClick={() => {
            setPlaced(prev => (prev ? { ...prev, build: { ...prev.build, walls: autosaveRecovery.walls, ceilings: autosaveRecovery.ceilings } } : prev));
            setAutosaveRecovery(null);
            setUnsavedEdits(true);
            setToolMessage("Restored autosaved local edits.");
          }}>Restore Edits</button>
          <button type="button" onClick={() => {
            setAutosaveRecovery(null);
            try { localStorage.removeItem(`planreader-vr-autosave:${manifest.scope.workspaceId || scopeKey(manifest)}`); } catch {}
          }}>Dismiss</button>
        </div>
      </div>
    )}
    {proposalDrawerOpen && manifest && (
      <section className="live-cost-drawer" aria-label="Client proposal and sign-off panel" style={{ borderColor: "#38bdf8" }}>
        <div className="live-cost-drawer-head">
          <div>
            <strong>Client Proposal PDF &amp; Sign-Off</strong>
            <span className="muted"> · Generate a branded PDF proposal with live 3D render, room schedule, 17-trade AUD estimate &amp; GST, and record client sign-off.</span>
          </div>
          <button type="button" onClick={() => setProposalDrawerOpen(false)}>Close ✕</button>
        </div>
        <div className="quick-preset-row" style={{ marginTop: "8px", flexWrap: "wrap", gap: "8px", alignItems: "flex-end" }}>
          <label>Builder Name<input type="text" value={builderName} onChange={e => setBuilderName(e.currentTarget.value)} style={{ width: "160px" }} /></label>
          <label>ABN<input type="text" placeholder={inAustralia() ? "12 345 678 901" : ""} value={builderAbn} onChange={e => setBuilderAbn(e.currentTarget.value)} style={{ width: "130px" }} /></label>
          <label>Client Name<input type="text" placeholder="e.g. Jane &amp; John Smith" value={clientNameInput} onChange={e => setClientNameInput(e.currentTarget.value)} style={{ width: "160px" }} /></label>
          <label>Client Email<input type="email" placeholder="client@email.com" value={clientEmailInput} onChange={e => setClientEmailInput(e.currentTarget.value)} style={{ width: "170px" }} /></label>
          <label>Proposal Notes<input type="text" placeholder="Raked ceilings, square set, etc." value={proposalNotes} onChange={e => setProposalNotes(e.currentTarget.value)} style={{ width: "220px" }} /></label>
          <button type="button" style={{ background: "#0284c7", color: "#fff" }} onClick={exportCommercialProposalPdf}>Print / Save PDF Proposal</button>
          <button type="button" style={{ background: "#059669", color: "#fff" }} onClick={() => void recordClientSignOff()}>Record Client Sign-Off</button>
          <button type="button" style={{ background: "#2563eb", color: "#fff" }} onClick={() => void publishToJobHub()}>Send to JobHub</button>
        </div>
        {clientApproval && (
          <p style={{ marginTop: "6px", color: "#6ee7b7", fontWeight: 600 }}>✓ Client approval recorded on server: {clientApproval.id} ({clientApproval.at})</p>
        )}
        {jobhubPublishedId && (
          <p style={{ marginTop: "4px", color: "#93c5fd", fontWeight: 600 }}>✓ Published to JobHub: {jobhubPublishedId} (ready for scheduling)</p>
        )}
      </section>
    )}

    {revisionsOpen && manifest && (
      <section className="live-cost-drawer" aria-label="Saved revisions and client approvals" style={{ borderColor: "#a78bfa" }}>
        <div className="live-cost-drawer-head">
          <div>
            <strong>Saved Revisions &amp; Client Sign-Offs</strong>
            <span className="muted"> · {serverRevisions.length} saved revisions · {serverSignoffs.length} recorded client approvals</span>
          </div>
          <div className="quick-preset-row" style={{ margin: 0 }}>
            <button type="button" onClick={() => void loadWorkspaceRevisions()}>Refresh</button>
            <button type="button" onClick={() => setRevisionsOpen(false)}>Close ✕</button>
          </div>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: "12px", marginTop: "8px", fontSize: "12px" }}>
          <div>
            <strong>Saved Revisions</strong>
            {serverRevisions.length === 0 ? <p className="muted">No saved revisions yet — click Save Revision (Ctrl+S) to snapshot your work.</p> : (
              <div style={{ maxHeight: "140px", overflowY: "auto", marginTop: "4px" }}>
                {serverRevisions.map(r => (
                  <div key={r.revision_id} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "4px 0", borderBottom: "1px solid #1e313c" }}>
                    <span><code>{r.revision_id}</code> · {r.saved_at} · {r.walls}w / {r.ceilings}r</span>
                    <button type="button" style={{ padding: "2px 8px", fontSize: "11px" }} onClick={() => void restoreServerRevision(r.revision_id)}>Restore</button>
                  </div>
                ))}
              </div>
            )}
          </div>
          <div>
            <strong>Recorded Client Sign-Offs</strong>
            {serverSignoffs.length === 0 ? <p className="muted">No client sign-offs recorded yet — use Proposal &amp; Sign-Off to capture approval.</p> : (
              <div style={{ maxHeight: "140px", overflowY: "auto", marginTop: "4px" }}>
                {serverSignoffs.map(s => (
                  <div key={s.approval_id} style={{ padding: "4px 0", borderBottom: "1px solid #1e313c" }}>
                    <strong style={{ color: "#6ee7b7" }}>{s.approval_id}</strong> · {s.client_name || "Client"} · ${Number(s.grand_total_inc_gst || 0).toLocaleString("en-AU", { minimumFractionDigits: 2 })} inc GST · <span className="muted">{s.recorded_at}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </section>
    )}
    {clientMode && manifest && liveRoomSchedule.length > 0 && (
      <div className="quick-preset-row" style={{ padding: "8px 14px", background: "#0f172a", color: "#f8fafc", alignItems: "center", justifyContent: "space-between" }} aria-label="Client walkthrough presentation bar">
        <span><strong>Client Walkthrough:</strong> {liveRoomSchedule[tourRoomIdx % liveRoomSchedule.length].label} ({liveRoomSchedule[tourRoomIdx % liveRoomSchedule.length].areaM2.toFixed(1)} m²)</span>
        <div className="quick-preset-row" style={{ margin: 0 }}>
          <button type="button" onClick={() => { const next = (tourRoomIdx - 1 + liveRoomSchedule.length) % liveRoomSchedule.length; setTourRoomIdx(next); teleportToRoomIndex(next); }}>◀ Prev Room</button>
          <button type="button" onClick={() => { const next = (tourRoomIdx + 1) % liveRoomSchedule.length; setTourRoomIdx(next); teleportToRoomIndex(next); }}>Next Room ▶</button>
          <button type="button" onClick={() => teleportToRoomIndex(tourRoomIdx)}>Step Inside Room</button>
          {([8.5, 12.0, 17.0] as const).map((hr, idx) => <button key={hr} type="button" onClick={() => setSunHour(hr)}>{["Morning", "Noon", "Golden Hr"][idx]}</button>)}
          {AU_STYLE_PALETTES.slice(0, 2).map(pal => <button key={pal.id} type="button" onClick={() => editDisplayedFence({ ...displayedSite.fence, color: pal.fenceColour })}>{pal.label}</button>)}
        </div>
      </div>
    )}
    {costDrawerOpen && liveQuoteData && (
      <section className="live-cost-drawer" aria-label="Live generic-rate trade estimate">
        <div className="live-cost-drawer-head">
          <div>
            <strong>Live Generic-Rate Trade Estimate (AUD)</strong>
            <span className="muted"> · {liveQuoteData.lines.length} active trade lines · Updates automatically as you edit</span>
          </div>
          <div className="live-cost-drawer-totals">
            <span>Ex GST: <strong>${liveQuoteData.subtotal_ex_gst.toLocaleString("en-AU", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</strong></span>
            <span>GST ({liveQuoteData.tax_percent}%): <strong>${liveQuoteData.gst_amount.toLocaleString("en-AU", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</strong></span>
            <span className="grand-pill">Inc GST: <strong>${liveQuoteData.grand_total_inc_gst.toLocaleString("en-AU", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</strong></span>
            <button type="button" onClick={exportTradeBoqCsv}>Export CSV BOQ</button>
            <button type="button" onClick={() => { setCostDrawerOpen(false); setProposalDrawerOpen(true); }}>Proposal PDF</button>
            <button type="button" onClick={() => setCostDrawerOpen(false)}>Close</button>
          </div>
        </div>
        <div className="live-cost-table-wrap">
          <table className="live-cost-table">
            <thead><tr><th>Trade</th><th>Qty</th><th>Unit</th><th>Generic Rate</th><th>Total (ex GST)</th></tr></thead>
            <tbody>
              {liveQuoteData.lines.map((ln, i) => (
                <tr key={ln.rate_key ?? i}>
                  <td>{ln.trade ?? ln.rate_key}</td>
                  <td>{Number(ln.quantity ?? 0).toFixed(2)}</td>
                  <td>{ln.unit ?? ""}</td>
                  <td>${Number(ln.unit_rate ?? 0).toFixed(2)}</td>
                  <td><strong>${Number(ln.line_total ?? 0).toLocaleString("en-AU", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</strong></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    )}
    {auFinishesOpen && manifest && (
      <section className="live-cost-drawer" aria-label="Australian Finish Swatch Bar" style={{ borderColor: "#2dd4bf" }}>
        <div className="live-cost-drawer-head">
          <div>
            <strong>Australian Finish Swatch Bar &amp; Selections Schedule</strong>
            <span className="muted"> · 1-click Colorbond, Dulux, flooring, cabinetry &amp; stone benchtop presets · Upgrade Delta: <strong>+${computeSelectionDeltaAud(auSelections).toLocaleString("en-AU")} ex GST</strong></span>
          </div>
          <div className="quick-preset-row" style={{ margin: 0 }}>
            <button type="button" style={{ background: "#0f766e", color: "#fff" }} onClick={exportSelectionsSchedulePdf}>Print / Save Selections Schedule PDF</button>
            <button type="button" onClick={() => setAuFinishesOpen(false)}>Close ✕</button>
          </div>
        </div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "10px", marginTop: "8px", fontSize: "12px" }}>
          {([
            ["Colorbond Roof & Fascia", AU_COLORBOND_SWATCHES, auSelections.roof?.id],
            ["Dulux Wall Paint", AU_DULUX_WALL_SWATCHES, auSelections.wall?.id],
            ["Primary Flooring", AU_FLOOR_SWATCHES, auSelections.floor?.id],
            ["Cabinetry (Laminex/Polytec)", AU_CABINETRY_SWATCHES, auSelections.cabinetry?.id],
            ["Stone Benchtops", AU_BENCHTOP_SWATCHES, auSelections.benchtop?.id],
          ] as const).map(([title, list, activeId]) => (
            <div key={title}>
              <div style={{ fontWeight: 650, marginBottom: "4px", color: "#99f6e4" }}>{title}</div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: "4px" }}>
                {list.map(s => (
                  <button
                    key={s.id}
                    type="button"
                    aria-pressed={activeId === s.id}
                    onClick={() => applyAuSwatch(s)}
                    style={{ display: "inline-flex", alignItems: "center", gap: "5px", padding: "3px 7px", fontSize: "11px" }}
                  >
                    <span style={{ width: "12px", height: "12px", borderRadius: "3px", background: s.hex, border: "1px solid rgba(255,255,255,0.45)", display: "inline-block" }} />
                    {s.label}{s.deltaAud > 0 && inAustralia() ? ` (+$${s.deltaAud})` : ""}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      </section>
    )}
    {roomsBulkOpen && manifest && (() => {
      const scope = scopeKey(manifest);
      const levelRooms = buildState.ceilings.filter(c => c.scopeKey === scope && (!buildLevel || c.levelId === buildLevel));
      const paintItems = ITEM_CATALOGUE.filter(i => i.group === "paint" && i.visual.kind === "surface");
      const activeIds = selectedRoomIds.filter(id => levelRooms.some(r => r.proposalId === id));
      const allSelected = levelRooms.length > 0 && activeIds.length === levelRooms.length;
      const toggleRoom = (id: string) => setSelectedRoomIds(prev => prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id]);
      const applyBulkPaint = () => {
        if (!bulkPaintId || !activeIds.length) return;
        const chosenRooms = levelRooms.filter(r => activeIds.includes(r.proposalId));
        const roomBoxes = chosenRooms.map(c => {
          const pts = c.polygon && c.polygon.length >= 3 ? c.polygon : [c.start, c.end];
          return {
            minX: Math.min(...pts.map(p => p[0])) - 0.35,
            maxX: Math.max(...pts.map(p => p[0])) + 0.35,
            minZ: Math.min(...pts.map(p => p[1])) - 0.35,
            maxZ: Math.max(...pts.map(p => p[1])) + 0.35,
          };
        });
        const levelWalls = buildState.walls.filter(w => w.scopeKey === scope && (!buildLevel || w.levelId === buildLevel));
        const hits: ItemHit[] = [];
        for (const w of levelWalls) {
          const midX = (w.start[0] + w.end[0]) / 2;
          const midZ = (w.start[1] + w.end[1]) / 2;
          const touches = allSelected || roomBoxes.some(b => midX >= b.minX && midX <= b.maxX && midZ >= b.minZ && midZ <= b.maxZ);
          if (!touches) continue;
          const dx = w.end[0] - w.start[0], dz = w.end[1] - w.start[1];
          const len = Math.hypot(dx, dz) || 1;
          const nx = -dz / len, nz = dx / len;
          const isExt = w.assembly?.sourceRole === "exterior" || w.assembly?.profile?.startsWith("external");
          const sides: (1 | -1)[] = isExt ? (w.assembly?.exteriorSide === "right" ? [1] : [-1]) : [1, -1];
          for (const side of sides) {
            hits.push({
              hostId: `draft-wall:${w.proposalId}`,
              target: "wall",
              point: [midX, Math.min(1.2, w.heightM * 0.5), midZ],
              normal: [nx * side, 0, nz * side],
              side,
            });
          }
        }
        if (hits.length) {
          onItemAction({ kind: "batch-wall-paint", itemId: bulkPaintId, hits });
          setToolMessage(`Painted ${hits.length} interior wall faces across ${activeIds.length} room(s) · one undo.`);
        }
      };
      return (
        <section className="live-cost-drawer" aria-label="Rooms and bulk finishes panel" style={{ borderColor: "#818cf8" }}>
          <div className="live-cost-drawer-head">
            <div>
              <strong>Rooms &amp; Whole-House Bulk Finishes</strong>
              <span className="muted"> · Select 1 room, multiple rooms, or the entire internal area to update wall colour, flooring, ceiling height &amp; square-set/cornice all at once.</span>
            </div>
            <button type="button" onClick={() => setRoomsBulkOpen(false)}>Close ✕</button>
          </div>
          <div className="quick-preset-row" style={{ marginTop: "8px", flexWrap: "wrap", gap: "6px" }}>
            <button type="button" style={{ background: allSelected ? "#4338ca" : undefined, color: allSelected ? "#fff" : undefined }} onClick={() => setSelectedRoomIds(levelRooms.map(r => r.proposalId))}>
              Select Entire Internal Area ({levelRooms.length} rooms)
            </button>
            <button type="button" onClick={() => setSelectedRoomIds([])}>Clear Selection</button>
            <span className="muted" style={{ alignSelf: "center" }}>Selected: <strong>{activeIds.length}</strong> / {levelRooms.length}</span>
          </div>
          <div className="quick-preset-row" style={{ marginTop: "6px", flexWrap: "wrap", gap: "5px", maxHeight: "96px", overflowY: "auto" }}>
            {levelRooms.map((r, idx) => {
              const selected = activeIds.includes(r.proposalId);
              const sched = liveRoomSchedule[idx];
              const label = sched?.label || `Room ${idx + 1}`;
              return (
                <button
                  key={r.proposalId}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => toggleRoom(r.proposalId)}
                  style={{
                    fontSize: "12px",
                    padding: "3px 8px",
                    background: selected ? "#312e81" : undefined,
                    color: selected ? "#e0e7ff" : undefined,
                    borderColor: selected ? "#818cf8" : undefined,
                  }}
                >
                  {selected ? "☑" : "☐"} {label} · {r.previewFloorFinish ?? "floor"} · {Math.round(r.heightM * 1000)}mm
                </button>
              );
            })}
          </div>
          <div className="quick-preset-row" style={{ marginTop: "10px", flexWrap: "wrap", gap: "10px", alignItems: "flex-end" }}>
            <label>Wall Paint
              <select value={bulkPaintId} onChange={e => setBulkPaintId(e.currentTarget.value)}>
                {paintItems.map(p => <option key={p.id} value={p.id}>{p.label}</option>)}
              </select>
            </label>
            <button type="button" disabled={!activeIds.length || !bulkPaintId} onClick={applyBulkPaint}>Apply Wall Paint</button>

            <label>Flooring
              <select value={bulkFloorFinish} onChange={e => setBulkFloorFinish(e.currentTarget.value as "timber" | "tile" | "carpet" | "vinyl" | "concrete")}>
                <option value="timber">Timber / Hybrid Plank</option>
                <option value="tile">Porcelain Tile</option>
                <option value="carpet">Carpet</option>
                <option value="vinyl">Vinyl Plank</option>
                <option value="concrete">Polished Concrete</option>
              </select>
            </label>
            <button type="button" disabled={!activeIds.length} onClick={() => {
              onBuildAction({ kind: "batch-room-properties", ceilingIds: activeIds, allRooms: allSelected, floorFinish: bulkFloorFinish });
              setToolMessage(`Updated flooring to ${bulkFloorFinish} across ${activeIds.length} room(s) · one undo.`);
            }}>Apply Flooring</button>

            <label>Ceiling Height (mm)
              <input type="number" min={2100} max={5500} step={50} value={bulkCeilingMm} onChange={e => setBulkCeilingMm(Number(e.currentTarget.value) || 2550)} style={{ width: "86px" }} />
            </label>
            <label style={{ fontSize: "12px" }}><input type="checkbox" checked={bulkSyncWalls} onChange={e => setBulkSyncWalls(e.currentTarget.checked)} /> Sync walls</label>
            <button type="button" disabled={!activeIds.length} onClick={() => {
              onBuildAction({ kind: "batch-room-properties", ceilingIds: activeIds, allRooms: allSelected, ceilingHeightM: bulkCeilingMm / 1000, syncWallHeights: bulkSyncWalls });
              setToolMessage(`Set ceiling height to ${bulkCeilingMm} mm across ${activeIds.length} room(s) · one undo.`);
            }}>Apply Height</button>

            <label>Ceiling Junction
              <select value={bulkJunction} onChange={e => setBulkJunction(e.currentTarget.value as "square-set" | "cove" | "shadowline")}>
                <option value="square-set">Square Set</option>
                <option value="cove">Cove Cornice</option>
                <option value="shadowline">Shadowline</option>
              </select>
            </label>
            <button type="button" disabled={!activeIds.length} onClick={() => {
              onBuildAction({ kind: "batch-room-properties", ceilingIds: activeIds, allRooms: allSelected, junction: bulkJunction });
              setToolMessage(`Set ceiling junction to ${bulkJunction} across ${activeIds.length} room(s) · one undo.`);
            }}>Apply Junction</button>
          </div>
        </section>
      );
    })()}
    {coPresenceDrawerOpen && manifest && (
      <section className="live-cost-drawer" aria-label="Multi-user VR session panel" style={{ borderColor: "#10b981" }}>
        <div className="live-cost-drawer-head">
          <div>
            <strong>Multi-User VR Session (Builder + Clients)</strong>
            <span className="muted"> · Link 2, 3, or more Quest 3 headsets &amp; desktops into the same house simultaneously with live 3D avatars, laser pointers &amp; design sync.</span>
          </div>
          <button type="button" onClick={() => setCoPresenceDrawerOpen(false)}>Close ✕</button>
        </div>
        <div className="quick-preset-row" style={{ marginTop: "8px", alignItems: "flex-end", flexWrap: "wrap", gap: "8px" }}>
          <label>Room Code
            <input type="text" value={coPresenceRoomInput} disabled={coPresenceJoined} onChange={e => setCoPresenceRoomInput(e.currentTarget.value)} style={{ width: "120px" }} />
          </label>
          <label>Role
            <select value={coPresenceRoleInput} disabled={coPresenceJoined} onChange={e => setCoPresenceRoleInput(e.currentTarget.value as CoPresenceRole)}>
              <option value="builder">Builder (Host · syncs edits)</option>
              <option value="client">Client (Viewer · sees live updates)</option>
            </select>
          </label>
          <label>Your Name
            <input type="text" value={coPresenceNameInput} disabled={coPresenceJoined} onChange={e => setCoPresenceNameInput(e.currentTarget.value)} style={{ width: "140px" }} />
          </label>
          {!coPresenceJoined ? (
            <button type="button" style={{ background: "#059669", color: "#fff" }} onClick={() => {
              const code = sanitizeRoomCode(coPresenceRoomInput || manifest.scope.workspaceId || "HOUSE1");
              setCoPresenceRoomInput(code);
              setCoPresenceJoined(true);
              setToolMessage(`Joined Multi-VR room ${code} as ${coPresenceNameInput || coPresenceRoleInput}.`);
            }}>Start / Join VR Session</button>
          ) : (
            <button type="button" onClick={() => {
              setCoPresenceJoined(false);
              setCoPresencePeers([]);
              setToolMessage("Left Multi-VR session.");
            }}>Leave Session</button>
          )}
          <button type="button" onClick={() => {
            const base = questHttpsOrigin || window.location.origin;
            const ws = manifest.scope.workspaceId || new URLSearchParams(window.location.search).get("workspace") || "";
            const url = buildClientJoinUrl(base, ws, coPresenceRoomInput || ws || "HOUSE1", "Client 1", "client", clientAccess);
            void navigator.clipboard?.writeText(url).catch(() => {});
            setToolMessage(`Copied Client 1 Quest 3 link: ${url}`);
          }}>Copy Client 1 Quest 3 Link</button>
          <button type="button" onClick={() => {
            const base = questHttpsOrigin || window.location.origin;
            const ws = manifest.scope.workspaceId || new URLSearchParams(window.location.search).get("workspace") || "";
            const url = buildClientJoinUrl(base, ws, coPresenceRoomInput || ws || "HOUSE1", "Client 2", "client", clientAccess);
            void navigator.clipboard?.writeText(url).catch(() => {});
            setToolMessage(`Copied Client 2 Quest 3 link: ${url}`);
          }}>Copy Client 2 Quest 3 Link</button>
        </div>
        {coPresenceJoined && (
          <div style={{ marginTop: "10px", display: "flex", flexWrap: "wrap", gap: "16px", alignItems: "center" }}>
            <div>
              <div style={{ fontSize: "13px", marginBottom: "6px" }}>
                <strong>Connected in {sanitizeRoomCode(coPresenceRoomInput)} ({Math.max(1, coPresencePeers.length)}): </strong>
                {(coPresencePeers.length ? coPresencePeers : [{ peerId: coPresencePeerId, name: coPresenceNameInput || "You", role: coPresenceRoleInput, color: coPresenceRoleInput === "builder" ? "#f59e0b" : "#38bdf8", inVr: false } as CoPresencePeer]).map(p => (
                  <span key={p.peerId} style={{ display: "inline-block", marginRight: "8px", padding: "2px 8px", borderRadius: "999px", border: `1px solid ${p.color}`, background: "rgba(15,23,42,0.75)", color: "#f8fafc" }}>
                    ● {p.name} ({p.role === "builder" ? "Builder" : "Client"}{p.inVr ? " · VR" : " · Desktop"}){p.peerId === coPresencePeerId ? " [You]" : ""}
                  </span>
                ))}
              </div>
              <div className="quick-preset-row" style={{ margin: 0 }}>
                <button type="button" style={{ background: voiceActive ? "#059669" : "#1d4ed8", color: "#fff" }} onClick={() => void toggleVrVoiceChat()}>
                  {voiceActive ? "Leave Voice Mic" : "Join Voice Chat (Mic)"}
                </button>
                {voiceActive && (
                  <button type="button" onClick={() => { const next = !voiceMuted; setVoiceMuted(next); voiceRoomRef.current?.setMuted(next); }}>
                    {voiceMuted ? "Unmute Mic" : "Mute Mic"}
                  </button>
                )}
                {voiceStatus && <span className="muted">{voiceStatus}</span>}
              </div>
            </div>
            {(() => {
              const base = questHttpsOrigin || window.location.origin;
              const ws = manifest.scope.workspaceId || new URLSearchParams(window.location.search).get("workspace") || "";
              const c1Url = buildClientJoinUrl(base, ws, coPresenceRoomInput || ws || "HOUSE1", "Client 1", "client", clientAccess);
              return (
                <div style={{ display: "flex", alignItems: "center", gap: "10px", background: "#fff", color: "#0f172a", padding: "6px 10px", borderRadius: "8px" }}>
                  <img src={buildServerQrImageUrl(c1Url)} alt="Quest 3 Multi-VR Join QR Code" width={92} height={92} style={{ display: "block" }} />
                  <div style={{ fontSize: "11px", maxWidth: "180px" }}>
                    <strong>Scan on Quest 3</strong>
                    <div>Auto-joins room <code>{sanitizeRoomCode(coPresenceRoomInput || ws || "HOUSE1")}</code> as Client 1 over LAN HTTPS.</div>
                  </div>
                </div>
              );
            })()}
          </div>
        )}
      </section>
    )}
    {!clientMode && manifest && levels.length > 1 && (
      <div className="quick-preset-row storey-bar" aria-label="Multi-storey level switcher">
        <span><strong>Storey:</strong></span>
        <button type="button" aria-pressed={level === "all"} onClick={() => changeLevel("all")}>All levels</button>
        {levels.map((lv, idx) => {
          const dsIdx = buildState.designStoreys?.findIndex(s => s.id === lv) ?? -1;
          const friendly = dsIdx >= 0 ? `Level ${dsIdx + 2}` : (lv === "level-1" ? "Ground Floor" : `Level ${idx + 1}`);
          return <button key={lv} type="button" aria-pressed={level === lv} onClick={() => changeLevel(lv)}>{friendly}</button>;
        })}
        <label style={{ marginLeft: "10px", fontSize: "12px" }}><input type="checkbox" checked={showGroundGhost} onChange={e => setShowGroundGhost(e.currentTarget.checked)} /> Ground alignment guide</label>
      </div>
    )}
    <main className="workspace-layout">
      <section className="viewer-panel" aria-label="Building scene">
        {manifest ? <>
          <ToolboxBar active={toolbox} onOpen={openToolbox} onFind={() => setFindOpen(true)} keysOpen={helpOpen} onKeys={() => setHelpOpen(v => !v)} />
          {findOpen && <FindOption onOpen={openToolbox} onClose={() => setFindOpen(false)} />}
          {helpOpen && <KeyCard onClose={() => setHelpOpen(false)} />}
          <div className="tool-strip" role="toolbar" aria-label="Tools for the open toolbox">
            <div {...inBox("slabs")}>
              <label>Slab for <select value={slabKind} onChange={e => setSlabKind(e.currentTarget.value as SlabKind)}>{SLAB_KINDS.map(k => <option key={k} value={k}>{k}</option>)}</select></label>
              <button type="button" className="primary-tool" disabled={!buildLevel} aria-pressed={!!slabDraw} title="Click each corner on the ground. Click the first corner again, or press Enter, to finish." onClick={() => { enterMode("inspect"); setPlanPreview(false); setSlabDraw(v => v ? null : slabKind); if (!slabDraw) requestCamera("plan"); }}>{slabDraw ? "Stop drawing" : "Draw any shape"}</button>
              {SLAB_SHAPES.map(shape => <button key={shape} type="button" disabled={!buildLevel || independentSlabs.length >= 100} onClick={() => { const made = createLocalSlab(slabKind, undefined, shape); if (made) setToolMessage(SLAB_SHAPE_LABELS[shape] + " slab added beside the building. Drag it into place, or type its size below."); }}>{SLAB_SHAPE_LABELS[shape]}</button>)}
              <label>House slab (mm) <input type="number" min={0} max={600} step={5} key={shellSettings.slabMm + String(shellSettings.slabEnabled)} defaultValue={(shellSettings.slabEnabled ?? shellSettings.roof !== "off") ? shellSettings.slabMm : 0} onBlur={e => { const n = e.currentTarget.valueAsNumber; if (n === 0 || n >= 50 && n <= 600) changeSlab(n); }} /></label>
            </div>
            <div {...inBox("roof")}>
              {([["off", "No roof"], ["flat", "Flat roof"], ["gable", "Pitched roof"]] as const).map(([id, label]) => <button key={id} type="button" aria-pressed={shellSettings.roof === id} onClick={() => { if (id !== "off" && shellSettings.roofOptions?.sections?.some(s => s.levelId === buildLevel)) { setToolMessage("This house already has the roof read from its plan. Remove its roof sections first."); return; } editShellSettings({ ...shellSettings, roof: id }); }}>{label}</button>)}
              <label>Pitch (degrees) <input type="number" min={5} max={60} step={.5} key={"strip" + shellSettings.pitchDeg} defaultValue={shellSettings.pitchDeg} onBlur={e => { const n = e.currentTarget.valueAsNumber; if (n >= 5 && n <= 60) editShellSettings({ ...shellSettings, pitchDeg: n }); }} /></label>
              {shell && <span>{shell.roofM2.toFixed(1)} m² of roof</span>}
            </div>
            <div {...inBox("framing")}>
              <ConstructionView stage={stage} onStage={onStage} />
              <button type="button" aria-pressed={stage === "framing"} onClick={() => onStage(stage === "framing" ? "finished" : "framing")}>{stage === "framing" ? "Show finished house" : "Show every timber"}</button>
              <button type="button" onClick={standInRoof} disabled={!shell || !shell.roofM2}>Climb into the roof</button>
              <label>Wind <select value={windClass} onChange={e => setWindClass(e.currentTarget.value as AuWindClass)}>{AU_WIND_CLASSES.map(code => <option key={code} value={code}>{code}</option>)}</select></label>
              <ConstructionLayerPanel layers={layers} onLayers={setLayers} />
              <label>Board <select value={liningBoard} onChange={e => setLiningBoard(e.currentTarget.value as LiningBoard)} title="Board colour only, not a certified assembly"><option value="standard">Standard</option><option value="wet-area">Wet-area</option><option value="fire-rated">Fire-rated</option></select></label>
            </div>
            <div {...inBox("view")}>
            <div className="tool-group" role="group" aria-label="Camera view">
              <button
                type="button"
                aria-pressed={desktopNavMode === "navigate"}
                onClick={() => setDesktopNavMode(m => (m === "navigate" ? "edit" : "navigate"))}
                style={{
                  background: desktopNavMode === "navigate" ? "#1d4ed8" : "#b45309",
                  color: "#fff",
                  border: "1px solid rgba(255,255,255,0.25)",
                }}
                title={desktopNavMode === "navigate"
                  ? "Drag to look around. Click to pick. Hold Shift and drag to move a wall. Key M."
                  : "Drag walls, slabs and fittings straight away. Key M."}
              >
                {desktopNavMode === "navigate" ? "Mouse looks around" : "Mouse drags walls"}
              </button>
              {cameraOptions.map(([orientation, label]) => <button key={orientation} type="button"
                aria-pressed={cameraRequest.mode === orientation && cameraRequest.focus === "scene"}
                onClick={() => {setPlanPreview(false);requestCamera(orientation);}}>{label}</button>)}
              <button type="button" aria-pressed={planPreview} onClick={()=>{enterMode("inspect");setPlanPreview(p=>!p);}}>{planPreview?"Return to 3D":"Architectural plan (2D)"}</button>
              <button type="button" disabled={!selected} onClick={() => requestCamera(cameraRequest.mode, "selected")}>
                Focus selection
              </button>
            </div>
              <button type="button" onClick={standInside}>First person</button>
              <button type="button" aria-pressed={headView} onClick={() => setHeadView(v => !v)} title="Key O">{headView ? "Turning on the spot" : "Swinging round the house"}</button>
              <button type="button" aria-pressed={outdoor} onClick={() => setOutdoor(v => !v)}>Grass and sky</button>
              <label><input type="checkbox" checked={inspection.showGrid} onChange={e => inspect({ showGrid: e.currentTarget.checked })} /> X and Y lines</label>
              <label><input type="checkbox" checked={allDimensions} onChange={e => setAllDimensions(e.currentTarget.checked)} /> All sizes</label>
            </div>
            <div {...inBox("items")}>
              <button type="button" className="primary-tool" disabled={!buildState.ceilings.length || !!projection || resizeEnabled} title={buildState.ceilings.length ? "Fill a room with lights, or click each one in on the plan" : "Fit ceilings first, in the Rooms toolbox"} onClick={() => { enterMode("inspect"); setLightsOpen(true); }}>Lights on the plan…</button>
            </div>
            <div {...inBox("site")}>
              <button type="button" disabled={!storeySupport} onClick={() => addDesignLevel(true)}>Copy this storey above</button>
              <button type="button" disabled={!storeySupport} onClick={() => addDesignLevel(false)}>Blank storey above</button>
              <button type="button" onClick={() => startBlankBlock(customLotW, customLotD)}>New blank block</button>
            </div>
            <div {...inBox("rooms")}>
              <button type="button" disabled={!buildLevel} onClick={() => onBuildAction({ kind: "sync-auto-ceilings" })}>Fit ceilings and floors to the walls</button>
              <button type="button" aria-expanded={roomsBulkOpen} onClick={() => setRoomsBulkOpen(v => !v)}>Finish several rooms at once</button>
            </div>
            <div {...inBox("check")}>
              {auCompliance && <button type="button" onClick={() => openToolbox("framing")} title={auCompliance.disclaimer}>Standards: {auCompliance.summary.pass} pass · {auCompliance.summary.warn} check · {auCompliance.summary.fail} fail</button>}
              <button type="button" onClick={() => setCostDrawerOpen(v => !v)}>Costs</button>
            </div>
          </div>
          <BuildTools group={toolbox} state={buildState} sizes={buildSizes} levelId={buildLevel}
            layoutEnabled={!projection && !resizeEnabled} hint={hint} onAction={onBuildAction} onSizes={setBuildSizes}
            onReview={reviewWall} busy={mode !== "inspect"}
            undoLabel={historyLabel} canUndo={canUndo} canRedo={canRedo}
            onUndo={() => stepHistory("undo")} onRedo={() => stepHistory("redo")} onDone={cancelTool} />
          {toolMessage && <span className="sr-only" role="status">{toolMessage}</span>}

          <div className="viewport">
            {planPreview?<ArchitecturalPlan key={deselectSerial} draftSelection={draftSelection} scene={manifest} build={buildState} level={level} visible={visibleIds} projection={projection} moves={activeWallMoves?safeWallMoves(activeWallMoves,manifest):[]} extra={[...activeBatchSketches,...(activeAddedWallSketch?[activeAddedWallSketch]:[])]} shell={shell} slabs={independentSlabs} onSlabEdit={editLocalSlab} onEdit={onBuildAction} onSelect={id=>{enterMode("inspect");setDraftSelection(id);}} blocked={mode!=="inspect"||resizeEnabled||!buildLevel}/>:<Suspense fallback={<div className="scene-loading" role="status">Loading 3D viewer…</div>}>
              <SceneView serviceConnections={serviceConnections} manifest={manifest} isSceneLoading={()=>pendingLoad.current!==null} visibleIds={visibleIds} level={level} levels={levels} onLevel={changeLevel} canAddStorey={!!storeySupport&&!projection&&!resizeEnabled} onAddStorey={addDesignLevel} onStackedEdit={(id,proposalId)=>{changeLevel(id);setDraftSelection(proposalId);}}
                selectedId={selected?.objectId ?? null} draftPickKind={draftPickKind} draftSelection={draftSelection} deselectSerial={deselectSerial} onDraftSelection={setDraftSelection}
                onSelect={handleSelect} draftState={activeDraftState} onCycleStudy={handleCycleStudy}
                outdoor={outdoor} onOutdoor={setOutdoor} siteBounds={displayedSite.bounds} independentSlabs={independentSlabs} onIndependentSlabAdd={createLocalSlab} onIndependentSlabRemove={deleteLocalSlab} onIndependentSlabEdit={editLocalSlab} fence={displayedSite.fence} onFence={editDisplayedFence} onFenceGateEdit={(bounds,next)=>{if(bounds!==displayedSite.bounds||!validFence(next))return;if(displayedSite.source==="fallback")editSite(bounds,next);else editDisplayedFence(next);}} mood={lightingMood} onMood={setLightingMood} previewLights={previewLights} onPreviewLights={setPreviewLights} quality={renderQuality} onQuality={setRenderQuality} lockHighVr={lockHighVr} desktopNavMode={desktopNavMode} headView={headView} facing={facing} marker={marker} issues={clashes} slabDraw={slabDraw} onSlabDraw={setSlabDraw} onSlabDrawn={drawnSlab} onObjectSelected={setPickedObject} easyEdits={{ nudge: nudgePicked, stretch: stretchPicked, group: groupSelectedSide, squareUp: () => onBuildAction({ kind: "square-up" }), remove: deletePicked, gesture: changeGesture, roof: roof => { if (roof !== "off" && shellSettings.roofOptions?.sections?.some(s => s.levelId === buildLevel)) { setToolMessage("This house already has the roof read from its plan."); return; } editShellSettings({ ...shellSettings, roof }); }, ends: pickedWall ? wallEnds(pickedWall) : null, canNudge: !!picked, grouped: !!pickedWall?.groupId }} coPresence={coPresenceJoined && manifest ? { room: sanitizeRoomCode(coPresenceRoomInput || manifest.scope.workspaceId || "HOUSE1"), peerId: coPresencePeerId, name: coPresenceNameInput.trim() || (coPresenceRoleInput === "builder" ? "Builder" : "Client"), role: coPresenceRoleInput, workspace: manifest.scope.workspaceId || "" } : null} coPresenceDraft={coPresenceRoleInput === "builder" ? { walls: buildState.walls, ceilings: buildState.ceilings } : null} coPresenceDraftRevision={coPresenceDraftRev} onCoPresencePeers={setCoPresencePeers} onCoPresenceSharedDraft={(sharedDraft) => {
                  if (coPresenceRoleInput === "builder" || !sharedDraft || typeof sharedDraft !== "object") return;
                  const d = sharedDraft as { walls?: BuildState["walls"]; ceilings?: BuildState["ceilings"] };
                  if (Array.isArray(d.walls) && Array.isArray(d.ceilings)) {
                    setPlaced(prev => (prev ? { ...prev, build: { ...prev.build, walls: d.walls!, ceilings: d.ceilings! } } : prev));
                    setToolMessage("Synced live design update from Builder.");
                  }
                }} detail={surfaceDetail} inspection={inspection}
                cameraRequest={cameraRequest} captureSerial={captureSerial} capture8k={capture8k} onCapture={setCaptureStatus}
                mode={mode} canUndo={canUndo} canRedo={canRedo} onHistory={stepHistory}
                canResetStarter={canResetStarter} onResetStarter={resetStarterHouse}
                canRestoreStarterObject={id=>!!starterRestoreAction(id)} onRestoreStarterObject={restoreSelectedStarterObject}
                gestureSettings={gestureSettings} onGestureSettings={setGestureSettings} onDone={cancelTool}
                moveMode={canMoveSource ? moveMode : "inspect"} wallMoveState={activeWallMoves} onMoveDelta={handleMoveDelta}
                addedWallSketch={activeAddedWallSketch} addedWallSketches={activeBatchSketches}
                buildState={buildState} buildLevel={buildLevel} buildSizes={buildSizes} stage={stage} onStage={onStage} windClass={windClass} liningBoard={liningBoard} onLiningBoard={setLiningBoard} layers={layers} onLayers={setLayers} allDimensions={allDimensions} onAllDimensions={setAllDimensions} shell={shell} shellSettings={shellSettings} onShellSettings={editShellSettings} slabMm={(shellSettings.slabEnabled??shellSettings.roof!=="off")?shellSettings.slabMm:0} onSlab={changeSlab}
                footprint={{ box: activeFootprint, projection, enabled: false, hint: "", onToggle: () => {}, onResize: () => {}, onReset: () => {} }}
                onBuildAction={onBuildAction} onBuildHint={setBuildHint} onBuildSizes={setBuildSizes} toolFeedback={toolMessage} onToolMessage={setToolMessage}
                catalogue={{ active: activeItem, items: placedItems, demo: isDemo,
                  canUndo: !!catalogue?.draft.history.length, turn: catalogue?.turn ?? 0,
                  onAction: onItemAction, onPlace: placeSelectedItem, canRestoreOriginal: canRestoreOriginalFixture }}
                teleportMode={mode === "teleport" && canTeleport}
                teleportAvailable={canTeleport} onTeleportToggle={toggleTeleport}
                onTeleportMessage={setTeleportMessage}
                onPcVrSessionReport={reportHeadset} onExportLocalDraft={exportLocalVrDraft}
                onReviewLocalWall={reviewWall} budget={{summary:assemblyStudy.summary,onCapture:assemblyStudy.capture,onClear:assemblyStudy.clear}} />
            </Suspense>}
          </div>
          <div className="viewer-footer">
            <span>{desktopNavMode === "navigate" ? "Drag to look around · click to pick · Shift and drag moves a wall" : "Drag moves walls and objects · click empty ground to look around"} · arrows turn · W A S D walk · Ctrl and arrows nudge · ? shows every key</span>
            <span>VR · trigger select/place · Multi-VR links Builder &amp; Clients</span>
          </div>
        </> : houseList ? <HouseList {...houseList} /> : <div className="viewer-empty">
          <h2>Open a scene to start</h2>
          <p>Choose a PlanReader scene JSON file or try the example plan.</p>
          <div className="empty-actions">
            <button type="button" onClick={() => planFile.current?.click()}>Open scene JSON</button>
            <button type="button" className="demo-button" onClick={() => void openSyntheticDemo()}>Open example</button>
          </div>
        </div>}
      </section>

      <aside className="inspector" aria-label="Plan tools" hidden={clientMode && panel !== "items"} onFocusCapture={e => markField(e.target)} onInputCapture={e => markField(e.target)} onBlurCapture={() => setMarker(null)}>
        <h2 className="inspector-title">{TOOLBOXES.find(t => t.id === toolbox)?.label ?? "Plan and files"}{toolbox !== "file" && <button type="button" onClick={() => openToolbox("file")}>Plan and files</button>}</h2>
        {manifest && ["walls", "openings", "rooms", "slabs", "view"].includes(toolbox) && <NudgeCard target={picked} stepMm={nudgeMm} onStep={setNudgeMm} onNudge={nudgePicked} onStretch={stretchPicked}
          whole={!!gestureSettings.wholeSide} joined={gestureSettings.joined !== false} onWhole={wholeSide => changeGesture({ wholeSide })} onJoined={joined => changeGesture({ joined })} onGroup={groupSelectedSide}
          onSquare={() => onBuildAction({ kind: "square-up" })} onDelete={deletePicked} onFlip={flipPickedDoor} onMark={setMarker} grouped={pickedWall?.groupId ? buildState.walls.filter(w => w.groupId === pickedWall.groupId).length : 0} />}

        <section id="panel-plan" {...inBox("file")} aria-label="Plan and revisions">
          <div className="section-block">
            <h2>{manifest ? planKind : "Scene files"}</h2>
            {manifest ? <div className="scope-info">
              <div><span>Project</span><strong>{manifest.scope.projectId}</strong></div>
              <div><span>Revision</span><strong>{manifest.scope.revisionId}</strong></div>
              <div><span>Snapshot</span><strong>{manifest.scope.snapshotId}</strong></div>
              <div><span>Objects</span><strong>{manifest.objects.length}</strong></div>
              <div><span>Needs review</span><strong>{reviewCount}</strong></div>
              {authenticatedSource && <div><span>Source SHA</span><code title={manifest.scope.sourceSha256}>{manifest.scope.sourceSha256.slice(0, 14)}…</code></div>}
            </div> : <p className="muted">Open a workspace from PlanReader or inspect a scene saved as JSON.</p>}
            {share && <details className="plan-share"><summary>{share.plan}% of this house came from the plan</summary><dl>{share.parts.map(p => <div key={p.part}><dt>{p.part}</dt><dd>{inWords(p)}</dd></div>)}</dl><p className="muted">All up: {inWords(share)}.</p></details>}
            {manifest && !isDemo && <button type="button" onClick={() => void openSyntheticDemo()}>Open example</button>}
            {manifest && <button type="button" onClick={() => startBlankBlock()}>New blank block (from scratch)</button>}
            {manifest&&!isStarter&&<button type="button" onClick={()=>finishLoad(startLoad(),starterManifest(),"starter")}>New starter house</button>}
            {!(manifest as { region?: unknown } | null)?.region&&!authenticatedSource&&<label>Country for practice houses<select value={region().code} onChange={e=>{localStorage.setItem("planreader-country",e.currentTarget.value);setRegion(e.currentTarget.value);redraw(n=>n+1);}}>{REGIONS.map(r=><option key={r.code} value={r.code}>{r.name}</option>)}</select></label>}
          </div>
          {manifest && <div className="section-block">
            <PlanRevisionHistory key={manifest.scope.workspaceId + manifest.scope.snapshotId}
              workspace={manifest} authenticated={sourceCommandsEnabled} />
          </div>}
        </section>

        {manifest && <section id="panel-build" hidden={["items","check","file"].includes(toolbox)} aria-label="Build and site tools">
          <details className="footprint-tools" {...inBox("site","rooms")} open><summary>Build from scratch · Lot &amp; Quick Rooms</summary>
            <p>Start on a clean Australian residential block with editable boundary, setbacks, automatic concrete slab, ceilings &amp; roof.</p>
            <label>Australian lot preset <select value={lotPresetId} onChange={e=>{const id=e.currentTarget.value;setLotPresetId(id);const p=AU_LOT_PRESETS.find(x=>x.id===id);if(p){setCustomLotW(p.widthM);setCustomLotD(p.depthM);}}}>{AU_LOT_PRESETS.map(p=><option key={p.id} value={p.id}>{p.label}</option>)}</select></label>
            <div className="quick-preset-row">
              <label>Lot W (m)<input type="number" min="6" max="150" step="0.5" key={customLotW} defaultValue={customLotW} onBlur={e=>{const n=e.currentTarget.valueAsNumber;if(Number.isFinite(n)&&n>=6&&n<=150)setCustomLotW(n);}}/></label>
              <label>Lot D (m)<input type="number" min="10" max="200" step="0.5" key={customLotD} defaultValue={customLotD} onBlur={e=>{const n=e.currentTarget.valueAsNumber;if(Number.isFinite(n)&&n>=10&&n<=200)setCustomLotD(n);}}/></label>
            </div>
            <button type="button" onClick={()=>startBlankBlock(customLotW, customLotD)}>Start blank block ({customLotW} × {customLotD} m)</button>
            <div className="quick-room-grid">
              <button type="button" disabled={!buildLevel||!!projection||resizeEnabled} onClick={()=>quickAddRoom(10,8,true)}>+ 10 × 8 m House Shell</button>
              <button type="button" disabled={!buildLevel||!!projection||resizeEnabled} onClick={()=>quickAddRoom(6,6,true)}>+ 6 × 6 m Garage</button>
              <button type="button" disabled={!buildLevel||!!projection||resizeEnabled} onClick={()=>quickAddRoom(4.5,4,false)}>+ 4.5 × 4 m Master</button>
              <button type="button" disabled={!buildLevel||!!projection||resizeEnabled} onClick={()=>quickAddRoom(5,3.8,false)}>+ 5 × 3.8 m Kitchen</button>
              <button type="button" disabled={!buildLevel||!!projection||resizeEnabled} onClick={()=>quickAddRoom(5,3.5,true)}>+ 5 × 3.5 m Alfresco</button>
              <button type="button" disabled={!buildLevel||!!projection||resizeEnabled} onClick={()=>onBuildAction({kind:"sync-auto-ceilings"})}>Auto-fit ceilings &amp; floors to walls</button>
            </div>
            <label>Complete Australian House Template
              <select value={selectedTemplateId} onChange={e=>setSelectedTemplateId(e.currentTarget.value as HouseTemplateId)}>
                {AU_HOUSE_TEMPLATES.map(t=><option key={t.id} value={t.id}>{t.label}</option>)}
              </select>
            </label>
            <button type="button" disabled={!buildLevel||!!projection||resizeEnabled} onClick={()=>applyHouseTemplate(selectedTemplateId)}>Drop complete house template on lot</button>
            <div className="quick-preset-row" aria-label="Batch storey ceiling height">
              {([2440, 2590, 2700, 3000] as const).map(mm=><button key={mm} type="button" disabled={!buildLevel||!buildState.walls.length} onClick={()=>{onBuildAction({kind:"batch-wall-height",heightM:mm/1000});setToolMessage(`Set all storey walls & ceilings to ${mm} mm.`);}}>All walls {mm} mm</button>)}
            </div>
          </details>

          <details className="footprint-tools" {...inBox("view","walls")}><summary>3D Laser Tape Measure ({measureLaserSegment(laserA, laserB).distanceMm} mm)</summary>
            {(()=>{const m=measureLaserSegment(laserA,laserB);return <>
              <p><strong>{m.distanceM.toFixed(3)} m</strong> ({m.distanceMm} mm) · Horiz {m.horizontalM.toFixed(2)} m · Vert {m.verticalM.toFixed(2)} m · Slope {m.slopeDeg}°</p>
              <div className="quick-preset-row">
                {(["X","Y","Z"] as const).map((ax,i)=><label key={"a"+ax}>A {ax}<input type="number" data-unit="m" step="0.1" key={laserA[i]} defaultValue={laserA[i]} onBlur={e=>{const n=e.currentTarget.valueAsNumber;if(Number.isFinite(n))setLaserA(p=>p.map((v,j)=>j===i?n:v) as [number,number,number]);}}/></label>)}
              </div>
              <div className="quick-preset-row">
                {(["X","Y","Z"] as const).map((ax,i)=><label key={"b"+ax}>B {ax}<input type="number" data-unit="m" step="0.1" key={laserB[i]} defaultValue={laserB[i]} onBlur={e=>{const n=e.currentTarget.valueAsNumber;if(Number.isFinite(n))setLaserB(p=>p.map((v,j)=>j===i?n:v) as [number,number,number]);}}/></label>)}
              </div>
            </>;})()}
          </details>

          <details className="footprint-tools" {...inBox("rooms")}><summary>Live room schedule ({liveRoomSchedule.length} rooms · {liveQtyPill?.floorAreaM2.toFixed(1) ?? "0.0"} m²)</summary>
            {liveRoomSchedule.length === 0 ? <p className="muted">Close a wall loop or drop a template to measure enclosed rooms live.</p> : (
              <table className="room-schedule-table">
                <thead><tr><th>Room</th><th>Floor m²</th><th>Perim m</th><th>Height</th></tr></thead>
                <tbody>{liveRoomSchedule.map(r=><tr key={r.roomIndex}><td>{r.label}</td><td>{r.areaM2.toFixed(2)}</td><td>{r.perimeterM.toFixed(2)}</td><td>{Math.round(r.heightM*1000)} mm</td></tr>)}</tbody>
              </table>
            )}
          </details>

          <details className="footprint-tools" {...inBox("view")}><summary>Performance, daylight &amp; style presets</summary>
            <label>GPU Quality Tier
              <select value={qualityTier} onChange={e=>setQualityTier(e.currentTarget.value as QualityTier)}>
                {(Object.keys(QUALITY_PRESETS) as QualityTier[]).map(k=><option key={k} value={k}>{QUALITY_PRESETS[k].label} (DPR ≤ {QUALITY_PRESETS[k].maxPixelRatio}×)</option>)}
              </select>
            </label>
            <label>Australian Sun Hour ({sunHour.toFixed(1)}h · Elev {sunTelemetry.elevationDeg}°)
              <input type="range" min="6" max="18.5" step="0.5" value={sunHour} onChange={e=>setSunHour(Number(e.currentTarget.value))}/>
            </label>
            <div className="quick-preset-row">
              {AU_STYLE_PALETTES.map(pal=><button key={pal.id} type="button" onClick={()=>{editDisplayedFence({...displayedSite.fence,color:pal.fenceColour});setToolMessage(`Applied ${pal.label} style palette.`);}}>{pal.label}</button>)}
            </div>
          </details>

          <details className="footprint-tools" {...inBox("walls","openings")} open><summary>Direct object editing &amp; snapping</summary>
            <div className="tool-group" aria-label="Direct object editing">
              <button type="button" onClick={deselectAll}>Deselect All</button>
              {isStarter&&<button type="button" disabled={!canResetStarter} onClick={()=>{
                if(window.confirm("Restore the starter house? Undo will bring back your local design."))resetStarterHouse();
              }}>Reset starter house…</button>}
              <label>Pick <select aria-label="Pick" value={draftPickKind} onChange={e=>setDraftPickKind(e.currentTarget.value as DraftPickKind)}><option value="auto">Automatic</option><option value="walls">Walls</option><option value="ceilings">Ceilings</option></select></label>
              <label>Selected draft object <select id="selected-draft-object" value={draftSelection??""} onChange={e=>{enterMode("inspect");setDraftSelection(e.currentTarget.value||null);}}><option value="">None</option>{buildState.walls.filter(w=>w.levelId===buildLevel).map((w,i)=><option key={w.proposalId} value={w.proposalId}>Wall {i+1} · {w.proposalId}</option>)}{buildState.ceilings.filter(c=>c.levelId===buildLevel).map((c,i)=><option key={c.proposalId} value={c.proposalId}>Ceiling {i+1} · {c.proposalId}</option>)}</select></label>
              {draftSelection&&starterRestoreAction(draftSelection)&&<button type="button"
                onClick={()=>restoreSelectedStarterObject(draftSelection)}>Return to original geometry</button>}
              {draftSelection&&buildState.walls.some(w=>w.proposalId===draftSelection)&&<button type="button" onClick={()=>reviewWall(draftSelection)}>Edit wall details</button>}
              {draftSelection&&buildState.ceilings.filter(c=>c.proposalId===draftSelection).map(c=><label key={c.proposalId}>Selected ceiling height (mm)<input type="number" min={100} max={20000} step={10} key={c.heightM} defaultValue={Math.round(c.heightM*1000)} onBlur={e=>{const h=e.currentTarget.valueAsNumber/1000;if(Number.isFinite(h)&&h>=.1&&h<=20)onBuildAction({kind:"adjust-ceiling",previous:c,ceiling:{...c,heightM:h}});}}/></label>)}
              {draftSelection&&[...buildState.walls,...buildState.ceilings].filter(o=>o.proposalId===draftSelection).map(o=><output key={o.proposalId} aria-label="Selected draft position">Start {o.start.map(v=>Math.round(v*1000)).join(", ")} · End {o.end.map(v=>Math.round(v*1000)).join(", ")} mm</output>)}
              {isStarter&&<span className="muted">Local draft house · not an authenticated plan</span>}
            </div>
            <details className="scene-edit-settings">
              <summary>3D drag and snapping</summary>
              <label><input type="checkbox" checked={gestureSettings.magnetic}
                onChange={e=>{const magnetic=e.currentTarget.checked;setGestureSettings(s=>({...s,magnetic}));}} />
                Magnetic snapping
              </label>
              <label>Magnetic attraction <select value={gestureSettings.magnetDistance} disabled={!gestureSettings.magnetic}
                onChange={e=>{const value=Number(e.currentTarget.value),magnetDistance=MAGNET_DISTANCES.find(m=>m===value);
                  if(magnetDistance!==undefined)setGestureSettings(s=>({...s,magnetDistance}));}}>
                {MAGNET_DISTANCES.map(m=><option key={m} value={m}>{Math.round(m*1000)} mm</option>)}
              </select></label>
              <label>Drag sensitivity <select value={gestureSettings.dragGain}
                onChange={e=>{const value=Number(e.currentTarget.value),dragGain=DRAG_GAINS.find(g=>g===value);
                  if(dragGain!==undefined)setGestureSettings(s=>({...s,dragGain}));}}>
                {DRAG_GAINS.map(g=><option key={g} value={g}>{g}×</option>)}
              </select></label>
            </details>
          </details>

          <details className="footprint-tools" {...inBox("site")}><summary>Property boundary &amp; visual fence</summary>
            {setbackCompliance && <div className={setbackCompliance.compliant ? "setback-ok" : "setback-warn"} role="status">
              <strong>{setbackCompliance.insideBoundary ? (setbackCompliance.compliant ? "Setbacks compliant" : "Setback check") : "Building outside boundary"}</strong>
              <span>Front {setbackCompliance.clearances.frontM.toFixed(2)}m · Rear {setbackCompliance.clearances.rearM.toFixed(2)}m · Left {setbackCompliance.clearances.leftM.toFixed(2)}m · Right {setbackCompliance.clearances.rightM.toFixed(2)}m</span>
              {setbackCompliance.warnings.map(w=><small key={w}>{w}</small>)}
            </div>}
            <label>Import registered site boundary JSON <input type="file" accept=".json,application/json" onChange={e=>{const file=e.currentTarget.files?.[0];e.currentTarget.value="";if(file)void importBoundaryFile(file);}}/></label>
            {siteBounds?.evidence&&<p>Source-matched review candidate · site page {siteBounds.evidence.pageIndex+1}{siteBounds.evidence.dwellingPageIndex!==undefined?` · dwelling page ${siteBounds.evidence.dwellingPageIndex+1}`:" · graphical dwelling match"}. Not a verified cadastral survey.</p>}
            <p>Manual site outline only, not a verified survey. Coordinates are model metres.</p>
            {!siteBounds?<button type="button" onClick={()=>{if(baseFootprint)editSite({minX:baseFootprint.minX-3,maxX:baseFootprint.maxX+3,minZ:baseFootprint.minZ-3,maxZ:baseFootprint.maxZ+3});else editSite(createLotSiteBounds(15,30));}}>Create illustrative boundary (3 m around building)</button>:<>
              {!siteBounds.verticesXZ&&([["minX","Left boundary X"],["maxX","Right boundary X"],["minZ","Front boundary Y"],["maxZ","Rear boundary Y"]] as const).map(([key,label])=><label key={key}>{label} (m)<input type="number" step=".1" key={siteBounds[key]} defaultValue={siteBounds[key]} onBlur={e=>{const n=e.currentTarget.valueAsNumber;if(Number.isFinite(n))editSite({...siteBounds,[key]:n});}}/></label>)}
              <p>Draft site: {siteArea(siteBounds).toFixed(2)} m² · {sitePerimeter(siteBounds).toFixed(2)} m perimeter · {siteBounds.verticesXZ?.length??4} edges</p>
              <button type="button" onClick={()=>editSite(null)}>Hide boundary</button></>}
            {!siteBounds&&manifest.siteBoundary===undefined&&<>
              <label><input type="checkbox" checked={fallbackFence.enabled} onChange={e=>setFallbackFence({...fallbackFence,enabled:e.currentTarget.checked})}/> Automatic fence around building and slabs when the plan has no boundary</label>
              <label>Automatic fence offset (m)<input type="number" min=".5" max="50" step=".1" key={fallbackFence.offsetM} defaultValue={fallbackFence.offsetM} onBlur={e=>{const n=e.currentTarget.valueAsNumber;if(validFallbackOffset(n))setFallbackFence({...fallbackFence,offsetM:n});}}/></label>
              {displayedSite.source==="fallback"&&displayedSite.bounds&&<p>Automatic {displayedSite.fence.style} fence · {sitePerimeter(displayedSite.bounds).toFixed(2)} m of fence · {displayedSite.bounds.verticesXZ?.length??4} edges · follows the building and slabs as they are resized. Illustrative only.</p>}
            </>}
            <label>Fence style <select value={displayedSite.fence.style} onChange={e=>editDisplayedFence({...displayedSite.fence,style:e.currentTarget.value as FenceStyle})}>{FENCE_STYLES.map(style=><option key={style} value={style}>{({timber:"Timber",colorbond:"COLORBOND",block:"Exposed blockwork",rendered:"Rendered blockwork"})[style]}</option>)}</select></label>
            <label>Fence height (m)<input type="number" min=".6" max="3" step=".1" key={displayedSite.fence.heightM} defaultValue={displayedSite.fence.heightM} onBlur={e=>{const n=e.currentTarget.valueAsNumber;if(Number.isFinite(n)&&n>=0.6&&n<=3)editDisplayedFence({...displayedSite.fence,heightM:n});}}/></label>
            <label>Fence colour<input type="color" value={displayedSite.fence.color} onChange={e=>editDisplayedFence({...displayedSite.fence,color:e.currentTarget.value})}/></label>
            {displayedSite.bounds&&<><p>{fenceLayout(displayedSite.bounds,displayedSite.fence).fenceM.toFixed(2)} m net fencing · {fenceLayout(displayedSite.bounds,displayedSite.fence).gateCount} gates · {fenceLayout(displayedSite.bounds,displayedSite.fence).unresolved} unresolved gate positions.</p>
            {displayedSite.source==="fallback"&&<button type="button" onClick={()=>editSite(displayedSite.bounds,displayedSite.fence)}>Make current fence manually editable</button>}
            {siteBounds&&!siteBounds.evidence&&<details><summary>Edit individual fence corners (metres)</summary>{siteCorners(siteBounds).map((v,i)=><fieldset key={i} data-point><legend>Corner {i+1}</legend>{([0,1] as const).map(k=><label key={k}>{k===0?"X":"Y"}<input type="number" data-unit="m" data-axis={k===0?"x":"y"} step=".05" key={v[k]} defaultValue={v[k]} onBlur={e=>{const q:[number,number]=[...v];q[k]=e.currentTarget.valueAsNumber;const b=moveFenceVertex(siteBounds,i,q);if(b)editSite(b);else setToolMessage("Invalid or intersecting fence corner.");}}/></label>)}</fieldset>)}</details>}
            {displayedSite.source!=="fallback"&&<details><summary>Gate placement</summary><button type="button" onClick={()=>editDisplayedFence({...displayedSite.fence,gates:[...(displayedSite.fence.gates??[]),{edge:0,center:.5,widthM:1}]})}>Add gate</button>{(displayedSite.fence.gates??[]).map((g,i)=>{const edit=(patch:Partial<typeof g>)=>editDisplayedFence({...displayedSite.fence,gates:displayedSite.fence.gates!.map((v,j)=>j===i?{...v,...patch}:v)});return <fieldset key={i}><legend>Gate {i+1}</legend><label>Fence edge<select value={g.edge} onChange={e=>edit({edge:Number(e.currentTarget.value)})}>{siteCorners(displayedSite.bounds!).map((_,j)=><option key={j} value={j}>{j+1}</option>)}</select></label><label>Position (0–1)<input type="number" min=".01" max=".99" step=".01" key={g.center} defaultValue={g.center} onBlur={e=>edit({center:e.currentTarget.valueAsNumber})}/></label><label>Width (m)<input type="number" min=".6" max="6" step=".05" key={g.widthM} defaultValue={g.widthM} onBlur={e=>edit({widthM:e.currentTarget.valueAsNumber})}/></label><button type="button" onClick={()=>editDisplayedFence({...displayedSite.fence,gates:displayedSite.fence.gates!.filter((_,j)=>j!==i)})}>Remove gate</button></fieldset>;})}</details>}</>}
          </details>

          {buildLevel&&<details className="footprint-tools" {...inBox("roof")}><summary>Roof details</summary>
            <p>Automatically follows your closed exterior wall footprint — extending concrete slab, ceiling, and roof as walls are built or extended.</p>
            <label>Shell roof <select value={shellSettings.roof} onChange={e=>{const roof=e.currentTarget.value as ShellSettings["roof"];if(roof!=="off"&&shellSettings.roofOptions?.sections?.some(s=>s.levelId===buildLevel)){setToolMessage("Remove independent sections before enabling the generated roof.");return;}editShellSettings({...shellSettings,roof});}}><option value="off">Off</option><option value="flat">Flat</option><option value="gable">Two-plane pitched roof</option></select></label>
            <label>Roof pitch (degrees) <input type="number" min="5" max="60" step=".5" key={shellSettings.pitchDeg} defaultValue={shellSettings.pitchDeg} onBlur={e=>{const n=e.currentTarget.valueAsNumber;if(Number.isFinite(n)&&n>=5&&n<=60)editShellSettings({...shellSettings,pitchDeg:n});else e.currentTarget.value=String(shellSettings.pitchDeg);}}/></label>
            {shellSettings.roof==="gable"&&<><label>Fixed ridge direction<input type="checkbox" checked={shellSettings.ridgeDeg!==undefined} onChange={e=>editShellSettings({...shellSettings,ridgeDeg:e.currentTarget.checked?0:undefined})}/></label>
            {shellSettings.ridgeDeg!==undefined&&<label>Ridge angle (degrees, from X toward Y)<input type="number" min="0" max="360" step="1" key={shellSettings.ridgeDeg} defaultValue={shellSettings.ridgeDeg} onBlur={e=>{const n=e.currentTarget.valueAsNumber;if(Number.isFinite(n)&&n>=0&&n<=360)editShellSettings({...shellSettings,ridgeDeg:n});else e.currentTarget.value=String(shellSettings.ridgeDeg);}}/></label>}</>}
            {(["overhangM","fasciaM","gutterWidthM","gutterDepthM"] as const).map((field,i)=>{const curMm=Math.round((shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS)[field]*1000);return <label key={field}>{["Roof overhang","Fascia height","Gutter width","Gutter depth"][i]} (mm)<input type="number" min={i===0?50:i===3?50:75} max={[1200,350,300,250][i]} step="10" key={curMm} defaultValue={curMm} onBlur={e=>{const options={...(shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS),[field]:e.currentTarget.valueAsNumber/1000};if(validRoofOptions(options))editShellSettings({...shellSettings,roofOptions:options});else e.currentTarget.value=String(curMm);}}/></label>;})}
            <fieldset><legend>Independent roof sections</legend>
              {shellSettings.roof==="off"&&<form data-point onSubmit={e=>{e.preventDefault();if(!buildLevel)return;const d=new FormData(e.currentTarget),o=shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS;const n=(k:string)=>Number(d.get(k));const id=Array.from({length:100},(_,i)=>"roof@north~"+i).find(id=>!o.sections?.some(s=>s.id===id));if(!id)return;const next=upsertRoofSection(o,{id,levelId:buildLevel,kind:String(d.get("kind")) as import("./roofPresentation").RoofSection["kind"],ridge:String(d.get("ridge")) as "x"|"z",x:n("x"),z:n("z"),y:n("y"),width:n("w"),depth:n("d"),pitch:n("p")});if(next!==o)editShellSettings({...shellSettings,roofOptions:next});else setToolMessage("Invalid or overlapping roof section.");}}>
                <label>Type<select name="kind"><option value="gable">Pitched</option><option value="flat">Flat</option><option value="skillion">Skillion</option><option value="hip">Hip</option></select></label><label>Ridge direction<select name="ridge"><option value="x">X</option><option value="z">Y</option></select></label>
                {([["x","X (m)",0],["z","Y (m)",0],["y","Bearing height (m)",2.7],["w","Width (m)",4],["d","Depth (m)",4],["p","Pitch (deg)",22.5]] as const).map(([k,label,v])=><label key={k}>{label}<input name={k} type="number" data-axis={/^g?x$/.test(k)?"x":/^g?z$/.test(k)?"y":undefined} required step=".01" defaultValue={v}/></label>)}
                <button type="submit">Add roof section</button>
              </form>}
              {(shellSettings.roofOptions?.sections??[]).filter(s=>s.levelId===buildLevel).map(s=><fieldset key={s.id}><legend>{s.id} · {sectionArea(s).toFixed(2)} m²</legend>
                <form key={JSON.stringify(s)} data-point onSubmit={e=>{e.preventDefault();const d=new FormData(e.currentTarget),o=shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS;const n=(k:string)=>Number(d.get(k));const next=upsertRoofSection(o,{...s,x:n("x"),z:n("z"),y:n("y"),width:n("width"),depth:n("depth"),pitch:n("pitch"),kind:String(d.get("kind")) as typeof s.kind,ridge:String(d.get("ridge")) as typeof s.ridge});if(next!==o)editShellSettings({...shellSettings,roofOptions:next});else setToolMessage("Invalid or overlapping roof edit.");}}>
                  <label>Type<select name="kind" defaultValue={s.kind}><option value="gable">Pitched</option><option value="flat">Flat</option><option value="skillion">Skillion</option><option value="hip">Hip</option></select></label><label>Ridge<select name="ridge" defaultValue={s.ridge}><option value="x">X</option><option value="z">Y</option></select></label>
                  {([["x","X (m)"],["z","Y (m)"],["y","Height (m)"],["width","Width (m)"],["depth","Depth (m)"],["pitch","Pitch (deg)"]] as const).map(([k,label])=><label key={k}>{label}<input name={k} type="number" data-axis={k==="x"?"x":k==="z"?"y":undefined} required step=".01" defaultValue={s[k]}/></label>)}<button type="submit">Apply roof edit</button>
                </form><button type="button" onClick={()=>editShellSettings({...shellSettings,roofOptions:removeRoofSection(shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS,s.id)})}>Remove roof section (retain gables)</button>
              </fieldset>)}
              <p>{sectionSeams(shellSettings.roofOptions?.sections??[]).length} matching edges · {shell?.roofUnion?.joins.filter(j=>j.kind==="valley").length??0} resolved valley segments.</p>
            </fieldset>
            <fieldset><legend>Independent gable walls</legend>
              {(shell?.gableCandidates??[]).map(g=><button key={g.id} type="button" disabled={!!shellSettings.roofOptions?.gables?.some(v=>v.id===g.id)} onClick={()=>editShellSettings({...shellSettings,roofOptions:addGableDraft(shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS,g)})}>Install {g.id}</button>)}
              <form onSubmit={e=>{e.preventDefault();const d=new FormData(e.currentTarget),o=shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS;const n=(k:string)=>Number(d.get(k));const x=n("gx"),z=n("gz"),y=n("gy"),w=n("gw"),h=n("gh"),angle=n("ga")*Math.PI/180;if(!(w>0&&h>0))return;const k=Array.from({length:100},(_,i)=>"gable@north~"+i).find(id=>!o.gables?.some(g=>g.id===id));if(!k)return;const next=addGableDraft(o,{id:k,vertices:[[x,y,z],[x+w*Math.cos(angle),y,z+w*Math.sin(angle)],[x+w/2*Math.cos(angle),y+h,z+w/2*Math.sin(angle)]]});if(next!==o)editShellSettings({...shellSettings,roofOptions:next});}}>
                {([["gx","Start X (m)",0],["gz","Start Y (m)",0],["gy","Base height (m)",2.7],["gw","Width (m)",3],["gh","Rise (m)",1],["ga","Direction (deg)",0]] as const).map(([k,label,v])=><label key={k}>{label}<input name={k} type="number" data-axis={/^g?x$/.test(k)?"x":/^g?z$/.test(k)?"y":undefined} required step=".01" defaultValue={v}/></label>)}
                <button type="submit">Add independent gable</button>
              </form>
              {(shellSettings.roofOptions?.gables??[]).map(g=><fieldset key={g.id}><legend>{g.id} · {gableArea(g).toFixed(2)} m²</legend>
                {g.connection?<button type="button" onClick={()=>editShellSettings({...shellSettings,roofOptions:disconnectSectionGable(shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS,g.id)})}>Disconnect from roof (retain shape)</button>:<form onSubmit={e=>{e.preventDefault();const d=new FormData(e.currentTarget),o=shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS;const next=connectSectionGable(o,g.id,String(d.get("section")),String(d.get("end")) as "start"|"end");if(next!==o)editShellSettings({...shellSettings,roofOptions:next});else setToolMessage("Connection unavailable or already occupied.");}}><label>Roof section<select name="section">{(shellSettings.roofOptions?.sections??[]).filter(s=>s.levelId===buildLevel&&s.kind==="gable").map(s=><option key={s.id} value={s.id}>{s.id}</option>)}</select></label><label>End<select name="end"><option value="start">Start</option><option value="end">End</option></select></label><button type="submit">Snap gable to roof end</button></form>}
                <form onSubmit={e=>{e.preventDefault();const d=new FormData(e.currentTarget),o=shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS;const n=(k:string)=>Number(d.get(k));const next=transformGableDraft(o,g.id,n("dx"),n("dy"),n("dz"),n("ws"),n("hs"));if(next!==o)editShellSettings({...shellSettings,roofOptions:next});}}>
                  {([["dx","Move X (m)",0],["dy","Raise (m)",0],["dz","Move Y (m)",0],["ws","Width multiplier",1],["hs","Height multiplier",1]] as const).map(([k,label,v])=><label key={k}>{label}<input name={k} type="number" step=".01" required defaultValue={v}/></label>)}
                  <button type="submit" disabled={!!g.connection}>Apply gable edit</button>
                </form>
                <label>Cladding finish <select value={roofComponentMaterial(shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS,g.id)?.material??""} onChange={e=>{const o=shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS;const material=e.currentTarget.value as import("./roofPresentation").RoofMaterial;if(material)editShellSettings({...shellSettings,roofOptions:setRoofComponentMaterial(o,g.id,material,roofComponentMaterial(o,g.id)?.color??0xbcb8ac)});}}><option value="" disabled>Unspecified</option>{["steel","tile","painted","timber","aluminium"].map(m=><option key={m}>{m}</option>)}</select></label>
                <label>Colour <input type="color" value={"#"+(roofComponentMaterial(shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS,g.id)?.color??0xbcb8ac).toString(16).padStart(6,"0")} onChange={e=>{const o=shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS;editShellSettings({...shellSettings,roofOptions:setRoofComponentMaterial(o,g.id,roofComponentMaterial(o,g.id)?.material??"painted",parseInt(e.currentTarget.value.slice(1),16))});}}/></label>
                <button type="button" onClick={()=>editShellSettings({...shellSettings,roofOptions:removeGableDraft(shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS,g.id)})}>Remove gable</button>
              </fieldset>)}
            </fieldset>
            <fieldset><legend>Skylights · generated roof and ceiling</legend>
              <form onSubmit={e=>{e.preventDefault();const data=new FormData(e.currentTarget),options=shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS;const skylights=[...(options.skylights??[]),{id:crypto.randomUUID(),xM:Number(data.get("sky-x"))/1000,zM:Number(data.get("sky-z"))/1000,widthM:Number(data.get("sky-width"))/1000,depthM:Number(data.get("sky-depth"))/1000,operable:data.get("sky-operable")==="on",openDeg:0}];const roofOptions={...options,skylights};if(validRoofOptions(roofOptions))editShellSettings({...shellSettings,roofOptions});else setToolMessage("Invalid skylight dimensions or overlapping opening.");}}>
                <label>Skylight centre X (mm)<input name="sky-x" type="number" data-axis="x" data-unit="mm" required step="1"/></label><label>Skylight centre Y (mm)<input name="sky-z" type="number" data-axis="y" data-unit="mm" required step="1"/></label>
                <label>Skylight width (mm)<input name="sky-width" type="number" min="300" max="3000" required defaultValue="600"/></label><label>Skylight depth (mm)<input name="sky-depth" type="number" min="300" max="3000" required defaultValue="900"/></label>
                <label>Opening skylight<input name="sky-operable" type="checkbox"/></label>
                <button type="submit" disabled={!shell||shellSettings.roof==="off"||(shellSettings.roofOptions?.skylights?.length??0)>=12}>Install skylight</button>
              </form>
              {(shellSettings.roofOptions?.skylights??[]).map((f,i)=><fieldset key={f.id}><legend>Skylight {i+1}</legend>
                <form key={JSON.stringify(f)} data-point onSubmit={e=>{e.preventDefault();const data=new FormData(e.currentTarget),options=shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS,operable=data.get("sky-operable")==="on";const changed={...f,xM:Number(data.get("sky-x"))/1000,zM:Number(data.get("sky-z"))/1000,widthM:Number(data.get("sky-width"))/1000,depthM:Number(data.get("sky-depth"))/1000,operable,openDeg:operable?Number(data.get("sky-angle")):0};const roofOptions={...options,skylights:(options.skylights??[]).map(s=>s.id===f.id?changed:s)};if(validRoofOptions(roofOptions))editShellSettings({...shellSettings,roofOptions});else setToolMessage("Invalid skylight edit.");}}>
                  {([["sky-x","Centre X",f.xM],["sky-z","Centre Y",f.zM],["sky-width","Width",f.widthM],["sky-depth","Depth",f.depthM]] as const).map(([name,label,value])=><label key={name}>{label} (mm)<input name={name} type="number" data-axis={name==="sky-x"?"x":name==="sky-z"?"y":undefined} data-unit="mm" required step="1" defaultValue={Math.round(value*1000)}/></label>)}
                  <label>Opening skylight<input name="sky-operable" type="checkbox" defaultChecked={f.operable}/></label>
                  <label>Opening angle (degrees)<input name="sky-angle" type="number" min="0" max="45" required defaultValue={f.openDeg??0}/></label>
                  <button type="submit">Apply skylight edit</button>
                </form>
                {f.operable&&<button type="button" onClick={()=>{const options=shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS;editShellSettings({...shellSettings,roofOptions:{...options,skylights:(options.skylights??[]).map(s=>s.id===f.id?{...s,openDeg:(s.openDeg??0)>0?0:30}:s)}});}}>{(f.openDeg??0)>0?"Close":"Open"} skylight</button>}
                <button type="button" onClick={()=>{const options=shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS;editShellSettings({...shellSettings,roofOptions:{...options,skylights:(options.skylights??[]).filter(s=>s.id!==f.id)}});}}>Remove skylight</button>
              </fieldset>)}
              {shell?.skylightBlocked&&<p role="alert">Skylight layout cannot be cut into this roof and ceiling. Remove or reposition the opening. No holes have been applied.</p>}
              {shell?.skylights&&<p>{shell.skylights.fixtures.length} installed · {shell.skylights.fixtures.reduce((n,f)=>n+f.shaftAreaM2,0).toFixed(2)} m² light shaft lining.</p>}
            </fieldset>
            <label>Verandah supports <input type="checkbox" checked={!!shellSettings.roofOptions?.verandah} onChange={e=>{const options=shellSettings.roofOptions??DEFAULT_ROOF_OPTIONS;const {verandah:_,...base}=options;editShellSettings({...shellSettings,roofOptions:e.currentTarget.checked?{...base,verandah:{side:"south",depthM:2,postWidthM:.14,beamHeightM:.24,beamWidthM:.14}}:base});}}/></label>
            {shellSettings.roofOptions?.verandah&&<fieldset><legend>Verandah support geometry (nominal)</legend>
              <label>Side <select value={shellSettings.roofOptions.verandah.side} onChange={e=>{const options=shellSettings.roofOptions!;const side=e.currentTarget.value as NonNullable<typeof options.verandah>["side"];editShellSettings({...shellSettings,roofOptions:{...options,verandah:{...options.verandah!,side}}});}}>{["north","south","east","west"].map(side=><option key={side}>{side}</option>)}</select></label>
              {([{field:"depthM",label:"Depth",min:600,max:4000},{field:"postWidthM",label:"Post width",min:90,max:300},{field:"beamHeightM",label:"Beam height",min:140,max:450},{field:"beamWidthM",label:"Beam width",min:90,max:300}] as const).map(({field,label,min,max})=>{const curMm=Math.round(shellSettings.roofOptions!.verandah![field]*1000);return <label key={field}>{label} (mm)<input type="number" min={min} max={max} step="10" key={curMm} defaultValue={curMm} onBlur={e=>{const n=e.currentTarget.valueAsNumber;if(!Number.isFinite(n)||n<min||n>max){e.currentTarget.value=String(curMm);return;}const options=shellSettings.roofOptions!;editShellSettings({...shellSettings,roofOptions:{...options,verandah:{...options.verandah!,[field]:n/1000}}});}}/></label>;})}
            </fieldset>}
            <label>Concrete slab <input type="checkbox" checked={shellSettings.slabEnabled??shellSettings.roof!=="off"} onChange={e=>changeSlab(e.currentTarget.checked?shellSettings.slabMm:0)}/></label>
            <label>Slab thickness (mm) <input type="number" min="50" max="600" step="10" key={shellSettings.slabMm} defaultValue={shellSettings.slabMm} onBlur={e=>{const n=e.currentTarget.valueAsNumber;if(Number.isFinite(n)&&n>=50&&n<=600)changeSlab(n);else e.currentTarget.value=String(shellSettings.slabMm);}}/></label>
            {shellSettings.roof==="gable"&&trussPreview&&<p role="status">Concept framing: {trussPreview.stations} trusses ({trussPreview.scissorStations??0} raised-ceiling profiles), {trussPreview.rods.length} indicative tie-down rods.</p>}
            {shell?<p>{shell.floorM2.toFixed(2)} m² floor · {shell.ceilingM2.toFixed(2)} m² generated ceiling · {shell.roofM2.toFixed(2)} m² roof · {(shell.gableM2??0).toFixed(2)} m² independent gables · {shell.slabM3.toFixed(2)} m³ nominal slab.</p>:shellSettings.roof!=="off"?<p>Shell unavailable: close an exterior wall loop to generate slab and roof.</p>:null}
          </details>}

          <details className="footprint-tools" {...inBox("slabs")}><summary>Your slabs</summary>
            <p>Local design rectangles (driveway, patio, alfresco, garage), independent of the building shell.</p>
            <button type="button" disabled={!buildLevel || resizeEnabled || !!projection || independentSlabs.length >= 100}
              onClick={() => createLocalSlab("driveway")}>Add independent slab</button>
            {independentSlabs.map(s=>{const edit=(patch:Partial<IndependentSlab>)=>editLocalSlab(s,{...s,...patch});return <fieldset key={s.id} data-point><legend>{s.kind} · {s.levelId}</legend>
              <label>Type <select value={s.kind} onChange={e=>edit({kind:e.currentTarget.value as SlabKind})}>{SLAB_KINDS.map(k=><option key={k}>{k}</option>)}</select></label>
              {([["x","X (m)"],["z","Y (m)"],["widthM","Width (m)"],["depthM","Depth (m)"],["topM","Top elevation (m)"],["thicknessMm","Thickness (mm)"]] as const).map(([k,label])=><label key={k}>{label}<input type="number" data-axis={k==="x"?"x":k==="z"?"y":undefined} step={k==="thicknessMm"?10:.05} key={s[k]} defaultValue={s[k]} onBlur={e=>edit({[k]:e.currentTarget.valueAsNumber})}/></label>)}
              <label>Slab finish <select value={s.finish??"plain"} onChange={e=>edit({finish:e.currentTarget.value as SlabFinish})}>{SLAB_FINISHES.map(f=><option key={f} value={f}>{f}</option>)}</select></label>
              <details><summary>Corners ({slabCorners(s).length})</summary>{slabCorners(s).map((p,i)=><div key={i+":"+p.join()} className="corner-row" data-point><span>{i+1}</span>{([0,1] as const).map(k=><label key={k}>{k?"Y":"X"} (mm)<input type="number" step={10} data-axis={k?"y":"x"} data-unit="mm" data-mark-label={"Corner "+(i+1)} defaultValue={Math.round(p[k]*1000)} onBlur={e=>{const v=e.currentTarget.valueAsNumber/1000;if(!Number.isFinite(v)||Math.abs(v-p[k])<5e-4)return;const to:[number,number]=[...p];to[k]=v;const next=editSlabCorner(s,i,{to});if(next)editLocalSlab(s,next);else{e.currentTarget.value=String(Math.round(p[k]*1000));setToolMessage("That corner would make the sides cross.");}}}/></label>)}<button type="button" title="Add a corner after this one" onClick={()=>{const next=editSlabCorner(s,i,{insert:true});if(next)editLocalSlab(s,next);}}>Add</button><button type="button" disabled={slabCorners(s).length<=3} onClick={()=>{const next=editSlabCorner(s,i,{remove:true});if(next)editLocalSlab(s,next);}}>Remove</button></div>)}</details>
              <p>{slabArea(s).toFixed(2)} m² · {slabVolume(s).toFixed(3)} m³ nominal concrete</p>
              <button type="button" onClick={()=>deleteLocalSlab(s.id,s.levelId)}>Remove slab</button></fieldset>;})}
          </details>

          <div {...inBox("walls")}>{buildLevel && <LocalOutlinePanel key={"outline:"+scopeKey(manifest)+":"+buildLevel}
            walls={buildState.walls.filter(w=>w.levelId===buildLevel&&w.scopeKey===scopeKey(manifest))}
            blocked={!!(projection||resizeEnabled)}
            onEdit={(expected,edit)=>{enterMode("inspect");onBuildAction({kind:"edit-local-outline",expected,edit});}} />}</div>

          {levelCeilings.length > 0 && <div className="footprint-tools" {...inBox("rooms")}>
            <label>Edit room ceiling ({levelCeilings.length} rooms)
              <select value={activeCeilingForPanel?.proposalId ?? ""} onChange={e=>setSelectedCeilingId(e.currentTarget.value)}>
                {levelCeilings.map((c, idx) => <option key={c.proposalId} value={c.proposalId}>Room {idx + 1} · {c.proposalId}</option>)}
              </select>
            </label>
            {activeCeilingForPanel && <CeilingPolygonPanel key={activeCeilingForPanel.proposalId} ceiling={activeCeilingForPanel} blocked={!!(projection||resizeEnabled)} onEdit={polygon=>{enterMode("inspect");onBuildAction({kind:"reshape-ceiling",proposalId:activeCeilingForPanel.proposalId,polygon});}} onFeatures={features=>{enterMode("inspect");onBuildAction({kind:"adjust-ceiling",previous:activeCeilingForPanel,ceiling:{...activeCeilingForPanel,features}});}} onProfile={profile=>{enterMode("inspect");onBuildAction({kind:"adjust-ceiling",previous:activeCeilingForPanel,ceiling:{...activeCeilingForPanel,profile}});}}/>}
          </div>}

          <details className="footprint-tools" {...inBox("site")}><summary>Add another storey</summary><p>Choose the supporting level. Copy editable walls and ceilings or start blank; floor construction depth is provisionally 300 mm.</p><button type="button" disabled={!storeySupport||!!projection||resizeEnabled} onClick={()=>addDesignLevel(true)}>Copy selected storey above</button><button type="button" disabled={!storeySupport||!!projection||resizeEnabled} onClick={()=>addDesignLevel(false)}>Add blank storey above</button></details>
          <div {...inBox("rooms")}><FloorFinishPanel key={"floor-finish:"+scopeKey(manifest)+":"+buildLevel} state={buildState} scope={scopeKey(manifest)} level={buildLevel} blocked={!!projection||resizeEnabled||mode!=="inspect"} onAction={onBuildAction}/></div>
          <div {...inBox("walls")}><PreciseCommandPanel key={"precise-command:"+scopeKey(manifest)} state={buildState} level={buildLevel} blocked={!!projection||resizeEnabled||mode!=="inspect"} onAction={onBuildAction}/></div>
        </section>}

        {manifest && <section id="panel-items" {...inBox("items")} aria-label="Items">
          <div className="section-block catalogue-section">
            <ItemCataloguePanel key={manifest.scope.snapshotId} active={activeItem} items={placedItems}
              canUndo={!!catalogue?.draft.history.length} turn={catalogue?.turn ?? 0}
              onChoose={itemId => onItemAction({ kind: "choose", itemId })}
              onCancel={() => onItemAction({ kind: "done" })}
              onRotate={() => onItemAction({ kind: "rotate" })}
              onUndo={() => onItemAction({ kind: "undo" })}
              onEdit={(id,edit)=>onItemAction({kind:"edit-fixture",id,edit})}
              canRestoreOriginal={canRestoreOriginalFixture}
              onRestoreOriginal={id=>onItemAction({kind:"restore-fixture",id})}
              onRemove={id => { setLastEdit("place"); changeCatalogue(current => ({ ...current, draft: removeItem(current.draft, id) })); }} />
          </div>
          <div className="section-block">
            <CataloguePricingPanel scene={manifest} items={placedItems} authenticated={sourceCommandsEnabled} />
          </div>
        </section>}

        {manifest && visible && <section id="panel-review" {...inBox("check")} aria-label="Source and draft review">
          <VrDraftReviewPanel build={buildState} rate={vrRate} onRate={setVrRate}
            onSave={exportLocalVrDraft} onRestore={file=>{void reopenLocalVrDraft(file);}}
            status={vrDraftStatus}/>
          <div className="section-block">
            <h2>Local draft recovery</h2>
            <p className="muted">Optional browser-only autosave of draft walls, ceilings and catalogue items. No original PDFs or customer quantities are saved. Restore only against the same source snapshot.</p>
            <button type="button" onClick={toggleRecovery}>{recoveryScene===manifest?"Pause automatic recovery":"Enable automatic recovery"}</button>
            <button type="button" onClick={restoreRecovery}>Restore saved draft</button>
            <button type="button" onClick={discardRecovery}>Discard recovery</button>
          </div>
          <DesignReviewPanel scene={manifest} demo={isDemo} build={buildState} geometry={routedStudyGeometry} level={level} buildLevel={buildLevel} items={catalogue?.draft.items.length??0} slabs={independentSlabs.length} alternatives={alternatives} blocked={!!projection||resizeEnabled} onSave={saveAlternative} onRestore={loadAlternative} onRemove={id=>setAlternativeStore({scene:manifest,entries:alternatives.filter(a=>a.id!==id)})} study={assemblyStudy.study} status={vrDraftStatus}/>
          <details className="section-block"><summary>Service connections · review only</summary>
            <p>Place rough-in points first, then explicitly link matching endpoints. Lines show coordination lengths only, not engineered cable circuits or pipe falls.</p>
            <label>Service <select value={serviceKind} onChange={e=>{setServiceKind(e.currentTarget.value as ServiceKind);setServiceFrom("");setServiceTo("");}}><option value="electrical">Electrical</option><option value="water">Water</option><option value="drainage">Drainage</option></select></label>
            <label>From <select value={serviceFrom} onChange={e=>setServiceFrom(e.currentTarget.value)}><option value="">Select point</option>{serviceEndpoints.map(p=><option key={p.id} value={p.id}>{p.itemId} · {p.id}</option>)}</select></label>
            <label>To <select value={serviceTo} onChange={e=>setServiceTo(e.currentTarget.value)}><option value="">Select point</option>{serviceEndpoints.filter(p=>p.id!==serviceFrom).map(p=><option key={p.id} value={p.id}>{p.itemId} · {p.id}</option>)}</select></label>
            <button type="button" disabled={!!projection||resizeEnabled||serviceConnections.length>=500||!serviceEndpoints.some(p=>p.id===serviceFrom)||!serviceEndpoints.some(p=>p.id===serviceTo)||serviceFrom===serviceTo} onClick={()=>{setServiceStore({scene:manifest,connections:[...serviceConnections,{id:newPlacementId("service"),kind:serviceKind,from:serviceFrom,to:serviceTo}]});setServiceTo("");}}>Connect points</button>
            {serviceConnections.map(c=>{
              const update=(spec:ServiceSpec)=>setServiceStore({scene:manifest,connections:serviceConnections.map(link=>link.id===c.id?{...link,spec}:link)});
              const numeric=(field:"cableMm2"|"pipeDiameterMm"|"minimumFallPct",min:number,max:number,label:string)=><label>{label}<input type="number" min={min} max={max} step="any" value={c.spec?.[field]??""} onChange={e=>{const spec={...c.spec};if(!e.currentTarget.value){delete spec[field];update(spec);return;}const n=e.currentTarget.valueAsNumber;if(Number.isFinite(n)&&n>=min&&n<=max)update({...spec,[field]:n});}}/></label>;
              const route=serviceStudy.routes.find(p=>p.id===c.id);
              return <fieldset key={c.id}><legend>{c.kind} · {route?route.lengthM.toFixed(2)+" m":"Unresolved"}</legend>
                {c.kind==="electrical"?<><label>Circuit reference<input maxLength={80} value={c.spec?.circuitId??""} onChange={e=>{const spec={...c.spec};const value=e.currentTarget.value;if(value.trim())spec.circuitId=value;else delete spec.circuitId;update(spec);}}/></label>{numeric("cableMm2",.5,400,"Design cable cross-section (mm²)")}</>:numeric("pipeDiameterMm",10,600,"Design pipe diameter (mm)")}
                {c.kind==="drainage"&&<>{numeric("minimumFallPct",0,100,"Required design fall (%)")}<p>Observed minimum fall: {route?.fallPct===undefined?"Unresolved":route.fallPct.toFixed(2)+"%"}</p></>}
                <form onSubmit={e=>{e.preventDefault();const form=new FormData(e.currentTarget);try{const table=JSON.parse(String(form.get("approvedTable")??""));const demand=Number(form.get("demand"));const sized=route?sizeServiceConnection(c,route,{demand,table}):null;if(!sized){setVrDraftStatus("No approved size satisfies the route, demand and fall constraints.");return;}update(sized.spec??{});setVrDraftStatus("Selected from the entered approved capacity table. Designer verification required.");}catch{setVrDraftStatus("Invalid approved capacity table. Enter a JSON array of size, capacity and maxLengthM records.");}}}>
                  <label>Design demand ({c.kind==="electrical"?"A":"consistent with approved table"})<input name="demand" type="number" min=".001" step="any" required/></label>
                  <label>Project-approved capacity table (JSON)<textarea name="approvedTable" required maxLength={20000} placeholder={'[{"size":2.5,"capacity":15,"maxLengthM":20}]'}/></label>
                  <button type="submit" disabled={!route||!!projection||resizeEnabled}>Select approved size</button>
                  <p>Enter designer-approved, derated limits only. Example format is not a recommended specification. No engineering certification.</p>
                </form>
                <button type="button" onClick={()=>setServiceStore({scene:manifest,connections:serviceConnections.filter(p=>p.id!==c.id)})}>Remove connection</button>
              </fieldset>;
            })}
          </details>
          <AssemblyStudyPanel controller={assemblyStudy}/>
          <div className="section-block">
            <h2>Review source objects</h2>
            <label htmlFor="review-search">Find an object</label>
            <input id="review-search" type="search" value={inspection.search} maxLength={128}
              placeholder="Object ID, drawing or source reference" onChange={event => inspect({ search: event.currentTarget.value })} />
            <div className="review-fields">
              <label htmlFor="review-status">Evidence status
                <select id="review-status" value={inspection.reviewFilter}
                  onChange={event => inspect({ reviewFilter: event.currentTarget.value as ReviewFilter })}>
                  <option value="all">All objects</option><option value="verified">Verified only</option>
                  <option value="review">Needs review</option><option value="source-lines">Unknown-height walls</option>
                </select>
              </label>
              <label htmlFor="review-sheet">Drawing sheet
                <select id="review-sheet" value={sourceSheet} onChange={event => setSourceSheet(event.currentTarget.value)}>
                  <option value="">All sheets</option>{sheets.map(sheet => <option key={sheet} value={sheet}>{sheet}</option>)}
                </select>
              </label>
            </div>
            <div className="review-control-grid">
              <button type="button" disabled={!unresolved} onClick={() => handleSelect(nextReview(allForLevel, selectedId, -1))}>Previous issue</button>
              <button type="button" disabled={!unresolved} onClick={() => handleSelect(nextReview(allForLevel, selectedId, 1))}>Next issue</button>
              <button type="button" disabled={!selected} aria-pressed={!!isolateId}
                onClick={() => inspect({ isolateSelected: !isolateId })}>{isolateId ? "Clear isolation" : "Isolate selection"}</button>
              <button type="button" onClick={() => {
                inspect({ reviewFilter: "all", search: "", isolateSelected: false });
                setSourceSheet(""); handleSelect(null);
              }}>Clear filters</button>
            </div>
            <p className="muted">{summaries.total} shown · {summaries.verified} verified · {summaries.review} for review</p>
            {allForLevel.length > 0 && <label htmlFor="review-object">Selected object
              <select id="review-object" value={selected?.objectId ?? ""} onChange={event => handleSelect(event.currentTarget.value || null)}>
                <option value="">Select an object</option>
                {allForLevel.map(object => <option key={object.objectId} value={object.objectId}>{object.objectId} · {object.objectType}</option>)}
              </select>
            </label>}
            {!allForLevel.length && <p>No objects match the current filters.</p>}
          </div>

          {selected && <div className="section-block detail">
            <h2>{selected.objectId}</h2>
            <p><span className={selected.renderState === "verified" ? "pill verified" : "pill review"}>
              {selected.renderState === "verified" ? "Verified geometry" : "Requires review"}
            </span></p>
            <details>
              <summary>Source details</summary>
              <dl>
                <dt>Canonical ID</dt><dd>{selected.canonicalObjectId ?? "Unresolved"}</dd>
                <dt>Object revision</dt><dd>{selected.objectRevision || "Missing"}</dd>
                <dt>Type</dt><dd>{selected.objectType}</dd><dt>Level</dt><dd>{selected.levelId ?? "Unresolved"}</dd>
                <dt>Source drawing</dt><dd>{selected.source.sheet ?? "Missing"} / p. {selected.source.page ?? "?"}</dd>
                <dt>Source primitive</dt><dd>{selected.source.originalGeometryRef ?? "Unresolved"}</dd>
                {Object.entries(selected.dimensions).map(([key, value]) =>
                  <div key={key} className="dlrow"><dt>{key}</dt><dd>{value.toFixed(3)}</dd></div>)}
              </dl>
              <button className="review-source-copy" type="button" onClick={() => void copySelectedRef()}>Copy source reference</button>
              {clipboardMessage && <p role="status" className="muted">{clipboardMessage}</p>}
              <p className="quantity-links">Quantity references · {selected.quantityLinks.join(", ") || "None"}</p>
            </details>
            {selected.unresolvedIssues.length > 0 && <div className="issues">
              <strong>Unresolved evidence</strong>
              <ul>{selected.unresolvedIssues.map(issue => <li key={issue}>{issue.replace(/_/g, " ")}</li>)}</ul>
            </div>}
            <details>
              <summary>Source studies and verified edits</summary>
              {activeDraftState && <ReviewWorkbench key={manifest.scope.snapshotId} scene={manifest} selected={selected}
                selectedLevel={level} state={activeDraftState} onChange={state => { setLastEdit("source"); setDraftState(state); }} />}
              <CommandPreview key={`${visible.scope.snapshotId}:${selected.objectId}:${selected.objectRevision}`}
                workspace={visible} object={selected} authenticated={sourceCommandsEnabled}
                suggestion={activeDraftState ? draftHeightSuggestion(selected, activeDraftState, manifest) : null} />
            </details>
          </div>}

          <details className="section-block" ref={wallReviewPanel}>
            <summary>Wall construction drafts</summary>
            <WallAdditionPanel scene={manifest} authenticated={sourceCommandsEnabled}
              onSketch={setAddedWallSketch} reviewDraft={reviewDraft} reviewRequest={wallReview?.request ?? 0}
              onSaved={proposalId => onBuildAction({ kind: "saved", proposalId })}
              onExactDraft={(previous, wall) => onBuildAction({ kind: "adjust", previous, wall })}
              onBatchSketches={setAddedWallBatchSketches} />
          </details>

          {activeWallMoves && <details className="section-block vr-move-panel">
            <summary>Source wall position study</summary>
            <p className="muted">Drag a selected source wall with the headset grip, or nudge it with the arrow keys.</p>
            <label><input type="checkbox" checked={moveMode === "move"} disabled={!canMoveSource}
              onChange={event => {
                if (event.currentTarget.checked) {
                  enterMode("wall-move"); setMoveMode("move"); setLastEdit("wall-move");
                } else enterMode("inspect");
              }} /> Move source walls in a draft</label>
            {moveMode === "move" && <>
              <div className="review-control-grid">
                {([["Forward", 0, -.05], ["Back", 0, .05], ["Left", -.05, 0], ["Right", .05, 0]] as const).map(([label, x, z]) =>
                  <button type="button" key={label} disabled={!canMoveSelected}
                    onClick={() => selected && handleMoveDelta(selected.objectId, x, z)}>{label}</button>)}
                <button type="button" disabled={!activeWallMoves.moves.length}
                  onClick={() => { setWallMoveState(resetWallMoves(activeWallMoves)); setMoveError(null); setLastEdit("wall-move"); }}>
                  Reset wall positions
                </button>
              </div>
              {currentMove && <p className="muted">Offset · {currentMove.dx.toFixed(2)} m X / {currentMove.dz.toFixed(2)} m Z</p>}
              {moveError && <p className="error" role="alert">{moveError}</p>}
            </>}
          </details>}
          {activeNotes && <details className="section-block">
            <summary>Review notes</summary>
            <ReviewNotesPanel scene={manifest} selectedId={selected?.objectId ?? null}
              state={activeNotes} onChange={setReviewNotes}
              onSelect={id => {
                enterMode("inspect"); setInspection({ ...DEFAULT_INSPECTION });
                setLevel("all"); setSourceSheet(""); handleSelect(id);
                requestCamera(cameraRequest.mode, "selected");
              }} />
          </details>}
          <div className="section-block">
            <button type="button" disabled={!!projection || pcVrSession.presenting}
              onClick={() => { setCapture8k(false); setCaptureStatus(null); setCaptureSerial(value => value + 1); }}>Export review image</button>
            <button type="button" disabled={!!projection || pcVrSession.presenting} onClick={()=>{setCapture8k(true);setCaptureStatus("Rendering 8K review image…");setCaptureSerial(v=>v+1);}}>Export 8K review image (7680 x 4320)</button>
            {captureStatus && <p role="status" className="muted">{captureStatus}</p>}
          </div>
        </section>}

        <section id="panel-settings" hidden={toolbox!=="view"&&toolbox!=="framing"} aria-label="Display and headset settings">
          <details className="section-block" {...inBox("view")}>
            <summary>Headset setup</summary>
            <PcVr2SetupPanel session={pcVrSession} />
            {manifest && <div className="vr-teleport-panel">
              <label className="vr-teleport-toggle">
                <input type="checkbox" checked={mode === "teleport" && canTeleport} disabled={!canTeleport}
                  onChange={event => toggleTeleport(event.currentTarget.checked)} />
                Teleport to verified floors in VR
              </label>
              {!canTeleport && <p className="muted">Open an authenticated plan and show a verified floor to use teleport.</p>}
              {teleportMessage && <p role="status" className="muted">{teleportMessage}</p>}
            </div>}
          </details>
          <div className="section-block" {...inBox("view")}>
            <h2>Display</h2>
            <label htmlFor="lighting-mood">Lighting
              <select id="lighting-mood" value={lightingMood} onChange={event => setLightingMood(event.currentTarget.value as LightingMood)}>
                {Object.entries(VISUAL_PRESETS).map(([id, preset]) => <option key={id} value={id}>{preset.label}</option>)}
              </select>
            </label>
            <label><input type="checkbox" checked={previewLights} onChange={e=>setPreviewLights(e.currentTarget.checked)}/> Local fixture lights (preview)</label>
            <label htmlFor="render-quality">Render quality
              <select id="render-quality" value={renderQuality} onChange={event => setRenderQuality(event.currentTarget.value as RenderQuality)}>
                <option value="performance">Performance · lightest</option><option value="balanced">Realistic · recommended</option><option value="high">Ultra · PC VR</option>
              </select>
            </label>
            <label title="For PC VR (Link / Air Link) only: forces 1.2x XR scale & zero foveation. Leave unticked on standalone Quest 3 for smooth 72Hz.">
              <input type="checkbox" checked={lockHighVr} onChange={e => setLockHighVr(e.currentTarget.checked)} /> Lock Ultra VR Quality (PC VR Link only)
            </label>
            <label htmlFor="surface-detail">Wall surface detail
              <select id="surface-detail" value={surfaceDetail} onChange={event => setSurfaceDetail(event.currentTarget.value as SurfaceDetail)}>
                <option value="smooth">Smooth</option><option value="subtle">Subtle texture</option>
              </select>
            </label>
            <div className="review-control-toggles">
              {([["showGrid", "Grid"], ["showShadows", "Shadows"], ["showLabels", "Selected label"],
                ["showGhosts", "Ghost heights"], ["showDimensions", "Source dimensions"]] as const)
                .map(([key, label]) => <label key={key}><input type="checkbox" checked={inspection[key]}
                  onChange={event => inspect({ [key]: event.currentTarget.checked })} /> {label}</label>)}
            </div>
            {manifest && <p className="muted">{sourceDimensionCount(visible?.objects ?? [])} source dimension labels available.</p>}
          </div>
          {manifest && <div {...inBox("framing")}><ClashPanel clashes={clashes} input={clashInput} onShow={c => { setPlanPreview(false); requestCamera("walk", "scene", undefined, c.at); }} /></div>}
          <div className="section-block" {...inBox("framing")}><StandardsPanel windClass={windClass} onWindClass={setWindClass} compliance={auCompliance} jurisdiction={auJurisdiction} onJurisdiction={setAuJurisdiction} buildingClass={auBuildingClass} onBuildingClass={setAuBuildingClass} /></div>
        </section>
      </aside>
    </main>
  </div>;
}
