"""Automatic native section discovery without inferred dividers or room labels.

A source material mark is the section label only when the independent material
producer corroborates its entire scope. Existing authentication still requires
the actual PDF text and a closed, explicitly identified native finish path.
"""
from __future__ import annotations

from shapely.geometry import Polygon, box

from pb_migration_contracts import EvidenceResolutionStatus as Status
from pb_source_material_semantic_authority import (
    SourceMaterialDefinitionSelector, SourceMaterialOccurrenceSelector,
    SourceMaterialSemanticProducer,
)


def discover_native_section_ownership(*,source,revision_id,snapshot_id,page_id,
                                      viewport_id,physical_room_id,parent_ring,
                                      material_producer=None,family=None,interior_holes=()):
    if family is not None and family not in ("floor", "ceiling"):
        raise ValueError("unsupported section discovery family")
    # Confirm that the source snapshot really owns the requested parent.
    # A separately ingested semantic sheet may carry another snapshot even
    # when the PDF bytes and revision are identical.
    published=source.published_snapshot_for_revision(revision_id)
    if (published is None or published.snapshot.snapshot_id!=snapshot_id
            or page_id not in {str(p) for p in published.coverage.decoded_pages}
            or page_id in {str(p) for p in published.coverage.failed_pages}):
        return {"physical_room_id":physical_room_id,"sections":()}
    shape=Polygon(parent_ring, holes=interior_holes)
    if not shape.is_valid or shape.area<=0:
        return {"physical_room_id":physical_room_id,"sections":()}
    # A caller must not provide an arbitrary material result. Reuse is limited
    # to an actual producer belonging to this original source.
    if material_producer is None:
        material_producer=SourceMaterialSemanticProducer.from_source_visibility_producer(source)
        authority=material_producer.publish(revision_id)
    elif (type(material_producer) is not SourceMaterialSemanticProducer
          or material_producer._source is not source):
        raise ValueError("original material producer required")
    else:
        authority=material_producer.publish(revision_id)
    role_gate=None
    if family is not None:
        if family=="floor":
            from pb_cross_view_floor_finish_authority import _definition_is_floor_finish
            role_gate=_definition_is_floor_finish
        else:
            from pb_cross_view_ceiling_finish_authority import _definition_is_ceiling_finish
            role_gate=_definition_is_ceiling_finish
    # Resolve the exact original scope, including an empty-but-blocked
    # occurrence census. Iterating only scopes containing records can hide
    # failed or competing material ownership on the requested viewport.
    selector=SourceMaterialOccurrenceSelector(
        document_id=published.revision.document_id, revision_id=revision_id,
        source_sha256=published.revision.source_sha256, snapshot_id=snapshot_id,
        page_id=page_id, viewport_id=viewport_id)
    scope=authority.resolve_occurrences(selector)
    if scope.status is not Status.CORROBORATED or not scope.scope_complete:
        return {"physical_room_id":physical_room_id,"sections":()}
    rows={}
    for occurrence in scope.records:
        if (occurrence.document_id,occurrence.revision_id,occurrence.source_sha256,
                occurrence.snapshot_id,occurrence.page_id,occurrence.viewport_id)!=selector.key:
            return {"physical_room_id":physical_room_id,"sections":()}
        if role_gate is not None:
            res=authority.resolve_definition(SourceMaterialDefinitionSelector(
                document_id=occurrence.document_id,revision_id=revision_id,
                source_sha256=occurrence.source_sha256,snapshot_id=snapshot_id,
                code=occurrence.code))
            definition=res.record
            if (res.status is not Status.CORROBORATED or definition is None
                    or definition.record_id!=occurrence.definition_record_id
                    or definition.semantic_finish!=occurrence.semantic_finish):
                continue
            if not role_gate(definition):
                continue
        glyph=box(*occurrence.bbox_pdf_pts)
        if glyph.area<=0 or not shape.contains(glyph) or shape.boundary.intersects(glyph):
            continue
        row={"section_id":occurrence.record_id,
             "label":occurrence.raw_text,
             "label_bounds_pdf_pts":tuple(occurrence.bbox_pdf_pts)}
        if occurrence.record_id in rows:
            return {"physical_room_id":physical_room_id,"sections":()}
        rows[occurrence.record_id]=row
    return {"physical_room_id":physical_room_id,
            "sections":tuple(rows[k] for k in sorted(rows))}
