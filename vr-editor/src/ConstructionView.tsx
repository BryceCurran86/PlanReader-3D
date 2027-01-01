import { useState } from "react";
import { VISIBLE_CONSTRUCTION_STAGES, stageDetails, visibleConstructionStage } from "./constructionStages";
import type { ConstructionStage } from "./constructionStages";
import { CONSTRUCTION_LAYERS } from "./constructionLayers";
import type { LayerOverrides, LayerMode } from "./constructionLayers";
import { CONSTRUCTION_REFERENCES, NCC_ADOPTION, NCC_REFERENCES } from "./constructionStandards";
import { inAustralia, region as country } from "./region";
import { AU_WIND_CLASSES, windClassSpec, type AuWindClass } from "./auFramingVisual";
import type { AuComplianceReport } from "./auStandardsCompliance";

export function ConstructionView({ stage, onStage }: { stage: ConstructionStage; onStage: (stage: ConstructionStage) => void }) {
  return <label className="stage-select">View
    <select value={visibleConstructionStage(stage)} onChange={event => onStage(event.currentTarget.value as ConstructionStage)}
      title={stageDetails(stage).description}>
      {VISIBLE_CONSTRUCTION_STAGES.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
    </select>
  </label>;
}

export function ConstructionLayerPanel({layers,onLayers}:{layers:LayerOverrides;onLayers:(layers:LayerOverrides)=>void}){
 return <details className="construction-standards">
 <summary>Construction layers</summary>
 <p>Auto follows the stage. Show or hide a layer independently; bird’s-eye cutaway still hides roof and ceilings.</p>
 <p>Plasterboard stages show nominal finishes on eligible verified source faces and ceilings (bounded preview), not verified material specifications. Framing is shown for editable draft assemblies; a source wall face alone does not identify framing. Source opening markers are review evidence, not wall cutouts.</p>
 <button type="button" onClick={()=>onLayers({})}>Reset to stage defaults</button>
 {CONSTRUCTION_LAYERS.map(([id,label])=><label key={id}>{label}
 <select value={layers[id]??"auto"} onChange={e=>onLayers({...layers,[id]:e.currentTarget.value as LayerMode})}>
 <option value="auto">Auto</option><option value="show">Show</option><option value="hide">Hide</option>
 </select></label>)}
 </details>;
}

const STATUS_BADGE: Record<string, { label: string; bg: string; fg: string }> = {
  pass: { label: "PASS", bg: "#174b3a", fg: "#b9f5dc" },
  warn: { label: "CHECK", bg: "#5a3f11", fg: "#ffe2a8" },
  fail: { label: "FAIL", bg: "#5f1d24", fg: "#ffd0d4" },
  info: { label: "INFO", bg: "#243542", fg: "#cfe3ef" },
};

export function StandardsPanel({
  windClass = "N2",
  onWindClass,
  compliance,
  jurisdiction,
  onJurisdiction,
  buildingClass,
  onBuildingClass,
}: {
  windClass?: AuWindClass;
  onWindClass?: (next: AuWindClass) => void;
  compliance?: AuComplianceReport | null;
  jurisdiction?: string;
  onJurisdiction?: (next: string) => void;
  buildingClass?: string;
  onBuildingClass?: (next: string) => void;
} = {}) {
  const [localRegion, setLocalRegion] = useState("QLD");
  const [localClass, setLocalClass] = useState("housing");
  const region = jurisdiction ?? localRegion;
  const classification = buildingClass ?? localClass;
  const setRegion = onJurisdiction ?? setLocalRegion;
  const setClassification = onBuildingClass ?? setLocalClass;
  const windSpec = windClassSpec(windClass);

  return <details className="construction-standards" open={!!compliance && (compliance.summary.fail > 0 || compliance.summary.warn > 0)}>
    <summary>
      Australian standards{compliance ? ` · ${windClass} (${compliance.summary.pass} pass · ${compliance.summary.warn} check · ${compliance.summary.fail} fail)` : ""}
    </summary>
    {!inAustralia()&&<p>These are Australian rules, for reference only. The framing shown has timbers at the spacing usual in {country().name}, as a guide only. Use your own building code and engineer for {country().name}.</p>}
    <div className="standards-filters">
      <label>Jurisdiction
        <select value={region} onChange={event => setRegion(event.currentTarget.value)}>
          <option value="">Select</option>
          {["ACT", "NSW", "NT", "QLD", "SA", "TAS", "VIC", "WA"].map(value => <option key={value}>{value}</option>)}
        </select>
      </label>
      <label>Building class
        <select value={classification} onChange={event => setClassification(event.currentTarget.value)}>
          <option value="">Select</option>
          <option value="housing">Class 1 or 10</option>
          <option value="other">Class 2 to 9 or mixed</option>
        </select>
      </label>
      {onWindClass && <label>AS 4055 Wind class
        <select value={windClass} onChange={event => onWindClass(event.currentTarget.value as AuWindClass)}>
          {AU_WIND_CLASSES.map(code => <option key={code} value={code}>{windClassSpec(code).label}</option>)}
        </select>
      </label>}
    </div>

    {compliance && <div className="live-standards-audit" style={{ marginTop: 8, padding: 8, borderRadius: 6, background: "rgba(18, 32, 42, 0.72)", border: "1px solid rgba(114, 158, 178, 0.35)" }}>
      <div style={{ fontWeight: 600, marginBottom: 4 }}>
        Live VR Edit Audit · {windSpec.standard} ({windSpec.code}, {windSpec.designGustMs} m/s)
      </div>
      <div style={{ fontSize: "0.85em", opacity: 0.92, marginBottom: 6 }}>
        Bracing cue ({compliance.bracing.footprintM2} m²): X {compliance.bracing.providedXKn}/{compliance.bracing.requiredXKn} kN · Z {compliance.bracing.providedZKn}/{compliance.bracing.requiredZKn} kN · {compliance.bracing.plySheets} F11 ply · {compliance.bracing.metalStraps} X-straps · {compliance.bracing.cycloneRods} cyclone rods
      </div>
      <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: 6 }}>
        {compliance.checks.map(check => {
          const badge = STATUS_BADGE[check.status] ?? STATUS_BADGE.info;
          return <li key={check.id} style={{ padding: "6px 8px", borderRadius: 4, background: "rgba(10, 19, 26, 0.65)", border: "1px solid rgba(114, 158, 178, 0.22)" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
              <span style={{ fontSize: "0.75em", fontWeight: 700, padding: "1px 6px", borderRadius: 3, background: badge.bg, color: badge.fg }}>{badge.label}</span>
              <strong>{check.title}</strong>
              <span style={{ fontSize: "0.8em", opacity: 0.8 }}>{check.standard} · {check.clause}</span>
            </div>
            <div style={{ fontSize: "0.86em", marginTop: 2 }}>{check.summary}</div>
            <div style={{ fontSize: "0.78em", opacity: 0.82, marginTop: 2 }}>{check.detail}</div>
          </li>;
        })}
      </ul>
      <p style={{ fontSize: "0.75em", opacity: 0.78, marginTop: 6, marginBottom: 0 }}>{compliance.disclaimer}</p>
    </div>}

    {region === "QLD" && <p>Queensland lists NCC 2022 until 30 April 2027 and NCC 2025 from 1 May 2027. <a href={NCC_ADOPTION} target="_blank" rel="noreferrer">Queensland adoption dates</a></p>}
    <p>Confirm the project approval date, variations and referenced editions with the relevant certifier or trade. The editor records design choices and references for review.</p>
    {classification === "other"
      ? <p>Use the applicable volume and project-specific pathway. <a href={NCC_REFERENCES} target="_blank" rel="noreferrer">National Construction Code editions</a></p>
      : <ul>{CONSTRUCTION_REFERENCES.map(reference => <li key={reference.area}>
        <strong>{reference.area}</strong> · {reference.scope}
        <div>{reference.documents}</div>
        <div>{reference.evidence} <a href={reference.url} target="_blank" rel="noreferrer">Reference</a></div>
      </li>)}</ul>}
  </details>;
}
