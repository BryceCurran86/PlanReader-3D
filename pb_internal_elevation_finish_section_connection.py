"""Registered original-elevation mixed wall finish review.

Conservative initial source route: a uniquely registered wall face, independently
scaled rectangular native gross outline, complete material occurrence scope and
explicit closed painted/outlined finish regions. No remainder is assigned by
guessing a material. The existing gross and net authorities own all openings.
Left/right registration is not assumed: a quantity is eligible for review only
when both possible horizontal orientations give the same per-region net area.
This route does not authorize charging or replace an existing whole-face row.
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import asdict

import fitz
from shapely import wkb
from shapely.affinity import affine_transform
from shapely.geometry import box, LineString

from pb_migration_contracts import EvidenceResolutionStatus as Status, stable_contract_id
from pb_wall_finish_section_allocation import WallFinishRegion, allocate_wall_finish_regions


def _blocked(reason):
    return {"status":"ABSTAINED","reason":reason,"sections":(),
            "measurement_authorized":False,"commercial_publishable":False}


def _native_shapes(page, viewport):
    from pb_section_source_authentication import _native_closed_polygon
    result=[]
    for index,row in enumerate(page.get_drawings()):
        shape=_native_closed_polygon(row)
        if shape is None or not viewport.covers(shape) or shape.interiors:
            continue
        kind=str(row.get("type",""))
        stroke=("s" in kind and row.get("color") is not None
                and float(row.get("stroke_opacity") or 0)==1
                and float(row.get("width") or 0)>0
                and "".join(str(row.get("dashes") or "").split()) in ("","[]0"))
        paint=("f" in kind and row.get("fill") is not None
               and float(row.get("fill_opacity") or 0)==1)
        if stroke or paint:
            result.append((index,shape,stroke,paint))
    return result


def _metric_regions(*, gross, net, host, source_regions, metres_per_point):
    """Map elevation-local source extents; never silently choose an orientation."""
    x0,y0,x1,y1=host.bounds
    gx0,gy0,gx1,gy1=gross.bounds
    if (not host.equals(box(*host.bounds)) or not gross.equals(box(*gross.bounds))
            or not math.isclose((x1-x0)*metres_per_point,gx1-gx0,rel_tol=0,abs_tol=1e-9)
            or not math.isclose((y1-y0)*metres_per_point,gy1-gy0,rel_tol=0,abs_tol=1e-9)):
        raise ValueError("independent elevation metric does not equal gross wall")
    s=metres_per_point
    frames=((s,0,0,-s,gx0-s*x0,gy1+s*y0),
            (-s,0,0,-s,gx1+s*x0,gy1+s*y0))
    rows=[]
    for frame in frames:
        regions=tuple(WallFinishRegion(r.region_id,r.finish_code,r.semantic_finish,
                                       affine_transform(r.geometry,frame)) for r in source_regions)
        rows.append(allocate_wall_finish_regions(gross=gross,net=net,regions=regions))
    if any(not math.isclose(a.net_area_m2,b.net_area_m2,rel_tol=0,abs_tol=1e-9)
           for a,b in zip(*rows)):
        raise ValueError("wall face horizontal orientation affects opening allocation")
    # No local WKB may imply an orientation we have not proved.
    return tuple({k:v for k,v in asdict(r).items() if k!="net_geometry_wkb_hex"} for r in rows[0])


def review_registered_wall_finish_sections(*, selector, source, wall_face_authority,
        material_authority, physical_wall_authority, gross_authority,
        net_authority, scale_authority, trade_scope_id):
    """Read original source regions for one registered face and reconcile net areas."""
    from pb_internal_elevation_wall_face_authority import (
        InternalElevationWallFaceAuthority, InternalElevationWallFaceSelector, _candidate_aliases)
    from pb_source_visibility_authority import SourceVisibilityProducer
    from pb_source_material_semantic_authority import (SourceMaterialSemanticAuthority,
        SourceMaterialOccurrenceSelector, SourceMaterialDefinitionSelector)
    from pb_physical_wall_candidate_authority import PhysicalWallCandidateAuthority
    from pb_gross_wall_geometry_authority import GrossWallGeometryAuthority, GrossWallGeometrySelector
    from pb_net_wall_boolean_union_authority import (NetWallBooleanUnionAuthority,
        NetWallBooleanUnionSelector, NET_WALL_BOOLEAN_UNION_RESOLVED)
    from pb_physical_scale_authority import PhysicalScaleAuthority, PhysicalScaleSelector
    types=((selector,InternalElevationWallFaceSelector),(source,SourceVisibilityProducer),
        (wall_face_authority,InternalElevationWallFaceAuthority),
        (material_authority,SourceMaterialSemanticAuthority),
        (physical_wall_authority,PhysicalWallCandidateAuthority),
        (gross_authority,GrossWallGeometryAuthority),(net_authority,NetWallBooleanUnionAuthority),
        (scale_authority,PhysicalScaleAuthority))
    if any(type(value) is not expected for value,expected in types):
        raise TypeError("producer-owned registered wall finish inputs required")
    mapped=wall_face_authority.resolve(selector)
    face=mapped.record
    if mapped.status is not Status.CORROBORATED or face is None:
        return _blocked("original_internal_elevation_face_unresolved")
    root=(selector.document_id,selector.revision_id,selector.source_sha256,selector.snapshot_id)
    if (face.document_id,face.revision_id,face.source_sha256,face.snapshot_id,
        face.source_page_id,face.target_page_id,face.physical_wall_id)!=selector.key:
        return _blocked("registered_face_lineage_conflict")
    common=dict(zip(("document_id","revision_id","source_sha256","snapshot_id"),root))
    physical=dict(**common,page_id=selector.source_page_id,
        decision_scope_id=face.physical_wall_decision_scope_id,
        physical_wall_id=selector.physical_wall_id)
    gr=gross_authority.resolve(GrossWallGeometrySelector(**physical))
    nr=net_authority.resolve(NetWallBooleanUnionSelector(**physical,trade_scope_id=trade_scope_id))
    g,n=gr.record,nr.record
    if (gr.status is not Status.CORROBORATED or nr.status is not Status.CORROBORATED
            or g is None or n is None or NET_WALL_BOOLEAN_UNION_RESOLVED not in nr.reason_codes
            or n.gross_geometry_record_id!=g.record_id):
        return _blocked("original_gross_net_wall_unresolved")
    for record in (g,n):
        if tuple(getattr(record,k) for k in physical)!=tuple(physical.values()):
            return _blocked("gross_net_wall_lineage_conflict")
    if n.trade_scope_id!=trade_scope_id:
        return _blocked("net_wall_trade_scope_conflict")
    try:
        gross=wkb.loads(g.polygon_wkb_hex,hex=True)
        net=wkb.loads(n.net_geometry_wkb_hex,hex=True)
        if (not math.isclose(gross.area,g.gross_area_m2,rel_tol=0,abs_tol=1e-9)
                or not math.isclose(net.area,n.net_area_m2,rel_tol=0,abs_tol=1e-9)
                or not math.isclose(gross.area-net.area,n.void_union_area_m2,rel_tol=0,abs_tol=1e-9)):
            return _blocked("gross_net_wall_geometry_parity_conflict")
    except (TypeError,ValueError):
        return _blocked("gross_net_wall_geometry_invalid")
    target=dict(**common,page_id=selector.target_page_id,viewport_id=face.target_viewport_id)
    wall_selector=physical_wall_authority.selector_for_viewport(**target)
    if wall_selector is None:
        return _blocked("elevation_viewport_wall_scope_unavailable")
    wall_scope=physical_wall_authority.resolve_scope(wall_selector)
    if (wall_scope.status is not Status.CORROBORATED or not wall_scope.scope_complete
            or len(wall_scope.records)!=1 or not wall_scope.viewport_bbox
            or face.target_physical_wall_id not in _candidate_aliases(wall_scope.records[0])):
        return _blocked("elevation_viewport_wall_scope_unresolved")
    scale_result=scale_authority.resolve(PhysicalScaleSelector(**target))
    scale=scale_result.evidence
    if (scale_result.status is not Status.CORROBORATED or scale is None
            or scale.selector!=PhysicalScaleSelector(**target)
            or not scale.source_segment_observation_ids or not scale.source_text_observation_ids
            or not math.isfinite(scale.mm_per_point) or scale.mm_per_point<=0):
        return _blocked("independent_elevation_scale_unresolved")
    scope=material_authority.resolve_occurrences(SourceMaterialOccurrenceSelector(**target))
    if scope.status is not Status.CORROBORATED or not scope.scope_complete:
        return _blocked("original_elevation_material_scope_unresolved")
    published=source.published_snapshot_for_revision(selector.revision_id)
    if (published is None or (published.revision.document_id,published.revision.revision_id,
            published.revision.source_sha256,published.snapshot.snapshot_id)!=root
            or selector.target_page_id not in {str(p) for p in published.coverage.decoded_pages}
            or selector.target_page_id in {str(p) for p in published.coverage.failed_pages}
            or source._producer.current_revision_id(selector.document_id)!=selector.revision_id):
        return _blocked("original_elevation_snapshot_unavailable")
    payload=source._producer._store.source_bytes_by_revision.get(selector.revision_id)
    if payload is None or hashlib.sha256(payload).hexdigest()!=selector.source_sha256:
        return _blocked("original_elevation_source_digest_conflict")
    # This initial route uses the producer's native unrotated metric frame.
    # A rotated view must supply a separately authenticated frame transform.
    with fitz.open(stream=payload,filetype="pdf") as doc:
        page=doc[int(selector.target_page_id)-1]
        if page.rotation:
            return _blocked("registered_elevation_rotation_unresolved")
        shapes=_native_shapes(page,box(*wall_scope.viewport_bbox))
    metre=scale.mm_per_point/1000
    centreline=LineString(wall_scope.records[0].wall_candidate.centerline_pts)
    hosts=[(i,p) for i,p,stroke,_ in shapes if stroke and p.covers(centreline)
           and p.equals(box(*p.bounds))
           and math.isclose((p.bounds[2]-p.bounds[0])*metre,g.length_m,rel_tol=0,abs_tol=1e-9)
           and math.isclose((p.bounds[3]-p.bounds[1])*metre,g.height_m,rel_tol=0,abs_tol=1e-9)]
    if len(hosts)!=1:
        return _blocked("unique_original_gross_elevation_outline_unresolved")
    host_index,host=hosts[0]
    marks=[]
    for occurrence in scope.records:
        if tuple(getattr(occurrence,k) for k in target)!=tuple(target.values()):
            return _blocked("original_elevation_finish_occurrence_lineage_conflict")
        glyph=box(*occurrence.bbox_pdf_pts)
        if not host.intersects(glyph):
            continue
        result=material_authority.resolve_definition(SourceMaterialDefinitionSelector(**common,code=occurrence.code))
        definition=result.record
        if (result.status is not Status.CORROBORATED or definition is None
                or definition.record_id!=occurrence.definition_record_id
                or definition.semantic_finish!=occurrence.semantic_finish):
            return _blocked("original_finish_definition_unresolved")
        # Explicit wall scope required; an isolated floor/ceiling/fixture code
        # must not become a wall material because it appears in an elevation.
        if not re.search(r"\bwalls?\b"," ".join((definition.description,definition.substrate,
                definition.finish,definition.semantic_finish)),re.I):
            continue
        if not host.contains(glyph):
            return _blocked("finish_mark_crosses_original_wall_boundary")
        marks.append((occurrence,glyph))
    regions=[];proofs={};used=set()
    for index,shape,stroke,_ in shapes:
        if not stroke or not host.covers(shape) or shape.equals(host):
            continue
        matching=[o for o,glyph in marks if shape.intersects(glyph)]
        if not matching or any(not shape.contains(glyph) for o,glyph in marks if o in matching):
            continue
        if len({(o.code,o.semantic_finish,o.definition_record_id) for o in matching})!=1:
            continue
        paint=[i for i,p,_,filled in shapes if filled and p.equals(shape)]
        outlines=[i for i,p,stroked,_ in shapes if stroked and p.equals(shape)]
        if len(paint)!=1 or len(outlines)!=1:
            continue
        ids=tuple(sorted(o.record_id for o in matching))
        if len(set(ids))!=len(ids) or used.intersection(ids):
            return _blocked("competing_original_wall_finish_region")
        o=matching[0]
        proof={"face_id":face.physical_face_id,"source_sha256":selector.source_sha256,
               "target_page":selector.target_page_id,"viewport":face.target_viewport_id,
               "original_outline_path":index,"original_paint_path":paint[0],
               "original_region_wkb_hex":shape.wkb_hex,"occurrence_ids":ids,
               "definition_id":o.definition_record_id}
        rid=stable_contract_id("original_wall_finish_region",proof,digest_chars=32)
        regions.append(WallFinishRegion(rid,o.code,o.semantic_finish,shape))
        proofs[rid]=proof;used.update(ids)
    if len({r.finish_code for r in regions})<2 or used!={o.record_id for o,_ in marks}:
        return _blocked("complete_mixed_wall_finish_partition_unresolved")
    try:
        rows=_metric_regions(gross=gross,net=net,host=host,source_regions=regions,metres_per_point=metre)
    except ValueError as exc:
        return _blocked(str(exc))
    return {"status":"CANDIDATE","reason":"registered_wall_finish_sections_net_reconciled",
            "measurement_authorized":False,"commercial_publishable":False,
            "physical_face_id":face.physical_face_id,"physical_wall_id":face.physical_wall_id,
            "wall_face_mapping_record_id":face.record_id,"gross_record_id":g.record_id,
            "net_record_id":n.record_id,"scale_record_id":scale.record_id,
            "original_host_outline_path":host_index,
            "sections":tuple({**row,"source_region":proofs[row["region_id"]]} for row in rows)}
