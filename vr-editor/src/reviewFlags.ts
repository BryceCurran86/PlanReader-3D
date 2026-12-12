export const FLAG_KINDS=["wall","roof","gutter","opening","finish","lighting","ceiling","floor","fixture","fascia","downpipe","other"] as const;
export const ISSUE_TYPES=["unclassified","missing","extra","incorrect_position","incorrect_size","incorrect_type","incorrect_material"] as const;
export type IssueType=typeof ISSUE_TYPES[number];
export const ISSUE_LABELS:Record<IssueType,string>={unclassified:"Needs classification",missing:"Missing",extra:"Extra / should not be there",incorrect_position:"Wrong position",incorrect_size:"Wrong size",incorrect_type:"Wrong type",incorrect_material:"Wrong material"};
export const ISSUE_COLORS:Record<IssueType,number>={unclassified:0xffb600,missing:0xff4040,extra:0xbd8dff,incorrect_position:0x40caff,incorrect_size:0x40caff,incorrect_type:0x40caff,incorrect_material:0x40caff};
export type FlagKind=typeof FLAG_KINDS[number];
export type FlagPoint=[number,number,number];
export type MarkShape={kind:"plan-point"|"plan-line"|"plan-area"|"object-box";points:FlagPoint[];reference:"storey-plan"|"rendered-object"};
export function validMarkShape(shape:unknown):shape is MarkShape{
 if(!shape||typeof shape!=="object")return false;
 const m=shape as MarkShape;if(!Array.isArray(m.points)||!m.points.every(validPoint))return false;
 if(m.kind==="object-box")return m.reference==="rendered-object"&&m.points.length===2&&m.points[0].every((v,i)=>v<=m.points[1][i]);
 if(m.reference!=="storey-plan"||!m.points.every(p=>Math.abs(p[1]-m.points[0][1])<.001))return false;
 if(m.kind==="plan-point")return m.points.length===1;
 if(m.kind==="plan-line")return m.points.length===2&&Math.hypot(m.points[0][0]-m.points[1][0],m.points[0][2]-m.points[1][2])>=.05;
 if(m.kind!=="plan-area"||m.points.length<3||m.points.length>64)return false;
 const ps=m.points;
 const cross=(a:FlagPoint,b:FlagPoint,c:FlagPoint)=>(b[0]-a[0])*(c[2]-a[2])-(b[2]-a[2])*(c[0]-a[0]);
 for(let i=0;i<ps.length;i++){const a=ps[i],b=ps[(i+1)%ps.length];if(Math.hypot(a[0]-b[0],a[2]-b[2])<.05)return false;
  for(let j=i+2;j<ps.length;j++){if(i===0&&j===ps.length-1)continue;const c=ps[j],d=ps[(j+1)%ps.length];if(cross(a,b,c)*cross(a,b,d)<=0&&cross(c,d,a)*cross(c,d,b)<=0&&Math.max(Math.min(a[0],b[0]),Math.min(c[0],d[0]))<=Math.min(Math.max(a[0],b[0]),Math.max(c[0],d[0]))&&Math.max(Math.min(a[2],b[2]),Math.min(c[2],d[2]))<=Math.min(Math.max(a[2],b[2]),Math.max(c[2],d[2])))return false;}}
 return Math.abs(ps.reduce((a,p,i)=>a+p[0]*ps[(i+1)%ps.length][2]-ps[(i+1)%ps.length][0]*p[2],0))>=.02;
}
export function preferredMark(kind:FlagKind,type:IssueType):MarkShape["kind"]{
 if(type!=="missing")return "object-box";
 if(["wall","gutter","fascia","downpipe"].includes(kind))return "plan-line";
 if(["ceiling","floor","roof","finish"].includes(kind))return "plan-area";
 return "plan-point";
}
export type ReviewFlag={id:string;kind:FlagKind;center:FlagPoint;normal:FlagPoint;radiusM:number;levelId:string|null;scope:string;createdAt:string;note:string;resolved:boolean;issueType?:IssueType;updatedAt?:string;targetId?:string|null;mark?:MarkShape;removed?:boolean};
export const FLAG_REPAIRS:Record<FlagKind,readonly string[]>={
 wall:["Compare the marked area with the original floor plan and native wall trace.","If a source wall is confirmed, recover its two faces and opening hosts; otherwise use the Wall tool to draw an explicitly local design correction."],
 roof:["Check the original roof plan, pitch, ridge direction and elevation datum.","Inspect roof visibility and shell outline; use roof face pitch and roof tools only for a deliberate local design change."],
 gutter:["Compare the roof edge and drainage arrangement with the elevations.","Inspect fascia, gutter and downpipe tools; connect only to an existing verified roof edge, or mark as a local design proposal."],
 opening:["Check the opening symbol, schedule width, sill/head height and wall host.","Use the door/window tool or edit an existing opening after verifying the host."],
 finish:["Compare the source finish schedule and room boundary.","Select the surface and choose its material/finish; keep the change as a local design edit."],
 lighting:["Check electrical and reflected ceiling drawings for the exact light type and position.","Use a ceiling-mounted catalogue light on a verified ceiling; label any illustrative layout as a local proposal."],
 ceiling:["Compare the marked ceiling with the reflected ceiling plan and section.","Verify ceiling boundary and height before correcting."],
 floor:["Compare with floor plan and finish schedule.","Verify floor boundary and level before correcting."],
 fixture:["Compare with the fixture plan and specification.","Correct the fixture only after checking its mounting position."],
 fascia:["Inspect the roof edge and fascia elevation.","Recover the verified edge or correct its profile."],
 downpipe:["Compare roof drainage and elevations.","Check the downpipe location and associated gutter."],
 other:["Inspect the marked location against the source drawing.","Use the matching local edit tool only after confirming the intended correction."]
};
export const validPoint=(p:unknown):p is FlagPoint=>Array.isArray(p)&&p.length===3&&p.every(v=>typeof v==="number"&&Number.isFinite(v)&&Math.abs(v)<=10000);
export function readReviewFlags(raw:string|null,scope:string):ReviewFlag[]{
 try{const v=JSON.parse(raw??"[]");if(!Array.isArray(v))return [];
 return v.filter((f:any)=>f&&f.scope===scope&&typeof f.id==="string"&&FLAG_KINDS.includes(f.kind)&&validPoint(f.center)&&validPoint(f.normal)&&Math.abs(Math.hypot(...f.normal)-1)<.01&&Number.isFinite(f.radiusM)&&f.radiusM>=.1&&f.radiusM<=10&&typeof f.note==="string"&&typeof f.resolved==="boolean"&&(f.removed===undefined||typeof f.removed==="boolean")&&(f.mark===undefined||validMarkShape(f.mark))).map((f:ReviewFlag)=>({...f,issueType:ISSUE_TYPES.includes(f.issueType as IssueType)?f.issueType:"unclassified",updatedAt:f.updatedAt??f.createdAt,targetId:f.targetId??null}));
 }catch{return [];}
}
export function flagRadius(center:FlagPoint,rim:FlagPoint){return Math.max(.1,Math.min(10,Math.hypot(rim[0]-center[0],rim[1]-center[1],rim[2]-center[2])));}

export function updateFlag(flag:ReviewFlag,change:Partial<Pick<ReviewFlag,"kind"|"issueType"|"note"|"resolved"|"removed">>,now=Date.now()):ReviewFlag{
 const last=Date.parse(flag.updatedAt??flag.createdAt);
 return {...flag,...change,updatedAt:new Date(Math.max(now,Number.isFinite(last)?last+1:now)).toISOString()};
}
export function mergeFlags(local:readonly ReviewFlag[],remote:readonly ReviewFlag[]):ReviewFlag[]{
 const map=new Map(local.map(f=>[f.id,f]));
 for(const f of remote){const old=map.get(f.id);if(!old||(!old.removed&&(f.removed||(f.updatedAt??f.createdAt)>=(old.updatedAt??old.createdAt))))map.set(f.id,f);}
 return [...map.values()];
}
async function issueRequest(scope:string,body:Record<string,unknown>){
 const res=await fetch("/api/review-issues",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json"},body:JSON.stringify({scope,...body}),cache:"no-store",signal:AbortSignal.timeout(15000)});
 if(!res.ok)throw Error("Issue database HTTP "+res.status);return res.json();
}
export async function syncReviewFlags(scope:string,flags:readonly ReviewFlag[]):Promise<ReviewFlag[]>{
 // Keep each request bounded, not the total issue history. Tombstones survive.
 for(let i=0;i<flags.length;i+=50)await issueRequest(scope,{flags:flags.slice(i,i+50),limit:1});
 let after="",all:ReviewFlag[]=[];
 do{
  const data=await issueRequest(scope,{flags:[],after,limit:100});
  if(data.scope!==scope||!Array.isArray(data.flags))throw Error("Unexpected issue database response");
  all=mergeFlags(all,readReviewFlags(JSON.stringify(data.flags),scope));
  if(data.nextCursor==null)break;
  if(typeof data.nextCursor!=="string"||data.nextCursor<=after)throw Error("Invalid cursor");
  after=data.nextCursor;
 }while(true);
 return all;
}
export type RepairDiagnostic={issueId:string;diagnosticId:number;status:string;ownerAccepted:boolean;diagnostic:{outcome:string;reason:string;sourceSha256:string;candidateSha256?:string;before?:number[][][];after?:number[][][];guided?:number[][][];evidence?:string[];traceOutcome?:string}};
export async function readRepairDiagnostics(scope:string){
 let after="",records:RepairDiagnostic[]=[],history:{scope:string;count:number;registered:boolean}[]=[];
 do{const data=await issueRequest(scope,{action:"diagnostics",after,limit:25});
  if(data.scope!==scope||!Array.isArray(data.records))throw Error("Unexpected diagnosis response");
  records.push(...data.records);history=Array.isArray(data.history)?data.history:[];
  if(data.nextCursor==null)break;if(typeof data.nextCursor!=="string"||data.nextCursor<=after)throw Error("Invalid cursor");after=data.nextCursor;
 }while(true);
 return {records,history};
}
export async function acceptRepairDiagnostic(scope:string,issueId:string,diagnosticId:number){
 const data=await issueRequest(scope,{action:"accept",issueId,diagnosticId});
 if(data.ownerAccepted!==true||data.commercialAuthority!==false)throw Error("Acceptance not recorded");
}


export const ISSUE_REPAIR:Record<IssueType,string>={
 unclassified:"Classify the issue before a repair is queued.",
 missing:"Recover the missing component from original source evidence.",
 extra:"Check whether the detected component is a false positive; exclude it only after source verification.",
 incorrect_position:"Reconcile the component coordinates and source registration.",
 incorrect_size:"Reconcile the source dimensions, scale and physical boundary.",
 incorrect_type:"Reclassify the component from source symbols and specifications.",
 incorrect_material:"Reconcile the component finish against the source legend or schedule."
};

/** Repeated trigger presses must not create duplicate open issues for one target.
 * Scope, level, component and classification remain independent.
 */
export function existingMark(flags:readonly ReviewFlag[],candidate:ReviewFlag):ReviewFlag|undefined{
 return flags.find(f=>{
  if(f.removed||f.resolved||f.scope!==candidate.scope||f.levelId!==candidate.levelId||f.kind!==candidate.kind||f.issueType!==candidate.issueType)return false;
  if(f.targetId&&candidate.targetId&&f.targetId===candidate.targetId)return true;
  if(!f.mark||!candidate.mark||f.mark.kind!==candidate.mark.kind||f.mark.reference!==candidate.mark.reference||f.mark.points.length!==candidate.mark.points.length)return false;
  const same=(a:FlagPoint,b:FlagPoint)=>Math.hypot(a[0]-b[0],a[1]-b[1],a[2]-b[2])<.025;
  const a=f.mark.points,b=candidate.mark.points;
  if(f.mark.kind==="plan-line")return (same(a[0],b[0])&&same(a[1],b[1]))||(same(a[0],b[1])&&same(a[1],b[0]));
  if(f.mark.kind==="plan-area")return b.some((_,offset)=>a.every((p,i)=>same(p,b[(offset+i)%b.length]))||a.every((p,i)=>same(p,b[(offset-i+b.length)%b.length])));
  return a.every((p,i)=>same(p,b[i]));
 });
}

export function removeFlag(flag:ReviewFlag):ReviewFlag{return updateFlag(flag,{removed:true,resolved:true});}

export async function repairReplayStatus(scope:string,start=false):Promise<string>{
 const data=await issueRequest(scope,{action:start?"run-replay":"replay-status"});
 return typeof data.replayStatus==="string"?data.replayStatus:"unavailable";
}
export async function readHistoricalFlags(scope:string,parentScope:string){
 const all:ReviewFlag[]=[];let after="";
 do{const data=await issueRequest(scope,{action:"history",parentScope,after,limit:100});
  if(data.historical!==true||!Array.isArray(data.flags))throw Error("Invalid history");
  all.push(...readReviewFlags(JSON.stringify(data.flags),parentScope));
  if(data.nextCursor==null)break;if(typeof data.nextCursor!=="string"||data.nextCursor<=after)throw Error("Invalid history cursor");after=data.nextCursor;
 }while(true);return all;
}
