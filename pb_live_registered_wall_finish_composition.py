"""Normal Analyse connection for registered, complete mixed-material wall faces.

Retains the existing physical wall/opening universe and registration authorities.
The separate finish partition consumer cannot mint a wall, an opening or a
trade deduction rule. Only complete original partitions enter unreviewed
customer output; no estimator approval or pricing is supplied here.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math

from pb_migration_contracts import EvidenceResolutionStatus as Status, QuantityEvidence, stable_contract_id

_BATCH_SEAL = object()


@dataclass(frozen=True)
class RegisteredWallFinishBatch:
    receipt_id: str
    review_json: str
    _seal: object

    def __post_init__(self):
        if self._seal is not _BATCH_SEAL:
            raise TypeError("registered wall finish batch is producer-owned")


def _batch_from_review(review):
    # Only the physical-net producer route is eligible. The historical
    # trade-scope review is intentionally not a commercial promotion.
    if (review.get("status")!="CANDIDATE"
            or review.get("reason")!="registered_wall_finish_sections_net_reconciled"
            or review.get("physical_net_geometry") is not True
            or not review.get("sections")):
        return None
    encoded=json.dumps(review,sort_keys=True,separators=(",",":"),allow_nan=False)
    return RegisteredWallFinishBatch(stable_contract_id("registered_wall_finish_batch",
        encoded,digest_chars=32),encoded,_BATCH_SEAL)


def collect_live_registered_wall_finish_batches(*, source, gross, publication):
    """Use registered physical candidates from this exact live source run.

    Multi-member whole-wall frames are deliberately not assigned to one
    member's elevation; that requires an independent full-frame mapping.
    """
    from pb_live_gross_wall_geometry_composition import LiveGrossWallGeometryComposition
    from pb_live_external_physical_net_wall_publication import LiveExternalPhysicalNetWallPublication
    from pb_source_visibility_authority import SourceVisibilityProducer
    from pb_internal_elevation_wall_face_authority import (
        InternalElevationWallFaceProducer, InternalElevationWallFaceSelector)
    from pb_internal_elevation_finish_binding_authority import InternalElevationFinishBindingProducer
    from pb_source_room_face_authority import build_source_room_face_authority
    from pb_source_material_semantic_authority import SourceMaterialSemanticProducer
    from pb_physical_scale_authority import PhysicalScaleSelector
    if (type(source) is not SourceVisibilityProducer
            or type(gross) is not LiveGrossWallGeometryComposition
            or type(publication) is not LiveExternalPhysicalNetWallPublication):
        raise TypeError("live registered wall finish requires original compositions")
    receipts=publication.finish_geometry_receipts
    if not receipts:
        return (),("registered_physical_finish_geometry_unavailable",)
    if (gross.revision_id!=publication.revision_id
            or gross.gross_wall_geometry_authority is None
            or gross.cross_sheet_registration_authority is None
            or gross.physical_wall_candidate_authority is None):
        return (),("registered_wall_finish_upstream_unresolved",)
    traces={t.physical_wall_id:t for t in gross.traces}
    candidates=[]
    for receipt in receipts:
        gs=receipt.gross_selector
        trace=traces.get(gs.physical_wall_id)
        if (trace is None or len(receipt.member_wall_candidate_ids)!=1
                or gross.gross_selectors.get(gs.physical_wall_id)!=gs):
            continue
        for page in sorted(set(trace.registration_target_page_ids)):
            candidates.append((receipt,InternalElevationWallFaceSelector(
                document_id=gs.document_id,revision_id=gs.revision_id,
                source_sha256=gs.source_sha256,snapshot_id=gs.snapshot_id,
                source_page_id=gs.page_id,target_page_id=page,
                physical_wall_id=receipt.member_wall_candidate_ids[0])))
    if not candidates:
        return (),("unique_registered_wall_finish_frame_unavailable",)
    walls=gross.physical_wall_candidate_authority
    face_producer=InternalElevationWallFaceProducer.from_authorities(
        cross_sheet_authority=gross.cross_sheet_registration_authority,
        physical_wall_authority=walls,room_face_authority=build_source_room_face_authority(walls),
        source_visibility_producer=source)
    mapped=[]; diagnostics=[]
    for receipt,selector in candidates:
        result=face_producer.publish(selector)
        if result.status is not Status.CORROBORATED or result.record is None:
            diagnostics.extend(result.reason_codes)
            continue
        mapped.append((receipt,selector,result.record))
    if not mapped:
        return (),tuple(dict.fromkeys(diagnostics or ["registered_wall_face_unavailable"]))
    # Publish the material authority only after an original wall-side mapping
    # exists. Source snapshots are not rewritten to borrow semantic support.
    material=SourceMaterialSemanticProducer.from_source_visibility_producer(source).publish(gross.revision_id)
    scales=source.physical_scale_producer()
    producer=InternalElevationFinishBindingProducer.from_authorities(
        wall_face_authority=face_producer.authority(),material_authority=material,
        physical_wall_authority=walls)
    batches=[]
    for receipt,selector,face in mapped:
        scale_selector=PhysicalScaleSelector(document_id=selector.document_id,
            revision_id=selector.revision_id,source_sha256=selector.source_sha256,
            snapshot_id=selector.snapshot_id,page_id=selector.target_page_id,
            viewport_id=face.target_viewport_id)
        scales.publish_scope(scale_selector)
        review=producer.review_sections(selector,source=source,
            gross_authority=gross.gross_wall_geometry_authority,scale_authority=scales.authority(),
            physical_net_receipt=receipt)
        batch=_batch_from_review(review)
        if batch is None:
            diagnostics.append(review["reason"])
        else:
            batches.append(batch)
    return tuple(batches),tuple(dict.fromkeys(diagnostics))


def _read_batch(batch):
    if (type(batch) is not RegisteredWallFinishBatch or batch._seal is not _BATCH_SEAL
            or stable_contract_id("registered_wall_finish_batch",batch.review_json,
                                  digest_chars=32)!=batch.receipt_id):
        raise ValueError("unverified registered wall finish batch")
    review=json.loads(batch.review_json)
    if (review["physical_net_geometry"] is not True or review["status"]!="CANDIDATE"
            or review["reason"]!="registered_wall_finish_sections_net_reconciled"):
        raise ValueError("registered wall finish batch has no complete original partition")
    return review


def project_live_registered_wall_finish_batches(batches, *, workspace_id, project_id,
                                                existing_finish_reports=()):
    """Seal and project independent face batches, preserving previous owners.

    A competing face or reused original finish mark quarantines every new
    competing batch. Whole-face historical rows always take precedence.
    """
    from pb_quantity_takeoff_adapter import (CommercialTakeoffSourceTrace,
        CommercialMeasurementAuthority, quantities_to_takeoff_output_rows)
    from pb_source_closed_run_export import seal_source_closed_run
    from pb_customer_output_verification import verify_sealed_customer_output
    reviews=[_read_batch(b) for b in batches]
    old_faces=set(); old_walls=set()
    for report in existing_finish_reports:
        faces=tuple(report.get("physical_face_ids") or ())
        walls=tuple(report.get("physical_wall_ids") or ())
        if not faces or not walls:
            return (),("existing_wall_finish_ownership_unresolved",)
        old_faces.update(faces);old_walls.update(walls)
    conflicts=set()
    mark_sets=[{(r["source_scope"]["source_sha256"],occ)
                for s in r["sections"] for occ in s["source_region"]["occurrence_ids"]}
               for r in reviews]
    for i,r in enumerate(reviews):
        if (r["physical_face_id"] in old_faces or
                {r["physical_wall_id"],r["physical_wall_frame_id"]} & old_walls):
            conflicts.add(i)
        for j in range(i+1,len(reviews)):
            other=reviews[j]
            if r["physical_face_id"]==other["physical_face_id"] or mark_sets[i]&mark_sets[j]:
                conflicts.update((i,j))
    diagnostics=[]
    rows=[]
    for i,r in enumerate(reviews):
        if i in conflicts:
            diagnostics.append("competing_existing_or_registered_wall_finish_owner")
            continue
        root=r["source_scope"]
        quantities=[]; traces={}; authorities={}
        for section in r["sections"]:
            area=section["net_area_m2"]
            if (type(area) not in (int,float) or not math.isfinite(area) or area<0):
                raise ValueError("invalid registered wall finish area")
            if area==0:
                continue
            rid=section["region_id"]; proof=section["source_region"]
            eid=tuple(dict.fromkeys((batches[i].receipt_id,r["wall_face_mapping_record_id"],
                r["gross_record_id"],r["net_record_id"],r["scale_record_id"],
                r["opening_universe_record_id"],*r["physical_void_record_ids"],rid,
                proof["definition_id"],*proof["original_mark_evidence_ids"])))
            qid=stable_contract_id("qty_registered_wall_finish",{
                "region":rid,"net":r["net_record_id"],"area":area},digest_chars=32)
            metadata={**root,"parent_surface_id":r["physical_face_id"],
                "physical_wall_id":r["physical_wall_id"],"physical_wall_frame_id":r["physical_wall_frame_id"],
                "physical_face_id":r["physical_face_id"],"finish_code":section["finish_code"],
                "semantic_finish":section["semantic_finish"],"registered_finish_region":proof,
                "gross_area_m2":section["gross_area_m2"],
                "opening_deduction_m2":section["opening_deduction_m2"],
                "resolved_scale_id":r["scale_record_id"],"scale_status":"resolved","scale_conflicts":(),
                "section":"Internal","element":"Wall finish area ("+section["finish_code"]+")",
                "location":r["physical_face_id"],"substrate":"Wall",
                "finish_system":section["semantic_finish"],"row_role":"wall_finish",
                "inclusion_status":"PROVISIONAL","commercial_projection_allowed":True}
            q=QuantityEvidence(quantity_id=qid,family="wall_finish_area",
                semantic_key="wall_finish_area:"+rid+":"+section["finish_code"],
                value=float(area),unit="m2",input_entity_ids=(rid,),
                formula="area(original_registered_finish_region intersect physical_net_wall)",
                formula_version="registered_wall_finish_v1",evidence_ids=eid,
                authority="source_registered_scaled_geometry",status="corroborated",
                confidence=1.0,metadata=metadata)
            traces[qid]=CommercialTakeoffSourceTrace(workspace_id=workspace_id,
                project_id=project_id,document_id=root["document_id"],source_sha256=root["source_sha256"],
                source_page=root["page_id"],viewport_id=root["viewport_id"],
                revision_id=root["revision_id"],current_revision_id=root["revision_id"],
                evidence_ids=eid,canonical_entity_ids=(rid,),
                source_bbox=tuple(proof["source_bbox_pdf_pts"]),
                metadata={"snapshot_id":root["snapshot_id"],"family":"wall_finish_area"})
            authorities[qid]=CommercialMeasurementAuthority(method="scaled_geometry",
                resolved_scale_id=r["scale_record_id"],scale_status="resolved")
            quantities.append(q)
        if not quantities:
            continue
        run=seal_source_closed_run(quantities,project_id=project_id,traces_by_quantity_id=traces)
        projected=tuple(quantities_to_takeoff_output_rows(quantities,
            traces_by_quantity_id=traces,authorities_by_quantity_id=authorities))
        verify_sealed_customer_output(run,projected)
        rows.extend(projected)
    return tuple(rows),tuple(dict.fromkeys(diagnostics))
