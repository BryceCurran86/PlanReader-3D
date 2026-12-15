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
    if previous.status is not Status.CANDIDATE:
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
    if result.status is not Status.CANDIDATE:
        return None
    return result

    
def review_live_rcp_correction(*, source, ceiling, room, metric_record, metric_id, corrections):
    """Live RCP review adapter, called after native viewport and metric gates.

    Require explicit native ceiling profile and an independent chain-bounded
    ceiling rectangle. Do not infer a flat profile from room area.
    """
    import hashlib
    import math
    import fitz
    from shapely.geometry import box
    from pb_cross_view_ceiling_finish_authority import _source_bytes
    from pb_source_chain_bounded_room_shadow import room_tags
    from pb_live_ceiling_feature_source_review import discover_native_ceiling_features
    from pb_source_feature_raked_ceiling_authority_shadow import (
        CeilingProfileKind, CeilingAccessHatchSpec, CofferRecessSpec, DocumentedCeilingPitchSpec,
    )
    matching=[c for c in corrections if c.scope[:5]==(
        ceiling.document_id,ceiling.revision_id,ceiling.source_sha256,
        ceiling.snapshot_id,str(ceiling.source_page))]
    if not matching:
        return ()
    def blocked(reason):
        return ({"status":"ABSTAINED","reason":reason,
                 "commercial_publishable":False,"ceiling_id":ceiling.canonical_ceiling_id},)
    if len(matching)!=1 or metric_record is None:
        return blocked("corrected_ceiling_scope_or_metric_unresolved")
    correction=matching[0]
    payload=_source_bytes(source,ceiling.revision_id)
    if type(payload) is not bytes or hashlib.sha256(payload).hexdigest()!=ceiling.source_sha256:
        return blocked("corrected_ceiling_source_lineage_mismatch")
    host=Polygon(ceiling.polygon_pdf_pts)
    x0,y0,x1,y1=host.bounds
    if not host.equals(box(*host.bounds)) or x1<=x0 or y1<=y0:
        return blocked("corrected_ceiling_independent_rectangle_unavailable")
    meta=metric_record.area_evidence.metadata
    sx=meta["horizontal_value_mm"]/(x1-x0)
    sy=meta["vertical_value_mm"]/(y1-y0)
    if not all(math.isclose(v,correction.mm_per_pt,rel_tol=1e-6,abs_tol=1e-6) for v in (sx,sy)):
        return blocked("corrected_ceiling_metric_scale_conflict")
    with fitz.open(stream=payload,filetype="pdf") as doc:
        page=doc[int(ceiling.source_page)-1]
        words=page.get_text("words")
        tags=[(tag,bounds) for tag,bounds in room_tags(words) if host.intersects(box(*bounds))]
        if len(tags)!=1 or tags[0][0] not in ("[FLAT CEILING]","[RAKED CEILING]") or not host.contains(box(*tags[0][1])):
            return blocked("corrected_ceiling_explicit_profile_unavailable")
        raked=tags[0][0]=="[RAKED CEILING]"
        pitch=None
        if raked:
            # Same-page, host-local witnesses only. A cross-sheet angle needs
            # its own registered ceiling-to-section correspondence.
            from pb_source_chain_bounded_room_shadow import raked_pitch_witnesses
            from pb_migration_contracts import stable_contract_id
            local=[w for w in words if host.covers(box(*w[:4]))]
            witnesses=raked_pitch_witnesses(((int(ceiling.source_page)-1,local),))
            if not witnesses:
                return blocked("corrected_ceiling_documented_pitch_unavailable")
            ids=tuple(stable_contract_id("corrected_ceiling_native_pitch",{
                "sha":ceiling.source_sha256,"page":str(ceiling.source_page),
                "note":w.note_words,"angle":w.pitch_word},digest_chars=32) for w in witnesses)
            pitch=DocumentedCeilingPitchSpec(
                ceiling.canonical_ceiling_id,ceiling.document_id,ceiling.revision_id,
                ceiling.source_sha256,str(ceiling.source_page),ids,
                slope_degrees=witnesses[0].degrees)
        specs,reason=discover_native_ceiling_features(page.get_drawings(),words,
            host=host,sx=sx,sy=sy,source_sha256=ceiling.source_sha256,
            page_id=str(ceiling.source_page),metric_id=metric_id)
    if not specs and reason!="no_explicit_native_feature":
        return blocked(reason)
    hatches=[];coffers=[]
    if raked and specs:
        return blocked("corrected_raked_features_require_independent_plane_replay")
    for spec in specs:
        points=tuple((x*sx,y*sy) for x,y in spec["original_feature_proof"]["polygon_pdf_pts"][:-1])
        if spec["kind"]=="ACCESS_HATCH" and spec["ceiling_opening_explicit"]:
            hatches.append(CeilingAccessHatchSpec(spec["feature_id"],points,tuple(spec["evidence_ids"])))
        elif spec["kind"]=="COFFER":
            coffers.append(CofferRecessSpec(spec["feature_id"],points,
                spec["vertical_drop_or_depth_m"]*1000,tuple(spec["evidence_ids"])))
        else:
            return blocked("corrected_ceiling_feature_profile_requires_independent_replay")
    footprint=CorroboratedCeilingFootprint(
        ceiling.canonical_ceiling_id,ceiling.document_id,ceiling.revision_id,
        ceiling.source_sha256,str(ceiling.source_page),ceiling.viewport_id,
        tuple((x*sx,y*sy) for x,y in host.exterior.coords[:-1]),
        (metric_id,))
    result=review_corrected_ceiling(correction=correction,
        room_face_record_id=room.source_room_face_record_id,footprint=footprint,
        profile_kind=CeilingProfileKind.RAKED if raked else (CeilingProfileKind.COFFERED if coffers else CeilingProfileKind.FLAT),
        pitch=pitch,
        coffers=tuple(coffers),access_hatches=tuple(hatches))
    if result is None:
        return blocked("corrected_ceiling_boundary_or_feature_conflict")
    return ({**result.to_dict(),"corrected_geometry_receipt_id":correction.record_id,
             "commercial_publishable":False},)
