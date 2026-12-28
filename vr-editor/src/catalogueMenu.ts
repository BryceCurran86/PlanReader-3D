import {ISSUE_TYPES,ISSUE_LABELS,FLAG_KINDS,type IssueType} from "./reviewFlags.ts";
import type {ObjectGripMode} from "./objectEditHandles.ts";
import type {DraftGripMode} from "./draftEditHandles.ts";
import {SLAB_FINISHES} from "./independentSlabs.ts";
import {SLAB_SHAPES,SLAB_SHAPE_LABELS} from "./independentSlabs.ts";
import type {SlabShape,IndependentSlab,SlabKind,SlabAdjustment,SlabFinish} from "./independentSlabs.ts";
import type {FenceSettings,FenceStyle} from "./siteFence.ts";
import { activeStart, BUILD_TOOLS } from "./buildPlacement.ts";
import {wallAngleDegrees} from "./buildPlacement.ts";
import type { BuildAction, BuildState, PlacedWall, CeilingDraft, WallAxis, WallRotationPivot } from "./buildPlacement.ts";
import { CATALOGUE_GROUPS, ITEM_CATALOGUE, itemCanRotate } from "./itemCatalogue.ts";
import type { CatalogueItem,CatalogueGroup } from "./itemCatalogue.ts";
import {contextGroups,contextChoices,contextTitle,finishGroupLabel,localContextTarget} from "./contextFinishes.ts";
import type {FinishContext} from "./contextFinishes.ts";
import {DEFAULT_ROOF_OPTIONS,roofPartOptions,roofComponentMaterial,roofDimension,roofFacePitch} from "./roofPresentation.ts";
import type {RoofMaterial,RoofDimension} from "./roofPresentation.ts";
import type {ShellSettings} from "./connectedDraftShell.ts";
import {canEditFloorFixture,cabinetOptions} from "./itemPlacement.ts";
import type {ItemHit,FixtureEdit,Vector} from "./itemPlacement.ts";
import type {DoorHardwareFinish} from "./wallAdditionProtocol.ts";
import { VISIBLE_CONSTRUCTION_STAGES as CONSTRUCTION_STAGES, stageDetails } from "./constructionStages.ts";
import type { ConstructionStage } from "./constructionStages.ts";
import type { ControlMode, HistoryAction } from "./editorControls.ts";
import { budgetMoney,budgetHeadline } from "./vrAssemblyStudy.ts";
import {unverifiedOpeningCount} from "./vrDraftTakeoff.ts";
import type { ImmersiveBudget } from "./vrAssemblyStudy.ts";
import { WALL_PROFILES, wallAssembly, wallDimensionText } from "./wallProfiles.ts";
import type { WallAssembly, WallProfileId } from "./wallProfiles.ts";
import {CONSTRUCTION_LAYERS} from "./constructionLayers.ts";
import type {ConstructionLayer,LayerOverrides} from "./constructionLayers.ts";
import type {LiningBoard} from "./constructionLiningVisual.ts";

export type ItemAction =
  | {kind:"resize-fixture-edge";previous:import("./itemPlacement.ts").PlacedItem;axis:import("./itemPlacement.ts").FixtureEdge;opposite:boolean;amount:number}
  | {kind:"edit-fixture-group";ids:string[];edit:import("./itemPlacement.ts").FixtureGroupEdit}
  | {kind:"edit-cabinet";id:string;patch:Partial<import("./itemPlacement.ts").CabinetOptions>}
  | { kind: "choose"; itemId: string }
  | { kind:"apply-finish";itemId:string;hit:ItemHit;replaceId?:string }
  | {kind:"batch-wall-paint";itemId:string;hits:ItemHit[]}
  | {kind:"restore-surface";hit:ItemHit}
  | {kind:"restore-fixture";id:string}
  | {kind:"edit-fixture";id:string;edit:FixtureEdit;move?:{from:Vector;to:[number,number]};transform?:{size?:import("./itemPlacement.ts").FixtureSize;rotationDeg?:number}}
  | {kind:"remove-context-item";id:string}
  | { kind: "undo" | "redo" | "done" | "rotate" };
type BrowseAction = { kind: "toggle" } | { kind: "groups" } | { kind: "category" | "page" | "group-page"; step: number }
  | { kind: "choose-group"; index: number };
export type CabinetPage="home"|"dimensions"|"movement"|"fronts"|"finishes";
export type WorkspacePage="home"|"build"|"edit"|"finishes"|"furnish"|"view"|"review"|"settings"|"precision"|"comfort"|"advanced"|"walls"|"openings"|"rooms"|"slabs"|"roof"|"items"|"framing"|"site"|"nudge";
export type MenuAction =
  | {area:"workspace";page:WorkspacePage}
  /** The same plain controls the desktop has: nudge, stretch, group, square up, shapes. */
  | {area:"easy";action:"nudge";way:import("./NudgeCard.tsx").NudgeDirection}
  | {area:"easy";action:"stretch";end:0|1;longer:boolean}
  | {area:"easy";action:"step";mm:number}
  | {area:"easy";action:"whole"|"joined"|"group"|"square-up"|"delete"|"draw-slab"|"roof-space"}
  | {area:"easy";action:"slab";shape:SlabShape}
  | {area:"easy";action:"roof";roof:ShellSettings["roof"]}
  | {area:"workspace-recent";itemId:string}
  | {area:"floor-polygon";action:"start"|"finish"|"undo"|"cancel"|"material";itemId?:string}
  | {area:"object-grip";mode:ObjectGripMode}
  | {area:"ceiling-feature";action:"bulkhead"|"recess"|"led"|"finish"|"remove";finish?:"plaster"|"timber"|"dark"|"white"}
  | {area:"draft-grip";mode:DraftGripMode|"flatten"}
  | {area:"skylight";action:"install-fixed"|"install-operable"|"toggle"|"remove"|"adjust";field?:"xM"|"zM"|"widthM"|"depthM";delta?:number}
  | {area:"cabinet-page";page:CabinetPage}
  | {area:"opening-component";resize?:{field:"widthM"|"heightM";deltaMm:number};operation?:"open"|"close";material?:import("./wallAdditionProtocol.ts").OpeningCovering;frameColor?:number;glassFinish?:"clear"|"tinted"|"frosted";hardware?:DoorHardwareFinish}
  | {area:"roof-edit";postMove?:number;roof?:ShellSettings["roof"];pitch?:number;field?:RoofDimension;delta?:number;material?:RoofMaterial;color?:number}
  | {area:"context-edit";action:"wall"|"opening"|"move"|"stretch"|"slab"|"remove"|"install-door"|"install-window"|"split-wall"|"restore-surface"}
  | {area:"finish";action:"group"|"page"|"apply"|"back"|"close"|"hardware";group?:CatalogueGroup;step?:number;itemId?:string;hardware?:DoorHardwareFinish}
  | { area: "build"; action: BuildAction }
  | { area: "items"; action: ItemAction }
  | { area: "browse"; action: BrowseAction }
  | { area: "view"; stage?: ConstructionStage }
  | { area: "footprint"; reset?: boolean }
  | {area:"footprint-size";axis:"x"|"z";delta:number}
  | {area:"slab";mm?:number}
  | {area:"independent-slab";action:"add";kind:SlabKind}
  | {area:"independent-slab";action:"adjust";field:SlabAdjustment;delta:number}
  | {area:"independent-slab";action:"finish";finish:SlabFinish}
  | {area:"independent-slab";action:"remove"|"handles"}
  | {area:"fence";style?:FenceStyle;heightM?:number;color?:string;close?:boolean;gateAction?:"pedestrian"|"driveway"|"move"|"widen"|"narrow"|"remove"}
  | { area: "starter-object-reset"; id: string }
  | { area: "starter-reset"; action: "ask" | "cancel" | "confirm" }
  | { area: "history"; action: HistoryAction }
  | { area: "level"; id: string }
  | { area:"storey"; copy:boolean }
  | { area: "done" }
  | { area: "quest"; action: "grid" | "axis" | "nudge-size" | "pin" | "recenter" | "help" | "back" |
      "drag-gain" | "object-grid" | "magnet-distance" | "compact" | "next-stage" | "next-floor" | "openings" | "next-opening" |
      "teleport" | "save" | "review" | "overview" | "elevated-view" | "walk-speed" | "multi-select" | "group-paint" | "magnetic" | "clear-group" | "budget" | "budget-baseline" | "budget-clear" | "budget-page" | "wall-profiles" | "dimensions" | "layers" | "reset-layers" | "more-tools" | "hide-tools" | "ghost" | "lighting-night" | "lighting-on" | "all-dimensions" | "environment" | "home" | "quality" | "flag-wall" | "flag-roof" | "flag-gutter" | "flag-opening" | "flag-finish" | "flag-lighting" | "flag-other" | "flag-ceiling" | "flag-floor" | "flag-fixture" | "flag-fascia" | "flag-downpipe" | "flag-end-batch" | "flag-change-batch" | "flag-finish-mark" | "flag-undo-point" | "flag-cancel-mark" | "flag-use-area" | "flag-use-line" | "flag-use-point" | "flag-continue-mark" | "flag-menu" | "flag-existing" | "flag-remove" | "flag-classify-unclassified" | "flag-classify-missing" | "flag-classify-extra" | "flag-classify-incorrect_position" | "flag-classify-incorrect_size" | "flag-classify-incorrect_type" | "flag-classify-incorrect_material" }
  | {area:"layer";layer:ConstructionLayer}
  | {area:"lining";action:"board"|"inspect"}
  | { area:"wall-profile"; profile:WallProfileId }
  | { area: "number"; action: "start" | "digit" | "erase" | "clear" | "apply" | "cancel";
      field?: NumericDraftField; digit?: string }
  | { area: "wall-angle"; action:"step"|"pivot"|"connected"|"panel"; degrees?:number }
  | { area: "opening"; action: "drag" | "shift" | "width" | "height" | "mechanism" | "toggle" | "flip-hinge" | "flip-side";
      deltaMm: number }
  | { area: "draft"; action: "move" | "stretch" | "nudge" | "rotate" | "duplicate" | "delete";
      direction?: "left" | "right" | "forward" | "back" };

export type MenuButton = {
  label: string; x: number; y: number; w: number; h: number;
  action: MenuAction; active?: boolean; disabled?: boolean; swatch?: number;
};
export type MenuLayout = { title: string; width: number; height: number;
  note: string; subtitle?: string; buttons: MenuButton[];
  sections?: { label: string; y: number }[]; helpLines?: string[]; radial?:boolean };
export type NumericDraftField = "nudge" | "angle" | "length" | "height" | "x" | "z" |
  "opening-offset" | "opening-width" | "opening-height" | "opening-sill";
export type QuestMenuState = {
  workspace?:WorkspacePage;recentItems?:readonly string[];
  canDrawFloorPolygon?:boolean;
  floorPolygon?:{count:number;itemId:string;materials:readonly {id:string;label:string}[]};
  canResetStarter?: boolean;
  confirmStarterReset?: boolean;
  restoreStarterObjectId?: string;
  canRestoreOriginalFixture?: boolean;
  cabinetPage?:CabinetPage;
  shellSettings?:ShellSettings;
  fenceTools?:boolean;fence?:FenceSettings;hasSite?:boolean;
  flagRemoval?:boolean; flagDrawing?:{kind:string;shape:string;count:number;saved:number;issueLabel:string}; flagCategory?:boolean; flagClassify?:boolean; flagTargetLabel?:string;
  simpleHome?:boolean;outdoor?:boolean;quality?:"performance"|"balanced"|"high";finishContext?:FinishContext|null;finishGroup?:CatalogueGroup|null;finishPage?:number;activeFinishId?:string;hoverContext?:boolean;slabMm?:number;slabTools?:boolean;selectedSlab?:IndependentSlab;canAddSlab?:boolean;
  rotationPivot?:WallRotationPivot; connectedRotation?:boolean; angleTools?:boolean; feedback?:string;
  selectedWall: PlacedWall | null; selectedCeiling?:CeilingDraft|null; gripMode?:DraftGripMode; objectGripModes?:ObjectGripMode[];objectGripMode?:ObjectGripMode;objectTitle?:string;selectedFeature?:{led:boolean;finish?:string}; gridM: 0.05 | 0.1 | 0.25;
  axis: WallAxis; nudgeM: number; wholeSide?:boolean; canNudge?:boolean; nudgeEnds?:readonly [string,string]|null; grouped?:boolean; hasRoof?:boolean;
  pinned: boolean; help: boolean; deleteArmed: boolean;
  compact?: boolean; openingTools?: boolean; openingIndex?: number;
  canTeleport?:boolean; teleport?:boolean; overview?:boolean;
  elevatedView?:boolean; walkSpeed?:number; dragGain?:number; objectGrid?:number; ghost?:boolean; night?:boolean; previewLights?:boolean;
  multiSelect?:boolean; selectedCount?:number; roofSelectedCount?:number; fixtureGroupIds?:string[]; doorGroup?:{proposalId:string;openingId:string}[]; magnetic?:boolean; magnetDistance?:number;
  wallProfilesOpen?:boolean; nextWallAssembly?:WallAssembly; dimensions?:boolean; allDimensions?:boolean;
  layers?:LayerOverrides; layersOpen?:boolean; radial?:boolean;
  liningBoard?:LiningBoard; liningHidden?:boolean;
  budget?:ImmersiveBudget; budgetOpen?:boolean; budgetPage?:number;
  numeric?: {field:NumericDraftField;digits:string}|null;
};
type BrowserState = { open: boolean; category: number; page: number; groups?: boolean; groupPage?: number };
export const EMPTY_ITEM_BROWSER: BrowserState = { open: false, category: 0, page: 0 };
const optionsByGroup = CATALOGUE_GROUPS.map(([key]) => ITEM_CATALOGUE.filter(entry => entry.group === key));
const PER_PAGE = 6;
const WIDTH = 980;
const GROUPS_PER_PAGE = 12;
const lastGroupPage = Math.ceil(CATALOGUE_GROUPS.length / GROUPS_PER_PAGE) - 1;
const maxPage = (category: number) => Math.max(0, Math.ceil(optionsByGroup[category].length / PER_PAGE) - 1);

export function updateItemBrowser(state: BrowserState, action: BrowseAction): BrowserState {
  if (action.kind === "toggle") return { ...state, open: !state.open, groups: false };
  if (action.kind === "groups") return { ...state, open: true, groups: true,
    groupPage: Math.floor(state.category / GROUPS_PER_PAGE) };
  if (action.kind === "choose-group") return { ...state, open: true, groups: false,
    category: action.index, page: 0 };
  if (action.kind === "group-page") return { ...state,
    groupPage: Math.max(0, Math.min(lastGroupPage, (state.groupPage ?? 0) + action.step)) };
  if (action.kind === "category") return { ...state, page: 0,
    category: (state.category + action.step + CATALOGUE_GROUPS.length) % CATALOGUE_GROUPS.length };
  return { ...state, page: Math.max(0, Math.min(maxPage(state.category), state.page + action.step)) };
}

export function buildMenuLayout(
  build: BuildState, levelId: string | null, browser: BrowserState,
  item: CatalogueItem | undefined, itemUndo: boolean, turn: number, hint: string,
  stage: ConstructionStage = "finished", viewsOpen = false,
  footprint = { available: false, enabled: false, changed: false },
  interaction?: { mode: ControlMode; canUndo: boolean; canRedo: boolean; levels?: readonly string[]; level?: string; canAddStorey?:boolean },
  quest?: QuestMenuState,
): MenuLayout {
  const buttons: MenuButton[] = [];
  function add(label: string, x: number, y: number, w: number, h: number, action: MenuAction,
    settings: { active?: boolean; disabled?: boolean; swatch?: number } = {}) {
    buttons.push({ label, x, y, w, h, action, ...settings });
  }
  const browse = (action: BrowseAction): MenuAction => ({ area: "browse", action });
  const items = (action: ItemAction): MenuAction => ({ area: "items", action });
  const questAction = (action: Extract<MenuAction, {area:"quest"}>["action"]): MenuAction =>
    ({ area: "quest", action });
  if(quest?.flagRemoval){
    add("Continue removing",24,88,440,72,questAction("flag-continue-mark"));
    add("Finish removing",484,88,440,72,questAction("flag-end-batch"));
    return {buttons,title:"REMOVE ISSUE MARKERS",width:936,height:220,note:"Trigger an existing highlight to remove its issue, not the building object."};
  }
  if(quest?.flagDrawing){
    const d=quest.flagDrawing;
    add("Continue marking",24,88,440,72,questAction("flag-continue-mark"));
    add("Finish area ("+d.count+" corners)",484,88,440,72,questAction("flag-finish-mark"),{disabled:d.shape!=="plan-area"||d.count<3});
    add("Undo last point",24,170,440,72,questAction("flag-undo-point"),{disabled:d.count===0});
    add("Finish batch ("+d.saved+" saved)",484,170,440,72,questAction("flag-end-batch"));
    add("Outline an area",24,252,440,72,questAction("flag-use-area"));
    add("Mark a line",484,252,440,72,questAction("flag-use-line"));
    add("Mark a position",24,334,440,72,questAction("flag-use-point"));
    add("Change component / issue",484,334,440,72,questAction("flag-change-batch"));
    return {buttons,title:d.issueLabel+" "+d.kind.toUpperCase()+" ? "+d.saved+" saved",width:936,height:450,note:"Keep selecting. Each completed mark is saved separately. Finish batch when done."};
  }
  if(quest?.flagCategory){
    FLAG_KINDS.forEach((kind,i)=>add("Flag "+kind,24+(i%2)*460,88+Math.floor(i/2)*72,440,64,questAction(("flag-"+kind) as Extract<MenuAction,{area:"quest"}>["action"])));
    add("Cancel",484,530,440,64,questAction("hide-tools"));
    return {buttons,title:"WHAT COMPONENT IS WRONG?",width:936,height:640,note:"Choose a component, then what is wrong with it."};
  }
  if(quest?.flagClassify){
    ISSUE_TYPES.forEach((type,i)=>add(ISSUE_LABELS[type],24+(i%2)*460,88+Math.floor(i/2)*82,440,72,questAction(("flag-classify-"+type) as Extract<MenuAction,{area:"quest"}>["action"])));
    add("Cancel",484,334,440,72,questAction("hide-tools"));
    return {buttons,title:"CLASSIFY "+(quest.flagTargetLabel??"ISSUE"),width:936,height:450,note:"Choose what is wrong. The issue will be queued for source review."};
  }
  if(quest?.floorPolygon){
    const p=quest.floorPolygon;
    add("Continue picking corners",24,88,440,70,questAction("hide-tools"));
    add("Apply "+p.count+" corners",484,88,440,70,{area:"floor-polygon",action:"finish"},{disabled:p.count<3});
    add("Undo last corner",24,170,440,70,{area:"floor-polygon",action:"undo"},{disabled:!p.count});
    add("Cancel polygon",484,170,440,70,{area:"floor-polygon",action:"cancel"});
    p.materials.forEach((m,i)=>add(m.label,24+(i%2)*460,252+Math.floor(i/2)*76,440,66,{area:"floor-polygon",action:"material",itemId:m.id},{active:m.id===p.itemId}));
    return {buttons,title:"FLOOR FINISH POLYGON",width:936,height:280+Math.ceil(p.materials.length/2)*76,note:"Choose material. Close toolbox, aim at floor, trigger each corner. Open toolbox to finish."};
  }
  if(quest?.confirmStarterReset){
    add("Cancel",24,100,440,70,{area:"starter-reset",action:"cancel"});
    add("Restore starter house",484,100,440,70,{area:"starter-reset",action:"confirm"},{disabled:!quest.canResetStarter});
    return {buttons,title:"Restore the starter house?",width:936,height:245,note:"This resets the local house, finishes and site. Undo brings back your design."};
  }
  if(quest?.multiSelect&&quest.doorGroup?.length){
    const doors=quest.doorGroup;
    const colors=[["White",0xeeeae0],["Charcoal",0x363a3d],["Timber tone",0xa67d52]] as const;
    colors.forEach(([label,frameColor],i)=>add(label,24+i*300,88,288,64,{area:"opening-component",frameColor},{swatch:frameColor}));
    (["chrome","matte-black","brushed-brass","brushed-nickel"] as const).forEach((hardware,i)=>add(hardware,24+(i%2)*460,172+Math.floor(i/2)*74,440,64,{area:"opening-component",hardware}));
    (["widthM","heightM"] as const).forEach((field,j)=>[-50,50].forEach((deltaMm,i)=>add((field==="widthM"?"Width ":"Height ")+(deltaMm>0?"+50":"−50")+" mm",24+i*460,340+j*74,440,64,{area:"opening-component",resize:{field,deltaMm}})));
    add("Open all",24,500,440,64,{area:"opening-component",operation:"open"});add("Close all",484,500,440,64,{area:"opening-component",operation:"close"});
    add("Clear selection",24,574,440,64,questAction("clear-group"));add("Close toolbox",484,574,440,64,{area:"finish",action:"close"});
    return {buttons,title:"EDIT "+doors.length+" DOORS",width:936,height:660,note:"Resize, refinish or operate selected local doors."};
  }
  if(quest?.multiSelect&&quest.fixtureGroupIds?.length){
    const ids=quest.fixtureGroupIds;
    const actions:[string,import("./itemPlacement.ts").FixtureGroupEdit][]=[
      ["Left 100 mm",{kind:"move",dx:-.1,dz:0}],["Right 100 mm",{kind:"move",dx:.1,dz:0}],
      ["Forward 100 mm",{kind:"move",dx:0,dz:-.1}],["Back 100 mm",{kind:"move",dx:0,dz:.1}],
      ["Rotate 15°",{kind:"rotate",degrees:15}],["Rotate −15°",{kind:"rotate",degrees:-15}],
      ...(["widthM","heightM","depthM"] as const).flatMap(field=>[-.05,.05].map(delta=>[field.slice(0,-1)+(delta<0?" −50 mm":" +50 mm"),{kind:"resize",field,delta}] as [string,import("./itemPlacement.ts").FixtureGroupEdit]))
    ];
    actions.forEach(([label,edit],i)=>add(label,24+(i%3)*300,88+Math.floor(i/3)*74,288,64,items({kind:"edit-fixture-group",ids,edit})));
    add("Clear selection",24,390,440,64,questAction("clear-group"));
    add("Close toolbox",484,390,440,64,{area:"finish",action:"close"});
    return {buttons,title:"EDIT "+ids.length+" FITTINGS",width:936,height:490,note:"One validated group change and one undo. Close toolbox to select additional fittings."};
  }
  if(quest?.finishContext){
    const c=quest.finishContext,group=quest.finishGroup;
    if(c.component?.id.startsWith("opening-component:")){
      const label=c.component.label;
      if(label.toLowerCase().includes("frame")||label.toLowerCase().includes("jamb")||label.toLowerCase().includes("architrave"))([["White",0xeeeae0],["Charcoal",0x363a3d],["Silver",0xaeb5bb],["Black",0x202224],["Timber tone",0xa67d52]] as const).forEach(([name,color],i)=>add(name,24+(i%2)*460,88+Math.floor(i/2)*74,440,64,{area:"opening-component",frameColor:color},{swatch:color}));
      else if(label==="Window glass")(["clear","tinted","frosted"] as const).forEach((glassFinish,i)=>add(glassFinish,24+(i%2)*460,88+Math.floor(i/2)*74,440,64,{area:"opening-component",glassFinish}));
      else if(label==="Door hardware")(["chrome","matte-black","brushed-brass","brushed-nickel"] as const).forEach((hardware,i)=>add(hardware,24+(i%2)*460,88+Math.floor(i/2)*74,440,64,{area:"opening-component",hardware}));
      const trim=/frame|jamb|architrave/i.test(label);
      if(trim)(["painted-timber","clear-timber","powder-coated-aluminium","brushed-metal"] as const).forEach((material,i)=>add(material,24+(i%2)*460,320+Math.floor(i/2)*74,440,64,{area:"opening-component",material}));
      add("Close",24,trim?478:330,900,64,{area:"finish",action:"close"});
      return {buttons,title:label,width:936,height:trim?570:430,note:"Edit this opening component independently."};
    }
    const skyId=c.component?.id.startsWith("draft-component:skylight:")?c.component.id.slice("draft-component:skylight:".length):null;
    const sky=quest.shellSettings?.roofOptions?.skylights?.find(s=>s.id===skyId);
    if(sky){
      let y=88;
      for(const [field,label] of [["xM","X position"],["zM","Y position"],["widthM","Width"],["depthM","Depth"]] as const){
       add(label+" −100 mm ("+Math.round(sky[field]*1000)+")",24,y,440,64,{area:"skylight",action:"adjust",field,delta:-.1});
       add(label+" +100 mm",484,y,440,64,{area:"skylight",action:"adjust",field,delta:.1});y+=74;
      }
      if(sky.operable){add((sky.openDeg??0)>0?"Close skylight":"Open skylight",24,y,440,64,{area:"skylight",action:"toggle"});y+=74;}
      add("Remove skylight",24,y,440,64,{area:"skylight",action:"remove"});add("Close toolbox",484,y,440,64,{area:"finish",action:"close"});
      return {buttons,title:"SKYLIGHT",width:936,height:y+100,note:"Validated position and size adjustments · 100 mm increments."};
    }
    const part=c.component&&roofPartOptions(c.component.id),settings=quest.shellSettings;
    if(part&&settings){
      const options=settings.roofOptions??DEFAULT_ROOF_OPTIONS;
      const materials: [string,RoofMaterial,number][]=part==="roof"||part==="skin"?[["Charcoal steel","steel",0x31363a],["Surfmist steel","steel",0xd9d9cc],["Terracotta tile","tile",0xa34d36],["Slate tile","tile",0x62666a]]:part==="gable"||part==="soffit"?[["White paint","painted",0xf2efe6],["Grey paint","painted",0x90989a],["Natural timber","timber",0x9e724a],["Charcoal","painted",0x383e42]]:[["Charcoal steel","steel",0x31363a],["White aluminium","aluminium",0xe9e7dd],["Grey aluminium","aluminium",0x878f96],["Black steel","steel",0x222527]];
      materials.forEach(([label,material,color],i)=>add(label,24+(i%2)*460,92+Math.floor(i/2)*74,440,64,{area:"roof-edit",material,color},{swatch:color,active:roofComponentMaterial(options,c.component!.id)?.color===color&&roofComponentMaterial(options,c.component!.id)?.material===material}));
      let y=278;
      const dimension=(label:string,field:RoofDimension,min:number,max:number)=>{
        const value=roofDimension(options,c.component!.id,field),step=field==="pipePosition"?.05:field==="pipeDiameterM"?.01:.025,unit=field==="pipePosition"?"%":" mm",factor=field==="pipePosition"?100:1000;
        add(label+" −"+Math.round(step*factor)+unit+" ("+Math.round(value*factor)+")",24,y,440,64,{area:"roof-edit",field,delta:-step},{disabled:value-step<min-1e-6});
        add(label+" +"+Math.round(step*factor)+unit,484,y,440,64,{area:"roof-edit",field,delta:step},{disabled:value+step>max+1e-6});y+=74;
      };
      if(part==="roof"||part==="gable"||part==="skin"){
        const pitch=part==="roof"?roofFacePitch(options,c.component!.id,settings.pitchDeg):settings.pitchDeg;
        add("Pitch −2.5° ("+pitch+"°)",24,y,440,64,{area:"roof-edit",pitch:-2.5},{disabled:settings.roof!=="gable"||pitch<=5});
        add("Pitch +2.5°",484,y,440,64,{area:"roof-edit",pitch:2.5},{disabled:settings.roof!=="gable"||pitch>=60});y+=74;
        add("Flat roof",24,y,440,64,{area:"roof-edit",roof:"flat"},{active:settings.roof==="flat"});add("Pitched gable",484,y,440,64,{area:"roof-edit",roof:"gable"},{active:settings.roof==="gable"});y+=74;
      }
      if(part==="roof"){add("Install fixed skylight",24,y,440,64,{area:"skylight",action:"install-fixed"});add("Install opening skylight",484,y,440,64,{area:"skylight",action:"install-operable"});y+=74;}
      if(part==="roof"||part==="skin"||part==="soffit")dimension("Overhang","overhangM",.05,1.2);
      if(part==="fascia")dimension("Fascia height","fasciaM",.075,.35);
      if(part==="gutter"){dimension("Gutter width","gutterWidthM",.075,.30);dimension("Gutter depth","gutterDepthM",.05,.25);}
      if(part==="verandah-post"){add("Move along beam −5%",24,y,440,64,{area:"roof-edit",postMove:-.05});add("Move along beam +5%",484,y,440,64,{area:"roof-edit",postMove:.05});y+=74;}
      if(part==="ridge")dimension("Capping width","ridgeWidthM",.10,.60);
      if(part==="bargeboard")dimension("Bargeboard height","bargeHeightM",.075,.35);
      if(part==="downpipe"){dimension("Diameter","pipeDiameterM",.05,.20);dimension("Position along eave","pipePosition",.05,.95);}
      add("Close",24,y,900,64,{area:"finish",action:"close"});
      return {buttons,title:contextTitle(c),width:936,height:y+100,sections:[{label:"MATERIAL / FINISH",y:74},{label:"GEOMETRY",y:260}],note:"Changes rebuild local design geometry. Dimensions are nominal, not structural certification."};
    }
    const cabinet=c.entry&&cabinetOptions(c.entry);
    if(cabinet&&c.entry&&!group){
      const id=c.entry.id,page=quest.cabinetPage??"home";let y=88;
      const edit=(label:string,patch:Partial<import("./itemPlacement.ts").CabinetOptions>,i:number)=>add(label,24+(i%2)*460,88+Math.floor(i/2)*84,440,74,items({kind:"edit-cabinet",id,patch}));
      const moves:[string,FixtureEdit][]=[["Rotate 90°","rotate"],["Left 100 mm","left"],["Right 100 mm","right"],["Forward 100 mm","forward"],["Back 100 mm","back"],["Duplicate","duplicate"]];
      if(page==="home"){
        const pages:[string,CabinetPage][]=[["Dimensions","dimensions"],["Move / rotate","movement"],["Doors / handles","fronts"],["Colours / benchtop","finishes"]];
        pages.forEach(([label,page],i)=>add(label,24+(i%2)*460,88+Math.floor(i/2)*84,440,74,{area:"cabinet-page",page}));
        const finish=contextGroups(c)[0];if(finish)add("Catalogue finishes",24,256,440,74,{area:"finish",action:"group",group:finish});
        add("Remove selection",484,256,440,74,{area:"context-edit",action:"remove"});y=342;
      }else if(page==="dimensions"){
        (["widthM","heightM","depthM"] as const).forEach((field,i)=>{const label=field.slice(0,-1);edit(label+" −50 ("+Math.round(cabinet[field]*1000)+" mm)",{[field]:cabinet[field]-.05},i*2);edit(label+" +50 mm",{[field]:cabinet[field]+.05},i*2+1);});y=342;
      }else if(page==="movement"){
        moves.forEach(([label,edit],i)=>add(label,24+(i%2)*460,88+Math.floor(i/2)*84,440,74,items({kind:"edit-fixture",id,edit})));y=342;
      }else if(page==="fronts"){
        edit("Flat front",{front:"flat"},0);edit("Shaker front",{front:"shaker"},1);edit("Fluted front",{front:"fluted"},2);edit("Handleless",{handle:"none"},3);edit("Bar handle",{handle:"bar"},4);edit("Knob",{handle:"knob"},5);y=342;
      }else{
        edit("White front",{frontColor:0xeeeae0},0);edit("Oak tone front",{frontColor:0xad8965},1);edit("Black hardware",{handleColor:0x252525},2);edit("Brass hardware",{handleColor:0xb99b63},3);edit("White benchtop",{topColor:0xf0ece2},4);edit("Dark benchtop",{topColor:0x424447},5);y=342;
      }
      if(page==="home"&&quest.canRestoreOriginalFixture){
        add("Return fitting to original",24,y,440,68,items({kind:"restore-fixture",id}));
        y+=76;
      }
      if(page!=="home")add("Back to cabinet",24,y,440,68,{area:"cabinet-page",page:"home"});
      add("Close",484,y,440,68,{area:"finish",action:"close"});
      return {buttons,title:contextTitle(c)+" · "+page,width:936,height:y+102,note:"Edit only this cabinet. Resize is checked against walls and fittings."};
    }
    const groups=quest.multiSelect&&c.hit.target==="wall"?contextGroups(c).filter(g=>g==="paint"):contextGroups(c);
    const page=Math.max(0,quest.finishPage??0);
    const target=localContextTarget(c),localWall=target&&build.walls.find(w=>w.proposalId===target.id&&w.levelId===levelId),localCeiling=target&&build.ceilings.find(w=>w.proposalId===target.id&&w.levelId===levelId);
    const editRows:{label:string;action:MenuAction}[]=[];
    if(!c.entry&&!c.component&&quest.restoreStarterObjectId===target?.id&&quest.restoreStarterObjectId){
      editRows.push({label:"Return to original geometry",action:{area:"starter-object-reset",id:quest.restoreStarterObjectId}});
    }
    if(!c.entry&&!c.component&&(localWall||localCeiling||c.hit.hostId?.startsWith("draft-floor:")||c.hit.hostId?.startsWith("draft-room-floor:")))editRows.push({label:"Return to original finishes",action:{area:"context-edit",action:"restore-surface"}});
    if(target?.kind==="wall"&&localWall)editRows.push({label:"Edit geometry · move / size",action:{area:"context-edit",action:"wall"}},{label:"Install door",action:{area:"context-edit",action:"install-door"}},{label:"Install window",action:{area:"context-edit",action:"install-window"}},{label:"Split at selected point",action:{area:"context-edit",action:"split-wall"}});
    if(target?.kind==="opening"&&localWall?.openings.some(o=>o.openingId===target.openingId))editRows.push({label:"Edit frame / opening",action:{area:"context-edit",action:"opening"}});
    if(target?.kind==="ceiling"&&localCeiling)editRows.push({label:"Move ceiling",action:{area:"context-edit",action:"move"}},{label:"Stretch ceiling",action:{area:"context-edit",action:"stretch"}});
    if(c.hit.hostId?.startsWith("draft-floor:"))editRows.push({label:"Concrete slab",action:{area:"context-edit",action:"slab"}});
    if(c.entry&&quest.canRestoreOriginalFixture)editRows.push({label:"Return fitting to original",action:items({kind:"restore-fixture",id:c.entry.id})});
    if(c.entry)editRows.push({label:"Remove selection…",action:{area:"context-edit",action:"remove"}});
    function contextRows(y:number){if(quest?.multiSelect)return 0;editRows.forEach((e,i)=>add(e.label,24+(i%2)*460,y+Math.floor(i/2)*78,440,68,e.action));return editRows.length?Math.ceil(editRows.length/2)*78:0;}
    if(group){
      const choices=contextChoices(c,group),max=Math.max(0,Math.ceil(choices.length/6)-1),p=Math.min(page,max);
      choices.slice(p*6,p*6+6).forEach((item,i)=>add(item.label,24+(i%2)*460,88+Math.floor(i/2)*84,440,74,{area:"finish",action:"apply",itemId:item.id},{active:(quest.activeFinishId??c.entry?.itemId)===item.id,swatch:item.visual.color}));
      add("Back",24,354,210,68,{area:"finish",action:"back"});
      add("Previous",250,354,210,68,{area:"finish",action:"page",step:-1},{disabled:p===0});
      add("Next",476,354,210,68,{area:"finish",action:"page",step:1},{disabled:p===max});
      add("Close",702,354,210,68,{area:"finish",action:"close"});
      const editing=!!c.entry&&canEditFloorFixture(c.entry);
      if(editing){const actions:[string,FixtureEdit][]=[["Rotate 90°","rotate"],["X −100","left"],["X +100","right"],["Y −100","forward"],["Y +100","back"],["Duplicate","duplicate"]];actions.forEach(([label,edit],i)=>add(label,24+i*150,438,142,64,items({kind:"edit-fixture",id:c.entry!.id,edit})));}
      const height=editing?560:476;const extra=contextRows(height-28);
      return {buttons,title:(quest.multiSelect&&c.hit.target==="wall"?`Paint ${quest.selectedCount??0} selected walls`:contextTitle(c))+" · "+finishGroupLabel(group)+" "+(p+1)+"/"+(max+1),width:936,height:height+extra,note:editing?"Change finish or edit this fitting · movement in mm, local design.":"Choose a finish to apply directly to the selected item or face."};
    }
    const max=Math.max(0,Math.ceil(groups.length/8)-1),p=Math.min(page,max);
    groups.slice(p*8,p*8+8).forEach((g,i)=>add(finishGroupLabel(g),24+(i%2)*460,86+Math.floor(i/2)*74,440,64,{area:"finish",action:"group",group:g}));
    if(c.hit.target==="opening"&&c.hit.opening?.door&&c.hit.hostId.startsWith("opening:")&&groups.length<=4){
      const finishes=[["Chrome",0xc4ced4,"chrome"],["Matte black",0x292c2e,"matte-black"],["Brushed brass",0xb99b63,"brushed-brass"],["Brushed nickel",0xaaa9a4,"brushed-nickel"]] as const;
      finishes.forEach(([label,swatch,hardware],index)=>{const i=groups.length+index;add("Handle · "+label,24+(i%2)*460,86+Math.floor(i/2)*74,440,64,{area:"finish",action:"hardware",hardware},{swatch});});
    }
    add("Tools",24,394,210,65,{area:"finish",action:"back"});
    add("Previous",250,394,210,65,{area:"finish",action:"page",step:-1},{disabled:p===0});
    add("Next",476,394,210,65,{area:"finish",action:"page",step:1},{disabled:p===max});
    add("Close",702,394,210,65,{area:"finish",action:"close"});
    const extra=contextRows(484);
    return {buttons,title:contextTitle(c),width:936,height:512+extra,sections:[{label:"FINISHES",y:75},...(extra?[{label:"GEOMETRY & INSTALLATION",y:475}]:[])],note:quest.hoverContext?"Aim at this toolbox to choose; point back at the object to grab it.":"Choose a category. Existing fixtures retain their position."};
  }
  if(quest?.fenceTools&&quest.fence){
    const f=quest.fence;
    const styles=[["Timber","timber"],["COLORBOND","colorbond"],["Exposed blockwork","block"],["Rendered blockwork","rendered"]] as const;
    styles.forEach(([label,style],i)=>add(label,24+(i%2)*460,88+Math.floor(i/2)*78,440,68,{area:"fence",style},{active:f.style===style,disabled:!quest.hasSite}));
    add("Height −100 mm",24,250,440,68,{area:"fence",heightM:Math.max(.6,Math.round((f.heightM-.1)*10)/10)},{disabled:!quest.hasSite||f.heightM<=.6});
    add("Height +100 mm",484,250,440,68,{area:"fence",heightM:Math.min(3,Math.round((f.heightM+.1)*10)/10)},{disabled:!quest.hasSite||f.heightM>=3});
    const colours=[["Charcoal","#42484a"],["Natural timber","#a47b54"],["Grey","#969894"],["Cream","#e7ddc7"]] as const;
    colours.forEach(([label,color],i)=>add(label,24+(i%2)*460,328+Math.floor(i/2)*78,440,68,{area:"fence",color},{active:f.color===color,swatch:parseInt(color.slice(1),16),disabled:!quest.hasSite}));
    const gateActions=[["Place pedestrian gate","pedestrian"],["Place driveway gate","driveway"],["Move gate","move"],["Remove gate","remove"],["Widen gate 100 mm","widen"],["Narrow gate 100 mm","narrow"]] as const;
    gateActions.forEach(([label,gateAction],i)=>add(label,24+(i%2)*460,490+Math.floor(i/2)*78,440,68,{area:"fence",gateAction},{disabled:!quest.hasSite||i>=2&&!f.gates?.length}));
    add("Back",24,730,900,68,{area:"fence",close:true});
    return {buttons,title:"PROPERTY FENCE · "+Math.round(f.heightM*1000)+" mm",width:936,height:860,note:quest.hasSite?"Choose a gate operation, then aim at the actual fence and trigger.":"Create a site boundary first."};
  }
  if(quest?.slabTools){
    const addHistoryButtons = (y: number) => {
      add("Undo",24,y,440,62,{area:"history",action:"undo"},{disabled:!interaction?.canUndo});
      add("Redo",484,y,440,62,{area:"history",action:"redo"},{disabled:!interaction?.canRedo});
    };
    const selected=quest.selectedSlab;
    if(selected){
      const rows:[string,SlabAdjustment,number][]=[["Width −250", "widthM",-.25],["Width +250","widthM",.25],["Depth −250","depthM",-.25],["Depth +250","depthM",.25],["Thickness −25","thicknessMm",-25],["Thickness +25","thicknessMm",25],["X −250","x",-.25],["X +250","x",.25],["Y −250","z",-.25],["Y +250","z",.25]];
      rows.forEach(([label,field,delta],i)=>add(label,24+i%2*460,88+Math.floor(i/2)*70,440,62,{area:"independent-slab",action:"adjust",field,delta}));
      add("Drag handles",24,448,440,66,{area:"independent-slab",action:"handles"});add(quest.deleteArmed?"Confirm remove":"Remove slab…",484,448,440,66,{area:"independent-slab",action:"remove"});
      SLAB_FINISHES.forEach((finish,i)=>add(finish,24+i%2*460,526+Math.floor(i/2)*70,440,62,{area:"independent-slab",action:"finish",finish},{active:(selected.finish??"plain")===finish}));
      addHistoryButtons(666);
      return {buttons,title:selected.kind.toUpperCase()+" SLAB · "+selected.widthM.toFixed(2)+" × "+selected.depthM.toFixed(2)+" m · "+selected.thicknessMm+" mm",width:936,height:894,note:"Changes in mm · illustrative finish, local design only."};
    }
    const mm=quest.slabMm??0;
    add(mm?"Concrete slab · "+mm+" mm":"Add 100 mm concrete slab",24,88,900,74,{area:"slab",mm:mm||100},{active:!!mm});
    add("−25 mm",24,174,440,74,{area:"slab",mm:Math.max(50,mm-25)},{disabled:mm<=50});add("+25 mm",484,174,440,74,{area:"slab",mm:Math.min(600,mm+25)},{disabled:!mm||mm>=600});
    add("Remove slab",24,260,440,74,{area:"slab",mm:0},{disabled:!mm});add("Back",484,260,440,74,{area:"slab"});
    (["house","garage","driveway","alfresco"] as const).forEach((kind,i)=>add("Add "+kind+" slab",24+i%2*460,346+Math.floor(i/2)*74,440,66,{area:"independent-slab",action:"add",kind},{disabled:!quest.canAddSlab}));
    addHistoryButtons(494);
    return {buttons,title:"CONCRETE SLABS",width:936,height:582,note:"Shell slab or independent 3 × 3 m slabs. Nominal design only."};
  }
  if(footprint.enabled&&quest){
    add("Width −500 mm",24,88,440,74,{area:"footprint-size",axis:"x",delta:-.5});add("Width +500 mm",484,88,440,74,{area:"footprint-size",axis:"x",delta:.5});
    add("Depth −500 mm",24,174,440,74,{area:"footprint-size",axis:"z",delta:-.5});add("Depth +500 mm",484,174,440,74,{area:"footprint-size",axis:"z",delta:.5});
    add("Reset preview",24,260,440,74,{area:"footprint",reset:true});add("Apply / done",484,260,440,74,{area:"footprint"});
    return {buttons,title:"RESIZE BUILDING FOOTPRINT",width:936,height:406,note:"Drag green corners / gold edges or use 500 mm steps. Apply before further wall edits."};
  }
  // A compact category workspace is the default VR path. Legacy layouts remain
  // reachable under Advanced, and active modal workflows retain priority.
  if(quest?.workspace&&quest.workspace!=="advanced"&&!quest.flagCategory&&!quest.flagClassify&&!quest.finishContext&&!quest.layersOpen&&!quest.wallProfilesOpen&&!quest.budgetOpen&&!quest.help&&!quest.numeric&&!quest.angleTools&&!quest.openingTools&&!quest.multiSelect&&!viewsOpen&&!browser.open&&!footprint.enabled&&!(quest.workspace==="home"&&(quest.selectedWall||quest.selectedCeiling||quest.objectGripModes?.length))){
    const page=quest.workspace, canDraw=!!levelId&&!footprint.changed;
    if(page==="nudge"){
      const go=(label:string,x:number,y:number,w:number,action:MenuAction,settings={})=>add(label,x,y,w,66,action,settings),off={disabled:!quest.canNudge},mm=Math.round(quest.nudgeM*1000);
      [10,50,100,500].forEach((v,i)=>go(v+" mm",24+i*178,88,166,{area:"easy",action:"step",mm:v},{active:mm===v}));go("Type "+([10,50,100,500].includes(mm)?"a size":mm+" mm"),736,88,176,{area:"number",action:"start",field:"nudge"},{active:![10,50,100,500].includes(mm)});
      const way=(label:string,x:number,y:number,w:import("./NudgeCard.tsx").NudgeDirection)=>go(label,x,y,190,{area:"easy",action:"nudge",way:w},off);
      way("Away",224,172,"forward");way("Left",24,250,"left");way("Right",424,250,"right");way("Closer",224,328,"back");way("Raise",722,172,"up");way("Lower",722,250,"down");
      let y=412;if(quest.nudgeEnds)quest.nudgeEnds.forEach((name,i)=>{go(name+" longer",24,y,440,{area:"easy",action:"stretch",end:i as 0|1,longer:true});go(name+" shorter",484,y,428,{area:"easy",action:"stretch",end:i as 0|1,longer:false});y+=78;});
      go(quest.wholeSide?"Moves the whole side":"Moves one piece",24,y,288,{area:"easy",action:"whole"},{active:quest.wholeSide});go(quest.grouped?"Ungroup walls":"Group whole side",324,y,288,{area:"easy",action:"group"},{disabled:!quest.selectedWall});go("Delete",624,y,288,{area:"easy",action:"delete"},off);y+=78;
      go("Undo",24,y,288,{area:"history",action:"undo"},{disabled:!interaction?.canUndo});go("Home",324,y,288,{area:"workspace",page:"home"});go("Close",624,y,288,questAction("hide-tools"));
      return {buttons,title:"NUDGE BY "+mm+" MM",width:936,height:y+90,note:quest.canNudge?"Moves what you picked, as you are facing it.":"Close this, pick a wall, slab, door, window or fitting, then come back."};
    }
    const hasWall=build.walls.some(w=>w.levelId===levelId),canMove=hasWall||build.ceilings.some(c=>c.levelId===levelId);
    type Entry={label:string;action:MenuAction;disabled?:boolean;active?:boolean;swatch?:number};
    const q=(label:string,action:Extract<MenuAction,{area:"quest"}>["action"],disabled=false):Entry=>({label,action:questAction(action),disabled});
    const nav=(label:string,page:WorkspacePage):Entry=>({label,action:{area:"workspace",page}});
    const tool=(id:typeof BUILD_TOOLS[number]["id"],label:string,enabled=canDraw):Entry=>({label,action:{area:"build",action:{kind:"tool",tool:id}},disabled:!enabled});
    const entry=(label:string,action:MenuAction,disabled=false):Entry=>({label,action,disabled});
    const groups=entry("All materials & fixtures",browse({kind:"groups"}));
    const finishKinds=new Set(["surface","trim","timber","roof-component"]);
    const isFinish=(i:CatalogueItem)=>finishKinds.has(i.visual.kind);
    const recent=(finish:boolean)=>(quest.recentItems??[]).flatMap(id=>{const found=ITEM_CATALOGUE.find(i=>i.id===id);return found&&isFinish(found)===finish?[{label:found.label,action:{area:"workspace-recent",itemId:id} as MenuAction,swatch:found.visual.color}]:[]}).slice(0,3);
    const category=(key:CatalogueGroup,label:string):Entry=>entry(label,browse({kind:"choose-group",index:CATALOGUE_GROUPS.findIndex(g=>g[0]===key)}));
    const pages:Record<Exclude<WorkspacePage,"advanced">,Entry[]>={
      home:[nav("Walls","walls"),nav("Doors & windows","openings"),nav("Rooms","rooms"),nav("Slabs","slabs"),nav("Roof","roof"),nav("Items","items"),nav("Framing","framing"),nav("View","view"),nav("Site","site"),nav("Check","review"),nav("Finishes","finishes"),nav("Nudge","nudge")],
      walls:[tool("wall","Draw a wall"),tool("move","Move",canDraw&&hasWall),tool("stretch","Stretch",canDraw&&hasWall),entry(quest.wholeSide?"Moves the whole side":"Moves one piece",{area:"easy",action:"whole"}),entry(quest.connectedRotation===false?"Walls move alone":"Walls stay joined",{area:"easy",action:"joined"}),entry("Square up walls",{area:"easy",action:"square-up"},!hasWall),q("Pick several walls","multi-select",!hasWall),q("Wall construction","wall-profiles")],
      openings:[tool("door","Door",canDraw&&hasWall),tool("window","Window",canDraw&&hasWall),tool("frame","Open frame",canDraw&&hasWall),tool("opening-move","Slide opening",canDraw&&build.walls.some(w=>w.levelId===levelId&&w.openings.length>0))],
      rooms:[tool("ceiling","Flat ceiling"),tool("ceiling-polygon","Ceiling corner by corner"),entry("Fit ceilings and floors",{area:"build",action:{kind:"sync-auto-ceilings"}},!hasWall),entry("Floor finish polygon",{area:"floor-polygon",action:"start"},!canDraw||!quest.canDrawFloorPolygon),category("floors","Floor coverings"),category("paint","Paint")],
      slabs:[entry("Draw any shape",{area:"easy",action:"draw-slab"},!quest.canAddSlab),...SLAB_SHAPES.map(shape=>entry(SLAB_SHAPE_LABELS[shape],{area:"easy",action:"slab",shape},!quest.canAddSlab)),entry("House slab",{area:"slab"})],
      roof:[...(["off","flat","gable"] as const).map(roof=>({label:roof==="off"?"No roof":roof==="flat"?"Flat roof":"Pitched roof",action:{area:"easy",action:"roof",roof} as MenuAction,active:quest.shellSettings?.roof===roof})),category("roofing","Roof finishes"),entry("Climb into the roof",{area:"easy",action:"roof-space"},!quest.hasRoof)],
      items:[nav("Furniture and fixtures","furnish"),nav("Paint and finishes","finishes"),groups],
      framing:[{label:stage==="framing"?"Show finished house":"Show every timber",action:{area:"view",stage:stage==="framing"?"finished":"framing"},active:stage==="framing"},entry("Construction stages",{area:"view"}),q("Construction layers","layers"),entry("Climb into the roof",{area:"easy",action:"roof-space"},!quest.hasRoof)],
      site:[entry("Property fence",{area:"fence"}),entry("Add blank storey",{area:"storey",copy:false},!interaction?.canAddStorey||!canDraw),entry("Copy storey above",{area:"storey",copy:true},!interaction?.canAddStorey||!canDraw)],
      nudge:[],
      build:[tool("wall","Wall"),tool("door","Door",canDraw&&hasWall),tool("window","Window",canDraw&&hasWall),tool("frame","Open frame",canDraw&&hasWall),tool("ceiling","Flat ceiling"),tool("ceiling-polygon","Ceiling polygon"),entry("Concrete slabs",{area:"slab"}),entry("Property fence",{area:"fence"}),entry("Add blank storey",{area:"storey",copy:false},!interaction?.canAddStorey||!canDraw),entry("Copy storey above",{area:"storey",copy:true},!interaction?.canAddStorey||!canDraw)],
      edit:[tool("move","Move",canDraw&&canMove),tool("stretch","Stretch",canDraw&&canMove),tool("opening-move","Slide opening",canDraw&&build.walls.some(w=>w.levelId===levelId&&w.openings.length>0)),q("Multi-select","multi-select",!canMove||footprint.changed),q("Wall construction","wall-profiles"),nav("Advanced edit","advanced")],
      finishes:[category("paint","Paint"),category("floors","Floor coverings"),category("walls","Wall coverings"),category("roofing","Roof finishes"),entry("Floor finish polygon",{area:"floor-polygon",action:"start"},!canDraw||!quest.canDrawFloorPolygon),groups,...recent(true)],
      furnish:[category("furniture","Furniture"),category("cabinets","Cabinetry"),category("bathroom","Bathroom"),category("lights","Lighting"),category("window-coverings","Curtains & blinds"),groups,...recent(false)],
      view:[q(quest.elevatedView?"Walkthrough":"Bird's-eye","elevated-view"),q(quest.overview?"Hide plan":"Floor plan","overview"),q("Next storey","next-floor",!(interaction?.levels&&interaction.levels.length>1)),entry("Construction stages",{area:"view"}),q("Construction layers","layers"),q(quest.outdoor?"Hide landscape":"Show landscape","environment"),q(quest.night?"Daylight":"Night view","lighting-night"),q(quest.previewLights?"Lights off":"Lights on","lighting-on"),q(quest.dimensions?"Hide dimensions":"Show dimensions","dimensions"),q(quest.allDimensions?"Hide all dimensions":"Show all dimensions","all-dimensions")],
      review:[q("Flag issue","flag-menu"),q("Classify issue","flag-existing"),q("Remove flags","flag-remove"),q("Live budget","budget"),q("Save design","save")],
      settings:[q("Quality: "+(quest.quality??"balanced"),"quality"),nav("Precision & snapping","precision"),nav("Movement & comfort","comfort"),q("Recenter","recenter"),q("Help","help"),nav("Advanced tools","advanced"),...(quest.canResetStarter?[entry("Reset starter house",{area:"starter-reset",action:"ask"})]:[])],
      precision:[q("Drag gain: "+(quest.dragGain??1),"drag-gain"),q("Snap: "+(quest.objectGrid===0?"off":Math.round((quest.objectGrid??.01)*1000)+" mm"),"object-grid"),q(quest.magnetic===false?"Magnetic off":"Magnetic on","magnetic"),q("Attraction: "+Math.round((quest.magnetDistance??.22)*1000)+" mm","magnet-distance"),q("Grid "+Math.round(quest.gridM*1000)+" mm","grid"),q("Axis "+quest.axis,"axis"),q("Nudge "+Math.round(quest.nudgeM*1000)+" mm","nudge-size")],
      comfort:[q("Walk speed: "+(quest.walkSpeed??1.2)+" m/s","walk-speed"),q(quest.ghost?"Solid walls":"Ghost mode","ghost"),q(quest.teleport?"Exit teleport":"Teleport","teleport",!quest.canTeleport&&!quest.teleport),q("Recenter","recenter")]

    };
    const entries=pages[page].filter(e=>!e.disabled),columns=page==="home"?3:2;
    const width=936,gap=12,pad=24,bw=(width-2*pad-gap*(columns-1))/columns;
    entries.forEach((e,i)=>add(e.label,pad+(i%columns)*(bw+gap),78+Math.floor(i/columns)*78,bw,66,e.action,{active:e.active,swatch:e.swatch}));
    const y=88+Math.ceil(entries.length/columns)*78;
    if(page==="home"){
      const footer=[entry("Undo",{area:"history",action:"undo"},!interaction?.canUndo),entry("Redo",{area:"history",action:"redo"},!interaction?.canRedo),q("Cost","budget"),q("Save","save"),nav("Settings","settings"),q("Close","hide-tools")];
      const fw=(width-2*pad-5*gap)/6;
      footer.forEach((e,i)=>add(e.label,pad+i*(fw+gap),y,fw,60,e.action,{disabled:e.disabled}));
    }else{
      add("Home",pad,y,288,60,{area:"workspace",page:"home"});
      add(page==="settings"?"Advanced":"Settings",324,y,288,60,{area:"workspace",page:page==="settings"?"advanced":"settings"});
      add("Close",624,y,288,60,questAction("hide-tools"));
    }
    return {buttons,title:page==="home"?"PLANREADER":page.toUpperCase(),width,height:y+90,note:page==="home"?"Select a category. Right grip: object finishes.":"Choose an available tool."};
  }
  if(quest?.simpleHome&&!quest.layersOpen&&!quest.wallProfilesOpen&&!quest.budgetOpen&&!quest.help&&!quest.numeric&&!quest.angleTools&&!quest.openingTools&&!quest.multiSelect&&!viewsOpen&&!browser.open&&!footprint.enabled){
    if(quest.objectGripModes?.length&&!build.tool&&!item){
      const labels:Record<ObjectGripMode,string>={all:"All grips",move:"Move",resize:"Stretch / resize",rotate:"Rotate",vertical:"Height / thickness"};
      quest.objectGripModes.forEach((mode,i)=>add(labels[mode],24+(i%2)*460,88+Math.floor(i/2)*86,440,76,{area:"object-grip",mode},{active:quest.objectGripMode===mode}));
      let y=100+Math.ceil(quest.objectGripModes.length/2)*86;
      if(quest.selectedFeature){const f=quest.selectedFeature;add(f.led?"LED strip: ON":"LED strip: OFF",24,y,440,68,{area:"ceiling-feature",action:"led"},{active:f.led});add("Remove feature",484,y,440,68,{area:"ceiling-feature",action:"remove"});y+=78;(["plaster","timber","dark","white"] as const).forEach((finish,i)=>add(finish,24+(i%2)*460,y+Math.floor(i/2)*74,440,66,{area:"ceiling-feature",action:"finish",finish},{active:(f.finish??"plaster")===finish}));y+=148;}
      add("Home",24,y,288,68,questAction("home"));add("Nudge by a number",324,y,288,68,{area:"workspace",page:"nudge"});add("Close",624,y,288,68,questAction("hide-tools"));
      return {buttons,title:quest.objectTitle??"OBJECT WORKBENCH",width:936,height:y+110,note:"Choose an operation, then drag. Right grip: materials and detailed controls."};
    }
    const selected=quest.selectedWall&&!build.tool&&!item;
    const ceiling=quest.selectedCeiling&&!build.tool&&!item;
    const entries:{label:string;action:MenuAction;disabled?:boolean}[]=selected?[
      {label:"Move wall",action:{area:"draft-grip",mode:"move"}},
      {label:"Nudge by a number",action:{area:"workspace",page:"nudge"}},
      {label:"Stretch wall",action:{area:"draft-grip",mode:"stretch"}},
      {label:"Rotate wall",action:{area:"draft-grip",mode:"rotate"}},
      {label:"Height",action:{area:"draft-grip",mode:"height"}},
      {label:"Doors & windows",action:questAction("openings"),disabled:!quest.selectedWall?.openings.length},
      {label:"Thickness",action:{area:"draft-grip",mode:"thickness"}},
      {label:quest.deleteArmed?"Confirm remove":"Remove wall",action:{area:"draft",action:"delete"}},
      ...(quest.restoreStarterObjectId&&quest.restoreStarterObjectId===quest.selectedWall?.proposalId?[{label:"Return to original geometry",
        action:{area:"starter-object-reset",id:quest.restoreStarterObjectId} as const}]:[]),
    ]:ceiling?[
      {label:"Move ceiling",action:{area:"draft-grip",mode:"move"}},
      {label:"Nudge by a number",action:{area:"workspace",page:"nudge"}},
      {label:"Stretch ceiling",action:{area:"draft-grip",mode:"stretch"}},
      {label:"Raise one side / rake",action:{area:"draft-grip",mode:"rake"},disabled:quest.selectedCeiling?.profile?.kind==="vaulted"},
      {label:"Flatten ceiling",action:{area:"draft-grip",mode:"flatten"},disabled:!quest.selectedCeiling?.profile},
      {label:"Whole ceiling height",action:{area:"draft-grip",mode:"height"}},
      {label:"Add dropped bulkhead",action:{area:"ceiling-feature",action:"bulkhead"},disabled:(quest.selectedCeiling?.features?.length??0)>=8},
      {label:"Add raised feature",action:{area:"ceiling-feature",action:"recess"},disabled:(quest.selectedCeiling?.features?.length??0)>=8},
      {label:"More tools",action:questAction("more-tools")},
    ]:[
      {label:"Build / edit",action:questAction("more-tools")},
      {label:"Materials & fixtures",action:browse({kind:"groups"})},
      {label:"Plan / walkthrough",action:questAction("elevated-view")},
      {label:quest.outdoor?"Grass & sky: ON":"Grass & sky: OFF",action:questAction("environment")},
      {label:"Construction stages",action:{area:"view"}},
      {label:"Budget",action:questAction("budget")},
      {label:quest.slabMm?"Concrete slab · "+quest.slabMm+" mm":"Concrete slabs",action:{area:"slab"}},
      ...(quest.canResetStarter?[{label:"Reset starter house…",action:{area:"starter-reset",action:"ask"} as const}]:[]),
    ];
    const relevant=quest.workspace?entries.filter(e=>!e.disabled):entries;
    relevant.forEach((e,i)=>add(e.label,24+(i%2)*460,88+Math.floor(i/2)*86,440,76,e.action,{disabled:e.disabled,active:e.action.area==="draft-grip"&&e.action.mode===quest.gripMode}));
    const footer=98+Math.ceil(relevant.length/2)*86;
    add("Undo",24,footer,210,70,{area:"history",action:"undo"},{disabled:!interaction?.canUndo});
    add("Redo",250,footer,210,70,{area:"history",action:"redo"},{disabled:!interaction?.canRedo});
    add(selected?"Advanced":ceiling?"Home":quest.quality==="performance"?"Performance":quest.quality==="high"?"Ultra":"Realistic",476,footer,210,70,questAction(selected?"more-tools":ceiling?"home":"quality"));
    add("Close",702,footer,210,70,questAction("hide-tools"));
    return {buttons,title:selected?"WALL WORKBENCH":ceiling?"CEILING WORKBENCH":"PLANREADER · TOOL TRAY",width:936,height:footer+122,note:selected||ceiling?"Choose an operation, then drag its small grips. Right grip: finishes.":"Left grip: tools · Right grip on an object: finishes · Trigger: choose"};
  }
  if(quest?.layersOpen){
    CONSTRUCTION_LAYERS.forEach(([id,label],i)=>add(label+" · "+(quest.layers?.[id]??"auto").toUpperCase(),20+(i%2)*475,85+Math.floor(i/2)*67,455,58,{area:"layer",layer:id},{active:quest.layers?.[id]==="show"}));
    const bottom=85+Math.ceil(CONSTRUCTION_LAYERS.length/2)*67+8;
    add("Reset to stage defaults",20,bottom,455,60,questAction("reset-layers"));
    add("Back",495,bottom,455,60,questAction("layers"));
    return {buttons,title:"CONSTRUCTION LAYERS",width:WIDTH,height:bottom+120,note:"Select a layer to cycle Auto → Show → Hide. Overrides do not change quantities."};
  }
  if(quest?.radial&&!quest.layersOpen&&!quest.wallProfilesOpen&&!quest.budgetOpen&&!quest.help&&!quest.numeric&&!quest.angleTools&&!quest.openingTools&&!quest.multiSelect&&!viewsOpen&&!browser.open&&!footprint.enabled){
    const canDraw=!!levelId&&!footprint.changed;
    const hasWall=build.walls.some(w=>w.levelId===levelId);
    const selected=quest.selectedWall&&!build.tool&&!item&&!footprint.changed?quest.selectedWall:null;
    const radialTools:{label:string;action:MenuAction;disabled?:boolean}[]=selected?[
      {label:"Angle",action:{area:"wall-angle",action:"panel"}},
      {label:"Move",action:{area:"draft",action:"move"}},
      {label:"Stretch",action:{area:"draft",action:"stretch"}},
      {label:"Openings",action:questAction("openings"),disabled:!selected.openings.length},
      {label:"Assembly",action:questAction("wall-profiles")},
      {label:"Undo",action:{area:"history",action:"undo"},disabled:!interaction?.canUndo},
      {label:"More edits",action:questAction("more-tools")},
      {label:"New tools",action:questAction("back")},
    ]:[
      {label:"Wall",action:{area:"build",action:{kind:"tool",tool:"wall"}},disabled:!canDraw},
      {label:"Door",action:{area:"build",action:{kind:"tool",tool:"door"}},disabled:!canDraw||!hasWall},
      {label:"Window",action:{area:"build",action:{kind:"tool",tool:"window"}},disabled:!canDraw||!hasWall},
      {label:"Ceiling points",action:{area:"build",action:{kind:"tool",tool:"ceiling-polygon"}},disabled:!canDraw},
      {label:"Items",action:browse({kind:"groups"})},
      {label:"3D view",action:questAction("elevated-view")},
      {label:"Layers",action:questAction("layers")},
      {label:"More tools",action:questAction("more-tools")},
    ];
    radialTools.forEach((entry,i)=>{
      const angle=i*Math.PI/4-Math.PI/2;
      add(entry.label,330+Math.cos(angle)*218-76,330+Math.sin(angle)*218-34,152,68,entry.action,{disabled:entry.disabled});
    });
    add("Close",254,295,152,70,questAction("hide-tools"));
    return {buttons,title:selected?"EDIT SELECTED WALL":"QUICK TOOLS",width:660,height:660,note:"Aim or right stick · trigger",radial:true};
  }
  if(quest?.wallProfilesOpen){
    const a=wallAssembly(quest.selectedWall?.assembly??quest.nextWallAssembly);
    WALL_PROFILES.forEach((profile,i)=>add(profile.label+" · "+profile.thicknessMm+" mm",20+(i%2)*475,95+Math.floor(i/2)*76,455,66,{area:"wall-profile",profile:profile.id},{active:a.profile===profile.id}));
    add("Back",495,399,455,66,questAction("wall-profiles"));
    return {buttons,title:quest.selectedWall?"CHANGE WALL ASSEMBLY":"WALL CONSTRUCTION",width:WIDTH,height:530,note:"Nominal design profiles only · choose actual construction; imported wall types remain unverified."};
  }
  if(quest?.budgetOpen&&quest.budget){
    const b=quest.budget;
    const pages=Math.max(1,Math.ceil(b.trades.length/4)),page=Math.min(pages-1,Math.max(0,quest.budgetPage??0));
    const lines=[budgetHeadline(b),"Local draft only · excludes original source and unpriced work",
      b.walls+" walls · "+b.ceilings+" ceilings",
      "Materials: "+budgetMoney(b.material)+"   Labour: "+budgetMoney(b.labour),
      "Change vs baseline: "+(b.delta===null?"Not available":budgetMoney(b.delta)),
      ...b.trades.slice(page*4,page*4+4).map(t=>t.trade+": "+budgetMoney(t.cents)+(t.partial?" (partial)":""))];
    add("Back to tools",20,520,225,62,questAction("budget"));
    add("Capture baseline",256,520,225,62,questAction("budget-baseline"),{disabled:b.status==="disabled"||b.status==="invalid"});
    add("Clear baseline",492,520,225,62,questAction("budget-clear"),{disabled:!b.hasBaseline});
    add("Next trades "+(page+1)+"/"+pages,728,520,225,62,questAction("budget-page"),{disabled:pages===1});
    return {buttons,title:"LIVE CONSTRUCTION BUDGET",width:WIDTH,height:650,helpLines:lines,
      note:unverifiedOpeningCount(build)>0?"Unverified opening dimensions affect this draft budget. Not a customer quote.":
        "Rates and assumptions are entered in desktop review. Not a customer quote."};
  }
  if (quest?.numeric && (quest.selectedWall || quest.numeric.field === "nudge")) {
    const { field, digits } = quest.numeric;
    const number = (action: Extract<MenuAction,{area:"number"}>["action"],digit?:string): MenuAction =>
      ({area:"number",action,digit});
    const keys = ["7","8","9","4","5","6","1","2","3","-","0","⌫"];
    for (const [i,key] of keys.entries()) add(key,
      20+(i%3)*315,118+Math.floor(i/3)*67,300,58,
      key==="⌫"?number("erase"):number("digit",key),
      {disabled:key==="-"&&!["x","z"].includes(field)});
    add(field==="angle"?"Apply angle °":"Apply exact mm",20,405,300,65,number("apply"),{disabled:!digits||digits==="-"});
    add("Clear",338,405,300,65,number("clear"));
    add("Cancel",655,405,300,65,number("cancel"));
    return {buttons,title:(field==="nudge"?"NUDGE BY":field==="z"?"EXACT Y":"EXACT "+field.toUpperCase())+" · "+(digits||"—")+(field==="angle"?"°":" mm"),
      width:WIDTH,height:530,note:field==="angle"?"Enter 0–360 degrees. Fixed pivot: "+(quest.rotationPivot??"start")+".":"Enter millimetres. Invalid sizes or openings cannot be applied.",
      sections:[{label:"DRAFT ONLY · TRIGGER A NUMBER",y:99}]};
  }
  if (quest?.help) {
    add("Back to tools", 20, 455, 260, 74, questAction("help"));
    return { buttons, title: "Quest 3 · quick controls", width: WIDTH, height: 570,
      note: "Everything here is local draft review until an authenticated save.",
      helpLines: [
        "Left grip: tool tray. Right grip on object: finishes.",
        "Left stick: walk/strafe. Right stick: snap turn.",
        "Trigger: point, select, confirm or place.",
        "Choose Wall, pick start and end; a corner glows when snapped.",
        "Select a purple draft wall to open precision controls.",
        "Select wall, choose Grab / Move, hold trigger and move your hand.",
        "Use Nudge for 50/100/250 mm adjustments.",
        "Grid and Axis change the next draft wall's alignment.",
      ] };
  }
  if (quest?.multiSelect && !viewsOpen && !browser.open && !footprint.enabled && !footprint.changed) {
    const roofCount=quest.roofSelectedCount??0,count=quest.selectedCount??0;
    const edit=(action:Extract<MenuAction,{area:"draft"}>["action"],direction?:Extract<MenuAction,{area:"draft"}>["direction"]):MenuAction=>({area:"draft",action,direction});
    const controls:{label:string;action:MenuAction;disabled?:boolean}[]=[
      {label:"Single select",action:questAction("multi-select")},
      ...(quest.budget?[{label:"Live budget",action:questAction("budget")}]:[]),
      {label:roofCount?"Edit selected components":"Paint selected walls",action:questAction("group-paint"),disabled:!(count||roofCount)},
      {label:"Clear selection",action:questAction("clear-group"),disabled:!(count||roofCount)},
      {label:"Magnetic "+(quest.magnetic===false?"off":"on"),action:questAction("magnetic")},
      {label:"Attraction "+Math.round((quest.magnetDistance??.22)*1000)+"mm",action:questAction("magnet-distance")},
      {label:"Step "+Math.round(quest.nudgeM*1000)+"mm",action:questAction("nudge-size")},
      ...(["left","right","forward","back"] as const).map(direction=>({label:"Nudge "+direction,action:edit("nudge",direction),disabled:!count})),
      {label:"Rotate group 90°",action:edit("rotate"),disabled:!count},
      {label:"Duplicate group",action:edit("duplicate"),disabled:!count},
      {label:quest.deleteArmed?"Confirm delete":"Delete group…",action:edit("delete"),disabled:!count},
      {label:"Undo",action:{area:"history",action:"undo"},disabled:!interaction?.canUndo},
      {label:"Redo",action:{area:"history",action:"redo"},disabled:!interaction?.canRedo},
    ];
    for(const [i,e] of controls.entries())add(e.label,20+(i%4)*235,105+Math.floor(i/4)*82,221,69,e.action,{disabled:e.disabled});
    return {buttons,title:"MULTI-SELECT · "+(roofCount?roofCount+" COMPONENTS":count+" WALLS"),width:WIDTH,height:105+Math.ceil(controls.length/4)*82+68,note:"Trigger on matching roof components or draft walls to add/remove. Edit selected components together."};
  }
  if(quest?.angleTools&&quest.selectedWall&&!viewsOpen&&!browser.open&&!footprint.enabled&&!footprint.changed){
    const wall=quest.selectedWall;
    const controls:{label:string;action:MenuAction;disabled?:boolean;active?:boolean}[]=[
      {label:"Exact angle",action:{area:"number",action:"start",field:"angle"}},
      {label:"Pivot: "+(quest.rotationPivot??"start"),action:{area:"wall-angle",action:"pivot"}},
      {label:quest.connectedRotation===false?"Junctions OFF":"Junctions ON",action:{area:"wall-angle",action:"connected"},active:quest.connectedRotation!==false},
      ...[-15,-5,-1,1,5,15].map(degrees=>({label:(degrees>0?"+":"")+degrees+"°",action:{area:"wall-angle",action:"step",degrees} as MenuAction})),
      {label:"Rotate 90°",action:{area:"wall-angle",action:"step",degrees:90}},
      {label:"Undo",action:{area:"history",action:"undo"},disabled:!interaction?.canUndo},
      {label:"Redo",action:{area:"history",action:"redo"},disabled:!interaction?.canRedo},
      {label:"Back to wall wheel",action:{area:"wall-angle",action:"panel"}},
      {label:"Close tools",action:questAction("hide-tools")},
    ];
    for(const [i,c] of controls.entries())add(c.label,20+(i%3)*315,118+Math.floor(i/3)*79,300,69,c.action,{active:c.active,disabled:c.disabled});
    return {buttons,title:"WALL ANGLE · "+wallAngleDegrees(wall).toFixed(1)+"°",subtitle:wallDimensionText(Math.hypot(wall.end[0]-wall.start[0],wall.end[1]-wall.start[1]),wall.heightM,wall.assembly),width:WIDTH,height:572,
      note:quest.feedback||"Rotate about the chosen pivot. Junctions ON also preserves adjoining endpoints during wall drags and stretches.",sections:[{label:"PRECISION ROTATION · LOCAL DRAFT",y:100}]};
  }
  // A selected local wall replaces the crowded toolbox with direct manipulation.
  if (quest?.selectedWall && !viewsOpen && !browser.open && !footprint.enabled && !footprint.changed) {
    if (quest.openingTools && quest.selectedWall.openings.length) {
      const list=quest.selectedWall.openings;
      const opening=list[(quest.openingIndex??0)%list.length];
      const field=(name:NumericDraftField):MenuAction=>({area:"number",action:"start",field:name});
      const adjust=(action:Extract<MenuAction,{area:"opening"}>["action"],deltaMm:number):MenuAction=>
        ({area:"opening",action,deltaMm});
      const controls: {label:string;action:MenuAction}[]=[
        {label:"Next opening",action:questAction("next-opening")},
        {label:"Slide by hand",action:adjust("drag",0)},
        {label:"Slide -50mm",action:adjust("shift",-50)},
        {label:"Slide +50mm",action:adjust("shift",50)},
        {label:"Width -50mm",action:adjust("width",-50)},
        {label:"Width +50mm",action:adjust("width",50)},
        {label:"Height -50mm",action:adjust("height",-50)},
        {label:"Height +50mm",action:adjust("height",50)},
        {label:"Exact offset",action:field("opening-offset")},
        {label:"Exact width",action:field("opening-width")},
        {label:"Exact height",action:field("opening-height")},
        {label:"Exact sill",action:field("opening-sill")},
        ...(opening.openingKind==="door"?[{label:"Type: "+(opening.doorMechanism??"swing"),action:adjust("mechanism",0)},{label:"Open / close",action:adjust("toggle",0)},...((opening.doorMechanism??"swing")==="swing"?[{label:"Hinge other side",action:adjust("flip-hinge",0)},{label:"Open other way",action:adjust("flip-side",0)}]:[])]:[]),
        {label:"Back to wall",action:questAction("openings")},
      ];
      for(const [i,entry] of controls.entries()) add(entry.label,
        20+(i%3)*315,115+Math.floor(i/3)*79,300,66,entry.action);
      return {buttons,title:opening.openingKind.toUpperCase()+" · "+
        Math.round(opening.widthM*1000)+"×"+Math.round(opening.heightM*1000)+" mm",
        width:WIDTH,height:Math.max(510,130+Math.ceil(controls.length/3)*79),sections:[{label:"OPENING "+((quest.openingIndex??0)%list.length+1)+"/"+list.length,y:98}],
        note:opening.widthUnverified||opening.heightUnverified||opening.sillUnverified||opening.doorSwingUnverified||opening.doorMotionUnverified?
          `${[opening.widthUnverified?"Width unverified":"",opening.heightUnverified?"Height unverified":"",opening.sillUnverified?"Sill unverified":"",opening.doorSwingUnverified?"Door swing unverified; motion disabled":"",opening.doorMotionUnverified?"Door track unverified; motion disabled":""].filter(Boolean).join(" · ")}. Verify against the source before use.`:
          "Draft wall opening only. Changes preserve host and reject overlap."};
    }
    const wall = quest.selectedWall;
    const length = Math.round(Math.hypot(wall.end[0]-wall.start[0],wall.end[1]-wall.start[1])*1000);
    const edit = (action: Extract<MenuAction,{area:"draft"}>["action"],
      direction?: Extract<MenuAction,{area:"draft"}>["direction"]): MenuAction =>
      ({area:"draft",action,direction});
    const controls: {label:string; action:MenuAction; disabled?:boolean}[] = [
      {label:"Grab / Move",action:edit("move")},
      {label:"Wall construction",action:questAction("wall-profiles")},
      {label:"Layers",action:questAction("layers")},
      {label:quest.dimensions===false?"Show dimensions":"Hide dimensions",action:questAction("dimensions")},
      {label:quest.allDimensions?"All dimensions ON":"All dimensions OFF",action:questAction("all-dimensions")},
      {label:"Multi-select",action:questAction("multi-select")},
      {label:"Exact length",action:{area:"number",action:"start",field:"length"}},
      {label:"Exact height",action:{area:"number",action:"start",field:"height"}},
      {label:"Set X (start)",action:{area:"number",action:"start",field:"x"}},
      {label:"Set Y (start)",action:{area:"number",action:"start",field:"z"}},
      {label:"Edit openings",action:questAction("openings"),disabled:!wall.openings.length},
      {label:"Review + cost",action:questAction("review")},
      ...(quest.budget?[{label:"Live budget",action:questAction("budget")}]:[]),
      {label:"Stretch end",action:edit("stretch")},
      {label:"Rake wall ends",action:{area:"draft-grip",mode:"rake"}},
      {label:"Drag speed: "+(quest.dragGain??1)+"x",action:questAction("drag-gain")},
      {label:"Magnetic "+(quest.magnetic===false?"off":"on"),action:questAction("magnetic")},
      {label:"Attraction "+Math.round((quest.magnetDistance??.22)*1000)+"mm",action:questAction("magnet-distance")},
      {label:"Object snap: "+(quest.objectGrid===0?"off":Math.round((quest.objectGrid??.01)*1000)+"mm"),action:questAction("object-grid")},
      {label:"Nudge left",action:edit("nudge","left")},
      {label:"Nudge right",action:edit("nudge","right")},
      {label:"Nudge forward",action:edit("nudge","forward")},
      {label:"Nudge back",action:edit("nudge","back")},
      {label:"Step " + Math.round(quest.nudgeM*1000) + "mm",action:questAction("nudge-size")},
      {label:"Angle "+wallAngleDegrees(wall).toFixed(1)+"°",action:{area:"number",action:"start",field:"angle"}},
      {label:"Pivot "+(quest.rotationPivot??"start"),action:{area:"wall-angle",action:"pivot"}},
      {label:quest.connectedRotation===false?"Junctions OFF":"Junctions ON",action:{area:"wall-angle",action:"connected"}},
      ...[-15,-5,-1,1,5,15].map(degrees=>({label:(degrees>0?"+":"")+degrees+"°",action:{area:"wall-angle",action:"step",degrees} as MenuAction})),
      {label:"Rotate 90°",action:{area:"wall-angle",action:"step",degrees:90}},
      {label:"Duplicate",action:edit("duplicate")},
      {label:"Undo",action:{area:"history",action:"undo"},disabled:!interaction?.canUndo},
      {label:"Redo",action:{area:"history",action:"redo"},disabled:!interaction?.canRedo},
      {label:quest.deleteArmed?"Confirm delete":"Delete…",action:edit("delete")},
      {label:"Back to tools",action:questAction("back")},
    ];
    const columns=4, stride=(WIDTH-40)/columns, height=110+Math.ceil(controls.length/columns)*84+56;
    for (const [i,c] of controls.entries()) add(c.label,
      20+(i%columns)*stride, 110+Math.floor(i/columns)*84, stride-13, 70, c.action,
      {disabled:c.disabled});
    return { buttons, title: "EDIT WALL · " + length + " mm", subtitle:wallDimensionText(length/1000,wall.heightM,wall.assembly),
      width: WIDTH, height,
      note: quest.deleteArmed?"Confirm delete or Back to cancel. Undo restores.":"Trigger & hold to move a draft wall; source stays unchanged.",
      sections: [{label:"SELECT · GRAB · MOVE · RELEASE",y:93}] };
  }
  if (viewsOpen) {
    for (const [index, option] of CONSTRUCTION_STAGES.entries()) {
      add(option.label, 20 + 235 * (index % 4), 69 + 78 * Math.floor(index / 4), 222, 65,
        { area: "view", stage: option.id }, { active: stage === option.id });
    }
    const extra:{label:string;action:MenuAction;disabled?:boolean}[]=[
      {label:"Board: "+(quest?.liningBoard??"standard"),action:{area:"lining",action:"board"}},
      {label:quest?.liningHidden?"Restore wall lining":"Inspect selected wall",action:{area:"lining",action:"inspect"},disabled:!quest?.selectedWall},
      {label:"Back",action:{area:"view"}},
    ];
    extra.forEach((entry,i)=>{const index=CONSTRUCTION_STAGES.length+i;add(entry.label,20+235*(index%4),69+78*Math.floor(index/4),222,65,entry.action,{disabled:entry.disabled});});
    return { buttons, title: "Construction view", width: WIDTH, height: 110 + 78 * Math.ceil((CONSTRUCTION_STAGES.length+extra.length)/4),
      note: stageDetails(stage).description };
  }
  if (browser.open && browser.groups) {
    const page = browser.groupPage ?? 0;
    const start = page * GROUPS_PER_PAGE;
    for (const [index, [, label]] of CATALOGUE_GROUPS.slice(start, start + GROUPS_PER_PAGE).entries()) {
      add(label, 20 + index % 3 * 318, 67 + Math.floor(index / 3) * 62, 304, 52,
        browse({ kind: "choose-group", index: start + index }));
    }
    add("Previous", 20, 322, 153, 54, browse({ kind: "group-page", step: -1 }), { disabled: !page });
    add("Next", 184, 322, 153, 54, browse({ kind: "group-page", step: 1 }), { disabled: page === lastGroupPage });
    add("Back to tools", 755, 322, 205, 54, browse({ kind: "toggle" }));
    return { buttons, title: "Item categories", width: WIDTH, height: 430,
      note: "Categories " + (page + 1) + " of " + (lastGroupPage + 1) };
  }
  if (browser.open) {
    const { category, page } = browser;
    const list = optionsByGroup[category];
    add("‹ Category", 20, 68, 165, 55, browse({ kind: "category", step: -1 }));
    add("Category ›", 795, 68, 165, 55, browse({ kind: "category", step: 1 }));
    for (const [index, entry] of list.slice(page * PER_PAGE, (page + 1) * PER_PAGE).entries()) {
      add(entry.label, index % 2 ? 500 : 20, 139 + Math.floor(index / 2) * 65, 460, 55,
        items({ kind: "choose", itemId: entry.id }), { swatch: entry.visual.color, active: item?.id === entry.id });
    }
    add("‹ Page", 20, 343, 138, 55, browse({ kind: "page", step: -1 }), { disabled: page === 0 });
    add("Page ›", 169, 343, 138, 55, browse({ kind: "page", step: 1 }), { disabled: page >= maxPage(category) });
    if (maxPage(category) > 9) {
      add("‹‹ 5 pages", 319, 343, 143, 55, browse({ kind: "page", step: -5 }), { disabled: page === 0 });
      add("5 pages ››", 474, 343, 143, 55, browse({ kind: "page", step: 5 }), { disabled: page >= maxPage(category) });
    }
    add("Undo item", 648, 343, 160, 55, items({ kind: "undo" }), { disabled: !itemUndo });
    add("Categories", 819, 343, 141, 55, browse({ kind: "groups" }));
    return { buttons, title: "Materials & fixtures", width: WIDTH, height: 457,
      subtitle: CATALOGUE_GROUPS[category][1] + " · " + list.length + " options",
      note: "Page " + (page + 1) + " of " + (maxPage(category) + 1) + " · Pick an item to place it." };
  }
  const hasWall = build.walls.some(wall => wall.levelId === levelId);
  const canMove = hasWall || build.ceilings.some(ceiling => ceiling.levelId === levelId);
  const actions: { label: string; target: MenuAction; active?: boolean; disabled?: boolean }[] =
    BUILD_TOOLS.map(({ id, label }) => ({ label: id === "frame" ? "Open frame" : label,
      target: { area: "build", action: { kind: "tool", tool: id } },
      active: build.tool === id, disabled: !levelId || footprint.enabled || footprint.changed ||
        ((id === "door" || id === "window" || id === "frame") && !hasWall) ||
        ((id === "stretch" || id === "move") && !canMove) ||
        (id==="opening-move" && !build.walls.some(wall=>wall.levelId===levelId&&wall.openings.length>0)) }));
  actions.push(
    { label: "Items", target: browse({ kind: "groups" }), active: !!item },
    { label: "View", target: { area: "view" } },
    { label: "Undo", target: interaction ? { area: "history", action: "undo" } :
      item ? items({ kind: "undo" }) : { area: "build", action: { kind: "undo" } },
      disabled: interaction ? !interaction.canUndo : item ? !itemUndo : !build.history.length && !activeStart(build, levelId) },
    { label: "Done", target: interaction ? { area: "done" } :
      item ? items({ kind: "done" }) : { area: "build", action: { kind: "done" } },
      disabled: interaction ? interaction.mode === "inspect" : !item && !build.tool },
  );
  if (interaction?.canRedo) actions.push({ label: "Redo", target: { area: "history", action: "redo" } });
  if (interaction?.levels && interaction.levels.length > 1) {
    const levels = ["all", ...interaction.levels];
    const id = levels[(levels.indexOf(interaction.level ?? "all") + 1) % levels.length];
    actions.push({ label: interaction.level === "all" ? "All levels ↻" : (interaction.level ?? "Level") + " ↻",
      target: { area: "level", id } });
  }
  if(interaction?.canAddStorey&&!footprint.enabled&&!footprint.changed)actions.push({label:"Copy storey above",target:{area:"storey",copy:true}},{label:"Add blank storey",target:{area:"storey",copy:false}});
  actions.push({label:"Floor polygon",target:{area:"floor-polygon",action:"start"},disabled:!levelId||footprint.enabled||footprint.changed});
  if (item && itemCanRotate(item)) actions.push({ label: "Rotate " + turn * 90 + "°", target: items({ kind: "rotate" }) });
  if (quest?.compact) {
    const compact: {label:string;action:MenuAction;disabled?:boolean}[]=[
      {label:"Flag an issue",action:questAction("flag-menu")},
      {label:"Classify existing flag",action:questAction("flag-existing")},
      {label:"Remove issues",action:questAction("flag-remove")},
      {label:"Build tools",action:questAction("compact")},
      ...(interaction?.canAddStorey&&!footprint.enabled&&!footprint.changed?[{label:"Copy storey above",action:{area:"storey",copy:true} as const},{label:"Add blank storey",action:{area:"storey",copy:false} as const}]:[]),
      {label:"Property fence",action:{area:"fence"}},
      {label:"Drag speed: "+(quest.dragGain??1)+"×",action:questAction("drag-gain")},
      {label:"Object snap: "+(quest.objectGrid===0?"off":Math.round((quest.objectGrid??.01)*1000)+"mm"),action:questAction("object-grid")},
      {label:"Home",action:questAction("home")},
      {label:"Recenter",action:questAction("recenter")},
      {label:"Wall construction",action:questAction("wall-profiles")},
      {label:quest.dimensions===false?"Show dimensions":"Hide dimensions",action:questAction("dimensions")},
      ...(quest.budget?[{label:"Live budget",action:questAction("budget")}]:[]),
      {label:"Multi-select",action:questAction("multi-select"),disabled:!hasWall||footprint.enabled||footprint.changed},
      {label:"Magnetic "+(quest.magnetic===false?"off":"on"),action:questAction("magnetic")},
      {label:"Attraction "+Math.round((quest.magnetDistance??.22)*1000)+"mm",action:questAction("magnet-distance")},
      {label:"Items",action:browse({kind:"groups"})},
      {label:"Next stage",action:questAction("next-stage")},
      {label:"Next level",action:questAction("next-floor")},
      {label:quest.teleport?"Exit teleport":"Teleport",action:questAction("teleport"),
        disabled:!quest.canTeleport&&!quest.teleport},
      {label:"Save draft",action:questAction("save")},
      {label:quest.overview?"Hide plan":"2D plan",action:questAction("overview")},
      {label:quest.elevatedView?"Walkthrough":"3D bird’s-eye",action:questAction("elevated-view")},
      {label:"Walk "+(quest.walkSpeed??1.2)+" m/s",action:questAction("walk-speed")},
      {label:quest.night?"Daylight":"Night view",action:questAction("lighting-night")},
      {label:quest.previewLights?"Lights ON":"Lights OFF",action:questAction("lighting-on")},
      {label:quest.ghost?"Ghost ON · walk through":"Ghost OFF · solid walls",action:questAction("ghost")},
      {label:"Undo",action:{area:"history",action:"undo"},disabled:!interaction?.canUndo},
      {label:"Redo",action:{area:"history",action:"redo"},disabled:!interaction?.canRedo},
      {label:"Done",action:{area:"done"}},
      {label:"Help",action:questAction("help")},
    ];
    for(const [i,entry] of compact.entries()) add(entry.label,
      20+(i%4)*235,105+Math.floor(i/4)*82,221,69,entry.action,{disabled:entry.disabled});
    return {buttons,title:"QUEST QUICK TOOLS",width:WIDTH,
      height:105+Math.ceil(compact.length/4)*82+68,
      note:"Compact palette · Build tools opens the full tool selection.",
      sections:[{label:"NAVIGATE · EDIT · UNDO",y:88}]};
  }
  if (quest) {
    actions.push(
      {label:"Compact",target:questAction("compact")},
      {label:"Property fence",target:{area:"fence"}},
      {label:"Drag speed: "+(quest.dragGain??1)+"×",target:questAction("drag-gain")},
      {label:"Object snap: "+(quest.objectGrid===0?"off":Math.round((quest.objectGrid??.01)*1000)+"mm"),target:questAction("object-grid")},
      {label:"Home",target:questAction("home")},
      {label:"Wall construction",target:questAction("wall-profiles")},
      {label:"Layers",target:questAction("layers")},
      {label:quest.dimensions===false?"Show dimensions":"Hide dimensions",target:questAction("dimensions")},
      {label:quest.allDimensions?"All dimensions ON":"All dimensions OFF",target:questAction("all-dimensions"),active:quest.allDimensions},
      ...(quest.budget?[{label:"Live budget",target:questAction("budget")}]:[]),
      {label:"Multi-select",target:questAction("multi-select"),disabled:!hasWall||footprint.enabled||footprint.changed},
      {label:"Magnetic "+(quest.magnetic===false?"off":"on"),target:questAction("magnetic")},
      {label:"Attraction "+Math.round((quest.magnetDistance??.22)*1000)+"mm",target:questAction("magnet-distance")},
      {label:quest.teleport?"Exit teleport":"Teleport",target:questAction("teleport"),
        disabled:!quest.canTeleport&&!quest.teleport},
      {label:"Save draft",target:questAction("save")},
      {label:quest.overview?"Hide plan":"Architectural plan",target:questAction("overview")},
      {label:quest.elevatedView?"Walkthrough":"3D bird’s-eye",target:questAction("elevated-view")},
      {label:"Walk "+(quest.walkSpeed??1.2)+" m/s",target:questAction("walk-speed")},
      {label:quest.night?"Daylight":"Night view",target:questAction("lighting-night")},
      {label:quest.previewLights?"Lights ON":"Lights OFF",target:questAction("lighting-on"),active:quest.previewLights},
      {label:quest.ghost?"Ghost ON":"Ghost OFF",target:questAction("ghost"),active:quest.ghost},
      {label:"Grid " + Math.round(quest.gridM*1000) + "mm",target:questAction("grid")},
      {label:"Axis " + quest.axis,target:questAction("axis")},
      {label:quest.pinned?"Unpin panel":"Pin panel",target:questAction("pin")},
      {label:"Recenter",target:questAction("recenter")},
      {label:"Help",target:questAction("help")},
    );
  }
  const columns = 5, stride = (WIDTH - 40) / columns, rowHeight = 77;
  const toolCount = BUILD_TOOLS.length;
  const sections = [{label:"BUILD & EDIT",y:90}];
  function addGroup(entries: typeof actions, startY: number) {
    for (const [index, entry] of entries.entries()) add(entry.label,
      20+stride*(index%columns), startY+Math.floor(index/columns)*rowHeight,
      stride-12, 65, entry.target, {active:entry.active,disabled:entry.disabled});
    return startY + Math.ceil(entries.length / columns)*rowHeight;
  }
  const afterTools = addGroup(actions.slice(0,toolCount),108);
  const controlsY = afterTools + 54;
  sections.push({label:"MATERIALS, VIEWS & CONTROLS",y:controlsY-20});
  const afterControls = addGroup(actions.slice(toolCount),controlsY);
  return {buttons,sections,title:item?.label??"PLANREADER TOOLS",width:WIDTH,
    height:afterControls+58, note:hint||"Point and trigger to choose. All changes are drafts."};
}
