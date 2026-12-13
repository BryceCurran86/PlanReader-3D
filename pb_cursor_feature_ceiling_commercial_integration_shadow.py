"""COM06: feature ceiling measurement → Commercial review handoff.

Connects existing universal feature / flat / raked / pitched ceiling measurers
to a stable commercial review envelope. Never invents pitch, depths, or hatch
sizes. Never FIRM / commercial publish.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from pb_migration_contracts import EvidenceResolutionStatus
from pb_universal_ceiling_feature_measurement import (
    CeilingFeatureSpec,
    measure_and_deduplicate_ceiling_features,
)

_DENY = {
    "measurement_authorized": False,
    "commercial_publishable": False,
    "takeoff_eligible": False,
    "prediction_input": False,
    "invents_ceiling_geometry": False,
}


def _deny(**extra: Any) -> dict[str, Any]:
    out = dict(_DENY)
    out.update(extra)
    return out


def integrate_feature_ceiling_measurement_for_commercial(
    *,
    host_ceiling_id: str,
    source_sha256: str,
    revision_id: str,
    host_gross_area_m2: float,
    features: Sequence[CeilingFeatureSpec] | Sequence[Mapping[str, Any]] = (),
    profile_kind: str | None = None,
    pitch_degrees: float | None = None,
) -> dict[str, Any]:
    """Measure feature deductions on a host ceiling for Commercial review."""
    specs: list[CeilingFeatureSpec] = []
    for row in features:
        if isinstance(row, CeilingFeatureSpec):
            specs.append(row)
            continue
        if not isinstance(row, Mapping):
            return _deny(
                lane="cursor_com06_feature_ceiling",
                status="ABSTAINED",
                reason="invalid_ceiling_feature_row",
            )
        try:
            from pb_universal_ceiling_feature_measurement import CeilingFeatureKind

            kind = row.get("kind")
            if isinstance(kind, str):
                kind = CeilingFeatureKind[kind] if kind in CeilingFeatureKind.__members__ else CeilingFeatureKind(kind)
            specs.append(
                CeilingFeatureSpec(
                    feature_id=str(row["feature_id"]),
                    kind=kind,
                    horizontal_area_m2=float(row.get("horizontal_area_m2") or 0.0),
                    exposed_perimeter_m=float(row.get("exposed_perimeter_m") or 0.0),
                    vertical_drop_or_depth_m=float(row.get("vertical_drop_or_depth_m") or 0.0),
                    deduct_from_host_ceiling=bool(row.get("deduct_from_host_ceiling", True)),
                    evidence_ids=tuple(row.get("evidence_ids") or ()),
                )
            )
        except (KeyError, TypeError, ValueError):
            return _deny(
                lane="cursor_com06_feature_ceiling",
                status="ABSTAINED",
                reason="invalid_ceiling_feature_row",
            )

    if not specs and not profile_kind:
        return _deny(
            lane="cursor_com06_feature_ceiling",
            status="ABSTAINED",
            reason="feature_ceiling_evidence_unavailable",
            host_ceiling_id=host_ceiling_id,
        )

    feature_receipt = None
    if specs:
        feature_receipt = measure_and_deduplicate_ceiling_features(
            host_ceiling_id=host_ceiling_id,
            source_sha256=source_sha256,
            revision_id=revision_id,
            host_gross_area_m2=host_gross_area_m2,
            features=specs,
        )

    profile_note = {
        "profile_kind": profile_kind,
        "pitch_degrees": pitch_degrees,
        "pitch_applied": False,
        "reason": (
            "documented_pitch_required_for_raked_or_pitched_surface"
            if profile_kind in {"raked", "pitched"} and pitch_degrees is None
            else "profile_recorded_for_commercial_review"
        ),
    }

    ready = (
        feature_receipt is not None
        and feature_receipt.status is EvidenceResolutionStatus.CANDIDATE
        and feature_receipt.commercial_projection_allowed is False
        and feature_receipt.takeoff_eligible is False
    )
    # Raked/pitched without features still needs an independent pitch witness;
    # never invent a slope from a token alone.
    if not specs and profile_kind in {"flat", "raked", "pitched", "feature"}:
        ready = False

    return _deny(
        lane="cursor_com06_feature_ceiling",
        status="CANDIDATE" if ready else "ABSTAINED",
        reason=(
            "feature_ceiling_measurement_ready_for_commercial_review"
            if ready
            else (
                getattr(feature_receipt, "reason_code", None)
                or profile_note["reason"]
                or "feature_ceiling_measurement_incomplete"
            )
        ),
        host_ceiling_id=host_ceiling_id,
        source_sha256=source_sha256,
        revision_id=revision_id,
        feature_receipt=(
            {
                "receipt_id": feature_receipt.receipt_id,
                "status": feature_receipt.status.value,
                "reason_code": feature_receipt.reason_code,
                "host_gross_area_m2": feature_receipt.host_gross_area_m2,
                "host_net_area_m2": feature_receipt.host_net_area_m2,
                "host_deducted_area_m2": feature_receipt.host_deducted_area_m2,
                "total_feature_horizontal_m2": feature_receipt.total_feature_horizontal_m2,
                "total_vertical_fascia_and_shaft_m2": feature_receipt.total_vertical_fascia_and_shaft_m2,
                "total_access_hatch_count": feature_receipt.total_access_hatch_count,
                "features": tuple(f.to_dict() for f in feature_receipt.features),
                "commercial_projection_allowed": False,
                "takeoff_eligible": False,
            }
            if feature_receipt is not None
            else None
        ),
        profile_note=profile_note,
        connected_quantity_authority=False,
    )
