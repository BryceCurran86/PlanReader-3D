"""Universal local finish-patch vs room-exclusion hatch classifier (AG21 / H06 / H34).

Zero job-specific identifiers, room names, page numbers, coordinates, or benchmark values.
Distinguishes:
- ``WHOLE_ROOM_EXCLUSION``: legend/text-corroborated exclusion zone (e.g., non-scope
  area, cold room/freezer enclosure, service core) covering >= 90% of the room;
- ``PARTIAL_EXCLUSION_DEDUCTION``: corroborated exclusion zone (e.g., enclosed cold
  room, riser shaft, column void) covering < 90% of the room -> deducted from net area;
- ``LOCAL_FINISH_PATCH``: corroborated finish material zone (e.g., epoxy strip,
  slip-resistant apron, tiled wet-zone patch) -> retained as a local finish extent
  without excluding the host room;
- ``ABSTAINED``: uncorroborated hatch, conflicting legend/text roles, or invalid geometry.

Producer-sealed (`commercial_projection_allowed=False`, `takeoff_eligible=False`).
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
from typing import Any, Mapping, Sequence, Tuple

from shapely.geometry import Polygon
from shapely.ops import unary_union

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "1.0.0"
_CLASSIFIER_SEAL = object()

_EXCLUSION_KEYWORDS = (
    "cold room",
    "coldroom",
    "cool room",
    "coolroom",
    "freezer",
    "chiller",
    "excluded",
    "exclusion",
    "not in contract",
    "nic",
    "by others",
    "no work",
    "void",
    "riser",
    "service shaft",
    "plant enclosure",
)

_FINISH_PATCH_KEYWORDS = (
    "epoxy",
    "non-slip",
    "nonslip",
    "slip resistant",
    "ceramic tile",
    "porcelain tile",
    "vinyl",
    "carpet",
    "terrazzo",
    "polished concrete",
    "floor finish",
    "wet area",
    "coved",
)


class HatchZoneRole(str, Enum):
    WHOLE_ROOM_EXCLUSION = "WHOLE_ROOM_EXCLUSION"
    PARTIAL_EXCLUSION_DEDUCTION = "PARTIAL_EXCLUSION_DEDUCTION"
    LOCAL_FINISH_PATCH = "LOCAL_FINISH_PATCH"
    ABSTAINED = "ABSTAINED"


def _valid_token(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _valid_sha256(value: object) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(ch in "0123456789abcdefABCDEF" for ch in value)
    )


def _poly(pts: Sequence[Tuple[float, float]]) -> Polygon | None:
    if not isinstance(pts, (tuple, list)):
        return None
    seq = tuple(pts)
    if len(seq) >= 4 and seq[0] == seq[-1]:
        seq = seq[:-1]
    if len(seq) < 3:
        return None
    cleaned = []
    for p in seq:
        if not isinstance(p, (tuple, list)) or len(p) != 2:
            return None
        if any(type(v) not in (int, float) or not math.isfinite(float(v)) for v in p):
            return None
        cleaned.append((float(p[0]), float(p[1])))
    if len(set(cleaned)) < 3:
        return None
    g = Polygon(cleaned)
    if not g.is_valid or not g.exterior.is_simple or not math.isfinite(g.area) or g.area <= 0:
        return None
    return g


@dataclass(frozen=True)
class HatchedZoneCandidate:
    zone_id: str
    polygon_pdf_pts: Tuple[Tuple[float, float], ...]
    hatch_style: str  # e.g. "green_hatch", "diagonal_hatch", "cross_hatch", "solid_fill"
    corroborated_labels: Tuple[str, ...] = ()
    legend_role: str | None = None  # "exclusion" | "finish" | None
    perimeter_wall_enclosed: bool = False


@dataclass(frozen=True)
class ClassifiedHatchZone:
    zone_id: str
    role: HatchZoneRole
    reason_code: str
    overlap_area_pdf_pt2: float
    room_coverage_ratio: float
    deduct_from_room_net_area: bool

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "zone_id": self.zone_id,
            "role": self.role.value,
            "reason_code": self.reason_code,
            "overlap_area_pdf_pt2": self.overlap_area_pdf_pt2,
            "room_coverage_ratio": self.room_coverage_ratio,
            "deduct_from_room_net_area": self.deduct_from_room_net_area,
        }


@dataclass(frozen=True)
class RoomHatchExclusionReceipt:
    receipt_id: str
    room_id: str
    source_sha256: str
    revision_id: str
    status: EvidenceResolutionStatus
    reason_code: str
    room_excluded_entirely: bool
    room_gross_area_pdf_pt2: float
    deducted_exclusion_area_pdf_pt2: float
    room_net_area_pdf_pt2: float
    zones: Tuple[ClassifiedHatchZone, ...] = ()
    schema_version: str = SCHEMA_VERSION
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _CLASSIFIER_SEAL:
            raise TypeError("RoomHatchExclusionReceipt is producer-owned")

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "room_id": self.room_id,
            "source_sha256": self.source_sha256,
            "revision_id": self.revision_id,
            "status": self.status.value,
            "reason_code": self.reason_code,
            "room_excluded_entirely": self.room_excluded_entirely,
            "room_gross_area_pdf_pt2": self.room_gross_area_pdf_pt2,
            "deducted_exclusion_area_pdf_pt2": self.deducted_exclusion_area_pdf_pt2,
            "room_net_area_pdf_pt2": self.room_net_area_pdf_pt2,
            "zones": [z.to_dict() for z in self.zones],
            "schema_version": self.schema_version,
            "commercial_projection_allowed": self.commercial_projection_allowed,
            "takeoff_eligible": self.takeoff_eligible,
        }


def _classify_text_signals(labels: Sequence[str], legend_role: str | None) -> tuple[str | None, str]:
    text = " ".join(str(s).strip().lower() for s in labels if str(s).strip())
    has_excl_kw = any(kw in text for kw in _EXCLUSION_KEYWORDS)
    has_fin_kw = any(kw in text for kw in _FINISH_PATCH_KEYWORDS)

    if legend_role is not None:
        lr = legend_role.strip().lower()
        if lr not in ("exclusion", "finish"):
            return None, "invalid_legend_role"
        if lr == "exclusion" and has_fin_kw and not has_excl_kw:
            return None, "legend_exclusion_conflicts_with_finish_label"
        if lr == "finish" and has_excl_kw and not has_fin_kw:
            return None, "legend_finish_conflicts_with_exclusion_label"
        return lr, f"legend_{lr}_corroborated"

    if has_excl_kw and has_fin_kw:
        return None, "conflicting_exclusion_and_finish_labels"
    if has_excl_kw:
        return "exclusion", "text_exclusion_corroborated"
    if has_fin_kw:
        return "finish", "text_finish_patch_corroborated"
    return None, "uncorroborated_hatch_role"


def classify_room_hatch_exclusions(
    *,
    room_id: str,
    source_sha256: str,
    revision_id: str,
    room_polygon_pdf_pts: Sequence[Tuple[float, float]],
    hatched_zones: Sequence[HatchedZoneCandidate],
    whole_room_threshold: float = 0.90,
) -> RoomHatchExclusionReceipt:
    """Classify hatched zones overlapping one authenticated room polygon."""
    if not _valid_token(room_id) or not _valid_sha256(source_sha256) or not _valid_token(revision_id):
        rid = stable_contract_id("hatch_excl", {"room": str(room_id), "reason": "invalid_lineage"}, digest_chars=24)
        return RoomHatchExclusionReceipt(
            receipt_id=rid,
            room_id=str(room_id or ""),
            source_sha256=str(source_sha256 or "").lower(),
            revision_id=str(revision_id or ""),
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_code="invalid_room_lineage",
            room_excluded_entirely=False,
            room_gross_area_pdf_pt2=0.0,
            deducted_exclusion_area_pdf_pt2=0.0,
            room_net_area_pdf_pt2=0.0,
            _seal=_CLASSIFIER_SEAL,
        )

    room_poly = _poly(room_polygon_pdf_pts)
    if room_poly is None:
        rid = stable_contract_id("hatch_excl", {"room": room_id, "reason": "invalid_room_poly"}, digest_chars=24)
        return RoomHatchExclusionReceipt(
            receipt_id=rid,
            room_id=room_id,
            source_sha256=source_sha256.lower(),
            revision_id=revision_id,
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_code="invalid_room_polygon",
            room_excluded_entirely=False,
            room_gross_area_pdf_pt2=0.0,
            deducted_exclusion_area_pdf_pt2=0.0,
            room_net_area_pdf_pt2=0.0,
            _seal=_CLASSIFIER_SEAL,
        )

    classified: list[ClassifiedHatchZone] = []
    deducted_geoms: list[Any] = []
    seen_ids: set[str] = set()
    any_abstained = False
    whole_excluded = False

    for zone in hatched_zones:
        if not isinstance(zone, HatchedZoneCandidate) or not _valid_token(zone.zone_id) or zone.zone_id in seen_ids:
            any_abstained = True
            classified.append(
                ClassifiedHatchZone(
                    zone_id=getattr(zone, "zone_id", "") or "invalid",
                    role=HatchZoneRole.ABSTAINED,
                    reason_code="invalid_or_duplicate_zone",
                    overlap_area_pdf_pt2=0.0,
                    room_coverage_ratio=0.0,
                    deduct_from_room_net_area=False,
                )
            )
            continue
        seen_ids.add(zone.zone_id)
        zpoly = _poly(zone.polygon_pdf_pts)
        if zpoly is None:
            any_abstained = True
            classified.append(
                ClassifiedHatchZone(
                    zone_id=zone.zone_id,
                    role=HatchZoneRole.ABSTAINED,
                    reason_code="invalid_zone_polygon",
                    overlap_area_pdf_pt2=0.0,
                    room_coverage_ratio=0.0,
                    deduct_from_room_net_area=False,
                )
            )
            continue
        overlap = room_poly.intersection(zpoly)
        if overlap.is_empty or overlap.area <= 1e-6 * room_poly.area:
            continue
        cov = overlap.area / room_poly.area
        inferred_role, reason = _classify_text_signals(zone.corroborated_labels, zone.legend_role)
        if inferred_role is None:
            any_abstained = True
            classified.append(
                ClassifiedHatchZone(
                    zone_id=zone.zone_id,
                    role=HatchZoneRole.ABSTAINED,
                    reason_code=reason,
                    overlap_area_pdf_pt2=round(overlap.area, 6),
                    room_coverage_ratio=round(cov, 6),
                    deduct_from_room_net_area=False,
                )
            )
            continue
        if inferred_role == "exclusion":
            if cov >= float(whole_room_threshold):
                whole_excluded = True
                role = HatchZoneRole.WHOLE_ROOM_EXCLUSION
            else:
                role = HatchZoneRole.PARTIAL_EXCLUSION_DEDUCTION
            deducted_geoms.append(overlap)
            classified.append(
                ClassifiedHatchZone(
                    zone_id=zone.zone_id,
                    role=role,
                    reason_code=reason,
                    overlap_area_pdf_pt2=round(overlap.area, 6),
                    room_coverage_ratio=round(cov, 6),
                    deduct_from_room_net_area=True,
                )
            )
        else:
            # Legitimate local finish patch (e.g., epoxy wet-zone strip) — NEVER excludes the room
            classified.append(
                ClassifiedHatchZone(
                    zone_id=zone.zone_id,
                    role=HatchZoneRole.LOCAL_FINISH_PATCH,
                    reason_code=reason,
                    overlap_area_pdf_pt2=round(overlap.area, 6),
                    room_coverage_ratio=round(cov, 6),
                    deduct_from_room_net_area=False,
                )
            )

    deducted_area = unary_union(deducted_geoms).area if deducted_geoms else 0.0
    if deducted_area >= float(whole_room_threshold) * room_poly.area:
        whole_excluded = True
    net_area = 0.0 if whole_excluded else max(0.0, room_poly.area - deducted_area)

    status = EvidenceResolutionStatus.ABSTAINED if any_abstained else EvidenceResolutionStatus.CANDIDATE
    reason_code = (
        "uncorroborated_or_conflicting_hatch_zone_present"
        if any_abstained
        else ("room_excluded_by_corroborated_exclusion_hatch" if whole_excluded else "room_hatch_exclusions_resolved")
    )
    rid = stable_contract_id(
        "hatch_excl",
        {
            "room": room_id,
            "sha": source_sha256.lower(),
            "rev": revision_id,
            "status": status.value,
            "zones": [(z.zone_id, z.role.value, z.overlap_area_pdf_pt2) for z in classified],
        },
        digest_chars=24,
    )
    return RoomHatchExclusionReceipt(
        receipt_id=rid,
        room_id=room_id,
        source_sha256=source_sha256.lower(),
        revision_id=revision_id,
        status=status,
        reason_code=reason_code,
        room_excluded_entirely=whole_excluded,
        room_gross_area_pdf_pt2=round(room_poly.area, 6),
        deducted_exclusion_area_pdf_pt2=round(deducted_area, 6),
        room_net_area_pdf_pt2=round(net_area, 6),
        zones=tuple(classified),
        commercial_projection_allowed=False,
        takeoff_eligible=False,
        _seal=_CLASSIFIER_SEAL,
    )
