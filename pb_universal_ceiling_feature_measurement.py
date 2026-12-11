"""Universal bulkhead, coffer, soffit, skylight, and access-hatch measurement & deduplication (AG32 / TC05).

Zero job-specific identifiers, room names, page numbers, coordinates, or benchmark values.
Computes source-backed horizontal, vertical fascia/recess/shaft lining areas (`m²`), and
access-hatch counts (`ea`) while enforcing exact host-ceiling horizontal deduplication so
zero horizontal area is double-counted.

Producer-sealed (`commercial_projection_allowed=False`, `takeoff_eligible=False`).
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
from typing import Any, Mapping, Sequence, Tuple

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "1.0.0"
_FEATURE_SEAL = object()


class CeilingFeatureKind(str, Enum):
    BULKHEAD = "BULKHEAD"
    COFFER = "COFFER"
    SOFFIT = "SOFFIT"
    SKYLIGHT = "SKYLIGHT"
    ACCESS_HATCH = "ACCESS_HATCH"


def _valid_token(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _valid_sha256(value: object) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(ch in "0123456789abcdefABCDEF" for ch in value)
    )


def _valid_nonneg(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(float(value)) and float(value) >= 0.0


def _valid_pos(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(float(value)) and float(value) > 0.0


@dataclass(frozen=True)
class CeilingFeatureSpec:
    feature_id: str
    kind: CeilingFeatureKind
    horizontal_area_m2: float
    exposed_perimeter_m: float = 0.0
    vertical_drop_or_depth_m: float = 0.0
    deduct_from_host_ceiling: bool = True
    evidence_ids: Tuple[str, ...] = ()


@dataclass(frozen=True)
class MeasuredCeilingFeature:
    feature_id: str
    kind: CeilingFeatureKind
    horizontal_lining_m2: float
    vertical_fascia_or_shaft_m2: float
    host_deduction_m2: float
    item_count_ea: int

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "feature_id": self.feature_id,
            "kind": self.kind.value,
            "horizontal_lining_m2": self.horizontal_lining_m2,
            "vertical_fascia_or_shaft_m2": self.vertical_fascia_or_shaft_m2,
            "host_deduction_m2": self.host_deduction_m2,
            "item_count_ea": self.item_count_ea,
        }


@dataclass(frozen=True)
class CeilingFeatureCompositionReceipt:
    receipt_id: str
    host_ceiling_id: str
    source_sha256: str
    revision_id: str
    status: EvidenceResolutionStatus
    reason_code: str
    host_gross_area_m2: float
    host_deducted_area_m2: float
    host_net_area_m2: float
    total_feature_horizontal_m2: float
    total_vertical_fascia_and_shaft_m2: float
    total_access_hatch_count: int
    features: Tuple[MeasuredCeilingFeature, ...] = ()
    schema_version: str = SCHEMA_VERSION
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _FEATURE_SEAL:
            raise TypeError("CeilingFeatureCompositionReceipt is producer-owned")


def measure_and_deduplicate_ceiling_features(
    *,
    host_ceiling_id: str,
    source_sha256: str,
    revision_id: str,
    host_gross_area_m2: float,
    features: Sequence[CeilingFeatureSpec],
) -> CeilingFeatureCompositionReceipt:
    """Measure bulkheads, coffers, soffits, skylights, and access hatches with exact host deduplication."""
    def _abstain(reason: str) -> CeilingFeatureCompositionReceipt:
        rid = stable_contract_id(
            "ceiling_feature_comp",
            {"host": str(host_ceiling_id), "sha": str(source_sha256).lower(), "reason": reason},
            digest_chars=24,
        )
        return CeilingFeatureCompositionReceipt(
            receipt_id=rid,
            host_ceiling_id=str(host_ceiling_id or ""),
            source_sha256=str(source_sha256 or "").lower(),
            revision_id=str(revision_id or ""),
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_code=reason,
            host_gross_area_m2=0.0,
            host_deducted_area_m2=0.0,
            host_net_area_m2=0.0,
            total_feature_horizontal_m2=0.0,
            total_vertical_fascia_and_shaft_m2=0.0,
            total_access_hatch_count=0,
            _seal=_FEATURE_SEAL,
        )

    if not _valid_token(host_ceiling_id) or not _valid_sha256(source_sha256) or not _valid_token(revision_id):
        return _abstain("invalid_host_ceiling_lineage")
    if not _valid_pos(host_gross_area_m2):
        return _abstain("invalid_host_gross_area_m2")

    gross = float(host_gross_area_m2)
    measured: list[MeasuredCeilingFeature] = []
    seen_ids: set[str] = set()
    total_deduct = 0.0
    total_feat_horiz = 0.0
    total_vert = 0.0
    hatch_count = 0

    for feat in features:
        if (
            not isinstance(feat, CeilingFeatureSpec)
            or not _valid_token(feat.feature_id)
            or feat.feature_id in seen_ids
            or not isinstance(feat.kind, CeilingFeatureKind)
            or not _valid_nonneg(feat.horizontal_area_m2)
            or not _valid_nonneg(feat.exposed_perimeter_m)
            or not _valid_nonneg(feat.vertical_drop_or_depth_m)
            or type(feat.deduct_from_host_ceiling) is not bool
        ):
            return _abstain("invalid_or_duplicate_ceiling_feature_spec")
        seen_ids.add(feat.feature_id)

        horiz_in = float(feat.horizontal_area_m2)
        vert = float(feat.exposed_perimeter_m) * float(feat.vertical_drop_or_depth_m)

        if feat.kind in (CeilingFeatureKind.BULKHEAD, CeilingFeatureKind.COFFER):
            # Horizontal lining is the bulkhead soffit or coffer inset; vertical is drop fascia / recess wall
            horiz_lining = horiz_in
            deduct = horiz_in if feat.deduct_from_host_ceiling else 0.0
            ea = 0
        elif feat.kind == CeilingFeatureKind.SOFFIT:
            # Exterior/independent soffit: does not deduct from an interior host unless explicitly requested
            horiz_lining = horiz_in
            deduct = horiz_in if feat.deduct_from_host_ceiling else 0.0
            ea = 0
        elif feat.kind == CeilingFeatureKind.SKYLIGHT:
            # Skylight is a void in the host ceiling + vertical shaft lining (zero horizontal ceiling lining)
            horiz_lining = 0.0
            deduct = horiz_in if feat.deduct_from_host_ceiling else 0.0
            ea = 1
        else:  # ACCESS_HATCH
            horiz_lining = 0.0
            deduct = horiz_in if feat.deduct_from_host_ceiling else 0.0
            ea = 1
            hatch_count += 1

        total_deduct += deduct
        total_feat_horiz += horiz_lining
        total_vert += vert
        measured.append(
            MeasuredCeilingFeature(
                feature_id=feat.feature_id,
                kind=feat.kind,
                horizontal_lining_m2=round(horiz_lining, 6),
                vertical_fascia_or_shaft_m2=round(vert, 6),
                host_deduction_m2=round(deduct, 6),
                item_count_ea=ea,
            )
        )

    if total_deduct > gross + 1e-6:
        return _abstain("feature_deductions_exceed_host_ceiling_area")

    host_net = max(0.0, gross - total_deduct)
    measured_sorted = tuple(sorted(measured, key=lambda m: m.feature_id))
    rid = stable_contract_id(
        "ceiling_feature_comp",
        {
            "host": host_ceiling_id,
            "sha": source_sha256.lower(),
            "rev": revision_id,
            "gross": round(gross, 6),
            "features": [(m.feature_id, m.kind.value, m.host_deduction_m2, m.vertical_fascia_or_shaft_m2) for m in measured_sorted],
        },
        digest_chars=24,
    )
    return CeilingFeatureCompositionReceipt(
        receipt_id=rid,
        host_ceiling_id=host_ceiling_id,
        source_sha256=source_sha256.lower(),
        revision_id=revision_id,
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_code="ceiling_features_measured_and_deduplicated",
        host_gross_area_m2=round(gross, 6),
        host_deducted_area_m2=round(total_deduct, 6),
        host_net_area_m2=round(host_net, 6),
        total_feature_horizontal_m2=round(total_feat_horiz, 6),
        total_vertical_fascia_and_shaft_m2=round(total_vert, 6),
        total_access_hatch_count=hatch_count,
        features=measured_sorted,
        commercial_projection_allowed=False,
        takeoff_eligible=False,
        _seal=_FEATURE_SEAL,
    )
