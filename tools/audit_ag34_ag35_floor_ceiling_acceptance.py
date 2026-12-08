"""Read-only multi-project floor/ceiling acceptance & protected-65 retention harness (AG27 / AG29 / AG34 / AG35).

Audits the four frozen benchmark projects (Lot16, 3Laurel, Maryborough, Q5446) and Acacia
separately without modifying any protected row, inventing geometry, bypassing the canonical
tracer, or claiming live deployment acceptance.

Produces a structured JSON-serializable gap report for MAX covering:
- Protected-65 historical customer row retention across all 4 frozen projects
  (including 3Laurel 22 surface / 52 historical rows, Maryborough 7, Q5446 6, Lot16 9),
- Additive quantity uniqueness (detecting competing duplicate `(family, entity_id)` claims),
- Separate Acacia regional admission status (never mixed into the 4 frozen benchmark projects),
- Explicit upstream blocker codes (e.g., Q5446 LIVING `#5130`, Maryborough Food Prep perimeter gap).
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Sequence

from pb_customer_output_verification import verify_sealed_customer_output
from pb_migration_contracts import stable_contract_id

SCHEMA_VERSION = "1.0.0"

FROZEN_FOUR_PROJECTS: tuple[str, ...] = (
    "au_qld_lot16",
    "au_qld_3laurel",
    "au_qld_maryborough",
    "au_qld_q5446_armstrong32_harlequin",
)


@dataclass(frozen=True)
class ProjectAcceptanceSnapshot:
    project_id: str
    expected_protected_rows: int
    verified_protected_rows: int
    additive_rows: int
    competing_additive_ids: tuple[str, ...]
    upstream_blockers: tuple[str, ...]
    bijection_verified: bool
    status: str  # "PROTECTED_RETAINED" | "PARTIAL_OR_BLOCKED" | "CONFLICT"

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "project_id": self.project_id,
            "expected_protected_rows": self.expected_protected_rows,
            "verified_protected_rows": self.verified_protected_rows,
            "additive_rows": self.additive_rows,
            "competing_additive_ids": list(self.competing_additive_ids),
            "upstream_blockers": list(self.upstream_blockers),
            "bijection_verified": self.bijection_verified,
            "status": self.status,
        }


def audit_project_sealed_acceptance(
    *,
    project_id: str,
    expected_protected_rows: int,
    sealed_run: Any,
    customer_rows: Sequence[Mapping[str, Any]],
    protected_quantity_ids: Sequence[str] | None = None,
    upstream_blockers: Sequence[str] = (),
) -> ProjectAcceptanceSnapshot:
    """Audit one project's sealed run + customer rows for bijection, retention, and additive uniqueness."""
    blockers = tuple(sorted({str(b) for b in upstream_blockers if str(b).strip()}))
    if sealed_run is None or not customer_rows:
        return ProjectAcceptanceSnapshot(
            project_id=project_id,
            expected_protected_rows=expected_protected_rows,
            verified_protected_rows=0,
            additive_rows=0,
            competing_additive_ids=(),
            upstream_blockers=blockers or ("sealed_run_or_customer_rows_missing",),
            bijection_verified=False,
            status="PARTIAL_OR_BLOCKED",
        )

    rows = tuple(customer_rows)
    try:
        checked = verify_sealed_customer_output(sealed_run, rows)
        if checked.customer_row_count != len(rows) or len(set(checked.verified_quantity_ids)) != len(rows):
            raise ValueError("bijection mismatch")
    except Exception as exc:
        return ProjectAcceptanceSnapshot(
            project_id=project_id,
            expected_protected_rows=expected_protected_rows,
            verified_protected_rows=0,
            additive_rows=0,
            competing_additive_ids=(),
            upstream_blockers=tuple((*blockers, f"bijection_failed:{type(exc).__name__}")),
            bijection_verified=False,
            status="CONFLICT",
        )

    prot_set = set(protected_quantity_ids) if protected_quantity_ids is not None else {
        str(r.get("quantity_id")) for r in rows
    }
    row_by_qid = {str(r.get("quantity_id")): r for r in rows}
    verified_prot = len(prot_set & set(row_by_qid))
    additive_qids = sorted(set(row_by_qid) - prot_set)

    # Check competing additive rows claiming the same (family, canonical_entity_id) as a protected row
    protected_fe: set[tuple[str, str]] = set()
    for qid in prot_set & set(row_by_qid):
        row = row_by_qid[qid]
        fam = str(row.get("quantity_family") or "")
        for ent in (row.get("canonical_entity_ids") or ()):
            protected_fe.add((fam, str(ent)))

    competing: list[str] = []
    for qid in additive_qids:
        row = row_by_qid[qid]
        fam = str(row.get("quantity_family") or "")
        if any((fam, str(ent)) in protected_fe for ent in (row.get("canonical_entity_ids") or ())):
            competing.append(qid)

    if competing:
        status = "CONFLICT"
    elif verified_prot == expected_protected_rows and not blockers:
        status = "PROTECTED_RETAINED"
    else:
        status = "PARTIAL_OR_BLOCKED"

    return ProjectAcceptanceSnapshot(
        project_id=project_id,
        expected_protected_rows=expected_protected_rows,
        verified_protected_rows=verified_prot,
        additive_rows=len(additive_qids),
        competing_additive_ids=tuple(sorted(competing)),
        upstream_blockers=blockers,
        bijection_verified=True,
        status=status,
    )


def build_ag35_acceptance_report(
    *,
    four_project_snapshots: Sequence[ProjectAcceptanceSnapshot],
    acacia_receipts: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Assemble a clean JSON-serializable AG34/AG35 multi-project acceptance & gap report for MAX."""
    snaps = tuple(sorted(four_project_snapshots, key=lambda s: s.project_id))
    expected_total = sum(s.expected_protected_rows for s in snaps)
    verified_total = sum(s.verified_protected_rows for s in snaps)
    all_retained = bool(snaps) and all(s.status == "PROTECTED_RETAINED" for s in snaps)
    any_conflict = any(s.status == "CONFLICT" for s in snaps)

    report_id = stable_contract_id(
        "ag35_acceptance_report",
        {
            "projects": [(s.project_id, s.status, s.verified_protected_rows, s.expected_protected_rows) for s in snaps],
            "acacia_count": len(acacia_receipts),
        },
        digest_chars=24,
    )
    return {
        "report_id": report_id,
        "schema_version": SCHEMA_VERSION,
        "four_project_summary": {
            "expected_protected_rows": expected_total,
            "verified_protected_rows": verified_total,
            "all_protected_rows_retained": all_retained,
            "any_conflict": any_conflict,
            "projects": [s.to_dict() for s in snaps],
        },
        "acacia_separate_summary": {
            "regions_evaluated": len(acacia_receipts),
            "receipts": [dict(r) for r in acacia_receipts],
        },
        "live_app_verified": False,
        "frozen120_score_granted": False,
        "commercial_promotion_granted": False,
    }
