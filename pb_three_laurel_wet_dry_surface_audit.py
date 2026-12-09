"""Read-only 3Laurel wet/dry surface measurement integration auditor (AG10 / H31).

Audits the combined sealed 3Laurel customer output across all four independently
authenticated surface families (dry vinyl floors, wet tiled floors, wet wall tiles,
and ceilings = 22 rows), verifying:
- exact sealed-run <-> customer-row bijection,
- exact 4-bucket wet/dry partition completeness (3 dry vinyl + 4 wet floor tiles
  + 8 wet wall tiles + 7 ceilings = 22),
- zero duplicate quantity IDs or colliding canonical entities within a family,
- finite positive areas, single pinned source SHA-256, and single revision.

This module is strictly read-only and never modifies or promotes customer rows.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any, Mapping

from pb_customer_output_verification import verify_sealed_customer_output
from pb_migration_contracts import stable_contract_id
from pb_three_laurel_22_finish_combined_customer import (
    PROJECT,
    SOURCE_SHA,
    ThreeLaurelCombinedSourceCustomerResult,
    issue_original_three_laurel_22_finish_customer_rows,
)

SCHEMA_VERSION = "1.0.0"
_AUDIT_SEAL = object()
EXPECTED_BUCKET_COUNTS = (3, 4, 8, 7)  # (dry_vinyl_floors, wet_tiled_floors, wet_wall_tiles, ceilings)


@dataclass(frozen=True)
class ThreeLaurelWetDryAuditReceipt:
    receipt_id: str
    status: str
    reason_codes: tuple[str, ...]
    source_sha256: str
    total_rows: int
    dry_vinyl_floor_count: int
    wet_tiled_floor_count: int
    wet_wall_tile_count: int
    ceiling_lining_count: int
    dry_vinyl_floor_area_m2: float
    wet_tiled_floor_area_m2: float
    wet_wall_tile_area_m2: float
    ceiling_lining_area_m2: float
    bijection_verified: bool
    schema_version: str = SCHEMA_VERSION
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _AUDIT_SEAL:
            raise TypeError("ThreeLaurelWetDryAuditReceipt is producer-owned")

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "status": self.status,
            "reason_codes": list(self.reason_codes),
            "source_sha256": self.source_sha256,
            "total_rows": self.total_rows,
            "dry_vinyl_floor_count": self.dry_vinyl_floor_count,
            "wet_tiled_floor_count": self.wet_tiled_floor_count,
            "wet_wall_tile_count": self.wet_wall_tile_count,
            "ceiling_lining_count": self.ceiling_lining_count,
            "dry_vinyl_floor_area_m2": self.dry_vinyl_floor_area_m2,
            "wet_tiled_floor_area_m2": self.wet_tiled_floor_area_m2,
            "wet_wall_tile_area_m2": self.wet_wall_tile_area_m2,
            "ceiling_lining_area_m2": self.ceiling_lining_area_m2,
            "bijection_verified": self.bijection_verified,
            "schema_version": self.schema_version,
        }


def _abstain(reason: str, *, source_sha: str = "") -> ThreeLaurelWetDryAuditReceipt:
    rid = stable_contract_id(
        "three_laurel_wet_dry_audit",
        {"status": "ABSTAINED", "reason": reason, "source_sha": source_sha},
        digest_chars=24,
    )
    return ThreeLaurelWetDryAuditReceipt(
        receipt_id=rid,
        status="ABSTAINED",
        reason_codes=(reason,),
        source_sha256=source_sha,
        total_rows=0,
        dry_vinyl_floor_count=0,
        wet_tiled_floor_count=0,
        wet_wall_tile_count=0,
        ceiling_lining_count=0,
        dry_vinyl_floor_area_m2=0.0,
        wet_tiled_floor_area_m2=0.0,
        wet_wall_tile_area_m2=0.0,
        ceiling_lining_area_m2=0.0,
        bijection_verified=False,
        _seal=_AUDIT_SEAL,
    )


def _classify_surface_bucket(row: Mapping[str, Any]) -> str | None:
    family = str(row.get("quantity_family") or "").strip().lower()
    finish_system = str(row.get("finish_system") or "").strip().lower()
    if family == "floor_finish_area":
        if "vinyl" in finish_system:
            return "dry_vinyl_floor"
        if "tile" in finish_system:
            return "wet_tiled_floor"
        return None
    if family == "wall_finish_area" and "tile" in finish_system:
        return "wet_wall_tile"
    if family == "ceiling_lining":
        return "ceiling_lining"
    return None


def audit_three_laurel_wet_dry_surface_integration(
    result: ThreeLaurelCombinedSourceCustomerResult,
) -> ThreeLaurelWetDryAuditReceipt:
    """Verify sealed wet/dry surface integration parity across all 22 3Laurel rows."""
    if not isinstance(result, ThreeLaurelCombinedSourceCustomerResult):
        return _abstain("invalid_combined_customer_result")
    if (
        result.status != "FIRM_SOURCE_CUSTOMER_TO_REVIEW"
        or result.sealed_run is None
        or not result.customer_rows
    ):
        return _abstain("combined_customer_result_not_firm")

    sealed = result.sealed_run
    rows = tuple(result.customer_rows)
    if set(sealed.source_sha256s) != {SOURCE_SHA} or len(sealed.revision_ids) != 1:
        return _abstain("sealed_run_source_or_revision_mismatch", source_sha=",".join(sealed.source_sha256s))
    if sealed.project_id != PROJECT:
        return _abstain("sealed_run_project_mismatch", source_sha=SOURCE_SHA)
    if any(rec.abstained or not rec.lineage_ok for rec in sealed.quantities):
        return _abstain("sealed_run_contains_abstained_or_broken_lineage", source_sha=SOURCE_SHA)

    try:
        verified = verify_sealed_customer_output(sealed, rows)
    except Exception:
        return _abstain("sealed_customer_bijection_failed", source_sha=SOURCE_SHA)
    if (
        verified.customer_row_count != len(rows)
        or len(sealed.quantities) != len(rows)
        or len(set(verified.verified_quantity_ids)) != len(rows)
    ):
        return _abstain("sealed_customer_row_count_or_id_mismatch", source_sha=SOURCE_SHA)

    buckets: dict[str, list[float]] = {
        "dry_vinyl_floor": [],
        "wet_tiled_floor": [],
        "wet_wall_tile": [],
        "ceiling_lining": [],
    }
    seen_qids: set[str] = set()
    seen_family_entities: set[tuple[str, tuple[str, ...]]] = set()

    for row in rows:
        if not isinstance(row, Mapping):
            return _abstain("invalid_customer_row_mapping", source_sha=SOURCE_SHA)
        qid = row.get("quantity_id")
        if type(qid) is not str or not qid or qid in seen_qids:
            return _abstain("duplicate_or_missing_quantity_id", source_sha=SOURCE_SHA)
        seen_qids.add(qid)

        if row.get("source_sha256") != SOURCE_SHA or row.get("unit") != "m2":
            return _abstain("row_source_sha_or_unit_mismatch", source_sha=SOURCE_SHA)
        if row.get("inclusion_status") != "INCLUSION" or row.get("quantity_status") not in ("To review", "firm"):
            return _abstain("row_not_firm_inclusion", source_sha=SOURCE_SHA)

        qty = row.get("quantity")
        if type(qty) not in (int, float) or not math.isfinite(qty) or qty <= 0:
            return _abstain("invalid_row_quantity_value", source_sha=SOURCE_SHA)

        entities = row.get("canonical_entity_ids")
        if not isinstance(entities, (list, tuple)) or not entities or any(type(e) is not str or not e for e in entities):
            return _abstain("missing_canonical_entity_ids", source_sha=SOURCE_SHA)
        family_key = (str(row.get("quantity_family")), tuple(entities))
        if family_key in seen_family_entities:
            return _abstain("duplicate_family_canonical_entity", source_sha=SOURCE_SHA)
        seen_family_entities.add(family_key)

        bucket = _classify_surface_bucket(row)
        if bucket is None:
            return _abstain("unclassified_wet_dry_surface_row", source_sha=SOURCE_SHA)
        buckets[bucket].append(float(qty))

    counts = (
        len(buckets["dry_vinyl_floor"]),
        len(buckets["wet_tiled_floor"]),
        len(buckets["wet_wall_tile"]),
        len(buckets["ceiling_lining"]),
    )
    if counts != EXPECTED_BUCKET_COUNTS or result.family_counts != EXPECTED_BUCKET_COUNTS:
        return _abstain("wet_dry_family_bucket_count_mismatch", source_sha=SOURCE_SHA)

    dry_area = round(math.fsum(buckets["dry_vinyl_floor"]), 6)
    wet_floor_area = round(math.fsum(buckets["wet_tiled_floor"]), 6)
    wet_wall_area = round(math.fsum(buckets["wet_wall_tile"]), 6)
    ceiling_area = round(math.fsum(buckets["ceiling_lining"]), 6)

    rid = stable_contract_id(
        "three_laurel_wet_dry_audit",
        {
            "status": "WET_DRY_INTEGRATION_VERIFIED",
            "source_sha": SOURCE_SHA,
            "quantity_ids": tuple(sorted(seen_qids)),
            "counts": counts,
        },
        digest_chars=24,
    )
    return ThreeLaurelWetDryAuditReceipt(
        receipt_id=rid,
        status="WET_DRY_INTEGRATION_VERIFIED",
        reason_codes=("three_laurel_22_wet_dry_surfaces_bijection_and_partition_verified",),
        source_sha256=SOURCE_SHA,
        total_rows=len(rows),
        dry_vinyl_floor_count=counts[0],
        wet_tiled_floor_count=counts[1],
        wet_wall_tile_count=counts[2],
        ceiling_lining_count=counts[3],
        dry_vinyl_floor_area_m2=dry_area,
        wet_tiled_floor_area_m2=wet_floor_area,
        wet_wall_tile_area_m2=wet_wall_area,
        ceiling_lining_area_m2=ceiling_area,
        bijection_verified=True,
        _seal=_AUDIT_SEAL,
    )


def verify_original_three_laurel_wet_dry_surfaces(
    original_pdf: str | Path, *, workspace_id: int = 1
) -> ThreeLaurelWetDryAuditReceipt:
    """Convenience entrypoint: run the 22-row 3Laurel issuer and audit wet/dry parity."""
    result = issue_original_three_laurel_22_finish_customer_rows(
        original_pdf, workspace_id=workspace_id
    )
    return audit_three_laurel_wet_dry_surface_integration(result)
