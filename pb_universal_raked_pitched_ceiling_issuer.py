"""Universal documented raked & pitched ceiling measurement issuer (AG31 / TC05 / AG03).

Zero job-specific identifiers, room names, page numbers, coordinates, or benchmark values.
Converts an authenticated horizontal ceiling plan area (`m²`) into true sloped ceiling
surface area (`A_sloped = A_plan / cos(theta)`) from corroborated pitch witnesses:
- angle in degrees (`0 < pitch_deg <= 75`),
- `rise:run` or `1:N` slope ratio,
- documented ridge-to-eave height delta (`delta_height_mm` over `horizontal_run_mm`).

Explicitly separates `horizontal_plan_area_m2` from `sloped_surface_area_m2`, fails
closed on conflicting witnesses (>0.5 deg disagreement) or missing pitch proof,
and emits producer-sealed receipts (`commercial_projection_allowed=False`).
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Sequence, Tuple

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "1.0.0"
_RAKED_SEAL = object()


def _valid_token(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _valid_sha256(value: object) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(ch in "0123456789abcdefABCDEF" for ch in value)
    )


def _valid_pos_num(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(float(value)) and float(value) > 0.0


@dataclass(frozen=True)
class PitchSourceWitness:
    """One documented pitch witness from a section, elevation, or RCP callout."""

    witness_id: str
    source_sheet_id: str
    source_sha256: str
    revision_id: str
    pitch_deg: float | None = None
    rise_mm: float | None = None
    run_mm: float | None = None

    def resolved_angle_deg(self) -> float | None:
        if self.pitch_deg is not None:
            if not _valid_pos_num(self.pitch_deg) or float(self.pitch_deg) > 75.0:
                return None
            return float(self.pitch_deg)
        if self.rise_mm is not None and self.run_mm is not None:
            if not _valid_pos_num(self.rise_mm) or not _valid_pos_num(self.run_mm):
                return None
            deg = math.degrees(math.atan2(float(self.rise_mm), float(self.run_mm)))
            if deg <= 0.0 or deg > 75.0:
                return None
            return deg
        return None


@dataclass(frozen=True)
class RakedCeilingMeasurementReceipt:
    receipt_id: str
    ceiling_id: str
    source_sha256: str
    revision_id: str
    status: EvidenceResolutionStatus
    reason_code: str
    horizontal_plan_area_m2: float | None = None
    resolved_pitch_deg: float | None = None
    slope_factor: float | None = None
    sloped_surface_area_m2: float | None = None
    witness_ids: Tuple[str, ...] = ()
    schema_version: str = SCHEMA_VERSION
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _RAKED_SEAL:
            raise TypeError("RakedCeilingMeasurementReceipt is producer-owned")

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "ceiling_id": self.ceiling_id,
            "source_sha256": self.source_sha256,
            "revision_id": self.revision_id,
            "status": self.status.value,
            "reason_code": self.reason_code,
            "horizontal_plan_area_m2": self.horizontal_plan_area_m2,
            "resolved_pitch_deg": self.resolved_pitch_deg,
            "slope_factor": self.slope_factor,
            "sloped_surface_area_m2": self.sloped_surface_area_m2,
            "witness_ids": list(self.witness_ids),
            "schema_version": self.schema_version,
            "commercial_projection_allowed": self.commercial_projection_allowed,
            "takeoff_eligible": self.takeoff_eligible,
        }


def measure_documented_raked_ceiling(
    *,
    ceiling_id: str,
    source_sha256: str,
    revision_id: str,
    horizontal_plan_area_m2: float,
    pitch_witnesses: Sequence[PitchSourceWitness],
    max_witness_disagreement_deg: float = 0.5,
) -> RakedCeilingMeasurementReceipt:
    """Compute true sloped ceiling surface area from documented pitch witnesses."""
    def _abstain(reason: str) -> RakedCeilingMeasurementReceipt:
        rid = stable_contract_id(
            "raked_ceiling_measure",
            {"cid": str(ceiling_id), "sha": str(source_sha256).lower(), "reason": reason},
            digest_chars=24,
        )
        return RakedCeilingMeasurementReceipt(
            receipt_id=rid,
            ceiling_id=str(ceiling_id or ""),
            source_sha256=str(source_sha256 or "").lower(),
            revision_id=str(revision_id or ""),
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_code=reason,
            _seal=_RAKED_SEAL,
        )

    if not _valid_token(ceiling_id) or not _valid_sha256(source_sha256) or not _valid_token(revision_id):
        return _abstain("invalid_ceiling_lineage")
    if not _valid_pos_num(horizontal_plan_area_m2):
        return _abstain("invalid_horizontal_plan_area_m2")
    if not pitch_witnesses:
        return _abstain("missing_documented_pitch_witness")

    sha = source_sha256.lower()
    angles: list[float] = []
    seen_ids: set[str] = set()
    for w in pitch_witnesses:
        if (
            not isinstance(w, PitchSourceWitness)
            or not _valid_token(w.witness_id)
            or w.witness_id in seen_ids
            or not _valid_token(w.source_sheet_id)
            or not _valid_sha256(w.source_sha256)
            or w.source_sha256.lower() != sha
            or w.revision_id != revision_id
        ):
            return _abstain("malformed_or_foreign_pitch_witness")
        deg = w.resolved_angle_deg()
        if deg is None:
            return _abstain("invalid_or_out_of_range_pitch_value")
        seen_ids.add(w.witness_id)
        angles.append(deg)

    if max(angles) - min(angles) > float(max_witness_disagreement_deg):
        return _abstain("conflicting_documented_pitch_witnesses")

    mean_deg = math.fsum(angles) / len(angles)
    slope_factor = 1.0 / math.cos(math.radians(mean_deg))
    plan_area = float(horizontal_plan_area_m2)
    sloped_area = plan_area * slope_factor

    used_ids = tuple(sorted(seen_ids))
    rid = stable_contract_id(
        "raked_ceiling_measure",
        {
            "cid": ceiling_id,
            "sha": sha,
            "rev": revision_id,
            "plan_m2": round(plan_area, 6),
            "deg": round(mean_deg, 4),
            "witnesses": used_ids,
        },
        digest_chars=24,
    )
    return RakedCeilingMeasurementReceipt(
        receipt_id=rid,
        ceiling_id=ceiling_id,
        source_sha256=sha,
        revision_id=revision_id,
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_code="documented_raked_ceiling_sloped_area_resolved",
        horizontal_plan_area_m2=round(plan_area, 6),
        resolved_pitch_deg=round(mean_deg, 4),
        slope_factor=round(slope_factor, 6),
        sloped_surface_area_m2=round(sloped_area, 6),
        witness_ids=used_ids,
        commercial_projection_allowed=False,
        takeoff_eligible=False,
        _seal=_RAKED_SEAL,
    )
