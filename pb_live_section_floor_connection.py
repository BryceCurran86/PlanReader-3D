"""Bounded live floor-section connection using existing canonical scale authority.

Native graphic scale and registered same-page figured rectangles are enabled.
Independent ceiling metric planes require their own producer proof. This function does not
mutate the live claim or replace an already-issued full-parent finish.
"""
from __future__ import annotations

from dataclasses import replace
import math
from types import MappingProxyType

from shapely.geometry import Polygon

from pb_geometry_takeoff_model import MeasurementAuthorityType
from pb_live_floor_area_quantity_publication import publish_live_floor_area_quantities
from pb_live_floor_area_scale_provenance import validated_floor_scale_metadata
from pb_live_floor_area_source_closed_export import build_live_floor_area_source_traces
from pb_live_physical_net_wall_integration import LivePhysicalNetWallClaim
from pb_section_source_closed_export import seal_authenticated_section_finishes
from pb_section_figured_metric_connection import resolve_figured_section_metric_receipt
from pb_source_closed_run_export import SourceClosedRunConflictError


def _require_section_trace_scope(trace, floor, metric_viewport):
    """Final trace must match the independently resolved metric owner."""
    if (type(metric_viewport) is not str or not metric_viewport
            or metric_viewport.strip() != metric_viewport
            or (floor.viewport_id is not None and floor.viewport_id != metric_viewport)
            or (trace.document_id, trace.source_sha256, trace.revision_id,
                trace.current_revision_id, trace.source_page, trace.viewport_id)
            != (floor.document_id, floor.source_sha256, floor.revision_id,
                floor.revision_id, floor.page_id, metric_viewport)):
        raise SourceClosedRunConflictError("section parent trace metric scope mismatch")


def _discover_floor_sections(*, source, floor, room, trace, shape, material_session):
    """Resolve the source plane before extracting its material inventory.

    Ordinary view authority wins; an exact connected floor viewport chooses
    its own scoped producer directly. Never try a second producer because
    the chosen source's material scope was empty, incomplete or disputed.
    """
    from shapely.geometry import box
    from pb_section_material_session import resolve_section_floor_viewport
    from pb_live_section_discovery import discover_native_section_ownership

    bounds, connected = resolve_section_floor_viewport(
        source, revision_id=floor.revision_id, page_id=floor.page_id,
        viewport_id=trace.viewport_id)
    if bounds is None or not box(*bounds).covers(shape):
        raise SourceClosedRunConflictError("independent floor finish viewport unavailable")
    producer = material_session.producer_for(
        source, floor.revision_id, floor.snapshot_id,
        **({"floor_page_id": floor.page_id} if connected else {}))
    ownership = discover_native_section_ownership(
        source=source, revision_id=floor.revision_id, snapshot_id=floor.snapshot_id,
        page_id=floor.page_id, viewport_id=trace.viewport_id,
        physical_room_id=room.physical_room_id, parent_ring=floor.polygon_pdf_pts,
        material_producer=producer, family="floor",
        interior_holes=getattr(room, "interior_hole_rings_pdf_pts", ()))
    return ownership, producer


def seal_live_floor_sections(*, source, claim, floor_id, workspace_id,
                             project_id, ownership=None, material_session=None,
                             allowance_review_sink=None):
    """Connect one exact canonical floor to independently bounded finishes.

    Reject source conflicts rather than accept a caller-supplied metric area,
    ring or scale. Existing full-room finish rows remain untouched.
    """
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
    if getattr(claim, "floor_finish_scope_recoveries", ()):
        from pb_registered_floor_finish_scope import plain_floor_recovery_scope_view
        claim = plain_floor_recovery_scope_view(claim)
    floors = [f for f in claim.canonical_floors if f.canonical_floor_id == floor_id]
    if len(floors) != 1:
        raise SourceClosedRunConflictError("nonunique canonical section parent")
    floor = floors[0]
    rooms = [r for r in claim.canonical_rooms if r.canonical_room_id == floor.room_entity_id]
    if (len(rooms) != 1 or not floor.geometry_complete
            or not floor.physical_floor_surface_identity_resolved
            or rooms[0].polygon_pdf_pts != floor.polygon_pdf_pts
            or rooms[0].wall_relationships_complete is not True
            or rooms[0].source_room_face_record_id != floor.source_room_face_record_id
            or (ownership is not None and ownership.get("physical_room_id") != rooms[0].physical_room_id)):
        raise SourceClosedRunConflictError("section parent physical room not proven")
    from pb_live_canonical_floor_surface import floor_finish_boundary_wall_failure
    walls = {w.canonical_wall_id:w for w in claim.canonical_walls}
    if (len(walls)!=len(claim.canonical_walls)
            or set(floor.canonical_bounding_wall_ids) & set(claim.floor_finish_boundary_owner_conflicts)
            or floor_finish_boundary_wall_failure(rooms[0], walls, quantity_id=floor_id)):
        raise SourceClosedRunConflictError("section parent finished faces not proven")
    upstream = [q for q in claim.room_area_quantity_evidence
                if q.quantity_id == floor.metric_area_quantity_id]
    if len(upstream)!=1:
        raise SourceClosedRunConflictError("section parent metric quantity unavailable")
    # Preserve original interior exclusions. Only a separately authenticated
    # net metric can allocate sections around them; rectangular figured area
    # remains insufficient and is rejected below.
    room = rooms[0]
    holes = getattr(room, "interior_hole_rings_pdf_pts", ())
    if holes and (
            floor.metric_area_authority != MeasurementAuthorityType.PDF_SCALED.value
            or room.geometry_complete is not True
            or (room.document_id, room.source_sha256, room.revision_id,
                room.snapshot_id, room.page_id, room.viewport_id)
            != (floor.document_id, floor.source_sha256, floor.revision_id,
                floor.snapshot_id, floor.page_id, floor.viewport_id)):
        raise SourceClosedRunConflictError("section parent exclusions require metric proof")
    shape = Polygon(floor.polygon_pdf_pts, holes=holes)
    if not shape.is_valid or shape.area <= 0:
        raise SourceClosedRunConflictError("section parent native ring invalid")
    parents = [q for q in publish_live_floor_area_quantities(claim)
               if q.input_entity_ids == (floor.physical_floor_surface_id,)]
    if len(parents)!=1:
        raise SourceClosedRunConflictError("section parent published area unavailable")
    allowance_mm_per_pt = None
    if floor.metric_area_authority == MeasurementAuthorityType.PDF_SCALED.value:
        receipts = [r for r in claim.source_owned_floor_scale_receipts
                    if r.canonical_floor_id == floor_id]
        if len(receipts)!=1:
            raise SourceClosedRunConflictError("section parent native scale receipt unavailable")
        receipt = receipts[0]
        scale_meta = validated_floor_scale_metadata(receipt, floor=floor, source=upstream[0])
        if scale_meta is None:
            raise SourceClosedRunConflictError("section parent native scale receipt rejected")
        allowance_mm_per_pt = receipt.physical_scale_evidence.mm_per_point
        if holes:
            from pb_authenticated_section_metric import validated_scaled_parent_polygon
            if not math.isclose(room.area_page_pts2, floor.area_page_pts2,
                                rel_tol=1e-9, abs_tol=1e-9):
                raise SourceClosedRunConflictError("section parent net source geometry disagrees")
            shape = validated_scaled_parent_polygon(
                parent_ring=floor.polygon_pdf_pts, interior_holes=holes,
                source_area_pts2=room.area_page_pts2, mm_per_point=allowance_mm_per_pt,
                parent_area_m2=parents[0].value)
        else:
            measured = shape.area * allowance_mm_per_pt ** 2 / 1e6
            from pb_authenticated_section_metric import published_metric_area_agrees
            if not published_metric_area_agrees(measured, parents[0].value):
                raise SourceClosedRunConflictError("section parent metric plane disagrees with published area")
        evidence = receipt.physical_scale_evidence.record_id
        metric_viewport = receipt.viewport_id
    elif floor.metric_area_authority == MeasurementAuthorityType.DOCUMENTED_DIMENSION.value:
        metric_viewport = (
            floor.viewport_id
            if floor.viewport_id is not None
            else getattr(floor, "metric_viewport_id", None)
        )
        evidence = resolve_figured_section_metric_receipt(
            floor=floor, room=rooms[0], quantity=upstream[0],
            runtime_results=claim.section_metric_runtime)
        if evidence is None:
            raise SourceClosedRunConflictError("section parent figured metric plane unavailable")
        if not math.isclose(upstream[0].value, parents[0].value, rel_tol=1e-9, abs_tol=1e-9):
            raise SourceClosedRunConflictError("section parent figured area disagrees with published area")
    else:
        raise SourceClosedRunConflictError("unsupported section parent metric authority")
    # Existing whole-parent finishes use canonical floor IDs, while floor
    # area quantities use physical surface IDs. Check both identities.
    owner_ids={floor_id,floor.physical_floor_surface_id}
    if any(owner_ids.intersection(q.input_entity_ids) or
           any(q.metadata.get(k) in owner_ids for k in
               ("canonical_floor_id","physical_floor_surface_id","parent_surface_id"))
           for q in claim.floor_finish_quantity_evidence):
        raise SourceClosedRunConflictError("existing canonical floor finish owner")
    original = parents[0]
    traces = build_live_floor_area_source_traces(
        claim, workspace_id=workspace_id, project_id=project_id)
    trace = traces.get(original.quantity_id)
    if trace is None:
        raise SourceClosedRunConflictError("section parent trace unavailable")
    _require_section_trace_scope(trace, floor, metric_viewport)
    # The independently resolved metric receipt must already be retained
    # in the parent evidence inventory.
    if evidence not in original.evidence_ids:
        raise SourceClosedRunConflictError("section metric evidence not retained on parent")
    parent = replace(original, metadata=MappingProxyType({
        **original.metadata, "document_id":floor.document_id,
        "source_sha256":floor.source_sha256,"revision_id":floor.revision_id,
        "snapshot_id":floor.snapshot_id,"page_id":floor.page_id,
        "viewport_id":trace.viewport_id,
    }))
    # Only attempt material discovery after the exact physical, metric and
    # existing-owner gates. This avoids full PDF material extraction for every
    # ineligible room and uses the authenticated trace viewport, not an alias.
    from pb_section_material_session import SectionMaterialSession
    if material_session is None:
        material_session = SectionMaterialSession()
    if type(material_session) is not SectionMaterialSession:
        raise TypeError("original section material session required")
    producer = None
    if ownership is None:
        ownership, producer = _discover_floor_sections(
            source=source, floor=floor, room=rooms[0], trace=trace,
            shape=shape, material_session=material_session)
    result = seal_authenticated_section_finishes(
        source=source,parent=parent,parent_trace=trace,
        parent_ring=floor.polygon_pdf_pts,ownership=ownership,
        parent_metric_receipt_id=evidence,
        existing_finish_quantities=claim.floor_finish_quantity_evidence,
        interior_holes=holes, material_producer=producer)
    if allowance_review_sink is not None:
        allowance_review_sink.append(review_sealed_floor_allowance(
            floor=floor, metric_id=evidence, mm_per_pt=allowance_mm_per_pt,
            quantities=result[0], interior_holes=holes))
    return result


def review_sealed_floor_allowance(*, floor, metric_id, mm_per_pt, quantities, interior_holes=()):
    """Audit actual measured coverage against the independent finished face.

    Section polygons represent measured coverage, not proof of additional
    installation below walls or a closed-door dividing line. Never expand a
    sealed quantity, assume a material across sections, or certify unmeasured
    allowance. A figured-only metric needs independent point scale as well.
    """
    from pb_cursor_flooring_allowance_boundary_shadow import verify_flooring_allowance_boundaries
    from shapely.ops import unary_union
    rings = ()
    # The current installation coverage verifier accepts only simple rings.
    # Do not claim the 11 mm installation allowance around excluded islands.
    if quantities and not interior_holes:
        try:
            parts = [Polygon(q.metadata["section_polygon_pdf_pts"]) for q in quantities
                     if q.family == "floor_finish_area"]
            if len(parts) == len(quantities) and all(p.is_valid and p.area>0 for p in parts):
                coverage = unary_union(parts)
                if coverage.geom_type == "Polygon" and not coverage.interiors:
                    rings = (tuple(coverage.exterior.coords),)
        except (KeyError,TypeError,ValueError):
            pass
    result = verify_flooring_allowance_boundaries(
        finished_face_rings_pdf_pts=(floor.polygon_pdf_pts,),
        flooring_rings_pdf_pts=rings,
        mm_per_pt=mm_per_pt,
        finish_ids=(floor.canonical_floor_id,))
    return {**result,"source_sha256":floor.source_sha256,
            "source_page":floor.page_id,"metric_receipt_id":metric_id,
            "closed_door_finish_meetings_authenticated":False,
            "coverage_basis":"sealed_source_section_measurements_only"}


def corroborate_cursor_section_issuance(quantities, sections):
    """Compare candidates with already source-sealed section evidence.

    A section needs an explicit independently authenticated label, not merely
    a matching area or a repeated finish code. No new quantity is minted here.
    """
    def identity(label):
        return tuple(label.upper().split()) if isinstance(label, str) else ()
    diagnostics = []
    for label, area in sections:
        matches = [q for q in quantities if q.family == "floor_finish_area"
                   and not q.abstained and not q.blocking_reasons
                   and q.status == "firm" and q.unit == "m2" and identity(label)
                   and identity(q.metadata.get("authenticated_section_label")) == identity(label)]
        if len(matches) != 1:
            diagnostics.append("cursor_section_issuance_identity_unproven")
        elif not math.isclose(matches[0].value, area, rel_tol=1e-9, abs_tol=1e-9):
            diagnostics.append("cursor_section_issuance_metric_conflict")
        else:
            diagnostics.append("cursor_section_issuance_corroborated")
    return tuple(diagnostics)
