"""Unified shadow authority for flat, raked/pitched, and feature ceiling measurements (TC05).

Measures metric ceiling lining areas strictly from corroborated source-owned
footprints, explicit documented pitch/elevation/recess/hatch witnesses, and
exact source lineage. Never fabricates default pitch, bulkhead drops, coffer
depths, or hatch sizes, and never grants commercial FIRM publication authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
from typing import Mapping, Sequence

from shapely.geometry import Polygon
from shapely.ops import unary_union

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "1.0.0"
_CEILING_RECEIPT_SEAL = object()


class CeilingProfileKind(str, Enum):
    FLAT = "flat"
    RAKED = "raked"
    BULKHEAD_STEPPED = "bulkhead_stepped"
    COFFERED = "coffered"


def _valid_str(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _valid_sha256(value: object) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(c in "0123456789abcdefABCDEF" for c in value)
    )


def _valid_evidence_ids(ids: object) -> bool:
    if type(ids) not in (tuple, list) or not ids:
        return False
    return all(_valid_str(item) for item in ids) and len(set(ids)) == len(ids)


def _finite_number(value: object, *, positive: bool = False, non_negative: bool = False) -> float | None:
    if type(value) not in (int, float):
        return None
    val = float(value)
    if not math.isfinite(val):
        return None
    if positive and val <= 0.0:
        return None
    if non_negative and val < 0.0:
        return None
    return val


def _validated_metric_polygon(vertices_mm: object) -> Polygon | None:
    if type(vertices_mm) not in (tuple, list) or len(vertices_mm) < 3:
        return None
    pts: list[tuple[float, float]] = []
    for pt in vertices_mm:
        if type(pt) not in (tuple, list) or len(pt) != 2:
            return None
        x = _finite_number(pt[0])
        y = _finite_number(pt[1])
        if x is None or y is None:
            return None
        pts.append((x, y))
    if len(pts) > 3 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 3 or len(set(pts)) != len(pts):
        return None
    poly = Polygon(pts)
    if not poly.is_valid or poly.area <= 0.0:
        return None
    return poly


@dataclass(frozen=True)
class CorroboratedCeilingFootprint:
    physical_ceiling_surface_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    page_id: str
    viewport_id: str
    metric_vertices_mm: tuple[tuple[float, float], ...]
    footprint_evidence_ids: tuple[str, ...]
    material_code: str | None = None
    flat_height_mm: float | None = None


@dataclass(frozen=True)
class CrossSheetPitchBinding:
    binding_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    ceiling_page_id: str
    pitch_source_page_id: str
    physical_ceiling_surface_id: str
    correspondence_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class DocumentedCeilingPitchSpec:
    physical_ceiling_surface_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    page_id: str
    pitch_evidence_ids: tuple[str, ...]
    slope_degrees: float | None = None
    rise_mm: float | None = None
    run_mm: float | None = None
    cross_sheet_binding: CrossSheetPitchBinding | None = None


@dataclass(frozen=True)
class BulkheadZoneSpec:
    bulkhead_id: str
    soffit_vertices_mm: tuple[tuple[float, float], ...]
    high_level_mm: float
    low_level_mm: float
    exposed_step_length_mm: float
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class CofferRecessSpec:
    coffer_id: str
    recess_vertices_mm: tuple[tuple[float, float], ...]
    recess_depth_mm: float
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class CeilingAccessHatchSpec:
    hatch_id: str
    opening_vertices_mm: tuple[tuple[float, float], ...]
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class FeatureRakedCeilingMeasurementReceipt:
    receipt_id: str
    physical_ceiling_surface_id: str
    profile_kind: CeilingProfileKind
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    document_id: str
    revision_id: str
    source_sha256: str
    page_id: str
    viewport_id: str
    plan_area_m2: float | None
    horizontal_plane_area_m2: float | None
    vertical_fascia_area_m2: float | None
    hatch_deduction_area_m2: float | None
    hatch_trim_perimeter_m: float | None
    gross_lining_area_m2: float | None
    net_lining_area_m2: float | None
    resolved_pitch_degrees: float | None
    evidence_ids: tuple[str, ...]
    schema_version: str = SCHEMA_VERSION
    shadow_only: bool = True
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _CEILING_RECEIPT_SEAL:
            raise TypeError("FeatureRakedCeilingMeasurementReceipt is producer-owned")

    def to_dict(self) -> Mapping[str, object]:
        return {
            "receipt_id": self.receipt_id,
            "physical_ceiling_surface_id": self.physical_ceiling_surface_id,
            "profile_kind": self.profile_kind.value,
            "status": self.status.value,
            "reason_codes": list(self.reason_codes),
            "document_id": self.document_id,
            "revision_id": self.revision_id,
            "source_sha256": self.source_sha256,
            "page_id": self.page_id,
            "viewport_id": self.viewport_id,
            "plan_area_m2": self.plan_area_m2,
            "horizontal_plane_area_m2": self.horizontal_plane_area_m2,
            "vertical_fascia_area_m2": self.vertical_fascia_area_m2,
            "hatch_deduction_area_m2": self.hatch_deduction_area_m2,
            "hatch_trim_perimeter_m": self.hatch_trim_perimeter_m,
            "gross_lining_area_m2": self.gross_lining_area_m2,
            "net_lining_area_m2": self.net_lining_area_m2,
            "resolved_pitch_degrees": self.resolved_pitch_degrees,
            "evidence_ids": list(self.evidence_ids),
            "schema_version": self.schema_version,
            "shadow_only": self.shadow_only,
            "commercial_projection_allowed": self.commercial_projection_allowed,
            "takeoff_eligible": self.takeoff_eligible,
        }


def _blocked_receipt(
    footprint: object,
    profile_kind: CeilingProfileKind,
    status: EvidenceResolutionStatus,
    reason: str,
) -> FeatureRakedCeilingMeasurementReceipt:
    sid = str(getattr(footprint, "physical_ceiling_surface_id", "") or "")
    doc = str(getattr(footprint, "document_id", "") or "")
    rev = str(getattr(footprint, "revision_id", "") or "")
    sha = str(getattr(footprint, "source_sha256", "") or "")
    page = str(getattr(footprint, "page_id", "") or "")
    vp = str(getattr(footprint, "viewport_id", "") or "")
    rid = stable_contract_id(
        "ceiling_measurement_shadow_blocked",
        (sid, profile_kind.value, status.value, reason, doc, rev, sha, page, vp),
        digest_chars=24,
    )
    return FeatureRakedCeilingMeasurementReceipt(
        receipt_id=rid,
        physical_ceiling_surface_id=sid,
        profile_kind=profile_kind,
        status=status,
        reason_codes=(reason,),
        document_id=doc,
        revision_id=rev,
        source_sha256=sha,
        page_id=page,
        viewport_id=vp,
        plan_area_m2=None,
        horizontal_plane_area_m2=None,
        vertical_fascia_area_m2=None,
        hatch_deduction_area_m2=None,
        hatch_trim_perimeter_m=None,
        gross_lining_area_m2=None,
        net_lining_area_m2=None,
        resolved_pitch_degrees=None,
        evidence_ids=(),
        _seal=_CEILING_RECEIPT_SEAL,
    )


def _validate_footprint(footprint: object) -> tuple[Polygon | None, str | None]:
    if type(footprint) is not CorroboratedCeilingFootprint:
        return None, "untrusted_ceiling_footprint"
    if (
        not _valid_str(footprint.physical_ceiling_surface_id)
        or not _valid_str(footprint.document_id)
        or not _valid_str(footprint.revision_id)
        or not _valid_sha256(footprint.source_sha256)
        or not _valid_str(footprint.page_id)
        or not _valid_str(footprint.viewport_id)
        or not _valid_evidence_ids(footprint.footprint_evidence_ids)
    ):
        return None, "ceiling_footprint_lineage_invalid"
    if footprint.flat_height_mm is not None and _finite_number(footprint.flat_height_mm, positive=True) is None:
        return None, "ceiling_flat_height_invalid"
    poly = _validated_metric_polygon(footprint.metric_vertices_mm)
    if poly is None:
        return None, "ceiling_footprint_polygon_invalid"
    return poly, None


def _validate_hatches(
    host_poly: Polygon,
    hatches: Sequence[CeilingAccessHatchSpec],
) -> tuple[float, float, tuple[str, ...], str | None]:
    if not hatches:
        return 0.0, 0.0, (), None
    seen_ids: set[str] = set()
    polys: list[Polygon] = []
    ev_ids: list[str] = []
    total_area_mm2 = 0.0
    total_perim_mm = 0.0
    for h in sorted(hatches, key=lambda x: str(getattr(x, "hatch_id", ""))):
        if type(h) is not CeilingAccessHatchSpec or not _valid_str(h.hatch_id):
            return 0.0, 0.0, (), "untrusted_ceiling_access_hatch"
        if h.hatch_id in seen_ids:
            return 0.0, 0.0, (), "duplicate_ceiling_access_hatch_id"
        seen_ids.add(h.hatch_id)
        if not _valid_evidence_ids(h.evidence_ids):
            return 0.0, 0.0, (), "ceiling_access_hatch_evidence_missing"
        poly = _validated_metric_polygon(h.opening_vertices_mm)
        if poly is None:
            return 0.0, 0.0, (), "ceiling_access_hatch_polygon_invalid"
        if not host_poly.covers(poly) or poly.equals(host_poly):
            return 0.0, 0.0, (), "ceiling_access_hatch_outside_host_ceiling"
        if any(poly.intersection(other).area > 1e-6 for other in polys):
            return 0.0, 0.0, (), "overlapping_ceiling_access_hatches"
        polys.append(poly)
        total_area_mm2 += poly.area
        total_perim_mm += poly.length
        ev_ids.extend(h.evidence_ids)
    return total_area_mm2 / 1e6, total_perim_mm / 1000.0, tuple(sorted(set(ev_ids))), None


def measure_source_ceiling_shadow(
    *,
    footprint: CorroboratedCeilingFootprint,
    profile_kind: CeilingProfileKind,
    pitch: DocumentedCeilingPitchSpec | None = None,
    bulkheads: Sequence[BulkheadZoneSpec] = (),
    coffers: Sequence[CofferRecessSpec] = (),
    access_hatches: Sequence[CeilingAccessHatchSpec] = (),
) -> FeatureRakedCeilingMeasurementReceipt:
    """Measure a flat, raked, bulkhead-stepped, or coffered ceiling in shadow mode."""
    if type(profile_kind) is not CeilingProfileKind:
        raise TypeError("profile_kind must be CeilingProfileKind")

    host_poly, fp_err = _validate_footprint(footprint)
    if fp_err is not None or host_poly is None:
        return _blocked_receipt(footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED, fp_err or "ceiling_footprint_invalid")

    plan_area_m2 = host_poly.area / 1e6
    hatch_area_m2, hatch_perim_m, hatch_eids, hatch_err = _validate_hatches(host_poly, access_hatches)
    if hatch_err is not None:
        status = EvidenceResolutionStatus.CONFLICT if "overlap" in hatch_err or "duplicate" in hatch_err else EvidenceResolutionStatus.ABSTAINED
        return _blocked_receipt(footprint, profile_kind, status, hatch_err)

    all_evidence = set(footprint.footprint_evidence_ids) | set(hatch_eids)
    resolved_pitch_deg: float | None = None
    vertical_fascia_m2 = 0.0
    horizontal_plane_m2 = plan_area_m2

    if profile_kind is CeilingProfileKind.FLAT:
        if pitch is not None or bulkheads or coffers:
            return _blocked_receipt(
                footprint, profile_kind, EvidenceResolutionStatus.CONFLICT,
                "flat_ceiling_cannot_carry_raked_or_feature_specs",
            )
        gross_m2 = plan_area_m2

    elif profile_kind is CeilingProfileKind.RAKED:
        if bulkheads or coffers:
            return _blocked_receipt(
                footprint, profile_kind, EvidenceResolutionStatus.CONFLICT,
                "raked_ceiling_feature_composition_requires_separate_planes",
            )
        if type(pitch) is not DocumentedCeilingPitchSpec:
            return _blocked_receipt(
                footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                "documented_raked_pitch_required",
            )
        if (
            pitch.physical_ceiling_surface_id != footprint.physical_ceiling_surface_id
            or pitch.document_id != footprint.document_id
            or pitch.revision_id != footprint.revision_id
            or pitch.source_sha256.lower() != footprint.source_sha256.lower()
            or not _valid_str(pitch.page_id)
            or not _valid_evidence_ids(pitch.pitch_evidence_ids)
        ):
            return _blocked_receipt(
                footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                "raked_pitch_lineage_mismatch",
            )
        if pitch.page_id != footprint.page_id:
            link = pitch.cross_sheet_binding
            if (
                type(link) is not CrossSheetPitchBinding
                or not _valid_str(link.binding_id)
                or link.document_id != footprint.document_id
                or link.revision_id != footprint.revision_id
                or link.source_sha256.lower() != footprint.source_sha256.lower()
                or link.ceiling_page_id != footprint.page_id
                or link.pitch_source_page_id != pitch.page_id
                or link.physical_ceiling_surface_id != footprint.physical_ceiling_surface_id
                or not _valid_evidence_ids(link.correspondence_evidence_ids)
            ):
                return _blocked_receipt(
                    footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                    "cross_sheet_pitch_correspondence_unproven",
                )
            all_evidence.update(link.correspondence_evidence_ids)

        given_deg = _finite_number(pitch.slope_degrees) if pitch.slope_degrees is not None else None
        if pitch.slope_degrees is not None and (given_deg is None or given_deg <= 0.0 or given_deg >= 90.0):
            return _blocked_receipt(
                footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                "raked_pitch_outside_physical_domain",
            )
        if (pitch.rise_mm is None) != (pitch.run_mm is None):
            return _blocked_receipt(
                footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                "raked_pitch_rise_run_incomplete",
            )
        derived_deg: float | None = None
        if pitch.rise_mm is not None:
            rise = _finite_number(pitch.rise_mm, positive=True)
            run = _finite_number(pitch.run_mm, positive=True)
            if rise is None or run is None:
                return _blocked_receipt(
                    footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                    "raked_pitch_rise_run_invalid",
                )
            derived_deg = math.degrees(math.atan2(rise, run))
        if given_deg is None and derived_deg is None:
            return _blocked_receipt(
                footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                "raked_pitch_value_missing",
            )
        if given_deg is not None and derived_deg is not None:
            if not math.isclose(given_deg, derived_deg, rel_tol=1e-6, abs_tol=1e-6):
                return _blocked_receipt(
                    footprint, profile_kind, EvidenceResolutionStatus.CONFLICT,
                    "competing_raked_pitch_angle_and_rise_run",
                )
        resolved_pitch_deg = given_deg if given_deg is not None else derived_deg
        assert resolved_pitch_deg is not None
        cos_theta = math.cos(math.radians(resolved_pitch_deg))
        if not math.isfinite(cos_theta) or cos_theta <= 0.0:
            return _blocked_receipt(
                footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                "raked_pitch_outside_physical_domain",
            )
        gross_m2 = plan_area_m2 / cos_theta
        all_evidence.update(pitch.pitch_evidence_ids)

    elif profile_kind is CeilingProfileKind.BULKHEAD_STEPPED:
        if pitch is not None or coffers or not bulkheads:
            return _blocked_receipt(
                footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                "bulkhead_stepped_ceiling_specs_required",
            )
        seen_bh: set[str] = set()
        bh_polys: list[Polygon] = []
        fascia_mm2 = 0.0
        for bh in sorted(bulkheads, key=lambda x: str(getattr(x, "bulkhead_id", ""))):
            if type(bh) is not BulkheadZoneSpec or not _valid_str(bh.bulkhead_id):
                return _blocked_receipt(
                    footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                    "untrusted_bulkhead_zone_spec",
                )
            if bh.bulkhead_id in seen_bh:
                return _blocked_receipt(
                    footprint, profile_kind, EvidenceResolutionStatus.CONFLICT,
                    "duplicate_bulkhead_zone_id",
                )
            seen_bh.add(bh.bulkhead_id)
            if not _valid_evidence_ids(bh.evidence_ids):
                return _blocked_receipt(
                    footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                    "bulkhead_zone_evidence_missing",
                )
            hi = _finite_number(bh.high_level_mm, positive=True)
            lo = _finite_number(bh.low_level_mm, positive=True)
            step_len = _finite_number(bh.exposed_step_length_mm, positive=True)
            if hi is None or lo is None or step_len is None or hi <= lo:
                return _blocked_receipt(
                    footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                    "bulkhead_step_elevation_or_length_invalid",
                )
            bpoly = _validated_metric_polygon(bh.soffit_vertices_mm)
            if bpoly is None or not host_poly.covers(bpoly) or bpoly.equals(host_poly):
                return _blocked_receipt(
                    footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                    "bulkhead_zone_outside_host_ceiling",
                )
            if step_len > bpoly.length + 1e-6:
                return _blocked_receipt(
                    footprint, profile_kind, EvidenceResolutionStatus.CONFLICT,
                    "bulkhead_exposed_step_exceeds_zone_perimeter",
                )
            if any(bpoly.intersection(other).area > 1e-6 for other in bh_polys):
                return _blocked_receipt(
                    footprint, profile_kind, EvidenceResolutionStatus.CONFLICT,
                    "overlapping_bulkhead_zones",
                )
            bh_polys.append(bpoly)
            fascia_mm2 += step_len * (hi - lo)
            all_evidence.update(bh.evidence_ids)
        vertical_fascia_m2 = fascia_mm2 / 1e6
        gross_m2 = plan_area_m2 + vertical_fascia_m2

    else:  # CeilingProfileKind.COFFERED
        if pitch is not None or bulkheads or not coffers:
            return _blocked_receipt(
                footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                "coffered_ceiling_specs_required",
            )
        seen_cf: set[str] = set()
        cf_polys: list[Polygon] = []
        fascia_mm2 = 0.0
        for cf in sorted(coffers, key=lambda x: str(getattr(x, "coffer_id", ""))):
            if type(cf) is not CofferRecessSpec or not _valid_str(cf.coffer_id):
                return _blocked_receipt(
                    footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                    "untrusted_coffer_recess_spec",
                )
            if cf.coffer_id in seen_cf:
                return _blocked_receipt(
                    footprint, profile_kind, EvidenceResolutionStatus.CONFLICT,
                    "duplicate_coffer_recess_id",
                )
            seen_cf.add(cf.coffer_id)
            if not _valid_evidence_ids(cf.evidence_ids):
                return _blocked_receipt(
                    footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                    "coffer_recess_evidence_missing",
                )
            depth = _finite_number(cf.recess_depth_mm, positive=True)
            if depth is None:
                return _blocked_receipt(
                    footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                    "coffer_recess_depth_invalid",
                )
            cpoly = _validated_metric_polygon(cf.recess_vertices_mm)
            if cpoly is None or not host_poly.contains(cpoly) or host_poly.boundary.intersects(cpoly):
                return _blocked_receipt(
                    footprint, profile_kind, EvidenceResolutionStatus.ABSTAINED,
                    "coffer_recess_not_strictly_inside_host_ceiling",
                )
            if any(cpoly.intersection(other).area > 1e-6 for other in cf_polys):
                return _blocked_receipt(
                    footprint, profile_kind, EvidenceResolutionStatus.CONFLICT,
                    "overlapping_coffer_recesses",
                )
            cf_polys.append(cpoly)
            fascia_mm2 += cpoly.length * depth
            all_evidence.update(cf.evidence_ids)
        vertical_fascia_m2 = fascia_mm2 / 1e6
        gross_m2 = plan_area_m2 + vertical_fascia_m2

    net_m2 = gross_m2 - hatch_area_m2
    if not math.isfinite(net_m2) or net_m2 <= 0.0:
        return _blocked_receipt(
            footprint, profile_kind, EvidenceResolutionStatus.CONFLICT,
            "net_ceiling_lining_area_non_positive",
        )

    sorted_evidence = tuple(sorted(all_evidence))
    receipt_id = stable_contract_id(
        "feature_raked_ceiling_shadow",
        {
            "surface_id": footprint.physical_ceiling_surface_id,
            "profile": profile_kind.value,
            "document_id": footprint.document_id,
            "revision_id": footprint.revision_id,
            "source_sha256": footprint.source_sha256.lower(),
            "page_id": footprint.page_id,
            "viewport_id": footprint.viewport_id,
            "gross_m2": round(gross_m2, 6),
            "net_m2": round(net_m2, 6),
            "evidence_ids": sorted_evidence,
        },
        digest_chars=24,
    )
    return FeatureRakedCeilingMeasurementReceipt(
        receipt_id=receipt_id,
        physical_ceiling_surface_id=footprint.physical_ceiling_surface_id,
        profile_kind=profile_kind,
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=(f"tc05_{profile_kind.value}_ceiling_shadow_measured",),
        document_id=footprint.document_id,
        revision_id=footprint.revision_id,
        source_sha256=footprint.source_sha256.lower(),
        page_id=footprint.page_id,
        viewport_id=footprint.viewport_id,
        plan_area_m2=round(plan_area_m2, 6),
        horizontal_plane_area_m2=round(horizontal_plane_m2, 6),
        vertical_fascia_area_m2=round(vertical_fascia_m2, 6),
        hatch_deduction_area_m2=round(hatch_area_m2, 6),
        hatch_trim_perimeter_m=round(hatch_perim_m, 6),
        gross_lining_area_m2=round(gross_m2, 6),
        net_lining_area_m2=round(net_m2, 6),
        resolved_pitch_degrees=None if resolved_pitch_deg is None else round(resolved_pitch_deg, 6),
        evidence_ids=sorted_evidence,
        _seal=_CEILING_RECEIPT_SEAL,
    )


__all__ = [
    "BulkheadZoneSpec",
    "CeilingAccessHatchSpec",
    "CeilingProfileKind",
    "CofferRecessSpec",
    "CorroboratedCeilingFootprint",
    "CrossSheetPitchBinding",
    "DocumentedCeilingPitchSpec",
    "FeatureRakedCeilingMeasurementReceipt",
    "SCHEMA_VERSION",
    "measure_source_ceiling_shadow",
]
