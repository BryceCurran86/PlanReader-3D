"""Read-only multi-project floor/ceiling acceptance & protected-65 retention harness (AG27 / AG29 / AG34 / AG35).

Audits the four frozen benchmark projects (Lot16, 3Laurel, Maryborough, Q5446) and Acacia
separately without modifying any protected row, inventing geometry, bypassing the canonical
tracer, or claiming live deployment acceptance.

Produces a structured JSON-serializable gap report for MAX covering:
- Protected-65 historical customer row retention across all 4 frozen projects
  (the exact roster is supplied by the validation caller, not inferred from current quantities),
- Additive quantity uniqueness (detecting competing duplicate `(family, entity_id)` claims),
- Separate Acacia regional admission status (never mixed into the 4 frozen benchmark projects),
- Explicit upstream blocker codes (e.g., Q5446 LIVING `#5130`, Maryborough Food Prep perimeter gap).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from pb_customer_output_verification import verify_sealed_customer_output
from pb_migration_contracts import stable_contract_id
from tools.audit_owner_retention_receipts import compare_verified_customer_retention

SCHEMA_VERSION = "2.0.0"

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
    candidate_verified_rows: int = 0
    exact_historical_bodies_compared: bool = False
    missing_protected_ids: tuple[str, ...] = ()
    changed_protected_ids: tuple[str, ...] = ()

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
            "candidate_verified_rows": self.candidate_verified_rows,
            "exact_historical_bodies_compared": self.exact_historical_bodies_compared,
            "missing_protected_ids": list(self.missing_protected_ids),
            "changed_protected_ids": list(self.changed_protected_ids),
        }


def audit_project_sealed_acceptance(
    *,
    project_id: str,
    expected_protected_rows: int,
    sealed_run: Any,
    customer_rows: Sequence[Mapping[str, Any]],
    protected_quantity_ids: Sequence[str] | None = None,
    upstream_blockers: Sequence[str] = (),
    baseline_run: Any = None,
    baseline_customer_rows: Sequence[Mapping[str, Any]] | None = None,
) -> ProjectAcceptanceSnapshot:
    """Compare existing seals; ID presence and candidate bijection alone are not retention.

    The immutable baseline is required for historical credit. This in-memory audit
    cannot authenticate original PDF bytes, file identity, execution head or live
    state; the original-source roster audit remains the acceptance gate for those.
    """
    if type(expected_protected_rows) is not int or expected_protected_rows < 1:
        raise ValueError("positive expected protected count required")
    blockers = tuple(sorted({str(b) for b in upstream_blockers if str(b).strip()}))

    def blocked(reason: str, *, conflict=False, count=0, bijection=False):
        return ProjectAcceptanceSnapshot(
            project_id=project_id, expected_protected_rows=expected_protected_rows,
            verified_protected_rows=0, additive_rows=0, competing_additive_ids=(),
            upstream_blockers=(*blockers, reason), bijection_verified=bijection,
            status="CONFLICT" if conflict else "PARTIAL_OR_BLOCKED",
            candidate_verified_rows=count,
        )

    if sealed_run is None or not customer_rows:
        return blocked("sealed_run_or_customer_rows_missing")
    rows = tuple(customer_rows)
    try:
        checked = verify_sealed_customer_output(sealed_run, rows)
        if sealed_run.project_id != project_id:
            raise ValueError("candidate project mismatch")
        if checked.customer_row_count != len(rows) or len(set(checked.verified_quantity_ids)) != len(rows):
            raise ValueError("bijection mismatch")
    except (ValueError, TypeError, RuntimeError) as exc:
        return blocked(f"bijection_failed:{type(exc).__name__}", conflict=True)

    if baseline_run is None or baseline_customer_rows is None:
        return blocked("historical_seal_or_customer_baseline_missing",
                       count=len(rows), bijection=True)

    # Compare independently verified sealed records with their exact persisted
    # customer bodies. Use the existing retention comparator, not a second
    # implementation that might accidentally admit changed values or lineage.
    try:
        comparison = compare_verified_customer_retention(
            baseline_run, baseline_customer_rows, sealed_run, rows,
            protected_ids=protected_quantity_ids,
            expected_count=expected_protected_rows,
        )
    except (ValueError, TypeError, RuntimeError) as exc:
        return blocked(f"historical_comparison_failed:{type(exc).__name__}",
                       conflict=True, count=len(rows), bijection=True)

    competing = tuple(comparison["competing_entity_ids"])
    missing = tuple(comparison["missing_ids"])
    changed = tuple(comparison["changed_ids"])
    if competing or changed:
        status = "CONFLICT"
    elif comparison["exact_protected_rows_retained"] and not blockers:
        status = "PROTECTED_RETAINED"
    else:
        status = "PARTIAL_OR_BLOCKED"
    return ProjectAcceptanceSnapshot(
        project_id=project_id,
        expected_protected_rows=expected_protected_rows,
        verified_protected_rows=comparison["retained_rows"],
        additive_rows=len(comparison["new_ids"]),
        competing_additive_ids=competing,
        upstream_blockers=blockers,
        bijection_verified=True,
        status=status,
        candidate_verified_rows=len(rows),
        exact_historical_bodies_compared=True,
        missing_protected_ids=missing,
        changed_protected_ids=changed,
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
    project_ids = tuple(s.project_id for s in snaps)
    complete_scope = (len(project_ids) == len(FROZEN_FOUR_PROJECTS)
                      and set(project_ids) == set(FROZEN_FOUR_PROJECTS))
    # An incomplete or duplicated project set cannot become a green aggregate.
    # 65 is the historical roster size, not a measurement/benchmark reference.
    all_retained = (
        complete_scope and expected_total == 65 and verified_total == 65
        and all(s.status == "PROTECTED_RETAINED" and s.exact_historical_bodies_compared
                and s.bijection_verified and not s.upstream_blockers
                and s.verified_protected_rows == s.expected_protected_rows
                and not s.missing_protected_ids and not s.changed_protected_ids
                and not s.competing_additive_ids for s in snaps)
    )
    any_conflict = (len(project_ids) != len(set(project_ids))
                    or bool(set(project_ids) - set(FROZEN_FOUR_PROJECTS))
                    or any(s.status == "CONFLICT" for s in snaps))

    report_id = stable_contract_id(
        "ag35_acceptance_report",
        {
            "projects": [s.to_dict() for s in snaps],
            "acacia_count": len(acacia_receipts),
            "scope_complete": complete_scope,
            "all_retained": all_retained,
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
            "four_project_scope_complete": complete_scope,
            "original_source_bytes_verified": False,
            "fresh_replay_verified": False,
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
