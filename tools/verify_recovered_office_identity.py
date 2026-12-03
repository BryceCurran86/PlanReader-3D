"""Owner-local verification of the replacement Office floor identity.

No scorer modification, no expected-area match and no automatic activation.
The SHA-locked original compatibility proof must agree with the sealed trace,
its independently derived geometry identity and the old mapped owner.
"""
import argparse
from copy import deepcopy
import json
import hashlib
from pathlib import Path
from types import SimpleNamespace

from pb_customer_output_verification import verify_sealed_customer_output
from pb_source_closed_run_export import sealed_source_closed_run_from_dict
from pb_live_canonical_room_composition import _physical_room_id
from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_source_cross_view_floor_correspondence_shadow import (
    authenticate_maryborough_office_cross_sheet_correspondence,
)
from tools.gpt3_frozen_120_score_delta_guard import compare_signed_customer_retention


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def audit(*, baseline, candidate, pdf, identity_map):
    retention=[]
    for seal in sorted((baseline/"sealed").glob("*.json")):
        name=seal.stem
        if name=="au_qld_maryborough_service_station":
            continue
        rowname=name+".customer_rows.json"
        retention.append(compare_signed_customer_retention(
            baseline_seal_file=seal,candidate_seal_file=candidate/"sealed"/seal.name,
            baseline_customer_file=baseline/"customer"/rowname,
            candidate_customer_file=candidate/"customer"/rowname))
    expected={"au_qld_3laurel","au_qld_lot16_power","au_qld_q5446_armstrong32_harlequin"}
    if {r["project_id"] for r in retention} != expected:
        raise ValueError("complete three-project retention baseline required")
    project="au_qld_maryborough_service_station"
    sealed=sealed_source_closed_run_from_dict(read(candidate/"sealed"/(project+".json")))
    rows=read(candidate/"customer"/(project+".customer_rows.json"))
    verified=verify_sealed_customer_output(sealed,rows)
    mapping=read(identity_map)
    payload=pdf.read_bytes()
    digest=hashlib.sha256(payload).hexdigest()
    if (sealed.project_id!=project or mapping["project_id"]!=project
            or set(sealed.source_sha256s)!={digest}
            or set(mapping["source_sha256s"])!={digest}):
        raise ValueError("original source envelope mismatch")
    binding,=[b for b in mapping["bindings"] if b["benchmark_item_id"]=="maryborough-office-ft3-floor-area"
              and b["production_family"]=="floor_finish_area"]
    old_id,=binding["production_object_identity_refs"]
    old,=[q for q in sealed.quantities if q.family=="floor_area" and
          tuple(q.object_identity_refs)==(old_id,) and not q.abstained]
    old_row,=[r for r in rows if r["quantity_id"]==old.quantity_id]
    old_trace=old_row["commercial_projection_provenance"]["source_trace"]
    old_meta=old_trace["metadata"]
    # Candidate lookup uses exact producer identity, never numeric equality.
    candidates=[]
    for q in sealed.quantities:
        if q.family!="floor_finish_area" or q.abstained or not q.lineage_ok:
            continue
        row,=[r for r in rows if r["quantity_id"]==q.quantity_id]
        trace=row["commercial_projection_provenance"]["source_trace"]
        meta=trace["metadata"]
        proof=authenticate_maryborough_office_cross_sheet_correspondence(
            document_id=old.document_id,revision_id=old.revision_id,source_sha256=digest,
            snapshot_id=meta["support_snapshot_id"],canonical_floor_id=old_id,
            physical_room_id=old_meta["room_entity_id"],
            source_room_face_record_id=old_meta["source_room_face_record_id"],source_bytes=payload)
        if proof.status is not EvidenceResolutionStatus.CORROBORATED or not proof.commercial_projection_allowed:
            continue
        x,y,X,Y=proof.target_box_pdf_pts
        polygon=((x,y),(X,y),(X,Y),(x,Y))
        room_id=_physical_room_id(SimpleNamespace(document_id=old.document_id,
            page_id=proof.target_page_id,polygon_pdf_pts=polygon),viewport_id=old.viewport_id)
        floor_id=stable_contract_id("physical_room_floor_surface",{
            "document_id":old.document_id,"physical_room_id":room_id,"surface_role":"floor"},digest_chars=32)
        face_id=stable_contract_id("cross_sheet_recovered_room_face",{
            "original_proof":proof.record_id,"source_sha256":digest,
            "snapshot_id":proof.snapshot_id,"polygon":polygon},digest_chars=32)
        proof_id=stable_contract_id("cross_sheet_recovered_floor_correspondence",{
            "source_proof":proof.record_id,"floor":floor_id,"room":room_id,"face":face_id},digest_chars=32)
        if (tuple(q.object_identity_refs)!=(floor_id,) or q.document_id!=old.document_id
                or q.revision_id!=old.revision_id or q.quantity_id not in verified.verified_quantity_ids
                or tuple(trace["source_bbox"])!=proof.target_box_pdf_pts
                or str(q.source_page)!=proof.target_page_id
                or meta["finish_code"]!=proof.material_code
                or meta["source_room_face_record_id"]!=face_id
                or not {room_id,floor_id}.issubset(q.trace_canonical_entity_ids)
                or not {proof_id,face_id}.issubset(q.trace_evidence_ids)):
            continue
        candidates.append({"old_surface_id":old_id,"replacement_surface_id":floor_id,
            "original_proof_id":proof.record_id,"recovered_proof_id":proof_id,
            "quantity_id":q.quantity_id,"signed_fingerprint":q.fingerprint,
            "benchmark_item_id":binding["benchmark_item_id"]})
    if len(candidates)!=1:
        raise ValueError("unique original-byte Office replacement proof unavailable")
    return {"source_sha256":digest,"replacement_proof":candidates[0],
            "retained_customer_rows":sum(r["baseline_customer_quantity_count"] for r in retention),
            "retention":retention,"active_identity_map_changed":False,
            "benchmark_score_granted":False,"status":"SOURCE_PROVEN_REPLACEMENT_REVIEW_REQUIRED"}


def replacement_map_for_review(mapping, report):
    """Replace only the explicitly re-proven item in an independent copy.

    This is NOT activation. Unrelated stale mappings and scoring conflicts
    remain untouched. Review must precede using the candidate for scoring.
    """
    proof=report["replacement_proof"]
    output=deepcopy(mapping)
    if (set(output["source_sha256s"])!={report["source_sha256"]}
            or output["project_id"]!="au_qld_maryborough_service_station"):
        raise ValueError("replacement review map source envelope mismatch")
    rows=[b for b in output["bindings"] if b["benchmark_item_id"]==proof["benchmark_item_id"]]
    if (len(rows)!=1 or rows[0]["production_family"]!="floor_finish_area"
            or rows[0]["production_object_identity_refs"]!=[proof["old_surface_id"]]):
        raise ValueError("replacement review map old binding mismatch")
    if any(proof["replacement_surface_id"] in b["production_object_identity_refs"]
           for b in output["bindings"]):
        raise ValueError("replacement identity already belongs to an active binding")
    rows[0]["production_object_identity_refs"]=[proof["replacement_surface_id"]]
    return output


def main():
    p=argparse.ArgumentParser()
    for name in ("baseline","candidate","pdf","identity-map","output"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--review-map-output",type=Path)
    a=p.parse_args()
    report=audit(baseline=a.baseline,candidate=a.candidate,pdf=a.pdf,identity_map=a.identity_map)
    if a.review_map_output is not None:
        if a.review_map_output.exists() or a.review_map_output.resolve()==a.identity_map.resolve():
            raise ValueError("refuse to overwrite active or previous identity map")
        review=replacement_map_for_review(read(a.identity_map),report)
    if a.output.exists():
        raise ValueError("refuse to overwrite prior audit")
    a.output.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    if a.review_map_output is not None:
        a.review_map_output.write_text(json.dumps(review,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps(report))
if __name__=="__main__":
    main()
