/** Render-only photometric controls for source-bound wall evidence.
 * These settings NEVER alter metres, geometry, source authority or quantities.
 * Ground/sky are deliberately marked as presentation context, not source BIM.
 */
export type LightingMood = "daylight" | "studio" | "dusk" | "night";
export type RenderQuality = "performance" | "balanced" | "high";
export interface VisualPreset {
  label: string;
  background: number;
  ambientSky: number;
  ambientGround: number;
  ambientIntensity: number;
  sunColor: number;
  sunIntensity: number;
  sunPosition: readonly [number, number, number];
  exposure: number;
  materialRoughness: number;
}
export const VISUAL_PRESETS: Readonly<Record<LightingMood, Readonly<VisualPreset>>> = {
  daylight: {
    label: "Architectural daylight (illustrative)",
    background: 0xc8dceb, ambientSky: 0xe4f0ff, ambientGround: 0xb4b4b4,
    ambientIntensity: .72, sunColor: 0xfff3df, sunIntensity: 3.35,
    sunPosition: [11, 10, 8], exposure: 0.96, materialRoughness: 0.78,
  },
  studio: {
    label: "Neutral model studio (illustrative)",
    background: 0x182934, ambientSky: 0xd9ebf7, ambientGround: 0x667782,
    ambientIntensity: 2.3, sunColor: 0xf7fbff, sunIntensity: 2.0,
    sunPosition: [-8, 17, 11], exposure: 0.92, materialRoughness: 0.83,
  },
  night: {
    label: "Night · local fixture preview (illustrative)",
    background: 0x121b2c, ambientSky: 0x8d9ac2, ambientGround: 0x45424d,
    ambientIntensity: .24, sunColor: 0xb5c9ff, sunIntensity: .08,
    sunPosition: [16, 12, 5], exposure: 1.0, materialRoughness: .88,
  },
  dusk: {
    label: "Warm evening light (illustrative)",
    background: 0x354358, ambientSky: 0x849ac1, ambientGround: 0x574d48,
    ambientIntensity: .65, sunColor: 0xffd4ae, sunIntensity: 2.4,
    sunPosition: [16, 9, 5], exposure: 0.91, materialRoughness: 0.91,
  },
};

export function isLightingMood(v: unknown): v is LightingMood {
  return typeof v === "string" && Object.hasOwn(VISUAL_PRESETS, v);
}
export function isRenderQuality(v: unknown): v is RenderQuality {
  return v === "performance" || v === "balanced" || v === "high";
}
export function maxRenderPixelRatio(quality: RenderQuality, isXR: boolean): number {
  // Headset compositor controls its own size; don't add an expensive desktop multiplier.
  return isXR ? 1 : quality === "high" ? 2 : quality==="performance"?1:1.5;
}
/** Apply before opening an immersive session; Three.js sizes the XR layer once. */
export function xrFramebufferScale(quality: RenderQuality): number {
  return quality === "high" ? 1 : quality === "balanced" ? 0.9 : 0.8;
}
/** Quest 3 / high-clarity XR framebuffer scale when Lock High VR Quality is enabled. */
export function xrFramebufferScaleForMode(quality: RenderQuality, lockHighVr: boolean): number {
  if (!lockHighVr) return xrFramebufferScale(quality);
  return quality === "high" ? 1.2 : quality === "balanced" ? 1.05 : 0.9;
}

export function shadowMapSize(quality: RenderQuality): number {
  return quality === "high" ? 2048 : quality==="performance"?512:1024;
}
/** Only authentic existing wall faces with stated heights may be lit as surfaces. */
export function mayRenderWallFace(
  kind: string | null | undefined, heightM: number | null | undefined,
): boolean {
  return kind === "wallFace" && typeof heightM === "number" &&
    Number.isFinite(heightM) && heightM > 0 && heightM < 1000;
}

export function realismBudget(quality:RenderQuality,xr:boolean,lockHighVr=false){
 const locked=xr&&lockHighVr; // the headset lock never holds the desktop view above what the computer can draw
 const highFloor=locked||quality!=="performance";
 return {detail:highFloor,landscape:highFloor,shadows:highFloor,shadowRefreshMs:xr?(locked?250:1000):100,environmentIntensity:locked?(quality==="high"?.92:.78):quality==="performance"?.45:quality==="high"?.85:.65};
}

/** Render-only image-based fill. Avoid daylight-strength reflections and
 * indirect diffuse at night; compensate for the brighter photographic HDR
 * only when that texture is actually selected by the renderer. */
export function indirectEnvironmentIntensity(mood:LightingMood,quality:RenderQuality,photographic:boolean):number{
 const base=realismBudget(quality,false).environmentIntensity;
 const moodScale=mood==="night"?.13:mood==="dusk"?.42:mood==="daylight"&&photographic?.6:1;
 return base*moodScale;
}

/** Runtime cap below the user's selected quality; never raise above it. */
export function adaptiveRenderQuality(requested:RenderQuality,cap:number):RenderQuality{
 const levels:RenderQuality[]=["performance","balanced","high"];
 return levels[Math.min(levels.indexOf(requested),Math.max(0,Math.min(2,Math.floor(cap))))]??requested;
}

/** A cadence window is a diagnostic, not a GPU measurement. Only adapt render work. */
export function xrQualityLimit(requested:RenderQuality):number{
 return requested==="high"?2:requested==="balanced"?1:0;
}
export type XrQualityState={cap:number;slow:number;fast:number};
export function xrQualityWindow(requested:RenderQuality,state:XrQualityState,fps:number,target:number,foveation:number|undefined):XrQualityState&{nextFoveation?:number}{
 const limit=xrQualityLimit(requested),cap=Math.max(0,Math.min(limit,state.cap));
 if(!Number.isFinite(fps)||fps<=0)return {cap,slow:0,fast:0};
 const rate=Number.isFinite(target)&&target>=30&&target<=240?target:72;
 const supported=typeof foveation==="number"&&Number.isFinite(foveation)&&foveation>=0&&foveation<=1;
 const slow=fps<rate*.85?state.slow+1:0,fast=fps>=rate*.97?state.fast+1:0;
 // One severe window can indicate sustained freezing: reduce detail immediately.
 if(fps<rate*.5)return {cap:Math.max(0,cap-1),slow:0,fast:0,...(supported&&foveation!<1?{nextFoveation:1}:{})};
 if(slow>=2){
  if(supported&&foveation!<.95)return {cap,slow:0,fast:0,nextFoveation:Math.min(1,foveation!+.15)};
  return {cap:Math.max(0,cap-1),slow:0,fast:0};
 }
 if(fast>=5){
  if(cap<limit)return {cap:cap+1,slow:0,fast:0};
  if(supported&&foveation!>.25)return {cap,slow:0,fast:0,nextFoveation:Math.max(.25,foveation!-.1)};
  return {cap,slow:0,fast:0};
 }
 return {cap,slow,fast};
}

/** Bounded shadow frustum around actual editable house. */
export function architecturalShadowExtent(width:number,depth:number):number{
 if(!Number.isFinite(width)||!Number.isFinite(depth)||width<=0||depth<=0)return 12;
 return Math.min(150,Math.max(6,Math.hypot(width,depth)*.68+2));
}

/** Desktop frame pacing leaves time for DOM input, source loading and layout.
 * XR remains completely under the headset compositor's native frame schedule. */
export function shouldRenderDesktopFrame(now:number,last:number,quality:RenderQuality,isXR:boolean){
 if(isXR||!Number.isFinite(last)||now<last)return true;
 return now-last>= (quality==="performance"?1000/30:1000/45)-1;
}

/** Desktop-only render governor. Slow rendering must leave a real idle window
 * for UI events and loading, not merely request another frame at 60 Hz.
 * Hysteresis prevents oscillation and never exceeds the selected quality. */
export class DesktopRenderGovernor {
 cap=2;
 private nextAt=-Infinity;
 private previous=-Infinity;
 private slow=0;
 private fast=0;
 private drops=0;
 private requested:RenderQuality|null=null;
 allow(now:number,requested:RenderQuality,paused:boolean){
  if(paused){this.previous=-Infinity;this.nextAt=-Infinity;return false;}
  if(this.requested!==requested){this.requested=requested;this.reset();}
  return now>=this.nextAt;
 }
 complete(now:number,elapsed:number){
  if(!Number.isFinite(now)||!Number.isFinite(elapsed)||elapsed<0)return;
  const gap=now-this.previous;this.previous=now;
  const overloaded=elapsed>36||Number.isFinite(gap)&&gap>110;
  // A still view is drawn now and then: a quick frame after a rest is as healthy as one in a run.
  const healthy=elapsed<18&&(gap<65||!Number.isFinite(gap));
  this.slow=overloaded?this.slow+1:0;this.fast=healthy?this.fast+1:0;
  // A single pathological desktop frame can block DOM input for seconds.
  // Drop expensive shadows/detail immediately rather than demanding two more.
  if(elapsed>=250){this.cap=0;this.slow=this.fast=0;this.drops++;}
  else if(elapsed>=100||this.slow>=3){this.cap=Math.max(0,this.cap-1);this.slow=0;this.fast=0;this.drops++;}
  // Opening a house or a new view costs one long frame while shaders compile; that must not leave the picture at its poorest.
  // A machine that keeps falling behind has to prove itself for much longer.
  else if(this.fast>=(this.drops<=4?5:90)){this.cap=Math.min(2,this.cap+1);this.fast=0;}
  const interval=this.requested==="performance"||this.cap===0?1000/30:1000/45;
  // Reserve an actual event-processing interval after an expensive frame.
  this.nextAt=now+Math.max(interval,elapsed+(elapsed>=100?Math.min(1000,Math.max(8,elapsed*.85)):Math.min(100,Math.max(8,elapsed*.65))))-1;
 }
 idle(){this.previous=-Infinity;}
 reset(){this.cap=2;this.nextAt=this.previous=-Infinity;this.slow=this.fast=this.drops=0;}
}

/** Demand rendering in desktop mode only. A bounded heartbeat presents async
 * texture updates and delayed shadows even when input references are stable. */
export class DesktopFrameDemand {
 private last:readonly unknown[]=[];
 private lastDraw=-Infinity;
 shouldDraw(now:number,key:readonly unknown[],continuous=false){
  const changed=key.length!==this.last.length||key.some((v,i)=>!Object.is(v,this.last[i]));
  if(!continuous&&!changed&&now-this.lastDraw<500)return false;
  this.last=[...key];this.lastDraw=now;return true;
 }
 reset(){this.last=[];this.lastDraw=-Infinity;}
}


/** Bounded XR peripheral sampling controller. Never changes the selected
 * quality, resolution of the central view, geometry or material maps. */
export type XrFoveationState={slow:number;fast:number};
export function xrFoveationWindow(quality:RenderQuality,state:XrFoveationState,fps:number,target:number,current:number|undefined):XrFoveationState&{next?:number}{
 if(typeof current!=="number"||!Number.isFinite(current)||current<0||current>1||!Number.isFinite(fps)||fps<=0)return {slow:0,fast:0};
 const rate=Number.isFinite(target)&&target>=30&&target<=144?target:72;
 const min=quality==="high"?0:quality==="balanced"?.35:1,max=quality==="high"?.5:quality==="balanced"?.75:1;
 if(current<min-.001||current>max+.001)return {slow:0,fast:0,next:Math.max(min,Math.min(max,current))};
 const slow=fps<rate*.88?state.slow+1:0,fast=fps>=rate*.97?state.fast+1:0;
 if(slow>=2&&current<max-.001)return {slow:0,fast:0,next:Math.min(max,current+.1)};
 if(fast>=5&&current>min+.001)return {slow:0,fast:0,next:Math.max(min,current-.05)};
 return {slow:Math.min(2,slow),fast:Math.min(5,fast)};
}
