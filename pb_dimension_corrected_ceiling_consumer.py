"""Corrected ceiling review using the historical independent profile engine.

No floor quantity is promoted to ceiling authority. Only an independently
measured original ceiling footprint with exact boundary correspondence is
eligible. Original profile and feature evidence is replayed before adoption.
"""
from dataclasses import replace
from shapely.geometry import Polygon
from pb_dimension_corrected_geometry_authority import CorrectedGeometryReceipt
from pb_source_feature_raked_ceiling_authority_shadow import (
    CorroboratedCeilingFootprint, measure_source_ceiling_shadow,
)
from pb_migration_contracts import EvidenceResolutionStatus as Status


def review_corrected_ceiling(*, correction, room_face_record_id, footprint,
                             profile_kind, pitch=None, bulkheads=(), coffers=(),
                             access_hatches=()):
    """Return a new review receipt or None; never mutate signed quantities.

    Caller must supply the independently source-resolved ceiling inputs, not
    a footprint synthesized from the corrected floor or a finish-only tag.
    Features touching moving boundaries require separate endpoint replay.
    """
    if type(correction) is not CorrectedGeometryReceipt or type(footprint) is not CorroboratedCeilingFootprint:
        return None
    if (footprint.document_id, footprint.revision_id, footprint.source_sha256,
            str(footprint.page_id)) != (*correction.scope[:3], correction.scope[4]):
        return None
    old=dict(correction.original_room_polygons_mm).get(room_face_record_id)
    new={rid:(shell,holes) for rid,shell,holes in correction.room_polygons_mm}.get(room_face_record_id)
    if old is None or new is None or new[1]:
        return None
    original=Polygon(footprint.metric_vertices_mm)
    if not original.is_valid or not original.equals(Polygon(old)):
        return None
    inputs=dict(profile_kind=profile_kind,pitch=pitch,bulkheads=bulkheads,
                coffers=coffers,access_hatches=access_hatches)
    previous=measure_source_ceiling_shadow(footprint=footprint,**inputs)
    if previous.status is not Status.CORROBORATED:
        return None
    corrected=Polygon(new[0])
    if not corrected.is_valid or corrected.area<=0:
        return None
    # Interior independently located features retain their dimensions. A
    # feature meeting either boundary may have changed exposed fascia or trim.
    features=[b.soffit_vertices_mm for b in bulkheads]+[c.recess_vertices_mm for c in coffers]+[h.opening_vertices_mm for h in access_hatches]
    for vertices in features:
        p=Polygon(vertices)
        if not p.is_valid or not original.contains(p) or not corrected.contains(p):
            return None
        if original.boundary.intersects(p) or corrected.boundary.intersects(p):
            return None
    updated=replace(footprint,metric_vertices_mm=tuple(new[0]),
                    footprint_evidence_ids=tuple(dict.fromkeys(
                        (*footprint.footprint_evidence_ids,correction.record_id))))
    result=measure_source_ceiling_shadow(footprint=updated,**inputs)
    if result.status is not Status.CORROBORATED:
        return None
    return result
