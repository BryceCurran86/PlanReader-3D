import {useRef,useState} from "react";
import {accessoryQuantities} from "./openingAccessoryGeometry.ts";
import {openingFinishQuantities} from "./openingFinishGeometry.ts";
import {vrDraftTakeoff,localIndicativeWallCost} from "./vrDraftTakeoff.ts";
import type {BuildState} from "./buildPlacement.ts";

type Props={build:BuildState;rate:string;onRate:(value:string)=>void;
  onSave:()=>void;onRestore:(file:File)=>void;status:string};
export function VrDraftReviewPanel({build,rate,onRate,onSave,onRestore,status}:Props){
  const file=useRef<HTMLInputElement>(null);
  const q=vrDraftTakeoff(build);
  const [finishRates,setFinishRates]=useState<Record<string,string>>({});
  const finishes=build.walls.flatMap(w=>w.openings.map(o=>({wall:w.proposalId,kind:o.openingKind,...openingFinishQuantities(w,o)})));
  const finishTotals=new Map<string,number>();
  for(const f of finishes){
   for(const r of f.rows){const key=f.kind+" "+r.part+" "+r.material+" #"+r.color.toString(16).padStart(6,"0");finishTotals.set(key,(finishTotals.get(key)??0)+r.areaM2);}
   for(const [name,area] of [["jamb reveal",f.frameSurface.jambRevealM2],["head reveal",f.frameSurface.headRevealM2],["sill reveal",f.frameSurface.sillRevealM2],["exposed frame face/end",f.frameSurface.exposedFaceM2+f.frameSurface.freeEndM2]] as const){if(area>0){const key=f.kind+" "+name+" "+f.frameMaterial;finishTotals.set(key,(finishTotals.get(key)??0)+area);}}
  }
  for(const w of build.walls)for(const o of w.openings)for(const a of accessoryQuantities(w,o)){const key=o.openingKind+" "+a.kind+(a.paintable?" - paintable stock":" - factory finish stock");finishTotals.set(key,(finishTotals.get(key)??0)+a.areaM2);}
  const cover=finishes.reduce((n,f)=>n+f.wallCoverM2,0);
  const indicativePaintArea=Math.max(0,q.indicativeTwoFaceLiningM2-cover);
  const total=localIndicativeWallCost(q,rate);
  return <div className="section-block" aria-label="Local VR draft review and backup">
    <h2>VR draft quantities and backup</h2>
    <p className="muted">Unapproved local study only. Not a PlanReader customer estimate or
      source-authenticated measurement. No construction assemblies are assumed.</p>
    {q.unverifiedOpeningDimensions>0&&<p role="status">{q.unverifiedOpeningDimensions} openings have unverified
      width, height or sill dimensions. Related wall, lining, finish quantities and costs are provisional.</p>}
    <div className="scope-info" aria-label="Indicative draft dimensions">
      <div><span>Draft walls</span><strong>{q.draftWalls}</strong></div>
      <div><span>Wall run</span><strong>{q.wallRunM.toFixed(3)} m</strong></div>
      <div><span>Net wall area, one face</span><strong>{q.wallNetFaceM2.toFixed(3)} m²</strong></div>
      <div><span>Indicative two-face lining</span><strong>{q.indicativeTwoFaceLiningM2.toFixed(3)} m²</strong></div>
      <div><span>Skirting candidate, both faces</span><strong>{q.skirtingCandidateM.toFixed(3)} m</strong></div>
      <div><span>Ceiling surface candidate</span><strong>{q.ceilingCandidateM2.toFixed(3)} m²</strong></div>
      <div><span>Doors / windows</span><strong>{q.draftDoors} / {q.draftWindows}</strong></div>
    </div>
    <label>Optional indicative lining-only rate (AUD/m², not verified)
      <input type="text" inputMode="decimal" placeholder="Leave blank to show unpriced"
        value={rate} maxLength={9} onChange={event=>onRate(event.currentTarget.value)}/>
    </label>
    <p role="status">{total===null
      ? "No approved rate loaded. Draft costs remain unpriced."
      : "Illustrative lining-only subtotal: A$"+total+
        " · owner-supplied rate; excludes all other trades, labour assumptions and tax verification."}</p>
    <details><summary>Independent opening finishes - local design</summary>
      <p>Developed moulding surfaces for full mitred profiles, projected areas for clipped trim, and exposed rectangular frame surfaces. Covered frame faces and concealed contacts excluded. Nominal profiles only; accessory stock surfaces are separately listed, before mutual contact deductions; hardware is not wall paint. Wall paint face allowance after trim coverage: {indicativePaintArea.toFixed(3)} m2 (before junction corrections). Structural lining quantity above is unchanged.</p>
      {Array.from(finishTotals).map(([name,area])=>{const rate=finishRates[name]??"";const valid=/^(?:0|[1-9][0-9]{0,5})(?:\.[0-9]{1,2})?$/.test(rate);return <div key={name}><label>{name}: {area.toFixed(3)} m2 <input value={rate} inputMode="decimal" placeholder="AUD/m2" onChange={e=>setFinishRates(old=>({...old,[name]:e.target.value}))}/></label><span>{valid?" A$"+(area*Number(rate)).toFixed(2):" Unpriced"}</span></div>;})}
      <p>Partial finish subtotal: A${Array.from(finishTotals).reduce((n,[k,a])=>n+(/^(?:0|[1-9][0-9]{0,5})(?:\.[0-9]{1,2})?$/.test(finishRates[k]??"")?a*Number(finishRates[k]):0),0).toFixed(2)}</p>
    </details>
    <details><summary>Components requiring a verified assembly profile</summary>
      <ul>{q.unpricedTrades.map(x=><li key={x}>{x}</li>)}</ul>
    </details>
    <div className="tool-group" role="group" aria-label="Local draft file actions">
      <button type="button" onClick={onSave}>Export local draft + undo history</button>
      <button type="button" onClick={()=>file.current?.click()}>Reopen saved draft file</button>
      <input type="file" ref={file} accept=".json,application/json" hidden
        onChange={event=>{const chosen=event.currentTarget.files?.[0];
          if(chosen)onRestore(chosen);
          event.currentTarget.value="";}}/>
    </div>
    {status&&<p role="status">{status}</p>}
    <p className="muted">Draft files only reopen against exactly the same workspace,
      original source SHA, revision, model revision and snapshot. They do not publish quantities.</p>
  </div>;
}
