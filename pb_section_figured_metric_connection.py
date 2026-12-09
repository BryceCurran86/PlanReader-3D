"""Source-owned figured rectangle metric-plane bridge for finish sections.

A cross-sheet numeric area alone is not a coordinate transform. Accept only
a registered original dimension record on the same page and exactly matching
native parent rectangle. General polygons and cross-sheet transforms require
additional independent evidence.
"""
from __future__ import annotations

import math
from shapely.geometry import Polygon, box
from pb_cross_view_room_area_authority import get_authenticated_room_area_record
from pb_migration_contracts import EvidenceResolutionStatus as Status
from pb_geometry_takeoff_model import MeasurementAuthorityType


def _same_view_record(runtime_results, evidence_id):
    # Same-view area results are separate from the cross-view weak registry.
    # Consume only exact sealed records retained by the live collector.
    from pb_same_view_room_area_authority import (
        SameViewRoomAreaRecord, SameViewRoomAreaResult, _RECORD_SEAL,
    )
    records = [
        record for result in runtime_results
        if type(result) is SameViewRoomAreaResult
        for record in result.records
        if type(record) is SameViewRoomAreaRecord
        and record._seal is _RECORD_SEAL
        and record.area_evidence.evidence_id == evidence_id
        and record.physical_room_id not in result.unresolved_physical_room_ids
    ]
    return records[0] if len(records) == 1 else None


def resolve_figured_section_metric_receipt(*, floor, room, quantity, runtime_results=()):
    if (quantity.authority != MeasurementAuthorityType.DOCUMENTED_DIMENSION.value
            or quantity.abstained or quantity.blocking_reasons
            or quantity.quantity_id != floor.metric_area_quantity_id
            or room.polygon_pdf_pts != floor.polygon_pdf_pts
            or room.source_room_face_record_id != floor.source_room_face_record_id
            or getattr(room, "interior_hole_rings_pdf_pts", ())):
        return None
    shape = Polygon(floor.polygon_pdf_pts)
    if not shape.is_valid or shape.area <= 0:
        return None
    expected_viewport = (
        floor.viewport_id
        if floor.viewport_id is not None
        else getattr(floor, "metric_viewport_id", None)
    )
    if (type(expected_viewport) is not str or not expected_viewport
            or expected_viewport.strip() != expected_viewport):
        return None
    matches = []
    for evidence_id in quantity.evidence_ids:
        record = get_authenticated_room_area_record(floor.snapshot_id, evidence_id)
        same_view = _same_view_record(runtime_results, evidence_id)
        if record is not None and same_view is not None:
            return None  # two authorities for one receipt must not compete
        record = record if record is not None else same_view
        if record is None:
            continue
        atom = record.area_evidence
        meta = atom.metadata
        if (atom.status is not Status.CORROBORATED
                or atom.evidence_id != evidence_id
                or atom.document_id != floor.document_id
                or atom.page_id != floor.page_id
                or atom.viewport_id != expected_viewport
                or record.physical_room_id != room.physical_room_id
                or record.source_room_face_record_id != floor.source_room_face_record_id
                or record.source_dimension_page_id != floor.page_id
                or meta.get("source_dimension_snapshot_id") != floor.snapshot_id
                or meta.get("room_snapshot_id") != floor.snapshot_id
                or meta.get("room_revision_id") != floor.revision_id
                or meta.get("source_sha256") != floor.source_sha256):
            continue
        bounds = meta.get("source_dimension_box_pdf_pts")
        w,h = meta.get("horizontal_value_mm"),meta.get("vertical_value_mm")
        if (not isinstance(bounds,(tuple,list)) or len(bounds)!=4
                or any(type(v) not in (float,int) or not math.isfinite(v) for v in bounds)
                or type(w) not in (float,int) or type(h) not in (float,int)
                or not math.isfinite(w) or not math.isfinite(h) or w<=0 or h<=0):
            continue
        if not shape.equals(box(*bounds)):
            continue
        area = w*h/1e6
        if (not math.isclose(area,quantity.value,rel_tol=1e-9,abs_tol=1e-9)
                or not math.isclose(area,atom.normalized_value,rel_tol=1e-9,abs_tol=1e-9)):
            continue
        matches.append(evidence_id)
    return matches[0] if len(matches)==1 else None
