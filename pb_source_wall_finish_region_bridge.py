"""Connect the existing original elevation finish readers to wall-region review.

The face identity is resolved by the existing internal-elevation authority.
An explicit proposed elevation frame is still required: cross-sheet identity
alone does not prove the horizontal origin, handedness or floor datum.
Only figured gross tile zones can currently enter the opening-aware allocator.
Visible, already-net tiled faces and paint notes are not inflated into gross
rectangles. This adapter never issues a measured quantity or commercial row.
"""
from dataclasses import dataclass
from hashlib import sha256
import math

import fitz
from shapely.geometry import box

from pb_drawing_evidence_binding import DrawingViewType
from pb_gross_wall_geometry_authority import (
    GROSS_WALL_GEOMETRY_RESOLVED, GrossWallGeometryAuthority,
    GrossWallGeometrySelector,
)
from pb_internal_elevation_wall_face_authority import (
    INTERNAL_ELEVATION_WALL_FACE_RESOLVED, InternalElevationWallFaceAuthority,
    InternalElevationWallFaceSelector,
)
from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_net_wall_boolean_union_authority import (
    NetWallBooleanUnionAuthority, NetWallBooleanUnionSelector,
)
from pb_source_elevation_wall_tile_shadow import (
    KIND_BAND, STATUS_RESOLVED, OPENING_POLICY, MM_TO_PT_AT_FULL_SIZE,
    resolve_document_elevation_tile_zones, sheet_scale,
)
from pb_viewport_segmentation import (
    ViewportSegmentationStatus, is_authoritative_derived_viewport,
    is_segment_page_viewports_product, segment_page_viewports,
    validate_non_overlapping_viewports,
)
from pb_wall_finish_region_allocation_review import (
    FinishRegionCandidate, FinishRegionReview, review_wall_finish_regions,
)

_LENGTH_TOL_M = 0.001
_AREA_TOL_M2 = 0.005


@dataclass(frozen=True)
class ElevationFrameProposal:
    bounds_pdf_pts: tuple[float, float, float, float]
    left_is_wall_origin: bool
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class SourceFinishRegionReview:
    status: str
    physical_face_id: str = ""
    elevation_face_record_id: str = ""
    source_page_id: str = ""
    source_viewport_id: str = ""
    allocation: FinishRegionReview | None = None
    unresolved_source_regions: int = 0
    commercial_projection_allowed: bool = False


def _rect(bounds):
    if (len(bounds) != 4
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in bounds)
            or bounds[0] >= bounds[2] or bounds[1] >= bounds[3]):
        raise ValueError("invalid source rectangle")
    return box(*bounds)


def _near(a, b, tolerance):
    return math.isclose(a, b, rel_tol=0.0, abs_tol=tolerance)


def _map_zones(zones, *, frame, gross, metres_per_pt, mapping):
    """Convert exact figured gross regions, not their already-net area."""
    frame_shape = _rect(frame.bounds_pdf_pts)
    x0, y0, x1, y1 = frame_shape.bounds
    if (not _near((x1-x0)*metres_per_pt, gross.length_m, _LENGTH_TOL_M)
            or not _near((y1-y0)*metres_per_pt, gross.height_m, _LENGTH_TOL_M)):
        raise ValueError("source_frame_metric_mismatch")
    sx = gross.length_m / (x1-x0)
    sy = gross.height_m / (y1-y0)
    candidates, expected = [], {}
    for zone in zones:
        shape = _rect(zone.zone_pdf_pts)
        if shape.intersection(frame_shape).area <= 0:
            continue
        if not frame_shape.covers(shape):
            raise ValueError("source_finish_crosses_host_frame")
        if (zone.status != STATUS_RESOLVED or not zone.figure_bboxes
                or zone.opening_policy != OPENING_POLICY or zone.area_m2 is None
                or zone.width_mm is None or zone.height_mm is None
                or not math.isfinite(float(zone.area_m2)) or zone.area_m2 <= 0):
            raise ValueError("source_finish_region_unresolved")
        a,b,c,d = shape.bounds
        if (not _near((c-a)*sx, zone.width_mm/1000, _LENGTH_TOL_M)
                or not _near((d-b)*sy, zone.height_mm/1000, _LENGTH_TOL_M)):
            raise ValueError("source_finish_figure_geometry_mismatch")
        u0,u1 = ((a-x0)*sx,(c-x0)*sx) if frame.left_is_wall_origin else (
            (x1-c)*sx,(x1-a)*sx)
        local = box(u0,(y1-d)*sy,u1,(y1-b)*sy)
        region_id = stable_contract_id("elevation_finish_region_review", {
            "source_sha256": mapping.source_sha256,
            "page": mapping.target_page_id, "viewport": mapping.target_viewport_id,
            "face": mapping.physical_face_id, "zone": zone.zone_pdf_pts,
            "kind": zone.kind, "figures": zone.figure_bboxes,
        }, digest_chars=32)
        if region_id in expected:
            raise ValueError("duplicate_source_finish_region")
        expected[region_id] = float(zone.area_m2)
        candidates.append(FinishRegionCandidate(
            region_id, mapping.physical_wall_id, mapping.physical_face_id,
            gross.wall_local_frame_id, "TILES", local.wkb_hex,
            (mapping.record_id, mapping.cross_sheet_registration_record_id,
             *frame.evidence_ids, region_id)))
    return tuple(candidates), expected


def review_source_elevation_finishes(*, source_bytes, face_authority, face_selector,
                                     gross_authority, net_authority, net_selector,
                                     frame):
    """Read the original source for one resolved wall-face and proposed frame.

    Only the source reader's explicit figured tile regions become candidates.
    Their pre-existing net area is used for independent parity, not deducted
    a second time. The remaining area is unallocated, never assumed paint.
    """
    def blocked(reason, mapping=None, unresolved=0):
        return SourceFinishRegionReview(
            reason, getattr(mapping, "physical_face_id", ""),
            getattr(mapping, "record_id", ""), getattr(mapping, "target_page_id", ""),
            getattr(mapping, "target_viewport_id", ""), unresolved_source_regions=unresolved)

    if (type(face_authority) is not InternalElevationWallFaceAuthority
            or type(face_selector) is not InternalElevationWallFaceSelector
            or type(gross_authority) is not GrossWallGeometryAuthority
            or type(net_authority) is not NetWallBooleanUnionAuthority
            or type(net_selector) is not NetWallBooleanUnionSelector
            or type(frame) is not ElevationFrameProposal):
        raise TypeError("existing face, gross and net authorities and frame proposal required")
    if (type(source_bytes) is not bytes
            or sha256(source_bytes).hexdigest() != face_selector.source_sha256):
        return blocked("source_sha_mismatch")
    result = face_authority.resolve(face_selector)
    mapping = result.record
    if (result.status is not EvidenceResolutionStatus.CORROBORATED
            or INTERNAL_ELEVATION_WALL_FACE_RESOLVED not in result.reason_codes
            or mapping is None):
        return blocked("elevation_face_unresolved")
    root = ("document_id", "revision_id", "source_sha256", "snapshot_id", "physical_wall_id")
    if (any(getattr(mapping,k) != getattr(face_selector,k)
            or getattr(mapping,k) != getattr(net_selector,k) for k in root)
            or mapping.source_page_id != face_selector.source_page_id
            or mapping.target_page_id != face_selector.target_page_id
            or mapping.source_page_id != net_selector.page_id
            or mapping.physical_wall_decision_scope_id != net_selector.decision_scope_id
            or not mapping.physical_face_id
            or mapping.target_view_type != DrawingViewType.ELEVATION.value):
        return blocked("source_face_lineage_mismatch", mapping)
    if (type(frame.left_is_wall_origin) is not bool or not frame.evidence_ids
            or any(type(v) is not str or not v.strip() for v in frame.evidence_ids)):
        return blocked("proposed_frame_evidence_missing", mapping)
    gsel = GrossWallGeometrySelector(
        net_selector.document_id, net_selector.revision_id, net_selector.source_sha256,
        net_selector.snapshot_id, net_selector.page_id, net_selector.decision_scope_id,
        net_selector.physical_wall_id)
    gr = gross_authority.resolve(gsel)
    if (gr.status is not EvidenceResolutionStatus.CORROBORATED
            or GROSS_WALL_GEOMETRY_RESOLVED not in gr.reason_codes or gr.record is None):
        return blocked("gross_wall_unresolved", mapping)
    try:
        from pb_figured_dimension_evidence import extract_dimension_evidence_bundle
        from pb_layered_plan_publication import band_is_drawn, faces_left_out
        from pb_source_tiled_face import read_tiled_faces
        with fitz.open(stream=source_bytes, filetype="pdf") as doc:
            page_num = int(mapping.target_page_id)
            if not 1 <= page_num <= len(doc):
                return blocked("source_elevation_page_unavailable", mapping)
            page = doc[page_num-1]
            views = tuple(segment_page_viewports(page, page_number=page_num))
            nonoverlap = validate_non_overlapping_viewports(views)
            owners = [v for v in views if is_segment_page_viewports_product(v)
                      and v.view_id == mapping.target_viewport_id
                      and v.bounding_box is not None
                      and v.view_type == DrawingViewType.ELEVATION.value
                      and (v.status == ViewportSegmentationStatus.RESOLVED.value
                           or (nonoverlap and is_authoritative_derived_viewport(v)))]
            frame_shape = _rect(frame.bounds_pdf_pts)
            if len(owners) != 1 or not _rect(owners[0].bounding_box).covers(frame_shape):
                return blocked("source_frame_outside_registered_view", mapping)
            words, drawings = page.get_text("words"), page.get_drawings()
            scale = sheet_scale(words)
            if scale is None or owners[0].scale_conflict:
                return blocked("elevation_scale_unresolved", mapping)
            if (owners[0].scale_denominator is not None
                    and not _near(float(owners[0].scale_denominator), float(scale), 1e-9)):
                return blocked("elevation_scale_conflict", mapping)
            zones = resolve_document_elevation_tile_zones(doc, (page_num-1,))[page_num-1]
            local_zones = tuple(z for z in zones
                if _rect(z.zone_pdf_pts).intersection(frame_shape).area > 0)
            if any(z.kind == KIND_BAND and z.status == STATUS_RESOLVED
                   and not band_is_drawn(z.zone_pdf_pts, drawings) for z in local_zones):
                return blocked("source_skirting_boundary_unresolved", mapping)
            observations = extract_dimension_evidence_bundle(page, page_num=page_num).observations
            reading = read_tiled_faces(words, drawings, observations)
            local_faces = [f for f in reading.faces
                           if _rect(f.box).intersection(frame_shape).area > 0]
            # Reuse #5374's native face reconciliation, including its crossing
            # outline quarantine when that PR is integrated. Entries are
            # already-net visible areas, not gross source regions.
            extra, _, unsure = faces_left_out(local_zones, local_faces)
            unresolved = len(extra) + len(unsure)
            candidates, expected = _map_zones(
                local_zones, frame=frame, gross=gr.record,
                metres_per_pt=float(scale)/MM_TO_PT_AT_FULL_SIZE/1000,
                mapping=mapping)
        allocation = review_wall_finish_regions(
            gross_authority=gross_authority, net_authority=net_authority,
            selector=net_selector, physical_face_id=mapping.physical_face_id,
            regions=candidates)
        if allocation.status not in ("geometry_balanced", "coverage_incomplete"):
            return blocked(allocation.status, mapping, unresolved)
        if (set(expected) != {r.region_id for r in allocation.regions}
                or any(not _near(r.net_m2, expected[r.region_id], _AREA_TOL_M2)
                       for r in allocation.regions)):
            return blocked("source_net_region_parity_conflict", mapping, unresolved)
        return SourceFinishRegionReview(
            "source_tile_allocation_review_only", mapping.physical_face_id,
            mapping.record_id, mapping.target_page_id, mapping.target_viewport_id,
            allocation, unresolved)
    except ValueError as exc:
        return blocked(str(exc), mapping)
    except Exception:
        return blocked("source_finish_review_failed", mapping)
