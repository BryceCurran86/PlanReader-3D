"""Universal cross-view floor-finish and reflected-ceiling correspondence engine (AG15 / H26).

Zero job-specific identifiers, room names, page numbers, coordinates, or benchmark values.
Maps an authenticated polygonal room footprint (rectangles, L-shapes, arbitrary simple
polygons with optional interior exclusions) from a target plan sheet onto a registered
support sheet (finish plan or reflected ceiling plan) via a verified affine transform
(scale, rotation, translation) under identical document SHA-256 and revision lineage.

Non-negotiable invariants:
- Producer-owned receipt seal (`_UNIVERSAL_CORR_SEAL`).
- Shadow / non-publishing boundary (`commercial_projection_allowed=False`,
  `takeoff_eligible=False`) until wired behind an authorized commercial admission seam.
- Fails closed on SHA/revision mismatch, invalid geometry, voids inside core,
  competing conflicting material codes or ceiling heights, or insufficient coverage.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Sequence, Tuple

from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "1.0.0"
_UNIVERSAL_CORR_SEAL = object()
VALID_SURFACE_FAMILIES = frozenset({"floor_finish", "ceiling_lining"})


def _valid_token(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _valid_sha256(value: object) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(ch in "0123456789abcdefABCDEF" for ch in value)
    )


def _valid_number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(float(value))


def _build_simple_polygon(
    ring: Sequence[Tuple[float, float]],
    holes: Sequence[Sequence[Tuple[float, float]]] = (),
) -> Polygon | None:
    def _clean(pts):
        seq = tuple(pts)
        if len(seq) >= 4 and seq[0] == seq[-1]:
            seq = seq[:-1]
        if len(seq) < 3:
            return None
        cleaned = []
        for pt in seq:
            if not isinstance(pt, (tuple, list)) or len(pt) != 2:
                return None
            if not _valid_number(pt[0]) or not _valid_number(pt[1]):
                return None
            cleaned.append((float(pt[0]), float(pt[1])))
        if len(set(cleaned)) < 3:
            return None
        return tuple(cleaned)

    outer = _clean(ring)
    if outer is None:
        return None
    cleaned_holes = []
    for h in holes:
        ch = _clean(h)
        if ch is None:
            return None
        cleaned_holes.append(ch)
    poly = Polygon(outer, cleaned_holes)
    if not poly.is_valid or not poly.exterior.is_simple or not math.isfinite(poly.area) or poly.area <= 0:
        return None
    return poly


@dataclass(frozen=True)
class CrossViewRegistrationTransform:
    """Affine mapping from target sheet PDF points to support sheet PDF points:

    support_pt = scale_k * R(rotation_deg) * target_pt + (dx, dy)
    """

    target_sheet_id: str
    support_sheet_id: str
    source_sha256: str
    revision_id: str
    scale_k: float
    dx: float
    dy: float
    rotation_deg: float = 0.0
    residual_pt: float = 0.0

    def is_valid(self) -> bool:
        return (
            _valid_token(self.target_sheet_id)
            and _valid_token(self.support_sheet_id)
            and self.target_sheet_id != self.support_sheet_id
            and _valid_sha256(self.source_sha256)
            and _valid_token(self.revision_id)
            and _valid_number(self.scale_k)
            and float(self.scale_k) > 0.0
            and _valid_number(self.dx)
            and _valid_number(self.dy)
            and _valid_number(self.rotation_deg)
            and _valid_number(self.residual_pt)
            and float(self.residual_pt) >= 0.0
        )

    def map_point(self, x: float, y: float) -> Tuple[float, float]:
        rad = math.radians(float(self.rotation_deg))
        c, s = math.cos(rad), math.sin(rad)
        rx = c * x - s * y
        ry = s * x + c * y
        return (
            float(self.scale_k) * rx + float(self.dx),
            float(self.scale_k) * ry + float(self.dy),
        )

    def map_polygon(self, poly: Polygon) -> Polygon:
        outer = [self.map_point(x, y) for x, y in list(poly.exterior.coords)[:-1]]
        holes = [
            [self.map_point(x, y) for x, y in list(interior.coords)[:-1]]
            for interior in poly.interiors
        ]
        return Polygon(outer, holes)


@dataclass(frozen=True)
class SourceRoomFootprint:
    room_id: str
    sheet_id: str
    page_no: int
    source_sha256: str
    revision_id: str
    polygon_pdf_pts: Tuple[Tuple[float, float], ...]
    hole_rings_pdf_pts: Tuple[Tuple[Tuple[float, float], ...], ...] = ()


@dataclass(frozen=True)
class SourceFinishAnnotation:
    annotation_id: str
    sheet_id: str
    page_no: int
    surface_family: str  # "floor_finish" | "ceiling_lining"
    source_sha256: str
    revision_id: str
    finish_code: str
    material_description: str
    ceiling_height_mm: float | None = None
    polygon_pdf_pts: Tuple[Tuple[float, float], ...] | None = None
    hole_rings_pdf_pts: Tuple[Tuple[Tuple[float, float], ...], ...] = ()
    centroid_pdf_pt: Tuple[float, float] | None = None


@dataclass(frozen=True)
class UniversalFinishPartition:
    finish_code: str
    material_description: str
    ceiling_height_mm: float | None
    coverage_share: float
    annotation_ids: Tuple[str, ...]

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "finish_code": self.finish_code,
            "material_description": self.material_description,
            "ceiling_height_mm": self.ceiling_height_mm,
            "coverage_share": self.coverage_share,
            "annotation_ids": list(self.annotation_ids),
        }


@dataclass(frozen=True)
class UniversalCrossViewCorrespondenceReceipt:
    receipt_id: str
    room_id: str
    surface_family: str
    source_sha256: str
    revision_id: str
    target_sheet_id: str
    support_sheet_id: str
    status: EvidenceResolutionStatus
    reason_code: str
    partitions: Tuple[UniversalFinishPartition, ...] = ()
    coverage_ratio: float = 0.0
    schema_version: str = SCHEMA_VERSION
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _UNIVERSAL_CORR_SEAL:
            raise TypeError("UniversalCrossViewCorrespondenceReceipt is producer-owned")

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "room_id": self.room_id,
            "surface_family": self.surface_family,
            "source_sha256": self.source_sha256,
            "revision_id": self.revision_id,
            "target_sheet_id": self.target_sheet_id,
            "support_sheet_id": self.support_sheet_id,
            "status": self.status.value,
            "reason_code": self.reason_code,
            "partitions": [p.to_dict() for p in self.partitions],
            "coverage_ratio": self.coverage_ratio,
            "schema_version": self.schema_version,
            "commercial_projection_allowed": self.commercial_projection_allowed,
            "takeoff_eligible": self.takeoff_eligible,
        }


def _abstain(
    *,
    room_id: str,
    surface_family: str,
    source_sha256: str,
    revision_id: str,
    target_sheet_id: str,
    support_sheet_id: str,
    reason_code: str,
    coverage_ratio: float = 0.0,
) -> UniversalCrossViewCorrespondenceReceipt:
    rid = stable_contract_id(
        "universal_cross_view_correspondence",
        {
            "status": EvidenceResolutionStatus.ABSTAINED.value,
            "room_id": room_id,
            "surface_family": surface_family,
            "source_sha256": source_sha256.lower(),
            "revision_id": revision_id,
            "target_sheet_id": target_sheet_id,
            "support_sheet_id": support_sheet_id,
            "reason_code": reason_code,
        },
        digest_chars=24,
    )
    return UniversalCrossViewCorrespondenceReceipt(
        receipt_id=rid,
        room_id=room_id,
        surface_family=surface_family,
        source_sha256=source_sha256.lower(),
        revision_id=revision_id,
        target_sheet_id=target_sheet_id,
        support_sheet_id=support_sheet_id,
        status=EvidenceResolutionStatus.ABSTAINED,
        reason_code=reason_code,
        partitions=(),
        coverage_ratio=round(coverage_ratio, 6),
        commercial_projection_allowed=False,
        takeoff_eligible=False,
        _seal=_UNIVERSAL_CORR_SEAL,
    )


def correspond_room_to_cross_view_finishes(
    *,
    room: SourceRoomFootprint,
    transform: CrossViewRegistrationTransform,
    annotations: Sequence[SourceFinishAnnotation],
    surface_family: str,
    min_coverage_ratio: float = 0.98,
    min_partition_share: float = 0.01,
    max_registration_residual_pt: float = 5.0,
) -> UniversalCrossViewCorrespondenceReceipt:
    """Resolve floor-finish or ceiling-lining annotations over one authenticated room footprint.

    Supports both polygonal region annotations (including multi-region partitions
    with explicit coverage shares summing to 1.0) and point-mark annotations inside
    the mapped room polygon. Fails closed on lineage mismatch, geometry errors,
    voids inside support regions, or competing conflicting finishes.
    """
    if surface_family not in VALID_SURFACE_FAMILIES:
        return _abstain(
            room_id=getattr(room, "room_id", ""),
            surface_family=str(surface_family),
            source_sha256="",
            revision_id="",
            target_sheet_id="",
            support_sheet_id="",
            reason_code="invalid_surface_family",
        )
    if (
        not isinstance(room, SourceRoomFootprint)
        or not isinstance(transform, CrossViewRegistrationTransform)
        or not transform.is_valid()
        or not _valid_token(room.room_id)
        or not _valid_token(room.sheet_id)
        or type(room.page_no) is not int
        or room.page_no <= 0
        or not _valid_sha256(room.source_sha256)
        or not _valid_token(room.revision_id)
    ):
        return _abstain(
            room_id=getattr(room, "room_id", ""),
            surface_family=surface_family,
            source_sha256=getattr(room, "source_sha256", "") if isinstance(getattr(room, "source_sha256", ""), str) else "",
            revision_id=getattr(room, "revision_id", "") if isinstance(getattr(room, "revision_id", ""), str) else "",
            target_sheet_id=getattr(room, "sheet_id", "") if isinstance(getattr(room, "sheet_id", ""), str) else "",
            support_sheet_id=getattr(transform, "support_sheet_id", "") if isinstance(getattr(transform, "support_sheet_id", ""), str) else "",
            reason_code="invalid_room_or_transform_contract",
        )

    sha = room.source_sha256.lower()
    if (
        transform.source_sha256.lower() != sha
        or transform.revision_id != room.revision_id
        or transform.target_sheet_id != room.sheet_id
    ):
        return _abstain(
            room_id=room.room_id,
            surface_family=surface_family,
            source_sha256=sha,
            revision_id=room.revision_id,
            target_sheet_id=room.sheet_id,
            support_sheet_id=transform.support_sheet_id,
            reason_code="cross_view_lineage_or_sheet_mismatch",
        )
    if float(transform.residual_pt) > float(max_registration_residual_pt):
        return _abstain(
            room_id=room.room_id,
            surface_family=surface_family,
            source_sha256=sha,
            revision_id=room.revision_id,
            target_sheet_id=room.sheet_id,
            support_sheet_id=transform.support_sheet_id,
            reason_code="registration_residual_exceeds_tolerance",
        )

    room_poly = _build_simple_polygon(room.polygon_pdf_pts, room.hole_rings_pdf_pts)
    if room_poly is None:
        return _abstain(
            room_id=room.room_id,
            surface_family=surface_family,
            source_sha256=sha,
            revision_id=room.revision_id,
            target_sheet_id=room.sheet_id,
            support_sheet_id=transform.support_sheet_id,
            reason_code="invalid_room_footprint_polygon",
        )

    mapped_room = transform.map_polygon(room_poly)
    if not mapped_room.is_valid or not math.isfinite(mapped_room.area) or mapped_room.area <= 0:
        return _abstain(
            room_id=room.room_id,
            surface_family=surface_family,
            source_sha256=sha,
            revision_id=room.revision_id,
            target_sheet_id=room.sheet_id,
            support_sheet_id=transform.support_sheet_id,
            reason_code="mapped_room_polygon_invalid",
        )

    scoped_regions: list[tuple[SourceFinishAnnotation, Polygon, list[Polygon]]] = []
    scoped_points: list[tuple[SourceFinishAnnotation, Point]] = []
    seen_ann_ids: set[str] = set()

    for ann in annotations:
        if not isinstance(ann, SourceFinishAnnotation):
            return _abstain(
                room_id=room.room_id,
                surface_family=surface_family,
                source_sha256=sha,
                revision_id=room.revision_id,
                target_sheet_id=room.sheet_id,
                support_sheet_id=transform.support_sheet_id,
                reason_code="invalid_annotation_record",
            )
        if ann.surface_family != surface_family or ann.sheet_id != transform.support_sheet_id:
            continue
        if (
            not _valid_token(ann.annotation_id)
            or ann.annotation_id in seen_ann_ids
            or not _valid_token(ann.finish_code)
            or not _valid_token(ann.material_description)
            or not _valid_sha256(ann.source_sha256)
            or not _valid_token(ann.revision_id)
        ):
            return _abstain(
                room_id=room.room_id,
                surface_family=surface_family,
                source_sha256=sha,
                revision_id=room.revision_id,
                target_sheet_id=room.sheet_id,
                support_sheet_id=transform.support_sheet_id,
                reason_code="malformed_or_duplicate_annotation",
            )
        if ann.source_sha256.lower() != sha or ann.revision_id != room.revision_id:
            return _abstain(
                room_id=room.room_id,
                surface_family=surface_family,
                source_sha256=sha,
                revision_id=room.revision_id,
                target_sheet_id=room.sheet_id,
                support_sheet_id=transform.support_sheet_id,
                reason_code="annotation_lineage_mismatch",
            )
        if ann.ceiling_height_mm is not None and (
            not _valid_number(ann.ceiling_height_mm) or float(ann.ceiling_height_mm) <= 0
        ):
            return _abstain(
                room_id=room.room_id,
                surface_family=surface_family,
                source_sha256=sha,
                revision_id=room.revision_id,
                target_sheet_id=room.sheet_id,
                support_sheet_id=transform.support_sheet_id,
                reason_code="invalid_ceiling_height_mm",
            )
        seen_ann_ids.add(ann.annotation_id)

        if ann.polygon_pdf_pts is not None:
            poly = _build_simple_polygon(ann.polygon_pdf_pts, ann.hole_rings_pdf_pts)
            if poly is None:
                return _abstain(
                    room_id=room.room_id,
                    surface_family=surface_family,
                    source_sha256=sha,
                    revision_id=room.revision_id,
                    target_sheet_id=room.sheet_id,
                    support_sheet_id=transform.support_sheet_id,
                    reason_code="invalid_annotation_polygon",
                )
            hole_polys = [Polygon(h) for h in ann.hole_rings_pdf_pts]
            scoped_regions.append((ann, poly, hole_polys))
        elif ann.centroid_pdf_pt is not None:
            pt = ann.centroid_pdf_pt
            if not isinstance(pt, (tuple, list)) or len(pt) != 2 or not _valid_number(pt[0]) or not _valid_number(pt[1]):
                return _abstain(
                    room_id=room.room_id,
                    surface_family=surface_family,
                    source_sha256=sha,
                    revision_id=room.revision_id,
                    target_sheet_id=room.sheet_id,
                    support_sheet_id=transform.support_sheet_id,
                    reason_code="invalid_annotation_point",
                )
            scoped_points.append((ann, Point(float(pt[0]), float(pt[1]))))

    # Branch 1: Polygonal support regions (preferred when present and intersecting)
    intersecting_regions = [
        (ann, poly, holes, poly.intersection(mapped_room))
        for ann, poly, holes in scoped_regions
        if poly.intersection(mapped_room).area / mapped_room.area >= min_partition_share
    ]
    if intersecting_regions:
        # Reject documented voids inside the mapped room
        for _ann, _poly, holes, _inter in intersecting_regions:
            for hole in holes:
                if hole.intersection(mapped_room).area / mapped_room.area >= min_partition_share:
                    return _abstain(
                        room_id=room.room_id,
                        surface_family=surface_family,
                        source_sha256=sha,
                        revision_id=room.revision_id,
                        target_sheet_id=room.sheet_id,
                        support_sheet_id=transform.support_sheet_id,
                        reason_code="documented_void_within_room_footprint",
                    )

        # Check overlapping competing finish regions
        for i in range(len(intersecting_regions)):
            ann_i, _, _, inter_i = intersecting_regions[i]
            key_i = (ann_i.finish_code.upper(), " ".join(ann_i.material_description.split()), ann_i.ceiling_height_mm)
            for j in range(i + 1, len(intersecting_regions)):
                ann_j, _, _, inter_j = intersecting_regions[j]
                key_j = (ann_j.finish_code.upper(), " ".join(ann_j.material_description.split()), ann_j.ceiling_height_mm)
                if key_i != key_j and inter_i.intersection(inter_j).area > 1e-6 * mapped_room.area:
                    return _abstain(
                        room_id=room.room_id,
                        surface_family=surface_family,
                        source_sha256=sha,
                        revision_id=room.revision_id,
                        target_sheet_id=room.sheet_id,
                        support_sheet_id=transform.support_sheet_id,
                        reason_code="competing_overlapping_finish_regions",
                    )

        union_cov = unary_union([inter for _, _, _, inter in intersecting_regions])
        cov_ratio = union_cov.area / mapped_room.area
        if cov_ratio < float(min_coverage_ratio):
            return _abstain(
                room_id=room.room_id,
                surface_family=surface_family,
                source_sha256=sha,
                revision_id=room.revision_id,
                target_sheet_id=room.sheet_id,
                support_sheet_id=transform.support_sheet_id,
                reason_code="insufficient_cross_view_region_coverage",
                coverage_ratio=cov_ratio,
            )

        grouped_geoms: dict[tuple[str, str, float | None], list[tuple[str, Any]]] = {}
        for ann, _poly, _holes, inter in intersecting_regions:
            key = (
                ann.finish_code.upper(),
                " ".join(ann.material_description.split()),
                None if ann.ceiling_height_mm is None else float(ann.ceiling_height_mm),
            )
            grouped_geoms.setdefault(key, []).append((ann.annotation_id, inter))

        merged_areas = {
            k: unary_union([g for _, g in items]).area for k, items in grouped_geoms.items()
        }
        total_area = math.fsum(merged_areas.values())
        partitions = tuple(
            UniversalFinishPartition(
                finish_code=k[0],
                material_description=k[1],
                ceiling_height_mm=k[2],
                coverage_share=round(merged_areas[k] / total_area, 6),
                annotation_ids=tuple(sorted(aid for aid, _ in grouped_geoms[k])),
            )
            for k in sorted(grouped_geoms.keys(), key=lambda x: (x[0], x[1], -1.0 if x[2] is None else x[2]))
        )
        reason = (
            "universal_cross_view_single_finish_corroborated"
            if len(partitions) == 1
            else "universal_cross_view_partitioned_finishes_corroborated"
        )
        rid = stable_contract_id(
            "universal_cross_view_correspondence",
            {
                "status": EvidenceResolutionStatus.CANDIDATE.value,
                "room_id": room.room_id,
                "surface_family": surface_family,
                "source_sha256": sha,
                "revision_id": room.revision_id,
                "partitions": [p.to_dict() for p in partitions],
            },
            digest_chars=24,
        )
        return UniversalCrossViewCorrespondenceReceipt(
            receipt_id=rid,
            room_id=room.room_id,
            surface_family=surface_family,
            source_sha256=sha,
            revision_id=room.revision_id,
            target_sheet_id=room.sheet_id,
            support_sheet_id=transform.support_sheet_id,
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_code=reason,
            partitions=partitions,
            coverage_ratio=round(min(cov_ratio, 1.0), 6),
            commercial_projection_allowed=False,
            takeoff_eligible=False,
            _seal=_UNIVERSAL_CORR_SEAL,
        )

    # Branch 2: Point-mark annotations strictly inside the mapped room polygon
    inside_points = [
        ann for ann, pt in scoped_points if mapped_room.contains(pt)
    ]
    if not inside_points:
        return _abstain(
            room_id=room.room_id,
            surface_family=surface_family,
            source_sha256=sha,
            revision_id=room.revision_id,
            target_sheet_id=room.sheet_id,
            support_sheet_id=transform.support_sheet_id,
            reason_code="no_corroborated_cross_view_finish_annotation",
        )

    distinct_defs = {
        (
            ann.finish_code.upper(),
            " ".join(ann.material_description.split()),
            None if ann.ceiling_height_mm is None else float(ann.ceiling_height_mm),
        )
        for ann in inside_points
    }
    if len(distinct_defs) != 1:
        return _abstain(
            room_id=room.room_id,
            surface_family=surface_family,
            source_sha256=sha,
            revision_id=room.revision_id,
            target_sheet_id=room.sheet_id,
            support_sheet_id=transform.support_sheet_id,
            reason_code="multiple_competing_finish_marks_without_division",
        )
    code, desc, height = next(iter(distinct_defs))
    part = UniversalFinishPartition(
        finish_code=code,
        material_description=desc,
        ceiling_height_mm=height,
        coverage_share=1.0,
        annotation_ids=tuple(sorted(ann.annotation_id for ann in inside_points)),
    )
    rid = stable_contract_id(
        "universal_cross_view_correspondence",
        {
            "status": EvidenceResolutionStatus.CANDIDATE.value,
            "room_id": room.room_id,
            "surface_family": surface_family,
            "source_sha256": sha,
            "revision_id": room.revision_id,
            "partitions": [part.to_dict()],
        },
        digest_chars=24,
    )
    return UniversalCrossViewCorrespondenceReceipt(
        receipt_id=rid,
        room_id=room.room_id,
        surface_family=surface_family,
        source_sha256=sha,
        revision_id=room.revision_id,
        target_sheet_id=room.sheet_id,
        support_sheet_id=transform.support_sheet_id,
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_code="universal_cross_view_point_mark_corroborated",
        partitions=(part,),
        coverage_ratio=1.0,
        commercial_projection_allowed=False,
        takeoff_eligible=False,
        _seal=_UNIVERSAL_CORR_SEAL,
    )
