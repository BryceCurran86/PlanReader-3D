"""Source-owned figured rectangle metric-plane bridge for finish sections.

A cross-sheet numeric area alone is not a coordinate transform. Accept only
a registered original dimension record on the same page, or the sealed
producer's independently registered companion rectangle mapped back to the
exact native floor face. No arbitrary cross-sheet area or ceiling transfer.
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


def _registered_companion_target_bounds(record, *, floor, same_view):
    """Use only the live producer's re-proved companion registration.

    A transported review dictionary or an ordinary cross-view area record
    cannot establish the metric coordinate plane. Recheck both coordinate
    frames and the exact target page before using the producer's target box.
    """
    if record is not same_view or same_view is None:
        return None
    atom = record.area_evidence
    meta = atom.metadata
    reg = meta.get("registered_dimension_transform")
    source = meta.get("source_dimension_box_pdf_pts")
    target = meta.get("registered_dimension_target_box_pdf_pts")
    def valid_bounds(b):
        return (isinstance(b, (list, tuple)) and len(b) == 4
                and all(type(v) in (int, float) and math.isfinite(v) for v in b)
                and b[0] < b[2] and b[1] < b[3])
    if (getattr(atom, "method", None) != "authenticated_cross_view_figured_dimensions"
            or meta.get("source_dimension_page_id") != record.source_dimension_page_id
            or meta.get("source_label_page_id") != floor.page_id
            or meta.get("registered_dimension_target_page_id") != floor.page_id
            or not valid_bounds(source) or not valid_bounds(target)
            or not isinstance(reg, dict) or reg.get("status") != "REGISTERED"
            or not isinstance(reg.get("linework"), dict)
            or reg["linework"].get("corroborated") is not True):
        return None
    index = reg.get("companion_page_index")
    k, ratio, shift = reg.get("quarter_turns"), reg.get("scale_ratio"), reg.get("translation_pt")
    if (type(index) is not int or index < 0 or str(index + 1) != record.source_dimension_page_id
            or type(k) is not int or k not in (0, 1, 2, 3)
            or type(ratio) not in (int, float) or not math.isfinite(ratio) or ratio <= 0
            or not isinstance(shift, (list, tuple)) or len(shift) != 2
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in shift)):
        return None
    from pb_dimension_referenced_room_stage import _rotate
    corners = [_rotate((x, y), k) for x in (source[0], source[2])
               for y in (source[1], source[3])]
    xs = [x * ratio + shift[0] for x, _ in corners]
    ys = [y * ratio + shift[1] for _, y in corners]
    mapped = (min(xs), min(ys), max(xs), max(ys))
    if not all(math.isclose(a, b, rel_tol=0, abs_tol=1e-6)
               for a, b in zip(mapped, target)):
        return None
    return target


def _native_figured_polygon_metric(record, same_view, shape, bounds, w, h, page_id):
    """Recompute only an exact same-view producer-owned measured face.

    A bounding rectangle is insufficient for a nonrectangular face. The
    original sealed metric must retain the actual polygon used by its
    area kernel and the two source dimension spans; no inferred shape or
    transported cross-sheet metric can enter this branch.
    """
    atom = record.area_evidence
    meta = atom.metadata
    if shape.equals(box(*bounds)) and meta.get("metric_face_polygon_pdf_pts") is None:
        # Keep the previously authenticated exact rectangular path unchanged.
        return w*h/1e6
    if (same_view is None or record is not same_view
            or record.source_dimension_page_id != page_id
            or getattr(atom, "method", None) != "authenticated_same_view_figured_dimensions"
            or meta.get("face_polygon_area") is not True
            or meta.get("registered_dimension_transform") is not None):
        return None
    try:
        original = Polygon(meta["metric_face_polygon_pdf_pts"])
        dx, dy = bounds[2]-bounds[0], bounds[3]-bounds[1]
        if (not original.is_valid or original.area <= 0
                or not original.equals(shape) or dx <= 0 or dy <= 0):
            return None
        return original.area * (w/dx) * (h/dy) / 1e6
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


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
                or meta.get("source_dimension_snapshot_id") != floor.snapshot_id
                or meta.get("room_snapshot_id") != floor.snapshot_id
                or meta.get("room_revision_id") != floor.revision_id
                or meta.get("source_sha256") != floor.source_sha256):
            continue
        if record.source_dimension_page_id == floor.page_id:
            bounds = meta.get("source_dimension_box_pdf_pts")
        else:
            bounds = _registered_companion_target_bounds(record, floor=floor, same_view=same_view)
        w,h = meta.get("horizontal_value_mm"),meta.get("vertical_value_mm")
        if (not isinstance(bounds,(tuple,list)) or len(bounds)!=4
                or any(type(v) not in (float,int) or not math.isfinite(v) for v in bounds)
                or type(w) not in (float,int) or type(h) not in (float,int)
                or not math.isfinite(w) or not math.isfinite(h) or w<=0 or h<=0):
            continue
        area = _native_figured_polygon_metric(
            record, same_view, shape, bounds, w, h, floor.page_id)
        from pb_authenticated_section_metric import published_metric_area_agrees
        if (area is None or not published_metric_area_agrees(area, quantity.value)
                or not published_metric_area_agrees(area, atom.normalized_value)):
            continue
        matches.append(evidence_id)
    return matches[0] if len(matches)==1 else None
