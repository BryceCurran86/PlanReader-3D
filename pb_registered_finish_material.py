"""Bind a registered finish polygon to the original material producer.

No quantity promotion: incomplete scope, conflicting marks and foreign
snapshot evidence remain blocked. Repeated identical marks represent one
surface, not multiple billable quantities.
"""
from shapely.geometry import Polygon, box
from pb_migration_contracts import EvidenceResolutionStatus as Status
from pb_source_material_semantic_authority import (
    SourceMaterialSemanticProducer, SourceMaterialDefinitionSelector,
    SourceMaterialOccurrenceSelector,
)


def resolve_registered_finish_material(*, source, revision_id, review, producer=None):
    from pb_cross_view_floor_finish_authority import _definition_is_floor_finish
    from pb_cross_view_ceiling_finish_authority import _definition_is_ceiling_finish
    def blocked(reason): return {"status":"ABSTAIN","reason":reason}
    published=source.published_snapshot_for_revision(revision_id)
    if published is None:return blocked("source_snapshot_unavailable")
    metric=review.get("registered_metric_review",{})
    scale=metric.get("scale",{})
    page=str(review.get("page_id",""));viewport=scale.get("viewport_id")
    family=review.get("family");code=review.get("finish_code")
    if family not in ("floor","ceiling") or not code or not viewport or scale.get("source_sha256")!=published.revision.source_sha256 or str(scale.get("page_number"))!=page:
        return blocked("material_metric_scope_mismatch")
    if review.get("finished_face_coverage_review",{}).get("status")!="FINISHED_FACE_COVERAGE_CORROBORATED" or not metric.get("net_metric"):
        return blocked("finished_surface_unavailable")
    shape=Polygon(review["finished_face_candidate_pdf_pts"])
    if not shape.is_valid or shape.area<=0:return blocked("invalid_surface")
    lineage=dict(document_id=published.revision.document_id,revision_id=revision_id,source_sha256=published.revision.source_sha256,snapshot_id=published.snapshot.snapshot_id)
    if producer is None:
        factory=(SourceMaterialSemanticProducer.for_physical_plan_view_shadow if family=="floor" else SourceMaterialSemanticProducer.for_source_connected_original_rcp_plan_shadow)
        producer=factory(source,page_ids=(page,))
    if type(producer) is not SourceMaterialSemanticProducer or producer._source is not source:return blocked("foreign_material_producer")
    authority=producer.publish(revision_id)
    # Derived viewport IDs include producer lineage. Rebind only to the
    # unique independently produced same-page, same-role, same-extent view.
    metric_viewport=viewport
    extent=review.get("registered_viewport_bbox_pdf_pts")
    if extent is not None:
        expected_role="floor_finish_plan" if family=="floor" else "reflected_ceiling_plan"
        matches=[v for v in producer.published_plan_viewports() if v.view_type==expected_role and str(v.page_number)==page and v.bounding_box is not None and len(extent)==4 and all(abs(a-b)<=.001 for a,b in zip(extent,v.bounding_box))]
        if len(matches)!=1:return blocked("material_viewport_correspondence_unresolved")
        viewport=matches[0].view_id
    scope=authority.resolve_occurrences(SourceMaterialOccurrenceSelector(**lineage,page_id=page,viewport_id=viewport))
    if scope.status is not Status.CORROBORATED or not scope.scope_complete:return blocked("material_scope_incomplete")
    role_gate=_definition_is_floor_finish if family=="floor" else _definition_is_ceiling_finish
    owned=[]
    for occurrence in scope.records:
        bounds=box(*occurrence.bbox_pdf_pts)
        if not shape.intersects(bounds):continue
        if not shape.contains(bounds):return blocked("material_crosses_surface_boundary")
        if any(getattr(occurrence,k)!=v for k,v in lineage.items()) or occurrence.page_id!=page or occurrence.viewport_id!=viewport:return blocked("foreign_material_occurrence")
        result=authority.resolve_definition(SourceMaterialDefinitionSelector(**lineage,code=occurrence.code))
        definition=result.record
        if result.status is not Status.CORROBORATED or definition is None or definition.record_id!=occurrence.definition_record_id or definition.semantic_finish!=occurrence.semantic_finish:return blocked("material_definition_unresolved")
        if not role_gate(definition):continue
        if occurrence.code!=code:return blocked("competing_surface_finish")
        owned.append((occurrence,definition))
    if not owned:return blocked("native_finish_occurrence_missing")
    if len({o.record_id for o,d in owned})!=len(owned) or len({d.record_id for o,d in owned})!=1:return blocked("ambiguous_material_identity")
    expected=[box(*b) for b in review.get("finish_mark_boxes_pdf_pts",())]
    if not expected or any(not any(b.buffer(.001).covers(box(*o.bbox_pdf_pts)) or box(*o.bbox_pdf_pts).buffer(.001).covers(b) for o,d in owned) for b in expected):return blocked("native_finish_mark_correspondence_missing")
    return {"status":"REGISTERED_FINISH_MATERIAL_CORROBORATED",**lineage,"page_id":page,"viewport_id":viewport,"metric_viewport_id":metric_viewport,"finish_code":code,"semantic_finish":owned[0][1].semantic_finish,"definition_id":owned[0][1].record_id,"occurrence_ids":tuple(o.record_id for o,d in owned),"observation_ids":tuple(o.source_evidence_id for o,d in owned),"commercial_publishable":False}
