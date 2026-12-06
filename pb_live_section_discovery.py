"""Automatic native section discovery without inferred dividers or room labels.

A source material mark is the section label only when the independent material
producer corroborates its entire scope. Existing authentication still requires
the actual PDF text and a closed, explicitly identified native finish path.
"""
from __future__ import annotations

from shapely.geometry import Polygon, box

from pb_migration_contracts import EvidenceResolutionStatus as Status
from pb_source_material_semantic_authority import SourceMaterialSemanticProducer


def discover_native_section_ownership(*,source,revision_id,snapshot_id,page_id,
                                      viewport_id,physical_room_id,parent_ring,
                                      material_producer=None):
    # Confirm that the source snapshot really owns the requested parent.
    # A separately ingested semantic sheet may carry another snapshot even
    # when the PDF bytes and revision are identical.
    published=source.published_snapshot_for_revision(revision_id)
    if (published is None or published.snapshot.snapshot_id!=snapshot_id
            or page_id not in {str(p) for p in published.coverage.decoded_pages}):
        return {"physical_room_id":physical_room_id,"sections":()}
    shape=Polygon(parent_ring)
    if not shape.is_valid or shape.area<=0:
        return {"physical_room_id":physical_room_id,"sections":()}
    # A caller must not provide an arbitrary material result. Reuse is limited
    # to an actual producer belonging to this original source.
    if material_producer is None:
        material_producer=SourceMaterialSemanticProducer.from_source_visibility_producer(source)
        material_producer.publish(revision_id)
    elif (type(material_producer) is not SourceMaterialSemanticProducer
          or material_producer._source is not source):
        raise ValueError("original material producer required")
    else:
        material_producer.publish(revision_id)
    rows={}
    for scope in material_producer.published_occurrence_results():
        scoped=[o for o in scope.records
                if o.page_id==page_id and o.viewport_id==viewport_id]
        if scoped and (scope.status is not Status.CORROBORATED or not scope.scope_complete):
            return {"physical_room_id":physical_room_id,"sections":()}
        for occurrence in scoped:
            if occurrence.revision_id!=revision_id or occurrence.snapshot_id!=snapshot_id:
                return {"physical_room_id":physical_room_id,"sections":()}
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
