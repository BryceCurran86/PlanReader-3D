"""Acacia cross-sheet figured-scale calibration & regional finish admission gate (AG28 / H15).

Consumes an independently verified ``AcaciaOriginalPackage`` and enforces the two
independent production admission gates required before Acacia floor/ceiling quantities
can move beyond review-only:
1. Cross-sheet figured-scale calibration: independent X and Y figured dimension spans
   matching drawn PDF spans within 1% (title-block-only `1:100`/`1:50` NEVER suffices).
2. Regional finish-specification binding: companion specification naming Acacia House
   and exclusively the same region (`Sydney`, `Melbourne`, or `Brisbane`) with zero
   conflicting finish definitions.

``frozen120_score_authorized`` ALWAYS remains ``False``. Producer-sealed.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import math
import re
from typing import Any, Mapping, Sequence, Tuple

from pb_migration_contracts import stable_contract_id
from tools.pb_gpt1_acacia_source_packet import (
    ACACIA_ORIGINAL_SHA256,
    AcaciaOriginalPackage,
)

SCHEMA_VERSION = "1.0.0"
_ACACIA_GATE_SEAL = object()
MM_PER_PT_FULL_SCALE = 25.4 / 72.0


def _valid_token(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _valid_pos(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(float(value)) and float(value) > 0.0


@dataclass(frozen=True)
class AcaciaCrossSheetScaleWitness:
    witness_id: str
    sheet_title: str  # e.g. "Floor Plan", "Setout Plan", "Section"
    axis: str  # "x" | "y"
    drawn_span_pt: float
    figured_span_mm: float
    declared_scale_denominator: float = 100.0


@dataclass(frozen=True)
class AcaciaProductionAdmissionReceipt:
    receipt_id: str
    status: str  # "PRODUCTION_FLOOR_CEILING_ADMITTED" | "REVIEW_ONLY_BLOCKED" | "ABSTAINED"
    reason_codes: Tuple[str, ...]
    region: str | None
    drawing_source_sha256: str
    calibrated_mm_per_pt: float | None = None
    scale_calibrated: bool = False
    regional_finish_spec_bound: bool = False
    commercial_quantities_authorized: bool = False
    frozen120_score_authorized: bool = False
    schema_version: str = SCHEMA_VERSION
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _ACACIA_GATE_SEAL:
            raise TypeError("AcaciaProductionAdmissionReceipt is producer-owned")

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "status": self.status,
            "reason_codes": list(self.reason_codes),
            "region": self.region,
            "drawing_source_sha256": self.drawing_source_sha256,
            "calibrated_mm_per_pt": self.calibrated_mm_per_pt,
            "scale_calibrated": self.scale_calibrated,
            "regional_finish_spec_bound": self.regional_finish_spec_bound,
            "commercial_quantities_authorized": self.commercial_quantities_authorized,
            "frozen120_score_authorized": self.frozen120_score_authorized,
            "schema_version": self.schema_version,
        }


def _check_regional_spec_text(spec_bytes: bytes | None, region: str) -> tuple[bool, str]:
    if not isinstance(spec_bytes, bytes) or not spec_bytes:
        return False, "companion_finish_specification_missing"
    try:
        text = spec_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return False, "companion_finish_specification_unreadable"
    lower = text.lower()
    if "acacia house" not in lower:
        return False, "companion_spec_missing_project_identity"
    present = [
        r for r in ACACIA_ORIGINAL_SHA256
        if re.search(rf"\b{re.escape(r.lower())}\b", lower)
    ]
    if region not in present or len(present) != 1:
        return False, "companion_spec_region_mismatch_or_ambiguous"
    if not any(tok in lower for tok in ("floor", "ceiling", "tile", "plasterboard", "finish")):
        return False, "companion_spec_missing_finish_definitions"
    return True, "regional_finish_spec_bound"


def evaluate_acacia_production_admission(
    package: AcaciaOriginalPackage,
    *,
    scale_witnesses: Sequence[AcaciaCrossSheetScaleWitness] = (),
    companion_spec_bytes: bytes | None = None,
) -> AcaciaProductionAdmissionReceipt:
    """Evaluate whether an Acacia regional package satisfies both metric and finish admission gates."""
    if not isinstance(package, AcaciaOriginalPackage):
        rid = stable_contract_id("acacia_gate", {"reason": "invalid_pkg"}, digest_chars=24)
        return AcaciaProductionAdmissionReceipt(
            receipt_id=rid,
            status="ABSTAINED",
            reason_codes=("invalid_acacia_original_package",),
            region=None,
            drawing_source_sha256="",
            _seal=_ACACIA_GATE_SEAL,
        )

    region = package.region
    sha = str(package.source_sha256 or "").lower()
    if (
        package.status != "ORIGINAL_ROLES_AUTHENTICATED_REVIEW_ONLY"
        or not package.original_byte_roles_verified
        or not _valid_token(region)
        or region not in ACACIA_ORIGINAL_SHA256
        or sha != ACACIA_ORIGINAL_SHA256[region]
    ):
        rid = stable_contract_id("acacia_gate", {"sha": sha, "reason": "unverified_pkg"}, digest_chars=24)
        return AcaciaProductionAdmissionReceipt(
            receipt_id=rid,
            status="ABSTAINED",
            reason_codes=("acacia_drawing_package_not_verified",),
            region=region,
            drawing_source_sha256=sha,
            _seal=_ACACIA_GATE_SEAL,
        )

    blockers: list[str] = []
    # Gate 1: Cross-sheet X/Y figured scale calibration (title-block-only never suffices)
    x_rates: list[float] = []
    y_rates: list[float] = []
    seen_w: set[str] = set()
    scale_ok = False
    cal_rate: float | None = None

    if not scale_witnesses:
        blockers.append("title_block_only_scale_uncalibrated")
    else:
        bad_w = False
        for w in scale_witnesses:
            if (
                not isinstance(w, AcaciaCrossSheetScaleWitness)
                or not _valid_token(w.witness_id)
                or w.witness_id in seen_w
                or not _valid_token(w.sheet_title)
                or w.axis not in ("x", "y")
                or not _valid_pos(w.drawn_span_pt)
                or not _valid_pos(w.figured_span_mm)
                or not _valid_pos(w.declared_scale_denominator)
            ):
                bad_w = True
                break
            seen_w.add(w.witness_id)
            rate = float(w.figured_span_mm) / float(w.drawn_span_pt)
            expected = MM_PER_PT_FULL_SCALE * float(w.declared_scale_denominator)
            if abs(rate / expected - 1.0) > 0.01:
                bad_w = True
                break
            (x_rates if w.axis == "x" else y_rates).append(rate)
        if bad_w:
            blockers.append("cross_sheet_scale_witness_invalid_or_contradicts_scale")
        elif not x_rates or not y_rates:
            blockers.append("cross_sheet_scale_requires_both_x_and_y_axes")
        else:
            rx = math.fsum(x_rates) / len(x_rates)
            ry = math.fsum(y_rates) / len(y_rates)
            if abs(rx / ry - 1.0) > 0.01:
                blockers.append("cross_sheet_scale_xy_anisotropy_conflict")
            else:
                scale_ok = True
                cal_rate = round(0.5 * (rx + ry), 6)

    # Gate 2: Regional companion finish specification
    spec_ok, spec_reason = _check_regional_spec_text(companion_spec_bytes, region)
    if not spec_ok:
        blockers.append(spec_reason)

    admitted = scale_ok and spec_ok and not blockers
    status = "PRODUCTION_FLOOR_CEILING_ADMITTED" if admitted else "REVIEW_ONLY_BLOCKED"
    reasons = ("acacia_cross_sheet_scale_and_regional_finish_admitted",) if admitted else tuple(blockers)
    rid = stable_contract_id(
        "acacia_gate",
        {
            "status": status,
            "region": region,
            "sha": sha,
            "scale_ok": scale_ok,
            "spec_ok": spec_ok,
            "spec_sha": sha256(companion_spec_bytes).hexdigest() if isinstance(companion_spec_bytes, bytes) else "",
        },
        digest_chars=24,
    )
    return AcaciaProductionAdmissionReceipt(
        receipt_id=rid,
        status=status,
        reason_codes=reasons,
        region=region,
        drawing_source_sha256=sha,
        calibrated_mm_per_pt=cal_rate,
        scale_calibrated=scale_ok,
        regional_finish_spec_bound=spec_ok,
        commercial_quantities_authorized=admitted,
        frozen120_score_authorized=False,
        _seal=_ACACIA_GATE_SEAL,
    )
