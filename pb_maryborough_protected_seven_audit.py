"""Read-only reconciliation auditor for the seven protected Maryborough quantities (AG20 / H02).

Audits the seven established Maryborough customer issuer slots against original-source
sealed runs and customer rows without altering any protected row, inventing geometry,
or touching frozen benchmark truth:
1. office_floor_area
2. office_floor_finish_ft3
3. office_ceiling_grid
4. pwd_floor_area
5. pwd_floor_finish_ft2
6. food_prep_floor_finish_ft3
7. food_prep_ceiling_fpb

Detects missing/abstaining slots (recording exact upstream reason_codes), broken
sealed-customer bijection, duplicate quantity_ids, and competing duplicate
(family, canonical_entity_ids) claims.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from pb_customer_output_verification import verify_sealed_customer_output
from pb_migration_contracts import stable_contract_id

SCHEMA_VERSION = "1.0.0"
_MB_AUDIT_SEAL = object()

PROTECTED_SEVEN_SLOTS: tuple[str, ...] = (
    "office_floor_area",
    "office_floor_finish_ft3",
    "office_ceiling_grid",
    "pwd_floor_area",
    "pwd_floor_finish_ft2",
    "food_prep_floor_finish_ft3",
    "food_prep_ceiling_fpb",
)


@dataclass(frozen=True)
class MaryboroughProtectedSlotStatus:
    slot_name: str
    status: str  # "VERIFIED" | "ABSTAINED" | "BIJECTION_FAILED" | "DUPLICATE_CONFLICT"
    reason_codes: tuple[str, ...]
    row_count: int = 0
    quantity_ids: tuple[str, ...] = ()
    families: tuple[str, ...] = ()
    total_area_m2: float = 0.0

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "slot_name": self.slot_name,
            "status": self.status,
            "reason_codes": list(self.reason_codes),
            "row_count": self.row_count,
            "quantity_ids": list(self.quantity_ids),
            "families": list(self.families),
            "total_area_m2": self.total_area_m2,
        }


@dataclass(frozen=True)
class MaryboroughProtectedSevenAuditReceipt:
    receipt_id: str
    status: str  # "ALL_SEVEN_VERIFIED" | "PARTIAL_OR_BLOCKED" | "CONFLICT"
    verified_slot_count: int
    expected_slot_count: int
    total_verified_rows: int
    slots: tuple[MaryboroughProtectedSlotStatus, ...]
    duplicate_quantity_ids: tuple[str, ...] = ()
    competing_family_entities: tuple[str, ...] = ()
    schema_version: str = SCHEMA_VERSION
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _MB_AUDIT_SEAL:
            raise TypeError("MaryboroughProtectedSevenAuditReceipt is producer-owned")

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "status": self.status,
            "verified_slot_count": self.verified_slot_count,
            "expected_slot_count": self.expected_slot_count,
            "total_verified_rows": self.total_verified_rows,
            "slots": [s.to_dict() for s in self.slots],
            "duplicate_quantity_ids": list(self.duplicate_quantity_ids),
            "competing_family_entities": list(self.competing_family_entities),
            "schema_version": self.schema_version,
        }


def audit_maryborough_protected_seven_results(
    slot_results: Mapping[str, Any],
) -> MaryboroughProtectedSevenAuditReceipt:
    """Reconcile results for all 7 protected Maryborough slots without mutating any row."""
    slot_statuses: list[MaryboroughProtectedSlotStatus] = []
    seen_qids: set[str] = set()
    dup_qids: set[str] = set()
    seen_family_entities: dict[tuple[str, tuple[str, ...]], str] = {}
    competing_entities: set[str] = set()
    total_verified_rows = 0

    for slot in PROTECTED_SEVEN_SLOTS:
        res = slot_results.get(slot)
        if res is None:
            slot_statuses.append(
                MaryboroughProtectedSlotStatus(
                    slot_name=slot,
                    status="ABSTAINED",
                    reason_codes=("slot_result_missing",),
                )
            )
            continue
        res_status = getattr(res, "status", None)
        reasons = tuple(getattr(res, "reason_codes", ()) or ())
        sealed = getattr(res, "sealed_run", None)
        rows = tuple(getattr(res, "customer_rows", ()) or ())
        if res_status != "FIRM_SOURCE_CUSTOMER_TO_REVIEW" or sealed is None or not rows:
            slot_statuses.append(
                MaryboroughProtectedSlotStatus(
                    slot_name=slot,
                    status="ABSTAINED",
                    reason_codes=reasons or ("slot_not_firm_customer_verified",),
                )
            )
            continue

        try:
            verified = verify_sealed_customer_output(sealed, rows)
            if (
                verified.customer_row_count != len(rows)
                or len(set(verified.verified_quantity_ids)) != len(rows)
            ):
                raise ValueError("incomplete bijection")
        except Exception as exc:
            slot_statuses.append(
                MaryboroughProtectedSlotStatus(
                    slot_name=slot,
                    status="BIJECTION_FAILED",
                    reason_codes=(f"bijection_error:{type(exc).__name__}",),
                )
            )
            continue

        slot_qids: list[str] = []
        slot_fams: list[str] = []
        slot_areas: list[float] = []
        slot_conflict = False
        for row in rows:
            qid = str(row.get("quantity_id") or "")
            fam = str(row.get("quantity_family") or "")
            qty = row.get("quantity")
            entities = tuple(sorted(str(e) for e in (row.get("canonical_entity_ids") or ()) if e))
            if not qid or not fam or type(qty) not in (int, float) or not math.isfinite(qty) or qty <= 0:
                slot_conflict = True
                continue
            if qid in seen_qids:
                dup_qids.add(qid)
                slot_conflict = True
            seen_qids.add(qid)
            fe_key = (fam, entities)
            if entities and fe_key in seen_family_entities and seen_family_entities[fe_key] != qid:
                competing_entities.add(f"{fam}:{'+'.join(entities)}")
                slot_conflict = True
            elif entities:
                seen_family_entities[fe_key] = qid
            slot_qids.append(qid)
            slot_fams.append(fam)
            slot_areas.append(float(qty))

        if slot_conflict:
            slot_statuses.append(
                MaryboroughProtectedSlotStatus(
                    slot_name=slot,
                    status="DUPLICATE_CONFLICT",
                    reason_codes=("duplicate_or_competing_protected_quantity",),
                    row_count=len(rows),
                    quantity_ids=tuple(sorted(slot_qids)),
                    families=tuple(sorted(set(slot_fams))),
                    total_area_m2=round(math.fsum(slot_areas), 6),
                )
            )
            continue

        total_verified_rows += len(rows)
        slot_statuses.append(
            MaryboroughProtectedSlotStatus(
                slot_name=slot,
                status="VERIFIED",
                reason_codes=reasons or ("verified",),
                row_count=len(rows),
                quantity_ids=tuple(sorted(slot_qids)),
                families=tuple(sorted(set(slot_fams))),
                total_area_m2=round(math.fsum(slot_areas), 6),
            )
        )

    verified_count = sum(1 for s in slot_statuses if s.status == "VERIFIED")
    if dup_qids or competing_entities or any(s.status in ("BIJECTION_FAILED", "DUPLICATE_CONFLICT") for s in slot_statuses):
        overall = "CONFLICT"
    elif verified_count == len(PROTECTED_SEVEN_SLOTS):
        overall = "ALL_SEVEN_VERIFIED"
    else:
        overall = "PARTIAL_OR_BLOCKED"

    rid = stable_contract_id(
        "maryborough_protected_seven_audit",
        {
            "status": overall,
            "verified": verified_count,
            "slots": [(s.slot_name, s.status, s.quantity_ids) for s in slot_statuses],
        },
        digest_chars=24,
    )
    return MaryboroughProtectedSevenAuditReceipt(
        receipt_id=rid,
        status=overall,
        verified_slot_count=verified_count,
        expected_slot_count=len(PROTECTED_SEVEN_SLOTS),
        total_verified_rows=total_verified_rows,
        slots=tuple(slot_statuses),
        duplicate_quantity_ids=tuple(sorted(dup_qids)),
        competing_family_entities=tuple(sorted(competing_entities)),
        _seal=_MB_AUDIT_SEAL,
    )


def run_original_maryborough_protected_seven_audit(
    original_pdf: str | Path,
    *,
    workspace_id: int = 1,
    issuer_overrides: Mapping[str, Callable[[str | Path, int], Any]] | None = None,
) -> MaryboroughProtectedSevenAuditReceipt:
    """Execute all 7 original Maryborough protected issuers read-only and reconcile results."""
    from pb_maryborough_ceiling_customer import (
        issue_original_maryborough_ceiling_customer_quantities,
        issue_original_maryborough_food_prep_ceiling_customer_quantities,
    )
    from pb_maryborough_customer_authority import (
        issue_all_original_maryborough_customer_quantities,
        issue_original_maryborough_food_prep_customer_quantities,
        issue_original_maryborough_pwd_customer_quantities,
    )
    from pb_maryborough_floor_area_customer import (
        issue_original_maryborough_floor_customer_areas,
        issue_original_maryborough_pwd_floor_customer_areas,
    )

    default_issuers: dict[str, Callable[[str | Path, int], Any]] = {
        "office_floor_area": lambda p, ws: issue_original_maryborough_floor_customer_areas(p, workspace_id=ws),
        "office_floor_finish_ft3": lambda p, ws: issue_all_original_maryborough_customer_quantities(p, workspace_id=ws),
        "office_ceiling_grid": lambda p, ws: issue_original_maryborough_ceiling_customer_quantities(p, workspace_id=ws),
        "pwd_floor_area": lambda p, ws: issue_original_maryborough_pwd_floor_customer_areas(p, workspace_id=ws),
        "pwd_floor_finish_ft2": lambda p, ws: issue_original_maryborough_pwd_customer_quantities(p, workspace_id=ws),
        "food_prep_floor_finish_ft3": lambda p, ws: issue_original_maryborough_food_prep_customer_quantities(p, workspace_id=ws),
        "food_prep_ceiling_fpb": lambda p, ws: issue_original_maryborough_food_prep_ceiling_customer_quantities(p, workspace_id=ws),
    }
    if issuer_overrides:
        default_issuers.update(issuer_overrides)

    results: dict[str, Any] = {}
    for slot in PROTECTED_SEVEN_SLOTS:
        results[slot] = default_issuers[slot](original_pdf, workspace_id)
    return audit_maryborough_protected_seven_results(results)
