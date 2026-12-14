import type {ShellSettings} from "./connectedDraftShell.ts";
import type {HistoryAction} from "./editorControls.ts";
import {validRoofOptions} from "./roofPresentation.ts";

export type ShellHistory={settings:ShellSettings;past?:ShellSettings[];future?:ShellSettings[]};
export function shellSlabEnabled(s:ShellSettings){return s.slabEnabled??s.roof!=="off";}
export function validShellSettings(s:ShellSettings){
 return ["off","flat","gable","hip"].includes(s.roof)&&Number.isFinite(s.pitchDeg)&&s.pitchDeg>=5&&s.pitchDeg<=60&&Number.isFinite(s.slabMm)&&s.slabMm>=50&&s.slabMm<=600&&(s.ridgeDeg===undefined||Number.isFinite(s.ridgeDeg)&&s.ridgeDeg>=0&&s.ridgeDeg<=360)&&(s.slabEnabled===undefined||typeof s.slabEnabled==="boolean")&&(!s.roofOptions||!!s.roofOptions.materials&&validRoofOptions(s.roofOptions));
}
/** Preserve current local floor hosts when disabling a slab, including through history. */
export function canChangeShell(previous:ShellSettings,next:ShellSettings,hasHostedFloorItems:boolean){
 return validShellSettings(next)&&!(hasHostedFloorItems&&shellSlabEnabled(previous)&&!shellSlabEnabled(next));
}
export function recordShellEdit<T extends ShellHistory>(state:T,next:ShellSettings,hasHostedFloorItems=false):T{
 if(!canChangeShell(state.settings,next,hasHostedFloorItems)||JSON.stringify(state.settings)===JSON.stringify(next))return state;
 return {...state,settings:next,past:[...(state.past??[]),state.settings].slice(-32),future:[]};
}
export function shellHistoryDestination(state:ShellHistory,action:HistoryAction,hasHostedFloorItems=false){
 const stack=action==="undo"?state.past:state.future;
 const next=stack?.[stack.length-1];
 return next&&canChangeShell(state.settings,next,hasHostedFloorItems)?next:null;
}
export function stepShellHistory<T extends ShellHistory>(state:T,action:HistoryAction,hasHostedFloorItems=false):T{
 const next=shellHistoryDestination(state,action,hasHostedFloorItems);
 if(!next)return state;
 const past=state.past??[],future=state.future??[];
 return action==="undo"?{...state,settings:next,past:past.slice(0,-1),future:[...future,state.settings].slice(-32)}:{...state,settings:next,past:[...past,state.settings].slice(-32),future:future.slice(0,-1)};
}
