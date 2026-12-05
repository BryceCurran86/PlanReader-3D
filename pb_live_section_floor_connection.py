"""Bounded live floor-section connection using existing canonical scale authority.

Only the native graphic scale route is enabled. Figured-area and independent
ceiling metric planes require their own producer proof. This function does not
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
from pb_source_closed_run_export import SourceClosedRunConflictError


def seal_live_floor_sections(*, source, claim, floor_id, ownership,
                             workspace_id, project_id):
    """Connect one exact canonical floor to independently bounded finishes.

    Reject source conflicts rather than accept a caller-supplied metric area,
    ring or scale. Existing full-room finish rows remain untouched.
    """
    if type(claim) is not LivePhysicalNetWallClaim:
        raise TypeError("live physical claim required")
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
            or ownership.get("physical_room_id") != rooms[0].physical_room_id):
        raise SourceClosedRunConflictError("section parent physical room not proven")
    from pb_live_canonical_floor_surface import floor_finish_boundary_wall_failure
    walls = {w.canonical_wall_id:w for w in claim.canonical_walls}
    if (len(walls)!=len(claim.canonical_walls)
            or set(floor.canonical_bounding_wall_ids) & claim.floor_finish_boundary_owner_conflicts
            or floor_finish_boundary_wall_failure(rooms[0], walls, quantity_id=floor_id)):
        raise SourceClosedRunConflictError("section parent finished faces not proven")
    upstream = [q for q in claim.room_area_quantity_evidence
                if q.quantity_id == floor.metric_area_quantity_id]
    receipts = [r for r in claim.source_owned_floor_scale_receipts
                if r.canonical_floor_id == floor_id]
    if (len(upstream)!=1 or len(receipts)!=1
            or floor.metric_area_authority != MeasurementAuthorityType.PDF_SCALED.value):
        raise SourceClosedRunConflictError("section parent native scale receipt unavailable")
    receipt = receipts[0]
    scale_meta = validated_floor_scale_metadata(receipt, floor=floor, source=upstream[0])
    if scale_meta is None:
        raise SourceClosedRunConflictError("section parent native scale receipt rejected")
    # No hole-blind allocation: reject unsupported parent interior exclusions.
    holes = getattr(rooms[0], "interior_hole_rings_pdf_pts", ())
    if holes:
        raise SourceClosedRunConflictError("section parent exclusions require metric proof")
    shape = Polygon(floor.polygon_pdf_pts)
    if not shape.is_valid or shape.area <= 0:
        raise SourceClosedRunConflictError("section parent native ring invalid")
    measured = shape.area * receipt.physical_scale_evidence.mm_per_point ** 2 / 1e6
    parents = [q for q in publish_live_floor_area_quantities(claim)
               if q.input_entity_ids == (floor.physical_floor_surface_id,)]
    if len(parents)!=1 or not math.isclose(measured, parents[0].value, rel_tol=1e-9, abs_tol=1e-9):
        raise SourceClosedRunConflictError("section parent metric plane disagrees with published area")
    original = parents[0]
    traces = build_live_floor_area_source_traces(
        claim, workspace_id=workspace_id, project_id=project_id)
    trace = traces.get(original.quantity_id)
    if trace is None:
        raise SourceClosedRunConflictError("section parent trace unavailable")
    evidence = receipt.physical_scale_evidence.record_id
    # The independently resolved scale must be retained in the parent
    # evidence inventory, not appended to manufacture a source receipt.
    if evidence not in original.evidence_ids:
        raise SourceClosedRunConflictError("section scale evidence not retained on parent")
    parent = replace(original, metadata=MappingProxyType({
        **original.metadata, "document_id":floor.document_id,
        "source_sha256":floor.source_sha256,"revision_id":floor.revision_id,
        "snapshot_id":floor.snapshot_id,"page_id":floor.page_id,
        "viewport_id":trace.viewport_id,
    }))
    return seal_authenticated_section_finishes(
        source=source,parent=parent,parent_trace=trace,
        parent_ring=floor.polygon_pdf_pts,ownership=ownership,
        parent_metric_receipt_id=evidence,
        existing_finish_quantities=claim.floor_finish_quantity_evidence)
