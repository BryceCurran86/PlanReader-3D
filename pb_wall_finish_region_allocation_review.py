"""Non-commercial allocation review for candidate finishes on one wall face.

Uses the same gross wall and opening-union geometry as the existing quantity
authority. Source-to-wall elevation registration is deliberately NOT inferred
here. Candidate regions remain review-only even when their geometry balances.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

from shapely import wkb
from shapely.ops import unary_union

from pb_gross_wall_geometry_authority import (
    GROSS_WALL_GEOMETRY_RESOLVED, GrossWallGeometryAuthority,
    GrossWallGeometrySelector,
)
from pb_migration_contracts import EvidenceResolutionStatus
from pb_net_wall_boolean_union_authority import (
    NET_WALL_BOOLEAN_UNION_RESOLVED, NetWallBooleanUnionAuthority,
    NetWallBooleanUnionSelector,
)

_EPS = 1e-9


@dataclass(frozen=True)
class FinishRegionCandidate:
    region_id: str
    physical_wall_id: str
    physical_face_id: str
    wall_local_frame_id: str
    material: str
    polygon_wkb_hex: str
    source_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class FinishRegionArea:
    region_id: str
    material: str
    gross_m2: float
    opening_deduction_m2: float
    net_m2: float
    source_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class FinishRegionReview:
    status: str
    physical_face_id: str
    net_wall_record_id: str = ""
    regions: tuple[FinishRegionArea, ...] = ()
    unallocated_net_m2: float | None = None
    # This consumer cannot authenticate candidate source-to-face mapping.
    commercial_projection_allowed: bool = False


def _valid_polygon(geometry, *, empty_allowed=False):
    if geometry.is_empty:
        return empty_allowed
    return (geometry.geom_type in ("Polygon", "MultiPolygon")
            and geometry.is_valid and not geometry.has_z
            and all(math.isfinite(v) for v in geometry.bounds)
            and math.isfinite(geometry.area) and geometry.area > 0)


def _close(a, b):
    return math.isclose(a, b, rel_tol=0.0, abs_tol=_EPS)


def _allocate(gross, net, regions, *, wall_id, face_id, frame_id, net_record_id):
    """Geometry kernel; all coordinates are in the same wall-local metre plane."""
    def blocked(reason):
        return FinishRegionReview(reason, face_id, net_record_id)

    if not (_valid_polygon(gross) and _valid_polygon(net, empty_allowed=True)):
        return blocked("invalid_host_geometry")
    if net.difference(gross).area > _EPS:
        return blocked("net_geometry_outside_gross")
    if not regions:
        return FinishRegionReview("coverage_incomplete", face_id, net_record_id,
                                  unallocated_net_m2=float(net.area))
    ids = set()
    shapes = []
    results = []
    for candidate in regions:
        if (type(candidate) is not FinishRegionCandidate
                or any(type(v) is not str or not v.strip() or v != v.strip()
                       for v in (candidate.region_id, candidate.material,
                                 candidate.physical_face_id, candidate.physical_wall_id,
                                 candidate.wall_local_frame_id))
                or candidate.physical_wall_id != wall_id
                or candidate.physical_face_id != face_id
                or candidate.wall_local_frame_id != frame_id
                or not candidate.source_evidence_ids
                or any(type(v) is not str or not v.strip() or v != v.strip()
                       for v in candidate.source_evidence_ids)):
            return blocked("candidate_host_or_evidence_mismatch")
        if candidate.region_id in ids:
            return blocked("duplicate_region_identity")
        ids.add(candidate.region_id)
        try:
            shape = wkb.loads(candidate.polygon_wkb_hex, hex=True)
        except Exception:
            return blocked("invalid_region_geometry")
        if not _valid_polygon(shape) or shape.difference(gross).area > _EPS:
            return blocked("region_outside_host_or_invalid")
        if any(shape.intersection(other).area > _EPS for other in shapes):
            return blocked("overlapping_finish_regions")
        clipped = shape.intersection(gross)
        shapes.append(clipped)
        net_area = clipped.intersection(net).area
        results.append(FinishRegionArea(candidate.region_id, candidate.material,
                                        float(clipped.area), float(clipped.area-net_area),
                                        float(net_area), candidate.source_evidence_ids))
    allocated = unary_union(shapes).intersection(net).area
    remaining = max(0.0, net.area - allocated)
    if not _close(sum(r.net_m2 for r in results), allocated):
        return blocked("net_allocation_conflict")
    return FinishRegionReview("geometry_balanced" if _close(remaining, 0.0)
                              else "coverage_incomplete", face_id, net_record_id,
                              tuple(sorted(results, key=lambda r: r.region_id)),
                              float(remaining))


def review_wall_finish_regions(*, gross_authority, net_authority, selector,
                               physical_face_id, regions):
    """Resolve existing host authorities; never issue a commercial quantity.

    A future source producer must prove the face identity, registration,
    material ownership and region census before this calculation can be used
    by a separately sealed quantity issuer.
    """
    if (type(gross_authority) is not GrossWallGeometryAuthority
            or type(net_authority) is not NetWallBooleanUnionAuthority
            or type(selector) is not NetWallBooleanUnionSelector
            or type(physical_face_id) is not str or not physical_face_id.strip()):
        raise TypeError("host authorities, exact selector and face identity required")
    def blocked(reason):
        return FinishRegionReview(reason, physical_face_id)

    gross_selector = GrossWallGeometrySelector(
        selector.document_id, selector.revision_id, selector.source_sha256,
        selector.snapshot_id, selector.page_id, selector.decision_scope_id,
        selector.physical_wall_id)
    gr = gross_authority.resolve(gross_selector)
    nr = net_authority.resolve(selector)
    if (gr.status is not EvidenceResolutionStatus.CORROBORATED
            or nr.status is not EvidenceResolutionStatus.CORROBORATED
            or GROSS_WALL_GEOMETRY_RESOLVED not in gr.reason_codes
            or NET_WALL_BOOLEAN_UNION_RESOLVED not in nr.reason_codes
            or gr.record is None or nr.record is None):
        return blocked("host_quantity_unresolved")
    g, n = gr.record, nr.record
    names = ("document_id", "revision_id", "source_sha256", "snapshot_id",
             "page_id", "decision_scope_id", "physical_wall_id")
    if (any(getattr(g, name) != getattr(selector, name)
            or getattr(n, name) != getattr(selector, name) for name in names)
            or n.trade_scope_id != selector.trade_scope_id
            or n.gross_geometry_record_id != g.record_id
            or n.gross_wall_record_id != g.record_id
            or not g.wall_local_frame_id or g.coordinate_unit != "metre"):
        return blocked("host_lineage_mismatch")
    try:
        gross = wkb.loads(g.polygon_wkb_hex, hex=True)
        net = wkb.loads(n.net_geometry_wkb_hex, hex=True)
        if (not _close(gross.area, g.gross_area_m2)
                or not _close(gross.area, n.gross_area_m2)
                or not _close(net.area, n.net_area_m2)
                or not _close(gross.area-net.area, n.void_union_area_m2)):
            return blocked("host_area_conflict")
        return _allocate(gross, net, tuple(regions), wall_id=selector.physical_wall_id,
                         face_id=physical_face_id, frame_id=g.wall_local_frame_id,
                         net_record_id=n.record_id)
    except Exception:
        return blocked("host_geometry_review_failed")
