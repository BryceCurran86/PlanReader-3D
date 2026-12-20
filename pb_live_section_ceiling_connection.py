"""Independent RCP ceiling metric connection.

A canonical ceiling must own native geometry and an independently registered
metric receipt on the SAME reflected-ceiling viewport. A floor-to-ceiling
area copy, including one supported only by a cross-view material mark, is
not a ceiling section metric plane.
"""
from __future__ import annotations

import math
from dataclasses import replace
from types import MappingProxyType

from shapely.geometry import Polygon, box

from pb_section_material_session import resolve_section_rcp_viewport
from pb_cross_view_room_area_authority import get_authenticated_room_area_record
from pb_geometry_takeoff_model import AuthorityStatus, MeasurementAuthorityType
from pb_live_physical_net_wall_integration import LivePhysicalNetWallClaim
from pb_migration_contracts import EvidenceResolutionStatus as Status, stable_contract_id
from pb_quantity_takeoff_adapter import CommercialTakeoffSourceTrace
from pb_section_source_closed_export import seal_authenticated_section_finishes
from pb_source_closed_run_export import SourceClosedRunConflictError


def resolve_ceiling_metric_receipt(ceiling, room, quantity, runtime_results=()):
    """Only exact, registered same-plane figured rectangles qualify."""
    if (quantity.family != "room_area" or quantity.unit != "m2"
            or tuple(quantity.input_entity_ids) != (room.canonical_room_id,)
            or not room.geometry_complete
            or quantity.status != AuthorityStatus.FIRM.value
            or quantity.authority != MeasurementAuthorityType.DOCUMENTED_DIMENSION.value
            or quantity.abstained or quantity.blocking_reasons
            or quantity.quantity_id != ceiling.room_area_quantity_id
            or not ceiling.geometry_complete or not ceiling.metric_geometry_complete
            or not ceiling.metric_area_complete
            or ceiling.measurement_authority != quantity.authority
            or ceiling.coordinate_space != "source_page_points"
            or ceiling.room_entity_id != room.canonical_room_id
            or room.page_id != str(ceiling.source_page)
            or room.viewport_id != ceiling.viewport_id
            or room.snapshot_id != ceiling.snapshot_id
            or room.document_id != ceiling.document_id
            or room.revision_id != ceiling.revision_id
            or room.source_sha256 != ceiling.source_sha256
            or room.polygon_pdf_pts != ceiling.polygon_pdf_pts
            or getattr(room, "interior_hole_rings_pdf_pts", ())):
        return None
    shape = Polygon(ceiling.polygon_pdf_pts)
    if not shape.is_valid or shape.area <= 0:
        return None
    found = []
    for eid in quantity.evidence_ids:
        from pb_section_figured_metric_connection import _same_view_record
        record = get_authenticated_room_area_record(ceiling.snapshot_id,eid)
        same_view = _same_view_record(runtime_results, eid)
        if record is not None and same_view is not None:
            return None
        record = record if record is not None else same_view
        if record is None:
            continue
        atom = record.area_evidence
        meta = atom.metadata
        if (atom.status is not Status.CORROBORATED or atom.evidence_id != eid
                or eid not in ceiling.evidence_ids
                or atom.document_id != ceiling.document_id
                or atom.page_id != str(ceiling.source_page)
                or atom.viewport_id != ceiling.viewport_id
                or record.physical_room_id != room.physical_room_id
                or record.source_room_face_record_id != room.source_room_face_record_id
                or record.source_dimension_page_id != str(ceiling.source_page)
                or meta.get("source_dimension_snapshot_id") != ceiling.snapshot_id
                or meta.get("room_snapshot_id") != ceiling.snapshot_id
                or meta.get("room_revision_id") != ceiling.revision_id
                or meta.get("source_sha256") != ceiling.source_sha256):
            continue
        bounds=meta.get("source_dimension_box_pdf_pts")
        w,h=meta.get("horizontal_value_mm"),meta.get("vertical_value_mm")
        if (not isinstance(bounds,(list,tuple)) or len(bounds)!=4
                or any(type(v) not in (int,float) or not math.isfinite(v) for v in bounds)
                or any(type(v) not in (int,float) or not math.isfinite(v) or v<=0 for v in (w,h))):
            continue
        from pb_section_figured_metric_connection import _native_figured_polygon_metric
        from pb_authenticated_section_metric import published_metric_area_agrees
        area = _native_figured_polygon_metric(
            record, same_view, shape, bounds, w, h, str(ceiling.source_page))
        if area is None or not all(published_metric_area_agrees(area,v)
                   for v in (quantity.value,atom.normalized_value,ceiling.area_m2)):
            continue
        found.append(eid)
    return found[0] if len(found)==1 else None


def resolve_scaled_ceiling_metric_receipt(ceiling, room, quantity, *, source):
    """Re-prove an independently scaled RCP net parent, never a floor copy.

    The caller has already resolved the original reflected-ceiling viewport.
    The source-native scale producer must independently resolve that exact
    viewport, reproduce the canonical scale ID, and agree with the upstream
    net room area. Figured rectangles continue through the separate resolver.
    """
    from pb_authenticated_section_metric import validated_scaled_parent_polygon
    from pb_physical_scale_authority import PhysicalScaleProducer, PhysicalScaleSelector

    authority = MeasurementAuthorityType.PDF_SCALED.value
    if (quantity.family != "room_area" or quantity.unit != "m2"
            or quantity.status != AuthorityStatus.FIRM.value
            or quantity.authority != authority or quantity.abstained or quantity.blocking_reasons
            or quantity.quantity_id != ceiling.room_area_quantity_id
            or tuple(quantity.input_entity_ids) != (room.canonical_room_id,)
            or not ceiling.geometry_complete or not ceiling.metric_geometry_complete
            or not ceiling.metric_area_complete or not room.geometry_complete
            or ceiling.measurement_authority != authority
            or ceiling.coordinate_space != "source_page_points"
            or ceiling.room_entity_id != room.canonical_room_id
            or (room.document_id, room.revision_id, room.source_sha256,
                room.snapshot_id, room.page_id, room.viewport_id)
            != (ceiling.document_id, ceiling.revision_id, ceiling.source_sha256,
                ceiling.snapshot_id, str(ceiling.source_page), ceiling.viewport_id)
            or room.polygon_pdf_pts != ceiling.polygon_pdf_pts):
        return None
    meta = quantity.metadata
    if (meta.get("document_id", ceiling.document_id) != ceiling.document_id
            or meta.get("revision_id") != ceiling.revision_id
            or meta.get("source_sha256") != ceiling.source_sha256
            or meta.get("room_snapshot_id", ceiling.snapshot_id) != ceiling.snapshot_id
            or meta.get("source_room_face_record_id", room.source_room_face_record_id)
                != room.source_room_face_record_id
            or type(meta.get("page_no")) not in (int, str)
            or str(meta.get("page_no")) != str(ceiling.source_page)
            or meta.get("viewport_id") != ceiling.viewport_id
            or meta.get("commercial_projection_allowed") is False
            or meta.get("scale_conflicts")):
        return None
    scale_id = ceiling.physical_scale_record_id
    if (type(scale_id) is not str or not scale_id or scale_id.strip() != scale_id
            or scale_id not in quantity.evidence_ids or scale_id not in ceiling.evidence_ids
            or meta.get("resolved_scale_id", scale_id) != scale_id):
        return None
    selector = PhysicalScaleSelector(
        document_id=ceiling.document_id, revision_id=ceiling.revision_id,
        source_sha256=ceiling.source_sha256, snapshot_id=ceiling.snapshot_id,
        page_id=str(ceiling.source_page), viewport_id=ceiling.viewport_id)
    producer = PhysicalScaleProducer.from_source_visibility_producer(source)
    result = producer.publish_scope(selector)
    evidence = result.evidence
    if (result.status is not Status.CORROBORATED or evidence is None
            or evidence.selector != selector or evidence.record_id != scale_id
            or evidence.source_kind != "native_graphic_scale_bar"
            or not evidence.source_segment_observation_ids
            or not evidence.source_text_observation_ids):
        return None
    try:
        validated_scaled_parent_polygon(
            parent_ring=ceiling.polygon_pdf_pts,
            interior_holes=getattr(room, "interior_hole_rings_pdf_pts", ()),
            source_area_pts2=room.area_page_pts2,
            mm_per_point=evidence.mm_per_point, parent_area_m2=quantity.value)
        if (type(ceiling.area_m2) not in (int, float)
                or not math.isclose(ceiling.area_m2, quantity.value, rel_tol=1e-9, abs_tol=1e-9)):
            return None
    except (ValueError, TypeError, OverflowError):
        return None
    return scale_id


def seal_live_ceiling_sections(*,source,claim,ceiling_id,workspace_id,project_id,ownership=None,material_session=None,
                               feature_review_sink=None):
    """Produce separate section rows without altering existing whole ceilings."""
    if type(claim) is not LivePhysicalNetWallClaim:
        raise TypeError("live physical claim required")
    try:
        from pb_cursor_raster_source_recognition_runtime import (
            cursor_apply_authenticated_parent_bounding_walls_to_claim,
        )
        from pb_section_material_session import SectionMaterialSession
        if type(material_session) is SectionMaterialSession:
            claim = material_session.prepare_parent_walls(claim, cursor_apply_authenticated_parent_bounding_walls_to_claim)
        else:
            claim = cursor_apply_authenticated_parent_bounding_walls_to_claim(claim)
    except ImportError:
        pass
    ceilings=[c for c in claim.canonical_ceilings if c.canonical_ceiling_id==ceiling_id]
    if len(ceilings)!=1:
        raise SourceClosedRunConflictError("nonunique ceiling parent")
    ceiling=ceilings[0]
    rooms=[r for r in claim.canonical_rooms if r.canonical_room_id==ceiling.room_entity_id]
    quantities=[q for q in claim.room_area_quantity_evidence if q.quantity_id==ceiling.room_area_quantity_id]
    if len(rooms)!=1 or len(quantities)!=1 or (ownership is not None and ownership.get("physical_room_id")!=rooms[0].physical_room_id):
        raise SourceClosedRunConflictError("ceiling parent ownership unavailable")
    holes = getattr(rooms[0], "interior_hole_rings_pdf_pts", ())
    is_scaled = ceiling.measurement_authority == MeasurementAuthorityType.PDF_SCALED.value
    if holes and not is_scaled:
        raise SourceClosedRunConflictError("section parent exclusions require metric proof")
    shape = Polygon(ceiling.polygon_pdf_pts, holes=holes)
    if not shape.is_valid or shape.area <= 0:
        raise SourceClosedRunConflictError("section parent native ring invalid")
    native_rcp, connected_rcp = resolve_section_rcp_viewport(
        source, revision_id=ceiling.revision_id, page_id=str(ceiling.source_page),
        viewport_id=ceiling.viewport_id)
    if native_rcp is None or not box(*native_rcp).covers(shape):
        raise SourceClosedRunConflictError("independent RCP viewport unavailable")
    if is_scaled:
        metric = resolve_scaled_ceiling_metric_receipt(ceiling, rooms[0], quantities[0], source=source)
    else:
        metric=resolve_ceiling_metric_receipt(ceiling,rooms[0],quantities[0],
                                              runtime_results=claim.section_metric_runtime)
    if metric is None:
        raise SourceClosedRunConflictError("independent ceiling metric plane unavailable")
    upstream=quantities[0]
    if feature_review_sink is not None and is_scaled:
        # The feature review currently authenticates independent figured axes.
        # Do not infer feature depths or deduct holes from a scaled parent twice.
        feature_review_sink.append({"reason": "independent_figured_feature_metric_unavailable"})
    if feature_review_sink is not None and not is_scaled:
        from pb_live_ceiling_feature_source_review import review_original_rcp_features
        from pb_section_figured_metric_connection import _same_view_record
        record = get_authenticated_room_area_record(ceiling.snapshot_id,metric)
        if record is None:
            record = _same_view_record(claim.section_metric_runtime,metric)
        feature_review_sink.append(review_original_rcp_features(
            source=source, ceiling=ceiling, metric_record=record, metric_id=metric))
        from pb_dimension_corrected_ceiling_consumer import review_live_rcp_correction
        feature_review_sink.extend(review_live_rcp_correction(
            source=source, ceiling=ceiling, room=rooms[0], metric_record=record,
            metric_id=metric, corrections=getattr(claim,"dimension_corrected_geometry_receipts",())))

    parent=replace(upstream,quantity_id=stable_contract_id("section_ceiling_parent",{
        "ceiling":ceiling_id,"area":upstream.quantity_id,"metric":metric}),
        family="ceiling_area",semantic_key="ceiling_area:"+ceiling_id,
        unit="m2",input_entity_ids=(ceiling_id,),metadata=MappingProxyType({
            **upstream.metadata,"document_id":ceiling.document_id,
            "source_sha256":ceiling.source_sha256,"revision_id":ceiling.revision_id,
            "snapshot_id":ceiling.snapshot_id,"page_id":str(ceiling.source_page),
            "viewport_id":ceiling.viewport_id,
            **({"resolved_scale_id": metric, "scale_status": "resolved",
                "scale_conflicts": ()} if is_scaled else {})}))
    trace=CommercialTakeoffSourceTrace(
        workspace_id=workspace_id,project_id=project_id,document_id=ceiling.document_id,
        source_sha256=ceiling.source_sha256,source_page=str(ceiling.source_page),
        viewport_id=ceiling.viewport_id,revision_id=ceiling.revision_id,
        current_revision_id=ceiling.revision_id,evidence_ids=parent.evidence_ids,
        canonical_entity_ids=(ceiling_id,),source_bbox=tuple(Polygon(ceiling.polygon_pdf_pts).bounds),
        metadata={"snapshot_id":ceiling.snapshot_id,"family":"ceiling_area"})
    if any(ceiling_id in q.input_entity_ids or
           q.metadata.get("canonical_ceiling_id")==ceiling_id or
           q.metadata.get("parent_surface_id")==ceiling_id
           for q in claim.ceiling_lining_quantity_evidence):
        raise SourceClosedRunConflictError("existing canonical ceiling finish owner")
    from pb_section_material_session import SectionMaterialSession
    if material_session is None:
        material_session = SectionMaterialSession()
    if type(material_session) is not SectionMaterialSession:
        raise TypeError("original section material session required")
    producer = None
    if ownership is None or connected_rcp:
        producer = material_session.producer_for(
            source, ceiling.revision_id, ceiling.snapshot_id,
            **({"rcp_page_id": str(ceiling.source_page)} if connected_rcp else {}))
    if ownership is None:
        from pb_live_section_discovery import discover_native_section_ownership
        ownership=discover_native_section_ownership(
            source=source,revision_id=ceiling.revision_id,snapshot_id=ceiling.snapshot_id,
            page_id=str(ceiling.source_page),viewport_id=ceiling.viewport_id,
            physical_room_id=rooms[0].physical_room_id,parent_ring=ceiling.polygon_pdf_pts,
            material_producer=producer,family="ceiling",interior_holes=holes)
    return seal_authenticated_section_finishes(source=source,parent=parent,parent_trace=trace,
        parent_ring=ceiling.polygon_pdf_pts,ownership=ownership,
        parent_metric_receipt_id=metric,existing_finish_quantities=claim.ceiling_lining_quantity_evidence,
        interior_holes=holes, material_producer=producer)
